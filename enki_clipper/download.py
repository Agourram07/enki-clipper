"""Download a video (and its subtitles) from a URL via yt-dlp.

yt-dlp is an optional dependency: install it with
``pip install 'enki-clipper[url]'``. The core tool stays dependency-free.
"""
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

# Prefer at most 720p MP4 video plus M4A audio, then progressively looser
# fallbacks so odd sites still produce something ffmpeg can read.
FORMAT = ("bv*[height<=720][ext=mp4]+ba[ext=m4a]/"
          "b[height<=720][ext=mp4]/"
          "bv*[height<=720]+ba/b[height<=720]/b")

VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".m4v"}

MISSING_MESSAGE = (
    "URL input needs yt-dlp, which is not installed.\n"
    "Install it with:\n"
    "  pip install 'enki-clipper[url]'\n"
    "Or download the video yourself and pass the local file instead."
)


def is_url(value):
    """True if the CLI video argument looks like an http(s) URL."""
    return isinstance(value, str) and value.startswith(("http://", "https://"))


def _ytdlp_command():
    """Base command to invoke yt-dlp, or None if it is not installed."""
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    binary = shutil.which("yt-dlp")
    if binary:
        return [binary]
    return None


def build_ytdlp_command(url, dest_dir, sub_langs="en.*,en"):
    """Full yt-dlp argv: <=720p MP4 plus subtitles converted to SRT."""
    base = _ytdlp_command()
    if base is None:
        raise SystemExit(MISSING_MESSAGE)
    dest_dir = Path(dest_dir)
    return base + [
        "--no-playlist",
        "-f", FORMAT,
        "--merge-output-format", "mp4",
        "--write-subs",
        "--write-auto-subs",
        "--sub-format", "srt/vtt/best",
        "--convert-subs", "srt",
        "--sub-langs", sub_langs,
        "-o", str(dest_dir / "source.%(ext)s"),
        url,
    ]


def _find_downloaded(dest_dir):
    """Locate (video, srt_or_None) among the files yt-dlp produced."""
    dest_dir = Path(dest_dir)
    videos = sorted(p for p in dest_dir.glob("source.*")
                    if p.suffix.lower() in VIDEO_EXTS)
    if not videos:
        return None, None
    # Prefer the merged MP4 if several video files landed.
    video = next((p for p in videos if p.suffix.lower() == ".mp4"), videos[0])
    srts = sorted(dest_dir.glob("source*.srt"))
    return video, (srts[0] if srts else None)


def download_url(url, dest_dir, sub_langs="en.*,en"):
    """Download url into dest_dir. Returns (video_path, srt_path_or_None).

    Subtitles are used when the site provides them (manual or automatic);
    when there are none the caller falls back to Whisper transcription.
    """
    dest_dir = Path(dest_dir)
    # Build first: a missing yt-dlp must error before creating any folders.
    cmd = build_ytdlp_command(url, dest_dir, sub_langs=sub_langs)
    dest_dir.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as exc:
        raise SystemExit(f"Could not run yt-dlp: {exc}\n{MISSING_MESSAGE}")
    if result.returncode != 0:
        tail = "\n".join((result.stderr or result.stdout or "").splitlines()[-5:])
        raise SystemExit(f"yt-dlp failed to download {url}\n{tail}")
    video, srt = _find_downloaded(dest_dir)
    if video is None:
        raise SystemExit(f"yt-dlp finished but no video file appeared in {dest_dir}")
    return video, srt
