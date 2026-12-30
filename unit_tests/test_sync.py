import json
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

import chess
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLabel, QMessageBox, QPlainTextEdit

from ctt64.analysis.screen import Screen
from ctt64.ui.home import Home, date_range
from ctt64.training.decision import context, game_heading, load, position, save
from ctt64.library.sessions import LOCAL_PGN, draw, eligible, start_session
from ctt64.library.sync import import_pgn, initialize, save_preferences, sync, sync_games, sync_preferences


JAN = "https://api.chess.com/pub/player/alice/games/2024/01"
FEB = JAN[:-2] + "02"
ALL = date_range("", "")
DAY = int(datetime(2024, 1, 15, 12, tzinfo=timezone.utc).timestamp())


def game(key, **changes):
    record = dict(uuid=key, rules="chess", time_class="rapid", time_control="5400+30",
                  white={"username": "ALIce"}, black={"username": "Bob"},
                  end_time=DAY, pgn='[ECO "C60"]\n[Opening "Ruy Lopez"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bb5 1-0')
    return {**record, **changes}


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        mock = patch("ctt64.library.sync.fetch")
        self.addCleanup(mock.stop)
        self.fetch = mock.start()

    def run_sync(self, *responses, dates=ALL, player=" Alice ", cancel=lambda: False):
        self.fetch.side_effect = responses
        return sync(self.db, player, *dates, Mock(), cancel)

    def test_auto_sync_is_opt_in_per_player_and_cancel_discards_changes(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.player.setCurrentText("Alice")
        settings = Screen(home)
        self.assertFalse(settings.auto_sync.isChecked())
        settings.auto_sync.setChecked(True)
        settings.accept()
        home.dark_mode.toggle()
        settings = Screen(home)
        self.assertTrue(settings.auto_sync.isChecked())
        settings.auto_sync.setChecked(False)
        settings.reject()
        self.assertTrue(Screen(home).auto_sync.isChecked())
        home.player.setCurrentText("bob")
        self.assertFalse(Screen(home).auto_sync.isChecked())
        home.player.setCurrentText(LOCAL_PGN)
        self.assertFalse(Screen(home).auto_sync.isEnabled())
        self.fetch.assert_not_called()

    def test_only_successful_sync_through_today_advances_the_saved_time(self):
        with patch("ctt64.library.sync.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromtimestamp(DAY, timezone.utc)
            self.run_sync([JAN], [game("a")])
        self.assertEqual(sync_preferences(self.db, "alice"), (False, DAY))
        self.assertEqual(sync_preferences(self.db, "bob"), (False, None))
        self.run_sync([JAN], [game("a")], dates=date_range("", "2024-01-20"))
        self.run_sync([JAN], URLError("offline"))
        self.run_sync([JAN], cancel=lambda: True)
        self.run_sync([JAN], [game("bad", pgn="not a game")])
        self.assertEqual(sync_preferences(self.db, "alice"), (False, DAY))

    def open_saved_home(self):
        self.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "ctt64.db"
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        self.db.backup(db)
        home = Home(db, path)
        self.addCleanup(home.close)
        home.show()
        return home

    def test_startup_rechecks_last_sync_day_and_imports_new_games_once(self):
        save_preferences(self.db, "alice", auto_sync=True)
        with patch("ctt64.library.sync.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromtimestamp(DAY, timezone.utc)
            self.run_sync([JAN], [game("original")])
        self.fetch.side_effect = [
            [JAN.replace("2024/01", "2023/12"), JAN, FEB],
            [game("older", end_time=DAY - 2 * 86400), game("original"),
             game("late", end_time=DAY - 60), game("evening", end_time=DAY + 60)],
            [game("next", end_time=DAY + 31 * 86400)],
        ]
        home = self.open_saved_home()
        self.assertIsNotNone(home.worker)
        self.assertTrue(home.worker.wait(5000))
        self.app.processEvents()
        self.assertIsNone(home.worker)
        self.assertEqual([row[0] for row in home.db.execute("SELECT game_key FROM games ORDER BY id")],
                         ["original", "late", "evening", "next"])
        self.assertIn("3 new, 1 existing", home.message.text())
        self.assertGreater(sync_preferences(home.db, "alice")[1], DAY)
        home.hide()
        home.show()
        self.app.processEvents()
        self.fetch.side_effect = [[]]
        home.player.activated.emit(home.player.currentIndex())
        if home.worker:
            self.assertTrue(home.worker.wait(5000))
            self.app.processEvents()
        self.assertEqual(self.fetch.call_count, 5)

    def test_switch_syncs_from_latest_local_game_without_using_training_dates(self):
        day = date.fromtimestamp(DAY).isoformat()
        self.run_sync([JAN], [game("first")], dates=date_range(day, day))
        save_preferences(self.db, "alice", auto_sync=True)
        save_preferences(self.db, "bob")
        with self.db:
            self.db.execute("INSERT INTO selection(id, player) VALUES (1, 'bob')")
        home = self.open_saved_home()
        home.last.setText("2023-12-01")
        home.player.lineEdit().setText("alice")
        self.assertIsNone(home.worker)
        self.fetch.side_effect = [[JAN], [game("old", end_time=DAY - 3 * 86400), game("new", end_time=DAY + 60)]]
        index = home.player.findText("alice")
        home.player.setCurrentIndex(index)
        home.player.activated.emit(index)
        self.assertIsNotNone(home.worker)
        self.assertTrue(home.worker.wait(5000))
        self.app.processEvents()
        self.assertIsNone(home.worker)
        self.assertEqual(home.last.text(), "2023-12-01")
        self.assertEqual(home.db.execute("SELECT game_key FROM games ORDER BY id").fetchall(), [("first",), ("new",)])
        index = home.player.findText("bob")
        home.player.setCurrentIndex(index)
        home.player.activated.emit(index)
        self.assertIsNone(home.worker)

    def test_sync_now_imports_through_today_without_enabling_auto_sync(self):
        save_preferences(self.db, "alice")
        home = self.open_saved_home()
        home.last.setText("2023-12-01")
        self.fetch.side_effect = [[JAN], [game("first")]]

        def sync_now(dialog):
            dialog.sync_now.click()
            return dialog.result()

        with patch.object(Screen, "exec", sync_now):
            home.configure()
        self.assertTrue(home.worker.wait(5000))
        self.app.processEvents()
        self.assertIn("1 new", home.message.text())
        enabled, last = sync_preferences(home.db, "alice")
        self.assertFalse(enabled)
        self.assertIsNotNone(last)
        self.assertEqual(home.last.text(), "2023-12-01")

    def test_player_switch_can_be_cancelled_from_history_during_last_request(self):
        save_preferences(self.db, "alice")
        save_preferences(self.db, "bob", auto_sync=True)
        home = self.open_saved_home()
        home.navigation.button(home.HISTORY).click()
        started, release = Event(), Event()

        def fetch(url, key):
            if key == "archives":
                return [JAN]
            started.set()
            release.wait(5)
            return [game("a")]

        self.fetch.side_effect = fetch
        index = home.player.findText("bob")
        home.player.setCurrentIndex(index)
        home.player.activated.emit(index)
        try:
            self.assertTrue(started.wait(5))
            self.assertTrue(home.cancel_sync.isVisible())
            home.cancel_sync.click()
        finally:
            release.set()
            self.assertTrue(home.worker.wait(5000))
            self.app.processEvents()
        self.assertIn("Cancelled", home.message.text())
        self.assertFalse(home.cancel_sync.isVisible())
        self.assertEqual(sync_preferences(home.db, "bob"), (True, None))

    def test_excluding_a_game_survives_sync_and_keeps_other_games_and_answers(self):
        from ctt64.library.sessions import set_games_excluded
        records = [game("a"), game("b")]
        day = date.fromtimestamp(DAY).isoformat()
        self.run_sync([JAN], records, dates=date_range(day, day))
        self.run_sync([JAN], records, player="bob")
        before = eligible(self.db, "alice", *ALL, "", 0)
        attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0)
        answer = [dict(move="e4", final=True, reason="centre", lines=[])]
        save(self.db, attempt, answer, 12, "submitted")
        set_games_excluded(self.db, "alice", [1, 3], True)
        self.run_sync([JAN], records)
        initialize(self.db)
        self.assertEqual(eligible(self.db, "alice", *ALL, "", 0), {2: before[2]})
        self.assertEqual(len(eligible(self.db, "bob", *ALL, "", 0)), 2)
        self.assertEqual(load(self.db, attempt), (answer, 12, "submitted"))
        set_games_excluded(self.db, "alice", [1], False)
        self.assertEqual(eligible(self.db, "alice", *ALL, "", 0), before)

    def test_partial_then_complete_and_cached(self):
        first = game("a")
        day = date.fromtimestamp(DAY).isoformat()
        dates = date_range(day, day)
        later = game("b", end_time=DAY + 86400, time_class="classical",
                     pgn="1. d4 d5 1/2-1/2", eco="https://www.chess.com/openings/Queens-Pawn")
        message = self.run_sync([JAN, FEB], [first, later], dates=dates)
        self.assertIn("1 new", message)
        self.assertEqual(self.fetch.call_count, 2)
        games = eligible(self.db, "alice", *dates, "lopez", 2)
        attempt = start_session(self.db, draw(games, 1), "Untimed", 0, False)
        board = position(self.db, attempt)
        self.assertTrue(board.turn)
        self.assertEqual(context(board, 2), "1. e4 e5 2. Nf3 Nc6")
        self.assertNotIn("Bb5", context(board, 3))
        answer = [dict(move="Bb5", final=True, reason="pin", lines=[])]
        save(self.db, attempt, answer, 5, "submitted")
        message = self.run_sync([JAN], [first, later])
        self.assertIn("1 new, 1 existing", message)
        self.assertEqual(load(self.db, attempt), (answer, 5, "submitted"))
        self.assertEqual(len(eligible(self.db, "alice", *ALL, "", 0)), 2)
        self.assertEqual(len(eligible(self.db, "alice", *ALL, "Queens Pawn", 0)), 1)
        self.assertEqual(len(eligible(self.db, "alice", *dates, "c60", 0)), 1)
        self.assertFalse(eligible(self.db, "alice", *dates, "", 3))
        self.assertFalse(eligible(self.db, "bob", *ALL, "", 0))
        self.assertEqual(self.db.execute("SELECT time_control FROM games WHERE game_key='a'").fetchone(),
                         ("5400+30",))
        self.run_sync([JAN])  # No monthly request after full import.
        self.run_sync([JAN], [first], player="BOB")
        self.assertEqual(len(eligible(self.db, "bob", *ALL, "", 0)), 1)

    def test_exclusions_unreadable_and_retry(self):
        records = [game(kind, time_class=kind) for kind in ("blitz", "bullet")]
        records.append(game(None, time_class="daily", url="https://www.chess.com/game/daily/42"))
        records += [game("other", white={"username": "Eve"}), game("variant", rules="chess960"),
                    game("unfinished", pgn="1. e4 *"), game("bad", pgn="not a game"),
                    game(None, url="https://www.chess.com/game/live/123?ref=x", pgn="1. e4 1-0")]
        result = self.run_sync([JAN], records)
        self.assertIn("4 new, 0 existing, 3 skipped, 1 unreadable", result)
        self.assertCountEqual([row[0] for row in self.db.execute("SELECT time_class FROM games")],
                              ["blitz", "bullet", "daily", "rapid"])
        self.assertEqual(len(eligible(self.db, "alice", *ALL, "Unknown", 0)), 1)
        self.assertIn("1 existing", self.run_sync([JAN], [records[-1]]))

    def test_ratings_are_specific_to_each_game(self):
        self.run_sync([JAN], [
            game("a", pgn='[WhiteElo "1212"]\n[BlackElo "1357"]\n\n1. e4 e5 1-0'),
            game("b", pgn='[WhiteElo "1221"]\n[BlackElo "?"]\n\n1. d4 d5 1-0'),
            game("c", pgn="1. c4 c5 1-0"),
        ])
        first = start_session(self.db, [(1, 0), (2, 0), (3, 0)], "Untimed", 0, 2)
        self.assertIn("alice (1212) vs Bob (1357)", game_heading(self.db, first))
        self.assertIn("alice (1221) vs Bob (—)", game_heading(self.db, first + 1))
        self.assertIn("alice (—) vs Bob (—)", game_heading(self.db, first + 2))

    def test_local_pgn_validation_and_undated_games(self):
        for text in ("", "nonsense", "1. e4 *", "1. e4 -- *", "1. e4 e5 *\n\n1. d4 d5 *"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                import_pgn(self.db, text, black=True)
        self.assertFalse(self.db.execute("SELECT 1 FROM games").fetchone())
        self.assertTrue(import_pgn(self.db, "1. d4 d5 *", black=False))
        self.assertFalse(import_pgn(self.db, "1. d4 {note} d5 *", black=True))
        games = eligible(self.db, LOCAL_PGN, *date_range("", "", True), "", 0)
        self.assertEqual(draw(games, 1), [(1, 0)])
        self.assertFalse(eligible(self.db, LOCAL_PGN, *date_range("", "2026-01-01", True), "", 0))
        self.assertFalse(eligible(self.db, "alice", *ALL, "", 0))
        self.assertIn("Date unknown", game_heading(self.db, start_session(self.db, [(1, 0)], "Untimed", 0, 2)))

    def test_paste_black_game_and_save_screened_exam(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        pgn = ('[White "Alice"]\n[Black "Bob"]\n[Date "1959.09.12"]\n'
               '[WhiteElo "1530"]\n[BlackElo "1500"]\n[ECO "C20"]\n\n1. e4 e5 1-0')

        def paste(dialog):
            dialog.findChild(QPlainTextEdit).setPlainText(pgn)
            dialog.findChild(QComboBox).setCurrentText("Black")
            return QDialog.Accepted

        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.player.setCurrentText("bob")
        with patch.object(QDialog, "exec", paste):
            home.paste_pgn()
        self.assertEqual(home.name, LOCAL_PGN)
        self.assertFalse(home.sync_button.isEnabled())
        self.assertEqual(self.db.execute("SELECT pgn FROM games").fetchone(), (pgn,))
        home.skip.setValue(0)
        home.first.setText("1959-09-12")
        home.last.setText("1959-09-12")
        self.assertEqual(draw(home.pool, 1), [(1, 1)])
        with patch("ctt64.ui.home.screening", return_value={(1, 1): (-40, "Blunder")}):
            home.refresh()
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                home.train.click()
        self.assertIn("1959-09-12   ·   Bob (1500) vs Alice (1530)", game_heading(self.db, 1))
        settings, count = self.db.execute("SELECT settings, count FROM sessions").fetchone()
        snapshot = json.loads(settings)
        self.assertEqual((snapshot["requested_count"], count), (6, 1))
        self.assertEqual(snapshot["bounds"], [-300, 300])
        self.assertEqual(snapshot["screening"], [dict(game_id=1, ply=1, score=-40, category="Blunder")])
        self.assertFalse(any("Blunder" in label.text() for label in home.training.findChildren(QLabel)))
        self.assertIsNone(self.db.execute("SELECT finished_utc FROM attempts").fetchone()[0])
        home.training.cards[0].move.setText("c5")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            home.training.finish_exam()
        self.assertTrue(any("Screening: Blunder" in label.text() for label in home.training.findChildren(QLabel)))
        self.assertIsNotNone(self.db.execute("SELECT finished_utc FROM attempts").fetchone()[0])
        home.training.close()
        home.player.setCurrentText("bob")
        self.assertFalse(home.latest.isEnabled())
        self.fetch.assert_not_called()

    def test_cancel_between_months_reports_status_and_resumes_at_next_month(self):
        self.fetch.side_effect = [[JAN, FEB], [game("a")]]
        result = sync_games(self.db, "alice", *ALL, Mock(), Mock(side_effect=[False, True]))
        self.assertEqual(result.status, "cancelled")
        self.assertIn("1 new", result.message)
        self.assertEqual(self.db.execute("SELECT month FROM complete_months").fetchall(), [("2024/01",)])

        self.fetch.side_effect = [[JAN, FEB], [game("b", end_time=DAY + 31 * 86400)]]
        result = sync_games(self.db, "alice", *ALL, Mock(), lambda: False)
        self.assertEqual(result.status, "complete")
        self.assertEqual(self.fetch.call_args.args[0], FEB)
        self.assertEqual(self.db.execute("SELECT count(*) FROM games").fetchone()[0], 2)

    def test_network_failure_cancel_and_retry(self):
        result = self.run_sync([JAN, FEB], [game("a")], URLError("offline"))
        self.assertIn("1 failed", result)
        self.assertTrue(eligible(self.db, "alice", *ALL, "", 0))
        self.assertIn("Cancelled", self.run_sync([FEB], cancel=lambda: True))
        result = self.run_sync([JAN, FEB], [game("b", end_time=DAY + 31 * 86400)])
        self.assertIn("1 new", result)
        self.assertEqual(self.fetch.call_args.args[0], FEB)
        error = HTTPError(JAN, 429, "", {"Retry-After": "30"}, None)
        self.assertIn("30 seconds", self.run_sync(error))
        missing = HTTPError(JAN + "/archives", 404, "", {}, None)
        self.assertIn("not found", self.run_sync(missing))
        self.run_sync([], player=" A/B?# ")
        self.assertIn("/a%2Fb%3F%23/", self.fetch.call_args.args[0])

    def test_rollover_and_empty_range(self):
        with patch("ctt64.library.sync.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2024, 1, 25, tzinfo=timezone.utc)
            self.run_sync([JAN], [game("a")])
            self.assertIn("1 existing", self.run_sync([JAN], [game("a")]))
        self.assertIn("1 existing", self.run_sync([JAN], [game("a")]))
        self.run_sync([JAN])
        self.run_sync([FEB], dates=date_range("2024-03-10", "2024-03-11"))
        self.assertFalse(eligible(self.db, "alice", *date_range("2024-03-10", ""), "", 0))

    def test_close_during_sync(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        started, release = Event(), Event()

        def archive_list(url, key):
            started.set()
            release.wait(5)
            return [JAN]

        self.fetch.side_effect = archive_list
        home = Home(self.db, ":memory:")
        home.show()
        home.player.setCurrentText("Alice")
        home.sync_button.click()
        self.assertTrue(started.wait(5))
        home.close()
        release.set()
        self.assertTrue(home.worker.wait(5000))
        app.processEvents()
        self.assertFalse(home.isVisible())
        self.assertIsNone(home.worker)
        self.fetch.assert_called_once()

    def test_black_training_from_worker_and_local_reopen(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "ctt64.db"
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        initialize(db)
        home = Home(db, path)
        home.feedback.setCurrentIndex(0)
        home.show()
        self.addCleanup(home.close)
        home.player.setCurrentText(" BoB ")
        home.skip.setValue(1)
        home.size_input.setValue(1)
        rated = game("a")
        rated["pgn"] = '[WhiteElo "1260"]\n[BlackElo "1183"]\n' + rated["pgn"]
        self.fetch.side_effect = [[JAN], [rated]]
        home.sync_button.click()
        self.assertTrue(home.worker.wait(5000))
        app.processEvents()
        self.assertFalse(home.quick.isEnabled())
        home.navigation.button(home.NEW_SESSION).click()
        home.unrestricted()
        self.assertTrue(home.train.isEnabled())
        home.train.click()
        window = home.training
        self.assertEqual(position(db, window.attempt).turn, chess.BLACK)
        labels = " ".join(label.text() for label in window.findChildren(QLabel))
        self.assertIn(f"{date.fromtimestamp(DAY)}   ·   bob (1183) vs ALIce (1260)", labels)
        self.assertIn("Black to move", labels)
        history = window.findChild(QComboBox)
        self.assertIn("Nf3", history.currentText())
        for index in range(history.count()):
            self.assertNotIn("Nc6", history.itemText(index))
        window.cards[0].move.setText("Nc6")
        window.close()
        home.close()
        reopened = Home(db, path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.name, "bob")
        reopened.train.click()
        self.assertEqual(reopened.training.cards[0].move.text(), "Nc6")
        self.assertTrue(reopened.training.persist("submitted"))
        reopened.training.close()
        reopened.player.setCurrentText("alice")
        self.assertFalse(reopened.latest.isEnabled())
        self.assertFalse(reopened.train.isEnabled())
        reopened.player.setCurrentText("BOB")
        reopened.latest.click()
        self.assertTrue(reopened.training.cards[0].move.isReadOnly())
        self.assertIn("bob (1183) vs ALIce (1260)", " ".join(
            label.text() for label in reopened.training.findChildren(QLabel)))
        reopened.training.close()
        self.assertEqual(self.fetch.call_count, 2)
