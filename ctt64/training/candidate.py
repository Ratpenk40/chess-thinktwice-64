"""Ranked candidate and reply editors for one decision."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QGridLayout, QGroupBox, QHBoxLayout, QLineEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget,
)


class Candidate(QGroupBox):
    record = Signal(object, object)
    reorder = Signal(int)
    warning = Signal(str)
    edited = Signal()
    typing = Signal()

    def __init__(self, number, data, strict, ranked):
        super().__init__(f"Candidate {number}")
        self.strict = strict
        self.ranked = ranked
        layout = QVBoxLayout(self)
        self.grid = QGridLayout()
        layout.addLayout(self.grid)
        self.final = QRadioButton("Final decision")
        self.final.setChecked(data.get("final", number == 1))
        self.grid.addWidget(self.final, 0, 0, 1, 2)
        self.final.setVisible(not ranked)
        if ranked:
            self.rank_controls = QHBoxLayout()
            self.rank_controls.addStretch()
            for arrow, direction, delta in (("↑", "up", -1), ("↓", "down", 1)):
                button = QPushButton(arrow)
                button.setAccessibleName(f"Move candidate {direction}")
                button.setToolTip(button.accessibleName())
                button.setFixedWidth(32)
                button.clicked.connect(lambda checked, d=delta: self.reorder.emit(d))
                self.rank_controls.addWidget(button)
            self.grid.addLayout(self.rank_controls, 1, 2)
        self.move = QLineEdit(data.get("move", ""), placeholderText="Move (SAN)")
        self.reason = QLineEdit(data.get("reason", ""), placeholderText="Reason")
        self.move.textChanged.connect(self.edited)
        self.move.textEdited.connect(self.typing)
        self.reason.textChanged.connect(self.edited)
        self.grid.addWidget(self.move, 1, 0)
        self.grid.addWidget(self.reason, 1, 1)
        self.lines = []
        self.records = []
        self.controls = []
        for line in data.get("lines", [("", "")]):
            self.add_line(*line)
        more = QPushButton("Add reply")
        more.clicked.connect(lambda: self.add_line())
        layout.addWidget(more)

    def add_line(self, moves="", comment=""):
        if self.ranked and len(self.lines) >= 3:
            self.warning.emit("Up to 3 continuations per candidate. Edit an existing reply.")
            return
        line = QLineEdit(moves, placeholderText="Reply and continuation")
        note = QLineEdit(comment, placeholderText="Line comment")
        line.textChanged.connect(self.edited)
        line.textEdited.connect(self.typing)
        note.textChanged.connect(self.edited)
        record = QPushButton("Record")
        record.setToolTip("Toggle recording (Ctrl+R) or stop (Esc)")
        self.records.append(record)
        controls = QWidget()
        buttons = QHBoxLayout(controls)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.addWidget(record)
        record.setHidden(self.strict)
        record.clicked.connect(lambda: self.record.emit(line, record))
        if self.ranked:
            for arrow, delta in (("↑", -1), ("↓", 1)):
                button = QPushButton(arrow)
                button.setFixedWidth(32)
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
            line.setPlaceholderText(f"Reply {i + 1} and line")
            controls = self.controls[i]
            for column, widget in enumerate((line, note, controls)):
                self.grid.addWidget(widget, i + 2, column)
            if self.ranked:
                for index, direction in enumerate(("up", "down"), 1):
                    button = controls.layout().itemAt(index).widget()
                    button.setAccessibleName(f"Move reply {i + 1} {direction}")
                    button.setToolTip(button.accessibleName())
                    button.setEnabled(i > 0 if index == 1 else i < len(self.lines) - 1)

    def answer(self):
        return {
            "final": self.final.isChecked(),
            "move": self.move.text(),
            "reason": self.reason.text(),
            "lines": [[line.text(), note.text()] for line, note in self.lines],
        }
