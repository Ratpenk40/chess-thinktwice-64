import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from io import StringIO
from itertools import islice
from pathlib import Path
from typing import NamedTuple

import chess.pgn
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QPixmap, QShortcut
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from ctt64.analysis.engine import EngineTask, options, screening
from ctt64.analysis.metrics import session_time_text
from ctt64.analysis.review import history
from ctt64.analysis.screen import (
    DEFAULT_BOUNDS, Screen, comparison_running, filter_pool, preparation_order, screening_counts,
)
from ctt64.analysis.statistics import statistics_rows, summarize
from ctt64.library.collections import create_collection, destination, is_local
from ctt64.library.sessions import CATEGORIES, LOCAL_PGN, MODES, PHASES, clock_text, draw, eligible, start_session
from ctt64.library.sync import (
    SyncResult, import_games, import_pgn, initialize, player_preferences, save_preferences, sync_games, sync_preferences,
)
from ctt64.training.window import Training
from .appearance import ASSETS, FullScreenSwitch, ThemeSwitch, apply_theme, board_svg
from .board_settings import BoardSettings
from .games import Games
from .pgn import PgnDialog
from .progress import Statistics
from .time_classes import TimeClasses


SAMPLE_PGN = ('[White "You"]\n[Black "Sample"]\n\n'
              '1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. Be3 e5 '
              '7. Nb3 Be6 8. f3 Be7 9. Qd2 O-O 10. O-O-O Nbd7 11. Nd5 Nxd5 12. exd5 *')
SAMPLE_PLY = 20


class SessionPreset(NamedTuple):
    count: int
    mode: str
    seconds: int
    feedback: int


QUICK_PRACTICE = SessionPreset(1, "Untimed", 0, 0)
SECONDS_PER_POSITION = 15 * 60
EXAM = SessionPreset(6, "Shared", 6 * SECONDS_PER_POSITION, 2)


class ImportThread(QThread):
    progress = Signal(str)

    def __init__(self, path, player, dates):
        super().__init__()
        self.path = path
        self.player = player
        self.dates = dates

    def run(self):
        try:
            with closing(sqlite3.connect(self.path)) as db:
                if self.path == ":memory:":
                    initialize(db)
                self.result = sync_games(db, self.player, *self.dates, self.progress.emit,
                                         self.isInterruptionRequested)
        except sqlite3.Error as error:
            self.result = SyncResult("failed", f"Could not save games: {error}")


def date_range(first: str, last: str, local_pgn=False) -> tuple[int, int]:
    # Convert both local midnights separately, including across daylight saving changes.
    zone = timezone.utc if local_pgn else None
    start, stop = -sys.maxsize if local_pgn else 0, sys.maxsize
    if first:
        start = int(datetime.combine(date.fromisoformat(first), time.min, zone).timestamp())
    if last:
        tomorrow = date.fromisoformat(last) + timedelta(days=1)
        stop = int(datetime.combine(tomorrow, time.min, zone).timestamp())
    if start >= stop:
        raise ValueError("Reversed range")
    return start, stop


