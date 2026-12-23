"""One player's board settings, shared by open training and review windows."""

import sqlite3
from dataclasses import asdict

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QMessageBox, QScrollArea, QToolButton, QVBoxLayout

from ctt64.library.sync import board_preferences, save_board_preferences
from .board_editor import BoardEditor
from .board_style import BoardStyle


class BoardSettings(QObject):
    changed = Signal(object)

    def __init__(self, db, player):
        super().__init__()
        self.db = db
        self.player = player
        style, themes = board_preferences(db, player)
        if not player and not style:
            style = {"theme": "Automatic"}
        self.current = BoardStyle(**style)
        self.themes = {name: BoardStyle(**values) for name, values in themes.items()}

    def editor(self):
        editor = BoardEditor(self.current, self.themes)
        editor.changed.connect(self.changed)
        return editor

    def save(self, editor):
        if (editor.board_style, editor.themes) == (self.current, self.themes):
            return True
        try:
            save_board_preferences(self.db, self.player, asdict(editor.board_style),
                                   {name: asdict(style) for name, style in editor.themes.items()})
        except sqlite3.Error as error:
            QMessageBox.warning(editor, "Board appearance", f"Could not save board settings. Please retry. {error}")
            return False
        self.current = editor.board_style
        self.themes = editor.themes.copy()
        return True

    def edit(self, parent):
        dialog = QDialog(parent)
        dialog.setWindowTitle("Board appearance")
        layout = QVBoxLayout(dialog)
        editor = self.editor()
        page = QScrollArea(widgetResizable=True, frameShape=QScrollArea.NoFrame)
        page.setWidget(editor)
        layout.addWidget(page)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        available = dialog.screen().availableGeometry()
        dialog.resize(min(620, available.width() - 40), min(570, available.height() - 70))
        if not dialog.exec() or not self.save(editor):
            self.changed.emit(self.current)
        dialog.deleteLater()


def palette_button(settings, parent):
    button = QToolButton(accessibleName="Board appearance", toolTip="Board appearance")
    color = parent.palette().text().color().name()
    icon = QPixmap()
    icon.loadFromData(f'''<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">
        <path d="M12 2a10 10 0 1 0 0 20c4 0-2-6 3-6h2c9 0 5-14-5-14Z"
              stroke="{color}" stroke-width="1.7" fill="none"/>
        <g fill="{color}"><circle cx="6.4" cy="12.8" r="1.5"/><circle cx="8" cy="7.8" r="1.5"/>
        <circle cx="13" cy="6.5" r="1.5"/><circle cx="17.5" cy="10" r="1.5"/></g></svg>'''.encode())
    button.setIcon(QIcon(icon))
    button.setCursor(Qt.PointingHandCursor)
    button.clicked.connect(lambda: settings.edit(parent))
    return button
