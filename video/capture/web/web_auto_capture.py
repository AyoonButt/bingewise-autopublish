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
from shared.capture_types import capture_type_choices, normalize_capture_type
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


def _write_markers_sidecar(local_path: str, hook_path: str | None, capture_markers: dict, segment_start: float, capture_type: str = "reaction_reveal", extra: dict | None = None):
    hook_end = _probe_duration(hook_path) if hook_path else 0.0
    def remap(t):
        return hook_end + max(0.0, float(t) - segment_start)

    resolved_type = normalize_capture_type(capture_type, "reaction_reveal")
    markers = {"hook_end": hook_end, "capture_type": resolved_type, "capture_backend": "web"}

    # include all known markers remapped
    for key, t in capture_markers.items():
        if key in ("recording_start",):
            continue
        # Non-timestamp metadata (strings, booleans, integer counts/dirs from
        # e.g. story_card_*/welcome_moods) is carried through verbatim.
        if isinstance(t, (str, bool, int)):
            markers[key] = t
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

    if extra:
        markers.update({k: v for k, v in extra.items() if v is not None})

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


def _run_one_dual(choreography, run_id: str, resolved_type: str) -> str:
    """Type 4 simultaneous two-account capture (updater A + recipient B).

    Primary output = recipient (B) recording (watcher/styler contract);
    updater (A) recording is saved beside it as <stem>.updater.mp4 (+ its
    own markers sidecar) for Format B template screen slots.
    """
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()  # one shared driver for both contexts
    web_a = WebController(run_id=run_id + "_a")
    web_b = WebController(run_id=run_id + "_b")
    try:
        web_a.start(record=True, pw=pw)
        web_b.start(record=True, pw=pw)
        result = choreography.execute_dual(web_a, web_b, capture_type=resolved_type)
    finally:
        web_a.close()
        web_b.close()
        pw.stop()

    raw_b = web_b.saved_video_path()
    raw_a = web_a.saved_video_path()
    if not raw_b or not os.path.exists(raw_b):
        raise RuntimeError("Playwright did not produce recipient (B) video file")
    if not raw_a or not os.path.exists(raw_a):
        raise RuntimeError("Playwright did not produce updater (A) video file")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    final_name = f"{choreography.name}_{timestamp}.mp4"
    local_dir_abs = os.path.abspath(INCOMING_DIR)
    local_path = os.path.join(local_dir_abs, final_name)
    updater_path = os.path.splitext(local_path)[0] + ".updater.mp4"

    hook_path = os.path.join(os.path.abspath(HOOKS_DIR), f"{choreography.name}_hook.mp4")
    if not os.path.exists(hook_path):
        candidates = [
            os.path.join(os.path.abspath(HOOKS_DIR), f"{choreography.name.replace('web_', '')}_hook.mp4"),
            os.path.join(os.path.abspath(HOOKS_DIR), f"{choreography.name}_generic_hook.mp4"),
        ]
        hook_path = next((c for c in candidates if os.path.exists(c)), None)

    extra = {k: result.get(k) for k in ("seeded_watchlist_id", "hero_title")}
    with tempfile.TemporaryDirectory() as staging_dir:
        trimmed_b = os.path.join(staging_dir, "trimmed_b.mp4")
        log.info("Trimming recipient recording (full process): %s", raw_b)
        trim_video(raw_b, trimmed_b, start=0.0, end=None)
        clips = [c for c in [hook_path, trimmed_b] if c and os.path.exists(c)]
        log.info("Concatenating %d clip(s) -> %s (recipient primary)", len(clips), local_path)
        concat_clips(clips, local_path)

        trimmed_a = os.path.join(staging_dir, "trimmed_a.mp4")
        log.info("Trimming updater recording (full process): %s", raw_a)
        trim_video(raw_a, trimmed_a, start=0.0, end=None)
        concat_clips([trimmed_a], updater_path)

        result["primary_markers"]["tap_indicator"] = bool(
            getattr(web_b, "tap_indicator_enabled", False))
        result["updater_markers"]["tap_indicator"] = bool(
            getattr(web_a, "tap_indicator_enabled", False))
        result["primary_markers"]["banner_suppression"] = bool(
            getattr(web_b, "banner_suppression_enabled", False))
        result["updater_markers"]["banner_suppression"] = bool(
            getattr(web_a, "banner_suppression_enabled", False))
        _write_markers_sidecar(
            local_path, hook_path if hook_path and os.path.exists(hook_path) else None,
            result["primary_markers"], 0.0, capture_type=resolved_type, extra=extra)
        _write_markers_sidecar(
            updater_path, None, result["updater_markers"], 0.0,
            capture_type=resolved_type, extra=extra)

    log.info("Web capture complete (dual): %s (+ updater %s)", local_path, updater_path)
    return local_path