class Home(QWidget):
    HOME, NEW_SESSION, HISTORY, STATISTICS = range(4)
    NEW_PLAYER = "+ New player"

    def __init__(self, db, path):
        super().__init__()
        self.db = db
        self.path = path
        self.worker = None
        self.preparation = None
        self.paused_players = set()
        self.screen_timer = QTimer(self, singleShot=True)
        self.screen_timer.timeout.connect(self.auto_prepare)
        self.weights = dict.fromkeys(CATEGORIES, 1)
        self.first_practice = False
        self.finding_first = False
        self.all_excluded = False
        interesting = {"Blunder", "Missed opportunity", "Difficult defence", "Critical decision"}
        self.first_weights = {name: int(name in interesting) for name in CATEGORIES}
        self.bounds = DEFAULT_BOUNDS
        self.closing = False
        self.setWindowTitle("Chess ThinkTwice 64")
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        root.addWidget(self.sidebar)
        menu = QVBoxLayout(self.sidebar)
        menu.setContentsMargins(14, 12, 14, 12)
        menu.setSpacing(3)
        logo = QPixmap(str(ASSETS / "CTT64-Neon-Circuit.png"))
        logo.setDevicePixelRatio(logo.width() / 172)
        brand = QLabel(objectName="brand")
        brand.setAccessibleName("Chess ThinkTwice 64")
        brand.setPixmap(logo)
        menu.addWidget(brand, alignment=Qt.AlignHCenter)
        menu.addSpacing(12)
        menu.addWidget(QLabel("PLAYER", objectName="eyebrow"))
        self.player = QComboBox()
        self.player.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.player.setMinimumContentsLength(15)
        self.player.setEditable(True)
        self.player.setCompleter(None)
        self.player.setInsertPolicy(QComboBox.NoInsert)
        self.player.lineEdit().setPlaceholderText("Chess.com username")
        self.player.setAccessibleName("Player")
        self.player.setToolTip("Choose a player or type a username (Ctrl+L)")
        QShortcut("Ctrl+L", self.player, activated=self.player.setFocus)
        selected = db.execute("SELECT player, full_screen FROM selection").fetchone()
        self.load_players(selected[0] if selected else None)
        self.player.lineEdit().textEdited.connect(self.show_players_if_empty)
        self.player.activated.connect(self.choose_player)
        menu.addWidget(self.player)
        new_player = QPushButton(self.NEW_PLAYER, objectName="newPlayer")
        new_player.clicked.connect(self.add_player)
        menu.addWidget(new_player)
        self.create_local = QPushButton("+ New collection")
        self.create_local.clicked.connect(self.add_collection)
        menu.addWidget(self.create_local)
        menu.addSpacing(10)
        self.navigation = QButtonGroup(self)
        self.pages = QStackedWidget()
        for name in ("Home", "New session", "History", "Statistics"):
            button = QPushButton(name, checkable=True)
            menu.addWidget(button)
            page = QWidget()
            QVBoxLayout(page)
            scroll = QScrollArea(frameShape=QFrame.NoFrame, widgetResizable=True)
            scroll.setWidget(page)
            page.setAutoFillBackground(False)
            scroll.viewport().setAutoFillBackground(False)
            self.navigation.addButton(button, self.pages.addWidget(scroll))
            shortcut = f"Ctrl+{self.pages.count()}"
            button.setToolTip(f"{name} ({shortcut})")
            QShortcut(shortcut, button, activated=button.click)
        self.navigation.button(self.HOME).setChecked(True)
        self.navigation.idClicked.connect(self.pages.setCurrentIndex)
        games_button = QPushButton("Games")
        games_button.setToolTip("Browse games and manage exclusions (Ctrl+5)")
        QShortcut("Ctrl+5", games_button, activated=games_button.click)
        games_button.clicked.connect(self.browse_games)
        menu.addWidget(games_button)
        menu.addStretch()
        settings_button = QPushButton("Settings")
        settings_button.clicked.connect(self.configure)
        QShortcut("Ctrl+,", settings_button, activated=settings_button.click)
        menu.addWidget(settings_button)
        self.full_screen = FullScreenSwitch(self)
        menu.addWidget(self.full_screen)
        self.dark_mode = ThemeSwitch()
        menu.addWidget(self.dark_mode)
        self.dark_mode.toggled.connect(self.set_theme)
        self.dark_mode.toggled.connect(self.save_player_settings)

        layout = QVBoxLayout()
        layout.setContentsMargins(24, 22, 24, 18)
        root.addLayout(layout, 1)
        self.heading = QLabel("Home", objectName="heading", wordWrap=True)
        layout.addWidget(self.heading)
        self.library = QLabel(wordWrap=True, objectName="muted")
        layout.addWidget(self.library)
        layout.addSpacing(12)
        self.dates_box = QWidget()
        period = QVBoxLayout(self.dates_box)
        period.setContentsMargins(0, 0, 0, 0)
        dates = QHBoxLayout()
        period.addLayout(dates)
        self.first = QLineEdit(placeholderText="YYYY-MM-DD or earliest")
        self.last = QLineEdit(placeholderText="YYYY-MM-DD or latest")
        dates.addWidget(QLabel("From"))
        dates.addWidget(self.first)
        dates.addWidget(QLabel("Through"))
        dates.addWidget(self.last)
        self.date_error = QLabel("Use YYYY-MM-DD dates, earliest first.")
        period.addWidget(self.date_error)
        self.speeds = TimeClasses(db)
        self.speeds.changed.connect(self.change_speeds)
        period.addWidget(self.speeds)
        layout.addWidget(self.dates_box)
        layout.addWidget(self.pages)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        progress = QHBoxLayout()
        self.preparation_label = QLabel()
        self.preparation_label.setWordWrap(True)
        self.prepare = QPushButton("Prepare positions")
        self.prepare.clicked.connect(self.toggle_preparation)
        progress.addWidget(self.preparation_label, 1)
        progress.addWidget(self.prepare)
        self.cancel_sync = QPushButton("Cancel sync")
        self.cancel_sync.clicked.connect(self.start_sync)
        self.cancel_sync.hide()
        progress.addWidget(self.cancel_sync)
        layout.addLayout(progress)
        home = self.pages.widget(self.HOME).widget().layout()
        home.setContentsMargins(0, 4, 0, 0)
        home.setSpacing(10)
        source = QHBoxLayout()
        self.sync_button = QPushButton("Sync")
        self.sync_button.clicked.connect(self.start_sync)
        self.paste = QPushButton("Paste PGN…")
        self.paste.clicked.connect(self.paste_pgn)
        self.file_import = QPushButton("Import PGN file…")
        self.file_import.clicked.connect(self.choose_file)
        source.addWidget(self.sync_button)
        source.addWidget(self.paste)
        source.addWidget(self.file_import)
        home.addLayout(source)
        self.sample_card = QFrame(objectName="card")
        home.addWidget(self.sample_card)
        preview = QHBoxLayout(self.sample_card)
        preview.setContentsMargins(18, 18, 18, 18)
        preview.setSpacing(20)
        self.sample_board = QSvgWidget(objectName="sampleBoard")
        self.sample_board.setFixedSize(244, 244)
        preview.addWidget(self.sample_board)
        intro = QVBoxLayout()
        preview.addLayout(intro, 1)
        intro.setSpacing(12)
        intro.addStretch()
        intro.addWidget(QLabel("OFFLINE PRACTICE", objectName="eyebrow"))
        intro.addWidget(QLabel("White to move", objectName="section"))
        intro.addWidget(QLabel("Choose a move and predict the reply. Then compare your line with the game.",
                               objectName="muted", wordWrap=True))
        self.sample = QPushButton("Try a sample position", objectName="primary")
        self.sample.clicked.connect(self.try_sample)
        intro.addWidget(self.sample, alignment=Qt.AlignLeft)
        intro.addStretch()
        home.addSpacing(4)
        self.resume_card = QFrame(objectName="card")
        resume_layout = QVBoxLayout(self.resume_card)
        resume_layout.setContentsMargins(16, 14, 16, 14)
        resume_layout.setSpacing(9)
        home.addWidget(self.resume_card)
        resume_layout.addWidget(QLabel("Continue training", objectName="section"))
        self.draft = None
        self.sessions = QComboBox()
        self.sessions.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.sessions.currentIndexChanged.connect(self.select_session)
        resume_layout.addWidget(self.sessions)
        self.draft_info = QLabel(objectName="muted")
        actions = QHBoxLayout()
        resume_layout.addLayout(actions)
        actions.addWidget(self.draft_info, 1)
        self.resume = QPushButton("Resume session", objectName="primary")
        self.resume.clicked.connect(self.start_training)
        self.cancel = QPushButton("Cancel session")
        self.cancel.clicked.connect(self.cancel_session)
        actions.addWidget(self.cancel)
        actions.addWidget(self.resume)
        self.discovery = QFrame(objectName="card")
        guide = QVBoxLayout(self.discovery)
        guide.setContentsMargins(16, 14, 16, 14)
        guide.addWidget(QLabel("FIRST PRACTICE", objectName="eyebrow"))
        self.discovery_title = QLabel(objectName="section", wordWrap=True)
        guide.addWidget(self.discovery_title)
        self.discovery_hint = QLabel(wordWrap=True, objectName="muted")
        guide.addWidget(self.discovery_hint)
        self.setup_stockfish = QPushButton("Set up Stockfish", objectName="primary")
        self.setup_stockfish.clicked.connect(self.configure)
        guide.addWidget(self.setup_stockfish, alignment=Qt.AlignLeft)
        home.addWidget(self.discovery)
        self.presets = QWidget()
        choices = QHBoxLayout(self.presets)
        choices.setContentsMargins(0, 2, 0, 2)
        choices.setSpacing(12)
        self.session_presets = {"Quick practice": QUICK_PRACTICE, "Exam": EXAM}
        for name, preset in self.session_presets.items():
            panel = QFrame(objectName="card")
            choices.addWidget(panel, 1)
            column = QVBoxLayout(panel)
            column.setContentsMargins(16, 14, 16, 14)
            column.setSpacing(10)
            count = "1 position" if preset.count == 1 else f"{preset.count} positions"
            clock = preset.mode if preset.mode == "Untimed" else f"{preset.seconds // 60} min {preset.mode.lower()}"
            feedback = ("Immediate feedback", "Delayed feedback", "One submission")[preset.feedback]
            column.addWidget(QLabel(count, objectName="section"))
            column.addWidget(QLabel(f"{clock} · {feedback}", objectName="muted", wordWrap=True))
            row = QHBoxLayout()
            column.addLayout(row)
            start = QPushButton(name, objectName="link")
            if preset is QUICK_PRACTICE:
                self.quick = start
            start.clicked.connect(lambda checked, key=name: self.choose_preset(key, start=True))
            row.addWidget(start, 1)
            customize = QPushButton("Customize")
            customize.setAccessibleName("Customize " + name)
            customize.clicked.connect(lambda checked, key=name: self.choose_preset(key))
            row.addWidget(customize)
        home.addWidget(self.presets)
        recent = QHBoxLayout()
        home.addLayout(recent)
        self.progress = QLabel(wordWrap=True, objectName="muted")
        recent.addWidget(self.progress, 1)
        self.recent = QPushButton()
        self.recent.clicked.connect(self.review_recent)
        recent.addWidget(self.recent)
        home.addStretch()

        session = self.pages.widget(self.NEW_SESSION).widget().layout()
        session.setContentsMargins(0, 8, 0, 0)
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        session.addLayout(form)
        self.opening = QComboBox()
        self.opening.setEditable(True)
        self.opening.setCompleter(None)
        self.opening.setInsertPolicy(QComboBox.NoInsert)
        self.opening.lineEdit().setPlaceholderText("Any opening, ECO or name")
        self.opening.setMinimumContentsLength(25)
        self.opening.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        form.addRow("Opening", self.opening)
        self.skip = QSpinBox()
        self.skip.setRange(0, 9999)
        self.skip.setValue(10)
        opening_moves = QHBoxLayout()
        opening_moves.addWidget(self.skip)
        include = QPushButton("Include early moves")
        include.clicked.connect(lambda: self.skip.setValue(0))
        self.skip.valueChanged.connect(lambda value: include.setEnabled(value > 0))
        opening_moves.addWidget(include)
        form.addRow("Skip full moves", opening_moves)
        phases = QHBoxLayout()
        self.phases = [QCheckBox(name) for name in PHASES]
        for box in self.phases:
            box.setChecked(True)
            phases.addWidget(box)
            box.toggled.connect(self.refresh)
        form.addRow("Phases", phases)
        self.review = QCheckBox("Review later positions only")
        self.review.toggled.connect(self.refresh)
        form.addRow(self.review)
        self.engine_button = QPushButton("Stockfish and selection…")
        self.engine_button.clicked.connect(self.configure)
        choices = QHBoxLayout()
        choices.addWidget(self.engine_button)
        unrestricted = QPushButton("Unrestricted random")
        unrestricted.clicked.connect(self.unrestricted)
        choices.addWidget(unrestricted)
        form.addRow(choices)
        self.setup = QWidget()
        settings = QFormLayout(self.setup)
        settings.setContentsMargins(0, 8, 0, 0)
        session.addWidget(self.setup)
        self.size_input = QSpinBox()
        self.size_input.setRange(0, 2147483647)
        settings.addRow("Positions", self.size_input)
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        settings.addRow("Clock", self.mode)
        duration = QHBoxLayout()
        self.duration = []
        for suffix, maximum in [(" h", 2147483647), (" min", 59), (" s", 59)]:
            field = QSpinBox()
            field.setRange(0, maximum)
            field.setSuffix(suffix)
            duration.addWidget(field)
            self.duration.append(field)
        self.feedback = QComboBox()
        self.feedback.addItems(["After each position", "After the session", "Exam (edit until submission)"])
        self.set_session_fields(*EXAM)
        settings.addRow("Duration", duration)
        settings.addRow("Feedback", self.feedback)
        self.strict = QCheckBox("Strict calculation · Type moves with a fixed board")
        self.strict.toggled.connect(self.save_player_settings)
        settings.addRow(self.strict)
        self.size_input.valueChanged.connect(self.update_shared_budget)
        self.mode.currentTextChanged.connect(self.set_budget)
        self.mode.currentTextChanged.connect(self.check_settings)
        for field in [self.size_input, *self.duration]:
            field.valueChanged.connect(self.check_settings)
        self.count = QLabel()
        self.count.setWordWrap(True)
        session.addWidget(self.count)
        self.train = QPushButton("Train", objectName="primary")
        self.train.clicked.connect(self.start_training)
        self.train.setToolTip("Start training (Ctrl+Enter)")
        QShortcut("Ctrl+Return", self.train, activated=self.train.click)
        layout.insertWidget(layout.indexOf(self.pages) + 1, self.train)
        self.train.hide()
        session.addStretch()

        past = self.pages.widget(self.HISTORY).widget().layout()
        past.setContentsMargins(0, 8, 0, 0)
        self.find_session = QLineEdit(placeholderText="Find by session number, date or clock")
        self.find_session.setClearButtonEnabled(True)
        self.find_session.textChanged.connect(self.filter_history)
        QShortcut("Ctrl+F", self.sidebar, activated=self.search_history)
        past.addWidget(self.find_session)
        self.history = QComboBox()
        self.history.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        past.addWidget(self.history)
        self.history_info = QLabel(wordWrap=True)
        past.addWidget(self.history_info)
        self.history.currentIndexChanged.connect(self.show_history_info)
        self.empty_history = QLabel("Finished and cancelled sessions will appear here.")
        past.addWidget(self.empty_history)
        buttons = QHBoxLayout()
        past.addLayout(buttons)
        self.latest = QPushButton("Review session", objectName="primary")
        self.summary = QPushButton("Summary")
        self.summary.clicked.connect(lambda: history(self, self.db, self.history.currentData()))
        buttons.addWidget(self.latest)
        buttons.addWidget(self.summary)
        buttons.addStretch()
        self.delete_session = QPushButton("Delete session")
        self.delete_session.clicked.connect(self.delete_past_session)
        buttons.addWidget(self.delete_session)
        past.addStretch()
        self.latest.clicked.connect(lambda: self.start_training(True))
        stats = self.pages.widget(self.STATISTICS).widget().layout()
        stats.setContentsMargins(0, 8, 0, 0)
        self.empty_stats = QLabel("Finish a session to see how your decisions change over time.")
        self.empty_stats.setWordWrap(True)
        stats.addWidget(self.empty_stats)
        self.statistics = Statistics(db)
        stats.addWidget(self.statistics)
        self.pages.currentChanged.connect(self.change_page)
        self.player.currentTextChanged.connect(self.change_player)
        self.first.textChanged.connect(self.refresh)
        self.last.textChanged.connect(self.refresh)
        self.opening.currentTextChanged.connect(self.refresh)
        self.skip.valueChanged.connect(self.refresh)
        self.change_player()
        available = self.screen().availableGeometry()
        self.resize(min(1060, available.width() - 32), min(720, available.height() - 64))
        if selected:
            self.full_screen.setChecked(bool(selected[1]))
        self.full_screen.toggled.connect(self.remember_player)
        self.sync_recent()

    def choose_preset(self, name, start=False, previous=None):
        preset = self.session_presets[name]
        self.navigation.button(self.NEW_SESSION).click()
        self.set_session_fields(*preset)
        self.weights = self.first_weights if self.first_practice else None
        if preset is EXAM:
            self.weights = dict.fromkeys(CATEGORIES, 1)
        self.bounds = DEFAULT_BOUNDS if self.weights else None
        self.refresh()
        if start and self.train.isEnabled():
            self.start_training(previous=previous)

    def practice_again(self):
        previous = self.training.key
        self.training.close()
        self.choose_preset("Quick practice", start=True, previous=previous)

    def review_recent(self):
        self.find_session.clear()
        self.history.setCurrentIndex(0)
        self.start_training(True)

    def search_history(self):
        self.navigation.button(self.HISTORY).click()
        self.find_session.setFocus()
        self.find_session.selectAll()

    def try_sample(self):
        # Discard the entire sample on exit, including flags and answers.
        sample = sqlite3.connect(":memory:")
        initialize(sample)
        import_pgn(sample, SAMPLE_PGN, False)
        attempt = start_session(sample, [(1, SAMPLE_PLY)], "Untimed", 0, 0, {"sample": True, "ranked": True})
        self.training = Training(sample, attempt, sample=True, board_settings=self.board_settings)
        self.training.full_screen.follow(self.full_screen)
        self.training.closed.connect(sample.close)
        self.training.closed.connect(self.show)
        self.training.show()
        self.hide()

    def change_page(self, page):
        self.heading.setText(self.navigation.button(page).text())
        if page == self.HOME and not self.sample_card.isHidden():
            self.heading.setText("Would you play the same move again?")
        self.message.clear()
        self.dates_box.setVisible(page in (self.HOME, self.NEW_SESSION))
        self.show_preparation()
        self.train.setVisible(page == self.NEW_SESSION)
        if page == self.NEW_SESSION:
            self.sessions.setCurrentIndex(self.sessions.count() - 1)
        elif page == self.HOME and not self.draft:
            self.sessions.setCurrentIndex(0)
        elif page == self.STATISTICS:
            self.refresh_progress()
        self.pages.currentWidget().verticalScrollBar().setValue(0)
        target = (self.player, self.opening, self.find_session, self.statistics.metric)[page]
        if target.isVisible():
            target.setFocus()

    def load_players(self, selected):
        self.player.blockSignals(True)
        self.player.clear()
        self.local_labels = {}
        players = self.db.execute("""SELECT player FROM games
            UNION SELECT player FROM player_preferences WHERE player != '' ORDER BY player""")
        for player, in players:
            if not is_local(player):
                self.player.addItem(player)
        for key, name in self.db.execute("SELECT player, name FROM local_collections ORDER BY folded"):
            label = LOCAL_PGN if key == LOCAL_PGN and name == "Local PGN" else f"PGN · {name}"
            self.local_labels[key] = label
            self.player.addItem(label, key)
        self.player.addItem(self.NEW_PLAYER)
        if self.player.count() == 1:
            self.player.setCurrentIndex(-1)
        if selected:
            self.player.setCurrentText(self.local_labels.get(selected, selected))
        self.last_player = self.player_key()
        self.player.blockSignals(False)

    def player_key(self):
        text = self.player.currentText().strip()
        return self.player.itemData(self.player.findText(text)) or text.casefold()

    def show_players_if_empty(self, text):
        if not text:
            self.player.showPopup()

    def choose_player(self, index):
        if not self.isVisible() or self.closing:
            return
        if self.player.itemText(index) == self.NEW_PLAYER:
            previous = self.local_labels.get(self.last_player, self.last_player)
            self.player.setCurrentIndex(self.player.findText(previous))
            self.player.setCurrentText(previous)
            self.add_player()
        elif self.name != self.last_player:
            # Only a confirmed switch counts, not typing or reactivating the same item.
            self.last_player = self.name
            self.sync_recent()

    def add_collection(self):
        name, ok = QInputDialog.getText(self, "New local collection", "Collection name")
        if not ok:
            return
        try:
            key = create_collection(self.db, name)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Cannot create collection", str(error))
            return
        self.load_players(key)
        self.change_player()
        self.navigation.button(self.HOME).click()
        self.remember_player()

    def add_player(self):
        dialog = QDialog(self, windowTitle="New player")
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        layout.addWidget(QLabel("New player", objectName="section"))
        layout.addWidget(QLabel("Enter a public Chess.com username. No password needed."))
        username = QLineEdit(placeholderText="Chess.com username", accessibleName="Chess.com username")
        layout.addWidget(username)
        message = QLabel("Use Sync on Home when you’re ready to import games.")
        layout.addWidget(message)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        add = buttons.addButton("Add player", QDialogButtonBox.AcceptRole)
        add.setObjectName("primary")
        add.setDefault(True)
        add.setEnabled(False)
        username.textChanged.connect(lambda text: add.setEnabled(
            text.strip().casefold() not in ("", ".", "..", self.NEW_PLAYER.casefold())
            and not is_local(text.strip().casefold()) and not text.strip().casefold().startswith("pgn · ")))
        layout.addWidget(buttons)

        def accept():
            name = username.text().strip().casefold()
            try:
                save_preferences(self.db, name)
            except sqlite3.Error as error:
                message.setText(f"Could not save player: {error}")
                return
            if self.player.findText(name) < 0:
                self.player.insertItem(self.player.count() - 1, name)
            self.player.setCurrentText(name)
            self.last_player = name
            self.navigation.button(self.HOME).click()
            dialog.accept()
            self.sync_button.setFocus()

        buttons.accepted.connect(accept)
        buttons.rejected.connect(dialog.reject)
        dialog.open()

    def set_theme(self, dark):
        apply_theme(self, dark)
        self.show_sample_board(self.board_settings.current)

    def show_sample_board(self, style):
        game = chess.pgn.read_game(StringIO(SAMPLE_PGN))
        board = game.board()
        for move in islice(game.mainline_moves(), SAMPLE_PLY):
            board.push(move)
        self.sample_board.load(board_svg(board, board.turn, style=style))

    def change_player(self):
        if self.player.currentText() == self.NEW_PLAYER:
            return
        self.pause_preparation()
        self.sync_button.setText("Sync")
        self.preparation_label.clear()
        self.name = self.player_key()
        self.prepare.setText("Resume screening" if self.name in self.paused_players else "Prepare positions")
        self.message.clear()
        preferences = player_preferences(self.db, self.name)
        self.speeds.load(self.name)
        self.board_settings = BoardSettings(self.db, self.name)
        self.board_settings.changed.connect(self.show_sample_board)
        dark = preferences["dark_mode"]
        if not self.styleSheet() or self.dark_mode.isChecked() != dark:
            self.set_theme(dark)
        else:
            self.show_sample_board(self.board_settings.current)
        for box, checked in ((self.dark_mode, dark), (self.strict, preferences["strict"])):
            box.blockSignals(True)
            box.setChecked(checked)
            box.blockSignals(False)
        self.opening.blockSignals(True)
        self.opening.clear()
        self.opening.addItem("")
        for row in self.db.execute("SELECT DISTINCT opening FROM games WHERE player=? ORDER BY opening",
                                   (self.name,)):
            self.opening.addItem(row[0])
        self.opening.blockSignals(False)
        self.update_attempt()
        if self.first_practice and not (self.weights or self.bounds):
            # Keep the previous player's unrestricted selection out of first practice.
            self.weights = dict.fromkeys(CATEGORIES, 1)
            self.bounds = DEFAULT_BOUNDS
            self.refresh()
        if self.isVisible() and self.name not in self.paused_players:
            self.screen_timer.start(0)

    def save_player_settings(self):
        try:
            save_preferences(self.db, self.name, dark_mode=self.dark_mode.isChecked(),
                             strict=self.strict.isChecked())
        except sqlite3.Error as error:
            self.message.setText(f"Could not save player settings: {error}")

    def filter_history(self):
        query = self.find_session.text().strip().casefold()
        self.history.blockSignals(True)
        self.history.clear()
        for label, first, info in self.past_sessions:
            if query in label.casefold():
                self.history.addItem(label, first)
                self.history.setItemData(self.history.count() - 1, info, Qt.ToolTipRole)
        self.history.blockSignals(False)
        found = bool(self.history.count())
        self.empty_history.setText("No matches. Clear the search or try another date." if query else
                                   "Finished and cancelled sessions will appear here.")
        self.empty_history.setVisible(not found)
        self.history.setVisible(found)
        self.history_info.setVisible(found)
        self.latest.setEnabled(found)
        self.summary.setEnabled(found)
        self.delete_session.setEnabled(found)
        self.show_history_info()

    def show_history_info(self):
        self.history_info.setText(self.history.currentData(Qt.ToolTipRole) or "")

    def delete_past_session(self):
        first = self.history.currentData()
        label = self.history.currentText()
        answer = QMessageBox.question(
            self, "Delete session", f"Are you sure you want to delete this session for {self.player.currentText()}?\n\n{label}\n\n"
            "This permanently deletes its answers, times and reports and updates your statistics. "
            "Your games and flags will stay.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        try:
            with self.db:
                rows = self.db.execute("""
                    SELECT session_id, attempts.id, status, owner FROM attempts JOIN sessions ON sessions.id=session_id
                    WHERE session_id=(SELECT session_id FROM attempts WHERE id=?)
                """, (first,)).fetchall()
                if not rows or any(status == "draft" or player != self.name for _, _, status, player in rows):
                    self.message.setText("Choose a finished or cancelled session for this player.")
                    return
                if comparison_running({row[1] for row in rows}):
                    self.message.setText("Stockfish is still reviewing this session. Try again when it finishes.")
                    return
                session = rows[0][0]
                self.db.execute("DELETE FROM reports WHERE attempt IN (SELECT id FROM attempts WHERE session_id=?)",
                                (session,))
                self.db.execute("DELETE FROM attempts WHERE session_id=?", (session,))
                self.db.execute("DELETE FROM sessions WHERE id=?", (session,))
        except sqlite3.Error as error:
            self.message.setText(f"Could not delete session. Please retry. {error}")
            return
        self.update_attempt()
        self.message.setText(f"Session {session} deleted.")

    def update_attempt(self, preferred_first=None):
        self.past_sessions = []
        self.sessions.blockSignals(True)
        self.sessions.clear()
        selected = 0
        for row in self.db.execute("""
            SELECT sessions.id, started, count, mode, seconds, delayed, paper, min(attempts.id),
                   coalesce(max(CASE WHEN status='draft' AND attempts.id=current_attempt THEN attempts.id END),
                            min(CASE WHEN status='draft' THEN attempts.id END)), max(status='cancelled'),
                   sum(thinking_seconds), sum(status='submitted'), sum(status='skipped'),
                   sum(status='submitted' AND thinking_seconds IS NULL)
            FROM sessions JOIN timed_attempts AS attempts ON session_id=sessions.id
            WHERE owner=? GROUP BY sessions.id ORDER BY sessions.id DESC
        """, (self.name,)):
            (session, date, count, mode, seconds, delayed, paper, first, draft, cancelled,
             total, answered, skipped, missing) = row
            size = "1 position" if count == 1 else f"{count} positions"
            label = f"Session {session} · {date or 'Earlier'} · {size} · {mode}"
            if paper:
                label += " · Paper"
            if draft:
                if first == preferred_first:
                    selected = self.sessions.count()
                self.sessions.addItem(label, (draft, count, mode, seconds, delayed))
            else:
                state = "Cancelled" if cancelled else "Complete"
                duration = session_time_text(total, missing)
                info = f"{answered} answered   ·   {skipped} skipped   ·   Time {duration}"
                self.past_sessions.append((f"{label} · {state}", first, info))
        if self.find_session.text():
            self.find_session.clear()
        else:
            self.filter_history()
        self.sessions.addItem("New session")
        if self.pages.currentIndex() == self.NEW_SESSION:
            selected = self.sessions.count() - 1
        self.sessions.setCurrentIndex(selected)
        self.sessions.blockSignals(False)
        games, = self.db.execute("SELECT count(*) FROM games WHERE player=?", (self.name,)).fetchone()
        drafts = self.sessions.count() - 1
        self.first_practice = bool(games and not is_local(self.name) and not drafts and not self.past_sessions)
        self.discovery.setVisible(self.first_practice)
        self.quick.setEnabled(not self.first_practice)
        self.sample_card.setVisible(not games)
        self.show_preparation()
        self.presets.setVisible(bool(games))
        if self.pages.currentIndex() == self.HOME:
            self.heading.setText("Home" if games else "Would you play the same move again?")
        self.game_count = games
        if not games and is_local(self.name):
            self.library.setText("Paste a PGN or import a PGN file into this collection.")
        elif not games and self.name:
            self.library.setText("Choose Sync on Home to import your games from Chess.com, or paste a PGN.")
        elif not games:
            self.library.setText("Choose + New player to add a Chess.com username, or paste a PGN.")
        self.resume_card.setVisible(bool(drafts))
        self.sessions.setVisible(bool(drafts))
        self.find_session.setVisible(bool(self.past_sessions))
        self.recent.setVisible(bool(self.history.count()))
        self.refresh_progress()
        self.recent.setText("Review latest · " + self.history.itemText(0).split(" · ", 2)[0])
        self.recent.setToolTip(self.history.itemText(0))
        self.refresh()
        self.select_session()

    def refresh_progress(self):
        rows = statistics_rows(self.db, self.name) if self.past_sessions else []
        self.empty_stats.setVisible(not rows)
        self.statistics.setVisible(bool(rows))
        if self.pages.currentIndex() == self.STATISTICS:
            self.statistics.set_results(rows, self.name)
        self.progress.setVisible(bool(rows))
        if rows:
            totals = summarize(rows)
            loss, n = totals["loss"]
            mean = f"{loss:.1f} cp" if n else "—"
            self.progress.setText(f"Mean decision loss   {mean}   ·   {n} measured   ·   "
                                  f"{totals['pending']} pending   ·   {totals['skipped']} skipped")

    def select_session(self):
        selected = self.sessions.currentData()
        if selected and not self.draft:
            self.new_settings = (None, self.size_input.value(), self.mode.currentText(),
                                 self.seconds, self.feedback.currentIndex())
        if selected or self.draft:
            self.draft, count, mode, seconds, delayed = selected or self.new_settings
            self.set_session_fields(count, mode, seconds, delayed)
        self.cancel.setVisible(bool(self.draft))
        self.resume.setVisible(bool(self.draft))
        self.draft_info.setVisible(bool(self.draft))
        if self.draft:
            rows = self.db.execute("""
                SELECT id, thinking_seconds FROM timed_attempts
                WHERE session_id=(SELECT session_id FROM attempts WHERE id=?) ORDER BY id
            """, (self.draft,)).fetchall()
            index = next(i for i, row in enumerate(rows) if row[0] == self.draft)
            elapsed = rows[index][1]
            prior = sum(row[1] or 0 for row in rows if row[0] != self.draft)
            clock = clock_text(mode, seconds, prior, elapsed) if elapsed is not None else "Time unknown"
            self.draft_info.setText(f"Position {index + 1} of {count}   ·   {mode}   {clock}")
        self.cancel.setEnabled(bool(self.draft))
        self.setup.setEnabled(not self.draft)
        self.train.setText("Resume session" if self.draft else "Train")
        self.check_settings()

    def cancel_session(self):
        answer = QMessageBox.question(
            self, "Cancel session", f"End {self.sessions.currentText()} for {self.player.currentText()}?\n"
            "You won’t be able to resume it. "
            "Saved answers and drafts will remain in history. Screened positions will stay available.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        try:
            with self.db:
                self.db.execute("""
                    UPDATE attempts SET status='cancelled', finished_utc=datetime('now') WHERE status='draft'
                    AND session_id=(SELECT session_id FROM attempts WHERE id=?)
                """, (self.draft,))
        except sqlite3.Error as error:
            self.message.setText(f"Could not cancel session: {error}")
            return
        self.update_attempt()

    def set_session_fields(self, count, mode, seconds, feedback):
        self.size_input.setValue(count)
        self.mode.setCurrentText(mode)
        self.set_budget(mode, seconds)
        self.feedback.setCurrentIndex(feedback)

    def update_shared_budget(self):
        if self.mode.currentText() == "Shared":
            self.set_budget("Shared")

    def set_budget(self, mode, seconds=None):
        if seconds is None:
            seconds = SECONDS_PER_POSITION
            if mode == "Shared":
                seconds *= self.size_input.value()
        hours, rest = divmod(seconds, 3600)
        for field, value in zip(self.duration, (hours, rest // 60, rest % 60)):
            field.setEnabled(mode != "Untimed")
            field.setValue(value)

    def unrestricted(self):
        self.weights = self.bounds = None
        self.refresh()

    def change_speeds(self):
        self.pause_preparation()
        self.refresh()
        self.auto_prepare()

    def browse_games(self):
        self.pause_preparation()
        dialog = Games(self, self.db, self.name)
        dialog.exec()
        dialog.deleteLater()
        if is_local(self.name):
            opening = self.opening.currentText()
            self.load_players(None if dialog.deleted else self.name)
            self.change_player()
            self.opening.setCurrentText(opening)
            self.remember_player()
        else:
            self.speeds.load(self.name)
            self.refresh()
        self.auto_prepare()

    def configure(self):
        self.pause_preparation()
        dialog = Screen(self)
        if self.sender() is self.engine_button:
            dialog.tabs.setCurrentIndex(1)
        accepted = dialog.exec()
        dialog.deleteLater()
        self.refresh()
        if accepted and dialog.sync_requested:
            self.sync_recent(manual=True)
        elif accepted:
            self.prepare_positions()
        else:
            self.auto_prepare()

    def showEvent(self, event):
        super().showEvent(event)
        self.screen_timer.start(0)

    def auto_prepare(self):
        if (self.isVisible() and not self.worker and not self.preparation and self.sample_card.isHidden()
                and self.name not in self.paused_players and str(self.path) != ":memory:"):
            self.prepare_positions()

    def show_preparation(self):
        visible = self.sample_card.isHidden() and not self.all_excluded and (
            self.preparation is not None or self.pages.currentIndex() in (self.HOME, self.NEW_SESSION)
        )
        self.prepare.setVisible(visible and bool(self.prepare.text()))
        self.preparation_label.setVisible(visible)

    def pause_preparation(self):
        self.screen_timer.stop()
        if self.preparation:
            worker, self.preparation = self.preparation, None
            worker.stop()
            self.prepare.setText("Resume screening")
            self.preparation_label.setText("Paused. Completed positions are saved.")
            self.show_preparation()

    def toggle_preparation(self):
        if self.preparation:
            self.paused_players.add(self.name)
            self.pause_preparation()
            self.refresh()
        else:
            self.paused_players.discard(self.name)
            self.prepare_positions()

    def prepare_positions(self):
        self.screen_timer.stop()
        if self.preparation or self.name in self.paused_players:
            return
        settings = options(self.db)
        if not settings["path"] or str(self.path) == ":memory:":
            self.preparation_label.setText("Choose Stockfish in Settings or use unrestricted practice.")
            self.prepare.setText("")
            self.show_preparation()
            return
        if comparison_running():
            self.preparation_label.setText("Waiting for the current comparison to finish…")
            self.screen_timer.start(1000)
            return
        scores = screening(self.db, settings, self.name)
        # Prepare matching games first, then fill the cache for future filter changes.
        targets = preparation_order(self.pool, scores)
        queued = set(targets)
        speeds = self.speeds.selected
        positions = self.db.execute(f"""SELECT game_id, ply FROM positions JOIN games ON games.id=game_id
            WHERE player=? AND excluded=0 AND time_class IN ({','.join('?' for _ in speeds)})""",
            (self.name, *speeds))
        targets.extend(pair for pair in positions if pair not in scores and pair not in queued)
        if not targets:
            self.preparation_label.setText("All positions are ready.")
            self.prepare.setText("")
            self.show_preparation()
            return
        self.prepare.setText("Pause screening")
        self.preparation_label.setText("Preparing positions…")
        self.preparation = EngineTask(self.path, settings, targets)
        if self.first_practice:
            self.update_discovery(scores, settings)
        self.show_preparation()
        self.preparation.progress.connect(self.screen_progress)
        self.preparation.updated.connect(self.screen_updated)
        self.preparation.finished.connect(self.screen_finished)
        self.preparation.start()

    def screen_progress(self, text):
        if self.preparation is not None and self.sender() is self.preparation:
            if self.first_practice and self.finding_first:
                self.discovery_hint.setText(f"Stockfish · {text}")
                if self.pages.currentIndex() == self.HOME:
                    text = "Pause at any time. Completed results are saved."
            self.preparation_label.setText(text)

    def screen_updated(self):
        if self.preparation is not None and self.sender() is self.preparation:
            self.refresh()

    def screen_finished(self):
        if self.preparation is not None and self.sender() is self.preparation:
            message = self.preparation.message
            complete = message == "Analysis complete."
            self.preparation_label.setText("All positions are ready." if complete else message)
            self.preparation = None
            self.prepare.setText("" if complete else "Retry screening")
            self.refresh()

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import PGN file", "", "Chess games (*.pgn);;All files (*)")
        if path:
            try:
                self.import_file(Path(path).read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError) as error:
                QMessageBox.warning(self, "Cannot open PGN", f"Choose a readable UTF-8 PGN file. {error}")

    def import_file(self, text):
        dialog = PgnDialog(self, bulk=text)
        if dialog.exec():
            self.pause_preparation()
            try:
                name = dialog.collection.currentText().strip()
                player = destination(self.db, name)
                counts, issues = import_games(self.db, text, player, dialog.side.currentText(),
                                               dialog.match.currentText(), name)
                summary = QMessageBox(self)
                summary.setWindowTitle("PGN import")
                summary.setText(f"Games found  {sum(counts.values())}\nImported  {counts['Imported']}")
                summary.setInformativeText("\n".join(f"{key}  {value}" for key, value in counts.items()
                                                       if key != "Imported"))
                if issues:
                    summary.setDetailedText("\n".join(issues))
                summary.exec()
                if counts["Imported"] or counts["Duplicate"]:
                    self.open_import(player, f"Imported {counts['Imported']} games.")
            except (ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, "Cannot import PGN", str(error))
            self.auto_prepare()
        dialog.deleteLater()

    def paste_pgn(self):
        dialog = PgnDialog(self)
        while dialog.exec():
            try:
                name = dialog.collection.currentText().strip()
                player = destination(self.db, name)
                added = import_pgn(self.db, dialog.text.toPlainText(), bool(dialog.side.currentIndex()),
                                   changes=dialog.changes(), player=player, collection=name)
            except (ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, "Cannot import PGN", str(error))
                continue
            result = "Game added." if added else "Game already imported. Saved side unchanged."
            self.open_import(player, result)
            if added:
                self.prepare_positions()
            break
        dialog.deleteLater()

    def open_import(self, player, result):
        with self.db:
            self.db.execute("UPDATE local_collections SET last_used=(player=?)", (player,))
        self.load_players(player)
        self.change_player()
        self.remember_player()
        self.message.setText(result + " Set Skip full moves to 0 for short games.")

    def update_discovery(self, scores, settings):
        matches, _ = filter_pool(self.pool, scores, self.first_weights, DEFAULT_BOUNDS)
        self.finding_first = False
        self.quick.setEnabled(bool(matches))
        self.setup_stockfish.setVisible(not settings["path"])
        if matches:
            title = "Your first position is ready"
            hint = "Choose Quick practice to revisit a decision from your games."
        elif self.all_excluded:
            title = "All games are excluded"
            hint = "Open Games and choose Restore games to include them in training."
            self.setup_stockfish.hide()
        elif not self.pool:
            title = "No positions match your filters"
            hint = "Open New session to include early moves or adjust the filters."
        elif not settings["path"]:
            title = "Find your first position with Stockfish"
            hint = ("Install or select Stockfish to find a decision worth revisiting. "
                    "For practice without an engine, choose New session → Unrestricted random.")
        else:
            done, total = screening_counts(self.pool, scores)
            title = "No suitable position found yet" if done else "Find an interesting position"
            if done == total:
                hint = "Try different filters in New session, or choose Unrestricted random."
            elif self.preparation:
                self.finding_first = True
                title = "Finding interesting positions…"
                hint = "Stockfish is checking your games for decisions worth revisiting."
            elif self.prepare.text():
                hint = f"Choose {self.prepare.text()} to check more of your games with Stockfish."
            else:
                hint = "Stockfish will check your games automatically."
        self.discovery_title.setText(title)
        self.discovery_hint.setText(hint)

    def refresh(self):
        self.games = self.pool = {}
        self.labels = None
        self.scores = {}
        self.source = "Random · unrestricted"
        settings = options(self.db)
        scores = {}
        try:
            self.dates = date_range(self.first.text().strip(), self.last.text().strip(), is_local(self.name))
            counts = dict(self.db.execute("""SELECT time_class, count(*) FROM games
                WHERE player=? AND end_time>=? AND end_time<? AND (? OR end_time!=0)
                GROUP BY time_class""", (self.name, *self.dates, not (self.first.text() or self.last.text()))))
            phases = [box.text() for box in self.phases if box.isChecked()]
            self.pool = eligible(self.db, self.name, *self.dates, self.opening.currentText(),
                                 self.skip.value(), phases, self.review.isChecked(), self.speeds.selected)
            self.games = self.pool
            if self.first_practice or self.weights or self.bounds:
                scores = screening(self.db, settings, self.name)
            if self.weights or self.bounds:
                self.scores = scores
                self.games, labels = filter_pool(self.pool, self.scores, self.weights, self.bounds)
                self.labels = labels if self.weights else None
                done, total = screening_counts(self.pool, scores)
                self.source = ("Stratified" if self.weights else "Random") + f" · screened {done}/{total}"
                if done < total:
                    self.source += " (partial)"
                if self.bounds:
                    self.source += f" · {self.bounds[0]/100:g} to {self.bounds[1]/100:g} pawns"
        except (ValueError, OverflowError, OSError):
            self.dates = None
            counts = {}
        self.speeds.show_counts(counts)
        if self.game_count:
            matching = sum(counts.get(speed, 0) for speed in self.speeds.selected)
            self.library.setText(f"{matching} of {self.game_count} games match dates and speed"
                                 f"   ·   Drafts  {self.sessions.count() - 1}   ·   Past sessions  {self.history.count()}")
        self.date_error.setVisible(not self.dates)
        self.all_excluded = self.sample_card.isHidden() and not self.pool and not self.db.execute(
            "SELECT 1 FROM games WHERE player=? AND excluded=0 LIMIT 1", (self.name,)).fetchone()
        self.show_preparation()
        if self.first_practice:
            self.update_discovery(scores, settings)
        self.sync_button.setEnabled(bool(self.name and not is_local(self.name) and self.dates))
        self.check_settings()

    def check_settings(self):
        hours, minutes, seconds = (field.value() for field in self.duration)
        self.seconds = hours * 3600 + minutes * 60 + seconds
        valid = self.size_input.value() > 0 and (self.mode.currentText() == "Untimed" or self.seconds > 0)
        self.train.setEnabled(bool(self.draft or (valid and self.games)))
        if self.draft:
            self.count.setText("Resume uses your saved positions and clock. Choose New session to start another.")
        elif not valid:
            self.count.setText("Choose a positive position count and timed duration.")
        elif not self.dates:
            self.count.clear()
        elif self.all_excluded:
            self.count.setText("All games are excluded. Open Games and choose Restore games.")
        elif not self.pool:
            tip = "Include early moves or adjust filters." if self.skip.value() else "Check dates, opening, phases and Review later."
            self.count.setText("No eligible games. " + tip)
        elif not self.games:
            self.count.setText(self.source + "\nNo matches. Prepare positions or choose Unrestricted random.")
        else:
            games = len(self.games)
            label = "game" if games == 1 else "games"
            self.count.setText(f"{self.source}\n{games} eligible {label} · One position per game")

    def remember_player(self):
        try:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO selection(id, player, full_screen) VALUES (1,?,?)",
                                (self.name, self.full_screen.isChecked()))
        except sqlite3.Error as error:
            QMessageBox.warning(self, "Chess ThinkTwice 64", f"Could not save player and display mode: {error}")

    def set_syncing(self, busy):
        for widget in (self.sidebar, self.dates_box, self.paste, self.file_import, self.sample, self.prepare, self.discovery,
                       self.sessions, self.resume, self.presets, self.recent, self.train,
                       self.cancel, self.pages.widget(self.NEW_SESSION), self.pages.widget(self.HISTORY)):
            widget.setEnabled(not busy)
        self.sync_button.setText("Cancel" if busy else "Sync")
        self.cancel_sync.setVisible(busy and self.pages.currentIndex() != self.HOME)
        if busy:
            self.sync_button.setEnabled(True)
            self.cancel_sync.setEnabled(True)

    def sync_recent(self, *, manual=False):
        if self.worker or not self.name or is_local(self.name):
            return
        enabled, last = sync_preferences(self.db, self.name)
        if manual or enabled:
            if last is None:
                last, = self.db.execute("SELECT max(end_time) FROM games WHERE player=?", (self.name,)).fetchone()
            today = date.today()
            first = min(date.fromtimestamp(last), today).isoformat() if last else ""
            self.start_sync(dates=date_range(first, today.isoformat()))

    def start_sync(self, *, dates=None):
        if self.worker:
            self.worker.requestInterruption()
            self.sync_button.setEnabled(False)
            self.cancel_sync.setEnabled(False)
            self.message.setText("Stopping after the current request…")
            return
        self.remember_player()
        self.pause_preparation()
        self.last_player = self.name
        self.set_syncing(True)
        self.worker = ImportThread(self.path, self.name, dates or self.dates)
        self.worker.progress.connect(self.message.setText)
        self.worker.finished.connect(self.finish_sync)
        self.worker.start()

    def finish_sync(self):
        result = self.worker.result
        self.worker = None
        if self.closing:
            self.close()
            return
        self.set_syncing(False)
        opening = self.opening.currentText()
        self.player.blockSignals(True)
        if self.player.findText(self.name) < 0 and self.db.execute(
            "SELECT 1 FROM games WHERE player=?", (self.name,)
        ).fetchone():
            self.player.insertItem(self.player.count() - 1, self.name)
        self.player.setCurrentText(self.name)
        self.player.blockSignals(False)
        self.change_player()
        self.opening.setCurrentText(opening)
        self.screen_timer.stop()
        self.message.setText(result.message)
        if result.status == "failed":
            self.sync_button.setText("Retry sync")
        elif result.status == "complete" and self.sample_card.isHidden():
            self.prepare_positions()

    def start_training(self, latest=False, *, previous=None):
        self.remember_player()
        try:
            if latest:
                attempt = self.history.currentData()
            elif self.draft:
                attempt = self.draft
            else:
                count = self.size_input.value()
                games = self.games
                if previous:
                    others = {game: [(ply, key) for ply, key in moves if key != previous]
                              for game, moves in games.items()}
                    if any(others.values()):
                        games = others
                selected = draw(games, count, labels=self.labels, weights=self.weights)
                mode = self.mode.currentText()
                seconds = self.seconds
                if len(selected) < count:
                    if mode == "Shared" and seconds == count * SECONDS_PER_POSITION:
                        seconds = len(selected) * SECONDS_PER_POSITION
                    clock = mode
                    if mode != "Untimed":
                        clock += " " + clock_text(mode, seconds, 0, 0)
                    answer = QMessageBox.question(self, "Shorter session",
                        f"Found {len(selected)} of {count} positions from distinct games.\n"
                        f"{clock} · {self.feedback.currentText()}\n\n"
                        "Start this shorter session? Choose No to change filters.",
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                    if answer != QMessageBox.Yes:
                        return
                snapshot = dict(ranked=True, strict=self.strict.isChecked(),
                                time_classes=self.speeds.selected,
                                weights=self.weights, bounds=self.bounds, engine=options(self.db),
                                dates=self.dates, opening=self.opening.currentText(), skip=self.skip.value(),
                                phases=[box.text() for box in self.phases if box.isChecked()],
                                review=self.review.isChecked(), requested_count=count)
                if self.scores:
                    snapshot["screening"] = []
                    for game, ply in selected:
                        score, category = self.scores[game, ply]
                        snapshot["screening"].append(dict(game_id=game, ply=ply, score=score, category=category))
                attempt = start_session(self.db, selected, mode, seconds, self.feedback.currentIndex(), snapshot)
            self.open_attempt(attempt)
        except sqlite3.Error as error:
            self.message.setText(f"Could not open training: {error}")

    def open_attempt(self, attempt):
        self.pause_preparation()
        self.training = Training(self.db, attempt, board_settings=self.board_settings)
        self.training.full_screen.follow(self.full_screen)
        self.training.closed.connect(self.return_home)
        self.training.navigate.connect(self.open_attempt)
        self.training.practice_again.connect(self.practice_again)
        self.training.show()
        self.hide()

    def return_home(self):
        if self.pages.currentIndex() == self.NEW_SESSION:
            self.navigation.button(self.HOME).click()
        self.update_attempt(self.training.attempts[0])
        self.show()

    def closeEvent(self, event):
        self.pause_preparation()
        if self.worker:
            self.closing = True
            self.start_sync()
            event.ignore()
        elif self.name:
            self.remember_player()
