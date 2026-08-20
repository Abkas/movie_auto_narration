<div align="center">

# 🎬 movie_auto_narration

**AI-narrated movie recaps, built stage by stage.**

Pick real footage from a movie you already have → cut it → merge it → write AI narration to match what's on screen → generate a voice → caption it → export it for Facebook Reels / TikTok.

[![Python](https://img.shields.io/badge/python-3.8%2B-blue)]()
[![Status](https://img.shields.io/badge/status-in%20development-yellow)]()
[![Pipeline](https://img.shields.io/badge/pipeline-footage--first-orange)]()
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
    C["✂️ 02_shots<br/>pick + cut real clips"] --> D
    D["🧩 03_shot_merging<br/>merge shots into sequence(s)"] --> E
    E["🖋️ 04_script<br/>narrate the assembled footage"] --> F
    F["🔊 05_voice<br/>ElevenLabs TTS + word timestamps"] --> G
    G["🎛️ 06_video_editing<br/>join · merge audio · effects · captions"] --> H
    H["📤 07_export<br/>per-platform variants"] --> I
    I["🚀 upload<br/>explicit-only, never automatic"]
```

**Footage-first, not script-first.** You decide what real footage you're
using and edit it into shape *before* the AI writes a word - narration
describes what's already been cut, not the other way around. See
[`pipeline.md`](pipeline.md) for the full reasoning behind this.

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

**2. Get an ElevenLabs API key** (needed for the voice stage): sign up at
[elevenlabs.io](https://elevenlabs.io), then Profile → API Keys. Save it to:
```
~/.config/movie-narration-generator/elevenlabs.json
```
```json
{"api_key": "<your key>"}
```
The narrator voice itself (not a secret, so it lives in the repo instead)
is set in [`system/05_voice/voice_profile.json`](system/05_voice/voice_profile.json).

**3. Script generation needs an LLM**, but not necessarily an API key - see
[`system/04_script/script.md`](system/04_script/script.md) for the two ways this works.

**4. Optional, for the transcript stage:** a free OpenSubtitles.com API key
at `~/.config/movie-narration-generator/opensubtitles.json` - see
[`system/01_scrap_movie/transcript/transcript.md`](system/01_scrap_movie/transcript/transcript.md).

Nothing else needs installing yet - see [`requirements.txt`](requirements.txt)
for what each later stage will need as it gets built.

## The pipeline, stage by stage

| Stage | Doc | Input → Output |
|---|---|---|
| `01_scrap_movie/movie/` | [movie.md](system/01_scrap_movie/movie/movie.md) | movie title → `synopsis.md` (Wikipedia plot text) |
| `01_scrap_movie/transcript/` | [transcript.md](system/01_scrap_movie/transcript/transcript.md) | a movie file you supply → `transcript.json` (timestamped dialogue) |
| `02_shots/` | [shots.md](system/02_shots/shots.md) | `transcript.json` → selected, cut clips (manual review + selection) |
| `03_shot_merging/` | [shot_merging.md](system/03_shot_merging/shot_merging.md) | *design doc only* - cut/prepare shots then merge into one or more sequences; also decides full video vs. multi-part series |
| `04_script/` | [script.md](system/04_script/script.md) | *needs rework* - writes narration, but still from synopsis alone rather than the assembled sequence |
| `05_voice/` | [voice.md](system/05_voice/voice.md) | approved `script.md` → `narration.mp3` + word timestamps |
| `06_video_editing/` | [video_editing.md](system/06_video_editing/video_editing.md) | `joining/`/`merging/`/`effects/` not built; `captions/` built and tested |
| `07_export/` | *not built yet* | final render → per-platform variants |
| `upload/` | *not built yet, explicit-only by design* | posts to Facebook/TikTok - never automatic |

`01_scrap_movie/movie/` and `01_scrap_movie/transcript/` are independent
of each other and can run in either order. Everything from `02_shots`
onward depends on the stage before it.

## ⚠️ A note on footage sourcing

Full movies/TV raise real copyright risk - Content ID claims, DMCA
takedowns, account bans, lost ad revenue. When `02_shots`/`03_shot_merging`
handle real footage: default to short clips (a few seconds) per beat
rather than long unbroken scenes, unless a source is explicitly flagged
public-domain. Track total seconds used per source film so exposure stays
visible rather than quietly piling up. Copyright status is a manual flag
you set per film, not something auto-detected. This project never
downloads full copyrighted films on its own - footage sourcing assumes you
already supply the file.

## Sister project

`../video_astrellee_generator` solves the download/crop/compose/upload
mechanics for a different content style (reposting real clips with a text
hook overlay, no narration) - `02_shots`/`03_shot_merging` and the real
`06_video_editing/joining`'s implementations are meant to adapt its
`pipeline.py` and `compose_video.py` rather than reinvent them from scratch.
