#!/usr/bin/env python3
"""
Approved script -> narrated audio flow, stage 5 of the recap pipeline
(system/05_voice/). See voice.md in this same folder for the full design.

Usage:
    python3 system/05_voice/tts_generate.py <slug>

Requires data/<slug>/script_status.json to say "approved" (see
system/02_script/script_generate.py --approve) - this step costs real ElevenLabs
credits, so it deliberately won't run against an unreviewed draft.

Joins every beat's narration line from script.md into one block of text,
sends it to ElevenLabs' timestamped TTS endpoint in a single call (so the
voice's pacing/emphasis flows naturally across beat boundaries rather than
sounding stitched-together), and saves:

  - data/<slug>/narration.mp3
  - data/<slug>/narration_timestamps.json - word-level timing derived from
    ElevenLabs' character-level alignment, plus a start/end time computed
    per beat (by mapping each word back to the beat it came from via
    character offset). system/06_video_editing/captions/caption_build.py and
    the real compose stage both key off this file - captions for word-synced
    text, compose for where to cut to the next clip.

Needs an ElevenLabs API key - either ELEVENLABS_API_KEY in the project
root's .env file (primary, see system/shared/credentials.py), or the
older ~/.config/movie-narration-generator/elevenlabs.json ({"api_key": "..."},
still supported as a fallback). Get one at https://elevenlabs.io (Profile ->
API Keys). Voice choice and
generation settings (stability, similarity_boost, etc.) live in
voice_profile.json (right here in this folder) instead, since those are
creative settings you'll want to tweak per-project, not a secret - default
is a premade "storyteller" voice, browse alternatives at
https://elevenlabs.io/app/voice-library or via
`curl https://api.elevenlabs.io/v1/voices` (no key needed just to list them).

Requires: ffprobe (for the final duration check - see video_astrellee_generator's
README for install instructions, same system dependency). No Python package
beyond the standard library - this talks to the REST API directly rather
than pulling in the `elevenlabs` SDK, consistent with this project's
minimal-dependencies bias.
"""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # system/05_voice/ -> system/ -> project root

# script_generate.py lives in system/02_script/, status.py in system/shared/
# - neither is next to this file, so both get added to sys.path before import.
sys.path.insert(0, str(ROOT / "system" / "02_script"))
sys.path.insert(0, str(ROOT / "system" / "shared"))
from script_generate import Beat, ScriptParseError, parse_script  # noqa: E402 - import must follow the sys.path.insert above
from status import clear_status, set_status  # noqa: E402
from credentials import get_secret, load_dotenv  # noqa: E402

DATA_DIR = ROOT / "data"
VOICE_PROFILE_PATH = Path(__file__).resolve().parent / "voice_profile.json"
ELEVENLABS_CONFIG_PATH = Path.home() / ".config" / "movie-narration-generator" / "elevenlabs.json"

API_BASE = "https://api.elevenlabs.io/v1"
RETRIES = 3
RETRY_DELAY_SECONDS = 3
BEAT_SEPARATOR = " "  # joins beats' narration into one TTS request; a plain space reads as a natural pause


def load_api_key() -> str:
    api_key = get_secret("ELEVENLABS_API_KEY", ELEVENLABS_CONFIG_PATH)
    if not api_key:
        sys.exit(
            "No ElevenLabs API key found. Set ELEVENLABS_API_KEY in the project root's "
            f".env file, or create {ELEVENLABS_CONFIG_PATH} with "
            '{"api_key": "<your key from elevenlabs.io>"}.'
        )
    return api_key


def load_voice_profile() -> dict:
    return json.loads(VOICE_PROFILE_PATH.read_text())


def require_approved_script(slug_dir: Path, label: str) -> list[Beat]:
    status_path = slug_dir / "script_status.json"
    if not status_path.exists() or json.loads(status_path.read_text()).get("status") != "approved":
        sys.exit(
            f"{label}'s script isn't approved yet. Review {slug_dir / 'script.md'}, "
            f"then run: python3 system/02_script/script_generate.py {label} --approve"
        )
    script_path = slug_dir / "script.md"
    try:
        return parse_script(script_path.read_text(encoding="utf-8"))
    except ScriptParseError as e:
        sys.exit(f"script.md no longer parses ({e}) - was it hand-edited after approval? Re-approve after fixing.")


def build_narration_text(beats: list[Beat]) -> tuple[str, list[tuple[int, int, int]]]:
    """Returns (joined_text, beat_ranges) where beat_ranges is a list of
    (beat_number, char_start, char_end) - char_start/char_end are offsets
    into joined_text covering exactly that beat's narration (not the
    separator after it), used later to map words back to their beat."""
    joined_parts = []
    beat_ranges = []
    offset = 0
    for beat in beats:
        joined_parts.append(beat.narration)
        start = offset
        end = start + len(beat.narration)
        beat_ranges.append((beat.number, start, end))
        offset = end + len(BEAT_SEPARATOR)
        joined_parts.append(BEAT_SEPARATOR)
    joined_text = "".join(joined_parts).rstrip()
    return joined_text, beat_ranges


