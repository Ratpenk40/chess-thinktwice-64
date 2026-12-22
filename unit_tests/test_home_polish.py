import sqlite3
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ctt64.library.sessions import start_session
from ctt64.library.sync import import_pgn, initialize
from ctt64.ui.home import Home


class HomePolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        import_pgn(self.db, "1. e4 e5 *", False)
        self.home = Home(self.db, ":memory:")
        self.addCleanup(self.home.close)
        self.home.show()

    def test_small_window_keeps_session_controls_reachable(self):
        home = self.home
        home.resize(760, 500)
        home.skip.setValue(0)
        home.choose_preset("Quick practice")
        self.app.processEvents()
        self.assertLessEqual(home.width(), 760)
        self.assertLessEqual(home.height(), 500)
        home.train.setFocus()
        self.app.processEvents()
        self.assertTrue(home.train.visibleRegion().contains(home.train.rect().center()))
        self.assertTrue(home.dark_mode.visibleRegion().contains(home.dark_mode.rect().center()))

    def test_find_an_old_session_in_long_history_and_clear_on_player_switch(self):
        for n in range(120):
            start_session(self.db, [(1, 0)], "Shared", 1200, 0)
        self.db.execute("UPDATE attempts SET status='skipped',elapsed=95")
        home = self.home
        home.update_attempt()
        home.navigation.button(home.HISTORY).click()
        self.assertTrue(hasattr(home, "find_session"))
        home.find_session.setText("Session 57")
        self.assertEqual(home.history.count(), 1)
        self.assertEqual(home.history.currentData(), 57)
        self.assertIn("01:35", home.history_info.text())
        home.find_session.setText("no match")
        self.assertFalse(home.latest.isEnabled())
        home.player.setCurrentText("other")
        self.assertEqual(home.find_session.text(), "")
        self.assertFalse(home.history_info.isVisible())
        home.player.setCurrentText("local pgn")
        self.assertEqual(home.history.count(), 120)

    def test_keyboard_navigation_focus_and_start(self):
        home = self.home
        start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        self.db.execute("UPDATE attempts SET status='skipped'")
        home.update_attempt()
        self.app.processEvents()
        QTest.keyClick(home, Qt.Key_4, Qt.ControlModifier)
        self.assertEqual(home.pages.currentIndex(), home.STATISTICS)
        self.assertTrue(home.statistics.metric.hasFocus())
        QTest.keyClick(home, Qt.Key_F, Qt.ControlModifier)
        self.assertTrue(home.find_session.hasFocus())
        QTest.keyClick(home, Qt.Key_L, Qt.ControlModifier)
        self.assertTrue(home.player.hasFocus())
        QTest.keyClick(home, Qt.Key_2, Qt.ControlModifier)
        self.assertEqual(home.pages.currentIndex(), home.NEW_SESSION)
        home.skip.setValue(0)
        home.choose_preset("Quick practice")
        QTest.keyClick(home, Qt.Key_Return, Qt.ControlModifier)
        self.assertTrue(home.training.isVisible())
        home.training.close()

    def test_small_statistics_window_has_no_outer_horizontal_scroll(self):
        home = self.home
        start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        self.db.execute("UPDATE attempts SET status='skipped'")
        home.update_attempt()
        home.resize(760, 500)
        home.navigation.button(home.STATISTICS).click()
        self.app.processEvents()
        self.assertEqual(home.pages.currentWidget().horizontalScrollBar().maximum(), 0)
        self.assertFalse(home.prepare.isVisible())
        self.assertIn("1 session ", home.statistics.counts.text())

    def test_failed_sync_keeps_player_and_gives_an_immediate_retry(self):
        home = self.home
        home.player.setCurrentText("alice")
        with patch("ctt64.library.sync.fetch", side_effect=[OSError("offline"), []]):
            home.sync_button.click()
            self.assertTrue(home.worker.wait(5000))
            self.app.processEvents()
            self.assertEqual(home.name, "alice")
            self.assertIn("offline", home.message.text())
            self.assertEqual(home.sync_button.text(), "Retry sync")
            self.assertTrue(home.paste.isEnabled())
            home.sync_button.click()
            self.assertTrue(home.worker.wait(5000))
            self.app.processEvents()
            self.assertEqual(home.sync_button.text(), "Sync")
            self.assertIn("Sync complete", home.message.text())

    def test_close_during_sync_waits_for_the_active_request(self):
        from threading import Event
        started, release = Event(), Event()

        def fetch(url, key):
            started.set()
            release.wait(5)
            return ["https://api.chess.com/pub/player/alice/games/2026/01"]

        home = self.home
        home.player.setCurrentText("alice")
        with patch("ctt64.library.sync.fetch", side_effect=fetch) as request:
            home.sync_button.click()
            worker = home.worker
            try:
                self.assertTrue(started.wait(5))
                home.close()
                self.assertTrue(worker.isInterruptionRequested())
                self.assertTrue(home.isVisible())
            finally:
                release.set()
                self.assertTrue(worker.wait(5000))
                self.app.processEvents()
            self.assertIsNone(home.worker)
            self.assertFalse(home.isVisible())
            self.assertEqual(request.call_count, 1)
