import io
import json
import sqlite3
import time
from datetime import date

import chess.pgn
import chess.svg
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QRadioButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from .board import MoveBoard
from .decision import blank, context, load, play, position, save, validate
from .engine import EngineTask, options
from .review import compare
from .sessions import clock_text, position_key


class Candidate(QGroupBox):
    record = Signal(object, object)

    def __init__(self, number, data):
        super().__init__(f"Candidate {number}")
        layout = QVBoxLayout(self)
        self.grid = QGridLayout()
        layout.addLayout(self.grid)
        self.final = QRadioButton("Final decision")
        self.final.setChecked(data.get("final", number == 1))
        self.grid.addWidget(self.final, 0, 0, 1, 2)
        self.move = QLineEdit(data.get("move", ""), placeholderText="Move (SAN)")
        self.reason = QLineEdit(data.get("reason", ""), placeholderText="Reason")
        self.grid.addWidget(self.move, 1, 0)
        self.grid.addWidget(self.reason, 1, 1)
        self.lines = []
        for line in data.get("lines", [("", "")]):
            self.add_line(*line)
        more = QPushButton("Add reply")
        more.clicked.connect(lambda: self.add_line())
        layout.addWidget(more)

    def add_line(self, moves="", comment=""):
        row = len(self.lines) + 2
        line = QLineEdit(moves, placeholderText="Reply and continuation")
        note = QLineEdit(comment, placeholderText="Line comment")
        self.grid.addWidget(line, row, 0)
        self.grid.addWidget(note, row, 1)
        record = QPushButton("Record")
        record.clicked.connect(lambda: self.record.emit(line, record))
        self.grid.addWidget(record, row, 2)
        self.lines.append((line, note))
        if self.isVisible():
            line.setFocus()

    def answer(self):
        return {
            "final": self.final.isChecked(),
            "move": self.move.text(),
            "reason": self.reason.text(),
            "lines": [[line.text(), note.text()] for line, note in self.lines],
        }


