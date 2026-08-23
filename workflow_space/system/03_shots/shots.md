# 03_shots

**Input:** `data/<slug>/script.md` (approved, from `system/02_script/`) +
`data/<slug>/transcript.json` (from `01_scrap_movie/transcript/`) + the
movie file you supplied.
**Output:** one cut clip per narration beat, in beat order.
**Script:** `shots.py`

## What this stage does, and why it changed

This is narration-first now, the second pivot away from footage-first
(see `pipeline.md` at the project root for the reasoning): the narration
script (`system/02_script/`) gets written and approved *first*, one beat
per real story moment, each grounded in a transcript quote. This stage's
job is to match each beat back to the real transcript and cut a clip for
it - the shot sequence follows the narration's order, not the other way
around.

1. **Suggest**: `python3 system/03_shots/shots.py <slug> --suggest` reads
   the approved `script.md` and the full transcript, and (if an LLM key is
   configured) asks it to match each beat's `grounding:` quote to a
   transcript line index. Writes `data/<slug>/beat_shots.txt`, one entry
   per beat, in beat order, pre-filled with the suggested match (or a
   `# TODO` placeholder if unmatched or no LLM key is configured).
2. **Review**: read `beat_shots.txt` over - fix any `# TODO`s, correct any
   match that looks wrong. `python3 system/03_shots/shots.py <slug> --list`
   prints every transcript line with its index and timestamp if you need
   to look one up by hand.
3. **Cut**: `python3 system/03_shots/shots.py <slug> --file <movie>` reads
   `beat_shots.txt` and cuts one clip per beat, straight from the movie
   file - no raw/staging copy, just the small clip itself. Requires
   `script.md` to be approved first (same hard-gate posture as the voice
   stage) - real footage shouldn't get cut against narration that might
   still change. Also requires exactly one transcript index per beat, in
   beat order - a hard fail otherwise, the same kind of loud-not-silent
   check this project uses everywhere a mismatch would otherwise surface
   as a confusing final video.

**Beat order is preserved and matters** - `shots_spec.json` numbers shots
by their beat number, not by where they fall in the movie.
`system/04_shot_merging/` assembles them in that same order, so the story
order decided in `system/02_script/` *is* the order things appear in the
final video, even if that's not chronological in the source movie.

## Output layout

```
data/<slug>/
  beat_shots.txt         # one transcript index per beat, in beat order - written by --suggest, reviewed/edited by hand
  shots/
    shot_001.mp4          # in beat order, not transcript/movie order
    shot_002.mp4
    ...
  shots_spec.json         # per-shot: beat number, transcript line, exact clip window, source
  shots_usage.json        # cumulative seconds cut from each source movie file
```

`shots_usage.json` is the copyright-risk-visibility ledger described in
the project README's "A note on footage sourcing" - carried over unchanged
from this stage's earlier design.

## Matching quality

The LLM match in `--suggest` is a starting point, not ground truth -
review `beat_shots.txt` before cutting. It's told not to guess when a
beat's `grounding:` quote doesn't correspond to anything with reasonable
confidence (leaves a `# TODO` instead), and not to double-assign the same
transcript line to two beats, but ASR/subtitle transcripts have real
errors and near-duplicate lines happen - a human pass here is still worth
it, same as reading over a Wikipedia synopsis or an LLM-drafted script.

## Clip length

Solved after watching real cut footage back and finding most clips were
getting freeze-framed in `06_video_editing/joining/` to fill out their
beat's narration window (a beat's spoken line is usually much shorter than
what the narration ends up saying about that moment). Fix:
`load_beat_target_durations()` reads that part's own
`narration_timestamps.json` if `05_voice/` has already run for it (it only
needs script.md approved, not this stage - see pipeline.md) and cuts each
clip to the beat's REAL spoken length, pulling in whatever the source
movie shows next rather than just the matched line's own span - real,
continuing footage instead of a frozen frame. Falls back to the old
line-padded window if voice hasn't run yet for that part; `joining.py`'s
freeze-extend stays as the safety net for whatever mismatch remains (e.g.
running past the source file's own end, see the-bad-guys-reign-of-chaos
Part 4's ending beats).

## Open questions

- **Multi-line moments** - the matcher can suggest one transcript index
  per beat only; a moment spanning several consecutive transcript lines
  currently needs a manual `index:seconds` override in `beat_shots.txt` to
  extend the clip length, not a proper multi-line span.

## Caveats

- Clip cuts are re-encoded (not stream-copied) for a frame-accurate start
  point - a raw stream copy can only cut on keyframe boundaries, visibly
  off for a clip this short.
- One clip per beat - no support yet for a single beat needing more than
  one clip.
