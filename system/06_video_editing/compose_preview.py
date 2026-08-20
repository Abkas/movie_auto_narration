#!/usr/bin/env python3
"""
Narration + captions -> a watchable preview, over a placeholder background.
Lives in system/06_video_editing/ (not inside any of its joining/merging/
effects/captions sub-stages, since it's a cross-cutting QA tool that
exercises captions/ without needing the other three to exist yet).

Usage:
    python3 system/06_video_editing/compose_preview.py <slug>

This is deliberately NOT the real compose step - it exists only to prove
the script-gen -> TTS -> word-timed-caption chain actually works end to
end (milestone 1 in the project plan) before system/03_shot_merging/'s
real footage and system/06_video_editing/joining/'s real assembly exist.
Once those do, this script stops being needed for anything but quick QA
of a new narration/caption pair.

Renders data/<slug>/narration.mp3 over a solid color background sized to
the target canvas, with data/<slug>/captions.ass burned in (built fresh
from narration_timestamps.json if it isn't already there). Output:
data/<slug>/<slug>_preview.mp4 - named _preview, not _master, so it's never
confused with a real composed video later.

Requires: ffmpeg/ffprobe.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # system/06_video_editing/ -> system/ -> project root

# caption_build.py lives in the captions/ sub-folder, not next to this file.
sys.path.insert(0, str(ROOT / "system" / "06_video_editing" / "captions"))
from caption_build import build_captions_ass  # noqa: E402

DATA_DIR = ROOT / "data"

DEFAULT_WIDTH = 1080
DEFAULT_HEIGHT = 1920
DEFAULT_BACKGROUND = "0x1a1a2e"  # a dark navy, easier on the eyes than flat black for a QA preview


def narration_duration(slug_dir: Path) -> float:
    timestamps_path = slug_dir / "narration_timestamps.json"
    if timestamps_path.exists():
        return json.loads(timestamps_path.read_text())["duration"]
    # Fall back to probing the audio directly if timestamps were removed but the mp3 wasn't.
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(slug_dir / "narration.mp3")],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def compose(slug_dir: Path, width: int, height: int, background: str) -> Path:
    narration_path = slug_dir / "narration.mp3"
    if not narration_path.exists():
        sys.exit(f"No {narration_path} - run system/05_voice/tts_generate.py first.")

    captions_path = slug_dir / "captions.ass"
    if not captions_path.exists():
        print("No captions.ass yet, building it from narration_timestamps.json...")
        captions_path = build_captions_ass(slug_dir, width, height)

    duration = narration_duration(slug_dir)
    out_path = slug_dir / f"{slug_dir.name}_preview.mp4"

    # ass= needs a path ffmpeg's filter parser won't choke on if it contains
    # a colon (e.g. a Windows drive letter) - escaping isn't a concern on
    # this Linux setup, but the raw path itself must still be relative to
    # ffmpeg's own working directory, hence passing it as a plain string.
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"color=c={background}:s={width}x{height}:d={duration}:r=30",
            "-i", str(narration_path),
            "-vf", f"ass={captions_path}",
            "-c:v", "libx264", "-crf", "18", "-preset", "medium",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(out_path),
            "-loglevel", "error",
        ],
        check=True,
    )
    return out_path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ directory to work on (needs narration.mp3)")
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT)
    parser.add_argument("--background", default=DEFAULT_BACKGROUND, help="ffmpeg color spec, e.g. black or 0x1a1a2e")
    args = parser.parse_args()

    slug_dir = DATA_DIR / args.slug
    if not slug_dir.exists():
        sys.exit(f"No such directory: {slug_dir}")

    out_path = compose(slug_dir, args.width, args.height, args.background)
    print(f"Done -> {out_path}")


if __name__ == "__main__":
    main()
