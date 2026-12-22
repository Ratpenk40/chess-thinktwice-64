import sqlite3
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QPushButton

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

    def test_add_player_from_sidebar_before_sync_and_reopen(self):
        home = self.home
        home.navigation.button(home.HISTORY).click()
        actions = {b.text(): b for b in home.sidebar.findChildren(QPushButton) if b.isVisible()}
        self.assertIn("+ New player", actions)
        actions["+ New player"].click()
        dialog = home.findChild(QDialog)
        field = dialog.findChild(QLineEdit)
        add = next(b for b in dialog.findChildren(QPushButton) if b.text() == "Add player")
        self.assertFalse(add.isEnabled())
        field.setText("  Alice  ")
        add.click()
        self.assertEqual(home.name, "alice")
        self.assertEqual(home.pages.currentIndex(), home.HOME)
        self.assertTrue(home.sync_button.isEnabled())
        self.assertIsNone(home.worker)
        home.player.setCurrentText("local pgn")
        home.close()
        reopened = Home(self.db, ":memory:")
        self.addCleanup(reopened.close)
        self.assertGreaterEqual(reopened.player.findText("alice"), 0)
        self.assertEqual(reopened.name, "local pgn")

    def test_clearing_player_opens_list_with_a_new_player_action(self):
        home = self.home
        self.app.processEvents()
        editor = home.player.lineEdit()
        editor.selectAll()
        QTest.keyClick(editor, Qt.Key_Backspace)
        self.app.processEvents()
        popup = home.player.view()
        self.assertTrue(popup.isVisible())
        self.assertGreaterEqual(home.player.findText("local pgn"), 0)
        action = home.player.findText("+ New player")
        self.assertGreaterEqual(action, 0)
        popup.setCurrentIndex(popup.model().index(action, 0))
        QTest.keyClick(popup, Qt.Key_Return)
        self.app.processEvents()
        dialog = home.findChild(QDialog)
        self.assertTrue(dialog.isVisible())
        dialog.reject()
        self.assertEqual(home.name, "local pgn")
        self.assertFalse(home.sync_button.isEnabled())

    def test_board_labels_follow_player_inside_the_playable_edges(self):
        from xml.etree import ElementTree
        import chess
        from ctt64.ui.appearance import board_svg
        for side, ranks, files in [(chess.WHITE, "87654321", "abcdefgh"),
                                   (chess.BLACK, "12345678", "hgfedcba")]:
            svg = ElementTree.fromstring(board_svg(chess.Board(), side))
            self.assertEqual(float(svg.get("viewBox").split()[-1]), 8 * chess.svg.SQUARE_SIZE)
            labels = list(svg.iter("{http://www.w3.org/2000/svg}text"))
            self.assertEqual("".join(n.text for n in labels if n.text.isdigit()), ranks)
            self.assertEqual("".join(n.text for n in labels if n.text.isalpha()), files)

    def test_first_visit_shows_the_offline_position_before_opening_it(self):
        from PySide6.QtSvgWidgets import QSvgWidget
        self.home.player.setCurrentText("")
        board = self.home.findChild(QSvgWidget, "sampleBoard")
        self.assertIsNotNone(board)
        self.assertTrue(board.isVisible())
        self.assertTrue(board.renderer().isValid())
        self.home.sample.click()
        self.addCleanup(self.home.training.close)
        self.assertEqual(self.home.training.current.fullmove_number, 11)
        self.home.training.close()
        self.home.player.setCurrentText("local pgn")
        self.assertFalse(board.isVisible())

    def test_first_visit_board_follows_the_theme_toggle(self):
        home = self.home
        home.player.setCurrentText("")
        board = home.sample_board
        home.dark_mode.setChecked(True)
        self.app.processEvents()
        # b4 is empty in the sample.
        image = board.grab().toImage()
        point = (image.width() * 3 // 16, image.height() * 9 // 16)
        dark = image.pixelColor(*point)
        home.dark_mode.setChecked(False)
        self.app.processEvents()
        light = board.grab().toImage().pixelColor(*point)
        self.assertNotEqual(dark, light)

    def test_selected_dropdown_text_has_contrast_in_both_themes(self):
        home = self.home
        home.navigation.button(home.NEW_SESSION).click()
        for dark in (False, True, False):
            home.dark_mode.setChecked(dark)
            for box in (home.mode, home.feedback, home.player):
                box.showPopup()
                self.app.processEvents()
                view = box.view()
                row = view.visualRect(view.currentIndex()).adjusted(5, 4, -5, -4)
                image = view.viewport().grab(row).toImage()
                box.hidePopup()
                # Measure the painted text and fill, excluding the row's focus outline.
                lightness = [image.pixelColor(x, y).lightness()
                             for x in range(min(110, image.width())) for y in range(image.height())]
                self.assertGreater(max(lightness) - min(lightness), 110, (dark, box.currentText()))

    def test_reselect_a_saved_player_after_clearing_the_field(self):
        home = self.home
        self.app.processEvents()
        editor = home.player.lineEdit()
        editor.selectAll()
        QTest.keyClick(editor, Qt.Key_Backspace)
        self.app.processEvents()
        popup = home.player.view()
        index = popup.model().index(home.player.findText("local pgn"), 0)
        QTest.mouseClick(popup.viewport(), Qt.LeftButton, pos=popup.visualRect(index).center())
        self.app.processEvents()
        self.assertEqual(home.name, "local pgn")
        self.assertTrue(home.presets.isVisible())
        self.assertFalse(home.sample.isVisible())
