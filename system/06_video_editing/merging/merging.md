# 06_video_editing / merging

**Input:** `joining/`'s assembled timeline (video + narration audio) +
whatever background music/original clip audio is in play.
**Output:** one final mixed audio track.
**Script:** not built yet - design doc only.

## What this stage does

Audio mixing, specifically - not video. By the time footage reaches this
stage it's already timed to the narration (`joining/`'s job); this stage's
job is deciding how loud everything is relative to each other:

- **Narration** - the dominant track, always. This project's whole reason
  for existing is the AI voiceover, so it never gets buried.
- **Background music** (optional) - low, underneath, if used at all.
- **Original clip audio** (from the source movie, still present in the
  merged footage unless `03_shot_merging` already muted it) - ducked low
  or muted entirely. This is a deliberate reversal from the sister
  project's default (there, the clip's own audio is the point, since it's
  a repost, not a narrated recap) - already called out in
  `scripts/tts_generate.py`'s docstring, and it applies here too.

## What's needed to build this

- A small set of pre-made background tracks to choose from (or none), the
  same convention the sister project's `compose_video.py` already uses -
  reuse those tracks/that pattern rather than sourcing new ones.
- Volume levels for each track - narration at full, music and original
  clip audio ducked under it. Sister project's audio-ducking approach
  (`filter_complex` volume/sidechain) is the reuse target, just with the
  dominant-track role flipped.

## Open questions

- Does `03_shot_merging` keep, duck, or mute original clip audio before
  this stage ever sees it, or does that decision belong entirely here?
  Currently undecided - whichever stage owns it, only one of them should.
- Is background music on by default, or opt-in per movie?
