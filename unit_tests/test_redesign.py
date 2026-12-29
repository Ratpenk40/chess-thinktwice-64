import hashlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton

from ctt64.ui.home import Home
from ctt64.training.decision import save
from ctt64.analysis.engine import EngineTask, options, profile
from ctt64.analysis.install import install_stockfish
from ctt64.analysis.screen import Screen, preparation_order
from ctt64.library.sessions import CATEGORIES, start_session
from ctt64.library.sync import SyncResult, import_pgn, initialize, sync_games
from unit_tests.test_engine import SyntheticEngine


class RedesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        self.home = Home(self.db, ":memory:")
        self.addCleanup(self.home.close)

    def test_offline_sample_leaves_collection_empty(self):
        self.home.show()
        buttons = {b.text(): b for b in self.home.findChildren(QPushButton) if b.isVisible()}
        self.assertIn("Try a sample position", buttons)
        buttons["Try a sample position"].click()
        window = self.home.training
        self.assertTrue(window.board.isVisible())
        window.cards[0].move.setText("g4")
        self.assertTrue(window.persist("submitted"))
        window.close()
        self.assertTrue(self.home.isVisible())
        self.assertEqual(self.db.execute("SELECT count(*) FROM games").fetchone()[0], 0)

    def download_games(self):
        from unit_tests.test_sync import ALL, JAN, game
        home = self.home
        home.player.setCurrentText("alice")
        home.skip.setValue(0)
        home.show()
        with patch("ctt64.library.sync.fetch", side_effect=[[JAN], [game("first")]]):
            result = sync_games(self.db, "alice", *ALL, Mock(), lambda: False)
        home.worker = Mock(result=result)
        home.finish_sync()
        return next(b for b in home.findChildren(QPushButton) if b.text() == "Quick practice")

    @patch("ctt64.ui.home.options", return_value={"path": "mock"})
    @patch.object(EngineTask, "start")
    def test_first_download_waits_for_interesting_positions(self, start, settings):
        self.home.path = "synthetic.db"
        quick = self.download_games()
        start.assert_called_once()
        self.assertFalse(quick.isEnabled())
        labels = [l.text() for l in self.home.findChildren(QLabel) if l.isVisible()]
        self.assertIn("Finding interesting positions…", labels)
        quick.click()
        self.assertFalse(self.db.execute("SELECT 1 FROM sessions").fetchone())

    @patch("ctt64.ui.home.screening", return_value={})
    @patch("ctt64.ui.home.options", return_value={"path": "mock"})
    @patch.object(EngineTask, "start")
    def test_first_quick_practice_uses_only_matching_screened_decisions(self, start, settings, scores):
        home = self.home
        home.path = "synthetic.db"
        quick = self.download_games()
        scores.return_value = {(1, 0): (0, "Other"), (1, 2): (301, "Blunder"),
                               (1, 4): (-300, "Difficult defence")}
        home.preparation.finished.emit()
        self.assertTrue(quick.isEnabled())
        self.assertIn("ready", home.discovery_title.text())
        self.assertNotIn("defence", home.discovery_hint.text())
        home.skip.setValue(3)
        self.assertFalse(quick.isEnabled())
        home.skip.setValue(0)
        quick.click()
        self.addCleanup(home.training.close)
        self.assertEqual(home.training.current.ply(), 4)
        snapshot = json.loads(self.db.execute("SELECT settings FROM sessions").fetchone()[0])
        self.assertEqual(snapshot["screening"][0]["category"], "Difficult defence")
        self.assertEqual(snapshot["bounds"], [-300, 300])
        home.training.close()
        self.assertFalse(home.discovery.isVisible())

    @patch("ctt64.ui.home.options", return_value={"path": ""})
    def test_new_player_without_engine_gets_setup_or_explicit_offline_choice(self, settings):
        home = self.home
        quick = self.download_games()
        buttons = {b.text(): b for b in home.findChildren(QPushButton) if b.isVisible()}
        self.assertFalse(quick.isEnabled())
        self.assertIn("Set up Stockfish", buttons)
        with patch("ctt64.ui.home.Screen") as dialog:
            dialog.return_value.exec.return_value = False
            buttons["Set up Stockfish"].click()
            dialog.assert_called_once_with(home)
        home.choose_preset("Quick practice")
        self.assertFalse(home.train.isEnabled())
        next(b for b in home.findChildren(QPushButton) if b.text() == "Unrestricted random").click()
        self.assertTrue(home.train.isEnabled())
        home.train.click()
        self.addCleanup(home.training.close)
        snapshot = json.loads(self.db.execute("SELECT settings FROM sessions").fetchone()[0])
        self.assertIsNone(snapshot["weights"])
        self.assertNotIn("screening", snapshot)

    @patch("ctt64.ui.home.screening", return_value={})
    @patch("ctt64.ui.home.options", return_value={"path": "mock"})
    @patch.object(EngineTask, "start")
    def test_uninteresting_batch_continues_then_offers_filter_recovery(self, start, settings, scores):
        home = self.home
        home.path = "synthetic.db"
        quick = self.download_games()
        scores.return_value = {(1, 0): (20, "Other")}
        home.preparation.updated.emit()
        self.assertFalse(quick.isEnabled())
        self.assertEqual(home.prepare.text(), "Pause screening")
        scores.return_value.update({(1, 2): (301, "Critical decision"), (1, 4): (0, "Several options")})
        home.skip.setValue(1)
        home.preparation.updated.emit()
        home.preparation.progress.emit("Screening position 3 of 3")
        self.assertIn("filters", home.discovery_hint.text())
        home.preparation.message = "Analysis complete."
        home.preparation.finished.emit()
        self.assertTrue(home.prepare.isHidden())
        self.assertFalse(quick.isEnabled())
        self.assertIn("filters", home.discovery_hint.text())
        self.assertNotIn("Prepare more", home.discovery_hint.text())
        self.assertFalse(self.db.execute("SELECT 1 FROM sessions").fetchone())

    @patch("ctt64.ui.home.options", return_value={"path": ""})
    def test_unscreened_selection_does_not_carry_into_a_first_download(self, settings):
        home = self.home
        home.unrestricted()
        self.download_games()
        home.navigation.button(home.NEW_SESSION).click()
        self.assertFalse(home.train.isEnabled())
        home.unrestricted()
        self.assertTrue(home.train.isEnabled())

    @patch("ctt64.ui.home.screening", return_value={})
    @patch("ctt64.ui.home.options", return_value={"path": "mock"})
    @patch.object(EngineTask, "start")
    def test_first_practice_shows_progress_and_keeps_matches_when_paused(self, start, settings, scores):
        home = self.home
        home.path = "synthetic.db"
        quick = self.download_games()
        home.preparation.progress.emit("Screening position 2 of 3")
        self.assertIn("2 of 3", home.discovery_hint.text())
        scores.return_value = {(1, 0): (35, "Critical decision")}
        home.prepare.click()
        self.assertIsNone(home.preparation)
        self.assertTrue(quick.isEnabled())
        self.assertIn("ready", home.discovery_title.text())
        home.player.setCurrentText("bob")
        self.assertFalse(home.discovery.isVisible())
        home.player.setCurrentText("alice")
        self.assertIn("ready", home.discovery_title.text())
        self.assertTrue(quick.isEnabled())

    @patch.object(EngineTask, "start")
    @patch("ctt64.ui.home.options", return_value={"path": "mock", "batch": 1})
    @patch("ctt64.ui.home.screening", return_value={(1, 0): (0, "Other")})
    def test_background_prioritizes_filters_then_covers_the_active_collection(self, scores, settings, start):
        home = self.home
        import_pgn(self.db, "1. e4 e5 2. Nf3 Nc6 3. d4 *", False)
        import_pgn(self.db, "1. d4 d5 *", False)
        self.db.execute("UPDATE games SET player='another' WHERE id=2")
        home.path = "synthetic.db"
        home.skip.setValue(2)
        home.player.setCurrentText("local pgn")
        home.prepare_positions()
        self.assertEqual(home.preparation.targets, [(1, 4), (1, 2)])
        self.assertEqual([ply for ply, _ in home.pool[1]], [4])

    @patch.object(EngineTask, "start")
    @patch("ctt64.ui.home.options", return_value={"path": "mock", "batch": 1})
    def test_screening_starts_on_reopen_and_resumes_after_training_unless_paused(self, settings, start):
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        home = Home(self.db, "synthetic.db")
        self.addCleanup(home.close)
        home.show()
        self.app.processEvents()
        self.assertIsNotNone(home.preparation)
        self.assertEqual(len(home.preparation.targets), 2)
        home.skip.setValue(0)
        home.choose_preset("Quick practice", start=True)
        self.assertIsNone(home.preparation)
        home.training.close()
        self.app.processEvents()
        self.assertIsNotNone(home.preparation)
        home.prepare.click()
        self.assertIsNone(home.preparation)
        home.resume.click()
        home.training.close()
        self.app.processEvents()
        self.assertIsNone(home.preparation)
        home.prepare.click()
        self.assertIsNotNone(home.preparation)

    @patch.object(EngineTask, "start")
    @patch("ctt64.ui.home.options", return_value={"path": "mock"})
    def test_switch_player_automatically_screens_only_the_new_collection(self, settings, start):
        home = self.home
        home.path = "synthetic.db"
        import_pgn(self.db, "1. e4 e5 *", False)
        import_pgn(self.db, "1. d4 d5 *", False)
        self.db.execute("UPDATE games SET player='another' WHERE id=2")
        home.show()
        home.player.setCurrentText("local pgn")
        self.app.processEvents()
        self.assertIsNotNone(home.preparation)
        home.player.setCurrentText("another")
        self.app.processEvents()
        self.assertEqual(home.preparation.targets, [(2, 0)])

    @patch.object(EngineTask, "start")
    @patch("ctt64.ui.home.options", return_value={"path": "mock"})
    def test_screening_does_not_analyse_excluded_games_even_outside_filters(self, settings, start):
        from ctt64.library.sessions import set_games_excluded
        import_pgn(self.db, "1. e4 e5 *", False)
        import_pgn(self.db, "1. d4 d5 *", False)
        set_games_excluded(self.db, "local pgn", [2], True)
        home = self.home
        home.path = "synthetic.db"
        home.player.setCurrentText("local pgn")
        home.prepare_positions()
        self.assertEqual(home.preparation.targets, [(1, 0)])

    @patch.object(EngineTask, "start")
    @patch("ctt64.ui.home.options", return_value={"path": "mock"})
    def test_sidebar_games_rebuilds_the_queue_and_future_draws(self, settings, start):
        home = self.home
        import_pgn(self.db, "1. e4 e5 *", False)
        import_pgn(self.db, "1. d4 d5 *", False)
        home.path = "synthetic.db"
        home.skip.setValue(0)
        home.player.setCurrentText("local pgn")
        home.show()
        self.app.processEvents()
        previous = home.preparation
        actions = {b.text(): b for b in home.sidebar.findChildren(QPushButton)}
        self.assertIn("Games", actions)

        def exclude(dialog):
            self.assertIsNone(home.preparation)
            dialog.table.selectRow(0)
            dialog.exclude.click()
            dialog.accept()

        with patch("ctt64.ui.home.Games.exec", exclude):
            actions["Games"].click()
        self.assertEqual(len(home.pool), 1)
        self.assertIsNot(home.preparation, previous)
        self.assertEqual(home.preparation.targets, [(next(iter(home.pool)), 0)])

    @patch.object(EngineTask, "start")
    @patch("ctt64.ui.home.options", return_value={"path": "mock"})
    def test_background_retries_after_an_ongoing_comparison(self, settings, start):
        home = self.home
        home.path = "synthetic.db"
        import_pgn(self.db, "1. e4 e5 *", False)
        home.player.setCurrentText("local pgn")
        with patch("ctt64.ui.home.comparison_running", side_effect=[True, False]):
            home.show()
            self.app.processEvents()
            self.assertIsNone(home.preparation)
            self.assertTrue(home.screen_timer.isActive())
            home.screen_timer.timeout.emit()
        start.assert_called_once()

    def test_all_excluded_games_can_be_restored_without_changing_filters(self):
        from ctt64.library.sessions import set_games_excluded
        home = self.home
        import_pgn(self.db, "1. e4 e5 *", False)
        set_games_excluded(self.db, "local pgn", [1], True)
        home.player.setCurrentText("local pgn")
        home.skip.setValue(0)
        home.choose_preset("Quick practice")
        self.assertIn("Games", home.count.text())
        self.assertIn("excluded", home.count.text())
        self.assertFalse(home.train.isEnabled())
        set_games_excluded(self.db, "local pgn", [1], False)
        home.refresh()
        self.assertTrue(home.train.isEnabled())

    def test_screening_covers_distinct_games_first_and_skips_cached_decisions(self):
        pool = {i: [(1, str(i)), (3, str(i + 100))] for i in range(60)}
        queue = preparation_order(pool, {(0, 1): (0, "Other")})
        self.assertEqual({g for g, _ in queue[:60]}, set(pool))
        self.assertEqual(len(set(queue)), 119)
        self.assertNotIn((0, 1), queue)
        self.assertEqual(preparation_order({1: [(1, "a")]}, {(1, 1): (0, "Other")}), [])

    def test_home_and_settings_skip_only_positions_screened_with_the_active_profile(self):
        import_pgn(self.db, "1. e4 e5 2. Nf3 Nc6 3. Bb5 *", False)
        import_pgn(self.db, "1. d4 d5 *", False)
        settings = dict(options(self.db), path=sys.executable)
        key = profile(self.db, settings, "screen")
        self.db.execute("INSERT INTO engine_options VALUES(1, ?)", (json.dumps(settings),))
        self.db.execute("INSERT INTO screened VALUES(?, 1, 0, 20, 'Other', 0)", (key,))
        home = self.home
        home.skip.setValue(0)
        home.player.setCurrentText("local pgn")
        home.path = "synthetic.db"
        with patch.object(EngineTask, "start"):
            home.prepare_positions()
        targets = home.preparation.targets
        self.assertEqual({game for game, _ in targets[:2]}, {1, 2})
        self.assertCountEqual(targets, [(1, 2), (1, 4), (2, 0)])
        self.assertIn("screened 1/4", home.source)

        panel = Screen(home)
        self.addCleanup(panel.close)
        self.assertIn("Screened 1 of 4", panel.status.text())
        with patch("ctt64.analysis.screen.run_engine") as run:
            panel.screen()
        self.assertCountEqual(run.call_args.args[2], targets)
        panel.fields["screen"].setValue(settings["screen"] + 1)
        self.assertIn("Screened 0 of 4", panel.status.text())
        self.assertCountEqual(panel.pending, [*targets, (1, 0)])

    def test_import_prepares_positions_and_training_pauses_screening(self):
        class Worker(QObject):
            progress = Signal(str)
            updated = Signal()
            finished = Signal()
            running = False

            def start(self):
                self.running = True

            def stop(self):
                self.running = False

        home = self.home
        home.skip.setValue(0)
        home.path = "synthetic.db"
        worker = Worker()
        with patch("ctt64.ui.home.EngineTask", return_value=worker), \
             patch("ctt64.ui.home.options", return_value={"path": "mock", "precompute": True}):
            import_pgn(self.db, "1. e4 e5 *", False)
            home.player.setCurrentText("local pgn")
            home.prepare_positions()
            self.assertTrue(worker.running)
            home.weights = home.bounds = None
            home.refresh()
            home.size_input.setValue(1)
            home.train.click()
            self.assertFalse(worker.running)
            home.training.close()

    def test_install_checks_official_archive_digest_before_using_executable(self):
        archive = io.BytesIO()
        name = "stockfish-windows-x86-64-universal"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("stockfish/" + name + ".exe", b"fixture")
            bundle.writestr("../unrelated", b"ignore")
        payload = archive.getvalue()
        asset = dict(name=name + ".zip", digest="sha256:bad", size=len(payload))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / (name + ".exe")
            for valid in (False, True):
                if valid:
                    asset["digest"] = "sha256:" + hashlib.sha256(payload).hexdigest()
                data = json.dumps({"assets": [asset], "tag_name": "sf_19"}).encode()
                with patch("urllib.request.urlopen", side_effect=[io.BytesIO(data), io.BytesIO(payload)]):
                    if valid:
                        install_stockfish(target, lambda: False)
                    else:
                        with self.assertRaisesRegex(ValueError, "digest"):
                            install_stockfish(target, lambda: False)
                        self.assertFalse(target.exists())
            self.assertEqual(target.read_bytes(), b"fixture")
            self.assertEqual(list(Path(folder).iterdir()), [target])

    def test_settings_offers_install_without_changing_saved_path_on_cancel(self):
        before = options(self.db)
        dialog = Screen(self.home)
        self.addCleanup(dialog.close)
        install = next((b for b in dialog.findChildren(QPushButton) if b.text().startswith("Install Stockfish")), None)
        self.assertIsNotNone(install)
        with patch("ctt64.analysis.install.install_stockfish") as download:
            install.click()
            self.assertTrue(dialog.installer.wait(5000))
            self.app.processEvents()
        download.assert_called_once()
        self.assertTrue(dialog.path.text().endswith("universal.exe"))
        dialog.reject()
        self.assertEqual(options(self.db), before)

    def test_home_shows_saved_draft_clock_and_recent_session(self):
        import_pgn(self.db, "1. e4 e5 *", False)
        done = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        save(self.db, done, [], 12, "skipped")
        draft = start_session(self.db, [(1, 0)], "Shared", 3600, 2)
        save(self.db, draft, [], 96, "draft")
        self.home.player.setCurrentText("local pgn")
        self.home.show()
        labels = " ".join(l.text() for l in self.home.findChildren(QLabel) if l.isVisible())
        self.assertIn("58:24", labels)
        self.assertIn("Position 1 of 1", labels)
        self.home.recent.click()
        self.assertEqual(self.home.training.attempt, done)
        self.home.training.close()

    def test_offline_review_can_return_home_without_engine_actions(self):
        self.home.sample.click()
        window = self.home.training
        self.addCleanup(window.close)
        window.persist("skipped")
        self.app.processEvents()
        actions = {b.text(): b for b in window.findChildren(QPushButton) if b.isVisible()}
        self.assertNotIn("Compare with Stockfish", actions)
        actions["Back to Home"].click()
        self.assertTrue(self.home.isVisible())

    def test_engine_setup_fits_a_short_laptop_screen(self):
        dialog = Screen(self.home)
        self.addCleanup(dialog.close)
        dialog.show()
        self.assertLessEqual(dialog.minimumSizeHint().height(), 660)

    def test_quick_practice_starts_fresh_even_with_an_exam_in_progress(self):
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        draft = start_session(self.db, [(1, 0)], "Shared", 1234, 2)
        home = self.home
        home.player.setCurrentText("local pgn")
        home.skip.setValue(0)
        home.show()
        quick = next((b for b in home.findChildren(QPushButton) if b.text() == "Quick practice"), None)
        self.assertIsNotNone(quick)
        self.assertTrue(quick.isVisible())
        quick.click()
        window = home.training
        self.assertNotEqual(window.attempt, draft)
        self.assertEqual((len(window.attempts), window.mode, window.seconds, window.delayed),
                         (1, "Untimed", 0, 0))
        window.persist("skipped")
        window.close()
        self.assertEqual(home.draft, draft)
        self.assertEqual(home.seconds, 1234)

    def test_sidebar_logo_loads_in_both_themes(self):
        for dark in (True, False):
            self.home.dark_mode.setChecked(dark)
            brand = self.home.sidebar.findChild(QLabel, "brand")
            self.assertFalse(brand.pixmap().isNull())
            self.assertEqual(brand.accessibleName(), "Chess ThinkTwice 64")

    def test_preset_cards_describe_the_settings_opened_by_customize(self):
        import_pgn(self.db, "1. e4 e5 *", False)
        home = self.home
        home.player.setCurrentText("local pgn")
        home.show()
        for name, count, details, settings in [
            ("Quick practice", "1 position", "Untimed · Immediate feedback", (1, "Untimed", 0, 0)),
            ("Exam", "6 positions", "90 min shared · One submission", (6, "Shared", 5400, 2)),
        ]:
            with self.subTest(name=name):
                home.navigation.button(home.HOME).click()
                button = next(b for b in home.presets.findChildren(QPushButton)
                              if b.accessibleName() == "Customize " + name)
                labels = [label.text() for label in button.parentWidget().findChildren(QLabel)]
                self.assertIn(count, labels)
                self.assertIn(details, labels)
                button.click()
                self.assertEqual((home.size_input.value(), home.mode.currentText(), home.seconds,
                                  home.feedback.currentIndex()), settings)

    def test_customize_presets_keep_filters_and_restore_exam_screening(self):
        import_pgn(self.db, "1. d4 d5 *", False)
        home = self.home
        home.player.setCurrentText("local pgn")
        home.skip.setValue(0)
        home.show()
        for preset in ("Quick practice", "Exam"):
            home.navigation.button(home.HOME).click()
            buttons = {b.accessibleName(): b for b in home.findChildren(QPushButton) if b.isVisible()}
            self.assertIn("Customize " + preset, buttons)
            buttons["Customize " + preset].click()
            self.assertEqual(home.pages.currentIndex(), home.NEW_SESSION)
            self.assertEqual(home.skip.value(), 0)
            if preset == "Quick practice":
                self.assertIsNone(home.weights)
                self.assertIsNone(home.bounds)
                self.assertTrue(home.train.isEnabled())
            else:
                self.assertEqual((home.size_input.value(), home.seconds, home.mode.currentText(),
                                  home.feedback.currentIndex()), (6, 5400, "Shared", 2))
                self.assertEqual(home.weights, dict.fromkeys(CATEGORIES, 1))
                self.assertEqual(home.bounds, (-300, 300))
                self.assertFalse(home.train.isEnabled())
        self.assertFalse(self.db.execute("SELECT 1 FROM sessions").fetchone())

    def test_short_game_recovery_preserves_exclusions_and_exam_clock(self):
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        self.db.execute("INSERT INTO flags SELECT 'local pgn', position_key, 'Exclude' FROM positions WHERE ply=0")
        home = self.home
        home.player.setCurrentText("local pgn")
        home.show()
        next(b for b in home.findChildren(QPushButton) if b.text() == "Exam").click()
        self.assertIn("early moves", home.count.text())
        buttons = {b.text(): b for b in home.findChildren(QPushButton) if b.isVisible()}
        buttons["Include early moves"].click()
        self.assertFalse(home.train.isEnabled())
        self.assertIn("screen", home.count.text())
        buttons["Unrestricted random"].click()
        self.assertEqual((home.weights, home.bounds), (None, None))
        self.assertEqual([ply for ply, key in home.games[1]], [2])
        self.assertIn("1 eligible game", home.count.text())
        self.assertEqual((home.seconds, home.feedback.currentIndex()), (5400, 2))
        self.assertTrue(home.train.isEnabled())

    def test_continue_practice_avoids_the_last_position_when_another_is_available(self):
        import_pgn(self.db, "1. d4 d5 2. c4 *", False)
        home = self.home
        home.player.setCurrentText("local pgn")
        home.skip.setValue(0)
        home.choose_preset("Quick practice", start=True)
        first = home.training
        self.addCleanup(first.close)
        first.persist("skipped")
        self.app.processEvents()
        actions = {b.text(): b for b in first.findChildren(QPushButton) if b.isVisible()}
        self.assertIn("Practice again", actions)
        actions["Practice again"].click()
        self.assertNotEqual(first.current.ply(), home.training.current.ply())
        self.assertTrue(home.training.isVisible())
        self.assertEqual(home.training.mode, "Untimed")
        home.training.close()
        self.assertEqual(home.history.count(), 1)

    def test_short_exam_confirms_actual_count_and_resumes_saved_clock(self):
        import_pgn(self.db, "1. e4 e5 *", False)
        home = self.home
        home.player.setCurrentText("local pgn")
        home.skip.setValue(0)
        with patch("ctt64.ui.home.screening", return_value={(1, 0): (300, "Other")}), \
             patch.object(QMessageBox, "question", return_value=QMessageBox.Yes) as confirm:
            home.choose_preset("Exam", start=True)
        self.addCleanup(home.training.close)
        prompt = confirm.call_args.args[2]
        self.assertIn("1 of 6", prompt)
        self.assertIn("Shared 15:00", prompt)
        count, settings = self.db.execute("SELECT count, settings FROM sessions").fetchone()
        self.assertEqual((count, json.loads(settings)["requested_count"]), (1, 6))
        attempt = home.training.attempt
        home.training.close()
        home.choose_preset("Quick practice")
        home.navigation.button(home.HOME).click()
        home.resume.click()
        self.assertEqual((home.training.attempt, home.training.seconds, home.training.delayed), (attempt, 900, 2))
        home.training.close()

    def test_screening_waits_for_background_correction(self):
        import_pgn(self.db, "1. d4 d5 *", False)
        home = self.home
        home.player.setCurrentText("local pgn")
        home.skip.setValue(0)
        home.path = "synthetic.db"
        comparison = EngineTask(home.path, {}, [(1, 0)], attempt=1)
        comparison.setParent(self.app)
        self.addCleanup(comparison.setParent, None)
        with patch.object(comparison, "isRunning", return_value=True), \
             patch("ctt64.ui.home.options", return_value={"path": "mock"}), \
             patch.object(EngineTask, "start") as launch:
            home.prepare.click()
            launch.assert_not_called()
            self.assertIn("comparison", home.preparation_label.text())

    def test_background_batches_fill_the_pool_without_another_click_or_repeats(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "ctt64.db"
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        initialize(db)
        import_pgn(db, "1. e4 e5 2. Nf3 *", False)
        settings = dict(options(db), path=sys.executable, batch=1)
        with db:
            db.execute("INSERT INTO engine_options VALUES(1, ?)", (json.dumps(settings),))
        home = Home(db, path)
        self.addCleanup(home.close)
        home.skip.setValue(0)
        engine = SyntheticEngine()
        engine.close = Mock()
        with patch("chess.engine.SimpleEngine.popen_uci", return_value=engine):
            home.prepare.click()
            self.assertTrue(home.preparation.wait(5000))
            self.app.processEvents()
            self.assertIsNone(home.preparation)
            self.assertEqual(len(home.scores), 2)
            self.assertNotIn("Prepare more", home.prepare.text())
            home.prepare_positions()
            self.assertTrue(home.prepare.isHidden())
            self.assertIsNone(home.preparation)
            self.assertIn("ready", home.preparation_label.text())

    def test_sync_does_not_start_a_new_batch_after_cancellation(self):
        import_pgn(self.db, "1. e4 e5 *", False)
        home = self.home
        home.player.setCurrentText("local pgn")
        home.skip.setValue(0)
        home.path = "synthetic.db"
        with patch("ctt64.ui.home.options", return_value={"path": "mock"}), \
             patch.object(EngineTask, "start") as launch:
            home.worker = Mock(result=SyncResult("cancelled", "Stopped after January."))
            home.finish_sync()
            launch.assert_not_called()
            self.assertEqual(home.sync_button.text(), "Sync")
            home.worker = Mock(result=SyncResult("complete", "Imported one game."))
            home.finish_sync()
            self.assertEqual(home.message.text(), "Imported one game.")
            launch.assert_called_once()
