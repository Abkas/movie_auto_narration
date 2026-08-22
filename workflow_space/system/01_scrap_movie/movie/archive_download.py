#!/usr/bin/env python3
"""
Movie title -> downloaded movie file, but ONLY from archive.org's curated
public-domain film collections. Lives in system/01_scrap_movie/movie/ - see
movie.md in this same folder for how/why this stage works the way it does.

This is deliberately NOT a general "give me any movie" downloader - this
project never downloads full copyrighted films on its own (see the project
root's CLAUDE.md / README.md / pipeline.md). What this script does instead:
searches archive.org's feature_films/prelinger collections (curated,
public-domain-only), confirms the specific item's own rights metadata
doesn't contradict that before downloading anything, and only then pulls
the file down with yt-dlp (which understands archive.org URLs natively).

Usage:
    python3 system/01_scrap_movie/movie/archive_download.py "Movie Title"
    python3 system/01_scrap_movie/movie/archive_download.py "Movie Title" --id <archive-identifier>
    python3 system/01_scrap_movie/movie/archive_download.py "Movie Title" --yes   # auto-pick first match, no prompt

For each title:
  1. Search archive.org, scoped to public-domain-only collections
     (skipped entirely if --id names an exact item).
  2. Print candidates, ask which one to use (unless --yes or --id).
  3. Fetch that item's real metadata and refuse to continue unless its
     rights/license fields don't contradict "public domain" - a hard gate,
     not just trusting the collection filter from step 1.
  4. Download via yt-dlp into raw_footage_library/<slug>/movie.mp4 - the
     exact input location system/01_scrap_movie/transcript/transcript.py
     already expects, so nothing downstream needs to change.
  5. Write raw_footage_library/<slug>/source.json recording identifier,
     collection, license/rights fields, and download time - so the
     public-domain claim stays visible and checkable later, not silent.

If a title has no match in the scoped collections, this fails with a clear
message rather than falling back to an unscoped search - that fallback
would reintroduce exactly the piracy-downloader risk this script is
designed to avoid. Supply the file yourself instead, same as every other
non-public-domain film already works in this pipeline.

Requires: yt-dlp (system tool) for the actual download; nothing else
beyond the Python standard library for search/metadata (matches this
project's plain-urllib bias - see synopsis_fetch.py, transcript.py).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent  # movie/ -> 01_scrap_movie/ -> system/ -> project root
RAW_FOOTAGE_DIR = ROOT / "raw_footage_library"

# status.py is a shared helper living in system/shared/ (not duplicated per
# stage folder) - added to sys.path here, before importing it, since this
# file doesn't live next to it. Same pattern as synopsis_fetch.py.
sys.path.insert(0, str(ROOT / "system" / "shared"))
from status import clear_status, set_status  # noqa: E402 - import must follow the sys.path.insert above

USER_AGENT = "movie_auto_narration_fb/1.0 (archive_download.py; personal automation project)"

ARCHIVE_SEARCH_API = "https://archive.org/advancedsearch.php"
ARCHIVE_METADATA_API = "https://archive.org/metadata"
ARCHIVE_DETAILS_URL = "https://archive.org/details"

# archive.org collections that are curated to be public-domain films only.
# Membership in one of these is a SEARCH FILTER ONLY, never treated as proof
# of copyright status on its own - these collections aren't tightly
# moderated (testing found a still-copyrighted film with no license tag
# filed under "feature_films"), so confirm_public_domain() always requires
# an explicit public-domain signal on the specific item regardless of which
# collection it's in.
PUBLIC_DOMAIN_COLLECTIONS = ["feature_films", "prelinger"]

# A licenseurl has to positively match one of these to count as a public-
# domain dedication (creativecommons.org/publicdomain/zero/1.0/,
# .../publicdomain/mark/1.0/, etc.) - see confirm_public_domain()'s
# docstring for why this is an allowlist, not a blocklist of "bad" phrases.
PD_LICENSE_URL_MARKERS = ["publicdomain"]

RETRIES = 10
RETRY_DELAY_SECONDS = 2


def slugify(text: str, fallback: str) -> str:
    text = (text or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:60] or fallback


def archive_api_get(url: str, params: dict) -> dict:
    query = urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": USER_AGENT})
    last_error = None
    for attempt in range(1, 4):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            # OSError is caught alongside TimeoutError because Python's own
            # socket.timeout isn't a TimeoutError subclass until 3.10 - on
            # older interpreters a plain read timeout would otherwise slip
            # past this except clause and never get retried.
            last_error = e
            if attempt < 3:
                time.sleep(2)
    raise last_error


def search_archive(title: str, rows: int = 5) -> list[dict]:
    """Searches only inside PUBLIC_DOMAIN_COLLECTIONS - never an unscoped search."""
    escaped_title = title.replace('"', '\\"')
    collections = " OR ".join(PUBLIC_DOMAIN_COLLECTIONS)
    query = f'title:("{escaped_title}") AND collection:({collections}) AND mediatype:(movies)'
    data = archive_api_get(ARCHIVE_SEARCH_API, {
        "q": query,
        "fl[]": ["identifier", "title", "collection"],
        "rows": rows,
        "output": "json",
    })
    return data.get("response", {}).get("docs", [])


def fetch_metadata(identifier: str) -> dict:
    return archive_api_get(f"{ARCHIVE_METADATA_API}/{identifier}", {})


def confirm_public_domain(meta: dict, identifier: str) -> None:
    """Hard gate: requires an EXPLICIT public-domain signal on this specific
    item before anything downloads. Collection membership (PUBLIC_DOMAIN_COLLECTIONS)
    is a search filter only, never treated as proof by itself - two real
    archive.org items turned up during testing that disprove trusting it:
    a "feature_films" upload of Plan 9 From Outer Space carrying its own
    CC BY-NC-ND licenseurl (not a PD dedication), and a "feature_films"
    upload of Blade (1998, still very much under copyright) with NO license
    field at all. Collections like this one aren't tightly moderated to be
    PD-only despite the name - anyone can upload into them - so "no license
    field, but right collection" is not evidence of anything and is no
    longer accepted as one. Only an explicit licenseurl or rights statement
    saying public domain passes."""
    licenseurl = (meta.get("licenseurl") or "").strip()
    rights = (meta.get("rights") or "").strip().lower()

    if licenseurl and any(marker in licenseurl.lower() for marker in PD_LICENSE_URL_MARKERS):
        return  # explicit CC0 / public-domain-mark license URL - confirmed.
    if "public domain" in rights:
        return  # explicit rights statement says public domain.

    if licenseurl:
        raise RuntimeError(
            f"'{identifier}' has an explicit license that isn't a public-domain dedication "
            f"(licenseurl={licenseurl!r}) - refusing to download. The uploader's own license "
            "on this specific item overrides the collection it's filed under. Supply this "
            "film yourself instead if you're sure of its rights status, or look for a "
            "different upload of it."
        )
    raise RuntimeError(
        f"'{identifier}' has no licenseurl or rights field confirming public domain status - "
        "being in a public-domain-curated collection isn't enough on its own (that collection "
        "isn't tightly moderated; a copyrighted film with no license tag was found sitting in "
        "it during testing). Refusing to download - supply this film yourself instead, or "
        "verify its rights status by hand on archive.org first."
    )


def pick_video_file(files: list[dict]) -> dict:
    """Picks the primary video derivative, skipping thumbnail-sized ones
    (archive.org commonly ships a '..._512kb.mp4' low-res derivative
    alongside the real file) - same "pick the right stream out of several
    candidates" shape transcript.py already uses for subtitle streams."""
    mp4_files = [f for f in files if f.get("name", "").lower().endswith(".mp4")]
    if not mp4_files:
        raise RuntimeError("No .mp4 file listed in this item's metadata - can't confirm what would be downloaded.")
    preferred = [
        f for f in mp4_files
        if "512kb" not in f["name"].lower() and "64kb" not in f["name"].lower()
    ]
    pool = preferred or mp4_files
    return max(pool, key=lambda f: int(f.get("size") or 0))


