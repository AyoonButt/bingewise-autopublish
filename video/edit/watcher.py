"""
watcher.py — monitors /incoming_videos/ and triggers the full
process → upload → caption → publish → cleanup pipeline the moment
a new recording lands from the device.

Run as a persistent background process:
    python video/edit/watcher.py
or via nohup / a systemd service for always-on operation.
"""

import json
import os
import sys
import time
import logging
import shutil
import tempfile
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from config import (
    ENGINE_QUEUE_ONLY,
    INCOMING_DIR,
    MARKETING_QUEUE_DIR,
    MARKETING_STORY_CARDS_DIR,
    PROCESSED_DIR,
    LOGS_DIR,
)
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

    try:
        # 2. Analyse → edit spec → produce (speed ramp + color + overlay + music).
        #    The on-screen hook is the niche-adapted pain-point line burned in by
        #    niche_styler.build_edit_spec — no per-video LLM hook anymore.
        log.info("Analysing video for freeze segments...")
        timeline = video_analyzer.build_timeline(raw_path)

        # Source-time markers from auto_capture.py (see NICHE_SCRIPTS in
        # niche_styler.py) — present only for capture runs that produced one;
        # build_edit_spec falls back to plain hook+CTA when this is None.
        markers = None
        markers_path = os.path.splitext(raw_path)[0] + ".markers.json"
        if os.path.exists(markers_path):
            with open(markers_path, "r") as f:
                markers = json.load(f)
            log.info(f"Loaded markers: {markers_path}")

        # 3. Voiceover lines (TTS) — the "Introducing BingeWise" reveal at the
        #    hook→feed transition, and the CTA spoken over the end card. Written
        #    to a throwaway dir that's removed once the video is rendered.
        tmpdir = tempfile.mkdtemp(prefix="bw_voice_")
        voiceovers = {}
        try:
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
            # studio exported any) become intro/CTA cards in the video.
            story_cards = {}
            try:
                from engine.bridge import story_card_paths_for_slug

                story_cards = story_card_paths_for_slug(MARKETING_STORY_CARDS_DIR, slug)
            except Exception as exc:
                log.warning("Story-card lookup failed for %s: %s", slug, exc)
            if story_cards:
                log.info(f"Story cards for {slug}: {story_cards}")

            edit_spec = niche_styler.build_edit_spec(
                slug, timeline, markers=markers, voiceovers=voiceovers,
                story_cards=story_cards or None,
            )

            log.info("Producing edited video...")
            processed_path = ffmpeg_processor.produce(raw_path, edit_spec)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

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
    for path in [raw_path, processed_path, markers_path]:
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
