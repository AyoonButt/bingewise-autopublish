"""
watcher.py — monitors /incoming_videos/ and triggers the full
process → upload → caption → publish → cleanup pipeline the moment
a new recording lands from the device.

Run as a persistent background process:
    python video/edit/watcher.py
or via nohup / a systemd service for always-on operation.
"""

from __future__ import annotations

import json
import os
import sys
import time
import logging
import shutil
import subprocess
import tempfile
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from config import (
    ENGINE_QUEUE_ONLY,
    EVAL_STRICT,
    EVALUATIONS_DIR,
    VALIDATE_ONLY,
    INCOMING_DIR,
    MARKETING_QUEUE_DIR,
    MARKETING_STORY_CARDS_DIR,
    PROCESSED_DIR,
    LOGS_DIR,
)
from shared.capture_types import normalize_capture_type
from video.edit import ffmpeg_processor, video_analyzer, niche_styler
from shared.publish import r2_uploader, caption_generator, instagram_publisher, tts_generator

os.makedirs(LOGS_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(os.path.join(LOGS_DIR, "watcher.log"))
    ]
)
log = logging.getLogger(__name__)

# How long to wait with no file-size change before considering the pull complete
STABILITY_CHECK_INTERVAL = 1.0   # seconds
STABILITY_CHECKS_REQUIRED = 3


def wait_for_stable(path: str) -> bool:
    """
    Block until the file size stops changing — confirms the ADB pull
    has fully completed before we start processing.
    Returns False if the file disappears during the wait.
    """
    stable_count = 0
    last_size = -1

    while stable_count < STABILITY_CHECKS_REQUIRED:
        if not os.path.exists(path):
            return False
        size = os.path.getsize(path)
        if size == last_size and size > 0:
            stable_count += 1
        else:
            stable_count = 0
        last_size = size
        time.sleep(STABILITY_CHECK_INTERVAL)

    return True