def run_one(choreography_name: str, run_index: int = 0, capture_type: str | None = None,
            hook_override: str | None = None, query_override: str | None = None) -> str:
    os.makedirs(INCOMING_DIR, exist_ok=True)
    choreography = load_web_choreography(choreography_name)
    run_id = f"{choreography.name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{run_index}_{os.getpid()}"
    log.info("Starting web choreography: %s run_id=%s", choreography.name, run_id)

    resolved_type = normalize_capture_type(
        capture_type or getattr(choreography, "CAPTURE_TYPE", None) or "reaction_reveal",
        "reaction_reveal",
    )
    hook_meta = {}
    if hook_override:
        if not os.path.exists(hook_override):
            raise FileNotFoundError(f"--hook file not found: {hook_override}")
        try:
            from video.hooks.trailer_hook import load_hook_metadata
            hook_meta = load_hook_metadata(hook_override)
        except Exception as exc:
            log.warning("could not load hook metadata for %s: %s", hook_override, exc)
    effective_query = (query_override or hook_meta.get("query")
                       or hook_meta.get("title") or "").strip()
    if effective_query:
        choreography.SEARCH_QUERY_OVERRIDE = effective_query
        log.info("Per-post hook: %s (title=%r query=%r style=%s)",
                 hook_override, hook_meta.get("hook_title"), effective_query,
                 hook_meta.get("hook_style"))
    elif hook_override:
        log.info("Per-post hook: %s", hook_override)

    if resolved_type == "shared_watchlist" and hasattr(choreography, "execute_dual"):
        if hook_override:
            log.warning("--hook ignored for shared_watchlist dual capture (uses its own two-phone hook)")
        return _run_one_dual(choreography, run_id, resolved_type)

    web = WebController(run_id=run_id)
    web.start(record=True)
    try:
        # Align markers to actual video start (Playwright recording starts at context creation).
        choreography._recording_start = web._start_time
        choreography.capture_markers["recording_start"] = 0.0
        choreography.capture_markers["tap_indicator"] = bool(
            getattr(web, "tap_indicator_enabled", False))
        choreography.capture_markers["banner_suppression"] = bool(
            getattr(web, "banner_suppression_enabled", False))
        choreography.execute(web, capture_type=resolved_type)
    finally:
        web.close()

    raw_video = web.saved_video_path()
    if not raw_video or not os.path.exists(raw_video):
        raise RuntimeError("Playwright did not produce a video file")

    # Decide segment to keep. Include onboarding payoff if enabled.
    markers = choreography.capture_markers
    # FULL-PROCESS recording (validation mode): keep the entire session so
    # per-type quality can be judged. Type-specific trims happen in
    # processing (niche_styler) via markers — not at capture time.
    segment_start = 0.0
    segment_end = None

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    final_name = f"{choreography.name}_{timestamp}.mp4"
    local_dir_abs = os.path.abspath(INCOMING_DIR)
    local_path = os.path.join(local_dir_abs, final_name)

    if hook_override:
        hook_path = os.path.abspath(hook_override)
    else:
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
        extra = None
        if hook_override:
            extra = {
                "hook_asset": os.path.basename(hook_override),
                "hook_style": hook_meta.get("hook_style"),
                "hook_title": hook_meta.get("hook_title") or hook_meta.get("title") or effective_query or None,
                "hook_query": hook_meta.get("query") or effective_query or None,
                "hook_tmdb_id": hook_meta.get("tmdb_id"),
                "hook_youtube_key": hook_meta.get("youtube_key"),
            }
            extra = {k: v for k, v in extra.items() if v is not None}
        _write_markers_sidecar(local_path, hook_path if hook_path and os.path.exists(hook_path) else None,
                               markers, segment_start, capture_type=resolved_type, extra=extra)

    # The browser recording is an intermediate staging file; the trimmed mp4
    # in INCOMING_DIR is the capture artifact. Remove it to avoid accumulating
    # duplicate GBs in web_recordings/ across batch runs.
    try:
        if raw_video and os.path.exists(raw_video) and os.path.abspath(raw_video) != os.path.abspath(local_path):
            os.remove(raw_video)
    except Exception as purge_exc:
        log.debug("Could not remove intermediate web recording %s: %s", raw_video, purge_exc)

    log.info("Web capture complete: %s", local_path)
    return local_path


def main():
    parser = argparse.ArgumentParser(description="BingeWise web auto-capture")
    parser.add_argument("--choreography", default="anime_feed_web", help="Web choreography name")
    parser.add_argument("--capture-type", choices=capture_type_choices(), default=None,
                        help="Capture intent: reaction_reveal | story_card | silent_reveal | shared_watchlist | search_save (legacy type1-type5 accepted; default: choreography CAPTURE_TYPE, else reaction_reveal). Recorded full-process; type trims happen in processing.")
    parser.add_argument("--count", type=int, default=1, help="Number of runs")
    parser.add_argument("--concurrency", type=int, default=WEB_MAX_CONCURRENCY, help="Parallel runs")
    parser.add_argument("--all", action="store_true", help="Run all web choreographies (lookbook)")
    parser.add_argument("--hook", default=None,
                        help="Per-post hook mp4 override (generate with video/hooks/trailer_hook.py; "
                             "its .json sidecar supplies the search title/query)")
    parser.add_argument("--query", default=None,
                        help="Search query/title override for search_save (default: hook metadata query/title)")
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
        futs = {ex.submit(run_one, name, i, args.capture_type, args.hook, args.query): (name, i)
                for name, i in jobs}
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
