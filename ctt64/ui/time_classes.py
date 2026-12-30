"""Shared training filter and independent statistics selection."""

import sqlite3

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QMessageBox, QPushButton, QSizePolicy, QWidget

from ctt64.library.time_controls import DEFAULT_CLASSES, TIME_CLASSES


class TimeClasses(QWidget):
    changed = Signal()

    def __init__(self, db, scope="training"):
        super().__init__()
        self.db = db
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.scope = scope
        self.boxes = {}
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        for speed in TIME_CLASSES:
            box = QCheckBox(speed.title())
            box.clicked.connect(self.save)
            self.boxes[speed] = box
        self.all_button = QPushButton("All")
        self.all_button.setAutoDefault(False)
        self.all_button.clicked.connect(self.select_all)
        self.arrange(3)

    def arrange(self, columns):
        self.columns = columns
        for i, widget in enumerate([*self.boxes.values(), self.all_button]):
            self.grid.addWidget(widget, i // columns, i % columns)

    def resizeEvent(self, event):
        columns = 6 if self.width() >= 700 else 3
        if columns != self.columns:
            self.arrange(columns)
        super().resizeEvent(event)

    @property
    def selected(self):
        return tuple(speed for speed, box in self.boxes.items() if box.isChecked())

    def load(self, player):
        self.player = player
        row = self.db.execute("SELECT speeds FROM class_filters WHERE player=? AND scope=?",
                              (player, self.scope)).fetchone()
        defaults = DEFAULT_CLASSES if self.scope == "training" else TIME_CLASSES
        selected = row[0].split() if row else defaults
        for speed, box in self.boxes.items():
            box.setChecked(speed in selected)
        self.setVisible(bool(player))

    def show_counts(self, counts):
        for speed, box in self.boxes.items():
            box.setText(f"{speed.title()} ({counts.get(speed, 0)})")

    def select_all(self):
        for box in self.boxes.values():
            box.setChecked(True)
        self.save()

    def save(self):
        if not self.selected:
            self.sender().setChecked(True)
            return
        try:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO class_filters VALUES (?,?,?)",
                                (self.player, self.scope, " ".join(self.selected)))
        except sqlite3.Error as error:
            self.load(self.player)
            QMessageBox.warning(self, "Time control", f"Could not save your selection. {error}")
            return
        self.changed.emit()
