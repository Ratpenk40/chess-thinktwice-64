"""Window and on-screen chessboard colors. Printed worksheets keep their own palette."""

from functools import lru_cache
from pathlib import Path
from xml.dom import minidom

import chess.svg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton, QWidget

from .board_style import BoardStyle, colors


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


@lru_cache(maxsize=4)
def piece_shapes(name):
    if name == "Classic":
        nodes = [minidom.parseString(chess.svg.piece(chess.Piece(kind, side))).documentElement.firstChild
                 for side in chess.COLORS for kind in chess.PIECE_TYPES]
    else:
        sprite = minidom.parse(str(ASSETS / "pieces" / f"{name.lower()}.svg"))
        nodes = sprite.getElementsByTagName("g")
    shapes = {}
    for node in nodes:
        key = node.getAttribute("id")
        node.removeAttribute("id")
        shapes[key] = node.toxml()
    return shapes


@lru_cache(maxsize=104)
def piece_definitions(name, size):
    # Match python-chess's square units and piece IDs so its arrows stay above the pieces.
    cell = chess.svg.SQUARE_SIZE
    inset = cell * (100 - size) / 200
    scale = (cell - 2 * inset) / (cell if name == "Classic" else 100)
    return {key: f'<g id="{key}" transform="translate({inset} {inset}) scale({scale})">{body}</g>'
            for key, body in piece_shapes(name).items()}


def piece_svg(piece, style=None):
    style = style or BoardStyle(pieces="Classic", size=100)
    key = f"{chess.COLOR_NAMES[piece.color]}-{chess.PIECE_NAMES[piece.piece_type]}"
    body = piece_definitions(style.pieces, style.size)[key]
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45">{body}</svg>'.encode()


def board_svg(board: chess.Board, orientation: chess.Color, *, style=None, lastmove=None,
              selected=None, hide_piece=False, fill=None, arrows=()) -> bytes:
    style = style or BoardStyle(theme="Automatic", pieces="Classic", size=100)
    light, dark, last_light, last_dark, label_color = colors(style)
    palette = {"square light": light, "square dark": dark, "square light lastmove": last_light,
               "square dark lastmove": last_dark, "margin": "#17263c"}
    if selected is not None and style.selection:
        fill = {selected: style.selected}
    shown = board
    if hide_piece and selected is not None:
        shown = board.copy(stack=False)
        shown.remove_piece_at(selected)
    svg = chess.svg.board(shown, orientation=orientation, colors=palette, coordinates=False,
                          lastmove=lastmove if style.last_move else None, fill=fill or {}, arrows=arrows)
    if shown.occupied and (style.pieces != "Classic" or style.size != 100):
        definitions = piece_definitions(style.pieces, style.size)
        svg = svg.partition("<defs>")[0] + "<defs>" + "".join(definitions.values()) + svg[svg.index("</defs>"):]
    cell = chess.svg.SQUARE_SIZE
    outside = style.coordinates == "Outside"
    margin = (15 if outside else 0) + (4 if style.border else 0)
    if margin:
        size = 8 * cell + 2 * margin
        frame = f'<rect x="{-margin}" y="{-margin}" width="{size}" height="{size}" fill="#17263c"/>'
        svg = svg.replace(f'viewBox="0 0 {8 * cell} {8 * cell}">',
                          f'viewBox="{-margin} {-margin} {size} {size}">{frame}', 1)
    ink = (label_color, "#192638" if style.dark and QColor(dark).lightness() > 160 else "#ffffff")
    labels = []
    if style.legal_moves and selected is not None:
        targets = {move.to_square: board.is_capture(move)
                   for move in board.generate_legal_moves(from_mask=chess.BB_SQUARES[selected])}
        for target, capture in targets.items():
            col, row = chess.square_file(target), chess.square_rank(target)
            x = (col + .5 if orientation else 7.5 - col) * cell
            y = (7.5 - row if orientation else row + .5) * cell
            mark = 'r="20" stroke="#075655" stroke-width="3" fill="none"' if capture else 'r="6" fill="#075655"'
            labels.append(f'<circle data-square="{chess.square_name(target)}" cx="{x}" cy="{y}" {mark} opacity=".7"/>')
    if style.coordinates != "Hidden":
        for i in range(8):
            file = chess.FILE_NAMES[i if orientation else 7 - i]
            rank = chess.RANK_NAMES[7 - i if orientation else i]
            if outside:
                labels.append(f'<text x="-10" y="{i * cell + 26}" fill="#ffffff">{rank}</text>')
                labels.append(f'<text x="{i * cell + 20}" y="{8 * cell + 11}" fill="#ffffff">{file}</text>')
            else:
                labels.append(f'<text x="1.5" y="{i * cell + 7}" fill="{ink[i % 2]}">{rank}</text>')
                labels.append(f'<text x="{(i + 1) * cell - 6}" y="{8 * cell - 2}" fill="{ink[1 - i % 2]}">{file}</text>')
    return (svg.removesuffix("</svg>") + f'<g font-family="Segoe UI" font-size="{9 if outside else 7}" font-weight="bold">'
            + "".join(labels) + "</g></svg>").encode()
