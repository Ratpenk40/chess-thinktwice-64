import unittest

from ctt64.analysis.metrics import decision_metrics


class RankingTests(unittest.TestCase):
    def test_considered_the_best_move_but_selected_a_weaker_one(self):
        choices = [
            dict(move="h2h4", score=22, final=True, lines=[]),
            dict(move="a2a3", score=31, final=False, lines=[]),
            dict(move="g2g4", score=53, final=False, lines=[]),
        ]
        report = dict(best=53, game_score=18, ranking=["g2g4", "a2a3"], legal=20, choices=choices)
        result = decision_metrics(report)
        self.assertEqual(result["candidate_count"], 3)
        self.assertIs(result["considered"], True)
        self.assertIs(result["selected_best"], False)
        self.assertEqual(result["generation_loss"], 0)
        self.assertEqual(result["ranking_loss"], 31)
        self.assertEqual(result["loss"], 31)
        self.assertIsNone(result[3])

    def test_mate_or_pending_alternative_prevents_numeric_comparison_only(self):
        for score in ("White mates in 3", None):
            choices = [
                dict(move="e2e4", score=10, final=True, lines=[]),
                dict(move="g2g4", score=score, final=False, lines=[]),
            ]
            report = dict(best=score, game_score=-5, ranking=["g2g4"], legal=20, choices=choices)
            result = decision_metrics(report)
            self.assertIs(result["considered"], True)
            self.assertIsNone(result["selected_best"])
            self.assertIsNone(result["generation_loss"])
            self.assertIsNone(result["ranking_loss"])
            self.assertEqual(result["change"], 15)

    def test_no_engine_ranking_still_allows_tied_candidates_and_legacy_final(self):
        choices = [
            dict(move="h2h4", score=-20, final=False, lines=[]),
            dict(move="a2a3", score=-5, final=False, lines=[]),
            dict(move="g2g4", score=-5, final=True, lines=[]),
        ]
        report = dict(best=None, game_score=0, ranking=[], legal=20, choices=choices)
        result = decision_metrics(report)
        self.assertIsNone(result["considered"])
        self.assertIs(result["selected_best"], True)
        self.assertIsNone(result["generation_loss"])
        self.assertEqual(result["ranking_loss"], 0)
        self.assertEqual(result["change"], -5)

    def test_repeated_candidate_counts_once_without_masking_a_missing_score(self):
        choices = [
            dict(move="d2d4", score=None, final=False, lines=[]),
            dict(move="d2d4", score=25, final=True, lines=[]),
        ]
        report = dict(best=55, game_score=0, ranking=["e2e4"], legal=20, choices=choices)
        result = decision_metrics(report)
        self.assertEqual(result["candidate_count"], 1)
        self.assertIs(result["considered"], False)
        self.assertIsNone(result["selected_best"])
        self.assertIsNone(result["generation_loss"])
        self.assertIsNone(result["ranking_loss"])
        choices[0]["score"] = 25
        result = decision_metrics(report)
        self.assertIs(result["selected_best"], True)
        self.assertEqual(result["generation_loss"], 30)
        self.assertEqual(result["ranking_loss"], 0)
