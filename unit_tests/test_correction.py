import json
import sqlite3
import unittest
from unittest.mock import patch

import chess
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QSplitter, QToolButton

from ctt64.analysis.correction import ReviewBoard
from ctt64.analysis.engine import Analysis
from ctt64.analysis.review import Comparison, compare
from ctt64.library.sessions import start_session
from ctt64.library.sync import import_pgn, initialize
from ctt64.training.decision import save
from ctt64.ui.board_settings import BoardSettings


class CorrectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        self.answers = [
            dict(move="e4", reason="First idea", final=True,
                 lines=[["e5 Nf3", "Develop"], ["e5 Bc4", "Pressure"]]),
            dict(move="d4", reason="Take space", final=False, lines=[]),
        ]
        self.config = dict(version="Fixture", depth=10)
        analysis = Analysis(self.db, None, json.dumps(self.config), 1, 0, lambda: False)
        self.report = analysis.correction(self.answers)
        self.report.update(ranking=["d2d4", "e2e4"], best=53, game_score=22)
        self.report["paths"]["Best play"] = analysis.path(["d2d4", "d7d5"])
        for choice, score in zip(self.report["choices"], [22, 53]):
            choice["score"] = score

    def open(self, ranked=True):
        dialog = Comparison(None, self.config, self.report, self.answers, ranked=ranked)
        self.addCleanup(dialog.close)
        return dialog

    def test_evaluation_tracks_each_board_and_clears_on_unscored_engine_moves(self):
        self.report["paths"]["Candidate 1, line 1"][1]["score"] = -200
        self.report["paths"]["Best play"][1]["score"] = "White mates in 3"
        self.report["engine_lines"] = [
            dict(score=53, pv=["d2d4"]), dict(score=18, pv=["e2e4", "c7c5"]),
        ]
        dialog = self.open()
        self.assertEqual(dialog.overview.board.bar.accessibleDescription(), "+0.53")
        self.assertEqual([board.bar.accessibleDescription() for board in dialog.linked.boards],
                         ["-2.00", "White mates in 3"])
        view = dialog.branches
        view.tree.setCurrentItem(view.tree.topLevelItem(0).child(0))
        self.assertEqual(view.board.bar.accessibleDescription(), "-2.00")
        dialog.select_engine(1, 1)
        self.assertEqual(dialog.board.bar.accessibleDescription(), "-2.00")
        dialog.next.click()
        self.assertEqual(dialog.board.bar.accessibleDescription(), "Pending")

    def test_hiding_a_scored_line_keeps_its_evaluation_on_a_shared_engine_move(self):
        self.report["paths"]["Candidate 1, line 1"][1]["score"] = -125
        self.report["engine_lines"] = [
            dict(score=53, pv=["d2d4"]), dict(score=22, pv=["e2e4", "c7c5"]),
        ]
        view = self.open().branches
        view.sources["Engine #2"].click()
        view.tree.setCurrentItem(view.tree.topLevelItem(0).child(0))
        view.sources["Your lines"].click()
        view.sources["Original game"].click()
        self.assertEqual(view.board.bar.accessibleDescription(), "-1.25")
        view.tree.setCurrentItem(view.tree.currentItem().child(0))
        self.assertEqual(view.board.bar.accessibleDescription(), "Pending")

    def test_black_bar_grows_from_bottom_and_unscored_has_no_advantage(self):
        board = ReviewBoard(chess.BLACK, None)
        position = chess.Board()
        position.push_san("e4")
        bar = board.bar
        bar.resize(bar.width(), 300)
        for score, black_ahead in ((200, True), (-200, False), ("Black mates in 3", True),
                                   ("White wins", False)):
            board.show_position(position, score=score)
            center = bar.grab().toImage().pixelColor(10, 150)
            self.assertEqual(center.lightness() < 128, black_ahead)
        board.show_position(position, score=0)
        image = bar.grab().toImage()
        self.assertGreater(image.pixelColor(10, 149).lightness(), image.pixelColor(10, 151).lightness())
        board.show_position(position, score=None)
        image = bar.grab().toImage()
        self.assertEqual(image.pixelColor(10, 50), image.pixelColor(10, 250))

    def test_overview_opens_with_ranks_and_notes(self):
        dialog = self.open()
        self.assertEqual(dialog.views.tabText(dialog.views.currentIndex()), "Overview")
        ranks = dialog.overview.ranks
        self.assertEqual([ranks.topLevelItem(0).text(i) for i in range(4)],
                         ["1", "e4", "2", "+0.22"])
        self.assertIn("Final", ranks.topLevelItem(0).text(4))
        self.assertIn("Game", ranks.topLevelItem(0).text(4))
        self.assertIn("Best", ranks.topLevelItem(1).text(4))
        self.assertIn("Develop", dialog.overview.notes.toPlainText())
        self.assertIn("Pressure", dialog.overview.notes.toPlainText())
        self.assertTrue(dialog.overview.notes.isReadOnly())

    def test_overview_only_names_the_rank_for_ranked_answers(self):
        self.assertIn("ranked the best move second", self.open().overview.headline.text())
        self.assertNotIn("ranked", self.open(ranked=False).overview.headline.text())

    def test_legacy_final_does_not_imply_player_rank(self):
        self.report["choices"][0]["final"] = False
        self.report["choices"][1]["final"] = True
        overview = self.open(ranked=False).overview
        self.assertEqual(overview.ranks.topLevelItem(0).text(0), "—")
        self.assertIn("Final", overview.ranks.topLevelItem(1).text(4))
        self.assertIn("Ranking loss  0 cp", overview.metrics.text())

    def test_branches_merge_shared_moves_without_losing_comments_or_visibility(self):
        dialog = self.open()
        view = dialog.branches
        dialog.views.setCurrentWidget(view)
        root = view.tree.topLevelItem(0)
        self.assertEqual(root.childCount(), 2)
        e4 = root.child(0)
        self.assertIn("Original game", e4.text(1))
        self.assertIn("Candidate 1", e4.text(1))
        self.assertEqual(e4.childCount(), 1)
        e5 = e4.child(0)
        self.assertEqual(e5.childCount(), 2)
        view.tree.setCurrentItem(e5.child(1))
        self.assertIn("Pressure", view.notes.toPlainText())
        view.copy.click()
        fen = self.report["paths"]["Candidate 1, line 2"][3]["fen"]
        self.assertEqual(self.app.clipboard().text(), fen)
        view.sources["Original game"].click()
        self.assertNotIn("Original game", view.tree.topLevelItem(0).child(0).text(1))
        view.sources["Your lines"].click()
        self.assertEqual(view.tree.topLevelItem(0).childCount(), 1)
        self.assertEqual(view.tree.topLevelItem(0).child(0).text(0), "d4")

    def test_shared_branch_uses_candidate_ownership_without_parsing_line_names(self):
        choice = self.report["choices"][0]
        paths = self.report["paths"]
        for index, key in enumerate(("Quiet", "Attack")):
            paths[key] = paths.pop(choice["lines"][index])
            choice["lines"][index] = key
        view = self.open().branches
        shared = view.tree.topLevelItem(0).child(0).child(0)
        self.assertEqual(shared.text(1), "Candidate 1 · Original game")
        view.tree.setCurrentItem(shared)
        self.assertIn("Develop", view.notes.toPlainText())
        self.assertIn("Pressure", view.notes.toPlainText())

    def test_branches_can_overlay_independent_stockfish_alternatives_as_they_arrive(self):
        dialog = self.open()
        view = dialog.branches
        dialog.views.setCurrentWidget(view)
        dialog.show()
        self.assertEqual(len([b for b in view.findChildren(QCheckBox) if b.isVisible()]), 3)
        self.report["engine_lines"] = [
            dict(score=53, pv=["d2d4", "d7d5"]), dict(score=22, pv=["e2e4", "c7c5"]),
            dict(score=15, pv=["c2c4", "e7e5"]), dict(score=10, pv=["g1f3", "d7d5"]),
        ]
        view.refresh(self.report)
        toggles = [b for b in view.findChildren(QCheckBox) if b.isVisible() and not b.isChecked()]
        self.assertEqual(len(toggles), 3)
        for toggle in toggles:
            toggle.click()
        root = view.tree.topLevelItem(0)
        moves = {root.child(i).text(0): root.child(i) for i in range(root.childCount())}
        self.assertEqual(set(moves), {"e4", "d4", "c4", "Nf3"})
        self.assertIn("#2", moves["e4"].text(1))
        self.assertIn("Candidate 1", moves["e4"].text(1))
        self.assertIn("#3", moves["c4"].text(1))
        self.assertIn("#4", moves["Nf3"].text(1))
        view.tree.setCurrentItem(moves["Nf3"].child(0))
        board = chess.Board()
        board.push_san("Nf3")
        board.push_san("d5")
        self.assertEqual(view.fen, board.fen())
        next(b for b in toggles if "#3" in b.text()).click()
        view.refresh(self.report)
        self.assertEqual(view.tree.topLevelItem(0).childCount(), 3)
        self.assertEqual(view.fen, board.fen())
        self.assertNotIn("Engine #2", self.report["paths"])
        view.refresh(dict(self.report, engine_lines=[]))
        self.assertTrue(all(b.isHidden() for b in toggles))
        self.assertEqual(view.tree.topLevelItem(0).childCount(), 2)

    def test_branches_fit_available_engine_toggles_on_a_small_screen(self):
        self.report["engine_lines"] = [
            dict(score=53, pv=["d2d4"]), dict(score=22, pv=["e2e4"]),
            dict(score=15, pv=["c2c4"]), dict(score=10, pv=["g1f3"]),
        ]
        dialog = self.open()
        # Leave room for the original toggles even with Qt's wide fallback font.
        dialog.resize(1024, 500)
        dialog.views.setCurrentWidget(dialog.branches)
        dialog.show()
        self.app.processEvents()
        for box in dialog.branches.findChildren(QCheckBox):
            self.assertEqual(box.visibleRegion().boundingRect(), box.rect())
            self.assertGreaterEqual(box.width(), box.sizeHint().width())

    def test_branch_dividers_resize_board_and_notes_and_reopen_at_saved_split(self):
        def show_branches():
            dialog = Comparison(None, self.config, self.report, self.answers,
                                board_settings=BoardSettings(self.db, "player"))
            self.addCleanup(dialog.close)
            dialog.views.setCurrentWidget(dialog.branches)
            dialog.resize(1200, 800)
            dialog.show()
            self.app.processEvents()
            return dialog.branches

        view = show_branches()
        self.assertLess(view.board.width(), 480)
        height = view.tree.height()
        panes = {s.orientation(): s for s in view.findChildren(QSplitter)}
        panes[Qt.Horizontal].moveSplitter(360, 1)
        panes[Qt.Vertical].moveSplitter(height - 70, 1)
        self.app.processEvents()
        self.assertLess(view.board.width(), 360)
        self.assertEqual(view.board.width(), view.board.height())
        self.assertEqual(view.board.height(), view.board.bar.height())
        self.assertLess(view.tree.height(), height)
        reopened = show_branches()
        self.assertAlmostEqual(reopened.board.width(), view.board.width(), delta=2)
        self.assertAlmostEqual(reopened.tree.height(), view.tree.height(), delta=2)

    def test_branch_zoom_fits_and_keeps_cards_clickable(self):
        dialog = self.open()
        view = dialog.branches
        dialog.views.setCurrentWidget(view)
        dialog.resize(900, 600)
        dialog.show()
        self.app.processEvents()
        tree = view.tree
        buttons = {b.text(): b for b in view.findChildren(QToolButton)}
        root = tree.topLevelItem(0)
        width = tree.visualItemRect(root).width()
        buttons["+"].click()
        self.assertGreater(tree.visualItemRect(root).width(), width)
        buttons["Fit width"].click()
        self.assertEqual(tree.horizontalScrollBar().maximum(), 0)
        buttons["Fit all"].click()
        self.app.processEvents()
        self.assertEqual(tree.verticalScrollBar().maximum(), 0)
        leaf = tree.visualItemRect(root.child(0).child(0).child(1))
        self.assertTrue(tree.viewport().rect().contains(leaf))
        QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=leaf.center())
        self.assertIn("Pressure", view.notes.toPlainText())
        buttons["100%"].click()
        self.assertEqual(tree.visualItemRect(root).width(), width)

    def test_clicking_a_sibling_variation_card_updates_the_review_board(self):
        dialog = self.open()
        dialog.resize(1200, 740)
        dialog.views.setCurrentWidget(dialog.branches)
        dialog.show()
        self.app.processEvents()
        tree = dialog.branches.tree
        root = tree.topLevelItem(0)
        left, right = [tree.visualItemRect(root.child(i)) for i in range(2)]
        self.assertLess(left.right(), right.left())
        QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=right.center())
        self.assertEqual(dialog.branches.fen, self.report["paths"]["Best play"][1]["fen"])

    def test_compare_keeps_the_selected_path_and_note_when_captions_match(self):
        view = self.open().linked
        line = view.lines[0]
        line.setCurrentText("Candidate 1, line 2")
        line.setItemText(line.currentIndex(), "Candidate 1, line 1")
        view.ply.setValue(3)
        self.assertEqual(view.fens[0], self.report["paths"]["Candidate 1, line 2"][3]["fen"])
        self.assertIn("Pressure", view.labels[0].text())

    def test_compare_steps_together_and_holds_shorter_line_at_its_end(self):
        dialog = self.open()
        view = dialog.linked
        dialog.views.setCurrentWidget(view)
        view.lines[0].setCurrentText("Candidate 1, line 2")
        view.lines[1].setCurrentText("Best play")
        for _ in range(3):
            view.next.click()
        self.assertEqual(view.fens[0], self.report["paths"]["Candidate 1, line 2"][3]["fen"])
        self.assertEqual(view.fens[1], self.report["paths"]["Best play"][2]["fen"])
        self.assertIn("End", view.labels[1].text())
        self.assertFalse(view.next.isEnabled())
        view.lines[1].setCurrentText("Original game")
        self.assertEqual(view.fens[1], self.report["paths"]["Original game"][3]["fen"])
        view.previous.click()
        self.assertEqual(view.fens[1], self.report["paths"]["Original game"][2]["fen"])

    def test_failed_analysis_preserves_an_offline_review_with_retry(self):
        attempt = start_session(self.db, [(1, 0)], "Untimed", 0, 0, {"ranked": True})
        save(self.db, attempt, self.answers, 10, "submitted")
        visits = []

        def inspect(dialog):
            self.assertFalse(dialog.retry.isHidden())
            self.assertIn("unavailable", dialog.progress.text().lower())
            self.assertIn("First idea", dialog.overview.notes.toPlainText())
            self.assertIsNone(dialog.report["best"])
            visits.append(dialog)
            if len(visits) == 1:
                dialog.retry.click()
            return dialog.result()

        with patch("ctt64.analysis.review.run_engine", return_value=None) as run, patch.object(Comparison, "exec", inspect):
            compare(None, self.db, attempt)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(len(visits), 2)
        self.assertFalse(self.db.execute("SELECT 1 FROM reports").fetchone())

    def test_delayed_feedback_cannot_launch_analysis_mid_session(self):
        import_pgn(self.db, "1. c4 c5 *", False)
        attempt = start_session(self.db, [(1, 0), (2, 0)], "Untimed", 0, 1)
        save(self.db, attempt, self.answers, 10, "submitted")
        with patch("ctt64.analysis.review.run_engine", side_effect=AssertionError("Analysis launched before feedback")):
            compare(None, self.db, attempt)
