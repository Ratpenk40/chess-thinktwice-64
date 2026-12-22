import json
import sqlite3
import unittest

from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from ctt64.library.sessions import start_session
from ctt64.library.sync import import_pgn, initialize
from ctt64.training.decision import save
from ctt64.ui.home import Home


class ProgressTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        self.home = Home(self.db, ":memory:")
        self.addCleanup(self.home.close)
        self.home.show()

    def session(self, day, loss, game=1):
        attempt = start_session(self.db, [(game, 0)], "Untimed", 0, 0, {"ranked": True})
        self.db.execute("UPDATE sessions SET started=? WHERE id=(SELECT session_id FROM attempts WHERE id=?)",
                        (day, attempt))
        answer = dict(move="d4", final=True, lines=[], reason="")
        save(self.db, attempt, [answer], 75, "submitted")
        if loss is not None:
            report = dict(best=40, game_score=40, legal=20, ranking=["e2e4", "d2d4"],
                          choices=[dict(answer, move="d2d4", score=40 - loss)])
            profile = dict(version="Testfish", depth=14, lines=2)
            with self.db:
                self.db.execute("INSERT INTO reports(attempt, profile, data, complete) VALUES (?,?,?,1)",
                                (attempt, json.dumps(profile), json.dumps(report)))

    def test_statistics_page_explains_empty_history(self):
        buttons = {b.text(): b for b in self.home.sidebar.findChildren(QPushButton)}
        self.assertIn("Statistics", buttons)
        buttons["Statistics"].click()
        self.assertEqual(self.home.heading.text(), "Statistics")
        self.assertFalse(self.home.dates_box.isVisible())
        self.assertTrue(any("Finish a session" in label.text() for label in
                            self.home.findChildren(QLabel) if label.isVisible()))

    def test_breakdowns_keep_unknown_times_and_first_encounters_distinct(self):
        from ctt64.ui.progress import breakdowns
        rows = [dict(seconds=t, prior=i, date=None) for i, t in enumerate([None, 0, 59.9, 60, 300, 900])]
        times = breakdowns(rows, "seconds")
        self.assertEqual([len(group) for group in times.values()], [2, 1, 1, 1, 1])
        self.assertEqual(times["Unknown"], rows[:1])
        self.assertEqual(breakdowns(rows, "prior")["First encounter"], rows[:1])
        self.assertEqual(breakdowns(rows, "date"), {"Undated": rows})

    def test_home_shows_measured_loss_separately_from_pending_analysis(self):
        self.session("2026-02-01", 70)
        self.session("2026-02-02", 20)
        self.session("2026-02-03", None)
        self.home.update_attempt()
        text = " ".join(label.text() for label in self.home.findChildren(QLabel) if label.isVisible())
        self.assertIn("45.0 cp", text)
        self.assertIn("2 measured", text)
        self.assertIn("1 pending", text)
        self.home.player.setCurrentText("other")
        self.assertFalse(self.home.progress.isVisible())

    def test_session_day_table_preserves_pending_and_undated_rows(self):
        self.session("2026-02-01", 70)
        self.session("2026-02-01", 30)
        self.session("2026-02-02", None)
        self.session(None, 10)
        self.home.update_attempt()
        self.home.navigation.button(self.home.STATISTICS).click()
        stats = self.home.statistics
        self.assertTrue(stats.isVisible())
        def column(i):
            return [stats.table.item(row, i).text() for row in range(stats.table.rowCount())]
        self.assertEqual(column(0), ["All", "2026-02-01", "2026-02-02", "Undated"])
        self.assertEqual(column(1), ["36.7 cp", "50.0 cp", "—", "10.0 cp"])
        self.assertEqual(column(2), ["3", "2", "0", "1"])
        self.home.player.setCurrentText("other")
        self.assertFalse(stats.isVisible())
        self.assertTrue(self.home.empty_stats.isVisible())

    def test_rates_show_their_own_denominators_for_each_breakdown(self):
        self.session("2026-02-01", 45)
        self.session("2026-02-02", None)
        self.home.update_attempt()
        self.home.navigation.button(self.home.STATISTICS).click()
        page = self.home.statistics
        page.group.setCurrentText("Prior encounters")
        page.metric.setCurrentText("Top 1")
        self.assertEqual(page.table.item(1, 0).text(), "First encounter")
        self.assertEqual(page.table.item(1, 1).text(), "0%")
        self.assertEqual(page.table.item(1, 2).text(), "0/1")
        self.assertEqual(page.table.item(2, 1).text(), "—")
        page.metric.setCurrentText("Top 3")
        self.assertEqual(page.table.item(0, 2).text(), "0/0")
        page.metric.setCurrentText("Mean thinking time")
        self.assertEqual(page.table.item(0, 1).text(), "01:15")
        self.assertEqual(page.table.item(0, 2).text(), "2")

    def test_phase_selection_changes_the_trend_without_dropping_unknowns(self):
        import_pgn(self.db, "1. c4 e5 *", False)
        self.db.execute("UPDATE positions SET phase='Endgame' WHERE game_id=2")
        for day, loss in enumerate([80, 15, None, 10], 1):
            self.session(f"2026-03-0{day}", loss, 2)
            self.session(f"2026-03-0{day}", 40)
        self.home.update_attempt()
        self.home.navigation.button(self.home.STATISTICS).click()
        page = self.home.statistics
        page.group.setCurrentText("Phase")
        page.table.selectRow(1)
        self.assertIn("Endgame", page.headline.text())
        self.assertIn("1 pending", page.counts.text())
        self.assertEqual(page.trend.values, [80, 15, None, 10])
        page.metric.setCurrentText("Change from game")
        self.assertEqual(page.trend.values, [-80, -15, None, -10])

    def test_selecting_a_trend_point_opens_the_correct_day(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.session("2026-02-01", 70)
        self.session("2026-02-02", 20)
        self.home.update_attempt()
        self.home.navigation.button(self.home.STATISTICS).click()
        page = self.home.statistics
        self.app.processEvents()
        QTest.mouseClick(page.trend, Qt.LeftButton, pos=page.trend.points[1].toPoint())
        self.assertEqual(page.table.currentRow(), 2)
        self.assertIn("20.0 cp", page.headline.text())

    def test_pending_only_results_explain_how_to_get_engine_feedback(self):
        self.session("2026-02-01", None)
        self.home.update_attempt()
        self.home.navigation.button(self.home.STATISTICS).click()
        page = self.home.statistics
        self.assertIn("History", page.counts.text())
        self.assertIn("Compare with Stockfish", page.counts.text())
        page.metric.setCurrentText("Mean thinking time")
        self.assertNotIn("Compare with Stockfish", page.counts.text())

    def test_completed_background_report_is_picked_up_when_stats_open(self):
        self.session("2026-01-14", 37)
        self.db.execute("UPDATE reports SET complete=0")
        self.home.update_attempt()
        self.assertIn("1 pending", self.home.progress.text())
        self.db.execute("UPDATE reports SET complete=1")
        self.home.navigation.button(self.home.STATISTICS).click()
        self.assertIn("37.0 cp", self.home.statistics.headline.text())
        self.home.navigation.button(self.home.HOME).click()
        self.assertIn("37.0 cp", self.home.progress.text())
