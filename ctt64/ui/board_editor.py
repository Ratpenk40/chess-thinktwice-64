"""Live chessboard preview. The enclosing dialog owns saving and cancellation."""

from dataclasses import replace

import chess
from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPushButton, QSlider, QToolButton, QVBoxLayout, QWidget,
)

from .appearance import board_svg
from .board_style import PALETTES, PIECES, BoardStyle, colors


class BoardEditor(QWidget):
    changed = Signal(object)

    def __init__(self, style: BoardStyle, themes: dict[str, BoardStyle]):
        super().__init__()
        self.themes = themes.copy()
        self.setStyleSheet("""
            QToolButton#advanced { padding: 5px; color: palette(highlight); background: transparent;
                                    border: 1px solid transparent; border-radius: 5px; }
            QToolButton#advanced:hover { background: palette(button); }
            QToolButton#advanced:focus { border-color: palette(highlight); }
            QSlider::groove:horizontal { background: palette(mid); height: 4px; border-radius: 2px; }
            QSlider::sub-page:horizontal { background: palette(highlight); border-radius: 2px; }
            QSlider::handle:horizontal { background: palette(highlight); border: 2px solid palette(window);
                                         width: 14px; margin: -7px 0; border-radius: 9px; }
            QSlider:focus::handle:horizontal { border-color: palette(link); }
        """)
        self.position = chess.Board()
        for move in "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6".split():
            self.position.push_san(move)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignTop)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(18)
        layout.addLayout(top)
        self.preview = QSvgWidget(accessibleName="Board preview")
        self.preview.setFixedSize(210, 210)
        top.addWidget(self.preview, alignment=Qt.AlignCenter)
        choices = QVBoxLayout()
        top.addLayout(choices, 1)
        choices.addWidget(QLabel("Board colors"))
        self.theme = QComboBox(accessibleName="Board colors", placeholderText="Custom colors")
        self.theme.setIconSize(QSize(32, 16))
        for name in ("Automatic", *PALETTES):
            light, dark, *_ = colors(BoardStyle(theme=name))
            swatch = QPixmap(32, 16)
            with QPainter(swatch) as painter:
                painter.fillRect(0, 0, 16, 16, QColor(light))
                painter.fillRect(16, 0, 16, 16, QColor(dark))
            self.theme.addItem(QIcon(swatch), name)
        self.theme.setItemData(0, "Follow light and dark mode", Qt.ToolTipRole)
        choices.addWidget(self.theme)
        choices.addWidget(QLabel("Pieces"))
        self.pieces = QComboBox(accessibleName="Pieces")
        self.pieces.addItems(PIECES)
        choices.addWidget(self.pieces)
        size_row = QHBoxLayout()
        choices.addLayout(size_row)
        size_row.addWidget(QLabel("Piece size"), 1)
        self.percent = QLabel()
        size_row.addWidget(self.percent)
        self.size_slider = QSlider(Qt.Horizontal, accessibleName="Piece size")
        self.size_slider.setMinimumHeight(22)
        self.size_slider.setRange(75, 100)
        choices.addWidget(self.size_slider)

        saved = QHBoxLayout()
        layout.addLayout(saved)
        self.saved = QComboBox(accessibleName="Saved themes", placeholderText="Saved themes")
        self.saved.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.saved.addItems(list(self.themes))
        self.saved.currentTextChanged.connect(self.open_theme)
        saved.addWidget(self.saved, 1)
        self.save = QPushButton("Save as…", autoDefault=False)
        self.save.clicked.connect(self.save_theme)
        saved.addWidget(self.save)
        self.delete = QPushButton("Delete", autoDefault=False, accessibleName="Delete saved theme")
        self.delete.clicked.connect(self.delete_theme)
        saved.addWidget(self.delete)

        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.advanced = QToolButton(text="Advanced appearance", checkable=True, objectName="advanced")
        self.advanced.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.advanced.setArrowType(Qt.RightArrow)
        actions.addWidget(self.advanced)
        actions.addStretch()
        self.reset = QPushButton("Reset to defaults", autoDefault=False)
        self.reset.clicked.connect(lambda: self.restore(BoardStyle()))
        actions.addWidget(self.reset)
        details = QWidget()
        layout.addWidget(details)
        details.hide()
        self.advanced.toggled.connect(details.setVisible)
        self.advanced.toggled.connect(lambda on: self.advanced.setArrowType(Qt.DownArrow if on else Qt.RightArrow))
        grid = QGridLayout(details)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setVerticalSpacing(12)
        grid.setHorizontalSpacing(10)
        self.coordinates = QComboBox(accessibleName="Coordinates")
        self.coordinates.addItems(["Inside", "Outside", "Hidden"])
        grid.addWidget(QLabel("Coordinates"), 0, 0)
        grid.addWidget(self.coordinates, 0, 1)
        self.checks = {}
        for key, label, row, column in (
            ("border", "Board border", 0, 2), ("legal_moves", "Legal moves", 1, 2),
            ("last_move", "Last move", 2, 0), ("selection", "Selected square", 2, 2),
        ):
            box = QCheckBox(label)
            self.checks[key] = box
            box.toggled.connect(lambda checked, key=key: self.update_style(**{key: checked}))
            grid.addWidget(box, row, column, 1, 2 if row < 2 else 1)
        self.checks["legal_moves"].setToolTip("Show legal destinations while recording moves.")
        grid.addWidget(QLabel("Square colors"), 1, 0)
        self.swatches = {}
        for row, column, fields in (
            (1, 1, [("light", "Light squares"), ("dark", "Dark squares")]),
            (2, 1, [("last_light", "Last move on light squares"), ("last_dark", "Last move on dark squares")]),
            (2, 3, [("selected", "Selected square")]),
        ):
            strip = QHBoxLayout()
            strip.setSpacing(6)
            grid.addLayout(strip, row, column)
            for key, label in fields:
                button = QToolButton(accessibleName=label)
                button.setFixedSize(42, 28)
                button.clicked.connect(lambda checked, key=key: self.pick_color(key))
                self.swatches[key] = button
                strip.addWidget(button)
            strip.addStretch()
        self.coordinates.currentTextChanged.connect(lambda mode: self.update_style(coordinates=mode))
        self.theme.currentTextChanged.connect(self.set_theme)
        self.pieces.currentTextChanged.connect(lambda name: self.update_style(pieces=name))
        self.size_slider.valueChanged.connect(lambda value: self.update_style(size=value))
        active = next((name for name, value in self.themes.items() if value == style), "")
        self.restore(style, active)

    def restore(self, style, name=""):
        self.theme_name = name
        for combo, value in ((self.theme, style.theme), (self.pieces, style.pieces),
                             (self.coordinates, style.coordinates)):
            with QSignalBlocker(combo):
                combo.setCurrentText(value)
        for key, box in self.checks.items():
            with QSignalBlocker(box):
                box.setChecked(getattr(style, key))
        with QSignalBlocker(self.size_slider):
            self.size_slider.setValue(style.size)
        self.board_style = style
        self.redraw()

    def set_theme(self, name):
        self.update_style(theme=name, light="", dark="", last_light="", last_dark="")

    def open_theme(self, name):
        if name in self.themes:
            self.restore(self.themes[name], name)

    def save_theme(self):
        name, ok = QInputDialog.getText(self, "Save board theme", "Theme name", text=self.theme_name)
        name = name.strip()
        if not ok or not name:
            return
        existing = next((n for n in self.themes if n.casefold() == name.casefold()), None)
        if existing:
            if QMessageBox.question(self, "Update theme", f"Replace “{existing}” with these settings?",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
            name = existing
        self.themes[name] = self.board_style
        if not existing:
            with QSignalBlocker(self.saved):
                self.saved.addItem(name)
        self.restore(self.board_style, name)

    def delete_theme(self):
        name = self.saved.currentText()
        if QMessageBox.question(self, "Delete theme", f"Delete “{name}” from saved themes?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        del self.themes[name]
        with QSignalBlocker(self.saved):
            self.saved.removeItem(self.saved.currentIndex())
        self.restore(self.board_style)

    def pick_color(self, key):
        button = self.swatches[key]
        color = QColorDialog.getColor(button.palette().button().color(), self, button.accessibleName())
        if color.isValid():
            self.update_style(**{key: color.name()})

    def update_style(self, **changes):
        self.board_style = replace(self.board_style, **changes)
        self.redraw()

    def redraw(self):
        saved = self.themes.get(self.theme_name) == self.board_style
        with QSignalBlocker(self.saved):
            self.saved.setCurrentIndex(self.saved.findText(self.theme_name) if saved else -1)
            self.saved.setPlaceholderText(f"{self.theme_name} · Modified" if self.theme_name else "Saved themes")
        self.delete.setEnabled(saved)
        self.percent.setText(f"{self.board_style.size}%")
        light, dark, last_light, last_dark, _ = colors(self.board_style)
        for key, color in (("light", light), ("dark", dark), ("last_light", last_light),
                           ("last_dark", last_dark), ("selected", self.board_style.selected)):
            button = self.swatches[key]
            button.setToolTip(f"{button.accessibleName()}  {color.upper()}")
            button.setStyleSheet(f"QToolButton {{ background: {color}; border: 1px solid palette(mid); "
                                 "border-radius: 5px; } QToolButton:hover, QToolButton:focus { "
                                 "border: 2px solid palette(highlight); }")
        if any((self.board_style.light, self.board_style.dark, self.board_style.last_light,
                self.board_style.last_dark)):
            with QSignalBlocker(self.theme):
                self.theme.setCurrentIndex(-1)
        self.preview.load(board_svg(self.position, chess.WHITE, style=self.board_style,
                                    lastmove=self.position.peek(), selected=chess.C4))
        self.changed.emit(self.board_style)
