#!/usr/bin/env python3
"""
Selected shots -> cut/prepared, then merged into one sequence, stage 4 of
the recap pipeline (system/04_shot_merging/). See shot_merging.md in this
same folder for the full design.

Usage:
    python3 system/04_shot_merging/shot_merging.py <slug>

Reads data/<slug>/shots_spec.json + data/<slug>/shots/*.mp4 (from
system/03_shots/), in beat order, and:

  1. "Cut" - copies each selected shot into this stage's own cut/ folder.
     A passthrough today - no additional trim/prep logic yet - but it
     gives a stable place to do real per-shot preparation later without
     ever touching 03_shots's original output, and makes progress visible
     (you can see exactly which shots have been prepped vs. merged).
  2. "Merge" - concatenates all prepared shots, in shots_spec.json's beat
     order, into one continuous sequence via ffmpeg's concat demuxer (a
     fast stream copy, not a re-encode - safe here since every shot was
     already encoded with the same settings by shots.py).

Only "full" mode is implemented right now - one merged sequence, every
selected shot, in order. Multi-part grouping (splitting shots across
several sequences) is designed in shot_merging.md but deliberately not
built yet - not needed until that decision actually has to be made.

Saves:
  - data/<slug>/shot_merging/cut/shot_NNN.mp4
  - data/<slug>/shot_merging/merged/sequence_1.mp4
  - data/<slug>/shot_merging/merge_spec.json - the ordered list of shots
    (position, beat, transcript line, clip file) that went into that
    sequence. This is the real, ordered footage the already-approved
    narration (system/02_script/) turned into - each shot's `beat` field
    ties it straight back to the beat it was cut for.

Requires: ffmpeg/ffprobe. No Python package beyond the standard library.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # system/04_shot_merging/ -> system/ -> project root
DATA_DIR = ROOT / "data"


def load_shots_spec(slug_dir: Path, label: str) -> list[dict]:
    spec_path = slug_dir / "shots_spec.json"
    if not spec_path.exists():
        sys.exit(f"No {spec_path} - run system/03_shots/shots.py {label} first.")
    shots = json.loads(spec_path.read_text())["shots"]
    if not shots:
        sys.exit(f"{spec_path} has no shots in it.")
    return shots


def cut_shots(slug_dir: Path, shots: list[dict], cut_dir: Path) -> list[Path]:
    """Copies each selected shot into cut_dir, in selection order. Returns
    the new paths, same order as `shots`."""
    cut_dir.mkdir(parents=True, exist_ok=True)
    cut_paths = []
    for shot in shots:
        src = slug_dir / shot["clip_file"]
        if not src.exists():
            sys.exit(f"shots_spec.json references {src}, but it doesn't exist.")
        dest = cut_dir / f"shot_{shot['position']:03d}.mp4"
        shutil.copyfile(src, dest)
        cut_paths.append(dest)
    return cut_paths


def merge_shots(cut_paths: list[Path], out_path: Path) -> None:
    """Concatenates cut_paths, in order, via ffmpeg's concat demuxer -
    a stream copy, not a re-encode, safe here since shots.py encodes
    every clip with the same settings (so concat's contract - matching
    codecs/parameters across inputs - is already satisfied)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    list_path = out_path.parent / f"_concat_list_{out_path.stem}.txt"
    list_path.write_text("".join(f"file '{p.resolve()}'\n" for p in cut_paths))
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_path),
             "-c", "copy", str(out_path), "-loglevel", "error"],
            check=True,
        )
    finally:
        list_path.unlink()


def process(slug_dir: Path, label: str) -> None:
    merge_spec_path = slug_dir / "shot_merging" / "merge_spec.json"
    if merge_spec_path.exists():
        sys.exit(f"{merge_spec_path} already exists - delete {slug_dir / 'shot_merging'} first to re-run this.")

    shots = load_shots_spec(slug_dir, label)
    stage_dir = slug_dir / "shot_merging"

    print(f"Cutting {len(shots)} shots into {stage_dir / 'cut'}...")
    cut_paths = cut_shots(slug_dir, shots, stage_dir / "cut")

    merged_path = stage_dir / "merged" / "sequence_1.mp4"
    print(f"Merging into {merged_path}...")
    merge_shots(cut_paths, merged_path)

    merge_spec = {
        "mode": "full",
        "sequences": [
            {
                "number": 1,
                "file": str(merged_path.relative_to(slug_dir)),
                "shots": [
                    {
                        "position": shot["position"],
                        "beat": shot["beat"],
                        "transcript_line": shot["transcript_line"],
                        "clip_file": shot["clip_file"],
                    }
                    for shot in shots
                ],
            }
        ],
    }
    merge_spec_path.parent.mkdir(parents=True, exist_ok=True)
    merge_spec_path.write_text(json.dumps(merge_spec, indent=2) + "\n")
    print(f"Done -> {merge_spec_path} (1 sequence, {len(shots)} shots)")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ folder to work on (needs shots_spec.json)")
    parser.add_argument("--part", type=int, default=0, help="work on data/<slug>/parts/part_N/ instead of the movie's flat folder")
    args = parser.parse_args()

    movie_dir = DATA_DIR / args.slug
    if not movie_dir.exists():
        sys.exit(f"No such directory: {movie_dir}")

    if args.part:
        work_dir = movie_dir / "parts" / f"part_{args.part}"
        if not work_dir.exists():
            sys.exit(f"No such directory: {work_dir} - run system/02_script/split_into_parts.py {args.slug} first.")
        label = f"{args.slug} --part {args.part}"
    else:
        work_dir = movie_dir
        label = args.slug

    process(work_dir, label)


if __name__ == "__main__":
    main()
