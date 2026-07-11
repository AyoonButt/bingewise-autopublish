"""
watcher.py — monitors /incoming_videos/ and triggers the full
process → upload → caption → publish → cleanup pipeline the moment
a new recording lands from the device.

Run as a persistent background process:
    python process/watcher.py
or via nohup / a systemd service for always-on operation.
"""

import os
import sys
import time
import logging
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from config import INCOMING_DIR, PROCESSED_DIR, LOGS_DIR
from process import ffmpeg_processor
from publish import r2_uploader, caption_generator, instagram_publisher, tiktok_publisher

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


def infer_genre_prompt(filename: str) -> str:
    """
    Extract the genre prompt from the filename.
    Filenames follow the pattern: <choreography_name>_<timestamp>.mp4
    e.g. anime_feed_20260710_100023.mp4 → "Anime Feed"
    """
    base = os.path.splitext(os.path.basename(filename))[0]
    # Strip trailing timestamp (last two underscore-separated segments are date + time)
    parts = base.split("_")
    name_parts = parts[:-2] if len(parts) > 2 else parts
    return " ".join(p.capitalize() for p in name_parts)


def run_pipeline(raw_path: str):
    """Full pipeline for one incoming recording."""
    log.info(f"Pipeline started for: {raw_path}")

    # 1. Wait for file to finish downloading from device
    log.info("Waiting for file to stabilise...")
    if not wait_for_stable(raw_path):
        log.error(f"File disappeared before processing: {raw_path}")
        return

    genre_prompt = infer_genre_prompt(raw_path)
    log.info(f"Genre prompt: {genre_prompt}")

    processed_path = None
    r2_url         = None

    try:
        # 2. Format for TikTok/Reels (9:16 center crop)
        log.info("Processing video...")
        processed_path = ffmpeg_processor.process(raw_path, mode="center_crop")

        # 3. Upload to Cloudflare R2
        log.info("Uploading to R2...")
        r2_url = r2_uploader.upload(processed_path)
        log.info(f"R2 URL: {r2_url}")

        # 4. Generate caption (runs concurrently with upload in practice;
        #    kept sequential here for simplicity)
        log.info("Generating caption...")
        caption = caption_generator.generate(genre_prompt)
        log.info(f"Caption: {caption}")

        # 5. Publish to Instagram and TikTok
        ig_ok = False
        tt_ok = False

        try:
            log.info("Publishing to Instagram Reels...")
            instagram_publisher.publish(r2_url, caption)
            ig_ok = True
            log.info("Instagram: OK")
        except Exception as e:
            log.error(f"Instagram publish failed: {e}", exc_info=True)

        try:
            log.info("Publishing to TikTok...")
            tiktok_publisher.publish(r2_url, caption)
            tt_ok = True
            log.info("TikTok: OK")
        except Exception as e:
            log.error(f"TikTok publish failed: {e}", exc_info=True)

        # 6. Cleanup — only if both platforms confirmed receipt
        if ig_ok and tt_ok:
            log.info("Both platforms OK — cleaning up")
            _cleanup(raw_path, processed_path, r2_url)
        else:
            log.warning("One or more platforms failed — skipping cleanup to allow retry")

    except Exception as e:
        log.error(f"Pipeline error: {e}", exc_info=True)


def _cleanup(raw_path: str, processed_path: str, r2_url: str):
    """Delete local files and the R2 object."""
    for path in [raw_path, processed_path]:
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
