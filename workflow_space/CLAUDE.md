# movie_auto_narration_fb - conventions for working in this repo

Movie recap videos with AI narration, for Facebook Reels / TikTok
(multi-platform later).

**Read `pipeline.md` (project root) before working on any stage.** It's
the authoritative description of the workflow's order and why it's
shaped that way - in particular, why the pipeline runs narration-first,
shots-second (the second of two deliberate pivots on this question; see
that file for the full reasoning before assuming something's a bug).
`README.md` has setup instructions. Each stage's own `.md` file (next to
its code, in `system/<NN_stage>/`) has that stage's implementation detail.
This file is for conventions that span *multiple* stages - edit the
relevant stage's own doc for anything stage-specific, not this file.

## Everything lives inside `system/` - nothing else

There is no top-level `scripts/` or `config/` folder anymore - every
stage's code, docs, and config sit inside that stage's own
`system/<NN_stage>/` folder. Cross-cutting code that isn't owned by a
single stage (`status.py`) lives in `system/shared/`. The only things that
stay outside `system/` on purpose are `data/` and `raw_footage_library/` -
per-movie runtime output/input, not pipeline definition - plus `upload/`,
kept separate as its own top-level concern (see the hard-gates note
below).

**Keep it that way whenever you add or move something:**

1. Put the file(s) inside the relevant `system/<NN_stage>/` folder (or a
   sub-folder of it, like `06_video_editing/captions/`), write/update that
   stage's own `.md` doc.
2. Fix `ROOT`'s parent-count in the moved file to match its actual nesting
   depth under `system/`.
3. `grep -rn` the whole project for the old path and fix every reference -
   docstrings, other scripts' `sys.path.insert`/imports, other stages'
   docs, `pipeline.md`'s status table, `README.md`'s setup section. Don't
   leave stale paths behind; this has bitten past moves more than once.
4. Whichever script imports the moved one needs `sys.path.insert` pointed
   at the new folder (see `system/03_shots/shots.py`'s import of
   `transcript.py`, or `system/05_voice/tts_generate.py`'s import of
   `system/shared/status.py`, for the pattern).
5. Re-run whatever real test exists for that stage (not just `py_compile`)
   before calling it done - every stage built so far has been verified
   against real or synthetic data, not just read over.

**The `--part N` pattern.** Every stage from `system/03_shots/` through
`system/07_export/` accepts an optional `--part N` flag, resolving to
`data/<slug>/parts/part_N/` instead of the movie's flat folder - the whole
multi-part feature is this one resolution swap repeated per stage, not a
restructuring of any stage's actual logic (see `pipeline.md`). A stage
that also needs a shared, movie-wide file (the transcript, the usage
ledger) reads that from the movie-level directory regardless of `--part` -
`system/03_shots/shots.py` is the reference example (`movie_dir` vs.
`work_dir`, and the true slug threaded separately for
`raw_footage_library/<slug>/` lookups). Follow this same split when adding
anything new to a stage that already has `--part`.

**Hard gates stay hard gates.** The voice stage refuses to run against an
unapproved `script.md` - don't "helpfully" auto-approve or skip the check,
even for testing; costs real API credits and the whole point is a human
reads the script before it's spoken. Any future upload script must follow
the sister project's convention: **never invoked automatically by another
script**, only by explicit CLI/dashboard action, same as
`video_astrellee_generator/scripts/youtube_upload.py`.

## Formats that are load-bearing across multiple stages

Documented in more depth in their origin stage's own `.md`, but touch
enough other files that changing them means updating all dependents:

