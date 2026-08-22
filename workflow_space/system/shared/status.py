"""Tiny status file so a dashboard can show what the pipeline is doing live.

Not a queue, not a message bus - just the last-known state, written as JSON.
A dashboard server would poll this file and reflect whatever it last saw.

Lives in system/shared/ - a cross-cutting helper, not owned by any single
stage, imported by whichever stage script needs it (see e.g.
system/01_scrap_movie/movie/synopsis_fetch.py's sys.path.insert for the
pattern). Originally copied as-is from the sister project
(video_astrellee_generator/scripts/status.py) - same convention, nothing
project-specific to change here.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

STATUS_PATH = Path(__file__).resolve().parent.parent.parent / ".pipeline_status.json"  # shared/ -> system/ -> project root


def set_status(step: str, **extra) -> None:
    payload = {"step": step, "updated_at": time.time(), **extra}
    STATUS_PATH.write_text(json.dumps(payload))


def clear_status() -> None:
    if STATUS_PATH.exists():
        STATUS_PATH.unlink()
