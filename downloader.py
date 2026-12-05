#!/usr/bin/env python3
#this script was made by bkbenken123
from __future__ import annotations

import base64
from collections import deque
import importlib
import importlib.util
import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import threading
import tempfile
import tkinter as tk
from functools import lru_cache
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Iterable, Optional
from urllib.parse import urlsplit, urlunsplit

SCRIPT_DIR = os.path.abspath(os.path.dirname(__file__))
APP_VERSION = "2026.11.22.3"
FFMPEG_BUILD_PROFILE = "all-vendors-win-linux-v8-independent-upstream-checkouts"
WINDOWS_FFMPEG_BUILD_TOOLCHAIN: Optional[str] = None
AMD_PCI_VENDOR_ID = "0x1002"
INTEL_PCI_VENDOR_ID = "0x8086"
NVIDIA_PCI_VENDOR_ID = "0x10de"
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
BINARIES_DIR = os.path.join(SCRIPT_DIR, "binaries")
FFMPEG_SOURCE_DIR = os.path.join(BINARIES_DIR, "ffmpeg")
FFMPEG_GIT_URLS = (
    "https://git.ffmpeg.org/ffmpeg.git",
    "https://github.com/FFmpeg/FFmpeg.git",
)
FFMPEG_OUTPUT_DIR = os.path.join(BINARIES_DIR, "ffmpeg-build")
FFMPEG_OUTPUT_BIN_DIR = os.path.join(FFMPEG_OUTPUT_DIR, "bin")
YTDLP_SOURCE_DIR = os.path.join(BINARIES_DIR, "yt-dlp")
YTDLP_TEMP_DIR_NAME = "yt-downloader-temp"
APP_SOURCE_DIR = SCRIPT_DIR
YTDLP_GIT_URL = "https://github.com/yt-dlp/yt-dlp.git"
DEPENDENCIES_DIR = os.path.join(BINARIES_DIR, "dependencies")
AMF_SOURCE_DIR = os.path.join(DEPENDENCIES_DIR, "AMF")
LAME_SOURCE_DIR = os.path.join(DEPENDENCIES_DIR, "LAME")
NV_CODEC_HEADERS_DIR = os.path.join(DEPENDENCIES_DIR, "nv-codec-headers")
LIBVPL_SOURCE_DIR = os.path.join(DEPENDENCIES_DIR, "libvpl")
LIBVPL_BUILD_DIR = os.path.join(DEPENDENCIES_DIR, "libvpl-build")
DEPENDENCY_PREFIX_DIR = os.path.join(DEPENDENCIES_DIR, "local")
FFMPEG_BUILD_MARKER = os.path.join(FFMPEG_OUTPUT_DIR, ".downloader-build-profile.json")
FFMPEG_CONFIGURE_LOG = os.path.join(FFMPEG_OUTPUT_DIR, "configure.log")
ENCODER_BACKENDS = ("AMD", "INTEL", "NVIDIA", "CPU")

# Containers that can hold an embedded cover image. WebM and WAV cannot, and the
# Matroska attachment path for MKV is handled separately via -map 0:t?.
COVER_ART_AUDIO_CONTAINERS = frozenset({"mp3", "m4a", "flac", "opus"})
YTDLP_THUMBNAIL_CONTAINERS = frozenset({
    "mp3", "mkv", "mka", "ogg", "opus", "flac", "m4a", "mp4", "m4v", "mov",
})

DEFAULT_CONFIG = {
    "encoder_backend": "CPU",
    "default_download_dir": os.path.expanduser("~/Downloads"),
    "download_playlist": True,
    "use_ytdlp_audio_conversion": True,
    "embed_metadata": False,
}


# ---------------------------------------------------------------------------
# Codec configuration
# ---------------------------------------------------------------------------

AUDIO_FFMPEG_CODEC = {
    "aac": "aac",
    "opus": "libopus",
    "flac": "flac",
    "lpcm": "pcm_s16le",
    "mpeg-1": "libmp3lame",
    "mpeg-2": "mp2",
    "copy": None,
}

AUDIO_CODECS = [
    "aac",
    "opus",
    "flac",
    "lpcm",
    "mpeg-1",
    "copy",
]

CPU_VIDEO_ENCODER_ARGS = {
    "copy": ["-c:v:0", "copy"],
    "h264": ["-c:v:0", "libx264"],
    "h265": ["-c:v:0", "libx265"],
    "vp9": ["-c:v:0", "libvpx-vp9"],
    "av1": ["-c:v:0", "libaom-av1"],
    "prores_422": ["-c:v:0", "prores_ks", "-profile:v:0", "3"],
    "dnxhr_sq": ["-c:v:0", "dnxhd", "-profile:v:0", "dnxhr_sq"],
    "dnxhr_hq": ["-c:v:0", "dnxhd", "-profile:v:0", "dnxhr_hq"],
}

VIDEO_CODECS = [
    "copy",
    "h264",
    "h265",
    "vp9",
    "av1",
    "prores_422",
    "dnxhr_sq",
    "dnxhr_hq",
]

VIDEO_CONTAINERS = ["mp4", "mkv", "webm", "mov"]
AUDIO_CONTAINERS = ["mp3", "m4a", "wav", "flac", "opus"]
THUMBNAIL_CONTAINERS = ["jpg", "png", "webp"]
DOWNLOAD_FILE_EXTENSIONS = frozenset({
    *VIDEO_CONTAINERS, *AUDIO_CONTAINERS, *THUMBNAIL_CONTAINERS,
    "m4v", "mka", "mp2", "mpg", "mpeg", "avi", "flv", "3gp", "ts", "m2ts", "ogg", "aac",
})

VIDEO_CODEC_CONTAINER_COMPAT = {
    "mp4":  {"copy", "h264", "h265", "vp9", "av1"},
    "mkv":  set(VIDEO_CODECS),
    "webm": {"copy", "vp9", "av1"},
    "mov":  {"copy", "h264", "h265", "av1", "prores_422", "dnxhr_sq", "dnxhr_hq"},
}

AUDIO_CODEC_VIDEO_CONTAINER_COMPAT = {
    "mp4":  {"copy", "aac", "flac", "lpcm", "mpeg-1", "mpeg-2"},
    "mkv":  set(AUDIO_CODECS),
    "webm": {"copy", "opus"},
    "mov":  {"copy", "aac", "flac", "lpcm", "mpeg-1", "mpeg-2"},
}

AUDIO_CODEC_AUDIO_CONTAINER_COMPAT = {
    "mp3":  {"copy", "mpeg-1"},
    "m4a":  {"copy", "aac"},
    "wav":  {"copy", "lpcm"},
    "flac": {"copy", "flac"},
    "opus": {"copy", "opus"},
}

GPU_ENCODER_CANDIDATES = {
    "AMD": {
        "h264": ["h264_amf"],
        "h265": ["hevc_amf"],
        "av1": ["av1_amf"],
    },
    "INTEL": {
        "h264": ["h264_qsv"],
        "h265": ["hevc_qsv"],
        "vp9": ["vp9_qsv"],
        "av1": ["av1_qsv"],
    },
    "NVIDIA": {
        "h264": ["h264_nvenc"],
        "h265": ["hevc_nvenc"],
        "av1": ["av1_nvenc"],
    },
}

GPU_ENCODER_LABELS = {
    "h264_amf": "AMD AMF H.264",
    "hevc_amf": "AMD AMF HEVC",
    "av1_amf": "AMD AMF AV1",
    "h264_qsv": "Intel QSV H.264",
    "hevc_qsv": "Intel QSV HEVC",
    "vp9_qsv": "Intel QSV VP9",
    "av1_qsv": "Intel QSV AV1",
    "h264_nvenc": "NVIDIA NVENC H.264",
    "hevc_nvenc": "NVIDIA NVENC HEVC",
    "av1_nvenc": "NVIDIA NVENC AV1",
    "h264_vaapi": "VAAPI H.264",
    "hevc_vaapi": "VAAPI HEVC",
    "vp9_vaapi": "VAAPI VP9",
    "av1_vaapi": "VAAPI AV1",
}

CLEANUP_EXTS = {
    ".part", ".ytdl", ".webm", ".m4a", ".mkv", ".mp4",
    ".mka", ".opus", ".temp", ".tmp", ".mp2",
}


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def _validated_config(raw: object) -> dict:
    config = dict(DEFAULT_CONFIG)
    if not isinstance(raw, dict):
        return config
    backend = raw.get("encoder_backend")
    if isinstance(backend, str) and backend.upper() in ENCODER_BACKENDS:
        config["encoder_backend"] = backend.upper()
    directory = raw.get("default_download_dir")
    if isinstance(directory, str) and directory.strip():
        config["default_download_dir"] = os.path.abspath(os.path.expanduser(directory.strip()))
    playlist = raw.get("download_playlist")
    if isinstance(playlist, bool):
        config["download_playlist"] = playlist
    ytdlp_audio = raw.get("use_ytdlp_audio_conversion")
    if isinstance(ytdlp_audio, bool):
        config["use_ytdlp_audio_conversion"] = ytdlp_audio
    embed_metadata = raw.get("embed_metadata")
    if isinstance(embed_metadata, bool):
        config["embed_metadata"] = embed_metadata
    return config


def load_config() -> tuple[dict, Optional[str]]:
    if not os.path.isfile(CONFIG_PATH):
        return dict(DEFAULT_CONFIG), None
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as handle:
            return _validated_config(json.load(handle)), None
    except Exception as exc:
        return dict(DEFAULT_CONFIG), f"Could not read config.json; defaults were loaded: {exc}"


def save_config(config: dict) -> None:
    normalized = _validated_config(config)
    temporary_path = CONFIG_PATH + ".tmp"
    try:
        with open(temporary_path, "w", encoding="utf-8") as handle:
            json.dump(normalized, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(temporary_path, CONFIG_PATH)
    except Exception:
        try:
            if os.path.isfile(temporary_path):
                os.remove(temporary_path)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# General utilities
# ---------------------------------------------------------------------------


def find_local_executable(candidates: Iterable[str]) -> Optional[str]:
    candidates = list(candidates)
    for directory in (BINARIES_DIR, SCRIPT_DIR):
        for candidate in candidates:
            path = os.path.join(directory, candidate)
            if os.path.isfile(path):
                return os.path.abspath(path)
    return None


def _windows_short_path(path: str) -> str:
    if not sys.platform == "win32":
        return os.path.abspath(path)
    try:
        import ctypes

        buffer = ctypes.create_unicode_buffer(32768)
        length = ctypes.windll.kernel32.GetShortPathNameW(
            os.path.abspath(path),
            buffer,
            len(buffer),
        )
        if length:
            return os.path.abspath(buffer.value)
    except Exception:
        pass
    return os.path.abspath(path)


def _ffmpeg_built_tool(name: str) -> Optional[str]:
    executable_name = f"{name}.exe" if sys.platform == "win32" else name
    path = os.path.join(FFMPEG_OUTPUT_BIN_DIR, executable_name)
    return os.path.abspath(path) if os.path.isfile(path) else None


def _ffmpeg_source_checkout_exists() -> bool:
    return os.path.isfile(os.path.join(FFMPEG_SOURCE_DIR, "configure"))


def _ffmpeg_source_tree_id() -> Optional[str]:
    """Fingerprint the actual FFmpeg source revision for either clone or legacy subtree layouts."""
    git = shutil.which("git")
    if not git or not _ffmpeg_source_checkout_exists():
        return None

    source_root = _normalized_path(FFMPEG_SOURCE_DIR)
    actual_root = _git_worktree_root(git, FFMPEG_SOURCE_DIR)
    if actual_root == source_root:
        command = [git, "rev-parse", "HEAD^{tree}"]
        cwd = FFMPEG_SOURCE_DIR
    elif actual_root == _normalized_path(APP_SOURCE_DIR):
        prefix = os.path.relpath(FFMPEG_SOURCE_DIR, APP_SOURCE_DIR).replace(os.sep, "/")
        command = [git, "rev-parse", f"HEAD:{prefix}"]
        cwd = APP_SOURCE_DIR
    else:
        return None

    code, output = _run_update_command(command, timeout=30, cwd=cwd)
    if code != 0 or not output.strip():
        return None
    return output.strip().splitlines()[-1]


def _ffmpeg_build_profile_ready() -> bool:
    try:
        with open(FFMPEG_BUILD_MARKER, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        source_tree = _ffmpeg_source_tree_id()
        return (
            isinstance(data, dict)
            and data.get("profile") == FFMPEG_BUILD_PROFILE
            and data.get("platform") == sys.platform
            and bool(source_tree)
            and data.get("source_tree") == source_tree
        )
    except Exception:
        return False


def _write_ffmpeg_build_profile() -> None:
    os.makedirs(FFMPEG_OUTPUT_DIR, exist_ok=True)
    temporary = FFMPEG_BUILD_MARKER + ".tmp"
    profile = {
        "profile": FFMPEG_BUILD_PROFILE,
        "platform": sys.platform,
        "source_tree": _ffmpeg_source_tree_id(),
        "toolchain": WINDOWS_FFMPEG_BUILD_TOOLCHAIN if sys.platform == "win32" else "native",
    }
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(profile, handle, indent=2)
        handle.write("\n")
    os.replace(temporary, FFMPEG_BUILD_MARKER)


FFMPEG_SHARED_DLL_PREFIXES = (
    "avcodec-", "avdevice-", "avfilter-", "avformat-",
    "avutil-", "swresample-", "swscale-",
)


def _ffmpeg_runtime_dlls() -> list[str]:
    if sys.platform != "win32" or not os.path.isdir(FFMPEG_OUTPUT_BIN_DIR):
        return []
    dlls: list[str] = []
    try:
        names = os.listdir(FFMPEG_OUTPUT_BIN_DIR)
    except OSError:
        return []
    for name in names:
        lower = name.lower()
        if not lower.endswith(".dll"):
            continue
        if lower.startswith(FFMPEG_SHARED_DLL_PREFIXES):
            path = os.path.join(FFMPEG_OUTPUT_BIN_DIR, name)
            if os.path.isfile(path):
                dlls.append(os.path.abspath(path))
    return sorted(dlls)


def _ffmpeg_shared_runtime_ready() -> bool:
    if sys.platform != "win32":
        return True
    present = {
        next((p for p in FFMPEG_SHARED_DLL_PREFIXES
              if os.path.basename(path).lower().startswith(p)), None)
        for path in _ffmpeg_runtime_dlls()
    }
    return all(p in present for p in FFMPEG_SHARED_DLL_PREFIXES)


def _verify_ffmpeg_runtime(ffmpeg: str, ffprobe: str) -> tuple[bool, str]:
    for tool in (ffmpeg, ffprobe):
        try:
            proc = subprocess.run(
                [tool, "-version"], stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, timeout=20, check=False,
            )
        except Exception as exc:
            return False, f"{os.path.basename(tool)} could not start: {exc}"
        if proc.returncode != 0:
            output = (proc.stdout or "").strip()
            if len(output) > 1200:
                output = output[-1200:]
            return False, f"{os.path.basename(tool)} runtime check failed ({proc.returncode}): {output}"
    return True, ""


def _verify_ffmpeg_required_encoders(ffmpeg: str) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=20, check=False,
        )
    except Exception as exc:
        return False, f"could not query FFmpeg encoders: {exc}"
    if proc.returncode != 0:
        output = (proc.stdout or "").strip()
        if len(output) > 1200:
            output = output[-1200:]
        return False, f"FFmpeg encoder query failed ({proc.returncode}): {output}"
    output = (proc.stdout or "").lower()
    required = ("libmp3lame",)
    missing = [name for name in required if not re.search(rf"\b{re.escape(name)}\b", output)]
    if missing:
        return False, "missing required encoder(s): " + ", ".join(missing)
    return True, ""


def find_ffmpeg_executable(name: str) -> Optional[str]:
    built = _ffmpeg_built_tool(name)
    if built:
        return built
    candidates = [f"{name}.exe", name] if sys.platform == "win32" else [name]
    return find_local_executable(candidates)


def _ytdlp_source_main() -> Optional[str]:
    path = os.path.join(YTDLP_SOURCE_DIR, "yt_dlp", "__main__.py")
    return os.path.abspath(path) if os.path.isfile(path) else None


def _ytdlp_environment() -> tuple[dict[str, str], str]:
    environment = os.environ.copy()
    candidate = os.path.abspath(os.path.join(BINARIES_DIR, YTDLP_TEMP_DIR_NAME))
    try:
        os.makedirs(candidate, exist_ok=True)
        if os.access(candidate, os.W_OK):
            environment["TEMP"] = candidate
            environment["TMP"] = candidate
            return environment, candidate
    except OSError:
        pass
    raise OSError("Could not create a writable temporary directory inside the binaries folder")


def _prune_ytdlp_checkout() -> None:
    allowed_root_entries = {".git", "yt_dlp"}
    for name in os.listdir(YTDLP_SOURCE_DIR):
        if name in allowed_root_entries:
            continue
        path = os.path.join(YTDLP_SOURCE_DIR, name)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    for relative_path in (
        os.path.join("yt_dlp", "__pyinstaller"),
        os.path.join("yt_dlp", "extractor", "youtube", "jsc", "README.md"),
        os.path.join("yt_dlp", "extractor", "youtube", "pot", "README.md"),
    ):
        path = os.path.join(YTDLP_SOURCE_DIR, relative_path)
        if os.path.isdir(path):
            shutil.rmtree(path)
        elif os.path.isfile(path):
            os.remove(path)


def _ytdlp_is_standalone_git_checkout(git: str) -> bool:
    code, output = _run_update_command(
        [git, "rev-parse", "--show-toplevel"], cwd=YTDLP_SOURCE_DIR, timeout=15,
    )
    if code != 0:
        return False
    return os.path.normcase(os.path.abspath(output.strip())) == os.path.normcase(
        os.path.abspath(YTDLP_SOURCE_DIR),
    )


def find_ytdlp_executable() -> Optional[str]:
    repo_candidates = [
        os.path.join(YTDLP_SOURCE_DIR, "yt-dlp.exe"),
        os.path.join(YTDLP_SOURCE_DIR, "dist", "yt-dlp.exe"),
    ]
    for path in repo_candidates:
        if os.path.isfile(path):
            return os.path.abspath(path)
    return None


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", name).strip().rstrip(".")
    if sys.platform == "win32" and re.fullmatch(
        r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", cleaned,
    ):
        cleaned = f"_{cleaned}"
    return cleaned or "download"


def is_playlist_info(info: object) -> bool:
    return isinstance(info, dict) and bool(info.get("entries"))


def is_youtube_music_url(url: str) -> bool:
    """Return True for URLs hosted by YouTube Music."""
    try:
        return (urlsplit(url).hostname or "").casefold() == "music.youtube.com"
    except ValueError:
        return False


def select_download_url_for_thumbnail(
    url: str, mode: str, embed_metadata: bool,
) -> tuple[str, str]:
    """Choose the source URL that supplies the appropriate thumbnail.

    For video downloads, use the normal YouTube URL so yt-dlp selects the
    standard 16:9 video thumbnail. Audio and thumbnail-only downloads retain
    YouTube Music URLs; their sidecar artwork is square-cropped when needed.
    """
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").casefold()
    except ValueError:
        return url, "the source's default thumbnail"

    if host == "music.youtube.com":
        if mode == "video" and embed_metadata:
            # Preserve path/query so watch URLs and playlist URLs still point
            # to the same IDs, but ask the regular YouTube extractor for the
            # standard landscape video thumbnail.
            return (
                urlunsplit((parsed.scheme, "www.youtube.com", parsed.path, parsed.query, parsed.fragment)),
                "standard YouTube video thumbnail",
            )
        return url, "YouTube Music cover artwork"

    return url, "standard YouTube video thumbnail"


_UNAVAILABLE_PLAYLIST_ITEM_MARKERS = (
    "this video is not available",
    "video unavailable",
    "this video is private",
    "private video",
    "has been removed by the uploader",
    "this video has been removed",
)


def is_unavailable_playlist_item_error(message: str) -> bool:
    """Return True only for known per-item unavailability errors.

    Do not treat conversion, metadata, authentication, or arbitrary network
    errors as harmless merely because a playlist produced some files.
    """
    normalized = str(message or "").casefold()
    return any(marker in normalized for marker in _UNAVAILABLE_PLAYLIST_ITEM_MARKERS)


def command_text(cmd: list[str]) -> str:
    if sys.platform == "win32":
        return subprocess.list2cmdline([str(part) for part in cmd])
    return shlex.join([str(part) for part in cmd])


def get_ytdlp_command() -> Optional[list[str]]:
    source_main = _ytdlp_source_main()
    if source_main:
        return [sys.executable, source_main]
    return None


def _mutagen_available() -> bool:
    try:
        return importlib.util.find_spec("mutagen") is not None
    except (ImportError, ValueError):
        return False


def ytdlp_supports_audio_container(container: str, embed_metadata: bool) -> bool:
    """Return True when yt-dlp should own the audio conversion.

    MP3 always uses yt-dlp. When metadata embedding is enabled, other cover-
    capable formats use yt-dlp when its available postprocessors can embed art.
    """
    container = container.lower().lstrip(".")
    if container == "mp3":
        return True
    if embed_metadata and container in COVER_ART_AUDIO_CONTAINERS:
        # yt-dlp uses Mutagen (with no FFmpeg fallback) to add cover art to
        # FLAC and Opus. When it is unavailable, let this app's FFmpeg path do
        # the conversion and embed the sidecar thumbnail instead.
        if container in {"flac", "opus"} and not _mutagen_available():
            return False
        return True
    return False


def should_use_ytdlp_audio_conversion(
    container: str, embed_metadata: bool, use_ytdlp_audio_conversion: bool,
) -> bool:
    """Use yt-dlp for audio format conversion only when Settings enables it.

    Metadata/artwork embedding is a separate setting and must never silently
    override the user's selected conversion backend. If yt-dlp conversion is
    disabled, the app's FFmpeg path performs the format conversion instead.
    """
    return (
        bool(use_ytdlp_audio_conversion)
        and ytdlp_supports_audio_container(container, embed_metadata)
    )


def _run_update_command(
    cmd: list[str], timeout: int = 180, cwd: Optional[str] = None,
) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                              timeout=timeout, check=False)
        output = "\n".join(
            part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip()
        )
        return int(proc.returncode), output
    except subprocess.TimeoutExpired:
        return -1, "Update command timed out."
    except Exception as exc:
        return -1, str(exc)


def ensure_mutagen_available() -> tuple[bool, list[str]]:
    """Ensure Mutagen is installed for embedded cover art in Ogg Opus files."""
    messages: list[str] = []
    if _mutagen_available():
        messages.append("Mutagen is available; Ogg Opus cover-art embedding is enabled.")
        return True, messages

    pip_base = [
        sys.executable, "-m", "pip", "install", "--upgrade", "mutagen",
        "--disable-pip-version-check",
    ]
    attempts = [pip_base]
    if sys.prefix == getattr(sys, "base_prefix", sys.prefix):
        attempts.append([*pip_base, "--user"])

    for command in attempts:
        code, output = _run_update_command(command, timeout=180)
        messages.append(f"Mutagen dependency setup: {command_text(command)}")
        if output:
            messages.extend(line for line in output.splitlines() if line.strip())
        importlib.invalidate_caches()
        if code == 0 and _mutagen_available():
            messages.append("Mutagen installed successfully; Ogg Opus cover-art embedding is enabled.")
            return True, messages
        if _mutagen_available():
            messages.append("Mutagen is available; Ogg Opus cover-art embedding is enabled.")
            return True, messages

    messages.append(
        "WARNING: Mutagen could not be installed. Opus audio will still be created, "
        "but its cover image will be kept as a separate sidecar instead of being embedded."
    )
    return False, messages


