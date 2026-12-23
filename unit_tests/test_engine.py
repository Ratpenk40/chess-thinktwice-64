import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import chess.engine
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QTableWidget

from ctt64.ui.home import Home
from ctt64.training.decision import load, save
from ctt64.analysis.engine import (
    Analysis, EngineTask, comparison_preview, options, profile, saved_comparison, screening,
)
from ctt64.analysis.metrics import decision_metrics, loss, player_score, summary, time_text
from ctt64.analysis.review import Comparison, compare, history
from ctt64.analysis.screen import Screen, filter_pool
from ctt64.analysis.statistics import engine_label
from ctt64.library.sessions import category, draw, start_session
from ctt64.library.sync import initialize, sync
from ctt64.training.window import Training
from unit_tests.test_sync import ALL, JAN, game


class SamplingTests(unittest.TestCase):
    def test_boundaries_and_missing_scores(self):
        for scores, name in [
            ((-60, -140, -260), "Blunder"),
            ((20, 10, -179), "Missed opportunity"),
            ((30, -10, "Black mates in 1"), "Other"),
            ((-60, -140, -160), "Missed opportunity"),
            ((-51, -131, -150), "Difficult defence"),
            ((-50, -130, -149), "Critical decision"),
            ((0, -79, 1), "Other"), ((4, -16, -3), "Several options"),
            ((4, -17, None), "Other"), ((10, None, 10), "Other"),
            (("White mates in 3", 80, 5), "Other"),
        ]:
            with self.subTest(scores=scores):
                self.assertEqual(category(*scores), name)

    def test_weights_shortage_redistribution_and_bounds(self):
        games = {i: [(4, str(i))] for i in range(10)}
        labels = {(i, 4): "A" if i < 3 else "B" for i in games}
        with self.assertRaises(ValueError):
            draw(games, 3, labels=labels, weights={"A": 0, "B": 0})
        for weights, count, size, a_count in [
            ({"A": 1, "B": 3}, 5, 5, 1), ({"A": 9, "B": 1}, 8, 8, 3),
            ({"A": 2, "B": 0}, 8, 3, 3), ({"A": 1, "B": 1}, 12, 10, 3),
        ]:
            result = draw(games, count, 17, labels, weights)
            self.assertEqual(len(result), size)
            self.assertEqual(sum(labels[item] == "A" for item in result), a_count)
        scores = {(1, 4): (-200, "A"), (2, 4): (200, "B"), (3, 4): ("mate", "B")}
        filtered, _ = filter_pool(games, scores, None, (-200, 200))
        self.assertEqual(set(filtered), {1, 2})
        filtered, _ = filter_pool(games, scores, {"A": 0, "B": 1}, None)
        self.assertEqual(set(filtered), {2, 3})

    def test_uniform_plies_not_games(self):
        games = {1: [(1, "one")], 2: [(2, "two"), (3, "three"), (4, "four")]}
        hits = sum(draw(games, 1, seed)[0][0] == 1 for seed in range(1000))
        self.assertTrue(210 < hits < 290)


class MetricTests(unittest.TestCase):
    def test_examples_and_reduced_ranking(self):
        def black(cp):
            return player_score(chess.engine.PovScore(chess.engine.Cp(cp), chess.WHITE), chess.BLACK)

        choice = dict(final=True, move="d", score=black(-35), lines=[])
        report = dict(best=black(-60), game_score=black(40), choices=[choice],
                      ranking=list("abcde"), legal=8)
        result = decision_metrics(report)
        self.assertEqual((result["loss"], result["change"]), (25, 75))
        self.assertEqual([result[k] for k in (1, 3, 5)], [False, False, True])
        report.update(game_score=35, ranking=["a", "b", "b"])
        choice["score"] = 10
        result = decision_metrics(report)
        self.assertEqual(result["change"], -25)
        self.assertIsNone(result[3])
        self.assertIsNone(result[5])
        report.update(legal=1, ranking=["d"], best="Black mates in 1")
        choice["score"] = "Black mates in 1"
        result = decision_metrics(report)
        self.assertIsNone(result["loss"])
        self.assertIsNone(result["change"])
        self.assertTrue(result[5])
        self.assertIn("Unavailable", summary([report]))
        self.assertEqual(loss(10, 12), 0)
        self.assertEqual(time_text(123 * 60 + 4 - 120 * 60, True), "+03:04")

    def test_reply_losses_and_shared_prefix(self):
        self.assertEqual(loss(-20, 90, False), 110)
        self.assertEqual(loss(-20, -10, False), 10)
        paths = {}
        for name, reply, cost, next_move in [("a", "d5", 110, "e5"), ("b", "e5", 10, "d4"),
                                            ("c", "e5", 10, "Nf3")]:
            paths[name] = [{}, dict(uci="e4"), dict(uci=reply, loss=cost), dict(uci=next_move, loss=30)]
        report = dict(best=10, game_score=20, ranking=["e4"], legal=20, paths=paths,
                      choices=[dict(final=False), dict(final=True, move="e4", score=10, lines=list(paths))])
        result = decision_metrics(report)
        self.assertEqual(result["opponent"], [False, True])
        self.assertEqual(result["first"], [False, True])
        self.assertEqual(result["player"], [True] * 3)
        self.assertEqual(result["loss"], 0)
        self.assertIn("strong first reply   1/1", summary([report]))


