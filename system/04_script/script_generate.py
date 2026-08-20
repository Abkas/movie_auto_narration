#!/usr/bin/env python3
"""
Synopsis -> narration script flow, currently living in stage 4
(system/04_script/) after the pipeline's shot-selection-first pivot - see
pipeline.md at the project root for the full current order, and this
folder's script.md for this stage's specific status.

*** NEEDS REWORK, NOT YET DONE: *** this script's logic still reflects the
OLD pipeline order (synopsis -> independent script, written before any
footage existed). In the CURRENT order, shots get picked and assembled
first (system/02_shots/, system/03_shot_merging/) - so this stage's real job now
is writing narration that matches the ALREADY-EDITED shot sequence, not
writing blind from a synopsis alone. The synopsis-only prompt/flow below
still runs and still works exactly as before; it just isn't reading the
edited-sequence input it eventually should. See script.md's "Status" note.

Usage (unchanged for now):
    python3 system/04_script/script_generate.py <slug>

Reads data/<slug>/synopsis.md (see system/01_scrap_movie/movie/synopsis_fetch.py),
fills it into script_generation_prompt.md (right here in this folder), and produces
data/<slug>/script.md - a beat-structured narration script. See the prompt
file's "Output format" section for the exact shape everything downstream
(the voice stage, captions) expects.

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
# keywords line that may follow it - with DOTALL on, a non-greedy capture
# that's only bounded by "next Beat header or end of string" would keep
# consuming through keywords: too, since nothing stops it sooner. Bounding
# it to "up to the next newline" fixes that regardless of what comes after.
BEAT_RE = re.compile(
    r"^##\s*Beat\s+(\d+)\s*\n"
    r'narration:\s*"(.*?)"\s*\n'
    r"scene:\s*(.*?)\s*\n"
    r"duration_hint:\s*(.*?)\s*\n"
    r"(?:keywords:\s*(.*?)\s*\n)?"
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
    keywords: list[str]  # LEGACY from the old script-first pipeline order (was meant for matching a beat against a transcript to find footage) - not used by anything in the current shots-first order; kept parseable so old script.md files don't break, not actively useful right now


def parse_script(text: str) -> list[Beat]:
    """Parses script.md's `## Beat N / narration: / scene: / duration_hint:
    / keywords:` shape (see script_generation_prompt.md's
    Output format). `keywords:` is optional - older script.md files
    written before it existed still parse fine, just with an empty list.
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
    for num_str, narration, scene, duration_hint, keywords_raw in matches:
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
        ))
    beats.sort(key=lambda b: b.number)
    return beats


LEADING_COMMENT_RE = re.compile(r"\A\s*<!--.*?-->\s*", re.DOTALL)


def render_prompt(title: str, synopsis: str) -> str:
    """Fills the template's {{MOVIE_TITLE}}/{{SYNOPSIS}} placeholders. Strips
    the template's leading <!-- --> comment first - that block is
    documentation for whoever edits the template file, not part of the
    actual prompt, and (before this fix) its own mentions of the
    placeholder names were getting replaced right along with the real ones.
    """
    template = PROMPT_TEMPLATE_PATH.read_text(encoding="utf-8")
    template = LEADING_COMMENT_RE.sub("", template, count=1)
    return template.replace("{{MOVIE_TITLE}}", title).replace("{{SYNOPSIS}}", synopsis.strip())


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


def cmd_validate(slug_dir: Path) -> None:
    script_path = slug_dir / "script.md"
    if not script_path.exists():
        sys.exit(f"No script.md in {slug_dir} yet.")
    beats = parse_script(script_path.read_text(encoding="utf-8"))
    warn_on_pacing(beats)
    print("Shape looks good - each beat has narration/scene/duration_hint." )
    print(f"Approve with: python3 system/04_script/script_generate.py {slug_dir.name} --approve")


def cmd_approve(slug_dir: Path) -> None:
    script_path = slug_dir / "script.md"
    if not script_path.exists():
        sys.exit(f"No script.md in {slug_dir} yet.")
    parse_script(script_path.read_text(encoding="utf-8"))  # re-validate before approving
    status_path = slug_dir / "script_status.json"
    status_path.write_text(json.dumps({"status": "approved", "approved_at": time.strftime("%Y-%m-%dT%H:%M:%S")}, indent=2) + "\n")
    print(f"Approved -> {status_path}")
    print("Ready for the next stage (system/05_voice/) - though see this file's top-of-file note: that stage should really be reading an edited shot sequence, not just this script, once the rework happens.")


def cmd_generate(slug_dir: Path, force: bool) -> None:
    synopsis_path = slug_dir / "synopsis.md"
    if not synopsis_path.exists():
        sys.exit(f"No synopsis.md in {slug_dir} - run system/01_scrap_movie/movie/synopsis_fetch.py first.")

    script_path = slug_dir / "script.md"
    if script_path.exists() and not force:
        sys.exit(f"{script_path} already exists. Pass --force to overwrite (this clears any approval).")

    title = title_from_slug(slug_dir)
    prompt = render_prompt(title, synopsis_path.read_text(encoding="utf-8"))

    if LLM_CONFIG_PATH.exists():
        config = json.loads(LLM_CONFIG_PATH.read_text())
        print(f"Calling {config.get('provider', 'anthropic')} API...")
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
