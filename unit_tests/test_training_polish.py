import sqlite3
import unittest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from ctt64.library.sessions import start_session
from ctt64.library.sync import import_pgn, initialize
from ctt64.training.decision import load
from ctt64.training.window import Training


class TrainingPolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        attempt = start_session(self.db, [(1, 0)], "Shared", 7200, 2, {"ranked": True})
        self.window = Training(self.db, attempt)
        self.addCleanup(self.window.close)
        self.window.show()
        self.app.processEvents()

    def test_small_window_keeps_board_square_and_input_aligned(self):
        w = self.window
        w.resize(800, 550)
        self.app.processEvents()
        self.assertEqual((w.width(), w.height()), (800, 550))
        board = w.board
        self.assertEqual(board.width(), board.height())
        self.assertLess(board.width(), 440)
        for x, y in [(245, 347), (245, 245)]:
            scale = board.width() / 440
            QTest.mouseClick(board, Qt.LeftButton, pos=QPoint(round(x * scale), round(y * scale)))
        self.assertEqual(w.cards[0].move.text(), "e4")
        self.assertTrue(w.rect().contains(w.picker.mapTo(w, w.picker.rect().bottomRight())))

    def test_short_exam_can_give_more_space_to_branches_above_editor(self):
        w = self.window
        w.resize(1180, 750)
        w.branches.click()
        self.app.processEvents()
        height = w.tree.height()
        w.tree_editor.moveSplitter(w.branch_panel.height() + 40, 1)
        self.app.processEvents()
        self.assertGreaterEqual(w.tree.height(), height + 35)
        self.assertGreaterEqual(w.editor.height(), 80)

    def test_keyboard_can_review_a_branch_and_return_to_the_written_move(self):
        w = self.window
        card = w.cards[0]
        QTest.keyClick(w, Qt.Key_Escape)
        self.assertIsNone(w.recording)
        card.move.setText("e4")
        card.lines[0][0].setText("c5 Nf3")
        QTest.keyClick(w, Qt.Key_B, Qt.ControlModifier)
        self.assertTrue(w.tree.hasFocus())
        QTest.keyClick(w.tree, Qt.Key_Down)
        QTest.keyClick(w.tree, Qt.Key_Return)
        self.assertEqual(w.board.position.peek().uci(), "c7c5")
        QTest.keyClick(w.tree, Qt.Key_B, Qt.ControlModifier)
        self.assertTrue(card.move.hasFocus())
        self.assertEqual(card.lines[0][0].text(), "c5 Nf3")

    def test_keyboard_recording_targets_focused_reply_and_stays_off_after_feedback(self):
        w = self.window
        card = w.cards[0]
        QTest.keyClick(w, Qt.Key_Escape)
        card.move.setText("e4")
        card.add_line("c5")
        card.lines[1][0].setFocus()
        QTest.keyClick(card.lines[1][0], Qt.Key_R, Qt.ControlModifier)
        self.assertEqual(w.board.position.peek().uci(), "c7c5")
        scale = w.board.width() / 440
        for x, y in [(347, 398), (296, 296)]:  # g1 to f3
            QTest.mouseClick(w.board, Qt.LeftButton, pos=QPoint(round(x * scale), round(y * scale)))
        self.assertEqual(card.lines[1][0].text(), "c5 Nf3")
        QTest.keyClick(w, Qt.Key_Backspace, Qt.AltModifier)
        self.assertEqual(card.lines[1][0].text(), "c5")
        QTest.keyClick(w, Qt.Key_R, Qt.ControlModifier)
        self.assertIsNone(w.recording)
        w.persist("submitted")
        QTest.keyClick(w, Qt.Key_R, Qt.ControlModifier)
        self.assertIsNone(w.recording)
        self.assertTrue(card.move.isReadOnly())

    def test_keyboard_add_candidate_keeps_last_editor_visible_and_saves_on_exit(self):
        w = self.window
        w.resize(800, 550)
        for _ in range(4):
            QTest.keyClick(w, Qt.Key_N, Qt.ControlModifier)
            self.app.processEvents()
        self.assertEqual(len(w.cards), 5)
        last = w.cards[-1].move
        self.assertTrue(last.hasFocus())
        self.assertFalse(last.visibleRegion().isEmpty())
        last.setText("c4")
        QTest.keyClick(last, Qt.Key_S, Qt.ControlModifier)
        self.assertFalse(w.isVisible())
        saved, _, status = load(self.db, w.attempt)
        self.assertEqual((saved[-1]["move"], status), ("c4", "draft"))

    def test_keyboard_exam_navigation_saves_before_moving_and_respects_boundaries(self):
        import_pgn(self.db, "1. c4 e5 2. Nc3 *", False)
        attempt = start_session(self.db, [(1, 0), (2, 2)], "Shared", 7200, 2, {"ranked": True})
        w = Training(self.db, attempt)
        self.addCleanup(w.close)
        w.show()
        self.app.processEvents()
        visits = []
        w.navigate.connect(visits.append)
        w.cards[0].move.setText("e4")
        QTest.keyClick(w, Qt.Key_Left, Qt.AltModifier)
        self.assertEqual(visits, [])
        QTest.keyClick(w, Qt.Key_Right, Qt.AltModifier)
        self.assertEqual(visits, [w.attempts[1]])
        self.assertEqual(load(self.db, attempt)[0][0]["move"], "e4")

    def test_numbered_exam_buttons_show_answer_state_and_visit_another_position(self):
        import_pgn(self.db, "1. c4 e5 2. Nc3 *", False)
        attempt = start_session(self.db, [(1, 0), (2, 2)], "Shared", 7200, 2, {"ranked": True})
        window = Training(self.db, attempt)
        self.addCleanup(window.close)
        window.show()
        self.app.processEvents()
        buttons = {b.accessibleName(): b for b in window.findChildren(QPushButton) if b.isVisible()}
        self.assertIn("Position 1 · Blank", buttons)
        window.cards[0].move.setText("e4")
        self.assertIn("Answered", buttons["Position 1 · Blank"].accessibleName())
        visits = []
        window.navigate.connect(visits.append)
        buttons["Position 2 · Blank"].click()
        self.assertEqual(visits, [window.attempts[1]])
        self.assertEqual(load(self.db, attempt)[0][0]["move"], "e4")

    def test_initial_window_fits_the_available_screen(self):
        available = self.window.screen().availableGeometry()
        self.assertLessEqual(self.window.width(), available.width())
        self.assertLessEqual(self.window.height(), available.height())

    def test_narrow_window_stacks_editor_under_the_board(self):
        w = self.window
        w.resize(540, 460)
        self.app.processEvents()
        editor_top = w.editor.mapTo(w, QPoint()).y()
        board_bottom = w.board.mapTo(w, w.board.rect().bottomRight()).y()
        self.assertGreater(editor_top, board_bottom)
        self.assertGreaterEqual(w.editor.height(), 160)
