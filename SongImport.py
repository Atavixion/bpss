import os
import re
import uuid
from pathlib import Path

import mutagen

import Helpers
import Platform
import Processing

try:
    import yt_dlp
except ImportError:  # pragma: no cover - dependency checker reports the missing package
    yt_dlp = None


SUPPORTED_AUDIO_EXTENSIONS = (".wav", ".mp3", ".aiff")
METADATA_FIELDS = ("title", "album", "artist")
_URL_RE = re.compile(r"^https?://", re.IGNORECASE)
_YOUTUBE_BARE_RE = re.compile(
    r"^(?:www\.|music\.)?(?:youtube\.com|youtu\.be)(?:/|$)",
    re.IGNORECASE,
)


class ImportCancelled(Exception):
    pass


def is_url(value):
    text = (value or "").strip()
    if not text:
        return False
    return bool(_URL_RE.match(text) or _YOUTUBE_BARE_RE.match(text))


def normalize_url(value):
    text = (value or "").strip()
    if text and not _URL_RE.match(text):
        text = "https://" + text
    return text


def _clean_text(value):
    if value is None:
        return ""
    if hasattr(value, "text"):
        value = value.text
    if isinstance(value, (list, tuple)):
        for item in value:
            text = _clean_text(item)
            if text:
                return text
        return ""
    return Helpers.normalize_ascii_text(str(value))


def validate_audio_file(path, label="Source file"):
    raw = (str(path) if path is not None else "").strip()
    if not raw:
        raise ValueError(f"{label} path is empty.")

    expanded = os.path.expanduser(raw)
    absolute = os.path.normpath(os.path.abspath(expanded))
    normalized, _error_title, error_message = Helpers.validate_path_rules(
        absolute,
        label,
        extensions=SUPPORTED_AUDIO_EXTENSIONS,
        enforce_filename_rules=True,
    )
    if error_message:
        raise ValueError(error_message)
    if not os.path.isfile(normalized):
        raise ValueError(f"{label} not found: {normalized}")

    if normalized.lower().endswith(".mp3"):
        try:
            audio = mutagen.File(normalized)
        except Exception as exc:
            raise ValueError(f"Could not read the MP3 codec for {label}: {exc}") from None
        if audio is None:
            raise ValueError(f"Could not read audio metadata for {label}.")
        if audio.__class__.__name__ == "MP4":
            raise ValueError(
                f"{label} uses an unsupported codec (mp4a). "
                "Please use mpga or convert it to WAV/AIFF."
            )

    return normalized


def _tag_text(tags, keys):
    if tags is None:
        return ""
    for key in keys:
        try:
            value = tags.get(key)
        except Exception:
            value = None
        if value is None:
            try:
                value = tags[key]
            except Exception:
                value = None
        text = _clean_text(value)
        if text:
            return text
    return ""


def extract_metadata(path):
    metadata = {field: "" for field in METADATA_FIELDS}
    try:
        audio = mutagen.File(path)
    except Exception:
        return metadata
    tags = getattr(audio, "tags", None)
    if not tags:
        return metadata

    metadata["title"] = _tag_text(tags, ("TIT2", "title"))
    metadata["album"] = _tag_text(tags, ("TALB", "album"))
    metadata["artist"] = _tag_text(tags, ("TPE1", "artist"))
    return metadata


def metadata_from_info(info):
    if not isinstance(info, dict):
        return {field: "" for field in METADATA_FIELDS}

    title = _clean_text(info.get("track")) or _clean_text(info.get("title"))
    artist = ""
    for key in ("artist", "creator", "uploader", "channel"):
        artist = _clean_text(info.get(key))
        if artist:
            break
    album = _clean_text(info.get("album"))
    return {"title": title, "album": album, "artist": artist}


def normalize_metadata(metadata):
    metadata = metadata or {}
    return {field: _clean_text(metadata.get(field)) for field in METADATA_FIELDS}


def missing_metadata_fields(metadata):
    normalized = normalize_metadata(metadata)
    return [field for field in METADATA_FIELDS if not normalized[field]]


def sanitize_filename(text, fallback="song"):
    cleaned = Helpers.normalize_ascii_text(text)
    cleaned = re.sub(r"[^A-Za-z0-9 _.\-()]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned or fallback


def _safe_video_id(video_id):
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "", str(video_id or ""))
    return cleaned[:32]


def safe_download_filename(title, video_id="", extension=".mp3"):
    ext = extension if extension.startswith(".") else "." + extension
    ext = re.sub(r"[^A-Za-z0-9.]", "", ext) or ".mp3"
    safe_id = _safe_video_id(video_id)
    suffix = f" ({safe_id})" if safe_id else ""
    title_text = sanitize_filename(title)
    max_title = Helpers.MAX_FILENAME_LENGTH - len(ext) - len(suffix)
    if max_title < 1:
        suffix = ""
        max_title = max(1, Helpers.MAX_FILENAME_LENGTH - len(ext))
    if len(title_text) > max_title:
        title_text = title_text[:max_title].rstrip(" .") or "song"[:max_title]
    return f"{title_text}{suffix}{ext}"


