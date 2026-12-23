import unittest
from dataclasses import replace
from xml.etree import ElementTree

import chess
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from ctt64.ui.appearance import board_svg, piece_svg
from ctt64.ui.board_style import BoardStyle, PIECES


class BoardStyleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def test_all_piece_sets_appear_on_the_board_and_scale_like_the_dragged_piece(self):
        def render(svg, size):
            image = QImage(size, size, QImage.Format_ARGB32)
            image.fill(0)
            with QPainter(image) as painter:
                QSvgRenderer(svg).render(painter)
            return image

        board = chess.Board(None)
        knight = chess.Piece.from_symbol("N")
        board.set_piece_at(chess.D4, knight)
        images = []
        for pieces in PIECES:
            style = BoardStyle(pieces=pieces, coordinates="Hidden", size=100)
            full = render(board_svg(board, chess.WHITE, style=style), 800).copy(300, 400, 100, 100)
            small = replace(style, size=75)
            scaled = render(board_svg(board, chess.WHITE, style=small), 800).copy(300, 400, 100, 100)
            self.assertFalse(full == scaled, pieces)
            self.assertFalse(any(image == full for image in images), pieces)
            images.append(full)
            floating = render(piece_svg(knight, small), 100)
            self.assertTrue(floating.pixelColor(50, 65).alpha() > 0)
            for x in range(0, 100, 4):
                for y in range(0, 100, 4):
                    if floating.pixelColor(x, y).alpha() == 255:
                        self.assertEqual(floating.pixelColor(x, y), scaled.pixelColor(x, y))

    def test_custom_board_colors_override_only_the_selected_colors(self):
        board = chess.Board()
        move = board.push_san("d4")
        style = BoardStyle(theme="Forest", light="#fcffee", last_dark="#138988")
        svg = board_svg(board, chess.WHITE, style=style, lastmove=move).decode()
        for color in ("#fcffee", "#437468", "#138988"):
            self.assertIn(color, svg)
        self.assertNotIn("#dae7d6", svg)

    def test_move_targets_follow_rotation_and_do_not_change_position(self):
        board = chess.Board()
        for san in "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6".split():
            board.push_san(san)
        fen = board.fen()
        style = BoardStyle(legal_moves=True, selection=False)
        svg = board_svg(board, chess.BLACK, style=style, selected=chess.C4, hide_piece=True)
        root = ElementTree.fromstring(svg)
        targets = {node.get("data-square"): node for node in root.iter() if node.get("data-square")}
        self.assertEqual(set(targets), {"a6", "b5", "b3", "d5", "e6", "f7", "d3", "e2", "f1"})
        self.assertEqual(float(targets["f7"].get("cx")), 2.5 * chess.svg.SQUARE_SIZE)
        self.assertEqual(float(targets["f7"].get("cy")), 6.5 * chess.svg.SQUARE_SIZE)
        self.assertEqual(targets["f7"].get("fill"), "none")
        self.assertEqual(board.fen(), fen)
        self.assertNotIn(b"data-square", board_svg(board, chess.BLACK, style=style))

    def test_outside_labels_and_border_leave_a_margin_around_the_playable_squares(self):
        board = chess.Board()
        for coords, border, margin, count in (("Hidden", False, 0, 0), ("Hidden", True, 4, 0),
                                              ("Outside", False, 15, 16), ("Inside", True, 4, 16)):
            style = BoardStyle(coordinates=coords, border=border)
            root = ElementTree.fromstring(board_svg(board, chess.WHITE, style=style))
            self.assertEqual(float(root.get("viewBox").split()[-1]), 360 + 2 * margin)
            self.assertEqual(len(list(root.iter("{http://www.w3.org/2000/svg}text"))), count)
