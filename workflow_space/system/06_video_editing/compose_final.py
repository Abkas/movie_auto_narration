#!/usr/bin/env python3
"""
Runs system/06_video_editing/'s four sub-stages in order - joining ->
merging -> effects -> captions - and produces the final master video.
Lives directly in system/06_video_editing/ (not inside any one sub-stage),
same convention as compose_preview.py, since it's cross-cutting
orchestration rather than any one sub-stage's own logic.

Usage:
    python3 system/06_video_editing/compose_final.py <slug>
    python3 system/06_video_editing/compose_final.py <slug> --watermark-text "@yourhandle"

This is the REAL compose step - unlike compose_preview.py (narration +
captions over a placeholder background, used to prove that chain works
before real footage/joining existed), this runs against actual cut,
merged, and retimed footage.

Chains:
  1. joining/joining.py    - retime each shot to its narration beat's window
  2. merging/merging.py    - mux narration.mp3 on as the sole audio track
  3. effects/effects.py    - letterboxed (contain-fit) scale/pad to a
     1080x1920 canvas by default - see effects.py's own docstring for why
  4. captions/caption_build.py's burn_captions() - word-synced captions,
     burned in last, on top of everything else (see captions.md)

Saves: data/<slug>/<slug>_master.mp4 - ready for system/07_export/.

Requires: ffmpeg/ffprobe. No Python package beyond the standard library.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # 06_video_editing/ -> system/ -> project root
DATA_DIR = ROOT / "data"

# Each sub-stage lives in its own folder, not a package - same
# sys.path.insert pattern used throughout this project (e.g.
# synopsis_fetch.py's import of shared/status.py) to import across
# sibling stage directories.
sys.path.insert(0, str(ROOT / "system" / "06_video_editing" / "joining"))
sys.path.insert(0, str(ROOT / "system" / "06_video_editing" / "merging"))
sys.path.insert(0, str(ROOT / "system" / "06_video_editing" / "effects"))
sys.path.insert(0, str(ROOT / "system" / "06_video_editing" / "captions"))
from joining import join_shots  # noqa: E402
from merging import mix  # noqa: E402
from effects import apply_effects, DEFAULT_WIDTH, DEFAULT_HEIGHT  # noqa: E402
from caption_build import build_captions_ass, burn_captions  # noqa: E402


def compose(slug_dir: Path, width: int, height: int, watermark_text: str, master_name: str, label: str, fit: str = "contain") -> Path:
    master_path = slug_dir / master_name
    if master_path.exists():
        sys.exit(f"{master_path} already exists - delete it first if you want to re-render.")

    print("=== joining ===")
    join_shots(slug_dir, label)

    print("=== merging ===")
    mix(slug_dir, label)

    print("=== effects ===")
    effects_path = apply_effects(slug_dir, width, height, watermark_text, label, fit)

    print("=== captions ===")
    ass_path = slug_dir / "captions.ass"
    if not ass_path.exists():
        ass_path = build_captions_ass(slug_dir, width, height)
    burn_captions(effects_path, ass_path, master_path)

    return master_path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ folder to work on (needs an approved, voiced script)")
    parser.add_argument("--part", type=int, default=0, help="compose data/<slug>/parts/part_N/ instead of the movie's flat folder")
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT)
    parser.add_argument("--watermark-text", default="", help="if given, burns a small translucent corner text watermark; omit for none")
    parser.add_argument("--fit", choices=["contain", "cover"], default="contain",
                         help="contain (default) = letterboxed, nothing cropped; cover = old crop-to-fill behavior")
    args = parser.parse_args()

    movie_dir = DATA_DIR / args.slug
    if not movie_dir.exists():
        sys.exit(f"No such directory: {movie_dir}")

    # A slug can itself contain "/" (e.g. a sandbox slug like "test/oldboy",
    # data/test/oldboy/) - fine for building paths, but not for a flat
    # filename component, where a bare "/" would silently create an
    # unwanted nested folder instead of a single file.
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

    master_path = compose(slug_dir, args.width, args.height, args.watermark_text, master_name, label, args.fit)
    print(f"\nDone -> {master_path}")


if __name__ == "__main__":
    main()
