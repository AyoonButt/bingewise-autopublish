"""
test_moods_pipeline.py — welcome-screen mood picker across the pipeline:
shared catalog, lookbook loaders (web + mobile), capture choreography
selection (Playwright + ADB fakes), markers sidecars, verification, and the
engine queue contract. Offline: no browser/device/network.
"""

import json
import os
import re
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.moods import (
    MAX_MOODS,
    MOOD_CATALOG,
    MOOD_IDS,
    MOOD_LABELS,
    derive_moods_for_genres,
    mood_genre_ids,
    normalize_mood_ids,
)


class MoodCatalogTest(unittest.TestCase):
    def test_catalog_matches_web_and_mobile_tiles(self):
        self.assertEqual(MOOD_IDS,
                         ("laugh", "thrill", "cozy", "mind", "family", "asia"))
        self.assertEqual(MOOD_LABELS["laugh"], "Make me laugh")
        self.assertEqual(MOOD_LABELS["asia"], "Anime & Asian drama")
        self.assertEqual(mood_genre_ids(["laugh", "mind"]), [35, 878, 9648])
        self.assertEqual(mood_genre_ids(["laugh", "mind", "asia"]),
                         [35, 878, 9648, 9001, 9002, 9003, 9004, 9015])

    def test_normalize_accepts_labels_dedupes_and_caps(self):
        self.assertEqual(normalize_mood_ids(["Make me laugh", "cozy", "laugh"]),
                         ["laugh", "cozy"])
        self.assertEqual(normalize_mood_ids("thrill, bogus, mind, family, cozy"),
                         ["thrill", "mind", "family"])
        self.assertEqual(len(normalize_mood_ids(MOOD_IDS)), MAX_MOODS)
        self.assertEqual(normalize_mood_ids(None), [])

    def test_derive_fallback_for_lookbooks_without_moods(self):
        self.assertEqual(derive_moods_for_genres([35]), ["laugh"])
        self.assertIn("thrill", derive_moods_for_genres(genre_names=["Thriller"]))
        self.assertEqual(derive_moods_for_genres([99999]), [])


class LookbookMoodsTest(unittest.TestCase):
    def test_web_lookbook_moods_loaded(self):
        from video.choreography.web_lookbook_loader import (
            all_web_choreographies,
            get_web_choreography,
        )

        for c in all_web_choreographies():
            self.assertTrue(c.MOODS, c.name)
            self.assertTrue(set(c.MOODS) <= set(MOOD_IDS), c.name)
            self.assertTrue(c.MOOD_GENRE_IDS, c.name)
        self.assertEqual(get_web_choreography("anime_feed").MOODS, ["asia"])
        self.assertEqual(get_web_choreography("romcom_feed").MOODS, ["laugh", "cozy"] if
                         get_web_choreography("romcom_feed").MOODS[0] == "laugh"
                         else ["cozy", "laugh"])

    def test_mobile_lookbook_all_niches_have_moods(self):
        from video.choreography.lookbook_loader import all_choreographies

        niches = all_choreographies()
        self.assertGreaterEqual(len(niches), 50)
        for c in niches:
            self.assertTrue(c.MOODS, c.name)
            self.assertTrue(set(c.MOODS) <= set(MOOD_IDS), c.name)
        by_name = {c.name: c for c in niches}
        self.assertEqual(by_name["shonen_action"].MOODS, ["asia"])
        self.assertEqual(by_name["kid_fantasy"].MOODS, ["family"])
        self.assertEqual(by_name["epic_fantasy"].MOODS, ["thrill"])
        self.assertIn(9001, by_name["shonen_action"].TARGET_GENRE_IDS)

    def test_web_mood_genres_join_vibe_preferences(self):
        from video.choreography.web_base import WebChoreography

        class LaughChoreo(WebChoreography):
            PREFERRED_GENRE_IDS = []
            MOODS = ["laugh"]

        c = LaughChoreo()
        self.assertEqual(c.MOODS, ["laugh"])
        self.assertEqual(c.MOOD_GENRE_IDS, [35])
        # Comedy card becomes on-niche via the welcome mood pick when no
        # explicit lookbook preferred genres exist.
        self.assertEqual(c._vibe_decision("Stand-up Special", [35]), "like")
        # With explicit preferred genres, a broad mood-only card is not
        # automatically liked (prevents preview pollution).
        c.PREFERRED_GENRE_IDS = [878]
        self.assertEqual(c._vibe_decision("Stand-up Special", [35]), "skip")


