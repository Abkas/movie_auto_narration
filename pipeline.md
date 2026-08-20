# Pipeline

This is the authoritative description of the workflow's order and why it
runs the way it does. **Read this before working on any stage** - `CLAUDE.md`
points here first for exactly that reason. Each stage's own `.md` file
(next to its code, in `system/<NN_stage>/`) has the implementation detail;
this file has the shape and the reasoning for the shape.

## The order, and why it's footage-first

```
1. system/01_scrap_movie/movie/        title -> synopsis.md (Wikipedia plot text)
   system/01_scrap_movie/transcript/    movie file you supply -> transcript.json (timed dialogue)
   (independent of each other, run in either order)

2. system/02_shots/                     transcript.json -> selected, cut clips (manual review + selection)

3. system/03_shot_merging/              selected clips -> cut/prepared, then merged into one or more sequences
                                         (also: full-video vs. multi-part-series, decided here)

4. system/04_script/                    NEEDS REWORK - should narrate the merged sequence's real
                                         transcript lines, one beat per shot; currently still writes
                                         from synopsis.md alone (old design)

5. system/05_voice/                     approved script -> narration audio + word timestamps

6. system/06_video_editing/              joining/    - sync merged footage to narration audio
                                          merging/    - mix audio tracks (narration/music/clip audio)
                                          effects/    - visual polish (watermark, canvas fit, transitions)
                                          captions/   - burn in word-synced captions (built, pending move)

7. system/07_export/                    final render -> per-platform variants
   upload/                              explicit-only, never automatic - separate from system/ entirely
```

**This order changed once already, deliberately.** The pipeline originally
ran script-first: write narration from a synopsis, then search a
transcript for footage matching each line. That's backwards from how
editing actually works, and from how this project now works - **you
figure out what footage you actually have and want to use, edit it into
shape, and only then write narration that describes what's already been
cut.** Concretely: `02_shots` and `03_shot_merging` now come before
`04_script`, not after. If you see something in the repo that still
assumes the old order (the "Status" notes in `04_script/script.md` and
`04_script/script_generate.py`'s docstring call this out explicitly),
that's known, flagged, and not yet fixed - not a bug to silently "fix" by
reverting toward the old order.

## Stage dependencies

`01_scrap_movie/movie/` and `01_scrap_movie/transcript/` are independent
of each other. Everything from `02_shots` onward is a straight line - each
stage needs the previous one's output to exist first. There's no stage
that runs in parallel with another past stage 1.

## What's real vs. what's a design doc only

| Stage | Status |
|---|---|
| `01_scrap_movie/movie/` | built, tested against live Wikipedia |
| `01_scrap_movie/transcript/` | built; embedded-subtitle path tested end-to-end, OpenSubtitles path implemented but untested (no account), Whisper fallback is a stub |
| `02_shots/` | built, tested with synthetic transcript+movie data; purely manual selection, no auto-suggestion yet |
| `03_shot_merging/` | design doc only, no code |
| `04_script/` | code exists and works, but reflects the OLD (pre-pivot) design - needs rework, see its own `script.md` |
| `05_voice/` | built and moved (`tts_generate.py`) - core alignment logic unit-tested, live ElevenLabs call untested (no API key) |
| `06_video_editing/joining/`, `/merging/`, `/effects/` | design docs only, no code |
| `06_video_editing/captions/` | built and moved (`caption_build.py`) - tested end-to-end including real ffmpeg/libass rendering |
| `07_export/`, `upload/` | not built |

## Conventions that apply across every stage

See `CLAUDE.md` for the full list (hard gates stay hard gates, dependencies
stay minimal, grep-and-fix every reference when a stage moves, etc.) -
kept there rather than duplicated here, since those are about *how to
work in this repo*, not *what the pipeline does*.