class SyntheticEngine:
    id = {"name": "Testfish 1"}
    options = {key: Mock(min=1, max=256) for key in ("MultiPV", "Threads", "Hash")}

    def __init__(self):
        self.calls = []
        self.depths = []
        self.times = []
        self.configure = Mock()

    def analyse(self, board, limit, multipv, root_moves):
        self.calls.append((board.ply(), root_moves))
        self.depths.append(limit.depth)
        self.times.append(limit.time)
        moves = root_moves or list(board.legal_moves)[:multipv]
        result = []
        for rank, move in enumerate(moves):
            child = board.copy()
            child.push(move)
            value = chess.engine.Cp(50 - 13 * board.ply() - rank)
            if child.is_checkmate():
                value = chess.engine.Mate(1 if board.turn else -1)
            pv = [move]
            if not child.is_game_over():
                pv.append(next(iter(child.legal_moves)))
            result.append(dict(score=chess.engine.PovScore(value, chess.WHITE), pv=pv))
        return result


class SearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        self.settings = dict(options(self.db), path=sys.executable, lines=2)
        self.engine = SyntheticEngine()
        self.import_game()
        self.attempt = start_session(self.db, [(1, 0)], "Shared", 7200, True)
        self.candidates = [dict(final=False, move="d4", reason="", lines=[]),
                           dict(final=True, move="e4", reason="space", lines=[["e5 Nf3", "develop"]])]
        save(self.db, self.attempt, self.candidates, 7384, "submitted")

    def import_game(self):
        with patch("ctt64.library.sync.fetch", side_effect=[[JAN], [game("a")]]):
            sync(self.db, "alice", *ALL, Mock(), lambda: False)

    def test_default_stratified_selection_and_pawn_limits(self):
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        panel = Screen(home)
        self.assertEqual(panel.strategy.currentText(), "Stratified")
        self.assertTrue(panel.range.isChecked())
        self.assertEqual([field.value() for field in panel.bounds], [-3, 3])
        games = {i: [(0, str(i))] for i in range(6)}
        scores = {(i, 0): (value, "Other") for i, value in enumerate([-301, -300, 300, 301, "mate"])}
        filtered, _ = filter_pool(games, scores, home.weights, home.bounds)
        self.assertEqual(set(filtered), {1, 2})
        panel.strategy.setCurrentText("Random")
        panel.range.setChecked(False)
        panel.accept()
        self.assertIsNone(home.weights)
        self.assertIsNone(home.bounds)

    def test_default_engine_and_saved_override(self):
        with tempfile.TemporaryDirectory() as folder, patch(
            "ctt64.analysis.engine.QStandardPaths.writableLocation", return_value=folder
        ):
            self.assertEqual(options(self.db)["path"], "")
            default = Path(folder) / "engines/sf_19/stockfish-windows-x86-64-universal.exe"
            default.parent.mkdir(parents=True)
            default.touch()
            self.assertEqual(options(self.db)["path"], str(default))
            home = Home(self.db, ":memory:")
            self.addCleanup(home.close)
            panel = Screen(home)
            custom = str(Path(folder) / "custom.exe")
            with patch("ctt64.analysis.screen.QFileDialog.getOpenFileName", return_value=(custom, "")):
                panel.browse()
            panel.accept()
            reopened = Screen(home)
            self.assertEqual(reopened.path.text(), custom)
            reopened.precompute.setChecked(False)
            next(b for b in reopened.findChildren(QPushButton) if b.text() == "Use default").click()
            reopened.accept()
            self.assertEqual(options(self.db)["path"], str(default))
            self.assertFalse(options(self.db)["precompute"])

    def test_blunders_only_respects_evaluation_bounds_and_resets(self):
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        panel = Screen(home)
        panel.strategy.setCurrentText("Random")
        next(b for b in panel.findChildren(QPushButton) if b.text() == "Blunders only").click()
        panel.accept()
        scores = {(1, 0): (100, "Blunder"), (2, 0): (0, "Missed opportunity"), (3, 0): (301, "Blunder")}
        games = {i: [(0, str(i))] for i in (1, 2, 3)}
        filtered, _ = filter_pool(games, scores, home.weights, home.bounds)
        self.assertEqual(set(filtered), {1})
        next(b for b in panel.findChildren(QPushButton) if b.text() == "Equal weights").click()
        panel.accept()
        self.assertEqual(set(home.weights.values()), {1})

    def test_upgrade_missed_opportunities_from_ranked_and_forced_searches(self):
        self.db.execute("DROP TABLE screened")
        self.db.execute("""CREATE TABLE screened(profile TEXT, game_id INTEGER, ply INTEGER, score,
                        category TEXT, PRIMARY KEY(profile,game_id,ply))""")
        for key in ("ranked", "forced", "missing"):
            self.db.execute("INSERT INTO screened VALUES (?,1,0,50,'Missed opportunity')", (key,))
        for key, forced, scores in [("ranked", "", [50, -149]), ("forced", "", [50, 10]),
                                    ("forced", "e2e4", [-150])]:
            self.db.execute("INSERT INTO searches VALUES (?,1,0,'',?,?)",
                            (key, forced, json.dumps([{"score": score} for score in scores])))
        initialize(self.db)
        initialize(self.db)
        rows = self.db.execute("SELECT profile, category, original_loss FROM screened ORDER BY profile")
        self.assertEqual(rows.fetchall(), [("forced", "Blunder", 200),
                                           ("missing", "Missed opportunity", None),
                                           ("ranked", "Missed opportunity", 199)])

    def task(self, correction=False):
        job = EngineTask("", self.settings, [(1, 0)], self.attempt if correction else None)
        job.engine = self.engine
        return job

    def test_depths_and_cache_profiles(self):
        legacy = dict(path=sys.executable, correction=18, screen=10, threads=1, hash=128, lines=2)
        self.db.execute("INSERT INTO engine_options VALUES(1,?)", (json.dumps(legacy),))
        settings = options(self.db)
        self.assertEqual((settings["correction"], settings["continuation"]), (14, 11))
        self.task(True).analyse(self.db)
        for (ply, forced), depth in zip(self.engine.calls, self.engine.depths):
            self.assertEqual(depth, 11 if ply else 14)
        changed = dict(settings, continuation=10)
        self.assertEqual(profile(self.db, settings, "screen"), profile(self.db, changed, "screen"))
        self.assertNotEqual(profile(self.db, settings, "correction"), profile(self.db, changed, "correction"))

    def test_time_limit_applies_to_every_comparison_search_but_not_screening(self):
        self.assertEqual(self.settings["max_seconds"], 0)
        original = profile(self.db, self.settings, "correction")
        self.assertNotIn("max_seconds", json.loads(original))
        screen = profile(self.db, self.settings, "screen")
        self.settings["max_seconds"] = 2
        self.assertEqual(screen, profile(self.db, self.settings, "screen"))
        self.task().analyse(self.db)
        self.assertEqual(set(self.engine.times), {None})
        self.engine = SyntheticEngine()
        self.task(True).analyse(self.db)
        config, _ = saved_comparison(self.db, self.attempt)
        self.assertEqual(config["max_seconds"], 2)
        self.assertEqual(set(self.engine.times), {2})
        self.assertEqual(set(self.engine.depths), {14, 11})
        self.assertTrue(any(forced for _, forced in self.engine.calls))

    def test_history_distinguishes_timed_and_unlimited_searches(self):
        config = dict(version="Testfish", depth=14, continuation=11)
        self.assertNotIn("per search", engine_label(json.dumps(config)))
        self.assertIn("2 s per search", engine_label(json.dumps(dict(config, max_seconds=2))))

    def test_rerun_returns_new_report_and_keeps_completed_history(self):
        first = self.task(True)
        first.analyse(self.db)
        saved = saved_comparison(self.db, self.attempt)
        self.assertEqual(first.completed_report, saved[1])
        self.settings["lines"] = 4
        rerun = self.task(True)
        self.assertIsNone(rerun.completed_report)
        rerun.analyse(self.db)
        self.assertEqual(len(rerun.completed_report["ranking"]), 4)
        self.assertEqual(saved_comparison(self.db, self.attempt), saved)

    def test_old_reports_remain_complete(self):
        self.db.execute("DROP TABLE reports")
        self.db.execute("CREATE TABLE reports(attempt INTEGER PRIMARY KEY, profile TEXT, data TEXT)")
        self.db.execute("INSERT INTO reports VALUES(?, 'old', 'saved')", (self.attempt,))
        initialize(self.db)
        self.task(True).analyse(self.db)
        self.assertEqual(self.db.execute("SELECT profile,data,complete FROM reports").fetchone(),
                         ("old", "saved", 1))

    def test_screen_cancel_retry_sync_and_config(self):
        job = self.task()
        self.db.execute("DELETE FROM complete_months")
        original = self.engine.analyse
        def interrupt(*args, **kwargs):
            if self.engine.calls:
                raise InterruptedError()
            return original(*args, **kwargs)
        with patch.object(self.engine, "analyse", interrupt), self.assertRaises(InterruptedError):
            job.analyse(self.db)
        self.assertFalse(screening(self.db, self.settings, "alice"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM searches").fetchone()[0], 1)
        job.analyse(self.db)
        self.assertEqual(len(self.engine.calls), 2)
        self.import_game()
        job.analyse(self.db)
        self.assertEqual(len(self.engine.calls), 2)
        self.assertIn((1, 0), screening(self.db, self.settings, "alice"))
        self.assertEqual(self.db.execute("SELECT original_loss FROM screened").fetchone(), (0,))
        self.settings["screen"] += 1
        self.assertFalse(screening(self.db, self.settings, "alice"))
        job.analyse(self.db)
        self.assertEqual(len(self.engine.calls), 4)
        self.engine.id = {"name": "Testfish 2"}
        job.analyse(self.db)
        self.assertEqual(len(self.engine.calls), 6)
        self.settings["threads"] = 999
        with self.assertRaisesRegex(ValueError, "Threads"):
            job.analyse(self.db)

    def test_background_reuses_searches_without_freezing_the_draft(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = sqlite3.connect(Path(folder.name) / "test.db")
        self.addCleanup(db.close)
        self.db.backup(db)
        attempt = start_session(db, [(1, 0)], "Untimed", 0, True)
        self.engine.close = Mock()
        with patch("ctt64.training.window.options", return_value=self.settings), patch(
            "chess.engine.SimpleEngine.popen_uci", return_value=self.engine
        ) as launch:
            window = Training(db, attempt)
            self.addCleanup(window.close)
            self.assertTrue(window.background.wait(5000))
            initial = len(self.engine.calls)
            self.assertGreater(initial, 0)
            card = window.cards[0]
            card.move.setText("d4")
            card.lines[0][0].setText("invalid")
            window.persist()
            launch.assert_called_once()
            card.lines[0][0].setText("d5 c4")
            window.persist()
            self.assertTrue(window.background.wait(5000))
            searches = len(self.engine.calls)
            self.assertGreater(searches, initial)
            card.reason.setText("New comment")
            window.persist()
            self.assertEqual(launch.call_count, 2)
            self.assertEqual(load(db, attempt)[2], "draft")
            self.assertFalse(db.execute("SELECT 1 FROM reports WHERE attempt=?", (attempt,)).fetchone())
            self.assertFalse(window.message.text())
            window.persist("submitted")
            job = EngineTask("", self.settings, [(1, 0)], attempt)
            job.engine = self.engine
            job.analyse(db)
            self.assertEqual(len(self.engine.calls), searches)
            self.assertEqual(load(db, attempt)[0][0]["reason"], "New comment")
            self.assertTrue(db.execute("SELECT 1 FROM reports WHERE attempt=?", (attempt,)).fetchone())

    def test_background_disabled_and_history_do_not_start_stockfish(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = sqlite3.connect(Path(folder.name) / "disabled.db")
        self.addCleanup(db.close)
        self.db.backup(db)
        with patch("ctt64.training.window.EngineTask") as worker:
            previous = Training(db, self.attempt)
            previous.close()
            db.execute("INSERT INTO engine_options VALUES(1,?)",
                       (json.dumps(dict(self.settings, precompute=False)),))
            attempt = start_session(db, [(1, 0)], "Untimed", 0, False)
            window = Training(db, attempt)
            window.cards[0].move.setText("e4")
            window.persist()
            window.close()
            worker.assert_not_called()

    def test_session_summary_keeps_valid_scores_and_marks_unusable_reports_pending(self):
        report = dict(best=40, game_score=0, ranking=["d2d4"], legal=20,
                      choices=[dict(move="e2e4", score=5, lines=[], final=True)])
        for data, loss, analysis, counts in [
            (json.dumps(report), "35", "Unavailable", "0 pending   ·   1 analysed"),
            (json.dumps(dict(report, choices=[])), "—", "Pending", "1 pending   ·   0 analysed"),
            ("broken", "—", "Pending", "1 pending   ·   0 analysed"),
        ]:
            with self.subTest(data=data):
                self.db.execute("INSERT OR REPLACE INTO reports(attempt,profile,data) VALUES(?,?,?)",
                                (self.attempt, "old engine", data))

                def check(dialog):
                    grid = dialog.findChild(QTableWidget)
                    self.assertEqual(grid.item(0, 3).text(), loss)
                    self.assertEqual(grid.item(0, 8).text(), analysis)
                    self.assertIn(counts, " ".join(label.text() for label in dialog.findChildren(QLabel)))

                with patch.object(QDialog, "exec", check):
                    history(None, self.db, self.attempt)

    def test_interrupted_correction_paths_history_and_reopen(self):
        job = self.task(True)
        original = self.engine.analyse
        def interrupt(*args, **kwargs):
            if len(self.engine.calls) == 5:
                raise chess.engine.EngineTerminatedError("offline")
            return original(*args, **kwargs)
        with patch.object(self.engine, "analyse", interrupt), self.assertRaises(chess.engine.EngineError):
            job.analyse(self.db)
        self.assertEqual(self.db.execute("SELECT complete FROM reports").fetchone(), (0,))
        def pending(dialog):
            self.assertEqual(dialog.findChild(QTableWidget).item(0, 8).text(), "Pending")
        with patch.object(QDialog, "exec", pending):
            history(None, self.db, self.attempt)
        _, partial = comparison_preview(self.db, job.key, (1, 0), self.candidates)
        self.assertEqual(partial["best"], 50)
        self.assertIsNone(partial["paths"]["Original game"][-1]["score"])
        self.assertEqual(len(self.engine.calls), 5)
        job.analyse(self.db)
        self.assertEqual(load(self.db, self.attempt)[0], self.candidates)
        key, data = self.db.execute("SELECT profile, data FROM reports WHERE complete=1 AND updated_utc IS NOT NULL").fetchone()
        report = json.loads(data)
        self.assertEqual(report["metrics"]["loss"], decision_metrics(report)["loss"])
        self.assertNotIn("e2e4", report["ranking"])
        self.assertEqual(report["choices"][1]["score"], 50)
        self.assertEqual(len(report["paths"]), 6)
        for points in report["paths"].values():
            board = chess.Board()
            for ply, point in enumerate(points):
                if ply:
                    board.push_uci(point["uci"])
                self.assertEqual(board.fen(), point["fen"])
                self.assertEqual(point["score"], 50 - 13 * ply)
        dialog = Comparison(None, json.loads(key), report, self.candidates)
        self.addCleanup(dialog.close)
        self.assertIn("develop", dialog.detail.text())
        for row, (_, point) in enumerate(dialog.points):
            dialog.grid.selectRow(row)
            dialog.findChild(QPushButton).click()
            self.assertEqual(chess.Board(self.app.clipboard().text()).fen(), point["fen"])
        self.settings["lines"] = 1
        self.db.execute("INSERT INTO engine_options VALUES(1,?)", (json.dumps(self.settings),))
        with patch.object(QDialog, "exec", return_value=0), patch("ctt64.analysis.review.run_engine") as launch:
            history(None, self.db, self.attempt)
            compare(None, self.db, self.attempt)
            launch.assert_not_called()
        self.assertEqual(self.db.execute("SELECT data FROM reports").fetchone()[0], data)

    def test_comparison_updates_require_the_active_profile(self):
        job = self.task(True)
        job.key = profile(self.db, self.settings, "correction", self.engine.id["name"])
        config, preview = comparison_preview(self.db, job.key, (1, 0), self.candidates)
        job.save_report(self.db, preview, False)
        other = profile(self.db, dict(self.settings, lines=1), "correction", self.engine.id["name"])
        self.assertIsNone(saved_comparison(self.db, self.attempt))
        self.assertIsNone(saved_comparison(self.db, self.attempt, active_profile=other))
        self.assertEqual(saved_comparison(self.db, self.attempt, active_profile=job.key), (config, preview))
        job.analyse(self.db)
        self.assertIsNotNone(saved_comparison(self.db, self.attempt))
        self.assertIsNone(saved_comparison(self.db, self.attempt, active_profile=other))

    def test_live_preview_keeps_selected_line_and_position(self):
        job = self.task(True)
        key = profile(self.db, self.settings, "correction", self.engine.id["name"])
        job.key = key
        search = Analysis(self.db, self.engine, key, 1, 0, lambda: False)
        search.search(search.root)

        def display(dialog):
            self.assertIsNone(dialog.report["game_score"])
            dialog.selector.setCurrentIndex(0)
            dialog.grid.selectRow(dialog.grid.rowCount() - 1)
            fen = dialog.fen
            dialog.grid.item(dialog.grid.currentRow(), 0).setText("Played in the game")
            job.analyse(self.db)
            self.assertEqual(dialog.selector.currentIndex(), 0)
            self.assertEqual(dialog.selected_line, "Original game")
            self.assertEqual(dialog.fen, fen)
            self.assertEqual(dialog.grid.currentRow(), dialog.grid.rowCount() - 1)
            self.assertIsNotNone(dialog.report["game_score"])
            self.assertIn("metrics", dialog.report)
            return QDialog.Accepted

        with patch.object(Comparison, "exec", display), patch("ctt64.analysis.review.run_engine", return_value=job) as launch:
            compare(None, self.db, self.attempt)
            launch.assert_called_once()
        self.assertEqual(self.engine.calls.count((0, None)), 1)
        self.assertEqual(load(self.db, self.attempt)[0], self.candidates)

    def test_engine_variations_and_live_board_navigation(self):
        self.settings["lines"] = 5
        job = self.task(True)
        job.key = profile(self.db, self.settings, "correction", self.engine.id["name"])
        cached = Analysis(self.db, None, job.key, 1, 0, lambda: False)
        dialog = Comparison(None, json.loads(job.key), cached.correction(self.candidates), self.candidates)
        self.addCleanup(dialog.close)
        dialog.follow(self.db, self.attempt, job)
        self.assertFalse(dialog.moves)
        search = Analysis(self.db, self.engine, job.key, 1, 0, lambda: False)
        ranked = search.search(search.root)
        job.save_report(self.db, cached.correction(self.candidates), False)
        self.assertEqual(dialog.variations, ranked[:4])
        self.assertEqual(dialog.tabs.currentIndex(), 0)
        for rank, line in enumerate(ranked[:4]):
            board = chess.Board()
            dialog.moves[rank, 1].click()
            board.push_uci(line["pv"][0])
            self.assertEqual(dialog.fen, board.fen())
            dialog.next.click()
            board.push_uci(line["pv"][1])
            self.assertEqual(dialog.fen, board.fen())
            self.assertTrue(dialog.moves[rank, 2].isChecked())
            self.assertFalse(dialog.next.isEnabled())
            dialog.previous.click()
            dialog.start.click()
            self.assertEqual(dialog.fen, chess.STARTING_FEN)
        self.assertEqual(len(self.engine.calls), 1)
        dialog.moves[2, 2].click()
        fen = dialog.fen
        job.analyse(self.db)
        self.assertEqual(dialog.fen, fen)
        self.assertTrue(dialog.moves[2, 2].isChecked())
        self.assertFalse(dialog.cursor.get_visible())
        self.assertEqual(dialog.report["engine_lines"], ranked)
        dialog.tabs.setCurrentIndex(1)
        dialog.grid.selectRow(0)
        self.assertEqual(dialog.fen, chess.STARTING_FEN)
        self.assertTrue(dialog.cursor.get_visible())

    def test_old_comparison_uses_saved_variations_without_engine(self):
        self.task(True).analyse(self.db)
        report = json.loads(self.db.execute("SELECT data FROM reports").fetchone()[0])
        lines = report.pop("engine_lines")
        self.db.execute("UPDATE reports SET data=?", (json.dumps(report),))

        def check(dialog):
            self.assertEqual(dialog.variations, lines)
            self.assertEqual(len(lines), 2)
            self.assertNotIn((2, 1), dialog.moves)

        with patch.object(Comparison, "exec", check), patch("ctt64.analysis.review.run_engine") as launch:
            compare(None, self.db, self.attempt)
            launch.assert_not_called()
        self.assertEqual(json.loads(self.db.execute("SELECT data FROM reports").fetchone()[0]), report)

    def test_original_game_progress_is_limited_to_comparison_horizon(self):
        self.db.execute("UPDATE games SET pgn=? WHERE id=1",
                        ("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 1-0",))
        key = profile(self.db, self.settings, "correction", self.engine.id["name"])
        search = Analysis(self.db, self.engine, key, 1, 0, lambda: False)
        progress = []
        result = search.correction(self.candidates[1:], progress.append)
        self.assertEqual(progress[-1], "Line 4/4 · Original game · half-move 8/8")
        self.assertEqual(len(result["paths"]["Original game"]), 9)  # Includes start.

    def test_history_skips_pending_and_shared_time(self):
        with patch("ctt64.library.sync.fetch", side_effect=[[JAN], [game("a"), game("b")]]):
            self.db.execute("DELETE FROM complete_months")
            sync(self.db, "alice", *ALL, Mock(), lambda: False)
        first = start_session(self.db, [(1, 0), (2, 2)], "Shared", 7200, False)
        save(self.db, first, self.candidates, 7000, "submitted")
        save(self.db, first + 1, [], 384, "skipped")

        def check(dialog):
            grid = dialog.findChild(QTableWidget)
            self.assertEqual(grid.item(1, 6).text(), "+03:04")
            labels = " ".join(label.text() for label in dialog.findChildren(QLabel))
            self.assertIn("1 skipped", labels)
            self.assertIn("1 pending", labels)
            self.assertIn("0 measured", labels)

        with patch.object(QDialog, "exec", check):
            history(None, self.db, first)

    def test_history_uses_only_completed_comparisons_for_decision_totals(self):
        with patch("ctt64.library.sync.fetch", side_effect=[[JAN], [game("b"), game("c")]]):
            self.db.execute("DELETE FROM complete_months")
            sync(self.db, "alice", *ALL, Mock(), lambda: False)
        first = start_session(self.db, [(1, 0), (2, 2), (3, 4)], "Shared", 60, False)
        save(self.db, first, self.candidates, 30, "submitted")
        save(self.db, first + 1, [dict(move="Nf3", final=True, reason="", lines=[])], 20, "submitted")
        save(self.db, first + 2, [], 15, "skipped")
        job = EngineTask("", self.settings, [(1, 0)], first)
        job.engine = self.engine
        job.analyse(self.db)

        def check(dialog):
            grid = dialog.findChild(QTableWidget)
            labels = " ".join(label.text() for label in dialog.findChildren(QLabel))
            self.assertIn("1 skipped   ·   1 pending   ·   1 analysed", labels)
            self.assertIn("Total 01:05 (+00:05)", labels)
            self.assertIn(f"Mean decision loss   {grid.item(0, 3).text()}.0 cp   (1 measured)", labels)
            self.assertIn("Top 1   0/1", labels)
            self.assertIn("Top 3   Unavailable (0)", labels)

        with patch.object(QDialog, "exec", check):
            history(None, self.db, first)

    def test_black_mate_truncates_and_draw_is_zero(self):
        pgn = "1. f3 e5 2. g4 Qh4# 0-1"
        self.db.execute("UPDATE games SET pgn=?, black=1 WHERE id=1", (pgn,))
        key = profile(self.db, self.settings, "correction", "Testfish")
        search = Analysis(self.db, self.engine, key, 1, 3, lambda: False)
        line = search.path(["d8h4", "a2a3"])
        self.assertEqual(len(line), 2)
        self.assertEqual(line[0]["score"], -11)
        self.assertEqual(line[1]["terminal"], "0-1")
        self.assertIsNone(line[1]["loss"])
        self.assertEqual(search.move_score(search.root, search.search(search.root), "d8h4"), "Black mates in 1")
        search.root = chess.Board("7k/8/5K2/8/6Q1/8/8/8 w - - 0 1")
        search.ply = 0
        draw_line = search.path(["g4g6"])
        self.assertEqual(draw_line[-1]["score"], 0)
        self.assertEqual(draw_line[-1]["terminal"], "1/2-1/2")
