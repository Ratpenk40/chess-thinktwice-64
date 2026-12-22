import sqlite3
import unittest

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox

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

    def test_full_screen_setting_survives_restarts_and_player_changes(self):
        self.db.execute("CREATE TABLE selection (id INTEGER PRIMARY KEY, player TEXT NOT NULL)")
        self.db.execute("INSERT INTO selection VALUES (1, 'alice')")
        initialize(self.db)
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.show()
        self.app.processEvents()
        self.assertEqual(home.name, "alice")
        self.assertFalse(home.isFullScreen())
        controls = {box.text(): box for box in home.sidebar.findChildren(QCheckBox)}
        self.assertIn("Full screen", controls)
        controls["Full screen"].click()
        self.app.processEvents()
        self.assertTrue(home.isFullScreen())
        home.player.setCurrentText("bob")
        self.assertTrue(home.isFullScreen())
        home.close()

        initialize(self.db)
        reopened = Home(self.db, ":memory:")
        self.addCleanup(reopened.close)
        reopened.show()
        self.app.processEvents()
        self.assertEqual(reopened.name, "bob")
        self.assertTrue(reopened.isFullScreen())
        QTest.keyClick(reopened, Qt.Key_F11)
        self.app.processEvents()
        self.assertFalse(reopened.isFullScreen())
        self.assertFalse(reopened.full_screen.isChecked())
        reopened.close()
        last = Home(self.db, ":memory:")
        self.addCleanup(last.close)
        last.show()
        self.assertFalse(last.isFullScreen())

    def test_full_screen_follows_training_navigation_and_f11_updates_home(self):
        from ctt64.library.sessions import start_session
        initialize(self.db)
        import_pgn(self.db, "1. e4 e5 *", False)
        import_pgn(self.db, "1. d4 d5 *", False)
        start_session(self.db, [(1, 0), (2, 0)], "Shared", 7200, 2, {"ranked": True})
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.show()
        home.full_screen.click()
        home.resume.click()
        self.addCleanup(home.training.close)
        self.app.processEvents()
        self.assertTrue(home.training.isFullScreen())
        home.training.go_to(1)
        self.addCleanup(home.training.close)
        self.app.processEvents()
        self.assertTrue(home.training.isFullScreen())
        QTest.keyClick(home.training, Qt.Key_F11)
        self.app.processEvents()
        self.assertFalse(home.training.isFullScreen())
        home.training.close()
        self.assertFalse(home.isFullScreen())
        self.assertFalse(home.full_screen.isChecked())

    def test_light_mode_on_first_launch_and_for_new_players(self):
        initialize(self.db)
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        self.assertFalse(home.dark_mode.isChecked())
        self.assertGreater(home.palette().window().color().lightness(), 128)
        home.dark_mode.setChecked(True)
        sync.save_preferences(self.db, "alice")
        home.player.setCurrentText("alice")
        self.assertFalse(home.dark_mode.isChecked())
        self.assertGreater(home.palette().window().color().lightness(), 128)

    def test_theme_only_database_upgrades_once_without_changing_existing_theme(self):
        self.db.execute("CREATE TABLE player_preferences (player TEXT PRIMARY KEY, dark_mode INTEGER NOT NULL)")
        self.db.execute("INSERT INTO player_preferences VALUES ('alice', 0)")
        initialize(self.db)
        initialize(self.db)
        row = self.db.execute("SELECT dark_mode, strict, branches FROM player_preferences WHERE player='alice'")
        self.assertEqual(row.fetchone(), (0, 0, 0))

    def test_view_updates_keep_other_preferences_and_other_players_intact(self):
        initialize(self.db)
        sync.save_preferences(self.db, "alice", strict=True, dark_mode=True)
        sync.save_preferences(self.db, "bob", branches=True)
        sync.save_preferences(self.db, "alice", branches=True)
        self.assertEqual(sync.player_preferences(self.db, "alice"),
                         dict(dark_mode=True, strict=True, branches=True))
        sync.save_preferences(self.db, "alice", branches=False)
        self.assertFalse(sync.player_preferences(self.db, "alice")["branches"])
        self.assertEqual(sync.player_preferences(self.db, "bob"),
                         dict(dark_mode=False, strict=False, branches=True))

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
