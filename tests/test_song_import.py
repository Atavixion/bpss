import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from mutagen.id3 import TALB, TIT2, TPE1
from mutagen.wave import WAVE

BPSS_DIR = Path(__file__).resolve().parent.parent
if str(BPSS_DIR) not in sys.path:
    sys.path.insert(0, str(BPSS_DIR))

import Helpers
import Processing
import SongImport


def make_wav(path, seconds=0.01):
    frames = int(44100 * seconds)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(44100)
        handle.writeframes(b"\x00\x00" * frames)


def tag_wav(path, title="", album="", artist=""):
    audio = WAVE(str(path))
    audio.add_tags()
    if title:
        audio.tags.add(TIT2(encoding=3, text=title))
    if album:
        audio.tags.add(TALB(encoding=3, text=album))
    if artist:
        audio.tags.add(TPE1(encoding=3, text=artist))
    audio.save()


class SongImportTests(unittest.TestCase):
    def test_url_detection(self):
        self.assertTrue(SongImport.is_url("https://www.youtube.com/watch?v=abc"))
        self.assertTrue(SongImport.is_url("http://music.youtube.com/watch?v=abc"))
        self.assertTrue(SongImport.is_url("youtu.be/abc"))
        self.assertTrue(SongImport.is_url("music.youtube.com/watch?v=abc"))
        self.assertFalse(SongImport.is_url("C:/Music/song.mp3"))
        self.assertFalse(SongImport.is_url("/home/user/song.mp3"))
        self.assertFalse(SongImport.is_url(""))
        self.assertEqual(
            SongImport.normalize_url("youtu.be/abc"),
            "https://youtu.be/abc",
        )

    def test_validate_audio_file_accepts_supported_and_rejects_unsupported(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "song.wav"
            make_wav(wav)
            self.assertEqual(SongImport.validate_audio_file(str(wav)), str(wav.resolve()))

            ogg = Path(tmp) / "song.ogg"
            ogg.write_bytes(b"not-supported")
            with self.assertRaisesRegex(ValueError, "extensions"):
                SongImport.validate_audio_file(str(ogg))

            missing = Path(tmp) / "missing.mp3"
            with self.assertRaisesRegex(ValueError, "not found"):
                SongImport.validate_audio_file(str(missing))

    def test_validate_audio_file_rejects_mp4_codec(self):
        class MP4:
            pass

        with tempfile.TemporaryDirectory() as tmp:
            fake_mp3 = Path(tmp) / "song.mp3"
            fake_mp3.write_bytes(b"fake")
            with mock.patch.object(SongImport.mutagen, "File", return_value=MP4()):
                with self.assertRaisesRegex(ValueError, "unsupported codec"):
                    SongImport.validate_audio_file(str(fake_mp3))
            with mock.patch.object(SongImport.mutagen, "File", return_value=None):
                with self.assertRaisesRegex(ValueError, "Could not read audio metadata"):
                    SongImport.validate_audio_file(str(fake_mp3))

    def test_extract_metadata_tagged_and_untagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            untagged = Path(tmp) / "untagged.wav"
            make_wav(untagged)
            self.assertEqual(
                SongImport.extract_metadata(str(untagged)),
                {"title": "", "album": "", "artist": ""},
            )

            tagged = Path(tmp) / "tagged.wav"
            make_wav(tagged)
            tag_wav(tagged, title="My Title", album="My Album", artist="My Artist")
            self.assertEqual(
                SongImport.extract_metadata(str(tagged)),
                {"title": "My Title", "album": "My Album", "artist": "My Artist"},
            )

    def test_metadata_from_info_prefers_expected_fields(self):
        info = {
            "track": "Track Title",
            "title": "Video Title",
            "creator": "Creator",
            "uploader": "Uploader",
            "channel": "Channel",
            "album": "Album",
        }
        self.assertEqual(
            SongImport.metadata_from_info(info),
            {"title": "Track Title", "album": "Album", "artist": "Creator"},
        )
        self.assertEqual(
            SongImport.metadata_from_info({"title": "Video Title", "uploader": "Uploader"}),
            {"title": "Video Title", "album": "", "artist": "Uploader"},
        )
        self.assertEqual(
            SongImport.metadata_from_info({"channel": "Channel"}),
            {"title": "", "album": "", "artist": "Channel"},
        )

    def test_missing_metadata_fields_and_normalization(self):
        self.assertEqual(
            SongImport.missing_metadata_fields({"title": " ", "album": "", "artist": "Artist"}),
            ["title", "album"],
        )
        self.assertEqual(
            SongImport.missing_metadata_fields({"title": "Title", "album": "Album", "artist": "Artist"}),
            [],
        )
        self.assertEqual(
            SongImport.normalize_metadata({"title": "  T  ", "album": None, "artist": "A"}),
            {"title": "T", "album": "", "artist": "A"},
        )

    def test_sanitize_and_truncate_download_filename(self):
        name = SongImport.safe_download_filename("Café: Song? / Live!", "vid:123")
        self.assertEqual(name, "Cafe Song Live (vid123).mp3")
        self.assertRegex(name, Helpers.SAFE_FILENAME_RE)

        long_name = SongImport.safe_download_filename("x" * 300, "abc123")
        self.assertLessEqual(len(long_name), Helpers.MAX_FILENAME_LENGTH)
        self.assertTrue(long_name.endswith(" (abc123).mp3"))
        self.assertRegex(long_name, Helpers.SAFE_FILENAME_RE)

    def test_build_download_path_avoids_collisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            first = SongImport.build_download_path(directory, "My: Song?", "vid1")
            first.write_bytes(b"data")
            second = SongImport.build_download_path(directory, "My: Song?", "vid1")
            self.assertEqual(first.name, "My Song (vid1).mp3")
            self.assertEqual(second.name, "My Song (vid1) (2).mp3")
            normalized, _title, error = Helpers.validate_path_rules(
                str(second),
                "Download path",
                extensions=(".mp3",),
                enforce_filename_rules=True,
            )
            self.assertFalse(error)
            self.assertEqual(Path(normalized), second)

    def test_download_url_options_progress_cleanup_and_result(self):
        class FakeYoutubeDL:
            instances = []

            def __init__(self, options):
                self.options = options
                FakeYoutubeDL.instances.append(self)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def extract_info(self, url, download=True):
                self.url = url
                output = Path(self.options["outtmpl"].replace("%(ext)s", "mp3"))
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(b"fake-mp3")
                hook = self.options["progress_hooks"][0]
                hook({"status": "downloading", "downloaded_bytes": 5, "total_bytes": 10})
                hook({"status": "finished"})
                return {
                    "id": "abc123",
                    "title": "My Song",
                    "artist": "Artist",
                    "album": "Album",
                }

        with tempfile.TemporaryDirectory() as tmp:
            progress = []
            fake_module = mock.Mock()
            fake_module.YoutubeDL = FakeYoutubeDL
            with mock.patch.dict(os.environ, {"BPSS_DATA_DIR": tmp}, clear=False), mock.patch.object(
                SongImport, "yt_dlp", fake_module
            ), mock.patch.object(
                Processing, "resolve_ffmpeg", return_value="/usr/bin/ffmpeg"
            ), mock.patch.object(
                SongImport,
                "validate_audio_file",
                side_effect=lambda path, label="Source file": str(path),
            ):
                result = SongImport.download_url(
                    "https://youtu.be/abc123",
                    progress_callback=lambda value, text: progress.append((value, text)),
                )

            self.assertEqual(len(FakeYoutubeDL.instances), 1)
            options = FakeYoutubeDL.instances[0].options
            self.assertEqual(options["format"], "bestaudio/best")
            self.assertTrue(options["noplaylist"])
            self.assertEqual(options["ffmpeg_location"], "/usr/bin/ffmpeg")
            self.assertEqual(options["postprocessors"][0]["key"], "FFmpegExtractAudio")
            self.assertEqual(options["postprocessors"][0]["preferredcodec"], "mp3")
            self.assertEqual(FakeYoutubeDL.instances[0].url, "https://youtu.be/abc123")

            self.assertTrue(Path(result["path"]).is_file())
            self.assertEqual(Path(result["path"]).name, "My Song (abc123).mp3")
            self.assertEqual(
                result["metadata"],
                {"title": "My Song", "album": "Album", "artist": "Artist"},
            )
            self.assertIn((45, "Downloading... 50%"), progress)
            self.assertEqual(progress[-1][0], 100)
            imports_dir = Path(tmp) / "imports"
            self.assertEqual(list(imports_dir.glob(".bpss_import_*")), [])

    def test_download_url_cancellation_and_partial_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"BPSS_DATA_DIR": tmp}, clear=False), mock.patch.object(
                Processing, "resolve_ffmpeg", return_value="/usr/bin/ffmpeg"
            ):
                with self.assertRaises(SongImport.ImportCancelled):
                    SongImport.download_url("https://youtu.be/abc123", is_cancelled=lambda: True)

                state = {"cancelled": False}

                class CancelYoutubeDL:
                    def __init__(self, options):
                        self.options = options

                    def __enter__(self):
                        return self

                    def __exit__(self, *args):
                        return False

                    def extract_info(self, url, download=True):
                        output = Path(self.options["outtmpl"].replace("%(ext)s", "mp3"))
                        output.parent.mkdir(parents=True, exist_ok=True)
                        output.write_bytes(b"partial")
                        state["cancelled"] = True
                        self.options["progress_hooks"][0]({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2})
                        return {"id": "abc123", "title": "My Song"}

                fake_module = mock.Mock()
                fake_module.YoutubeDL = CancelYoutubeDL
                with mock.patch.object(SongImport, "yt_dlp", fake_module):
                    with self.assertRaises(SongImport.ImportCancelled):
                        SongImport.download_url(
                            "https://youtu.be/abc123",
                            is_cancelled=lambda: state["cancelled"],
                        )
                imports_dir = Path(tmp) / "imports"
                self.assertEqual(list(imports_dir.glob(".bpss_import_*")), [])

    def test_download_url_reports_missing_ytdlp(self):
        with mock.patch.object(SongImport, "yt_dlp", None):
            with self.assertRaisesRegex(RuntimeError, "yt-dlp is not installed"):
                SongImport.download_url("https://youtu.be/abc123")

    def test_resolve_source_local_uses_metadata_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "song.wav"
            make_wav(wav)
            tag_wav(wav, title="Title", album="Album", artist="Artist")
            result = SongImport.resolve_source(str(wav))
            self.assertEqual(result["path"], str(wav.resolve()))
            self.assertEqual(
                result["metadata"],
                {"title": "Title", "album": "Album", "artist": "Artist"},
            )
            with self.assertRaisesRegex(ValueError, "Enter a local audio file path"):
                SongImport.resolve_source("  ")

    def test_extract_metadata_and_link_metadata_are_ascii(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "song.wav"
            make_wav(wav)
            tag_wav(wav, title="Björk – “Jóga”", album="Café Straße", artist="東京")
            self.assertEqual(
                SongImport.extract_metadata(str(wav)),
                {
                    "title": 'Bjork - "Joga"',
                    "album": "Cafe Strasse",
                    "artist": "Dong Jing",
                },
            )
        self.assertEqual(
            SongImport.metadata_from_info(
                {"title": "Pokémon — Live", "artist": "Москва", "album": "ﬁre"}
            ),
            {"title": "Pokemon - Live", "album": "fire", "artist": "Moskva"},
        )
        self.assertEqual(
            SongImport.normalize_metadata({"title": "Björk", "album": "東京", "artist": "Straße"}),
            {"title": "Bjork", "album": "Dong Jing", "artist": "Strasse"},
        )


if __name__ == "__main__":
    unittest.main()
