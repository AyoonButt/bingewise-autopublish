"""
auto_capture.py — entry point called by cron.

Usage:
    python capture/auto_capture.py                        # default choreography
    python capture/auto_capture.py --choreography anime_feed
"""

import argparse
import importlib
import os
import sys
import time
import logging
from datetime import datetime

# Allow imports from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from config import INCOMING_DIR, LOGS_DIR
from capture.adb_controller import ADBController
from capture.logcat_reader import LogcatReader

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(os.path.join(LOGS_DIR, "capture.log"))
    ]
)
log = logging.getLogger(__name__)

REMOTE_RECORDING_PATH = "/sdcard/bw_cap.mp4"


def load_choreography(name: str):
    """Load a choreography by slug.

    Resolution order:
      1. Hand-authored module file — choreography/<name>.py  (e.g. anime_feed.py)
      2. Dynamic class built from lookbook.yaml via lookbook_loader
    """
    # 1. Try a hand-authored module file first
    try:
        module = importlib.import_module(f"choreography.{name}")
        class_name = "".join(part.capitalize() for part in name.split("_")) + "Choreography"
        cls = getattr(module, class_name, None)
        if cls is not None:
            return cls()
    except ModuleNotFoundError:
        pass

    # 2. Fall back to lookbook.yaml
    try:
        from choreography.lookbook_loader import get_choreography
        return get_choreography(name)
    except KeyError:
        log.error(
            f"No choreography found for '{name}' — "
            "not a module file in choreography/ and not a slug in lookbook.yaml"
        )
        sys.exit(1)


def run(choreography_name: str):
    os.makedirs(INCOMING_DIR, exist_ok=True)
    os.makedirs(LOGS_DIR, exist_ok=True)

    adb = ADBController()
    logcat = LogcatReader()

    if not adb.is_connected():
        log.error("No ADB device found. Check USB connection and 'adb devices'.")
        sys.exit(1)

    choreography = load_choreography(choreography_name)
    log.info(f"Starting choreography: {choreography.name}")

    # Wake device and clear old logcat so only this session's logs are parsed
    adb.wake_device()
    logcat.clear()

    # Launch app fresh
    adb.launch_app()
    time.sleep(2.0)

    # Start recording
    log.info("Starting screen recording")
    adb.start_recording(remote_path=REMOTE_RECORDING_PATH)

    try:
        choreography.execute(adb, logcat)
    except Exception as e:
        log.error(f"Choreography failed: {e}", exc_info=True)
    finally:
        # Always stop recording even if choreography raises
        log.info("Stopping screen recording")
        adb.stop_recording()

    # Pull recording to incoming_videos/
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    local_filename = f"{choreography.name}_{timestamp}.mp4"
    local_dir_abs = os.path.abspath(INCOMING_DIR)

    # Rename on device before pulling so the local filename is meaningful
    renamed_remote = f"/sdcard/{local_filename}"
    adb._shell("mv", REMOTE_RECORDING_PATH, renamed_remote)

    log.info(f"Pulling recording → {local_dir_abs}/{local_filename}")
    local_path = adb.pull(renamed_remote, local_dir_abs)
    adb.delete_remote(renamed_remote)

    log.info(f"Capture complete: {local_path}")
    return local_path


def main():
    parser = argparse.ArgumentParser(description="BingeWise auto-capture")
    parser.add_argument(
        "--choreography",
        default="anime_feed",
        help="Choreography module name (default: anime_feed)"
    )
    args = parser.parse_args()
    run(args.choreography)


if __name__ == "__main__":
    main()