def build_download_path(directory, title, video_id="", extension=".mp3"):
    directory = Path(os.path.abspath(os.fspath(directory)))
    ext = extension if extension.startswith(".") else "." + extension
    ext = re.sub(r"[^A-Za-z0-9.]", "", ext) or ".mp3"
    safe_id = _safe_video_id(video_id)
    id_suffix = f" ({safe_id})" if safe_id else ""
    title_text = sanitize_filename(title)

    counter = 1
    while True:
        collision_suffix = "" if counter == 1 else f" ({counter})"
        reserved = len(ext) + len(id_suffix) + len(collision_suffix)
        max_title = min(
            Helpers.MAX_FILENAME_LENGTH - reserved,
            Helpers.MAX_PATH_LENGTH - len(str(directory)) - 1 - reserved,
        )
        if max_title < 1:
            raise ValueError(
                f"Download folder path is too long for BPSS file rules: {directory}"
            )
        truncated_title = title_text
        if len(truncated_title) > max_title:
            truncated_title = truncated_title[:max_title].rstrip(" .")
        if not truncated_title:
            truncated_title = "song"[:max_title].rstrip(" .") or "s"
        filename = f"{truncated_title}{id_suffix}{collision_suffix}{ext}"
        candidate = directory / filename
        if not candidate.exists():
            normalized, _error_title, error_message = Helpers.validate_path_rules(
                str(candidate),
                "Download path",
                extensions=(ext,),
                enforce_filename_rules=True,
            )
            if error_message:
                raise ValueError(error_message)
            return Path(normalized)
        counter += 1


def _check_cancelled(is_cancelled):
    if is_cancelled and is_cancelled():
        raise ImportCancelled("Import canceled")


def _cleanup_temp_files(directory, prefix):
    try:
        matches = list(Path(directory).glob(prefix + "*"))
    except OSError:
        return
    for match in matches:
        if match.is_file():
            try:
                match.unlink()
            except OSError:
                pass


def download_url(url, progress_callback=None, is_cancelled=None):
    _check_cancelled(is_cancelled)
    if yt_dlp is None:
        raise RuntimeError(
            "yt-dlp is not installed. Run: uv sync --frozen (or install the yt-dlp package)."
        )

    ffmpeg = Processing.resolve_ffmpeg()
    directory = Platform.imports_dir()
    Platform.ensure_dir(directory)
    directory = Path(os.path.abspath(os.fspath(directory)))
    prefix = f".bpss_import_{uuid.uuid4().hex}"
    temp_template = str(directory / f"{prefix}.%(ext)s")

    def progress_hook(status):
        _check_cancelled(is_cancelled)
        if progress_callback is None:
            return
        if status.get("status") == "downloading":
            downloaded = status.get("downloaded_bytes") or 0
            total = status.get("total_bytes") or status.get("total_bytes_estimate")
            if total:
                percent = max(0, min(90, int(downloaded * 90 / total)))
                progress_callback(percent, f"Downloading... {int(downloaded * 100 / total)}%")
            else:
                progress_callback(0, "Downloading...")
        elif status.get("status") == "finished":
            progress_callback(95, "Converting audio to MP3...")

    options = {
        "format": "bestaudio/best",
        "outtmpl": temp_template,
        "noplaylist": True,
        "playlistend": 1,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "ffmpeg_location": ffmpeg,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
        "progress_hooks": [progress_hook],
    }

    info = None
    try:
        if progress_callback:
            progress_callback(0, "Fetching media information...")
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(normalize_url(url), download=True)
        _check_cancelled(is_cancelled)
        if not isinstance(info, dict):
            raise RuntimeError("yt-dlp did not return media information.")
        if info.get("_type") == "playlist" or info.get("entries") or "entries" in info:
            raise ValueError("Please provide a link to a single song, not a playlist.")

        candidates = []
        for candidate in directory.glob(prefix + ".*"):
            if candidate.is_file() and candidate.suffix.lower() not in (".part", ".ytdl", ".temp"):
                candidates.append(candidate)
        mp3_candidates = [p for p in candidates if p.suffix.lower() == ".mp3"]
        downloaded = mp3_candidates[0] if mp3_candidates else (candidates[0] if len(candidates) == 1 else None)
        if downloaded is None:
            raise RuntimeError("yt-dlp did not produce an audio file.")
        if downloaded.suffix.lower() != ".mp3":
            raise RuntimeError("yt-dlp did not produce an MP3 file.")

        metadata = metadata_from_info(info)
        title_for_file = metadata.get("title") or _clean_text(info.get("title")) or "song"
        final_path = build_download_path(directory, title_for_file, info.get("id"))
        os.replace(downloaded, final_path)
        try:
            final_path = Path(validate_audio_file(str(final_path), "Downloaded file"))
        except Exception:
            try:
                final_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        if progress_callback:
            progress_callback(100, "Download complete.")
        return {"path": str(final_path), "metadata": metadata}
    except ImportCancelled:
        raise
    except (ValueError, RuntimeError):
        raise
    except Exception as exc:
        if is_cancelled and is_cancelled():
            raise ImportCancelled("Import canceled") from None
        raise RuntimeError(f"Download failed: {exc}") from None
    finally:
        _cleanup_temp_files(directory, prefix)


def resolve_source(raw_input, progress_callback=None, is_cancelled=None):
    text = (raw_input or "").strip()
    if not text:
        raise ValueError("Enter a local audio file path or a YouTube/YouTube Music link.")
    if is_url(text):
        return download_url(text, progress_callback=progress_callback, is_cancelled=is_cancelled)
    path = validate_audio_file(text)
    return {"path": path, "metadata": extract_metadata(path)}
