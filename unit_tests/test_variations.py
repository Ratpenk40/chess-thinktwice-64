import sqlite3
import unittest

import chess
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QSplitter

from ctt64.library.sync import import_pgn, initialize
from ctt64.training.decision import load
from ctt64.ui.home import Home


class VariationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        import_pgn(self.db, "1. e4 e5 *", False)
        self.home = Home(self.db, ":memory:")
        self.home.skip.setValue(0)
        self.home.choose_preset("Quick practice")
        self.addCleanup(self.home.close)

    def start(self):
        self.home.train.click()
        self.window = self.home.training
        self.addCleanup(self.window.close)
        return self.window

    def play(self, move):
        cell = self.window.board.width() / 8
        for square in (move[:2], move[2:]):
            index = chess.parse_square(square)
            pos = QPoint(round(cell * (index % 8 + .5)), round(cell * (7.5 - index // 8)))
            QTest.mouseClick(self.window.board, Qt.LeftButton, pos=pos)

    def test_board_ready_at_start_and_done_preserves_text(self):
        window = self.start()
        self.play("e2e4")
        self.play("e7e5")
        card = window.cards[0]
        self.assertEqual((card.move.text(), card.lines[0][0].text()), ("e4", "e5"))
        window.undo.click()
        next(b for b in window.findChildren(QPushButton) if b.text() == "Done").click()
        self.assertEqual(window.board.position, window.current)
        self.assertEqual(card.move.text(), "e4")
        self.assertFalse(card.move.isReadOnly())

    def test_logo_has_transparent_margins_for_both_palettes(self):
        logo = self.home.sidebar.findChild(QLabel, "brand").pixmap().toImage()
        self.assertEqual(logo.pixelColor(0, 0).alpha(), 0)
        self.assertTrue(logo.hasAlphaChannel())

    def test_strict_session_stays_static_on_resume(self):
        self.assertTrue(hasattr(self.home, "strict"))
        self.home.strict.setChecked(True)
        window = self.start()
        self.play("e2e4")
        card = window.cards[0]
        self.assertFalse(card.move.text())
        self.assertFalse(card.records[0].isVisible())
        card.move.setText("e4")
        window.close()
        self.home.strict.setChecked(False)
        self.home.resume.click()
        resumed = self.home.training
        self.addCleanup(resumed.close)
        self.assertTrue(resumed.strict)
        self.assertEqual(resumed.cards[0].move.text(), "e4")
        self.assertIs(resumed.board.position, resumed.current)

    def test_ranking_moves_notes_and_sets_the_first_candidate_as_final(self):
        window = self.start()
        window.cards[0].move.setText("d4")
        window.add_candidate({})
        card = window.cards[1]
        card.move.setText("e4")
        card.reason.setText("Space")
        card.lines[0][0].setText("e5")
        card.add_line("c5", "Sicilian")
        actions = {b.accessibleName(): b for b in card.findChildren(QPushButton)}
        self.assertIn("Move candidate up", actions)
        actions["Move candidate up"].click()
        actions["Move reply 2 up"].click()
        self.assertTrue(window.persist("submitted"))
        saved = load(self.db, window.attempt)[0]
        self.assertEqual([c["move"] for c in saved], ["e4", "d4"])
        self.assertEqual([c["final"] for c in saved], [True, False])
        self.assertEqual(saved[0]["reason"], "Space")
        self.assertEqual(saved[0]["lines"], [["c5", "Sicilian"], ["e5", ""]])

    def test_limits_keep_the_draft_and_legacy_answers_remain_editable(self):
        window = self.start()
        card = window.cards[0]
        card.move.setText("e4")
        line = card.lines[0][0]
        line.setText("e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1")
        self.assertFalse(window.persist("submitted"))
        self.assertIn("10", window.message.text())
        self.assertTrue(line.text().endswith("Re1"))
        for _ in range(4):
            card.add_line()
        self.assertEqual(len(card.lines), 3)
        for _ in range(6):
            window.add_candidate({})
        self.assertEqual(len(window.cards), 5)
        self.assertTrue(window.persist())
        window.close()
        self.db.execute("UPDATE sessions SET settings='{}'")
        self.home.resume.click()
        legacy = self.home.training
        self.addCleanup(legacy.close)
        self.assertTrue(legacy.persist("submitted"))
        self.assertTrue(legacy.cards[0].lines[0][0].text().endswith("Re1"))

    def test_strict_tree_shows_only_legal_prefixes_and_keeps_unfinished_text(self):
        self.home.strict.setChecked(True)
        window = self.start()
        card = window.cards[0]
        card.move.setText("e4")
        card.lines[0][0].setText("e5 Nf3 Ke3")
        card.add_line("e5 Bc4", "Italian")
        before = card.answer()
        window.branches.setChecked(True)
        root = window.tree.topLevelItem(0)
        self.assertIn("e4", root.text(0))
        self.assertEqual(root.childCount(), 1)
        common = root.child(0)
        self.assertEqual(common.childCount(), 2)
        self.assertEqual(common.child(0).childCount(), 0)
        window.tree.itemClicked.emit(common, 0)
        self.assertIs(window.board.position, window.current)
        self.assertTrue(window.tree.currentItem().icon(0).isNull())
        window.branches.setChecked(False)
        self.assertEqual(card.answer(), before)
        self.assertTrue(window.timer.isActive())

    def test_alternative_replies_share_a_row_below_their_candidate_and_are_clickable(self):
        window = self.start()
        card = window.cards[0]
        card.move.setText("e4")
        card.lines[0][0].setText("e5")
        card.add_line("c5", "Sicilian")
        window.branches.setChecked(True)
        self.app.processEvents()
        tree = window.tree
        candidate = tree.topLevelItem(0)
        first = tree.visualItemRect(candidate.child(0))
        second = tree.visualItemRect(candidate.child(1))
        self.assertEqual(first.top(), second.top())
        self.assertLess(first.right(), second.left())
        self.assertLess(tree.visualItemRect(candidate).bottom(), first.top())
        QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=second.center())
        self.assertEqual(window.board.position.peek().uci(), "c7c5")
        self.assertFalse(tree.currentItem().icon(0).isNull())
        self.assertTrue(tree.topLevelItem(0).child(0).icon(0).isNull())
        self.assertEqual(card.lines[1][1].text(), "Sicilian")

    def test_training_split_applies_only_in_branches_and_survives_reopening(self):
        window = self.start()
        window.resize(1180, 800)
        self.app.processEvents()
        written = window.board.width()
        window.branches.click()
        self.app.processEvents()
        self.assertLess(window.board.width(), written)
        panes = {s.orientation(): s for s in window.findChildren(QSplitter)}
        panes[Qt.Horizontal].moveSplitter(355, 1)
        panes[Qt.Vertical].moveSplitter(250, 1)
        self.app.processEvents()
        self.assertAlmostEqual(window.board.width(), 355, delta=2)
        self.assertEqual(window.board.width(), window.board.height())
        height = window.tree.height()
        window.branches.click()
        self.app.processEvents()
        self.assertEqual(window.board.width(), written)
        window.branches.click()
        window.close()
        self.home.resume.click()
        reopened = self.home.training
        self.addCleanup(reopened.close)
        reopened.resize(1180, 800)
        self.app.processEvents()
        self.assertAlmostEqual(reopened.board.width(), 355, delta=2)
        self.assertAlmostEqual(reopened.tree.height(), height, delta=2)

    def test_expand_all_changes_visibility_without_changing_the_answer(self):
        window = self.start()
        window.cards[0].move.setText("e4")
        window.cards[0].lines[0][0].setText("e5 Nf3")
        window.add_candidate(dict(move="d4", lines=[["d5", ""]]))
        before = [card.answer() for card in window.cards]
        window.branches.setChecked(True)
        tree = window.tree
        self.assertTrue(tree.topLevelItem(0).isExpanded())
        self.assertTrue(tree.topLevelItem(1).isExpanded())
        window.expand_all.click()
        self.assertFalse(tree.topLevelItem(0).isExpanded())
        self.assertTrue(tree.topLevelItem(1).isExpanded())
        self.assertEqual([card.answer() for card in window.cards], before)

    def test_branch_labels_show_move_number_and_side(self):
        window = self.start()
        card = window.cards[0]
        card.move.setText("e4")
        card.lines[0][0].setText("e5 Nf3")
        window.branches.setChecked(True)
        candidate = window.tree.topLevelItem(0)
        self.assertEqual(candidate.text(0), "1.  e4")
        self.assertEqual(candidate.child(0).text(0), "1...  e5")
        self.assertEqual(candidate.child(0).child(0).text(0), "2.  Nf3")

    def test_long_branch_keeps_the_recording_target_in_view(self):
        window = self.start()
        window.branches.setChecked(True)
        self.app.processEvents()
        for move in ("e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "b5a4", "g8f6"):
            self.play(move)
        self.app.processEvents()
        tree = window.tree
        current = tree.currentItem()
        self.assertIn("Nf6", current.text(0))
        self.assertTrue(tree.viewport().rect().contains(tree.visualItemRect(current)))

    def test_replay_and_fork_without_replacing_a_shared_prefix(self):
        window = self.start()
        window.branches.setChecked(True)
        for move in ("e2e4", "e7e5", "g1f3"):
            self.play(move)
        card = window.cards[0]
        card.lines[0][1].setText("Open game")
        node = window.tree.topLevelItem(0)
        window.tree.scrollTo(window.tree.indexFromItem(node))
        QTest.mouseClick(window.tree.viewport(), Qt.LeftButton, pos=window.tree.visualItemRect(node).center())
        self.assertEqual(window.board.position.ply(), 1)
        self.play("e7e5")
        self.assertEqual(len(card.lines), 1)
        self.play("f1c4")
        self.assertEqual(card.answer()["lines"], [["e5 Nf3", "Open game"], ["e5 Bc4", ""]])
        window.branches.setChecked(False)
        self.play("g8f6")
        self.assertEqual(card.lines[1][0].text(), "e5 Bc4 Nf6")
        window.undo.click()
        self.assertEqual(card.lines[1][0].text(), "e5 Bc4")
        window.branches.setChecked(True)
        self.assertTrue(window.persist("submitted"))
        self.assertIs(window.board.position, window.current)
        self.home.choose_preset("Quick practice", start=True)
        self.addCleanup(self.home.training.close)
        self.assertTrue(self.home.training.branches.isChecked())

    def test_exam_shows_answered_and_blank_and_saves_on_exit(self):
        self.home.feedback.setCurrentIndex(2)
        window = self.start()
        self.assertIn("Blank", window.picker.currentText())
        window.cards[0].move.setText("d4")
        self.assertIn("Answered", window.picker.currentText())
        next(b for b in window.findChildren(QPushButton) if b.text() == "Save and exit").click()
        self.assertEqual(load(self.db, window.attempt)[0][0]["move"], "d4")
        self.assertTrue(self.home.isVisible())

    def test_add_candidate_while_recording_starts_new_root(self):
        window = self.start()
        self.play("e2e4")
        window.branches.setChecked(True)
        next(b for b in window.findChildren(QPushButton) if b.text() == "Add candidate").click()
        self.play("d2d4")
        self.assertEqual([card.move.text() for card in window.cards], ["e4", "d4"])
        self.assertEqual(window.board.position.ply(), 1)
        self.assertIn("Candidate 2", window.heading.text())

    def test_blank_draft_opens_ready_to_record(self):
        window = self.start()
        window.close()
        self.home.resume.click()
        self.window = self.home.training
        self.addCleanup(self.window.close)
        self.play("d2d4")
        self.assertEqual(self.window.cards[0].move.text(), "d4")

    def test_reordered_reply_keeps_recording_and_comment_on_resume(self):
        window = self.start()
        self.play("e2e4")
        self.play("e7e5")
        card = window.cards[0]
        card.lines[0][1].setText("Open game")
        card.add_line("c5", "Sicilian")
        next(b for b in card.findChildren(QPushButton) if b.accessibleName() == "Move reply 1 down").click()
        self.assertIn("line 2", window.heading.text())
        self.play("g1f3")
        window.undo.click()
        self.assertEqual(card.answer()["lines"], [["c5", "Sicilian"], ["e5", "Open game"]])
        self.play("f1c4")
        window.close()
        self.home.resume.click()
        resumed = self.home.training
        self.addCleanup(resumed.close)
        self.assertEqual(resumed.cards[0].answer()["lines"], [["c5", "Sicilian"], ["e5 Bc4", "Open game"]])

    def test_reranking_updates_the_recording_destination(self):
        window = self.start()
        self.play("e2e4")
        window.add_candidate({})
        self.play("d2d4")
        card = window.cards[1]
        next(b for b in card.findChildren(QPushButton) if b.accessibleName() == "Move candidate up").click()
        self.assertIn("Candidate 1", window.heading.text())
        self.play("d7d5")
        self.assertEqual(window.cards[0].lines[0][0].text(), "d5")

    def test_at_three_replies_board_rejects_fork_and_preserves_comments(self):
        window = self.start()
        self.play("e2e4")
        self.play("e7e5")
        card = window.cards[0]
        card.add_line("d5", "Scandinavian")
        card.add_line("c5", "Sicilian")
        before = card.answer()
        window.branches.setChecked(True)
        window.tree.itemClicked.emit(window.tree.topLevelItem(0), 0)
        self.play("c7c6")
        self.assertIn("3 continuations", window.message.text())
        self.assertEqual(card.answer(), before)
        self.assertEqual(window.board.position.ply(), 1)
