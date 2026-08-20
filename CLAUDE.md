# movie_auto_narration_fb - conventions for working in this repo

Movie recap videos with AI narration, for Facebook Reels / TikTok
(multi-platform later).

**Read `pipeline.md` (project root) before working on any stage.** It's
the authoritative description of the workflow's order and why it's
shaped that way - in particular, why the pipeline runs shots-first,
script-last (a deliberate pivot from an earlier script-first design; see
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
   at the new folder (see `system/02_shots/shots.py`'s import of
   `transcript.py`, or `system/05_voice/tts_generate.py`'s import of
   `system/shared/status.py`, for the pattern).
5. Re-run whatever real test exists for that stage (not just `py_compile`)
   before calling it done - every stage built so far has been verified
   against real or synthetic data, not just read over.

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
  `duration_hint:` / `keywords:`) - written by `system/04_script/`, parsed
  by `script_generate.parse_script()`. `keywords:` is legacy from the old
  script-first order (see `pipeline.md`) - still parsed, not currently
  used by anything. Full detail: `system/04_script/script.md`.
- **`transcript.json`** (`{"source", "lines": [{"text", "start", "end"}]}`)
  - built by `system/01_scrap_movie/transcript/transcript.py`, consumed by
  `system/02_shots/shots.py`. Full detail: `transcript.md`.
- **`shots_spec.json`** (per-shot: transcript line, clip window, source
  file, in selection order) - built by `system/02_shots/shots.py`, meant
  to be consumed by `system/03_shot_merging/` (not built yet). Full detail:
  `system/02_shots/shots.md`.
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
- `youtube_auth.py` - the `~/.config/<app-name>/` credential convention
  this project's `elevenlabs.json`/`llm.json`/`opensubtitles.json` all follow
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

`02_shots/` cuts short clips per selected line, never the whole file, and
tracks cumulative seconds used per source movie (`shots_usage.json`) so
exposure stays visible rather than accumulating silently. Never build
anything that finds/downloads full copyrighted films - footage sourcing
assumes the user already supplies the file. See `README.md`'s "A note on
footage sourcing" for the full reasoning.
