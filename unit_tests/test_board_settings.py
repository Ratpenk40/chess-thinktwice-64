import sqlite3
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QDialog, QToolButton

from ctt64.library.sync import import_pgn, initialize
from ctt64.ui.board_editor import BoardEditor
from ctt64.ui.home import Home
from ctt64.analysis.screen import Screen


class BoardSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)

    def test_settings_preview_cancel_and_switch_player_restore_the_right_board(self):
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.show()
        home.player.setCurrentText("alice")

        def sample():
            self.app.processEvents()
            image = home.sample_board.grab().toImage()
            return image.pixelColor(image.width() * 3 // 16, image.height() * 9 // 16).name()

        self.assertEqual(sample(), "#8aabc2")
        panel = Screen(home)
        self.addCleanup(panel.close)
        tabs = [panel.tabs.tabText(i) for i in range(panel.tabs.count())]
        panel.tabs.setCurrentIndex(tabs.index("Appearance"))
        self.assertTrue(panel.status.isHidden())
        panel.tabs.setCurrentIndex(tabs.index("Position selection"))
        self.assertFalse(panel.status.isHidden())
        panel.tabs.setCurrentIndex(tabs.index("Appearance"))
        editor = panel.findChild(BoardEditor)
        editor.theme.setCurrentText("Forest")
        self.assertEqual(sample(), "#437468")
        panel.reject()
        self.assertEqual(sample(), "#8aabc2")
        panel = Screen(home)
        self.addCleanup(panel.close)
        panel.findChild(BoardEditor).theme.setCurrentText("Forest")
        panel.accept()
        home.dark_mode.click()
        self.assertEqual(sample(), "#437468")
        home.player.setCurrentText("bob")
        self.assertEqual(sample(), "#8aabc2")
        home.player.setCurrentText("alice")
        self.assertEqual(sample(), "#437468")

    def test_quick_editor_reverts_preview_on_cancel_and_saves_on_accept(self):
        from ctt64.ui.board_settings import BoardSettings
        settings = BoardSettings(self.db, "alice")
        changes = []
        settings.changed.connect(lambda style: changes.append(style.theme))

        def choose(dialog):
            editor = dialog.findChild(BoardEditor)
            editor.theme.setCurrentText("Forest")
            editor.themes["Favourite"] = editor.board_style
            self.assertEqual(changes[-1], "Forest")
            return result

        for result in (QDialog.Rejected, QDialog.Accepted):
            with patch.object(QDialog, "exec", choose):
                settings.edit(None)
            saved = BoardSettings(self.db, "alice")
            self.assertEqual(saved.current.theme, "Forest" if result else "Ocean")
            self.assertEqual(changes[-1], saved.current.theme)
            self.assertEqual("Favourite" in saved.themes, bool(result))
        self.assertEqual(BoardSettings(self.db, "bob").current.theme, "Ocean")

    def test_live_training_theme_change_preserves_recording_clock_and_replay(self):
        import_pgn(self.db, "1. e4 e5 2. Nf3 *", False)
        home = Home(self.db, ":memory:")
        self.addCleanup(home.close)
        home.skip.setValue(0)
        home.choose_preset("Quick practice", start=True)
        window = home.training
        self.addCleanup(window.close)
        palette = [b for b in window.findChildren(QToolButton) if b.accessibleName() == "Board appearance"]
        self.assertEqual(len(palette), 1)
        window.board.position.push_san("d4")
        window.record_move("d4")
        fen = window.board.position.fen()
        target = window.recording
        start = window.started
        changes = []

        def choose(dialog):
            dialog.findChild(BoardEditor).pieces.setCurrentText("Carved")
            changes.append(window.board.board_style.pieces)
            return QDialog.Accepted

        with patch.object(QDialog, "exec", choose):
            palette[0].click()
        self.assertEqual(changes, ["Carved"])
        self.assertEqual(window.started, start)
        self.assertTrue(window.timer.isActive())
        self.assertIs(window.recording, target)
        self.assertEqual(window.board.position.fen(), fen)
        self.assertEqual(window.cards[0].move.text(), "d4")
        window.persist("submitted")
        window.history.setCurrentIndex(1)
        self.assertEqual(window.board.position.fen(), window.displayed.fen())
        self.assertFalse(window.board.interactive)
        self.assertTrue(palette[0].isVisible())
