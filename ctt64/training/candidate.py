"""Ranked candidate and reply editors for one decision."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget,
)


def add_button(label):
    button = QPushButton(label, objectName="link")
    icon = QPixmap(16, 16)
    icon.fill(Qt.transparent)
    with QPainter(icon) as painter:
        painter.setPen(button.palette().highlight().color())
        painter.drawLine(2, 8, 14, 8)
        painter.drawLine(8, 2, 8, 14)
    button.setIcon(QIcon(icon))
    return button


class Reply(QWidget):
    def __init__(self, card, moves, comment):
        super().__init__(card)
        self.card = card
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        buttons = QHBoxLayout()
        buttons.setSpacing(2)
        layout.addLayout(buttons)
        self.label = QLabel()
        buttons.addWidget(self.label, 1)
        self.record = QPushButton("Record", objectName="link")
        self.record.setToolTip("Toggle recording (Ctrl+R) or stop (Esc)")
        buttons.addWidget(self.record)
        self.record.setHidden(card.strict)
        self.record.clicked.connect(lambda: card.record.emit(self))
        self.rank_controls = []
        if card.ranked:
            for arrow, direction, delta in (("↑", "up", -1), ("↓", "down", 1)):
                button = QPushButton(arrow, objectName="rank")
                button.setFixedWidth(25)
                button.clicked.connect(lambda checked, d=delta: card.rank_reply(self, d))
                self.rank_controls.append((button, direction, delta))
                buttons.addWidget(button)
        self.moves = QLineEdit(moves, placeholderText="Reply and continuation")
        self.note = QLineEdit(comment, placeholderText="Add a comment…", objectName="note")
        self.moves.textChanged.connect(card.edited)
        self.moves.textEdited.connect(card.typing)
        self.note.textChanged.connect(card.edited)
        layout.addWidget(self.moves)
        layout.addWidget(self.note)

    def set_recording(self, active):
        self.card.move.setReadOnly(active and not self.card.ranked)
        self.moves.setReadOnly(active and not self.card.ranked)
        self.record.setText("Done" if active else "Record")
        self.moves.setStyleSheet("border-color: palette(highlight);" if active else "")

    def set_rank(self, number, count):
        self.label.setText(f"Variation {number}")
        self.moves.setAccessibleName(f"Variation {number} moves")
        self.note.setAccessibleName(f"Variation {number} comment")
        for button, direction, delta in self.rank_controls:
            button.setAccessibleName(f"Move reply {number} {direction}")
            button.setToolTip(button.accessibleName())
            button.setEnabled(1 <= number + delta <= count)


class Candidate(QFrame):
    record = Signal(object)
    reorder = Signal(int)
    warning = Signal(str)
    edited = Signal()
    typing = Signal()

    def __init__(self, number, data, strict, ranked):
        super().__init__(objectName="candidate")
        self.strict = strict
        self.ranked = ranked
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 12, 15, 10)
        layout.setSpacing(9)
        header = QHBoxLayout()
        layout.addLayout(header)
        self.title = QLabel(f"Candidate {number}", objectName="candidateTitle")
        header.addWidget(self.title)
        header.addStretch()
        self.final = QRadioButton("Final decision")
        self.final.setChecked(data.get("final", number == 1))
        header.addWidget(self.final)
        self.final.setVisible(not ranked)
        if ranked:
            self.decision = QLabel("●  Final decision", objectName="accent")
            header.addWidget(self.decision)
            self.rank_controls = []
            for arrow, direction, delta in (("↑", "up", -1), ("↓", "down", 1)):
                button = QPushButton(arrow, objectName="rank")
                button.setAccessibleName(f"Move candidate {direction}")
                button.setToolTip(button.accessibleName())
                button.setFixedWidth(25)
                button.clicked.connect(lambda checked, d=delta: self.reorder.emit(d))
                self.rank_controls.append(button)
                header.addWidget(button)
        fields = QHBoxLayout()
        layout.addLayout(fields)
        self.move = QLineEdit(data.get("move", ""), placeholderText="Move", objectName="move")
        self.move.setAccessibleName("Candidate move in SAN")
        self.move.setAlignment(Qt.AlignCenter)
        self.move.setFixedWidth(82)
        self.reason = QLineEdit(data.get("reason", ""), placeholderText="Why this move?", objectName="reason")
        self.move.textChanged.connect(self.edited)
        self.move.textEdited.connect(self.typing)
        self.reason.textChanged.connect(self.edited)
        fields.addWidget(self.move)
        fields.addWidget(self.reason)
        layout.addWidget(QFrame(objectName="rule"))
        self.reply_layout = QVBoxLayout()
        self.reply_layout.setSpacing(4)
        layout.addLayout(self.reply_layout)
        self.replies = []
        for line in data.get("lines", [("", "")]):
            self.add_line(*line)
        more = add_button("Add reply")
        more.clicked.connect(lambda: self.add_line())
        layout.addWidget(more, alignment=Qt.AlignLeft)

    @property
    def lines(self):
        return [(reply.moves, reply.note) for reply in self.replies]

    @property
    def records(self):
        return [reply.record for reply in self.replies]

    def add_line(self, moves="", comment=""):
        if self.ranked and len(self.replies) >= 3:
            self.warning.emit("Up to 3 continuations per candidate. Edit an existing reply.")
            return
        reply = Reply(self, moves, comment)
        self.replies.append(reply)
        self.reply_layout.addWidget(reply)
        self.update_reply_ranks()
        if self.isVisible():
            reply.show()
            reply.moves.setFocus()
        return reply

    def rank_reply(self, reply, delta):
        index = self.replies.index(reply)
        self.replies.insert(index + delta, self.replies.pop(index))
        self.reply_layout.insertWidget(index + delta, reply)
        self.update_reply_ranks()
        self.edited.emit()

    def update_reply_ranks(self):
        for number, reply in enumerate(self.replies, 1):
            reply.set_rank(number, len(self.replies))

    def answer(self):
        return {
            "final": self.final.isChecked(),
            "move": self.move.text(),
            "reason": self.reason.text(),
            "lines": [[line.text(), note.text()] for line, note in self.lines],
        }
