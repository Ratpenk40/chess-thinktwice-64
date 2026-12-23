import sqlite3
import unittest
from unittest.mock import patch

from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QDialog, QToolButton

from ctt64.analysis.review import Comparison, compare
from ctt64.library.sessions import LOCAL_PGN, start_session
from ctt64.library.sync import import_pgn, initialize, save_board_preferences
from ctt64.training.decision import save
from ctt64.training.window import Training
from ctt64.ui.board_editor import BoardEditor


class ReviewBoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        self.attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        save(self.db, self.attempt, [dict(move="e4", reason="Space", final=True,
                                         lines=[["e5 Nf3", "Develop"]])], 12, "submitted")
        save_board_preferences(self.db, LOCAL_PGN, dict(dark="#287141"), {})

    def board_colors(self, dialog, *other_boards):
        colors = []
        for board in (dialog.overview.board, dialog.branches.board, *dialog.linked.boards, dialog.board, *other_boards):
            image = QImage(320, 320, QImage.Format_RGB32)
            with QPainter(image) as painter:
                board.renderer().render(painter)
            # d4 is empty on every displayed line.
            colors.append(image.pixelColor(140, 180).name())
        return colors

    def test_review_uses_the_saved_board_for_the_attempts_player(self):
        def inspect(dialog):
            self.assertEqual(self.board_colors(dialog), ["#287141"] * 5)
            return 0

        with patch("ctt64.analysis.review.run_engine", return_value=None), patch.object(Comparison, "exec", inspect):
            compare(None, self.db, self.attempt)

    def test_preview_and_cancel_on_any_tab_preserve_moves_and_notes(self):
        summary = Training(self.db, self.attempt)
        self.addCleanup(summary.close)
        summary.history.setCurrentIndex(2)

        def inspect(dialog):
            dialog.show()
            buttons = [b for b in dialog.findChildren(QToolButton) if b.accessibleName() == "Board appearance"]
            self.assertEqual(len(buttons), 1)
            for tab in range(dialog.views.count()):
                dialog.views.setCurrentIndex(tab)
                self.assertTrue(buttons[0].isVisible())
            tree = dialog.branches.tree
            node = tree.topLevelItem(0).child(0).child(0).child(0)
            tree.setCurrentItem(node)
            dialog.linked.next.click()
            dialog.step(1)
            fens = [dialog.fen, dialog.branches.fen, *dialog.linked.fens]
            seen = []

            def preview(popup):
                popup.findChild(BoardEditor).theme.setCurrentText("Forest")
                seen.extend(self.board_colors(dialog, summary.board))
                return QDialog.Rejected

            with patch.object(QDialog, "exec", preview):
                buttons[0].click()
            self.assertEqual(seen, ["#437468"] * 6)
            self.assertEqual(self.board_colors(dialog, summary.board), ["#287141"] * 6)
            self.assertEqual(summary.history.currentIndex(), 2)
            self.assertEqual([dialog.fen, dialog.branches.fen, *dialog.linked.fens], fens)
            self.assertIs(tree.currentItem(), node)
            self.assertIn("Develop", dialog.branches.notes.toPlainText())
            return 0

        with patch("ctt64.analysis.review.run_engine", return_value=None), patch.object(Comparison, "exec", inspect):
            compare(summary, self.db, self.attempt)
