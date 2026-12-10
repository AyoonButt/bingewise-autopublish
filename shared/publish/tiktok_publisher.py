"""
tiktok_publisher.py — publish a video to TikTok via Content Posting API (PULL_FROM_URL).

Flow:
  1. POST /v2/post/publish/video/init/  → get publish_id + upload_url
  2. Poll /v2/post/publish/status/fetch/ until status=PUBLISH_COMPLETE

Usage:
    tiktok_publisher.publish("https://r2.example.com/vid.mp4", "Caption here #tags")
    python publish/tiktok_publisher.py <video_url> "Caption here"
"""

import os
import sys
import time
import logging

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from config import TIKTOK_ACCESS_TOKEN

log = logging.getLogger(__name__)

_API_BASE      = "https://open.tiktokapis.com"
_POLL_INTERVAL = 10   # seconds between status checks
_POLL_TIMEOUT  = 300  # seconds before giving up


def publish(video_url: str, caption: str):
    """Initiate a TikTok video post and poll until complete. Raises on failure."""

    headers = {
        "Authorization": f"Bearer {TIKTOK_ACCESS_TOKEN}",
        "Content-Type":  "application/json; charset=UTF-8",
    }

    # Step 1 — init post
    log.info("Initiating TikTok post...")
    init_resp = requests.post(
        f"{_API_BASE}/v2/post/publish/video/init/",
        headers=headers,
        json={
            "post_info": {
                "title":          caption[:2200],  # TikTok max caption length
                "privacy_level":  "PUBLIC_TO_EVERYONE",
                "disable_duet":   False,
                "disable_stitch": False,
                "disable_comment": False,
            },
            "source_info": {
                "source":        "PULL_FROM_URL",
                "video_url":     video_url,
                "video_size":    0,          # required but 0 is acceptable for URL source
                "chunk_size":    0,
                "total_chunk_count": 1,
            },
        },
        timeout=30,
    )
    init_resp.raise_for_status()
    data = init_resp.json().get("data", {})
    publish_id = data.get("publish_id")
    if not publish_id:
        raise RuntimeError(f"TikTok init failed: {init_resp.json()}")
    log.info(f"TikTok publish_id: {publish_id}")

    # Step 2 — poll for completion
    log.info("Waiting for TikTok to process video...")
    deadline = time.time() + _POLL_TIMEOUT
    while time.time() < deadline:
        time.sleep(_POLL_INTERVAL)
        status_resp = requests.post(
            f"{_API_BASE}/v2/post/publish/status/fetch/",
            headers=headers,
            json={"publish_id": publish_id},
            timeout=30,
        )
        status_resp.raise_for_status()
        status_data = status_resp.json().get("data", {})
        status = status_data.get("status", "")
        log.info(f"TikTok status: {status}")

        if status == "PUBLISH_COMPLETE":
            log.info("TikTok post published successfully")
            return publish_id

        if status in ("FAILED", "PUBLISH_FAILED"):
            fail_reason = status_data.get("fail_reason", "unknown")
            raise RuntimeError(f"TikTok publish failed: {fail_reason}")

    raise TimeoutError(f"TikTok processing timed out after {_POLL_TIMEOUT}s")


# ---------------------------------------------------------------------------
# CLI: python publish/tiktok_publisher.py <url> "caption"
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("url",     help="Public video URL (from R2)")
    parser.add_argument("caption", help="Caption text with hashtags")
    args = parser.parse_args()
    publish(args.url, args.caption)
