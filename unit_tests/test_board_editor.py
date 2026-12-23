import unittest
from dataclasses import replace
from unittest.mock import patch

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QColorDialog, QInputDialog, QMessageBox

from ctt64.ui.board_editor import BoardEditor
from ctt64.ui.board_style import BoardStyle


class BoardEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def test_palette_and_pieces_are_independent_and_preview_immediately(self):
        editor = BoardEditor(BoardStyle(), {})
        self.addCleanup(editor.close)
        changes = []
        editor.changed.connect(changes.append)
        original = editor.preview.grab().toImage()
        editor.theme.setCurrentText("Walnut")
        self.assertEqual(changes[-1], BoardStyle(theme="Walnut"))
        walnut = editor.preview.grab().toImage()
        self.assertNotEqual(original, walnut)
        editor.pieces.setCurrentText("Carved")
        self.assertEqual(changes[-1], BoardStyle(theme="Walnut", pieces="Carved"))
        self.assertNotEqual(walnut, editor.preview.grab().toImage())

    def test_customize_board_and_restore_defaults(self):
        style = BoardStyle(theme="Automatic", pieces="Classic")
        editor = BoardEditor(style, {})
        self.addCleanup(editor.close)
        changes = []
        editor.changed.connect(changes.append)
        editor.advanced.click()
        editor.size_slider.setValue(80)
        editor.coordinates.setCurrentText("Outside")
        for name in ("border", "legal_moves", "last_move", "selection"):
            editor.checks[name].click()
        self.assertEqual(changes[-1], replace(style, size=80, coordinates="Outside", border=True,
                                             legal_moves=True, last_move=False, selection=False))
        editor.reset.click()
        self.assertEqual(changes[-1], BoardStyle())
        self.assertEqual(editor.theme.currentText(), "Ocean")
        self.assertEqual(editor.pieces.currentText(), "Minimal")
        self.assertEqual(editor.size_slider.value(), 95)
        self.assertFalse(editor.checks["legal_moves"].isChecked())

    def test_color_overrides_and_cancel(self):
        editor = BoardEditor(BoardStyle(), {})
        self.addCleanup(editor.close)
        editor.advanced.click()
        with patch.object(QColorDialog, "getColor", side_effect=[QColor("#abc123"), QColor()]) as picker:
            editor.swatches["light"].click()
            editor.swatches["dark"].click()
        self.assertEqual(picker.call_args_list[0].args[0].name(), "#ebf0f4")
        self.assertEqual(picker.call_args_list[1].args[0].name(), "#8aabc2")
        self.assertEqual(editor.board_style, BoardStyle(light="#abc123"))
        editor.theme.setCurrentText("Forest")
        self.assertEqual(editor.board_style, BoardStyle(theme="Forest"))

    def test_saved_theme_reopens_with_its_name_and_can_be_updated(self):
        style = BoardStyle(theme="Walnut", dark="#754939", pieces="Carved")
        editor = BoardEditor(style, {"Weekend": style})
        self.addCleanup(editor.close)
        self.assertEqual(editor.saved.currentText(), "Weekend")
        editor.size_slider.setValue(96)
        with patch.object(QInputDialog, "getText", return_value=("Weekend", True)) as prompt, \
             patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            editor.save.click()
        self.assertEqual(prompt.call_args.kwargs["text"], "Weekend")
        self.assertEqual(editor.themes["Weekend"], replace(style, size=96))

    def test_staging_named_themes_does_not_mutate_saved_preferences(self):
        saved = {"Evening": BoardStyle(theme="Forest", border=True)}
        editor = BoardEditor(BoardStyle(), saved)
        self.addCleanup(editor.close)
        editor.theme.setCurrentText("Walnut")
        editor.pieces.setCurrentText("Carved")
        with patch.object(QInputDialog, "getText", return_value=("  Study  ", True)):
            editor.save.click()
        self.assertEqual(editor.themes["Study"], BoardStyle(theme="Walnut", pieces="Carved"))
        editor.saved.setCurrentText("Evening")
        self.assertEqual(editor.board_style, saved["Evening"])
        editor.checks["legal_moves"].click()
        with patch.object(QInputDialog, "getText", return_value=("Evening", True)), \
             patch.object(QMessageBox, "question", side_effect=[QMessageBox.No, QMessageBox.Yes]):
            editor.save.click()
            self.assertEqual(editor.themes["Evening"], saved["Evening"])
            editor.save.click()
        self.assertTrue(editor.themes["Evening"].legal_moves)
        with patch.object(QMessageBox, "question", side_effect=[QMessageBox.No, QMessageBox.Yes]):
            editor.delete.click()
            self.assertIn("Evening", editor.themes)
            editor.delete.click()
        self.assertEqual(list(editor.themes), ["Study"])
        editor.saved.setCurrentText("Study")
        self.assertEqual(editor.board_style, editor.themes["Study"])
        self.assertEqual(saved, {"Evening": BoardStyle(theme="Forest", border=True)})
