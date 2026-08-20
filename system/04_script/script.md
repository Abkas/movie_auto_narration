# 04_script

**Input:** `data/<slug>/shot_merging/merge_spec.json` (from `system/03_shot_merging/`) + `data/<slug>/synopsis.md` (context).
**Output:** `data/<slug>/script.md` - the beat-by-beat narration text, one beat per shot.
**Script:** `script_generate.py`

## Status - reworked, matches the current pipeline order

This stage was originally stage 2, writing narration *before* any footage
existed - the script's `scene:`/`keywords:` fields were meant to help find
matching footage afterward. The pipeline flipped (see `pipeline.md` at the
project root): shots get picked and merged *first*
(`system/02_shots/`, `system/03_shot_merging/`), and this stage now writes
narration that matches the **already-merged** shot sequence - one beat per
shot, describing what's actually on screen, in the order it's already
been cut.

**This rework is done, tested with synthetic data.** Requires
`data/<slug>/shot_merging/merge_spec.json` to exist before generation or
validation will even attempt to run - there's no fallback to the old
synopsis-only, no-footage behavior anymore, since the whole point of the
rework was to stop writing narration blind.

## What this stage does today

Reads the real, ordered shot sequence (each shot's actual transcript
line) plus the synopsis for background context, and asks the LLM for
**exactly one beat of narration per shot**, in order:

```
## Beat 1
narration: "A stranger steps through the doors, and every eye in the room turns toward him."
scene: saloon interior, a figure entering through swinging doors
duration_hint: 3-4s
shot: 1
```

This exact shape (`## Beat N` / `narration:` / `scene:` / `duration_hint:`
/ `shot:`) is load-bearing - `system/05_voice/` parses `script.md` by it to
know what to send ElevenLabs, and `shot:` is what this stage's own
`validate_against_shots()` checks against the real shot sequence: **beat
count must equal shot count, and each beat's `shot:` must match its
position exactly (beat 1 -> `shot: 1`, beat 2 -> `shot: 2`, ...).** A
mismatch fails loudly at `--validate`/`--approve` time - not something
that silently ships and shows up as narration over the wrong footage
later. If this shape ever needs to change, `script_generation_prompt.md`'s
"Output format" section and `BEAT_RE`/`parse_script()`/`validate_against_shots()`
all have to change together.

`keywords:` is still parsed for backward compatibility with scripts
written under the old design, but the current prompt no longer generates
it - superseded by `shot:`, which does the same "connect this beat to
real footage" job but by exact position instead of by search.

## How to run it

```
python3 system/04_script/script_generate.py <slug>
```
Requires `system/03_shot_merging/shot_merging.py <slug>` to have already
run. Fills `script_generation_prompt.md` with the movie's title, synopsis,
and the ordered shot lines, and either calls a configured LLM API
directly, or (the default, no key needed) saves the filled prompt to
`data/<slug>/script_prompt.md` for you to paste into Claude Code (or any
LLM) by hand - save the reply as `data/<slug>/script.md` yourself.

Either way, **read `script.md` over** - check it actually matches the shot
sequence after any hand-editing:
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

## Testing

Built a synthetic shot sequence (two color-coded test clips with fake
transcript lines), ran the real generation flow (no-API-key path), hand-
wrote a matching script, and confirmed both `--validate` and `--approve`
accept a correctly-matched script. Also deliberately broke one beat's
`shot:` number and confirmed `--validate` rejects it with a clear error
rather than silently passing - caught and fixed a real bug in the process
(an uncaught `ScriptParseError` traceback instead of a clean failure
message; now goes through `sys.exit()` like every other expected failure
in this stage).

## Caveats

- Synopses and LLM drafts both still need a human pass before approving -
  pacing/tone rarely come out right on the first try, and the model can
  still get the `shot:` numbering wrong (which is exactly why validation
  checks it rather than trusting it).
- `--validate`'s word/beat-count warnings are soft guidance, not a hard
  limit - with beat count now tied to shot count, a short shot sequence
  will always trip the "beat count is outside the usual range" note, which
  is expected, not a problem to fix.
- Any script approved under the old (pre-rework) design won't validate
  anymore - it has no `shot:` fields and there's no `merge_spec.json` to
  check it against. That's expected, not a regression to "fix" by relaxing
  the check.
