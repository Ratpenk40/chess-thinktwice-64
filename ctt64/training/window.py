import io
import json
import sqlite3
import time

import chess.pgn
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QShortcut
from PySide6.QtPrintSupport import QPrintPreviewDialog, QPrinter
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSpinBox,
    QToolButton, QVBoxLayout, QWidget,
)

from ctt64.analysis.engine import EngineTask, options
from ctt64.analysis.metrics import session_time_text, time_text
from ctt64.analysis.review import compare, game_flag
from ctt64.library.sessions import clock_text, encounter_text, position_key
from ctt64.library.sync import export_pgn, player_preferences, save_preferences
from ctt64.ui.appearance import ASSETS, COMBO_STYLE, FullScreenSwitch
from ctt64.ui.board_settings import BoardSettings, palette_button
from ctt64.ui.board import MoveBoard
from ctt64.ui.branches import BranchBoardPane, BranchSplitter, BranchTree
from .branches import branch_destination, draw_branches
from .candidate import Candidate, add_button
from .decision import blank, context, game_heading, load, play, position, save, submit_exam, validate
from .worksheet import draw_exam


EXAM_HINT = "All answers remain editable. Leave a position blank to skip it."


class Training(QWidget):
    closed = Signal()
    navigate = Signal(int)
    practice_again = Signal()

    def __init__(self, db, attempt, *, sample=False, board_settings=None):
        super().__init__()
        self.sample = sample
        self.db = db
        self.attempt = attempt
        self.background = None
        candidates, self.elapsed, status = load(db, attempt)
        self.current = position(db, attempt)
        self.side = "White" if self.current.turn else "Black"
        self.player, session, self.mode, self.seconds, self.delayed, game_id, self.paper, settings = db.execute("""
            SELECT owner, session_id, mode, seconds, delayed, game_id, paper, settings
            FROM games JOIN attempts ON games.id=attempts.game_id JOIN sessions ON sessions.id=session_id
            WHERE attempts.id=?
        """, (attempt,)).fetchone()
        rows = db.execute("SELECT id, thinking_seconds, status, candidates, first_seen_utc "
                          "FROM timed_attempts WHERE session_id=? ORDER BY id",
                          (session,)).fetchall()
        self.attempts = [row[0] for row in rows]
        self.index = self.attempts.index(attempt)
        settings = json.loads(settings or "{}")
        self.ranked = settings.get("ranked", False)
        self.strict = settings.get("strict", False)
        self.exam = self.delayed == 2
        self.quick = status == "draft" and len(rows) == 1 and self.mode == "Untimed" and not self.delayed
        self.missing_times = sum(row[2] == "submitted" and row[1] is None for row in rows)
        self.prior = sum(row[1] or 0 for row in rows[:self.index])
        if self.exam:
            self.prior += sum(row[1] or 0 for row in rows[self.index + 1:])
        self.other_drafts = any(row[0] != attempt and row[2] == "draft" for row in rows)
        if self.delayed and status != "draft" and self.other_drafts:
            raise ValueError("Review unlocks after the session.")
        self.setWindowTitle(f"Chess ThinkTwice 64 · Session {session}")
        self.setStyleSheet(COMBO_STYLE + """
            QFrame#bar { background: palette(base); border-bottom: 1px solid palette(mid); }
            QFrame#candidate { background: palette(base); border: 1px solid palette(mid); border-radius: 11px; }
            QFrame#rule { background: palette(mid); min-height: 1px; max-height: 1px; }
            QLineEdit, QComboBox { min-height: 34px; padding: 0 8px; border-radius: 6px;
                border: 1px solid palette(mid); background: palette(window); }
            QLineEdit#move { min-height: 42px; font-size: 17px; font-weight: 600; }
            QLineEdit#reason { min-height: 42px; }
            QLineEdit#note { min-height: 24px; background: transparent; padding: 0; border-color: transparent; }
            QPushButton { background: palette(base); border: 1px solid palette(mid); border-radius: 6px;
                padding: 8px 12px; }
            QPushButton#position, QPushButton#current { padding: 5px 1px; }
            QPushButton#flat, QPushButton#link, QPushButton#rank { background: transparent;
                border-color: transparent; padding: 5px 6px; }
            QPushButton#link { color: palette(highlight); padding: 3px; font-weight: 600; }
            QPushButton#rank { padding: 2px; font-size: 16px; }
            QPushButton:hover, QPushButton#link:hover, QPushButton#rank:hover, QPushButton#flat:hover {
                background: palette(button); }
            QPushButton#flat:checked, QPushButton#current, QPushButton#primary:enabled { background: palette(highlight);
                color: palette(highlighted-text); }
            QPushButton#current, QPushButton#primary:enabled { font-weight: bold; }
            QPushButton:focus, QComboBox:focus, QLineEdit:focus, QLineEdit#note:focus {
                border-color: palette(link); }
            QScrollArea { border: none; }
            QLabel#candidateTitle, QLabel#brand { font-size: 16px; font-weight: 600; }
            QLabel#title { font-size: 24px; font-weight: 600; }
            QLabel#muted { color: palette(placeholder-text); }
            QLabel#tag { font-size: 11px; font-weight: bold; letter-spacing: 2px; }
            QLabel#accent, QLabel#tag, QLabel#heading { color: palette(highlight); }
        """)
        viewport = QScrollArea()
        viewport.setWidgetResizable(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(viewport)
        content = QWidget()
        viewport.setWidget(content)
        frame = QVBoxLayout(content)
        frame.setContentsMargins(0, 0, 0, 0)
        frame.setSpacing(0)
        header = QFrame(objectName="bar")
        self.bar = QHBoxLayout(header)
        self.bar.setContentsMargins(18, 8, 18, 8)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        emblem = QIcon(str(ASSETS / "Fused-synthwave-rook-knight-emblem-1.png"))
        self.setWindowIcon(emblem)
        logo = QLabel()
        logo.setPixmap(emblem.pixmap(36, 36))
        brand.addWidget(logo)
        brand.addWidget(QLabel("Chess ThinkTwice 64", objectName="brand"))
        brand.addWidget(QLabel("Sample" if sample else f"Session {session}", objectName="muted"))
        brand.addStretch()
        self.bar.addLayout(brand)
        bar = QHBoxLayout()
        bar.setSpacing(14)
        self.full_screen = FullScreenSwitch(self)
        bar.addWidget(self.full_screen)
        self.back = QPushButton("Back to Home" if sample else "Close review", objectName="flat")
        self.back.clicked.connect(self.close)
        self.back.setVisible(sample)
        bar.addWidget(self.back)
        self.bar.addLayout(bar)
        frame.addWidget(header)
        self.panes = QHBoxLayout()
        frame.addLayout(self.panes, 1)
        self.board_settings = board_settings or BoardSettings(db, self.player)
        self.board = MoveBoard(self.current, self.board_settings.current)
        self.board_pane = BranchBoardPane(self.board, 240, 0)
        left = QVBoxLayout(self.board_pane)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(9)
        matchup = QLabel(game_heading(db, attempt))
        matchup.setWordWrap(True)
        left.addWidget(matchup)
        self.board_settings.changed.connect(self.board.set_style)
        self.board_settings.changed.connect(self.refresh_tree)
        self.board.played.connect(self.record_move)
        self.recording = None
        left.addWidget(self.board, alignment=Qt.AlignHCenter)
        info = QHBoxLayout()
        left.addLayout(info)
        info.addWidget(QLabel(encounter_text(db, self.player, session, self.current), objectName="muted"))
        info.addStretch()
        self.undo = QPushButton("Undo last move", objectName="flat")
        QShortcut("Alt+Backspace", self.undo, activated=self.undo.click)
        self.undo.setToolTip("Undo the last recorded move (Alt+Backspace)")
        self.undo.clicked.connect(self.undo_move)
        self.undo.hide()
        info.addWidget(self.undo)
        info.addWidget(palette_button(self.board_settings, self))
        self.history = QComboBox()
        self.history.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for count in range(4):
            self.history.addItem(f"{count}  ·  {context(self.current, count)}")
        self.history.setCurrentIndex(2)
        self.review = QVBoxLayout()
        left.addLayout(self.review)
        left.addStretch()

        answers = QWidget()
        right = self.answer_layout = QVBoxLayout(answers)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(12)
        self.columns = BranchSplitter(Qt.Horizontal, self.board_pane, answers, self.board_settings,
                                      "training board", .4)
        self.panes.addWidget(self.columns)
        title = QHBoxLayout()
        labels = QVBoxLayout()
        labels.setSpacing(3)
        labels.addWidget(QLabel("EXAM" if self.exam else "PRACTICE", objectName="tag"))
        labels.addWidget(QLabel(f"Position {self.index + 1} of {len(rows)}", objectName="title", wordWrap=True))
        title.addLayout(labels)
        self.clock = QLabel(alignment=Qt.AlignRight | Qt.AlignVCenter, wordWrap=True)
        title.addWidget(self.clock, 1)
        right.addLayout(title)
        if self.exam:
            self.exam_times = QLabel(objectName="muted", wordWrap=True)
            right.addWidget(self.exam_times)
        history = QHBoxLayout()
        self.history_label = QLabel("Game moves", objectName="muted")
        history.addWidget(self.history_label)
        history.addWidget(self.history, 1)
        right.addLayout(history)
        self.heading = QLabel(objectName="heading")
        self.heading.setWordWrap(True)
        self.branches = QPushButton("Show as branches", objectName="flat", checkable=True)
        self.branches.setToolTip("Switch answer view (Ctrl+B)")
        QShortcut("Ctrl+B", self.branches, activated=self.branches.click)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(5)
        toolbar.addWidget(self.heading, 1)
        toolbar.addWidget(self.branches)
        right.addLayout(toolbar)
        self.tree = BranchTree(starting_position=True)
        self.tree.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.expand_all = QToolButton(text="Expand all", checkable=True, checked=True)
        self.expand_all.setToolTip("Show replies under all candidates or just the active one")
        self.expand_all.toggled.connect(self.refresh_tree)
        self.tree.controls.insertWidget(0, self.expand_all)
        self.branch_panel = QWidget()
        panel = QVBoxLayout(self.branch_panel)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.addLayout(self.tree.controls)
        panel.addWidget(self.tree)
        self.branch_panel.hide()
        self.editor = QScrollArea()
        self.editor.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.editor.setWidgetResizable(True)
        self.editor.setMinimumSize(294, 164)
        form = QWidget()
        self.editor.setWidget(form)
        self.tree_editor = BranchSplitter(Qt.Vertical, self.branch_panel, self.editor, self.board_settings,
                                          "training editor", .65)
        right.addWidget(self.tree_editor, 1)
        self.rows = QVBoxLayout(form)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(10)
        self.rows.addStretch()
        self.selection = QButtonGroup(self)
        self.cards = []
        for data in candidates or [{}]:
            self.add_candidate(data)
        self.active_card = self.cards[0]
        self.branches.toggled.connect(self.change_view)
        self.tree.itemClicked.connect(self.visit_branch)
        self.tree.itemActivated.connect(self.visit_branch)

        right.addWidget(QFrame(objectName="rule"))
        self.message = QLabel(objectName="muted")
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
                leave = QPushButton("Save and exit", objectName="flat")
                leave.clicked.connect(self.close)
                leave.setToolTip("Save and exit (Ctrl+S)")
                QShortcut("Ctrl+S", leave, activated=leave.click)
                bar.addWidget(leave)
            with db:
                db.execute("""UPDATE attempts SET first_seen_utc=datetime('now')
                              WHERE id=? AND status='draft' AND first_seen_utc IS NULL""", (attempt,))
                if self.exam:
                    db.execute("UPDATE sessions SET current_attempt=? WHERE id=?", (attempt, session))
            self.heading.setText("Type moves in SAN or click Record to play a line on the board.")
            add = add_button("Add candidate")
            add.setToolTip("Add candidate (Ctrl+N)")
            QShortcut("Ctrl+N", add, activated=add.click)
            add.clicked.connect(lambda: self.add_candidate({}))
            self.rows.insertWidget(len(self.cards), add, alignment=Qt.AlignLeft)
            actions = []
            if self.exam:
                print_button = QPushButton("Print exam…", objectName="flat")
                print_button.clicked.connect(self.print_exam)
                bar.insertWidget(0, print_button)
                self.timing = QComboBox()
                self.timing.addItems(["Live clock", "Enter times from paper"])
                self.timing.setCurrentIndex(self.paper)
                self.timing.activated.connect(self.change_timing)
                self.timing.setAccessibleName("Exam timing")
                bar.insertWidget(0, self.timing)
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
                    self.minutes.valueChanged.connect(self.update_paper_time)
                    self.paper_seconds.valueChanged.connect(self.update_paper_time)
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
                self.picker = QComboBox(answers)
                self.picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                navigator = QHBoxLayout()
                navigator.setSpacing(6)
                navigator.addWidget(self.picker)
                self.picker.setVisible(len(rows) > 6)
                self.positions = []
                for index, row in enumerate(rows):
                    self.picker.addItem("")
                    if len(rows) <= 6:
                        button = QPushButton(objectName="current" if index == self.index else "position")
                        button.clicked.connect(lambda _, i=index: self.go_to(i))
                        navigator.addWidget(button)
                        self.positions.append(button)
                    visited = index == self.index or row[4] is not None or (row[1] or 0) > 0
                    self.mark_position(index, json.loads(row[3]), row[1] if visited else None)
                right.insertLayout(2, navigator)
                self.picker.setCurrentIndex(self.index)
                self.picker.activated.connect(self.go_to)
                following = QPushButton("Next", objectName="primary")
                following.setToolTip("Next position (Alt+Right)")
                QShortcut("Alt+Right", following, activated=following.click)
                following.setEnabled(self.index + 1 < len(rows))
                following.clicked.connect(lambda: self.go_to(self.index + 1))
                self.actions.addWidget(following)
                self.actions.addStretch()
                actions.append(("Finish exam", self.finish_exam))
                self.message.setText(EXAM_HINT)
            else:
                actions.extend([("Skip", lambda: self.persist("skipped")),
                                ("Submit", lambda: self.persist("submitted"))])
            for label, callback in actions:
                button = QPushButton(label)
                button.setObjectName("primary" if label == "Submit" else "flat")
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
                self.begin_recording(self.cards[0].replies[0], self.current.copy())
        else:
            self.show_summary(status)
        available = self.screen().availableGeometry()
        self.resize(min(1180, available.width()), min(800, available.height() - 60))

    def resizeEvent(self, event):
        # Leave room for the clock and editor. Narrow windows scroll vertically.
        self.bar.setDirection(QBoxLayout.TopToBottom if self.width() < 700 else QBoxLayout.LeftToRight)
        margin = 12 if self.width() < 900 else 28
        self.answer_layout.setSpacing(7 if self.height() < 640 else 12)
        self.panes.setContentsMargins(margin, 16, margin, 16)
        self.resize_board()
        super().resizeEvent(event)

    def resize_board(self):
        narrow = self.width() < 640
        adjustable = self.branches.isChecked() and not narrow
        self.columns.setOrientation(Qt.Vertical if narrow else Qt.Horizontal)
        self.columns.handle(1).setEnabled(adjustable)
        self.columns.setHandleWidth(16 if adjustable else self.panes.contentsMargins().left())
        self.board_pane.setMaximumWidth(self.width())
        self.board_pane.setMinimumSize(240, 0)
        if adjustable:
            self.board_pane.room = 165 if self.paper else 90
            self.board_pane.setMinimumHeight(240 + self.board_pane.room)
            self.columns.restore_split()
            return
        self.board_pane.room = 0
        if narrow:
            side = max(240, min(380, self.width() - 36, self.height() - 180))
        else:
            target = max(440, int(self.width() * .51))
            room = 255 if self.paper else 174
            if self.review.count():
                room = 270
            side = max(240, min(720, target, self.width() - 360, self.height() - room))
            self.board_pane.setFixedWidth(side)
        self.board.setFixedSize(side, side)

    def change_view(self, enabled):
        self.branches.setText("Written lines" if enabled else "Show as branches")
        self.branch_panel.setVisible(enabled)
        self.editor.setMinimumHeight(80 if enabled else 164)
        self.resize_board()
        self.refresh_tree()
        if enabled:
            self.tree_editor.restore_split()
            self.tree.setFocus()
        else:
            self.active_card.move.setFocus()
        try:
            save_preferences(self.db, self.player, branches=enabled)
        except sqlite3.Error as error:
            self.message.setText(f"Could not save view preference: {error}")

    def mark_position(self, index, answers, seconds):
        answered = any(not blank(card) for card in answers)
        label = f"Position {index + 1} · {'Answered' if answered else 'Blank'}"
        duration = "—" if seconds is None or (self.paper and not seconds) else time_text(seconds)
        self.picker.setItemText(index, f"{label} · {duration}")
        if self.positions:
            button = self.positions[index]
            button.setText(("●  " if answered else "") + f"{index + 1}\n{duration}")
            button.setAccessibleName(label)
            button.setAccessibleDescription(duration)
            button.setToolTip(self.picker.itemText(index))

    def refresh_tree(self):
        if self.recording:
            self.show_recording_target()
        if self.exam and self.timer.isActive():
            answers = [card.answer() for card in self.cards]
            self.mark_position(self.index, answers, self.thinking_time())
        for card in self.cards:
            card.setVisible(not self.branches.isChecked() or card is self.active_card)
        if self.branches.isChecked():
            draw_branches(self.tree, self.current, self.cards, self.active_card, self.board.position,
                          style=self.board.board_style, expand_all=self.expand_all.isChecked())

    def visit_branch(self, node, column):
        if self.recording:
            self.stop_recording()
        self.active_card = node.card
        if not self.strict and node.path:
            board = self.current.copy()
            for move in node.path:
                board.push(move)
            self.begin_recording(node.reply or node.card.add_line(), board, exploring=True)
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
                self.begin_recording(card.replies[0], self.current.copy())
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
            card.title.setText(f"Candidate {index + 1}")
            card.decision.setVisible(index == 0)
            up, down = card.rank_controls
            up.setEnabled(index > 0)
            down.setEnabled(index < len(self.cards) - 1)

    def toggle_recording(self):
        if not self.timer.isActive() or self.strict:
            return
        if self.recording:
            self.stop_recording()
            return
        focus = self.focusWidget()
        card = next((item for item in self.cards if item.isAncestorOf(focus)), self.active_card)
        for reply in card.replies:
            if reply.isAncestorOf(focus):
                reply.record.click()
                return
        if card.replies:
            card.replies[0].record.click()

    def record_line(self, reply):
        if self.strict:
            return
        if self.recording:
            previous = self.recording
            self.stop_recording()
            if previous is reply:
                return
        move, line = reply.card.move, reply.moves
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
        self.begin_recording(reply, board)

    def begin_recording(self, reply, board, exploring=False):
        if self.recording:
            self.recording.set_recording(False)
        self.active_card = reply.card
        self.exploring = exploring
        self.recording = reply
        self.previous_text = []
        reply.set_recording(True)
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
            reply = card.replies[row] if row < len(card.replies) else card.add_line()
            if reply is None:
                board.pop()
                self.board.show_position(board)
                return
            self.begin_recording(reply, board, exploring=text is None)
            if text is None:
                self.refresh_tree()
                return
            field = reply.moves
        else:
            move = self.recording.card.move
            field = self.recording.moves if move.text().strip() else move
            text = field.text()
            text += (" " if text and not text[-1].isspace() else "") + san
        self.previous_text.append((field, field.text()))
        field.setText(text)
        self.update_recording()

    def update_recording(self):
        self.undo.setEnabled(bool(self.previous_text))
        self.message.setText(EXAM_HINT if self.exam else "")
        self.side = "White" if self.board.position.turn else "Black"
        if self.recording:
            self.show_recording_target()
        self.update_clock(self.thinking_time())

    def show_recording_target(self):
        card = self.recording.card
        row = card.replies.index(self.recording)
        number = self.cards.index(card) + 1
        self.heading.setText(f"●  Recording · Candidate {number}, line {row + 1}")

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
        self.recording.set_recording(False)
        self.recording = None
        self.undo.hide()
        self.heading.setText("Type moves in SAN or click Record to play a line on the board.")
        self.board.show_position(self.current)
        self.update_recording()

    def update_clock(self, seconds):
        clock = clock_text(self.mode, self.seconds, self.prior, seconds or 0)
        if self.missing_times:
            clock = "Unknown"
        elif self.exam and self.mode != "Untimed" and not clock.startswith("+"):
            clock += " left"
        self.clock.setText(f"{self.side} to move<br><span style='font-size:18px'>{self.mode} {clock}</span>")
        if self.exam:
            total = self.prior + (seconds or 0)
            if self.paper:
                entered = session_time_text(total or None, self.missing_times)
                self.exam_times.setText(f"Total entered  {entered}")
                self.clock.setText(self.clock.text() + "<br>Paper time   " +
                                   (time_text(seconds) if seconds else "—"))
            else:
                current = time_text(seconds) if seconds is not None else "—"
                self.exam_times.setText(f"Total spent  {time_text(total)}     ·     This position  {current}")

    def update_paper_time(self):
        seconds = self.thinking_time()
        self.update_clock(seconds)
        self.mark_position(self.index, [card.answer() for card in self.cards], seconds)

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
            if self.exam:
                self.mark_position(self.index, candidates, elapsed)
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
                timing = f"\nPaper time entered: {session_time_text(total_seconds, missing)}."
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
        self.branch_panel.hide()
        self.resize_board()
        self.refresh_tree()
        self.heading.setText(f"Overview · {status.capitalize()} · Read-only summary")
        self.message.clear()
        for field in self.findChildren(QLineEdit):
            field.setReadOnly(True)
        for button in self.selection.buttons():
            button.setEnabled(False)
        for button in self.findChildren(QPushButton):
            button.hide()
        self.back.show()
        if len(self.attempts) > 1 and not self.other_drafts:
            positions = QComboBox()
            for number in range(1, len(self.attempts) + 1):
                positions.addItem(f"Review position {number}")
            positions.setCurrentIndex(self.index)
            positions.activated.connect(self.go_to)
            self.actions.addWidget(positions)
        if status == "cancelled":
            return
        settings, game_id = self.db.execute("""
            SELECT settings, game_id FROM attempts
            JOIN sessions ON sessions.id=session_id WHERE attempts.id=?
        """, (self.attempt,)).fetchone()
        pgn = export_pgn(self.db, game_id)
        game = chess.pgn.read_game(io.StringIO(pgn))
        moves = list(game.mainline_moves())
        played = self.current.variation_san([moves[self.current.ply()]])
        result = f"Played {played}   ·   Result {game.headers['Result']}"
        for item in json.loads(settings or "{}").get("screening", []):
            if item["game_id"] == game_id and item["ply"] == self.current.ply():
                result += f"   ·   Screening: {item['category']}"
                break
        self.review.addWidget(QLabel(result, wordWrap=True))
        self.resize_board()
        self.history_label.setText("Original game")
        replay = self.history
        replay.clear()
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
            self.board.show_position(self.displayed, review=True)
            self.side = "White" if self.displayed.turn else "Black"
            self.update_clock(self.elapsed)

        replay.currentIndexChanged.connect(show_ply)
        controls = QHBoxLayout()
        copy_fen = QPushButton("Copy FEN")
        copy_fen.clicked.connect(lambda: QApplication.clipboard().setText(self.displayed.fen()))
        controls.addWidget(copy_fen)
        copy_pgn = QPushButton("Copy game PGN")
        copy_pgn.clicked.connect(lambda: QApplication.clipboard().setText(pgn))
        controls.addWidget(copy_pgn)
        self.review.addLayout(controls)

        if self.sample:
            self.review.addWidget(QLabel("This sample is discarded when you leave."))
            return

        flags = QHBoxLayout()
        self.key = position_key(self.current)
        marked = {row[0] for row in self.db.execute(
            "SELECT flag FROM flags WHERE player=? AND position_key=?", (self.player, self.key))}
        for name in ("Favourite", "Review later", "Mastered"):
            box = QCheckBox(name)
            box.setChecked(name in marked)
            box.toggled.connect(self.change_flag)
            flags.addWidget(box)
        self.review.addLayout(flags)
        exclusions = QHBoxLayout()
        position_flag = QCheckBox("Exclude position")
        position_flag.setToolTip("Skip this position across all of this player’s games.")
        position_flag.setChecked("Exclude" in marked)
        position_flag.toggled.connect(self.change_flag)
        exclusions.addWidget(position_flag)
        self.exclude_game = game_flag(self.db, game_id)
        exclusions.addWidget(self.exclude_game)
        self.review.addLayout(exclusions)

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
                name = "Exclude" if box.text() == "Exclude position" else box.text()
                self.db.execute(query, (self.player, self.key, name))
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
