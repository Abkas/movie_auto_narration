#!/usr/bin/env python3
"""
Movie file -> timestamped transcript flow, the "transcript" half of stage 1.
Lives in system/01_scrap_movie/transcript/ - see transcript.md in this same
folder for the three-tier approach this implements and why. This is a
separate, independent script from ../movie/synopsis_fetch.py - it doesn't
call it and doesn't need it to have run first; the two do different jobs
(plot text from Wikipedia vs. timed dialogue from a file you supply) and
only happen to write into the same data/<slug>/ folder.

Usage:
    python3 system/01_scrap_movie/transcript/transcript.py <slug> --file <path-to-movie>

<slug> identifies (or creates) data/<slug>/ - transcript.json lands there,
alongside whatever ../movie/ may or may not have already put there. If
--file is omitted, looks for a single video file in
raw_footage_library/<slug>/ instead.

Tries, in order, stopping at the first one that produces a result:
  1. Extract a subtitle track already embedded in the file (ffprobe finds
     it, ffmpeg pulls it out as .srt) - free, instant, most accurate. Only
     works for text-based subtitle codecs (srt/ass/mov_text/webvtt) - a
     purely image-based track (e.g. DVD/Blu-ray subtitle overlays) can't be
     converted to text this way and gets skipped in favor of step 2.
  2. Query OpenSubtitles.com's API by file hash, if
     ~/.config/movie-narration-generator/opensubtitles.json has an API key -
     free tier, matches your file's exact hash against subtitles someone
     else already uploaded for that release. NOT YET LIVE-TESTED (no
     account to test against) - implemented against their published API
     shape; their /download endpoint may require a username+password login
     (not just an api_key) for any real quota, so opensubtitles.json also
     accepts optional "username"/"password" fields for that case.
  3. Whisper transcription - NOT YET IMPLEMENTED. Needs a real dependency
     decision first (see transcript.md's "Open questions"). If steps 1-2 both
     come up empty, this script stops and tells you so rather than
     silently producing nothing.

Saves data/<slug>/transcript.json - {"source": ..., "lines": [{"text",
"start", "end"}, ...]} - and data/<slug>/transcript_source.json with more
detail on exactly where it came from.

Requires: ffmpeg/ffprobe. No Python package beyond the standard library -
OpenSubtitles' API is called directly via urllib, same minimal-deps
approach as ../movie/synopsis_fetch.py's Wikipedia calls and
scripts/tts_generate.py's ElevenLabs calls.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent  # transcript/ -> 01_scrap_movie/ -> system/ -> project root
DATA_DIR = ROOT / "data"
RAW_FOOTAGE_DIR = ROOT / "raw_footage_library"
OPENSUBTITLES_CONFIG_PATH = Path.home() / ".config" / "movie-narration-generator" / "opensubtitles.json"

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v"}
TEXT_SUBTITLE_CODECS = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt"}

USER_AGENT = "movie_auto_narration_fb/1.0 (transcript.py; personal automation project)"
OPENSUBTITLES_API_BASE = "https://api.opensubtitles.com/api/v1"

SRT_BLOCK_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})"
)
TAG_RE = re.compile(r"<[^>]+>")


# ---------------------------------------------------------------------------
# Finding the movie file

def find_movie_file(slug: str, explicit_path: str) -> Path:
    if explicit_path:
        path = Path(explicit_path)
        if not path.exists():
            sys.exit(f"No such file: {path}")
        return path

    candidates_dir = RAW_FOOTAGE_DIR / slug
    if not candidates_dir.exists():
        sys.exit(
            f"No --file given and no {candidates_dir} folder - either pass "
            f"--file <path-to-movie>, or drop the file into {candidates_dir}/."
        )
    candidates = [p for p in candidates_dir.iterdir() if p.suffix.lower() in VIDEO_EXTENSIONS]
    if not candidates:
        sys.exit(f"No video file found in {candidates_dir}/ (looked for {sorted(VIDEO_EXTENSIONS)}).")
    if len(candidates) > 1:
        sys.exit(f"Multiple video files in {candidates_dir}/ - pass --file to say which one.")
    return candidates[0]


# ---------------------------------------------------------------------------
# Step 1: embedded subtitle track

def find_text_subtitle_stream(path: Path) -> int | None:
    """Relative index (among subtitle streams only, i.e. what -map 0:s:N
    expects) of the first text-based subtitle stream, or None if there
    isn't one - either no subtitle streams at all, or only image-based
    ones (dvd_subtitle/hdmv_pgs_subtitle/etc.) that can't become text."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "s",
         "-show_entries", "stream=codec_name", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    streams = json.loads(out).get("streams", [])
    for relative_index, stream in enumerate(streams):
        if stream.get("codec_name") in TEXT_SUBTITLE_CODECS:
            return relative_index
    return None