class Training(QWidget):
    closed = Signal()
    navigate = Signal(int)

    def __init__(self, db, attempt):
        super().__init__()
        self.db = db
        self.attempt = attempt
        self.background = None
        candidates, self.elapsed, status = load(db, attempt)
        self.current = position(db, attempt)
        self.side = "White" if self.current.turn else "Black"
        (end_time, opponent, self.player, session, self.mode, self.seconds, self.delayed, game_id) = db.execute("""
            SELECT end_time, opponent, player, session_id, mode, seconds, delayed, game_id
            FROM games JOIN attempts ON games.id=attempts.game_id JOIN sessions ON sessions.id=session_id
            WHERE attempts.id=?
        """, (attempt,)).fetchone()
        rows = db.execute("SELECT id, elapsed, status FROM attempts WHERE session_id=? ORDER BY id",
                          (session,)).fetchall()
        self.attempts = [row[0] for row in rows]
        self.index = self.attempts.index(attempt)
        self.exam = self.delayed == 2
        self.prior = sum(row[1] for row in rows[:self.index])
        if self.exam:
            self.prior += sum(row[1] for row in rows[self.index + 1:])
        self.other_drafts = any(row[0] != attempt and row[2] == "draft" for row in rows)
        if self.delayed and status != "draft" and self.other_drafts:
            raise ValueError("Review unlocks after the session.")
        self.setWindowTitle("Chess ThinkTwice 64")
        layout = QHBoxLayout(self)
        left = QVBoxLayout()
        layout.addLayout(left)
        left.addWidget(QLabel(f"{date.fromtimestamp(end_time)}   ·   vs {opponent}"))
        self.clock = QLabel()
        left.addWidget(self.clock)
        self.board = MoveBoard(self.current)
        self.board.played.connect(self.record_move)
        self.recording = None
        left.addWidget(self.board)
        self.undo = QPushButton("Undo last move")
        self.undo.clicked.connect(self.undo_move)
        self.undo.hide()
        left.addWidget(self.undo)
        self.history = QComboBox()
        for count in range(4):
            self.history.addItem(f"{count}  ·  {context(self.current, count)}")
        self.history.setCurrentIndex(2)
        left.addWidget(self.history)
        self.review = QVBoxLayout()
        left.addLayout(self.review)
        left.addStretch()

        right = QVBoxLayout()
        layout.addLayout(right)
        self.heading = QLabel()
        right.addWidget(self.heading)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(460)
        form = QWidget()
        scroll.setWidget(form)
        right.addWidget(scroll)
        self.rows = QVBoxLayout(form)
        self.rows.addStretch()
        self.selection = QButtonGroup(self)
        self.cards = []
        for data in candidates or [{}]:
            self.add_candidate(data)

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
            self.heading.setText("Type moves in SAN or click Record to play a line on the board.")
            actions = [("Add candidate", lambda: self.add_candidate({}))]
            if self.exam:
                with db:
                    db.execute("UPDATE sessions SET current_attempt=? WHERE id=?", (attempt, session))
                previous = QPushButton("Previous")
                previous.setEnabled(self.index > 0)
                previous.clicked.connect(lambda: self.go_to(self.index - 1))
                self.actions.addWidget(previous)
                self.picker = QComboBox()
                for number in range(1, len(rows) + 1):
                    self.picker.addItem(f"Position {number}")
                self.picker.setCurrentIndex(self.index)
                self.picker.activated.connect(self.go_to)
                self.actions.addWidget(self.picker)
                following = QPushButton("Next")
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
                button.clicked.connect(callback)
                self.actions.addWidget(button)
            self.started = time.monotonic()
            self.timer.start(1000)
            self.settings = options(db)
            self.filename = db.execute("PRAGMA database_list").fetchone()[2]
            self.target = (game_id, self.current.ply())
            self.prepared_moves = None
            self.precompute(candidates)
        else:
            self.show_summary(status)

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
                validate(self.current, candidates)
            except ValueError:
                if self.prepared_moves is not None:
                    return
                moves = []
        self.prepared_moves = moves
        self.background = EngineTask(self.filename, self.settings, [self.target],
                                     draft=candidates if moves else [])
        self.background.start()

    def add_candidate(self, data):
        card = Candidate(len(self.cards) + 1, data)
        card.record.connect(self.record_line)
        self.selection.addButton(card.final)
        self.rows.insertWidget(len(self.cards), card)
        self.cards.append(card)
        if self.isVisible():
            card.move.setFocus()

    def record_line(self, line, button):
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
        self.recording = move, line, button
        self.previous_text = []
        move.setReadOnly(True)
        line.setReadOnly(True)
        button.setText("Done")
        self.undo.show()
        self.heading.setText("Drag a piece or click two squares. Click Done to return.")
        self.board.show_position(board)
        self.update_recording()

    def record_move(self, san):
        move, line, _ = self.recording
        field = line if move.text().strip() else move
        text = field.text()
        self.previous_text.append((field, text))
        field.setText(text + (" " if text and not text[-1].isspace() else "") + san)
        self.update_recording()

    def update_recording(self):
        self.undo.setEnabled(bool(self.previous_text))
        self.message.clear()
        self.side = "White" if self.board.position.turn else "Black"
        self.update_clock(self.elapsed + (time.monotonic() - self.started))

    def undo_move(self):
        field, text = self.previous_text.pop()
        field.setText(text)
        self.board.position.pop()
        self.board.show_position(self.board.position)
        self.update_recording()

    def stop_recording(self):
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
        clock = clock_text(self.mode, self.seconds, self.prior, seconds)
        self.clock.setText(f"Position {self.index + 1} of {len(self.attempts)}   ·   "
                           f"{self.side} to move   ·   {self.mode} {clock}")

    def persist(self, status="draft", closing=False):
        if not self.timer.isActive():
            return False
        elapsed = self.elapsed + (time.monotonic() - self.started)
        self.update_clock(elapsed)
        try:
            candidates = [card.answer() for card in self.cards]
            saved = save(self.db, self.attempt, candidates, elapsed, status)
        except (ValueError, sqlite3.Error) as error:
            self.message.setText(f"Could not save: {error}")
            return False
        if not saved or closing or status != "draft":
            self.timer.stop()
            if self.background:
                self.background.stop()
                self.background = None
        if not saved:
            self.message.setText("Already finished in another window. Reopen to see the saved answer.")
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
            self.hide()
            self.navigate.emit(self.attempts[index])
            self.deleteLater()

    def finish_exam(self):
        if not self.persist():
            return
        updates = []
        skipped = 0
        try:
            for number, attempt in enumerate(self.attempts, 1):
                raw, = self.db.execute("SELECT candidates FROM attempts WHERE id=?", (attempt,)).fetchone()
                cards = json.loads(raw)
                if all(blank(card) for card in cards):
                    skipped += 1
                    status = "skipped"
                else:
                    validate(position(self.db, attempt), cards)
                    status = "submitted"
                updates.append((status, attempt, raw))
            answer = QMessageBox.question(
                self, "Finish exam", f"Submit {len(updates) - skipped} answers and skip {skipped} "
                "blank positions? This will lock the whole exam.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
            with self.db:
                result = self.db.executemany("""
                    UPDATE attempts SET status=? WHERE id=? AND candidates=? AND status='draft'
                """, updates)
                if result.rowcount != len(updates):
                    raise sqlite3.Error("The exam changed in another window. Reopen it and try again.")
        except ValueError as error:
            self.message.setText(f"Position {number}: {error}")
            return
        except sqlite3.Error as error:
            self.message.setText(f"Could not finish exam: {error}")
            return
        self.timer.stop()
        if self.background:
            self.background.stop()
        self.hide()
        self.navigate.emit(self.attempt)
        self.deleteLater()

    def show_summary(self, status):
        self.heading.setText(f"{status.capitalize()} · Read-only summary")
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
        pgn = self.db.execute("""
            SELECT pgn FROM games JOIN attempts ON game_id=games.id WHERE attempts.id=?
        """, (self.attempt,)).fetchone()[0]
        game = chess.pgn.read_game(io.StringIO(pgn))
        moves = list(game.mainline_moves())
        played = self.current.variation_san([moves[self.current.ply()]])
        self.review.addWidget(QLabel(f"Played {played}   ·   Result {game.headers['Result']}"))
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
            self.board.load(chess.svg.board(self.displayed, orientation=self.current.turn).encode())
            self.side = "White" if self.displayed.turn else "Black"
            self.update_clock(self.elapsed)

        replay.currentIndexChanged.connect(show_ply)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Original game"))
        controls.addWidget(replay)
        copy = QPushButton("Copy FEN")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.displayed.fen()))
        controls.addWidget(copy)
        self.review.addLayout(controls)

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

        analysis = QPushButton("Compare with Stockfish")
        analysis.clicked.connect(lambda: compare(self, self.db, self.attempt))
        self.actions.addWidget(analysis)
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
