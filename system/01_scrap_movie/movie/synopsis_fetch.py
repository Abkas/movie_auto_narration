#!/usr/bin/env python3
"""
Movie title -> plot synopsis flow, the "movie details" half of stage 1.
Lives in system/01_scrap_movie/movie/ - see movie.md in this same folder
for how/why this stage works the way it does. (Its sibling folder,
system/01_scrap_movie/transcript/, handles pulling a transcript/subtitles
for a movie file you supply yourself - a separate concern, see its own
transcript.md.)

Usage:
    python3 system/01_scrap_movie/movie/synopsis_fetch.py

Drop movie titles into movies.txt, right here in this folder (one per line,
blank lines ignored). Each line is either just a title, or
`Title | <wikipedia-url>` to point at a specific page (useful for a title
Wikipedia's search would otherwise send to a disambiguation page), or
`Title | | <path-to-plot-text-file>` to skip Wikipedia entirely and use
your own plot text. Running with no arguments processes every queued line,
removing each as it finishes.

One-off, bypassing the queue:
    python3 system/01_scrap_movie/movie/synopsis_fetch.py "Movie Title"
    python3 system/01_scrap_movie/movie/synopsis_fetch.py "Movie Title" --url "<wikipedia-url>"
    python3 system/01_scrap_movie/movie/synopsis_fetch.py "Movie Title" --file plot.txt

For each movie:
  1. If a plot file was given, that text is used as-is.
  2. Otherwise, hits Wikipedia's API for the page (or the exact URL given),
     finds a "Plot"/"Synopsis"/"Story" section, and pulls its text.
  3. Saves data/<slug>/synopsis.md (plain text, tag-stripped) and
     synopsis_source.json (where it came from, for later reference).

This step deliberately does NOT chain into script generation - synopsis.md
is meant to be read over and edited by hand (Wikipedia plot sections vary
a lot in quality/completeness) before the next stage (system/04_script/) runs.

Requires: nothing beyond the Python standard library.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent.parent  # movie/ -> 01_scrap_movie/ -> system/ -> project root
DATA_DIR = ROOT / "data"

# status.py is a shared helper living in system/shared/ (not duplicated per
# stage folder) - added to sys.path here, before importing it, since this
# file doesn't live next to it.
sys.path.insert(0, str(ROOT / "system" / "shared"))
from status import clear_status, set_status  # noqa: E402 - import must follow the sys.path.insert above

# The movie queue lives right in this stage's own folder now, not in a
# shared top-level link/ dir - only this stage ever reads it.
LINK_DIR = Path(__file__).resolve().parent
LINK_FILE = LINK_DIR / "movies.txt"

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "movie_auto_narration_fb/1.0 (synopsis_fetch.py; personal automation project)"

# Common section headings that hold the plot, in priority order - Wikipedia
# doesn't standardize this across film articles.
PLOT_SECTION_NAMES = ["plot", "synopsis", "plot summary", "story"]


def slugify(text: str, fallback: str) -> str:
    text = (text or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:60] or fallback


def read_queued_movies() -> list[tuple[Path, str, str, str]]:
    """Every non-empty line in movies.txt as (file, title, url, plot_file) tuples."""
    queued = []
    for path in sorted(LINK_DIR.glob("*.txt")):
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split("|")]
            title = parts[0]
            url = parts[1] if len(parts) > 1 else ""
            plot_file = parts[2] if len(parts) > 2 else ""
            queued.append((path, title, url, plot_file))
    return queued


def remove_line(path: Path, raw_line: str) -> None:
    """Empties the processed line out but keeps the file itself around to paste into next time."""
    remaining = [
        line for line in path.read_text().splitlines()
        if line.strip() and line.strip() != raw_line
    ]
    path.write_text("\n".join(remaining) + ("\n" if remaining else ""))


def wiki_api_get(params: dict) -> dict:
    query = urllib.parse.urlencode({**params, "format": "json"})
    req = urllib.request.Request(f"{WIKIPEDIA_API}?{query}", headers={"User-Agent": USER_AGENT})
    last_error = None
    for attempt in range(1, 4):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as e:
            last_error = e
            if attempt < 3:
                time.sleep(2)
    raise last_error


def title_from_url(url: str) -> str:
    """Pulls the page title out of a wikipedia.org/wiki/<Title> URL."""
    path = urllib.parse.urlparse(url).path
    return urllib.parse.unquote(path.rsplit("/", 1)[-1]).replace("_", " ")


def find_plot_section(page_title: str) -> tuple[str, int] | None:
    """Resolves page_title (following redirects) and returns (resolved_title, section_index)
    for the first section matching PLOT_SECTION_NAMES, or None if the page or section
    doesn't exist."""
    data = wiki_api_get({
        "action": "parse", "page": page_title, "prop": "sections", "redirects": 1,
    })
    if "error" in data:
        return None
    resolved_title = data["parse"]["title"]
    for section in data["parse"]["sections"]:
        if section["line"].strip().lower() in PLOT_SECTION_NAMES:
            return resolved_title, int(section["index"])
    return None


VOID_ELEMENTS = {"br", "img", "hr", "input", "meta", "link", "area", "col", "wbr"}


