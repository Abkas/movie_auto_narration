#!/usr/bin/env python3
"""
Final master video -> per-platform export variants, plus a basic spec
check. Stage 7 of the recap pipeline (system/07_export/) - see export.md
in this same folder for the full design.

Usage:
    python3 system/07_export/export.py <slug>

Reads data/<slug>/<slug>_master.mp4 (from system/06_video_editing/'s
compose_final.py).

**What this actually does today**: a spec check, plus a straight stream
copy per platform - not a re-encode. system/06_video_editing/ already
renders 1080x1920 h264/aac, which both Facebook Reels and TikTok expect
today, so there's no real per-platform transcoding work yet. This stage
exists as the checkpoint where that would stop being painless to add, not
because either platform currently needs a different file - see export.md's
"why one file, for now" for the reasoning and what would change it.

**Platform specs drift - treat these numbers as a snapshot, not a
promise.** Re-verify against each platform's current published specs
before trusting this check on anything unusual (very short/long videos,
odd aspect ratios) - see export.md's caveats section.

Saves:
  - data/<slug>/exports/facebook_reels.mp4
  - data/<slug>/exports/tiktok.mp4

Requires: ffmpeg/ffprobe. No Python package beyond the standard library.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # 07_export/ -> system/ -> project root
DATA_DIR = ROOT / "data"

# Conservative, non-blocking sanity thresholds - not authoritative platform
# limits (those drift; re-check the platforms' own docs before relying on
# this for anything borderline). Warnings only, never a hard stop.
MAX_SANE_DURATION_SECONDS = 180  # 3 minutes - both platforms have supported at least this for a while
TARGET_ASPECT = 1080 / 1920
ASPECT_TOLERANCE = 0.02

PLATFORMS = ["facebook_reels", "tiktok"]


def probe(video_path: Path) -> dict:
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,codec_name:format=duration",
            "-of", "json", str(video_path),
        ],
        capture_output=True, text=True, check=True,
    ).stdout
    info = json.loads(out)
    stream = info["streams"][0]
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "codec": stream["codec_name"],
        "duration": float(info["format"]["duration"]),
    }


def check_spec(info: dict) -> list[str]:
    """Returns a list of warning strings - never raises. Blocking a real,
    already-composed video over a soft spec guess would be worse than
    exporting it with a visible warning."""
    warnings = []
    if info["codec"] != "h264":
        warnings.append(f"video codec is {info['codec']!r}, not h264 - both platforms expect h264 for reliable playback.")
    aspect = info["width"] / info["height"]
    if abs(aspect - TARGET_ASPECT) > ASPECT_TOLERANCE:
        warnings.append(f"aspect ratio is {info['width']}x{info['height']}, not the usual 9:16 vertical - may get letterboxed.")
    if info["duration"] > MAX_SANE_DURATION_SECONDS:
        warnings.append(
            f"duration is {info['duration']:.1f}s, over this check's {MAX_SANE_DURATION_SECONDS}s sanity threshold - "
            "confirm against each platform's CURRENT duration limit before uploading (these change over time)."
        )
    return warnings


def export(slug_dir: Path, master_name: str, label: str) -> Path:
    master_path = slug_dir / master_name
    if not master_path.exists():
        sys.exit(f"No {master_path} - run system/06_video_editing/compose_final.py {label} first.")

    info = probe(master_path)
    print(f"Master: {info['width']}x{info['height']} {info['codec']}, {info['duration']:.1f}s")
    for warning in check_spec(info):
        print(f"  [!] {warning}")

    exports_dir = slug_dir / "exports"
    exports_dir.mkdir(exist_ok=True)
    for platform in PLATFORMS:
        dest = exports_dir / f"{platform}.mp4"
        shutil.copyfile(master_path, dest)
        print(f"  -> {dest}")

    return exports_dir


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ folder to work on (needs <slug>_master.mp4)")
    parser.add_argument("--part", type=int, default=0, help="export data/<slug>/parts/part_N/ instead of the movie's flat folder")
    args = parser.parse_args()

    movie_dir = DATA_DIR / args.slug
    if not movie_dir.exists():
        sys.exit(f"No such directory: {movie_dir}")

    # A slug can itself contain "/" (e.g. a sandbox slug like "test/oldboy",
    # data/test/oldboy/) - fine for building paths, but not for a flat
    # filename component, where a bare "/" would silently create an
    # unwanted nested folder instead of a single file - see the same fix
    # in ../06_video_editing/compose_final.py.
    flat_slug = args.slug.replace("/", "_")

    if args.part:
        slug_dir = movie_dir / "parts" / f"part_{args.part}"
        if not slug_dir.exists():
            sys.exit(f"No such directory: {slug_dir} - run system/02_script/split_into_parts.py {args.slug} first.")
        label = f"{args.slug} --part {args.part}"
        master_name = f"{flat_slug}_part{args.part}_master.mp4"
    else:
        slug_dir = movie_dir
        label = args.slug
        master_name = f"{flat_slug}_master.mp4"

    exports_dir = export(slug_dir, master_name, label)
    print(f"Done -> {exports_dir}")


if __name__ == "__main__":
    main()
