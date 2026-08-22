<!--
Prompt template for matching an already-approved narration script's beats
back to real transcript lines, so real footage can be cut for each one.
This is stage 3 of the pipeline, run after system/02_script/ has written
and a human has approved script.md - see pipeline.md for the full order.

system/03_shots/shots.py's render_matching_prompt() fills in {{BEAT_LINES}}
and {{TRANSCRIPT_LINES}}, and sends the result to an LLM.

Output format is deliberately fixed (a single JSON object) because
shots.py's parse_match_response() parses the reply by this exact shape -
changing it means updating that function too.
-->

# Beat-to-Transcript Matcher

You're given a movie's narration script, broken into beats, and the
movie's full transcript. Each beat with a `grounding:` quote describes a
real moment that should already exist somewhere in the transcript below -
your job is to find which transcript line each beat's grounding quote
actually refers to, so a video clip can be cut from that exact moment.

**The narration beats, each with its grounding quote (skip any marked "no
grounding quote"):**

{{BEAT_LINES}}

**The full transcript, indexed and timestamped:**

{{TRANSCRIPT_LINES}}

## Matching rules

- For each beat that has a grounding quote, find the single transcript
  line index whose text most closely matches that quote - exact wording
  won't always line up (ASR transcripts have errors, ASR/subtitle text
  doesn't always match a paraphrase word-for-word), so match by meaning
  and closest wording, not exact string equality.
- **Don't assign the same transcript index to two different beats** - if
  two beats seem to point at the same line, pick the closer match for one
  and find the nearest distinct real match for the other (checking a few
  lines before/after, since a moment can span more than one transcript
  line).
- If a beat's grounding quote doesn't correspond to anything in the
  transcript with reasonable confidence, omit that beat's key entirely
  from your output rather than guessing - a human will fill it in by hand.
- Skip beats with no grounding quote entirely - there's nothing to match.

## Output format

Respond with ONLY a single JSON object, no markdown fence, no commentary,
mapping each matched beat's number (as a string key) to its match:

```
{
  "1": {"transcript_index": 3},
  "2": {"transcript_index": 17, "seconds": 6.5},
  "4": {"transcript_index": 42}
}
```

- Key: the beat number, as a string.
- `transcript_index`: the matched line's index from the transcript above.
- `seconds` (optional): only include this if the moment clearly needs a
  clip longer than that single transcript line's own spoken duration to
  make sense on screen - otherwise omit it and the default (that line's
  timing plus a little padding) is used.
