import unittest

import chess
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ctt64.ui.board import MoveBoard
from ctt64.ui.board_style import BoardStyle


class ThemedMoveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def test_changing_style_preserves_selection_and_recorded_moves(self):
        root = chess.Board()
        board = MoveBoard(root)
        self.addCleanup(board.close)
        board.show_position(root.copy())
        board.show()
        e2, e4 = QPoint(247, 357), QPoint(247, 247)
        QTest.mouseClick(board, Qt.LeftButton, pos=e2)
        board.set_style(BoardStyle(legal_moves=True))
        image = board.grab().toImage()
        # The marker is at the center of e4, which shares its base color with c4.
        self.assertNotEqual(image.pixelColor(image.width() * 9 // 16, image.height() * 9 // 16),
                            image.pixelColor(image.width() * 5 // 16, image.height() * 9 // 16))
        QTest.mouseClick(board, Qt.LeftButton, pos=e4)
        board.set_style(BoardStyle(last_light="#ee1234"))
        image = board.grab().toImage()
        self.assertEqual(image.pixelColor(image.width() * 9 // 16, image.height() * 13 // 16).name(), "#ee1234")
        self.assertEqual(board.position.peek().uci(), "e2e4")
        self.assertFalse(root.move_stack)

    def test_restyling_keeps_the_replay_ply_and_leaves_fixed_boards_read_only(self):
        root = chess.Board()
        board = MoveBoard(root)
        self.addCleanup(board.close)
        board.show()
        board.set_style(BoardStyle(legal_moves=True))
        start = board.grab().toImage()
        QTest.mouseClick(board, Qt.LeftButton, pos=QPoint(247, 357))  # e2
        self.assertEqual(board.grab().toImage(), start)

        replay = root.copy()
        replay.push_san("e4")
        board.show_position(replay, review=True)
        board.set_style(BoardStyle(legal_moves=True, last_light="#bb4411"))
        image = board.grab().toImage()
        self.assertEqual(image.pixelColor(image.width() * 9 // 16, image.height() * 13 // 16).name(), "#bb4411")
        QTest.mouseClick(board, Qt.LeftButton, pos=QPoint(247, 82))  # e7
        self.assertEqual(board.grab().toImage(), image)
        QTest.mouseClick(board, Qt.LeftButton, pos=QPoint(247, 192))  # e5
        self.assertEqual(board.position.peek().uci(), "e2e4")

    def test_black_drag_keeps_hints_and_ignores_the_coordinate_frame(self):
        root = chess.Board()
        root.push_san("e4")
        style = BoardStyle(coordinates="Outside", border=True, legal_moves=True)
        board = MoveBoard(root, style)
        self.addCleanup(board.close)
        board.show_position(root.copy())
        board.show()
        e7, e5 = QPoint(195, 344), QPoint(195, 245)
        self.assertIsNone(board.square_at(QPoint(5, 245)))
        QTest.mousePress(board, Qt.LeftButton, pos=e7)
        marker = board.grab().toImage()
        QTest.mouseMove(board, QPoint(245, 295))
        self.assertTrue(board.floating.isVisible())
        drag = board.grab().toImage()
        target = e5 * drag.devicePixelRatio()
        self.assertEqual(drag.pixelColor(target), marker.pixelColor(target))
        self.assertIsNone(board.square_at(QPoint(5, 245)))
        QTest.mouseRelease(board, Qt.LeftButton, pos=e5)
        self.assertEqual(board.position.peek().uci(), "e7e5")
        self.assertTrue(board.floating.isHidden())
