import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPixmap, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
    QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from ctt64.analysis.engine import EngineTask, options, screening
from ctt64.analysis.metrics import time_text
from ctt64.analysis.review import history
from ctt64.analysis.screen import DEFAULT_BOUNDS, Screen, comparison_running, filter_pool, preparation_batch
from ctt64.analysis.statistics import statistics_rows, summarize
from ctt64.library.sessions import CATEGORIES, LOCAL_PGN, MODES, PHASES, clock_text, draw, eligible, start_session
from ctt64.library.sync import import_pgn, initialize, player_preferences, save_preferences, sync
from ctt64.training.window import Training
from .appearance import apply_theme
from .progress import Statistics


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
                self.result = sync(db, self.player, *self.dates, self.progress.emit,
                                   self.isInterruptionRequested)
        except sqlite3.Error as error:
            self.result = f"Could not save games: {error}"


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

    def __init__(self, db, path):
        super().__init__()
        self.db = db
        self.path = path
        self.worker = None
        self.preparation = None
        self.weights = dict.fromkeys(CATEGORIES, 1)
        self.bounds = DEFAULT_BOUNDS
        self.closing = False
        self.setWindowTitle("Chess ThinkTwice 64")
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        root.addWidget(self.sidebar)
        menu = QVBoxLayout(self.sidebar)
        menu.setContentsMargins(16, 14, 16, 14)
        menu.setSpacing(6)
        logo = QPixmap(str(Path(__file__).resolve().parents[2] / "assets" / "CTT64-Neon-Circuit.png"))
        logo.setDevicePixelRatio(logo.width() / 204)
        brand = QLabel(objectName="brand")
        brand.setAccessibleName("Chess ThinkTwice 64")
        brand.setPixmap(logo)
        menu.addWidget(brand)
        menu.addSpacing(12)
        menu.addWidget(QLabel("Player"))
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
        players = db.execute("SELECT DISTINCT player FROM games ORDER BY player")
        self.player.addItems([row[0] for row in players])
        selected = db.execute("SELECT player FROM selection").fetchone()
        if selected:
            self.player.setCurrentText(selected[0])
        menu.addWidget(self.player)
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
        menu.addStretch()
        settings_button = QPushButton("Settings")
        settings_button.clicked.connect(self.configure)
        QShortcut("Ctrl+,", settings_button, activated=settings_button.click)
        menu.addWidget(settings_button)
        self.dark_mode = QCheckBox("Dark mode")
        menu.addWidget(self.dark_mode)
        self.dark_mode.toggled.connect(lambda dark: apply_theme(self, dark))
        self.dark_mode.toggled.connect(self.save_player_settings)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 16, 18, 16)
        root.addLayout(layout, 1)
        self.heading = QLabel("Home", objectName="heading", wordWrap=True)
        layout.addWidget(self.heading)
        self.library = QLabel(wordWrap=True)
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
        layout.addWidget(self.dates_box)
        layout.addWidget(self.pages)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        progress = QHBoxLayout()
        self.preparation_label = QLabel()
        self.preparation_label.setWordWrap(True)
        self.prepare = QPushButton("Prepare positions")
        self.prepare.clicked.connect(self.prepare_positions)
        progress.addWidget(self.preparation_label, 1)
        progress.addWidget(self.prepare)
        layout.addLayout(progress)
        home = self.pages.widget(self.HOME).widget().layout()
        home.setContentsMargins(0, 8, 0, 0)
        source = QHBoxLayout()
        self.sync_button = QPushButton("Sync")
        self.sync_button.clicked.connect(self.start_sync)
        self.paste = QPushButton("Paste PGN…")
        self.paste.clicked.connect(self.paste_pgn)
        source.addWidget(self.sync_button)
        source.addWidget(self.paste)
        home.addLayout(source)
        self.sample = QPushButton("Try a sample position", objectName="primary")
        self.sample.clicked.connect(self.try_sample)
        home.addWidget(self.sample)
        home.addSpacing(18)
        self.continue_label = QLabel("Continue training", objectName="section")
        home.addWidget(self.continue_label)
        self.draft = None
        self.sessions = QComboBox()
        self.sessions.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.sessions.currentIndexChanged.connect(self.select_session)
        home.addWidget(self.sessions)
        self.draft_info = QLabel()
        home.addWidget(self.draft_info)
        actions = QHBoxLayout()
        home.addLayout(actions)
        self.resume = QPushButton("Resume session", objectName="primary")
        self.resume.clicked.connect(self.start_training)
        self.cancel = QPushButton("Cancel session")
        self.cancel.clicked.connect(self.cancel_session)
        actions.addWidget(self.resume)
        actions.addWidget(self.cancel)
        self.presets = QWidget()
        choices = QHBoxLayout(self.presets)
        choices.setContentsMargins(0, 12, 0, 12)
        for name, details in (
            ("Quick practice", "1 position · Untimed\nImmediate feedback"),
            ("Exam", "6 positions · 120 min shared\nOne submission"),
        ):
            column = QVBoxLayout()
            choices.addLayout(column, 1)
            start = QPushButton(name)
            start.clicked.connect(lambda checked, preset=name: self.choose_preset(preset, start=True))
            column.addWidget(start)
            column.addWidget(QLabel(details))
            customize = QPushButton("Customize")
            customize.setAccessibleName("Customize " + name)
            customize.clicked.connect(lambda checked, preset=name: self.choose_preset(preset))
            column.addWidget(customize)
        home.addWidget(self.presets)
        self.progress = QLabel(wordWrap=True)
        home.addWidget(self.progress)
        self.recent = QPushButton()
        self.recent.clicked.connect(self.review_recent)
        home.addWidget(self.recent)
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
        self.size_input.setValue(6)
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
        self.duration[0].setValue(2)
        self.feedback = QComboBox()
        self.feedback.addItems(["After each position", "After the session", "Exam (edit until submission)"])
        self.feedback.setCurrentIndex(2)
        settings.addRow("Duration", duration)
        settings.addRow("Feedback", self.feedback)
        self.strict = QCheckBox("Strict calculation · Type moves with a fixed board")
        self.strict.toggled.connect(self.save_player_settings)
        settings.addRow(self.strict)
        self.mode.currentTextChanged.connect(self.set_budget)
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
        past.addStretch()
        self.latest.clicked.connect(lambda: self.start_training(True))
        stats = self.pages.widget(self.STATISTICS).widget().layout()
        stats.setContentsMargins(0, 8, 0, 0)
        self.empty_stats = QLabel("Finish a session to see how your decisions change over time.")
        self.empty_stats.setWordWrap(True)
        stats.addWidget(self.empty_stats)
        self.statistics = Statistics()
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

    def choose_preset(self, name, start=False, previous=None):
        self.navigation.button(self.NEW_SESSION).click()
        exam = name == "Exam"
        self.size_input.setValue(6 if exam else 1)
        self.mode.setCurrentText("Shared" if exam else "Untimed")
        self.set_budget(self.mode.currentText(), 7200 if exam else 0)
        self.feedback.setCurrentIndex(2 if exam else 0)
        self.weights = dict.fromkeys(CATEGORIES, 1) if exam else None
        self.bounds = DEFAULT_BOUNDS if exam else None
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
        import_pgn(sample, '[White "You"]\n[Black "Sample"]\n\n'
                   '1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. Be3 e5 '
                   '7. Nb3 Be6 8. f3 Be7 9. Qd2 O-O 10. O-O-O Nbd7 11. Nd5 Nxd5 12. exd5 *', False)
        attempt = start_session(sample, [(1, 20)], "Untimed", 0, 0, {"sample": True, "ranked": True})
        self.training = Training(sample, attempt, sample=True)
        self.training.closed.connect(sample.close)
        self.training.closed.connect(self.show)
        self.training.show()
        self.hide()

    def change_page(self, page):
        self.heading.setText(self.navigation.button(page).text())
        if page == self.HOME and not self.sample.isHidden():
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

    def change_player(self):
        self.pause_preparation()
        self.sync_button.setText("Sync")
        self.preparation_label.clear()
        self.prepare.setText("Prepare positions")
        self.name = self.player.currentText().strip().casefold()
        self.message.clear()
        preferences = player_preferences(self.db, self.name)
        dark = preferences["dark_mode"]
        if not self.styleSheet() or self.dark_mode.isChecked() != dark:
            apply_theme(self, dark)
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
        self.show_history_info()

    def show_history_info(self):
        self.history_info.setText(self.history.currentData(Qt.ToolTipRole) or "")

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
            FROM sessions JOIN timed_attempts AS attempts ON session_id=sessions.id JOIN games ON games.id=game_id
            WHERE player=? GROUP BY sessions.id ORDER BY sessions.id DESC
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
                duration = time_text(total) if total is not None else "Unknown"
                if missing:
                    duration += f" ({missing} missing)"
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
        self.sample.setVisible(not games)
        self.show_preparation()
        self.presets.setVisible(bool(games))
        if self.pages.currentIndex() == self.HOME:
            self.heading.setText("Home" if games else "Would you play the same move again?")
        self.library.setText(f"Games  {games}     ·     Drafts  {drafts}     ·     Past sessions  {self.history.count()}"
                             if games else "Enter a Chess.com username to sync games or paste a PGN on Home.")
        self.continue_label.setVisible(bool(drafts))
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
            self.statistics.set_results(rows)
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
            self.size_input.setValue(count)
            self.mode.setCurrentText(mode)
            self.set_budget(mode, seconds)
            self.feedback.setCurrentIndex(delayed)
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
            self, "Cancel session", f"End {self.sessions.currentText()} for {self.name}?\n"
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

    def set_budget(self, mode, seconds=None):
        if seconds is None:
            seconds = 7200 if mode == "Shared" else 1200
        hours, rest = divmod(seconds, 3600)
        for field, value in zip(self.duration, (hours, rest // 60, rest % 60)):
            field.setEnabled(mode != "Untimed")
            field.setValue(value)
        self.check_settings()

    def unrestricted(self):
        self.weights = self.bounds = None
        self.refresh()

    def configure(self):
        self.pause_preparation()
        dialog = Screen(self)
        if self.sender() is self.engine_button:
            dialog.tabs.setCurrentIndex(1)
        accepted = dialog.exec()
        dialog.deleteLater()
        self.refresh()
        if accepted:
            self.prepare_positions()

    def show_preparation(self):
        visible = self.sample.isHidden() and (
            self.preparation is not None or self.pages.currentIndex() in (self.HOME, self.NEW_SESSION)
        )
        self.prepare.setVisible(visible)
        self.preparation_label.setVisible(visible)

    def pause_preparation(self):
        if self.preparation:
            worker, self.preparation = self.preparation, None
            worker.stop()
            self.prepare.setText("Resume screening")
            self.preparation_label.setText("Paused. Completed positions are saved.")
            self.show_preparation()

    def prepare_positions(self):
        if self.preparation:
            self.pause_preparation()
            self.refresh()
            return
        settings = options(self.db)
        if not self.pool:
            self.preparation_label.setText("No matches. Try including early moves in New session.")
            return
        if not settings["path"] or str(self.path) == ":memory:":
            self.preparation_label.setText("Choose Stockfish in Settings or use unrestricted practice.")
            return
        if comparison_running():
            self.preparation_label.setText("A comparison is running. Try preparing again when it finishes.")
            return
        scores = screening(self.db, settings, self.name)
        batch = preparation_batch(self.pool, scores, settings.get("batch", 50))
        if not batch:
            self.preparation_label.setText("All matching positions are ready.")
            return
        self.prepare.setText("Pause screening")
        self.preparation_label.setText("Preparing positions…")
        self.preparation = EngineTask(self.path, settings, batch)
        self.show_preparation()
        self.preparation.progress.connect(self.screen_progress)
        self.preparation.finished.connect(self.screen_finished)
        self.preparation.start()

    def screen_progress(self, text):
        if self.preparation is not None and self.sender() is self.preparation:
            self.preparation_label.setText(text)

    def screen_finished(self):
        if self.preparation is not None and self.sender() is self.preparation:
            self.preparation_label.setText(self.preparation.message)
            self.preparation = None
            self.prepare.setText("Prepare more")
            self.show_preparation()
            self.refresh()

    def paste_pgn(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Add a game to local PGN")
        form = QFormLayout(dialog)
        text = QPlainTextEdit()
        text.setPlaceholderText("Paste one standard chess game here, including any PGN headers.")
        form.addRow(text)
        side = QComboBox()
        side.addItems(["White", "Black"])
        form.addRow("Train as", side)
        form.addRow(QLabel("Saved locally, separate from Chess.com games."))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Import game")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        dialog.resize(510, 360)
        while dialog.exec():
            try:
                added = import_pgn(self.db, text.toPlainText(), bool(side.currentIndex()))
            except (ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, "Cannot import PGN", str(error))
                continue
            if self.player.findText(LOCAL_PGN) < 0:
                self.player.addItem(LOCAL_PGN)
            if self.name == LOCAL_PGN:
                self.change_player()
            else:
                self.player.setCurrentText(LOCAL_PGN)
            self.remember_player()
            result = "Game added." if added else "Game already imported. Saved side unchanged."
            self.message.setText(result + " Set Skip full moves to 0 for short games.")
            if added:
                self.prepare_positions()
            break
        dialog.deleteLater()

    def refresh(self):
        self.games = self.pool = {}
        self.labels = None
        self.scores = {}
        self.source = "Random · unrestricted"
        try:
            self.dates = date_range(self.first.text().strip(), self.last.text().strip(), self.name == LOCAL_PGN)
            phases = [box.text() for box in self.phases if box.isChecked()]
            self.pool = eligible(self.db, self.name, *self.dates, self.opening.currentText(),
                                 self.skip.value(), phases, self.review.isChecked())
            self.games = self.pool
            if self.weights or self.bounds:
                self.scores = screening(self.db, options(self.db), self.name)
                self.games, labels = filter_pool(self.pool, self.scores, self.weights, self.bounds)
                self.labels = labels if self.weights else None
                total = sum(map(len, self.pool.values()))
                done = sum((game, ply) in self.scores for game, moves in self.pool.items() for ply, _ in moves)
                self.source = ("Stratified" if self.weights else "Random") + f" · screened {done}/{total}"
                if done < total:
                    self.source += " (partial)"
                if self.bounds:
                    self.source += f" · {self.bounds[0]/100:g} to {self.bounds[1]/100:g} pawns"
        except (ValueError, OverflowError, OSError):
            self.dates = None
        self.date_error.setVisible(not self.dates)
        self.sync_button.setEnabled(bool(self.name and self.name != LOCAL_PGN and self.dates))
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
                self.db.execute("INSERT OR REPLACE INTO selection VALUES (1,?)", (self.name,))
        except sqlite3.Error as error:
            QMessageBox.warning(self, "Chess ThinkTwice 64", f"Could not save player: {error}")

    def set_syncing(self, busy):
        for widget in (self.sidebar, self.dates_box, self.paste, self.sample, self.prepare,
                       self.sessions, self.resume, self.presets, self.recent, self.train,
                       self.cancel, self.pages.widget(self.NEW_SESSION), self.pages.widget(self.HISTORY)):
            widget.setEnabled(not busy)
        self.sync_button.setText("Cancel" if busy else "Sync")

    def start_sync(self):
        if self.worker:
            self.worker.requestInterruption()
            self.sync_button.setEnabled(False)
            self.message.setText("Stopping after the current request…")
            return
        self.remember_player()
        self.pause_preparation()
        self.set_syncing(True)
        self.worker = ImportThread(self.path, self.name, self.dates)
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
            self.player.addItem(self.name)
        self.player.setCurrentText(self.name)
        self.player.blockSignals(False)
        self.change_player()
        self.opening.setCurrentText(opening)
        self.message.setText(result)
        if not result.startswith(("Sync complete.", "Cancelled.")):
            self.sync_button.setText("Retry sync")
        elif self.pool and result.startswith("Sync complete."):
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
                if len(selected) < count:
                    clock = self.mode.currentText()
                    if clock != "Untimed":
                        clock += " " + clock_text(clock, self.seconds, 0, 0)
                    answer = QMessageBox.question(self, "Shorter session",
                        f"Found {len(selected)} of {count} positions from distinct games.\n"
                        f"{clock} · {self.feedback.currentText()}\n\n"
                        "Start this shorter session? Choose No to change filters.",
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                    if answer != QMessageBox.Yes:
                        return
                snapshot = dict(ranked=True, strict=self.strict.isChecked(),
                                weights=self.weights, bounds=self.bounds, engine=options(self.db),
                                dates=self.dates, opening=self.opening.currentText(), skip=self.skip.value(),
                                phases=[box.text() for box in self.phases if box.isChecked()],
                                review=self.review.isChecked(), requested_count=count)
                if self.scores:
                    snapshot["screening"] = []
                    for game, ply in selected:
                        score, category = self.scores[game, ply]
                        snapshot["screening"].append(dict(game_id=game, ply=ply, score=score, category=category))
                attempt = start_session(self.db, selected, self.mode.currentText(), self.seconds,
                                        self.feedback.currentIndex(), snapshot)
            self.open_attempt(attempt)
        except sqlite3.Error as error:
            self.message.setText(f"Could not open training: {error}")

    def open_attempt(self, attempt):
        self.pause_preparation()
        self.training = Training(self.db, attempt)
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
