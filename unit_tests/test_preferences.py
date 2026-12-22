import sqlite3
import unittest

from PySide6.QtWidgets import QApplication

from ctt64.ui.home import Home
from ctt64.library import sync
from ctt64.library.sync import import_pgn, initialize


class PreferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_theme_only_database_upgrades_once_without_changing_existing_theme(self):
        self.db.execute("CREATE TABLE player_preferences (player TEXT PRIMARY KEY, dark_mode INTEGER NOT NULL)")
        self.db.execute("INSERT INTO player_preferences VALUES ('alice', 0)")
        initialize(self.db)
        initialize(self.db)
        row = self.db.execute("SELECT dark_mode, strict, branches FROM player_preferences WHERE player='alice'")
        self.assertEqual(row.fetchone(), (0, 0, 0))

    def test_view_updates_keep_other_preferences_and_other_players_intact(self):
        initialize(self.db)
        sync.save_preferences(self.db, "alice", strict=True, dark_mode=False)
        sync.save_preferences(self.db, "bob", branches=True)
        sync.save_preferences(self.db, "alice", branches=True)
        self.assertEqual(sync.player_preferences(self.db, "alice"),
                         dict(dark_mode=False, strict=True, branches=True))
        sync.save_preferences(self.db, "alice", branches=False)
        self.assertFalse(sync.player_preferences(self.db, "alice")["branches"])
        self.assertEqual(sync.player_preferences(self.db, "bob"),
                         dict(dark_mode=True, strict=False, branches=True))

    def test_quick_practice_uses_saved_calculation_preference_after_switch_and_reopen(self):
        initialize(self.db)
        import_pgn(self.db, "1. e4 e5 *", False)
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.strict.setChecked(True)
        home.dark_mode.setChecked(False)
        home.player.setCurrentText("bob")
        self.assertFalse(home.strict.isChecked())
        home.player.setCurrentText("local pgn")
        self.assertTrue(home.strict.isChecked())
        home.close()

        reopened = Home(self.db, ":memory:")
        self.addCleanup(reopened.close)
        reopened.skip.setValue(0)
        self.assertFalse(reopened.dark_mode.isChecked())
        reopened.choose_preset("Quick practice", start=True)
        self.addCleanup(reopened.training.close)
        self.assertTrue(reopened.training.strict)
