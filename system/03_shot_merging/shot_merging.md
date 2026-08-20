# 03_shot_merging

**Input:** `data/<slug>/shots_spec.json` + `data/<slug>/shots/*.mp4` (from `system/02_shots/`).
**Output:** one or more finished, merged clip sequences - what `system/04_script/`
narrates over.
**Script:** not built yet - this is the design doc, same as every other
stage started here before its code did.

## What this stage does

`02_shots` gives you a pile of separately-cut clips, in selection order,
each still its own file. This stage's job:

1. **Cut** - take those clips and do any final trimming/preparation each
   one needs before it's ready to sit in a finished sequence (tightening
   an in/out point, for instance) - saved into this stage's own working
   folder so nothing here mutates `02_shots`'s original output.
2. **Merge** - concatenate the prepared clips together into one
   continuous sequence (or several, if going multi-part - see below).

The merged output is what gets **pushed forward to `system/04_script/`** -
the script-writing stage narrates over this finished sequence (using its
real transcript lines, in order) rather than the separate, unmerged shots.

## Output layout (so progress is visible at every step)

```
data/<slug>/
  shot_merging/
    cut/
      shot_001.mp4    # prepared/finalized per-shot clips, ready to merge
      shot_002.mp4
      ...
    merged/
      sequence_1.mp4   # the actual finished, merged output
      sequence_2.mp4   # (only if multi-part - see below)
    merge_spec.json     # which shots went into which merged sequence, in what order
```

Splitting `cut/` and `merged/` into their own subfolders is deliberate -
you can see exactly how far a given movie has gotten (clips prepared but
not yet merged vs. a finished sequence) just by looking at the folder,
without needing to read a status file.

## The full-video vs. multi-part decision lives here

Same as before the rename: does this movie become **one** merged
sequence (a single video, start to finish) or **several** ("Part 1,"
"Part 2," ... each its own merged sequence, its own downstream script/
voice/captions/render/upload)? Still a manual, per-movie choice, decided
at this stage - not automatic.

## Open questions before this gets built

- **Grouping, if multi-part** - fixed shot count per part, or split at
  natural story breaks?
- **Hard cuts only, or transitions between shots?** Hard cuts are simpler
  and match the genre's usual style; worth confirming before building.
- **Audio in the merged sequence** - keep each shot's original movie audio
  (useful for review before narration exists), mute it, or duck it low?
  The eventual real compose stage layers AI narration over this regardless -
  this only affects what the *merged, pre-narration* sequence sounds like.
