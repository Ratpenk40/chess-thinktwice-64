import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QMessageBox, QTableWidget

from ctt64.analysis.engine import Analysis
from ctt64.analysis.review import Comparison, compare, history
from ctt64.analysis.screen import Screen
from ctt64.library.sessions import start_session
from ctt64.library.sync import import_pgn, initialize
from ctt64.training.decision import save
from ctt64.ui.home import Home


class ReviewPolishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        initialize(self.db)
        self.addCleanup(self.db.close)

    def test_settings_actions_remain_visible_on_short_screens(self):
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        dialog = Screen(home)
        self.addCleanup(dialog.close)
        dialog.resize(590, 420)
        dialog.show()
        self.app.processEvents()
        self.assertLessEqual(dialog.height(), 420)
        buttons = dialog.findChild(QDialogButtonBox)
        dialog.batch.setFocus()
        self.app.processEvents()
        self.assertTrue(buttons.isVisible())
        self.assertFalse(dialog.batch.visibleRegion().isEmpty())

    def comparison(self, reason="Take space"):
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        answers = [dict(move="e4", reason=reason, final=True, lines=[["e5 Nf3", "Develop"]])]
        config = dict(version="Fixture", depth=10)
        report = Analysis(self.db, None, json.dumps(config), 1, 0, lambda: False).correction(answers)
        dialog = Comparison(None, config, report, answers)
        self.addCleanup(dialog.close)
        return dialog

    def test_small_review_keeps_both_boards_square_and_controls_in_reach(self):
        dialog = self.comparison("Think about this move. " * 250)
        dialog.show()
        dialog.views.setCurrentWidget(dialog.linked)
        dialog.resize(760, 500)
        self.app.processEvents()
        self.assertLessEqual(dialog.width(), 760)
        self.assertLessEqual(dialog.height(), 500)
        for board in dialog.linked.boards:
            self.assertEqual(board.width(), board.height())
            self.assertEqual(board.visibleRegion().boundingRect(), board.rect())
        self.assertFalse(dialog.linked.next.visibleRegion().isEmpty())
        self.assertIn("Think about this move.", dialog.linked.labels[0].text())

    def test_switch_review_views_and_step_with_keyboard(self):
        dialog = self.comparison()
        dialog.show()
        self.app.processEvents()
        for index, key in enumerate([Qt.Key_1, Qt.Key_2, Qt.Key_3, Qt.Key_4]):
            QTest.keyClick(dialog, key, Qt.ControlModifier)
            self.assertEqual(dialog.views.currentIndex(), index)
            if index == 2:
                QTest.keyClick(dialog, Qt.Key_Right)
                self.assertEqual(dialog.linked.ply.value(), 2)
        QTest.keyClick(dialog, Qt.Key_Right)
        self.assertEqual(dialog.ply, 1)
        self.assertEqual(dialog.linked.ply.value(), 2)

    def test_stockfish_review_opens_in_selected_mode_and_f11_returns_to_windowed(self):
        import_pgn(self.db, "1. e4 e5 *", False)
        attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        save(self.db, attempt, [], 10, "skipped")
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.show()
        home.full_screen.click()
        home.latest.click()
        self.addCleanup(home.training.close)
        modes = []

        def inspect(dialog):
            dialog.show()
            self.app.processEvents()
            modes.append(dialog.isFullScreen())
            if dialog.isFullScreen():
                QTest.keyClick(dialog, Qt.Key_F11)
                self.app.processEvents()
                self.assertFalse(dialog.isFullScreen())
            dialog.reject()

        with patch("ctt64.analysis.review.run_engine", return_value=None), patch.object(Comparison, "exec", inspect):
            compare(home.training, self.db, attempt)
            compare(home.training, self.db, attempt)
        self.assertEqual(modes, [True, False])
        self.assertFalse(home.full_screen.isChecked())

    def test_missing_engine_shows_reason_in_review_and_retry_shortcut(self):
        import_pgn(self.db, "1. d4 d5 *", False)
        attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        save(self.db, attempt, [], 10, "skipped")
        visits = []

        def inspect(dialog):
            visits.append(dialog.progress.text())
            dialog.show()
            self.app.processEvents()
            self.assertIn("executable", dialog.progress.text())
            if len(visits) == 1:
                QTest.keyClick(dialog, Qt.Key_R, Qt.ControlModifier)
                self.assertEqual(dialog.result(), Comparison.Retry)
            else:
                dialog.reject()
            return dialog.result()

        with patch("ctt64.analysis.screen.options", return_value={"path": ""}), \
             patch.object(QMessageBox, "information") as alert, patch.object(Comparison, "exec", inspect):
            compare(None, self.db, attempt)
        alert.assert_not_called()
        self.assertEqual(len(visits), 2)

    def test_long_notes_do_not_push_starting_board_offscreen(self):
        dialog = self.comparison("Look for checks and captures. " * 250)
        dialog.resize(760, 500)
        dialog.show()
        self.app.processEvents()
        self.assertEqual(dialog.overview.board.visibleRegion().boundingRect(), dialog.overview.board.rect())
        dialog.views.setCurrentIndex(3)
        self.app.processEvents()
        self.assertFalse(dialog.board.visibleRegion().isEmpty())
        self.assertIn("Develop", dialog.detail.text())

    def test_navigate_to_the_end_of_a_long_session_on_a_small_screen(self):
        import_pgn(self.db, "1. d4 d5 *", False)
        first = start_session(self.db, [(1, 0)] * 120, "Per position", 600, 1)
        self.db.execute("UPDATE attempts SET status='skipped', elapsed=10")

        def inspect(dialog):
            dialog.resize(620, 420)
            dialog.show()
            self.app.processEvents()
            self.assertLessEqual(dialog.width(), 620)
            self.assertLessEqual(dialog.height(), 420)
            grid = dialog.findChild(QTableWidget)
            grid.setFocus()
            QTest.keyClick(grid, Qt.Key_End, Qt.ControlModifier)
            self.assertEqual(grid.currentRow(), 119)
            self.assertFalse(grid.visibleRegion().isEmpty())
            dialog.close()

        with patch.object(QDialog, "exec", inspect):
            history(None, self.db, first)

    def test_closing_setup_during_release_lookup_stops_before_download(self):
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        dialog = Screen(home)
        entered, release = Event(), Event()

        def lookup(url, timeout):
            entered.set()
            release.wait(5)
            return io.BytesIO(b'{"tag_name":"sf_19","assets":[{"name":"test.zip","digest":"sha256:abc"}]}')

        with tempfile.TemporaryDirectory() as folder, \
             patch("ctt64.analysis.screen.stockfish_path", return_value=Path(folder) / "test.exe"), \
             patch("urllib.request.urlopen", side_effect=lookup) as request:
            dialog.install.click()
            try:
                self.assertTrue(entered.wait(5))
            finally:
                dialog.reject()
                release.set()
                self.assertTrue(dialog.installer.wait(5000))
            self.assertEqual(request.call_count, 1)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_keyboard_focus_reveals_offscreen_controls_on_details(self):
        dialog = self.comparison()
        dialog.resize(680, 420)
        dialog.show()
        dialog.views.setCurrentIndex(3)
        self.app.processEvents()
        button = dialog.toggles["Original game"]
        button.setFocus()
        self.app.processEvents()
        self.assertEqual(button.visibleRegion().boundingRect(), button.rect())
