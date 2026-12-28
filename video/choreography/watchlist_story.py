"""
watchlist_story.py — Type 2 mobile capture ("output-first shareable artifact").

Flow (one run):
    fresh account -> onboarding -> API-seed a populated watchlist ->
    fetch the seeded watchlist items for Marketing Studio-style body cards ->
    deep link bingewise://watchlist/<id> -> open Story sheet ->
    [record] save ONE cover design [record] ->
    pull the saved PNG from the gallery into marketing_out/story_cards/<slug>/ ->
    delete the account (off camera).

The recording is the sheet interaction; the saved PNG is the cover and the
watcher builds the Reels slideshow (cover -> body card per item -> CTA) in
the same capture -> process -> publish contract as the other types.

Usage:
    python3 video/capture/mobile/auto_capture.py --backend android \
        --choreography watchlist_story
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import time

from video.choreography.base import Choreography
from video.choreography import story_card_export

log = logging.getLogger(__name__)


class WatchlistStoryChoreography(Choreography):

    name = "watchlist_story"
    genre_prompt = "Anime"
    CAPTURE_TYPE = "story_card"

    # Titles resolved on TMDB and published into the seeded watchlist.
    VIBE_LIKE_KEYWORDS = [
        "Demon Slayer", "Attack on Titan", "Jujutsu Kaisen", "One Piece",
        "My Hero Academia", "Chainsaw Man", "Spy x Family", "Fullmetal Alchemist",
    ]

    # Marketing Studio slideshow Reels: capture one cover card design; the
    # watcher renders one body card per watchlist item + CTA from the seeded
    # watchlist payload in markers.
    MAX_VARIANTS = 1

    # MediaStore destination used by AndroidWatchlistShareLauncher.saveToGallery.
    GALLERY_DIR = "/sdcard/Pictures/BingeWise"

    def __init__(self):
        super().__init__()
        self._seeded_watchlist_id = None
        self._capture_credentials = None
        self.exported_cards: list = []

    # ------------------------------------------------------------------
    # Entry
    # ------------------------------------------------------------------

    def execute(self, adb, logcat):
        adb.clear_app_data()
        adb.launch_app()
        time.sleep(3.0)

        self._create_account(adb)
        self._setup_onboarding(adb)

        # Same account the UI created (stored by Choreography._create_account).
        username, password = self._capture_credentials

        self._seeded_watchlist_id = story_card_export.seed_watchlist(
            username, password, self.genre_prompt, self.VIBE_LIKE_KEYWORDS)
        if not self._seeded_watchlist_id:
            raise RuntimeError("Could not seed a watchlist for the story-card capture")

        # Carry the seeded watchlist items to the watcher so it can render the
        # Marketing Studio-style body cards (one per item) + CTA card.
        watchlist = story_card_export.fetch_watchlist(self._seeded_watchlist_id)
        if watchlist and watchlist.get("items"):
            self.capture_markers.update(story_card_export.watchlist_marker_fields(watchlist))
            self.capture_markers["story_card_mode"] = "studio_slideshow"
            self.capture_markers["story_card_body_count"] = len(watchlist["items"])
        else:
            self.capture_markers["story_card_mode"] = "variants"

        adb.clear_dir(self.GALLERY_DIR)
        adb.open_url(f"bingewise://watchlist/{self._seeded_watchlist_id}")
        if not adb.wait_for_text("Share link", timeout=20.0):
            log.warning("Watchlist detail did not confirm; continuing anyway")
        adb.dismiss_coachmark_if_present()
        time.sleep(1.5)

        try:
            self._record_story_sheet(adb)
        finally:
            self.exported_cards = self._pull_saved_cards(adb)
            self.capture_markers["story_card_dir"] = story_card_export.cards_dir(self.name)
            self.capture_markers["story_card_count"] = len(self.exported_cards)

        self._delete_account(adb)

    # ------------------------------------------------------------------
    # On-camera: story sheet
    # ------------------------------------------------------------------

    def _record_story_sheet(self, adb):
        adb.start_recording()
        self._feed_recording_start = time.time()
        self._mark_feed("story_open")

        if not adb.tap_text("Story", timeout=12.0):
            raise RuntimeError("Story button not found on watchlist detail")
        if not adb.wait_for_text("Share your watchlist story", timeout=15.0):
            raise RuntimeError("Story card sheet did not open")

        saved = 0
        for i in range(self.MAX_VARIANTS):
            time.sleep(2.8)  # posters resolve before Save is enabled
            self._mark_feed(f"story_card_{i + 1}")
            if not adb.tap_text("Save", timeout=8.0):
                log.warning("Save button not found for variant %d", i + 1)
                break
            if adb.wait_for_text("Saved", timeout=10.0):
                saved += 1
            else:
                # Save was tapped before posters finished; retry once.
                adb.tap_text("Save", timeout=4.0)
                if adb.wait_for_text("Saved", timeout=8.0):
                    saved += 1
            if i < self.MAX_VARIANTS - 1:
                if not adb.tap_text("Try another design", timeout=8.0):
                    log.info("No more free redesigns after %d cards", saved)
                    break
                time.sleep(1.2)

        self._mark_feed("story_end")
        adb.tap_text("Cancel", timeout=4.0)
        adb.stop_recording()
        log.info("Story sheet recorded (%d cards saved on device)", saved)

    # ------------------------------------------------------------------
    # Off-camera: pull gallery exports into the story-card folder
    # ------------------------------------------------------------------

    def _pull_saved_cards(self, adb) -> list:
        staging = tempfile.mkdtemp(prefix="bw_story_cards_")
        try:
            adb.pull_dir(self.GALLERY_DIR, staging)
            files = []
            for root, _dirs, names in os.walk(staging):
                for n in names:
                    if n.lower().endswith(story_card_export.IMAGE_EXTS):
                        files.append(os.path.join(root, n))
            if not files:
                log.warning("No saved story cards pulled from %s", self.GALLERY_DIR)
                return []
            files.sort(key=os.path.getmtime)
            story_card_export.reset_cards(self.name)
            cards = story_card_export.store_cards_from_files(files, self.name)
            log.info("Exported %d story card(s) -> %s", len(cards),
                     story_card_export.cards_dir(self.name))
            return cards
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            adb.clear_dir(self.GALLERY_DIR)
