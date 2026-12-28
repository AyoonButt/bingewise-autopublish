"""
auto_capture.py — entry point called by cron.

Usage:
    python video/capture/mobile/auto_capture.py                        # default choreography
    python video/capture/mobile/auto_capture.py --choreography anime_feed
    python video/capture/mobile/auto_capture.py --capture-type silent_reveal   # silent reel (legacy --capture-type type3)
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
import logging
from datetime import datetime

# Allow imports from project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))

from config import (
    INCOMING_DIR, LOGS_DIR, REMOTE_RECORDING_PATH, HOOKS_DIR
)
from shared.capture_types import capture_type_choices, normalize_capture_type
from video.capture.mobile.adb_controller import ADBController
from video.capture.mobile.logcat_reader import LogcatReader

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(os.path.join(LOGS_DIR, "capture.log"))
    ]
)
log = logging.getLogger(__name__)


def concat_clips(clip_paths: list, output_path: str):
    """Concatenate clips recorded via the same screenrecord settings (matching
    codec/resolution) into one file with ffmpeg's concat demuxer — no re-encode."""
    list_path = output_path + ".concat.txt"
    with open(list_path, "w") as f:
        for path in clip_paths:
            f.write(f"file '{os.path.abspath(path)}'\n")

    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path, "-c", "copy", output_path]
    result = subprocess.run(cmd, capture_output=True, text=True)
    os.remove(list_path)
    if result.returncode != 0:
        log.error("ffmpeg concat failed:\n%s", result.stderr[-4000:])
        raise subprocess.CalledProcessError(result.returncode, cmd)


def _probe_duration(path: str) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, check=True
    )
    return float(result.stdout.strip())


def _write_markers_sidecar(local_path, hook_path, capture_markers, capture_type="reaction_reveal"):
    """Write <local_path>.markers.json — source-time offsets (seconds) within the
    final concatenated raw file. Consumed by video/edit/niche_styler.py's NICHE_SCRIPTS
    to position the transition/payoff/audio-cue effects; harmless to write (and
    ignore) for every other niche.

    `capture_type` matches the web capture sidecar field so the watcher/styler
    apply the same type-driven processing to mobile captures (type3 silent,
    type5 search->save window, etc.).
    """
    hook_end = _probe_duration(hook_path) if hook_path else 0.0
    feed_start = hook_end

    markers = {
        "hook_end": hook_end,
        "feed_start": feed_start,
        "capture_type": normalize_capture_type(capture_type, "reaction_reveal"),
        "capture_backend": "android",
    }
    for key, offset in capture_markers.items():
        # Non-timestamp metadata (welcome_moods strings, story_card_* values,
        # flags) passes through verbatim; only float times get offset.
        if isinstance(offset, (str, bool, int)):
            markers[key] = offset
            continue
        try:
            markers[key] = feed_start + offset
        except TypeError:
            pass

    markers_path = os.path.splitext(local_path)[0] + ".markers.json"
    with open(markers_path, "w") as f:
        json.dump(markers, f, indent=2)
    log.info(f"Wrote markers sidecar: {markers_path}")


def load_choreography(name: str):
    """Load a choreography by slug.

    Resolution order:
      1. Hand-authored module file — video/choreography/<name>.py  (e.g. anime_feed.py)
      2. Dynamic class built from lookbook.yaml via lookbook_loader
    """
    # 1. Try a hand-authored module file first. Both import roots are tried:
    #    `choreography.<name>` works when video/ is on sys.path, while
    #    `video.choreography.<name>` works from the repo root.
    class_name = "".join(part.capitalize() for part in name.split("_")) + "Choreography"
    for module_name in (f"choreography.{name}", f"video.choreography.{name}"):
        try:
            module = importlib.import_module(module_name)
        except ModuleNotFoundError:
            continue
        cls = getattr(module, class_name, None)
        if cls is not None:
            return cls()

    # 2. Fall back to lookbook.yaml
    try:
        from video.choreography.lookbook_loader import get_choreography
        return get_choreography(name)
    except KeyError:
        log.error(
            f"No choreography found for '{name}' — "
            "not a module file in video/choreography/ and not a slug in lookbook.yaml"
        )
        sys.exit(1)


