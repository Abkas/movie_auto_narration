# 05_voice

**Input:** approved `data/<slug>/script.md`.
**Output:** `data/<slug>/narration.mp3` + `data/<slug>/narration_timestamps.json`.
**Script:** `tts_generate.py` - built and working, physically still sitting
in the old `scripts/` folder, pending its move into this one.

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

- `~/.config/movie-narration-generator/elevenlabs.json` - `{"api_key": "..."}`,
  the secret.
- `config/voice_profile.json` (project root, not user-config, since it's a
  creative setting, not a secret) - `voice_id`, `model_id`,
  `stability`/`similarity_boost`/etc. Defaults to a premade ElevenLabs
  "storyteller" voice.

## Status

The character-to-word-to-beat alignment math has been unit-tested against
a synthetic ElevenLabs-shaped payload and is confirmed correct. **The live
API call itself has never actually been run** - no ElevenLabs key has been
configured yet, so the one real unknown left here is whether ElevenLabs'
actual response shape matches what this was built against.

## What changes once `04_script` gets reworked

Nothing about this stage's mechanics needs to change - it only ever reads
`script.md`'s beats and their narration text, regardless of whether those
beats came from an independent synopsis-driven script (the current, old
behavior) or from narrating an edited shot sequence (the intended
behavior once `04_script`'s rework happens). The beat-to-word timing this
stage produces becomes more useful once beats correspond 1:1 to shots,
since `06_video_editing/joining/` can then match each shot's on-screen
duration to its own beat's actual spoken length - but that's downstream
work, not something this stage needs to know about.

## Caveats

- ElevenLabs' non-timestamped character limits aren't a real concern here
  - a 45-90s recap is a few hundred words, well under typical per-request
  limits.
- Retries only happen on 5xx/connection errors, not 4xx - a bad request or
  invalid key fails immediately with the real error rather than retrying
  something that will fail the same way three times.
