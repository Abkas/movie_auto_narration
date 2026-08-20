#!/usr/bin/env python3
"""
Edited shot sequence -> narration script flow, stage 4 of the recap
pipeline (system/04_script/) - see pipeline.md at the project root for the
full current order, and this folder's script.md for this stage's status.

Reworked from an earlier version that generated narration independently
from just a synopsis, before any footage existed. Now: reads
data/<slug>/shot_merging/merge_spec.json (from system/03_shot_merging/) -
the real, ordered sequence of shots, each with its actual transcript line
- plus data/<slug>/synopsis.md for background context, and writes exactly
one beat of narration per shot, in order, so the narration always
describes footage that's already been cut rather than being written blind.

Usage:
    python3 system/04_script/script_generate.py <slug>

Fills script_generation_prompt.md (right here in this folder) with the
synopsis plus the ordered shot lines, and produces data/<slug>/script.md -
a beat-structured narration script, one beat per shot. See the prompt
file's "Output format" section for the exact shape everything downstream
(the voice stage, captions) expects - notably each beat's `shot:` field,
which this script validates against the real shot sequence before letting
you approve it (see validate_against_shots()).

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

    python3 system/04_script/script_generate.py <slug> --approve

which just flips data/<slug>/script_status.json to "approved". Re-running
generation after an approval is still fine (it asks before overwriting).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # system/04_script/ -> system/ -> project root
DATA_DIR = ROOT / "data"
PROMPT_TEMPLATE_PATH = Path(__file__).resolve().parent / "script_generation_prompt.md"
LLM_CONFIG_PATH = Path.home() / ".config" / "movie-narration-generator" / "llm.json"

MIN_BEATS, MAX_BEATS = 6, 20
MIN_WORDS, MAX_WORDS = 80, 320  # generous bounds around the prompt's 120-220 target - a warning, not a hard fail

# duration_hint's capture is deliberately line-scoped (`(.*?)\s*\n`, not the
# old `(.*?)\s*(?=\n##\s*Beat|\Z)`) so it can't swallow the optional
# keywords/shot lines that may follow it - with DOTALL on, a non-greedy
# capture that's only bounded by "next Beat header or end of string" would
# keep consuming through them too, since nothing stops it sooner. Bounding
# it to "up to the next newline" fixes that regardless of what comes after.
BEAT_RE = re.compile(
    r"^##\s*Beat\s+(\d+)\s*\n"
    r'narration:\s*"(.*?)"\s*\n'
    r"scene:\s*(.*?)\s*\n"
    r"duration_hint:\s*(.*?)\s*\n"
    r"(?:keywords:\s*(.*?)\s*\n)?"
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
    keywords: list[str]  # LEGACY from the old script-first pipeline order (was meant for matching a beat against a transcript to find footage) - superseded by `shot`, kept parseable so old script.md files don't break
    shot: int | None  # which shot (system/03_shot_merging/'s merge_spec.json position) this beat narrates - the real footage-first correspondence; None only for scripts written before this field existed


def parse_script(text: str) -> list[Beat]:
    """Parses script.md's `## Beat N / narration: / scene: / duration_hint:
    / keywords: / shot:` shape (see script_generation_prompt.md's Output
    format). `keywords:` and `shot:` are both optional in the regex itself
    - older script.md files written before either existed still parse,
    just with `keywords=[]`/`shot=None` - but see validate_against_shots()
    for the real check that `shot:` actually matches the footage once a
    shot sequence exists to check against.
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
    for num_str, narration, scene, duration_hint, keywords_raw, shot_raw in matches:
        narration = " ".join(narration.split())
        if not narration:
            raise ScriptParseError(f"Beat {num_str} has an empty narration line.")
        keywords = [k.strip() for k in keywords_raw.split(",") if k.strip()]
        beats.append(Beat(
            number=int(num_str),
            narration=narration,
            scene=" ".join(scene.split()),
            duration_hint=duration_hint.strip(),
            keywords=keywords,
            shot=int(shot_raw) if shot_raw else None,
        ))
    beats.sort(key=lambda b: b.number)
    return beats


def validate_against_shots(beats: list[Beat], shots: list[dict]) -> None:
    """Checks that beats correspond 1:1 to the real shot sequence, in
    order - beat 1 must narrate shot 1, beat 2 shot 2, and so on. Raises
    ScriptParseError (not a silent warning) on any mismatch: a beat that's
    about to be voiced over the wrong footage is exactly the kind of thing
    that should fail loudly here, not surface as a confusing final video."""
    if len(beats) != len(shots):
        raise ScriptParseError(
            f"script.md has {len(beats)} beat(s) but the shot sequence has {len(shots)} shot(s) - "
            "expected exactly one beat per shot."
        )
    for beat, shot in zip(beats, shots):
        if beat.shot is None:
            raise ScriptParseError(f"Beat {beat.number} has no 'shot:' field - required to match it to real footage.")
        if beat.shot != shot["position"]:
            raise ScriptParseError(
                f"Beat {beat.number} says 'shot: {beat.shot}' but should be 'shot: {shot['position']}' "
                f"(beats must narrate shots in order, 1:1)."
            )


LEADING_COMMENT_RE = re.compile(r"\A\s*<!--.*?-->\s*", re.DOTALL)


def load_merge_spec(slug_dir: Path) -> list[dict]:
    """Returns the ordered shot list from data/<slug>/shot_merging/merge_spec.json
    (system/03_shot_merging/) - the real, edited footage this stage narrates.
    Only "full" mode (one sequence) is supported, matching shot_merging.py's
    current scope - multi-part would mean picking/looping over sequences,
    not built since multi-part itself isn't built yet."""
    merge_spec_path = slug_dir / "shot_merging" / "merge_spec.json"
    if not merge_spec_path.exists():
        sys.exit(
            f"No {merge_spec_path} - run system/03_shot_merging/shot_merging.py "
            f"{slug_dir.name} first."
        )
    merge_spec = json.loads(merge_spec_path.read_text())
    return merge_spec["sequences"][0]["shots"]


def format_shot_lines(shots: list[dict]) -> str:
    """Renders the ordered shot list into the prompt's {{SHOT_LINES}} block -
    one line per shot, in order, so the LLM sees exactly what it's narrating."""
    return "\n".join(f'Shot {shot["position"]}: "{shot["transcript_line"]["text"]}"' for shot in shots)


def render_prompt(title: str, synopsis: str, shots: list[dict]) -> str:
    """Fills the template's {{MOVIE_TITLE}}/{{SYNOPSIS}}/{{SHOT_LINES}}
    placeholders. Strips the template's leading <!-- --> comment first -
    that block is documentation for whoever edits the template file, not
    part of the actual prompt, and (before this fix, in an earlier version
    of this function) its own mentions of the placeholder names were
    getting replaced right along with the real ones.
    """
    template = PROMPT_TEMPLATE_PATH.read_text(encoding="utf-8")
    template = LEADING_COMMENT_RE.sub("", template, count=1)
    return (
        template
        .replace("{{MOVIE_TITLE}}", title)
        .replace("{{SYNOPSIS}}", synopsis.strip())
        .replace("{{SHOT_LINES}}", format_shot_lines(shots))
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


def warn_on_pacing(beats: list[Beat]) -> None:
    word_count = sum(len(b.narration.split()) for b in beats)
    print(f"{len(beats)} beats, ~{word_count} words of narration.")
    if not (MIN_BEATS <= len(beats) <= MAX_BEATS):
        print(f"  Note: beat count is outside the usual {MIN_BEATS}-{MAX_BEATS} range - check pacing.")
    if not (MIN_WORDS <= word_count <= MAX_WORDS):
        print(f"  Note: word count is outside the usual {MIN_WORDS}-{MAX_WORDS} range - "
              "at ~150 wpm spoken that's roughly outside the 45-90s target, check pacing.")


def parse_and_validate(slug_dir: Path, script_path: Path) -> tuple[list[Beat], list[dict]]:
    """Shared by --validate and --approve: parse script.md and check it
    against the real shot sequence, turning any ScriptParseError into a
    clean sys.exit() instead of a raw traceback - this is a normal,
    expected failure mode (a hand-edited or model-generated script not
    matching the footage), not a bug to crash on."""
    try:
        beats = parse_script(script_path.read_text(encoding="utf-8"))
        shots = load_merge_spec(slug_dir)
        validate_against_shots(beats, shots)
    except ScriptParseError as e:
        sys.exit(f"script.md doesn't match the shot sequence: {e}")
    return beats, shots


def cmd_validate(slug_dir: Path) -> None:
    script_path = slug_dir / "script.md"
    if not script_path.exists():
        sys.exit(f"No script.md in {slug_dir} yet.")
    beats, shots = parse_and_validate(slug_dir, script_path)
    warn_on_pacing(beats)
    print(f"Shape looks good - {len(beats)} beat(s), each matching its shot 1:1, in order.")
    print(f"Approve with: python3 system/04_script/script_generate.py {slug_dir.name} --approve")


def cmd_approve(slug_dir: Path) -> None:
    script_path = slug_dir / "script.md"
    if not script_path.exists():
        sys.exit(f"No script.md in {slug_dir} yet.")
    parse_and_validate(slug_dir, script_path)  # re-validate before approving
    status_path = slug_dir / "script_status.json"
    status_path.write_text(json.dumps({"status": "approved", "approved_at": time.strftime("%Y-%m-%dT%H:%M:%S")}, indent=2) + "\n")
    print(f"Approved -> {status_path}")
    print("Ready for the next stage (system/05_voice/).")


def cmd_generate(slug_dir: Path, force: bool) -> None:
    synopsis_path = slug_dir / "synopsis.md"
    if not synopsis_path.exists():
        sys.exit(f"No synopsis.md in {slug_dir} - run system/01_scrap_movie/movie/synopsis_fetch.py first.")

    shots = load_merge_spec(slug_dir)

    script_path = slug_dir / "script.md"
    if script_path.exists() and not force:
        sys.exit(f"{script_path} already exists. Pass --force to overwrite (this clears any approval).")

    title = title_from_slug(slug_dir)
    prompt = render_prompt(title, synopsis_path.read_text(encoding="utf-8"), shots)

    if LLM_CONFIG_PATH.exists():
        config = json.loads(LLM_CONFIG_PATH.read_text())
        print(f"Calling {config.get('provider', 'anthropic')} API...")
        raw = generate_via_api(prompt, config)
        try:
            beats = parse_script(raw)
            validate_against_shots(beats, shots)
        except ScriptParseError as e:
            prompt_path = slug_dir / "script_prompt.md"
            raw_path = slug_dir / "script_raw_response.txt"
            raw_path.write_text(raw, encoding="utf-8")
            prompt_path.write_text(prompt, encoding="utf-8")
            sys.exit(
                f"Model response didn't parse/match the shot sequence: {e}\n"
                f"Saved the raw response to {raw_path} and the prompt to {prompt_path} for inspection."
            )
        script_path.write_text(raw.strip() + "\n", encoding="utf-8")
        warn_on_pacing(beats)
    else:
        prompt_path = slug_dir / "script_prompt.md"
        prompt_path.write_text(prompt, encoding="utf-8")
        print(f"No LLM API key configured at {LLM_CONFIG_PATH}.")
        print(f"Filled prompt saved to {prompt_path} - paste it into Claude Code (or any LLM),")
        print(f"then save the reply as {script_path} and re-run with --validate.")
        return

    (slug_dir / "script_status.json").write_text(json.dumps({"status": "draft"}, indent=2) + "\n")
    print(f"Draft saved -> {script_path}")
    print("Read it over and edit by hand, then approve with:")
    print(f"  python3 system/04_script/script_generate.py {slug_dir.name} --approve")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="the data/<slug>/ directory to work on (from synopsis_fetch.py)")
    parser.add_argument("--force", action="store_true", help="overwrite an existing script.md")
    parser.add_argument("--validate", action="store_true", help="check an existing (e.g. hand-pasted) script.md's shape")
    parser.add_argument("--approve", action="store_true", help="mark script.md approved, unlocking downstream steps")
    args = parser.parse_args()

    slug_dir = DATA_DIR / args.slug
    if not slug_dir.exists():
        sys.exit(f"No such directory: {slug_dir}")

    if args.validate:
        cmd_validate(slug_dir)
    elif args.approve:
        cmd_approve(slug_dir)
    else:
        cmd_generate(slug_dir, force=args.force)


if __name__ == "__main__":
    main()
