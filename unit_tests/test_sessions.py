import io
import sqlite3
import unittest
from unittest.mock import patch

import chess.pgn
import chess.svg
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QPdfWriter
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPrintSupport import QPrintPreviewDialog
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QLabel, QMessageBox, QPushButton, QTableWidget,
)

from ctt64.analysis.engine import EngineTask
from ctt64.analysis.review import history
from ctt64.ui.home import Home
from ctt64.training.decision import load, position
from ctt64.library.sessions import draw, eligible, index_game, phase, position_key, start_session
from ctt64.library.sync import initialize
from ctt64.training.window import Training
from ctt64.training.worksheet import draw_exam


class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        for move in ("a3", "b3", "c3", "d3", "e3", "f3", "g3", "h3"):
            self.add_game("alice", f"1. {move} e5 2. d4 1-0")
        self.home = Home(self.db, ":memory:")
        self.addCleanup(self.home.close)
        # Exercise unrestricted practice without a screening cache.
        self.home.weights = self.home.bounds = None
        self.home.skip.setValue(1)
        self.home.show()

    def add_game(self, player, pgn):
        game = chess.pgn.read_game(io.StringIO(pgn))
        self.assertFalse(game.errors)
        with self.db:
            game_id = self.db.execute("""
                INSERT INTO games(player,game_key,end_time,time_control,opening,opponent,black,plies,pgn)
                VALUES (?,?,100000,'600','A00','Bob',0,?,?)
            """, (player, pgn, game.end().ply(), pgn)).lastrowid
            index_game(self.db, game_id, game, False)
        return game_id

    @patch("ctt64.training.window.time.monotonic")
    def test_live_exam_shows_total_and_position_time_across_revisits(self, now):
        now.return_value = 0
        self.home.train.click()
        now.return_value = 10
        self.home.training.go_to(1)
        now.return_value = 30
        self.home.training.go_to(0)
        window = self.home.training
        self.addCleanup(window.close)
        now.return_value = 35
        window.timer.timeout.emit()
        self.assertIn("89:25", window.clock.text())
        text = " ".join(label.text() for label in window.findChildren(QLabel) if label.isVisible())
        self.assertIn("Total spent  00:35", text)
        self.assertIn("This position  00:15", text)

    @patch("ctt64.training.window.time.monotonic")
    def test_exam_navigator_shows_spent_time_even_for_blank_positions(self, now):
        now.return_value = 0
        self.home.train.click()
        now.return_value = 42
        self.home.training.go_to(1)
        window = self.home.training
        self.addCleanup(window.close)
        now.return_value = 108
        window.timer.timeout.emit()
        self.assertIn("00:42", window.positions[0].text())
        self.assertIn("01:06", window.positions[1].text())
        self.assertIn("—", window.positions[2].text())
        window.cards[0].move.setText("e4")
        self.assertIn("01:06", window.positions[1].text())

    def test_paper_exam_updates_long_navigator_without_counting_live_time(self):
        self.home.size_input.setValue(7)
        self.home.train.click()
        self.home.training.timing.activated.emit(1)
        window = self.home.training
        self.addCleanup(window.close)
        self.assertTrue(window.picker.isVisible())
        self.assertIn("—", window.picker.itemText(0))
        window.minutes.setValue(3)
        window.paper_seconds.setValue(4)
        self.assertIn("03:04", window.picker.currentText())
        self.assertIn("Total entered  03:04", window.exam_times.text())
        self.assertIn("101:56", window.clock.text())
        window.go_to(1)
        second = self.home.training
        self.addCleanup(second.close)
        self.assertIn("03:04", second.picker.itemText(0))
        self.assertIn("—", second.picker.currentText())
        self.assertIn("Paper time   —", second.clock.text())

    def test_exam_times_leave_room_for_navigation_on_a_short_screen(self):
        self.home.train.click()
        window = self.home.training
        self.addCleanup(window.close)
        window.stop_recording()
        window.resize(800, 550)
        self.app.processEvents()
        next_button = next(b for b in window.findChildren(QPushButton) if b.text() == "Next")
        self.assertTrue(window.rect().contains(next_button.mapTo(window, next_button.rect().bottomRight())))

    def test_history_confirms_before_deleting_only_the_selected_session(self):
        self.db.execute("PRAGMA foreign_keys=ON")
        draft = start_session(self.db, [(1, 2), (2, 2)], "Shared", 600, 1)
        selected = start_session(self.db, [(3, 2), (4, 2)], "Shared", 600, 1)
        other = start_session(self.db, [(5, 2)], "Untimed", 0, 0)
        with self.db:
            self.db.execute("UPDATE attempts SET status='submitted' WHERE id>=?", (selected,))
            self.db.execute("INSERT INTO reports(attempt,profile,data) SELECT id,'{}','{}' FROM attempts "
                            "WHERE status='submitted'")
            self.db.execute("INSERT INTO screened(profile,game_id,ply,score,category) VALUES ('test',3,2,10,'Other')")
            self.db.execute("INSERT INTO flags VALUES ('alice','key','Favourite')")
        home = self.home
        home.update_attempt()
        home.search_history()
        home.find_session.setText("Session 2")
        self.assertEqual(home.history.currentData(), selected)
        self.assertIn("Delete session", [b.text() for b in home.findChildren(QPushButton) if b.isVisible()])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as prompt:
            home.delete_session.click()
        _, _, text, buttons, default = prompt.call_args.args
        self.assertIn("Session 2", text)
        self.assertIn("alice", text)
        self.assertEqual((buttons, default), (QMessageBox.Yes | QMessageBox.No, QMessageBox.No))
        self.assertEqual(self.db.execute("SELECT count(*) FROM attempts").fetchone()[0], 5)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            home.delete_session.click()
        self.assertEqual(self.db.execute("SELECT id FROM sessions ORDER BY id").fetchall(), [(1,), (3,)])
        self.assertEqual(self.db.execute("SELECT id FROM attempts ORDER BY id").fetchall(),
                         [(draft,), (draft + 1,), (other,)])
        self.assertEqual(self.db.execute("SELECT attempt FROM reports").fetchall(), [(other,)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM games").fetchone()[0], 8)
        self.assertEqual(self.db.execute("SELECT game_id FROM screened").fetchall(), [(3,)])
        self.assertEqual(self.db.execute("SELECT flag FROM flags").fetchall(), [("Favourite",)])
        self.assertEqual(home.history.count(), 1)
        self.assertEqual(home.history.currentData(), other)
        self.assertEqual(home.draft, draft)
        self.assertIn("1 pending", home.progress.text())

    def test_history_waits_for_a_running_review_of_any_position_in_the_selected_session(self):
        first = start_session(self.db, [(1, 2), (2, 2)], "Shared", 600, 0)
        other = start_session(self.db, [(3, 2)], "Untimed", 0, 0)
        with self.db:
            self.db.execute("UPDATE attempts SET status='skipped'")
        home = self.home
        home.update_attempt()
        home.search_history()
        home.history.setCurrentIndex(home.history.findData(first))
        task = EngineTask(":memory:", {}, [(2, 2)], first + 1)
        task.setParent(self.app)
        self.addCleanup(task.setParent, None)
        with patch.object(task, "isRunning", return_value=True), \
             patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            home.delete_session.click()
            self.assertEqual(home.history.count(), 2)
            self.assertIn("Stockfish", home.message.text())
            home.history.setCurrentIndex(home.history.findData(other))
            home.delete_session.click()
        self.assertEqual(home.history.count(), 1)
        self.assertEqual(home.history.currentData(), first)

    def test_failed_delete_rolls_back_and_last_cancelled_session_can_be_removed(self):
        first = start_session(self.db, [(1, 2), (2, 2)], "Shared", 600, 0)
        with self.db:
            self.db.execute("UPDATE attempts SET status='cancelled'")
            self.db.execute("UPDATE attempts SET status='submitted' WHERE id=?", (first,))
            self.db.execute("INSERT INTO reports(attempt,profile,data,complete) VALUES (?,'{}','{}',0)", (first,))
            self.db.execute("CREATE TRIGGER block_delete BEFORE DELETE ON sessions "
                            "BEGIN SELECT RAISE(ABORT, 'read only'); END")
        home = self.home
        home.update_attempt()
        home.search_history()
        home.find_session.setText("no match")
        self.assertFalse(home.delete_session.isEnabled())
        home.find_session.clear()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            home.delete_session.click()
            self.assertIn("read only", home.message.text())
            self.assertEqual(self.db.execute("SELECT count(*) FROM attempts").fetchone()[0], 2)
            self.assertEqual(self.db.execute("SELECT attempt FROM reports").fetchone(), (first,))
            self.db.execute("DROP TRIGGER block_delete")
            home.delete_session.click()
        self.assertEqual(home.history.count(), 0)
        self.assertTrue(home.empty_history.isVisible())
        self.assertFalse(home.delete_session.isEnabled())
        self.assertTrue(home.recent.isHidden())
        home.navigation.button(home.STATISTICS).click()
        self.assertTrue(home.empty_stats.isVisible())

    def test_cancel_preserves_answers_drafts_and_screening(self):
        home = self.home
        home.size_input.setValue(3)
        home.feedback.setCurrentIndex(1)
        home.train.click()
        first, second, third = home.training.attempts
        home.training.cards[0].move.setText("e4")
        home.training.persist("submitted")
        home.training.cards[0].reason.setText("unfinished idea")
        home.training.close()
        self.db.execute("INSERT INTO screened(profile,game_id,ply,score,category) VALUES ('test',1,2,10,'Other')")
        self.assertTrue(home.cancel.isVisible())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            home.cancel.click()
        self.assertEqual(home.draft, second)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            home.cancel.click()
        self.assertEqual(load(self.db, first)[2], "submitted")
        self.assertEqual(load(self.db, second)[0][0]["reason"], "unfinished idea")
        self.assertEqual(load(self.db, third)[2], "cancelled")
        self.assertEqual(self.db.execute("SELECT count(*) FROM screened").fetchone()[0], 1)
        self.assertIn("Cancelled", home.history.currentText())
        home.latest.click()
        home.training.go_to(1)
        self.assertTrue(home.training.cards[0].reason.isReadOnly())
        home.training.close()
        self.assertEqual(home.train.text(), "Train")
        home.train.click()
        self.assertGreater(home.training.attempt, third)
        home.training.close()

    def test_shared_clock_tracks_the_position_count(self):
        home = self.home
        home.size_input.setValue(4)
        self.assertEqual([field.value() for field in home.duration], [1, 0, 0])
        home.size_input.stepDown()
        self.assertEqual(home.seconds, 2700)
        home.size_input.stepUp()
        self.assertEqual(home.seconds, 3600)

    def test_setup_counts_and_durations(self):
        home = self.home
        self.assertEqual((home.size_input.value(), home.mode.currentText(), home.seconds), (6, "Shared", 5400))
        home.size_input.setValue(0)
        self.assertFalse(home.train.isEnabled())
        home.size_input.setValue(4)
        home.duration[0].setValue(0)
        self.assertFalse(home.train.isEnabled())
        home.duration[1].setValue(30)
        self.assertEqual(home.size_input.value(), 4)
        home.train.click()
        self.assertEqual(len(home.training.attempts), 4)
        self.assertIn("Shared 30:00", home.training.clock.text())
        home.training.close()
        with self.assertRaises(ValueError):
            draw(home.games, -1)
        with self.assertRaises(ValueError):
            start_session(self.db, [(1, 2)], "Shared", -1, False)

    def test_single_untimed_and_reproducible_draw(self):
        home = self.home
        home.skip.setValue(0)
        selected = draw(home.games, 6, seed=12)
        self.assertEqual(selected, draw(home.games, 6, seed=12))
        self.assertEqual(len({game for game, ply in selected}), 6)
        self.assertLessEqual(sum(ply == 0 for game, ply in selected), 1)
        home.size_input.setValue(1)
        home.mode.setCurrentText("Untimed")
        home.train.click()
        self.assertIn("Untimed", home.training.clock.text())
        self.assertEqual(len(home.training.attempts), 1)
        self.assertEqual(self.db.execute("SELECT seconds FROM sessions").fetchone(), (0,))
        home.training.close()

    @patch("ctt64.training.window.time.monotonic")
    def test_per_position_overtime_review_and_resume(self, now):
        home = self.home
        home.feedback.setCurrentIndex(0)
        home.mode.setCurrentText("Per position")
        self.assertEqual(home.seconds, 900)
        home.duration[1].setValue(1)
        home.duration[2].setValue(30)
        home.size_input.setValue(8)
        self.assertEqual(home.seconds, 90)
        now.return_value = 10
        home.train.click()
        first = home.training
        now.return_value = 254
        first.timer.timeout.emit()
        self.assertIn("+02:34", first.clock.text())
        first.cards[0].move.insert("e4")
        self.assertTrue(first.persist("submitted"))
        self.assertFalse(first.persist("submitted"))
        self.assertEqual(load(self.db, first.attempt)[1:], (244, "submitted"))
        now.return_value = 800
        replay = next(box for box in first.findChildren(QComboBox) if box.itemText(0) == "Starting position")
        replay.setCurrentIndex(3)
        self.assertIn("+02:34", first.clock.text())
        self.assertIn("Black to move", first.clock.text())
        next(button for button in first.findChildren(QPushButton)
             if button.text() == "Next position").click()
        second = home.training
        self.assertEqual(second.index, 1)
        self.assertIn("01:30", second.clock.text())
        now.return_value = 812
        second.cards[0].reason.setText("draft")
        second.close()
        home.close()
        now.return_value = 2000
        reopened = Home(self.db, ":memory:")
        self.addCleanup(reopened.close)
        self.assertEqual((reopened.size_input.value(), reopened.seconds), (8, 90))
        reopened.train.click()
        self.assertIn("01:18", reopened.training.clock.text())
        self.assertEqual(reopened.training.cards[0].reason.text(), "draft")
        reopened.training.close()

    @patch("ctt64.training.window.time.monotonic")
    def test_delayed_shared_and_no_feedback_leak(self, now):
        now.return_value = 0
        home = self.home
        home.size_input.setValue(2)
        home.duration[0].setValue(0)
        home.duration[1].setValue(0)
        home.duration[2].setValue(10)
        home.feedback.setCurrentIndex(1)
        home.train.click()
        first = home.training
        first.cards[0].move.setText("e4")
        now.return_value = 164
        self.assertTrue(first.persist("submitted"))
        self.assertFalse(first.persist("submitted"))
        second = home.training
        self.assertEqual(second.index, 1)
        self.assertIn("+02:34", second.clock.text())
        self.assertEqual([box.text() for box in second.findChildren(QCheckBox)], ["Full screen"])
        self.assertFalse(any("Played" in label.text() for label in second.findChildren(QLabel)))
        with self.assertRaisesRegex(ValueError, "unlocks"):
            Training(self.db, first.attempt)
        second.close()
        self.assertFalse(home.latest.isEnabled())
        now.return_value = 900
        home.train.click()
        self.assertIn("+02:34", home.training.clock.text())
        home.training.persist("skipped")
        self.assertTrue(any("Played 2. d4" in label.text()
                            for label in home.training.findChildren(QLabel)))
        home.training.go_to(0)
        self.assertEqual(home.training.cards[0].move.text(), "e4")
        self.assertTrue(home.training.cards[0].move.isReadOnly())
        replay = next(box for box in home.training.findChildren(QComboBox)
                      if box.itemText(0) == "Starting position")
        replay.setCurrentIndex(3)
        self.assertEqual(home.training.displayed.ply(), 3)
        home.training.close()

    def test_print_exam_uses_original_boards_and_keeps_draft(self):
        self.assertEqual(self.home.feedback.currentText(), "Exam (edit until submission)")
        self.home.train.click()
        window = self.home.training
        self.addCleanup(window.close)
        window.cards[0].move.setText("e4")
        window.history.setCurrentIndex(0)
        with patch.object(QPrintPreviewDialog, "exec", lambda dialog: dialog.paintRequested.emit(dialog.printer())), \
                patch("ctt64.training.window.draw_exam") as render:
            next(b for b in window.findChildren(QPushButton) if b.text().startswith("Print exam")).click()
            self.assertEqual(render.call_args.args[1:], (self.db, window.attempts, 0))
        cards, _, status = load(self.db, window.attempt)
        self.assertEqual((cards[0]["move"], status), ("e4", "draft"))
        self.assertTrue(window.timer.isActive())

        pdf = QBuffer()
        pdf.open(QIODevice.ReadWrite)
        with patch("ctt64.training.worksheet.chess.svg.board", wraps=chess.svg.board) as diagram:
            draw_exam(QPdfWriter(pdf), self.db, window.attempts, 0)
        self.assertEqual([call.args[0].fen() for call in diagram.call_args_list],
                         [position(self.db, a).fen() for a in window.attempts])
        pdf.seek(0)
        document = QPdfDocument()
        document.load(pdf)
        self.assertEqual(document.pageCount(), 3)

    def check_incomplete_paper_exam(self, expected):
        home = self.home
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes) as confirm:
            home.training.finish_exam()
        self.assertIn(f"Paper time entered: {expected}", confirm.call_args.args[2])
        self.assertIn(f"Total entered  {expected}", home.training.exam_times.text())
        self.assertIn("Shared Unknown", home.training.clock.text())
        home.training.close()
        self.assertIn(f"Time {expected}", home.history_info.text())

        def check(dialog):
            labels = [item.text() for item in dialog.findChildren(QLabel)]
            self.assertTrue(any(label.endswith(f"Total {expected}") for label in labels), labels)

        with patch.object(QDialog, "exec", check):
            history(None, self.db, home.history.currentData())

    def test_partial_paper_times_keep_known_seconds_and_count_only_missing_answers(self):
        home = self.home
        home.size_input.setValue(3)
        home.train.click()
        home.training.timing.activated.emit(1)
        home.training.cards[0].move.setText("e4")
        home.training.go_to(1)
        home.training.cards[0].move.setText("d4")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as confirm:
            home.training.finish_exam()
        self.assertIn("Paper time entered: Unknown (2 missing)", confirm.call_args.args[2])

        home.training.paper_seconds.setValue(35)
        self.check_incomplete_paper_exam("00:35 (1 missing)")

    def test_paper_exam_without_entered_times_stays_unknown_through_review(self):
        home = self.home
        home.size_input.setValue(2)
        home.train.click()
        home.training.timing.activated.emit(1)
        home.training.cards[0].move.setText("e4")
        self.check_incomplete_paper_exam("Unknown (1 missing)")

    @patch("ctt64.training.window.time.monotonic")
    def test_paper_exam_keeps_handwritten_times_separate_from_typing(self, now):
        home = self.home
        home.size_input.setValue(2)
        home.duration[0].setValue(2)
        home.duration[1].setValue(0)
        now.return_value = 0
        home.train.click()
        first, second = home.training.attempts
        now.return_value = 12
        home.training.close()
        now.return_value = 36000
        home.train.click()
        home.training.timing.activated.emit(1)
        self.assertIsNone(load(self.db, first)[1])
        home.training.minutes.setValue(65)
        home.training.paper_seconds.setValue(20)
        home.training.cards[0].move.setText("e4")
        now.return_value += 500
        home.training.go_to(1)
        self.assertIn("54:40", home.training.clock.text())
        home.training.minutes.setValue(56)
        home.training.cards[0].move.setText("d4")
        home.training.close()
        self.assertIn("Paper", home.sessions.currentText())
        home.train.click()
        self.assertEqual(home.training.minutes.value(), 56)
        home.training.go_to(0)
        self.assertIn("+01:20", home.training.clock.text())
        home.training.timing.activated.emit(0)
        self.assertEqual(home.training.elapsed, 12)
        home.training.timing.activated.emit(1)
        self.assertEqual(home.training.paper_seconds.value(), 20)
        home.training.paper_seconds.setValue(25)
        now.return_value += 240
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            home.training.finish_exam()
        self.assertEqual(load(self.db, first)[1:], (3925, "submitted"))
        self.assertEqual(load(self.db, second)[1:], (3360, "submitted"))
        self.assertIn("65:25", home.training.clock.text())
        home.training.close()

        def check(dialog):
            grid = dialog.findChild(QTableWidget)
            self.assertEqual(grid.item(0, 5).text(), "65:25")
            self.assertEqual(grid.item(1, 5).text(), "56:00")
            labels = " ".join(item.text() for item in dialog.findChildren(QLabel))
            self.assertIn("Paper times", labels)
            self.assertIn("Total 121:25 (+01:25)", labels)

        with patch.object(QDialog, "exec", check):
            home.summary.click()

    def test_encounters_count_opened_sessions_across_move_orders(self):
        game_a = self.add_game("alice", "1. Nf3 Nf6 2. g3 g6 3. Bg2 1-0")
        game_b = self.add_game("alice", "1. g3 g6 2. Nf3 Nf6 3. Bg2 1-0")
        other = self.add_game("eve", "1. g3 g6 2. Nf3 Nf6 3. Bg2 1-0")
        pending = start_session(self.db, [(game_a, 4)], "Untimed", 0, 2)
        first = start_session(self.db, [(game_b, 4)], "Untimed", 0, 2)
        foreign = start_session(self.db, [(other, 4)], "Untimed", 0, 2)
        for attempt, expected in [(foreign, "First encounter"), (first, "First encounter"),
                                  (first, "First encounter"), (pending, "Seen in 1 other session")]:
            window = Training(self.db, attempt)
            self.assertIn(expected, [label.text() for label in window.findChildren(QLabel)])
            window.close()
        third = start_session(self.db, [(game_b, 4)], "Untimed", 0, 2)
        window = Training(self.db, third)
        self.assertIn("Seen in 2 other sessions", [label.text() for label in window.findChildren(QLabel)])
        window.close()

    @patch("ctt64.training.window.time.monotonic")
    def test_exam_revisit_resume_and_finish(self, now):
        home = self.home
        home.feedback.setCurrentIndex(2)
        now.return_value = 0
        home.train.click()
        first = home.training
        self.assertEqual(first.picker.count(), 6)
        first.cards[0].move.setText("e4")
        now.return_value = 10
        next(b for b in first.findChildren(QPushButton) if b.text() == "Next").click()
        second = home.training
        second.cards[0].reason.setText("unfinished")
        now.return_value = 30
        next(b for b in second.findChildren(QPushButton) if b.text() == "Previous").click()
        self.assertIn("89:30", home.training.clock.text())
        self.assertEqual(home.training.cards[0].move.text(), "e4")
        home.training.cards[0].move.setText("d4")
        now.return_value = 35
        home.training.picker.activated.emit(5)
        self.assertEqual(home.training.index, 5)
        home.training.close()
        now.return_value = 100
        home.train.click()
        self.assertEqual(home.training.index, 5)
        self.assertIn("89:25", home.training.clock.text())
        self.assertEqual([box.text() for box in home.training.findChildren(QCheckBox)], ["Full screen"])
        home.training.finish_exam()
        self.assertIn("Position 2", home.training.message.text())
        home.training.go_to(1)
        home.training.cards[0].move.setText("e4")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            home.training.finish_exam()
        self.assertTrue(home.training.timer.isActive())
        self.assertTrue(all(load(self.db, a)[2] == "draft" for a in first.attempts))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            home.training.finish_exam()
        self.assertEqual([load(self.db, a)[2] for a in first.attempts],
                         ["submitted"] * 2 + ["skipped"] * 4)
        self.assertEqual(self.db.execute("SELECT count(finished_utc) FROM attempts").fetchone(), (6,))
        self.assertTrue(home.training.cards[0].move.isReadOnly())
        home.training.go_to(0)
        self.assertEqual(home.training.cards[0].move.text(), "d4")
        self.assertEqual(home.training.elapsed, 15)
        self.assertFalse(home.training.timer.isActive())
        home.training.close()

    @patch("ctt64.training.window.time.monotonic")
    def test_exam_per_position_and_conflicting_submission(self, now):
        home = self.home
        home.feedback.setCurrentIndex(2)
        home.mode.setCurrentText("Per position")
        now.return_value = 0
        home.train.click()
        now.return_value = 10
        home.training.go_to(5)
        self.assertIn("15:00", home.training.clock.text())
        now.return_value = 40
        home.training.go_to(0)
        self.assertIn("14:50", home.training.clock.text())
        last = home.training.attempts[-1]

        def change_during_confirmation(*args):
            with self.db:
                self.db.execute("UPDATE attempts SET status='cancelled' WHERE id=?", (last,))
            return QMessageBox.Yes

        with patch.object(QMessageBox, "question", side_effect=change_during_confirmation):
            home.training.finish_exam()
        self.assertIn("another window", home.training.message.text())
        self.assertEqual(load(self.db, last)[2], "cancelled")
        self.assertTrue(all(load(self.db, a)[2] == "draft" for a in home.training.attempts[:-1]))
        home.training.close()

    def test_draw_distinguishes_positions_with_and_without_legal_en_passant(self):
        # Same piece placement, but White can play 3. exd6 only after 2...d5.
        with_capture = self.add_game("eve", "1. e4 a6 2. e5 d5 3. Nf3 *")
        without_capture = self.add_game("eve", "1. e4 d5 2. e5 a6 3. Nf3 *")

        games = eligible(self.db, "eve", 0, 200000, "", skip=2)
        self.assertCountEqual(draw(games, 2, seed=7), [(with_capture, 4), (without_capture, 4)])

    def test_transposition_flags_and_shorter_session(self):
        a = "1. Nf3 Nf6 2. g3 g6 3. Bg2 1-0"
        b = "1. g3 g6 2. Nf3 Nf6 3. Bg2 1-0"
        self.add_game("alice", a)
        self.add_game("alice", b)
        self.add_game("eve", b)
        home = self.home
        home.feedback.setCurrentIndex(0)
        home.skip.setValue(2)
        self.assertEqual(len(home.games), 2)
        self.assertEqual(len(draw(home.games, 2)), 1)
        labels = {(game, 4): label for game, label in zip(home.games, ["Blunder", "Missed opportunity"])}
        weights = {"Blunder": 1, "Missed opportunity": 1}
        self.assertEqual(len(draw(home.games, 2, seed=7, labels=labels, weights=weights)), 1)
        home.mode.setCurrentText("Untimed")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            home.train.click()
        self.assertEqual(self.db.execute("SELECT count(*) FROM sessions").fetchone()[0], 0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            home.train.click()
        self.assertEqual(len(home.training.attempts), 1)
        self.assertEqual(home.training.mode, "Untimed")
        home.training.persist("skipped")
        position_flags = {"Favourite", "Review later", "Mastered", "Exclude position"}
        boxes = {b.text(): b for b in home.training.findChildren(QCheckBox)}
        for name in position_flags:
            boxes[name].click()
        home.training.close()
        self.assertFalse(home.games)
        home.review.setChecked(True)
        self.assertFalse(home.games)
        self.assertTrue(eligible(self.db, "eve", 0, 200000, "", 2))
        home.latest.click()
        boxes = {b.text(): b for b in home.training.findChildren(QCheckBox)}
        for name in position_flags:
            self.assertTrue(boxes[name].isChecked())
        boxes["Exclude position"].click()
        home.training.close()
        self.assertEqual(len(home.games), 2)
        self.assertFalse(eligible(self.db, "eve", 0, 200000, "", 2, review=True))

    def test_phases_and_keys(self):
        board = chess.Board()
        board.fullmove_number = 15
        self.assertEqual(phase(board), "Opening")
        board.fullmove_number = 16
        self.assertEqual(phase(board), "Middlegame")
        board = chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
        self.assertEqual(phase(board), "Endgame")
        key = position_key(board)
        board.castling_rights = 0
        self.assertNotEqual(position_key(board), key)
        self.home.phases[0].setChecked(False)
        self.assertFalse(self.home.games)
        self.home.phases[0].setChecked(True)
        self.assertEqual(len(self.home.games), 8)

    def test_previous_database_upgrade(self):
        self.db.execute("DROP TABLE attempts")
        self.db.execute("DROP TABLE positions")
        self.db.execute("""CREATE TABLE attempts(id INTEGER PRIMARY KEY, game_id, ply,
                        candidates, elapsed, status)""")
        self.db.execute("""INSERT INTO attempts VALUES(7, 1, 2, '[{"reason":"saved"}]', 23, 'submitted')""")
        self.db.commit()
        initialize(self.db)
        initialize(self.db)
        self.assertEqual(load(self.db, 7), ([{"reason": "saved"}], 23, "submitted"))
        self.assertIsNone(self.db.execute("SELECT finished_utc FROM attempts WHERE id=7").fetchone()[0])
        self.assertEqual(position(self.db, 7).ply(), 2)
        self.assertEqual(len(eligible(self.db, "alice", 0, 200000, "", 1)), 8)
        self.assertEqual(self.db.execute("SELECT * FROM sessions").fetchone()[:5], (7, 1, "Untimed", 0, 0))
