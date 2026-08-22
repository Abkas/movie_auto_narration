# 06_video_editing / captions

**Input:** `effects/`'s output (timeline + polish applied) +
`narration_timestamps.json`'s word list.
**Output:** the final captioned video.
**Script:** `caption_build.py` - `build_captions_ass()` builds the `.ass`
file (already built/tested), `burn_captions()` burns it onto a real video
(added when `06_video_editing/compose_final.py` was built, so this stage
could burn onto actual composed footage, not just a placeholder
background).

## Why captions burn in last

Captions need to sit on top of everything else - canvas scaling,
watermark, any transitions - not underneath them. So this is the last
step in `06_video_editing`, after `joining/`, `merging/`, and `effects/`
have all already run.

## What this stage does (already working)

1. Groups `narration_timestamps.json`'s word list into small on-screen
   chunks (a few words at a time, or fewer if there's a natural pause -
   a >0.6s gap between words forces a new chunk even mid-count).
2. For each chunk, emits one ASS subtitle event per word, timed to that
   word's own start/end - the currently-spoken word renders gold, the
   rest of the chunk stays white, creating a moving karaoke-style
   highlight synced directly to the real TTS timing.
3. Burns the result in via ffmpeg/libass.

Tested end-to-end twice: first burned onto a placeholder background
(`compose_preview.py`), then again burned onto real composed footage via
`burn_captions()` inside `compose_final.py` - both times an actual
rendered frame was visually confirmed correct (word highlight tracking
correctly, readable over real footage, not just a solid background).

## What didn't need to change once real footage existed

None of the actual caption logic needed rework - it only ever reads
`narration_timestamps.json`, which stays the same shape regardless of
`02_script`'s rework or which stage produced the video it gets burned
onto. Its earlier move here from the old top-level `scripts/` folder
(removed entirely once everything landed inside `system/`) was purely
mechanical - fix `ROOT`'s parent-count, fix path references, re-test - and
adding `burn_captions()` for real footage was additive, not a rework of
the existing ASS-generation logic.
