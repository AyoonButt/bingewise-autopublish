"""Tests for the existing-watchlist Reels pipeline CLI/module."""
import json
import os
import tempfile
import unittest
from unittest import mock

from video.edit import watchlist_reel
from video.choreography import story_card_export

SAMPLE_WATCHLIST = {
    "watchlist": {
        "id": 777, "name": "MCU picks", "description": "Superhero team-ups",
        "coverColor": "#B91C1C", "isPublic": True,
    },
    "items": [
        {"title": "Iron Man", "tmdbId": 1726, "mediaType": "movie",
         "posterPath": "/a.jpg", "backdropPath": "/ab.jpg",
         "overview": "A billionaire builds an armored suit and becomes a superhero.",
         "releaseYear": 2008, "position": 1},
        {"title": "The Avengers", "tmdbId": 24428, "mediaType": "movie",
         "posterPath": "/b.jpg", "backdropPath": "/bb.jpg",
         "overview": "Earth's mightiest heroes assemble to stop an alien invasion.",
         "releaseYear": 2012, "position": 2},
    ],
}


class WatchlistReelTest(unittest.TestCase):
    def test_slugify_list_name(self):
        self.assertEqual(watchlist_reel.slugify_list("MCU picks!"), "mcu_picks")
        self.assertEqual(watchlist_reel.slugify_list(""), "watchlist")

    def test_load_json_and_markers_payload(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "wl.json")
            with open(p, "w") as fh:
                json.dump(SAMPLE_WATCHLIST, fh)
            wl = watchlist_reel.load_watchlist_payload(json_path=p)
            self.assertEqual(wl["name"], "MCU picks")
            self.assertEqual(len(wl["items"]), 2)

            markers = {"story_watchlist": json.dumps(wl)}
            mp = os.path.join(td, "markers.json")
            with open(mp, "w") as fh:
                json.dump(markers, fh)
            from_markers = watchlist_reel.load_watchlist_payload(markers_path=mp)
            self.assertEqual(from_markers["name"], "MCU picks")
            self.assertEqual(from_markers["items"][1]["title"], "The Avengers")

    def test_render_watchlist_reel_wires_cards_markers_music_eval(self):
        wl = story_card_export.normalize_watchlist_payload(SAMPLE_WATCHLIST, 777)
        fake_report = {"passed": True, "score": 100, "metrics": {},
                       "recommendations": [], "checks": []}
        markers_seen = {}

        def fake_render(raw_path, slug, markers):
            markers_seen.update(markers)
            markers["story_card_music"] = "simulacra.mp3"
            markers["story_card_music_bpm"] = 128.0
            markers["story_card_music_score"] = 0.81
            markers["story_card_music_reasons"] = "action, sci-fi, epic"
            markers["story_card_count"] = 4
            return "/tmp/mcu_777_slideshow_music.mp4"

        with mock.patch("video.choreography.story_card_cards.prepare_studio_cards",
                        return_value=["01_cover.png", "02_body_01.png",
                                      "03_body_02.png", "04_cta.png"]) as prep, \
             mock.patch("video.edit.watcher._render_story_card_slideshow",
                        side_effect=fake_render), \
             mock.patch("video.evaluate.evaluate_video", return_value=fake_report), \
             mock.patch("video.evaluate.save_evaluation_report", return_value="/tmp/report.json"):
            res = watchlist_reel.render_watchlist_reel(wl, slug="mcu")

        prep.assert_called_once()
        self.assertEqual(res["slug"], "mcu")
        self.assertEqual(res["processed_path"], "/tmp/mcu_777_slideshow_music.mp4")
        self.assertEqual(res["card_count"], 4)
        self.assertEqual(markers_seen["capture_type"], "story_card")
        self.assertEqual(markers_seen["capture_backend"], "watchlist")
        self.assertEqual(markers_seen["story_card_count"], 4)
        self.assertEqual(res["markers"]["story_card_music"], "simulacra.mp3")
        self.assertTrue(res["report"]["passed"])
        # direct-render markers skip capture lifecycle checks
        self.assertNotIn("account_deleted", res["markers"])

    def test_render_watchlist_reel_uses_name_slug_and_requires_items(self):
        wl = story_card_export.normalize_watchlist_payload(SAMPLE_WATCHLIST, 777)
        with self.assertRaises(ValueError):
            watchlist_reel.render_watchlist_reel({"name": "Empty", "items": []})
        with mock.patch("video.choreography.story_card_cards.prepare_studio_cards",
                        return_value=["01_cover.png"]) as prep, \
             mock.patch("video.edit.watcher._render_story_card_slideshow",
                        return_value="/tmp/out.mp4"), \
             mock.patch("video.evaluate.evaluate_video",
                        return_value={"passed": True, "score": 100,
                                      "metrics": {}, "recommendations": []}), \
             mock.patch("video.evaluate.save_evaluation_report", return_value="/tmp/r.json"):
            res = watchlist_reel.render_watchlist_reel(wl)
        self.assertEqual(res["slug"], "mcu_picks")
        self.assertEqual(prep.call_args.args[0], "mcu_picks")

    def test_upload_and_queue_uploads_and_creates_draft(self):
        rendered = {
            "slug": "mcu", "watchlist_name": "MCU picks",
            "processed_path": "/tmp/out.mp4",
            "markers": {},
            "report": {"passed": True, "score": 100, "metrics": {},
                       "recommendations": []},
        }
        with mock.patch("shared.publish.r2_uploader.upload",
                        return_value="https://r2.example/mcu.mp4") as upload, \
             mock.patch("shared.publish.caption_generator.generate",
                        return_value="MCU caption") as caption, \
             mock.patch("engine.bridge.enqueue_video_run",
                        return_value={"run_id": "vid_test"}) as enqueue:
            out = watchlist_reel.upload_and_queue(rendered, queue_dir="/tmp/q")
        upload.assert_called_once_with("/tmp/out.mp4")
        caption.assert_called_once_with("mcu")
        self.assertEqual(out["video_url"], "https://r2.example/mcu.mp4")
        self.assertEqual(out["run"]["run_id"], "vid_test")
        kwargs = enqueue.call_args.kwargs
        self.assertEqual(kwargs["capture_type"], "story_card")
        self.assertEqual(kwargs["video_url"], "https://r2.example/mcu.mp4")
        self.assertEqual(kwargs["evaluation"]["passed"], True)

    def test_evaluate_direct_watchlist_backend_skips_capture_warnings(self):
        from video.evaluate import evaluate_video
        from tests.test_video_evaluation import _probe

        markers = {
            "capture_type": "story_card",
            "capture_backend": "watchlist",
            "story_card_count": 4,
            "story_card_dir": "/tmp/cards/mcu",
            "story_watchlist": json.dumps({
                "watchlist": {"name": "MCU picks"}, "items": [{"title": "Iron Man"}]
            }),
        }
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "mcu_slideshow.mp4")
            with open(out, "wb") as fh:
                fh.write(b"video")
            report = evaluate_video(
                slug="mcu", capture_type="story_card",
                processed_path=out, markers=markers,
                story_card_slideshow=True, voiceovers={},
                probe_fn=lambda p: _probe(14.0),
            )
        self.assertTrue(report["passed"], report["checks"])
        ids = {c["id"] for c in report["checks"]}
        self.assertIn("watchlist_source_present", ids)
        self.assertNotIn("account_cleanup", ids)
        self.assertNotIn("welcome_moods_recorded", ids)
        self.assertNotIn("visible_tap_indicator", ids)


if __name__ == "__main__":
    unittest.main()
