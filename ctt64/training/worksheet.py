import chess.svg
from PySide6.QtCore import QRectF
from PySide6.QtGui import QFont, QPainter
from PySide6.QtSvg import QSvgRenderer

from ctt64.library.sessions import encounter_text
from .decision import context, game_heading, position


def draw_exam(printer, db, attempts, preceding):
    # Two equal slots on a portrait sheet, scaled to the printable area.
    session, player = db.execute("""
        SELECT session_id, owner FROM attempts JOIN sessions ON session_id=sessions.id WHERE attempts.id=?
    """, (attempts[0],)).fetchone()
    painter = QPainter(printer)
    if not painter.isActive():
        raise OSError("Could not start printing. Check the selected printer.")
    try:
        scale = min(printer.width() / 1000, printer.height() / 1360)
        painter.translate((printer.width() - 1000 * scale) / 2, (printer.height() - 1360 * scale) / 2)
        painter.scale(scale, scale)
        font = QFont("Segoe UI")
        for index, attempt in enumerate(attempts):
            if index and index % 2 == 0 and not printer.newPage():
                raise OSError("Could not print the next page. Check the printer and retry.")
            board = position(db, attempt)
            side = "White" if board.turn else "Black"
            painter.save()
            painter.translate(20, 680 * (index % 2))
            font.setPixelSize(28)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(0, 34, f"Position {index + 1} of {len(attempts)}   ·   {side} to move")
            painter.drawText(675, 34, f"Session {session}")
            font.setPixelSize(20)
            font.setBold(False)
            painter.setFont(font)
            painter.drawText(0, 65, game_heading(db, attempt))
            painter.drawText(0, 94, context(board, preceding))
            painter.drawText(675, 94, encounter_text(db, player, session, board))
            svg = chess.svg.board(board, orientation=board.turn,
                                  colors={"square light": "#ffffff", "square dark": "#bcbcbc"})
            QSvgRenderer(svg.encode()).render(painter, QRectF(0, 111, 476, 476))
            y = 126
            for label, lines in (("Final move", 1), ("Reason", 2), ("Candidate moves", 2),
                                 ("Replies and continuations", 3), ("Notes", 2)):
                painter.drawText(510, y, label)
                for _ in range(lines):
                    y += 36
                    painter.drawLine(510, y, 960, y)
                y += 38
            painter.drawText(0, 642, "Time spent")
            painter.drawLine(125, 645, 210, 645)
            painter.drawText(220, 642, "min")
            painter.drawLine(275, 645, 350, 645)
            painter.drawText(360, 642, "sec")
            painter.restore()
    finally:
        painter.end()
