import math
import unittest

import chess
from PySide6.QtWidgets import QApplication

from ctt64.analysis.review import Comparison, plot_values


def path(*moves):
    board = chess.Board()
    board.push_san("e4")
    points = [dict(san="Start", score=53, fen=board.fen(), loss=None)]
    for san, score in moves:
        move = board.push_san(san)
        points.append(dict(san=san, score=score, fen=board.fen(), uci=move.uci(), loss=None))
    return points


class PlotTests(unittest.TestCase):
    def test_plot_scores_use_training_perspective_and_leave_gaps(self):
        line = [{"score": s} for s in (53, 22, 12, None, -53, "Black mates in 3", 0)]
        best = [{"score": s} for s in (53, None, 52, 31)]
        evaluation = plot_values("Evaluation", line, best)
        self.assertEqual(evaluation[:3], [0.53, 0.22, 0.12])
        self.assertTrue(math.isnan(evaluation[5]))
        self.assertEqual(evaluation[6], 0)
        delta = plot_values("Delta", line, best)
        self.assertEqual((delta[0], delta[2]), (0, -40))
        self.assertTrue(all(math.isnan(delta[i]) for i in (1, 3, 4, 5, 6)))
        shifts = plot_values("Heatmap", line, best)
        self.assertEqual(shifts[1:3], [-31, -10])
        self.assertTrue(all(math.isnan(shifts[i]) for i in (0, 3, 4, 5, 6)))

    def dialog(self):
        self.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        paths = {
            "Best play": path(("e5", 50), ("Nf3", 52)),
            "Original game": path(("d5", 15), ("exd5", 10)),
            "Line 1": path(("c5", 22), ("Nf3", 12)),
            "Reply 1": path(("c5", 22), ("d4", 3)),
            "Line 2": path(("e5", 50)),
            "Reply 2": path(("e5", 50), ("Nf3", 52)),
        }
        choices = [dict(index=i, final=i == 0, move=move, score=22 if i == 0 else 53,
                        lines=[f"Line {i + 1}"], reply=f"Reply {i + 1}")
                   for i, move in enumerate(("c7c5", "e7e5"))]
        candidates = [dict(move="c5", reason="", lines=[["Nf3", ""]]), dict(move="e5", reason="", lines=[])]
        report = dict(best=53, game_score=15, paths=paths, choices=choices, legal=20,
                      ranking=["e7e5"], actual="d7d5")
        dialog = Comparison(None, dict(version="Test", depth=10), report, candidates)
        self.addCleanup(dialog.close)
        return dialog

    def test_change_plot_with_best_hidden_and_keep_selected_board(self):
        dialog = self.dialog()
        dialog.step(2)
        fen = dialog.fen
        dialog.toggles["Best play"].click()
        dialog.plot_mode.setCurrentText("Delta")
        lines = {line.get_label(): line for line in dialog.axes.lines}
        self.assertNotIn("Best play", lines)
        self.assertEqual(lines["Line 1"].get_ydata()[2], -40)
        dialog.plot_mode.setCurrentText("Heatmap")
        self.assertEqual(dialog.axes.images[0].get_array()[0, 2], -10)
        self.assertEqual(dialog.fen, fen)

    def click(self, dialog, x, y):
        from matplotlib.backend_bases import MouseEvent

        dialog.canvas.draw()
        px, py = dialog.axes.transData.transform((x, 0 if y == "tick" else y))
        if y == "tick":
            py = dialog.axes.bbox.y0 - 12
        event = MouseEvent("button_press_event", dialog.canvas, px, py, button=1)
        dialog.canvas.callbacks.process(event.name, event)

    def test_point_in_a_shared_prefix_and_ticks_follow_the_selected_path(self):
        dialog = self.dialog()
        self.click(dialog, 1, .22)
        self.assertEqual(dialog.fen, dialog.report["paths"]["Line 1"][1]["fen"])
        self.assertIn("Line 1", dialog.location.text())
        self.click(dialog, 1, .22)
        self.assertIn("Reply 1", dialog.location.text())
        self.click(dialog, 2, "tick")
        self.assertEqual(dialog.fen, dialog.report["paths"]["Reply 1"][2]["fen"])
        dialog.plot_mode.setCurrentText("Heatmap")
        self.click(dialog, 2, 3)
        self.assertEqual(dialog.fen, dialog.report["paths"]["Original game"][2]["fen"])

    def test_variation_change_follows_candidate_moves_and_clamps_at_end(self):
        dialog = self.dialog()
        dialog.step(2)
        dialog.selector.setCurrentIndex(1)
        self.assertEqual(dialog.fen, dialog.report["paths"]["Line 2"][1]["fen"])
        self.assertIn("End", dialog.location.text())
        self.assertFalse(dialog.next.isEnabled())
        self.click(dialog, 2, .52)
        self.assertIn("Reply 2", dialog.location.text())
        dialog.selector.setCurrentIndex(0)
        self.assertEqual(dialog.fen, dialog.report["paths"]["Reply 1"][2]["fen"])

    def test_current_move_readout_distinguishes_unavailable_delta_and_mate(self):
        dialog = self.dialog()
        dialog.plot_mode.setCurrentText("Delta")
        dialog.step(2)
        self.assertIn("−40 cp", dialog.readout.text())
        self.assertIn("Nf3", dialog.readout.text())
        dialog.report["paths"]["Line 1"][2]["score"] = "Black mates in 3"
        dialog.plot(0)
        self.assertIn("Black mates in 3", dialog.readout.text())
        self.assertNotIn("−40 cp", dialog.readout.text())
