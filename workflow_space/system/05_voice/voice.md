# 05_voice

**Input:** approved `data/<slug>/script.md`.
**Output:** `data/<slug>/narration.mp3` + `data/<slug>/narration_timestamps.json`.
**Script:** `tts_generate.py` - built, moved, and now tested against a real
live ElevenLabs call (see Status below).

## What this stage does

Turns the approved narration script into actual spoken audio, with
word-level timing so later stages know exactly when each word is said.

1. **Gate check** - refuses to run unless `script_status.json` says
   `"approved"`. This is a hard gate on purpose: this step costs real
   ElevenLabs credits, so it shouldn't fire against a script you haven't
   actually read yet.
2. **One request, not one per beat** - every beat's narration line gets
   joined into a single block of text and sent to ElevenLabs'
   `/text-to-speech/{voice_id}/with-timestamps` endpoint as one call. This
   is deliberate: generating each beat separately and stitching the audio
   together afterward would leave audible seams - the voice model's
   pacing/emphasis only flows naturally across beat boundaries if it reads
   them as one continuous passage.
3. **Character alignment -> word timing -> beat timing** - ElevenLabs
   returns character-by-character timestamps, not word-level ones. This
   stage groups characters into words (splitting on whitespace), then maps
   each word back to the beat it came from using the character offset
   recorded when the beats were joined in step 2. The result:
   `narration_timestamps.json`'s `words` list (every word's start/end) and
   `beats` list (each beat's overall start/end, derived from its first and
   last word).

## Config

- `ELEVENLABS_API_KEY` in the project root's `.env` file (primary) - see
  `system/shared/credentials.py`. The older
  `~/.config/movie-narration-generator/elevenlabs.json` (`{"api_key": "..."}`)
  still works too, as a fallback if the env var isn't set.
- `system/05_voice/voice_profile.json` (this folder, not `.env`, since it's
  a creative setting, not a secret) - `voice_id`, `model_id`,
  `stability`/`similarity_boost`/etc. Defaults to a premade ElevenLabs
  "storyteller" voice (George).

## Status

The character-to-word-to-beat alignment math was originally unit-tested
against a synthetic ElevenLabs-shaped payload. **Now also live-tested for
real**: ran against a real 18-beat, ~300-word approved script, got back
94.3s of narration audio plus word/beat timestamps - confirmed the real
API response shape matches what this was built against, word count
matched the script exactly, and beat boundaries were non-decreasing and
covered the full narration duration with no gaps or overlaps.

## Unaffected by which order the pipeline runs in

This stage's mechanics don't care whether `script.md`'s beats were written
before or after any footage exists - it only ever reads the beats and
their narration text. That's why it depends only on `02_script`'s
approval, not on `03_shots`/`04_shot_merging` having run at all (see
`pipeline.md`'s stage-dependency note) - it can in principle run any time
after the script is approved, in parallel with shot selection. The
beat-to-word timing this stage produces becomes useful once shots exist,
since `06_video_editing/joining/` matches each shot's on-screen duration
to its own beat's actual spoken length - but that's downstream work, not
something this stage needs to know about.

## Caveats

- ElevenLabs' non-timestamped character limits aren't a real concern here
  - a 45-90s recap is a few hundred words, well under typical per-request
  limits.
- Retries only happen on 5xx/connection errors, not 4xx - a bad request or
  invalid key fails immediately with the real error rather than retrying
  something that will fail the same way three times.
