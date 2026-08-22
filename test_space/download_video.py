"""Download a video from any URL via yt-dlp, same approach as main.py.

YouTube now requires a Proof-of-Origin Token (PO Token) to fetch actual
video bytes (not just metadata), or every download fails with HTTP 403,
regardless of format/client. This script depends on:
  1. The project venv (`.venv`) having `bgutil-ytdlp-pot-provider` installed
     alongside yt-dlp - it's a yt-dlp plugin that fetches PO Tokens.
  2. The local bgutil token server running on 127.0.0.1:4416, started via
     `~/.local/share/bgutil-ytdlp-pot-provider/start_server.sh` (auto-started
     below if not already running).

Run via the `downloadvideo '<url>'` shell function (see ~/.bashrc), or
directly:
    .venv/bin/python test_space/download_video.py <url>

Downloads into this folder (test_space/) as scratch, then files the result
into workflow_space/raw_footage_library/<slug>/movie.mp4 + source.json -
same location/convention system/01_scrap_movie/movie/archive_download.py
uses, so it's a ready input for the rest of the pipeline.
"""
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp

SCRIPT_DIR = Path(__file__).resolve().parent  # test_space/
PROJECT_ROOT = SCRIPT_DIR.parent
RAW_FOOTAGE_DIR = PROJECT_ROOT / "workflow_space" / "raw_footage_library"

_POT_SERVER_URL = "http://127.0.0.1:4416/ping"
_POT_START_SCRIPT = os.path.expanduser(
    "~/.local/share/bgutil-ytdlp-pot-provider/start_server.sh"
)


def _ensure_pot_server():
    """Start the local PO-Token server if it isn't already running.

    Without it, YouTube downloads fail with HTTP 403 even though metadata
    extraction succeeds - see module docstring.
    """
    try:
        urllib.request.urlopen(_POT_SERVER_URL, timeout=2)
        return
    except OSError:
        pass
    if not os.path.exists(_POT_START_SCRIPT):
        return
    subprocess.run([_POT_START_SCRIPT], check=False)


def _sanitize_filename(name):
    name = re.sub(r'[<>:"/\\|?*#]', "", name).replace(" ", "_")
    return name.encode()[:120].decode("utf-8", "ignore")


def _slugify(text, fallback="movie"):
    """Same convention as archive_download.py's slugify() - keep
    raw_footage_library/ folder names consistent regardless of which
    script created them."""
    text = (text or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:60] or fallback


def _bar(pct, width=30):
    filled = int(width * pct / 100)
    return "█" * filled + "░" * (width - filled)


def _progress_hook(d):
    if d["status"] == "downloading":
        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        done = d.get("downloaded_bytes", 0)
        pct = (done / total * 100) if total else 0.0
        speed = d.get("speed") or 0
        eta = d.get("eta")
        speed_s = f"{speed / 1024 / 1024:6.2f} MiB/s" if speed else "  --.-- MiB/s"
        eta_s = f"{eta // 60:02d}:{eta % 60:02d}" if eta is not None else "--:--"
        label = os.path.basename(d.get("filename", ""))[:40].ljust(40)
        sys.stdout.write(
            f"\r{label} [{_bar(pct)}] {pct:5.1f}%  {speed_s}  ETA {eta_s}   "
        )
        sys.stdout.flush()
    elif d["status"] == "finished":
        label = os.path.basename(d.get("filename", ""))[:40].ljust(40)
        sys.stdout.write(f"\r{label} [{_bar(100)}] 100.0%  done{' ' * 20}\n")
        sys.stdout.flush()
    elif d["status"] == "error":
        sys.stdout.write("\nerror during download\n")


def _postprocessor_hook(d):
    if d["status"] == "started" and d.get("postprocessor") == "Merger":
        sys.stdout.write("merging video + audio with ffmpeg...\n")
        sys.stdout.flush()
    elif d["status"] == "finished" and d.get("postprocessor") == "Merger":
        sys.stdout.write("merge complete\n")
        sys.stdout.flush()


def download(url, output_dir=None):
    """Downloads `url` into `output_dir` (defaults to this script's own
    folder, test_space/) and returns (file_path, title)."""
    output_dir = output_dir or str(SCRIPT_DIR)
    _ensure_pot_server()

    # SSRF guard: only public http(s) URLs (same as security_utils.assert_public_url)
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Unsupported scheme: {parsed.scheme!r}")
    host = parsed.hostname
    infos = socket.getaddrinfo(host, parsed.port or None)
    for ip in {i[4][0] for i in infos}:
        addr = ipaddress.ip_address(ip)
        if not addr.is_global:
            raise ValueError(f"{host} resolves to non-public address {ip}")

    info = yt_dlp.YoutubeDL({"quiet": True}).extract_info(url, download=False)
    title = info.get("title", "video")
    safe_title = _sanitize_filename(title)

    opts = {
        "quiet": True,
        "noprogress": True,
        "progress_hooks": [_progress_hook],
        "postprocessor_hooks": [_postprocessor_hook],
        "format": (
            "bestvideo[vcodec^=avc1][height<=1080][ext=mp4]+bestaudio[ext=m4a]/"
            "best[ext=mp4]/best"
        ),
        "outtmpl": os.path.join(output_dir, f"{safe_title}.%(ext)s"),
        "merge_output_format": "mp4",
        "retries": 10,
        "fragment_retries": 10,
        "nocheckcertificate": True,
        "remote_components": ["ejs:github"],
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    return Path(output_dir) / f"{safe_title}.mp4", title


def store_in_raw_footage_library(temp_path, title, url):
    """Moves a downloaded file into workflow_space/raw_footage_library/<slug>/movie.mp4
    and writes source.json - the exact convention archive_download.py uses,
    so downstream stages (transcript.py etc.) need no changes."""
    slug = _slugify(title)
    dest_dir = RAW_FOOTAGE_DIR / slug
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / "movie.mp4"
    if dest_path.exists():
        raise FileExistsError(
            f"{dest_path} already exists - refusing to overwrite. Remove it "
            "yourself first if you want to re-download."
        )
    shutil.move(str(temp_path), str(dest_path))
    source = {
        "source": "youtube",
        "url": url,
        "title": title,
        "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (dest_dir / "source.json").write_text(json.dumps(source, indent=2) + "\n")
    return dest_path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python download_video.py <url>")
    video_url = sys.argv[1]
    downloaded_path, video_title = download(video_url)
    stored_path = store_in_raw_footage_library(downloaded_path, video_title, video_url)
    print(f"✅ Downloaded and stored: {stored_path}")
