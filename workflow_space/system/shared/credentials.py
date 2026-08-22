"""Credential loading, shared across every stage that needs an API key.

Lives in system/shared/ - a cross-cutting helper, not owned by any single
stage, same as status.py in this folder (see its own docstring for the
sys.path.insert pattern every stage script uses to import from here).

Two pieces:
  - load_dotenv() - a tiny stdlib-only parser for a project-root .env file,
    populating os.environ. No python-dotenv dependency - this project's
    "dependencies stay minimal" rule (see CLAUDE.md) applies here same as
    anywhere else; a handful of KEY=VALUE lines doesn't need a package.
  - get_secret() - the actual lookup every script calls: checks the
    environment first (populated by load_dotenv(), or already set some
    other way), falls back to the older per-service ~/.config/
    movie-narration-generator/<service>.json file if the env var isn't
    set. Backward compatible on purpose - nothing already configured via
    those JSON files breaks; .env is just the new primary path.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

# shared/ -> system/ -> workflow_space/ (every other stage's "ROOT" - where
# data/, raw_footage_library/, system/ all live).
ROOT = Path(__file__).resolve().parent.parent.parent
# .env itself lives one level higher than that - at the actual repo root
# (alongside .env.example, .gitignore, test_space/), not inside
# workflow_space/. Was pointed at ROOT/".env" (i.e.
# workflow_space/.env) until this fix - since that path never existed,
# load_dotenv() silently did nothing on every run, and every script's
# get_secret() calls were quietly falling all the way through to the
# legacy ~/.config/movie-narration-generator/*.json files instead, with no
# error - .env has never actually been read since it was introduced. Found
# via OPENSUBTITLES_USERNAME/PASSWORD (set only in .env, no JSON
# equivalent) coming back None despite being correctly set.
DOTENV_PATH = ROOT.parent / ".env"

_DOTENV_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")


def load_dotenv(path: Path = DOTENV_PATH) -> None:
    """Populates os.environ from a KEY=VALUE-per-line .env file. Silently
    does nothing if the file doesn't exist - .env is optional, not
    required (the ~/.config/ fallback still works without it). Existing
    environment variables are never overwritten - if something's already
    set (e.g. exported in your shell), that takes precedence over .env."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _DOTENV_LINE_RE.match(line)
        if not match:
            continue
        key, value = match.groups()
        value = value.strip()
        # Strip one layer of matching quotes, if present - lets a value
        # contain a trailing comment-like # without being cut short.
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key, value)


def get_secret(env_var: str, config_path: Path, field: str = "api_key") -> str | None:
    """Checks os.environ[env_var] first, falls back to reading `field` out
    of config_path's JSON. Returns None if neither has it - callers keep
    their own existing error message for that case rather than this
    helper guessing what to say."""
    value = os.environ.get(env_var)
    if value:
        return value
    if config_path.exists():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        return config.get(field) or None
    return None
