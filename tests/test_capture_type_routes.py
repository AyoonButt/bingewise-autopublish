"""
test_capture_type_routes.py — capture_type survives every wiring seam:
mobile marker sidecars, the engine queue run, and story-card burn-in on
Format B. Offline (no ADB/ffmpeg/network).
"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.bridge import build_video_run
from video.capture.mobile import auto_capture as mobile
from video.edit import niche_styler
from video.edit.format_b import build_format_b_spec_from_markers


class MobileMarkersTest(unittest.TestCase):
    def test_writer_emits_capture_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "clip.mp4")
            # hook_path=None => no hook offset, so marker times pass through.
            mobile._write_markers_sidecar(
                out, None, {"feed_start": 10.0}, capture_type="type3")
            markers = json.load(open(os.path.splitext(out)[0] + ".markers.json"))
            self.assertEqual(markers["capture_type"], "silent_reveal")
            self.assertEqual(markers["feed_start"], 10.0)

    def test_default_is_reaction_reveal(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "clip.mp4")
            mobile._write_markers_sidecar(out, None, {})
            markers = json.load(open(os.path.splitext(out)[0] + ".markers.json"))
            self.assertEqual(markers["capture_type"], "reaction_reveal")


class QueueFieldTest(unittest.TestCase):
    def test_build_video_run_carries_capture_type(self):
        run = build_video_run("anime_feed", "caption", video_path="/x.mp4",
                              capture_type="type4")
        self.assertEqual(run["capture_type"], "shared_watchlist")
        self.assertEqual(run["media_type"], "video")
        self.assertEqual(run["status"], "draft")

    def test_capture_type_absent_is_none(self):
        run = build_video_run("anime_feed", "caption")
        self.assertIsNone(run["capture_type"])


class WebTypeDispatchTest(unittest.TestCase):
    def test_type4_dispatches_to_dual_capture(self):
        try:
            from video.capture.web import web_auto_capture as web
        except ImportError:
            self.skipTest("playwright is not installed in this environment")

        class DummyChoreography:
            name = "anime_feed_web"
            capture_markers = {}

            def execute_dual(self, *args, **kwargs):
                return {}

        with mock.patch.object(web, "load_web_choreography", return_value=DummyChoreography()), \
             mock.patch.object(web, "_run_one_dual", return_value="/dual.mp4") as dual:
            result = web.run_one("anime_feed_web", 0, capture_type="type4")
        dual.assert_called_once()
        self.assertEqual(result, "/dual.mp4")


class FormatBStoryCardsTest(unittest.TestCase):
    def test_split_screen_segment_builds_dual_overlay_graph(self):
        from video.edit.edit_spec import EditSpec, Segment
        from video.edit.ffmpeg_processor import _build_filter_complex

        spec = EditSpec(segments=[
            Segment(0.0, 2.0, 1.0, source=0),
            Segment(10.0, 16.0, 1.0, source=0, layout="split",
                    pair_source=1, pair_start=8.0, pair_end=14.0),
            Segment(20.0, 24.0, 1.0, source=0),
        ])
        fc, _v, _a = _build_filter_complex(
            spec, 1080, 1920, 14.0, None, [], None, [])
        self.assertIn("color=c=0x0E0E13:s=1080x1920", fc)
        self.assertIn("overlay=x=12:y=496", fc)
        self.assertIn("overlay=x=546:y=496", fc)
        self.assertIn("trim=start=10.0000:end=16.0000", fc)
        self.assertIn("trim=start=8.0000:end=14.0000", fc)
        self.assertIn("concat=n=3", fc)

    def test_phone_hook_segment_builds_two_phone_graph(self):
        from video.edit.edit_spec import EditSpec, Segment
        from video.edit.ffmpeg_processor import _build_filter_complex
        from video.edit import two_phone_hook as tph

        spec = EditSpec(segments=[
            Segment(10.0, 12.0, 1.0, source=0, layout="phones",
                    pair_source=1, pair_start=8.0, pair_end=10.0),
            Segment(12.0, 16.0, 1.0, source=0, layout="phones",
                    pair_source=1, pair_start=10.0, pair_end=14.0),
            Segment(20.0, 24.0, 1.0, source=0, layout="phone"),
        ])
        fc, _v, _a = _build_filter_complex(
            spec, 1080, 1920, 18.0, None, [], None, [], [],
            frame_idx=9, single_frame_idx=10)
        self.assertIn(f"overlay=x={tph.LEFT_SCREEN_X}:y={tph.SCREEN_Y}", fc)
        self.assertIn(f"overlay=x={tph.RIGHT_SCREEN_X}:y={tph.SCREEN_Y}", fc)
        self.assertIn(f"overlay=x={tph.SINGLE_SCREEN_X}:y={tph.SCREEN_Y}", fc)
        self.assertIn(f"scale={tph.SCREEN_W}:{tph.SCREEN_H}", fc)
        self.assertIn("[9:v]format=rgba", fc)
        self.assertIn("[10:v]format=rgba", fc)
        self.assertIn("phone_frame0", fc)
        self.assertIn("phone1_frame2", fc)
        self.assertIn("concat=n=3", fc)
        # Without frame inputs the screens still build on their own.
        fc2, _v2, _a2 = _build_filter_complex(
            spec, 1080, 1920, 18.0, None, [], None, [], [])
        self.assertNotIn("phone_frame0", fc2)
        self.assertNotIn("phone1_frame2", fc2)

    def test_web_capture_skips_os_chrome_crop_for_header_visibility(self):
        from video.edit.edit_spec import EditSpec, Segment
        from video.edit.ffmpeg_processor import _build_filter_complex

        spec = EditSpec(segments=[Segment(0.0, 2.0)])
        android_fc, _v, _a = _build_filter_complex(
            spec, 1080, 1920, 2.0, None, [], None, [])
        self.assertIn("crop=1080:1725:0:65", android_fc)
        web_fc, _v2, _a2 = _build_filter_complex(
            spec, 1080, 1920, 2.0, None, [], None, [], [],
            crop_os_chrome=False)
        self.assertNotIn("crop=1080:1725:0:65", web_fc)
        self.assertIn("scale=1080:1920", web_fc)

    def test_two_phone_frame_has_transparent_screen_windows(self):
        from PIL import Image
        from video.edit import two_phone_hook as tph

        im = Image.open(tph.ensure_frame(None))
        self.assertEqual(im.size, (tph.WIDTH, tph.HEIGHT))
        self.assertEqual(im.mode, "RGBA")
        for sx in (tph.LEFT_SCREEN_X, tph.RIGHT_SCREEN_X):
            center = (sx + tph.SCREEN_W // 2, tph.SCREEN_Y + tph.SCREEN_H // 2)
            self.assertEqual(im.getpixel(center)[3], 0)
            self.assertEqual(im.getpixel((sx + 4, tph.SCREEN_Y + 4))[3], 255)
        self.assertEqual(im.getpixel((0, 0))[3], 255)
        # Single centered phone frame for the payoff.
        single = Image.open(tph.ensure_frame(None, mode="single"))
        center = (tph.SINGLE_SCREEN_X + tph.SCREEN_W // 2,
                  tph.SCREEN_Y + tph.SCREEN_H // 2)
        self.assertEqual(single.getpixel(center)[3], 0)
        self.assertEqual(single.getpixel((tph.LEFT_SCREEN_X + 4, tph.SCREEN_Y + 4))[3], 255)

    def test_story_card_intro_only_for_format_b(self):
        from video.edit.edit_spec import EditSpec, Segment
        spec = EditSpec(segments=[Segment(0.0, 12.0)])
        out = niche_styler.apply_story_cards(
            spec, 12.0, {"intro": "/tmp/cover.png", "cta": "/tmp/cta.png"},
            intro_duration=2.0, include_cta=False)
        self.assertEqual([(o.role, o.duration) for o in out.image_overlays],
                         [("intro", 2.0)])

    def test_cards_apply_to_format_b_spec(self):
        spec, _ = build_format_b_spec_from_markers(
            primary_markers={"watchlist_start": 0.0, "list_refresh_shown": 4.0,
                             "watchlist_end": 8.0},
            updater_markers={"search_start": 0.0, "saved_end": 3.0},
        )
        result = niche_styler.apply_story_cards(
            spec, sum(s.end - s.start for s in spec.segments),
            {"intro": "/tmp/cover.png", "cta": "/tmp/cta.png"},
        )
        self.assertEqual([o.role for o in result.image_overlays], ["intro", "cta"])
        self.assertEqual(result.image_overlays[0].duration, 2.5)


if __name__ == "__main__":
    unittest.main()