def extract_embedded_subtitle(path: Path, relative_sub_index: int, out_srt: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(path), "-map", f"0:s:{relative_sub_index}",
         "-c:s", "srt", str(out_srt), "-loglevel", "error"],
        check=True,
    )


# ---------------------------------------------------------------------------
# SRT parsing (shared by step 1's output and step 2's downloaded subtitle)

def parse_srt(text: str) -> list[dict]:
    lines_out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        block_lines = block.strip().splitlines()
        if not block_lines:
            continue
        # First line is a numeric index in well-formed SRT - skip it if present,
        # but don't assume it's always there (some generators omit it).
        start_i = 1 if block_lines[0].strip().isdigit() else 0
        if start_i >= len(block_lines):
            continue
        match = SRT_BLOCK_RE.search(block_lines[start_i])
        if not match:
            continue
        h1, m1, s1, ms1, h2, m2, s2, ms2 = (int(g) for g in match.groups())
        start = h1 * 3600 + m1 * 60 + s1 + ms1 / 1000
        end = h2 * 3600 + m2 * 60 + s2 + ms2 / 1000
        text_lines = block_lines[start_i + 1:]
        clean = " ".join(TAG_RE.sub("", line).strip() for line in text_lines if line.strip())
        if clean:
            lines_out.append({"text": clean, "start": start, "end": end})
    return lines_out


# ---------------------------------------------------------------------------
# Step 2: OpenSubtitles.com, by file hash

