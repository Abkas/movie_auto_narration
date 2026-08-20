# 06_video_editing / joining

**Input:** `system/03_shot_merging/`'s merged sequence + `system/05_voice/`'s
`narration.mp3`/`narration_timestamps.json`.
**Output:** one timeline where each shot's on-screen duration actually
matches how long its narration beat takes to say.
**Script:** not built yet - design doc only.

## What this stage does, and the real problem it has to solve

`03_shot_merging` cuts each shot to whatever length the transcript line
(plus padding) happened to be. `05_voice` generates narration with its own
independent timing - a beat might take 2.1s to say or 4.8s, regardless of
how long its matching shot was originally cut. Once `04_script` is
reworked so beats correspond 1:1 to shots, this stage is where those two
independent timings actually get reconciled into one timeline.

**The real open question: which one bends to match the other?**

- **Narration timing drives shot duration (recommended default)** - a
  shot gets held/extended (freeze last frame, or loop a couple extra
  frames) if its narration beat takes longer to say than the shot's cut
  length, or trimmed if the beat is shorter. Reasoning: TTS speech rate is
  much less flexible to alter without sounding unnatural than a video
  clip's on-screen duration is.
- **Shot timing drives narration** (speeding up/slowing down the spoken
  audio to fit) - technically possible but audibly degrades the voice
  fast outside a narrow range: not recommended as the default.

## What this stage would actually produce

Something like `data/<slug>/joined_spec.json` - per beat/shot pair, the
final on-screen window after any stretch/trim, feeding a single assembled
video+audio timeline (`data/<slug>/video_editing/joined.mp4` or similar)
that `merging/` and `effects/` then operate on.

## Open questions before this gets built

- Exact stretch mechanism for a shot that needs to run longer than its
  original cut - freeze-frame the last frame, loop back a few frames, or
  something else?
- How much mismatch is acceptable before it's better to flag a beat/shot
  pair for manual review than to auto-stretch/trim it silently?
- Reuse target: the sister project's `compose_video.py` filter_complex
  pattern for how a timeline gets assembled - adapt from there rather than
  starting from scratch.
