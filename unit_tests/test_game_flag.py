import sqlite3
import sys
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QCheckBox, QMessageBox, QPushButton

from ctt64.analysis.review import Comparison, compare
from ctt64.library.sessions import LOCAL_PGN, eligible, start_session
from ctt64.library.sync import import_pgn, initialize
from ctt64.training.decision import load, save
from ctt64.training.window import Training


class GameFlagTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        import_pgn(self.db, "1. d4 d5 2. c4 *", False)
        self.attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        self.answer = dict(move="c4", final=True, reason="Space", lines=[])
        save(self.db, self.attempt, [self.answer], 12, "submitted")
        self.summary = Training(self.db, self.attempt)
        self.addCleanup(self.summary.close)
        self.summary.show()

    def test_exclude_a_game_independently_of_the_position(self):
        boxes = {box.text(): box for box in self.summary.findChildren(QCheckBox) if box.isVisible()}
        self.assertIn("Exclude game", boxes)
        boxes["Exclude game"].click()
        self.assertFalse(boxes["Exclude position"].isChecked())
        self.assertEqual(set(eligible(self.db, LOCAL_PGN, -sys.maxsize, sys.maxsize, "", 0)), {2})
        self.summary.close()
        reopened = Training(self.db, self.attempt)
        self.addCleanup(reopened.close)
        boxes = {box.text(): box for box in reopened.findChildren(QCheckBox)}
        self.assertTrue(boxes["Exclude game"].isChecked())
        boxes["Exclude position"].click()
        boxes["Exclude game"].click()
        games = eligible(self.db, LOCAL_PGN, -sys.maxsize, sys.maxsize, "", 0)
        self.assertEqual({g: [p for p, _ in moves] for g, moves in games.items()}, {1: [2], 2: [2]})
        self.assertEqual(load(self.db, self.attempt), ([self.answer], 12, "submitted"))

    def test_comparison_can_restore_a_game_and_updates_the_summary(self):
        self.summary.exclude_game.click()

        def inspect(dialog):
            dialog.resize(760, 500)
            dialog.show()
            self.app.processEvents()
            flags = {b.text(): b for b in dialog.findChildren(QCheckBox) if b.isVisible()}
            self.assertIn("Exclude game", flags)
            box = flags["Exclude game"]
            self.assertTrue(box.isChecked())
            self.assertTrue(dialog.rect().contains(box.mapTo(dialog, box.rect().bottomRight())))
            box.click()
            dialog.reject()

        with patch("ctt64.analysis.review.run_engine", return_value=None), patch.object(Comparison, "exec", inspect):
            compare(self.summary, self.db, self.attempt)
        self.assertFalse(self.summary.exclude_game.isChecked())
        self.assertEqual(self.db.execute("SELECT excluded FROM games WHERE id=1").fetchone(), (0,))

    def test_failed_exclusion_restores_the_checkbox(self):
        self.db.execute("""CREATE TRIGGER block_exclusion BEFORE UPDATE OF excluded ON games
                           BEGIN SELECT RAISE(ABORT, 'read only'); END""")
        with patch.object(QMessageBox, "warning") as warning:
            self.summary.exclude_game.click()
        self.assertFalse(self.summary.exclude_game.isChecked())
        self.assertIn("read only", warning.call_args.args[2])

    def test_summary_keeps_game_exclusion_visible_on_a_short_screen(self):
        self.summary.resize(800, 550)
        self.app.processEvents()
        box = self.summary.exclude_game
        self.assertFalse(box.visibleRegion().isEmpty())
        back = self.summary.back
        self.assertTrue(self.summary.rect().contains(back.mapTo(self.summary, back.rect().center())))

    def test_full_screen_history_and_sample_have_a_visible_exit(self):
        attempt = start_session(self.db, [(2, 0)], "Untimed", 0, 0)
        sample = Training(self.db, attempt, sample=True)
        self.addCleanup(sample.close)
        self.assertFalse(any(box.text() == "Exclude game" for box in sample.findChildren(QCheckBox)))
        for window, action in ((self.summary, "Close review"), (sample, "Back to Home")):
            window.full_screen.setChecked(True)
            window.show()
            self.app.processEvents()
            actions = {b.text(): b for b in window.findChildren(QPushButton) if b.isVisible()}
            self.assertIn(action, actions)
            actions[action].click()
            self.assertFalse(window.isVisible())
