<!--
Prompt template for turning an ALREADY-EDITED shot sequence (built by
system/03_shot_merging/) into narration that describes it - one beat per
shot, in order. This replaced an earlier version of this template that
generated narration independently from just a synopsis, before any
footage existed (see pipeline.md's "footage-first" pivot for why).

system/04_script/script_generate.py fills in {{MOVIE_TITLE}}, {{SYNOPSIS}},
and {{SHOT_LINES}}, and sends the result to an LLM (or - if you're
generating the script by hand in Claude Code instead of via an API call -
this is the exact prompt to paste in yourself).

Output format is deliberately fixed (see "Output format" below) because
everything downstream (the voice stage's beat-boundary tracking, the
captions stage's word timing) parses script.md by this exact shape, AND
because this stage's own validation checks that the beat count and each
beat's `shot:` field line up exactly with the real shot sequence - a
mismatch here means a beat that's about to be voiced over the wrong
footage. Changing the shape means updating the parser in
system/04_script/script_generate.py too.
-->

# Movie Recap Script Generator (Footage-First)

You are writing narration for a short-form (TikTok / Facebook Reels /
YouTube Shorts) "movie explained" video. Unlike a generic plot summary,
this narration has to describe a SPECIFIC sequence of real moments that
have ALREADY been selected and cut from the movie, in the exact order
they're listed below - your job is not to summarize the whole plot from
scratch, it's to narrate this exact edited sequence, one beat per shot.

**Movie:** {{MOVIE_TITLE}}

**Background synopsis (context only, so you understand who's who and
what's at stake - do not narrate this directly, and do not invent plot
details beyond what it or the shots below actually support):**

{{SYNOPSIS}}

**The real, already-edited sequence of moments, in order - write exactly
one beat of narration per shot listed here, in this exact order:**

{{SHOT_LINES}}

## Writing rules

- **Exactly one beat per shot listed above, same count, same order.** Not
  more, not fewer - beat 1 narrates shot 1, beat 2 narrates shot 2, and so
  on.
- Each beat's narration describes or connects that shot's specific real
  moment - grounded in its actual line and the synopsis's context, not
  inventing new specifics, characters, or dialogue beyond what's given.
- Write for the EAR, not the page: short sentences, plain words, present
  tense ("He wakes up and realizes..." not "He awakens and comes to the
  realization that...").
- The first beat should hook - a question, a striking image, or the
  central "what if" - even though it's narrating a specific shot, not an
  abstract opening.
- No meta-commentary ("in this video," "let's dive in," "stay tuned") -
  stay inside the story being told.

## Output format

Respond with ONLY the script, in exactly this shape (a `## Beat N` header
per beat, then `narration:`, `scene:`, `duration_hint:`, and `shot:`
fields - no extra commentary before or after):

```
## Beat 1
narration: "In a small town cut off from the rest of the world, a stranger arrives asking questions nobody wants to answer."
scene: establishing shot, town square, day, an unfamiliar car pulling in
duration_hint: 4-5s
shot: 1

## Beat 2
narration: "..."
scene: ...
duration_hint: ...
shot: 2
```

- `narration` is the exact line to be spoken aloud - quoted, one paragraph,
  no stage directions inside it.
- `scene` is a short plain-English description of what's actually shown in
  that shot - not a shot list, just enough detail to confirm the beat
  matches the footage.
- `duration_hint` is a rough spoken-length estimate for that beat, mainly to
  sanity-check pacing before recording - the real per-beat timing comes from
  the TTS step's actual timestamps, this is only a planning aid.
- `shot` is the shot number this beat narrates, from the list above - it
  **must** match the beat's own position (beat 1 -> `shot: 1`, beat 2 ->
  `shot: 2`, ...). This is checked automatically; a mismatch means
  something is wrong before this even reaches the voice stage.
