# 01_scrap_movie / movie

The "movie details" half of stage 1 - fetches plot/synopsis text from
Wikipedia. Its sibling folder, `../transcript/`, handles pulling a
transcript for a movie file you supply yourself - a separate concern, see
its own `transcript.md`.

**Input:** a movie title.
**Output:** `data/<slug>/synopsis.md` (plain-text plot summary) + `data/<slug>/synopsis_source.json` (where it came from).
**Script:** `synopsis_fetch.py`

## What this stage does

Turns a movie title into a plain-text plot synopsis, so the next stage
(`system/04_script/`) has real story material to write narration from.
Two sources:

1. **Wikipedia** (the default) - looks up the movie's article, finds its
   "Plot" section (or "Synopsis"/"Story" - Wikipedia doesn't standardize
   the heading across film articles), and pulls just that section as
   clean text.
2. **Your own plot text** (`--file <path>`) - skips Wikipedia entirely, for
   movies with no good Wikipedia plot section, or when you'd rather write
   the summary yourself.

This stage deliberately **stops here** - it does not chain into script
generation. Wikipedia plot sections vary a lot in quality and level of
detail, so `synopsis.md` is meant to be read over (and edited by hand if
needed) before it becomes the source material for a narration script.

## How to run it

Single movie:
```
python3 system/01_scrap_movie/movie/synopsis_fetch.py "Movie Title"
```

If the plain title doesn't resolve cleanly (Wikipedia sends it to a
disambiguation page), point at the exact page:
```
python3 system/01_scrap_movie/movie/synopsis_fetch.py "Movie Title" --url "https://en.wikipedia.org/wiki/Movie_Title_(film)"
```

Skip Wikipedia and supply your own plot text:
```
python3 system/01_scrap_movie/movie/synopsis_fetch.py "Movie Title" --file my_plot.txt
```

**Batch mode:** drop titles into `movies.txt` (right here in this folder),
one per line - either just a title, or `Title | <wikipedia-url>`, or
`Title | | <path-to-plot-file>` - then run the script with no arguments to
process every queued line, removing each as it finishes:
```
python3 system/01_scrap_movie/movie/synopsis_fetch.py
```

## How it works internally

Wikipedia's API has no single "give me the plot" endpoint, so this is two
calls:

1. `action=parse&prop=sections` - gets the article's section list, scans
   for one titled Plot/Synopsis/Plot summary/Story (`PLOT_SECTION_NAMES` in
   the script).
2. `action=parse&section=<index>&prop=text` - gets just that section's raw
   HTML.

The HTML then gets stripped down to plain text by `_TextExtractor` (a
small `html.parser.HTMLParser` subclass) - dropping footnote markers
(`[1]`), image captions, and "[edit]" section links along the way, while
keeping paragraph breaks. It tracks an actual stack of open tags rather
than a simple skip-counter, on purpose: an earlier counter-based version
had a real bug where a `<span class="mw-editsection">`'s skip never got
un-set (nothing decremented it back down), silently eating everything
after the first heading. The stack version pops on the real matching end
tag instead, so that class of leak can't happen.

If the plain title doesn't resolve, it retries once with `"(film)"`
appended (e.g. `"Alien"` -> `"Alien (film)"`) before giving up and asking
you for `--url` or `--file`.

## Slugging

The movie title is slugified (lowercased, non-alphanumerics collapsed to
hyphens) to name its `data/<slug>/` folder - e.g. "The Matrix" ->
`the-matrix`. Every later stage refers to a movie by this same slug.

## Caveats

- Doesn't catch a title that resolves to the wrong movie entirely (e.g. a
  remake vs. the original) - if in doubt, pass `--url` explicitly.
- Wikipedia plot sections range from a couple of sentences to extremely
  detailed - always read `synopsis.md` before moving to the next stage.
- Requires network access to `en.wikipedia.org`; no API key needed.
