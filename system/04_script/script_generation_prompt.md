<!--
Prompt template for turning a movie's synopsis (data/<slug>/synopsis.md) into
a beat-structured narration script (data/<slug>/script.md).

Kept as an editable file rather than hardcoded in a script, so the tone,
length, and structure of every recap can be tuned without touching Python.
system/04_script/script_generate.py reads this file, fills in
{{MOVIE_TITLE}} and {{SYNOPSIS}}, and sends the result to an LLM (or - if
you're generating the script by hand in Claude Code instead of via an API
call - this is the exact prompt to paste in yourself, synopsis included).

Output format is deliberately fixed (see "Output format" below) because
everything downstream - the voice stage's beat-boundary tracking, the
captions stage's word timing - parses script.md by this exact shape.
Changing the shape here means updating the parser in
system/04_script/script_generate.py too. (Note: this whole stage's
*input* is due for a rework per pipeline.md - the prompt currently only
uses the synopsis, not the assembled shot sequence it eventually should -
this comment is about the output shape's parsing, which is unaffected
either way.)
-->

# Movie Recap Script Generator

You are writing the narration script for a short-form (TikTok / Facebook
Reels / YouTube Shorts) "movie explained" video. The viewer has NOT seen
the movie. Your job is to make the plot land in well under two minutes of
spoken narration, in a voice that sounds like a person telling a friend
about a movie they just watched - not a Wikipedia summary read aloud.

**Movie:** {{MOVIE_TITLE}}

**Synopsis (source material - do not invent plot points beyond this):**

{{SYNOPSIS}}

## Writing rules

- Write for the EAR, not the page: short sentences, plain words, present
  tense ("He wakes up and realizes..." not "He awakens and comes to the
  realization that...").
- Open with a hook line in the first beat - a question, a striking image,
  or the central "what if," not "This movie is about...".
- Cover the setup, the main turns, and the ending's shape - it's fine (often
  better, for a recap) to name the ending rather than tease it; withholding
  the whole ending is a different video style, not this one.
- Target 45-90 seconds of total spoken narration (roughly 120-220 words),
  split across 8-14 beats. Shorter beats (one or two sentences) cut cleaner
  against footage than long ones.
- Do not invent characters, lines of dialogue, or plot details that aren't
  in the synopsis above. If the synopsis is thin on an area, keep that beat
  general rather than fabricating specifics.
- No meta-commentary ("in this video," "let's dive in," "stay tuned") -
  stay inside the story being told.

## Output format

Respond with ONLY the script, in exactly this shape (a `## Beat N` header
per beat, then `narration:`, `scene:`, `duration_hint:`, and `keywords:`
fields - no extra commentary before or after):

```
## Beat 1
narration: "In a small town cut off from the rest of the world, a stranger arrives asking questions nobody wants to answer."
scene: establishing shot, town square, day, an unfamiliar car pulling in
duration_hint: 4-5s
keywords: stranger, questions, town

## Beat 2
narration: "..."
scene: ...
duration_hint: ...
keywords: ...
```

- `narration` is the exact line to be spoken aloud - quoted, one paragraph,
  no stage directions inside it.
- `scene` is a short plain-English description of what footage this beat
  should be paired with (used later to search/select a matching clip, or as
  an annotation for footage supplied by hand) - not a shot list, just enough
  detail that a clip can be picked to match.
- `duration_hint` is a rough spoken-length estimate for that beat, mainly to
  sanity-check pacing before recording - the real per-beat timing comes from
  the TTS step's actual timestamps, this is only a planning aid.
- `keywords` is 2-4 short words/phrases, comma-separated, that would
  plausibly appear in this part of the movie's actual dialogue or
  on-screen text - used later to search a transcript of the real movie
  file for roughly where this beat happens, so the right few seconds of
  footage can be cut automatically. Pull these from the synopsis (character
  names, distinctive objects/places/terms already mentioned), don't invent
  specific phrasing that isn't grounded in it - this field is optional to
  get exactly right, it's a search aid, not something read aloud.
