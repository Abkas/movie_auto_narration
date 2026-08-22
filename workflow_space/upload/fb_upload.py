#!/usr/bin/env python3
"""
Upload a finished recap to Facebook Reels, via the Graph API's Reels
Publishing flow. Adapted from
video_astrellee_generator/scripts/youtube_upload.py's pattern (spec-file
input, explicit-only invocation, archive-on-success) - swapped for Meta's
Graph API instead of YouTube's Data API, and plain urllib instead of a
Google client library, matching this project's minimal-dependency bias
(Meta's Reels API is plain REST, no SDK needed).

**This script actually posts to a real Facebook Page - it is NEVER called
by any other script in this project, only by an explicit, deliberate
invocation of this file.** Same hard rule as youtube_upload.py.

Reads data/<slug>/upload_spec.json:
    {"description": "...", "page_id": "... (optional, overrides config)"}
and uploads data/<slug>/<slug>_master.mp4 (or exports/facebook_reels.mp4,
if system/07_export/ has already run) via the three-step Reels flow:
  1. POST /{page-id}/video_reels, upload_phase=start - get an upload_url
     and video_id back.
  2. POST the video file's bytes to that upload_url (resumable upload
     protocol, single chunk here - fine for a short-form recap's file
     size).
  3. POST /{page-id}/video_reels again, upload_phase=finish, video_state=
     PUBLISHED, description - actually publishes it.

Needs FACEBOOK_PAGE_ID and FACEBOOK_ACCESS_TOKEN - either in the project
root's .env file (primary), or the older
~/.config/movie-narration-generator/facebook.json
({"page_id": "...", "access_token": "..."}, still supported as a fallback).
A page access token needs the pages_manage_posts and pages_read_engagement
permissions, which need Meta App Review before this works against
anything but your own test users - **this hasn't been run against a real
account, since that review/setup hasn't happened yet.** See this file's
project root README for that process.

**Meta's Graph API version and the Reels endpoint's exact required fields
change over time** - re-verify against Meta's current Graph API docs
(developers.facebook.com/docs/video-api/guides/reels-publishing) before
relying on this; the shape here reflects what was documented as of this
writing, not a live-verified-forever contract.

On success: writes data/<slug>/facebook_video_id.txt, then moves
data/<slug>/ to uploaded/<slug>/ - same archiving convention as
youtube_upload.py.

Usage:
    python3 upload/fb_upload.py <slug>
"""

from __future__ import annotations

import json
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # upload/ -> project root
DATA_DIR = ROOT / "data"
UPLOADED_DIR = ROOT / "uploaded"
CONFIG_PATH = Path.home() / ".config" / "movie-narration-generator" / "facebook.json"

# credentials.py lives in system/shared/, not next to this file - same
# sys.path.insert pattern used throughout this project.
sys.path.insert(0, str(ROOT / "system" / "shared"))
from credentials import get_secret, load_dotenv  # noqa: E402 - import must follow the sys.path.insert above

GRAPH_API_VERSION = "v19.0"  # re-verify current version before relying on this
GRAPH_API_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
DESCRIPTION_MAX = 2200


class UploadError(Exception):
    pass


def load_config() -> dict:
    page_id = get_secret("FACEBOOK_PAGE_ID", CONFIG_PATH, field="page_id")
    access_token = get_secret("FACEBOOK_ACCESS_TOKEN", CONFIG_PATH, field="access_token")
    if not page_id or not access_token:
        raise UploadError(
            "no Facebook credentials found - set FACEBOOK_PAGE_ID and FACEBOOK_ACCESS_TOKEN "
            f"in the project root's .env file, or create {CONFIG_PATH} with "
            '{"page_id": ..., "access_token": ...} from a Meta app with '
            "pages_manage_posts + pages_read_engagement permissions"
        )
    return {"page_id": page_id, "access_token": access_token}


def load_spec(slug_dir: Path) -> dict:
    spec_path = slug_dir / "upload_spec.json"
    if not spec_path.exists():
        raise UploadError(f"no upload_spec.json in {slug_dir} - write one with at least a 'description' field first")
    try:
        return json.loads(spec_path.read_text())
    except json.JSONDecodeError as e:
        raise UploadError(f"upload_spec.json is not valid JSON: {e}")


def find_video(slug_dir: Path) -> Path:
    export_path = slug_dir / "exports" / "facebook_reels.mp4"
    if export_path.exists():
        return export_path
    master_path = slug_dir / f"{slug_dir.name}_master.mp4"
    if master_path.exists():
        return master_path
    raise UploadError(f"no {export_path} or {master_path} - run system/06_video_editing/compose_final.py first")


def graph_request(method: str, path: str, access_token: str, params: dict | None = None, data: bytes | None = None) -> dict:
    params = dict(params or {})
    params["access_token"] = access_token
    url = f"{GRAPH_API_BASE}{path}"
    if method == "GET":
        url = f"{url}?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, method="GET")
    else:
        req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", data=data or b"", method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise UploadError(f"Graph API error ({e.code}): {detail}") from e


def upload(slug_dir: Path) -> str:
    config = load_config()
    spec = load_spec(slug_dir)
    video_path = find_video(slug_dir)
    page_id = spec.get("page_id") or config["page_id"]
    access_token = config["access_token"]
    description = (spec.get("description") or "").strip()[:DESCRIPTION_MAX]

    print(f"Starting Reels upload session for page {page_id}...")
    start = graph_request("POST", f"/{page_id}/video_reels", access_token, params={"upload_phase": "start"})
    video_id = start["video_id"]
    upload_url = start["upload_url"]

    print(f"Uploading {video_path.name} ({video_path.stat().st_size} bytes)...")
    req = urllib.request.Request(
        upload_url, data=video_path.read_bytes(), method="POST",
        headers={
            "Authorization": f"OAuth {access_token}",
            "offset": "0",
            "file_size": str(video_path.stat().st_size),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise UploadError(f"video upload failed ({e.code}): {detail}") from e

    print("Publishing...")
    graph_request(
        "POST", f"/{page_id}/video_reels", access_token,
        params={
            "upload_phase": "finish", "video_state": "PUBLISHED",
            "video_id": video_id, "description": description,
        },
    )

    print(f"Published: video_id {video_id}")
    (slug_dir / "facebook_video_id.txt").write_text(video_id)

    archive_dir = UPLOADED_DIR / slug_dir.name
    if archive_dir.exists():
        print(f"warning: {archive_dir} already exists, leaving {slug_dir} in place")
    else:
        UPLOADED_DIR.mkdir(exist_ok=True)
        shutil.move(str(slug_dir), str(archive_dir))
        print(f"Archived to {archive_dir}")

    return video_id


def main():
    load_dotenv()
    if len(sys.argv) != 2:
        sys.exit("usage: python3 upload/fb_upload.py <slug>")
    slug_dir = DATA_DIR / sys.argv[1]
    if not slug_dir.exists():
        sys.exit(f"No such directory: {slug_dir}")
    try:
        upload(slug_dir)
    except UploadError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
