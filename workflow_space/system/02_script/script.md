# 02_script

**Input:** `data/<slug>/synopsis.md` (context) + `data/<slug>/transcript.json`
(from `system/01_scrap_movie/`).
**Output:** `data/<slug>/script.md` - the MASTER, whole-movie narration,
one beat per story moment, in the order the story should be told - then
`data/<slug>/parts/part_N/script.md` for each part of the series (see
"Master, then parts" below).
**Scripts:** `script_generate.py` (writes and gates the master),
`split_into_parts.py` (splits the approved master into a series).

## Two phases: the master, then the split into parts

Every movie is now released as a multi-part series, not a single video.
This stage has two steps:

1. **`script_generate.py <slug>`** writes the MASTER narration - the whole
   movie, covering every turn worth telling, not compressed to fit one
   short video (see `script_generation_prompt.md`). Read it over, then
   `--validate`/`--approve` it exactly as below. The master is
   planning-only - it never itself becomes a video.
2. **`split_into_parts.py <slug>`** (only after the master is approved)
   splits it into a series at natural story/act breaks - not fixed or
   equal length. Every part after the first opens with 1-2 short recap
   beats (a real "previously..." moment, reusing an earlier part's own
   `grounding:` quote verbatim so the same footage gets re-cut fresh into
   this part). Writes `data/<slug>/parts/part_N/script.md` for each part
   plus `data/<slug>/parts/parts_plan.json` (which master beat range became
   which part, and why - a visible ledger, same habit as
   `shots_usage.json`/`transcript_source.json`).

Each part then needs its **own** `--validate`/`--approve` before its
footage gets cut:
```
python3 system/02_script/script_generate.py <slug> --part N --validate
python3 system/02_script/script_generate.py <slug> --part N --approve
```
This reuses the exact same parser/gate logic as the master - `--part N`
just points it at `data/<slug>/parts/part_N/script.md` instead.

## Status - narration-first, second pivot

This stage runs right after stage 1, before any footage is picked or cut.
Earlier versions of this pipeline ran it *after* `02_shots`/`03_shot_merging`
(footage-first) - see `pipeline.md` at the project root for why that got
pivoted back: a good recap needs the story decided by someone who's
actually understood the movie, not backed into shape by whatever footage
got picked first.

Unlike the original script-first design this reverts to in spirit, beats
aren't written blind - each one grounds itself in a real transcript quote
(`grounding:`), so `system/03_shots/` can reliably match narration back to
real footage afterward instead of a human hand-searching the transcript
for undocumented "keywords."

## What this stage does today

Reads the full transcript (every line, indexed) plus the synopsis for
context, and asks the LLM to understand the movie and write **one beat per
story moment**, in whatever order tells the story best:

```
## Beat 1
narration: "A stranger steps through the doors, and every eye in the room turns toward him."
scene: saloon interior, a figure entering through swinging doors
duration_hint: 3-4s
grounding: "who let him in here"
```

This exact shape (`## Beat N` / `narration:` / `scene:` / `duration_hint:`
/ `grounding:`) is load-bearing - `system/03_shots/` parses `script.md` by
it to match each beat's `grounding:` quote against the real transcript,
and `system/05_voice/` parses it to know what to send ElevenLabs. There's
no `shot:` field yet at this stage - nothing to reference, since no
footage exists until `system/03_shots/` cuts it. If this shape ever needs
to change, `script_generation_prompt.md`'s "Output format" section and
`BEAT_RE`/`parse_script()` all have to change together.

`grounding:` replaces the old `keywords:` field (comma-separated, written
but never used, under the previous script-first design) - same field slot
in the parser, revived for its originally-intended job: connecting a beat
back to real footage, this time by an LLM matching a quote instead of a
human free-text search.

## How to run it

```
python3 system/02_script/script_generate.py <slug>
```
Requires `data/<slug>/synopsis.md` and `data/<slug>/transcript.json` to
already exist (stage 1). Fills `script_generation_prompt.md` with the
movie's title, synopsis, and the full indexed transcript, and either calls
a configured LLM API directly, or (the default, no key needed) saves the
filled prompt to `data/<slug>/script_prompt.md` for you to paste into
Claude Code (or any LLM) by hand - save the reply as `data/<slug>/script.md`
yourself.

Either way, **read `script.md` over** - check its shape and pacing after
any hand-editing:
```
python3 system/02_script/script_generate.py <slug> --validate
```
Then approve it - a hard gate, nothing downstream (including
`system/03_shots/`'s actual cutting step) will touch an unapproved script:
```
python3 system/02_script/script_generate.py <slug> --approve
```

There's no shot-sequence check at `--validate`/`--approve` time anymore -
that 1:1 beat-to-footage check now happens in `system/03_shots/`, once
real footage actually exists to check against.

## Styles

`--style <name>` (default: `cold_open_rewind`) picks which
`system/02_script/styles/<name>.md` file fills the prompt template's
`{{STYLE}}` placeholder - the reusable narrative structure/tone to write
in, kept separate from any one movie's content. See
`styles/README.md` for what's available and how a style gets added (built
from a real drafted-and-rendered script first, not designed up front).
This only matters for the LLM-API generation path or for copying the
filled prompt by hand - if you're drafting `script.md` directly yourself
(the common case so far, with no `LLM_API_KEY` configured), just read the
style file yourself before writing and follow its rules.

## Optional LLM API config

By default, no key is needed - you paste the prompt into a chat yourself.
To have this script call an API directly instead, set `LLM_API_KEY` (and
optionally `LLM_PROVIDER`, default `anthropic`) in the project root's
`.env` file - see `system/shared/credentials.py`. The older
`~/.config/movie-narration-generator/llm.json`
(`{"provider": "anthropic", "api_key": "..."}`) still works too, as a
fallback (also where `model` gets read from, if you want a non-default
one). (`"provider": "openai"`/`LLM_PROVIDER=openai` also works.) Needs the
matching package installed (`pip install anthropic` or `pip install openai`)
- imported lazily, only if a key is actually configured, so it's never a
hard dependency.

## Caveats

- Synopses and LLM drafts both still need a human pass before approving -
  pacing/tone rarely come out right on the first try, and a beat can end
  up with a `grounding:` quote that doesn't actually exist verbatim in the
  transcript (ASR/subtitle text is often rougher than a clean paraphrase) -
  `system/03_shots/`'s matching step allows for that (matches by meaning,
  not exact string equality), but a human should still sanity-check it.
- A beat that's pure connective narration (no specific footage moment) can
  omit `grounding:` - `system/03_shots/` will flag it as unmatchable rather
  than guessing.
- Any `script.md` approved under the old (footage-first) design won't carry
  a `keywords:`/`grounding:` distinction meaningfully - it'll parse (backward
  compatible), but its `shot:` fields point at a shot sequence that, under
  this order, doesn't exist until *after* the script. That's expected, not
  a regression - see `pipeline.md`'s "second pivot" note.
