#!/usr/bin/env python3
"""
Synopsis + transcript -> narration script flow, stage 2 of the recap
pipeline (system/02_script/) - see pipeline.md at the project root for the
full current order, and this folder's script.md for this stage's status.

This is narration-first: no shots exist yet when this stage runs. Reads
data/<slug>/synopsis.md (background - who's who, what's at stake) and
data/<slug>/transcript.json (the full timed dialogue, from
system/01_scrap_movie/transcript/) and writes a beat-structured narration
script that decides what story to tell and in what order, to make a good
video people actually want to watch - not a shot-by-shot description of
footage that's already been cut (that was the previous, now-abandoned
order; see pipeline.md's "second pivot" section for why).

This script only ever produces the MASTER, whole-movie narration
(data/<slug>/script.md) - covering every turn worth telling, not
compressed to fit one short video. It's planning-only: once approved, run
split_into_parts.py (this same folder) to slice it into
data/<slug>/parts/part_N/script.md, each of which becomes its own
independently shot/voiced/rendered video. This file's --validate/--approve
also work against a part's script.md directly via --part N, reusing the
exact same shape/gate logic.

Each beat is grounded in a real transcript moment via its `grounding:`
field (a short quote copied from the transcript) - this is what lets
system/03_shots/ later match narration back to real footage without a
human having to eyeball the whole transcript by hand.

Usage:
    python3 system/02_script/script_generate.py <slug>

Fills script_generation_prompt.md (right here in this folder) with the
synopsis plus the full transcript, and produces data/<slug>/script.md -
the master, beat-structured, whole-movie narration script. See the prompt
file's "Output format" section for the exact shape everything downstream
(split_into_parts.py, system/03_shots/, the voice stage, captions) expects.

Two ways this actually calls an LLM:

  1. If ~/.config/movie-narration-generator/llm.json has an API key, calls
     that provider directly (anthropic or openai) and writes script.md itself.
  2. Otherwise (no key configured - the default, since you're likely already
     talking to an LLM in Claude Code when you run this): prints the filled
     prompt and saves it to data/<slug>/script_prompt.md. Paste that into
     Claude Code (or any LLM), save its reply as data/<slug>/script.md
     yourself, then run this script again with --validate to check the
     shape came out right.

Either way, script.md is meant to be READ and edited by hand before you
approve it - Wikipedia synopses and LLM drafts both need a human pass for
tone/pacing. Nothing downstream runs until you explicitly approve:

    python3 system/02_script/script_generate.py <slug> --approve

which just flips data/<slug>/script_status.json to "approved". Re-running
generation after an approval is still fine (it asks before overwriting).

Note: there's no shot sequence to validate against at this stage anymore -
that check (does the real footage match the approved narration 1:1) now
lives in system/03_shots/shots.py, run after this stage's script is
approved, not here.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # system/02_script/ -> system/ -> project root
DATA_DIR = ROOT / "data"
PROMPT_TEMPLATE_PATH = Path(__file__).resolve().parent / "script_generation_prompt.md"
STYLES_DIR = Path(__file__).resolve().parent / "styles"
DEFAULT_STYLE = "cold_open_rewind"
LLM_CONFIG_PATH = Path.home() / ".config" / "movie-narration-generator" / "llm.json"

# credentials.py lives in system/shared/, not next to this file - same
# sys.path.insert pattern used throughout this project.
sys.path.insert(0, str(ROOT / "system" / "shared"))
from credentials import get_secret, load_dotenv  # noqa: E402 - import must follow the sys.path.insert above

MIN_BEATS, MAX_BEATS = 6, 20
MIN_WORDS, MAX_WORDS = 80, 320  # generous bounds around the prompt's 120-220 target - a warning, not a hard fail

# duration_hint's capture is deliberately line-scoped (`(.*?)\s*\n`, not the
# old `(.*?)\s*(?=\n##\s*Beat|\Z)`) so it can't swallow the optional
# grounding/shot lines that may follow it - with DOTALL on, a non-greedy
# capture that's only bounded by "next Beat header or end of string" would
# keep consuming through them too, since nothing stops it sooner. Bounding
# it to "up to the next newline" fixes that regardless of what comes after.
BEAT_RE = re.compile(
    r"^##\s*Beat\s+(\d+)\s*\n"
    r'narration:\s*"(.*?)"\s*\n'
    r"scene:\s*(.*?)\s*\n"
    r"duration_hint:\s*(.*?)\s*\n"
    r"(?:grounding:\s*(.*?)\s*\n)?"
    r"(?:shot:\s*(\d+)\s*\n)?"
    r"(?=\s*(?:\n##\s*Beat|\Z))",
    re.MULTILINE | re.DOTALL,
)


class ScriptParseError(Exception):
    pass


@dataclass
class Beat:
    number: int
    narration: str
    scene: str
    duration_hint: str
    grounding: str  # short quote copied from transcript.json, anchoring this beat to a real moment - what system/03_shots/ matches against to find footage. Was `keywords:` (comma-separated, unused) under the old script-first order; same field, revived for its original job.
    shot: int | None  # filled in only after system/03_shots/ has matched and cut real footage for this beat (its shots_spec.json "position") - always None on a freshly generated script.md, since no shot sequence exists yet at this stage


def parse_script(text: str) -> list[Beat]:
    """Parses script.md's `## Beat N / narration: / scene: / duration_hint:
    / grounding: / shot:` shape (see script_generation_prompt.md's Output
    format). `grounding:` and `shot:` are both optional in the regex itself
    - `shot:` in particular is never written by this stage (nothing to
    reference until system/03_shots/ has cut real footage), so this parser
    has to tolerate it being absent. Old script.md files written under the
    previous footage-first order used `keywords:` instead of `grounding:`
    and always had `shot:` filled in - those still parse here too (as
    grounding="", shot=N), they just won't carry forward the old keywords
    text since the field was renamed for its new required role.
    Raises ScriptParseError with a specific reason rather than silently
    returning an empty/partial list - downstream steps depend on this being
    right, so a confusing regex miss should fail loudly here, not surface as
    a mysterious empty video later.
    """
    matches = BEAT_RE.findall(text)
    if not matches:
        raise ScriptParseError(
            "No '## Beat N' sections found. script.md must follow the exact "
            "format in script_generation_prompt.md's Output format section."
        )
    beats = []
    for num_str, narration, scene, duration_hint, grounding_raw, shot_raw in matches:
        narration = " ".join(narration.split())
        if not narration:
            raise ScriptParseError(f"Beat {num_str} has an empty narration line.")
        grounding = " ".join(grounding_raw.split()) if grounding_raw else ""
        # Unlike narration (whose surrounding quotes are required by BEAT_RE
        # itself and never captured), grounding's quotes - shown in the
        # template's example format - are just part of the free-form
        # capture group, so they'd otherwise end up literally embedded in
        # the value ('"quote text"' instead of 'quote text'). Strip one
        # layer here so downstream matching (system/03_shots/) works
        # against the real words, not a quoted string containing them.
        if len(grounding) >= 2 and grounding[0] == grounding[-1] == '"':
            grounding = grounding[1:-1]
        beats.append(Beat(
            number=int(num_str),
            narration=narration,
            scene=" ".join(scene.split()),
            duration_hint=duration_hint.strip(),
            grounding=grounding,
            shot=int(shot_raw) if shot_raw else None,
        ))
    beats.sort(key=lambda b: b.number)
    return beats


def warn_on_missing_grounding(beats: list[Beat]) -> None:
    """A freshly generated script.md should ground every beat in a real
    transcript moment - system/03_shots/ needs that to match footage later.
    A soft warning, not a hard failure: a human editing script.md by hand
    might reasonably drop grounding on a beat that's pure connective
    narration (no specific footage moment), and that's their call to make,
    not this script's to block on."""
    ungrounded = [b.number for b in beats if not b.grounding]
    if ungrounded:
        print(f"  Note: beat(s) {', '.join(map(str, ungrounded))} have no 'grounding:' quote - "
              "system/03_shots/ won't have anything to match them against.")


LEADING_COMMENT_RE = re.compile(r"\A\s*<!--.*?-->\s*", re.DOTALL)


def load_transcript(slug_dir: Path) -> list[dict]:
    """Returns the full list of {text, start, end} lines from
    data/<slug>/transcript.json (system/01_scrap_movie/transcript/) - the
    real timed dialogue this stage understands the movie from and grounds
    narration in."""
    transcript_path = slug_dir / "transcript.json"
    if not transcript_path.exists():
        sys.exit(
            f"No {transcript_path} - run system/01_scrap_movie/transcript/transcript.py "
            f"{slug_dir.name} first."
        )
    return json.loads(transcript_path.read_text())["lines"]


def format_transcript_lines(lines: list[dict]) -> str:
    """Renders the full transcript into the prompt's {{TRANSCRIPT_LINES}}
    block - one line per transcript entry, indexed, so the LLM can both
    understand the movie's actual dialogue and quote specific lines back
    as grounding for the beats it writes."""
    return "\n".join(f'{i}: {line["start"]:.1f}-{line["end"]:.1f}: "{line["text"]}"' for i, line in enumerate(lines))


def load_style(name: str) -> str:
    """Reads system/02_script/styles/<name>.md for the {{STYLE}}
    placeholder - see styles/README.md for what's available and how to add
    one. A style file may carry its own leading "Status:"/doc framing
    (e.g. cold_open_rewind.md's header) - that's fine to hand the LLM
    as-is, it reads as extra context, not noise."""
    style_path = STYLES_DIR / f"{name}.md"
    if not style_path.exists():
        available = ", ".join(sorted(p.stem for p in STYLES_DIR.glob("*.md") if p.stem != "README"))
        sys.exit(f"No such style: {style_path}. Available: {available or '(none found)'}")
    return style_path.read_text(encoding="utf-8").strip()


def render_prompt(title: str, synopsis: str, transcript_lines: list[dict], style: str) -> str:
    """Fills the template's {{MOVIE_TITLE}}/{{SYNOPSIS}}/{{TRANSCRIPT_LINES}}/
    {{STYLE}} placeholders. Strips the template's leading <!-- --> comment
    first - that block is documentation for whoever edits the template
    file, not part of the actual prompt, and (before this fix, in an
    earlier version of this function) its own mentions of the placeholder
    names were getting replaced right along with the real ones.
    """
    template = PROMPT_TEMPLATE_PATH.read_text(encoding="utf-8")
    template = LEADING_COMMENT_RE.sub("", template, count=1)
    return (
        template
        .replace("{{MOVIE_TITLE}}", title)
        .replace("{{SYNOPSIS}}", synopsis.strip())
        .replace("{{TRANSCRIPT_LINES}}", format_transcript_lines(transcript_lines))
        .replace("{{STYLE}}", style)
    )


def title_from_slug(slug_dir: Path) -> str:
    source_path = slug_dir / "synopsis_source.json"
    if source_path.exists():
        source = json.loads(source_path.read_text())
        if source.get("page_title"):
            return source["page_title"]
    # Fall back to de-slugifying, e.g. "the-matrix" -> "The Matrix".
    return slug_dir.name.replace("-", " ").title()


def generate_via_api(prompt: str, config: dict) -> str:
    provider = config.get("provider", "anthropic")
    api_key = config["api_key"]
    if provider == "anthropic":
        import anthropic  # optional dependency - only imported if llm.json is actually configured
        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=config.get("model", "claude-sonnet-5"),
            max_tokens=2000,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(block.text for block in response.content if block.type == "text")
    elif provider == "openai":
        import openai  # optional dependency, same reasoning
        client = openai.OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model=config.get("model", "gpt-4o"),
            messages=[{"role": "user", "content": prompt}],
        )
        return response.choices[0].message.content
    else:
        raise RuntimeError(f"Unknown provider '{provider}' in {LLM_CONFIG_PATH} - expected 'anthropic' or 'openai'.")


def warn_on_pacing(beats: list[Beat], is_master: bool = False) -> None:
    """MIN/MAX_BEATS and MIN/MAX_WORDS were calibrated for a single short
    video - still the right target for one PART's script.md (each part is
    its own short rendered video), but meaningless for the MASTER
    (deliberately the whole movie, however many beats that takes - see
    script_generation_prompt.md). Only prints the beat/word count itself
    for the master, skipping the "check pacing" warnings that would
    otherwise misfire on every single master by design."""
    word_count = sum(len(b.narration.split()) for b in beats)
    print(f"{len(beats)} beats, ~{word_count} words of narration.")
    if is_master:
        return
    if not (MIN_BEATS <= len(beats) <= MAX_BEATS):
        print(f"  Note: beat count is outside the usual {MIN_BEATS}-{MAX_BEATS} range - check pacing.")
    if not (MIN_WORDS <= word_count <= MAX_WORDS):
        print(f"  Note: word count is outside the usual {MIN_WORDS}-{MAX_WORDS} range - "
              "at ~150 wpm spoken that's roughly outside the 45-90s target, check pacing.")


def parse_and_validate(script_path: Path) -> list[Beat]:
    """Shared by --validate and --approve: parse script.md, turning any
    ScriptParseError into a clean sys.exit() instead of a raw traceback -
    this is a normal, expected failure mode (a hand-edited or
    model-generated script not following the required shape), not a bug to
    crash on. Unlike the old footage-first version of this stage, there's
    no shot sequence to check beats against here - that check now lives in
    system/03_shots/shots.py, once real footage actually exists."""
    try:
        beats = parse_script(script_path.read_text(encoding="utf-8"))
    except ScriptParseError as e:
        sys.exit(f"script.md doesn't match the required shape: {e}")
    return beats


def cmd_validate(work_dir: Path, label: str, is_master: bool) -> None:
    script_path = work_dir / "script.md"
    if not script_path.exists():
        sys.exit(f"No script.md in {work_dir} yet.")
    beats = parse_and_validate(script_path)
    warn_on_pacing(beats, is_master=is_master)
    warn_on_missing_grounding(beats)
    print(f"Shape looks good - {len(beats)} beat(s).")
    print(f"Approve with: python3 system/02_script/script_generate.py {label} --approve")


def cmd_approve(work_dir: Path, label: str, is_master: bool) -> None:
    script_path = work_dir / "script.md"
    if not script_path.exists():
        sys.exit(f"No script.md in {work_dir} yet.")
    parse_and_validate(script_path)  # re-validate before approving
    status_path = work_dir / "script_status.json"
    status_path.write_text(json.dumps({"status": "approved", "approved_at": time.strftime("%Y-%m-%dT%H:%M:%S")}, indent=2) + "\n")
    print(f"Approved -> {status_path}")
    if is_master:
        print(f"Ready to split into parts: python3 system/02_script/split_into_parts.py {label}")
    else:
        print("Ready for the next stage (system/03_shots/) to match and cut real footage for each beat.")


def cmd_generate(slug_dir: Path, force: bool, style: str) -> None:
    synopsis_path = slug_dir / "synopsis.md"
    if not synopsis_path.exists():
        sys.exit(f"No synopsis.md in {slug_dir} - run system/01_scrap_movie/movie/synopsis_fetch.py first.")

    transcript_lines = load_transcript(slug_dir)

    script_path = slug_dir / "script.md"
    if script_path.exists() and not force:
        sys.exit(f"{script_path} already exists. Pass --force to overwrite (this clears any approval).")
    if force and (slug_dir / "parts").exists():
        print(f"Note: {slug_dir / 'parts'} already exists from a previous split - regenerating the master")
        print("doesn't touch it, but its parts may now be stale against the new master. Consider")
        print("deleting parts/ and re-running system/02_script/split_into_parts.py once this is approved.")

    title = title_from_slug(slug_dir)
    style_content = load_style(style)
    print(f"Using style: {style}")
    prompt = render_prompt(title, synopsis_path.read_text(encoding="utf-8"), transcript_lines, style_content)

    api_key = get_secret("LLM_API_KEY", LLM_CONFIG_PATH)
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
            beats = parse_script(raw)
        except ScriptParseError as e:
            prompt_path = slug_dir / "script_prompt.md"
            raw_path = slug_dir / "script_raw_response.txt"
            raw_path.write_text(raw, encoding="utf-8")
            prompt_path.write_text(prompt, encoding="utf-8")
            sys.exit(
                f"Model response didn't parse: {e}\n"
                f"Saved the raw response to {raw_path} and the prompt to {prompt_path} for inspection."
            )
        script_path.write_text(raw.strip() + "\n", encoding="utf-8")
        warn_on_pacing(beats, is_master=True)
        warn_on_missing_grounding(beats)
    else:
        prompt_path = slug_dir / "script_prompt.md"
        prompt_path.write_text(prompt, encoding="utf-8")
        print(f"No LLM API key configured (LLM_API_KEY in .env, or {LLM_CONFIG_PATH}).")
        print(f"Filled prompt saved to {prompt_path} - paste it into Claude Code (or any LLM),")
        print(f"then save the reply as {script_path} and re-run with --validate.")
        return

    (slug_dir / "script_status.json").write_text(json.dumps({"status": "draft"}, indent=2) + "\n")
    print(f"Draft saved -> {script_path}")
    print("Read it over and edit by hand, then approve with:")
    print(f"  python3 system/02_script/script_generate.py {slug_dir.name} --approve")


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ directory to work on (from synopsis_fetch.py)")
    parser.add_argument("--force", action="store_true", help="overwrite an existing script.md")
    parser.add_argument("--style", default=DEFAULT_STYLE,
                         help=f"which system/02_script/styles/<name>.md to write in (default: {DEFAULT_STYLE}) - "
                              "only used by generation, not --validate/--approve")
    parser.add_argument("--validate", action="store_true", help="check an existing (e.g. hand-pasted) script.md's shape")
    parser.add_argument("--approve", action="store_true", help="mark script.md approved, unlocking downstream steps")
    parser.add_argument("--part", type=int, default=0,
                         help="validate/approve data/<slug>/parts/part_N/script.md instead of the master "
                              "(only valid with --validate/--approve - generation always produces the master)")
    args = parser.parse_args()

    slug_dir = DATA_DIR / args.slug
    if not slug_dir.exists():
        sys.exit(f"No such directory: {slug_dir}")

    if args.part and not (args.validate or args.approve):
        sys.exit("--part only applies to --validate/--approve - generation always produces the master narration "
                  "(system/02_script/split_into_parts.py is what creates each part's own script.md).")

    if args.part:
        work_dir = slug_dir / "parts" / f"part_{args.part}"
        if not work_dir.exists():
            sys.exit(f"No such directory: {work_dir} - run system/02_script/split_into_parts.py {args.slug} first.")
        label = f"{args.slug} --part {args.part}"
    else:
        work_dir = slug_dir
        label = args.slug

    if args.validate:
        cmd_validate(work_dir, label, is_master=not args.part)
    elif args.approve:
        cmd_approve(work_dir, label, is_master=not args.part)
    else:
        cmd_generate(slug_dir, force=args.force, style=args.style)


if __name__ == "__main__":
    main()
