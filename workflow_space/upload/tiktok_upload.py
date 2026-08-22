#!/usr/bin/env python3
"""
Upload a finished recap to TikTok, via the Content Posting API's Direct
Post flow. Adapted from
video_astrellee_generator/scripts/youtube_upload.py's pattern (spec-file
input, explicit-only invocation, archive-on-success) - swapped for
TikTok's Content Posting API, plain urllib, matching this project's
minimal-dependency bias (no TikTok SDK needed for a plain REST flow).

**This script actually posts to a real TikTok account - it is NEVER called
by any other script in this project, only by an explicit, deliberate
invocation of this file.** Same hard rule as youtube_upload.py.

Reads data/<slug>/upload_spec.json:
    {"caption": "...", "privacy_level": "SELF_ONLY|PUBLIC_TO_EVERYONE|..."}
and uploads data/<slug>/<slug>_master.mp4 (or exports/tiktok.mp4, if
system/07_export/ has already run) via three calls:
  1. POST /v2/post/publish/video/init/ - declares the caption/privacy and
     the file's size (TikTok wants it chunked; this sends it as one chunk,
     fine for a short-form recap's file size), gets back an upload_url and
     a publish_id.
  2. PUT the video file's bytes to that upload_url.
  3. Poll /v2/post/publish/status/fetch/ with the publish_id until it's no
     longer PROCESSING_UPLOAD/PROCESSING_DOWNLOAD.

Needs TIKTOK_ACCESS_TOKEN - either in the project root's .env file
(primary), or the older ~/.config/movie-narration-generator/tiktok.json
({"access_token": "..."}, still supported as a fallback).
An access token with video.publish scope needs your TikTok app to go
through TikTok's own review process before this posts anything beyond your
own sandboxed test account - **this hasn't been run against a real
account, since that review/setup hasn't happened yet.** See this file's
project root README for that process.

**TikTok's Content Posting API and its exact required fields change over
time** - re-verify against TikTok's current developer docs
(developers.tiktok.com/doc/content-posting-api-get-started) before relying
on this; the shape here reflects what was documented as of this writing,
not a live-verified-forever contract.

On success: writes data/<slug>/tiktok_publish_id.txt, then moves
data/<slug>/ to uploaded/<slug>/ - same archiving convention as
youtube_upload.py.

Usage:
    python3 upload/tiktok_upload.py <slug>
"""

from __future__ import annotations

import json
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # upload/ -> project root
DATA_DIR = ROOT / "data"
UPLOADED_DIR = ROOT / "uploaded"
CONFIG_PATH = Path.home() / ".config" / "movie-narration-generator" / "tiktok.json"

# credentials.py lives in system/shared/, not next to this file - same
# sys.path.insert pattern used throughout this project.
sys.path.insert(0, str(ROOT / "system" / "shared"))
from credentials import get_secret, load_dotenv  # noqa: E402 - import must follow the sys.path.insert above

API_BASE = "https://open.tiktokapis.com/v2"
CAPTION_MAX = 2200
POLL_INTERVAL_SECONDS = 5
POLL_TIMEOUT_SECONDS = 300
TERMINAL_STATUSES = {"PUBLISH_COMPLETE", "FAILED"}


class UploadError(Exception):
    pass


def load_config() -> dict:
    access_token = get_secret("TIKTOK_ACCESS_TOKEN", CONFIG_PATH, field="access_token")
    if not access_token:
        raise UploadError(
            "no TikTok credentials found - set TIKTOK_ACCESS_TOKEN in the project root's "
            f".env file, or create {CONFIG_PATH} with {{\"access_token\": ...}} from a "
            "TikTok app with the video.publish scope, reviewed for Direct Post"
        )
    return {"access_token": access_token}


def load_spec(slug_dir: Path) -> dict:
    spec_path = slug_dir / "upload_spec.json"
    if not spec_path.exists():
        raise UploadError(f"no upload_spec.json in {slug_dir} - write one with at least a 'caption' field first")
    try:
        return json.loads(spec_path.read_text())
    except json.JSONDecodeError as e:
        raise UploadError(f"upload_spec.json is not valid JSON: {e}")


def find_video(slug_dir: Path) -> Path:
    export_path = slug_dir / "exports" / "tiktok.mp4"
    if export_path.exists():
        return export_path
    master_path = slug_dir / f"{slug_dir.name}_master.mp4"
    if master_path.exists():
        return master_path
    raise UploadError(f"no {export_path} or {master_path} - run system/06_video_editing/compose_final.py first")


def api_request(method: str, path: str, access_token: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{API_BASE}{path}", data=data, method=method,
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json; charset=UTF-8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise UploadError(f"TikTok API error ({e.code}): {detail}") from e


def upload(slug_dir: Path) -> str:
    config = load_config()
    spec = load_spec(slug_dir)
    video_path = find_video(slug_dir)
    access_token = config["access_token"]
    caption = (spec.get("caption") or "").strip()[:CAPTION_MAX]
    privacy_level = spec.get("privacy_level") or "SELF_ONLY"  # default to the safest option, not public
    video_size = video_path.stat().st_size

    print("Initializing TikTok post...")
    init = api_request(
        "POST", "/post/publish/video/init/", access_token,
        body={
            "post_info": {"title": caption, "privacy_level": privacy_level},
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": video_size,
                "chunk_size": video_size,  # single chunk - fine for a short-form recap's file size
                "total_chunk_count": 1,
            },
        },
    )
    publish_id = init["data"]["publish_id"]
    upload_url = init["data"]["upload_url"]

    print(f"Uploading {video_path.name} ({video_size} bytes)...")
    req = urllib.request.Request(
        upload_url, data=video_path.read_bytes(), method="PUT",
        headers={"Content-Type": "video/mp4", "Content-Range": f"bytes 0-{video_size - 1}/{video_size}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise UploadError(f"video upload failed ({e.code}): {detail}") from e

    print("Waiting for TikTok to process the upload...")
    deadline = time.monotonic() + POLL_TIMEOUT_SECONDS
    status = "PROCESSING_UPLOAD"
    while status not in TERMINAL_STATUSES:
        if time.monotonic() > deadline:
            raise UploadError(f"still {status!r} after {POLL_TIMEOUT_SECONDS}s - check TikTok Studio directly")
        time.sleep(POLL_INTERVAL_SECONDS)
        result = api_request("POST", "/post/publish/status/fetch/", access_token, body={"publish_id": publish_id})
        status = result["data"]["status"]
        print(f"  status: {status}")

    if status == "FAILED":
        raise UploadError(f"TikTok reported FAILED for publish_id {publish_id} - check TikTok Studio for the reason")

    print(f"Published: publish_id {publish_id}")
    (slug_dir / "tiktok_publish_id.txt").write_text(publish_id)

    archive_dir = UPLOADED_DIR / slug_dir.name
    if archive_dir.exists():
        print(f"warning: {archive_dir} already exists, leaving {slug_dir} in place")
    else:
        UPLOADED_DIR.mkdir(exist_ok=True)
        shutil.move(str(slug_dir), str(archive_dir))
        print(f"Archived to {archive_dir}")

    return publish_id


def main():
    load_dotenv()
    if len(sys.argv) != 2:
        sys.exit("usage: python3 upload/tiktok_upload.py <slug>")
    slug_dir = DATA_DIR / sys.argv[1]
    if not slug_dir.exists():
        sys.exit(f"No such directory: {slug_dir}")
    try:
        upload(slug_dir)
    except UploadError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
