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
    def test_manage_collections_and_move_from_games(self):
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        import_pgn(self.db, "1. d4 d5 *", False)
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        with patch.object(QInputDialog, "getText", return_value=("Tournament", True)):
            home.create_local.click()
        target = home.name
        self.assertIn("Tournament", home.player.currentText())
        home.player.setCurrentText(LOCAL_PGN)
        dialog = Games(home, self.db, home.name)
        self.addCleanup(dialog.close)
        dialog.table.selectRow(0)
        with patch.object(QInputDialog, "getItem", return_value=("Tournament", True)):
            dialog.move_games.click()
        self.assertEqual(dialog.model.rowCount(), 0)
        self.assertEqual(self.db.execute("SELECT player FROM games").fetchone()[0], target)
        with patch.object(QInputDialog, "getText", return_value=("Archive", True)):
            dialog.rename.click()
        self.assertIn("Archive", dialog.heading.text())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            dialog.remove.click()
        self.assertEqual(self.db.execute("SELECT name FROM local_collections").fetchall(), [("Tournament",)])

    def test_first_paste_creates_only_selected_collection_and_remembers_it(self):
        from ctt64.ui.pgn import PgnDialog
        from ctt64.analysis.screen import Screen
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        self.assertFalse(self.db.execute("SELECT * FROM local_collections").fetchall())
        def paste(dialog):
            self.assertEqual(dialog.collection.currentText(), "Local PGN")
            dialog.collection.setCurrentText("My events")
            dialog.text.setPlainText('[White "Alex"]\n\n1. e4 e5 *')
            return 1
        with patch.object(PgnDialog, "exec", paste):
            home.paste_pgn()
        self.assertEqual(self.db.execute("SELECT name FROM local_collections").fetchall(), [("My events",)])
        self.assertFalse(home.sync_button.isEnabled())
        self.assertFalse(Screen(home).auto_sync.isEnabled())
        self.assertIn("My events", home.player.currentText())
        home.player.setCurrentText("alice")
        self.assertEqual(PgnDialog(home).collection.currentText(), "My events")
        reopened = Home(self.db, ":memory:")
        self.addCleanup(reopened.close)
        self.assertIn("My events", reopened.player.currentText())
        self.assertEqual(reopened.game_count, 1)
        self.assertIsNone(reopened.worker)

    def test_rename_delete_and_duplicate_move_are_safe(self):
        from ctt64.library.collections import create_collection, rename_collection, delete_collection, move_games
        a = create_collection(self.db, "Archive")
        b = create_collection(self.db, "Club")
        self.assertTrue(import_pgn(self.db, "1. e4 e5 *", False, player=a))
        self.assertTrue(import_pgn(self.db, "1. d4 d5 *", False, player=a))
        self.assertTrue(import_pgn(self.db, "1. d4 d5 *", True, player=b))
        with self.assertRaisesRegex(ValueError, "already"):
            move_games(self.db, a, b, [1, 2])
        self.assertEqual(self.db.execute("SELECT id FROM games WHERE player=? ORDER BY id", (a,)).fetchall(),
                         [(1,), (2,)])
        with self.assertRaises(ValueError):
            delete_collection(self.db, a)
        c = create_collection(self.db, "Empty")
        rename_collection(self.db, c, "Tournaments")
        with self.assertRaises(ValueError):
            create_collection(self.db, " tournaments ")
        attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        save(self.db, attempt, [], 0, "skipped")
        move_games(self.db, a, c, [1, 2])
        with self.assertRaisesRegex(ValueError, "history"):
            delete_collection(self.db, a)
        empty = create_collection(self.db, "Unused")
        delete_collection(self.db, empty)
        self.assertIsNone(self.db.execute("SELECT 1 FROM local_collections WHERE player=?", (empty,)).fetchone())

    def test_move_preserves_session_and_blocks_active_games(self):
        from ctt64.library.collections import create_collection, move_games
        from ctt64.analysis.statistics import statistics_rows
        source = create_collection(self.db, "Tournament")
        target = create_collection(self.db, "Study")
        for text in ["1. e4 e5 *", "1. d4 d5 *"]:
            import_pgn(self.db, text, False, player=source)
        first = start_session(self.db, [(1, 0), (2, 0)], "Shared", 1800, 2)
        save(self.db, first, [dict(move="e4", final=True, reason="", lines=[])], 12, "submitted")
        with self.assertRaisesRegex(ValueError, "session"):
            move_games(self.db, source, target, [1])
        save(self.db, first+1, [], 22, "skipped")
        self.db.execute("INSERT INTO screened(profile,game_id,ply,score) VALUES ('demo',1,0,25)")
        self.db.execute("UPDATE games SET excluded=1 WHERE id=1")
        self.db.commit()
        move_games(self.db, source, target, [1])
        self.assertEqual(self.db.execute("SELECT player,excluded FROM games WHERE id=1").fetchone(), (target, 1))
        self.assertEqual(self.db.execute("SELECT score FROM screened WHERE game_id=1").fetchone(), (25,))
        self.assertEqual(len(statistics_rows(self.db, source)), 2)
        self.assertFalse(statistics_rows(self.db, target))
        self.assertEqual(load(self.db, first)[0][0]["move"], "e4")
        self.assertEqual(position(self.db, first).ply(), 0)
        from ctt64.analysis.review import history
        from PySide6.QtWidgets import QDialog
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        titles = []
        with patch.object(QDialog, "exec", lambda dialog: titles.append(dialog.windowTitle())):
            history(None, self.db, first)
        self.assertEqual(titles, ["Session 1 · Tournament"])

    def test_blank_pgn_edits_are_rejected_and_comments_survive(self):
        from ctt64.library.sync import export_pgn
        with self.assertRaises(ValueError):
            import_pgn(self.db, "", False, changes={"Event": "Open"})
        import_pgn(self.db, ";Round notes\n1. e4 {1-0} *", False, changes={"Result": "0-1"})
        self.assertIn(";Round notes", export_pgn(self.db, 1))
        self.assertIn("{1-0} 0-1", export_pgn(self.db, 1))

    def test_training_copies_corrected_metadata(self):
        from ctt64.training.window import Training
        from PySide6.QtWidgets import QPushButton
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        import_pgn(self.db, '1. e4 e5 *', False, changes={"White": "Alice"})
        attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        save(self.db, attempt, [], 0, "skipped")
        window = Training(self.db, attempt)
        self.addCleanup(window.close)
        next(b for b in window.findChildren(QPushButton) if b.text() == "Copy game PGN").click()
        self.assertIn('[White "Alice"]', app.clipboard().text())

    def test_file_import_uses_player_names_and_reports(self):
        from ctt64.ui.pgn import PgnDialog
        from PySide6.QtWidgets import QMessageBox
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        def choose(panel):
            panel.side.setCurrentText("Match player")
            panel.match.setCurrentText("Alice")
            return 1
        with patch.object(PgnDialog, "exec", choose), patch.object(QMessageBox, "exec") as summary:
            home.import_file('[Black "Alice"]\n\n1. d4 d5 *\n\n[White "Alice"]\n\n1. e4 *')
            summary.assert_called_once()
        self.assertEqual(self.db.execute("SELECT black FROM games ORDER BY id").fetchall(), [(1,), (0,)])
        self.assertEqual(home.name, LOCAL_PGN)

    def test_edit_and_find_players_and_event_in_games(self):
        from ctt64.ui.pgn import PgnDialog
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        import_pgn(self.db, '[White "Alice"]\n[Black "Bob"]\n\n1. e4 e5 *', False)
        dialog = Games(None, self.db, LOCAL_PGN)
        self.addCleanup(dialog.close)
        dialog.table.selectRow(0)
        def correct(panel):
            panel.fields["Event"].setText("Club finals")
            panel.fields["WhiteElo"].setText("1520")
            return 1
        with patch.object(PgnDialog, "exec", correct):
            dialog.edit.click()
        for text in ("Club finals", "alice", "bob", "1520"):
            dialog.search.setText(text)
            self.assertEqual(dialog.model.rowCount(), 1)

    def test_paste_prefills_fields_and_saves_corrections(self):
        from ctt64.ui.pgn import PgnDialog
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        def paste(dialog):
            dialog.text.setPlainText('[White "Alice"]\n[TimeControl "180"]\n\n1. e4 e5 *')
            self.assertEqual(dialog.fields["White"].text(), "Alice")
            self.assertEqual(dialog.speed.currentText(), "Blitz")
            dialog.fields["Black"].setText("Bob")
            dialog.fields["Date"].setText("2024-06-07")
            dialog.speed.setCurrentText("Rapid")
            return 1
        with patch.object(PgnDialog, "exec", paste):
            home.paste_pgn()
        self.assertEqual(self.db.execute("SELECT opponent, time_class, class_source FROM games").fetchone(),
                         ("Bob", "rapid", "manual"))

    def test_bulk_match_skips_invalid_missing_and_duplicate_games(self):
        from ctt64.library.sync import import_games
        text = '\n\n'.join(['[White "Alice"]\n[TimeControl "180"]\n\n1. d4 d5 *',
                            '[Black "ALICE"]\n\n1. e4 e5 *', '[White "Bob"]\n\n1. e4 *',
                            '[White "Alice"]\n\n1. e4 e5 2. Bh6 *',
                            '[White "Alice"]\n[Variant "Chess960"]\n\n1. d4 *',
                            '[White "Alice"]\n\n1. d4 d5 *'])
        summary, issues = import_games(self.db, text, LOCAL_PGN, "Match player", "Alice")
        self.assertEqual(summary, {"Imported": 2, "Unmatched": 1, "Invalid": 1, "Variant": 1, "Duplicate": 1})
        self.assertEqual(len(issues), 4)
        self.assertEqual(self.db.execute("SELECT black, time_class FROM games ORDER BY id").fetchall(),
                         [(0, "blitz"), (1, "classical")])

    def test_metadata_edits_keep_original_and_answer(self):
        from ctt64.library.sync import edit_game, export_pgn
        from ctt64.training.decision import game_heading
        text = '[White "A"]\n[Black "B"]\n\n1. e4 {plan} (1. d4 d5) e5 *'
        import_pgn(self.db, text, False, changes={"White": "Alice", "Date": "2021.01.01"})
        attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        answer = [dict(move="d4", final=True, reason="", lines=[])]
        save(self.db, attempt, answer, 5, "submitted")
        edit_game(self.db, 1, {"Black": "Bob", "Event": "Open", "Result": "1-0", "TimeClass": "blitz"})
        self.assertEqual(self.db.execute("SELECT pgn, opponent, time_class, class_source FROM games").fetchone(),
                         (text, "Bob", "blitz", "manual"))
        copied = export_pgn(self.db, 1)
        self.assertIn('[White "Alice"]', copied)
        self.assertIn('[Event "Open"]', copied)
        self.assertIn("1. e4 {plan} (1. d4 d5) e5 1-0", copied)
        self.assertIn("Alice", game_heading(self.db, attempt))
        self.assertIn("Bob", game_heading(self.db, attempt))
        self.assertEqual(load(self.db, attempt), (answer, 5, "submitted"))
        with self.assertRaises(ValueError):
            edit_game(self.db, 1, {"FEN": "invalid"})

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