- **`script.md`'s beat format** (`## Beat N` / `narration:` / `scene:` /
  `duration_hint:` / `grounding:` / `shot:`) - written by
  `system/02_script/`, parsed by `script_generate.parse_script()`. There
  are always two layers of it now: the MASTER (`data/<slug>/script.md`,
  the whole movie, planning-only) and each part's own
  (`data/<slug>/parts/part_N/script.md`, produced by `split_into_parts.py`)
  - identical shape, `parse_script()` doesn't care which it's reading.
  `grounding:` (a quote from the transcript, required on any beat with a
  specific footage moment) is what `system/03_shots/` matches against the
  transcript to find and cut real footage - it replaced `keywords:`
  (comma-separated, unused) from the old script-first order, same field
  slot in the parser, revived for its originally-intended job. A part's
  recap beat reuses an earlier part's own `grounding:` quote verbatim,
  rather than inventing a new one, so the same real moment gets found and
  re-cut. `shot:` is never written by `system/02_script/` (no footage
  exists yet at that stage) - it only ever shows up on a script approved
  under the previous footage-first order. Which narrative structure/tone
  a script gets written in is a separate, swappable concern from this
  format - see `system/02_script/styles/` (a style changes ordering/voice,
  never the beat shape above). Full detail: `system/02_script/script.md`.
- **`transcript.json`** (`{"source", "lines": [{"text", "start", "end"}]}`)
  - built by `system/01_scrap_movie/transcript/transcript.py`, consumed by
  both `system/02_script/` (full transcript, for understanding + grounding)
  and `system/03_shots/shots.py` (matching + cutting). Full detail:
  `transcript.md`.
- **`shots_spec.json`** (per-shot: beat number, transcript line, clip
  window, source file, in beat order) - built by `system/03_shots/shots.py`,
  consumed by `system/04_shot_merging/`. Full detail:
  `system/03_shots/shots.md`.
- **`narration_timestamps.json`** (`{"duration", "words": [{"text",
  "start", "end"}], "beats": [{"number", "start", "end", "text"}]}`) -
  built by the voice stage, consumed by the captions stage and eventually
  the real compose stage.

## Reuse the sister project, don't reinvent it

`../video_astrellee_generator/scripts/` already has proven, adapted-not-
copied-verbatim-here-yet code for:
- `pipeline.py` - yt-dlp download + retry logic, temporal-variance crop
  detection (deliberately avoids ffmpeg's built-in `cropdetect` - see its
  docstring for why)
- `compose_video.py` - the `filter_complex` composition pattern (canvas,
  cover-fit scaling, audio ducking, watermark layering)
- `youtube_auth.py` - the `~/.config/<app-name>/` credential convention this
  project originally followed for `elevenlabs.json`/`llm.json`/`opensubtitles.json`;
  now the fallback behind a project-root `.env` file (primary - see
  `system/shared/credentials.py`), since `.env` isn't a sister-project
  convention worth crediting a source for
- `status.py` - copied here verbatim, powers a future dashboard

When building the real `06_video_editing/joining` (or anything that needs the
sister project's crop-detection/compositing tricks), start from those
files, not from scratch - note in this project's version what changed and
why, the way `tts_generate.py`'s docstring notes its audio-mix default is
deliberately reversed from the sister project's (narration is the
dominant track here, not the clip's own sound).

## Dependencies stay minimal on purpose

Wikipedia, ElevenLabs, and OpenSubtitles are all called via plain `urllib`
REST requests, not SDKs - matches the sister project's bias (see its
README's yt-dlp-as-system-tool reasoning). Don't add `requests`, the
`elevenlabs` SDK, or an LLM SDK unless a concrete need shows up that
stdlib genuinely can't cover - `script_generate.py`'s optional
`anthropic`/`openai` imports are lazy (only imported if `llm.json` is
actually configured) for exactly this reason. Whisper (for
`transcript.py`'s un-implemented fallback step) would be this project's
first real dependency if it gets added - confirm with the user first,
don't add it silently.

## Footage sourcing - keep the risk visible, don't paper over it

`03_shots/` cuts short clips per matched beat, never the whole file, and
tracks cumulative seconds used per source movie (`shots_usage.json`) so
exposure stays visible rather than accumulating silently. Full-film
downloads (`downloadvideo` -> `raw_footage_library/`, `archive_download.py`)
are permitted - the user has confirmed they're supplying/sourcing this
footage themselves. See `README.md`'s "A note on footage sourcing" for the
full reasoning; this paragraph previously said full-film downloads were
never to be automated, revoked by the user on 2026-08-22.
