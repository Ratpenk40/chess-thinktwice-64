import sqlite3
import unittest

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ctt64.library.sessions import LOCAL_PGN
from ctt64.library.sync import import_pgn, initialize
from ctt64.ui.games import Games


class GameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        import_pgn(self.db, '[Black "Kim"]\n\n1. d4 d5 *', False)
        import_pgn(self.db, '[White "Remy"]\n[Date "2026.03.04"]\n[Result "0-1"]\n'
                   '[Opening "Sicilian"]\n[TimeControl "600+5"]\n\n1. e4 c5 0-1', True)
        import_pgn(self.db, '[Black "Kim"]\n[Date "2026.02.15"]\n\n1. e4 c5 0-1', False)
        import_pgn(self.db, '[Black "Sam"]\n\n1. e4 e5 *', False)
        self.db.execute("UPDATE games SET player='other' WHERE opponent='Sam'")
        self.dialog = Games(None, self.db, LOCAL_PGN)
        self.addCleanup(self.dialog.close)
        self.model = self.dialog.table.model()

    def cell(self, row, column):
        return self.model.index(row, column).data()

    def test_search_and_sort_work_together(self):
        self.dialog.table.sortByColumn(0, Qt.AscendingOrder)
        self.assertEqual(self.cell(0, 0), "Undated")
        self.dialog.search.setText("kIM")
        self.assertEqual(self.model.rowCount(), 2)
        self.assertEqual(self.cell(1, 0), "2026-02-15")
        self.dialog.search.setText(" sicil ")
        self.assertEqual(self.model.rowCount(), 1)
        self.assertEqual(self.cell(0, 1), "Remy")
        self.dialog.search.setText("No match")
        self.assertEqual(self.model.rowCount(), 0)
        self.dialog.search.clear()
        self.assertEqual(self.model.rowCount(), 3)

    def test_bulk_exclude_and_restore_selected_games_from_filtered_table(self):
        dialog = self.dialog
        self.assertFalse(dialog.exclude.isEnabled())
        dialog.search.setText("Kim")
        dialog.table.selectAll()
        dialog.exclude.click()
        self.assertEqual([self.cell(i, 6) for i in range(2)], ["Excluded", "Excluded"])
        self.assertEqual(self.db.execute("SELECT id FROM games WHERE excluded ORDER BY id").fetchall(),
                         [(1,), (3,)])
        dialog.search.clear()
        dialog.status.setCurrentText("Excluded")
        self.assertEqual(self.model.rowCount(), 2)
        dialog.table.selectRow(0)
        self.assertFalse(dialog.exclude.isEnabled())
        self.assertTrue(dialog.restore.isEnabled())
        dialog.restore.click()
        self.assertEqual(self.model.rowCount(), 1)
        self.assertEqual(self.cell(0, 0), "Undated")
        dialog.status.setCurrentText("Included")
        self.assertEqual(self.model.rowCount(), 2)
        self.assertEqual(self.db.execute("SELECT id FROM games WHERE excluded").fetchall(), [(1,)])

    def test_empty_registry_explains_what_to_do_on_small_screens(self):
        registry = Games(None, self.db, "new")
        self.addCleanup(registry.close)
        registry.resize(620, 400)
        registry.show()
        self.app.processEvents()
        self.assertEqual(registry.model.rowCount(), 0)
        self.assertIn("Sync", registry.count.text())
        self.assertFalse(registry.exclude.isEnabled())
        corner = registry.restore.mapTo(registry, registry.restore.rect().bottomRight())
        self.assertTrue(registry.rect().contains(corner))

    def test_movetext_result_replaces_unknown_result_header(self):
        import_pgn(self.db, '[Result "*"]\n[Black "Taylor"]\n\n1. e4 e5 1/2-1/2', False)
        registry = Games(None, self.db, LOCAL_PGN)
        self.addCleanup(registry.close)
        registry.search.setText("Taylor")
        self.assertEqual(registry.model.index(0, 3).data(), "Draw")

    def test_active_player_games_newest_first_with_results_from_own_side(self):
        self.assertEqual(self.model.rowCount(), 3)
        self.assertEqual([self.cell(0, i) for i in range(7)],
                         ["2026-03-04", "Remy", "Black", "Win", "Sicilian", "600+5", "Included"])
        self.assertEqual(self.cell(1, 3), "Loss")
        self.assertEqual(self.cell(2, 0), "Undated")
        self.assertEqual(self.cell(2, 3), "—")