class _TextExtractor(HTMLParser):
    """Pulls plain text out of a MediaWiki section's HTML, dropping citation
    markers ([1]), image captions, and edit-section links along the way.

    Tracks an explicit stack of (tag, is_skipped) instead of a bare skip
    counter - an earlier bare-counter version leaked: a <span
    class="mw-editsection"> increments on start, but handle_endtag only ever
    decremented for sup/style/script, so the counter never came back down
    and everything after the first heading's edit-link got silently
    dropped. The stack fixes that by popping on the actual matching end tag
    (or nearest ancestor by that name, tolerating minor malformed nesting)
    regardless of which tag caused the skip.
    """

    def __init__(self):
        super().__init__()
        self.chunks: list[str] = []
        self._tag_stack: list[tuple[str, bool]] = []  # (tag, is_skipped)

    @staticmethod
    def _should_skip(tag: str, attrs_dict: dict) -> bool:
        cls = attrs_dict.get("class", "")
        return (
            tag in ("sup", "style", "script", "figure", "h1", "h2", "h3", "h4", "h5", "h6")
            or "reference" in cls or "mw-editsection" in cls
        )

    def _currently_skipping(self) -> bool:
        return bool(self._tag_stack) and self._tag_stack[-1][1]

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        skip = self._currently_skipping() or self._should_skip(tag, attrs_dict)
        if tag not in VOID_ELEMENTS:
            self._tag_stack.append((tag, skip))
        if not skip and tag in ("p", "br", "li"):
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        for i in range(len(self._tag_stack) - 1, -1, -1):
            if self._tag_stack[i][0] == tag:
                del self._tag_stack[i:]
                break

    def handle_data(self, data):
        if not self._currently_skipping():
            self.chunks.append(data)

    def text(self) -> str:
        raw = "".join(self.chunks)
        # Collapse whitespace within lines but keep paragraph breaks.
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.split("\n")]
        return "\n\n".join(line for line in lines if line)


def fetch_section_text(page_title: str, section_index: int) -> str:
    data = wiki_api_get({"action": "parse", "page": page_title, "section": section_index, "prop": "text"})
    html = data["parse"]["text"]["*"]
    extractor = _TextExtractor()
    extractor.feed(html)
    return extractor.text()


def fetch_from_wikipedia(title: str, url: str) -> tuple[str, str, str]:
    """Returns (synopsis_text, resolved_title, source_url)."""
    page_title = title_from_url(url) if url else title
    result = find_plot_section(page_title)
    if result is None and not url:
        # Retry with the common film-disambiguator, e.g. "Alien" -> "Alien (film)".
        result = find_plot_section(f"{title} (film)")
        if result:
            page_title = f"{title} (film)"
    if result is None:
        raise RuntimeError(
            f"Couldn't find a Plot/Synopsis section for '{title}' on Wikipedia. "
            "Pass --url to point at the right page, or --file to supply your own plot text."
        )
    resolved_title, section_index = result
    text = fetch_section_text(resolved_title, section_index)
    if not text.strip():
        raise RuntimeError(f"Found a plot section for '{resolved_title}' but it came back empty.")
    source_url = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(resolved_title.replace(" ", "_"))
    return text, resolved_title, source_url


def process(title: str, url: str = "", plot_file: str = "") -> None:
    print(f"\n=== {title} ===")
    slug = slugify(title, fallback="movie")
    out_dir = DATA_DIR / slug
    if (out_dir / "synopsis.md").exists():
        print(f"'{out_dir / 'synopsis.md'}' already exists, skipping so nothing gets overwritten.")
        return

    if plot_file:
        print(f"Using user-supplied plot text from {plot_file}...")
        set_status("reading user plot file", title=title, slug=slug)
        text = Path(plot_file).read_text(encoding="utf-8").strip()
        source = {"source": "user", "path": str(Path(plot_file).resolve())}
    else:
        print("Fetching plot synopsis from Wikipedia...")
        set_status("fetching synopsis", title=title, slug=slug)
        text, resolved_title, source_url = fetch_from_wikipedia(title, url)
        source = {"source": "wikipedia", "page_title": resolved_title, "url": source_url}

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "synopsis.md").write_text(text + "\n", encoding="utf-8")
    source["fetched_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    (out_dir / "synopsis_source.json").write_text(json.dumps(source, indent=2) + "\n")

    print(f"Done -> {out_dir / 'synopsis.md'}")
    print("Read it over (Wikipedia plot sections vary in quality) and edit by hand if needed")
    print("before running the next stage (system/04_script/), or the sibling")
    print("system/01_scrap_movie/transcript/ step if you're also supplying a movie file.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("title", nargs="?", help="one-off movie title, bypassing movies.txt")
    parser.add_argument("--url", default="", help="exact Wikipedia URL to use instead of searching by title")
    parser.add_argument("--file", default="", help="path to a plain-text plot summary, skipping Wikipedia entirely")
    args = parser.parse_args()

    DATA_DIR.mkdir(exist_ok=True)
    LINK_DIR.mkdir(exist_ok=True)
    LINK_FILE.touch(exist_ok=True)

    if args.title:
        try:
            process(args.title, url=args.url, plot_file=args.file)
        finally:
            clear_status()
        return

    queued = read_queued_movies()
    if not queued:
        print(f"No movies queued. Paste one or more titles into {LINK_FILE} (one per line) and re-run.")
        sys.exit(0)

    try:
        for path, title, url, plot_file in queued:
            raw_line = " | ".join(p for p in [title, url, plot_file] if p) if (url or plot_file) else title
            process(title, url=url, plot_file=plot_file)
            remove_line(path, raw_line)
    finally:
        clear_status()


if __name__ == "__main__":
    main()
