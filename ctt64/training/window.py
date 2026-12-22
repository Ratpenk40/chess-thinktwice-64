import io
import json
import sqlite3
import time

import chess.pgn
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QShortcut
from PySide6.QtPrintSupport import QPrintPreviewDialog, QPrinter
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QButtonGroup, QCheckBox, QComboBox, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox,
    QTreeWidget, QVBoxLayout, QWidget,
)

from ctt64.analysis.engine import EngineTask, options
from ctt64.analysis.metrics import time_text
from ctt64.analysis.review import compare
from ctt64.library.sessions import clock_text, encounter_text, position_key
from ctt64.library.sync import player_preferences, save_preferences
from ctt64.ui.appearance import board_svg
from ctt64.ui.board import MoveBoard
from .branches import branch_destination, draw_branches
from .candidate import Candidate
from .decision import blank, context, game_heading, load, play, position, save, submit_exam, validate
from .worksheet import draw_exam


def position_label(number, answers):
    state = "Blank" if all(blank(card) for card in answers) else "Answered"
    return f"Position {number} · {state}"


class Training(QWidget):
    closed = Signal()
    navigate = Signal(int)
    practice_again = Signal()

    def __init__(self, db, attempt, *, sample=False):
        super().__init__()
        self.sample = sample
        self.db = db
        self.attempt = attempt
        self.background = None
        candidates, self.elapsed, status = load(db, attempt)
        self.current = position(db, attempt)
        self.side = "White" if self.current.turn else "Black"
        self.player, session, self.mode, self.seconds, self.delayed, game_id, self.paper, settings = db.execute("""
            SELECT player, session_id, mode, seconds, delayed, game_id, paper, settings
            FROM games JOIN attempts ON games.id=attempts.game_id JOIN sessions ON sessions.id=session_id
            WHERE attempts.id=?
        """, (attempt,)).fetchone()
        rows = db.execute("SELECT id, coalesce(thinking_seconds, 0), status, candidates "
                          "FROM timed_attempts WHERE session_id=? ORDER BY id",
                          (session,)).fetchall()
        self.attempts = [row[0] for row in rows]
        self.index = self.attempts.index(attempt)
        settings = json.loads(settings or "{}")
        self.ranked = settings.get("ranked", False)
        self.strict = settings.get("strict", False)
        self.exam = self.delayed == 2
        self.quick = status == "draft" and len(rows) == 1 and self.mode == "Untimed" and not self.delayed
        self.prior = sum(row[1] for row in rows[:self.index])
        if self.exam:
            self.prior += sum(row[1] for row in rows[self.index + 1:])
        self.other_drafts = any(row[0] != attempt and row[2] == "draft" for row in rows)
        if self.delayed and status != "draft" and self.other_drafts:
            raise ValueError("Review unlocks after the session.")
        self.setWindowTitle(f"Chess ThinkTwice 64 · Session {session}")
        self.setStyleSheet("""
            QGroupBox { border: 1px solid palette(button); border-radius: 8px;
                        margin-top: 10px; padding-top: 12px; font-weight: bold; }
            QGroupBox::title { subcontrol-origin: margin; left: 12px; color: palette(link); }
            QLineEdit, QComboBox { min-height: 29px; padding-left: 4px; }
            QPushButton { background: palette(button); border-radius: 5px; padding: 7px 8px; }
            QPushButton:checked, QPushButton#primary { background: palette(highlight);
                color: palette(highlighted-text); font-weight: bold; }
            QPushButton:focus { border: 1px solid palette(link); padding: 6px 7px; }
            QScrollArea { border: none; }
            QLabel#clock { font-size: 15px; font-weight: bold; }
            QLabel#heading { color: palette(link); font-weight: bold; }
        """)
        frame = QVBoxLayout(self)
        frame.setContentsMargins(0, 0, 0, 0)
        viewport = QScrollArea()
        viewport.setWidgetResizable(True)
        frame.addWidget(viewport)
        content = QWidget()
        viewport.setWidget(content)
        self.panes = QHBoxLayout(content)
        self.panes.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(6)
        self.panes.addLayout(left)
        matchup = QLabel(game_heading(db, attempt))
        matchup.setWordWrap(True)
        left.addWidget(matchup)
        left.addWidget(QLabel(encounter_text(db, self.player, session, self.current)))
        self.clock = QLabel(objectName="clock")
        self.clock.setWordWrap(True)
        left.addWidget(self.clock)
        self.board = MoveBoard(self.current)
        self.board.played.connect(self.record_move)
        self.recording = None
        left.addWidget(self.board, alignment=Qt.AlignHCenter)
        self.undo = QPushButton("Undo last move")
        QShortcut("Alt+Backspace", self.undo, activated=self.undo.click)
        self.undo.setToolTip("Undo the last recorded move (Alt+Backspace)")
        self.undo.clicked.connect(self.undo_move)
        self.undo.hide()
        left.addWidget(self.undo)
        self.history = QComboBox()
        self.history.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for count in range(4):
            self.history.addItem(f"{count}  ·  {context(self.current, count)}")
        self.history.setCurrentIndex(2)
        left.addWidget(self.history)
        self.review = QVBoxLayout()
        left.addLayout(self.review)
        left.addStretch()

        right = QVBoxLayout()
        right.setSpacing(10)
        self.panes.addLayout(right, 1)
        self.heading = QLabel(objectName="heading")
        self.heading.setWordWrap(True)
        right.addWidget(self.heading)
        self.branches = QPushButton("Show as branches", checkable=True)
        self.branches.setToolTip("Switch answer view (Ctrl+B)")
        QShortcut("Ctrl+B", self.branches, activated=self.branches.click)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(5)
        toolbar.addWidget(self.branches)
        toolbar.addStretch()
        right.addLayout(toolbar)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["My variations", "Reasons and comments"])
        self.tree.setColumnWidth(0, 215)
        self.tree.setIndentation(16)
        self.tree.setMinimumHeight(180)
        self.tree.setStyleSheet("QTreeWidget::item { padding: 4px; }")
        self.tree.hide()
        right.addWidget(self.tree)
        self.editor = QScrollArea()
        self.editor.setWidgetResizable(True)
        self.editor.setMinimumSize(320, 164)
        form = QWidget()
        self.editor.setWidget(form)
        right.addWidget(self.editor)
        self.rows = QVBoxLayout(form)
        self.rows.addStretch()
        self.selection = QButtonGroup(self)
        self.cards = []
        for data in candidates or [{}]:
            self.add_candidate(data)
        self.active_card = self.cards[0]
        self.branches.toggled.connect(self.change_view)
        self.tree.itemClicked.connect(self.visit_branch)
        self.tree.itemActivated.connect(self.visit_branch)

        self.message = QLabel()
        self.board.error.connect(self.message.setText)
        self.message.setWordWrap(True)
        right.addWidget(self.message)
        self.actions = QHBoxLayout()
        right.addLayout(self.actions)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.persist)
        self.update_clock(self.elapsed)
        if status == "draft":
            QShortcut(Qt.Key_Escape, self, activated=self.stop_recording)
            if not self.strict:
                QShortcut("Ctrl+R", self, activated=self.toggle_recording)
            self.branches.setChecked(player_preferences(db, self.player)["branches"])
            if not sample:
                leave = QPushButton("Save and exit")
                leave.clicked.connect(self.close)
                leave.setToolTip("Save and exit (Ctrl+S)")
                QShortcut("Ctrl+S", leave, activated=leave.click)
                toolbar.addWidget(leave)
            with db:
                db.execute("""UPDATE attempts SET first_seen_utc=datetime('now')
                              WHERE id=? AND status='draft' AND first_seen_utc IS NULL""", (attempt,))
                if self.exam:
                    db.execute("UPDATE sessions SET current_attempt=? WHERE id=?", (attempt, session))
            self.heading.setText("Type moves in SAN or click Record to play a line on the board.")
            add = QPushButton("Add candidate")
            add.setToolTip("Add candidate (Ctrl+N)")
            QShortcut("Ctrl+N", add, activated=add.click)
            add.clicked.connect(lambda: self.add_candidate({}))
            toolbar.insertWidget(1, add)
            actions = []
            if self.exam:
                print_button = QPushButton("Print exam…")
                print_button.clicked.connect(self.print_exam)
                left.addWidget(print_button)
                self.timing = QComboBox()
                self.timing.addItems(["Live clock", "Enter times from paper"])
                self.timing.setCurrentIndex(self.paper)
                self.timing.activated.connect(self.change_timing)
                timing = QHBoxLayout()
                timing.addWidget(QLabel("Exam timing"))
                timing.addWidget(self.timing)
                left.addLayout(timing)
                if self.paper:
                    fields = QHBoxLayout()
                    fields.addWidget(QLabel("Time on this position"))
                    self.minutes = QSpinBox()
                    self.minutes.setRange(0, 999999)
                    self.minutes.setSuffix(" min")
                    self.paper_seconds = QSpinBox()
                    self.paper_seconds.setRange(0, 59)
                    self.paper_seconds.setSuffix(" sec")
                    minutes, seconds = divmod(self.elapsed or 0, 60)
                    self.minutes.setValue(minutes)
                    self.paper_seconds.setValue(seconds)
                    fields.addWidget(self.minutes)
                    fields.addWidget(self.paper_seconds)
                    left.addLayout(fields)
                    left.addWidget(QLabel("Clock paused for all positions. Zero means time unknown."))
                previous = QPushButton("Previous")
                previous.setToolTip("Previous position (Alt+Left)")
                QShortcut("Alt+Left", previous, activated=previous.click)
                previous.setEnabled(self.index > 0)
                previous.clicked.connect(lambda: self.go_to(self.index - 1))
                self.actions.addWidget(previous)
                self.picker = QComboBox()
                self.picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                for number, row in enumerate(rows, 1):
                    self.picker.addItem(position_label(number, json.loads(row[3])))
                self.picker.setCurrentIndex(self.index)
                self.picker.activated.connect(self.go_to)
                self.actions.addWidget(self.picker, 1)
                following = QPushButton("Next")
                following.setToolTip("Next position (Alt+Right)")
                QShortcut("Alt+Right", following, activated=following.click)
                following.setEnabled(self.index + 1 < len(rows))
                following.clicked.connect(lambda: self.go_to(self.index + 1))
                self.actions.addWidget(following)
                actions.append(("Finish exam", self.finish_exam))
                self.message.setText("All answers remain editable. Leave a position blank to skip it.")
            else:
                actions.extend([("Skip", lambda: self.persist("skipped")),
                                ("Submit", lambda: self.persist("submitted"))])
            for label, callback in actions:
                button = QPushButton(label)
                if label in ("Submit", "Finish exam"):
                    button.setObjectName("primary")
                button.clicked.connect(callback)
                self.actions.addWidget(button)
            self.started = time.monotonic()
            self.timer.start(1000)
            self.settings = options(db)
            self.filename = db.execute("PRAGMA database_list").fetchone()[2]
            self.target = (game_id, self.current.ply())
            self.prepared_moves = None
            self.precompute(candidates)
            if self.strict:
                self.heading.setText("Strict calculation · Enter moves in SAN. The board stays fixed.")
            elif self.ranked and all(blank(card) for card in candidates):
                self.begin_recording(self.cards[0], 0, self.current.copy())
        else:
            self.show_summary(status)
        available = self.screen().availableGeometry()
        self.resize(min(940, available.width()), min(700, available.height() - 60))

    def resizeEvent(self, event):
        # Leave room for the clock and editor. Narrow windows scroll vertically.
        narrow = self.width() < 640
        self.panes.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)
        if narrow:
            side = max(240, min(380, self.width() - 36, self.height() - 180))
        else:
            target = max(440, self.width() - 500)
            side = max(240, min(640, target, self.width() - 360, self.height() - (260 if self.exam else 180)))
        self.board.setFixedSize(side, side)
        super().resizeEvent(event)

    def change_view(self, enabled):
        self.branches.setText("Written lines" if enabled else "Show as branches")
        self.tree.setVisible(enabled)
        self.refresh_tree()
        if enabled:
            self.tree.setFocus()
        else:
            self.active_card.move.setFocus()
        try:
            save_preferences(self.db, self.player, branches=enabled)
        except sqlite3.Error as error:
            self.message.setText(f"Could not save view preference: {error}")

    def refresh_tree(self):
        if self.recording:
            self.show_recording_target()
        if self.exam and self.timer.isActive():
            answers = [card.answer() for card in self.cards]
            self.picker.setItemText(self.index, position_label(self.index + 1, answers))
        for card in self.cards:
            card.setVisible(not self.branches.isChecked() or card is self.active_card)
        if self.branches.isChecked():
            draw_branches(self.tree, self.current, self.cards, self.active_card, self.board.position)

    def visit_branch(self, node, column):
        if self.recording:
            self.stop_recording()
        self.active_card = node.card
        if not self.strict and node.path:
            board = self.current.copy()
            for move in node.path:
                board.push(move)
            self.begin_recording(node.card, node.row, board, exploring=True)
        self.refresh_tree()

    def precompute(self, candidates):
        if not self.filename or not self.settings["path"] or not self.settings.get("precompute", True):
            return
        if self.background and self.background.isRunning():
            return
        # Draft autosaves also include clock ticks and comments. Only moves affect searches.
        moves = [(card["move"].strip(), [text.split() for text, _ in card["lines"] if text.strip()])
                 for card in candidates if card["move"].strip()]
        if moves == self.prepared_moves or (not moves and self.prepared_moves is not None):
            return
        if moves:
            try:
                validate(self.current, candidates, ranked=self.ranked)
            except ValueError:
                if self.prepared_moves is not None:
                    return
                moves = []
        self.prepared_moves = moves
        self.background = EngineTask(self.filename, self.settings, [self.target],
                                     draft=candidates if moves else [])
        self.background.start()

    def add_candidate(self, data):
        if self.ranked and len(self.cards) >= 5:
            self.message.setText("Up to 5 candidates. Edit an existing move.")
            return
        card = Candidate(len(self.cards) + 1, data, self.strict, self.ranked)
        card.warning.connect(lambda message: self.message.setText(message))
        card.record.connect(self.record_line)
        card.reorder.connect(self.rank_candidate)
        self.selection.addButton(card.final)
        self.rows.insertWidget(len(self.cards), card)
        self.cards.append(card)
        self.active_card = card
        card.edited.connect(self.refresh_tree)
        card.typing.connect(self.stop_recording)
        if self.ranked:
            self.update_ranks()
        if self.isVisible():
            if self.recording:
                self.stop_recording()
                self.begin_recording(card, 0, self.current.copy())
            self.refresh_tree()
            card.move.setFocus()
            QTimer.singleShot(0, self.editor, lambda: self.editor.ensureWidgetVisible(card.move))

    def rank_candidate(self, delta):
        card = self.sender()
        index = self.cards.index(card)
        self.cards.insert(index + delta, self.cards.pop(index))
        self.rows.insertWidget(index + delta, card)
        self.update_ranks()
        self.refresh_tree()

    def update_ranks(self):
        self.cards[0].final.setChecked(True)
        for index, card in enumerate(self.cards):
            card.setTitle("1 · Final decision" if not index else f"{index + 1} · Candidate")
            card.rank_controls.itemAt(1).widget().setEnabled(index > 0)
            card.rank_controls.itemAt(2).widget().setEnabled(index < len(self.cards) - 1)

    def toggle_recording(self):
        if not self.timer.isActive() or self.strict:
            return
        if self.recording:
            self.stop_recording()
            return
        focus = self.focusWidget()
        card = next((item for item in self.cards if item.isAncestorOf(focus)), self.active_card)
        for row, fields in enumerate(card.lines):
            if focus in fields or focus is card.records[row]:
                card.records[row].click()
                return
        if card.records:
            card.records[0].click()

    def record_line(self, line, button):
        if self.strict:
            return
        if self.recording:
            previous = self.recording[1]
            self.stop_recording()
            if previous is line:
                return
        move = self.sender().move
        board = self.current.copy()
        try:
            if move.text().strip():
                play(board, move.text().strip(), "Candidate")
            elif line.text().strip():
                raise ValueError("Enter a candidate before continuing this line.")
            for number, token in enumerate(line.text().split(), 1):
                play(board, token, f"Reply line, move {number}")
        except ValueError as error:
            self.message.setText(str(error))
            return
        card = self.sender()
        self.begin_recording(card, card.records.index(button), board)

    def begin_recording(self, card, row, board, exploring=False):
        if self.recording:
            self.recording[2].setText("Record")
            self.recording[1].setReadOnly(False)
        self.active_card = card
        self.exploring = exploring
        move, line, button = card.move, card.lines[row][0], card.records[row]
        self.recording = move, line, button
        self.previous_text = []
        move.setReadOnly(not self.ranked)
        line.setReadOnly(not self.ranked)
        button.setText("Done")
        self.undo.show()
        self.board.show_position(board)
        self.update_recording()

    def record_move(self, san):
        if self.ranked and self.board.position.ply() - self.current.ply() > 10:
            self.board.position.pop()
            self.board.show_position(self.board.position)
            self.message.setText("Limit of 10 plies including the candidate. Undo or choose Done.")
            return
        if self.exploring:
            card = self.active_card
            board = self.board.position
            first, *path = board.move_stack[self.current.ply():]
            after = self.current.copy()
            after.push(first)
            row, text = branch_destination(after, tuple(path), card.answer()["lines"])
            if row == len(card.lines):
                card.add_line()
                if row == len(card.lines):
                    board.pop()
                    self.board.show_position(board)
                    return
            self.begin_recording(card, row, board, exploring=text is None)
            if text is None:
                self.refresh_tree()
                return
            field = card.lines[row][0]
        else:
            move, line, _ = self.recording
            field = line if move.text().strip() else move
            text = field.text()
            text += (" " if text and not text[-1].isspace() else "") + san
        self.previous_text.append((field, field.text()))
        field.setText(text)
        self.update_recording()

    def update_recording(self):
        self.undo.setEnabled(bool(self.previous_text))
        self.message.clear()
        self.side = "White" if self.board.position.turn else "Black"
        if self.recording:
            self.show_recording_target()
        self.update_clock(self.thinking_time())

    def show_recording_target(self):
        row = self.active_card.records.index(self.recording[2])
        number = self.cards.index(self.active_card) + 1
        self.heading.setText(f"Recording · Candidate {number}, line {row + 1} · Done resets the board")

    def undo_move(self):
        field, text = self.previous_text.pop()
        field.setText(text)
        self.board.position.pop()
        if not self.previous_text and self.board.position.ply() > self.current.ply():
            self.exploring = True
        self.board.show_position(self.board.position)
        self.update_recording()
        self.refresh_tree()

    def stop_recording(self):
        if not self.recording:
            return
        move, line, button = self.recording
        self.recording = None
        move.setReadOnly(False)
        line.setReadOnly(False)
        button.setText("Record")
        self.undo.hide()
        self.heading.setText("Type moves in SAN or click Record to play a line on the board.")
        self.board.show_position(self.current)
        self.update_recording()

    def update_clock(self, seconds):
        clock = clock_text(self.mode, self.seconds, self.prior, seconds or 0)
        self.clock.setText(f"Position {self.index + 1} of {len(self.attempts)}   ·   "
                           f"{self.side} to move   ·   {self.mode} {clock}")
        if self.paper:
            self.clock.setText(self.clock.text() + "\nPaper time on this position   " +
                               (time_text(seconds) if seconds else "—"))

    def thinking_time(self):
        if self.paper:
            return self.minutes.value() * 60 + self.paper_seconds.value()
        return self.elapsed + (time.monotonic() - self.started)

    def persist(self, status="draft", closing=False):
        if not self.timer.isActive():
            return False
        elapsed = self.thinking_time()
        self.update_clock(elapsed)
        try:
            candidates = [card.answer() for card in self.cards]
            saved = save(self.db, self.attempt, candidates, elapsed, status, paper=self.paper)
        except (ValueError, sqlite3.Error) as error:
            self.message.setText(f"Could not save: {error}")
            return False
        if not saved or closing or status != "draft":
            self.timer.stop()
            if self.background:
                self.background.stop()
                self.background = None
        if not saved:
            self.message.setText("Session changed in another window. Reopen to see the saved answer.")
        elif status != "draft":
            if self.recording:
                self.stop_recording()
                self.update_clock(elapsed)
            self.elapsed = elapsed
            if self.delayed and self.index + 1 < len(self.attempts):
                self.go_to(self.index + 1)
            else:
                self.show_summary(status)
        elif not closing:
            self.precompute(candidates)
        return saved

    def go_to(self, index):
        if self.isVisible() and index != self.index:
            if self.timer.isActive():
                if not self.exam:
                    return
                if not self.persist(closing=True):
                    self.picker.setCurrentIndex(self.index)
                    return
            self.open_position(self.attempts[index])

    def open_position(self, attempt):
        self.timer.stop()
        if self.background:
            self.background.stop()
        self.hide()
        self.navigate.emit(attempt)
        self.deleteLater()

    def change_timing(self, paper):
        if paper == self.paper or not self.persist():
            self.timing.setCurrentIndex(self.paper)
            return
        try:
            with self.db:
                self.db.execute("""
                    UPDATE sessions SET paper=? WHERE id=(
                        SELECT session_id FROM attempts WHERE id=? AND status='draft')
                """, (paper, self.attempt))
        except sqlite3.Error as error:
            self.timing.setCurrentIndex(self.paper)
            self.message.setText(f"Could not change timing: {error}")
            return
        self.open_position(self.attempt)

    def print_exam(self):
        if not self.persist():
            return

        def render(device):
            try:
                draw_exam(device, self.db, self.attempts, self.history.currentIndex())
            except (OSError, sqlite3.Error) as error:
                QMessageBox.warning(preview, "Cannot print exam", str(error))

        printer = QPrinter(QPrinter.HighResolution)
        printer.setDocName("Chess ThinkTwice 64 - Exam")
        preview = QPrintPreviewDialog(printer, self)
        preview.setWindowTitle("Print exam")
        preview.paintRequested.connect(render)
        preview.exec()
        preview.deleteLater()

    def finish_exam(self):
        if not self.persist():
            return

        def confirm(submitted, skipped, total_seconds, missing):
            timing = ""
            if self.paper:
                timing = f"\nPaper time entered: {time_text(total_seconds)}."
                if missing:
                    timing += f" Answers without a time: {missing}."
            return QMessageBox.question(
                self, "Finish exam", f"Submit {submitted} answers and skip {skipped} "
                f"blank positions?{timing}\nThis will lock the whole exam.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

        try:
            submitted = submit_exam(self.db, self.attempts, confirm)
        except ValueError as error:
            self.message.setText(str(error))
            return
        except sqlite3.Error as error:
            self.message.setText(f"Could not finish exam: {error}")
            return
        if submitted:
            self.open_position(self.attempt)

    def show_summary(self, status):
        self.branches.blockSignals(True)
        self.branches.setChecked(False)
        self.branches.hide()
        self.tree.hide()
        self.refresh_tree()
        self.heading.setText(f"Overview · {status.capitalize()} · Read-only summary")
        self.message.clear()
        for field in self.findChildren(QLineEdit):
            field.setReadOnly(True)
        for button in self.selection.buttons():
            button.setEnabled(False)
        for button in self.findChildren(QPushButton):
            button.hide()
        if len(self.attempts) > 1 and not self.other_drafts:
            positions = QComboBox()
            for number in range(1, len(self.attempts) + 1):
                positions.addItem(f"Review position {number}")
            positions.setCurrentIndex(self.index)
            positions.activated.connect(self.go_to)
            self.actions.addWidget(positions)
        if status == "cancelled":
            return
        self.history.hide()
        pgn, settings, game_id = self.db.execute("""
            SELECT pgn, settings, game_id FROM games JOIN attempts ON game_id=games.id
            JOIN sessions ON sessions.id=session_id WHERE attempts.id=?
        """, (self.attempt,)).fetchone()
        game = chess.pgn.read_game(io.StringIO(pgn))
        moves = list(game.mainline_moves())
        played = self.current.variation_san([moves[self.current.ply()]])
        result = f"Played {played}   ·   Result {game.headers['Result']}"
        for item in json.loads(settings or "{}").get("screening", []):
            if item["game_id"] == game_id and item["ply"] == self.current.ply():
                result += f"   ·   Screening: {item['category']}"
                break
        self.review.addWidget(QLabel(result))
        replay = QComboBox()
        replay.addItem("Starting position")
        board = game.board()
        for move in moves:
            replay.addItem(board.variation_san([move]))
            board.push(move)
        replay.setCurrentIndex(self.current.ply())
        replay.setItemText(self.current.ply(), replay.currentText() + " (decision)")
        self.displayed = self.current

        def show_ply(ply):
            self.displayed = game.board()
            for move in moves[:ply]:
                self.displayed.push(move)
            self.board.load(board_svg(self.displayed, self.current.turn))
            self.side = "White" if self.displayed.turn else "Black"
            self.update_clock(self.elapsed)

        replay.currentIndexChanged.connect(show_ply)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Original game"))
        controls.addWidget(replay)
        copy_fen = QPushButton("Copy FEN")
        copy_fen.clicked.connect(lambda: QApplication.clipboard().setText(self.displayed.fen()))
        controls.addWidget(copy_fen)
        copy_pgn = QPushButton("Copy game PGN")
        copy_pgn.clicked.connect(lambda: QApplication.clipboard().setText(pgn))
        controls.addWidget(copy_pgn)
        self.review.addLayout(controls)

        if self.sample:
            self.review.addWidget(QLabel("This sample is discarded when you leave."))
            back = QPushButton("Back to Home")
            back.clicked.connect(self.close)
            self.actions.addWidget(back)
            return

        flags = QHBoxLayout()
        flags.addWidget(QLabel("Decision flags"))
        self.key = position_key(self.current)
        marked = {row[0] for row in self.db.execute(
            "SELECT flag FROM flags WHERE player=? AND position_key=?", (self.player, self.key))}
        for name in ("Favourite", "Review later", "Mastered", "Exclude"):
            box = QCheckBox(name)
            box.setChecked(name in marked)
            box.toggled.connect(self.change_flag)
            flags.addWidget(box)
        self.review.addLayout(flags)

        analysis = QPushButton("Compare with Stockfish", objectName="primary")
        analysis.clicked.connect(lambda: compare(self, self.db, self.attempt))
        self.actions.addWidget(analysis)
        if self.quick:
            again = QPushButton("Practice again")
            again.clicked.connect(self.practice_again.emit)
            self.actions.addWidget(again)
        if self.index + 1 < len(self.attempts):
            next_button = QPushButton("Next position")
            next_button.clicked.connect(lambda: self.go_to(self.index + 1))
            self.actions.addWidget(next_button)

    def change_flag(self, checked):
        box = self.sender()
        try:
            with self.db:
                query = ("INSERT OR IGNORE INTO flags VALUES (?,?,?)" if checked else
                         "DELETE FROM flags WHERE player=? AND position_key=? AND flag=?")
                self.db.execute(query, (self.player, self.key, box.text()))
        except sqlite3.Error as error:
            box.blockSignals(True)
            box.setChecked(not checked)
            box.blockSignals(False)
            self.message.setText(f"Could not update flag: {error}")

    def closeEvent(self, event):
        if self.timer.isActive() and not self.persist(closing=True):
            event.ignore()
            return
        self.timer.stop()
        self.closed.emit()
