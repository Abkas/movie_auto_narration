# 06_video_editing / merging

**Input:** `joining/`'s `joined.mp4` (video only, already retimed to
narration length) + `system/05_voice/`'s `narration.mp3`.
**Output:** one video with its final audio track.
**Script:** `merging.py` - built and tested against a real movie.

## What this stage does, and the defaults decided here

Audio mixing, specifically - not video. By the time footage reaches this
stage it's already timed to the narration (`joining/`'s job); this stage's
job is deciding how loud everything is relative to each other. **Resolved,
not just "narration dominant" but narration-ONLY, for now:**

- **Narration** - the sole audio track. This project's whole reason for
  existing is the AI voiceover, so it never gets buried, competed with, or
  even shares the track.
- **Original clip audio** - dropped entirely, not ducked. `joining/`
  already strips it (its retimed clips are rendered `-an`), so this stage
  never even sees it. This is a deliberate reversal from the sister
  project's default (there, the clip's own audio is the point, since it's
  a repost, not a narrated recap) - already called out in
  `tts_generate.py`'s docstring, and it applies here too.
- **Background music** - OFF by default. This project has no pre-made
  music library the way the sister project does, and faking one with a
  placeholder track would be worse than having none - adding real
  background music support is a separate, later decision (see Open
  questions), not something to half-build here.

## What this stage actually produces

`data/<slug>/video_editing/merging/mixed.mp4` - `joined.mp4`'s video
stream (`-c:v copy`, no re-encode needed since nothing about the video
changes here) with `narration.mp3` muxed in as the entire audio track.

## Tested against real data

Ran end-to-end against a real movie - output duration matched
`joining/`'s (which already matched the narration exactly), audio track
confirmed present and correct via `ffprobe`.

## Open questions

- **Background music**: still not built. Would need a small licensed/
  royalty-free track library (this project has none yet) plus a real
  ducking decision (music under narration, sidechain or fixed low volume)
  - worth revisiting once there's an actual asset to mix in, not before.
