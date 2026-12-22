"""Window and on-screen chessboard colors. Printed worksheets keep their own palette."""

import chess.svg
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget


def apply_theme(home: QWidget, dark: bool):
    palette = QPalette()
    for role, night, day in (
        (QPalette.Window, "#151917", "#f8f9fc"),
        (QPalette.Base, "#202723", "#ffffff"),
        (QPalette.Button, "#2a332d", "#e9eff8"),
        (QPalette.Highlight, "#97d9a3", "#2460bc"),
        (QPalette.HighlightedText, "#112818", "#ffffff"),
        (QPalette.PlaceholderText, "#aebbb4", "#586979"),
    ):
        palette.setColor(role, QColor(night if dark else day))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(role, QColor("#f2f5f3" if dark else "#172736"))
        palette.setColor(QPalette.Disabled, role, QColor("#929e96" if dark else "#687788"))
    # Qt resolves palette() when it applies the style sheet to each widget.
    home.setStyleSheet("")
    QApplication.setPalette(palette)
    home.setPalette(palette)
    home.setStyleSheet("""
        QFrame#sidebar { background: palette(base); }
        QLabel#brand { font-size: 20px; font-weight: bold; }
        QLabel#heading { font-size: 26px; font-weight: bold; }
        QLabel#section { font-size: 17px; font-weight: bold; }
        QComboBox, QSpinBox, QLineEdit { min-height: 26px; }
        QPushButton { padding: 8px 14px; border-radius: 6px; background: palette(button); }
        #sidebar QPushButton { text-align: left; background: transparent; }
        #sidebar QPushButton:hover { background: palette(button); }
        #sidebar QPushButton:checked, QPushButton#primary:enabled {
            background: palette(highlight); color: palette(highlighted-text); font-weight: bold;
        }
        QPushButton:focus { border: 1px solid palette(text); padding: 7px 13px; }
    """)


def board_svg(board: chess.Board, orientation: chess.Color, *, lastmove=None, fill=None) -> bytes:
    dark = QApplication.palette().window().color().lightness() < 128
    colors = {
        "square light": "#f2d7b0" if dark else "#ebf0f4",
        "square dark": "#b77c51" if dark else "#8aabc2",
        "square light lastmove": "#e6d693" if dark else "#c4e1da",
        "square dark lastmove": "#a9ad61" if dark else "#68aaac",
    }
    return chess.svg.board(board, orientation=orientation, colors=colors,
                           lastmove=lastmove, fill=fill or {}).encode()
