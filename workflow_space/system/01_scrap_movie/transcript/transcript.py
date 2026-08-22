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

--title <title> is only used by step 2b (OpenSubtitles title search, see
below) - if omitted, falls back to data/<slug>/synopsis_source.json's
page_title (../movie/synopsis_fetch.py's resolved Wikipedia title, if that
stage already ran), then to de-slugifying <slug> itself.

Tries, in order, stopping at the first one that produces a result:
  1. Extract a subtitle track already embedded in the file (ffprobe finds
     it, ffmpeg pulls it out as .srt) - free, instant, most accurate. Only
     works for text-based subtitle codecs (srt/ass/mov_text/webvtt) - a
     purely image-based track (e.g. DVD/Blu-ray subtitle overlays) can't be
     converted to text this way and gets skipped in favor of the next step.
  1b. A standalone .srt you already found/downloaded yourself, dropped
     next to the movie file (or passed via --subtitle) - for when you
     source a real subtitle by hand rather than relying on the automated
     tiers below (e.g. all of them came up empty, or one of their external
     services is down). Deliberate human intent, so it's tried before any
     automated lookup, not after.
  2. Query OpenSubtitles.com's API, if
     ~/.config/movie-narration-generator/opensubtitles.json has an API key -
     free tier. Two sub-steps, in order:
       a. By file hash - matches your file's exact bytes against subtitles
          someone else already uploaded for that exact release/encode.
          Highest confidence when it hits, but only hits if your file is
          byte-identical to something already uploaded (a re-encoded or
          re-muxed copy, e.g. a YouTube rip, won't match anything even if
          the movie is the same).
       b. By title, if the hash search comes up empty - a free-text search
          against OpenSubtitles' catalog, picking whichever result has the
          most downloads (a reasonable proxy for "correct and commonly
          used"). Lower confidence than a hash match - it's matching by
          movie title, not verifying it's the same cut/release, so line
          timing could be off. Labeled distinctly in transcript_source.json
          (`opensubtitles_title_search` vs `opensubtitles`) precisely so
          that lower confidence stays visible rather than silently blended
          in with a real hash match.
     Their /download endpoint may require a username+password login (not
     just an api_key) for any real quota, so opensubtitles.json also
     accepts optional "username"/"password" fields for that case.
  3. If the movie came from ../movie/archive_download.py (its
     raw_footage_library/<slug>/source.json records an archive.org
     identifier), check that same archive.org item's own file listing for a
     standalone .srt - archive.org runs its own speech-recognition on
     uploaded video and often publishes a companion "<name>.asr.srt" even
     when nothing's muxed into the video container itself (which is why
     step 1 can miss it). Machine-generated, so lower accuracy than steps
     1-2, but free and instant, hence tried before Whisper. Not applicable
     if you supplied the movie file yourself (no source.json to check).
  4. Whisper transcription - NOT YET IMPLEMENTED. Needs a real dependency
     decision first (see transcript.md's "Open questions"). If steps 1-3 all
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

# credentials.py lives in system/shared/, not next to this file - same
# sys.path.insert pattern used throughout this project.
sys.path.insert(0, str(ROOT / "system" / "shared"))
from credentials import get_secret, load_dotenv  # noqa: E402 - import must follow the sys.path.insert above

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v"}
TEXT_SUBTITLE_CODECS = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt"}

USER_AGENT = "movie_auto_narration_fb/1.0 (transcript.py; personal automation project)"
OPENSUBTITLES_API_BASE = "https://api.opensubtitles.com/api/v1"

SRT_BLOCK_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2}),(\d{1,3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{1,3})"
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
# Step 1b: a subtitle file you found/downloaded yourself, dropped next to
# the movie file

def find_sidecar_subtitle(movie_path: Path, explicit_path: str) -> Path | None:
    """Looks for a standalone .srt sitting in the same folder as the movie
    file - the manual-supply path: you already found and downloaded a real
    subtitle yourself (e.g. when the embedded/OpenSubtitles/archive.org
    tiers all came up empty) and just want it used directly, no automated
    lookup involved. Returns None if none found - this step is
    opportunistic, not required, so "nothing here" just falls through to
    the automated tiers rather than being an error. Multiple .srt files is
    treated the same as find_movie_file()'s "multiple video files" case -
    ambiguous, so it asks you to say which one via --subtitle rather than
    silently guessing."""
    if explicit_path:
        path = Path(explicit_path)
        if not path.exists():
            sys.exit(f"No such subtitle file: {path}")
        return path
    candidates = sorted(movie_path.parent.glob("*.srt"))
    if not candidates:
        return None
    if len(candidates) > 1:
        sys.exit(
            f"Multiple .srt files in {movie_path.parent}/ - pass --subtitle to say which one:\n  "
            + "\n  ".join(str(p) for p in candidates)
        )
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
        h1, m1, s1, ms1_raw, h2, m2, s2, ms2_raw = match.groups()
        # Milliseconds aren't always zero-padded to 3 digits in the wild -
        # archive.org's own auto-generated .srt files (see
        # ../movie/archive_download.py) write e.g. ",77" meaning .770s, not
        # .077s - right-pad before converting so a short digit string is
        # still read as the leading digits of the fraction, not the whole
        # thing shifted down in magnitude.
        ms1 = int(ms1_raw.ljust(3, "0"))
        ms2 = int(ms2_raw.ljust(3, "0"))
        start = int(h1) * 3600 + int(m1) * 60 + int(s1) + ms1 / 1000
        end = int(h2) * 3600 + int(m2) * 60 + int(s2) + ms2 / 1000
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
    api_key = get_secret("OPENSUBTITLES_API_KEY", OPENSUBTITLES_CONFIG_PATH)
    if not api_key:
        return None
    return {
        "api_key": api_key,
        "username": get_secret("OPENSUBTITLES_USERNAME", OPENSUBTITLES_CONFIG_PATH, field="username"),
        "password": get_secret("OPENSUBTITLES_PASSWORD", OPENSUBTITLES_CONFIG_PATH, field="password"),
    }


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


def download_opensubtitles_file(file_id: int, config: dict) -> list[dict] | None:
    """Shared by both the hash and title-search paths: given a file_id
    already picked out of a /subtitles search response, logs in if
    credentials are configured, requests the real download link, fetches
    it, and parses it. Returns None (falls through) on any download
    failure - never raises, same contract as the two callers."""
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


def best_title_match(results: list[dict]) -> dict | None:
    """Picks the most-downloaded result from a title search - download
    count is a reasonable proxy for "correct and commonly used" when
    there's no hash to verify against directly."""
    if not results:
        return None
    return max(results, key=lambda r: r.get("attributes", {}).get("download_count", 0))


def fetch_opensubtitles(path: Path, title: str | None) -> tuple[list[dict], dict] | None:
    """Returns (lines, match_info) on success, None to fall through.
    match_info records exactly which sub-step matched (hash vs. title
    search) plus enough detail (release name, download count) to keep a
    lower-confidence title match visibly distinct in transcript_source.json
    rather than blended in with a real hash match."""
    config = load_opensubtitles_config()
    if not config:
        return None

    file_hash = opensubtitles_hash(path)
    if file_hash:
        print("  Querying OpenSubtitles.com by file hash...")
        try:
            search = opensubtitles_request("GET", f"/subtitles?moviehash={file_hash}&languages=en", config["api_key"])
            results = search.get("data", [])
        except (urllib.error.HTTPError, urllib.error.URLError) as e:
            print(f"  OpenSubtitles hash search failed ({e}), falling through.")
            results = []

        if results:
            files = results[0].get("attributes", {}).get("files", [])
            if files:
                lines = download_opensubtitles_file(files[0]["file_id"], config)
                if lines:
                    return lines, {"match": "hash", "hash": file_hash}
        else:
            print("  No hash match on OpenSubtitles.")

    if not title:
        return None

    print(f"  Searching OpenSubtitles by title ({title!r})...")
    try:
        search = opensubtitles_request("GET", f"/subtitles?query={urllib.parse.quote(title)}&languages=en", config["api_key"])
    except (urllib.error.HTTPError, urllib.error.URLError) as e:
        print(f"  OpenSubtitles title search failed ({e}), falling through.")
        return None

    best = best_title_match(search.get("data", []))
    if not best:
        print("  No title match on OpenSubtitles either.")
        return None

    attrs = best.get("attributes", {})
    files = attrs.get("files", [])
    if not files:
        return None
    release = attrs.get("release") or "unknown release"
    download_count = attrs.get("download_count", 0)
    print(f"  Best title match: {release!r} ({download_count} downloads) - downloading...")
    print("  Title-matched, not hash-verified - could be a different cut/release than your")
    print("  file; spot-check line timing against the video before trusting it as-is.")

    lines = download_opensubtitles_file(files[0]["file_id"], config)
    if not lines:
        return None
    return lines, {"match": "title_search", "query": title, "release": release, "download_count": download_count}


# ---------------------------------------------------------------------------
# Step 3: archive.org's own ASR subtitle (only for films that came from
# ../movie/archive_download.py)

def fetch_archive_org_srt(movie_path: Path) -> list[dict] | None:
    """If movie_path sits next to a source.json written by
    ../movie/archive_download.py, checks that same archive.org item's file
    listing for a standalone .srt and downloads/parses it. Returns None
    (falls through) for any reason this doesn't apply or doesn't work -
    wrong source, no such file, network hiccup - never raises, same as
    fetch_opensubtitles()."""
    source_json = movie_path.parent / "source.json"
    if not source_json.exists():
        return None
    try:
        source = json.loads(source_json.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    identifier = source.get("identifier")
    if source.get("source") != "archive.org" or not identifier:
        return None

    print(f"  Checking archive.org's own file listing for '{identifier}' for a standalone subtitle...")
    try:
        req = urllib.request.Request(
            f"https://archive.org/metadata/{identifier}", headers={"User-Agent": USER_AGENT},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            metadata = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        # OSError alongside TimeoutError because plain socket.timeout isn't a
        # TimeoutError subclass until Python 3.10.
        print(f"  archive.org metadata fetch failed ({e}), falling through.")
        return None

    srt_names = [f["name"] for f in metadata.get("files", []) if f.get("name", "").lower().endswith(".srt")]
    if not srt_names:
        print("  No standalone subtitle file listed for this item.")
        return None
    # Prefer the auto-generated one by name if there's a choice between
    # several - otherwise just take whichever is there.
    srt_name = next((n for n in srt_names if "asr" in n.lower()), srt_names[0])

    try:
        srt_url = f"https://archive.org/download/{identifier}/{urllib.parse.quote(srt_name)}"
        req = urllib.request.Request(srt_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp:
            srt_text = resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        print(f"  Failed to download {srt_name!r} ({e}), falling through.")
        return None

    print(f"  Found and downloaded {srt_name!r} (archive.org's own transcript - machine-generated, spot-check it).")
    return parse_srt(srt_text)


# ---------------------------------------------------------------------------

def resolve_title(slug_dir: Path, override: str) -> str:
    """Same fallback chain as ../../02_script/script_generate.py's
    title_from_slug() - duplicated rather than imported, since stage 1
    shouldn't depend on stage 2's module (pipeline dependencies only ever
    point forward). Only used for OpenSubtitles' title-search fallback, so
    it doesn't need to be exact - just a reasonable query string."""
    if override:
        return override
    source_path = slug_dir / "synopsis_source.json"
    if source_path.exists():
        source = json.loads(source_path.read_text())
        if source.get("page_title"):
            return source["page_title"]
    return slug_dir.name.replace("-", " ").title()


def get_transcript(slug_dir: Path, movie_path: Path, title: str, subtitle_override: str) -> tuple[list[dict], dict]:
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

    sidecar = find_sidecar_subtitle(movie_path, subtitle_override)
    if sidecar:
        print(f"Found a subtitle file next to the movie: {sidecar.name}")
        lines = parse_srt(sidecar.read_text(encoding="utf-8", errors="replace"))
        if lines:
            return lines, {"source": "manual_subtitle", "file": sidecar.name}
        print("  Found it but got no usable lines from it, falling through.")

    result = fetch_opensubtitles(movie_path, title)
    if result:
        lines, match_info = result
        source_name = "opensubtitles" if match_info["match"] == "hash" else "opensubtitles_title_search"
        return lines, {"source": source_name, **match_info}

    lines = fetch_archive_org_srt(movie_path)
    if lines:
        return lines, {"source": "archive_org_asr"}

    sys.exit(
        "No embedded subtitles, no subtitle file next to the movie, no OpenSubtitles match\n"
        f"by hash or title (or no API key configured at {OPENSUBTITLES_CONFIG_PATH}), and no\n"
        "standalone subtitle on archive.org (or this film wasn't downloaded via\n"
        "../movie/archive_download.py). Whisper transcription (step 4) isn't implemented yet -\n"
        "see this folder's transcript.md's 'Open questions' section."
    )


def process(slug: str, explicit_path: str, title_override: str, subtitle_override: str) -> None:
    slug_dir = DATA_DIR / slug
    slug_dir.mkdir(parents=True, exist_ok=True)

    transcript_path = slug_dir / "transcript.json"
    if transcript_path.exists():
        sys.exit(f"{transcript_path} already exists - delete it first if you want to re-run this.")

    movie_path = find_movie_file(slug, explicit_path)
    print(f"Movie file: {movie_path}")
    title = resolve_title(slug_dir, title_override)

    lines, source = get_transcript(slug_dir, movie_path, title, subtitle_override)

    transcript_path.write_text(json.dumps({"source": source["source"], "lines": lines}, indent=2) + "\n")
    (slug_dir / "transcript_source.json").write_text(json.dumps(source, indent=2) + "\n")
    print(f"Done -> {transcript_path} ({len(lines)} lines, source: {source['source']})")


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ folder to write into (created if it doesn't exist)")
    parser.add_argument("--file", default="", help="path to the movie file (else looked for in raw_footage_library/<slug>/)")
    parser.add_argument("--title", default="", help="movie title, used only for OpenSubtitles' title-search fallback (else read from synopsis_source.json, else de-slugified)")
    parser.add_argument("--subtitle", default="", help="path to a subtitle file you already have (else looked for as a single .srt in the movie's own folder)")
    args = parser.parse_args()

    process(args.slug, args.file, args.title, args.subtitle)


if __name__ == "__main__":
    main()
