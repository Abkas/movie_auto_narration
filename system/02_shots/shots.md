# 02_shots

**Input:** `data/<slug>/transcript.json` (from `01_scrap_movie/transcript/`)
+ the movie file you supplied.
**Output:** the selected, cut clips - in the order you picked them.
**Script:** `shots.py`

## What this stage does, and why it changed

Earlier versions of this pipeline wrote the narration script first, then
searched the transcript for footage matching each line. That's backwards
from how editing actually works, and backwards from the current pipeline
order: **shots get picked before any script exists.** The script
(`system/04_script/`) gets written *after* shots are selected and
assembled (`system/03_shot_merging/`), to narrate over whatever footage actually
made the cut - not the other way around.

So this stage doesn't match against anything script-side (there's nothing
to match against yet) - it's a direct transcript -> selection -> cut flow:

1. **Review**: `python3 system/02_shots/shots.py <slug> --list` prints
   every transcript line with its index and timestamp.
2. **Select**: you write the indices worth keeping into
   `data/<slug>/selected_lines.txt` yourself (one per line; `#` for
   comments; `index:seconds` to override that one clip's length).
   **This is a manual, human-judgment step on purpose** - nothing
   automatic decides what's "interesting" yet (see Open questions).
3. **Cut**: `python3 system/02_shots/shots.py <slug> --file <movie>` reads
   your selections and cuts one clip per line, straight from the movie
   file - no raw/staging copy, just the small clip itself.

**Selection order is preserved and matters** - `shots_spec.json` numbers
shots by the order you listed them in `selected_lines.txt`, not by where
they fall in the movie. `system/03_shot_merging/` assembles them in that same
order, so the order you pick things in *is* the order they'll appear in
the final video.

## Output layout

```
data/<slug>/
  selected_lines.txt    # you write this, after reviewing --list's output
  shots/
    shot_001.mp4         # in selection order, not transcript/movie order
    shot_002.mp4
    ...
  shots_spec.json         # per-shot: transcript line, exact clip window, source
  shots_usage.json        # cumulative seconds cut from each source movie file
```

`shots_usage.json` is the copyright-risk-visibility ledger described in
the project README's "A note on footage sourcing" - carried over unchanged
from this stage's earlier design.

## Open questions

- **Purely manual, or some automatic suggestion later?** Right now you
  have to read the whole transcript and pick by hand. A future version
  could surface candidates (dialogue-dense exchanges, character-name
  hits, etc.) for you to approve/reject rather than starting from a blank
  page - not built, flagging it as a real option.
- **Clip length tuning** - right now it defaults to the transcript line's
  own spoken duration plus a little padding. Worth revisiting once real
  footage has actually been cut and watched back.

## Caveats

- Clip cuts are re-encoded (not stream-copied) for a frame-accurate start
  point - a raw stream copy can only cut on keyframe boundaries, visibly
  off for a clip this short.
- One clip per transcript line selected - no support yet for combining
  multiple lines into one continuous clip.