def call_elevenlabs(text: str, api_key: str, voice: dict) -> dict:
    url = f"{API_BASE}/text-to-speech/{voice['voice_id']}/with-timestamps"
    body = json.dumps({
        "text": text,
        "model_id": voice.get("model_id", "eleven_multilingual_v2"),
        "voice_settings": {
            "stability": voice.get("stability", 0.5),
            "similarity_boost": voice.get("similarity_boost", 0.75),
            "style": voice.get("style", 0.0),
            "use_speaker_boost": voice.get("use_speaker_boost", True),
        },
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "application/json"},
    )
    last_error = None
    for attempt in range(1, RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            # Retrying a bad request (4xx) or a real API error would just fail the same way
            # again - only worth retrying on the server/connection side.
            if e.code < 500:
                sys.exit(f"ElevenLabs returned {e.code}: {detail}")
            last_error = RuntimeError(f"ElevenLabs returned {e.code}: {detail}")
        except (urllib.error.URLError, TimeoutError) as e:
            last_error = e
        if attempt < RETRIES:
            print(f"  TTS call failed (attempt {attempt}/{RETRIES}), retrying...")
            time.sleep(RETRY_DELAY_SECONDS)
    raise last_error


def words_from_alignment(alignment: dict) -> list[dict]:
    """Groups ElevenLabs' character-level alignment into words, splitting on
    whitespace. Each word records its start char index in the original text
    (char_start_index) so build_beats_timing() can map it back to a beat."""
    characters = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]

    words = []
    cur_chars: list[str] = []
    cur_start_time = None
    cur_start_index = None
    for i, ch in enumerate(characters):
        if ch.isspace():
            if cur_chars:
                words.append({
                    "text": "".join(cur_chars),
                    "start": cur_start_time,
                    "end": ends[i - 1],
                    "char_start_index": cur_start_index,
                })
                cur_chars = []
                cur_start_time = None
        else:
            if not cur_chars:
                cur_start_time = starts[i]
                cur_start_index = i
            cur_chars.append(ch)
    if cur_chars:
        words.append({
            "text": "".join(cur_chars),
            "start": cur_start_time,
            "end": ends[-1],
            "char_start_index": cur_start_index,
        })
    return words


def build_beats_timing(words: list[dict], beat_ranges: list[tuple[int, int, int]]) -> list[dict]:
    beats_timing = []
    for number, start_char, end_char in beat_ranges:
        beat_words = [w for w in words if start_char <= w["char_start_index"] < end_char]
        if not beat_words:
            print(f"  Warning: beat {number} has no words in the alignment - narration text may not have matched.")
            continue
        beats_timing.append({
            "number": number,
            "start": beat_words[0]["start"],
            "end": beat_words[-1]["end"],
            "text": " ".join(w["text"] for w in beat_words),
        })
    return beats_timing


def audio_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def process(slug_dir: Path, label: str, force: bool) -> None:
    audio_path = slug_dir / "narration.mp3"
    timestamps_path = slug_dir / "narration_timestamps.json"
    if audio_path.exists() and not force:
        sys.exit(f"{audio_path} already exists. Pass --force to re-generate (costs ElevenLabs credits again).")

    beats = require_approved_script(slug_dir, label)
    joined_text, beat_ranges = build_narration_text(beats)
    print(f"Narrating {len(beats)} beats, {len(joined_text)} characters...")

    api_key = load_api_key()
    voice = load_voice_profile()

    set_status("calling ElevenLabs TTS", slug=label)
    result = call_elevenlabs(joined_text, api_key, voice)

    set_status("saving audio", slug=label)
    audio_path.write_bytes(base64.b64decode(result["audio_base64"]))

    words = words_from_alignment(result["alignment"])
    beats_timing = build_beats_timing(words, beat_ranges)

    duration = audio_duration(audio_path)
    timestamps_path.write_text(json.dumps({
        "duration": duration,
        "words": [{k: v for k, v in w.items() if k != "char_start_index"} for w in words],
        "beats": beats_timing,
    }, indent=2) + "\n")

    print(f"Done -> {audio_path} ({duration:.1f}s), {timestamps_path}")
    if duration > 100:
        print(f"  Note: {duration:.1f}s is on the long side for a recap - "
              "TikTok Creator Rewards wants 1min+ but most platforms favor well under 90s.")


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ directory to work on")
    parser.add_argument("--part", type=int, default=0, help="work on data/<slug>/parts/part_N/ instead of the movie's flat folder")
    parser.add_argument("--force", action="store_true", help="re-generate even if narration.mp3 already exists")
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

    try:
        process(slug_dir, label, force=args.force)
    finally:
        clear_status()


if __name__ == "__main__":
    main()
