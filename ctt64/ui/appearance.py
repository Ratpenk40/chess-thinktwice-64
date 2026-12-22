"""Window and on-screen chessboard colors. Printed worksheets keep their own palette."""

import chess.svg
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget


def apply_theme(home: QWidget, dark: bool):
    palette = QPalette()
    for role, night, day in (
        (QPalette.Window, "#14171e", "#f6f7fb"),
        (QPalette.Base, "#1d212c", "#ffffff"),
        (QPalette.Button, "#2b3040", "#e6eaf4"),
        (QPalette.Highlight, "#78d7e3", "#17667c"),
        (QPalette.HighlightedText, "#0e2630", "#ffffff"),
        (QPalette.Link, "#b7a5fa", "#65509e"),
        (QPalette.PlaceholderText, "#adb6c7", "#596275"),
    ):
        palette.setColor(role, QColor(night if dark else day))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(role, QColor("#eef1f8" if dark else "#1c2437"))
        palette.setColor(QPalette.Disabled, role, QColor("#939caf" if dark else "#687288"))
    # Qt resolves palette() when it applies the style sheet to each widget.
    home.setStyleSheet("")
    QApplication.setPalette(palette)
    home.setPalette(palette)
    home.setStyleSheet("""
        QFrame#sidebar { background: palette(base); }
        QLabel#heading { font-size: 26px; font-weight: bold; }
        QLabel#section { font-size: 17px; font-weight: bold; }
        QComboBox, QSpinBox, QLineEdit { min-height: 26px; }
        QPushButton { padding: 8px 14px; border-radius: 6px; background: palette(button); }
        #sidebar QPushButton { text-align: left; background: transparent; }
        #sidebar QPushButton:hover { background: palette(button); }
        #sidebar QPushButton:checked, QPushButton#primary:enabled {
            background: palette(highlight); color: palette(highlighted-text); font-weight: bold;
        }
        QPushButton:focus { border: 1px solid palette(link); padding: 7px 13px; }
    """)


def board_svg(board: chess.Board, orientation: chess.Color, *, lastmove=None, fill=None, arrows=()) -> bytes:
    dark = QApplication.palette().window().color().lightness() < 128
    colors = {
        "square light": "#f2d7b0" if dark else "#ebf0f4",
        "square dark": "#b77c51" if dark else "#8aabc2",
        "square light lastmove": "#e6d693" if dark else "#c4e1da",
        "square dark lastmove": "#a9ad61" if dark else "#68aaac",
    }
    return chess.svg.board(board, orientation=orientation, colors=colors,
                           lastmove=lastmove, fill=fill or {}, arrows=arrows).encode()
