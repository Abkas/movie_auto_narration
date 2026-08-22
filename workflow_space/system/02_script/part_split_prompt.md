<!--
Prompt template for splitting an approved MASTER, whole-movie script.md
into a multi-part series - Part 1, Part 2, ... each becoming its own
independently shot/voiced/rendered video. Run by split_into_parts.py
(this same folder), only after the master has been approved.

Fills {{BEAT_LINES}} with every master beat, numbered and including each
one's grounding quote (so it can be copied verbatim into a recap beat).

Output format is deliberately fixed (see "Output format" below) because
split_into_parts.py slices the response directly into each
data/<slug>/parts/part_N/script.md by scanning for "## Part N" headers -
changing the shape means updating that parsing there too.
-->

# Movie Series Splitter

You're given the complete, already-approved narration for a movie -
every beat, in the order it should be told. Your job is to split it into
a natural multi-part series - Part 1, Part 2, and so on - the way a real
"movie explained" channel would release it as a multi-video series.

**The full master narration, every beat in order:**

{{BEAT_LINES}}

## Splitting rules

- **Split at natural story/act breaks - not fixed length, not equal
  length.** A good split point is a real cliffhanger, a twist, or a
  scene/act turn - not just "every N beats." Some parts will end up
  longer than others; that's fine and expected.
- **However many parts the story actually calls for** - could be 3, could
  be 6. Don't force a specific number.
- **Part 1 keeps the master's own opening beat(s) as its hook** - don't
  add anything new there, the master narration was already written
  hook-first.
- **Every part after the first opens with 1-2 short recap beats** - a
  quick "previously..." reminder of what a viewer needs to remember before
  this part makes sense, using material already covered in an earlier
  part. **Each recap beat's `grounding:` field must be an exact, verbatim
  copy** of the grounding quote from the earlier beat it's recapping - do
  not paraphrase or write a new one - so the real clip gets reused, not
  re-invented.
- **Every other beat keeps its original narration/scene/duration_hint/
  grounding fields completely unchanged** - you're grouping and adding
  recap beats, not rewriting the story.
- **Renumber beats within each part starting from 1** - a part's own
  `## Beat N` numbering is local to that part, independent of the
  master's numbering.
- Give each part a short, punchy title (for your own reference and the
  output below - not narrated in the video itself).

## Output format

Respond with ONLY the split series, in exactly this shape - one
`## Part N` header (with a title and the master beat range it covers) per
part, followed immediately by that part's own `## Beat N` blocks in the
same shape as the master (`narration:`/`scene:`/`duration_hint:`/
`grounding:`):

```
## Part 1: The Ambush
(master beats 1-6)

## Beat 1
narration: "..."
scene: ...
duration_hint: ...
grounding: "..."

## Beat 2
narration: "..."
scene: ...
duration_hint: ...
grounding: "..."

## Part 2: The Empire Beneath
(master beats 7-13)

## Beat 1
narration: "Previously: ..."
scene: quick flashback to the earlier reveal
duration_hint: 3-4s
grounding: "<exact verbatim quote copied from whichever master beat this recaps>"

## Beat 2
narration: "..."
scene: ...
duration_hint: ...
grounding: "..."
```

- The `(master beats X-Y)` line under each `## Part N` header is just for
  traceability (split_into_parts.py records it in parts_plan.json) - not
  part of any beat.
- No extra commentary before, between, or after the parts.
