# 06_video_editing / effects

**Input:** `merging/`'s `mixed.mp4` (timeline + final audio).
**Output:** the same timeline with visual polish applied.
**Script:** `effects.py` - built and tested against a real movie.

## What this stage does, scoped minimal on purpose

Whatever visual work the footage needs beyond a raw mixed timeline.
Deliberately scoped minimal - it's easy to keep adding to an effects list,
harder to walk one back once other stages assume it exists.

- **Canvas fit - always applied.** Scales/crops every shot to fill a
  1080x1920 vertical canvas with a "cover" fit (fills the frame, crops the
  overflow) rather than letterboxing - same `scale=...:force_original_
  aspect_ratio=increase,crop=...` pattern as the sister project's
  `compose_video.py`. This isn't cosmetic for this project's first real
  test movie: a 1959 film is natively ~4:3, so without this step the
  output would be a small image floating in black bars, not a frame-
  filling vertical video.
- **Watermark - OFF by default.** No logo asset exists yet, so there's
  nothing to overlay by default. `--watermark-text` turns on a simple
  translucent corner text watermark (`drawtext`, not an image overlay) if
  you want one for testing - a real logo image overlay is a separate,
  later addition once an actual asset exists.
- **No transitions** - hard cuts only, confirmed as the starting scope per
  this doc's own earlier recommendation. `joining/`'s concat already
  produces hard cuts; this stage never touches shot boundaries.

## Tested against real data

Ran end-to-end against a real 4:3 source film - confirmed via `ffprobe`
and a visual frame check that the output canvas is exactly 1080x1920 and
the footage fills it edge-to-edge (no black bars), with captions
(`captions/`, burned in after this stage) rendering correctly on top.

## Open questions

- **Real logo watermark** - `--watermark-text` exists for a quick text
  mark; an actual image-based logo overlay (translucent, corner-placed,
  same layering the sister project uses) isn't built - add it once a real
  logo asset exists, not speculatively.
- **Zoom/pan (Ken Burns-style movement)** - not built, not currently
  planned; revisit only if hard cuts + cover-fit end up feeling too static
  once real output has actually been watched back.
