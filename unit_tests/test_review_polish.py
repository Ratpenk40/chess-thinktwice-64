import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QDialogButtonBox, QMessageBox, QTableWidget

from ctt64.analysis.engine import Analysis, EngineTask, options, saved_comparison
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

    def test_review_presets_change_search_limits_and_keep_machine_settings(self):
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        panel = Screen(home)
        self.addCleanup(panel.close)
        self.assertEqual(panel.preset.currentText(), "Standard")
        panel.fields["threads"].setValue(3)
        panel.fields["hash"].setValue(64)
        panel.preset.setCurrentText("Fast")
        panel.accept()
        settings = options(self.db)
        self.assertEqual((settings["correction"], settings["continuation"], settings["lines"],
                          settings["max_seconds"]), (10, 8, 3, 1))
        self.assertEqual((settings["screen"], settings["threads"], settings["hash"]), (10, 3, 64))
        reopened = Screen(home)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.preset.currentText(), "Fast")
        reopened.preset.setCurrentText("Deep")
        self.assertEqual((reopened.fields["correction"].value(), reopened.fields["continuation"].value()),
                         (18, 14))
        reopened.preset.setCurrentText("Standard")
        self.assertEqual(reopened.fields["max_seconds"].value(), 0)
        reopened.fields["correction"].setValue(16)
        self.assertEqual(reopened.preset.currentText(), "Custom")
        reopened.reject()
        self.assertEqual(options(self.db), settings)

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

    def test_review_shows_recorded_limits_even_when_defaults_differ(self):
        fixture = self.comparison()
        config = dict(version="Testfish", depth=10, continuation=8, lines=3, threads=2, hash=64,
                      max_seconds=1)
        dialog = Comparison(None, config, fixture.report, fixture.candidates)
        self.addCleanup(dialog.close)
        dialog.show()
        for tab in range(dialog.views.count()):
            dialog.views.setCurrentIndex(tab)
            self.assertTrue(dialog.engine_summary.isVisible())
            for value in ("Testfish", "Fast", "Depth 10", "8", "3 lines", "2 threads", "1 s/search"):
                self.assertIn(value, dialog.engine_summary.text())
        self.assertIn("Depth 10", fixture.engine_summary.text())
        self.assertNotIn("5 lines", fixture.engine_summary.text())

    def test_try_another_preset_without_overwriting_saved_analysis_or_defaults(self):
        from unit_tests.test_engine import SyntheticEngine
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = sqlite3.connect(Path(folder.name) / "ctt64.db")
        self.addCleanup(db.close)
        initialize(db)
        import_pgn(db, "1. e4 e5 2. Nf3 *", False)
        attempt = start_session(db, [(1, 0)], "Untimed", 0, 0)
        save(db, attempt, [], 10, "skipped")
        settings = dict(options(db), path=sys.executable)
        db.execute("INSERT INTO engine_options VALUES(1,?)", (json.dumps(settings),))
        job = EngineTask("", settings, [(1, 0)], attempt)
        job.engine = SyntheticEngine()
        job.analyse(db)
        original = saved_comparison(db, attempt)
        visits = []
        execute = QDialog.exec

        def show_review(dialog):
            visits.append(dialog.engine_summary.text())
            if len(visits) == 1:
                dialog.views.setCurrentIndex(1)
                dialog.engine_settings.click()
            else:
                self.assertEqual(dialog.views.currentIndex(), 1)
                self.assertEqual(len(dialog.report["engine_lines"]), 3)
                dialog.reject()
            return dialog.result()

        def choose_fast(dialog):
            preset = dialog.findChild(QComboBox)
            if not preset:
                return execute(dialog)
            self.assertEqual(preset.currentText(), "Standard")
            preset.setCurrentText("Fast")
            return QDialog.Accepted

        engine = SyntheticEngine()
        engine.close = lambda: None
        with patch.object(QDialog, "exec", choose_fast), patch.object(Comparison, "exec", show_review), \
             patch("chess.engine.SimpleEngine.popen_uci", return_value=engine):
            compare(None, db, attempt)
        self.assertEqual(len(visits), 2)
        self.assertIn("Standard", visits[0])
        self.assertIn("Fast", visits[1])
        self.assertEqual(set(engine.depths), {8, 10})
        self.assertEqual(saved_comparison(db, attempt), original)
        self.assertEqual(options(db), settings)

    def test_review_keeps_position_on_cancel_or_failure_and_saves_first_success(self):
        from unit_tests.test_engine import SyntheticEngine
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        save(self.db, attempt, [], 8, "skipped")
        settings = dict(options(self.db), path=sys.executable)
        job = EngineTask("", settings, [(1, 0)], attempt)
        job.engine = SyntheticEngine()
        job.message = "Stockfish stopped."
        visits = []

        def inspect(dialog):
            visits.append(dialog.progress.text())
            if len(visits) == 1:
                dialog.step(1)
                fen = dialog.fen
                dialog.engine_settings.click()
                self.assertEqual(run.call_count, 1)
                dialog.engine_settings.click()
                dialog.engine_settings.click()
                self.assertEqual(dialog.fen, fen)
                self.assertIsNone(saved_comparison(self.db, attempt))
                warning.assert_called_once()
                job.analyse(self.db)
                dialog.engine_settings.click()
            return dialog.result()

        with patch("ctt64.analysis.review.review_options", side_effect=[None, settings, settings, settings]), \
             patch("ctt64.analysis.review.run_engine", side_effect=[None, None, job, job]) as run, \
             patch.object(QMessageBox, "warning") as warning, patch.object(Comparison, "exec", inspect):
            compare(None, self.db, attempt)
        self.assertEqual(visits[1], "Analysis complete")
        self.assertEqual(saved_comparison(self.db, attempt)[1], job.completed_report)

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

    def test_analysis_board_grows_with_window_and_keeps_plot_and_controls_visible(self):
        dialog = self.comparison()
        dialog.views.setCurrentIndex(3)
        dialog.show()
        for width, height, minimum in ((1200, 800, 480), (1920, 1080, 720), (800, 800, 300), (760, 500, 200)):
            dialog.resize(width, height)
            self.app.processEvents()
            self.assertGreaterEqual(dialog.board.width(), minimum)
            self.assertEqual(dialog.board.width(), dialog.board.height())
            for widget in (dialog.board, dialog.next, dialog.previous):
                self.assertEqual(widget.visibleRegion().boundingRect(), widget.rect())
            if width >= 1200:
                self.assertGreaterEqual(dialog.canvas.width(), 500)
                self.assertGreaterEqual(dialog.canvas.height(), 200)
                self.assertEqual(dialog.canvas.visibleRegion().boundingRect(), dialog.canvas.rect())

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