class _FakeLocator:
    def __init__(self, page, kind, name=None):
        self.page = page
        self.kind = kind
        self.name = name

    @property
    def first(self):
        return self

    def _matches(self, name):
        options = ["Make me laugh", "Edge of my seat", "Something cozy",
                   "Mind-bending", "Family night", "Anime & Asian drama"]
        if name in options:
            return True
        if isinstance(name, re.Pattern):
            return bool(name.match("Continue") or name.match("Continue (2 selected)"))
        if name == "Continue":
            return True
        if name == "Resume Setup":
            return self.page.has_resume
        return False

    def count(self):
        if self.kind == "role":
            return 1 if self._matches(self.name) else 0
        return 1

    def click(self, timeout=None):
        if isinstance(self.name, re.Pattern):
            self.page.clicks.append("Continue")
        else:
            self.page.clicks.append(self.name)
        if isinstance(self.name, str) and self.name in (
                "Make me laugh", "Edge of my seat", "Something cozy",
                "Mind-bending", "Family night", "Anime & Asian drama"):
            self.page.pressed.add(self.name)
        if self.name == "Resume Setup":
            self.page.url = "https://example.test/onboarding/region-language"
        if self.name == "Continue" or (isinstance(self.name, re.Pattern)
                                       and self.name.pattern.startswith("^Continue")):
            self.page.url = "https://example.test/onboarding/region-language"

    def get_attribute(self, attr):
        if attr == "aria-pressed":
            return "true" if self.name in self.page.pressed else "false"
        return None


class _FakePage:
    def __init__(self, has_resume=False):
        self.url = "https://example.test/onboarding"
        self.clicks = []
        self.pressed = set()
        self.has_resume = has_resume

    def get_by_role(self, role, name=None, exact=False):
        return _FakeLocator(self, "role", name=name)

    def locator(self, selector):
        return _FakeLocator(self, "css", name=selector)


class _FakeWeb:
    def __init__(self, page):
        self.page = page

    def exists_text(self, text, timeout=1000):
        if text == "Resume Setup":
            return self.page.has_resume
        if text == "Where are you watching from?":
            return "/onboarding/region-language" in self.page.url
        return False

    def click_button(self, name, **kwargs):
        self.page.clicks.append(name)

    def click_text(self, text, **kwargs):
        self.page.clicks.append(text)

    def wait(self, seconds):
        pass


class WebWelcomeMoodsTest(unittest.TestCase):
    def _choreo(self, moods):
        from video.choreography.web_base import WebChoreography

        class MoodWeb(WebChoreography):
            MOODS = moods

        c = MoodWeb()
        c._recording_start = time.time()
        return c

    def test_step_welcome_selects_moods_then_continue(self):
        page = _FakePage()
        web = _FakeWeb(page)
        c = self._choreo(["laugh", "mind"])
        c._step_welcome(web)

        self.assertIn("Make me laugh", page.clicks)
        self.assertIn("Mind-bending", page.clicks)
        self.assertIn("Continue", page.clicks)
        self.assertEqual(c.capture_markers["welcome_moods"], "laugh,mind")
        self.assertEqual(c.capture_markers["welcome_mood_labels"],
                         "Make me laugh,Mind-bending")
        self.assertEqual(c.capture_markers["welcome_mood_genres"], "35,878,9648")
        self.assertIn("welcome_start", c.capture_markers)
        self.assertIn("welcome_end", c.capture_markers)
        self.assertIn("welcome_moods_picked", c.capture_markers)
        self.assertNotIn("welcome_resumed", c.capture_markers)

    def test_step_welcome_resume_skips_mood_tiles(self):
        page = _FakePage(has_resume=True)
        web = _FakeWeb(page)
        c = self._choreo(["laugh"])
        c._step_welcome(web)

        self.assertIn("Resume Setup", page.clicks)
        self.assertNotIn("Make me laugh", page.clicks)
        self.assertTrue(c.capture_markers["welcome_resumed"])
        self.assertNotIn("welcome_moods", c.capture_markers)


class _FakeADB:
    def __init__(self, welcome=True, resume=False):
        self.welcome = welcome
        self.resume = resume
        self.taps = []

    def wait_for_text(self, text, timeout=10.0, contains=False):
        if text == "Resume setup":
            return self.resume
        if self.welcome:
            return text in ("What sounds good tonight?", "Make me laugh",
                            "Where are you watching from?",
                            "Content Rating", "What do you watch on?",
                            "Stay Connected", "Calibrating your taste",
                            "Recommended for you", "Save these picks",
                            "Create Account", "Create account", "Love it")
        return text == "Start Personalization"

    def tap_text(self, text, n=0, contains=False, delay=0.0, timeout=8.0):
        self.taps.append(text)
        return True

    def tap_content_desc(self, desc, n=0, contains=False, delay=0.0, timeout=8.0):
        self.taps.append(f"desc:{desc}")
        return False

    def tap_first_edittext(self, n=0, delay=0.0, timeout=8.0):
        self.taps.append("edittext")
        return True


