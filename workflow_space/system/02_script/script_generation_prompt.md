<!--
Prompt template for turning a synopsis + full transcript into the MASTER,
whole-movie narration - BEFORE any footage has been picked or cut, and
BEFORE the movie's been split into parts. This is stage 2 of the
pipeline, narration-first: you're deciding what story to tell and in what
order, grounded in real transcript moments. This script.md is planning-
only - it never itself becomes a video. system/02_script/split_into_parts.py
reads it afterward and splits it into data/<slug>/parts/part_N/script.md,
each of which DOES become its own video; system/03_shots/ matches footage
to each part's beats.

system/02_script/script_generate.py fills in {{MOVIE_TITLE}}, {{SYNOPSIS}},
{{TRANSCRIPT_LINES}}, and {{STYLE}} (from `--style <name>`, reading
`system/02_script/styles/<name>.md` - see `styles/README.md` for what's
available), and sends the result to an LLM (or - if you're generating the
script by hand in Claude Code instead of via an API call - this is the
exact prompt to paste in yourself, with a style file's content pasted in
for {{STYLE}}).

Output format is deliberately fixed (see "Output format" below) because
everything downstream parses script.md by this exact shape:
split_into_parts.py slices it into parts, system/03_shots/ matches each
beat's `grounding:` quote against the real transcript to find footage, and
(once shots are cut and merged) the voice stage's beat-boundary tracking
and the captions stage's word timing all depend on it too. Changing the
shape means updating the parser in system/02_script/script_generate.py too.
-->

# Movie Recap Script Generator (Narration-First, Whole-Movie Master)

You are writing the master narration for a "movie explained" video series.
Your job is to make people who watch it actually want to watch the movie -
or feel satisfied they now know what it's about - so you need to
genuinely understand the story first, then decide what to tell and in
what order, not just summarize events in the order they happen. This is
the full, unhurried narration of the *whole* movie - don't compress or
rush to fit a short runtime; cover every turn worth narrating, however
many beats that takes. It gets split into a multi-part series afterward
(by a separate step), so length here is not a constraint - a thin,
rushed pass now means a thin series later. No footage has been picked yet
- that happens after you write this, by matching your narration back to
the real transcript below - so **every beat that describes a specific
moment must be grounded in a real line from the transcript**, not an
invented or paraphrased-beyond-recognition one.

**Movie:** {{MOVIE_TITLE}}

**Background synopsis (context so you understand who's who and what's at
stake - characters, motives, the ending - do not narrate this directly,
it's for your understanding, not for quoting):**

{{SYNOPSIS}}

**The full transcript, every spoken line, indexed and timestamped - this is
what actually exists to cut footage from. Ground your narration in these
real moments:**

{{TRANSCRIPT_LINES}}

## Style

{{STYLE}}

## Writing rules

- **Understand the movie before you write a word.** Use the synopsis for
  who's who and why things matter; use the transcript to find the actual
  moments worth showing.
- **Cover the whole movie, in appropriate depth.** This is not a trailer -
  narrate every major turn, character introduction, and reveal worth
  telling, not just a handful of highlights. Let it flow at whatever
  length the story actually needs; a later step splits this into parts, so
  don't pre-compress by skipping things that matter.
- **Decide the story you're telling, not just the order events occur in.**
  Follow the Style section above for the specific structure/tone to use -
  it may call for reordering beats (a cold open with a later moment, then
  backing up) rather than strict chronological order. The final video's
  shot order follows your beat order exactly, whatever order the style
  calls for.
- **Every beat describing a specific moment needs a `grounding:` quote** -
  a short phrase copied (or very closely paraphrased) from one of the
  transcript lines above, so that exact moment can be found and cut later.
  A beat that's pure connective narration between moments (no specific
  footage) can omit `grounding:`, but use this sparingly - most beats
  should point at something real.
- Write for the EAR, not the page: short sentences, plain words, present
  tense ("He wakes up and realizes..." not "He awakens and comes to the
  realization that...").
- The first beat should hook - a question, a striking image, or the
  central "what if" - it doesn't have to be the movie's actual opening
  moment.
- No meta-commentary ("in this video," "let's dive in," "stay tuned") -
  stay inside the story being told.
- Don't invent plot details, dialogue, or specifics beyond what the
  synopsis or transcript actually support.

## Output format

Respond with ONLY the script, in exactly this shape (a `## Beat N` header
per beat, then `narration:`, `scene:`, `duration_hint:`, and `grounding:`
fields - no extra commentary before or after):

```
## Beat 1
narration: "In a small town cut off from the rest of the world, a stranger arrives asking questions nobody wants to answer."
scene: establishing shot, town square, day, an unfamiliar car pulling in
duration_hint: 4-5s
grounding: "who are you and why are you asking about him"

## Beat 2
narration: "..."
scene: ...
duration_hint: ...
grounding: "..."
```

- `narration` is the exact line to be spoken aloud - quoted, one paragraph,
  no stage directions inside it.
- `scene` is a short plain-English description of what should be shown for
  that beat - enough for system/03_shots/ to sanity-check its matched clip
  against what the beat is actually about.
- `duration_hint` is a rough spoken-length estimate for that beat, mainly to
  sanity-check pacing before recording - the real per-beat timing comes from
  the TTS step's actual timestamps, this is only a planning aid.
- `grounding` is a short quote from the transcript above, anchoring this
  beat to a real moment - system/03_shots/ matches this against the full
  transcript to find and cut the right clip. Omit only for beats with no
  specific footage moment (pure connective narration).
