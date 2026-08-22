# 06_video_editing / joining

**Input:** `system/04_shot_merging/`'s merged sequence + `system/05_voice/`'s
`narration.mp3`/`narration_timestamps.json`.
**Output:** one timeline where each shot's on-screen duration actually
matches how long its narration beat takes to say.
**Script:** `joining.py` - built and tested against a real movie (see
Status below).

## What this stage does, and the real problem it has to solve

`03_shots`/`04_shot_merging` cut each shot to whatever length the
transcript line (plus padding) happened to be. `05_voice` generates
narration with its own independent timing - a beat might take 2.1s to say
or 4.8s, regardless of how long its matching shot was originally cut.
Beats correspond 1:1 to shots by construction (`03_shots` only ever cuts
one clip per approved narration beat), so this stage is where those two
independent timings actually get reconciled into one timeline.

**Decided: narration timing drives shot duration.** A shot gets
held/extended (freeze-framing its own last frame via ffmpeg's `tpad`,
`stop_mode=clone`) if its narration beat takes longer to say than the
shot's cut length, or trimmed from the end if the beat is shorter.
Reasoning: TTS speech rate is much less flexible to alter without sounding
unnatural than a video clip's on-screen duration is - the alternative
(speeding up/slowing down the narration audio to fit) degrades the voice
fast outside a narrow range, so it was never built.

Each shot's TARGET duration isn't just its own beat's start/end span - it
runs from that beat's start through the NEXT beat's start (or the
narration's total duration, for the last shot). That folds the natural
pause after a beat into the same shot instead of leaving a silent gap in
the video, and makes the retimed shots sum to exactly the narration's
total duration by construction (a telescoping sum) - essential, since
`merging/` muxes `narration.mp3` onto this timeline assuming they already
match to the frame.

## What this stage actually produces

- `data/<slug>/video_editing/joining/retimed/shot_NNN.mp4` - each shot,
  re-encoded to its target duration.
- `data/<slug>/video_editing/joining/joined.mp4` - all retimed shots
  concatenated (video only, no audio - `merging/` attaches
  `narration.mp3` as the sole track).
- `data/<slug>/video_editing/joining/joined_spec.json` - per shot:
  original/target duration, method used (`extended`/`trimmed`/`asis`),
  and whether it was flagged.

## Mismatch flagging - resolved

A shot/beat pair is flagged (printed as a warning, recorded in
`joined_spec.json` - never blocks the run) when the target duration would
more than double the original clip, or would trim it under 0.5s. Either is
a sign the shot/beat pairing deserves a second look, not something to
silently auto-stretch/trim without a trace - same "keep the risk visible"
philosophy as `shots_usage.json`.

## Tested against real data

Ran end-to-end against a real movie (*House on Haunted Hill*, 1959, 18
real shots): every shot correctly retimed (`trimmed`/`extended`/`asis`
all exercised for real), concatenated into a single timeline whose
duration matched the narration's total duration to within 0.00002s -
effectively frame-perfect, confirmed via `ffprobe` on both files.
