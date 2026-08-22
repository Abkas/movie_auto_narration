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
this workflow. Two sub-steps, in order:

**2a. By file hash** - you hash the movie file you already have, send that
hash to their API, and it returns a matching subtitle file uploaded by
someone else who already transcribed that exact release. This is the same
mechanism Kodi, Plex, Jellyfin, and Bazarr all use under the hood to
auto-fetch subtitles for your media library - it's a sanctioned, ToS-legal
use case, not a scrape. Highest confidence when it hits, but it only hits
if your file is byte-identical to something already uploaded - a
re-encoded or re-muxed copy (a YouTube rip, a transcode) won't match
anything even if it's genuinely the same movie.

**2b. By title, if the hash search comes up empty** - a free-text search
against OpenSubtitles' catalog (using the movie's title, from
`--title`/`synopsis_source.json`/de-slugified fallback - see
`transcript.py`'s `resolve_title()`), picking whichever result has the
most downloads as a reasonable proxy for "correct and commonly used."
**Lower confidence than a hash match** - it's matching by title, not
verifying it's the same cut/release, so line timing could genuinely be
off (a different regional cut, extended edition, etc.). Recorded as
`opensubtitles_title_search` in `transcript_source.json`, distinct from a
real hash match's plain `opensubtitles`, so that lower confidence stays
visible rather than silently blended in - **spot-check timing** before
treating it as ground truth, same caveat as ASR output below.

- Free tier: a limited number of downloads per day, no cost, needs a free
  account + API key (`https://www.opensubtitles.com/en/consumers`).
- Match quality for 2a depends on whether anyone's uploaded subs for your
  exact file's hash/release - very likely for anything mainstream, less
  likely for something obscure or a re-encoded rip. 2b's odds are much
  better for anything with an official release, since it's not tied to one
  specific file's exact bytes.
- If both come up empty, falls through to option 3.

(Deliberately not building anything against Subscene or similar - no
official API, and scraping them sits on much shakier legal ground than a
purpose-built, ToS-sanctioned API.)

### 3. archive.org's own auto-generated subtitle (only for films from `archive_download.py`)

Only applies if the movie came from
[`../movie/archive_download.py`](../movie/archive_download.py) - its
`raw_footage_library/<slug>/source.json` records the archive.org
identifier, which this step reads to check that same item's own file
listing for a standalone `.srt`. archive.org runs its own speech-recognition
on uploaded video and often publishes a companion `"<name>.asr.srt"` even
when nothing's muxed into the video container itself (which is why option 1
can miss it). Machine-generated, so **read it over like any ASR output** -
lower accuracy than options 1-2, but free and instant, which is why it's
tried before Whisper rather than after. Doesn't apply at all if you
supplied the movie file yourself (no `source.json` to check).

### 4. Transcribe it yourself with Whisper (free, local, fallback of last resort)

Only reached if none of the above found anything. Whisper (OpenAI's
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

`transcript.py` is written and **tested against a real movie file for the
first time this session** (previously only synthetic test data). Options 1
and 2 were already tested (option 1 end-to-end with a synthetic subtitle-
muxed file; option 2 was live-tested for the first time here too - the
OpenSubtitles API call itself worked correctly, just no hash match for this
particular archive.org transcode). Option 3 (archive.org's own ASR
subtitle) is new this session and found and fixed a real bug: archive.org's
`.asr.srt` doesn't always zero-pad milliseconds to 3 digits (e.g. `,77`
meaning `.770s`, not `.077s`) - `parse_srt()`'s regex required exactly 3
digits, so every block silently failed to match and the whole file parsed
to zero lines. Fixed to accept 1-3 digit millisecond fields and right-pad
them before converting. Re-tested against the same real file afterward:
452 lines, timestamps non-decreasing throughout, covering the film's real
~75-minute runtime. Option 4 (Whisper) is still a stub that exits with a
clear message rather than doing nothing silently.

## Open questions still open

- **Which Whisper package/model size**, if we get to option 4 - bigger
  models are more accurate but slower; this trades off against how long
  you're willing to wait per movie.
- Option 3's ASR output is machine-generated and can have real
  transcription errors (misheard words, run-on sentences) - worth a human
  read-over before treating it as ground truth for shot selection, same
  caveat as any ASR/Whisper output.
  actually real, not a synthetic test file.

## Option 2b (title search) - added, not yet live-tested

Added to unblock movies with no embedded subtitles and no hash match (e.g.
a YouTube rip/re-encode) without reaching for Whisper. Implemented against
OpenSubtitles' documented `/subtitles?query=` search shape, reusing 2a's
existing download/parse code (`download_opensubtitles_file()`) - not yet
confirmed against a real API response, since the specific real-world case
that prompted this (a 2025 release with no hash match) also came up empty
on the title search itself when tried for real - likely because
OpenSubtitles' catalog just doesn't have that title yet, not a code bug,
but the *success* path (a real title match downloading and parsing
correctly) is still unverified against live data.