def embed_opus_cover_art(media_path: str, thumbnail_path: str) -> tuple[bool, str]:
    """Embed JPEG/PNG artwork in an Ogg Opus file using METADATA_BLOCK_PICTURE."""
    if not _mutagen_available():
        return False, "Mutagen is not installed."
    if not os.path.isfile(media_path) or not os.path.isfile(thumbnail_path):
        return False, "The Opus file or cover image does not exist."

    try:
        from mutagen.flac import Picture
        from mutagen.oggopus import OggOpus

        with open(thumbnail_path, "rb") as handle:
            image_data = handle.read()
        if not image_data:
            return False, "The cover image is empty."

        if image_data.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif image_data.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif image_data.startswith(b"RIFF") and image_data[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            suffix = os.path.splitext(thumbnail_path)[1].lower()
            mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(suffix)
            if not mime:
                return False, "The cover image is not a recognized JPEG, PNG, or WebP file."

        image_info = probe_input_video(thumbnail_path)
        try:
            width = int(image_info.get("width") or 0)
            height = int(image_info.get("height") or 0)
        except (TypeError, ValueError):
            width = height = 0

        picture = Picture()
        picture.type = 3  # Front cover.
        picture.mime = mime
        picture.desc = "Cover (front)"
        picture.width = width
        picture.height = height
        picture.depth = 24 if mime != "image/png" else 32
        picture.colors = 0
        picture.data = image_data

        audio = OggOpus(media_path)
        if audio.tags is None:
            audio.add_tags()
        audio["METADATA_BLOCK_PICTURE"] = [base64.b64encode(picture.write()).decode("ascii")]
        audio.save()

        # Reopen the file to verify the picture comment was actually written.
        verified = OggOpus(media_path)
        if not verified.get("METADATA_BLOCK_PICTURE"):
            return False, "Mutagen saved the Opus file, but the picture tag could not be verified."
        return True, ""
    except Exception as exc:
        return False, str(exc)


def _run_streamed_process(
    cmd: list[str], log, cwd: Optional[str] = None,
    env: Optional[dict[str, str]] = None,
) -> int:
    log(f"Running: {command_text(cmd)}")
    try:
        proc = subprocess.Popen(
            cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace", bufsize=1, stdin=subprocess.DEVNULL,
        )
    except Exception as exc:
        log(f"Could not start build command: {exc}")
        return -1
    if proc.stdout is not None:
        for line in iter(proc.stdout.readline, ""):
            if line == "":
                break
            text = line.rstrip()
            if text:
                log(f"[ffmpeg-build] {text}")
    proc.wait()
    return int(proc.returncode or 0)


def _find_windows_msys2() -> tuple[Optional[str], Optional[str], Optional[str]]:
    roots: list[str] = []
    for value in (os.environ.get("MSYS2_ROOT"), r"C:\msys64", r"C:\tools\msys64", r"C:\msys32"):
        if value and value not in roots:
            roots.append(value)
    path_bash = shutil.which("bash")
    if path_bash:
        normalized = os.path.normpath(path_bash)
        root_guess = os.path.dirname(os.path.dirname(os.path.dirname(normalized)))
        if os.path.isfile(os.path.join(root_guess, "usr", "bin", "bash.exe")):
            roots.insert(0, root_guess)
    toolchains = (
        ("ucrt64", "UCRT64", ("gcc.exe", "clang.exe")),
        ("mingw64", "MINGW64", ("gcc.exe", "clang.exe")),
        ("clang64", "CLANG64", ("clang.exe", "gcc.exe")),
    )
    for root in roots:
        bash = os.path.join(root, "usr", "bin", "bash.exe")
        if not os.path.isfile(bash):
            continue
        for subdir, msystem, compiler_names in toolchains:
            toolchain_bin = os.path.join(root, subdir, "bin")
            if any(os.path.isfile(os.path.join(toolchain_bin, item)) for item in compiler_names):
                return os.path.abspath(bash), os.path.abspath(toolchain_bin), msystem
    # Preserve custom MSYS2 layouts that expose GCC/Clang on PATH, but do not
    # mistake an ordinary Git Bash installation for an MSYS2 build toolchain.
    if path_bash and re.search(r"(?i)\\msys(?:32|64|2)?\\", os.path.normpath(path_bash)):
        if shutil.which("gcc") or shutil.which("clang"):
            return os.path.abspath(path_bash), None, None
    return None, None, None


def _windows_ffmpeg_toolchain_preference() -> str:
    requested = os.environ.get("DOWNLOADER_FFMPEG_TOOLCHAIN", "auto").strip().lower()
    return requested if requested in {"auto", "msvc", "msys2"} else "invalid"

def _windows_msvc_x64_bin_dirs(env: dict[str, str], installations: Iterable[str] = ()) -> list[str]:
    """Find x64 MSVC compiler directories without relying on the process PATH."""
    candidates: list[str] = []

    def add_tool_root(root: str) -> None:
        if not root:
            return
        root = os.path.abspath(os.path.expandvars(root.strip().strip('"')))
        # VCToolsInstallDir points directly at the versioned MSVC directory.
        for host in ("Hostx64", "Hostx86"):
            candidates.append(os.path.join(root, "bin", host, "x64"))
        # VSINSTALLDIR / installationPath point at the VS instance root.
        vc_tools = os.path.join(root, "VC", "Tools", "MSVC")
        if os.path.isdir(vc_tools):
            try:
                versions = sorted(
                    (entry.path for entry in os.scandir(vc_tools) if entry.is_dir()),
                    reverse=True,
                )
            except OSError:
                versions = []
            for version_dir in versions:
                for host in ("Hostx64", "Hostx86"):
                    candidates.append(os.path.join(version_dir, "bin", host, "x64"))
        # VCINSTALLDIR points at the VC directory itself.
        if os.path.basename(os.path.normpath(root)).casefold() == "vc":
            tools_root = os.path.join(root, "Tools", "MSVC")
            if os.path.isdir(tools_root):
                try:
                    versions = sorted(
                        (entry.path for entry in os.scandir(tools_root) if entry.is_dir()),
                        reverse=True,
                    )
                except OSError:
                    versions = []
                for version_dir in versions:
                    for host in ("Hostx64", "Hostx86"):
                        candidates.append(os.path.join(version_dir, "bin", host, "x64"))

    add_tool_root(env.get("VCToolsInstallDir", ""))
    add_tool_root(env.get("VSINSTALLDIR", ""))
    add_tool_root(env.get("VCINSTALLDIR", ""))
    for installation in installations:
        add_tool_root(installation)

    result: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        normalized = os.path.normcase(os.path.abspath(candidate))
        if normalized in seen:
            continue
        seen.add(normalized)
        if all(os.path.isfile(os.path.join(candidate, name)) for name in ("cl.exe", "link.exe", "nmake.exe")):
            result.append(os.path.abspath(candidate))
    return result


def _windows_env_from_dump(output: str, base: dict[str, str], marker: str) -> Optional[dict[str, str]]:
    """Parse an environment dump emitted after a VS shell has initialized."""
    lines = output.splitlines()
    try:
        marker_index = lines.index(marker)
    except ValueError:
        return None
    loaded = base.copy()
    for line in lines[marker_index + 1:]:
        key, separator, value = line.partition("=")
        # cmd.exe's set output can include pseudo variables such as =C:; skip those.
        if separator and key and not key.startswith("="):
            loaded[key] = value
    return loaded


def _windows_msvc_tools_ready(env: dict[str, str]) -> bool:
    return all(
        shutil.which(name, path=env.get("PATH", ""))
        for name in ("cl.exe", "link.exe", "nmake.exe")
    )


def _find_windows_msvc_environment(log=None) -> Optional[dict[str, str]]:
    """Return an x64 MSVC environment, using Developer PowerShell when needed.

    The Visual Studio compiler is not required to be in the user's/global PATH.
    Its environment is initialized in a child process and returned to this
    process as a private build environment.
    """
    env = os.environ.copy()
    target_arch = env.get("VSCMD_ARG_TGT_ARCH", "").strip().lower()
    compiler_path = shutil.which("cl.exe", path=env.get("PATH", "")) or ""
    compiler_is_x64 = bool(re.search(r"(?i)\\Host(?:x64|x86)\\x64\\", compiler_path))

    # A Developer PowerShell session normally sets these variables. Recover the
    # compiler directory from VCToolsInstallDir even when PATH was customized.
    existing_tool_dirs = _windows_msvc_x64_bin_dirs(env)
    if existing_tool_dirs:
        env["PATH"] = os.pathsep.join(existing_tool_dirs + [env.get("PATH", "")])
    if _windows_msvc_tools_ready(env):
        target_arch = env.get("VSCMD_ARG_TGT_ARCH", "").strip().lower()
        compiler_path = shutil.which("cl.exe", path=env.get("PATH", "")) or ""
        compiler_is_x64 = bool(re.search(r"(?i)\\Host(?:x64|x86)\\x64\\", compiler_path))
        if target_arch in {"x64", "amd64"} or compiler_is_x64:
            if log:
                log("Using the active Visual Studio Developer PowerShell x64 environment.")
            return env

    program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    vswhere_candidates = [
        os.path.join(program_files_x86, "Microsoft Visual Studio", "Installer", "vswhere.exe"),
    ]
    vswhere = next((item for item in vswhere_candidates if os.path.isfile(item)), None)
    installations: list[str] = []

    # Prefer the Visual Studio instance already associated with this process,
    # then ask vswhere for every instance containing the C++ toolset.
    for key in ("VSINSTALLDIR",):
        value = env.get(key)
        if value:
            installations.append(value)
    vc_install = env.get("VCINSTALLDIR")
    if vc_install:
        installations.append(os.path.dirname(os.path.normpath(vc_install)))

    if vswhere:
        try:
            result = subprocess.run(
                [vswhere, "-all", "-products", "*", "-requires",
                 "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=15, check=False,
            )
            if result.returncode == 0:
                installations.extend(line.strip() for line in result.stdout.splitlines() if line.strip())
        except Exception as exc:
            if log:
                log(f"WARNING: vswhere could not enumerate Visual Studio installations: {exc}")

    visual_studio_roots = {
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Microsoft Visual Studio"),
        os.path.join(program_files_x86, "Microsoft Visual Studio"),
    }
    for visual_studio_root in visual_studio_roots:
        try:
            year_dirs = [
                entry.path for entry in os.scandir(visual_studio_root)
                if entry.is_dir()
            ]
        except OSError:
            continue
        for year_dir in year_dirs:
            try:
                edition_dirs = [
                    entry.path for entry in os.scandir(year_dir)
                    if entry.is_dir()
                ]
            except OSError:
                continue
            installations.extend(edition_dirs)

    # De-duplicate while preserving the best-first order.
    unique_installations: list[str] = []
    seen_installations: set[str] = set()
    for installation in installations:
        normalized = os.path.normcase(os.path.abspath(installation))
        if normalized not in seen_installations:
            seen_installations.add(normalized)
            unique_installations.append(os.path.abspath(installation))

    if not unique_installations:
        if log:
            log("ERROR: No Visual Studio installation with the MSVC C++ toolset was found by vswhere.")
        return None

    cmd_exe = shutil.which("cmd.exe", path=env.get("PATH", "")) or os.path.join(
        os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe"
    )
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    powershell = shutil.which("powershell.exe", path=env.get("PATH", "")) or os.path.join(
        system_root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
    )

    for installation in unique_installations:
        launch_dev_shell = os.path.join(installation, "Common7", "Tools", "Launch-VsDevShell.ps1")
        vsdevcmd = os.path.join(installation, "Common7", "Tools", "VsDevCmd.bat")
        vcvars64 = os.path.join(installation, "VC", "Auxiliary", "Build", "vcvars64.bat")

        # First use the same PowerShell entry point as the "Developer PowerShell
        # for Visual Studio" shortcut. This does not change the system/user PATH.
        if os.path.isfile(launch_dev_shell) and os.path.isfile(powershell):
            marker = "__DOWNLOADER_VSDEV_ENV_BEGIN__"
            script = (
                "$ErrorActionPreference = 'Stop'; "
                f"& '{launch_dev_shell.replace(chr(39), chr(39) + chr(39))}' "
                "-Arch amd64 -HostArch amd64 -SkipAutomaticLocation; "
                f"[Console]::Out.WriteLine('{marker}'); "
                "Get-ChildItem Env: | ForEach-Object { "
                "[Console]::Out.WriteLine(('{0}={1}' -f $_.Name, $_.Value)) }"
            )
            encoded_script = base64.b64encode(script.encode("utf-16le")).decode("ascii")
            try:
                result = subprocess.run(
                    [powershell, "-NoLogo", "-NoProfile", "-NonInteractive",
                     "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded_script],
                    env=env, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=90, check=False,
                )
                if result.returncode == 0:
                    loaded = _windows_env_from_dump(result.stdout, env, marker)
                    if loaded:
                        tool_dirs = _windows_msvc_x64_bin_dirs(loaded, (installation,))
                        if tool_dirs:
                            loaded["PATH"] = os.pathsep.join(tool_dirs + [loaded.get("PATH", "")])
                        if _windows_msvc_tools_ready(loaded):
                            if log:
                                log(f"Initialized Visual Studio Developer PowerShell x64 from: {launch_dev_shell}")
                            return loaded
                elif log:
                    detail = (result.stderr or result.stdout or "").strip().splitlines()
                    if detail:
                        log(f"WARNING: Developer PowerShell initialization failed: {detail[-1]}")
            except Exception as exc:
                if log:
                    log(f"WARNING: Could not launch Visual Studio Developer PowerShell: {exc}")

        # VsDevCmd is the command-line backend used by Visual Studio's developer
        # shells; vcvars64 is retained as a compatibility fallback.
        setup_script = vsdevcmd if os.path.isfile(vsdevcmd) else vcvars64
        if not os.path.isfile(setup_script):
            continue

        batch_path = None
        marker = "__DOWNLOADER_VSDEV_ENV_BEGIN__"
        try:
            temp_dir = os.path.join(BINARIES_DIR, "build-temp")
            os.makedirs(temp_dir, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".bat", prefix="downloader-vsdev-",
                encoding="utf-8", newline="\r\n", delete=False,
                dir=temp_dir,
            ) as batch:
                batch_path = batch.name
                if setup_script.lower().endswith("vsdevcmd.bat"):
                    batch.write(f'@echo off\r\ncall "{setup_script}" -no_logo -arch=amd64 -host_arch=amd64 >nul\r\n')
                else:
                    batch.write(f'@echo off\r\ncall "{setup_script}" >nul\r\n')
                batch.write('if errorlevel 1 exit /b %errorlevel%\r\n')
                batch.write(f'echo {marker}\r\n')
                batch.write("set\r\n")
            result = subprocess.run(
                [cmd_exe, "/d", "/c", batch_path], env=env,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=90, check=False,
            )
            if result.returncode != 0:
                if log:
                    detail = (result.stderr or result.stdout or "").strip().splitlines()
                    if detail:
                        log(f"WARNING: Visual Studio command-line environment initialization failed: {detail[-1]}")
                continue
            loaded = _windows_env_from_dump(result.stdout, env, marker)
            if not loaded:
                continue
            tool_dirs = _windows_msvc_x64_bin_dirs(loaded, (installation,))
            if tool_dirs:
                loaded["PATH"] = os.pathsep.join(tool_dirs + [loaded.get("PATH", "")])
            if _windows_msvc_tools_ready(loaded):
                if log:
                    log(f"Initialized Visual Studio x64 build environment from: {setup_script}")
                return loaded
        except Exception as exc:
            if log:
                log(f"WARNING: Could not initialize the Visual Studio build environment: {exc}")
        finally:
            if batch_path:
                try:
                    os.remove(batch_path)
                except OSError:
                    pass

    if log:
        log(
            "ERROR: Visual Studio was found, but its x64 Developer PowerShell environment "
            "did not expose cl.exe, link.exe, and nmake.exe. Verify the Desktop development "
            "with C++ workload and the x64/x86 build tools are installed."
        )
    return None

def _windows_msys2_roots(env: Optional[dict[str, str]] = None) -> list[str]:
    """Return likely MSYS2 roots, including roots inferred from an active Bash path."""
    environment = env or os.environ
    roots: list[str] = []
    for value in (
        environment.get("MSYS2_ROOT"),
        environment.get("MSYS_ROOT"),
        r"C:\msys64",
        r"C:\tools\msys64",
        r"C:\msys32",
    ):
        if value:
            normalized = os.path.abspath(os.path.expandvars(value.strip().strip('"')))
            if normalized not in roots:
                roots.append(normalized)

    for path_value in (environment.get("PATH", ""), os.environ.get("PATH", "")):
        for directory in path_value.split(os.pathsep):
            if not directory:
                continue
            candidate = os.path.join(directory.strip('"'), "bash.exe")
            if not os.path.isfile(candidate):
                continue
            normalized = os.path.normpath(candidate)
            if re.search(r"(?i)\\usr\\bin\\bash\.exe$", normalized):
                root = os.path.dirname(os.path.dirname(os.path.dirname(normalized)))
                if root not in roots:
                    roots.insert(0, root)
    return roots


def _find_windows_non_msys_bash() -> tuple[Optional[str], Optional[str]]:
    """Find Git Bash or Cygwin Bash, excluding MSYS2."""
    roots: list[str] = []
    for value in (
        os.environ.get("GIT_FOR_WINDOWS_HOME"),
        r"C:\Program Files\Git",
        r"C:\Program Files (x86)\Git",
        r"C:\tools\Git",
        r"C:\cygwin64",
    ):
        if value and value not in roots:
            roots.append(value)
    bash_candidates: list[tuple[str, str]] = []
    for root in roots:
        for relative in (
            os.path.join("bin", "bash.exe"),
            os.path.join("usr", "bin", "bash.exe"),
            os.path.join("bin", "bash"),
        ):
            candidate = os.path.join(root, relative)
            if os.path.isfile(candidate):
                usr_bin = os.path.join(root, "usr", "bin")
                bash_candidates.append((os.path.abspath(candidate), os.path.abspath(usr_bin)))
    path_bash = shutil.which("bash.exe") or shutil.which("bash")
    if path_bash and not re.search(r"(?i)\\msys(?:32|64|2)?\\", os.path.normpath(path_bash)):
        normalized_bash = os.path.normpath(path_bash)
        if re.search(r"(?i)\\usr\\bin\\bash(?:\.exe)?$", normalized_bash):
            root = os.path.dirname(os.path.dirname(os.path.dirname(normalized_bash)))
            usr_bin = os.path.dirname(normalized_bash)
        else:
            root = os.path.dirname(os.path.dirname(normalized_bash))
            usr_bin = os.path.join(root, "usr", "bin")
        bash_candidates.append((os.path.abspath(path_bash), os.path.abspath(usr_bin)))
    for bash, usr_bin in bash_candidates:
        if not re.search(r"(?i)\\msys(?:32|64|2)?\\", os.path.normpath(bash)):
            return bash, usr_bin
    return None, None


def _find_windows_bash_for_msvc(env: dict[str, str]) -> tuple[Optional[str], Optional[str], bool]:
    """Find Bash for FFmpeg configure; MSYS2 Bash is valid with an MSVC compiler."""
    # Prefer a complete MSYS2 shell-utility pair when its GNU Make is present.
    for root in _windows_msys2_roots(env):
        usr_bin = os.path.join(root, "usr", "bin")
        bash = os.path.join(usr_bin, "bash.exe")
        make = os.path.join(usr_bin, "make.exe")
        if os.path.isfile(bash) and os.path.isfile(make):
            return os.path.abspath(bash), os.path.abspath(usr_bin), True

    # Prefer an MSYS2 base shell over Git Bash when it exists, even if make
    # needs installing. This keeps the shell and its POSIX utility runtime paired.
    for root in _windows_msys2_roots(env):
        usr_bin = os.path.join(root, "usr", "bin")
        bash = os.path.join(usr_bin, "bash.exe")
        if os.path.isfile(bash):
            return os.path.abspath(bash), os.path.abspath(usr_bin), True

    # Git for Windows and Cygwin are also suitable shells when GNU Make is
    # available in their utility directory or elsewhere on the build PATH.
    bash, usr_bin = _find_windows_non_msys_bash()
    if bash:
        return bash, usr_bin, False

    path_bash = shutil.which("bash.exe", path=env.get("PATH", "")) or shutil.which(
        "bash", path=env.get("PATH", "")
    )
    if path_bash:
        normalized = os.path.normpath(path_bash)
        if re.search(r"(?i)\\usr\\bin\\bash(?:\.exe)?$", normalized):
            usr_bin = os.path.dirname(normalized)
        else:
            usr_bin = os.path.join(os.path.dirname(os.path.dirname(normalized)), "usr", "bin")
        is_msys = bool(re.search(r"(?i)\\msys(?:32|64|2)?\\", normalized))
        return os.path.abspath(path_bash), os.path.abspath(usr_bin), is_msys
    return None, None, False


def _is_gnu_make_executable(candidate: str, env: dict[str, str]) -> bool:
    """Reject NMAKE and unrelated executables accidentally named make.exe."""
    try:
        result = subprocess.run(
            [candidate, "--version"], env=env, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=10, check=False,
        )
    except Exception:
        return False
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    return result.returncode == 0 and "GNU Make" in output


def _find_windows_gnu_make(env: dict[str, str], shell_usr_bin: Optional[str]) -> Optional[str]:
    candidates: list[str] = []
    explicit = os.environ.get("DOWNLOADER_GNU_MAKE") or env.get("DOWNLOADER_GNU_MAKE")
    if explicit:
        explicit = os.path.expandvars(explicit.strip().strip('"'))
        explicit_path = shutil.which(explicit, path=env.get("PATH", "")) if not os.path.isabs(explicit) else explicit
        candidates.append(explicit_path or explicit)
    if shell_usr_bin:
        candidates.extend((
            os.path.join(shell_usr_bin, "make.exe"),
            os.path.join(shell_usr_bin, "make"),
        ))
    for root in _windows_msys2_roots(env):
        candidates.append(os.path.join(root, "usr", "bin", "make.exe"))
    for name in ("make.exe", "make"):
        found = shutil.which(name, path=env.get("PATH", ""))
        if found:
            candidates.append(found)

    seen: set[str] = set()
    for candidate in candidates:
        if not candidate:
            continue
        candidate = os.path.abspath(os.path.expandvars(candidate.strip().strip('"')))
        normalized = os.path.normcase(candidate)
        if normalized in seen:
            continue
        seen.add(normalized)
        if os.path.isfile(candidate) and _is_gnu_make_executable(candidate, env):
            return candidate
    return None


def _install_msys2_gnu_make_if_available(
    bash: str, shell_usr_bin: Optional[str], env: dict[str, str], log,
) -> bool:
    """Install MSYS2's GNU Make package when an MSYS2 shell exists but make does not."""
    if not shell_usr_bin:
        return False
    # Requiring pacman.exe is a stronger and custom-layout-safe MSYS2 check
    # than relying on the installation directory's name.
    pacman = os.path.join(shell_usr_bin, "pacman.exe")
    if not os.path.isfile(pacman):
        return False

    msys_env = env.copy()
    msys_env["MSYSTEM"] = "MSYS"
    msys_env["MSYS2_PATH_TYPE"] = "inherit"
    msys_env["CHERE_INVOKING"] = "1"
    msys_env["PATH"] = os.pathsep.join((shell_usr_bin, msys_env.get("PATH", "")))
    log("GNU Make is missing from the detected MSYS2 installation; installing its 'make' package...")
    code = _run_streamed_process(
        [bash, "-lc", "pacman -S --needed --noconfirm make"], log, env=msys_env,
    )
    return code == 0 and os.path.isfile(os.path.join(shell_usr_bin, "make.exe"))


def _find_windows_msvc_build_tools(log=None) -> Optional[tuple[str, str, dict[str, str], str]]:
    env = _find_windows_msvc_environment(log)
    if not env:
        return None

    bash, shell_usr_bin, is_msys = _find_windows_bash_for_msvc(env)
    if not bash:
        if log:
            log(
                "ERROR: MSVC is initialized, but Bash was not found. FFmpeg configure needs "
                "a POSIX shell; install Git for Windows or MSYS2."
            )
        return None

    make = _find_windows_gnu_make(env, shell_usr_bin)
    if not make and is_msys:
        _install_msys2_gnu_make_if_available(bash, shell_usr_bin, env, log)
        make = _find_windows_gnu_make(env, shell_usr_bin)
    if not make:
        if log:
            log(
                "ERROR: MSVC is initialized, but GNU Make was not found. FFmpeg's build "
                "system requires GNU Make (NMAKE is not a substitute). Install it with "
                "MSYS2 'pacman -S make', or set DOWNLOADER_GNU_MAKE to the full make.exe path."
            )
        return None

    # Keep Visual Studio's compiler and linker ahead of shell utilities: Git/MSYS
    # may ship a coreutils executable named link.exe which must not shadow MSVC LINK.
    msvc_tool_dirs: list[str] = []
    for executable in ("cl.exe", "link.exe", "nmake.exe"):
        found = shutil.which(executable, path=env.get("PATH", ""))
        if found:
            directory = os.path.dirname(found)
            if directory not in msvc_tool_dirs:
                msvc_tool_dirs.append(directory)
    path_parts = msvc_tool_dirs + [os.path.dirname(make), shell_usr_bin or ""]
    deduplicated_path_parts: list[str] = []
    seen_path_parts: set[str] = set()
    for part in path_parts:
        if not part:
            continue
        normalized = os.path.normcase(os.path.abspath(part))
        if normalized not in seen_path_parts:
            seen_path_parts.add(normalized)
            deduplicated_path_parts.append(os.path.abspath(part))
    env["PATH"] = os.pathsep.join(deduplicated_path_parts + [env.get("PATH", "")])

    if is_msys:
        # Use MSYS2's POSIX utilities only. The compiler remains Visual Studio's
        # cl.exe/link.exe; do not select a MinGW/UCRT64 compiler environment.
        env["MSYSTEM"] = "MSYS"
        env["MSYS2_PATH_TYPE"] = "inherit"
        env["CHERE_INVOKING"] = "1"

    if not all(shutil.which(name, path=env.get("PATH", "")) for name in ("cl.exe", "link.exe", "nmake.exe")):
        if log:
            log("ERROR: The initialized build environment lost one or more MSVC tools after PATH setup.")
        return None

    if log:
        log(f"FFmpeg MSVC shell: {bash}")
        log(f"FFmpeg GNU Make: {make}")
        if is_msys:
            log("Using MSYS2 Bash/Make as build utilities only; compilation remains native MSVC.")
    return bash, make, env, shell_usr_bin or ""

def _prepare_msvc_lame(workspace: str, env: dict[str, str], log) -> Optional[tuple[str, str, str]]:
    """Build a matching x64 LAME DLL/import library with the active MSVC toolchain."""
    if not _prepare_git_dependency(
        LAME_SOURCE_DIR, "https://github.com/lameproject/lame.git",
        "Makefile.MSVC", "LAME MP3 encoder source", log,
    ):
        log("ERROR: Could not prepare the MSVC-compatible LAME source required for MP3 encoding.")
        return None
    nmake = shutil.which("nmake.exe", path=env.get("PATH")) or shutil.which("nmake", path=env.get("PATH"))
    if not nmake:
        log("ERROR: NMAKE was not found in the initialized Visual Studio environment.")
        return None
    log("Building the required LAME MP3 encoder with MSVC (x64, no external assembler)...")
    command = [
        nmake, "/nologo", "/f", "Makefile.MSVC", "libmp3lame.dll",
        "MSVCVER=Win64", "MACHINE=/machine:X64", "ASM=NO",
    ]
    if _run_streamed_process(command, log, cwd=LAME_SOURCE_DIR, env=env) != 0:
        log("ERROR: LAME could not be built with this MSVC toolset; MP3 encoding remains required by this application.")
        return None

    output_dir = os.path.join(LAME_SOURCE_DIR, "output")
    header_candidates = (
        os.path.join(LAME_SOURCE_DIR, "include", "lame", "lame.h"),
        os.path.join(LAME_SOURCE_DIR, "include", "lame.h"),
    )
    header = next((item for item in header_candidates if os.path.isfile(item)), None)
    import_library = os.path.join(output_dir, "libmp3lame.lib")
    runtime_dll = os.path.join(output_dir, "libmp3lame.dll")
    if not header or not os.path.isfile(import_library) or not os.path.isfile(runtime_dll):
        log(
            "ERROR: The MSVC LAME build did not produce its expected header, "
            "libmp3lame.lib import library, and libmp3lame.dll runtime."
        )
        return None

    staged_root = os.path.join(workspace, "_downloader_deps", "lame")
    include_dir = os.path.join(staged_root, "include")
    lib_dir = os.path.join(staged_root, "lib")
    try:
        os.makedirs(os.path.join(include_dir, "lame"), exist_ok=True)
        os.makedirs(lib_dir, exist_ok=True)
        shutil.copy2(header, os.path.join(include_dir, "lame", "lame.h"))
        # LAME's MSVC makefile names the import library libmp3lame.lib,
        # but FFmpeg's MSVC linker wrapper resolves -lmp3lame as mp3lame.lib.
        # Stage both names so FFmpeg's configure-time link test can find it.
        shutil.copy2(import_library, os.path.join(lib_dir, "libmp3lame.lib"))
        shutil.copy2(import_library, os.path.join(lib_dir, "mp3lame.lib"))
    except OSError as exc:
        log(f"ERROR: Could not stage the MSVC LAME headers/library: {exc}")
        return None
    log("Staged MSVC LAME import library as both libmp3lame.lib and mp3lame.lib.")
    log("MSVC-compatible LAME header, import library, and runtime DLL are ready.")
    return ("_downloader_deps/lame/include", "_downloader_deps/lame/lib", runtime_dll)


def _git_checkout_ready(path: str, required_relpath: str) -> bool:
    return os.path.isfile(os.path.join(path, *required_relpath.split("/")))


def _git_worktree_root(git: str, path: str) -> Optional[str]:
    """Return the actual Git worktree root for a path, not merely whether it is inside Git."""
    code, output = _run_update_command(
        [git, "rev-parse", "--show-toplevel"], timeout=30, cwd=path,
    )
    if code != 0 or not output.strip():
        return None
    return os.path.normcase(os.path.realpath(os.path.abspath(output.strip())))


def _normalized_path(path: str) -> str:
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def _app_tracks_subtree_file(git: str, prefix: str, required_relpath: str) -> bool:
    """Check that the expected source file is tracked by the parent application repository."""
    tracked_path = "/".join(part for part in (prefix.replace("\\", "/"), required_relpath) if part)
    code, _ = _run_update_command(
        [git, "ls-files", "--error-unmatch", "--", tracked_path],
        timeout=30, cwd=APP_SOURCE_DIR,
    )
    return code == 0


def _app_has_subtree_history(git: str, prefix: str) -> bool:
    """Require Git subtree metadata so a copied directory is not mistaken for an updateable subtree."""
    code, output = _run_update_command(
        [git, "log", "--all", "--format=%H", f"--grep=git-subtree-dir: {prefix}"],
        timeout=30, cwd=APP_SOURCE_DIR,
    )
    return code == 0 and bool(output.strip())


def _prepare_git_dependency(path: str, url: str, required_relpath: str, label: str, log) -> bool:
    git = shutil.which("git")
    if _git_checkout_ready(path, required_relpath):
        if git and os.path.isdir(os.path.join(path, ".git")):
            code, output = _run_update_command([git, "pull", "--ff-only"], timeout=180, cwd=path)
            if code == 0:
                log(f"{label}: source checkout is up to date.")
            else:
                log(f"WARNING: {label} could not be updated; using the existing checkout.")
                if output:
                    log(output.splitlines()[-1])
        return True
    if not git:
        log(f"WARNING: Git is required to fetch {label}.")
        return False
    if os.path.exists(path):
        log(f"WARNING: {path} exists but is not a valid {label} checkout.")
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    log(f"Cloning {label} into {path}...")
    code = _run_streamed_process([git, "clone", "--depth", "1", url, path], log)
    return code == 0 and _git_checkout_ready(path, required_relpath)


def _pull_git_subtree(git: str, prefix: str, url: str, branch: str = "master") -> tuple[bool, str]:
    code, output = _run_update_command(
        [git, "subtree", "pull", "--prefix=" + prefix, url, branch, "--squash"],
        timeout=900,
        cwd=APP_SOURCE_DIR,
    )
    return code == 0, output


def _canonical_git_url(value: str) -> str:
    """Normalize common Git URL spellings for safe origin validation."""
    normalized = str(value or "").strip().rstrip("/").lower()
    if normalized.endswith(".git"):
        normalized = normalized[:-4]
    return normalized


def _git_origin_matches(git: str, path: str, urls: str | Iterable[str]) -> bool:
    code, output = _run_update_command(
        [git, "remote", "get-url", "origin"], timeout=15, cwd=path,
    )
    if code != 0 or not output.strip():
        return False
    allowed = (urls,) if isinstance(urls, str) else tuple(urls)
    actual = _canonical_git_url(output.splitlines()[-1])
    return actual in {_canonical_git_url(item) for item in allowed}


def _clear_empty_checkout_destination(path: str, label: str, log) -> bool:
    """Remove only an empty directory left by a failed first-run Git operation."""
    if not os.path.isdir(path) or os.path.islink(path):
        return True
    try:
        if os.listdir(path):
            return True
        os.rmdir(path)
        log(f"Removed the empty {label} destination left by an earlier incomplete setup.")
        return True
    except OSError as exc:
        log(f"ERROR: Could not clear the empty {label} destination at {path}: {exc}")
        return False


def _clone_upstream_checkout(
    git: str, path: str, urls: str | Iterable[str], required_relpath: str,
    label: str, log, branch: str = "master",
) -> bool:
    """Clone an upstream project into binaries/ without modifying the app Git repository."""
    candidates = (urls,) if isinstance(urls, str) else tuple(urls)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for repo_url in candidates:
        log(f"Cloning {label} into {path} from {repo_url}...")
        code = _run_streamed_process(
            [git, "clone", "--depth", "1", "--branch", branch, repo_url, path], log,
        )
        if code == 0 and _git_checkout_ready(path, required_relpath):
            log(f"{label} source checkout created successfully.")
            return True
        # The destination did not exist before this function was called, so a
        # partial directory created by this failed clone is safe to remove.
        if os.path.isdir(path) and not os.path.islink(path):
            try:
                shutil.rmtree(path)
            except OSError as exc:
                log(f"ERROR: Could not remove incomplete {label} clone at {path}: {exc}")
                return False
        elif os.path.exists(path):
            try:
                os.remove(path)
            except OSError as exc:
                log(f"ERROR: Could not remove incomplete {label} clone at {path}: {exc}")
                return False
    log(f"ERROR: Could not clone {label} from any configured upstream URL.")
    return False


def _ensure_upstream_git_checkout(
    path: str, urls: str | Iterable[str], required_relpath: str,
    label: str, log, branch: str = "master",
) -> bool:
    """Ensure source exists, without requiring a clean parent app worktree or Git subtree."""
    git = shutil.which("git")
    if not _clear_empty_checkout_destination(path, label, log):
        return False
    if _git_checkout_ready(path, required_relpath):
        if not git:
            log(f"WARNING: Git was not found; using the existing {label} source without update support.")
            return True

        actual_root = _git_worktree_root(git, path)
        if actual_root == _normalized_path(path):
            if not _git_origin_matches(git, path, urls):
                log(
                    f"WARNING: {label} exists as a Git checkout, but its origin does not match the configured upstream. "
                    "The existing source will be used without changing its remote."
                )
            else:
                log(f"{label} independent Git checkout is present at {path}.")
            return True

        if actual_root == _normalized_path(APP_SOURCE_DIR):
            prefix = os.path.relpath(path, APP_SOURCE_DIR).replace(os.sep, "/")
            if _app_tracks_subtree_file(git, prefix, required_relpath):
                log(
                    f"Using the existing {label} source tracked by the application repository. "
                    "No parent-repository changes are required."
                )
                return True
            log(f"ERROR: {label} is inside the app Git worktree but is not tracked by it.")
            return False

        if actual_root is None:
            log(
                f"WARNING: {label} source exists but is not a Git checkout; "
                "using it without automatic upstream updates."
            )
            return True
        log(f"ERROR: {label} source belongs to an unexpected Git worktree: {actual_root}")
        return False

    if os.path.exists(path):
        log(f"ERROR: {path} exists but does not contain a valid {label} source checkout.")
        return False
    if not git:
        log(f"ERROR: Git was not found, so {label} cannot be cloned.")
        return False
    return _clone_upstream_checkout(git, path, urls, required_relpath, label, log, branch)


def _msys2_package_prefix(msystem: Optional[str]) -> Optional[str]:
    return {
        "UCRT64": "mingw-w64-ucrt-x86_64",
        "MINGW64": "mingw-w64-x86_64",
        "CLANG64": "mingw-w64-clang-x86_64",
    }.get(msystem or "")


def _prepare_windows_hardware_build_dependencies(
    bash: str, toolchain_bin: Optional[str], msystem: Optional[str],
    env: dict[str, str], log,
) -> None:
    package_prefix = _msys2_package_prefix(msystem)
    if not package_prefix or not toolchain_bin:
        log(
            "WARNING: A recognized MSYS2 MinGW/UCRT64 environment was not detected; "
            "automatic NVIDIA/Intel MSYS2 build dependency installation is unavailable."
        )
        return
    msys_root = os.path.dirname(os.path.dirname(toolchain_bin))
    pacman = os.path.join(msys_root, "usr", "bin", "pacman.exe")
    if not os.path.isfile(pacman):
        log("WARNING: MSYS2 pacman was not found; using whatever hardware SDK headers are already installed.")
        return
    packages = [
        f"{package_prefix}-pkgconf",
        f"{package_prefix}-ffnvcodec-headers",
        f"{package_prefix}-libvpl",
        f"{package_prefix}-lame",
        f"{package_prefix}-opus",
        f"{package_prefix}-libx264",
        f"{package_prefix}-x265",
        f"{package_prefix}-libvpx",
        f"{package_prefix}-aom",
    ]
    log("Ensuring FFmpeg hardware and external codec build dependencies are installed in MSYS2...")
    code = _run_streamed_process(
        [bash, "-lc", "pacman -S --needed --noconfirm " + " ".join(packages)],
        log, env=env,
    )
    if code != 0:
        log(
            "WARNING: Some MSYS2 GPU build dependencies could not be installed. "
            "FFmpeg will still configure with every dependency that is available."
        )


def _windows_ffmpeg_build_workspace(log) -> Optional[str]:
    """Use binaries/ffmpeg-build itself as the Windows FFmpeg object/build tree."""
    candidate = os.path.abspath(FFMPEG_OUTPUT_DIR)
    try:
        os.makedirs(candidate, exist_ok=True)
        log(f"Using the FFmpeg build directory directly (no copied workspace): {candidate}")
        return candidate
    except OSError as exc:
        log(f"ERROR: Could not create FFmpeg build directory: {exc}")
        return None


def _prepare_windows_ffmpeg_workspace(log) -> Optional[str]:
    """Prepare the real build directory without copying the FFmpeg source tree."""
    build_dir = _windows_ffmpeg_build_workspace(log)
    if not build_dir:
        return None
    configure = os.path.join(FFMPEG_SOURCE_DIR, "configure")
    if not os.path.isfile(configure):
        log(f"ERROR: FFmpeg source configure script is missing: {configure}")
        return None
    obsolete_workspace = os.path.join(build_dir, "workspace")
    if os.path.isdir(obsolete_workspace):
        try:
            shutil.rmtree(obsolete_workspace)
            log("Removed the obsolete copied FFmpeg workspace; compilation now runs directly in ffmpeg-build.")
        except OSError as exc:
            log(f"ERROR: Could not remove obsolete FFmpeg workspace: {exc}")
            return None
    log(f"FFmpeg source (read-only build input): {FFMPEG_SOURCE_DIR}")
    log(f"FFmpeg object files, generated headers and makefiles: {build_dir}")
    return build_dir


def _parse_amf_header_version(version_header: str) -> Optional[tuple[int, int, int, int]]:
    try:
        text = Path(version_header).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    values: list[int] = []
    for macro in ("AMF_VERSION_MAJOR", "AMF_VERSION_MINOR",
                  "AMF_VERSION_RELEASE", "AMF_VERSION_BUILD_NUM"):
        match = re.search(rf"^\s*#\s*define\s+{macro}\s+(\d+)", text, re.MULTILINE)
        if not match:
            return None
        values.append(int(match.group(1)))
    return tuple(values)  # type: ignore[return-value]


def _ffmpeg_required_amf_version(configure_path: str) -> Optional[tuple[int, int, int, int]]:
    try:
        text = Path(configure_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = re.search(
        r'check_cpp_condition\s+amf\s+"AMF/core/Version\.h"[\s\\]+.*?>=\s*(0x[0-9A-Fa-f]+)',
        text, re.DOTALL,
    )
    if not match:
        return None
    packed = int(match.group(1), 16)
    return (
        (packed >> 48) & 0xFFFF,
        (packed >> 32) & 0xFFFF,
        (packed >> 16) & 0xFFFF,
        packed & 0xFFFF,
    )


def _format_version(version: Optional[tuple[int, int, int, int]]) -> str:
    return ".".join(str(part) for part in version) if version else "unknown"


def _prepare_windows_amf_headers(workspace: str, log) -> Optional[str]:
    os.makedirs(DEPENDENCIES_DIR, exist_ok=True)
    if not _prepare_git_dependency(
        AMF_SOURCE_DIR,
        "https://github.com/GPUOpen-LibrariesAndSDKs/AMF.git",
        "amf/public/include/core/Version.h",
        "AMD AMF SDK headers", log,
    ):
        log(
            "WARNING: Current AMD AMF headers could not be prepared. "
            "FFmpeg will continue without forcing AMF instead of aborting the whole build."
        )
        return None
    source_headers = os.path.join(AMF_SOURCE_DIR, "amf", "public", "include")
    source_version_header = os.path.join(source_headers, "core", "Version.h")
    found_version = _parse_amf_header_version(source_version_header)
    required_version = _ffmpeg_required_amf_version(os.path.join(FFMPEG_SOURCE_DIR, "configure"))
    if found_version:
        log(f"AMD AMF SDK header version: {_format_version(found_version)}")
    if required_version:
        log(f"FFmpeg minimum AMF SDK version: {_format_version(required_version)}")
    if found_version and required_version and found_version < required_version:
        log(
            "WARNING: The checked-out AMD AMF headers are older than this FFmpeg checkout requires. "
            "AMF will be left to FFmpeg autodetection so the other GPU backends can still build."
        )
        return None
    staged_include = os.path.join(workspace, "_downloader_deps", "include")
    staged_amf = os.path.join(staged_include, "AMF")
    try:
        if os.path.isdir(staged_amf):
            shutil.rmtree(staged_amf)
        os.makedirs(staged_include, exist_ok=True)
        shutil.copytree(source_headers, staged_amf)
    except OSError as exc:
        log(f"WARNING: Could not stage current AMD AMF headers: {exc}")
        return None
    staged_header = os.path.join(staged_amf, "core", "Version.h")
    if not os.path.isfile(staged_header):
        log("WARNING: Staged AMD AMF Version.h is missing; AMF will not be forced.")
        return None
    short_staged_include = _windows_short_path(staged_include)
    log(f"Staged current AMD AMF headers in no-space FFmpeg workspace: {short_staged_include}")
    return short_staged_include


def _copy_msys_runtime_dependencies(staged_bin: str, toolchain_bin: Optional[str], log) -> None:
    if not toolchain_bin or not os.path.isdir(toolchain_bin):
        return
    objdump_candidates = [os.path.join(toolchain_bin, "objdump.exe"), shutil.which("objdump")]
    objdump = next((item for item in objdump_candidates if item and os.path.isfile(item)), None)
    if not objdump:
        log("WARNING: objdump was not found; external MinGW DLL dependencies could not be auto-collected.")
        return
    try:
        queue_paths = deque(
            os.path.join(staged_bin, name)
            for name in os.listdir(staged_bin)
            if name.lower().endswith((".exe", ".dll"))
            and os.path.isfile(os.path.join(staged_bin, name))
        )
    except OSError:
        return
    seen: set[str] = set()
    copied: list[str] = []
    while queue_paths:
        binary = queue_paths.popleft()
        key = os.path.normcase(os.path.abspath(binary))
        if key in seen:
            continue
        seen.add(key)
        try:
            proc = subprocess.run([objdump, "-p", binary], capture_output=True,
                                  text=True, timeout=30, check=False)
        except Exception:
            continue
        for raw_line in (proc.stdout or "").splitlines():
            match = re.search(r"DLL Name:\s*(.+?)\s*$", raw_line, re.IGNORECASE)
            if not match:
                continue
            dll_name = match.group(1).strip()
            if not dll_name.lower().endswith(".dll"):
                continue
            staged = os.path.join(staged_bin, dll_name)
            if os.path.isfile(staged):
                queue_paths.append(staged)
                continue
            source = os.path.join(toolchain_bin, dll_name)
            if not os.path.isfile(source):
                continue
            try:
                shutil.copy2(source, staged)
                copied.append(dll_name)
                queue_paths.append(staged)
            except OSError as exc:
                log(f"WARNING: Could not copy runtime dependency {dll_name}: {exc}")
    if copied:
        log("Copied MinGW runtime dependency DLL(s): " + ", ".join(sorted(set(copied), key=str.lower)))


def _preserve_windows_configure_log(workspace: str, log) -> Optional[str]:
    source = os.path.join(workspace, "ffbuild", "config.log")
    if not os.path.isfile(source):
        log(f"WARNING: FFmpeg configure log was not found in the build workspace: {source}")
        return None
    try:
        os.makedirs(FFMPEG_OUTPUT_DIR, exist_ok=True)
        shutil.copy2(source, FFMPEG_CONFIGURE_LOG)
        log(f"Saved FFmpeg configure log: {FFMPEG_CONFIGURE_LOG}")
        return FFMPEG_CONFIGURE_LOG
    except OSError as exc:
        log(f"WARNING: Could not save FFmpeg configure log: {exc}")
        return None


def _log_configure_failure_tail(path: Optional[str], log, max_lines: int = 80) -> None:
    if not path or not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            lines = handle.readlines()
    except OSError as exc:
        log(f"WARNING: Could not read saved configure log: {exc}")
        return
    if not lines:
        return
    log(f"--- FFmpeg configure.log tail (last {min(max_lines, len(lines))} lines) ---")
    for line in lines[-max_lines:]:
        text = line.rstrip()
        if text:
            log(f"[configure.log] {text}")
def _build_ffmpeg_windows(log) -> bool:
    global WINDOWS_FFMPEG_BUILD_TOOLCHAIN
    preference = _windows_ffmpeg_toolchain_preference()
    if preference == "invalid":
        log("ERROR: DOWNLOADER_FFMPEG_TOOLCHAIN must be 'auto', 'msvc', or 'msys2'.")
        return False

    msvc_tools = _find_windows_msvc_build_tools(log) if preference in {"auto", "msvc"} else None
    msys2_tools = _find_windows_msys2() if preference in {"auto", "msys2"} else (None, None, None)
    if preference == "msvc":
        if not msvc_tools:
            log(
                "ERROR: The MSVC build route needs Visual Studio's x64 C++ workload, "
                "Bash (Git Bash or MSYS2 shell utilities), and GNU Make. The compiler and "
                "linker are initialized through Developer PowerShell; MSYS2's make package "
                "is supported because it supplies build utilities, not the C compiler."
            )
            return False
        toolchain = "msvc"
    elif preference == "msys2":
        if not msys2_tools[0]:
            log("ERROR: DOWNLOADER_FFMPEG_TOOLCHAIN is set to 'msys2', but an MSYS2 build environment was not found.")
            return False
        toolchain = "msys2"
    elif msvc_tools:
        toolchain = "msvc"
    elif msys2_tools[0]:
        toolchain = "msys2"
    else:
        log(
            "ERROR: No supported Windows FFmpeg build environment was found. "
            "Use Visual Studio x64 C++ tools + Bash + GNU Make, or an MSYS2 MinGW/UCRT64 toolchain."
        )
        return False

    WINDOWS_FFMPEG_BUILD_TOOLCHAIN = toolchain
    workspace = _prepare_windows_ffmpeg_workspace(log)
    if not workspace:
        return False
    source_path_for_configure = _windows_short_path(FFMPEG_SOURCE_DIR)
    build_path_for_configure = _windows_short_path(workspace)
    if re.search(r"\s", source_path_for_configure):
        log(
            "ERROR: FFmpeg requires a whitespace-free source path for this out-of-tree Windows build, "
            "but Windows could not provide an 8.3 short path. Enable 8.3 short names for the source volume "
            "or move the project to a path without spaces."
        )
        return False
    if re.search(r"\s", build_path_for_configure):
        log(
            "ERROR: FFmpeg's Windows build path still contains spaces after requesting its 8.3 short path. "
            "Enable 8.3 short names for the source volume or move the project to a path without spaces. "
            f"The intended build directory remains: {workspace}"
        )
        return False
    log(f"FFmpeg build files will be generated in the actual folder: {workspace}")
    staged_install = os.path.join(workspace, "_shared_install")

    if toolchain == "msys2":
        bash, toolchain_bin, msystem = msys2_tools
        env = os.environ.copy()
        env["FFMPEG_BUILD_WINDOWS"] = build_path_for_configure
        env["FFMPEG_SOURCE_WINDOWS"] = source_path_for_configure
        env["CHERE_INVOKING"] = "1"
        env["MSYS2_PATH_TYPE"] = "inherit"
        if msystem:
            env["MSYSTEM"] = msystem
        if toolchain_bin:
            msys_root = os.path.dirname(os.path.dirname(toolchain_bin))
            usr_bin = os.path.join(msys_root, "usr", "bin")
            env["PATH"] = os.pathsep.join([toolchain_bin, usr_bin, env.get("PATH", "")])
        _prepare_windows_hardware_build_dependencies(bash, toolchain_bin, msystem, env, log)
        amf_include = _prepare_windows_amf_headers(workspace, log)
        if amf_include:
            env["DOWNLOADER_AMF_INCLUDE_WINDOWS"] = amf_include

        build_script = r"""
set -o pipefail
BUILDROOT="$(cygpath -u "$FFMPEG_BUILD_WINDOWS" 2>/dev/null || printf '%s' "$FFMPEG_BUILD_WINDOWS")"
SOURCE_ROOT="$(cygpath -u "$FFMPEG_SOURCE_WINDOWS" 2>/dev/null || printf '%s' "$FFMPEG_SOURCE_WINDOWS")"
INSTALLROOT="$BUILDROOT/_shared_install"
cd "$BUILDROOT" || exit 90
if [ ! -f "$SOURCE_ROOT/configure" ]; then
    echo "ERROR: FFmpeg source configure script is missing: $SOURCE_ROOT/configure"
    exit 89
fi

if ! command -v make >/dev/null 2>&1; then
    echo "ERROR: GNU make is missing from the MSYS2 environment. Install package: make"
    exit 91
fi
if ! command -v gcc >/dev/null 2>&1 && ! command -v clang >/dev/null 2>&1; then
    echo "ERROR: No MinGW/UCRT64 C compiler was found. Install an MSYS2 MinGW/UCRT64 GCC or Clang toolchain."
    exit 92
fi

EXTRA_FLAGS=()
EXTRA_CFLAGS=()

AMF_INCLUDE_WINDOWS="${DOWNLOADER_AMF_INCLUDE_WINDOWS:-}"
if [ -n "$AMF_INCLUDE_WINDOWS" ]; then
    AMF_INCLUDE="$(cygpath -u "$AMF_INCLUDE_WINDOWS" 2>/dev/null || printf '%s' "$AMF_INCLUDE_WINDOWS")"
    AMF_HEADER="$AMF_INCLUDE/AMF/core/Version.h"
    if [ -f "$AMF_HEADER" ]; then
        AMF_CC="$(command -v gcc || command -v clang || true)"
        if [ -n "$AMF_CC" ] && printf '%s\n' \
            '#include <AMF/core/Version.h>' \
            'int main(void) { return 0; }' \
            | "$AMF_CC" -x c -I"$AMF_INCLUDE" -c -o "$BUILDROOT/.downloader-amf-test.o" - >/dev/null 2>&1; then
            rm -f "$BUILDROOT/.downloader-amf-test.o"
            EXTRA_CFLAGS+=("-I./_downloader_deps/include")
            echo "AMD AMF headers compile successfully from: $AMF_INCLUDE"
            echo "AMD AMF build support supplied to FFmpeg autodetection."
        else
            rm -f "$BUILDROOT/.downloader-amf-test.o"
            echo "WARNING: Current AMD AMF headers exist but this compiler cannot include them."
            echo "WARNING: Continuing the multi-vendor build without forcing AMF."
        fi
    else
        echo "WARNING: Staged AMD AMF Version.h was not found at $AMF_HEADER."
    fi
else
    echo "WARNING: Current AMD AMF headers were not staged; continuing without forcing AMF."
fi
if command -v pkg-config >/dev/null 2>&1 && pkg-config --exists ffnvcodec; then
    EXTRA_FLAGS+=(--enable-ffnvcodec --enable-nvenc --enable-nvdec)
    echo "NVIDIA NVENC/NVDEC build support enabled."
else
    echo "WARNING: NVIDIA ffnvcodec headers were not found."
fi
if command -v pkg-config >/dev/null 2>&1 && pkg-config --exists vpl; then
    EXTRA_FLAGS+=(--enable-libvpl)
    echo "Intel oneVPL/QSV build support enabled."
else
    echo "WARNING: Intel oneVPL/libvpl was not found."
fi

if ! command -v nasm >/dev/null 2>&1; then
    echo "NASM was not found; compiling with --disable-x86asm so the first build can still complete."
    EXTRA_FLAGS+=(--disable-x86asm)
fi

if command -v pkg-config >/dev/null 2>&1; then
    if pkg-config --exists x264; then EXTRA_FLAGS+=(--enable-libx264); fi
    if pkg-config --exists x265; then EXTRA_FLAGS+=(--enable-libx265); fi
    if pkg-config --exists vpx; then EXTRA_FLAGS+=(--enable-libvpx); fi
    if pkg-config --exists aom; then EXTRA_FLAGS+=(--enable-libaom); fi
    if pkg-config --exists opus; then EXTRA_FLAGS+=(--enable-libopus); fi
    if pkg-config --exists lame; then EXTRA_FLAGS+=(--enable-libmp3lame); fi
else
    echo "pkg-config was not found; optional external codec libraries will not be auto-enabled."
fi

if [ -f ffbuild/config.mak ]; then
    echo "Cleaning the previous FFmpeg build state in binaries/ffmpeg-build..."
    make distclean || exit $?
fi
rm -rf "$INSTALLROOT"
mkdir -p "$INSTALLROOT"

echo "Configuring FFmpeg with shared DLL libraries enabled..."
CONFIGURE_ARGS=(
    --prefix="$INSTALLROOT"
    --disable-doc
    --disable-ffplay
    --enable-gpl
    --enable-version3
    --enable-shared
    --disable-static
)
if [ "${#EXTRA_CFLAGS[@]}" -gt 0 ]; then
    CONFIGURE_ARGS+=("--extra-cflags=${EXTRA_CFLAGS[*]}")
fi
CONFIGURE_ARGS+=("${EXTRA_FLAGS[@]}")

echo "FFmpeg configure extra C flags: ${EXTRA_CFLAGS[*]:-(none)}"
echo "FFmpeg configure hardware flags: ${EXTRA_FLAGS[*]:-(autodetect only)}"
bash "$SOURCE_ROOT/configure" "${CONFIGURE_ARGS[@]}"
CONFIGURE_STATUS=$?
if [ "$CONFIGURE_STATUS" -ne 0 ]; then
    echo "ERROR: FFmpeg configure failed with code $CONFIGURE_STATUS."
    if [ -f ffbuild/config.log ]; then
        echo "Configure log in build workspace: $BUILDROOT/ffbuild/config.log"
    fi
    exit "$CONFIGURE_STATUS"
fi

JOBS="${NUMBER_OF_PROCESSORS:-4}"
echo "Compiling FFmpeg 'all' target in $BUILDROOT with $JOBS parallel job(s)..."
make -j"$JOBS" V=1 all || exit $?
if [ ! -f ffmpeg.exe ] || [ ! -f ffprobe.exe ]; then
    echo "ERROR: FFmpeg make all completed without producing ffmpeg.exe and ffprobe.exe in the build directory."
    exit 94
fi
echo "Installing the freshly compiled ffmpeg.exe, ffprobe.exe and FFmpeg DLLs into the staging folder..."
make install || exit $?
"""
        log(f"FFmpeg build shell: {bash}")
        log("FFmpeg Windows compiler: MSYS2 MinGW/UCRT64")
        if msystem:
            log(f"MSYS2 environment: {msystem}")
        build_code = _run_streamed_process([bash, "-lc", build_script], log, env=env)
        lame_runtime_dll = None
    else:
        bash, make, env, shell_usr_bin = msvc_tools
        env["FFMPEG_BUILD_WINDOWS"] = build_path_for_configure
        env["FFMPEG_SOURCE_WINDOWS"] = source_path_for_configure
        amf_include = _prepare_windows_amf_headers(workspace, log)
        lame_paths = _prepare_msvc_lame(workspace, env, log)
        if not lame_paths:
            return False
        lame_include, lame_lib, lame_runtime_dll = lame_paths
        if amf_include:
            env["DOWNLOADER_AMF_INCLUDE_WINDOWS"] = amf_include
        build_script = r"""
set -o pipefail
BUILDROOT="$(cygpath -u "$FFMPEG_BUILD_WINDOWS" 2>/dev/null || printf '%s' "$FFMPEG_BUILD_WINDOWS")"
SOURCE_ROOT="$(cygpath -u "$FFMPEG_SOURCE_WINDOWS" 2>/dev/null || printf '%s' "$FFMPEG_SOURCE_WINDOWS")"
INSTALLROOT="$BUILDROOT/_shared_install"
cd "$BUILDROOT" || exit 90
if [ ! -f "$SOURCE_ROOT/configure" ]; then
    echo "ERROR: FFmpeg source configure script is missing: $SOURCE_ROOT/configure"
    exit 89
fi

if ! command -v make >/dev/null 2>&1; then
    echo "ERROR: GNU Make is unavailable in the selected Bash environment."
    exit 91
fi
if ! command -v cl.exe >/dev/null 2>&1 || ! command -v link.exe >/dev/null 2>&1; then
    echo "ERROR: The Visual Studio compiler/linker environment was not inherited by Bash."
    exit 92
fi
if ! command -v nmake.exe >/dev/null 2>&1; then
    echo "ERROR: NMAKE is missing from the Visual Studio C++ Build Tools installation."
    exit 93
fi

EXTRA_FLAGS=(--enable-libmp3lame)
EXTRA_CFLAGS=("-I./__LAME_INCLUDE__")
EXTRA_LDFLAGS=("/LIBPATH:./__LAME_LIB__")
AMF_INCLUDE_WINDOWS="${DOWNLOADER_AMF_INCLUDE_WINDOWS:-}"
if [ -n "$AMF_INCLUDE_WINDOWS" ]; then
    AMF_INCLUDE="$(cygpath -m "$AMF_INCLUDE_WINDOWS" 2>/dev/null || printf '%s' "$AMF_INCLUDE_WINDOWS")"
    if [ -f "$AMF_INCLUDE/AMF/core/Version.h" ]; then
        EXTRA_CFLAGS+=("-I$AMF_INCLUDE")
        echo "AMD AMF headers supplied to MSVC FFmpeg autodetection."
    else
        echo "WARNING: Staged AMD AMF headers were not found; continuing without forcing AMF."
    fi
else
    echo "WARNING: Current AMD AMF headers were not staged; continuing without forcing AMF."
fi
if ! command -v nasm.exe >/dev/null 2>&1 && ! command -v nasm >/dev/null 2>&1; then
    echo "NASM was not found; compiling with --disable-x86asm so the MSVC build can continue."
    EXTRA_FLAGS+=(--disable-x86asm)
fi
if [ -f ffbuild/config.mak ]; then
    echo "Cleaning the previous FFmpeg build state in binaries/ffmpeg-build..."
    make distclean || exit $?
fi
rm -rf "$INSTALLROOT"
mkdir -p "$INSTALLROOT"
echo "Configuring FFmpeg with the native Microsoft Visual C++ toolchain..."
CONFIGURE_ARGS=(
    --prefix="$INSTALLROOT"
    --toolchain=msvc
    --disable-doc
    --disable-ffplay
    --enable-gpl
    --enable-version3
    --enable-shared
    --disable-static
)
CONFIGURE_ARGS+=("${EXTRA_FLAGS[@]}")
CONFIGURE_ARGS+=("--extra-cflags=${EXTRA_CFLAGS[*]}")
CONFIGURE_ARGS+=("--extra-ldflags=${EXTRA_LDFLAGS[*]}")
echo "FFmpeg configure toolchain: MSVC"
echo "FFmpeg configure extra C flags: ${EXTRA_CFLAGS[*]}"
echo "FFmpeg configure extra linker flags: ${EXTRA_LDFLAGS[*]}"
echo "FFmpeg configure hardware flags: ${EXTRA_FLAGS[*]}"
bash "$SOURCE_ROOT/configure" "${CONFIGURE_ARGS[@]}"
CONFIGURE_STATUS=$?
if [ "$CONFIGURE_STATUS" -ne 0 ]; then
    echo "ERROR: FFmpeg MSVC configure failed with code $CONFIGURE_STATUS."
    if [ -f ffbuild/config.log ]; then
        echo "Configure log in build workspace: $BUILDROOT/ffbuild/config.log"
    fi
    exit "$CONFIGURE_STATUS"
fi
JOBS="${NUMBER_OF_PROCESSORS:-4}"
echo "Compiling FFmpeg 'all' target with MSVC in $BUILDROOT using $JOBS parallel job(s)..."
make -j"$JOBS" V=1 all || exit $?
if [ ! -f ffmpeg.exe ] || [ ! -f ffprobe.exe ]; then
    echo "ERROR: FFmpeg make all completed without producing ffmpeg.exe and ffprobe.exe in the build directory."
    exit 94
fi
echo "Installing the freshly compiled ffmpeg.exe, ffprobe.exe and FFmpeg DLLs into the staging folder..."
make install || exit $?
""".replace("__LAME_INCLUDE__", lame_include).replace("__LAME_LIB__", lame_lib)
        log(f"FFmpeg build shell: {bash}")
        log(f"FFmpeg GNU Make: {make}")
        log("FFmpeg Windows compiler: native MSVC (/toolchain=msvc); Bash/Make are build utilities only.")
        build_code = _run_streamed_process([bash, "-c", build_script], log, env=env)

    saved_config_log = _preserve_windows_configure_log(workspace, log)
    if build_code != 0:
        _log_configure_failure_tail(saved_config_log, log)
        return False
    staged_bin = os.path.join(staged_install, "bin")
    built_ffmpeg = os.path.join(staged_bin, "ffmpeg.exe")
    built_ffprobe = os.path.join(staged_bin, "ffprobe.exe")
    if not (os.path.isfile(built_ffmpeg) and os.path.isfile(built_ffprobe)):
        log("ERROR: Shared build finished but staged ffmpeg.exe/ffprobe.exe were not produced.")
        return False
    if toolchain == "msvc" and lame_runtime_dll:
        try:
            shutil.copy2(lame_runtime_dll, os.path.join(staged_bin, "libmp3lame.dll"))
            log("Copied the MSVC-built LAME runtime DLL beside FFmpeg.")
        except OSError as exc:
            log(f"ERROR: Could not stage the required MSVC LAME runtime DLL: {exc}")
            return False
    try:
        staged_names = os.listdir(staged_bin)
    except OSError as exc:
        log(f"ERROR: Could not inspect staged FFmpeg build output: {exc}")
        return False
    ffmpeg_dlls = [
        name for name in staged_names
        if name.lower().endswith(".dll")
        and name.lower().startswith(FFMPEG_SHARED_DLL_PREFIXES)
        and os.path.isfile(os.path.join(staged_bin, name))
    ]
    present_prefixes = {
        next((p for p in FFMPEG_SHARED_DLL_PREFIXES if name.lower().startswith(p)), None)
        for name in ffmpeg_dlls
    }
    missing_prefixes = [p for p in FFMPEG_SHARED_DLL_PREFIXES if p not in present_prefixes]
    if missing_prefixes:
        log(
            "ERROR: Shared FFmpeg build did not produce all required DLL families. Missing: "
            + ", ".join(p.rstrip("-") for p in missing_prefixes)
        )
        return False
    if toolchain == "msys2":
        _copy_msys_runtime_dependencies(staged_bin, toolchain_bin, log)
    try:
        os.makedirs(FFMPEG_OUTPUT_DIR, exist_ok=True)
        replacement_bin = os.path.join(FFMPEG_OUTPUT_DIR, "bin.new")
        old_bin = os.path.join(FFMPEG_OUTPUT_DIR, "bin.old")
        for path in (replacement_bin, old_bin):
            if os.path.isdir(path):
                shutil.rmtree(path)
            elif os.path.exists(path):
                os.remove(path)
        os.makedirs(replacement_bin, exist_ok=True)
        files_to_copy = ["ffmpeg.exe", "ffprobe.exe"] + [
            name for name in os.listdir(staged_bin) if name.lower().endswith(".dll")
        ]
        copied_dlls: list[str] = []
        for name in files_to_copy:
            src = os.path.join(staged_bin, name)
            if not os.path.isfile(src):
                continue
            shutil.copy2(src, os.path.join(replacement_bin, name))
            if name.lower().endswith(".dll"):
                copied_dlls.append(name)
        candidate_ffmpeg = os.path.join(replacement_bin, "ffmpeg.exe")
        candidate_ffprobe = os.path.join(replacement_bin, "ffprobe.exe")
        runtime_ok, runtime_error = _verify_ffmpeg_runtime(candidate_ffmpeg, candidate_ffprobe)
        if not runtime_ok:
            log(f"ERROR: Fresh FFmpeg build cannot run from the separate output folder: {runtime_error}")
            shutil.rmtree(replacement_bin, ignore_errors=True)
            return False
        if os.path.isdir(FFMPEG_OUTPUT_BIN_DIR):
            os.replace(FFMPEG_OUTPUT_BIN_DIR, old_bin)
        os.replace(replacement_bin, FFMPEG_OUTPUT_BIN_DIR)
        if os.path.isdir(old_bin):
            shutil.rmtree(old_bin, ignore_errors=True)
        log(f"Installed compiled FFmpeg into separate build folder: {FFMPEG_OUTPUT_BIN_DIR}")
        log(r"The binaries\ffmpeg repository was not used as an output directory.")
        log(f"Copied {len(copied_dlls)} runtime DLL(s) beside FFmpeg.")
        for name in sorted(copied_dlls, key=str.lower):
            log(f"FFmpeg runtime DLL: {name}")
    except OSError as exc:
        log(f"ERROR: Could not install compiled FFmpeg into the separate build folder: {exc}")
        return False
    installed_ffmpeg = os.path.join(FFMPEG_OUTPUT_BIN_DIR, "ffmpeg.exe")
    installed_ffprobe = os.path.join(FFMPEG_OUTPUT_BIN_DIR, "ffprobe.exe")
    runtime_ok, runtime_error = _verify_ffmpeg_runtime(installed_ffmpeg, installed_ffprobe)
    if not runtime_ok:
        log(f"ERROR: Compiled FFmpeg cannot run with the copied DLL set: {runtime_error}")
        return False
    return True


def _prepare_posix_hardware_dependencies(log) -> tuple[Optional[str], Optional[str]]:
    os.makedirs(DEPENDENCIES_DIR, exist_ok=True)
    amf_ok = _prepare_git_dependency(
        AMF_SOURCE_DIR,
        "https://github.com/GPUOpen-LibrariesAndSDKs/AMF.git",
        "amf/public/include/core/Factory.h",
        "AMD AMF headers", log,
    )
    nv_ok = _prepare_git_dependency(
        NV_CODEC_HEADERS_DIR,
        "https://github.com/FFmpeg/nv-codec-headers.git",
        "include/ffnvcodec/nvEncodeAPI.h",
        "NVIDIA nv-codec-headers", log,
    )
    staged_include = os.path.join(DEPENDENCY_PREFIX_DIR, "include")
    staged_amf = os.path.join(staged_include, "AMF")
    if amf_ok:
        source_headers = os.path.join(AMF_SOURCE_DIR, "amf", "public", "include")
        try:
            if os.path.isdir(staged_amf):
                shutil.rmtree(staged_amf)
            os.makedirs(staged_include, exist_ok=True)
            shutil.copytree(source_headers, staged_amf)
            log("AMD AMF headers staged for the Linux FFmpeg build.")
        except OSError as exc:
            log(f"WARNING: Could not stage AMD AMF headers: {exc}")
            amf_ok = False
    pkgconfig_dir: Optional[str] = None
    if nv_ok:
        make = shutil.which("make")
        if make:
            os.makedirs(DEPENDENCY_PREFIX_DIR, exist_ok=True)
            code = _run_streamed_process(
                [make, "install", f"PREFIX={DEPENDENCY_PREFIX_DIR}"],
                log, cwd=NV_CODEC_HEADERS_DIR,
            )
            if code == 0:
                for candidate in (
                    os.path.join(DEPENDENCY_PREFIX_DIR, "lib", "pkgconfig"),
                    os.path.join(DEPENDENCY_PREFIX_DIR, "lib64", "pkgconfig"),
                ):
                    if os.path.isfile(os.path.join(candidate, "ffnvcodec.pc")):
                        pkgconfig_dir = candidate
                        break
                log("NVIDIA nv-codec-headers installed into the local dependency prefix.")
            else:
                log("WARNING: nv-codec-headers could not be installed into the local prefix.")
        else:
            log("WARNING: GNU make is required to stage nv-codec-headers.")
    return (staged_include if amf_ok else None), pkgconfig_dir


def _pkg_config_exists(env: dict[str, str], *packages: str) -> bool:
    pkg_config = shutil.which("pkg-config") or shutil.which("pkgconf")
    if not pkg_config:
        return False
    try:
        proc = subprocess.run(
            [pkg_config, "--exists", *packages], env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=20, check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def _find_local_pkgconfig_file(name: str) -> Optional[str]:
    for libdir in ("lib", "lib64"):
        directory = os.path.join(DEPENDENCY_PREFIX_DIR, libdir, "pkgconfig")
        if os.path.isfile(os.path.join(directory, name)):
            return directory
    return None


def _prepare_posix_libvpl(log) -> tuple[Optional[str], Optional[str]]:
    cmake = shutil.which("cmake")
    if not cmake:
        log("WARNING: CMake is not installed, so a missing Intel oneVPL dispatcher cannot be built locally.")
        return None, None
    if not _prepare_git_dependency(
        LIBVPL_SOURCE_DIR, "https://github.com/intel/libvpl.git",
        "CMakeLists.txt", "Intel oneVPL dispatcher", log,
    ):
        return None, None
    try:
        if os.path.isdir(LIBVPL_BUILD_DIR):
            shutil.rmtree(LIBVPL_BUILD_DIR)
        os.makedirs(LIBVPL_BUILD_DIR, exist_ok=True)
        os.makedirs(DEPENDENCY_PREFIX_DIR, exist_ok=True)
    except OSError as exc:
        log(f"WARNING: Could not prepare the local oneVPL build directory: {exc}")
        return None, None
    configure = [
        cmake, "-S", LIBVPL_SOURCE_DIR, "-B", LIBVPL_BUILD_DIR,
        f"-DCMAKE_INSTALL_PREFIX={DEPENDENCY_PREFIX_DIR}",
        "-DCMAKE_BUILD_TYPE=Release",
    ]
    if _run_streamed_process(configure, log) != 0:
        log("WARNING: Intel oneVPL dispatcher configuration failed.")
        return None, None
    if _run_streamed_process([cmake, "--build", LIBVPL_BUILD_DIR, "--parallel",
                              str(os.cpu_count() or 4)], log) != 0:
        log("WARNING: Intel oneVPL dispatcher build failed.")
        return None, None
    if _run_streamed_process([cmake, "--install", LIBVPL_BUILD_DIR], log) != 0:
        log("WARNING: Intel oneVPL dispatcher installation failed.")
        return None, None
    pkg_dir = _find_local_pkgconfig_file("vpl.pc")
    lib_dir = None
    for candidate in (
        os.path.join(DEPENDENCY_PREFIX_DIR, "lib"),
        os.path.join(DEPENDENCY_PREFIX_DIR, "lib64"),
    ):
        if os.path.isdir(candidate) and any(
            name.startswith("libvpl.so") for name in os.listdir(candidate)
        ):
            lib_dir = candidate
            break
    if pkg_dir:
        log("Intel oneVPL dispatcher built into the local dependency prefix.")
    return pkg_dir, lib_dir


def _build_ffmpeg_posix(log) -> bool:
    configure = os.path.join(FFMPEG_SOURCE_DIR, "configure")
    make = shutil.which("make")
    shell = shutil.which("bash") or shutil.which("sh")
    if not shell or not make:
        log("ERROR: FFmpeg source exists, but bash/sh and GNU make are required to compile it.")
        return False
    build_dir = os.path.join(FFMPEG_OUTPUT_DIR, "obj")
    install_dir = os.path.join(FFMPEG_OUTPUT_DIR, "install")
    try:
        if os.path.isdir(build_dir):
            shutil.rmtree(build_dir)
        if os.path.isdir(install_dir):
            shutil.rmtree(install_dir)
        os.makedirs(build_dir, exist_ok=True)
        os.makedirs(install_dir, exist_ok=True)
    except OSError as exc:
        log(f"ERROR: Could not prepare separate FFmpeg build directories: {exc}")
        return False
    amf_include, nv_pkgconfig = _prepare_posix_hardware_dependencies(log)
    env = os.environ.copy()
    pkg_paths: list[str] = []
    if nv_pkgconfig:
        pkg_paths.append(nv_pkgconfig)
    existing_pkg_path = env.get("PKG_CONFIG_PATH", "")
    if pkg_paths:
        env["PKG_CONFIG_PATH"] = os.pathsep.join(
            pkg_paths + ([existing_pkg_path] if existing_pkg_path else [])
        )
    local_vpl_lib: Optional[str] = None
    if not _pkg_config_exists(env, "vpl"):
        vpl_pkgconfig, local_vpl_lib = _prepare_posix_libvpl(log)
        if vpl_pkgconfig:
            pkg_paths.append(vpl_pkgconfig)
            env["PKG_CONFIG_PATH"] = os.pathsep.join(
                pkg_paths + ([existing_pkg_path] if existing_pkg_path else [])
            )
            existing_ld = env.get("LD_LIBRARY_PATH", "")
            if local_vpl_lib:
                env["LD_LIBRARY_PATH"] = (
                    os.pathsep.join([local_vpl_lib, existing_ld]) if existing_ld else local_vpl_lib
                )
    configure_args = [
        shell, configure, f"--prefix={install_dir}",
        "--disable-doc", "--disable-ffplay",
        "--enable-gpl", "--enable-version3",
    ]
    extra_cflags: list[str] = []
    extra_ldflags: list[str] = []
    if local_vpl_lib:
        extra_ldflags += [f"-L{local_vpl_lib}", f"-Wl,-rpath,{local_vpl_lib}"]
    if amf_include:
        build_local_include = os.path.join(build_dir, "_downloader_deps", "include")
        build_local_amf = os.path.join(build_local_include, "AMF")
        try:
            if os.path.isdir(build_local_amf):
                shutil.rmtree(build_local_amf)
            os.makedirs(build_local_include, exist_ok=True)
            shutil.copytree(os.path.join(amf_include, "AMF"), build_local_amf)
            extra_cflags.append("-I./_downloader_deps/include")
            log(
                "Linux AMD AMF headers staged inside the FFmpeg build tree for path-safe "
                "autodetection (runtime still requires AMD AMF drivers)."
            )
        except OSError as exc:
            log(f"WARNING: Could not stage Linux AMF headers into the build tree: {exc}")
    if _pkg_config_exists(env, "ffnvcodec"):
        configure_args += ["--enable-ffnvcodec", "--enable-nvenc", "--enable-nvdec"]
        log("Linux NVIDIA NVENC/NVDEC build support enabled.")
    else:
        log("WARNING: NVIDIA ffnvcodec headers are unavailable; NVENC/NVDEC will not be compiled.")
    if _pkg_config_exists(env, "vpl"):
        configure_args.append("--enable-libvpl")
        log("Linux Intel oneVPL/QSV build support enabled.")
    elif _pkg_config_exists(env, "libmfx"):
        configure_args.append("--enable-libmfx")
        log("Linux Intel Media SDK/QSV build support enabled through libmfx.")
    else:
        log("Intel oneVPL/libmfx development files were not found; Intel VAAPI will still be used when available.")
    if _pkg_config_exists(env, "libva", "libva-drm"):
        configure_args.append("--enable-vaapi")
        log("Linux VAAPI build support enabled for AMD/Intel GPUs.")
    else:
        log(
            "WARNING: libva + libva-drm development files were not found. "
            "Install your distro's libva development packages for AMD/Intel VAAPI support."
        )
    if _pkg_config_exists(env, "vulkan"):
        configure_args.append("--enable-vulkan")
    for package, flag in (
        ("x264", "--enable-libx264"), ("x265", "--enable-libx265"),
        ("vpx", "--enable-libvpx"), ("aom", "--enable-libaom"),
        ("opus", "--enable-libopus"), ("lame", "--enable-libmp3lame"),
    ):
        if _pkg_config_exists(env, package):
            configure_args.append(flag)
    if extra_cflags:
        configure_args.append("--extra-cflags=" + " ".join(extra_cflags))
    if extra_ldflags:
        configure_args.append("--extra-ldflags=" + " ".join(extra_ldflags))
    log(f"FFmpeg source checkout (build input only): {FFMPEG_SOURCE_DIR}")
    log(f"FFmpeg object/build directory: {build_dir}")
    log(f"FFmpeg final build output: {FFMPEG_OUTPUT_BIN_DIR}")
    if _run_streamed_process(configure_args, log, cwd=build_dir, env=env) != 0:
        return False
    jobs = str(os.cpu_count() or 4)
    log(f"Compiling FFmpeg 'all' target in {build_dir} with {jobs} parallel job(s)...")
    if _run_streamed_process([make, f"-j{jobs}", "V=1", "all"], log, cwd=build_dir, env=env) != 0:
        return False
    expected_tools = (os.path.join(build_dir, "ffmpeg"), os.path.join(build_dir, "ffprobe"))
    if not all(os.path.isfile(path) for path in expected_tools):
        log("ERROR: FFmpeg make all completed without producing ffmpeg and ffprobe in the build tree.")
        return False
    if _run_streamed_process([make, "install"], log, cwd=build_dir, env=env) != 0:
        return False
    installed_bin = os.path.join(install_dir, "bin")
    try:
        if os.path.isdir(FFMPEG_OUTPUT_BIN_DIR):
            shutil.rmtree(FFMPEG_OUTPUT_BIN_DIR)
        shutil.copytree(installed_bin, FFMPEG_OUTPUT_BIN_DIR)
        runtime_lib_dir = os.path.join(FFMPEG_OUTPUT_DIR, "lib")
        if os.path.isdir(runtime_lib_dir):
            shutil.rmtree(runtime_lib_dir)
        if local_vpl_lib:
            os.makedirs(runtime_lib_dir, exist_ok=True)
            for name in os.listdir(local_vpl_lib):
                if name.startswith("libvpl.so"):
                    src = os.path.join(local_vpl_lib, name)
                    dst = os.path.join(runtime_lib_dir, name)
                    if os.path.islink(src):
                        target = os.readlink(src)
                        os.symlink(target, dst)
                    elif os.path.isfile(src):
                        shutil.copy2(src, dst)
            log(f"Packaged local Intel oneVPL dispatcher into: {runtime_lib_dir}")
    except OSError as exc:
        log(f"ERROR: Could not install FFmpeg into separate build output: {exc}")
        return False
    ffmpeg = _ffmpeg_built_tool("ffmpeg")
    ffprobe = _ffmpeg_built_tool("ffprobe")
    if not ffmpeg or not ffprobe:
        log("ERROR: Linux FFmpeg build did not produce ffmpeg and ffprobe.")
        return False
    runtime_ok, runtime_error = _verify_ffmpeg_runtime(ffmpeg, ffprobe)
    if not runtime_ok:
        log(f"ERROR: Linux FFmpeg build could not run: {runtime_error}")
        return False
    return True


def check_ffmpeg_update_available(log) -> tuple[bool, bool, str]:
    if not _ffmpeg_source_checkout_exists():
        message = f"FFmpeg source checkout was not found at {FFMPEG_SOURCE_DIR}."
        log(f"WARNING: {message}")
        return False, False, message
    git = shutil.which("git")
    if not git:
        message = "Git was not found on PATH, so FFmpeg update availability could not be checked."
        log(f"WARNING: {message}")
        return False, False, message

    actual_root = _git_worktree_root(git, FFMPEG_SOURCE_DIR)
    if actual_root == _normalized_path(FFMPEG_SOURCE_DIR):
        if not _git_origin_matches(git, FFMPEG_SOURCE_DIR, FFMPEG_GIT_URLS):
            message = "FFmpeg is a Git checkout, but its origin is not one of the configured upstream repositories."
            log(f"WARNING: {message}")
            return False, False, message
        fetch_code, fetch_output = _run_update_command(
            [git, "fetch", "--quiet", "--prune", "origin"], timeout=300, cwd=FFMPEG_SOURCE_DIR,
        )
        if fetch_code != 0:
            message = "Could not contact the FFmpeg upstream to check for updates; the local source was retained."
            log(f"WARNING: {message}")
            if fetch_output:
                log(f"[ffmpeg-git] {fetch_output.splitlines()[-1]}")
            return False, False, message
        count_code, count_output = _run_update_command(
            [git, "rev-list", "--left-right", "--count", "HEAD...@{upstream}"],
            timeout=30, cwd=FFMPEG_SOURCE_DIR,
        )
        if count_code != 0:
            message = "FFmpeg was fetched, but its upstream tracking branch could not be compared."
            log(f"WARNING: {message}")
            return False, False, message
        try:
            ahead, behind = (int(value) for value in count_output.split()[:2])
        except (TypeError, ValueError):
            message = "FFmpeg was fetched, but Git returned an unreadable revision comparison."
            log(f"WARNING: {message}")
            return False, False, message
        if behind > 0 and ahead == 0:
            message = f"FFmpeg update is available ({behind} upstream commit(s)); open Settings to install it."
            log(message)
            return True, True, message
        if ahead > 0 and behind == 0:
            message = f"FFmpeg source is locally ahead of upstream by {ahead} commit(s); no update was applied."
            log(message)
            return True, False, message
        if ahead and behind:
            message = "FFmpeg local and upstream histories have diverged; automatic update was not attempted."
            log(f"WARNING: {message}")
            return False, False, message
        message = "FFmpeg source is already up to date."
        log(message)
        return True, False, message

    if actual_root == _normalized_path(APP_SOURCE_DIR):
        prefix = os.path.relpath(FFMPEG_SOURCE_DIR, APP_SOURCE_DIR).replace(os.sep, "/")
        if _app_tracks_subtree_file(git, prefix, "configure") and _app_has_subtree_history(git, prefix):
            message = (
                "FFmpeg is an existing application Git subtree. Its updates are handled through the app repository; "
                "the updater will not rewrite a dirty parent worktree."
            )
            log(message)
            return True, False, message

    message = "FFmpeg is not a recognized standalone upstream checkout or tracked application subtree."
    log(f"WARNING: {message}")
    return False, False, message


def update_ffmpeg_source_checkout(log) -> tuple[bool, bool, str]:
    if not _ffmpeg_source_checkout_exists():
        message = f"FFmpeg source checkout was not found at {FFMPEG_SOURCE_DIR}."
        log(f"ERROR: {message}")
        return False, False, message
    git = shutil.which("git")
    if not git:
        message = "Git was not found on PATH, so FFmpeg updates cannot be installed."
        log(f"ERROR: {message}")
        return False, False, message

    actual_root = _git_worktree_root(git, FFMPEG_SOURCE_DIR)
    if actual_root == _normalized_path(FFMPEG_SOURCE_DIR):
        if not _git_origin_matches(git, FFMPEG_SOURCE_DIR, FFMPEG_GIT_URLS):
            message = "FFmpeg source origin does not match the configured upstream repositories; source was left unchanged."
            log(f"ERROR: {message}")
            return False, False, message
        before_code, before_output = _run_update_command(
            [git, "rev-parse", "HEAD"], timeout=30, cwd=FFMPEG_SOURCE_DIR,
        )
        if before_code != 0 or not before_output.strip():
            message = "Could not read the FFmpeg source revision before updating."
            log(f"ERROR: {message}")
            return False, False, message
        before_revision = before_output.strip().splitlines()[-1]
        log(f"Updating FFmpeg standalone Git checkout at {FFMPEG_SOURCE_DIR}...")
        pull_code, pull_output = _run_update_command(
            [git, "pull", "--ff-only"], timeout=900, cwd=FFMPEG_SOURCE_DIR,
        )
        if pull_output:
            for line in pull_output.splitlines():
                if line.strip():
                    log(f"[ffmpeg-git] {line}")
        if pull_code != 0:
            message = "FFmpeg update failed; its existing source and compiled build were left in place."
            log(f"ERROR: {message}")
            return False, False, message
        after_code, after_output = _run_update_command(
            [git, "rev-parse", "HEAD"], timeout=30, cwd=FFMPEG_SOURCE_DIR,
        )
        if after_code != 0 or not after_output.strip():
            message = "FFmpeg pull completed, but the new source revision could not be verified."
            log(f"ERROR: {message}")
            return False, False, message
        after_revision = after_output.strip().splitlines()[-1]
        changed = before_revision != after_revision
        message = (
            f"FFmpeg source updated: {before_revision[:12]} -> {after_revision[:12]}. Rebuild required."
            if changed else "FFmpeg source is already up to date. No rebuild is needed."
        )
        log(message)
        return True, changed, message

    if actual_root == _normalized_path(APP_SOURCE_DIR):
        prefix = os.path.relpath(FFMPEG_SOURCE_DIR, APP_SOURCE_DIR).replace(os.sep, "/")
        if not _app_tracks_subtree_file(git, prefix, "configure") or not _app_has_subtree_history(git, prefix):
            message = "FFmpeg source is tracked by the app but has no Git subtree metadata; update was not attempted."
            log(f"ERROR: {message}")
            return False, False, message
        status_code, status_output = _run_update_command(
            [git, "status", "--porcelain"], timeout=30, cwd=APP_SOURCE_DIR,
        )
        if status_code != 0 or status_output.strip():
            message = (
                "FFmpeg is an embedded subtree, but the application repository has uncommitted changes. "
                "Commit or stash those changes before updating this legacy subtree; nothing was modified."
            )
            log(f"ERROR: {message}")
            return False, False, message
        before_code, before_output = _run_update_command(
            [git, "rev-parse", "HEAD"], timeout=30, cwd=APP_SOURCE_DIR,
        )
        if before_code != 0 or not before_output.strip():
            message = "Could not read the application revision before updating the FFmpeg subtree."
            log(f"ERROR: {message}")
            return False, False, message
        before_revision = before_output.strip().splitlines()[-1]
        last_output = ""
        for repo_url in FFMPEG_GIT_URLS:
            log(f"Pulling FFmpeg subtree updates from {repo_url}...")
            pulled, output = _pull_git_subtree(git, prefix, repo_url, "master")
            if output:
                last_output = output
                for line in output.splitlines():
                    if line.strip():
                        log(f"[ffmpeg-subtree] {line}")
            if pulled:
                after_code, after_output = _run_update_command(
                    [git, "rev-parse", "HEAD"], timeout=30, cwd=APP_SOURCE_DIR,
                )
                if after_code == 0 and after_output.strip():
                    after_revision = after_output.strip().splitlines()[-1]
                    changed = before_revision != after_revision
                    message = (
                        "FFmpeg subtree updated. Rebuilding the compiled FFmpeg output now."
                        if changed else "FFmpeg subtree is already up to date."
                    )
                    log(message)
                    return True, changed, message
        message = "Could not update the FFmpeg subtree; its existing source was left unchanged."
        log(f"ERROR: {message}")
        if last_output:
            log(f"[ffmpeg-subtree] {last_output.splitlines()[-1]}")
        return False, False, message

    message = "FFmpeg source is not a recognized upstream Git checkout; update was not attempted."
    log(f"ERROR: {message}")
    return False, False, message


def ensure_ffmpeg_ready(log, force_rebuild: bool = False) -> bool:
    if not _ensure_upstream_git_checkout(
        FFMPEG_SOURCE_DIR,
        FFMPEG_GIT_URLS,
        "configure",
        "FFmpeg",
        log,
        branch="master",
    ):
        log(
            f"ERROR: Could not create the FFmpeg source checkout at {FFMPEG_SOURCE_DIR}. "
            "The preinstalled FFmpeg fallback is disabled."
        )
        return False
    if _ffmpeg_source_checkout_exists():
        ffmpeg = _ffmpeg_built_tool("ffmpeg")
        ffprobe = _ffmpeg_built_tool("ffprobe")
        dll_ready = _ffmpeg_shared_runtime_ready()
        profile_ready = _ffmpeg_build_profile_ready()
        if ffmpeg and ffprobe and dll_ready and profile_ready and not force_rebuild:
            runtime_ok, runtime_error = _verify_ffmpeg_runtime(ffmpeg, ffprobe)
            encoders_ok, encoders_error = _verify_ffmpeg_required_encoders(ffmpeg)
            if runtime_ok and encoders_ok:
                log("Separate FFmpeg multi-vendor build already exists and is complete; skipping compilation.")
                log(f"FFmpeg: {ffmpeg}")
                log(f"FFprobe: {ffprobe}")
                return True
            if not runtime_ok:
                log(f"Existing FFmpeg runtime is incomplete or broken: {runtime_error}")
            if not encoders_ok:
                log(f"Existing FFmpeg build is missing a required codec: {encoders_error}")
        if force_rebuild:
            log("FFmpeg source changed; forcing a fresh rebuild of the separate compiled output...")
            try:
                if os.path.isfile(FFMPEG_BUILD_MARKER):
                    os.remove(FFMPEG_BUILD_MARKER)
            except OSError as exc:
                log(f"WARNING: Could not invalidate the FFmpeg build marker: {exc}")
            # The Windows build now runs directly in binaries/ffmpeg-build.
            # Keep the directory in place; make distclean in the build scripts
            # removes stale generated configuration before the next compilation.
        elif not profile_ready and (ffmpeg or ffprobe):
            log("FFmpeg build profile changed; rebuilding once for AMD + Intel + NVIDIA and Linux support...")
        elif sys.platform == "win32" and ffmpeg and ffprobe and not dll_ready:
            log("Existing Windows FFmpeg build is missing shared DLLs; rebuilding...")
        else:
            log("Separate FFmpeg build output was not found or is incomplete. Starting compilation...")
        success = _build_ffmpeg_windows(log) if sys.platform == "win32" else _build_ffmpeg_posix(log)
        if not success:
            return False
        try:
            detect_ffmpeg_features.cache_clear()
        except NameError:
            pass
        ffmpeg = _ffmpeg_built_tool("ffmpeg")
        ffprobe = _ffmpeg_built_tool("ffprobe")
        if ffmpeg and ffprobe and _ffmpeg_shared_runtime_ready():
            runtime_ok, runtime_error = _verify_ffmpeg_runtime(ffmpeg, ffprobe)
            encoders_ok, encoders_error = _verify_ffmpeg_required_encoders(ffmpeg)
            if runtime_ok and encoders_ok:
                try:
                    _write_ffmpeg_build_profile()
                except OSError as exc:
                    log(f"WARNING: FFmpeg was built, but the build-profile marker could not be written: {exc}")
                log("FFmpeg multi-vendor build finished successfully in the separate build folder.")
                log("Required FFmpeg audio encoder available: libmp3lame")
                log(f"FFmpeg: {ffmpeg}")
                log(f"FFprobe: {ffprobe}")
                return True
            if not runtime_ok:
                log(f"ERROR: FFmpeg was built but cannot start: {runtime_error}")
            if not encoders_ok:
                log(f"ERROR: FFmpeg was built without a required codec: {encoders_error}")
            return False
        log("ERROR: FFmpeg build finished, but the executable/runtime set is incomplete.")
        return False
    log(
        f"ERROR: No usable FFmpeg source checkout was found at {FFMPEG_SOURCE_DIR}, "
        "and no FFmpeg build exists in binaries/ffmpeg-build."
    )
    return False


def update_ytdlp_installation() -> tuple[bool, list[str]]:
    messages: list[str] = []
    git = shutil.which("git")
    required = "yt_dlp/__main__.py"
    if not _clear_empty_checkout_destination(YTDLP_SOURCE_DIR, "yt-dlp", messages.append):
        return False, messages

    if not os.path.exists(YTDLP_SOURCE_DIR):
        if not git:
            return False, ["ERROR: Git was not found, so yt-dlp could not be cloned."]
        messages.append(f"Cloning yt-dlp as an independent checkout into {YTDLP_SOURCE_DIR}...")
        if not _clone_upstream_checkout(
            git, YTDLP_SOURCE_DIR, YTDLP_GIT_URL, required, "yt-dlp", messages.append, "master",
        ):
            return False, messages
        messages.append("yt-dlp source checkout was created without modifying the downloader Git repository.")
    elif not _git_checkout_ready(YTDLP_SOURCE_DIR, required):
        return False, [
            f"ERROR: {YTDLP_SOURCE_DIR} exists but does not contain yt_dlp/__main__.py; "
            "the folder was left untouched."
        ]

    changed = False
    if git:
        actual_root = _git_worktree_root(git, YTDLP_SOURCE_DIR)
        if actual_root == _normalized_path(YTDLP_SOURCE_DIR):
            if _git_origin_matches(git, YTDLP_SOURCE_DIR, YTDLP_GIT_URL):
                before_code, before_output = _run_update_command(
                    [git, "rev-parse", "HEAD"], timeout=30, cwd=YTDLP_SOURCE_DIR,
                )
                if before_code == 0 and before_output.strip():
                    before_revision = before_output.strip().splitlines()[-1]
                    messages.append("Updating yt-dlp standalone Git checkout...")
                    pull_code, pull_output = _run_update_command(
                        [git, "pull", "--ff-only"], timeout=600, cwd=YTDLP_SOURCE_DIR,
                    )
                    if pull_output:
                        messages.extend(line for line in pull_output.splitlines() if line.strip())
                    if pull_code != 0:
                        messages.append(
                            "WARNING: yt-dlp could not be updated (for example, because its source has local changes); "
                            "the existing checkout will be used."
                        )
                    else:
                        after_code, after_output = _run_update_command(
                            [git, "rev-parse", "HEAD"], timeout=30, cwd=YTDLP_SOURCE_DIR,
                        )
                        if after_code == 0 and after_output.strip():
                            after_revision = after_output.strip().splitlines()[-1]
                            changed = before_revision != after_revision
                            if changed:
                                messages.append(f"yt-dlp runtime updated: {before_revision[:12]} -> {after_revision[:12]}")
                            else:
                                messages.append("yt-dlp standalone checkout is already up to date.")
                        else:
                            messages.append("WARNING: yt-dlp was pulled, but its new revision could not be verified.")
                else:
                    messages.append("WARNING: Could not read the existing yt-dlp Git revision; using the current checkout.")
            else:
                messages.append(
                    "WARNING: yt-dlp is a Git checkout with an unexpected origin; "
                    "it was not updated and will be used as-is."
                )
        elif actual_root == _normalized_path(APP_SOURCE_DIR):
            prefix = os.path.relpath(YTDLP_SOURCE_DIR, APP_SOURCE_DIR).replace(os.sep, "/")
            if _app_tracks_subtree_file(git, prefix, required) and _app_has_subtree_history(git, prefix):
                status_code, status_output = _run_update_command(
                    [git, "status", "--porcelain"], timeout=30, cwd=APP_SOURCE_DIR,
                )
                if status_code == 0 and not status_output.strip():
                    before_code, before_output = _run_update_command(
                        [git, "rev-parse", "HEAD"], timeout=30, cwd=APP_SOURCE_DIR,
                    )
                    pulled, pull_output = _pull_git_subtree(git, prefix, YTDLP_GIT_URL, "master")
                    if pull_output:
                        messages.extend(line for line in pull_output.splitlines() if line.strip())
                    if pulled and before_code == 0 and before_output.strip():
                        after_code, after_output = _run_update_command(
                            [git, "rev-parse", "HEAD"], timeout=30, cwd=APP_SOURCE_DIR,
                        )
                        if after_code == 0 and after_output.strip():
                            changed = before_output.strip().splitlines()[-1] != after_output.strip().splitlines()[-1]
                else:
                    messages.append(
                        "The existing yt-dlp source is an application Git subtree. Its automatic update was skipped "
                        "because the downloader repository has uncommitted changes; the existing source will be used."
                    )
            else:
                messages.append(
                    "WARNING: yt-dlp is inside the app Git worktree but is not a verified subtree; "
                    "it will be used without modifying the parent repository."
                )
        elif actual_root is None:
            messages.append("WARNING: yt-dlp source is not a Git checkout; using it without automatic updates.")
        else:
            messages.append(f"ERROR: yt-dlp belongs to an unexpected Git worktree: {actual_root}")
            return False, messages

    source_main = _ytdlp_source_main()
    if not source_main:
        messages.append("ERROR: The yt-dlp source checkout is missing yt_dlp/__main__.py.")
        return False, messages
    verify_code, version_output = _run_update_command(
        [sys.executable, source_main, "--version"], timeout=30,
    )
    if version_output:
        messages.append(f"yt-dlp source version: {version_output.splitlines()[-1]}")
    if verify_code == 0:
        messages.append("yt-dlp source is executable and ready.")
        return True, messages
    messages.append("ERROR: The yt-dlp source checkout could not be executed.")
    return False, messages


def _app_git_checkout(git: str) -> bool:
    code, output = _run_update_command(
        [git, "rev-parse", "--show-toplevel"], cwd=APP_SOURCE_DIR, timeout=15,
    )
    return code == 0 and os.path.normcase(os.path.abspath(output.strip())) == os.path.normcase(
        os.path.abspath(APP_SOURCE_DIR),
    )


def check_app_update_available(log) -> tuple[bool, bool, str]:
    git = shutil.which("git")
    if not git or not _app_git_checkout(git):
        message = "The application folder is not a Git checkout, so app updates cannot be checked."
        log(f"WARNING: {message}")
        return False, False, message
    branch_code, branch_output = _run_update_command(
        [git, "branch", "--show-current"], cwd=APP_SOURCE_DIR, timeout=15,
    )
    branch = branch_output.strip()
    if branch != "main":
        message = f"Application updates target main, but this checkout is on {branch or 'detached HEAD'}; leaving it unchanged."
        log(message)
        return True, False, message
    fetch_code, fetch_output = _run_update_command(
        [git, "fetch", "--quiet", "--prune", "origin", "main"], cwd=APP_SOURCE_DIR, timeout=120,
    )
    if fetch_code != 0:
        message = "Could not check the application repository for updates."
        log(f"WARNING: {message}")
        if fetch_output:
            log(f"[app-git] {fetch_output.splitlines()[-1]}")
        return False, False, message
    head_code, head_output = _run_update_command(
        [git, "rev-parse", "HEAD"], cwd=APP_SOURCE_DIR, timeout=15,
    )
    remote_code, remote_output = _run_update_command(
        [git, "rev-parse", "origin/main"], cwd=APP_SOURCE_DIR, timeout=15,
    )
    if head_code != 0 or remote_code != 0:
        message = "Could not determine the current or remote application revision."
        log(f"WARNING: {message}")
        return False, False, message
    head = head_output.strip()[:12]
    remote = remote_output.strip()[:12]
    if head == remote:
        message = f"Application is up to date at {head}."
        log(message)
        return True, False, message
    ancestor_code, _ = _run_update_command(
        [git, "merge-base", "--is-ancestor", "HEAD", "origin/main"],
        cwd=APP_SOURCE_DIR, timeout=15,
    )
    if ancestor_code == 0:
        message = f"Application update is available: {head} -> {remote}."
        log(message)
        return True, True, message
    message = "Application checkout has diverged from origin/main; leaving it unchanged."
    log(f"WARNING: {message}")
    return False, False, message


def update_app_source_checkout(log) -> tuple[bool, bool, str]:
    git = shutil.which("git")
    if not git or not _app_git_checkout(git):
        message = "The application folder is not a Git checkout, so app updates cannot be installed."
        log(f"ERROR: {message}")
        return False, False, message
    branch_code, branch_output = _run_update_command(
        [git, "branch", "--show-current"], cwd=APP_SOURCE_DIR, timeout=15,
    )
    branch = branch_output.strip()
    if branch != "main":
        message = f"Application updates target main, but this checkout is on {branch or 'detached HEAD'}."
        log(f"WARNING: {message}")
        return True, False, message
    code, output = _run_update_command(
        [git, "pull", "--ff-only", "origin", "main"], cwd=APP_SOURCE_DIR, timeout=180,
    )
    if output:
        for line in output.splitlines():
            if line.strip():
                log(f"[app-git] {line}")
    if code != 0:
        message = "Application update failed; the existing checkout was left unchanged."
        log(f"ERROR: {message}")
        return False, False, message
    changed = "Already up to date." not in output
    message = "Application source was updated successfully." if changed else "Application is already up to date."
    log(message)
    return True, changed, message


def parse_ffmpeg_component_names(output: str) -> set[str]:
    names: set[str] = set()
    for raw_line in output.splitlines():
        parts = raw_line.strip().split()
        if len(parts) < 2:
            continue
        flags = parts[0]
        name = parts[1]
        if name == "=":
            continue
        if re.fullmatch(r"[A-Z\.]{6,8}", flags, re.IGNORECASE):
            names.add(name.lower())
    return names


def build_final_path(src: str, target_extension: str) -> str:
    extension = target_extension.lower().lstrip(".")
    filename = os.path.basename(src)
    root = os.path.splitext(filename)[0]
    if root.lower().endswith(".temp"):
        root = root[:-len(".temp")]
    return os.path.join(os.path.dirname(src), f"{root}.{extension}")


def unique_existing_paths(paths: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for path in paths:
        absolute = os.path.abspath(path)
        key = os.path.normcase(absolute)
        if key in seen or not os.path.isfile(absolute):
            continue
        seen.add(key)
        result.append(absolute)
    return result


def snapshot_output_files(folder: str) -> dict[str, tuple[int, int]]:
    """Snapshot media files yt-dlp may create or post-process in this folder."""
    snapshot: dict[str, tuple[int, int]] = {}
    try:
        names = os.listdir(folder)
    except OSError:
        return snapshot
    for name in names:
        extension = os.path.splitext(name)[1].lower().lstrip(".")
        if extension not in DOWNLOAD_FILE_EXTENSIONS:
            continue
        path = os.path.abspath(os.path.join(folder, name))
        if not os.path.isfile(path):
            continue
        try:
            stat = os.stat(path)
            snapshot[os.path.normcase(path)] = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            continue
    return snapshot


# ---------------------------------------------------------------------------
# FFmpeg capability detection
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def detect_ffmpeg_features() -> dict:
    result = {
        "ffmpeg": None, "ffprobe": None,
        "hwaccels": set(), "encoders": set(), "decoders": set(),
    }
    ffmpeg = find_ffmpeg_executable("ffmpeg")
    ffprobe = find_ffmpeg_executable("ffprobe")
    result["ffmpeg"] = ffmpeg
    result["ffprobe"] = ffprobe
    if not ffmpeg:
        return result
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-hwaccels"],
            capture_output=True, text=True, timeout=8, check=False,
        )
        for line in (proc.stdout + proc.stderr).splitlines():
            value = line.strip().lower()
            if not value or value.startswith("hardware acceleration"):
                continue
            if re.fullmatch(r"[a-z0-9_+-]+", value):
                result["hwaccels"].add(value)
    except Exception:
        pass
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True, text=True, timeout=12, check=False,
        )
        result["encoders"] = parse_ffmpeg_component_names(proc.stdout + proc.stderr)
    except Exception:
        pass
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-decoders"],
            capture_output=True, text=True, timeout=12, check=False,
        )
        result["decoders"] = parse_ffmpeg_component_names(proc.stdout + proc.stderr)
    except Exception:
        pass
    return result


def gpu_encoder_candidates(video_codec: str, backend: str) -> list[str]:
    backend = backend.upper()
    if sys.platform.startswith("linux"):
        linux = {
            "AMD": {
                "h264": ["h264_vaapi", "h264_amf"],
                "h265": ["hevc_vaapi", "hevc_amf"],
                "vp9": ["vp9_vaapi"],
                "av1": ["av1_vaapi", "av1_amf"],
            },
            "INTEL": {
                "h264": ["h264_qsv", "h264_vaapi"],
                "h265": ["hevc_qsv", "hevc_vaapi"],
                "vp9": ["vp9_qsv", "vp9_vaapi"],
                "av1": ["av1_qsv", "av1_vaapi"],
            },
            "NVIDIA": GPU_ENCODER_CANDIDATES["NVIDIA"],
        }
        return list(linux.get(backend, {}).get(video_codec, []))
    return list(GPU_ENCODER_CANDIDATES.get(backend, {}).get(video_codec, []))


def hardware_supported_codecs(backend: str) -> list[str]:
    return [codec for codec in VIDEO_CODECS
            if codec != "copy" and gpu_encoder_candidates(codec, backend)]


def _linux_render_node_for_vendor(backend: str) -> Optional[str]:
    if not sys.platform.startswith("linux"):
        return None
    vendor_id = {"AMD": AMD_PCI_VENDOR_ID, "INTEL": INTEL_PCI_VENDOR_ID}.get(backend.upper())
    if not vendor_id:
        return None
    sys_drm = "/sys/class/drm"
    try:
        names = sorted(name for name in os.listdir(sys_drm) if re.fullmatch(r"renderD\d+", name))
    except OSError:
        return None
    for name in names:
        vendor_file = os.path.join(sys_drm, name, "device", "vendor")
        try:
            value = Path(vendor_file).read_text(encoding="ascii").strip().lower()
        except Exception:
            continue
        if value == vendor_id.lower():
            device = os.path.join("/dev/dri", name)
            if os.path.exists(device):
                return device
    return None


def _amd_device_init_args() -> list[str]:
    if sys.platform == "win32":
        return [
            "-init_hw_device", f"d3d11va=amd_d3d11:,vendor_id={AMD_PCI_VENDOR_ID}",
            "-init_hw_device", "amf=amd_amf@amd_d3d11",
            "-filter_hw_device", "amd_amf",
        ]
    return []


def _intel_qsv_device_init_args() -> list[str]:
    if sys.platform == "win32":
        return [
            "-init_hw_device", f"d3d11va=intel_d3d11:,vendor_id={INTEL_PCI_VENDOR_ID}",
            "-init_hw_device", "qsv=intel_qsv@intel_d3d11",
            "-filter_hw_device", "intel_qsv",
        ]
    if sys.platform.startswith("linux"):
        node = _linux_render_node_for_vendor("INTEL")
        if node:
            return [
                "-init_hw_device", f"vaapi=intel_va:{node}",
                "-init_hw_device", "qsv=intel_qsv@intel_va",
                "-filter_hw_device", "intel_qsv",
            ]
    return []


def _vaapi_device_init_args(backend: str) -> list[str]:
    node = _linux_render_node_for_vendor(backend)
    if not node:
        return []
    name = "amd_va" if backend.upper() == "AMD" else "intel_va"
    return ["-init_hw_device", f"vaapi={name}:{node}", "-filter_hw_device", name]


def _encoder_output_args(encoder: str) -> list[str]:
    args = ["-c:v:0", encoder]
    if encoder.endswith("_amf"):
        args += ["-usage:v:0", "transcoding"]
    return args


def usable_gpu_encoders(video_codec: str, backend: str) -> list[str]:
    features = detect_ffmpeg_features()
    return [encoder for encoder in gpu_encoder_candidates(video_codec, backend)
            if encoder in features["encoders"]]


def gpu_decode_strategies(
    encoder: str, backend: str, hwaccels: set[str],
) -> list[tuple[str, list[str]]]:
    backend = backend.upper()
    if sys.platform.startswith("linux") and encoder.endswith("_vaapi") and "vaapi" in hwaccels:
        node = _linux_render_node_for_vendor(backend)
        if node:
            name = "amd_va" if backend == "AMD" else "intel_va"
            return [(
                f"{backend} VAAPI decode",
                [
                    "-init_hw_device", f"vaapi={name}:{node}",
                    "-filter_hw_device", name,
                    "-hwaccel", "vaapi",
                    "-hwaccel_device", name,
                    "-hwaccel_output_format", "vaapi",
                    "-extra_hw_frames", "32",
                ],
            )]
        return []
    if backend == "AMD":
        if sys.platform == "win32" and "d3d11va" in hwaccels:
            return [(
                "AMD D3D11VA decode",
                [
                    *_amd_device_init_args(),
                    "-hwaccel", "d3d11va",
                    "-hwaccel_device", "amd_d3d11",
                    "-hwaccel_output_format", "d3d11",
                    "-extra_hw_frames", "32",
                ],
            )]
        return []
    if backend == "INTEL" and encoder.endswith("_qsv") and "qsv" in hwaccels:
        init = _intel_qsv_device_init_args()
        if init:
            return [(
                "Intel QSV decode",
                [*init, "-hwaccel", "qsv", "-hwaccel_device", "intel_qsv",
                 "-hwaccel_output_format", "qsv", "-extra_hw_frames", "32"],
            )]
        return [(
            "Intel QSV decode",
            ["-hwaccel", "qsv", "-hwaccel_output_format", "qsv", "-extra_hw_frames", "32"],
        )]
    if backend == "NVIDIA" and "cuda" in hwaccels:
        return [(
            "NVIDIA CUDA decode",
            ["-hwaccel", "cuda", "-hwaccel_device", "0",
             "-hwaccel_output_format", "cuda", "-extra_hw_frames", "32"],
        )]
    return []


def cpu_decode_gpu_encode_strategies(
    encoder: str, backend: str,
) -> list[tuple[str, list[str], Optional[str]]]:
    backend = backend.upper()
    if encoder.endswith("_vaapi"):
        init = _vaapi_device_init_args(backend)
        if not init:
            return []
        return [(f"vendor-bound {backend} VAAPI", init, "format=nv12,hwupload")]
    if encoder.endswith("_qsv"):
        attempts: list[tuple[str, list[str], Optional[str]]] = [("Intel QSV", [], "format=nv12")]
        init = _intel_qsv_device_init_args()
        if init:
            attempts.append(("vendor-bound Intel QSV", init, "format=nv12,hwupload"))
        return attempts
    if encoder.endswith("_amf"):
        attempts = [("AMD AMF", [], "format=nv12")]
        if sys.platform == "win32":
            attempts.append(("vendor-bound AMD AMF", _amd_device_init_args(), "format=nv12,hwupload"))
        return attempts
    if encoder.endswith("_nvenc"):
        return [("NVIDIA NVENC", [], "format=nv12")]
    return [(backend, [], "format=nv12")]


def probe_input_video(src: str) -> dict:
    features = detect_ffmpeg_features()
    ffprobe = features.get("ffprobe")
    if not ffprobe:
        return {}
    cmd = [
        ffprobe, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,profile,pix_fmt,width,height",
        "-of", "json", src,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=12, check=False)
        if proc.returncode != 0:
            return {}
        data = json.loads(proc.stdout)
        streams = data.get("streams") or []
        return streams[0] if streams else {}
    except Exception:
        return {}


def probe_input_audio(src: str) -> dict:
    features = detect_ffmpeg_features()
    ffprobe = features.get("ffprobe")
    if not ffprobe:
        return {}
    cmd = [
        ffprobe, "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=codec_name,profile,sample_rate,channels",
        "-of", "json", src,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=12, check=False)
        if proc.returncode != 0:
            return {}
        data = json.loads(proc.stdout)
        streams = data.get("streams") or []
        return streams[0] if streams else {}
    except Exception:
        return {}


def probe_input_thumbnail_stream(src: str) -> Optional[int]:
    """Return the stream index of the first attached_pic (cover art), if any."""
    features = detect_ffmpeg_features()
    ffprobe = features.get("ffprobe")
    if not ffprobe:
        return None
    cmd = [
        ffprobe, "-v", "error", "-select_streams", "v",
        "-show_entries", "stream=index:stream_disposition=attached_pic",
        "-of", "json", src,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=12, check=False)
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout)
        for stream in data.get("streams") or []:
            # Different FFprobe builds emit 1, True, or "1" here.
            disposition = stream.get("disposition") or {}
            value = disposition.get("attached_pic")
            if value in (1, True, "1"):
                index = stream.get("index")
                try:
                    return int(index) if index is not None else None
                except (TypeError, ValueError):
                    return None
    except Exception:
        return None
    return None


def probe_media_file(src: str) -> dict:
    """Read stream/container metadata used to reject incomplete outputs."""
    ffprobe = detect_ffmpeg_features().get("ffprobe")
    if not ffprobe:
        return {}
    cmd = [
        ffprobe, "-v", "error",
        "-show_entries", "format=duration:stream=codec_type:stream_disposition=attached_pic",
        "-of", "json", src,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
        if proc.returncode != 0:
            return {}
        data = json.loads(proc.stdout)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def media_file_has_expected_stream(src: str, mode: str) -> bool:
    """Require a readable stream of the requested kind before accepting output."""
    info = probe_media_file(src)
    streams = info.get("streams") or []
    if not isinstance(streams, list) or not streams:
        return False
    valid_streams = [stream for stream in streams if isinstance(stream, dict)]

    if mode in {"audio", "video"}:
        format_info = info.get("format") or {}
        duration = format_info.get("duration") if isinstance(format_info, dict) else None
        if duration is not None:
            try:
                if float(duration) <= 0:
                    return False
            except (TypeError, ValueError):
                return False

    if mode == "audio":
        return any(stream.get("codec_type") == "audio" for stream in valid_streams)
    if mode == "video":
        for stream in valid_streams:
            disposition = stream.get("disposition")
            attached_pic = disposition.get("attached_pic") if isinstance(disposition, dict) else 0
            if stream.get("codec_type") == "video" and attached_pic not in (1, True, "1"):
                return True
        return False
    if mode == "thumbnail":
        return any(stream.get("codec_type") == "video" for stream in valid_streams)
    return False


# ---------------------------------------------------------------------------
# Download/conversion worker
# ---------------------------------------------------------------------------


class Worker(threading.Thread):
    def __init__(self, urls: list[str], opts: dict, output_queue: queue.Queue):
        super().__init__(daemon=True)
        self.urls = urls
        self.url = urls[0] if urls else ""
        self.opts = opts
        self.q = output_queue
        self.proc: Optional[subprocess.Popen] = None
        self.cancel_event = threading.Event()
        self.active_output_folder: Optional[str] = None
        self.active_before_download: dict[str, tuple[int, int]] = {}
        self.downloaded_files: list[str] = []
        self.ytdlp_reported_errors: list[str] = []
        self.preserved_thumbnail_paths: set[str] = set()
        self.last_opus_cover_embedding_succeeded = False

    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def cancel(self) -> None:
        self.cancel_event.set()
        proc = self.proc
        if proc is None or proc.poll() is not None:
            return
        if sys.platform == "win32":
            taskkill = shutil.which("taskkill") or os.path.join(
                os.environ.get("SystemRoot", r"C:\Windows"), "System32", "taskkill.exe",
            )
            try:
                subprocess.run(
                    [taskkill, "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=10, check=False,
                )
                return
            except (OSError, subprocess.TimeoutExpired):
                pass
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            try:
                proc.kill()
            except OSError:
                pass

    def _cleanup_cancelled_files(self) -> None:
        folder = self.active_output_folder
        if not folder:
            return
        candidates: set[str] = set(self.downloaded_files)
        try:
            for name in os.listdir(folder):
                path = os.path.abspath(os.path.join(folder, name))
                extension = os.path.splitext(name)[1].lower()
                if (
                    extension in CLEANUP_EXTS
                    or ".temp." in name.lower()
                    or (
                        os.path.normcase(path) not in self.active_before_download
                        and extension.lstrip(".") in DOWNLOAD_FILE_EXTENSIONS
                    )
                ):
                    candidates.add(path)
        except OSError:
            pass
        removed: list[str] = []
        for path in candidates:
            if not os.path.isfile(path):
                continue
            if os.path.normcase(path) in self.active_before_download:
                try:
                    current = os.stat(path)
                except OSError:
                    continue
                if (
                    current.st_mtime_ns == self.active_before_download[os.path.normcase(path)][0]
                    and current.st_size == self.active_before_download[os.path.normcase(path)][1]
                ):
                    continue
            try:
                os.remove(path)
                removed.append(path)
            except OSError as exc:
                self.q.put(("log", f"Could not remove cancelled download file {path}: {exc}"))
        if removed:
            self.q.put(("log", f"Removed cancelled temporary/output files: {', '.join(removed)}"))

    def _log_capabilities(self) -> None:
        features = detect_ffmpeg_features()
        ffmpeg = features.get("ffmpeg")
        if not ffmpeg:
            if sys.platform.startswith("linux"):
                self.q.put(("error", "ffmpeg was not found in the dedicated build output or on the Linux system PATH."))
            else:
                self.q.put(("error", "ffmpeg was not found in binaries/, beside the script, or on PATH."))
            return
        self.q.put(("log", f"Build: {APP_VERSION}"))
        self.q.put(("log", f"FFmpeg: {ffmpeg}"))
        if features["hwaccels"]:
            self.q.put(("log", f"FFmpeg hwaccels: {', '.join(sorted(features['hwaccels']))}"))
        else:
            self.q.put(("log", "FFmpeg reports no hardware acceleration methods."))
        selected_codec = self.opts.get("video_codec", "copy")
        backend = self.opts.get("encoder_backend", "CPU")
        self.q.put(("log", f"Forced encoder backend: {backend}"))
        self.q.put((
            "log",
            "yt-dlp audio conversion: "
            + ("enabled" if self.opts.get("use_ytdlp_audio_conversion", True) else "disabled"),
        ))
        self.q.put((
            "log",
            "Thumbnail, metadata, and chapter embedding: "
            + ("enabled" if self.opts.get("embed_metadata", False) else "disabled"),
        ))
        if backend == "CPU" or selected_codec in ("copy", None):
            return
        mapped = gpu_encoder_candidates(selected_codec, backend)
        compiled = [encoder for encoder in mapped if encoder in features["encoders"]]
        if compiled:
            labels = [GPU_ENCODER_LABELS.get(item, item) for item in compiled]
            self.q.put(("log", f"Compiled {backend} encoder(s) for {selected_codec}: {', '.join(labels)}"))
        elif mapped:
            self.q.put((
                "log",
                f"No compiled {backend} encoder was found for {selected_codec}. "
                "The job will fall back to CPU encoding for this codec.",
            ))
        else:
            self.q.put((
                "log",
                f"{selected_codec} has no {backend} hardware encoder mapping. "
                "The job will fall back to CPU encoding for this codec.",
            ))

    def _get_playlist_title(self, url: str) -> Optional[str]:
        if not self.opts.get("download_playlist", True):
            return None
        command = get_ytdlp_command()
        if not command:
            return None
        try:
            env, temp_dir = _ytdlp_environment()
            proc = subprocess.Popen(
                [*command, url, "--dump-single-json", "--flat-playlist",
                 "--no-warnings", "--yes-playlist", "--paths", f"temp:{temp_dir}"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                env=env,
            )
            self.proc = proc
            stdout, stderr = proc.communicate(timeout=45)
            self.proc = None
            if proc.returncode == 0:
                data = json.loads(stdout)
                if is_playlist_info(data):
                    return data.get("title") or "playlist"
            elif stderr.strip():
                self.q.put(("log", f"Playlist title lookup failed: {stderr.strip()}"))
        except subprocess.TimeoutExpired:
            if self.proc is not None:
                self.cancel()
            self.proc = None
            self.q.put(("log", "Playlist title lookup timed out."))
        except Exception as exc:
            self.proc = None
            self.q.put(("log", f"Playlist title lookup failed: {exc}"))
        return None

    def _build_outtmpl(self, outdir: str, mode: str) -> tuple[str, str]:
        del mode
        playlist_title = self._get_playlist_title(self.url)
        if playlist_title:
            folder = os.path.join(outdir, sanitize_filename(playlist_title))
        else:
            folder = outdir
        os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, "%(title)s.%(ext)s"), folder

    def _stream_process(self, proc: subprocess.Popen, prefix: Optional[str] = None) -> int:
        self.proc = proc
        try:
            if proc.stdout is not None:
                for line in iter(proc.stdout.readline, ""):
                    if self.cancelled:
                        self.cancel()
                        break
                    if line == "":
                        break
                    text = line.rstrip()
                    if not text:
                        continue
                    if prefix:
                        self.q.put(("log", f"{prefix} {text}"))
                    else:
                        self.q.put(("log", text))
            proc.wait()
            return int(proc.returncode or 0)
        except Exception as exc:
            self.q.put(("log", f"Process streaming error: {exc}"))
            return -1
        finally:
            self.proc = None

    def _use_ytdlp_video_native(self) -> bool:
        return (
            self.opts.get("video_codec") == "copy"
            and self.opts.get("audio_codec") == "copy"
        )

    def _run_yt_dlp_subprocess(self, outtmpl: str, mode: str) -> bool:
        command = get_ytdlp_command()
        if not command:
            self.q.put(("error", "yt-dlp was not found after the startup update."))
            return False
        playlist_enabled = bool(self.opts.get("download_playlist", True))
        embed_metadata = mode in ("audio", "video") and bool(
            self.opts.get("embed_metadata", False)
        )
        download_url, thumbnail_source = select_download_url_for_thumbnail(
            self.url, mode, embed_metadata,
        )
        if embed_metadata and mode in ("audio", "video"):
            self.q.put(("log", f"Thumbnail source selected: {thumbnail_source}."))
        if download_url != self.url:
            self.q.put((
                "log",
                "Video mode received a YouTube Music URL; using the equivalent regular YouTube URL "
                "so the embedded thumbnail is the standard video thumbnail instead of square Music artwork.",
            ))
        cmd = [
            *command, download_url, "-o", outtmpl,
            "--no-warnings", "--no-color", "--newline", "--force-overwrites",
            "--no-embed-subs", "--no-write-subs", "--no-write-auto-subs",
            "--yes-playlist" if playlist_enabled else "--no-playlist",
        ]
        env, temp_dir = _ytdlp_environment()
        cmd += ["--paths", f"temp:{temp_dir}"]
        if playlist_enabled:
            # Skip unavailable playlist entries but continue downloading the rest.
            # ERROR lines are classified below so unrelated failures stay visible.
            cmd.append("--ignore-errors")
        container = str(self.opts.get("container") or "").lower().lstrip(".")
        native_audio_conversion = mode == "audio" and should_use_ytdlp_audio_conversion(
            container, embed_metadata,
            bool(self.opts.get("use_ytdlp_audio_conversion", True)),
        )
        native_video_processing = mode == "video" and self._use_ytdlp_video_native()
        # YouTube Music pages can expose a 16:9 thumbnail containing square
        # album art on a generated background. For audio, download the image as
        # a sidecar and crop it to 1:1 ourselves before embedding it. Video mode
        # intentionally keeps the regular YouTube 16:9 thumbnail.
        youtube_music_audio_cover = (
            mode == "audio"
            and embed_metadata
            and is_youtube_music_url(self.url)
            and container in COVER_ART_AUDIO_CONTAINERS
        )
        force_app_audio_cover = (
            mode == "audio"
            and embed_metadata
            and container == "m4a"
        )
        ytdlp_can_embed_thumbnail = (
            embed_metadata
            and not youtube_music_audio_cover
            and not force_app_audio_cover
            and container in YTDLP_THUMBNAIL_CONTAINERS
            and (
                mode != "audio"
                or (
                    native_audio_conversion
                    and ytdlp_supports_audio_container(container, embed_metadata)
                )
            )
        )
        ffmpeg_thumbnail_fallback = (
            embed_metadata
            and mode == "audio"
            and not ytdlp_can_embed_thumbnail
            and container in COVER_ART_AUDIO_CONTAINERS
        )
        # Keep cover-art audio conversion in this app's FFmpeg path. This makes
        # the thumbnail and final M4A part of one mux operation instead of
        # relying on yt-dlp's postprocessor followed by a second remux.
        if native_audio_conversion and ffmpeg_thumbnail_fallback:
            native_audio_conversion = False
            self.q.put((
                "log",
                f"Using the app FFmpeg path for {container} so the final audio mux includes the cover art.",
            ))

        if mode == "audio" and not native_audio_conversion:
            if not self.opts.get("use_ytdlp_audio_conversion", True):
                self.q.put((
                    "log",
                    f"Settings: yt-dlp audio conversion is disabled; FFmpeg will convert the downloaded audio to {container}.",
                ))
            else:
                self.q.put((
                    "log",
                    f"yt-dlp audio conversion is not selected as the backend for {container}; FFmpeg will perform the conversion.",
                ))

        if embed_metadata:
            cmd += ["--embed-metadata", "--embed-chapters"]
            if ytdlp_can_embed_thumbnail:
                cmd += ["--embed-thumbnail", "--convert-thumbnails", "jpg"]
            elif ffmpeg_thumbnail_fallback:
                # Keep the downloaded cover as a sidecar so the app can select/crop
                # the intended artwork and replace any non-square generated cover.
                # Explicitly disable embedding here, including yt-dlp config defaults.
                cmd += ["--no-embed-thumbnail", "--write-thumbnail", "--convert-thumbnails", "jpg"]
            if ytdlp_can_embed_thumbnail and container in {"mp3", "m4a", "mp4", "mov"}:
                # Keep the JPEG cover stream compatible with MP4-family muxers.
                cmd += ["--ppa", "EmbedThumbnail+ffmpeg_o:-c:v mjpeg"]
            if ytdlp_can_embed_thumbnail:
                self.q.put((
                    "log",
                    "yt-dlp will embed the thumbnail, metadata, and chapters; subtitles are disabled.",
                ))
            elif ffmpeg_thumbnail_fallback:
                if youtube_music_audio_cover:
                    self.q.put((
                        "log",
                        "yt-dlp will write the YouTube Music artwork separately; the app will crop it to a square and embed it without the 16:9 background.",
                    ))
                else:
                    self.q.put((
                        "log",
                        "yt-dlp will embed metadata and chapters; FFmpeg will embed the thumbnail in the final audio file.",
                    ))
            else:
                self.q.put((
                    "log",
                    f"yt-dlp will embed metadata and chapters; thumbnail embedding is unsupported for {container or 'the selected format'}.",
                ))

        # Point yt-dlp at this app's FFmpeg whenever it will be doing any
        # postprocessing, so the intermediate and metadata come from the same
        # FFmpeg build.
        if mode in ("audio", "video"):
            ffmpeg = find_ffmpeg_executable("ffmpeg")
            if ffmpeg:
                cmd += ["--ffmpeg-location", os.path.dirname(ffmpeg)]
            elif embed_metadata:
                self.q.put(("log", "WARNING: yt-dlp embedding is enabled, but FFmpeg was not found."))

        if mode == "thumbnail":
            cmd += ["--skip-download", "--write-thumbnail"]
        elif mode == "audio":
            cmd += ["-f", "bestaudio/best"]
            audio_format = str(self.opts.get("container") or "best").lower()
            if native_audio_conversion:
                cmd += ["-x", "--audio-format", audio_format]
                self.q.put((
                    "log",
                    f"yt-dlp audio post-processing enabled: --audio-format {audio_format}",
                ))
        else:
            if native_video_processing:
                merge_format = str(self.opts.get("container") or "mp4").lower().lstrip(".")
                cmd += ["-f", "bestvideo+bestaudio/best", "--merge-output-format", merge_format]
                self.q.put((
                    "log",
                    f"yt-dlp native video processing enabled: "
                    f"--merge-output-format {merge_format} (copy/copy, no FFmpeg pass)",
                ))
            else:
                cmd += ["-f", "bestvideo+bestaudio/best", "--merge-output-format", "mkv"]
        self.q.put(("log", f"Starting yt-dlp: {command_text(cmd)}"))
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                bufsize=1, stdin=subprocess.DEVNULL, env=env,
            )
        except Exception as exc:
            self.q.put(("error", f"Failed to start yt-dlp: {exc}"))
            return False
        self.proc = proc
        reported_paths: set[str] = set()
        reported_errors: list[str] = []
        destination_re = re.compile(r"Destination:\s+(.*)")
        merging_re = re.compile(r'Merging formats into\s*(?:"([^"]+)"|(.+))')
        thumbnail_re = re.compile(r"Writing video thumbnail\s+\d+\s+to:\s+(.*)")
        if proc.stdout is not None:
            for line in iter(proc.stdout.readline, ""):
                if self.cancelled:
                    self.cancel()
                    break
                if line == "":
                    break
                text = line.rstrip()
                if text:
                    self.q.put(("log", text))
                    if text.lstrip().startswith("ERROR:"):
                        reported_errors.append(text.strip())
                match = destination_re.search(text)
                if match:
                    reported_paths.add(os.path.abspath(match.group(1).strip().strip('"')))
                match = merging_re.search(text)
                if match:
                    value = (match.group(1) or match.group(2) or "").strip().strip('"')
                    if value:
                        reported_paths.add(os.path.abspath(value))
                match = thumbnail_re.search(text)
                if match:
                    reported_paths.add(os.path.abspath(match.group(1).strip().strip('"')))
        proc.wait()
        self.proc = None
        if self.cancelled:
            return False
        self.downloaded_files.extend(sorted(reported_paths))
        self.ytdlp_reported_errors = reported_errors

        # yt-dlp can return a non-zero status after downloading all accessible
        # playlist entries. Downgrade only recognized per-item unavailability;
        # keep metadata, conversion, authentication, and other errors fatal.
        only_unavailable_playlist_items = (
            playlist_enabled
            and bool(reported_errors)
            and all(is_unavailable_playlist_item_error(error) for error in reported_errors)
        )
        if reported_errors and not only_unavailable_playlist_items:
            self.q.put((
                "error",
                f"yt-dlp reported {len(reported_errors)} error(s); see the log above. "
                "These were not classified as harmless unavailable playlist entries.",
            ))
            return False
        if proc.returncode != 0 and not only_unavailable_playlist_items:
            self.q.put(("error", f"yt-dlp exited with code {proc.returncode}"))
            return False
        if only_unavailable_playlist_items:
            self.q.put((
                "log",
                f"yt-dlp skipped {len(reported_errors)} unavailable playlist item(s); "
                "accessible items were allowed to finish.",
            ))
        else:
            self.q.put(("log", "yt-dlp finished."))
        return True

    def _find_changed_output_files(
        self, out_folder: str, before: dict[str, tuple[int, int]],
    ) -> list[str]:
        after = snapshot_output_files(out_folder)
        changed_keys = {
            normalized for normalized, signature in after.items()
            if before.get(normalized) != signature
        }
        if not changed_keys:
            return []
        try:
            names = os.listdir(out_folder)
        except OSError:
            return []
        candidates: list[str] = []
        for name in names:
            path = os.path.abspath(os.path.join(out_folder, name))
            if os.path.normcase(path) in changed_keys and os.path.isfile(path):
                candidates.append(path)
        return unique_existing_paths(candidates)

    def _audio_args(self, audio_codec: Optional[str], mode: str) -> list[str]:
        if mode == "thumbnail":
            return []
        if audio_codec in (None, "copy"):
            return ["-c:a", "copy"]
        ffmpeg_codec = AUDIO_FFMPEG_CODEC.get(audio_codec)
        if not ffmpeg_codec:
            return ["-c:a", "copy"]
        args = ["-c:a", ffmpeg_codec]
        if audio_codec == "aac":
            args += ["-b:a", "192k"]
        elif audio_codec == "opus":
            args += ["-b:a", "160k"]
        elif audio_codec == "mpeg-1":
            args += ["-q:a", "2"]
        elif audio_codec == "mpeg-2":
            args += ["-b:a", "192k"]
        return args

    def _copy_audio_compatible(self, source_codec: str, dst: str) -> bool:
        codec = (source_codec or "").lower()
        extension = os.path.splitext(dst)[1].lower()
        if extension == ".mkv":
            return True
        if extension == ".webm":
            return codec in {"opus", "vorbis"}
        if extension in {".mp4", ".mov", ".m4a"}:
            return codec in {"aac", "alac", "mp3", "mp2", "ac3", "eac3", "flac"}
        if extension == ".mp3":
            return codec == "mp3"
        if extension == ".wav":
            return codec.startswith("pcm_")
        if extension == ".flac":
            return codec == "flac"
        if extension == ".opus":
            return codec == "opus"
        return False

    def _fallback_audio_codec_for_container(self, dst: str) -> Optional[str]:
        extension = os.path.splitext(dst)[1].lower()
        return {
            ".mp4": "aac", ".mov": "aac", ".m4a": "aac", ".mp3": "mpeg-1",
            ".wav": "lpcm", ".flac": "flac", ".opus": "opus", ".webm": "opus",
        }.get(extension)

    def _resolved_audio_args(
        self, src: str, dst: str, audio_codec: Optional[str], mode: str,
    ) -> list[str]:
        if audio_codec not in (None, "copy"):
            return self._audio_args(audio_codec, mode)
        info = probe_input_audio(src)
        source_codec = str(info.get("codec_name") or "").lower()
        if source_codec and self._copy_audio_compatible(source_codec, dst):
            self.q.put(("log", f"Audio stream copy is compatible: {source_codec} -> {os.path.splitext(dst)[1].lower()}"))
            return ["-c:a", "copy"]
        fallback = self._fallback_audio_codec_for_container(dst)
        if fallback:
            shown_source = source_codec or "unknown codec"
            self.q.put((
                "log",
                f"Audio stream copy is not compatible: {shown_source} -> "
                f"{os.path.splitext(dst)[1].lower()}. Transcoding audio as {fallback} instead.",
            ))
            return self._audio_args(fallback, mode)
        return ["-c:a", "copy"]

    def _muxer_args(
        self, dst: str, video_codec: Optional[str], cover_art: bool = False,
    ) -> list[str]:
        extension = os.path.splitext(dst)[1].lower()
        args: list[str] = []
        # use_metadata_tags preserves yt-dlp metadata fields the mov muxer would
        # otherwise silently drop.
        if extension in (".mp4", ".mov"):
            args += ["-movflags", "+faststart+use_metadata_tags"]
        elif extension == ".m4a" and not cover_art:
            args += ["-movflags", "+use_metadata_tags"]
        if video_codec == "h265" and extension in (".mp4", ".mov"):
            args += ["-tag:v:0", "hvc1"]
        return args

    def _run_ffmpeg_attempt(
        self, label: str, cmd: list[str], dst: str,
        expected_mode: Optional[str] = None,
    ) -> bool:
        dst_abs = os.path.abspath(dst)
        output_directory = os.path.dirname(dst_abs) or "."
        output_name = os.path.basename(dst_abs)
        output_stem, output_extension = os.path.splitext(output_name)
        try:
            fd, temporary_dst = tempfile.mkstemp(
                prefix=f"{output_stem}.temp.", suffix=output_extension,
                dir=output_directory,
            )
            os.close(fd)
            os.remove(temporary_dst)
        except OSError as exc:
            self.q.put(("log", f"{label} could not prepare a temporary output: {exc}"))
            return False

        command = list(cmd)
        if not command or os.path.normcase(os.path.abspath(command[-1])) != os.path.normcase(dst_abs):
            self.q.put(("log", f"{label} has no recognizable output argument; refusing to overwrite {dst_abs}."))
            try:
                if os.path.isfile(temporary_dst):
                    os.remove(temporary_dst)
            except OSError:
                pass
            return False
        command[-1] = temporary_dst
        self.q.put(("log", f"{label}: {command_text(command)}"))
        try:
            proc = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                bufsize=1, stdin=subprocess.DEVNULL,
            )
        except Exception as exc:
            self.q.put(("log", f"{label} could not start: {exc}"))
            try:
                if os.path.isfile(temporary_dst):
                    os.remove(temporary_dst)
            except OSError:
                pass
            return False
        return_code = self._stream_process(proc, prefix="[ffmpeg]")
        if return_code == 0 and os.path.isfile(temporary_dst) and os.path.getsize(temporary_dst) > 0:
            if expected_mode and not media_file_has_expected_stream(temporary_dst, expected_mode):
                self.q.put(("log", f"{label} produced an unreadable or incomplete {expected_mode} file."))
            else:
                try:
                    os.replace(temporary_dst, dst_abs)
                    self.q.put(("log", f"{label} succeeded."))
                    return True
                except OSError as exc:
                    self.q.put(("log", f"{label} could not replace the final file: {exc}"))
        else:
            self.q.put(("log", f"{label} failed with code {return_code}."))
        try:
            if os.path.isfile(temporary_dst):
                os.remove(temporary_dst)
        except OSError:
            pass
        return False

    def _base_video_output_args(
        self, dst: str, video_args: list[str], audio_args: list[str],
        video_codec: str, video_filter: Optional[str],
    ) -> list[str]:
        extension = os.path.splitext(dst)[1].lower()
        args = [
            "-map", "0:v:0?", "-map", "0:a:0?",
            "-map_metadata", "0",
            "-map_metadata:s:v", "0:s:v",
            "-map_metadata:s:a", "0:s:a",
        ]
        if self.opts.get("embed_metadata", False):
            args += ["-map_chapters", "0"]
        if extension == ".mkv":
            args += ["-map", "0:t?"]
        args += ["-sn"]
        if video_filter:
            args += ["-filter:v:0", video_filter]
        args += video_args
        args += audio_args
        args += self._muxer_args(dst, video_codec)
        args += [dst]
        return args

    def _convert_video(
        self, ffmpeg: str, src: str, dst: str,
        video_codec: str, audio_codec: str,
        thumbnail_path: Optional[str] = None,
    ) -> bool:
        features = detect_ffmpeg_features()
        audio_args = self._resolved_audio_args(src, dst, audio_codec, "video")
        backend = self.opts.get("encoder_backend", "CPU")
        extension = os.path.splitext(dst)[1].lower()
        has_external_cover = (
            thumbnail_path is not None
            and os.path.isfile(thumbnail_path)
            and extension in {".mp4", ".mov", ".mkv"}
        )

        def input_command(prefix_args: Iterable[str] = ()) -> list[str]:
            command = [ffmpeg, "-y", "-nostdin", *prefix_args, "-i", src]
            if has_external_cover and extension in {".mp4", ".mov"}:
                command += ["-i", thumbnail_path]
            return command

        def add_external_cover_args(command: list[str]) -> None:
            if not has_external_cover:
                return
            if extension in {".mp4", ".mov"}:
                cover_args = [
                    "-map", "1:v:0?", "-c:v:1", "mjpeg",
                    "-disposition:v:1", "attached_pic",
                ]
            else:
                cover_args = [
                    "-attach", thumbnail_path,
                    "-metadata:s:t:0", "mimetype=image/jpeg",
                    "-metadata:s:t:0", "filename=cover.jpg",
                ]
            command[-1:-1] = cover_args

        input_info = probe_input_video(src)
        if input_info:
            self.q.put((
                "log",
                "Input video: "
                f"codec={input_info.get('codec_name', 'unknown')}, "
                f"pixel_format={input_info.get('pix_fmt', 'unknown')}, "
                f"size={input_info.get('width', '?')}x{input_info.get('height', '?')}",
            ))
        if video_codec == "copy":
            cmd = input_command()
            cmd += self._base_video_output_args(
                dst=dst, video_args=["-c:v", "copy"], audio_args=audio_args,
                video_codec=video_codec, video_filter=None,
            )
            add_external_cover_args(cmd)
            return self._run_ffmpeg_attempt("Stream-copy/remux", cmd, dst, expected_mode="video")
        cpu_video_args = CPU_VIDEO_ENCODER_ARGS.get(video_codec)
        if not cpu_video_args:
            self.q.put(("error", f"No encoder mapping exists for {video_codec}."))
            return False

        def run_cpu_fallback(reason: str) -> bool:
            self.q.put(("log", reason))
            cpu_cmd = input_command()
            cpu_cmd += self._base_video_output_args(
                dst=dst, video_args=cpu_video_args, audio_args=audio_args,
                video_codec=video_codec, video_filter=None,
            )
            add_external_cover_args(cpu_cmd)
            return self._run_ffmpeg_attempt(
                "CPU decode + CPU encode", cpu_cmd, dst, expected_mode="video",
            )

        if backend == "CPU":
            return run_cpu_fallback(f"Forced CPU encoder for {video_codec}.")
        mapped_encoders = gpu_encoder_candidates(video_codec, backend)
        gpu_encoders = usable_gpu_encoders(video_codec, backend) if mapped_encoders else []
        if not gpu_encoders:
            if not mapped_encoders:
                reason = (
                    f"The selected {backend} backend has no hardware encoder mapping for "
                    f"{video_codec}. Falling back to CPU encoding."
                )
            else:
                expected = ", ".join(mapped_encoders)
                reason = (
                    f"The selected {backend} backend does not have a usable encoder for "
                    f"{video_codec} (expected: {expected}). Falling back to CPU encoding."
                )
            return run_cpu_fallback(reason)
        for encoder in gpu_encoders:
            label = GPU_ENCODER_LABELS.get(encoder, encoder)
            self.q.put(("log", f"Forced {backend} encoder: {label}"))
            for decode_label, decode_args in gpu_decode_strategies(
                encoder, backend, features["hwaccels"],
            ):
                gpu_decode_cmd = input_command(decode_args)
                gpu_decode_cmd += self._base_video_output_args(
                    dst=dst, video_args=_encoder_output_args(encoder),
                    audio_args=audio_args, video_codec=video_codec, video_filter=None,
                )
                add_external_cover_args(gpu_decode_cmd)
                if self._run_ffmpeg_attempt(
                    f"{decode_label} + {backend} encode ({label})", gpu_decode_cmd, dst,
                    expected_mode="video",
                ):
                    return True
            self.q.put((
                "log",
                f"Hardware decoding failed or was unavailable; retrying CPU decode "
                f"while keeping {label} encoding on the selected {backend} backend.",
            ))
            for strategy_label, prefix_args, video_filter in cpu_decode_gpu_encode_strategies(encoder, backend):
                direct_cmd = input_command(prefix_args)
                direct_cmd += self._base_video_output_args(
                    dst=dst, video_args=_encoder_output_args(encoder),
                    audio_args=audio_args, video_codec=video_codec,
                    video_filter=video_filter,
                )
                add_external_cover_args(direct_cmd)
                if self._run_ffmpeg_attempt(
                    f"CPU decode + {strategy_label} encode ({label})", direct_cmd, dst,
                    expected_mode="video",
                ):
                    return True
        return run_cpu_fallback(
            f"All {backend} GPU encoding attempts failed for {video_codec}. "
            "Falling back to CPU encoding."
        )

    def _finalize_ytdlp_output(self, src: str, dst: str, label: str = "output") -> bool:
        src_abs = os.path.abspath(src)
        dst_abs = os.path.abspath(dst)
        if label in {"audio", "video"} and not media_file_has_expected_stream(src_abs, label):
            self.q.put((
                "error",
                f"yt-dlp {label} is unreadable or incomplete and was not promoted to a final output: {src_abs}",
            ))
            return False
        if os.path.normcase(src_abs) == os.path.normcase(dst_abs):
            return os.path.isfile(dst_abs) and os.path.getsize(dst_abs) > 0
        try:
            os.replace(src_abs, dst_abs)
        except OSError as exc:
            self.q.put(("error", f"Could not finalize yt-dlp {label}: {exc}"))
            return False
        if not os.path.isfile(dst_abs) or os.path.getsize(dst_abs) <= 0:
            self.q.put(("error", f"yt-dlp {label} is missing or empty: {dst_abs}"))
            return False
        self.q.put((
            "log",
            f"yt-dlp {label} finalized without a second FFmpeg conversion: {dst_abs}",
        ))
        return True

    def _convert_audio(
        self, ffmpeg: str, src: str, dst: str, audio_codec: str,
        thumbnail_path: Optional[str] = None,
    ) -> bool:
        extension = os.path.splitext(dst)[1].lower().lstrip(".")
        embed_thumb = bool(self.opts.get("embed_metadata", False)) \
            and extension in COVER_ART_AUDIO_CONTAINERS
        opus_target = embed_thumb and extension == "opus"
        opus_cover_path: Optional[str] = None
        self.last_opus_cover_embedding_succeeded = False

        cmd = [ffmpeg, "-y", "-nostdin", "-i", src]
        if opus_target:
            # Ogg Opus does not mux a JPEG as an attached video stream. Keep the
            # audio-only remux/transcode here, then write the cover into the
            # Vorbis-comment METADATA_BLOCK_PICTURE field with Mutagen below.
            cmd += ["-map", "0:a:0?", "-vn"]
            if thumbnail_path and os.path.isfile(thumbnail_path):
                opus_cover_path = thumbnail_path
                self.q.put((
                    "log",
                    "Ogg Opus cover art will be embedded as METADATA_BLOCK_PICTURE; "
                    "FFmpeg will only process the audio stream.",
                ))
            else:
                self.q.put((
                    "log",
                    f"No external cover image was available for {os.path.basename(src)}; "
                    "the Opus audio will be written without replacing any existing picture tags.",
                ))
        elif embed_thumb:
            # An explicitly supplied sidecar is the caller's chosen artwork and
            # must override an existing embedded cover when replacing thumbnails.
            if thumbnail_path and os.path.isfile(thumbnail_path):
                cmd += ["-i", thumbnail_path]
                cmd += ["-map", "0:a:0?", "-map", "1:v:0?"]
                cmd += [
                    "-c:v:0", "mjpeg",
                    "-disposition:v:0", "attached_pic",
                    "-metadata:s:v:0", "title=Album cover",
                    "-metadata:s:v:0", "comment=Cover (front)",
                ]
            else:
                thumb_index = probe_input_thumbnail_stream(src)
                if thumb_index is not None:
                    cmd += ["-map", "0:a:0?", "-map", f"0:{thumb_index}"]
                    # mjpeg is accepted as APIC/PICTURE/covr in the other audio
                    # containers supported by this FFmpeg path. Ogg Opus is
                    # intentionally handled by the Mutagen path above.
                    cmd += [
                        "-c:v:0", "mjpeg",
                        "-disposition:v:0", "attached_pic",
                        "-metadata:s:v:0", "title=Album cover",
                        "-metadata:s:v:0", "comment=Cover (front)",
                    ]
                else:
                    cmd += ["-map", "0:a:0?", "-vn"]
                    self.q.put((
                        "log",
                        f"No usable cover image was found for {os.path.basename(src)}; audio will be converted without embedded artwork.",
                    ))
        else:
            cmd += ["-map", "0:a:0?", "-vn"]

        cmd += ["-map_metadata", "0", "-map_metadata:s:a", "0:s:a"]
        if self.opts.get("embed_metadata", False):
            cmd += ["-map_chapters", "0"]
        cmd += self._resolved_audio_args(src, dst, audio_codec, "audio")
        cmd += self._muxer_args(
            dst, None,
            cover_art=bool(thumbnail_path and os.path.isfile(thumbnail_path)),
        )
        cmd += [dst]

        converted = self._run_ffmpeg_attempt("Audio conversion", cmd, dst, expected_mode="audio")
        if not converted:
            return False

        if opus_target and opus_cover_path:
            embedded, error = embed_opus_cover_art(dst, opus_cover_path)
            if embedded:
                self.last_opus_cover_embedding_succeeded = True
                self.q.put((
                    "log",
                    f"Embedded cover art in Ogg Opus METADATA_BLOCK_PICTURE: {dst}",
                ))
            else:
                normalized = os.path.normcase(os.path.abspath(opus_cover_path))
                self.preserved_thumbnail_paths.add(normalized)
                self.q.put((
                    "log",
                    f"WARNING: Opus audio was created, but its cover could not be embedded ({error}). "
                    f"The cover image will be kept beside the audio file: {opus_cover_path}",
                ))
        return True

    @staticmethod
    def _thumbnail_has_matching_solid_side_bars(rgb: bytes, sample_width: int = 96, sample_height: int = 54) -> bool:
        """Return True only when matching side bars surround a square center."""
        if (
            sample_width <= sample_height
            or (sample_width - sample_height) % 2
            or len(rgb) != sample_width * sample_height * 3
        ):
            return False
        side_width = (sample_width - sample_height) // 2
        if side_width < 12:
            return False

        def region_stats(
            x_start: int, x_end: int,
        ) -> tuple[tuple[float, float, float], float, float]:
            count = (x_end - x_start) * sample_height
            sums = [0, 0, 0]
            pixels: list[tuple[int, int, int]] = []
            for y in range(sample_height):
                row_start = (y * sample_width + x_start) * 3
                row_end = (y * sample_width + x_end) * 3
                row = rgb[row_start:row_end]
                for offset in range(0, len(row), 3):
                    pixel = (row[offset], row[offset + 1], row[offset + 2])
                    pixels.append(pixel)
                    sums[0] += pixel[0]
                    sums[1] += pixel[1]
                    sums[2] += pixel[2]
            means = tuple(total / count for total in sums)
            deviation = sum(
                abs(pixel[channel] - means[channel])
                for pixel in pixels for channel in range(3)
            ) / (count * 3)
            maximum_deviation = max(
                abs(pixel[channel] - means[channel])
                for pixel in pixels for channel in range(3)
            )
            return means, deviation, maximum_deviation

        left_mean, left_deviation, left_max_deviation = region_stats(0, side_width)
        right_mean, right_deviation, right_max_deviation = region_stats(
            sample_width - side_width, sample_width,
        )
        _, center_deviation, _ = region_stats(side_width, sample_width - side_width)
        side_color_difference = sum(abs(left_mean[i] - right_mean[i]) for i in range(3)) / 3

        # The bars must be genuinely flat and matching. This prevents ordinary
        # 16:9 thumbnails with dark or similarly colored edge content from
        # being mistaken for centered square artwork.
        if (
            side_color_difference > 10
            or max(left_deviation, right_deviation) > 6
            or max(left_max_deviation, right_max_deviation) > 18
        ):
            return False
        return center_deviation >= max(14, max(left_deviation, right_deviation) * 2 + 6)

    def _square_youtube_music_thumbnail(self, thumbnail_path: str) -> bool:
        """Crop only 16:9 YouTube Music thumbnails with clear centered-square artwork.

        Ordinary 16:9 thumbnails, including those with detailed or differently
        colored side content, are kept at their original dimensions.
        """
        if not os.path.isfile(thumbnail_path):
            return False
        info = probe_input_video(thumbnail_path)
        try:
            width, height = int(info.get("width") or 0), int(info.get("height") or 0)
        except (TypeError, ValueError):
            width = height = 0
        if width <= 0 or height <= 0:
            self.q.put(("log", f"Could not determine thumbnail dimensions; preserving the original image: {thumbnail_path}"))
            return True
        if width == height:
            self.q.put(("log", f"YouTube Music thumbnail is already square; preserving it: {thumbnail_path}"))
            return True

        aspect_ratio = width / height
        if not (1.70 <= aspect_ratio <= 1.85 and width > height):
            self.q.put(("log", f"YouTube Music thumbnail is not a 16:9-style image; preserving its {width}x{height} dimensions: {thumbnail_path}"))
            return True

        ffmpeg = find_ffmpeg_executable("ffmpeg")
        if not ffmpeg:
            self.q.put(("log", f"FFmpeg was not found for thumbnail analysis; preserving the original 16:9 image: {thumbnail_path}"))
            return True

        try:
            sample = subprocess.run(
                [
                    ffmpeg, "-v", "error", "-nostdin", "-i", thumbnail_path,
                    "-vf", "scale=96:54:flags=area", "-frames:v", "1",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
                ],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=25, check=False,
            )
            if sample.returncode != 0 or len(sample.stdout) != 96 * 54 * 3:
                self.q.put(("log", f"Thumbnail bars could not be analyzed reliably; preserving the original image: {thumbnail_path}"))
                return True
            if not self._thumbnail_has_matching_solid_side_bars(
                sample.stdout, 96, 54,
            ):
                self.q.put(("log", f"No matching solid-color side borders that form a centered 1:1 crop were detected; preserving the original 16:9 image: {thumbnail_path}"))
                return True
        except Exception as exc:
            self.q.put(("log", f"Thumbnail side-bar analysis failed; preserving the original image ({exc}): {thumbnail_path}"))
            return True

        root, ext = os.path.splitext(thumbnail_path)
        temporary = root + ".square.tmp" + (ext or ".jpg")
        try:
            proc = subprocess.run(
                [
                    ffmpeg, "-y", "-nostdin", "-i", thumbnail_path,
                    "-vf", "crop=ih:ih:(iw-ih)/2:0",
                    "-frames:v", "1", "-update", "1", temporary,
                ],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                timeout=45, check=False,
            )
            if proc.returncode != 0 or not os.path.isfile(temporary) or os.path.getsize(temporary) <= 0:
                detail = (proc.stdout or "").strip()
                if len(detail) > 900:
                    detail = detail[-900:]
                self.q.put(("error", f"Could not crop the detected square YouTube Music artwork: {detail or 'FFmpeg failed.'}"))
                return False
            cropped = probe_input_video(temporary)
            try:
                crop_width, crop_height = int(cropped.get("width", 0)), int(cropped.get("height", 0))
            except (TypeError, ValueError):
                crop_width = crop_height = 0
            if crop_width <= 0 or crop_width != crop_height:
                self.q.put(("error", f"FFmpeg output was not square; keeping the original thumbnail: {thumbnail_path}"))
                return False
            os.replace(temporary, thumbnail_path)
            self.q.put(("log", f"Detected matching solid-color side bars and cropped centered square artwork from {width}x{height} to {crop_width}x{crop_height}: {thumbnail_path}"))
            return True
        except Exception as exc:
            self.q.put(("error", f"Could not crop detected YouTube Music artwork: {exc}"))
            return False
        finally:
            try:
                if os.path.isfile(temporary):
                    os.remove(temporary)
            except OSError:
                pass

    def _embed_external_cover_without_reencoding(
        self, media_path: str, thumbnail_path: str,
    ) -> bool:
        """Replace/attach an external cover while stream-copying the audio."""
        ffmpeg = find_ffmpeg_executable("ffmpeg")
        if not ffmpeg:
            self.q.put(("error", "FFmpeg was not found; downloaded audio was kept without the corrected cover."))
            return False
        root, ext = os.path.splitext(media_path)
        temporary = root + ".coverfix" + ext
        try:
            if os.path.isfile(temporary):
                os.remove(temporary)
            if not self._convert_audio(
                ffmpeg, media_path, temporary, "copy", thumbnail_path=thumbnail_path,
            ):
                return False
            if os.path.splitext(media_path)[1].lower() == ".opus" and not self.last_opus_cover_embedding_succeeded:
                self.q.put((
                    "error",
                    f"The existing Opus file was left unchanged because its corrected cover could not be embedded: {media_path}",
                ))
                return False
            if not os.path.isfile(temporary) or os.path.getsize(temporary) <= 0:
                self.q.put(("error", f"Cover-art remux did not create a valid file for {media_path}"))
                return False
            os.replace(temporary, media_path)
            self.q.put(("log", f"Embedded square YouTube Music artwork without re-encoding audio: {media_path}"))
            return True
        except Exception as exc:
            self.q.put(("error", f"Could not replace the YouTube Music cover on {media_path}: {exc}"))
            return False
        finally:
            try:
                if os.path.isfile(temporary):
                    os.remove(temporary)
            except OSError:
                pass

    def _convert_thumbnail(self, ffmpeg: str, src: str, dst: str) -> bool:
        if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
            return (
                os.path.isfile(src)
                and os.path.getsize(src) > 0
                and media_file_has_expected_stream(src, "thumbnail")
            )
        cmd = [ffmpeg, "-y", "-nostdin", "-i", src, "-frames:v", "1", dst]
        return self._run_ffmpeg_attempt("Thumbnail conversion", cmd, dst, expected_mode="thumbnail")

    def _ffmpeg_convert(
        self, src: str, dst: str, mode: str,
        video_codec: Optional[str], audio_codec: Optional[str],
        thumbnail_path: Optional[str] = None,
    ) -> bool:
        features = detect_ffmpeg_features()
        ffmpeg = features.get("ffmpeg")
        if not ffmpeg:
            self.q.put(("error", "ffmpeg is required for conversion but was not found."))
            return False
        if mode == "video":
            return self._convert_video(
                ffmpeg, src, dst, video_codec or "copy", audio_codec or "copy",
                thumbnail_path=thumbnail_path,
            )
        if mode == "audio":
            return self._convert_audio(
                ffmpeg, src, dst, audio_codec or "copy", thumbnail_path=thumbnail_path,
            )
        if mode == "thumbnail":
            return self._convert_thumbnail(ffmpeg, src, dst)
        self.q.put(("error", f"Unknown conversion mode: {mode}"))
        return False

    def _cleanup_generated_thumbnail_files(self, thumbnail_paths: Iterable[str]) -> None:
        """Remove standalone thumbnail sidecars created during audio/video downloads.

        yt-dlp may leave the converted JPG behind after embedding it. Do not leave
        these images in the output directory when the selected mode is audio/video;
        callers must only pass thumbnail paths identified as created/changed by this run.
        """
        removed: list[str] = []
        preserved: list[str] = []
        preserved_keys = self.preserved_thumbnail_paths
        for path in unique_existing_paths(thumbnail_paths):
            if os.path.normcase(os.path.abspath(path)) in preserved_keys:
                preserved.append(path)
                continue
            try:
                os.remove(path)
                removed.append(path)
            except OSError as exc:
                self.q.put(("log", f"Could not remove temporary thumbnail {path}: {exc}"))
        if preserved:
            self.q.put((
                "log",
                "Kept cover sidecar(s) because Ogg Opus picture-tag embedding did not succeed: "
                + ", ".join(preserved),
            ))
        if removed:
            self.q.put((
                "log",
                "Removed standalone thumbnail sidecar(s); artwork remains embedded where supported: "
                + ", ".join(removed),
            ))

    def _cleanup_after_success(
        self, source: str, final: str, extra_sources: Iterable[str] = (),
    ) -> None:
        final_abs = os.path.abspath(final)
        directory = os.path.dirname(final_abs)
        final_stem = os.path.splitext(os.path.basename(final_abs))[0]
        temp_prefix = (final_stem + ".temp.").lower()
        source_paths = {
            os.path.normcase(os.path.abspath(path))
            for path in (source, *extra_sources)
            if path
        }
        removed: list[str] = []
        try:
            filenames = os.listdir(directory)
        except OSError as exc:
            self.q.put(("log", f"Cleanup scan failed: {exc}"))
            return
        for filename in filenames:
            path = os.path.abspath(os.path.join(directory, filename))
            if os.path.normcase(path) == os.path.normcase(final_abs):
                continue
            is_exact_source = os.path.normcase(path) in source_paths
            is_our_temp_file = filename.lower().startswith(temp_prefix)
            if not (is_exact_source or is_our_temp_file):
                continue
            try:
                os.remove(path)
                removed.append(path)
            except OSError as exc:
                self.q.put(("log", f"Cleanup failed for {path}: {exc}"))
        if removed:
            self.q.put(("log", f"Removed intermediate files: {', '.join(removed)}"))

    def _run_single_url(self, url: str, index: int, total: int) -> tuple[bool, str]:
        self.url = url
        self.downloaded_files = []
        self.ytdlp_reported_errors = []
        self.preserved_thumbnail_paths.clear()
        self.last_opus_cover_embedding_succeeded = False
        out_folder = self.opts.get("outdir", os.path.expanduser("~/Downloads"))
        self.q.put(("log", f"=== Link {index}/{total}: {url} ==="))
        mode = self.opts["mode"]
        outtmpl, out_folder = self._build_outtmpl(out_folder, mode)
        self.active_output_folder = out_folder
        self.q.put(("log", f"Output template: {outtmpl}"))
        before_download = snapshot_output_files(out_folder)
        self.active_before_download = before_download
        ytdlp_complete = self._run_yt_dlp_subprocess(outtmpl, mode)
        if self.cancelled:
            return False, out_folder
        if not ytdlp_complete:
            self.q.put((
                "log",
                "yt-dlp reported one or more errors; checking completed files before marking the link failed.",
            ))
        candidates = unique_existing_paths(self.downloaded_files)
        snapshot_candidates = self._find_changed_output_files(out_folder, before_download)
        candidates = unique_existing_paths([*candidates, *snapshot_candidates])
        thumbnail_candidates = [
            path for path in candidates
            if os.path.splitext(path)[1].lower().lstrip(".") in THUMBNAIL_CONTAINERS
        ]
        if is_youtube_music_url(url) and mode in {"audio", "thumbnail"}:
            for thumbnail_path in thumbnail_candidates:
                if os.path.isfile(thumbnail_path):
                    self._square_youtube_music_thumbnail(thumbnail_path)
        if mode != "thumbnail":
            candidates = [
                path for path in candidates
                if os.path.splitext(path)[1].lower().lstrip(".") not in THUMBNAIL_CONTAINERS
            ]
        candidates.sort(key=lambda path: os.path.getmtime(path))
        target_container = str(self.opts.get("container") or "").lower().lstrip(".")
        use_ytdlp_audio = (
            mode == "audio"
            and should_use_ytdlp_audio_conversion(
                target_container,
                bool(self.opts.get("embed_metadata", False)),
                bool(self.opts.get("use_ytdlp_audio_conversion", True)),
            )
            and not (
                bool(self.opts.get("embed_metadata", False))
                and is_youtube_music_url(url)
                and target_container in COVER_ART_AUDIO_CONTAINERS
            )
            and not (
                bool(self.opts.get("embed_metadata", False))
                and target_container == "m4a"
            )
        )
        use_ytdlp_video = (mode == "video" and self._use_ytdlp_video_native())
        use_ytdlp_native = use_ytdlp_audio or use_ytdlp_video
        if use_ytdlp_native:
            target_extension = "." + target_container
            candidates = [
                path for path in candidates
                if os.path.splitext(path)[1].lower() == target_extension
            ]
        if not candidates:
            if mode != "thumbnail":
                self._cleanup_generated_thumbnail_files(thumbnail_candidates)
            if use_ytdlp_audio:
                self.q.put((
                    "error",
                    f"Link {index}/{total}: yt-dlp did not create the requested "
                    f"{self.opts.get('container')} audio file.",
                ))
            elif use_ytdlp_video:
                self.q.put((
                    "error",
                    f"Link {index}/{total}: yt-dlp did not create the requested "
                    f"{self.opts.get('container')} video file.",
                ))
            else:
                self.q.put(("error", f"Link {index}/{total}: no newly downloaded intermediate file was found."))
            return False, out_folder

        thumbnails_by_stem: dict[str, str] = {}
        for path in thumbnail_candidates:
            stem = os.path.splitext(os.path.basename(path))[0]
            thumbnails_by_stem.setdefault(os.path.normcase(stem), path)

        successful_outputs: list[str] = []
        successful_pairs: list[tuple[str, str, Optional[str]]] = []
        for src in candidates:
            if self.cancelled:
                return False, out_folder
            final = build_final_path(src, self.opts["container"])
            source_stem = os.path.normcase(os.path.splitext(os.path.basename(src))[0])
            thumbnail_path = (
                thumbnails_by_stem.get(source_stem)
                if mode in {"audio", "video"} else None
            )
            if use_ytdlp_native:
                kind = "audio" if use_ytdlp_audio else "video"
                self.q.put(("log", f"Finalizing yt-dlp {kind}: {src} -> {final}"))
                converted = self._finalize_ytdlp_output(src, final, kind)
                if (
                    converted
                    and use_ytdlp_audio
                    and bool(self.opts.get("embed_metadata", False))
                    and is_youtube_music_url(url)
                    and thumbnail_path
                    and os.path.isfile(thumbnail_path)
                ):
                    if not self._embed_external_cover_without_reencoding(final, thumbnail_path):
                        self.q.put((
                            "error",
                            f"Audio was downloaded, but corrected square YouTube Music artwork could not be embedded: {final}",
                        ))
            else:
                self.q.put(("log", f"Converting: {src} -> {final}"))
                converted = self._ffmpeg_convert(
                    src=src, dst=final, mode=mode,
                    video_codec=self.opts.get("video_codec"),
                    audio_codec=self.opts.get("audio_codec"),
                    thumbnail_path=thumbnail_path,
                )
            if converted:
                successful_outputs.append(final)
                successful_pairs.append((src, final, thumbnail_path))
            else:
                self.q.put(("error", f"Conversion failed for {src}"))

        # Do not leave artwork that yt-dlp downloaded solely for embedding as
        # a separate JPG/PNG/WebP beside the requested audio/video outputs.
        # Thumbnail-only mode intentionally retains its image output.
        if mode != "thumbnail":
            self._cleanup_generated_thumbnail_files(thumbnail_candidates)

        if not successful_outputs:
            self.q.put(("error", f"Link {index}/{total}: no output files were created successfully."))
            return False, out_folder
        for src, final, thumbnail_path in successful_pairs:
            if os.path.isfile(final):
                self._cleanup_after_success(
                    src, final,
                    extra_sources=[thumbnail_path] if thumbnail_path else (),
                )
        self.q.put(("log", f"Link {index}/{total}: created {len(successful_outputs)} output file(s)."))
        if not ytdlp_complete:
            self.q.put((
                "error",
                f"Link {index}/{total} was incomplete: {len(successful_outputs)} completed output file(s) were retained; retry the link for items yt-dlp could not finish.",
            ))
            return False, out_folder
        return True, out_folder

    def run(self) -> None:
        out_folder = self.opts.get("outdir", os.path.expanduser("~/Downloads"))
        try:
            self._log_capabilities()
            total = len(self.urls)
            successful_links = 0
            for index, url in enumerate(self.urls, start=1):
                try:
                    success, out_folder = self._run_single_url(url, index, total)
                    if success:
                        successful_links += 1
                except Exception as exc:
                    self.q.put(("error", f"Link {index}/{total} failed with an exception: {exc}"))
            failed_links = total - successful_links
            self.q.put((
                "log",
                f"Batch complete: {successful_links} succeeded, {failed_links} failed, {total} total.",
            ))
        except Exception as exc:
            self.q.put(("error", f"Worker exception: {exc}"))
        finally:
            if self.cancelled:
                self._cleanup_cancelled_files()
                self.q.put(("cancelled", out_folder))
            else:
                self.q.put(("done", out_folder))


# ---------------------------------------------------------------------------
# Tkinter UI
# ---------------------------------------------------------------------------


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(f"DOWNLOADER")
        self.root.minsize(900, 520)
        self.q: queue.Queue = queue.Queue()
        self.worker: Optional[Worker] = None
        self.cancel_btn: Optional[ttk.Button] = None
        self.settings, config_warning = load_config()
        self.settings_window: Optional[tk.Toplevel] = None
        self.ffmpeg_update_button: Optional[ttk.Button] = None
        self.ffmpeg_update_status_var: Optional[tk.StringVar] = None
        self.ffmpeg_update_in_progress = False
        self.startup_prepare_in_progress = True
        self.startup_tools_ready = False

        top = ttk.Frame(root, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="URL(s):").pack(side="left")
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(top, textvariable=self.url_var, width=80)
        self.url_entry.pack(side="left", padx=6, fill="x", expand=True)
        ttk.Button(top, text="Paste", command=self.paste_clipboard).pack(side="left", padx=4)

        options_row = ttk.Frame(root, padding=6)
        options_row.pack(fill="x")
        ttk.Label(options_row, text="Mode:").pack(side="left", padx=(0, 6))
        self.mode_var = tk.StringVar(value="video")
        self.mode_dd = ttk.OptionMenu(
            options_row, self.mode_var, "video", "video", "audio", "thumbnail",
            command=lambda _value: self.on_mode_change(),
        )
        self.mode_dd.pack(side="left", padx=(0, 12))

        ttk.Label(options_row, text="Container:").pack(side="left", padx=(0, 6))
        self.container_var = tk.StringVar(value="mp4")
        self.container_dd = ttk.OptionMenu(
            options_row, self.container_var, "mp4", "mp4", "mkv", "webm", "mov",
            command=lambda _value: self.on_container_change(),
        )
        self.container_dd.pack(side="left", padx=(0, 12))

        ttk.Label(options_row, text="Video codec:").pack(side="left", padx=(0, 6))
        self.video_codec_var = tk.StringVar(value="copy")
        self.video_codec_dd = ttk.OptionMenu(
            options_row, self.video_codec_var, "copy", *VIDEO_CODECS,
        )
        self.video_codec_dd.pack(side="left", padx=(0, 12))

        ttk.Label(options_row, text="Audio codec:").pack(side="left", padx=(0, 6))
        self.audio_codec_var = tk.StringVar(value="copy")
        self.audio_codec_dd = ttk.OptionMenu(
            options_row, self.audio_codec_var, "copy", *AUDIO_CODECS,
        )
        self.audio_codec_dd.pack(side="left", padx=(0, 12))

        output_row = ttk.Frame(root, padding=6)
        output_row.pack(fill="x")
        ttk.Label(output_row, text="Output folder:").pack(side="left")
        self.outdir_var = tk.StringVar(value=self.settings["default_download_dir"])
        ttk.Entry(output_row, textvariable=self.outdir_var, width=60).pack(
            side="left", padx=6, fill="x", expand=True,
        )
        ttk.Button(output_row, text="Browse", command=self.browse_outdir).pack(side="left", padx=4)

        controls = ttk.Frame(root, padding=6)
        controls.pack(fill="x")
        self.start_btn = ttk.Button(controls, text="Start", command=self.start, state="disabled")
        self.start_btn.pack(side="left")
        self.cancel_btn = ttk.Button(
            controls, text="Cancel", command=self.cancel, state="disabled",
        )
        self.cancel_btn.pack(side="left", padx=(6, 0))
        ttk.Button(controls, text="Open Output Folder", command=self.open_outdir).pack(
            side="left", padx=6,
        )
        ttk.Button(controls, text="Settings", command=self.open_settings).pack(side="right")

        status_frame = ttk.Frame(root, padding=6)
        status_frame.pack(fill="x")
        self.status_var = tk.StringVar(value="Preparing FFmpeg / yt-dlp")
        ttk.Label(status_frame, textvariable=self.status_var).pack(side="left")

        log_frame = ttk.LabelFrame(root, text="Log", padding=6)
        log_frame.pack(fill="both", expand=True, padx=6, pady=6)
        self.log_text = tk.Text(log_frame, height=22, state="disabled", wrap="word")
        scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.log(f"App started. Build: {APP_VERSION}")
        self.log(f"Encoder backend: {self.settings['encoder_backend']}")
        self.log(
            "Playlist downloads: "
            + ("enabled" if self.settings["download_playlist"] else "disabled")
        )
        self.log(
            "yt-dlp audio conversion: "
            + ("enabled" if self.settings["use_ytdlp_audio_conversion"] else "disabled")
        )
        self.log(
            "yt-dlp thumbnail, metadata, and chapter embedding: "
            + ("enabled" if self.settings["embed_metadata"] else "disabled")
        )
        if config_warning:
            self.log(f"WARNING: {config_warning}")
        self.on_mode_change()
        self.root.after(100, self._start_tool_preparation)
        self.root.after(150, self._process_queue)

    def _start_tool_preparation(self) -> None:
        threading.Thread(target=self._startup_prepare_thread, daemon=True).start()

    def _startup_prepare_thread(self) -> None:
        def startup_log(message: str) -> None:
            self.q.put(("log", message))
        startup_log("Preparing local FFmpeg and yt-dlp tools...")
        try:
            ffmpeg_ready = ensure_ffmpeg_ready(startup_log)
        except Exception as exc:
            ffmpeg_ready = False
            startup_log(f"ERROR: FFmpeg startup preparation failed: {exc}")
        if ffmpeg_ready:
            try:
                check_ffmpeg_update_available(startup_log)
            except Exception as exc:
                startup_log(f"WARNING: Could not check for FFmpeg updates: {exc}")

        try:
            startup_log("Attempting automatic yt-dlp update...")
            ytdlp_success, messages = update_ytdlp_installation()
            for message in messages:
                startup_log(message)
            ytdlp_ready = ytdlp_success and get_ytdlp_command() is not None
        except Exception as exc:
            ytdlp_ready = False
            startup_log(f"ERROR: yt-dlp startup preparation failed: {exc}")

        try:
            startup_log("Checking Mutagen support for embedded Opus cover art...")
            mutagen_ready, messages = ensure_mutagen_available()
            for message in messages:
                startup_log(message)
        except Exception as exc:
            mutagen_ready = False
            startup_log(
                "WARNING: Mutagen setup failed; Opus audio downloads can still complete, "
                f"but cover images may remain as sidecars: {exc}"
            )

        self.q.put(("startup_tools_done", ffmpeg_ready, ytdlp_ready))

    def _start_ffmpeg_update(self) -> None:
        if self.ffmpeg_update_in_progress:
            return
        if self.startup_prepare_in_progress:
            parent = self.settings_window if self.settings_window is not None else self.root
            messagebox.showinfo(
                "Tools & app update",
                "Startup tool preparation is still running. Try the update again after it finishes.",
                parent=parent,
            )
            return
        if self.worker is not None and self.worker.is_alive():
            parent = self.settings_window if self.settings_window is not None else self.root
            messagebox.showwarning(
                "Tools & app update",
                "A download/conversion is currently running. Update after it finishes.",
                parent=parent,
            )
            return
        self.ffmpeg_update_in_progress = True
        if self.ffmpeg_update_button is not None:
            self.ffmpeg_update_button.configure(state="disabled")
        if self.ffmpeg_update_status_var is not None:
            self.ffmpeg_update_status_var.set("Checking for updates...")
        self.status_var.set("Updating tools and app")
        self.start_btn.configure(state="disabled")
        self.log("Manual tool and application update requested from Settings.")
        threading.Thread(target=self._ffmpeg_update_thread, daemon=True).start()

    def _ffmpeg_update_thread(self) -> None:
        def update_log(message: str) -> None:
            self.q.put(("log", message))
        results: list[str] = []
        overall_success = True
        any_changed = False
        rebuilt = False
        try:
            success, changed, summary = update_ffmpeg_source_checkout(update_log)
        except Exception as exc:
            success, changed = False, False
            summary = f"FFmpeg update failed unexpectedly: {exc}"
            update_log(f"ERROR: {summary}")
        results.append(summary)
        overall_success = overall_success and success
        any_changed = any_changed or changed
        if success and changed:
            try:
                rebuilt = ensure_ffmpeg_ready(update_log, force_rebuild=True)
            except Exception as exc:
                update_log(f"ERROR: FFmpeg rebuild failed unexpectedly: {exc}")
                rebuilt = False
            if rebuilt:
                summary = "FFmpeg source was updated and the compiled FFmpeg build was rebuilt successfully."
            else:
                summary = (
                    "FFmpeg source was updated, but the rebuild did not complete successfully. "
                    "The log contains the build error; the app will retry the rebuild on the next startup."
                )
                success = False
                overall_success = False
            if rebuilt:
                results[-1] = "FFmpeg source was updated and rebuilt successfully."
            else:
                results[-1] = "FFmpeg source was updated, but rebuilding failed."
        try:
            ytdlp_success, ytdlp_messages = update_ytdlp_installation()
            for message in ytdlp_messages:
                update_log(message)
            ytdlp_changed = any("runtime updated:" in message for message in ytdlp_messages)
            any_changed = any_changed or ytdlp_changed
            overall_success = overall_success and ytdlp_success
            results.append(
                "yt-dlp was updated successfully." if ytdlp_changed
                else "yt-dlp is already up to date."
                if ytdlp_success else "yt-dlp update failed."
            )
        except Exception as exc:
            overall_success = False
            results.append(f"yt-dlp update failed unexpectedly: {exc}")
            update_log(f"ERROR: {results[-1]}")
        try:
            app_success, app_changed, app_summary = update_app_source_checkout(update_log)
            overall_success = overall_success and app_success
            any_changed = any_changed or app_changed
            results.append(app_summary)
            if app_success and app_changed and not _ffmpeg_build_profile_ready():
                update_log(
                    "The application update changed the embedded FFmpeg source or build profile; "
                    "rebuilding FFmpeg in binaries/ffmpeg-build..."
                )
                try:
                    rebuilt = ensure_ffmpeg_ready(update_log, force_rebuild=True)
                except Exception as exc:
                    update_log(f"ERROR: FFmpeg rebuild after the application update failed: {exc}")
                    rebuilt = False
                if not rebuilt:
                    overall_success = False
                    results.append("The application updated, but the matching FFmpeg rebuild failed.")
                else:
                    results.append("FFmpeg was rebuilt successfully after the application update.")
        except Exception as exc:
            overall_success = False
            results.append(f"Application update failed unexpectedly: {exc}")
            update_log(f"ERROR: {results[-1]}")
        summary = "\n".join(results)
        self.q.put(("ffmpeg_update_done", overall_success, any_changed, rebuilt, summary))

    def open_settings(self) -> None:
        if self.settings_window is not None and self.settings_window.winfo_exists():
            self.settings_window.lift()
            self.settings_window.focus_force()
            return
        window = tk.Toplevel(self.root)
        self.settings_window = window
        window.title("Settings")
        window.transient(self.root)
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self._close_settings)
        content = ttk.Frame(window, padding=14)
        content.pack(fill="both", expand=True)
        backend_var = tk.StringVar(value=self.settings["encoder_backend"])
        directory_var = tk.StringVar(value=self.settings["default_download_dir"])
        playlist_var = tk.StringVar(value="Yes" if self.settings["download_playlist"] else "No")
        ytdlp_audio_var = tk.BooleanVar(value=self.settings["use_ytdlp_audio_conversion"])
        embed_metadata_var = tk.BooleanVar(value=self.settings["embed_metadata"])

        ttk.Label(content, text="Encoder backend:").grid(
            row=0, column=0, sticky="w", padx=(0, 12), pady=(0, 10),
        )
        backend_box = ttk.Combobox(
            content, textvariable=backend_var, values=ENCODER_BACKENDS,
            state="readonly", width=18,
        )
        backend_box.grid(row=0, column=1, sticky="ew", pady=(0, 10))
        ttk.Label(content, text="Default download directory:").grid(
            row=1, column=0, sticky="w", padx=(0, 12), pady=(0, 10),
        )
        directory_entry = ttk.Entry(content, textvariable=directory_var, width=52)
        directory_entry.grid(row=1, column=1, sticky="ew", pady=(0, 10))

        def browse_default_directory() -> None:
            initial = directory_var.get().strip() or DEFAULT_CONFIG["default_download_dir"]
            selected = filedialog.askdirectory(parent=window, initialdir=initial)
            if selected:
                directory_var.set(selected)

        ttk.Button(content, text="Browse", command=browse_default_directory).grid(
            row=1, column=2, padx=(8, 0), pady=(0, 10),
        )
        ttk.Label(content, text="Download full playlist:").grid(
            row=2, column=0, sticky="w", padx=(0, 12), pady=(0, 14),
        )
        playlist_box = ttk.Combobox(
            content, textvariable=playlist_var, values=("Yes", "No"),
            state="readonly", width=18,
        )
        playlist_box.grid(row=2, column=1, sticky="w", pady=(0, 10))
        ttk.Checkbutton(
            content, text="Use yt-dlp for audio conversion (when supported)",
            variable=ytdlp_audio_var,
        ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(0, 6))
        ttk.Checkbutton(
            content,
            text="Embed thumbnail, metadata, and chapters (yt-dlp where supported; no subtitles)",
            variable=embed_metadata_var,
        ).grid(row=4, column=0, columnspan=3, sticky="w", pady=(0, 14))
        ttk.Separator(content, orient="horizontal").grid(
            row=5, column=0, columnspan=3, sticky="ew", pady=(2, 12),
        )
        ttk.Label(content, text="Updates:").grid(
            row=6, column=0, sticky="w", padx=(0, 12), pady=(0, 4),
        )
        self.ffmpeg_update_status_var = tk.StringVar(value="")
        self.ffmpeg_update_button = ttk.Button(
            content, text="Check / Update Tools & App",
            command=self._start_ffmpeg_update,
            state="disabled" if (self.startup_prepare_in_progress or self.ffmpeg_update_in_progress) else "normal",
        )
        self.ffmpeg_update_button.grid(row=6, column=1, sticky="w", pady=(0, 4))
        ttk.Label(content, textvariable=self.ffmpeg_update_status_var).grid(
            row=7, column=0, columnspan=3, sticky="w", pady=(0, 10),
        )
        content.columnconfigure(1, weight=1)
        buttons = ttk.Frame(content)
        buttons.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(12, 0))

        def save_settings() -> None:
            directory = directory_var.get().strip()
            if not directory:
                messagebox.showerror(
                    "Invalid directory", "Enter a default download directory.", parent=window,
                )
                return
            new_settings = {
                "encoder_backend": backend_var.get(),
                "default_download_dir": os.path.abspath(os.path.expanduser(directory)),
                "download_playlist": playlist_var.get() == "Yes",
                "use_ytdlp_audio_conversion": bool(ytdlp_audio_var.get()),
                "embed_metadata": bool(embed_metadata_var.get()),
            }
            try:
                save_config(new_settings)
            except Exception as exc:
                messagebox.showerror(
                    "Settings error", f"Could not save config.json:\n{exc}", parent=window,
                )
                return
            self.settings = _validated_config(new_settings)
            self.outdir_var.set(self.settings["default_download_dir"])
            self.log(f"Settings saved. Encoder backend: {self.settings['encoder_backend']}")
            self.log(
                "Playlist downloads: "
                + ("enabled" if self.settings["download_playlist"] else "disabled")
            )
            self.log(
                "yt-dlp audio conversion: "
                + ("enabled" if self.settings["use_ytdlp_audio_conversion"] else "disabled")
            )
            self.log(
                "yt-dlp thumbnail, metadata, and chapter embedding: "
                + ("enabled" if self.settings["embed_metadata"] else "disabled")
            )
            self.on_mode_change()
            self._close_settings()

        def reset_fields() -> None:
            backend_var.set(DEFAULT_CONFIG["encoder_backend"])
            directory_var.set(DEFAULT_CONFIG["default_download_dir"])
            playlist_var.set("Yes" if DEFAULT_CONFIG["download_playlist"] else "No")
            ytdlp_audio_var.set(DEFAULT_CONFIG["use_ytdlp_audio_conversion"])
            embed_metadata_var.set(DEFAULT_CONFIG["embed_metadata"])

        ttk.Button(buttons, text="Save", command=save_settings).pack(side="left")
        ttk.Button(buttons, text="Reset to Defaults", command=reset_fields).pack(side="right")
        window.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - window.winfo_width()) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - window.winfo_height()) // 2)
        window.geometry(f"+{x}+{y}")
        window.grab_set()
        backend_box.focus_set()

    def _close_settings(self) -> None:
        if self.settings_window is not None:
            try:
                self.settings_window.grab_release()
            except tk.TclError:
                pass
            try:
                self.settings_window.destroy()
            except tk.TclError:
                pass
            self.settings_window = None
            self.ffmpeg_update_button = None
            self.ffmpeg_update_status_var = None

    def log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _set_option_menu(
        self, widget: ttk.OptionMenu, variable: tk.StringVar,
        values: list[str], callback=None,
    ) -> None:
        menu = widget["menu"]
        menu.delete(0, "end")

        def choose(value: str) -> None:
            variable.set(value)
            if callback is not None:
                callback()

        for value in values:
            menu.add_command(label=value, command=lambda item=value: choose(item))

    def _allowed_video_codecs(self, container: str) -> list[str]:
        container = container.lower().lstrip(".")
        allowed = VIDEO_CODEC_CONTAINER_COMPAT.get(container)
        if allowed is None:
            return list(VIDEO_CODECS)
        return [codec for codec in VIDEO_CODECS if codec in allowed]

    def _allowed_audio_codecs(self, mode: str, container: str) -> list[str]:
        container = container.lower().lstrip(".")
        if mode == "video":
            allowed = AUDIO_CODEC_VIDEO_CONTAINER_COMPAT.get(container, set(AUDIO_CODECS))
            return [codec for codec in AUDIO_CODECS if codec in allowed]
        if mode == "audio":
            allowed = AUDIO_CODEC_AUDIO_CONTAINER_COMPAT.get(container, set(AUDIO_CODECS))
            return [codec for codec in AUDIO_CODECS if codec in allowed]
        return []

    def _ytdlp_supports_audio_container(self, container: str) -> bool:
        return ytdlp_supports_audio_container(
            container, bool(self.settings.get("embed_metadata", False)),
        )

    def _update_audio_codec_state(self) -> None:
        if self.mode_var.get() != "audio":
            return
        use_ytdlp = self.settings.get("use_ytdlp_audio_conversion", True)
        embed_metadata = self.settings.get("embed_metadata", False)
        container = self.container_var.get().lower().lstrip(".")
        ytdlp_handles_format = should_use_ytdlp_audio_conversion(
            container, bool(embed_metadata), bool(use_ytdlp),
        )
        self.audio_codec_dd.configure(state="disabled" if ytdlp_handles_format else "normal")

    def on_mode_change(self) -> None:
        mode = self.mode_var.get()
        if mode == "video":
            containers = list(VIDEO_CONTAINERS)
            self._set_option_menu(
                self.container_dd, self.container_var, containers, self.on_container_change,
            )
            if self.container_var.get() not in containers:
                self.container_var.set("mp4")
            self.video_codec_dd.configure(state="normal")
            self.audio_codec_dd.configure(state="normal")
        elif mode == "audio":
            containers = list(AUDIO_CONTAINERS)
            self._set_option_menu(
                self.container_dd, self.container_var, containers, self.on_container_change,
            )
            if self.container_var.get() not in containers:
                self.container_var.set("mp3")
            self.video_codec_dd.configure(state="disabled")
            self.audio_codec_dd.configure(state="normal")
        else:
            containers = list(THUMBNAIL_CONTAINERS)
            self._set_option_menu(
                self.container_dd, self.container_var, containers, self.on_container_change,
            )
            if self.container_var.get() not in containers:
                self.container_var.set("jpg")
            self.video_codec_dd.configure(state="disabled")
            self.audio_codec_dd.configure(state="disabled")
        self.on_container_change()

    def on_container_change(self) -> None:
        mode = self.mode_var.get()
        container = self.container_var.get().lower().lstrip(".")
        if mode == "video":
            video_values = self._allowed_video_codecs(container)
            self._set_option_menu(self.video_codec_dd, self.video_codec_var, video_values)
            if self.video_codec_var.get() not in video_values:
                self.video_codec_var.set("copy")
        audio_values = self._allowed_audio_codecs(mode, container)
        if audio_values:
            self._set_option_menu(self.audio_codec_dd, self.audio_codec_var, audio_values)
            if self.audio_codec_var.get() not in audio_values:
                self.audio_codec_var.set("copy")
        else:
            self.audio_codec_var.set("N/A")
        self._update_audio_codec_state()

    def _validate_selection(self) -> Optional[str]:
        mode = self.mode_var.get()
        container = self.container_var.get().lower()
        video = self.video_codec_var.get()
        audio = self.audio_codec_var.get()
        if mode == "video":
            if container not in VIDEO_CONTAINERS:
                return f"Unsupported video container: {container}."
            if video not in VIDEO_CODECS:
                return f"Unsupported video codec: {video}."
            if audio not in AUDIO_CODECS:
                return f"Unsupported audio codec: {audio}."
            video_ok = VIDEO_CODEC_CONTAINER_COMPAT
            audio_ok = AUDIO_CODEC_VIDEO_CONTAINER_COMPAT
            if video not in video_ok[container]:
                return (
                    f"Video codec '{video}' is not compatible with {container}. "
                    "Choose MKV or a compatible video codec."
                )
            if audio not in audio_ok[container]:
                return (
                    f"Audio codec '{audio}' is not compatible with {container}. "
                    "Choose MKV or a compatible audio codec."
                )
        elif mode == "audio":
            if container not in AUDIO_CONTAINERS:
                return f"Unsupported audio container: {container}."
            if (
                should_use_ytdlp_audio_conversion(
                    container,
                    bool(self.settings.get("embed_metadata", False)),
                    bool(self.settings.get("use_ytdlp_audio_conversion", True)),
                )
            ):
                return None
            if audio not in AUDIO_CODECS:
                return f"Unsupported audio codec: {audio}."
            audio_ok = AUDIO_CODEC_AUDIO_CONTAINER_COMPAT
            if audio not in audio_ok[container]:
                recommended = {
                    "mp3": "mpeg-1", "m4a": "aac", "wav": "lpcm",
                    "flac": "flac", "opus": "opus",
                }[container]
                return (
                    f"Audio codec '{audio}' is not compatible with {container}. "
                    f"Use '{recommended}' or 'copy'."
                )
        elif mode == "thumbnail":
            if container not in THUMBNAIL_CONTAINERS:
                return f"Unsupported thumbnail format: {container}."
        return None

    def paste_clipboard(self) -> None:
        try:
            self.url_var.set(self.root.clipboard_get().strip())
        except Exception:
            self.log("Clipboard is empty or unavailable.")

    def browse_outdir(self) -> None:
        directory = filedialog.askdirectory(initialdir=self.outdir_var.get())
        if directory:
            self.outdir_var.set(directory)

    def open_outdir(self) -> None:
        directory = self.outdir_var.get()
        if not os.path.isdir(directory):
            messagebox.showerror("Error", "Output folder does not exist.")
            return
        try:
            if sys.platform == "win32":
                os.startfile(directory)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", directory])
            else:
                subprocess.Popen(["xdg-open", directory])
        except OSError as exc:
            messagebox.showerror("Could not open folder", str(exc))

    def cancel(self) -> None:
        worker = self.worker
        if worker is None or not worker.is_alive():
            return
        worker.cancel()
        self.status_var.set("Cancelling")
        if self.cancel_btn is not None:
            self.cancel_btn.configure(state="disabled")
        self.log("Cancellation requested; stopping the active process and cleaning up temporary files.")

    def start(self) -> None:
        if self.startup_prepare_in_progress:
            messagebox.showinfo(
                "Preparing tools",
                "FFmpeg / yt-dlp startup preparation is still running.",
            )
            return
        if not self.startup_tools_ready:
            self.startup_tools_ready = bool(
                find_ffmpeg_executable("ffmpeg")
                and find_ffmpeg_executable("ffprobe")
                and get_ytdlp_command()
            )
            if not self.startup_tools_ready:
                messagebox.showerror(
                    "Tools not ready",
                    "FFmpeg or yt-dlp is not ready. Check the startup log, fix the reported toolchain issue, and restart the app.",
                )
                return
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("Already running", "A download is already running.")
            return
        raw_urls = self.url_var.get().strip()
        urls = [item.strip() for item in raw_urls.split(";") if item.strip()]
        if not urls:
            messagebox.showwarning("No URL", "Enter at least one URL.")
            return
        unusual_urls = [
            url for url in urls
            if not (url.startswith("http://") or url.startswith("https://")
                    or url.startswith("ytsearch:"))
        ]
        if unusual_urls:
            preview = "\n".join(unusual_urls[:5])
            if len(unusual_urls) > 5:
                preview += f"\n...and {len(unusual_urls) - 5} more"
            proceed = messagebox.askyesno(
                "Validate URLs",
                "Some entries do not look like HTTP(S) URLs:\n\n"
                f"{preview}\n\nProceed anyway?",
            )
            if not proceed:
                return
        outdir = self.outdir_var.get().strip() or os.path.expanduser("~/Downloads")
        try:
            os.makedirs(outdir, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Output folder error", str(exc))
            return
        if not (find_ffmpeg_executable("ffmpeg") and find_ffmpeg_executable("ffprobe")):
            messagebox.showerror(
                "ffmpeg missing",
                "The compiled FFmpeg tools are missing. Restart the app to run first-run compilation and check the build log.",
            )
            return
        if not get_ytdlp_command():
            messagebox.showerror(
                "yt-dlp missing",
                "The binaries/yt-dlp source checkout could not be started. Check the startup log.",
            )
            return
        mode = self.mode_var.get()
        validation_error = self._validate_selection()
        if validation_error:
            messagebox.showerror("Incompatible codec/container", validation_error)
            return
        options = {
            "mode": mode,
            "container": self.container_var.get(),
            "video_codec": self.video_codec_var.get() if mode == "video" else None,
            "audio_codec": self.audio_codec_var.get() if mode in ("video", "audio") else None,
            "outdir": outdir,
            "encoder_backend": self.settings["encoder_backend"],
            "download_playlist": self.settings["download_playlist"],
            "use_ytdlp_audio_conversion": self.settings["use_ytdlp_audio_conversion"],
            "embed_metadata": self.settings["embed_metadata"],
        }
        self.status_var.set("Running")
        self.start_btn.configure(state="disabled")
        if self.cancel_btn is not None:
            self.cancel_btn.configure(state="normal")
        self.worker = Worker(urls, options, self.q)
        self.worker.start()
        self.log(f"Worker started with {len(urls)} link(s).")

    def _process_queue(self) -> None:
        try:
            while True:
                item = self.q.get_nowait()
                kind = item[0]
                if kind == "log":
                    self.log(item[1])
                elif kind == "error":
                    self.log(f"ERROR: {item[1]}")
                elif kind == "done":
                    folder = item[1]
                    self.log(f"Finished. Output folder: {folder}")
                    self.status_var.set("Idle")
                    self.start_btn.configure(state="normal")
                    if self.cancel_btn is not None:
                        self.cancel_btn.configure(state="disabled")
                elif kind == "cancelled":
                    folder = item[1]
                    self.log(f"Cancelled. Temporary files were cleaned up. Output folder: {folder}")
                    self.status_var.set("Idle")
                    self.start_btn.configure(state="normal")
                    if self.cancel_btn is not None:
                        self.cancel_btn.configure(state="disabled")
                elif kind == "startup_tools_done":
                    ffmpeg_ready, ytdlp_ready = bool(item[1]), bool(item[2])
                    self.startup_prepare_in_progress = False
                    self.startup_tools_ready = ffmpeg_ready and ytdlp_ready
                    if self.ffmpeg_update_button is not None and not self.ffmpeg_update_in_progress:
                        self.ffmpeg_update_button.configure(state="normal")
                    if self.startup_tools_ready:
                        self.start_btn.configure(state="normal")
                        if self.cancel_btn is not None:
                            self.cancel_btn.configure(state="disabled")
                        self.status_var.set("Idle")
                        self.log("Startup tool preparation finished. FFmpeg and yt-dlp are ready.")
                    else:
                        self.start_btn.configure(state="disabled")
                        self.status_var.set("Tool setup failed")
                        if not ffmpeg_ready:
                            self.log("ERROR: FFmpeg first-run setup did not complete successfully.")
                        if not ytdlp_ready:
                            self.log("ERROR: yt-dlp source setup did not complete successfully.")
                elif kind == "ffmpeg_update_done":
                    success, changed, rebuilt, summary = (
                        bool(item[1]), bool(item[2]), bool(item[3]), str(item[4]),
                    )
                    self.ffmpeg_update_in_progress = False
                    if self.ffmpeg_update_button is not None:
                        self.ffmpeg_update_button.configure(state="normal")
                    if self.ffmpeg_update_status_var is not None:
                        if success and changed and rebuilt:
                            self.ffmpeg_update_status_var.set("Updated and rebuilt successfully")
                        elif success and changed:
                            self.ffmpeg_update_status_var.set("Updated successfully")
                        elif success and not changed:
                            self.ffmpeg_update_status_var.set("Already up to date")
                        else:
                            self.ffmpeg_update_status_var.set("Update failed - see log")
                    worker_running = self.worker is not None and self.worker.is_alive()
                    if self.startup_tools_ready and not worker_running:
                        self.start_btn.configure(state="normal")
                        self.status_var.set("Idle")
                    elif not worker_running:
                        self.status_var.set("Tool setup failed")
                    parent = self.settings_window if self.settings_window is not None else self.root
                    if success:
                        messagebox.showinfo("Tools & app update", summary, parent=parent)
                    else:
                        messagebox.showerror("Tools & app update", summary, parent=parent)
                else:
                    self.log(f"Unknown queue message: {item}")
        except queue.Empty:
            pass
        self.root.after(150, self._process_queue)


def main() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
