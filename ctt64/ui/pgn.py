"""Import options and editable PGN headers shared with Games."""

import io

import chess.pgn
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QPlainTextEdit, QScrollArea, QVBoxLayout, QWidget,
)

from ctt64.library.pgn import FIELDS, RESULTS, game_texts
from ctt64.library.time_controls import TIME_CLASSES, classify


class PgnDialog(QDialog):
    def __init__(self, parent, *, existing=None, bulk=None):
        super().__init__(parent)
        self.setWindowTitle("Edit game information" if existing else "Import PGN")
        outer = QVBoxLayout(self)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(QWidget())
        outer.addWidget(scroll)
        form = QFormLayout(scroll.widget())
        self.side = QComboBox()
        self.side.addItems(["White", "Black"])
        if not existing:
            form.addRow("Train as", self.side)
            self.collection = QComboBox(editable=True)
            for key, name in parent.db.execute(
                "SELECT player, name FROM local_collections ORDER BY last_used DESC, folded"
            ):
                self.collection.addItem(name, key)
            index = self.collection.findData(parent.name)
            if index >= 0:
                self.collection.setCurrentIndex(index)
            if not self.collection.count():
                self.collection.setCurrentText("Local PGN")
            form.addRow("Collection", self.collection)
            form.addRow(QLabel("Choose a collection or type a new name."))
        if bulk is not None:
            self.side.addItem("Match player")
            self.match = QComboBox()
            names = set()
            count = 0
            for count, (headers, _) in enumerate(game_texts(bulk), 1):
                for tag in ("White", "Black"):
                    name = headers.get(tag, "").strip()
                    if name and name != "?":
                        names.add(name)
            self.match.addItems(sorted(names, key=str.casefold))
            self.match.setEnabled(False)
            self.side.currentTextChanged.connect(lambda side: self.match.setEnabled(side == "Match player"))
            form.addRow("Player name", self.match)
            form.addRow(QLabel(f"{count} games found. Match player skips games without a unique match.",
                               wordWrap=True))
        else:
            self.text = QPlainTextEdit(placeholderText="Paste one game, including any PGN headers.")
            self.text.setMinimumHeight(110)
            if not existing:
                form.addRow(self.text)
            self.fields = {}
            for tag, label in FIELDS.items():
                if tag == "Result":
                    field = QComboBox()
                    field.addItems(RESULTS)
                elif tag == "TimeClass":
                    self.speed = field = QComboBox()
                    field.addItems([value.title() for value in TIME_CLASSES])
                else:
                    field = QLineEdit()
                self.fields[tag] = field
                form.addRow(label, field)
            self.fields["TimeControl"].setPlaceholderText("Seconds + increment, e.g. 900+10")
            self.fields["TimeControl"].textChanged.connect(self.infer)
            self.text.textChanged.connect(self.populate)
            self.text.setPlainText(existing or "")
            self.populate()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        action = "Save" if existing else ("Import games" if bulk is not None else "Import game")
        buttons.button(QDialogButtonBox.Ok).setText(action)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.resize(550, 345 if bulk is not None else min(780, self.screen().availableGeometry().height() - 70))

    def infer(self):
        clock = self.fields["TimeControl"].text()
        self.inferred = classify({"TimeControl": clock})[0].title()
        self.speed.setCurrentText(self.inferred)

    def populate(self):
        text = self.text.toPlainText()
        headers = chess.pgn.read_headers(io.StringIO(text)) or {}
        for tag, field in self.fields.items():
            value = headers.get(tag, "")
            if tag == "Result":
                field.setCurrentText(value if value in RESULTS else "*")
            elif tag == "TimeClass":
                self.infer()
                field.setCurrentText(classify(headers)[0].title())
            else:
                if tag == "Date":
                    value = value.replace(".", "-")
                field.setText("" if value in ("?", "????-??-??") else value)
        self.original = self.values()

    def values(self):
        values = {tag: field.currentText() if isinstance(field, QComboBox) else field.text().strip()
                  for tag, field in self.fields.items()}
        values["Date"] = values["Date"].replace("-", ".")
        return values

    def changes(self):
        changes = {tag: value for tag, value in self.values().items() if self.original[tag] != value}
        if "TimeControl" in changes and self.speed.currentText() == self.inferred:
            changes["TimeClass"] = ""
        return changes
