"""
test_type4_wiring.py — automatic Type 4 dual -> Format B processing seam.

Offline: marker-derived Format B trims and the watcher's sidecar routing, no
ffmpeg/network. Complements tests/test_capture_types.py (capture/type trims)
and tests/test_format_b_template.py (CLI spec builder).
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from video.edit import watcher
from video.edit.format_b import build_format_b_spec_from_markers


PRIMARY_MARKERS = {
    "capture_type": "type4",
    "hook_end": 2.0,
    "vibe_start": 149.1,
    "vibe_end": 285.1,
    "recommended_reveal": 286.9,
    "feed_start": 286.9,
    "watchlist_start": 308.3,
    "list_refresh_start": 318.8,
    "list_refresh_shown": 335.3,
    "detail_open": 339.7,
    "watchlist_end": 339.8,
    "seeded_watchlist_id": 36,
    "hero_title": "Demon Slayer",
}

UPDATER_MARKERS = {
    "capture_type": "type4",
    "hook_end": 0.0,
    "feed_start": 75.3,
    "search_start": 312.7,
    "detail_open": 316.8,
    "saved_end": 318.2,
    "seeded_watchlist_id": 36,
    "hero_title": "Demon Slayer",
}


class Type4MarkerSpecTest(unittest.TestCase):
    def test_dual_markers_map_to_synced_split_and_payoff(self):
        spec, meta = build_format_b_spec_from_markers(
            slug="anime_feed",
            primary_markers=PRIMARY_MARKERS,
            updater_markers=UPDATER_MARKERS,
        )
        # Two-phone hook (source 0 + updater pair source 1 playing the first
        # 2s of the synced window inside two phone mockups) -> true dual
        # split-screen continuing the action -> refreshed-list/hero-detail
        # payoff (0).
        self.assertEqual([s.source for s in spec.segments], [0, 0, 0])
        phone_hook = spec.segments[0]
        self.assertEqual(phone_hook.layout, "phones")
        self.assertEqual(phone_hook.pair_source, 1)
        self.assertEqual((phone_hook.start, phone_hook.end), meta["phone_hook_trim"])
        self.assertEqual((phone_hook.pair_start, phone_hook.pair_end),
                         meta["phone_hook_pair_trim"])
        # Hook consumes the first 2s of the synced window; the 14s capped split
        # (refresh-inclusive) starts after it and ends through the refresh hold.
        self.assertEqual(meta["phone_hook_trim"], (323.7, 325.7))
        self.assertEqual(meta["phone_hook_pair_trim"], (321.7, 323.7))
        split = spec.segments[1]
        self.assertEqual(split.layout, "phones")
        self.assertEqual(split.pair_source, 1)
        self.assertEqual((split.start, split.end), meta["split_trim"])
        self.assertEqual((split.pair_start, split.pair_end), meta["split_pair_trim"])
        self.assertEqual(meta["split_pair_trim"], (323.7, 335.7))
        self.assertEqual(meta["split_trim"], (325.7, 337.7))
        self.assertEqual(meta["payoff_trim"], (337.7, 339.8))
        self.assertGreaterEqual(meta["split_trim"][1], 335.3 + 2.4 - 1e-6)
        self.assertEqual(meta["hook_trim"], (0.0, 2.0))
        # The hook and the split never replay the same footage.
        self.assertEqual(phone_hook.end, split.start)
        self.assertEqual(spec.segments[2].layout, "phone")
        self.assertTrue(all(s.end > s.start for s in spec.segments))
        total = sum(s.end - s.start for s in spec.segments)
        self.assertGreaterEqual(total, 10.0)
        self.assertLessEqual(total, 20.0)
        texts = [o.text for o in spec.overlays]
        self.assertEqual(texts[0], "We picked Friday's movie in 10 seconds.")
        self.assertIn("One shared list. We both add.", texts)
        self.assertIn("She adds Demon Slayer from her phone.", texts)
        self.assertIn("It's already on my list.", texts)
        self.assertIn("Demon Slayer. Locked in.", texts)
        self.assertIn("Tag your movie-night co-pilot.", texts)
        self.assertEqual(spec.edit_variant, "format_b_dual_split")

    def test_dual_clock_offset_aligns_simultaneous_sources(self):
        # 500ms between updater (A) start and recipient (B) start: the
        # incoming capture is shifted so the same real moment lines up.
        markers = {**PRIMARY_MARKERS, "dual_clock_offset_ms": 500}
        spec, meta = build_format_b_spec_from_markers(
            slug="anime_feed", primary_markers=markers,
            updater_markers=UPDATER_MARKERS)
        # 2s phone-hook window first, then the split continues after it:
        # pair starts at 323.7 - 2.0 + 0.5 = 322.2 (hook), 324.2 (split).
        hook, split = spec.segments[0], spec.segments[1]
        self.assertEqual(hook.layout, "phones")
        self.assertAlmostEqual(hook.pair_start, 322.2, places=2)
        self.assertAlmostEqual(split.start, 325.7, places=2)
        self.assertAlmostEqual(split.pair_start, 324.2, places=2)
        self.assertAlmostEqual(split.end - split.start,
                               split.pair_end - split.pair_start, places=3)
        self.assertEqual(meta["dual_clock_offset_ms"], 500)

    def test_dual_markers_with_hook_include_inline_hook_slot(self):
        spec, meta = build_format_b_spec_from_markers(
            slug="anime_feed",
            primary_markers={**PRIMARY_MARKERS, "hook_end": 2.0},
            updater_markers=UPDATER_MARKERS,
        )
        self.assertEqual([s.source for s in spec.segments], [0, 0, 0])
        self.assertEqual(spec.segments[0].layout, "phones")
        self.assertEqual(meta["hook_trim"], (0.0, 2.0))
        self.assertEqual(spec.overlays[0].text, "We picked Friday's movie in 10 seconds.")
        total = sum(s.end - s.start for s in spec.segments)
        self.assertGreaterEqual(total, 10.0)
        self.assertLessEqual(total, 20.0)

    def test_missing_markers_fall_back_to_valid_windows(self):
        spec, meta = build_format_b_spec_from_markers(slug="horror_feed")
        self.assertEqual([s.source for s in spec.segments], [0, 1, 0])
        self.assertTrue(all(s.end > s.start for s in spec.segments))
        self.assertEqual(meta["list_trim"], (0.0, 4.0))
        self.assertEqual(meta["add_trim"], (0.0, 3.0))

    def test_out_of_order_markers_are_clamped(self):
        spec, meta = build_format_b_spec_from_markers(
            primary_markers={"watchlist_start": 10.0, "watchlist_end": 5.0},
            updater_markers={"search_start": 4.0, "saved_end": 2.0},
        )
        self.assertTrue(all(s.end > s.start for s in spec.segments))
        self.assertGreaterEqual(meta["payoff_trim"][0], meta["list_trim"][1])


class WatcherSidecarRoutingTest(unittest.TestCase):
    def test_updater_sidecar_is_not_processed_standalone(self):
        original = watcher.run_pipeline
        calls = []
        try:
            watcher.run_pipeline = lambda path: calls.append(path)
            event = type("Event", (), {"is_directory": False,
                                       "src_path": "/incoming/anime_feed_20261211_075440.updater.mp4"})()
            watcher.IncomingVideoHandler().on_created(event)
            self.assertEqual(calls, [])
        finally:
            watcher.run_pipeline = original

    def test_primary_recording_is_processed(self):
        original = watcher.run_pipeline
        calls = []
        try:
            watcher.run_pipeline = lambda path: calls.append(path)
            event = type("Event", (), {"is_directory": False,
                                       "src_path": "/incoming/anime_feed_20261211_075440.mp4"})()
            watcher.IncomingVideoHandler().on_created(event)
            self.assertEqual(calls, [event.src_path])
        finally:
            watcher.run_pipeline = original

    def test_wait_for_sidecar_times_out_to_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "nope.updater.mp4")
            self.assertIsNone(watcher._wait_for_sidecar(missing, timeout=0.2))


if __name__ == "__main__":
    unittest.main()
