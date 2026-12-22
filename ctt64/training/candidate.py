"""Ranked candidate and reply editors for one decision."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget,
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


class Candidate(QFrame):
    record = Signal(object, object)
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
        self.grid = QGridLayout()
        self.grid.setVerticalSpacing(4)
        layout.addLayout(self.grid)
        self.lines = []
        self.records = []
        self.controls = []
        for line in data.get("lines", [("", "")]):
            self.add_line(*line)
        more = add_button("Add reply")
        more.clicked.connect(lambda: self.add_line())
        layout.addWidget(more, alignment=Qt.AlignLeft)

    def add_line(self, moves="", comment=""):
        if self.ranked and len(self.lines) >= 3:
            self.warning.emit("Up to 3 continuations per candidate. Edit an existing reply.")
            return
        line = QLineEdit(moves, placeholderText="Reply and continuation")
        note = QLineEdit(comment, placeholderText="Add a comment…", objectName="note")
        line.textChanged.connect(self.edited)
        line.textEdited.connect(self.typing)
        note.textChanged.connect(self.edited)
        record = QPushButton("Record", objectName="link")
        record.setToolTip("Toggle recording (Ctrl+R) or stop (Esc)")
        self.records.append(record)
        controls = QWidget()
        buttons = QHBoxLayout(controls)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(2)
        buttons.addWidget(QLabel(), 1)
        buttons.addWidget(record)
        record.setHidden(self.strict)
        record.clicked.connect(lambda: self.record.emit(line, record))
        if self.ranked:
            for arrow, delta in (("↑", -1), ("↓", 1)):
                button = QPushButton(arrow, objectName="rank")
                button.setFixedWidth(25)
                button.clicked.connect(lambda checked, d=delta: self.rank_reply(line, d))
                buttons.addWidget(button)
        self.controls.append(controls)
        self.lines.append((line, note))
        self.layout_replies()
        if self.isVisible():
            line.show()
            line.setFocus()

    def rank_reply(self, line, delta):
        index = next(i for i, row in enumerate(self.lines) if row[0] is line)
        for items in (self.lines, self.records, self.controls):
            items.insert(index + delta, items.pop(index))
        self.layout_replies()
        self.edited.emit()

    def layout_replies(self):
        for i, (line, note) in enumerate(self.lines):
            line.setAccessibleName(f"Variation {i + 1} moves")
            note.setAccessibleName(f"Variation {i + 1} comment")
            controls = self.controls[i]
            controls.layout().itemAt(0).widget().setText(f"Variation {i + 1}")
            for row, widget in enumerate((controls, line, note)):
                self.grid.addWidget(widget, 3 * i + row, 0)
            if self.ranked:
                for index, direction in enumerate(("up", "down"), 2):
                    button = controls.layout().itemAt(index).widget()
                    button.setAccessibleName(f"Move reply {i + 1} {direction}")
                    button.setToolTip(button.accessibleName())
                    button.setEnabled(i > 0 if index == 2 else i < len(self.lines) - 1)

    def answer(self):
        return {
            "final": self.final.isChecked(),
            "move": self.move.text(),
            "reason": self.reason.text(),
            "lines": [[line.text(), note.text()] for line, note in self.lines],
        }
