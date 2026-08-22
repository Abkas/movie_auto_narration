# 06_video_editing

**Input:** `system/04_shot_merging/`'s merged sequence + `system/05_voice/`'s
narration audio/timestamps.
**Output:** the fully edited, captioned video - ready for `system/07_export/`.

This stage absorbs what used to be two separate placeholder stages
(captions, compose) into one, broken into four sub-stages - each with its
own doc, run in this order:

| Sub-stage | Doc | Status |
|---|---|---|
| `joining/` | [joining.md](joining/joining.md) | built and tested against a real movie - retimes shots to narration timing |
| `merging/` | [merging.md](merging/merging.md) | built and tested - narration-only audio track, no music/original clip audio |
| `effects/` | [effects.md](effects/effects.md) | built and tested - cover-fit canvas, optional text watermark, no transitions |
| `captions/` | [captions.md](captions/captions.md) | built and tested, including burning onto real composed footage (not just a placeholder) |

`compose_final.py` (right here in `06_video_editing/`, not inside any one
sub-stage) chains all four in order and writes
`data/<slug>/<slug>_master.mp4` - the real compose step, as opposed to
`compose_preview.py`'s placeholder-background QA tool.

**Why this order:** footage gets timed to narration first (`joining`),
then the audio underneath gets balanced (`merging`), then visual polish
goes on (`effects`), and captions burn in **last**, on top of everything
else - see `captions.md` for why that has to be the final step, not just
an arbitrary ordering choice.
