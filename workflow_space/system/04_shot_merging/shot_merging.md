# 04_shot_merging

**Input:** `data/<slug>/shots_spec.json` + `data/<slug>/shots/*.mp4` (from `system/03_shots/`).
**Output:** `data/<slug>/shot_merging/merge_spec.json` + one or more merged
sequences.
**Script:** `shot_merging.py` - built and tested; also runs per-part via
`--part N` (see "Multi-part" below).

## What this stage does

`03_shots` gives you a pile of separately-cut clips, one per narration
beat, in beat order, each still its own file. This stage's job:

1. **Cut** - copies those clips into this stage's own `cut/` folder. A
   passthrough today (no additional trim/prep logic yet), but it's a
   stable place to add real per-shot preparation later without ever
   touching `03_shots`'s original output, and it makes progress visible.
2. **Merge** - concatenates the prepared clips together into one
   continuous sequence via ffmpeg's concat demuxer (a fast stream copy,
   not a re-encode - safe since every shot was already encoded with the
   same settings by `shots.py`).

The merged output, plus `merge_spec.json`'s ordered shot list (each
carrying its beat number and real transcript line), is what feeds
`system/05_voice/`'s downstream compose stages - the narration was already
written and approved before this sequence was assembled, so there's
nothing left to validate against footage here; this stage just trusts
`shots_spec.json`'s order as ground truth.

## Status

Built and tested (see "Testing" below): every cut shot goes into one
merged sequence, in `shots_spec.json`'s beat order (`mode: "full"` in
`merge_spec.json` - a part's shot sequence is still just one sequence,
from this stage's own perspective; "multi-part" now means *running this
stage once per part*, not this stage itself outputting multiple sequences
- see "Multi-part" below).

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
    merge_spec.json     # which shots (with their beat numbers) went into this merged sequence, in what order
```
(Under `--part N`, this whole layout lives inside `data/<slug>/parts/part_N/` instead - see "Multi-part" below.)

Splitting `cut/` and `merged/` into their own subfolders is deliberate -
you can see exactly how far a given movie has gotten (clips prepared but
not yet merged vs. a finished sequence) just by looking at the folder,
without needing to read a status file.

## Multi-part

Every movie is now a multi-part series by default (see
`system/02_script/script.md`'s master-then-parts flow) - `system/02_script/
split_into_parts.py` decides the grouping (natural story/act breaks, not
fixed or equal length), not this stage. Once parts exist
(`data/<slug>/parts/part_N/`), this stage just runs once per part:
```
python3 system/04_shot_merging/shot_merging.py <slug> --part N
```
producing that part's own independent `shot_merging/` folder - its own
`cut/`, `merged/sequence_1.mp4`, `merge_spec.json`. No cross-part logic
here at all; each part is, from this stage on down through export, a
completely ordinary single-sequence movie-let. Omitting `--part` still
works exactly as before, for the rare single-video case.

## Open questions still open (deferred - "we'll decide later")

- **Hard cuts only, or transitions between shots?** Hard cuts are simpler
  and match the genre's usual style, and are what the current `merge`
  step produces (a plain concat, no transition logic) - worth confirming
  this stays the answer before building anything fancier.
- **Audio in the merged sequence** - currently whatever was in each shot's
  original clip stays as-is (concat doesn't touch audio). Whether that
  gets kept, muted, or ducked once video editing exists is that stage's
  call, not this one's.
