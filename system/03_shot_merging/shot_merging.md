# 03_shot_merging

**Input:** `data/<slug>/shots_spec.json` + `data/<slug>/shots/*.mp4` (from `system/02_shots/`).
**Output:** `data/<slug>/shot_merging/merge_spec.json` + one or more merged
sequences - what `system/04_script/` narrates over.
**Script:** `shot_merging.py` - built and tested (full mode only; see
"Status" below).

## What this stage does

`02_shots` gives you a pile of separately-cut clips, in selection order,
each still its own file. This stage's job:

1. **Cut** - copies those clips into this stage's own `cut/` folder. A
   passthrough today (no additional trim/prep logic yet), but it's a
   stable place to add real per-shot preparation later without ever
   touching `02_shots`'s original output, and it makes progress visible.
2. **Merge** - concatenates the prepared clips together into one
   continuous sequence via ffmpeg's concat demuxer (a fast stream copy,
   not a re-encode - safe since every shot was already encoded with the
   same settings by `shots.py`).

The merged output, plus `merge_spec.json`'s ordered shot list (each
carrying its real transcript line), is what gets **pushed forward to
`system/04_script/`** - the script-writing stage narrates over this
specific, ordered sequence of real moments, one beat per shot, rather than
writing independently and hoping footage matches later.

## Status

Built and tested (see "Testing" below) - **but only "full" mode**: every
selected shot goes into one merged sequence, in `shots_spec.json`'s
selection order. Multi-part grouping (splitting shots across several
sequences - the full-video-vs-parts decision described below) is designed
but not implemented; that's a deliberate "decide later" per the project -
video editing and multi-part sequencing are being deferred until the
simpler, single-sequence path is proven end to end first.

## Testing

Verified with three solid-color synthetic clips (red/green/blue, distinct
durations) - ran the real script, confirmed the merged output's total
duration matched exactly, then pulled frames at known timestamps and
visually confirmed the color order (red -> green -> blue) landed exactly
where expected. Not just a duration check - the actual sequencing was
confirmed correct.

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

## Open questions still open (deferred - "we'll decide later")

- **Grouping, if multi-part** - fixed shot count per part, or split at
  natural story breaks? Not needed until multi-part mode is actually built.
- **Hard cuts only, or transitions between shots?** Hard cuts are simpler
  and match the genre's usual style, and are what the current `merge`
  step produces (a plain concat, no transition logic) - worth confirming
  this stays the answer before building anything fancier.
- **Audio in the merged sequence** - currently whatever was in each shot's
  original clip stays as-is (concat doesn't touch audio). Whether that
  gets kept, muted, or ducked once video editing exists is that stage's
  call, not this one's.