def run(choreography_name: str, capture_type: str | None = None):
    os.makedirs(INCOMING_DIR, exist_ok=True)
    os.makedirs(LOGS_DIR, exist_ok=True)

    adb = ADBController()
    logcat = LogcatReader()

    if not adb.is_connected():
        log.error("No ADB device found. Check USB connection and 'adb devices'.")
        sys.exit(1)

    choreography = load_choreography(choreography_name)
    log.info(f"Starting choreography: {choreography.name}")

    resolved_type = normalize_capture_type(
        capture_type or getattr(choreography, "CAPTURE_TYPE", None) or "reaction_reveal",
        "reaction_reveal",
    )
    if resolved_type == "shared_watchlist":
        raise SystemExit(
            "--capture-type shared_watchlist (legacy type4) needs two simultaneous browser contexts "
            "(web-only). Use video/capture/web/web_auto_capture.py --capture-type shared_watchlist."
        )
    log.info("Mobile capture type: %s", resolved_type)

    # Wake device and clear old logcat so only this session's logs are parsed
    adb.wake_device()
    logcat.clear()
    logcat.start_streaming()

    try:
        choreography.execute(adb, logcat)
    except Exception as e:
        log.error(f"Choreography failed: {e}", exc_info=True)
        adb.stop_recording()
    finally:
        logcat.stop_streaming()

    # Pull the feed clip to a staging dir — not INCOMING_DIR directly, so
    # watcher.py never sees it on its own — then prepend the per-niche hook clip
    # (if any) and concatenate into the single raw file the pipeline expects.
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    local_filename = f"{choreography.name}_{timestamp}.mp4"
    local_dir_abs = os.path.abspath(INCOMING_DIR)
    local_path = os.path.join(local_dir_abs, local_filename)

    with tempfile.TemporaryDirectory() as staging_dir:
        # Pre-built per-niche hook clip (video/mockup/capture_hooks.py), if one has been
        # captured for this niche — captured once, reused on every run, not pulled
        # from the device here.
        hook_path = os.path.join(os.path.abspath(HOOKS_DIR), f"{choreography.name}_hook.mp4")
        if not os.path.exists(hook_path):
            log.info(f"No hook clip for '{choreography.name}' at {hook_path} — skipping")
            hook_path = None

        log.info("Pulling feed clip")
        feed_local = adb.pull(REMOTE_RECORDING_PATH, staging_dir)
        adb.delete_remote(REMOTE_RECORDING_PATH)

        clips = [c for c in [hook_path, feed_local] if c]
        log.info(f"Concatenating {len(clips)} clip(s) → {local_path}")
        concat_clips(clips, local_path)

        _write_markers_sidecar(local_path, hook_path, choreography.capture_markers,
                               capture_type=resolved_type)

    log.info(f"Capture complete: {local_path}")
    return local_path


def main():
    parser = argparse.ArgumentParser(description="BingeWise auto-capture")
    parser.add_argument(
        "--choreography",
        default="anime_feed",
        help="Choreography module name (default: anime_feed)"
    )
    parser.add_argument(
        "--backend",
        choices=["android", "web"],
        default="android",
        help="Capture backend: android (ADB device) or web (bingewise-web mobile UI)",
    )
    parser.add_argument(
        "--capture-type",
        choices=capture_type_choices(),
        default=None,
        help="Capture intent (default: choreography CAPTURE_TYPE, else reaction_reveal). "
             "Canonical: reaction_reveal | story_card | silent_reveal | shared_watchlist | search_save. "
             "shared_watchlist is web-only: the Android backend rejects it.",
    )
    parser.add_argument("--count", type=int, default=1, help="Web backend: number of runs")
    parser.add_argument("--concurrency", type=int, default=1, help="Web backend: parallel runs")
    args = parser.parse_args()
    if args.backend == "web":
        from video.capture.web.web_auto_capture import run_one
        from concurrent.futures import ThreadPoolExecutor, as_completed
        jobs = [(args.choreography, i) for i in range(args.count)]
        results, errors = [], []
        with ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as ex:
            futs = {ex.submit(run_one, name, i, capture_type=args.capture_type): (name, i)
                    for name, i in jobs}
            for fut in as_completed(futs):
                name, i = futs[fut]
                try:
                    results.append(fut.result())
                except Exception as e:
                    log.error("Web run failed for %s #%s: %s", name, i, e, exc_info=True)
                    errors.append(str(e))
        if errors:
            raise SystemExit(1)
        return
    run(args.choreography, args.capture_type)


if __name__ == "__main__":
    main()
