# Narration styles

A style is a reusable narration *structure and tone* - separate from any
one movie's content. `system/02_script/script_generation_prompt.md` is the
fixed base (grounding rules, output shape, per-movie inputs); a style file
here is the swappable part that decides how the story actually gets told.
Same "separate the stable part from the part that changes" idea as
`system/02_script/parts/` splitting off from the master - a style doesn't
change any pipeline mechanics (still one `grounding:` quote per beat,
still the same `## Beat N` shape `parse_script()` parses), just the
narrative voice and ordering.

## Available styles

| Style | File | Status |
|---|---|---|
| Cold Open / Rewind | [cold_open_rewind.md](cold_open_rewind.md) | proven - current default |
| First Person | [first_person.md](first_person.md) | proven - POV layer, combines with Cold Open / Rewind |

## Planned, not built yet

Nothing queued right now - add the next idea here as a one-line stub when
it comes up, same as First Person was noted before it got built.

## Adding a new style

1. Write `styles/<name>.md` describing the structure/tone rules - ideally
   after actually drafting a script by hand in that style first (same
   origin as `cold_open_rewind.md`: proven on a real movie before being
   written up as a reusable doc, not designed in the abstract).
2. Add a row to the table above.
3. If it should be selectable by `script_generate.py --style <name>` for
   the LLM-API generation path, confirm the style file's content works as
   a drop-in for the prompt template's `{{STYLE}}` placeholder (see
   `script_generation_prompt.md`).
