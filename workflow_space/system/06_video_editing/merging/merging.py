#!/usr/bin/env python3
"""
Joined timeline + narration audio -> one video with its final audio track.
Stage 2 of system/06_video_editing/'s four sub-stages - see merging.md in
this same folder for the full design.

Usage:
    python3 system/06_video_editing/merging/merging.py <slug>

Reads:
  - data/<slug>/video_editing/joining/joined.mp4 (from ../joining/) - video
    only, already retimed to exactly narration.mp3's length.
  - data/<slug>/narration.mp3 (from system/05_voice/).

**Default mix, decided here** (see merging.md's "Open questions" for the
reasoning): narration is the only audio track. The original clip audio
that shot_merging's cut clips still carry gets dropped entirely - not
ducked, muted outright - and there's no background music track, since
this project has no pre-made music library the way the sister project
does yet (adding one is a real, separate decision, not something to fake
with a placeholder track). This is a deliberate reversal from the sister
project's own default, where the clip's own audio is the point - here the
AI narration is, and it should never compete with anything.

Saves:
  - data/<slug>/video_editing/merging/mixed.mp4 - joined.mp4's video
    stream, narration.mp3 as the sole audio track.

Requires: ffmpeg/ffprobe. No Python package beyond the standard library.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent  # merging/ -> 06_video_editing/ -> system/ -> project root
DATA_DIR = ROOT / "data"


def mix(slug_dir: Path, label: str = "") -> Path:
    label = label or slug_dir.name
    joined_path = slug_dir / "video_editing" / "joining" / "joined.mp4"
    if not joined_path.exists():
        sys.exit(f"No {joined_path} - run system/06_video_editing/joining/joining.py {label} first.")
    narration_path = slug_dir / "narration.mp3"
    if not narration_path.exists():
        sys.exit(f"No {narration_path} - run system/05_voice/tts_generate.py {label} first.")

    out_path = slug_dir / "video_editing" / "merging" / "mixed.mp4"
    if out_path.exists():
        sys.exit(f"{out_path} already exists - delete {out_path.parent} first to re-run this.")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # -map 0:v takes joined.mp4's video only (it has no audio track to
    # begin with - joining.py strips it); -map 1:a takes narration.mp3 as
    # the entire audio track. -shortest is a safety net, not the mechanism
    # that keeps these in sync - joining.py already guarantees joined.mp4's
    # duration equals narration.mp3's duration exactly.
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(joined_path),
            "-i", str(narration_path),
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(out_path), "-loglevel", "error",
        ],
        check=True,
    )
    return out_path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ folder to work on (needs joining/joined.mp4 + narration.mp3)")
    parser.add_argument("--part", type=int, default=0, help="work on data/<slug>/parts/part_N/ instead of the movie's flat folder")
    args = parser.parse_args()

    movie_dir = DATA_DIR / args.slug
    if not movie_dir.exists():
        sys.exit(f"No such directory: {movie_dir}")

    if args.part:
        slug_dir = movie_dir / "parts" / f"part_{args.part}"
        if not slug_dir.exists():
            sys.exit(f"No such directory: {slug_dir} - run system/02_script/split_into_parts.py {args.slug} first.")
        label = f"{args.slug} --part {args.part}"
    else:
        slug_dir = movie_dir
        label = args.slug

    out_path = mix(slug_dir, label)
    print(f"Done -> {out_path}")


if __name__ == "__main__":
    main()
