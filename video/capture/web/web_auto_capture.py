"""
web_auto_capture.py — run web (bingewise-web mobile UI) choreographies and
produce a raw video in incoming_videos/ for the existing watcher pipeline.

Usage:
    python video/capture/web/web_auto_capture.py --choreography anime_feed_web
    python video/capture/web/web_auto_capture.py --choreography anime_feed_web --count 2 --concurrency 2
    python video/capture/web/web_auto_capture.py --all --concurrency 2
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))

from config import INCOMING_DIR, LOGS_DIR, HOOKS_DIR, WEB_MAX_CONCURRENCY
from video.capture.web.web_controller import WebController

os.makedirs(LOGS_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(os.path.join(LOGS_DIR, "web_capture.log")),
    ],
)
log = logging.getLogger(__name__)


def _ffmpeg(*args):
    cmd = ["ffmpeg", "-y", *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        log.error("ffmpeg failed: %s", r.stderr[-2000:])
        raise subprocess.CalledProcessError(r.returncode, cmd)
    return r


def _probe_duration(path: str) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        return 0.0
    try:
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def trim_video(src: str, dst: str, start: float = 0.0, end: float | None = None):
    """Trim with re-encode for reliability across webm/mp4 inputs."""
    args = ["-ss", f"{max(0.0, start):.3f}", "-i", src]
    if end is not None and end > start:
        args += ["-t", f"{(end - start):.3f}"]
    # normalize to portrait-friendly mp4; keep it simple/compatible with pipeline
    args += [
        "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30",
        "-c:v", "libx264", "-preset", "fast", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        dst,
    ]
    _ffmpeg(*args)


def concat_clips(clip_paths: list[str], output_path: str):
    list_path = output_path + ".concat.txt"
    with open(list_path, "w") as f:
        for path in clip_paths:
            f.write(f"file '{os.path.abspath(path)}'\n")
    # re-encode to avoid codec mismatch between hook and web recording
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
        "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30",
        "-c:v", "libx264", "-preset", "fast", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        output_path,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    os.remove(list_path)
    if r.returncode != 0:
        log.error("ffmpeg concat failed: %s", r.stderr[-2000:])
        raise subprocess.CalledProcessError(r.returncode, cmd)


def _write_markers_sidecar(local_path: str, hook_path: str | None, capture_markers: dict, segment_start: float):
    hook_end = _probe_duration(hook_path) if hook_path else 0.0
    def remap(t):
        return hook_end + max(0.0, float(t) - segment_start)

    markers = {"hook_end": hook_end}

    # include all known markers remapped
    for key, t in capture_markers.items():
        if key in ("recording_start",):
            continue
        try:
            remapped = float(t) - segment_start
        except Exception:
            continue
        if remapped >= -0.25:
            markers[key] = remap(t)

    # Existing stylers use `feed_start` as the reveal/transition beat.
    # When we include the onboarding payoff, make that beat land on the
    # recommended reveal (value prop payoff) while preserving actual feed start.
    if "feed_start" in capture_markers:
        markers["actual_feed_start"] = remap(capture_markers["feed_start"])
        if "recommended_reveal" in capture_markers:
            markers["feed_start"] = remap(capture_markers["recommended_reveal"])
            markers["onboarding_payoff_start"] = remap(capture_markers.get("recommended_start", capture_markers["recommended_reveal"]))
        elif "recommended_start" in capture_markers:
            markers["feed_start"] = remap(capture_markers["recommended_start"])
            markers["onboarding_payoff_start"] = remap(capture_markers["recommended_start"])
        else:
            markers["feed_start"] = remap(capture_markers["feed_start"])
    elif "recommended_reveal" in capture_markers:
        markers["feed_start"] = remap(capture_markers["recommended_reveal"])

    markers_path = os.path.splitext(local_path)[0] + ".markers.json"
    with open(markers_path, "w") as f:
        json.dump(markers, f, indent=2)
    log.info("Wrote markers sidecar: %s -> %s", markers_path, markers)


def load_web_choreography(name: str):
    # 1) explicit web module: video/choreography/web_<name>.py or video/choreography/<name>.py with Web*Choreography
    for mod_name in (f"choreography.web_{name}", f"choreography.{name}"):
        try:
            module = importlib.import_module(mod_name)
        except ModuleNotFoundError:
            continue
        # find WebChoreography subclass
        for attr in dir(module):
            obj = getattr(module, attr)
            if isinstance(obj, type) and attr.lower().endswith("choreography") and attr.lower().startswith("web"):
                return obj()
        # fallback: <Name>WebChoreography
        class_name = "Web" + "".join(p.capitalize() for p in name.split("_")) + "Choreography"
        cls = getattr(module, class_name, None)
        if cls:
            return cls()
    # 2) lookbook web loader
    try:
        from video.choreography.web_lookbook_loader import get_web_choreography
        return get_web_choreography(name)
    except Exception:
        pass
    # 3) fallback: built-in anime web example
    if name in ("anime_feed", "anime_feed_web"):
        from video.choreography.web_anime_feed import WebAnimeFeedChoreography
        return WebAnimeFeedChoreography()
    raise KeyError(f"No web choreography found for '{name}'")


def run_one(choreography_name: str, run_index: int = 0) -> str:
    os.makedirs(INCOMING_DIR, exist_ok=True)
    choreography = load_web_choreography(choreography_name)
    run_id = f"{choreography.name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{run_index}_{os.getpid()}"
    log.info("Starting web choreography: %s run_id=%s", choreography.name, run_id)

    web = WebController(run_id=run_id)
    web.start(record=True)
    try:
        # Align markers to actual video start (Playwright recording starts at context creation).
        choreography._recording_start = web._start_time
        choreography.capture_markers["recording_start"] = 0.0
        choreography.execute(web)
    finally:
        web.close()

    raw_video = web.saved_video_path()
    if not raw_video or not os.path.exists(raw_video):
        raise RuntimeError("Playwright did not produce a video file")

    # Decide segment to keep. Include onboarding payoff if enabled.
    markers = choreography.capture_markers
    if getattr(choreography, "INCLUDE_ONBOARDING_PAYOFF", True) and "recommended_start" in markers:
        segment_start = max(0.0, markers["recommended_start"] - 0.5)
    elif "feed_start" in markers:
        segment_start = max(0.0, markers["feed_start"] - 0.5)
    else:
        segment_start = 0.0
    segment_end = markers.get("explore_end")
    if segment_end is not None:
        segment_end = segment_end + 0.5

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    final_name = f"{choreography.name}_{timestamp}.mp4"
    local_dir_abs = os.path.abspath(INCOMING_DIR)
    local_path = os.path.join(local_dir_abs, final_name)

    hook_path = os.path.join(os.path.abspath(HOOKS_DIR), f"{choreography.name}_hook.mp4")
    if not os.path.exists(hook_path):
        # also try without web_ prefix / common naming
        candidates = [
            os.path.join(os.path.abspath(HOOKS_DIR), f"{choreography.name.replace('web_','')}_hook.mp4"),
            os.path.join(os.path.abspath(HOOKS_DIR), f"{choreography.name}_generic_hook.mp4"),
        ]
        hook_path = next((c for c in candidates if os.path.exists(c)), None)

    with tempfile.TemporaryDirectory() as staging_dir:
        trimmed = os.path.join(staging_dir, "trimmed.mp4")
        log.info("Trimming web recording: %s (%.2fs..%s)", raw_video, segment_start, segment_end)
        trim_video(raw_video, trimmed, start=segment_start, end=segment_end)

        clips = [c for c in [hook_path, trimmed] if c and os.path.exists(c)]
        log.info("Concatenating %d clip(s) -> %s", len(clips), local_path)
        concat_clips(clips, local_path)
        _write_markers_sidecar(local_path, hook_path if hook_path and os.path.exists(hook_path) else None, markers, segment_start)

    log.info("Web capture complete: %s", local_path)
    return local_path


def main():
    parser = argparse.ArgumentParser(description="BingeWise web auto-capture")
    parser.add_argument("--choreography", default="anime_feed_web", help="Web choreography name")
    parser.add_argument("--count", type=int, default=1, help="Number of runs")
    parser.add_argument("--concurrency", type=int, default=WEB_MAX_CONCURRENCY, help="Parallel runs")
    parser.add_argument("--all", action="store_true", help="Run all web choreographies (lookbook)")
    args = parser.parse_args()

    names = [args.choreography]
    if args.all:
        try:
            from video.choreography.web_lookbook_loader import all_web_choreographies
            names = [c.name for c in all_web_choreographies()]
        except Exception as e:
            log.error("Could not load web lookbook: %s", e)
            sys.exit(1)

    jobs = []
    for name in names:
        for i in range(args.count):
            jobs.append((name, i))

    concurrency = max(1, min(args.concurrency, len(jobs)))
    results = []
    errors = []
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futs = {ex.submit(run_one, name, i): (name, i) for name, i in jobs}
        for fut in as_completed(futs):
            name, i = futs[fut]
            try:
                results.append(fut.result())
            except Exception as e:
                log.error("Run failed for %s #%s: %s", name, i, e, exc_info=True)
                errors.append((name, i, str(e)))
    print(json.dumps({"ok": len(results), "failed": len(errors), "outputs": results, "errors": errors}, indent=2))
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