class MobileWelcomeMoodsTest(unittest.TestCase):
    def test_welcome_mood_tiles_recorded(self):
        from video.choreography.base import Choreography

        class MoodMobile(Choreography):
            name = "mood_mobile"
            MOODS = ["asia", "cozy"]

        adb = _FakeADB()
        c = MoodMobile()
        c._step_welcome_moods(adb)
        self.assertIn("Anime & Asian drama", adb.taps)
        self.assertIn("Something cozy", adb.taps)
        self.assertIn("Continue", adb.taps)
        self.assertEqual(c.capture_markers["welcome_moods"], "asia,cozy")
        self.assertEqual(c.capture_markers["welcome_mood_genres"],
                         "9001,9002,9003,9004,9015,10749,18")

    def test_new_welcome_defers_account_creation(self):
        from video.choreography.base import Choreography

        class MoodMobile(Choreography):
            name = "mood_mobile"
            MOODS = ["asia"]

        c = MoodMobile()
        adb = _FakeADB()
        c._create_account(adb)
        self.assertTrue(c._deferred_account)
        self.assertEqual(adb.taps, [])
        self.assertEqual(c._capture_credentials[1],
                         __import__("config").ACCOUNT_PASSWORD)


class MarkersSidecarMoodsTest(unittest.TestCase):
    def test_web_sidecar_preserves_mood_metadata_and_remaps_times(self):
        import types
        from unittest import mock

        # web_controller imports playwright at module import time; stub it for
        # the offline suite when playwright isn't installed.
        pw = types.ModuleType("playwright")
        pw_sync = types.ModuleType("playwright.sync_api")
        pw_sync.sync_playwright = lambda: None
        pw_sync.TimeoutError = TimeoutError
        pw.sync_api = pw_sync
        with mock.patch.dict(sys.modules, {"playwright": pw,
                                           "playwright.sync_api": pw_sync}):
            from video.capture.web.web_auto_capture import _write_markers_sidecar

            with tempfile.TemporaryDirectory() as td:
                out = os.path.join(td, "anime_feed_test.mp4")
                open(out, "wb").close()
                _write_markers_sidecar(
                    out, None,
                    {"welcome_start": 12.0, "welcome_end": 14.5,
                     "welcome_moods": "asia",
                     "welcome_mood_labels": "Anime & Asian drama",
                     "welcome_mood_genres": "9001,9002,9003,9004,9015",
                     "welcome_resumed": True,
                     "welcome_selection_count": 1},
                    segment_start=10.0, capture_type="type1")
                with open(os.path.splitext(out)[0] + ".markers.json") as fh:
                    markers = json.load(fh)
        self.assertAlmostEqual(markers["welcome_start"], 2.0)
        self.assertAlmostEqual(markers["welcome_end"], 4.5)
        self.assertEqual(markers["welcome_moods"], "asia")
        self.assertEqual(markers["welcome_mood_genres"], "9001,9002,9003,9004,9015")
        self.assertIs(markers["welcome_resumed"], True)
        self.assertEqual(markers["welcome_selection_count"], 1)

    def test_mobile_sidecar_preserves_mood_metadata(self):
        from video.capture.mobile.auto_capture import _write_markers_sidecar

        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "shonen_action_test.mp4")
            open(out, "wb").close()
            _write_markers_sidecar(
                out, None,
                {"welcome_moods": "asia",
                 "welcome_mood_genres": "9001,9002,9003,9004,9015",
                 "welcome_resumed": False},
                capture_type="type1")
            with open(os.path.splitext(out)[0] + ".markers.json") as fh:
                markers = json.load(fh)
        self.assertEqual(markers["welcome_moods"], "asia")
        self.assertEqual(markers["welcome_mood_genres"], "9001,9002,9003,9004,9015")
        self.assertIs(markers["welcome_resumed"], False)
        self.assertEqual(markers["feed_start"], 0.0)


class VerifyAndQueueMoodsTest(unittest.TestCase):
    def test_verify_reports_moods_and_target_includes_mood_genres(self):
        from video.verify_feed import main as verify_main, target_genres_for_slug

        targets = target_genres_for_slug("romcom_feed")
        self.assertIn(35, targets)   # laugh mood
        self.assertIn(10749, targets)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "run.markers.json")
            with open(path, "w") as fh:
                json.dump({
                    "feed_titles": "Funny Movie [35] | Drama [18]",
                    "vibe_decisions": "Funny Movie:like",
                    "vibe_liked_genres": "35",
                    "welcome_moods": "laugh",
                    "welcome_mood_labels": "Make me laugh",
                    "welcome_mood_genres": "35",
                    "account_deleted": "deleted",
                }, fh)
            self.assertEqual(
                verify_main([path, "--slug", "romcom_feed", "--threshold", "0.5",
                             "--json"]), 0)

    def test_engine_queue_carries_mood_audit(self):
        from engine.bridge import build_video_run

        run = build_video_run(
            "anime_feed", "cap", video_url="https://r2/v.mp4",
            welcome_moods="asia", welcome_mood_genres="9001,9002,9003,9004,9015")
        self.assertEqual(run["welcome_moods"], "asia")
        self.assertEqual(run["welcome_mood_genres"], "9001,9002,9003,9004,9015")


if __name__ == "__main__":
    unittest.main()
