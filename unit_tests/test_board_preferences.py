import sqlite3
import unittest

from ctt64.library import sync


class BoardPreferenceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_player_keeps_board_and_named_themes_when_other_preferences_change(self):
        sync.initialize(self.db)
        sync.save_preferences(self.db, "alice", dark_mode=True, strict=True)
        walnut = dict(theme="Walnut", pieces="Carved", size=85, legal_moves=True)
        mint = dict(theme="Forest", light="#ccffee", border=True)
        themes = {"Walnut study": walnut, "Mint": mint}
        sync.save_board_preferences(self.db, "alice", walnut, themes)
        sync.save_preferences(self.db, "alice", branches=True)
        sync.initialize(self.db)
        self.assertEqual(sync.board_preferences(self.db, "alice"), (walnut, themes))
        self.assertEqual(sync.player_preferences(self.db, "alice"),
                         dict(dark_mode=True, strict=True, branches=True))
        self.assertEqual(sync.board_preferences(self.db, "bob"), ({}, {}))

        sync.save_board_preferences(self.db, "bob", mint, themes)
        sync.save_board_preferences(self.db, "alice", mint, {"Mint": mint})
        self.assertEqual(sync.board_preferences(self.db, "bob"), (mint, themes))
        self.assertEqual(sync.board_preferences(self.db, "alice"), (mint, {"Mint": mint}))

    def test_upgrade_preserves_legacy_boards_once_even_without_saved_player_preferences(self):
        sync.initialize(self.db)
        sync.import_pgn(self.db, "1. e4 e5 *", False)
        self.db.execute("DROP TABLE player_preferences")
        self.db.execute("CREATE TABLE player_preferences (player TEXT PRIMARY KEY, dark_mode INTEGER NOT NULL)")
        self.db.execute("INSERT INTO player_preferences VALUES ('alice', 1)")
        sync.initialize(self.db)
        classic = dict(theme="Automatic", pieces="Classic", size=100)
        self.assertEqual(sync.board_preferences(self.db, "alice"), (classic, {}))
        self.assertTrue(sync.player_preferences(self.db, "alice")["dark_mode"])
        self.assertEqual(sync.board_preferences(self.db, "local pgn"), (classic, {}))

        sync.save_preferences(self.db, "new")
        sync.save_board_preferences(self.db, "alice", {"theme": "Slate"}, {})
        sync.initialize(self.db)
        self.assertEqual(sync.board_preferences(self.db, "new"), ({}, {}))
        self.assertEqual(sync.board_preferences(self.db, "alice"), ({"theme": "Slate"}, {}))
