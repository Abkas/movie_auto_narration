# 06_video_editing / effects

**Input:** `merging/`'s `mixed.mp4` (timeline + final audio).
**Output:** the same timeline with visual polish applied.
**Script:** `effects.py` - built and tested against a real movie.

## What this stage does, scoped minimal on purpose

Whatever visual work the footage needs beyond a raw mixed timeline.
Deliberately scoped minimal - it's easy to keep adding to an effects list,
harder to walk one back once other stages assume it exists.

- **Canvas fit - always applied, default is now "contain" (letterboxed).**
  Scales each shot down to fit fully inside a 1080x1920 vertical canvas
  and pads the leftover space with black bars - `scale=...:force_original_
  aspect_ratio=decrease,pad=...:(ow-iw)/2:(oh-ih)/2:color=black`. Started
  as a "cover" fit instead (fills the frame, crops the overflow, same
  pattern as the sister project's `compose_video.py`) but switched after
  watching real movie-recap channels on TikTok do the same letterboxed
  thing for the same reason: cropping a widescreen movie frame to fill a
  vertical phone screen can cut off the exact face/action a beat is
  narrating, where a full uncropped frame with bars above/below reads as
  more "authentic" to the source film and leaves clean space for captions
  instead of covering picture. `--fit cover` restores the old crop-to-fill
  behavior for a clip whose own aspect ratio is already close to 9:16
  (letterboxing it would just add thin, pointless bars).
- **Watermark - OFF by default.** No logo asset exists yet, so there's
  nothing to overlay by default. `--watermark-text` turns on a simple
  translucent corner text watermark (`drawtext`, not an image overlay) if
  you want one for testing - a real logo image overlay is a separate,
  later addition once an actual asset exists.
- **No transitions** - hard cuts only, confirmed as the starting scope per
  this doc's own earlier recommendation. `joining/`'s concat already
  produces hard cuts; this stage never touches shot boundaries.

## Tested against real data

Ran end-to-end against a real 4:3 source film under the original
cover-fit default - confirmed via `ffprobe` and a visual frame check that
the output canvas was exactly 1080x1920 and the footage filled it
edge-to-edge (no black bars), with captions (`captions/`, burned in after
this stage) rendering correctly on top. Re-verified again after switching
the default to contain/letterboxed (Oldboy test run) - same canvas size,
picture now centered with black bars top/bottom instead of cropped,
captions still land correctly in the lower third on top of the bars.

## Open questions

- **Real logo watermark** - `--watermark-text` exists for a quick text
  mark; an actual image-based logo overlay (translucent, corner-placed,
  same layering the sister project uses) isn't built - add it once a real
  logo asset exists, not speculatively.
- **Zoom/pan (Ken Burns-style movement)** - not built, not currently
  planned; revisit only if hard cuts + cover-fit end up feeling too static
  once real output has actually been watched back.
