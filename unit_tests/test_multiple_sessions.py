import sqlite3
import unittest
from unittest.mock import Mock, patch

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QMessageBox, QPushButton

from ctt64.ui.home import Home
from ctt64.training.decision import load, save
from ctt64.library.sessions import start_session
from ctt64.library.sync import initialize, sync
from unit_tests.test_sync import ALL, JAN, game


class MultipleSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        games = [game("a"), game("b", pgn="1. d4 d5 2. c4 e6 1-0")]
        with patch("ctt64.library.sync.fetch", side_effect=[[JAN], games, [JAN], games]):
            for player in ("alice", "bob"):
                sync(self.db, player, *ALL, Mock(), lambda: False)

    def test_dark_mode_follows_player_across_reopen(self):
        home = Home(self.db, ":memory:")
        toggle = next((box for box in home.findChildren(QCheckBox) if box.text() == "Dark mode"), None)
        self.assertIsNotNone(toggle)
        home.player.setCurrentText("alice")
        toggle.setChecked(True)
        dark = home.palette().color(QPalette.Window)
        home.player.setCurrentText("bob")
        toggle.setChecked(False)
        light = home.palette().color(QPalette.Window)
        self.assertLess(dark.lightness(), light.lightness())
        home.close()

        reopened = Home(self.db, ":memory:")
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.name, "bob")
        self.assertEqual(reopened.palette().color(QPalette.Window), light)
        reopened.player.setCurrentText(" ALICE ")
        self.assertEqual(reopened.palette().color(QPalette.Window), dark)

    def test_theme_switch_keeps_page_text_readable(self):
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.show()
        for dark in (True, False, True):
            home.dark_mode.setChecked(dark)
            self.app.processEvents()
            background = home.palette().color(QPalette.Window)
            title = home.heading.palette().color(QPalette.WindowText)
            self.assertGreater(abs(title.lightness() - background.lightness()), 120)

    def test_sidebar_keeps_drafts_separate_from_new_session_and_history(self):
        draft = start_session(self.db, [(1, 2)], "Shared", 3600, 2)
        finished = start_session(self.db, [(2, 2)], "Untimed", 0, 0)
        save(self.db, finished, [], 12, "skipped")
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.show()
        buttons = {button.text(): button for button in home.findChildren(QPushButton)}
        self.assertIn("New session", buttons)
        self.assertTrue(home.cancel.isVisible())
        buttons["New session"].click()
        self.assertTrue(home.setup.isVisible())
        self.assertTrue(home.setup.isEnabled())
        self.assertEqual(home.train.text(), "Train")
        self.assertFalse(home.cancel.isVisible())
        buttons["History"].click()
        self.assertTrue(home.history.isVisible())
        self.assertEqual(home.history.currentData(), finished)
        self.assertFalse(home.setup.isVisible())
        home.player.setCurrentText("bob")
        self.assertFalse(home.latest.isEnabled())
        home.player.setCurrentText("alice")
        buttons["Home"].click()
        self.assertEqual(home.draft, draft)
        self.assertTrue(home.cancel.isVisible())
        self.assertEqual(load(self.db, draft)[2], "draft")

    def test_home_explains_when_date_filters_block_sync(self):
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.show()
        home.first.setText("2025-06-02")
        home.last.setText("2025-06-01")
        self.assertFalse(home.sync_button.isEnabled())
        self.assertTrue(any("earliest first" in label.text()
                            for label in home.findChildren(QLabel) if label.isVisible()))
        home.last.clear()
        self.assertTrue(home.sync_button.isEnabled())

    def test_new_session_keeps_previous_exam_and_position(self):
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.weights = home.bounds = None
        home.skip.setValue(1)
        home.size_input.setValue(2)
        home.train.click()
        home.training.go_to(1)
        first = home.training.attempt
        home.training.cards[0].reason.setText("Resume this decision")
        home.training.close()
        self.assertEqual(home.draft, first)
        home.sessions.setCurrentText("New session")
        self.assertIsNone(home.draft)
        self.assertTrue(home.setup.isEnabled())
        home.size_input.setValue(1)
        home.mode.setCurrentText("Untimed")
        home.feedback.setCurrentIndex(0)
        home.train.click()
        second = home.training.attempt
        home.training.close()
        self.assertNotEqual(second, first)
        home.close()

        reopened = Home(self.db, ":memory:")
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.sessions.count(), 3)
        self.assertEqual(reopened.draft, second)
        self.assertEqual(reopened.mode.currentText(), "Untimed")
        reopened.sessions.setCurrentIndex(1)
        self.assertEqual(reopened.draft, first)
        self.assertEqual(reopened.size_input.value(), 2)
        self.assertEqual(reopened.feedback.currentIndex(), 2)
        self.assertEqual(reopened.seconds, 7200)
        reopened.train.click()
        self.assertEqual(reopened.training.cards[0].reason.text(), "Resume this decision")
        reopened.training.close()
        self.assertEqual(reopened.draft, first)
        self.assertEqual(load(self.db, second)[2], "draft")

    def test_history_and_cancellation_are_scoped_to_the_selected_session(self):
        first = start_session(self.db, [(1, 2)], "Shared", 3600, 2)
        self.db.execute("UPDATE sessions SET paper=1")
        finished = start_session(self.db, [(2, 2)], "Untimed", 0, 0)
        save(self.db, finished, [], 12, "skipped")
        other = start_session(self.db, [(3, 1)], "Untimed", 0, 2)
        last = start_session(self.db, [(1, 0), (2, 2)], "Shared", 7200, 1)
        save(self.db, last, [], 3, "skipped")
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        self.assertEqual(home.draft, last + 1)
        self.assertEqual(home.history.count(), 1)
        self.assertTrue(home.summary.isEnabled())
        home.latest.click()
        self.assertEqual(home.training.attempt, finished)
        home.training.close()
        home.sessions.setCurrentIndex(1)
        self.assertEqual(home.draft, first)
        self.assertIn("Paper", home.sessions.currentText())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes) as confirm:
            home.cancel.click()
        self.assertIn("Session 1", confirm.call_args.args[2])
        self.assertEqual(home.draft, last + 1)
        self.assertEqual(load(self.db, first)[2], "cancelled")
        self.assertEqual(load(self.db, last + 1)[2], "draft")
        self.assertEqual(home.history.count(), 2)
        home.player.setCurrentText("bob")
        self.assertEqual(home.draft, other)
        self.assertEqual(home.history.count(), 0)
