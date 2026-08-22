# 07_export

**Input:** `data/<slug>/<slug>_master.mp4` (from `system/06_video_editing/`'s
`compose_final.py`).
**Output:** `data/<slug>/exports/{facebook_reels,tiktok}.mp4` + a printed
spec check.
**Script:** `export.py`

## What this stage does today

A spec check plus a straight copy per platform - **not a re-encode**.
`06_video_editing` already renders `1080x1920` `h264`/`aac`, which is what
both Facebook Reels and TikTok expect today, so there's no real
per-platform transcoding work to do yet.

## Why one file, for now

The original project plan expected "likely one master 9:16 render serves
all targets with light re-encoding" - that's held up so far: nothing about
either platform's current basic format needs (`h264`, `aac`, vertical,
mp4 container) differs enough to justify two different encodes. This
stage exists so that stops being true painlessly the moment it changes
(a platform starts requiring a different bitrate ceiling, a different
container quirk, etc.) - `check_spec()` and the per-platform loop are both
built to make adding a real transcode path for one platform a small change,
not a rewrite.

## The spec check is a snapshot, not a promise

`export.py`'s `check_spec()` warns (never blocks) on:
- video codec isn't `h264`
- aspect ratio isn't close to `9:16`
- duration is over a conservative `180s` sanity threshold

**These thresholds will go stale.** Facebook Reels and TikTok have both
changed duration limits and format requirements more than once, and this
project doesn't call either platform's API to check current limits live -
re-verify against each platform's own published specs before trusting this
check on anything unusual (a much longer recap, an oddly-shaped source
film, etc.). Treat a clean run here as "nothing obviously wrong," not "this
platform will definitely accept it."

## How to run it

```
python3 system/07_export/export.py <slug>
```
Requires `system/06_video_editing/compose_final.py <slug>` to have already
run.

## Open questions

- Real per-platform transcoding (different bitrate/codec settings) isn't
  built - add it here, per platform, the moment one is actually needed.
- Caption-burn-in vs. platform-native captions - this project always burns
  captions in (see `06_video_editing/captions/captions.md`), so there's no
  separate "captions off" export variant. Revisit if a platform's own
  caption feature ever becomes preferable to burned-in captions.
