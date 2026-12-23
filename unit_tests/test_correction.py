import json
import sqlite3
import unittest
from unittest.mock import patch

import chess
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox

from ctt64.training.decision import save
from ctt64.analysis.engine import Analysis
from ctt64.analysis.review import Comparison, compare
from ctt64.library.sessions import start_session
from ctt64.library.sync import import_pgn, initialize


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
