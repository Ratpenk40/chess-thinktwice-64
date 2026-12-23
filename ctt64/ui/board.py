import chess.svg
from PySide6.QtCore import Qt, Signal
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import QApplication, QInputDialog

from .appearance import board_svg, piece_svg


class MoveBoard(QSvgWidget):
    played = Signal(str)
    error = Signal(str)

    def __init__(self, position, style=None):
        super().__init__()
        self.setFixedSize(440, 440)
        self.original = position
        self.board_style = style
        self.floating = QSvgWidget(self)
        self.floating.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.show_position(position)

    def show_position(self, board, *, review=False):
        self.position = board
        self.interactive = board is not self.original and not review
        self.source = None
        self.floating.hide()
        self.redraw()

    def set_style(self, style):
        self.board_style = style
        self.redraw()

    def redraw(self):
        lastmove = self.position.peek() if self.position.move_stack else None
        dragging = not self.floating.isHidden()
        self.load(board_svg(self.position, self.original.turn, style=self.board_style,
                            lastmove=lastmove, selected=self.source, hide_piece=dragging))
        if dragging:
            self.floating.setFixedSize(round(self.cell), round(self.cell))
            self.floating.load(piece_svg(self.position.piece_at(self.source), self.board_style))

    @property
    def cell(self):
        # Derive the coordinate margin from the SVG's view box.
        width = self.renderer().viewBoxF().width()
        return self.width() * chess.svg.SQUARE_SIZE / width

    def square_at(self, point):
        margin = (self.width() - 8 * self.cell) / 2
        col = int((point.x() - margin) // self.cell)
        row = int((point.y() - margin) // self.cell)
        if 0 <= col < 8 and 0 <= row < 8:
            return chess.square(col, 7 - row) if self.original.turn else chess.square(7 - col, row)

    def mousePressEvent(self, event):
        if not self.interactive or event.button() != Qt.LeftButton:
            return
        square = self.square_at(event.position())
        if square is None:
            self.show_position(self.position)
        elif self.position.color_at(square) == self.position.turn:
            self.source = square
            self.pressed = event.position()
            self.redraw()

    def mouseMoveEvent(self, event):
        if self.source is None or not event.buttons() & Qt.LeftButton:
            return
        if self.floating.isHidden():
            if (event.position() - self.pressed).manhattanLength() < QApplication.startDragDistance():
                return
            self.floating.show()
            self.redraw()
        self.floating.move(event.position().toPoint() - self.floating.rect().center())

    def mouseReleaseEvent(self, event):
        if self.source is None or event.button() != Qt.LeftButton:
            return
        target = self.square_at(event.position())
        source = self.source
        if source == target and self.floating.isHidden():
            return  # A click selects the piece for a second click.
        board = self.position
        self.show_position(board)
        if target is None or target == source:
            return
        if board.is_game_over():
            self.error.emit("The game has ended. Undo a move or finish recording.")
            return
        try:
            move = board.find_move(source, target)
        except ValueError:
            self.error.emit("Illegal move. Try again.")
            return
        if move.promotion:
            names = ["Queen", "Rook", "Bishop", "Knight"]
            choice, ok = QInputDialog.getItem(self, "Promotion", "Promote to", names, 0, False)
            if not ok:
                return
            move.promotion = chess.PIECE_NAMES.index(choice.lower())
        san = board.san(move)
        board.push(move)
        self.show_position(board)
        self.played.emit(san)
