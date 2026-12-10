"""
capture_hooks.py — one-time, per-niche capture of the "generic bad feed" hook clip.

Records a few seconds of scrolling through mockup/generic_feed.html (a static,
unbranded mockup of a generic streaming app's recommendation grid, populated
with titles from genres that niche's own onboarding config avoids — see
mockup/data/generate_hook_data.py) instead of the real BingeWise app.

This is NOT part of the per-video capture flow — auto_capture.py just prepends
whatever clip already exists in assets/hooks/. Run this once per niche (or
re-run for a niche whenever its mockup data changes):

    python video/mockup/capture_hooks.py --niche giallo_grindhouse
    python video/mockup/capture_hooks.py                              # every niche with data

Requires mockup/data/<slug>.json to already exist (see generate_hook_data.py)
and a connected device with mockup/data/generate_hook_data.py's output pushed —
actually no push needed, this serves the mockup/ directory straight from the
host over ADB reverse, so the device always sees the current local files.
"""

import argparse
import http.server
import logging
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from config import HOOK_REMOTE_RECORDING_PATH, HOOKS_DIR
from video.capture.mobile.adb_controller import ADBController

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

MOCKUP_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(MOCKUP_DIR, "data")
SERVER_PORT = 8765
SCROLL_COUNT = 3
LOAD_WAIT_S = 2.5


def _serve_mockup_dir():
    handler = lambda *args, **kwargs: http.server.SimpleHTTPRequestHandler(
        *args, directory=MOCKUP_DIR, **kwargs
    )
    server = http.server.ThreadingHTTPServer(("127.0.0.1", SERVER_PORT), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def capture_one(adb: ADBController, slug: str):
    data_path = os.path.join(DATA_DIR, f"{slug}.json")
    if not os.path.exists(data_path):
        log.warning("skipping %s — no mockup/data/%s.json (run generate_hook_data.py first)",
                    slug, slug)
        return

    url = f"http://localhost:{SERVER_PORT}/generic_feed.html?niche={slug}"
    # -p pins this to Chrome explicitly - a bare VIEW intent with no target package can pop
    # a disambiguation chooser dialog if more than one app can handle http(s) links, which
    # then just sits on screen (recorded as a blank/black frame) instead of the actual page,
    # with nothing here catching or reporting that.
    adb._shell("am", "start", "-a", "android.intent.action.VIEW", "-d", url, "-p", "com.android.chrome")
    time.sleep(LOAD_WAIT_S)

    adb.start_recording(remote_path=HOOK_REMOTE_RECORDING_PATH)
    for _ in range(SCROLL_COUNT):
        adb.scroll_down(distance=1000, duration_ms=700, delay=0.5)
    adb.stop_recording()

    os.makedirs(HOOKS_DIR, exist_ok=True)
    local_path = os.path.join(os.path.abspath(HOOKS_DIR), f"{slug}_hook.mp4")
    pulled = adb.pull(HOOK_REMOTE_RECORDING_PATH, os.path.abspath(HOOKS_DIR))
    if pulled != local_path:
        os.replace(pulled, local_path)
    adb.delete_remote(HOOK_REMOTE_RECORDING_PATH)

    log.info("captured %s", local_path)


def main():
    parser = argparse.ArgumentParser(description="Capture per-niche hook clips")
    parser.add_argument("--niche", help="Only capture this slug (default: every slug with mockup data)")
    args = parser.parse_args()

    adb = ADBController()
    if not adb.is_connected():
        log.error("No ADB device found. Check USB connection and 'adb devices'.")
        sys.exit(1)

    if args.niche:
        slugs = [args.niche]
    else:
        slugs = sorted(
            fn[:-5] for fn in os.listdir(DATA_DIR) if fn.endswith(".json")
        )
        if not slugs:
            log.error("No files in mockup/data/ — run generate_hook_data.py first")
            sys.exit(1)

    server = _serve_mockup_dir()
    adb._adb("reverse", f"tcp:{SERVER_PORT}", f"tcp:{SERVER_PORT}")

    try:
        adb.wake_device()
        for slug in slugs:
            log.info("capturing hook clip for: %s", slug)
            capture_one(adb, slug)
    finally:
        adb._adb("reverse", "--remove", f"tcp:{SERVER_PORT}")
        server.shutdown()


if __name__ == "__main__":
    main()