def opensubtitles_hash(path: Path) -> str | None:
    """OpenSubtitles' published 'moviehash' algorithm: filesize plus a
    checksum of the first and last 64KB, as 64-bit chunks. Returns None for
    files smaller than 128KB (the algorithm needs both ends to not
    overlap) - not a real concern for actual movie files, just a guard."""
    chunk_format = "<q"  # little-endian signed 8-byte int
    chunk_size = struct.calcsize(chunk_format)
    filesize = path.stat().st_size
    if filesize < 65536 * 2:
        return None

    file_hash = filesize
    mask = 0xFFFFFFFFFFFFFFFF
    with path.open("rb") as f:
        for _ in range(65536 // chunk_size):
            (value,) = struct.unpack(chunk_format, f.read(chunk_size))
            file_hash = (file_hash + value) & mask
        f.seek(max(0, filesize - 65536))
        for _ in range(65536 // chunk_size):
            (value,) = struct.unpack(chunk_format, f.read(chunk_size))
            file_hash = (file_hash + value) & mask
    return f"{file_hash:016x}"


def load_opensubtitles_config() -> dict | None:
    if not OPENSUBTITLES_CONFIG_PATH.exists():
        return None
    config = json.loads(OPENSUBTITLES_CONFIG_PATH.read_text())
    if not config.get("api_key"):
        return None
    return config


def opensubtitles_request(method: str, path: str, api_key: str, token: str | None = None, body: dict | None = None) -> dict:
    headers = {"Api-Key": api_key, "User-Agent": USER_AGENT, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{OPENSUBTITLES_API_BASE}{path}", data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def opensubtitles_login(api_key: str, username: str, password: str) -> str:
    result = opensubtitles_request(
        "POST", "/login", api_key, body={"username": username, "password": password},
    )
    return result["token"]


def fetch_opensubtitles(path: Path) -> list[dict] | None:
    config = load_opensubtitles_config()
    if not config:
        return None

    file_hash = opensubtitles_hash(path)
    if not file_hash:
        return None

    print("  Querying OpenSubtitles.com by file hash...")
    try:
        search = opensubtitles_request("GET", f"/subtitles?moviehash={file_hash}&languages=en", config["api_key"])
    except (urllib.error.HTTPError, urllib.error.URLError) as e:
        print(f"  OpenSubtitles search failed ({e}), falling through.")
        return None

    results = search.get("data", [])
    if not results:
        print("  No hash match on OpenSubtitles.")
        return None

    files = results[0].get("attributes", {}).get("files", [])
    if not files:
        return None
    file_id = files[0]["file_id"]

    token = None
    if config.get("username") and config.get("password"):
        token = opensubtitles_login(config["api_key"], config["username"], config["password"])

    try:
        download = opensubtitles_request("POST", "/download", config["api_key"], token=token, body={"file_id": file_id})
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        print(f"  OpenSubtitles download failed ({e.code}: {detail}).")
        if e.code in (401, 406):
            print('  This endpoint likely needs a login - add "username"/"password" to')
            print(f"  {OPENSUBTITLES_CONFIG_PATH} (a free OpenSubtitles.com account is enough).")
        return None

    srt_url = download["link"]
    with urllib.request.urlopen(urllib.request.Request(srt_url, headers={"User-Agent": USER_AGENT}), timeout=30) as resp:
        srt_text = resp.read().decode("utf-8", errors="replace")
    return parse_srt(srt_text)


# ---------------------------------------------------------------------------

def get_transcript(slug_dir: Path, movie_path: Path) -> tuple[list[dict], dict]:
    print("Checking for an embedded subtitle track...")
    sub_index = find_text_subtitle_stream(movie_path)
    if sub_index is not None:
        print(f"  Found one (subtitle stream #{sub_index}), extracting...")
        srt_path = slug_dir / "_extracted.srt"
        extract_embedded_subtitle(movie_path, sub_index, srt_path)
        lines = parse_srt(srt_path.read_text(encoding="utf-8", errors="replace"))
        srt_path.unlink()
        if lines:
            return lines, {"source": "embedded_subtitle", "stream_index": sub_index}
        print("  Extracted but got no usable lines from it, falling through.")
    else:
        print("  None found (or only an image-based track that can't become text).")

    lines = fetch_opensubtitles(movie_path)
    if lines:
        return lines, {"source": "opensubtitles", "hash": opensubtitles_hash(movie_path)}

    sys.exit(
        "No embedded subtitles and no OpenSubtitles match (or no API key configured at\n"
        f"{OPENSUBTITLES_CONFIG_PATH}). Whisper transcription (step 3) isn't implemented yet -\n"
        "see this folder's transcript.md's 'Open questions' section."
    )


def process(slug: str, explicit_path: str) -> None:
    slug_dir = DATA_DIR / slug
    slug_dir.mkdir(parents=True, exist_ok=True)

    transcript_path = slug_dir / "transcript.json"
    if transcript_path.exists():
        sys.exit(f"{transcript_path} already exists - delete it first if you want to re-run this.")

    movie_path = find_movie_file(slug, explicit_path)
    print(f"Movie file: {movie_path}")

    lines, source = get_transcript(slug_dir, movie_path)

    transcript_path.write_text(json.dumps({"source": source["source"], "lines": lines}, indent=2) + "\n")
    (slug_dir / "transcript_source.json").write_text(json.dumps(source, indent=2) + "\n")
    print(f"Done -> {transcript_path} ({len(lines)} lines, source: {source['source']})")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ folder to write into (created if it doesn't exist)")
    parser.add_argument("--file", default="", help="path to the movie file (else looked for in raw_footage_library/<slug>/)")
    args = parser.parse_args()

    process(args.slug, args.file)


if __name__ == "__main__":
    main()
