"""
instagram_publisher.py — publish a video as an Instagram Reel via Meta Graph API.

Two-step flow:
  1. POST /media     → create container, get creation_id
  2. Poll until FINISHED
  3. POST /media_publish → go live

Usage:
    instagram_publisher.publish("https://r2.example.com/vid.mp4", "Caption here #tags")
    python publish/instagram_publisher.py <video_url> "Caption here"
"""

import os
import sys
import time
import logging

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from config import META_ACCESS_TOKEN, META_IG_USER_ID

log = logging.getLogger(__name__)

_GRAPH_BASE = "https://graph.facebook.com/v19.0"
_POLL_INTERVAL = 5    # seconds between status checks
_POLL_TIMEOUT  = 180  # seconds before giving up


def publish(video_url: str, caption: str):
    """Upload and publish a Reel. Raises on any failure."""

    # Step 1 — create media container
    log.info("Creating Instagram media container...")
    resp = requests.post(
        f"{_GRAPH_BASE}/{META_IG_USER_ID}/media",
        params={
            "access_token": META_ACCESS_TOKEN,
            "media_type":   "REELS",
            "video_url":    video_url,
            "caption":      caption,
        },
        timeout=30,
    )
    resp.raise_for_status()
    creation_id = resp.json()["id"]
    log.info(f"Container created: {creation_id}")

    # Step 2 — poll until Instagram finishes processing the video
    log.info("Waiting for Instagram to process video...")
    deadline = time.time() + _POLL_TIMEOUT
    while time.time() < deadline:
        time.sleep(_POLL_INTERVAL)
        status_resp = requests.get(
            f"{_GRAPH_BASE}/{creation_id}",
            params={
                "access_token": META_ACCESS_TOKEN,
                "fields": "status_code",
            },
            timeout=30,
        )
        status_resp.raise_for_status()
        status = status_resp.json().get("status_code", "")
        log.info(f"Instagram status: {status}")

        if status == "FINISHED":
            break
        if status == "ERROR":
            raise RuntimeError(f"Instagram media processing failed: {status_resp.json()}")
    else:
        raise TimeoutError(f"Instagram processing timed out after {_POLL_TIMEOUT}s")

    # Step 3 — publish
    log.info("Publishing Reel...")
    pub_resp = requests.post(
        f"{_GRAPH_BASE}/{META_IG_USER_ID}/media_publish",
        params={
            "access_token": META_ACCESS_TOKEN,
            "creation_id":  creation_id,
        },
        timeout=30,
    )
    pub_resp.raise_for_status()
    media_id = pub_resp.json()["id"]
    log.info(f"Instagram Reel published: {media_id}")
    return media_id


# ---------------------------------------------------------------------------
# CLI: python publish/instagram_publisher.py <url> "caption"
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("url",     help="Public video URL (from R2)")
    parser.add_argument("caption", help="Caption text with hashtags")
    args = parser.parse_args()
    publish(args.url, args.caption)
