# Pipeline

This is the authoritative description of the workflow's order and why it
runs the way it does. **Read this before working on any stage** - `CLAUDE.md`
points here first for exactly that reason. Each stage's own `.md` file
(next to its code, in `system/<NN_stage>/`) has the implementation detail;
this file has the shape and the reasoning for the shape.

## The order, and why it's narration-first (grounded in the transcript)

```
1. system/01_scrap_movie/movie/        title -> synopsis.md (Wikipedia plot text)
                                        optionally also: title -> a downloaded film file,
                                        but ONLY from archive.org's public-domain-curated
                                        collections (archive_download.py) - everything else
                                        still assumes you supply the file yourself
   system/01_scrap_movie/transcript/    movie file you supply -> transcript.json (timed dialogue)
   (independent of each other, run in either order)

2. system/02_script/                    synopsis + full transcript -> the MASTER,
                                         whole-movie narration script, covering every turn
                                         worth telling - each beat grounded in a real
                                         transcript quote (`grounding:`). Once approved,
                                         split_into_parts.py splits it into a series at
                                         natural story/act breaks -> data/<slug>/parts/
                                         part_N/script.md, each with its own approval gate.
                                         Steps 3-7 below then run once per part (`--part N`).

3. system/03_shots/                     approved part script + transcript -> LLM-matched,
                                         cut clips, one per beat, in beat order. A part's
                                         recap beat re-cuts an earlier part's own moment
                                         fresh - no cross-part file sharing needed.

4. system/04_shot_merging/              a part's cut clips -> one merged sequence

5. system/05_voice/                     a part's approved script -> narration audio + word
                                         timestamps (depends only on that part's approval -
                                         doesn't need 03_shots/04_shot_merging to have run
                                         first for that part, see below)

6. system/06_video_editing/              joining/    - retime shots to narration beat timing
                                          merging/    - narration-only audio track (no music/clip audio)
                                          effects/    - cover-fit canvas, optional text watermark
                                          captions/   - burn in word-synced captions, always last
                                          compose_final.py chains all four -> a part's own
                                          <slug>_part{N}_master.mp4

7. system/07_export/                    a part's master -> per-platform export variants + spec check
   upload/                              explicit-only, never automatic - separate from system/ entirely
```

Every stage from `03_shots/` onward takes an optional `--part N` flag,
resolving to `data/<slug>/parts/part_N/` instead of the movie's flat
folder - omit it for the rare single-video case, which still works
exactly as before.

**This order has changed twice now, deliberately - back and forth, for
different reasons each time.**

**First pivot (footage-first):** the pipeline originally ran script-first -
write narration from a synopsis, then search a transcript for footage
matching each line. That got reversed to footage-first (pick and edit real
shots, then narrate over them) because writing narration before knowing
what footage actually existed produced narration divorced from the real
edit - a beat could describe a moment nothing in the transcript actually
supported well.

**Second pivot (narration-first again, but grounded):** footage-first
solved that problem but created a different one - a human picking shots
one line at a time, with no narration yet written, has no story to aim
for. The result was technically consistent (narration always matched the
footage) but not necessarily a *good recap someone wants to watch*,
because nobody had decided what story to tell before the edit was locked
in. So this pivots back to narration-first - but not identically to the
original script-first design. The difference: **every beat is grounded in
a real transcript quote as it's written** (`script.md`'s `grounding:`
field, filled in the same pass that writes the narration, not searched for
afterward), and shot-matching is LLM-assisted against the real transcript
(`system/03_shots/`'s `--suggest`) rather than a human blindly hunting
through a raw transcript dump for "keywords" nobody wrote down. Concretely:
`02_script` now runs right after stage 1, before any shot exists;
`03_shots` (formerly `02_shots`) and `04_shot_merging` (formerly
`03_shot_merging`) now come after it, matching and cutting real footage to
fit the already-decided narration instead of the other way around. The 1:1
beat-to-footage correspondence check that used to live in
`script_generate.py`'s `validate_against_shots()` moved to `03_shots/`'s
cut step, since that's the point where real footage first exists to check
against. Any script approved before this rework won't carry a meaningful
`grounding:`/`keywords:` distinction and its old `shot:` fields point at a
shot sequence that, under this order, doesn't exist until *after* the
script - expected, not a regression.

## Stage dependencies

`01_scrap_movie/movie/` and `01_scrap_movie/transcript/` are independent
of each other. `02_script` depends on both halves of stage 1.
`03_shots`/`04_shot_merging` form a straight line after `02_script`.
`05_voice` only depends on `02_script`'s approval - not on
`03_shots`/`04_shot_merging` at all - so it can technically run any time
after the script is approved, including in parallel with shot selection,
even though the numbered order above lists it after shot merging as the
usual run order. `06_video_editing` needs both `04_shot_merging`'s merged
sequence and `05_voice`'s narration audio/timestamps, whichever finished
last.

## What's real vs. what's a design doc only

| Stage | Status |
|---|---|
| `01_scrap_movie/movie/` | built, tested against live Wikipedia; `archive_download.py` (public-domain-only download) built and tested against real archive.org data |
| `01_scrap_movie/transcript/` | built; embedded-subtitle path tested end-to-end, OpenSubtitles path implemented but untested (no account), Whisper fallback is a stub |
| `02_script/` | reworked for the narration-first order and tested against a real movie (17-beat master, then split into a real 3-part series) - writes narration from synopsis + full transcript, grounding each beat in a real quote; `split_into_parts.py` built and tested (see its own script.md) |
| `03_shots/` | reworked for the narration-first order and tested against real footage, both single-video and `--part N` mode - matches script.md's beats against the transcript (LLM-assisted) and cuts one clip per beat, including a recap beat re-cutting an earlier part's own moment |
| `04_shot_merging/` | built and tested (synthetic clips, verified merge order/timing) against real per-part output too via `--part N` - "full" mode per part; multi-part is now "run this stage once per part," not a mode of this stage itself |
| `05_voice/` | built and moved (`tts_generate.py`) - live ElevenLabs call tested for real (see `05_voice/voice.md`); `--part N` support added, not yet re-tested against a real ElevenLabs call (no need to re-spend credits to prove a directory-resolution change) |
| `06_video_editing/joining/`, `/merging/`, `/effects/` | built and tested against a real movie end-to-end; `--part N` support added, same untested-for-real caveat as `05_voice/` above (these all sit downstream of it) |
| `06_video_editing/captions/` | built and moved (`caption_build.py`) - tested burning onto both a placeholder and real composed footage; `--part N` support added |
| `07_export/` | built (`export.py`) - spec check + per-platform copy, no real transcoding needed yet; `--part N` support added, filenames now `<slug>_part{N}_master.mp4` |
| `upload/` | built (`fb_upload.py`, `tiktok_upload.py`) - never run, both need real developer app review first |

## Conventions that apply across every stage

See `CLAUDE.md` for the full list (hard gates stay hard gates, dependencies
stay minimal, grep-and-fix every reference when a stage moves, etc.) -
kept there rather than duplicated here, since those are about *how to
work in this repo*, not *what the pipeline does*.
