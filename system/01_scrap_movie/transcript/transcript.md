# 01_scrap_movie / transcript

The other half of stage 1 - not "what happens in this movie" (that's
`../movie/`, from Wikipedia), but **exactly when a line is said**, for a
movie file *you* already have. A timestamped transcript is what lets a
later stage find "the scene where Neo takes the pill" in your actual movie
file and know precisely where to cut, instead of you scrubbing through a
two-hour file by hand.

**Input:** a movie file you supply yourself, dropped into
`raw_footage_library/<film-slug>/` (see the project's top-level `README.md`).
**Output:** `data/<slug>/transcript.json` - a list of `{text, start, end}`
lines, plus `transcript_source.json` recording which method produced it.
**Script:** `transcript.py`.

This only ever runs against a file you already possess. It's a personal
editing aid - the transcript is a local working file used to help pick
clips for *your own* recap, not something generated to redistribute on its
own. That's the line between this and the "download any movie transcript
you want" idea from earlier, which I'm not building.

## Three ways to get it, in order of preference

### 1. Pull the subtitle track already embedded in the file (free, instant, most accurate)

A lot of movie files already ship with a subtitle stream inside the
container. `ffprobe` can check for this in under a second:
```
ffprobe -v error -select_streams s -show_entries stream=index,codec_name -of json movie.mkv
```
If a subtitle stream shows up, `ffmpeg` pulls it straight out as an `.srt`,
already perfectly timestamped, no processing needed:
```
ffmpeg -i movie.mkv -map 0:s:0 subs.srt
```
This is the best case - always check for this first before doing anything
more expensive.

### 2. Fetch subtitles from OpenSubtitles.com's API (free tier, no ripping/transcribing at all)

This directly answers your question - **yes**, this is a real, legitimate,
free option. OpenSubtitles.com runs a public REST API built for exactly
this workflow: you hash the movie file you already have, send that hash to
their API, and it returns a matching subtitle file uploaded by someone
else who already transcribed that exact release. This is the same
mechanism Kodi, Plex, Jellyfin, and Bazarr all use under the hood to
auto-fetch subtitles for your media library - it's a sanctioned, ToS-legal
use case, not a scrape.

- Free tier: a limited number of downloads per day, no cost, needs a free
  account + API key (`https://www.opensubtitles.com/en/consumers`).
- Match quality depends on whether anyone's uploaded subs for your exact
  file's hash/release - very likely for anything mainstream, less likely
  for something obscure.
- If no hash match, falls through to option 3.

(Deliberately not building anything against Subscene or similar - no
official API, and scraping them sits on much shakier legal ground than a
purpose-built, ToS-sanctioned API.)

### 3. Transcribe it yourself with Whisper (free, local, fallback of last resort)

Only reached if neither of the above found anything. Whisper (OpenAI's
speech-recognition model) listens to the movie's audio track and generates
a timestamped transcript from scratch.

- **Runs locally** - the audio never leaves your machine, no per-minute
  cost.
- **Real compute cost** - a 2-hour film is real work; on CPU this can take
  a while, a GPU speeds it up a lot.
- Needs a real dependency added (`openai-whisper` or the faster
  `faster-whisper` package, plus a downloaded model file) - the first
  non-trivial dependency this project would add, worth confirming before
  installing it.

## Status

`transcript.py` is written. Option 1 (embedded subtitle extraction) is
tested end-to-end and works - built a synthetic test movie with a
subtitle track muxed in, ran the real script against it, got correct
timestamped output. Option 2 (OpenSubtitles) is implemented against their
published API shape but **not live-tested** - no account/key to try it
against. Option 3 (Whisper) is a stub that exits with a clear message
rather than doing nothing silently.

## Open questions still open

- **Local Whisper vs. skip straight to it, no OpenSubtitles step** - if you'd
  rather not sign up for an API key, we can go straight to option 1 -> 3 and
  skip option 2 entirely.
- **Which Whisper package/model size**, if we get to option 3 - bigger
  models are more accurate but slower; this trades off against how long
  you're willing to wait per movie.
- Still need a real movie file to test options 1-2 against something
  actually real, not a synthetic test file.
