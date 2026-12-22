"""Window and on-screen chessboard colors. Printed worksheets keep their own palette."""

from pathlib import Path

import chess.svg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton, QWidget


ASSETS = Path(__file__).resolve().parents[2] / "assets"
COMBO_STYLE = """
    /* The native menu delegate can paint selected text on the ordinary background. */
    QComboBox { combobox-popup: 0; }
    QComboBox QAbstractItemView { padding: 4px; border: 1px solid palette(mid); outline: none; }
    QComboBox QAbstractItemView::item { min-height: 28px; }
    QComboBox::drop-down { width: 24px; border: none; }
    QComboBox::down-arrow { image: url("%s"); width: 11px; height: 8px; }
""" % (ASSETS / "chevron.svg").as_posix()


class FullScreenSwitch(QCheckBox):
    def __init__(self, window):
        super().__init__("Full screen", window)
        self.setToolTip("Switch between full screen and windowed mode (F11)")
        QShortcut("F11", window, activated=self.toggle)
        self.toggled.connect(self.apply_mode)

    def follow(self, switch):
        self.setChecked(switch.isChecked())
        switch.toggled.connect(self.setChecked)
        self.toggled.connect(switch.setChecked)

    def apply_mode(self, enabled):
        self.window().setWindowState(Qt.WindowFullScreen if enabled else Qt.WindowNoState)


class ThemeSwitch(QCheckBox):
    def __init__(self):
        super().__init__("Dark mode")
        self.setStyleSheet("""
            QCheckBox { spacing: 9px; }
            QCheckBox::indicator { width: 34px; height: 18px; border: none; }
        """)

    def paintEvent(self, event):
        super().paintEvent(event)
        colors = self.palette()
        y = (self.height() - 18) // 2
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(colors.highlight() if self.isChecked() else colors.placeholderText())
            painter.drawRoundedRect(0, y, 34, 18, 9, 9)
            painter.setBrush(colors.base())
            painter.drawEllipse(18 if self.isChecked() else 2, y + 2, 14, 14)


def apply_theme(home: QWidget, dark: bool):
    palette = QPalette()
    for role, night, day in (
        (QPalette.Window, "#141819", "#f5f8fc"),
        (QPalette.Base, "#1e2427", "#ffffff"),
        (QPalette.Button, "#283135", "#e8eef6"),
        (QPalette.Mid, "#364248", "#d7e0eb"),
        (QPalette.Highlight, "#80d8df", "#176880"),
        (QPalette.HighlightedText, "#0e2630", "#ffffff"),
        (QPalette.Link, "#bbaaf7", "#6458a6"),
        (QPalette.PlaceholderText, "#a3b1b8", "#546781"),
    ):
        palette.setColor(role, QColor(night if dark else day))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(role, QColor("#eef1f8" if dark else "#1c2437"))
        palette.setColor(QPalette.Disabled, role, QColor("#939caf" if dark else "#687288"))
    # Qt resolves palette() when it applies the style sheet to each widget.
    home.setStyleSheet("")
    QApplication.setPalette(palette)
    home.setPalette(palette)
    paths = {
        "Home": "M3 10L12 3L21 10V21H15V14H9V21H3Z",
        "New session": "M4 4H20V20H4Z M12 8V16 M8 12H16",
        "History": "M3 5V10H8 M3 10A9 9 0 1 1 5 18 M12 7V12L16 15",
        "Statistics": "M4 20H21 M6 16V11 M12 16V4 M18 16V8",
        "Games": "M4 4H20V20H4Z M4 9H20 M4 14H20 M10 9V20",
        "Settings": "M3 7H7 M11 7H21 M3 17H13 M17 17H21 M7 5H11V9H7Z M13 15H17V19H13Z",
    }
    for button in home.sidebar.findChildren(QPushButton):
        if button.text() in paths:
            svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 24 24">'
                   f'<path d="{paths[button.text()]}" fill="none" stroke="{palette.placeholderText().color().name()}"'
                   ' stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/></svg>')
            pixmap = QPixmap()
            pixmap.loadFromData(svg.encode())
            button.setIcon(QIcon(pixmap))
    home.setStyleSheet(COMBO_STYLE + """
        QFrame#sidebar { background: palette(base); border-right: 1px solid palette(mid); }
        QFrame#card { background: palette(base); border: 1px solid palette(mid); border-radius: 11px; }
        QLabel#heading { font-size: 27px; font-weight: 600; }
        QLabel#section { font-size: 18px; font-weight: 600; }
        QLabel#muted { color: palette(placeholder-text); }
        QLabel#eyebrow { color: palette(highlight); font-size: 11px; font-weight: 600; letter-spacing: 2px; }
        QComboBox, QLineEdit { min-height: 32px; padding: 0 9px; background: palette(base);
                              border: 1px solid palette(mid); border-radius: 6px; }
        QComboBox QLineEdit, QSpinBox QLineEdit { padding: 0; border: none; min-height: 0; background: transparent; }
        QComboBox:focus, QLineEdit:focus { border-color: palette(highlight); }
        QSpinBox { min-height: 30px; }
        QPushButton { padding: 8px 12px; border: 1px solid palette(mid); border-radius: 6px;
                      background: palette(base); font-weight: 500; }
        QPushButton:hover { background: palette(button); border-color: palette(highlight); }
        #sidebar QPushButton { text-align: left; background: transparent; border-color: transparent; padding: 7px 12px; }
        #sidebar QPushButton:hover, #sidebar QPushButton:checked { background: palette(button); }
        #sidebar QPushButton:checked { color: palette(highlight); font-weight: bold; }
        #sidebar QPushButton#newPlayer, QPushButton#link:enabled { color: palette(highlight); }
        QPushButton#link:disabled { color: palette(placeholder-text); background: palette(window); }
        QPushButton#primary:enabled {
            background: palette(highlight); color: palette(highlighted-text); border-color: palette(highlight); font-weight: 600;
        }
        QPushButton#primary:hover, QPushButton:focus, #sidebar QPushButton:focus { border-color: palette(link); }
        QTableWidget { border: 1px solid palette(mid); background: palette(base); }
        QScrollBar:vertical { width: 10px; }
    """)


def board_svg(board: chess.Board, orientation: chess.Color, *, lastmove=None, fill=None, arrows=()) -> bytes:
    dark = QApplication.palette().window().color().lightness() < 128
    colors = {
        "square light": "#f2d7b0" if dark else "#ebf0f4",
        "square dark": "#b77c51" if dark else "#8aabc2",
        "square light lastmove": "#e6d693" if dark else "#c4e1da",
        "square dark lastmove": "#a9ad61" if dark else "#68aaac",
    }
    svg = chess.svg.board(board, orientation=orientation, colors=colors, coordinates=False,
                          lastmove=lastmove, fill=fill or {}, arrows=arrows)
    # Place coordinates inside the squares so the whole board stays playable.
    cell = chess.svg.SQUARE_SIZE
    ink = ("#885333" if dark else "#42637e", "#ffffff")
    labels = []
    for i in range(8):
        file = chess.FILE_NAMES[i if orientation else 7 - i]
        rank = chess.RANK_NAMES[7 - i if orientation else i]
        labels.append(f'<text x="1.5" y="{i * cell + 7}" fill="{ink[i % 2]}">{rank}</text>')
        labels.append(f'<text x="{(i + 1) * cell - 6}" y="{8 * cell - 2}" fill="{ink[1 - i % 2]}">{file}</text>')
    return (svg.removesuffix("</svg>") + '<g font-family="Segoe UI" font-size="7" font-weight="bold">'
            + "".join(labels) + "</g></svg>").encode()
