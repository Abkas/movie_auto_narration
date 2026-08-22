#!/usr/bin/env python3
"""
Merged shot sequence + narration timing -> one timeline where each shot's
on-screen duration actually matches how long its narration beat takes to
say. Stage 1 of system/06_video_editing/'s four sub-stages - see
joining.md in this same folder for the full design, and video_editing.md
for why this runs before merging/effects/captions.

Usage:
    python3 system/06_video_editing/joining/joining.py <slug>

Reads:
  - data/<slug>/shot_merging/merge_spec.json (from system/04_shot_merging/)
    - the ordered shot list, "full" mode only.
  - data/<slug>/narration_timestamps.json (from system/05_voice/) - the
    real per-beat start/end times. Beat count and shot count are already
    guaranteed 1:1 by system/03_shots/'s cut-time check (real footage only
    ever gets cut one clip per approved narration beat, in beat order).

For each shot/beat pair, in order:
  1. Computes that shot's TARGET duration - not just the beat's own
     start/end span, but start[i] through start[i+1] (or the narration's
     total duration, for the last one). This folds the natural pause
     after a beat into the same shot rather than leaving a silent gap in
     the video, and guarantees the retimed shots sum to EXACTLY the
     narration's total duration (a telescoping sum) - essential, since
     merging/ will mux narration.mp3 straight onto this timeline and any
     drift compounds shot over shot.
  2. Compares that target against the shot's actual cut length
     (data/<slug>/shot_merging/cut/shot_NNN.mp4). Per joining.md's
     decision: narration timing drives shot duration, not the other way
     around (speeding up/slowing down speech to fit degrades a voice fast
     outside a narrow range; holding or trimming video is the more
     forgiving side to bend).
       - Needs to run LONGER: extends by freeze-framing the clip's own
         last frame (ffmpeg's tpad, stop_mode=clone) rather than looping
         or slowing down the footage.
       - Needs to run SHORTER: trims from the end.
       - Close enough (within JOIN_TOLERANCE_SECONDS): re-encoded as-is,
         no stretch/trim - re-encoded anyway (not stream-copied) so every
         retimed clip shares identical codec parameters, which the final
         concat step depends on.
  3. Flags (prints a warning, records in joined_spec.json - never blocks)
     any shot/beat pair with an unusually large mismatch - see
     should_flag(). Large mismatches are a sign the shot/beat pairing is
     worth a second look, not something to silently paper over.

Saves:
  - data/<slug>/video_editing/joining/retimed/shot_NNN.mp4
  - data/<slug>/video_editing/joining/joined.mp4 - the concatenated,
    narration-length timeline (video only, no audio - system/06_video_editing/
    merging/ attaches data/<slug>/narration.mp3 as the sole audio track).
  - data/<slug>/video_editing/joining/joined_spec.json - per-shot original/
    target duration, method used, and flagged status.

Requires: ffmpeg/ffprobe. No Python package beyond the standard library.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent  # joining/ -> 06_video_editing/ -> system/ -> project root
DATA_DIR = ROOT / "data"

# A mismatch this small isn't worth stretching/trimming for - re-encoded
# as-is (still re-encoded, for consistent codec params across every clip
# the final concat step will stream-copy together).
JOIN_TOLERANCE_SECONDS = 0.05

# Flag (non-blocking) any shot/beat pair where the target duration would
# more than double the original clip, or would trim it down under this
# floor - either is a sign the shot/beat pairing deserves a human look,
# not something to silently auto-stretch/trim without a trace.
FLAG_STRETCH_RATIO = 2.0
FLAG_MIN_TARGET_SECONDS = 0.5


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def should_flag(target_duration: float, orig_duration: float) -> bool:
    if target_duration < FLAG_MIN_TARGET_SECONDS:
        return True
    if orig_duration > 0 and target_duration / orig_duration > FLAG_STRETCH_RATIO:
        return True
    return False


def retime_clip(src: Path, dest: Path, target_duration: float, orig_duration: float) -> str:
    """Re-encodes src into dest at exactly target_duration - always
    re-encoded (never stream-copied), so every retimed clip shares
    identical codec parameters regardless of which branch it took, which
    the final concat step's stream copy depends on."""
    diff = target_duration - orig_duration
    cmd = ["ffmpeg", "-y", "-i", str(src)]
    if diff > JOIN_TOLERANCE_SECONDS:
        method = "extended"
        cmd += ["-vf", f"tpad=stop_mode=clone:stop_duration={diff:.3f}"]
    elif diff < -JOIN_TOLERANCE_SECONDS:
        method = "trimmed"
    else:
        method = "asis"
    cmd += [
        "-t", f"{target_duration:.3f}", "-an",
        "-c:v", "libx264", "-crf", "18", "-preset", "medium",
        str(dest), "-loglevel", "error",
    ]
    subprocess.run(cmd, check=True)
    return method