def yt_dlp_available() -> bool:
    return shutil.which("yt-dlp") is not None


def run_with_retries(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Mirrors video_astrellee_generator/scripts/pipeline.py's retry helper -
    yt-dlp extraction can be flaky, retry a few times rather than failing on
    the first transient error."""
    last_error = None
    for attempt in range(1, RETRIES + 1):
        try:
            return subprocess.run(cmd, check=True, **kwargs)
        except subprocess.CalledProcessError as e:
            last_error = e
            if attempt < RETRIES:
                print(f"  yt-dlp failed (attempt {attempt}/{RETRIES}), retrying...")
                time.sleep(RETRY_DELAY_SECONDS)
    raise last_error


def download_movie(identifier: str, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_template = str(dest_dir / "movie.%(ext)s")
    details_url = f"{ARCHIVE_DETAILS_URL}/{identifier}"
    # Force mp4 no matter what container archive.org natively serves, same
    # reasoning as the sister project's download_video(): everything
    # downstream (transcript.py, 03_shots/shots.py) assumes .mp4.
    run_with_retries([
        "yt-dlp", "-o", dest_template, "--merge-output-format", "mp4",
        "--no-warnings", details_url,
    ])
    matches = [p for p in dest_dir.glob("movie.*") if p.suffix == ".mp4"]
    if not matches:
        raise RuntimeError(f"yt-dlp finished but no movie.mp4 turned up in {dest_dir}/.")
    return matches[0]


def process(title: str, identifier: str = "", auto_yes: bool = False) -> None:
    print(f"\n=== {title} ===")
    slug = slugify(title, fallback="movie")
    dest_dir = RAW_FOOTAGE_DIR / slug
    if (dest_dir / "movie.mp4").exists():
        print(f"'{dest_dir / 'movie.mp4'}' already exists, skipping so nothing gets overwritten.")
        return

    if not yt_dlp_available():
        raise RuntimeError(
            "yt-dlp isn't installed (or not on PATH) - this script needs it to actually "
            "pull the file down. Install it (e.g. `pip install yt-dlp` or your OS package "
            "manager) and try again."
        )

    if identifier:
        print(f"Using explicit archive.org identifier: {identifier}")
    else:
        print(f"Searching archive.org's public-domain collections ({', '.join(PUBLIC_DOMAIN_COLLECTIONS)})...")
        set_status("searching archive.org", title=title, slug=slug)
        candidates = search_archive(title)
        if not candidates:
            raise RuntimeError(
                f"No match for '{title}' in archive.org's public-domain film collections "
                f"({', '.join(PUBLIC_DOMAIN_COLLECTIONS)}). This script only downloads films it "
                "can confirm are public domain - for anything else, supply the file yourself into "
                f"{dest_dir}/movie.mp4, same as every other film in this pipeline."
            )
        print("Candidates found:")
        for i, c in enumerate(candidates, 1):
            print(f"  {i}. {c.get('title', '?')}  (identifier: {c['identifier']})")
        if auto_yes:
            identifier = candidates[0]["identifier"]
            print(f"--yes given, auto-picking #1: {identifier}")
        else:
            choice = input(f"Download which one? [1-{len(candidates)}, or blank to cancel]: ").strip()
            if not choice:
                print("Cancelled.")
                return
            identifier = candidates[int(choice) - 1]["identifier"]

    print(f"Fetching metadata for '{identifier}'...")
    set_status("checking public domain status", title=title, slug=slug, identifier=identifier)
    metadata = fetch_metadata(identifier)
    if metadata.get("is_dark"):
        raise RuntimeError(f"'{identifier}' is dark (unavailable) on archive.org - pick a different item.")
    meta = metadata.get("metadata", {})
    confirm_public_domain(meta, identifier)
    chosen_file = pick_video_file(metadata.get("files", []))
    print(f"Confirmed public domain. Primary file on archive.org: {chosen_file['name']} "
          f"({chosen_file.get('size', '?')} bytes)")

    print("Downloading with yt-dlp...")
    set_status("downloading movie", title=title, slug=slug, identifier=identifier)
    movie_path = download_movie(identifier, dest_dir)

    collections = meta.get("collection", [])
    if isinstance(collections, str):
        collections = [collections]
    source = {
        "source": "archive.org",
        "identifier": identifier,
        "title": meta.get("title", title),
        "url": f"{ARCHIVE_DETAILS_URL}/{identifier}",
        "collection": collections,
        "licenseurl": meta.get("licenseurl"),
        "rights": meta.get("rights"),
        "public_domain": True,
        "picked_file": chosen_file["name"],
        "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (dest_dir / "source.json").write_text(json.dumps(source, indent=2) + "\n")

    print(f"Done -> {movie_path}")
    print(f"Next: python3 system/01_scrap_movie/transcript/transcript.py {slug}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("title", help="movie title to search for")
    parser.add_argument("--id", default="", dest="identifier",
                         help="exact archive.org identifier to use, skipping search entirely")
    parser.add_argument("--yes", action="store_true",
                         help="auto-pick the first search match instead of prompting")
    args = parser.parse_args()

    RAW_FOOTAGE_DIR.mkdir(exist_ok=True)
    try:
        process(args.title, identifier=args.identifier, auto_yes=args.yes)
    finally:
        clear_status()


if __name__ == "__main__":
    main()
