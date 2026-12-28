"""
test_phase0_verification.py — Phase 0 hardening:
account-deletion verification, feed audit scoring, and the experimental vibe
strategy flags. Offline: mocked login/urlopen, temp markers, no browser.
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from video.choreography.web_base import WebChoreography
from video.verify_feed import main as verify_main
from video.verify_feed import parse_feed_titles, score, target_genres_for_slug


class _FakeResp:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class AccountCleanupTest(unittest.TestCase):
    def setUp(self):
        self._delays = WebChoreography.CLEANUP_RETRY_DELAYS
        WebChoreography.CLEANUP_RETRY_DELAYS = (0, 0)
        self.choreo = WebChoreography()

    def tearDown(self):
        WebChoreography.CLEANUP_RETRY_DELAYS = self._delays

    def test_unauthorized_proves_deleted(self):
        with mock.patch.object(WebChoreography, "_login_status",
                               return_value=("unauthorized", None)):
            self.assertEqual(self.choreo._ensure_account_deleted("u", "p"), "deleted")

    def test_rate_limited_is_unknown_never_success(self):
        with mock.patch.object(WebChoreography, "_login_status",
                               return_value=("rate_limited", None)):
            self.assertEqual(self.choreo._ensure_account_deleted("u", "p"), "unknown")

    def test_network_error_is_not_success(self):
        with mock.patch.object(WebChoreography, "_login_status",
                               return_value=("error", None)):
            self.assertEqual(self.choreo._ensure_account_deleted("u", "p"), "failed")

    def test_logged_in_account_is_deleted(self):
        payload = {"accessToken": "tok", "user": {"id": 7}}
        with mock.patch.object(WebChoreography, "_login_status",
                               return_value=("ok", payload)), \
             mock.patch("video.choreography.web_base.urllib.request.urlopen",
                        return_value=_FakeResp()):
            self.assertEqual(self.choreo._ensure_account_deleted("u", "p"), "deleted")

    def test_delete_flow_records_marker(self):
        web = mock.Mock()
        web.exists_text.return_value = False
        self.choreo._capture_credentials = ("u", "p")
        with mock.patch.object(WebChoreography, "_login_status",
                               return_value=("unauthorized", None)):
            self.choreo._delete_account(web, "p")
        self.assertEqual(self.choreo.capture_markers["account_deleted"], "deleted")


class VerifyFeedTest(unittest.TestCase):
    RAW = ("Your Name. [16,10749,18] | Honey [10402,18,10749] | "
           "Isle of Dogs [12,35,16] | The Hate U Give [80,18]")

    def test_parse_feed_titles(self):
        entries = parse_feed_titles(self.RAW)
        self.assertEqual(len(entries), 4)
        self.assertEqual(entries[0], ("Your Name.", {16, 10749, 18}))
        self.assertEqual(entries[2][1], {12, 35, 16})

    def test_parse_handles_entities_and_empty(self):
        self.assertEqual(parse_feed_titles("It&#x27;s a Movie [18]")[0][0], "It's a Movie")
        self.assertEqual(parse_feed_titles(""), [])

    def test_score_rates_genre_intersection(self):
        report = score({"feed_titles": self.RAW}, [16])
        self.assertEqual((report["total"], report["matched"]), (4, 2))
        self.assertAlmostEqual(report["rate"], 0.5)
        self.assertIn("The Hate U Give", report["misses"])

    def test_score_empty_feed_is_zero(self):
        report = score({}, [16])
        self.assertEqual((report["total"], report["rate"]), (0, 0.0))

    def _markers_file(self):
        path = os.path.join(tempfile.mkdtemp(prefix="bw_verify_"), "run.markers.json")
        with open(path, "w") as fh:
            json.dump({"feed_titles": self.RAW, "vibe_decisions": "Your Name.:like",
                       "account_deleted": "deleted"}, fh)
        return path

    def test_cli_exit_codes(self):
        path = self._markers_file()
        self.assertEqual(verify_main([path, "--genres", "16", "--threshold", "0.5"]), 0)
        self.assertEqual(verify_main([path, "--genres", "27", "--threshold", "0.5"]), 1)

    def test_cli_requires_target(self):
        path = self._markers_file()
        with self.assertRaises(SystemExit):
            verify_main([path])

    def test_slug_reads_lookbook_targets(self):
        self.assertIn(16, target_genres_for_slug("anime_feed"))
        self.assertIn(27, target_genres_for_slug("horror_feed"))


class VibeStrategyFlagsTest(unittest.TestCase):
    def _choreo(self):
        c = WebChoreography()
        c.PREFERRED_GENRE_IDS = [16]
        return c

    def test_lookbook_defaults_flags_off(self):
        from video.choreography.web_lookbook_loader import get_web_choreography

        anime = get_web_choreography("anime_feed")
        self.assertFalse(anime.VIBE_STRICT_MIXED)
        self.assertFalse(anime.VIBE_REJECT_TO_EXPAND)

    def test_strict_mixed_skips_diluted_cards_after_a_like(self):
        c = self._choreo()
        c.VIBE_STRICT_MIXED = True
        self.assertEqual(
            c._vibe_decision("Anime Romance", [16, 10749, 18], liked_genres={16}),
            "skip")
        self.assertEqual(
            c._vibe_decision("Pure Anime", [16], liked_genres={16}), "like")

    def test_strict_mixed_still_takes_first_niche_card(self):
        c = self._choreo()
        c.VIBE_STRICT_MIXED = True
        self.assertEqual(
            c._vibe_decision("Anime Romance", [16, 10749, 18], liked_genres=set()),
            "like")

    def test_default_policy_likes_mixed_cards(self):
        c = self._choreo()
        self.assertEqual(
            c._vibe_decision("Anime Romance", [16, 10749, 18], liked_genres={16}),
            "like")

    def test_reject_offniche_flag_loads_from_lookbook(self):
        from video.choreography.web_lookbook_loader import get_web_choreography

        self.assertFalse(get_web_choreography("anime_feed").VIBE_REJECT_OFFNICHE)


class ApplyStrategyTest(unittest.TestCase):
    """The reject strategies never touch a card carrying a preferred/liked
    genre (a reject soft-avoids every genre on it server-side)."""

    def _choreo(self, **flags):
        c = WebChoreography()
        c.PREFERRED_GENRE_IDS = [16]
        c._vibe_liked_genres = set()
        for key, value in flags.items():
            setattr(c, key, value)
        return c

    def test_reject_offniche_turns_skip_into_dislike(self):
        c = self._choreo(VIBE_REJECT_OFFNICHE=True)
        self.assertEqual(c._apply_strategy("skip", "Off", [18], 0, 0), ("dislike", 1))

    def test_reject_offniche_never_rejects_niche_overlap(self):
        c = self._choreo(VIBE_REJECT_OFFNICHE=True)
        self.assertEqual(c._apply_strategy("skip", "Niche", [16], 0, 0), ("skip", 0))

    def test_reject_offniche_never_rejects_liked_genre(self):
        c = self._choreo(VIBE_REJECT_OFFNICHE=True)
        c._vibe_liked_genres = {10749}
        self.assertEqual(c._apply_strategy("skip", "Romance", [10749], 1, 0), ("skip", 0))

    def test_reject_offniche_never_touches_a_like(self):
        c = self._choreo(VIBE_REJECT_OFFNICHE=True)
        self.assertEqual(c._apply_strategy("like", "Anime", [16], 1, 0), ("like", 0))

    def test_flag_off_keeps_skip(self):
        c = self._choreo()
        self.assertEqual(c._apply_strategy("skip", "Off", [18], 0, 0), ("skip", 0))

    def test_reject_to_expand_only_first_two_and_zero_likes(self):
        c = self._choreo(VIBE_REJECT_TO_EXPAND=True)
        self.assertEqual(c._apply_strategy("skip", "A", [18], 0, 0), ("dislike", 1))
        self.assertEqual(c._apply_strategy("skip", "B", [18], 0, 1), ("dislike", 2))
        self.assertEqual(c._apply_strategy("skip", "C", [18], 0, 2), ("skip", 2))
        self.assertEqual(c._apply_strategy("skip", "D", [18], 1, 0), ("skip", 0))

    def test_existing_dislike_counts_as_reject(self):
        c = self._choreo()
        self.assertEqual(c._apply_strategy("dislike", "Avoided", [10751], 0, 1), ("dislike", 2))


if __name__ == "__main__":
    unittest.main()
