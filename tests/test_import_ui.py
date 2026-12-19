import hashlib
import json
import os
import sys
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest import mock

if "QT_QPA_PLATFORM" not in os.environ:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog
from mutagen.id3 import TALB, TIT2, TPE1
from mutagen.wave import WAVE

BPSS_DIR = Path(__file__).resolve().parent.parent
if str(BPSS_DIR) not in sys.path:
    sys.path.insert(0, str(BPSS_DIR))

import BPSS
import Processing
from dialogs.ImportSong import SongMetadataDialog


def make_tagged_wav(path):
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(44100)
        handle.writeframes(b"\x00\x00" * 100)
    audio = WAVE(str(path))
    audio.add_tags()
    audio.tags.add(TIT2(encoding=3, text="File Title"))
    audio.tags.add(TALB(encoding=3, text="File Album"))
    audio.tags.add(TPE1(encoding=3, text="File Artist"))
    audio.save()


class ImportSongUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _make_window_env(self, base, row_count=2):
        cfg, data, cache, game = base / "cfg", base / "data", base / "cache", base / "game"
        for path in (cfg, data, cache, game):
            path.mkdir(parents=True, exist_ok=True)
        settings = {
            "game": str(game),
            "audio": str(base / "sx.exe"),
            "yap": str(base / "YAP"),
            "actions": True,
            "warn": True,
            "mod": False,
            "match": True,
            "normalize": True,
        }
        (cfg / "settings.json").write_text(json.dumps(settings), encoding="utf-8")

        defaults = json.loads((BPSS_DIR / "defaults.json").read_text(encoding="utf-8"))
        keys = list(defaults.keys())[:row_count]
        ptrs = {
            key: {
                "strings": dict(defaults[key]["defaults"]),
                "source": "",
                "ptrs": {"title": [], "album": [], "artist": []},
            }
            for key in keys
        }
        key_hash = hashlib.sha256(
            os.path.normpath(os.path.abspath(str(game))).encode()
        ).hexdigest()[:8]
        (data / f"{key_hash}.json").write_text(json.dumps(ptrs), encoding="utf-8")

        env = {
            "BPSS_CONFIG_DIR": str(cfg),
            "BPSS_DATA_DIR": str(data),
            "BPSS_CACHE_DIR": str(cache),
            "BPSS_WINEPREFIX": str(base / "prefix"),
        }
        return env, defaults, keys

    def _close_window(self, window):
        window.changes = False
        window.close()
        window.deleteLater()
        self.app.processEvents()

    def test_confirmed_replacement_updates_selected_row_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            wav = base / "Imported Song.wav"
            make_tagged_wav(wav)

            captured = {}

            class FakeMetadataDialog:
                def __init__(self, metadata, source_path="", parent=None):
                    captured["metadata"] = dict(metadata)
                    captured["source"] = source_path
                    self._metadata = dict(metadata)

                def exec_(self):
                    return QDialog.Accepted

                def metadata(self):
                    return dict(self._metadata)

            with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
                BPSS.ImportSongDialog, "exec_", return_value=QDialog.Accepted
            ), mock.patch.object(
                BPSS.ImportSongDialog, "value", return_value=str(wav)
            ), mock.patch.object(BPSS, "SongMetadataDialog", FakeMetadataDialog):
                window = BPSS.SoundtrackViewer()
                try:
                    self.assertEqual(window.table.rowCount(), 2)
                    window.table.setCurrentCell(1, 1)
                    self.assertEqual(window.table.currentRow(), 1)
                    window.changes = False

                    window.replace_song_from_source()

                    self.assertEqual(
                        captured["metadata"],
                        {"title": "File Title", "album": "File Album", "artist": "File Artist"},
                    )
                    self.assertEqual(window.table.item(1, 1).text(), "File Title")
                    self.assertEqual(window.table.item(1, 2).text(), "File Album")
                    self.assertEqual(window.table.item(1, 3).text(), "File Artist")
                    self.assertEqual(window.table.cellWidget(1, 5).text(), str(wav.resolve()))
                    self.assertEqual(
                        window.table.item(0, 1).text(),
                        defaults[keys[0]]["defaults"]["title"],
                    )
                    self.assertEqual(window.table.cellWidget(0, 5).text(), "")
                    self.assertTrue(window.changes)
                    self.assertIn("*", window.windowTitle())
                finally:
                    self._close_window(window)

    def test_metadata_dialog_normalizes_display_and_confirmation(self):
        dialog = SongMetadataDialog(
            {"title": "Björk – “Jóga”", "album": "", "artist": "東京"}
        )
        self.assertEqual(dialog.inputs["title"].text(), 'Bjork - "Joga"')
        self.assertEqual(dialog.inputs["artist"].text(), "Dong Jing")
        self.assertIn("missing", dialog.labels["album"].text())
        self.assertFalse(dialog.buttons.button(dialog.buttons.Ok).isEnabled())

        dialog.inputs["album"].setText("😀")
        self.assertFalse(dialog.buttons.button(dialog.buttons.Ok).isEnabled())

        dialog.inputs["album"].setText("Café Straße")
        self.assertTrue(dialog.buttons.button(dialog.buttons.Ok).isEnabled())
        dialog.accept()
        self.assertEqual(dialog.result(), QDialog.Accepted)
        self.assertEqual(dialog.inputs["album"].text(), "Cafe Strasse")
        self.assertEqual(
            dialog.metadata(),
            {"title": 'Bjork - "Joga"', "album": "Cafe Strasse", "artist": "Dong Jing"},
        )

    def test_table_edit_and_save_output_normalize_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            with mock.patch.dict(os.environ, env, clear=False):
                window = BPSS.SoundtrackViewer()
                try:
                    window.changes = False
                    item = window.table.item(1, 1)
                    item.setText("Björk – “Jóga”…")
                    self.assertEqual(item.text(), 'Bjork - "Joga"...')
                    self.assertTrue(window.changes)

                    window.changes = False
                    item.setText('Björk - "Joga"...')
                    self.assertEqual(item.text(), 'Bjork - "Joga"...')
                    self.assertFalse(window.changes)

                    row_data = window.get_table_row(0)
                    strings = dict(row_data["strings"])
                    strings.update({"title": "東京", "album": "Café", "artist": "Straße"})
                    window.set_table_row(0, {"strings": strings, "source": ""})
                    self.assertEqual(window.table.item(0, 1).text(), "Dong Jing")
                    self.assertEqual(window.table.item(0, 2).text(), "Cafe")
                    self.assertEqual(window.table.item(0, 3).text(), "Strasse")

                    window.table.blockSignals(True)
                    window.table.item(1, 1).setText("Björk")
                    window.table.item(1, 2).setText("Café Deluxe")
                    window.table.item(1, 3).setText("東京")
                    window.table.blockSignals(False)

                    target = base / "normalized.soundtrack"
                    self.assertTrue(window.write_file(target_file=str(target)))
                    saved = json.loads(target.read_text(encoding="utf-8"))
                    entry = saved[keys[1]]
                    self.assertEqual(entry["strings"]["title"], "Bjork")
                    self.assertEqual(entry["strings"]["album"], "Cafe Deluxe")
                    self.assertEqual(entry["strings"]["artist"], "Dong Jing")
                    for field in ("title", "album", "artist"):
                        self.assertTrue(entry["strings"][field].isascii())
                finally:
                    self._close_window(window)

    def test_export_all_custom_songs_warns_when_none_or_delegates(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            with mock.patch.dict(os.environ, env, clear=False):
                window = BPSS.SoundtrackViewer()
                try:
                    self.assertFalse(window.has_custom_songs())
                    with mock.patch.object(BPSS.QMessageBox, "information") as information, mock.patch.object(
                        window, "export_file"
                    ) as export_file:
                        window.export_all_custom_songs()
                    self.assertTrue(information.called)
                    self.assertFalse(export_file.called)

                    window.table.item(0, 1).setText("Custom Song")
                    self.assertTrue(window.has_custom_songs())
                    with mock.patch.object(BPSS.QMessageBox, "information") as information, mock.patch.object(
                        window, "export_file"
                    ) as export_file:
                        window.export_all_custom_songs()
                    self.assertTrue(export_file.called)
                    self.assertFalse(information.called)
                finally:
                    self._close_window(window)

    def test_combined_export_includes_custom_rows_audio_and_duplicate_names(self):
        class DummyProgress:
            def __init__(self, *args, **kwargs):
                pass

            def show(self):
                pass

            def set_progress(self, *args):
                pass

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            local_source = base / "local" / "song.wav"
            imported_source = base / "data" / "imports" / "song.wav"
            local_source.parent.mkdir(parents=True)
            imported_source.parent.mkdir(parents=True)
            local_source.write_bytes(b"local-audio")
            imported_source.write_bytes(b"imported-audio")

            with mock.patch.dict(os.environ, env, clear=False):
                window = BPSS.SoundtrackViewer()
                try:
                    row0 = window.get_table_row(0)
                    strings0 = dict(row0["strings"])
                    strings0.update({"title": "Local Song", "album": "Local Album", "artist": "Local Artist"})
                    window.set_table_row(0, {"strings": strings0, "source": str(local_source)})
                    row1 = window.get_table_row(1)
                    strings1 = dict(row1["strings"])
                    strings1.update({"title": "Imported Song", "album": "Import Album", "artist": "Import Artist"})
                    window.set_table_row(1, {"strings": strings1, "source": str(imported_source)})

                    soundtrack_path = base / "CustomMix.soundtrack"
                    zip_path = base / "CustomMix.zip"
                    self.assertTrue(window.write_file(export=True, target_file=str(soundtrack_path)))
                    manifest = json.loads(soundtrack_path.read_text(encoding="utf-8"))
                    self.assertEqual(set(manifest), set(keys))
                    self.assertEqual(manifest[keys[0]]["zip"], "soundtracks/CustomMix/song.wav")
                    self.assertEqual(manifest[keys[1]]["zip"], "soundtracks/CustomMix/song (2).wav")
                    Processing.export_files(window.settings, str(soundtrack_path), str(zip_path))

                    with zipfile.ZipFile(zip_path) as archive:
                        self.assertEqual(
                            set(archive.namelist()),
                            {"CustomMix.soundtrack", "song.wav", "song (2).wav"},
                        )
                        self.assertEqual(archive.read("song.wav"), b"local-audio")
                        self.assertEqual(archive.read("song (2).wav"), b"imported-audio")

                    window.changes = False
                    with mock.patch.object(
                        BPSS.QFileDialog,
                        "getOpenFileName",
                        return_value=(str(zip_path), "Zip Files (*.zip)"),
                    ), mock.patch.object(BPSS, "ProgressWidget", DummyProgress):
                        window.open_file()

                    self.assertEqual(window.table.item(0, 1).text(), "Local Song")
                    self.assertEqual(window.table.item(1, 1).text(), "Imported Song")
                    extracted0 = Path(window.table.cellWidget(0, 5).text())
                    extracted1 = Path(window.table.cellWidget(1, 5).text())
                    self.assertEqual(extracted0.name, "song.wav")
                    self.assertEqual(extracted1.name, "song (2).wav")
                    self.assertEqual(extracted0.read_bytes(), b"local-audio")
                    self.assertEqual(extracted1.read_bytes(), b"imported-audio")
                finally:
                    self._close_window(window)

    def test_table_clipboard_paste_updates_selected_cell(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            with mock.patch.dict(os.environ, env, clear=False):
                window = BPSS.SoundtrackViewer()
                try:
                    window.changes = False
                    window.table.setCurrentCell(1, 1)
                    self.app.clipboard().setText("Björk – “Jóga”…\n")
                    QTest.keyClick(window.table, Qt.Key_V, Qt.ControlModifier)
                    self.assertEqual(window.table.item(1, 1).text(), 'Bjork - "Joga"...')
                    self.assertTrue(window.changes)
                finally:
                    self._close_window(window)

    def test_reopening_restores_source_path_from_pointer_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            imported = base / "data" / "imports" / "song.wav"
            imported.parent.mkdir(parents=True, exist_ok=True)
            imported.write_bytes(b"audio")
            pointer_file = next((base / "data").glob("*.json"))
            ptrs = json.loads(pointer_file.read_text(encoding="utf-8"))
            strings = dict(defaults[keys[0]]["defaults"])
            strings["title"] = "Applied Title"
            st = {keys[0]: {"strings": strings, "source": str(imported)}}
            Processing.update_pointer_cache_after_apply(
                {"game": str(base / "game")}, str(pointer_file), ptrs, st
            )

            with mock.patch.dict(os.environ, env, clear=False):
                window = BPSS.SoundtrackViewer()
                try:
                    self.assertEqual(window.table.item(0, 1).text(), "Applied Title")
                    self.assertEqual(window.table.cellWidget(0, 5).text(), str(imported))
                finally:
                    self._close_window(window)

    def test_empty_pointer_cache_rows_fall_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            pointer_file = next((base / "data").glob("*.json"))
            ptrs = json.loads(pointer_file.read_text(encoding="utf-8"))
            for key in keys:
                ptrs[key] = {}
            pointer_file.write_text(json.dumps(ptrs), encoding="utf-8")

            with mock.patch.dict(os.environ, env, clear=False):
                window = BPSS.SoundtrackViewer()
                try:
                    for row_index, key in enumerate(keys):
                        default = defaults[key]["defaults"]
                        self.assertEqual(window.table.item(row_index, 1).text(), default["title"])
                        self.assertEqual(window.table.item(row_index, 2).text(), default["album"])
                        self.assertEqual(window.table.item(row_index, 3).text(), default["artist"])
                        self.assertEqual(window.get_cell_text(row_index, 4), default["stream"])
                        self.assertEqual(window.table.cellWidget(row_index, 5).text(), "")
                    self.assertFalse(window.has_custom_songs())
                    output = base / "blank.soundtrack"
                    self.assertTrue(window.write_file(target_file=str(output)))
                    self.assertEqual(json.loads(output.read_text(encoding="utf-8")), {})
                finally:
                    self._close_window(window)

    def test_restore_downloaded_songs_ignores_non_source_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            imported = base / "data" / "imports" / "song.wav"
            imported.parent.mkdir(parents=True, exist_ok=True)
            imported.write_bytes(b"audio")
            backup = base / "Restore.soundtrack"
            backup.write_text(
                json.dumps(
                    {
                        keys[0]: {
                            "strings": {
                                "title": "Restore Title",
                                "album": "Restore Album",
                                "artist": "Restore Artist",
                                "stream": "WrongStream",
                            },
                            "source": str(imported),
                        },
                        keys[1]: {
                            "strings": {
                                "title": "Should Not Be Loaded",
                                "album": "",
                                "artist": "",
                                "stream": "",
                            },
                            "source": "",
                        },
                    }
                ),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, env, clear=False):
                window = BPSS.SoundtrackViewer()
                try:
                    window.changes = False
                    with mock.patch.object(
                        BPSS.QFileDialog,
                        "getOpenFileName",
                        return_value=(str(backup), "Soundtrack Files (*.soundtrack)"),
                    ), mock.patch.object(window, "confirm_action", return_value=True), mock.patch.object(
                        BPSS.QMessageBox, "information"
                    ) as info:
                        window.restore_downloaded_songs()

                    self.assertTrue(info.called)
                    self.assertEqual(window.table.item(0, 1).text(), "Restore Title")
                    self.assertEqual(window.table.item(0, 2).text(), "Restore Album")
                    self.assertEqual(window.table.item(0, 3).text(), "Restore Artist")
                    self.assertEqual(window.table.cellWidget(0, 5).text(), str(imported))
                    self.assertEqual(
                        window.get_cell_text(0, 4),
                        defaults[keys[0]]["defaults"]["stream"],
                    )
                    self.assertEqual(
                        window.table.item(1, 1).text(),
                        defaults[keys[1]]["defaults"]["title"],
                    )
                    self.assertEqual(window.table.cellWidget(1, 5).text(), "")
                    self.assertIsNone(window.file)
                    self.assertTrue(window.changes)

                    output = base / "restored.soundtrack"
                    self.assertTrue(window.write_file(target_file=str(output)))
                    saved = json.loads(output.read_text(encoding="utf-8"))
                    self.assertEqual(set(saved), {keys[0]})
                finally:
                    self._close_window(window)

    def test_restore_downloaded_songs_from_zip(self):
        class DummyProgress:
            def __init__(self, *args, **kwargs):
                pass

            def show(self):
                pass

            def set_progress(self, *args):
                pass

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            zip_path = base / "RestoreMix.zip"
            manifest = {
                keys[0]: {
                    "strings": {
                        "title": "Zip Title",
                        "album": "Zip Album",
                        "artist": "Zip Artist",
                        "stream": "WrongStream",
                    },
                    "source": "/old/path/song.wav",
                    "zip": "soundtracks/RestoreMix/song.wav",
                },
                keys[1]: {
                    "strings": {
                        "title": "Cannot Overwrite",
                        "album": "Bad",
                        "artist": "Bad",
                        "stream": "Bad",
                    },
                    "source": "",
                },
            }
            with zipfile.ZipFile(zip_path, "w") as archive:
                archive.writestr("RestoreMix.soundtrack", json.dumps(manifest))
                archive.writestr("song.wav", b"audio")

            with mock.patch.dict(os.environ, env, clear=False):
                window = BPSS.SoundtrackViewer()
                try:
                    window.changes = False
                    with mock.patch.object(
                        BPSS.QFileDialog,
                        "getOpenFileName",
                        return_value=(str(zip_path), "Zip Files (*.zip)"),
                    ), mock.patch.object(BPSS, "ProgressWidget", DummyProgress), mock.patch.object(
                        window, "confirm_action", return_value=True
                    ), mock.patch.object(BPSS.QMessageBox, "information"):
                        window.restore_downloaded_songs()

                    expected_source = base / "data" / "soundtracks" / "RestoreMix" / "song.wav"
                    self.assertEqual(window.table.item(0, 1).text(), "Zip Title")
                    self.assertEqual(window.table.item(0, 2).text(), "Zip Album")
                    self.assertEqual(window.table.item(0, 3).text(), "Zip Artist")
                    self.assertEqual(window.table.cellWidget(0, 5).text(), str(expected_source))
                    self.assertTrue(expected_source.is_file())
                    self.assertEqual(
                        window.table.item(1, 1).text(),
                        defaults[keys[1]]["defaults"]["title"],
                    )
                    self.assertEqual(window.table.cellWidget(1, 5).text(), "")
                finally:
                    self._close_window(window)

    def test_load_file_skips_blank_entries_without_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            backup = base / "Blank.soundtrack"
            backup.write_text(
                json.dumps(
                    {
                        keys[1]: {
                            "strings": {
                                "title": "",
                                "album": "",
                                "artist": "",
                                "stream": "",
                            },
                            "source": "",
                        }
                    }
                ),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, env, clear=False):
                window = BPSS.SoundtrackViewer()
                try:
                    window.changes = False
                    with mock.patch.object(
                        BPSS.QFileDialog,
                        "getOpenFileName",
                        return_value=(str(backup), "Soundtrack Files (*.soundtrack)"),
                    ):
                        window.open_file()
                    self.assertEqual(
                        window.table.item(1, 1).text(),
                        defaults[keys[1]]["defaults"]["title"],
                    )
                    self.assertEqual(
                        window.get_cell_text(1, 4),
                        defaults[keys[1]]["defaults"]["stream"],
                    )
                finally:
                    self._close_window(window)

    def test_restore_falls_back_to_nearby_soundtrack_with_downloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, defaults, keys = self._make_window_env(base, 2)
            imported = base / "data" / "imports" / "recovered.wav"
            imported.parent.mkdir(parents=True, exist_ok=True)
            imported.write_bytes(b"audio")
            selected = base / "Default.soundtrack"
            selected.write_text("{}", encoding="utf-8")
            backup = base / "Custom Content.soundtrack"
            backup.write_text(
                json.dumps(
                    {
                        keys[0]: {
                            "strings": {
                                "title": "Recovered Title",
                                "album": "Recovered Album",
                                "artist": "Recovered Artist",
                                "stream": defaults[keys[0]]["defaults"]["stream"],
                            },
                            "source": str(imported),
                        }
                    }
                ),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, env, clear=False):
                window = BPSS.SoundtrackViewer()
                try:
                    window.changes = False
                    with mock.patch.object(
                        BPSS.QFileDialog,
                        "getOpenFileName",
                        return_value=(str(selected), "Soundtrack Files (*.soundtrack)"),
                    ), mock.patch.object(window, "confirm_action", return_value=True) as confirm, mock.patch.object(
                        BPSS.QMessageBox, "information"
                    ) as info:
                        window.restore_downloaded_songs()

                    self.assertTrue(confirm.called)
                    self.assertTrue(info.called)
                    self.assertEqual(window.table.item(0, 1).text(), "Recovered Title")
                    self.assertEqual(window.table.cellWidget(0, 5).text(), str(imported))
                finally:
                    self._close_window(window)


if __name__ == "__main__":
    unittest.main()
