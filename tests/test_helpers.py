import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BPSS_DIR = Path(__file__).resolve().parent.parent
if str(BPSS_DIR) not in sys.path:
    sys.path.insert(0, str(BPSS_DIR))

import Helpers


class HelpersTests(unittest.TestCase):
    def test_resource_path_uses_application_directory_not_cwd(self):
        old_cwd = os.getcwd()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.chdir(tmp)
                self.assertEqual(
                    Helpers.resource_path("defaults.json"),
                    str(BPSS_DIR / "defaults.json"),
                )
        finally:
            os.chdir(old_cwd)

    def test_resource_path_prefers_meipass_when_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sys, "_MEIPASS", tmp, create=True):
                self.assertEqual(
                    Helpers.resource_path("media/bpss.png"),
                    str(Path(tmp) / "media" / "bpss.png"),
                )

    def test_normalize_ascii_text_passes(self):
        self.assertEqual(Helpers.normalize_ascii_text(None), "")
        self.assertEqual(Helpers.normalize_ascii_text(""), "")
        self.assertEqual(
            Helpers.normalize_ascii_text("Björk – “Jóga”…"),
            'Bjork - "Joga"...',
        )
        self.assertEqual(
            Helpers.normalize_ascii_text("Straße 東京 Москва"),
            "Strasse Dong Jing Moskva",
        )
        self.assertEqual(
            Helpers.normalize_ascii_text("ﬁre Æther naïve Pokémon"),
            "fire AEther naive Pokemon",
        )
        self.assertEqual(
            Helpers.normalize_ascii_text("ＡＢＣ\u3000１２３"),
            "ABC 123",
        )
        self.assertEqual(
            Helpers.normalize_ascii_text("zero\u200bwidth\x00control"),
            "zero width control",
        )
        self.assertEqual(
            Helpers.normalize_ascii_text("emoji 😀 song"),
            "emoji song",
        )
        self.assertEqual(
            Helpers.normalize_ascii_text("  multiple\t\nspaces  "),
            "multiple spaces",
        )
        converted = Helpers.normalize_ascii_text("Björk 東京 😀 “Test”")
        self.assertTrue(all(ord(char) < 128 for char in converted))


if __name__ == "__main__":
    unittest.main()
