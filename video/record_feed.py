"""
record_feed.py — record the home feed + explore trailer feed on an already-trained account.

Use this when you've manually trained a feed and just want to capture the recording
without going through account creation, onboarding, or the training pass.

Usage:
    python3 record_feed.py
    python3 record_feed.py --slug giallo_grindhouse   # defaults to giallo_grindhouse
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))

from config import INCOMING_DIR, LOGS_DIR
from video.capture.mobile.adb_controller import ADBController

os.makedirs(INCOMING_DIR, exist_ok=True)
os.makedirs(LOGS_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(os.path.join(LOGS_DIR, "capture.log")),
    ],
)
log = logging.getLogger(__name__)

REMOTE_RECORDING_PATH = "/sdcard/bw_cap.mp4"


def record_home_feed(adb):
    log.info("Home feed — navigating...")
    if not adb.tap_nav_item("Home"):
        adb.tap_text("Home")
    time.sleep(3.0)

    for i in range(10):
        log.info("Home feed — post %d/10", i + 1)
        time.sleep(3.0)
        adb.scroll_down()


def record_explore_feed(adb):
    log.info("Explore feed — navigating...")
    if not adb.tap_nav_item("Explore"):
        adb.tap_text("Explore")
    time.sleep(2.0)

    for i in range(4):
        log.info("Explore feed — trailer %d/5 (batch 1)", i + 1)
        time.sleep(3.0)
        adb.scroll_down()
    log.info("Explore feed — trailer 5/5 (batch 1)")
    time.sleep(3.0)

    log.info("Explore feed — refreshing...")
    if not adb.tap_nav_item("Explore"):
        adb.tap_text("Explore")
    time.sleep(2.5)

    for i in range(4):
        log.info("Explore feed — trailer %d/5 (batch 2)", i + 1)
        time.sleep(3.0)
        adb.scroll_down()
    log.info("Explore feed — trailer 5/5 (batch 2)")
    time.sleep(3.0)


def main():
    parser = argparse.ArgumentParser(description="Record home + explore feed on trained account")
    parser.add_argument("--slug", default="giallo_grindhouse", help="Niche slug for filename")
    args = parser.parse_args()

    adb = ADBController()
    if not adb.is_connected():
        log.error("No ADB device found.")
        sys.exit(1)

    adb.wake_device()

    log.info("Starting recording...")
    adb.start_recording(REMOTE_RECORDING_PATH)

    try:
        record_home_feed(adb)
        record_explore_feed(adb)
    except Exception as e:
        log.error("Recording failed: %s", e, exc_info=True)
    finally:
        adb.stop_recording()

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    local_filename = f"{args.slug}_{timestamp}.mp4"
    renamed_remote = f"/sdcard/{local_filename}"
    adb._shell("mv", REMOTE_RECORDING_PATH, renamed_remote)

    local_path = adb.pull(renamed_remote, os.path.abspath(INCOMING_DIR))
    adb.delete_remote(renamed_remote)

    log.info("Done: %s", local_path)


if __name__ == "__main__":
    main()
