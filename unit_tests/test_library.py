import sqlite3
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from ctt64.ui.home import Home
from ctt64.ui.games import Games

from ctt64.library.sessions import LOCAL_PGN, start_session
from ctt64.library.sync import import_pgn, initialize, sync_games
from ctt64.training.decision import load, position, save
from unit_tests.test_sync import ALL, JAN, game


class LibraryTests(unittest.TestCase):
    def test_statistics_filter_is_independent_for_mixed_sessions(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        import_pgn(self.db, '[TimeControl "180"]\n\n1. e4 e5 *', False)
        import_pgn(self.db, '1. d4 d5 *', False)
        attempt = start_session(self.db, [(1, 0), (2, 0)], "Untimed", 0, 0)
        save(self.db, attempt, [dict(move="e4", final=True, reason="", lines=[])], 10, "submitted")
        save(self.db, attempt + 1, [], 20, "skipped")
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.navigation.button(home.STATISTICS).click()
        stats = home.statistics
        stats.group.setCurrentText("Time control")
        self.assertEqual([label for label, rows in stats.groups], ["All", "Blitz", "Classical"])
        stats.speeds.boxes["blitz"].click()
        self.assertEqual([row["status"] for row in stats.rows], ["skipped"])
        self.assertEqual(home.speeds.selected, ("rapid", "classical"))
        stats.speeds.boxes["classical"].click()
        self.assertEqual(stats.trend.days, [])
        self.assertEqual(stats.table.rowCount(), 0)

    def test_games_browser_changes_the_same_selection(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        import_pgn(self.db, '[TimeControl "180"]\n\n1. e4 e5 *', False)
        import_pgn(self.db, '1. d4 d5 *', False)
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        def choose_all(dialog):
            self.assertEqual(dialog.model.rowCount(), 1)
            dialog.speeds.all_button.click()
            self.assertEqual(dialog.model.rowCount(), 2)
        with patch.object(Games, "exec", choose_all):
            home.browse_games()
        self.assertEqual(len(home.speeds.selected), 5)

    def test_background_queue_respects_speed_even_outside_date_range(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        import_pgn(self.db, '[TimeControl "180"]\n\n1. e4 e5 *', False)
        import_pgn(self.db, "1. d4 d5 *", False)
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.path = "synthetic.db"
        home.first.setText("2024-01-01")
        with patch("ctt64.ui.home.options", return_value={"path": "mock"}), \
             patch("ctt64.ui.home.screening", return_value={}), \
             patch("ctt64.ui.home.EngineTask.start"):
            home.prepare_positions()
            self.assertEqual(home.preparation.targets, [(2, 0)])

    def test_class_selection_changes_training_and_is_saved_per_player(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        import_pgn(self.db, '[TimeControl "180"]\n[Date "2024.01.01"]\n\n1. e4 e5 *', False)
        import_pgn(self.db, '1. d4 d5 *', False)
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.skip.setValue(0)
        self.assertEqual(list(home.pool), [2])
        self.assertIn("1 of 2 games", home.library.text())
        home.first.setText("2024-01-01")
        self.assertIn("(0)", home.speeds.boxes["classical"].text())
        home.first.clear()
        for speed in ("blitz", "rapid", "classical", "blitz"):
            home.speeds.boxes[speed].click()
        self.assertEqual(list(home.pool), [1])
        home.player.setCurrentText("bob")
        self.assertEqual(home.speeds.selected, ("rapid", "classical"))
        home.player.setCurrentText(LOCAL_PGN)
        self.assertEqual(home.speeds.selected, ("blitz",))
        home.choose_preset("Quick practice", start=True)
        self.addCleanup(home.training.close)
        self.assertEqual(home.training.target[0], 1)
        self.assertIn('"time_classes": ["blitz"]', self.db.execute("SELECT settings FROM sessions").fetchone()[0])

    def test_infer_clock_and_keep_source(self):
        for control, expected in [("60+1","bullet"), ("180+2","blitz"), ("600","rapid"),
                                  ("900+10","rapid"), ("3600","classical"), ("5400+30","classical"),
                                  ("1/86400","daily"), ("40/7200:3600","classical"), ("?","classical")]:
            text = f'[White "{control}"]\n[TimeControl "{control}"]\n\n1. e4 e5 *'
            import_pgn(self.db, text, False)
            row = self.db.execute("SELECT time_class,class_source FROM games WHERE time_control=?", (control,))
            self.assertEqual(row.fetchone(), (expected, "default" if control == "?" else "inferred"))
        import_pgn(self.db, '[TimeClass "Blitz"]\n[TimeControl "600"]\n\n1. d4 *', False)
        self.assertEqual(self.db.execute("SELECT time_class FROM games ORDER BY id DESC").fetchone(), ("blitz",))

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)

    def test_upgrade_preserves_answers_and_refreshes_completed_months_once(self):
        db = self.db
        with db:
            db.execute("INSERT INTO complete_months VALUES ('alice', '2024/01')")
            db.execute("""INSERT INTO games(player, game_key, end_time, time_control, opening, opponent,
                          black, plies, pgn) VALUES ('alice', 'a', 1, '600', '?', 'bob', 0, 5, ?)""",
                       (game("a")["pgn"],))
            db.execute("INSERT INTO sessions(count, mode, seconds, delayed) VALUES (1,'Untimed',0,0)")
            db.execute("INSERT INTO attempts(session_id,game_id,ply) VALUES (1,1,2)")
        answer = [dict(move="Nf3", final=True, reason="Attack", lines=[["Nc6 Bb5", ""]])]
        save(db, 1, answer, 17, "submitted")
        for table, field in [("games", "time_class"), ("games", "class_source"), ("sessions", "owner")]:
            if field in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(f"ALTER TABLE {table} DROP COLUMN {field}")
        initialize(db)
        self.assertEqual(db.execute("SELECT owner FROM sessions").fetchone(), ("alice",))
        self.assertEqual(db.execute("SELECT time_class FROM games").fetchone(), ("rapid",))
        self.assertFalse(db.execute("SELECT * FROM complete_months").fetchall())
        with patch("ctt64.library.sync.fetch", side_effect=[[JAN], [game("a", time_class="classical")]]):
            sync_games(db, "alice", *ALL, lambda text: None, lambda: False)
        initialize(db)
        self.assertEqual(db.execute("SELECT id, time_class, class_source FROM games").fetchall(),
                         [(1, "classical", "chess.com")])
        self.assertEqual(db.execute("SELECT month FROM complete_months").fetchall(), [("2024/01",)])
        self.assertEqual(load(db, 1), (answer, 17, "submitted"))
        self.assertEqual(position(db, 1).ply(), 2)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("DELETE FROM games WHERE id=1")
