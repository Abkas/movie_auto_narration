# 04_script

**Input:** currently just `data/<slug>/synopsis.md` (from `system/01_scrap_movie/movie/`).
**Output:** `data/<slug>/script.md` - the beat-by-beat narration text.
**Script:** `script_generate.py`

## Status - needs rework for the current pipeline order

This stage was originally stage 2, writing narration *before* any footage
existed - the script's `scene:`/`keywords:` fields were meant to help find
matching footage afterward. The pipeline has since flipped
(see `pipeline.md` at the project root): shots get picked and assembled
*first* (`system/02_shots/`, `system/03_shot_merging/`), and this stage is now
supposed to write narration that matches the **already-edited** shot
sequence - describing what's actually on screen, in the order it's
already been cut, not writing blind from a synopsis and hoping footage
turns up later.

**The code below hasn't caught up to that yet.** It still only reads
`synopsis.md` and writes an independent script, exactly as it did before
the pivot - and it still works, in that narrower sense. What's missing:
reading `system/03_shot_merging/`'s assembled sequence (whatever format that
stage ends up producing) and prompting the LLM to narrate *that*, beat by
beat, instead of the movie's plot in the abstract. Redoing this is real
work, blocked on `03_shot_merging/` actually existing first.

## What this stage does today

Turns `synopsis.md`'s plot text into a beat-structured narration script -
one line of spoken narration per beat, each paired with a rough
description of what footage that beat should show:

```
## Beat 1
narration: "In a small town cut off from the world, a stranger arrives asking questions nobody wants to answer."
scene: establishing shot, town square, day, an unfamiliar car pulling in
duration_hint: 4-5s
keywords: stranger, questions, town
```

This exact shape (`## Beat N` / `narration:` / `scene:` / `duration_hint:`
/ `keywords:`) is load-bearing - `system/05_voice/` (once moved in) parses
`script.md` by it to know what to send ElevenLabs. If this shape ever
needs to change, `config/prompts/script_generation_prompt.md`'s "Output
format" section and this script's `BEAT_RE`/`parse_script()` have to
change together.

`keywords:` is **legacy** from the old script-first order - it was meant
for matching a beat against a transcript to find footage automatically.
Nothing in the current pipeline reads it anymore (`system/02_shots/`
doesn't use a script at all, by design - see its own doc). Still parsed
for backward compatibility, just not doing anything useful right now.

## How to run it (unchanged interface, for now)

```
python3 system/04_script/script_generate.py <slug>
```
Fills `config/prompts/script_generation_prompt.md` with the movie's title +
synopsis and either calls a configured LLM API directly, or (the default,
no key needed) saves the filled prompt to `data/<slug>/script_prompt.md`
for you to paste into Claude Code (or any LLM) by hand - save the reply as
`data/<slug>/script.md` yourself.

Either way, **read `script.md` over** - check the shape parsed correctly
after any hand-editing:
```
python3 system/04_script/script_generate.py <slug> --validate
```
Then approve it - a hard gate, nothing downstream will touch an
unapproved script:
```
python3 system/04_script/script_generate.py <slug> --approve
```

## Optional LLM API config

By default, no key is needed - you paste the prompt into a chat yourself.
To have this script call an API directly instead, add
`~/.config/movie-narration-generator/llm.json`:
```json
{"provider": "anthropic", "api_key": "..."}
```
(`"provider": "openai"` also works.) Needs the matching package installed
(`pip install anthropic` or `pip install openai`) - imported lazily, only
if this file is actually present, so it's never a hard dependency.

## Caveats

- Wikipedia synopses and LLM drafts both need a human pass before
  approving - pacing/tone rarely come out right on the first try.
- `--validate`'s word/beat-count warnings are soft guidance (aimed at a
  45-90s spoken result), not a hard limit - a longer recap isn't wrong, just
  worth a deliberate choice rather than an accident.
- See "Status" above - this whole stage needs a real redesign pass once
  `03_shot_merging/` exists to read from.
