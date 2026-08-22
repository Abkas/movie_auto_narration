#!/usr/bin/env python3
"""
Mixed timeline -> the same timeline with visual polish applied. Stage 3 of
system/06_video_editing/'s four sub-stages - see effects.md in this same
folder for the full design.

Usage:
    python3 system/06_video_editing/effects/effects.py <slug>
    python3 system/06_video_editing/effects/effects.py <slug> --watermark-text "@yourhandle"

Reads data/<slug>/video_editing/merging/mixed.mp4 (from ../merging/).

**Scope, decided here** (see effects.md's "Open questions"): starting
minimal, per the doc's own recommendation.
  - **Canvas fit** - always applied. Scales/crops every shot to fill a
    1080x1920 vertical canvas with a "cover" fit (fills the frame, crops
    the overflow) rather than letterboxing - most source footage,
    especially an old 4:3 film like this project's first real test movie,
    isn't natively 9:16, so this is the difference between "fills a phone
    screen" and "a small image floating in black bars." Same
    scale+crop pattern as the sister project's compose_video.py.
  - **Watermark** - OFF by default (no logo asset exists yet, and
    effects.md flags this as an open question rather than a settled
    yes). `--watermark-text` turns on a simple translucent corner text
    watermark (drawtext, not an image overlay - no logo file to overlay
    yet); omit it and nothing gets drawn.
  - **No transitions** - hard cuts only, per effects.md's recommendation.
    Nothing to build here; joining.py's concat already produces hard cuts
    and this stage doesn't touch shot boundaries at all.

Saves:
  - data/<slug>/video_editing/effects/effects.mp4

Requires: ffmpeg/ffprobe. No Python package beyond the standard library.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent  # effects/ -> 06_video_editing/ -> system/ -> project root
DATA_DIR = ROOT / "data"

DEFAULT_WIDTH = 1080
DEFAULT_HEIGHT = 1920

# Bottom-right corner, small, translucent - same placement philosophy as
# the sister project's watermark (unobtrusive, doesn't sit over the
# footage's center where captions/action are).
WATERMARK_FONTSIZE_FRAC = 1 / 32
WATERMARK_MARGIN_FRAC = 0.03
WATERMARK_OPACITY = 0.35


def apply_effects(slug_dir: Path, width: int, height: int, watermark_text: str, label: str = "") -> Path:
    label = label or slug_dir.name
    mixed_path = slug_dir / "video_editing" / "merging" / "mixed.mp4"
    if not mixed_path.exists():
        sys.exit(f"No {mixed_path} - run system/06_video_editing/merging/merging.py {label} first.")

    out_path = slug_dir / "video_editing" / "effects" / "effects.mp4"
    if out_path.exists():
        sys.exit(f"{out_path} already exists - delete {out_path.parent} first to re-run this.")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    vf_chain = [f"scale={width}:{height}:force_original_aspect_ratio=increase", f"crop={width}:{height}"]
    if watermark_text:
        fontsize = max(14, round(width * WATERMARK_FONTSIZE_FRAC))
        margin = round(width * WATERMARK_MARGIN_FRAC)
        escaped = watermark_text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
        vf_chain.append(
            f"drawtext=text='{escaped}':fontcolor=white@{WATERMARK_OPACITY}:fontsize={fontsize}:"
            f"x=w-tw-{margin}:y=h-th-{margin}"
        )

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(mixed_path),
            "-vf", ",".join(vf_chain),
            "-c:v", "libx264", "-crf", "18", "-preset", "medium",
            "-c:a", "copy",
            str(out_path), "-loglevel", "error",
        ],
        check=True,
    )
    return out_path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ folder to work on (needs merging/mixed.mp4)")
    parser.add_argument("--part", type=int, default=0, help="work on data/<slug>/parts/part_N/ instead of the movie's flat folder")
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT)
    parser.add_argument("--watermark-text", default="", help="if given, burns a small translucent corner text watermark; omit for none")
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

    out_path = apply_effects(slug_dir, args.width, args.height, args.watermark_text, label)
    print(f"Done -> {out_path}")


if __name__ == "__main__":
    main()
