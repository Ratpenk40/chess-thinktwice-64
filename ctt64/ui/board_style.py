"""Board options shared by the appearance editor and on-screen boards."""

from dataclasses import dataclass

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication


# Light and dark squares, last move on each square color, coordinate ink.
PALETTES = {
    "Classic": ("#eeeed2", "#769656", "#f6ec86", "#b8c451", "#465c2d"),
    "Walnut": ("#f4dfc1", "#94664d", "#efd380", "#b7a052", "#68402f"),
    "Ocean": ("#ebf0f4", "#8aabc2", "#c4e1da", "#68aaac", "#42637e"),
    "Tournament": ("#f2d7b0", "#b77c51", "#e6d693", "#a9ad61", "#885333"),
    "Slate": ("#e6e9ed", "#85909e", "#b7e3e1", "#569aab", "#465261"),
    "Forest": ("#dae7d6", "#437468", "#e7df8c", "#9fae58", "#285448"),
    "Midnight": ("#8a9bb6", "#475371", "#9fc8d4", "#508da6", "#202e48"),
    "CTT64": ("#e0e0f9", "#8179ac", "#a1eeef", "#57b9c5", "#534585"),
}
PIECES = ("Classic", "Minimal", "Carved", "Pixel")


@dataclass(frozen=True)
class BoardStyle:
    theme: str = "Ocean"
    pieces: str = "Minimal"
    size: int = 95
    coordinates: str = "Inside"
    border: bool = False
    last_move: bool = True
    selection: bool = True
    legal_moves: bool = False
    light: str = ""
    dark: str = ""
    last_light: str = ""
    last_dark: str = ""
    selected: str = "#ebcd55"

    def __post_init__(self):
        if self.pieces not in PIECES or not 75 <= self.size <= 100:
            raise ValueError("Unknown piece set or invalid piece size.")


def colors(style: BoardStyle):
    theme = style.theme
    if theme == "Automatic":
        theme = "Tournament" if QApplication.palette().window().color().lightness() < 128 else "Ocean"
    light, dark, last_light, last_dark, ink = PALETTES.get(theme, PALETTES["Ocean"])
    if style.light:
        ink = "#17263c" if QColor(style.light).lightness() >= 128 else "#ffffff"
    return (style.light or light, style.dark or dark, style.last_light or last_light,
            style.last_dark or last_dark, ink)
