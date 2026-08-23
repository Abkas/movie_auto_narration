#!/usr/bin/env python3
"""
Narration + transcript -> matched, cut clips, stage 3 of the recap
pipeline (system/03_shots/). See shots.md in this same folder for the full
design and reasoning - in particular, why this now matches against an
already-approved narration script, the reverse of what an earlier version
of this stage did: in the current pipeline order, the narration gets
written and approved first (system/02_script/), one beat per real story
moment, each grounded in a transcript quote - this stage's job is to match
each beat back to the real transcript and cut a clip for it, in beat
order, so the shot sequence always matches the narration that was already
decided on, not the other way around.

Usage:
    python3 system/03_shots/shots.py <slug> --list
        Prints every transcript line with its index and timestamp - useful
        for spot-checking or manually overriding a match.

    python3 system/03_shots/shots.py <slug> --suggest
        Reads the approved (or draft) data/<slug>/script.md, matches each
        beat's `grounding:` quote against the full transcript (via an LLM
        if configured, otherwise leaves blank placeholders for you to fill
        by hand using --list), and writes data/<slug>/beat_shots.txt - one
        line per beat, in beat order, pre-filled with the suggested
        transcript index. Review and correct it by hand before cutting.

    python3 system/03_shots/shots.py <slug> --file <path-to-movie>
        Reads data/<slug>/beat_shots.txt (one transcript line index per
        beat, in beat order, optionally `index:seconds` to override the
        clip length for that one, e.g. `12:5.0`) and cuts one clip per
        beat. Requires script.md to be approved first (same hard-gate
        posture as the voice stage - real footage shouldn't get cut
        against narration that might still change). If --file is omitted,
        looks for a single video file in raw_footage_library/<slug>/, same
        convention as transcript.py (whose find_movie_file() this imports
        directly rather than re-implementing).

For each beat's selected line, cuts a clip directly from the movie file -
no raw/staging copy of the movie gets made, just the small clip itself,
straight from the file you already have. If this part's narration has
already been generated (system/05_voice/ - only needs script.md approved,
can run before this stage, see pipeline.md), each clip is cut to that
beat's REAL spoken duration, pulling in whatever the movie shows next
rather than just the matched line's own (usually much shorter) span - this
is what keeps system/06_video_editing/joining/ from having to
freeze-frame a too-short clip to fill the beat. Otherwise it falls back to
that line's own spoken duration plus a little lead-in/lead-out padding.
Either way, override per-beat with the `index:seconds` syntax in
beat_shots.txt.

Saves, in beat order (order matters - system/04_shot_merging/ assembles
these in the order they're listed here, which is the narration's own
order):
  - data/<slug>/shots/shot_NNN.mp4
  - data/<slug>/shots_spec.json - per-shot: which beat, which transcript
    line, exact clip window, source file
  - data/<slug>/shots_usage.json - running seconds cut from each source
    movie file, the copyright-risk-visibility ledger (see project
    README's "A note on footage sourcing")

Requires: ffmpeg/ffprobe. No Python package beyond the standard library
(the LLM call in --suggest reuses system/02_script/script_generate.py's
optional anthropic/openai imports, same lazy-only-if-configured pattern).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # system/03_shots/ -> system/ -> project root
DATA_DIR = ROOT / "data"
PROMPT_TEMPLATE_PATH = Path(__file__).resolve().parent / "shot_matching_prompt.md"

# transcript.py's find_movie_file()/VIDEO_EXTENSIONS live in a sibling
# stage folder, not next to this file - added to sys.path here, before
# importing it, so real, tested code gets reused instead of copy-pasted.
sys.path.insert(0, str(ROOT / "system" / "01_scrap_movie" / "transcript"))
from transcript import find_movie_file  # noqa: E402

# script_generate.py (system/02_script/) already has the LLM-calling
# plumbing (generate_via_api, credential lookup) and the script.md parser
# (parse_script/Beat/ScriptParseError) - reused here rather than
# duplicated, same sys.path.insert pattern used throughout this project.
sys.path.insert(0, str(ROOT / "system" / "02_script"))
from script_generate import (  # noqa: E402
    Beat, ScriptParseError, parse_script, format_transcript_lines,
    generate_via_api, get_secret, load_dotenv, LLM_CONFIG_PATH,
)

DEFAULT_PAD_SECONDS = 0.3  # a little breathing room before/after the matched line's own timing
LEADING_COMMENT_RE = re.compile(r"\A\s*<!--.*?-->\s*", re.DOTALL)
JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*\n(.*?)\n```\s*$", re.DOTALL)


def load_transcript(slug_dir: Path) -> list[dict]:
    transcript_path = slug_dir / "transcript.json"
    if not transcript_path.exists():
        sys.exit(
            f"No {transcript_path} - run system/01_scrap_movie/transcript/transcript.py "
            f"{slug_dir.name} first."
        )
    return json.loads(transcript_path.read_text())["lines"]


def load_beats(work_dir: Path, label: str) -> list[Beat]:
    script_path = work_dir / "script.md"
    if not script_path.exists():
        sys.exit(f"No script.md in {work_dir} - run system/02_script/script_generate.py {label} first.")
    try:
        return parse_script(script_path.read_text(encoding="utf-8"))
    except ScriptParseError as e:
        sys.exit(f"script.md doesn't parse: {e}")


def require_approved_script(work_dir: Path, label: str) -> None:
    status_path = work_dir / "script_status.json"
    status = json.loads(status_path.read_text()) if status_path.exists() else {}
    if status.get("status") != "approved":
        sys.exit(
            f"script.md isn't approved yet - real footage shouldn't get cut against narration "
            f"that might still change. Approve it first:\n"
            f"  python3 system/02_script/script_generate.py {label} --approve"
        )


def cmd_list(movie_dir: Path, label: str) -> None:
    lines = load_transcript(movie_dir)
    if not lines:
        print("transcript.json has no lines.")
        return
    for i, line in enumerate(lines):
        print(f"[{i:>4}] {line['start']:>7.1f}s - {line['end']:>7.1f}s  {line['text']}")
    print(f"\n{len(lines)} lines total. Use --suggest to auto-match these against script.md's")
    print(f"beats, or edit beat_shots.txt by hand using these indices (python3 system/03_shots/shots.py {label} --suggest to see where).")


def render_matching_prompt(beats: list[Beat], lines: list[dict]) -> str:
    beat_lines = "\n".join(
        f'Beat {b.number}: "{b.narration}" (grounding: "{b.grounding}")' if b.grounding
        else f'Beat {b.number}: "{b.narration}" (no grounding quote - skip this beat)'
        for b in beats
    )
    template = PROMPT_TEMPLATE_PATH.read_text(encoding="utf-8")
    template = LEADING_COMMENT_RE.sub("", template, count=1)
    return (
        template
        .replace("{{BEAT_LINES}}", beat_lines)
        .replace("{{TRANSCRIPT_LINES}}", format_transcript_lines(lines))
    )


def parse_match_response(raw: str, beats: list[Beat]) -> dict[int, tuple[int, float | None]]:
    """Parses the LLM's {"1": {"transcript_index": 3, "seconds": 6.5}, ...}
    response into {beat_number: (transcript_index, seconds_or_None)},
    tolerating a markdown code fence around the JSON (models add these
    even when told not to)."""
    text = raw.strip()
    fence = JSON_FENCE_RE.match(text)
    if fence:
        text = fence.group(1)
    data = json.loads(text)
    matches = {}
    valid_numbers = {b.number for b in beats}
    for key, value in data.items():
        beat_number = int(key)
        if beat_number not in valid_numbers or "transcript_index" not in value:
            continue
        matches[beat_number] = (int(value["transcript_index"]), value.get("seconds"))
    return matches


def cmd_suggest(work_dir: Path, movie_dir: Path, label: str) -> None:
    beats = load_beats(work_dir, label)
    lines = load_transcript(movie_dir)
    grounded = [b for b in beats if b.grounding]

    matches: dict[int, tuple[int, float | None]] = {}
    if grounded:
        api_key = get_secret("LLM_API_KEY", LLM_CONFIG_PATH)
        if api_key:
            file_config = json.loads(LLM_CONFIG_PATH.read_text()) if LLM_CONFIG_PATH.exists() else {}
            config = {
                "api_key": api_key,
                "provider": os.environ.get("LLM_PROVIDER") or file_config.get("provider", "anthropic"),
                "model": file_config.get("model"),
            }
            prompt = render_matching_prompt(beats, lines)
            print(f"Calling {config['provider']} API to match {len(grounded)} grounded beat(s)...")
            raw = generate_via_api(prompt, config)
            try:
                matches = parse_match_response(raw, beats)
            except (ValueError, KeyError, AttributeError) as e:
                raw_path = work_dir / "shot_matching_raw_response.txt"
                raw_path.write_text(raw, encoding="utf-8")
                print(f"Note: couldn't parse the model's match response ({e}) - saved it to {raw_path}.")
                print("Falling back to blank placeholders for every beat - fill beat_shots.txt by hand.")
        else:
            print(f"No LLM API key configured (LLM_API_KEY in .env, or {LLM_CONFIG_PATH}).")
            print("Writing blank placeholders - fill beat_shots.txt by hand using --list's output.")

    lines_out = []
    for b in beats:
        preview = b.narration[:70] + ("..." if len(b.narration) > 70 else "")
        lines_out.append(f'# Beat {b.number}: "{preview}"')
        if b.number in matches:
            index, seconds = matches[b.number]
            if 0 <= index < len(lines):
                text_preview = lines[index]["text"][:50] + ("..." if len(lines[index]["text"]) > 50 else "")
                entry = f"{index}:{seconds}" if seconds else str(index)
                lines_out.append(f'{entry}   # matched: "{text_preview}"')
            else:
                lines_out.append(f"# TODO: model suggested out-of-range index {index} for beat {b.number} - pick one by hand")
        elif not b.grounding:
            lines_out.append(f"# (no grounding quote on this beat - add one to script.md, or pick a transcript index by hand)")
        else:
            lines_out.append(f"# TODO: pick a transcript index for beat {b.number} (run --list to review)")
        lines_out.append("")

    beat_shots_path = work_dir / "beat_shots.txt"
    beat_shots_path.write_text("\n".join(lines_out).rstrip() + "\n", encoding="utf-8")
    print(f"Done -> {beat_shots_path} ({len(beats)} beat(s), {len(matches)} auto-matched)")
    print("Review it - fix any TODOs and double-check the matches - then cut with:")
    print(f"  python3 system/03_shots/shots.py {label} --file <movie>")


def parse_selection_line(raw: str, line_count: int) -> tuple[int, float | None] | None:
    # Strip a trailing inline comment (e.g. "12  # matched: ..."), not just
    # a whole-line one - there's no reason `#` notes shouldn't be allowed
    # to explain a match, right next to the index itself.
    raw = raw.split("#", 1)[0].strip()
    if not raw:
        return None
    if ":" in raw:
        idx_str, seconds_str = raw.split(":", 1)
        index, override_seconds = int(idx_str), float(seconds_str)
    else:
        index, override_seconds = int(raw), None
    if not (0 <= index < line_count):
        sys.exit(f"beat_shots.txt: index {index} is out of range (transcript has {line_count} lines).")
    return index, override_seconds


def load_beat_selections(work_dir: Path, beats: list[Beat], line_count: int) -> list[tuple[int, float | None]]:
    beat_shots_path = work_dir / "beat_shots.txt"
    if not beat_shots_path.exists():
        sys.exit(
            f"No {beat_shots_path} yet. Run --suggest first to get LLM-matched (or blank) "
            f"placeholders, one per beat, then review/fill them in."
        )
    selections = []
    for raw in beat_shots_path.read_text().splitlines():
        parsed = parse_selection_line(raw, line_count)
        if parsed:
            selections.append(parsed)
    if len(selections) != len(beats):
        sys.exit(
            f"{beat_shots_path} has {len(selections)} selected line(s) but script.md has "
            f"{len(beats)} beat(s) - expected exactly one transcript index per beat, in beat "
            f"order. Fill in any '# TODO' placeholders (run --suggest again, or --list to review)."
        )
    return selections


def load_beat_target_durations(work_dir: Path) -> dict[int, float]:
    # If this part's narration has already been generated (system/05_voice/ -
    # only needs script.md approval, not shots, so it's fine for it to run
    # first, see pipeline.md), narration_timestamps.json has each beat's REAL
    # spoken duration. Cutting each clip to that length up front means
    # joining.py rarely has to freeze-extend a too-short clip to fill a
    # beat's narration window - it can just pull real, continuing footage
    # instead of a frozen last frame. Returns {} if voice hasn't run yet for
    # this part, in which case cmd_cut falls back to the old line-padded
    # window and joining.py's freeze-extend remains the safety net.
    timestamps_path = work_dir / "narration_timestamps.json"
    if not timestamps_path.exists():
        return {}
    data = json.loads(timestamps_path.read_text())
    return {b["number"]: b["end"] - b["start"] for b in data.get("beats", [])}


def movie_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def compute_clip_window(
    line: dict, override_seconds: float | None, total_duration: float, target_duration: float | None = None,
) -> tuple[float, float]:
    start = max(0.0, line["start"] - DEFAULT_PAD_SECONDS)
    if override_seconds is not None:
        # An explicit beat_shots.txt override always wins - a human said so.
        end = start + override_seconds
    elif target_duration is not None:
        # Cut real, continuing footage out to the beat's actual spoken
        # length instead of just the matched line's own (usually much
        # shorter) span - see load_beat_target_durations(). This can run
        # past the matched line into whatever the source movie shows next,
        # same scene or not; that's still real motion, and preferable to
        # joining.py freeze-framing a static image to fill the gap. Never
        # shrink below the line's own natural length, in case the estimate
        # somehow comes in under it.
        natural_end = line["end"] + DEFAULT_PAD_SECONDS
        end = max(natural_end, start + target_duration)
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


def update_usage_ledger(movie_dir: Path, movie_path: Path, seconds_added: float, clips_added: int) -> None:
    # Deliberately keyed at the movie level, not per-part - this is a
    # cumulative, whole-project exposure ledger (see project README's "A
    # note on footage sourcing"), so footage reused across multiple parts
    # (e.g. a recap beat re-cutting an earlier part's moment) should
    # honestly count each time it appears in a released video, not just once.
    usage_path = movie_dir / "shots_usage.json"
    usage = json.loads(usage_path.read_text()) if usage_path.exists() else {"sources": {}}
    key = str(movie_path.resolve())
    entry = usage["sources"].setdefault(key, {"total_seconds": 0.0, "clip_count": 0})
    entry["total_seconds"] += seconds_added
    entry["clip_count"] += clips_added
    usage_path.write_text(json.dumps(usage, indent=2) + "\n")
    print(f"Footage usage from {movie_path.name}: {entry['total_seconds']:.1f}s across {entry['clip_count']} clip(s) total.")


def cmd_cut(work_dir: Path, movie_dir: Path, movie_slug: str, label: str, explicit_path: str) -> None:
    spec_path = work_dir / "shots_spec.json"
    if spec_path.exists():
        sys.exit(f"{spec_path} already exists - delete it (and {work_dir / 'shots'}) first to re-run this.")

    beats = load_beats(work_dir, label)
    require_approved_script(work_dir, label)
    lines = load_transcript(movie_dir)
    selections = load_beat_selections(work_dir, beats, len(lines))
    movie_path = find_movie_file(movie_slug, explicit_path)
    print(f"Movie file: {movie_path}")
    total_duration = movie_duration(movie_path)

    target_durations = load_beat_target_durations(work_dir)
    if target_durations:
        print(f"Found narration_timestamps.json - cutting clips to each beat's real spoken length.")
    else:
        print("No narration_timestamps.json yet (run system/05_voice/ first for duration-matched clips) - "
              "falling back to line-padded clip windows.")

    shots_dir = work_dir / "shots"
    shots_dir.mkdir(exist_ok=True)

    spec_shots = []
    new_seconds = 0.0
    for beat, (index, override_seconds) in zip(beats, selections):
        position = beat.number
        line = lines[index]
        start, end = compute_clip_window(line, override_seconds, total_duration, target_durations.get(beat.number))
        clip_path = shots_dir / f"shot_{position:03d}.mp4"
        cut_clip(movie_path, start, end, clip_path)

        preview = line["text"][:60] + ("..." if len(line["text"]) > 60 else "")
        print(f"Beat {position}: line [{index}] \"{preview}\" -> {clip_path.name} ({end - start:.1f}s)")
        spec_shots.append({
            "position": position,
            "beat": beat.number,
            "transcript_index": index,
            "transcript_line": line,
            "clip_start": start,
            "clip_end": end,
            "clip_file": str(clip_path.relative_to(work_dir)),
        })
        new_seconds += end - start

    spec_path.write_text(json.dumps({"shots": spec_shots}, indent=2) + "\n")
    print(f"Done -> {spec_path} ({len(spec_shots)} shots)")
    update_usage_ledger(movie_dir, movie_path, new_seconds, len(spec_shots))


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ folder to work on (needs transcript.json and an approved script.md)")
    parser.add_argument("--part", type=int, default=0, help="work on data/<slug>/parts/part_N/ instead of the movie's flat folder")
    parser.add_argument("--list", action="store_true", help="print every transcript line with its index, then exit")
    parser.add_argument("--suggest", action="store_true", help="LLM-match script.md's beats against the transcript, write beat_shots.txt")
    parser.add_argument("--file", default="", help="path to the movie file (else looked for in raw_footage_library/<slug>/)")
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

    if args.list:
        cmd_list(movie_dir, label)
    elif args.suggest:
        cmd_suggest(work_dir, movie_dir, label)
    else:
        cmd_cut(work_dir, movie_dir, args.slug, label, args.file)


if __name__ == "__main__":
    main()
