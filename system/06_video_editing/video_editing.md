# 06_video_editing

**Input:** `system/03_shot_merging/`'s merged sequence + `system/05_voice/`'s
narration audio/timestamps.
**Output:** the fully edited, captioned video - ready for `system/07_export/`.

This stage absorbs what used to be two separate placeholder stages
(captions, compose) into one, broken into four sub-stages - each with its
own doc, run in this order:

| Sub-stage | Doc | Status |
|---|---|---|
| `joining/` | [joining.md](joining/joining.md) | not built - sync footage to narration timing |
| `merging/` | [merging.md](merging/merging.md) | not built - mix narration/music/clip audio |
| `effects/` | [effects.md](effects/effects.md) | not built - watermark, canvas fit, (maybe) transitions |
| `captions/` | [captions.md](captions/captions.md) | built and tested, pending its move from `scripts/caption_build.py` |

**Why this order:** footage gets timed to narration first (`joining`),
then the audio underneath gets balanced (`merging`), then visual polish
goes on (`effects`), and captions burn in **last**, on top of everything
else - see `captions.md` for why that has to be the final step, not just
an arbitrary ordering choice.
