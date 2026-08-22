#!/usr/bin/env python3
"""
Approved master narration -> multi-part series, the second half of stage 2
(system/02_script/). See script.md in this same folder for the full
master-then-parts flow. Only ever runs against an approved master
script.md - splitting narration that might still change would mean
re-doing this (and everything after it) once it does.

Usage:
    python3 system/02_script/split_into_parts.py <slug>
        Fills part_split_prompt.md (right here in this folder) with every
        master beat and either calls a configured LLM API directly, or (the
        default, no key needed) saves the filled prompt to
        data/<slug>/parts/split_prompt.md for you to paste into Claude Code
        (or any LLM) - save its reply to data/<slug>/parts/split_response.md,
        then re-run with --apply.

    python3 system/02_script/split_into_parts.py <slug> --apply
        Reads data/<slug>/parts/split_response.md (already saved by hand)
        and does the actual splitting - writes
        data/<slug>/parts/part_N/script.md for each part plus
        data/<slug>/parts/parts_plan.json (which master beat range became
        which part, and why - kept visible, same ledger habit as
        shots_usage.json/transcript_source.json).

Splits are at natural story/act breaks, not fixed or equal length - see
part_split_prompt.md's rules. Every part after the first opens with 1-2
recap beats whose `grounding:` is an exact copy of an earlier part's own
beat's grounding quote - system/03_shots/ --part N later re-matches and
re-cuts that same real moment fresh into this part's own footage, so a
recap beat needs no new plumbing beyond the normal per-beat matching
already built there.

Each part gets its own script.md/script_status.json - approve it
independently (python3 system/02_script/script_generate.py <slug> --part N
--approve) before its footage gets cut, same hard gate as the master.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # system/02_script/ -> system/ -> project root
DATA_DIR = ROOT / "data"
PROMPT_TEMPLATE_PATH = Path(__file__).resolve().parent / "part_split_prompt.md"

sys.path.insert(0, str(ROOT / "system" / "shared"))
from credentials import get_secret, load_dotenv  # noqa: E402

# script_generate.py already has the parser, LLM-calling plumbing, and
# credential lookup this stage reuses rather than duplicating.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_generate import (  # noqa: E402
    Beat, ScriptParseError, parse_script, generate_via_api, LLM_CONFIG_PATH,
)

LEADING_COMMENT_RE = re.compile(r"\A\s*<!--.*?-->\s*", re.DOTALL)
PART_HEADER_RE = re.compile(
    r"^##\s*Part\s+(\d+):\s*(.*?)\s*\n\(master beats\s+(\d+)\s*-\s*(\d+)\)\s*\n",
    re.MULTILINE,
)


class SplitParseError(Exception):
    pass


def format_beat_lines(beats: list[Beat]) -> str:
    lines = []
    for b in beats:
        grounding_note = f' (grounding: "{b.grounding}")' if b.grounding else " (no grounding quote)"
        lines.append(f'Beat {b.number}: "{b.narration}"{grounding_note}')
    return "\n".join(lines)


def render_prompt(beats: list[Beat]) -> str:
    template = PROMPT_TEMPLATE_PATH.read_text(encoding="utf-8")
    template = LEADING_COMMENT_RE.sub("", template, count=1)
    return template.replace("{{BEAT_LINES}}", format_beat_lines(beats))


def require_approved_master(slug_dir: Path) -> list[Beat]:
    status_path = slug_dir / "script_status.json"
    status = json.loads(status_path.read_text()) if status_path.exists() else {}
    if status.get("status") != "approved":
        sys.exit(
            f"The master script.md isn't approved yet - splitting narration that might still\n"
            f"change means redoing this (and everything after it) once it does. Approve it first:\n"
            f"  python3 system/02_script/script_generate.py {slug_dir.name} --approve"
        )
    script_path = slug_dir / "script.md"
    if not script_path.exists():
        sys.exit(f"No script.md in {slug_dir} - run system/02_script/script_generate.py {slug_dir.name} first.")
    try:
        return parse_script(script_path.read_text(encoding="utf-8"))
    except ScriptParseError as e:
        sys.exit(f"Master script.md doesn't parse: {e}")


def split_response(raw: str) -> list[dict]:
    """Parses the LLM's "## Part N: Title\\n(master beats X-Y)\\n## Beat
    1...\\n## Beat 2..." shape into a list of
    {"number", "title", "master_range": (start, end), "beats": [Beat, ...],
    "raw_beats_text": "..."} dicts, one per part. Reuses parse_script() on
    each part's own beat-block slice rather than re-implementing beat
    parsing - the shape is identical, just scoped to one part at a time."""
    matches = list(PART_HEADER_RE.finditer(raw))
    if not matches:
        raise SplitParseError(
            "No '## Part N: Title\\n(master beats X-Y)' headers found. The response must follow "
            "the exact format in part_split_prompt.md's Output format section."
        )
    parts = []
    for i, match in enumerate(matches):
        number, title, start, end = match.groups()
        beats_text = raw[match.end():matches[i + 1].start() if i + 1 < len(matches) else len(raw)]
        try:
            beats = parse_script(beats_text)
        except ScriptParseError as e:
            raise SplitParseError(f"Part {number} ({title}): {e}") from e
        parts.append({
            "number": int(number),
            "title": title.strip(),
            "master_range": [int(start), int(end)],
            "beats": beats,
            "raw_beats_text": beats_text.strip() + "\n",
        })
    return parts


def write_parts(slug_dir: Path, parts: list[dict]) -> None:
    parts_dir = slug_dir / "parts"
    plan = {"parts": []}
    for part in parts:
        part_dir = parts_dir / f"part_{part['number']}"
        part_dir.mkdir(parents=True, exist_ok=True)
        (part_dir / "script.md").write_text(part["raw_beats_text"], encoding="utf-8")
        plan["parts"].append({
            "number": part["number"],
            "title": part["title"],
            "master_beat_range": part["master_range"],
            "beat_count": len(part["beats"]),
        })
        print(f"Part {part['number']} ({part['title']}): {len(part['beats'])} beat(s) "
              f"[master beats {part['master_range'][0]}-{part['master_range'][1]}] "
              f"-> {part_dir / 'script.md'}")
    (parts_dir / "parts_plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    print(f"\nDone -> {parts_dir / 'parts_plan.json'} ({len(parts)} part(s))")
    print("Review each part's script.md, then approve them one at a time before cutting shots:")
    print(f"  python3 system/02_script/script_generate.py {slug_dir.name} --part N --validate")
    print(f"  python3 system/02_script/script_generate.py {slug_dir.name} --part N --approve")


def cmd_apply(slug_dir: Path) -> None:
    require_approved_master(slug_dir)  # re-check even on --apply, in case the master changed since
    response_path = slug_dir / "parts" / "split_response.md"
    if not response_path.exists():
        sys.exit(f"No {response_path} yet - paste the LLM's reply there first (see --help).")
    parts_dir = slug_dir / "parts"
    if any((parts_dir).glob("part_*")):
        sys.exit(f"{parts_dir} already has part_* folders - delete them first to re-run this.")
    try:
        parts = split_response(response_path.read_text(encoding="utf-8"))
    except SplitParseError as e:
        sys.exit(f"split_response.md doesn't match the required shape: {e}")
    write_parts(slug_dir, parts)


def cmd_generate(slug_dir: Path) -> None:
    beats = require_approved_master(slug_dir)
    parts_dir = slug_dir / "parts"
    if any(parts_dir.glob("part_*")):
        sys.exit(f"{parts_dir} already has part_* folders - delete them first to re-run this.")

    prompt = render_prompt(beats)
    api_key = get_secret("LLM_API_KEY", LLM_CONFIG_PATH)
    parts_dir.mkdir(parents=True, exist_ok=True)

    if api_key:
        file_config = json.loads(LLM_CONFIG_PATH.read_text()) if LLM_CONFIG_PATH.exists() else {}
        config = {
            "api_key": api_key,
            "provider": os.environ.get("LLM_PROVIDER") or file_config.get("provider", "anthropic"),
            "model": file_config.get("model"),
        }
        print(f"Calling {config['provider']} API...")
        raw = generate_via_api(prompt, config)
        try:
            parts = split_response(raw)
        except SplitParseError as e:
            raw_path = parts_dir / "split_raw_response.txt"
            raw_path.write_text(raw, encoding="utf-8")
            sys.exit(f"Model response didn't parse: {e}\nSaved the raw response to {raw_path} for inspection.")
        write_parts(slug_dir, parts)
    else:
        prompt_path = parts_dir / "split_prompt.md"
        prompt_path.write_text(prompt, encoding="utf-8")
        print(f"No LLM API key configured (LLM_API_KEY in .env, or {LLM_CONFIG_PATH}).")
        print(f"Filled prompt saved to {prompt_path} - paste it into Claude Code (or any LLM),")
        print(f"then save the reply as {parts_dir / 'split_response.md'} and re-run with --apply.")


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ directory to work on (needs an approved master script.md)")
    parser.add_argument("--apply", action="store_true", help="process an already hand-pasted parts/split_response.md")
    args = parser.parse_args()

    slug_dir = DATA_DIR / args.slug
    if not slug_dir.exists():
        sys.exit(f"No such directory: {slug_dir}")

    if args.apply:
        cmd_apply(slug_dir)
    else:
        cmd_generate(slug_dir)


if __name__ == "__main__":
    main()
