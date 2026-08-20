# 06_video_editing / effects

**Input:** `merging/`'s output (timeline + mixed audio).
**Output:** the same timeline with visual polish applied.
**Script:** not built yet - design doc only.

## What this stage does

Whatever visual work the footage needs beyond a raw joined/mixed
timeline. Deliberately scoped minimal to start - it's easy to keep adding
to an effects list, harder to walk one back once other stages assume it
exists.

**Start with, at minimum:**
- **Canvas fit** - scaling/cropping each shot to fill a 1080x1920 vertical
  canvas ("cover" fit, not letterboxed) - the sister project's
  `compose_video.py` already has this exact pattern, reuse it directly.
- **Watermark/logo** - same layering approach as the sister project, translucent, corner-placed.

**Not started on yet, add only if actually wanted:**
- Zoom/pan (Ken Burns-style movement on an otherwise static shot)
- Transitions between shots (the sister project's repost style uses hard
  cuts; recap content in this genre mostly does too - worth confirming
  hard cuts are fine before building anything fancier)

## Open questions

- Is a watermark actually wanted for this project, and if so what
  asset/placement?
- Any real need for zoom/pan or transitions, or is a hard-cut, cover-fit
  canvas enough? Recommend confirming "hard cuts, no transitions" as the
  starting scope rather than building speculatively.
