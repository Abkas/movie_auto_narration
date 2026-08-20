#!/usr/bin/env python3
"""
Transcript -> selected, cut clips, stage 2 of the recap pipeline
(system/02_shots/). See shots.md in this same folder for the full design
and reasoning - in particular, why this no longer matches against a
script's keywords the way an earlier version of this stage did: in the
current pipeline order, shots get picked *before* any script exists (the
script gets written in system/04_script/ to narrate over whatever shots
get assembled here and in system/03_shot_merging/), so there's nothing script-side
to match against yet.

Usage:
    python3 system/02_shots/shots.py <slug> --list
        Prints every transcript line with its index and timestamp, so you
        can decide what's worth keeping.

    python3 system/02_shots/shots.py <slug> --file <path-to-movie>
        Reads data/<slug>/selected_lines.txt (one transcript line index
        per line, optionally `index:seconds` to override the clip length
        for that one, e.g. `12:5.0`) and cuts one clip per selected line.
        If --file is omitted, looks for a single video file in
        raw_footage_library/<slug>/, same convention as transcript.py
        (whose find_movie_file() this imports directly rather than
        re-implementing).

This is a manual-selection-first design: you review the transcript via
--list, decide what's worth keeping, write those indices into
selected_lines.txt yourself. No automatic "this looks interesting"
heuristic yet - see shots.md's open questions for that.

For each selected line, cuts a clip directly from the movie file - no
raw/staging copy of the movie gets made, just the small clip itself,
straight from the file you already have. Clip length defaults to that
line's own spoken duration plus a little lead-in/lead-out padding; override
per-line with the `index:seconds` syntax in selected_lines.txt.

Saves, in selection order (order matters - system/03_shot_merging/ assembles
these in the order they're listed here):
  - data/<slug>/shots/shot_NNN.mp4
  - data/<slug>/shots_spec.json - per-shot: which transcript line, exact
    clip window, source file
  - data/<slug>/shots_usage.json - running seconds cut from each source
    movie file, the copyright-risk-visibility ledger (see project
    README's "A note on footage sourcing")

Requires: ffmpeg/ffprobe. No Python package beyond the standard library.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # system/02_shots/ -> system/ -> project root
DATA_DIR = ROOT / "data"

# transcript.py's find_movie_file()/VIDEO_EXTENSIONS live in a sibling
# stage folder, not next to this file - added to sys.path here, before
# importing it, so real, tested code gets reused instead of copy-pasted.
sys.path.insert(0, str(ROOT / "system" / "01_scrap_movie" / "transcript"))
from transcript import find_movie_file  # noqa: E402

DEFAULT_PAD_SECONDS = 0.3  # a little breathing room before/after the matched line's own timing


def load_transcript(slug_dir: Path) -> list[dict]:
    transcript_path = slug_dir / "transcript.json"
    if not transcript_path.exists():
        sys.exit(
            f"No {transcript_path} - run system/01_scrap_movie/transcript/transcript.py "
            f"{slug_dir.name} first."
        )
    return json.loads(transcript_path.read_text())["lines"]


def cmd_list(slug_dir: Path) -> None:
    lines = load_transcript(slug_dir)
    if not lines:
        print("transcript.json has no lines.")
        return
    for i, line in enumerate(lines):
        print(f"[{i:>4}] {line['start']:>7.1f}s - {line['end']:>7.1f}s  {line['text']}")
    print(f"\n{len(lines)} lines total. Pick the ones worth keeping, then write their")
    print(f"indices (one per line, optionally `index:seconds` to override length) into:")
    print(f"  data/{slug_dir.name}/selected_lines.txt")


def parse_selection_line(raw: str, line_count: int) -> tuple[int, float | None]:
    raw = raw.strip()
    if not raw or raw.startswith("#"):
        return None
    if ":" in raw:
        idx_str, seconds_str = raw.split(":", 1)
        index, override_seconds = int(idx_str), float(seconds_str)
    else:
        index, override_seconds = int(raw), None
    if not (0 <= index < line_count):
        sys.exit(f"selected_lines.txt: index {index} is out of range (transcript has {line_count} lines).")
    return index, override_seconds


def load_selections(slug_dir: Path, line_count: int) -> list[tuple[int, float | None]]:
    selections_path = slug_dir / "selected_lines.txt"
    if not selections_path.exists():
        sys.exit(
            f"No {selections_path} yet. Run with --list first to review the transcript, "
            f"then write the indices you want to keep into that file (one per line)."
        )
    selections = []
    for raw in selections_path.read_text().splitlines():
        parsed = parse_selection_line(raw, line_count)
        if parsed:
            selections.append(parsed)
    if not selections:
        sys.exit(f"{selections_path} has no selected indices (blank lines/comments don't count).")
    return selections


def movie_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def compute_clip_window(line: dict, override_seconds: float | None, total_duration: float) -> tuple[float, float]:
    start = max(0.0, line["start"] - DEFAULT_PAD_SECONDS)
    if override_seconds is not None:
        end = start + override_seconds
    else:
        end = line["end"] + DEFAULT_PAD_SECONDS
    return start, min(total_duration, end)


def cut_clip(movie_path: Path, start: float, end: float, out_path: Path) -> None:
    # Re-encoded, not stream-copied, so the cut starts exactly at `start`
    # rather than snapping to the nearest keyframe (which -c copy would do,
    # visibly off for a clip this short).
    subprocess.run(
        ["ffmpeg", "-y", "-ss", str(start), "-i", str(movie_path), "-t", str(end - start),
         "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "aac",
         str(out_path), "-loglevel", "error"],
        check=True,
    )


def update_usage_ledger(slug_dir: Path, movie_path: Path, seconds_added: float, clips_added: int) -> None:
    usage_path = slug_dir / "shots_usage.json"
    usage = json.loads(usage_path.read_text()) if usage_path.exists() else {"sources": {}}
    key = str(movie_path.resolve())
    entry = usage["sources"].setdefault(key, {"total_seconds": 0.0, "clip_count": 0})
    entry["total_seconds"] += seconds_added
    entry["clip_count"] += clips_added
    usage_path.write_text(json.dumps(usage, indent=2) + "\n")
    print(f"Footage usage from {movie_path.name}: {entry['total_seconds']:.1f}s across {entry['clip_count']} clip(s) total.")


def cmd_cut(slug_dir: Path, explicit_path: str) -> None:
    spec_path = slug_dir / "shots_spec.json"
    if spec_path.exists():
        sys.exit(f"{spec_path} already exists - delete it (and data/{slug_dir.name}/shots/) first to re-run this.")

    lines = load_transcript(slug_dir)
    selections = load_selections(slug_dir, len(lines))
    movie_path = find_movie_file(slug_dir.name, explicit_path)
    print(f"Movie file: {movie_path}")
    total_duration = movie_duration(movie_path)

    shots_dir = slug_dir / "shots"
    shots_dir.mkdir(exist_ok=True)

    spec_shots = []
    new_seconds = 0.0
    for position, (index, override_seconds) in enumerate(selections, start=1):
        line = lines[index]
        start, end = compute_clip_window(line, override_seconds, total_duration)
        clip_path = shots_dir / f"shot_{position:03d}.mp4"
        cut_clip(movie_path, start, end, clip_path)

        preview = line["text"][:60] + ("..." if len(line["text"]) > 60 else "")
        print(f"Shot {position}: line [{index}] \"{preview}\" -> {clip_path.name} ({end - start:.1f}s)")
        spec_shots.append({
            "position": position,
            "transcript_index": index,
            "transcript_line": line,
            "clip_start": start,
            "clip_end": end,
            "clip_file": str(clip_path.relative_to(slug_dir)),
        })
        new_seconds += end - start

    spec_path.write_text(json.dumps({"shots": spec_shots}, indent=2) + "\n")
    print(f"Done -> {spec_path} ({len(spec_shots)} shots)")
    update_usage_ledger(slug_dir, movie_path, new_seconds, len(spec_shots))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ folder to work on (needs transcript.json)")
    parser.add_argument("--list", action="store_true", help="print every transcript line with its index, then exit")
    parser.add_argument("--file", default="", help="path to the movie file (else looked for in raw_footage_library/<slug>/)")
    args = parser.parse_args()

    slug_dir = DATA_DIR / args.slug
    if not slug_dir.exists():
        sys.exit(f"No such directory: {slug_dir}")

    if args.list:
        cmd_list(slug_dir)
    else:
        cmd_cut(slug_dir, args.file)


if __name__ == "__main__":
    main()