def concat_clips(paths: list[Path], out_path: Path) -> None:
    """Stream-copy concat - safe here since retime_clip() always
    re-encodes every input with the same settings, same contract
    system/04_shot_merging/'s merge_shots() relies on."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    list_path = out_path.parent / "_concat_list.txt"
    list_path.write_text("".join(f"file '{p.resolve()}'\n" for p in paths))
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_path),
             "-c", "copy", str(out_path), "-loglevel", "error"],
            check=True,
        )
    finally:
        list_path.unlink()


def load_shots(slug_dir: Path, label: str) -> list[dict]:
    merge_spec_path = slug_dir / "shot_merging" / "merge_spec.json"
    if not merge_spec_path.exists():
        sys.exit(f"No {merge_spec_path} - run system/04_shot_merging/shot_merging.py {label} first.")
    merge_spec = json.loads(merge_spec_path.read_text())
    if merge_spec["mode"] != "full":
        sys.exit(f"{merge_spec_path} isn't in 'full' mode - joining only supports a single merged sequence today.")
    return merge_spec["sequences"][0]["shots"]


def load_narration(slug_dir: Path, label: str) -> tuple[list[dict], float]:
    timestamps_path = slug_dir / "narration_timestamps.json"
    if not timestamps_path.exists():
        sys.exit(f"No {timestamps_path} - run system/05_voice/tts_generate.py {label} first.")
    timestamps = json.loads(timestamps_path.read_text())
    return timestamps["beats"], timestamps["duration"]


def join_shots(slug_dir: Path, label: str = "") -> Path:
    label = label or slug_dir.name
    shots = load_shots(slug_dir, label)
    beats, total_duration = load_narration(slug_dir, label)

    if len(beats) != len(shots):
        sys.exit(
            f"{len(beats)} narration beat(s) but {len(shots)} shot(s) - these should always "
            "match 1:1 (system/03_shots/'s cut-time check should have caught this)."
        )

    stage_dir = slug_dir / "video_editing" / "joining"
    joined_path = stage_dir / "joined.mp4"
    if joined_path.exists():
        sys.exit(f"{joined_path} already exists - delete {stage_dir} first to re-run this.")
    retimed_dir = stage_dir / "retimed"
    retimed_dir.mkdir(parents=True, exist_ok=True)

    retimed_paths = []
    joined_spec_shots = []
    for i, (shot, beat) in enumerate(zip(shots, beats)):
        clip_path = slug_dir / "shot_merging" / "cut" / Path(shot["clip_file"]).name
        if not clip_path.exists():
            sys.exit(f"merge_spec.json references {clip_path}, but it doesn't exist.")
        orig_duration = probe_duration(clip_path)

        window_end = beats[i + 1]["start"] if i + 1 < len(beats) else total_duration
        target_duration = window_end - beat["start"]
        if target_duration <= 0:
            sys.exit(f"Beat {beat['number']} has a non-positive target duration ({target_duration:.3f}s) - narration timestamps look wrong.")

        dest = retimed_dir / f"shot_{shot['position']:03d}.mp4"
        method = retime_clip(clip_path, dest, target_duration, orig_duration)
        flagged = should_flag(target_duration, orig_duration)
        marker = " [!]" if flagged else ""
        print(f"  shot {shot['position']}: {orig_duration:.2f}s -> {target_duration:.2f}s ({method}){marker}")

        retimed_paths.append(dest)
        joined_spec_shots.append({
            "position": shot["position"],
            "beat_number": beat["number"],
            "original_duration": round(orig_duration, 3),
            "target_duration": round(target_duration, 3),
            "method": method,
            "flagged": flagged,
        })

    print(f"Concatenating {len(retimed_paths)} retimed shots into {joined_path}...")
    concat_clips(retimed_paths, joined_path)

    joined_spec_path = stage_dir / "joined_spec.json"
    joined_spec_path.write_text(json.dumps(
        {"file": str(joined_path.relative_to(slug_dir)), "shots": joined_spec_shots}, indent=2,
    ) + "\n")

    flagged_count = sum(1 for s in joined_spec_shots if s["flagged"])
    print(f"Done -> {joined_path}")
    if flagged_count:
        print(f"{flagged_count} shot(s) flagged for a large stretch/trim mismatch - see {joined_spec_path}.")
    return joined_path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ folder to work on (needs shot_merging/merge_spec.json + narration_timestamps.json)")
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

    join_shots(slug_dir, label)


if __name__ == "__main__":
    main()
