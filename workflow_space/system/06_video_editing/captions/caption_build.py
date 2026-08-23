"""Word-timed ASS caption builder, adapted from video_astrellee_generator's
scripts/hook_overlay.py.

The sister project burns in one static hook string with a few manually
highlighted phrases. This project has no static string - it has
narration_timestamps.json's word-by-word timing from ElevenLabs - so the
adaptation is structural: instead of one Dialogue event for a fixed hook
with a couple of gold phrases, this groups words into small on-screen
chunks (a few words at a time, so captions stay readable) and emits one
Dialogue event PER WORD within each chunk, covering that word's own
[start, next_word_start) window, with that word in gold and the rest of
the chunk in white - a moving "currently spoken word" highlight, timed
directly off the TTS alignment rather than anything hand-authored.

Font/escaping/timestamp-formatting constants and helpers are copied from
hook_overlay.py as-is (same styling conventions, same libass build on this
machine so the same emoji caveat would apply if narration ever included
emoji - it currently can't, since ElevenLabs speaks plain script text).

Import-only, like hook_overlay.py - system/06_video_editing/joining/ (once
built) is meant to call build_captions_ass(). Also runnable directly for
standalone testing before that exists:
    python3 system/06_video_editing/captions/caption_build.py <slug> [--width 1080 --height 1920]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent  # captions/ -> 06_video_editing/ -> system/ -> project root
DATA_DIR = ROOT / "data"

FONT_NAME = "Liberation Sans"
BASE_COLOR = "&HFFFFFF&"       # white, ASS BGR
HIGHLIGHT_COLOR = "&H00D7FF&"  # gold - same value hook_overlay.py uses

# On-screen grouping: how many words share one caption chunk, and how long
# a silent gap between two words has to be before it forces a new chunk
# anyway (a real pause/beat-boundary reads better as a fresh chunk than as
# a stale one lingering on screen).
WORDS_PER_CHUNK = 4
CHUNK_BREAK_GAP_SECONDS = 0.6


def ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def format_ass_timestamp(seconds: float) -> str:
    cs = round(seconds * 100)
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def probe_video(video_path: Path) -> tuple[int, int, float]:
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "format=duration:stream=width,height",
            "-of", "json", str(video_path),
        ],
        capture_output=True, text=True, check=True,
    ).stdout
    info = json.loads(out)
    stream = info["streams"][0]
    return int(stream["width"]), int(stream["height"]), float(info["format"]["duration"])


def group_into_chunks(words: list[dict]) -> list[list[dict]]:
    chunks: list[list[dict]] = []
    current: list[dict] = []
    for word in words:
        if current:
            gap = word["start"] - current[-1]["end"]
            if len(current) >= WORDS_PER_CHUNK or gap >= CHUNK_BREAK_GAP_SECONDS:
                chunks.append(current)
                current = []
        current.append(word)
    if current:
        chunks.append(current)
    return chunks


def build_chunk_events(chunk: list[dict], chunk_end: float, style_name: str) -> list[str]:
    """One Dialogue line per word in the chunk, covering that word's own
    span through the start of the next word (or, for the chunk's last
    word, through chunk_end - the next chunk's start, or the narration's
    total duration for the very last chunk) - keeps the highlight moving
    continuously with no black gaps between words."""
    events = []
    for i, word in enumerate(chunk):
        start = word["start"]
        end = chunk[i + 1]["start"] if i + 1 < len(chunk) else chunk_end
        parts = []
        for j, w in enumerate(chunk):
            color = HIGHLIGHT_COLOR if j == i else BASE_COLOR
            parts.append(r"{\c" + color + "}" + ass_escape(w["text"]))
        text = " ".join(parts)  # every word sets its own color, so no leading reset code is needed
        events.append(
            f"Dialogue: 0,{format_ass_timestamp(start)},{format_ass_timestamp(end)},{style_name},,0,0,0,,{text}"
        )
    return events


def build_captions_ass_content(
    words: list[dict],
    canvas_w: int,
    canvas_h: int,
    duration: float,
    *,
    bottom_frac: float = 0.72,
    margin_lr_frac: float = 0.08,
    font_scale: float = 1 / 16,
    font_name: str = FONT_NAME,
    style_name: str = "Caption",
) -> str:
    fontsize = max(28, round(canvas_w * font_scale))
    outline = max(2, fontsize // 10)
    shadow = 0
    margin_lr = round(canvas_w * margin_lr_frac)
    # Alignment below is 2 (bottom-center) - under libass, MarginV for a
    # bottom-anchored alignment is the gap from the BOTTOM edge upward, not
    # a distance down from the top. bottom_frac is meant as "how far down
    # the canvas the caption sits" (0.72 -> lower third), so it has to be
    # inverted here before it's usable as that margin - passing it through
    # directly (the original bug) pinned captions near the TOP of the frame
    # instead, since a large MarginV pushes the bottom-anchored text further
    # UP from the bottom edge.
    margin_v = round(canvas_h * (1 - bottom_frac))

    chunks = group_into_chunks(words)
    events: list[str] = []
    for i, chunk in enumerate(chunks):
        chunk_end = chunks[i + 1][0]["start"] if i + 1 < len(chunks) else duration
        events.extend(build_chunk_events(chunk, chunk_end, style_name))

    events_block = "\n".join(events)
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {canvas_w}
PlayResY: {canvas_h}
WrapStyle: 1
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: {style_name},{font_name},{fontsize},{BASE_COLOR},{BASE_COLOR},&H000000&,&H000000&,-1,0,0,0,100,100,0,0,1,{outline},{shadow},2,{margin_lr},{margin_lr},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
{events_block}
"""


def build_captions_ass(slug_dir: Path, canvas_w: int, canvas_h: int, ass_path: Path | None = None) -> Path:
    """Reads data/<slug>/narration_timestamps.json and writes captions.ass
    (or ass_path, if given) into the same directory. Returns the path written."""
    timestamps = json.loads((slug_dir / "narration_timestamps.json").read_text())
    content = build_captions_ass_content(timestamps["words"], canvas_w, canvas_h, timestamps["duration"])
    out_path = ass_path or (slug_dir / "captions.ass")
    out_path.write_text(content, encoding="utf-8")
    return out_path


def burn_captions(src_video: Path, ass_path: Path, out_path: Path) -> None:
    """Burns ass_path onto src_video via ffmpeg/libass - the actual last
    step of system/06_video_editing/, called by ../compose_final.py once
    joining/merging/effects have all already run (captions have to sit on
    top of everything else, see captions.md's "Why captions burn in
    last"). Re-encodes video (captions can't be stream-copied in), copies
    audio through unchanged."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(src_video),
            "-vf", f"ass={ass_path}",
            "-c:v", "libx264", "-crf", "18", "-preset", "medium",
            "-c:a", "copy",
            str(out_path), "-loglevel", "error",
        ],
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ directory to work on (needs narration_timestamps.json)")
    parser.add_argument("--part", type=int, default=0, help="work on data/<slug>/parts/part_N/ instead of the movie's flat folder")
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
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

    timestamps_path = slug_dir / "narration_timestamps.json"
    if not timestamps_path.exists():
        sys.exit(f"No {timestamps_path} - run system/05_voice/tts_generate.py {label} first.")

    out_path = build_captions_ass(slug_dir, args.width, args.height)
    print(f"Done -> {out_path}")


if __name__ == "__main__":
    main()
