# 06_video_editing / captions

**Input:** `effects/`'s output (timeline + polish applied) +
`narration_timestamps.json`'s word list.
**Output:** the final captioned video.
**Script:** `caption_build.py` - already built and tested, physically
still sitting in the old `scripts/` folder, pending its move into this one.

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

Tested end-to-end - not just the ASS text generation, but an actual
rendered frame, visually confirmed correct.

## What doesn't need to change for the move

None of the actual caption logic needs rework - it only ever reads
`narration_timestamps.json`, which stays the same shape regardless of
`04_script`'s pending rework. Moving it here is purely mechanical (update
`ROOT`'s parent-count, fix path references, re-test) - no design changes
needed.
