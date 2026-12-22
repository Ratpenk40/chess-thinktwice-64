import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chess
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton

from ctt64.ui.board import MoveBoard
from ctt64.training.window import Training
from ctt64.library.sync import import_pgn, initialize
from ctt64.library.sessions import start_session
from ctt64.training.decision import load, play, save, submit_exam, validate

EXAMPLE = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 1-0"


class DecisionTests(unittest.TestCase):
    def test_exam_rolls_back_if_an_answer_changes_during_confirmation(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        initialize(db)
        import_pgn(db, EXAMPLE, False)
        import_pgn(db, "1. d4 d5 2. c4 *", False)
        first = start_session(db, [(1, 4), (2, 2)], "Shared", 600, 2)
        last = first + 1
        save(db, first, [dict(move="Bb5", final=True, reason="", lines=[])], 15, "draft")
        edited = [dict(move="c4", final=True, reason="", lines=[])]

        def confirm(**counts):
            self.assertEqual(counts, dict(submitted=1, skipped=1, total_seconds=15, missing=0))
            self.assertFalse(db.in_transaction)
            save(db, last, edited, 5, "draft")
            return True

        with self.assertRaisesRegex(sqlite3.Error, "another window"):
            submit_exam(db, [first, last], confirm)
        self.assertEqual(load(db, last), (edited, 5, "draft"))
        self.assertEqual(db.execute("SELECT status, finished_utc FROM attempts").fetchall(),
                         [("draft", None), ("draft", None)])

    def test_invalid_moves(self):
        board = chess.Board()
        for move in "e4 e5 Nf3 Nc6".split():
            board.push_san(move)
        for move, lines, error in [
            ("Bb5", [["a6 Ba4 Nf6", ""], ["Nf6 Ke3", ""]], "line 2, move 2.*Ke3"),
            ("d3", [["Nf6 Nd2", ""]], "ambiguous.*Nd2"),
            ("--", [], "null"),
            ("Bb5", [["a6 0000", ""]], "null"),
            ("Bb5", [["", "missing reply"]], "enter the reply"),
        ]:
            with self.subTest(move=move, lines=lines), self.assertRaisesRegex(ValueError, error):
                validate(board, [dict(move=move, final=True, reason="", lines=lines)])

    def test_game_over(self):
        board = chess.Board("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1")
        with self.assertRaisesRegex(ValueError, "game already over"):
            play(board, "Kh7", "line 1")


class TrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "ctt64.db"
        db = sqlite3.connect(self.path)
        initialize(db)
        with db:
            db.execute("""INSERT INTO games(id,player,game_key,end_time,time_control,opening,opponent,black,plies,pgn)
                          VALUES(1,'white','example',100000,'600','C60','Black',0,6,?)""",
                       (EXAMPLE,))
        start_session(db, [(1, 4)], "Untimed", 0, False)
        db.close()

    def open_window(self):
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.window = Training(self.db, 1)
        self.addCleanup(self.window.close)
        self.window.show()

    def click(self, label):
        for button in self.window.findChildren(QPushButton):
            if button.text() == label:
                button.click()
                return
        self.fail(label)

    @patch("ctt64.training.window.time.monotonic")
    def test_draft_submit_and_reopen(self, now):
        now.return_value = 10
        self.open_window()
        first = self.window.cards[0]
        first.move.setText("Bc4")
        self.click("Add candidate")
        card = self.window.cards[1]
        card.final.click()
        card.reason.setText("Pressure the knight")
        card.lines[0][0].setText("a6 Ba4 Nf6")
        card.lines[0][1].setText(" Keep the bishop ")
        now.return_value = 13
        self.window.close()
        self.db.close()

        now.return_value = 100
        self.open_window()
        card = self.window.cards[1]
        self.assertTrue(card.final.isChecked())
        self.assertEqual(card.reason.text(), "Pressure the knight")
        self.assertEqual(card.lines[0][1].text(), " Keep the bishop ")
        self.click("Submit")
        self.assertIn("enter a move", self.window.message.text())
        card.move.setText("Bb5")
        next(b for b in card.findChildren(QPushButton) if b.text() == "Add reply").click()
        line, comment = card.lines[1]
        line.setText("Nf6 Ke3")
        comment.setText("Castle")
        self.click("Submit")
        self.assertEqual(line.text(), "Nf6 Ke3")
        self.assertIn("Ke3", self.window.message.text())
        line.setText("Nf6 O-O")
        expected = [item.answer() for item in self.window.cards]
        now.return_value = 105
        self.click("Submit")
        self.assertFalse(self.window.timer.isActive())
        self.assertFalse(save(self.db, 1, [], 99, "draft"))
        self.assertFalse(save(self.db, 1, expected, 99, "submitted"))
        self.window.close()
        self.db.close()

        self.open_window()
        self.assertEqual(load(self.db, 1), (expected, 8, "submitted"))
        self.assertEqual([item.answer() for item in self.window.cards], expected)
        self.assertTrue(all(edit.isReadOnly() for edit in self.window.findChildren(QLineEdit)))
        self.assertFalse(self.window.cards[0].final.isEnabled())

    def test_copy_original_game_pgn_only_in_review(self):
        self.open_window()
        self.assertNotIn("Copy game PGN", [b.text() for b in self.window.findChildren(QPushButton)])
        self.window.cards[0].move.setText("Bc4")
        self.click("Submit")

        self.app.clipboard().clear()
        self.click("Copy game PGN")
        self.assertEqual(self.app.clipboard().text(), EXAMPLE)

    def test_skip(self):
        self.open_window()
        self.click("Skip")
        self.assertEqual(load(self.db, 1)[2], "skipped")
        self.assertFalse(save(self.db, 1, [], 0, "draft"))

    def test_record_independent_lines_and_submit(self):
        self.open_window()
        board = self.window.board
        card = self.window.cards[0]
        self.click("Record")
        QTest.mousePress(board, Qt.LeftButton, pos=QPoint(296, 398))  # f1
        QTest.mouseMove(board, QPoint(93, 195))  # b5
        self.assertTrue(board.floating.isVisible())
        QTest.mouseRelease(board, Qt.LeftButton, pos=QPoint(93, 195))
        self.assertEqual(card.move.text(), "Bb5")
        for x, y in [(42, 93), (42, 245)]:  # illegal a7-a4
            QTest.mouseClick(board, Qt.LeftButton, pos=QPoint(x, y))
        self.assertIn("Illegal", self.window.message.text())
        self.assertFalse(card.lines[0][0].text())
        for x, y in [(42, 93), (42, 144), (93, 195), (42, 245)]:
            QTest.mouseClick(board, Qt.LeftButton, pos=QPoint(x, y))
        self.assertEqual(card.lines[0][0].text(), "a6 Ba4")
        self.click("Undo last move")
        self.assertEqual(card.lines[0][0].text(), "a6")
        self.click("Done")
        self.assertEqual(board.position, self.window.current)
        self.click("Add reply")
        buttons = [b for b in card.findChildren(QPushButton) if b.text() == "Record"]
        buttons[1].click()
        for x, y in [(347, 42), (296, 144), (245, 398), (347, 398)]:
            QTest.mouseClick(board, Qt.LeftButton, pos=QPoint(x, y))
        self.assertEqual(card.lines[1][0].text(), "Nf6 O-O")
        self.click("Submit")
        self.assertEqual(board.position, self.window.current)
        self.assertEqual(load(self.db, 1)[0][0]["lines"], [["a6", ""], ["Nf6 O-O", ""]])
        self.assertTrue(card.move.isReadOnly())

    def test_black_orientation_and_promotion(self):
        root = chess.Board("7k/8/8/8/8/8/p7/7K b - - 0 1")
        board = MoveBoard(root)
        board.show_position(root.copy())
        self.addCleanup(board.close)
        board.show()
        with patch("ctt64.ui.board.QInputDialog.getItem", return_value=("Knight", True)):
            QTest.mouseClick(board, Qt.LeftButton, pos=QPoint(398, 93))
            QTest.mouseClick(board, Qt.LeftButton, pos=QPoint(398, 42))
        self.assertEqual(board.position.peek().uci(), "a2a1n")
        self.assertFalse(root.move_stack)

    def test_continue_typed_reply_and_reopen(self):
        self.open_window()
        card = self.window.cards[0]
        card.move.setText("Bb5")
        line, comment = card.lines[0]
        comment.setText("Watch the pawn")
        line.setText("a6 Ke3")
        self.click("Record")
        self.assertIn("Ke3", self.window.message.text())
        self.assertEqual(line.text(), "a6 Ke3")
        line.setText("a6  ")
        self.click("Record")
        for x, y in [(93, 195), (42, 245)]:
            QTest.mouseClick(self.window.board, Qt.LeftButton, pos=QPoint(x, y))
        self.window.close()
        self.open_window()
        line, comment = self.window.cards[0].lines[0]
        self.assertEqual(line.text(), "a6  Ba4")
        self.assertEqual(comment.text(), "Watch the pawn")
        self.assertEqual(self.window.board.position, self.window.current)
