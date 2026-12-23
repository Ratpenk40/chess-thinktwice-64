import json
import sqlite3
import unittest

from ctt64.analysis import statistics
from ctt64.analysis.metrics import summary
from ctt64.library.sessions import LOCAL_PGN, start_session
from ctt64.library.sync import import_pgn, initialize


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        import_pgn(self.db, '[ECO "C60"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bb5 *', False)
        import_pgn(self.db, "1. d4 d5 2. c4 *", False)

    def test_only_closed_sessions_for_this_player_including_partially_cancelled(self):
        start_session(self.db, [(1, 2), (2, 2)], "Untimed", 0, 1)
        start_session(self.db, [(1, 2), (2, 2)], "Untimed", 0, 0)
        import_pgn(self.db, "1. c4 e5 *", False)
        self.db.execute("UPDATE games SET player='bob' WHERE id=3")
        start_session(self.db, [(3, 0)], "Untimed", 0, 0)
        self.db.execute("UPDATE attempts SET status='submitted' WHERE id IN (1, 3, 5)")
        self.db.execute("UPDATE attempts SET status='cancelled' WHERE id=4")
        self.db.execute("UPDATE sessions SET started='2026-01-14 12:00:00' WHERE id=2")
        rows = statistics.statistics_rows(self.db, LOCAL_PGN)
        self.assertEqual([(r["session"], r["status"]) for r in rows], [(2, "submitted"), (2, "cancelled")])
        self.assertEqual((rows[0]["date"], rows[0]["opening"], rows[0]["phase"]),
                         ("2026-01-14", "C60", "Opening"))

    def test_pending_skips_and_unknown_paper_times_match_session_review(self):
        start_session(self.db, [(1, 2), (2, 2)], "Shared", 7200, 2)
        start_session(self.db, [(1, 0), (2, 2)], "Untimed", 0, 0)
        self.db.execute("UPDATE sessions SET paper=1, started=NULL WHERE id=1")
        self.db.execute("UPDATE attempts SET status='submitted', elapsed=42")
        self.db.execute("UPDATE attempts SET status='skipped' WHERE id=2")
        self.db.execute("UPDATE attempts SET status='cancelled' WHERE id=4")
        self.db.execute("INSERT INTO reports(attempt,data,complete) VALUES(1,'{}',0)")
        rows = statistics.statistics_rows(self.db, LOCAL_PGN)
        self.assertIsNone(rows[0]["date"])
        result = statistics.summarize(rows)
        self.assertEqual((result["sessions"], result["submitted"], result["skipped"], result["cancelled"]),
                         (2, 2, 1, 1))
        self.assertEqual((result["analysed"], result["pending"], result["unknown_time"]), (0, 2, 1))
        self.assertEqual(result["seconds"], (42, 1))
        self.assertEqual(result["loss"], (None, 0))
        self.assertEqual(result["anticipated"], (0, 0))

    def test_different_metrics_have_independent_samples(self):
        start_session(self.db, [(1, 0), (2, 2)], "Untimed", 0, 0)
        self.db.execute("UPDATE attempts SET status='submitted'")
        choices = [
            dict(final=False, move="d2d4", score=40, lines=[]),
            dict(final=True, move="e2e4", score=15, lines=["a", "b"]),
        ]
        prefix = [{}, dict(uci="e2e4"), dict(uci="e7e5", loss=10)]
        paths = dict(a=prefix + [dict(uci="g1f3", loss=40)], b=prefix + [dict(uci="f1c4", loss=0)])
        report = dict(best=40, ranking=["d2d4", "e2e4"], game_score=0, choices=choices, paths=paths, legal=20)
        self.db.execute("INSERT INTO reports(attempt,data) VALUES(1,?)", (json.dumps(report),))
        other = dict(best="White mates in 3", game_score=None, ranking=["c2c4", "e2e3"], legal=2,
                     choices=[dict(move="e2e3", score=3, final=True, lines=[])])
        self.db.execute("INSERT INTO reports(attempt,data) VALUES(2,?)", (json.dumps(other),))
        result = statistics.summarize(statistics.statistics_rows(self.db, LOCAL_PGN))
        self.assertEqual((result["analysed"], result["pending"]), (2, 0))
        self.assertEqual((result["loss"], result["change"]), ((25, 1), (15, 1)))
        self.assertEqual((result[1], result[3], result[5]), ((0, 2), (1, 1), (1, 1)))
        self.assertEqual((result["fewer_3"], result["fewer_5"]), (1, 1))
        self.assertEqual(result["generation_loss"], (0, 1))
        self.assertEqual(result["ranking_loss"], (12.5, 2))
        self.assertEqual((result["considered"], result["selected_best"]), ((1, 2), (1, 2)))
        self.assertEqual(result["multi_selected_best"], (0, 1))
        self.assertEqual(result["player"], (1, 2))
        self.assertEqual(result["opponent"], (1, 1))
        self.assertEqual(result["anticipated"], (1, 1))

        session = summary([report, other])
        self.assertIn("Mean decision loss   25.0 cp   (1 measured)", session)
        self.assertIn("Mean change from game   +15.0 cp   (1 measured)", session)
        self.assertIn("Top 1   0/2", session)
        self.assertIn("Top 3   1/1   ·   1 with fewer than 3 choices", session)
        self.assertIn("Top 5   1/1   ·   1 with fewer than 5 choices", session)
        self.assertIn("Subsequent player moves   1/2", session)
        self.assertIn("Opponent replies   1/1", session)
        self.assertIn("Anticipated a strong first reply   1/1", session)

    def test_prior_encounters_use_presentation_order_not_creation_or_completion_order(self):
        for _ in range(4):
            start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        start_session(self.db, [(2, 0)], "Untimed", 0, 0)
        self.db.execute("UPDATE attempts SET status='cancelled' WHERE id=2")
        self.db.execute("UPDATE attempts SET status='submitted' WHERE id IN (1,3,5)")
        self.db.execute("UPDATE attempts SET first_seen_utc='2026-02-03 09:00:00' WHERE id=1")
        self.db.execute("UPDATE attempts SET first_seen_utc='2026-02-01 09:00:00' WHERE id=3")
        self.db.execute("UPDATE attempts SET first_seen_utc='2026-02-02 09:00:00' WHERE id=4")
        self.db.execute("UPDATE attempts SET first_seen_utc='2026-02-04 09:00:00' WHERE id=5")
        prior = {r["session"]: r["prior"] for r in statistics.statistics_rows(self.db, LOCAL_PGN)}
        self.assertEqual((prior[3], prior[1], prior[5]), (0, 2, 3))
        self.assertNotIn(4, prior)

    def test_labels_distinguish_historical_sampling_and_actual_analysis_settings(self):
        settings = dict(strict=True, ranked=True, weights={"Blunder": 1}, bounds=[-300, 300],
                        skip=10, engine={"screen": 8}, review=True)
        start_session(self.db, [(1, 0)], "Untimed", 0, 0, settings)
        start_session(self.db, [(1, 0)], "Untimed", 0, 0, dict(strict=False, ranked=True, weights=None))
        start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        self.db.execute("UPDATE attempts SET status='submitted'")
        choice = dict(final=True, move="e2e4", score=15, lines=[])
        report = dict(best=15, game_score=15, ranking=["e2e4"], legal=20, choices=[choice])
        for attempt, depth in enumerate((11, 14), 1):
            profile = dict(version="Testfish", depth=16, continuation=depth, lines=5, threads=1, hash=128)
            self.db.execute("INSERT INTO reports(attempt,profile,data) VALUES(?,?,?)",
                            (attempt, json.dumps(profile), json.dumps(report)))
        a, b, legacy = statistics.statistics_rows(self.db, LOCAL_PGN)
        self.assertEqual([r["calculation"] for r in (a, b, legacy)], ["Strict", "Interactive", "Legacy"])
        self.assertEqual([r["ranked"] for r in (a, b, legacy)], [True, True, False])
        self.assertIn("Blunder", a["sampling"])
        self.assertIn("Review later", a["sampling"])
        self.assertIn("Random", b["sampling"])
        self.assertNotEqual(a["engine"], b["engine"])
        self.assertIn("Testfish", a["engine"])
        self.assertIsNone(legacy["metrics"])

    def test_progress_specialization_and_recovery_by_training_date(self):
        for player, opening, endgame in (
            ("steady", [75, 40, 25], [85, 60, 35]),
            ("specialist", [50, 50, 50], [90, 35, 10]),
            ("recovery", [25, 95, 30], [35, 85, 20]),
        ):
            for phase in ("Opening", "Endgame"):
                import_pgn(self.db, f'[White "{player}"]\n[Black "{phase}"]\n\n1. d4 d5 2. c4 *', False)
                game, = self.db.execute("SELECT max(id) FROM games").fetchone()
                self.db.execute("UPDATE games SET player=? WHERE id=?", (player, game))
                self.db.execute("UPDATE positions SET phase=? WHERE game_id=?", (phase, game))
            for day in (2, 1, 3):
                first = start_session(self.db, [(game - 1, 0), (game, 2)], "Untimed", 0, 0)
                self.db.execute("UPDATE sessions SET started=? WHERE id=(SELECT session_id FROM attempts WHERE id=?)",
                                (f"2026-01-0{day}", first))
                for attempt, cost in ((first, opening[day - 1]), (first + 1, endgame[day - 1])):
                    answer = dict(final=True, move="e2e4", score=-cost, lines=[])
                    report = dict(best=0, ranking=["g1f3"], game_score=0, choices=[answer], legal=20)
                    self.db.execute("UPDATE attempts SET status='submitted' WHERE id=?", (attempt,))
                    self.db.execute("INSERT INTO reports(attempt,data) VALUES(?,?)", (attempt, json.dumps(report)))
            rows = statistics.statistics_rows(self.db, player)
            for phase, expected in (("Opening", opening), ("Endgame", endgame)):
                self.assertEqual([r["metrics"]["loss"] for r in rows if r["phase"] == phase], expected)

    def test_unreadable_metadata_does_not_hide_valid_scores_or_count_unusable_reports(self):
        good = dict(best=40, game_score=0, ranking=["e2e4"], legal=20,
                    choices=[dict(move="d2d4", score=5, lines=[], final=True)])
        for data in (json.dumps(good), "broken", "null", "[]", '{"metrics":{"loss":0}}',
                     json.dumps(dict(good, choices=[]))):
            attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
            self.db.execute("INSERT INTO reports(attempt,profile,data) VALUES(?, 'old engine', ?)",
                            (attempt, data))
        self.db.execute("UPDATE attempts SET status='submitted'")
        self.db.execute("UPDATE sessions SET settings='old settings'")
        rows = statistics.statistics_rows(self.db, LOCAL_PGN)
        result = statistics.summarize(rows)
        self.assertEqual((result["pending"], result["analysed"]), (5, 1))
        self.assertEqual(result["loss"], (35, 1))
        self.assertEqual(rows[0]["calculation"], "Legacy")
        self.assertEqual(rows[0]["engine"], "Unavailable")
        self.assertIsNone(rows[-1]["metrics"])
