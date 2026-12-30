import sqlite3
import unittest
from unittest.mock import patch

from ctt64.library.sessions import LOCAL_PGN, start_session
from ctt64.library.sync import import_pgn, initialize, sync_games
from ctt64.training.decision import load, position, save
from unit_tests.test_sync import ALL, JAN, game


class LibraryTests(unittest.TestCase):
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
