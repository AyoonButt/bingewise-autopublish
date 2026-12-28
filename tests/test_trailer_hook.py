"""
test_trailer_hook.py — per-post hook generator helpers (offline: no TMDB
network, no Playwright recording).
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from video.hooks import trailer_hook as th


SAMPLE_VIDEOS = [
    {"site": "YouTube", "type": "Teaser", "official": True, "key": "TEASER1",
     "name": "First Teaser"},
    {"site": "YouTube", "type": "Trailer", "official": True, "key": "CHAR1",
     "name": "Doma [Subtitled]"},
    {"site": "YouTube", "type": "Trailer", "official": True, "key": "VS1",
     "name": "VS TRAILER 3 [Subtitled]"},
    {"site": "YouTube", "type": "Featurette", "official": True, "key": "FEAT1",
     "name": "The Team Breaks Down The Animation"},
    {"site": "YouTube", "type": "Trailer", "official": True, "key": "MAIN1",
     "name": "Official Trailer"},
    {"site": "YouTube", "type": "Trailer", "official": True, "key": "DUB1",
     "name": "Official Trailer Dub"},
    {"site": "Vimeo", "type": "Trailer", "official": True, "key": "VIM1",
     "name": "Official Trailer"},
]


class TrailerPickTest(unittest.TestCase):
    def test_prefers_official_youtube_trailer(self):
        picked = th.pick_trailer_key(SAMPLE_VIDEOS)
        self.assertIsNotNone(picked)
        self.assertEqual(picked["key"], "MAIN1")

    def test_ranks_all_candidates_for_fallback(self):
        ranked = th.rank_trailers(SAMPLE_VIDEOS)
        keys = [v["key"] for v in ranked]
        self.assertEqual(keys[0], "MAIN1")
        self.assertEqual(set(keys), {"TEASER1", "CHAR1", "VS1", "FEAT1",
                                     "MAIN1", "DUB1"})
        self.assertNotIn("VIM1", keys)  # non-YouTube excluded

    def test_falls_back_to_teaser_when_no_trailer(self):
        videos = [v for v in SAMPLE_VIDEOS if v["type"] != "Trailer"]
        picked = th.pick_trailer_key(videos)
        self.assertEqual(picked["key"], "TEASER1")

    def test_no_youtube_returns_none(self):
        self.assertIsNone(th.pick_trailer_key([SAMPLE_VIDEOS[-1]]))
        self.assertIsNone(th.pick_trailer_key([]))


class MiddleStartTest(unittest.TestCase):
    def test_middle_of_long_trailer_accounts_for_playback_lead(self):
        # 120s trailer -> middle 60s display target -> embed start ~55-56s
        start = th.compute_middle_start(120.0, 2.0, 4.5)
        self.assertGreaterEqual(start, 54)
        self.assertLessEqual(start, 57)

    def test_short_trailer_never_goes_negative(self):
        self.assertEqual(th.compute_middle_start(6.0, 2.0, 4.5), 0)
        self.assertEqual(th.compute_middle_start(0.0, 2.0, 4.5), 0)
        # Leaves room for the clip before the trailer ends.
        start = th.compute_middle_start(10.0, 2.0, 4.5)
        self.assertGreaterEqual(start, 0)
        self.assertLessEqual(start, 5)

    def test_no_duration_returns_zero(self):
        self.assertEqual(th.compute_middle_start(0, 2.0, 4.5), 0)


class HookHtmlTest(unittest.TestCase):
    def test_embed_url_is_muted_autoplay_no_controls(self):
        url = th._embed_url("ABC123", 12)
        self.assertIn("youtube.com/embed/ABC123", url)
        self.assertIn("autoplay=1", url)
        self.assertIn("mute=1", url)
        self.assertIn("controls=0", url)
        self.assertIn("start=12", url)

    def test_styles_render_iframe_and_phone_uses_frame_overlay(self):
        url = th._embed_url("ABC123", 12)
        tv = th.build_hook_html("tv_trailer", url)
        self.assertIn(url, tv)
        self.assertIn("tv-screen", tv)
        card = th.build_hook_html("trailer_card", url)
        self.assertIn(url, card)
        self.assertIn("card-screen", card)
        phone = th.build_hook_html("phone_trailer", url)
        self.assertIn(url, phone)
        self.assertIn('src="frame.png"', phone)
        self.assertIn("screen-bg", phone)
        with self.assertRaises(ValueError):
            th.build_hook_html("ai_generated", url)


class HookMetadataTest(unittest.TestCase):
    def test_default_path_and_metadata_roundtrip(self):
        path = th.default_hook_path("anime_feed", 1311031, "tv_trailer")
        self.assertTrue(path.endswith(os.path.join("assets", "hooks", "anime_feed",
                                                    "1311031", "tv_trailer.mp4")))
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = os.path.join(tmp, "tv_trailer.mp4")
            open(mp4, "wb").write(b"not-a-real-mp4")
            meta = {"hook_style": "tv_trailer", "hook_title": "Demon Slayer",
                    "query": "Demon Slayer", "tmdb_id": 1311031}
            with open(th.metadata_path(mp4), "w") as f:
                json.dump(meta, f)
            loaded = th.load_hook_metadata(mp4)
            self.assertEqual(loaded["query"], "Demon Slayer")
            self.assertEqual(loaded["tmdb_id"], 1311031)
        self.assertEqual(th.load_hook_metadata("/no/such/hook.mp4"), {})


if __name__ == "__main__":
    unittest.main()