def _wait_for_sidecar(path: str, timeout: float = 20.0) -> str | None:
    """Type 4 capture writes the recipient primary first and its `.updater.mp4`
    sidecar a moment later. Wait briefly (and for a stable size) so the watcher
    can combine both into one Format B edit instead of processing either alone.
    Returns the path once ready, or None on timeout (falls back to solo edit).
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        if os.path.exists(path) and wait_for_stable(path):
            return path
        time.sleep(STABILITY_CHECK_INTERVAL)
    return None


def _load_markers(path: str) -> dict:
    try:
        with open(path, "r") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        log.warning("Could not read markers %s: %s", path, exc)
        return {}


def infer_slug(filename: str) -> str:
    """Return the niche slug from a filename like shonen_action_20260726_025432.mp4."""
    base = os.path.splitext(os.path.basename(filename))[0]
    parts = base.split("_")
    slug_parts = parts[:-2] if len(parts) > 2 else parts
    return "_".join(slug_parts)


def infer_genre_prompt(filename: str) -> str:
    """Return a human-readable genre name from the filename (used for caption generation)."""
    return " ".join(p.capitalize() for p in infer_slug(filename).split("_"))


def _synthesize_voiceover(text: str, out_path: str):
    """Generate a TTS wav via the best available engine, falling down the tier
    chain (Gemini → edge-tts → macOS say) so a quota/network failure never blocks
    the publish. Returns out_path or None on total failure."""
    for fn in (tts_generator.synthesize, tts_generator.synthesize_edge, tts_generator.synthesize_local):
        try:
            log.info("TTS: %s → %s", fn.__name__, out_path)
            return fn(text, out_path)
        except Exception as exc:
            log.warning("TTS %s failed for %r (%s) — trying next tier", fn.__name__, text, exc)
    return None


def _render_story_card_slideshow(raw_path: str, slug: str, markers: dict) -> str | None:
    """Type 2 output: Marketing Studio-style slideshow Reel from story cards.

    Normally the capture exports one cover card + stores the seeded watchlist
    payload in markers; this builds the full set (cover -> one body HERO card
    per item -> CTA) in <MARKETING_STORY_CARDS_DIR>/<slug>/ and renders it.
    Legacy runs with only variant PNGs in that folder still render from them.
    Returns the processed path, or None when no cards exist (caller then falls
    back to the clipped sheet recording).
    """
    from engine.bridge import story_card_frames
    from slideshow.slideshow import build_slideshow
    from video.choreography import story_card_cards, story_card_export
    from video.edit import music_selector

    export_dir = story_card_export.cards_dir(slug)
    watchlist = story_card_export.watchlist_from_markers(markers)
    studio_cards = []
    if watchlist and watchlist.get("items"):
        try:
            studio_cards = story_card_cards.ensure_studio_cards(slug, markers)
        except Exception as exc:
            log.warning("story_card studio card render failed (%s) — using exported cards as-is", exc)

    try:
        frames = story_card_frames(export_dir)
    except (FileNotFoundError, ValueError) as exc:
        log.info("story_card: no story cards for %s (%s) — keeping sheet recording", slug, exc)
        return None

    if studio_cards:
        markers["story_card_mode"] = "studio_slideshow"
        markers["story_card_dir"] = export_dir
        markers["story_card_body_count"] = max(0, len(frames) - 2)
        items = list((watchlist or {}).get("items") or [])
        body_idx = 0
        for frame in frames:
            # Text/music layout is already baked into the rendered cards.
            frame["pre_rendered"] = True
            if frame["role"] == "cover":
                frame["headline"] = (watchlist or {}).get("name") or slug.replace("_", " ").title()
                frame["eyebrow"] = "WATCHLIST"
            elif frame["role"] == "body":
                item = items[body_idx] if body_idx < len(items) else {}
                frame["title"] = item.get("title") or f"Pick #{body_idx + 1}"
                body_idx += 1
            elif frame["role"] == "cta":
                frame["text"] = "Open the full watchlist"
                frame["watchlist"] = (watchlist or {}).get("name") or ""
        log.info("story_card studio slideshow: %d cards (cover + %d item body + CTA)",
                 len(frames), max(0, len(frames) - 2))
    else:
        # Legacy variant PNGs: cover gets the niche name, body slides the
        # variant name without the ordering prefix.
        for frame in frames:
            stem = os.path.splitext(os.path.basename(frame["poster_url"]))[0]
            label = stem.split("_", 1)[-1].replace("_", " ").title()
            if frame["role"] == "cover":
                frame["headline"] = slug.replace("_", " ").title()
                frame["eyebrow"] = "WATCHLIST"
            elif frame["role"] == "body":
                frame["title"] = label

    markers["story_card_count"] = len(frames)

    # Pick the music bed for THIS list (content tags + moods + energy/valence)
    # instead of the legacy slug→one-track lookup; fall back to get_style only
    # if the selector has no readable audio library.
    selection = None
    try:
        selection = music_selector.select_music_for_list(
            slug, watchlist=watchlist, markers=markers)
    except Exception as exc:
        log.warning("story_card music selection failed (%s) — falling back to niche default", exc)
    if not selection:
        try:
            from video.edit.niche_styler import get_style
            _preset, music_path, _hook = get_style(slug)
            if music_path and os.path.exists(music_path):
                selection = {
                    "path": music_path,
                    "filename": os.path.basename(music_path),
                    "bpm": None,
                    "start_offset": 0.0,
                    "score": None,
                    "reasons": ["niche default fallback"],
                }
        except Exception as exc:
            log.warning("story_card niche music fallback failed: %s", exc)

    if selection:
        markers["story_card_music"] = selection.get("filename")
        markers["story_card_music_bpm"] = selection.get("bpm")
        markers["story_card_music_score"] = selection.get("score")
        markers["story_card_music_reasons"] = "; ".join(selection.get("reasons") or [])
        log.info("story_card music: %s (score=%s bpm=%s start=%ss) — %s",
                 selection.get("filename"), selection.get("score"),
                 selection.get("bpm"), selection.get("start_offset"),
                 "; ".join(selection.get("reasons") or []))

    out_path = os.path.join(
        os.path.abspath(PROCESSED_DIR),
        f"{os.path.splitext(os.path.basename(raw_path))[0]}_slideshow.mp4")
    poster_paths = [f["poster_url"] for f in frames]
    seconds_per_frame = story_card_cards.slideshow_seconds_for_cards(
        len(frames), bpm=(selection or {}).get("bpm"))
    build_slideshow(frames, poster_paths, out_path, seconds_per_frame=seconds_per_frame)
    total_duration = round(seconds_per_frame * len(frames), 3)
    log.info("story_card slideshow rendered: %s (%d cards, %.2fs each, %.2fs total)",
             out_path, len(frames), seconds_per_frame, total_duration)

    # Mux the selected music bed: loudness-normalized, fade in/out, starting
    # at the track's musical start offset (skips dead intros).
    if selection:
        with_music = out_path.replace(".mp4", "_music.mp4")
        muxed = music_selector.mux_music_track(
            out_path, with_music, selection, duration=total_duration)
        if muxed:
            return muxed
        log.warning("story_card music mux failed for %s — keeping silent slideshow",
                    selection.get("filename"))
    return out_path


def run_pipeline(raw_path: str):
    """Full pipeline for one incoming recording."""
    log.info(f"Pipeline started for: {raw_path}")

    # 1. Wait for file to finish downloading from device
    log.info("Waiting for file to stabilise...")
    if not wait_for_stable(raw_path):
        log.error(f"File disappeared before processing: {raw_path}")
        return

    slug         = infer_slug(raw_path)
    genre_prompt = infer_genre_prompt(raw_path)
    log.info(f"Slug: {slug}  Genre prompt: {genre_prompt}")

    processed_path = None
    r2_url         = None
    edit_spec      = None
    updater_markers = None
    dual_shared_watchlist     = False
    story_card_slideshow = None
    story_cards    = {}
    voiceovers     = {}
    evaluation_report = None

    try:
        # 2. Source-time markers from auto_capture.py (see NICHE_SCRIPTS in
        #    niche_styler.py) — present only for capture runs that produced one;
        #    build_edit_spec falls back to plain hook+CTA when this is None.
        markers = None
        markers_path = os.path.splitext(raw_path)[0] + ".markers.json"
        if os.path.exists(markers_path):
            with open(markers_path, "r") as f:
                markers = json.load(f)
            log.info(f"Loaded markers: {markers_path}")

        # Capture intent from the markers sidecar (canonical names; legacy
        # type1..type5 are normalized).
        capture_type = normalize_capture_type(
            (markers or {}).get("capture_type", "reaction_reveal")
            if isinstance(markers, dict) else "reaction_reveal",
            "reaction_reveal",
        )

        # Type 4 dual: pair the recipient primary with its updater sidecar and
        # render one Format B video (hook + shared list + partner add + payoff).
        dual_shared_watchlist = False
        updater_path = None
        if capture_type == "shared_watchlist":
            candidate = os.path.splitext(raw_path)[0] + ".updater.mp4"
            updater_path = _wait_for_sidecar(candidate)
            dual_shared_watchlist = bool(updater_path)
            if dual_shared_watchlist:
                updater_markers = _load_markers(
                    os.path.splitext(updater_path)[0] + ".markers.json")
                log.info("shared_watchlist dual detected: primary=%s updater=%s", raw_path, updater_path)
            else:
                log.warning("shared_watchlist capture has no .updater.mp4 sidecar — falling back "
                            "to a solo watchlist edit (no Format B partner-add slot): %s",
                            raw_path)

        # story_card: the artifact slideshow (from exported PNGs) is the output;
        # no video analysis needed. Falls back to the sheet clip below.
        if capture_type == "story_card":
            try:
                story_card_slideshow = _render_story_card_slideshow(raw_path, slug, markers)
            except Exception as exc:
                log.warning("story_card slideshow failed (%s) — using the sheet recording", exc)

        # Freeze/timeline analysis is only used by the standard styler. Format B
        # derives its trims from markers, so skip the full video scan there.
        timeline = None
        if not dual_shared_watchlist and not story_card_slideshow:
            log.info("Analysing video for freeze segments...")
            timeline = video_analyzer.build_timeline(raw_path)

        # 3. Voiceover lines (TTS) — the "Introducing BingeWise" reveal at the
        #    hook→feed transition, and the CTA spoken over the end card. Written
        #    to a throwaway dir that's removed once the video is rendered.
        tmpdir = tempfile.mkdtemp(prefix="bw_voice_")
        try:
            if capture_type not in ("story_card", "silent_reveal") and not dual_shared_watchlist:
                intro_path = _synthesize_voiceover(
                    niche_styler.intro_voiceover_text(slug),
                    os.path.join(tmpdir, "intro.wav"),
                )
                if intro_path:
                    voiceovers["intro"] = intro_path
                end_path = _synthesize_voiceover(
                    niche_styler.end_voiceover_text(slug),
                    os.path.join(tmpdir, "end.wav"),
                )
                if end_path:
                    voiceovers["end"] = end_path

            # Phase 3: Marketing Studio story-card PNGs for this niche (if the
            # studio exported any) become intro/CTA cards in the video. Type 2
            # already consumed the card folder as its whole output.
            story_cards = {}
            if not story_card_slideshow:
                try:
                    from engine.bridge import story_card_paths_for_slug

                    story_cards = story_card_paths_for_slug(MARKETING_STORY_CARDS_DIR, slug)
                except Exception as exc:
                    log.warning("Story-card lookup failed for %s: %s", slug, exc)
                if story_cards:
                    log.info(f"Story cards for {slug}: {story_cards}")

            if story_card_slideshow:
                processed_path = story_card_slideshow
            elif dual_shared_watchlist:
                # Format B: trims come from both marker sidecars; screen-b is
                # the updater recording passed as extra input index 1.
                from video.edit.format_b import build_format_b_spec_from_markers

                edit_spec, trim_meta = build_format_b_spec_from_markers(
                    slug=slug,
                    primary_markers=markers,
                    updater_markers=updater_markers or {},
                )
                # Format B payoff must stay visible: use the story-card cover
                # only over the hook slot (captions draw on top of it) and never
                # overlay the CTA card over the refreshed-list/hero-detail payoff.
                if story_cards:
                    first_layout = (getattr(edit_spec.segments[0], "layout", "single")
                                    if edit_spec.segments else "single")
                    if first_layout == "phones":
                        # Two-phone hook: the opener shows both recordings in
                        # phone frames, so the generated cover becomes a blurred
                        # backdrop instead of a full-frame card over the phones.
                        if story_cards.get("intro"):
                            edit_spec.hook_backdrop_path = story_cards["intro"]
                    else:
                        total_duration = sum(s.end - s.start for s in edit_spec.segments)
                        try:
                            hook_len = float((markers or {}).get("hook_end") or 0.0)
                        except Exception:
                            hook_len = 0.0
                        if hook_len > 0.25 and story_cards.get("intro"):
                            edit_spec = niche_styler.apply_story_cards(
                                edit_spec, total_duration,
                                {"intro": story_cards["intro"]},
                                intro_duration=min(hook_len, 2.5),
                                include_cta=False,
                            )
                log.info("shared_watchlist Format B trims: %s", trim_meta)
                log.info("Producing Format B video (2 inputs)...")
                # Web captures have no Android status/nav bars; keep the full
                # frame so the app header stays visible in the recording.
                capture_backend = str((markers or {}).get("capture_backend") or "").lower()
                crop_os_chrome = capture_backend not in ("web", "watchlist")
                processed_path = ffmpeg_processor.produce(
                    raw_path, edit_spec, extra_inputs=[updater_path],
                    crop_os_chrome=crop_os_chrome)
            else:
                edit_spec = niche_styler.build_edit_spec(
                    slug, timeline, markers=markers, voiceovers=voiceovers,
                    story_cards=story_cards or None, capture_type=capture_type,
                )

                log.info("Producing edited video...")
                capture_backend = str((markers or {}).get("capture_backend") or "").lower()
                processed_path = ffmpeg_processor.produce(
                    raw_path, edit_spec,
                    crop_os_chrome=capture_backend not in ("web", "watchlist"))
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

        # 3b. Evaluate the processed video against its type's expectations.
        #     Every rendered output gets a persisted report + improvement
        #     recommendations (capture/processing/config). Default non-blocking;
        #     EVAL_STRICT=1 blocks upload/publish on failed error checks.
        try:
            from video.evaluate import (
                evaluate_video,
                format_report_text,
                save_evaluation_report,
            )

            evaluation_report = evaluate_video(
                slug=slug,
                capture_type=capture_type,
                processed_path=processed_path,
                raw_path=raw_path,
                markers=markers,
                updater_markers=updater_markers if dual_shared_watchlist else None,
                edit_spec=edit_spec,
                voiceovers=voiceovers,
                story_cards=story_cards,
                story_card_slideshow=bool(story_card_slideshow),
                dual_shared_watchlist=dual_shared_watchlist,
            )
            report_path = save_evaluation_report(evaluation_report, EVALUATIONS_DIR)
            log.info("Video evaluation saved: %s", report_path)
            log.info(format_report_text(evaluation_report))
            if EVAL_STRICT and not evaluation_report["passed"] and not VALIDATE_ONLY:
                log.error("EVAL_STRICT=1 and evaluation failed — stopping before upload/publish")
                return
        except Exception as eval_exc:
            log.warning("Video evaluation failed (non-fatal): %s", eval_exc)

        if VALIDATE_ONLY:
            # Local validation pass: no R2 upload, caption generation, queue
            # registration, or publishing. Keep a tiny markers snapshot for
            # inspection and delete the raw/processed media to save disk.
            try:
                if markers:
                    snap_dir = os.path.join(LOGS_DIR, "validation_markers")
                    os.makedirs(snap_dir, exist_ok=True)
                    stamp = time.strftime("%Y%m%d_%H%M%S")
                    snap_path = os.path.join(snap_dir, f"{slug}_{stamp}.markers.json")
                    with open(snap_path, "w") as fh:
                        json.dump(markers, fh, indent=2)
                    log.info("VALIDATE_ONLY markers saved: %s", snap_path)
            except Exception as snap_exc:
                log.warning("VALIDATE_ONLY marker snapshot failed: %s", snap_exc)
            log.info("VALIDATE_ONLY=1: skipping R2 upload/caption/queue/publish; cleaning local media")
            try:
                _cleanup(raw_path, processed_path, None)
            except Exception as cleanup_exc:
                log.warning("VALIDATE_ONLY cleanup failed: %s", cleanup_exc)
            return

        # 4. Upload to Cloudflare R2
        log.info("Uploading to R2...")
        r2_url = r2_uploader.upload(processed_path)
        log.info(f"R2 URL: {r2_url}")

        # 5. Generate caption (runs concurrently with upload in practice;
        #    kept sequential here for simplicity)
        log.info("Generating caption...")
        caption = caption_generator.generate(slug)
        log.info(f"Caption: {caption}")

        # 5b. Engine bridge (ENGINE_QUEUE_ONLY=1): register a draft VIDEO run
        #     in the shared Marketing Studio queue instead of publishing now.
        #     The engine decides timing/channel (slideshow vs video, Buffer);
        #     keep local files + R2 object alive for the queue publisher.
        if ENGINE_QUEUE_ONLY:
            from engine.bridge import enqueue_video_run

            run = enqueue_video_run(
                MARKETING_QUEUE_DIR,
                slug=slug, caption=caption, video_url=r2_url, video_path=processed_path,
                capture_type=capture_type,
                welcome_moods=(markers or {}).get("welcome_moods"),
                welcome_mood_genres=(markers or {}).get("welcome_mood_genres"),
                evaluation=(
                    {
                        "passed": evaluation_report.get("passed"),
                        "score": evaluation_report.get("score"),
                        "failed_checks": (evaluation_report.get("metrics") or {}).get("failed_errors", []),
                        "failed_warnings": (evaluation_report.get("metrics") or {}).get("failed_warnings", []),
                        "recommendations": [r["code"] for r in evaluation_report.get("recommendations", [])],
                    } if evaluation_report else None
                ),
            )
            log.info(f"Engine queue-only: registered draft video run {run['run_id']} "
                     f"in {MARKETING_QUEUE_DIR} — skipping immediate publish + cleanup")
            return

        # 6. Publish to Instagram
        ig_ok = False

        try:
            log.info("Publishing to Instagram Reels...")
            instagram_publisher.publish(r2_url, caption)
            ig_ok = True
            log.info("Instagram: OK")
        except Exception as e:
            log.error(f"Instagram publish failed: {e}", exc_info=True)

        # 7. Cleanup — only if Instagram confirmed receipt
        if ig_ok:
            log.info("Instagram OK — cleaning up")
            _cleanup(raw_path, processed_path, r2_url)
        else:
            log.warning("Instagram publish failed — skipping cleanup to allow retry")

    except Exception as e:
        log.error(f"Pipeline error: {e}", exc_info=True)


def _cleanup(raw_path: str, processed_path: str, r2_url: str):
    """Delete local files and the R2 object."""
    markers_path = os.path.splitext(raw_path)[0] + ".markers.json"
    updater_path = os.path.splitext(raw_path)[0] + ".updater.mp4"
    updater_markers_path = os.path.splitext(updater_path)[0] + ".markers.json"
    for path in [raw_path, processed_path, markers_path, updater_path, updater_markers_path]:
        if path and os.path.exists(path):
            os.remove(path)
            log.info(f"Deleted local file: {path}")

    if r2_url:
        try:
            r2_uploader.delete(r2_url)
            log.info(f"Deleted from R2: {r2_url}")
        except Exception as e:
            log.warning(f"R2 delete failed (non-fatal): {e}")


class IncomingVideoHandler(FileSystemEventHandler):

    def on_created(self, event):
        if event.is_directory:
            return
        if not event.src_path.endswith(".mp4"):
            return
        if event.src_path.endswith(".updater.mp4"):
            log.info("shared_watchlist updater sidecar detected — rendered with the primary "
                     "recording via Format B; skipping standalone processing: %s",
                     event.src_path)
            return
        log.info(f"New file detected: {event.src_path}")
        run_pipeline(event.src_path)


def main():
    os.makedirs(INCOMING_DIR, exist_ok=True)
    os.makedirs(PROCESSED_DIR, exist_ok=True)

    log.info(f"Watcher started — monitoring {os.path.abspath(INCOMING_DIR)}")

    observer = Observer()
    observer.schedule(IncomingVideoHandler(), path=INCOMING_DIR, recursive=False)
    observer.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("Watcher stopped")
        observer.stop()

    observer.join()


if __name__ == "__main__":
    main()
