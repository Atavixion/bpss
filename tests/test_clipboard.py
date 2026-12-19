import os
import sys
import unittest
from unittest import mock

if "QT_QPA_PLATFORM" not in os.environ:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QClipboard
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLineEdit

BPSS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BPSS_DIR not in sys.path:
    sys.path.insert(0, BPSS_DIR)

import Clipboard
from Clipboard import ClipboardPasteFilter, clipboard_text, install_clipboard_paste_filter
from dialogs.ImportSong import ImportSongDialog, SongMetadataDialog


class ClipboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_clipboard_text_falls_back_to_selection_and_flattens_lines(self):
        class FakeClipboard:
            def __init__(self):
                self.modes = []

            def text(self, mode):
                self.modes.append(mode)
                if mode == QClipboard.Selection:
                    return "https://music.youtube.com/watch?v=abc\n"
                return ""

        class FakeApp:
            def __init__(self):
                self.clipboard_obj = FakeClipboard()

            def clipboard(self):
                return self.clipboard_obj

        fake_app = FakeApp()
        with mock.patch.object(Clipboard.QApplication, "instance", return_value=fake_app):
            self.assertEqual(clipboard_text(), "https://music.youtube.com/watch?v=abc")
        self.assertEqual(
            fake_app.clipboard_obj.modes,
            [QClipboard.Clipboard, QClipboard.Selection],
        )

    def test_paste_filter_handles_line_edit_paste_from_startup(self):
        install_clipboard_paste_filter()
        self.app.clipboard().setText("https://www.youtube.com/watch?v=abc123\n")
        edit = QLineEdit()
        edit.show()
        edit.setFocus()
        self.app.processEvents()
        try:
            QTest.keyClick(edit, Qt.Key_V, Qt.ControlModifier)
            self.assertEqual(edit.text(), "https://www.youtube.com/watch?v=abc123")
        finally:
            edit.close()

    def test_import_dialog_focuses_and_pastes_immediately(self):
        dialog = ImportSongDialog()
        dialog.show()
        self.app.processEvents()
        try:
            self.assertIs(dialog.focusWidget(), dialog.input)
            self.app.clipboard().setText("https://music.youtube.com/watch?v=xyz")
            QTest.keyClick(dialog.input, Qt.Key_V, Qt.ControlModifier)
            self.assertEqual(dialog.value(), "https://music.youtube.com/watch?v=xyz")
        finally:
            dialog.close()

    def test_metadata_dialog_paste_works(self):
        dialog = SongMetadataDialog({"title": "", "album": "", "artist": ""})
        dialog.show()
        self.app.processEvents()
        try:
            active = dialog.focusWidget()
            self.assertTrue(isinstance(active, QLineEdit))
            self.app.clipboard().setText("Pasted Title")
            QTest.keyClick(active, Qt.Key_V, Qt.ControlModifier)
            self.assertEqual(active.text(), "Pasted Title")
        finally:
            dialog.close()

    def test_install_filter_is_idempotent_and_initializes_clipboard(self):
        filter_obj = install_clipboard_paste_filter()
        second = install_clipboard_paste_filter()
        self.assertIs(filter_obj, second)
        self.assertIsInstance(filter_obj, ClipboardPasteFilter)


if __name__ == "__main__":
    unittest.main()
