<div align="center">

# 🎬 movie_auto_narration

**AI-narrated movie recaps, built stage by stage.**

Understand a movie from its synopsis and transcript → write AI narration that decides what story to tell → match and cut the real footage that grounds it → merge it → generate a voice → caption it → export it for Facebook Reels / TikTok.

[![Python](https://img.shields.io/badge/python-3.8%2B-blue)]()
[![Status](https://img.shields.io/badge/status-in%20development-yellow)]()
[![Pipeline](https://img.shields.io/badge/pipeline-narration--first-orange)]()
[![Format](https://img.shields.io/badge/format-9%3A16%20letterboxed-9cf)]()
[![License](https://img.shields.io/badge/license-private-lightgrey)]()

</div>

---

**This file is an index, not a manual.** Each pipeline stage has its own
doc, right next to its own code, in `system/<NN_stage>/`. When something
about a stage changes, that stage's own `.md` file is what gets edited -
not this one. Read this file for setup; read [`pipeline.md`](pipeline.md)
for the workflow's full order and reasoning; read a stage's own doc when
you're actually working on that stage.

## How it flows

```mermaid
flowchart TD
    A["🎞️ 01_scrap_movie/movie<br/>title → synopsis.md"] -.independent.-> C
    B["📝 01_scrap_movie/transcript<br/>your movie file → transcript.json"] --> C
    C["🖋️ 02_script<br/>understand the movie, write narration"] --> D
    D["✂️ 03_shots<br/>match + cut real clips per beat"] --> E
    E["🧩 04_shot_merging<br/>merge shots into sequence(s)"] --> F
    F["🔊 05_voice<br/>ElevenLabs TTS + word timestamps"] --> G
    G["🎛️ 06_video_editing<br/>join · merge audio · effects · captions"] --> H
    H["📤 07_export<br/>per-platform variants"] --> I
    I["🚀 upload<br/>explicit-only, never automatic"]
```

**Narration-first, not footage-first.** You understand the movie and
decide what story to tell *before* any footage is picked - each beat
grounds itself in a real transcript quote, then real clips get matched and
cut to fit the narration, not the other way around. See
[`pipeline.md`](pipeline.md) for the full reasoning behind this (including
why this is the *second* pivot, not the first).

## Highlights

- **Narration-first** - the whole movie gets understood (synopsis +
  full transcript) before a single clip is picked; footage is matched and
  cut to fit an already-decided narration, never the reverse.
- **Multi-part series** - one whole-movie master narration splits into a
  natural-break `Part 1, Part 2, ...` series, each independently rendered,
  with in-story recap beats linking them.
- **Pluggable narration styles** - swappable narrative structures in
  [`system/02_script/styles/`](system/02_script/styles/README.md) (a
  non-chronological cold-open-then-rewind hook, a full first-person POV,
  more to come) picked per project with `--style <name>`.
- **Every beat grounded in a real quote** - `grounding:` ties each beat to
  an actual transcript line, so footage-matching never has to guess.
- **Duration-matched cuts** - once narration audio exists, `03_shots/`
  cuts each clip to that beat's real spoken length instead of freezing a
  short clip to pad out the gap.
- **Letterboxed vertical output** - the full, uncropped movie frame
  centered on a 1080x1920 canvas by default, not zoomed/cropped to fill
  the screen and risk cutting off the action a beat is narrating.

## Setup

**1. Install ffmpeg** as a system tool (needed from the voice stage onward
for anything touching audio/video):

| OS | Command |
|---|---|
| macOS | `brew install ffmpeg` |
| Ubuntu / Debian | `sudo apt install ffmpeg` |
| Arch | `sudo pacman -S ffmpeg` |
| Windows | [ffmpeg build](https://www.gyan.dev/ffmpeg/builds/), added to PATH |

Confirm it worked: `ffprobe -version` should print something.

**2. Optional - install `yt-dlp`** if you want
[`system/01_scrap_movie/movie/archive_download.py`](system/01_scrap_movie/movie/archive_download.py)
to pull public-domain films from archive.org for you. Not needed if you
always supply your own movie files by hand.

| OS | Command |
|---|---|
| Any (pip) | `pip install yt-dlp` |
| Arch | `sudo pacman -S yt-dlp` |

**3. Copy `.env.example` to `.env` and fill in whichever keys you need:**
```
cp .env.example .env
```
`.env` is gitignored - it never gets committed. See
[`system/shared/credentials.py`](system/shared/credentials.py) for how
these get loaded (the older per-service `~/.config/movie-narration-generator/
*.json` files - e.g. `elevenlabs.json` - still work too, as a fallback, if
you'd rather keep using those).

| Key | Needed for | Get it at |
|---|---|---|
| `ELEVENLABS_API_KEY` | `05_voice/` (required) | [elevenlabs.io](https://elevenlabs.io) → Profile → API Keys |
| `LLM_API_KEY` + `LLM_PROVIDER` | `02_script/` (optional - see [script.md](system/02_script/script.md) for the no-key alternative) | Anthropic or OpenAI |
| `OPENSUBTITLES_API_KEY` (+ username/password) | `01_scrap_movie/transcript/` (optional) | [opensubtitles.com](https://www.opensubtitles.com) |

The narrator voice itself (not a secret, so it lives in the repo instead)
is set in
[`system/05_voice/voice_profile.json`](system/05_voice/voice_profile.json) -
defaults to ElevenLabs' "Adam" premade voice, swap freely per project.
Narration structure/tone is a separate choice, made via
[`system/02_script/styles/`](system/02_script/styles/README.md)
(`--style <name>`).

Nothing else needs installing yet - see [`requirements.txt`](requirements.txt)
for what each later stage will need as it gets built.

## The pipeline, stage by stage

| Stage | Doc | Input → Output |
|---|---|---|
| `01_scrap_movie/movie/` | [movie.md](system/01_scrap_movie/movie/movie.md) | movie title → `synopsis.md` (Wikipedia plot text); optionally also → a downloaded public-domain film file, archive.org only |
| `01_scrap_movie/transcript/` | [transcript.md](system/01_scrap_movie/transcript/transcript.md) | a movie file you supply → `transcript.json` (timestamped dialogue) |
| `02_script/` | [script.md](system/02_script/script.md) | synopsis + full transcript + a chosen [style](system/02_script/styles/README.md) → the master, whole-movie `script.md`, then `split_into_parts.py` → a `parts/part_N/script.md` series at natural story breaks |
| `03_shots/` | [shots.md](system/03_shots/shots.md) | a part's approved `script.md` + `transcript.json` → LLM-matched, cut clips, one per beat, each cut to its beat's real spoken length once voice has run (`--part N`) |
| `04_shot_merging/` | [shot_merging.md](system/04_shot_merging/shot_merging.md) | cut/prepare a part's shots then merge into one sequence (run once per part via `--part N`) |
| `05_voice/` | [voice.md](system/05_voice/voice.md) | approved `script.md` → `narration.mp3` + word timestamps |
| `06_video_editing/` | [video_editing.md](system/06_video_editing/video_editing.md) | `joining/`/`merging/`/`effects/`/`captions/` all built and tested → `<slug>_master.mp4`, letterboxed (`--fit contain`, the default) onto a 1080x1920 canvas |
| `07_export/` | [export.md](system/07_export/export.md) | `<slug>_master.mp4` → per-platform export variants + spec check |
| `upload/` | [upload.md](upload/upload.md) | built, explicit-only by design - posts to Facebook/TikTok, never automatic, never yet run (needs real app review) |

`01_scrap_movie/movie/` and `01_scrap_movie/transcript/` are independent
of each other and can run in either order. `05_voice/` only depends on
`02_script/`'s approval, not on `03_shots/`/`04_shot_merging/` - it can
technically run any time after the script is approved, in parallel with
shot selection, though the stages are listed here in their usual run
order. Everything else depends on the stage before it.

## ⚠️ A note on footage sourcing

Full movies/TV raise real copyright risk - Content ID claims, DMCA
takedowns, account bans, lost ad revenue. When `03_shots`/`04_shot_merging`
handle real footage: default to short clips (a few seconds) per beat
rather than long unbroken scenes, unless a source is explicitly flagged
public-domain. Track total seconds used per source film so exposure stays
visible rather than quietly piling up. Copyright status is a manual flag
you set per film, not something auto-detected. Full-film downloads
(the `downloadvideo` command, `archive_download.py`) are automated at the
user's own request - the risk above still applies per-film, it's just no
longer gated on manually placing the file yourself.

## Sister project

`../video_astrellee_generator` solves the download/crop/compose/upload
mechanics for a different content style (reposting real clips with a text
hook overlay, no narration) - `03_shots`/`04_shot_merging` and the real
`06_video_editing/joining`'s implementations are meant to adapt its
`pipeline.py` and `compose_video.py` rather than reinvent them from scratch.
