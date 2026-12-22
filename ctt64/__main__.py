import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import QStandardPaths, QThread, Signal
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .appearance import apply_theme
from .engine import options, screening
from .review import history
from .screen import DEFAULT_BOUNDS, Screen, filter_pool
from .sessions import CATEGORIES, LOCAL_PGN, MODES, PHASES, draw, eligible, start_session
from .sync import import_pgn, initialize, sync
from .training import Training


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
    HOME, NEW_SESSION, HISTORY = range(3)

    def __init__(self, db, path):
        super().__init__()
        self.db = db
        self.path = path
        self.worker = None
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
        menu.setContentsMargins(18, 24, 18, 24)
        menu.addWidget(QLabel("ThinkTwice 64", objectName="brand"))
        menu.addSpacing(24)
        menu.addWidget(QLabel("Player"))
        self.player = QComboBox()
        self.player.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.player.setMinimumContentsLength(19)
        self.player.setEditable(True)
        self.player.setCompleter(None)
        self.player.setInsertPolicy(QComboBox.NoInsert)
        self.player.lineEdit().setPlaceholderText("Chess.com username")
        players = db.execute("SELECT DISTINCT player FROM games ORDER BY player")
        self.player.addItems([row[0] for row in players])
        selected = db.execute("SELECT player FROM selection").fetchone()
        if selected:
            self.player.setCurrentText(selected[0])
        menu.addWidget(self.player)
        menu.addSpacing(20)
        self.navigation = QButtonGroup(self)
        self.pages = QStackedWidget()
        for name in ("Home", "New session", "History"):
            button = QPushButton(name, checkable=True)
            menu.addWidget(button)
            self.navigation.addButton(button, self.pages.addWidget(QWidget()))
        self.navigation.button(self.HOME).setChecked(True)
        self.navigation.idClicked.connect(self.pages.setCurrentIndex)
        menu.addStretch()
        settings_button = QPushButton("Settings")
        settings_button.clicked.connect(self.configure)
        menu.addWidget(settings_button)
        self.dark_mode = QCheckBox("Dark mode")
        menu.addWidget(self.dark_mode)
        self.dark_mode.toggled.connect(self.set_theme)

        layout = QVBoxLayout()
        layout.setContentsMargins(24, 22, 30, 22)
        root.addLayout(layout, 1)
        self.heading = QLabel("Home", objectName="heading")
        layout.addWidget(self.heading)
        self.library = QLabel()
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
        home = QVBoxLayout(self.pages.widget(self.HOME))
        home.setContentsMargins(0, 8, 0, 0)
        source = QHBoxLayout()
        self.sync_button = QPushButton("Sync")
        self.sync_button.clicked.connect(self.start_sync)
        self.paste = QPushButton("Paste PGN…")
        self.paste.clicked.connect(self.paste_pgn)
        source.addWidget(self.sync_button)
        source.addWidget(self.paste)
        home.addLayout(source)
        home.addSpacing(18)
        self.continue_label = QLabel("Continue training", objectName="section")
        home.addWidget(self.continue_label)
        self.draft = None
        self.sessions = QComboBox()
        self.sessions.currentIndexChanged.connect(self.select_session)
        home.addWidget(self.sessions)
        actions = QHBoxLayout()
        home.addLayout(actions)
        self.resume = QPushButton("Resume session", objectName="primary")
        self.resume.clicked.connect(self.start_training)
        self.cancel = QPushButton("Cancel session")
        self.cancel.clicked.connect(self.cancel_session)
        actions.addWidget(self.resume)
        actions.addWidget(self.cancel)
        self.create = QPushButton("Set up a session", objectName="primary")
        self.create.clicked.connect(self.navigation.button(self.NEW_SESSION).click)
        home.addWidget(self.create)
        home.addStretch()

        session = QVBoxLayout(self.pages.widget(self.NEW_SESSION))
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
        form.addRow("Skip full moves", self.skip)
        form.addRow(QLabel("Set skip to 0 to include early opening moves."))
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
        form.addRow(self.engine_button)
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
        self.mode.currentTextChanged.connect(self.set_budget)
        for field in [self.size_input, *self.duration]:
            field.valueChanged.connect(self.check_settings)
        self.count = QLabel()
        self.count.setWordWrap(True)
        session.addWidget(self.count)
        self.train = QPushButton("Train", objectName="primary")
        self.train.clicked.connect(self.start_training)
        session.addWidget(self.train)
        session.addStretch()

        past = QVBoxLayout(self.pages.widget(self.HISTORY))
        past.setContentsMargins(0, 8, 0, 0)
        self.history = QComboBox()
        past.addWidget(self.history)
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
        self.pages.currentChanged.connect(self.change_page)
        self.player.currentTextChanged.connect(self.change_player)
        self.first.textChanged.connect(self.refresh)
        self.last.textChanged.connect(self.refresh)
        self.opening.currentTextChanged.connect(self.refresh)
        self.skip.valueChanged.connect(self.refresh)
        self.change_player()

    def change_page(self, page):
        self.heading.setText(self.navigation.button(page).text())
        self.message.clear()
        self.dates_box.setVisible(page != self.HISTORY)
        if page == self.NEW_SESSION:
            self.sessions.setCurrentIndex(self.sessions.count() - 1)
        elif page == self.HOME and not self.draft:
            self.sessions.setCurrentIndex(0)

    def change_player(self):
        self.name = self.player.currentText().strip().casefold()
        self.message.clear()
        preference = self.db.execute("SELECT dark_mode FROM player_preferences WHERE player=?",
                                     (self.name,)).fetchone()
        dark = bool(preference[0]) if preference else True
        if not self.styleSheet() or self.dark_mode.isChecked() != dark:
            self.set_theme(dark, save=False)
        self.opening.blockSignals(True)
        self.opening.clear()
        self.opening.addItem("")
        for row in self.db.execute("SELECT DISTINCT opening FROM games WHERE player=? ORDER BY opening",
                                   (self.name,)):
            self.opening.addItem(row[0])
        self.opening.blockSignals(False)
        self.update_attempt()

    def set_theme(self, dark, save=True):
        if save:
            try:
                with self.db:
                    self.db.execute("""
                        INSERT INTO player_preferences(player, dark_mode) VALUES (?, ?)
                        ON CONFLICT(player) DO UPDATE SET dark_mode=excluded.dark_mode
                    """, (self.name, dark))
            except sqlite3.Error as error:
                self.message.setText(f"Could not save appearance: {error}")
        self.dark_mode.blockSignals(True)
        self.dark_mode.setChecked(dark)
        self.dark_mode.blockSignals(False)
        apply_theme(self, dark)

    def update_attempt(self, preferred_first=None):
        self.history.clear()
        self.sessions.blockSignals(True)
        self.sessions.clear()
        selected = 0
        for session, date, count, mode, seconds, delayed, paper, first, draft, cancelled in self.db.execute("""
            SELECT sessions.id, started, count, mode, seconds, delayed, paper, min(attempts.id),
                   coalesce(max(CASE WHEN status='draft' AND attempts.id=current_attempt THEN attempts.id END),
                            min(CASE WHEN status='draft' THEN attempts.id END)), max(status='cancelled')
            FROM sessions JOIN attempts ON session_id=sessions.id JOIN games ON games.id=game_id
            WHERE player=? GROUP BY sessions.id ORDER BY sessions.id DESC
        """, (self.name,)):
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
                self.history.addItem(f"History · {label} · {state}", first)
        self.sessions.addItem("New session")
        if self.pages.currentIndex() == self.NEW_SESSION:
            selected = self.sessions.count() - 1
        self.sessions.setCurrentIndex(selected)
        self.sessions.blockSignals(False)
        games, = self.db.execute("SELECT count(*) FROM games WHERE player=?", (self.name,)).fetchone()
        drafts = self.sessions.count() - 1
        self.library.setText(f"Games  {games}     ·     Drafts  {drafts}     ·     Past sessions  {self.history.count()}"
                             if games else "Enter a Chess.com username to sync games or paste a PGN on Home.")
        self.continue_label.setVisible(bool(drafts))
        self.sessions.setVisible(bool(drafts))
        self.empty_history.setVisible(not self.history.count())
        self.history.setVisible(bool(self.history.count()))
        self.latest.setEnabled(bool(self.history.count()))
        self.summary.setEnabled(self.latest.isEnabled())
        self.refresh()
        self.select_session()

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
        self.create.setVisible(not self.draft)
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

    def configure(self):
        dialog = Screen(self)
        dialog.exec()
        dialog.deleteLater()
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
        elif self.pool and not self.games and (self.weights or self.bounds):
            self.count.setText(self.source + "\nOpen Stockfish and selection to screen positions or adjust filters.")
        else:
            self.count.setText(self.source + "\n" + (f"{len(self.games)} eligible games" if self.games else
                               "No eligible games. Sync, screen or adjust the filters."))

    def remember_player(self):
        try:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO selection VALUES (1,?)", (self.name,))
        except sqlite3.Error as error:
            QMessageBox.warning(self, "Chess ThinkTwice 64", f"Could not save player: {error}")

    def set_syncing(self, busy):
        for widget in (self.sidebar, self.dates_box, self.paste, self.sessions, self.resume, self.create,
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

    def start_training(self, latest=False):
        self.remember_player()
        try:
            if latest:
                attempt = self.history.currentData()
            elif self.draft:
                attempt = self.draft
            else:
                count = self.size_input.value()
                selected = draw(self.games, count, labels=self.labels, weights=self.weights)
                if len(selected) < count:
                    answer = QMessageBox.question(self, "Shorter session",
                        f"Found {len(selected)} distinct positions from different games. "
                        "Start with these? Choose No to change filters.",
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                    if answer != QMessageBox.Yes:
                        return
                snapshot = dict(weights=self.weights, bounds=self.bounds, engine=options(self.db),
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
        self.training = Training(self.db, attempt)
        self.training.closed.connect(self.return_home)
        self.training.navigate.connect(self.open_attempt)
        self.training.show()
        self.hide()

    def return_home(self):
        if self.pages.currentIndex() == self.NEW_SESSION:
            self.navigation.button(self.HOME).click()
        self.update_attempt(self.training.attempts[0])
        self.show()

    def closeEvent(self, event):
        if self.worker:
            self.closing = True
            self.start_sync()
            event.ignore()
        elif self.name:
            self.remember_player()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("ctt64")
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "ctt64.db"
        db = sqlite3.connect(path)
        initialize(db)
        window = Home(db, path)
    except (OSError, sqlite3.Error) as error:
        QMessageBox.critical(None, "Chess ThinkTwice 64", f"Cannot open data in {folder}: {error}")
        sys.exit(1)
    window.show()
    app.exec()
    db.close()
