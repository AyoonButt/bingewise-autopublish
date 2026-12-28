"""
test_story_card_capture.py — Type 2 wiring: story-card export folder,
mobile watchlist_story choreography, web story-card sheet segment, and
watcher slideshow assembly. Offline: fake ADB/web, no device/network/ffmpeg.
"""

import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from video.choreography import story_card_export
from video.choreography.watchlist_story import WatchlistStoryChoreography
from video.choreography.web_base import WebChoreography
from video.edit.niche_styler import _clip_to_window
from video.edit.edit_spec import Segment


def _write_png(path, payload=b"png"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(payload)
    return path


class StoryCardExportTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="bw_cards_")
        self._patch = mock.patch.object(story_card_export, "MARKETING_STORY_CARDS_DIR", self._tmp)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()

    def test_store_order_and_listing(self):
        a = _write_png(os.path.join(self._tmp, "src", "a.png"))
        b = _write_png(os.path.join(self._tmp, "src", "b.png"))
        first = story_card_export.store_card(a, "anime_feed", 0, "Polaroid")
        second = story_card_export.store_card(b, "anime_feed", 1, "Film Strip")
        self.assertTrue(first.endswith("01_polaroid.png"))
        self.assertTrue(second.endswith("02_film_strip.png"))
        self.assertEqual(story_card_export.exported_cards("anime_feed"), [first, second])

    def test_reset_clears_previous_run(self):
        story_card_export.store_card(_write_png(os.path.join(self._tmp, "x.png")),
                                     "anime_feed", 0, "Collage")
        story_card_export.reset_cards("anime_feed")
        self.assertEqual(story_card_export.exported_cards("anime_feed"), [])

    def test_export_feeds_slideshow_frames(self):
        from engine.bridge import story_card_frames

        for i, variant in enumerate(["Polaroid", "Collage", "Fan"]):
            story_card_export.store_card(
                _write_png(os.path.join(self._tmp, "src", f"{i}.png")),
                "anime_feed", i, variant)
        frames = story_card_frames(story_card_export.cards_dir("anime_feed"))
        self.assertEqual([f["role"] for f in frames], ["cover", "body", "body"])

    def test_watchlist_payload_and_markers_roundtrip(self):
        payload = {
            "watchlist": {"id": 47, "name": "Anime picks",
                          "description": "Seed", "coverColor": "#7C3AED"},
            "items": [
                {"title": "Attack on Titan", "tmdbId": 1429, "mediaType": "tv",
                 "posterPath": "/a.jpg", "backdropPath": "/ab.jpg",
                 "overview": "Humanity fights giants. More.", "releaseYear": 2013,
                 "position": 1},
            ],
        }
        normalized = story_card_export.normalize_watchlist_payload(payload, 47)
        self.assertEqual(normalized["name"], "Anime picks")
        self.assertEqual(normalized["items"][0]["title"], "Attack on Titan")
        self.assertEqual(normalized["items"][0]["release_year"], 2013)
        fields = story_card_export.watchlist_marker_fields(normalized)
        self.assertEqual(fields["story_watchlist_id"], 47)
        decoded = story_card_export.watchlist_from_markers(fields)
        self.assertEqual(decoded["items"][0]["overview"], "Humanity fights giants. More.")

    def test_font_import_in_studio_index_includes_montserrat(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        index = os.path.join(
            root, "web", "composeApp", "src", "wasmJsMain", "resources", "index.html")
        self.assertTrue(os.path.exists(index))
        with open(index, encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("family=Montserrat", html)


class Type2ClipWindowTest(unittest.TestCase):
    def test_story_window_clips_segments(self):
        segments = [Segment(0.0, 100.0)]
        clipped = _clip_to_window(
            segments,
            {"capture_type": "type2", "story_start": 20.0, "story_end": 40.0},
            "type2")
        self.assertEqual(len(clipped), 1)
        self.assertAlmostEqual(clipped[0].start, 19.5)
        self.assertAlmostEqual(clipped[0].end, 41.0)

    def test_missing_markers_leave_timeline(self):
        segments = [Segment(0.0, 10.0)]
        self.assertEqual(_clip_to_window(segments, {"capture_type": "type2"}, "type2"), segments)


class FakeADB:
    def __init__(self, gallery_files):
        self.gallery_files = gallery_files
        self.taps = []
        self.opened_urls = []
        self.recorded = False

    def clear_app_data(self): pass
    def launch_app(self): pass
    def dismiss_coachmark_if_present(self): return False
    def clear_dir(self, remote): self.gallery_files_cleared = remote
    def open_url(self, url, delay=0.0): self.opened_urls.append(url)
    def wait_for_text(self, text, timeout=10.0, contains=False): return True
    def start_recording(self): self.recorded = True
    def stop_recording(self): self.recorded = False

    def tap_text(self, text, n=0, contains=False, delay=0.0, timeout=8.0):
        self.taps.append(text)
        return True

    def pull_dir(self, remote_dir, local_dir):
        for i, name in enumerate(self.gallery_files):
            _write_png(os.path.join(local_dir, name), payload=f"card{i}".encode())
        return local_dir


class MobileWatchlistStoryTest(unittest.TestCase):
    def test_markers_and_card_export(self):
        tmp = tempfile.mkdtemp(prefix="bw_mobile_story_")
        adb = FakeADB(["watchlist-response.png"])
        choreo = WatchlistStoryChoreography()
        choreo._create_account = lambda adb_: setattr(
            choreo, "_capture_credentials", ("bwdemo1", "pw"))
        choreo._setup_onboarding = lambda adb_: None
        choreo._delete_account = lambda adb_: None
        fake_watchlist = {
            "id": 36, "name": "Anime picks", "description": "Seed", "accent": "#7C3AED",
            "items": [
                {"title": "Attack on Titan", "poster_path": "/a.jpg", "rank": 1},
                {"title": "Naruto", "poster_path": "/n.jpg", "rank": 2},
            ],
        }

        with mock.patch.object(story_card_export, "MARKETING_STORY_CARDS_DIR", tmp), \
             mock.patch.object(story_card_export, "seed_watchlist", return_value=36), \
             mock.patch.object(story_card_export, "fetch_watchlist", return_value=fake_watchlist), \
             mock.patch("video.choreography.watchlist_story.time.sleep"):
            choreo.execute(adb, None)

        markers = choreo.capture_markers
        self.assertAlmostEqual(markers["story_open"], 0.0, places=1)
        self.assertIn("story_card_1", markers)
        self.assertIn("story_end", markers)
        self.assertIn("bingewise://watchlist/36", adb.opened_urls[0])
        self.assertIn("Story", adb.taps)
        self.assertIn("Save", adb.taps)
        self.assertNotIn("Try another design", adb.taps)
        self.assertEqual(markers["story_card_mode"], "studio_slideshow")
        self.assertIn(story_card_export.STORY_WATCHLIST_MARKER, markers)
        self.assertEqual(markers["story_card_body_count"], 2)
        self.assertEqual(len(choreo.exported_cards), 1)
        self.assertTrue(choreo.exported_cards[0].endswith("01_watchlist-response.png"))


class FakeDownload:
    def __init__(self, path):
        self._path = path

    def path(self):
        return self._path


class FakeDownloadInfo:
    def __init__(self, path):
        self.value = FakeDownload(path)


class FakePage:
    def __init__(self, download_path):
        self._download_path = download_path

    def expect_download(self, timeout=0):
        outer = self

        class _Ctx:
            def __enter__(self):
                return FakeDownloadInfo(outer._download_path)

            def __exit__(self, *exc):
                return False

        return _Ctx()


class FakeWeb:
    def __init__(self, download_path):
        self.page = FakePage(download_path)
        self.clicks = []
        self.gotos = []
        self.waits = []

    def goto(self, path): self.gotos.append(path)
    def wait(self, seconds): self.waits.append(seconds)
    def wait_for_text(self, text, timeout=0): self.waits.append(text)

    def click_button(self, name, exact=False, timeout=0):
        self.clicks.append(name)

    def mark_helpers(self): pass


class WebStoryCardSegmentTest(unittest.TestCase):
    FAKE_WATCHLIST = {
        "name": "Anime picks", "description": "Seed", "accent": "#7C3AED",
        "items": [
            {"title": "Attack on Titan", "poster_path": "/a.jpg", "rank": 1},
            {"title": "Naruto", "poster_path": "/n.jpg", "rank": 2},
        ],
    }

    def test_single_cover_downloaded_with_watchlist_items(self):
        tmp = tempfile.mkdtemp(prefix="bw_web_story_")
        src = _write_png(os.path.join(tmp, "download.png"))
        web = FakeWeb(src)
        choreo = WebChoreography()
        choreo.name = "anime_feed"
        choreo._seeded_watchlist_id = 36
        choreo._recording_start = time.time()

        with mock.patch.object(story_card_export, "MARKETING_STORY_CARDS_DIR", tmp), \
             mock.patch.object(story_card_export, "fetch_watchlist",
                               return_value=self.FAKE_WATCHLIST):
            choreo._record_story_card_segment(web)
            exported = story_card_export.exported_cards("anime_feed")

        self.assertIn("/watchlist/36", web.gotos[0])
        self.assertIn("Share story card", web.clicks)
        self.assertEqual(web.clicks.count("Download PNG"), 1)
        self.assertIn("Polaroid", web.clicks)
        self.assertIn("story_start", choreo.capture_markers)
        self.assertIn("story_end", choreo.capture_markers)
        self.assertEqual(choreo.capture_markers["story_card_mode"], "studio_slideshow")
        self.assertEqual(choreo.capture_markers["story_card_count"], 1)
        self.assertEqual(choreo.capture_markers["story_card_body_count"], 2)
        self.assertIn(story_card_export.STORY_WATCHLIST_MARKER, choreo.capture_markers)
        self.assertEqual(len(exported), 1)
        self.assertTrue(exported[0].endswith("01_cover.png"))

    def test_watchlist_fetch_failure_falls_back_to_variants(self):
        tmp = tempfile.mkdtemp(prefix="bw_web_story_fb_")
        src = _write_png(os.path.join(tmp, "download.png"))
        web = FakeWeb(src)
        choreo = WebChoreography()
        choreo.name = "anime_feed"
        choreo._seeded_watchlist_id = 36
        choreo._recording_start = time.time()

        with mock.patch.object(story_card_export, "MARKETING_STORY_CARDS_DIR", tmp), \
             mock.patch.object(story_card_export, "fetch_watchlist", return_value=None):
            choreo._record_story_card_segment(web)
            exported = story_card_export.exported_cards("anime_feed")

        self.assertEqual(web.clicks.count("Download PNG"), len(choreo.STORY_VARIANTS))
        self.assertEqual(choreo.capture_markers["story_card_mode"], "variants")
        self.assertEqual(choreo.capture_markers["story_card_count"], len(choreo.STORY_VARIANTS))
        self.assertEqual(len(exported), len(choreo.STORY_VARIANTS))

    def test_missing_watchlist_link_is_guarded(self):
        class NoListPage(FakePage):
            def locator(self, selector):
                class _Loc:
                    @property
                    def first(self): return self

                    def count(self): return 0
                return _Loc()

        web = FakeWeb(None)
        web.page = NoListPage(None)
        choreo = WebChoreography()
        choreo.name = "anime_feed"
        choreo._recording_start = time.time()
        with mock.patch.object(story_card_export, "MARKETING_STORY_CARDS_DIR",
                               tempfile.mkdtemp(prefix="bw_web_story2_")):
            choreo._record_story_card_segment(web)  # must not raise
        self.assertIn("story_end", choreo.capture_markers)


class WatcherType2Test(unittest.TestCase):
    def test_slideshow_rendered_from_exported_cards(self):
        from video.edit import watcher

        tmp = tempfile.mkdtemp(prefix="bw_type2_watch_")
        _write_png(os.path.join(tmp, "anime_feed", "01_polaroid.png"))
        _write_png(os.path.join(tmp, "anime_feed", "02_collage.png"))

        with mock.patch.object(story_card_export, "MARKETING_STORY_CARDS_DIR", tmp), \
             mock.patch.object(watcher, "PROCESSED_DIR", tmp), \
             mock.patch("video.edit.music_selector.select_music_for_list", return_value=None), \
             mock.patch("slideshow.slideshow.build_slideshow", return_value="x") as build, \
             mock.patch("video.edit.niche_styler.get_style",
                        return_value=("neutral", None, None)):
            out = watcher._render_story_card_slideshow("/in/anime_feed_1.mp4", "anime_feed", {})

        self.assertTrue(out.endswith("anime_feed_1_slideshow.mp4"))
        build.assert_called_once()
        frames = build.call_args[0][0]
        self.assertEqual([f["role"] for f in frames], ["cover", "body"])
        self.assertEqual(frames[0]["headline"], "Anime Feed")
        self.assertEqual(frames[1]["title"], "Collage")
        self.assertFalse(frames[0].get("pre_rendered"))

    def test_studio_slideshow_renders_cover_body_per_item_and_cta(self):
        from video.edit import watcher
        from video.choreography import story_card_cards

        try:
            from PIL import Image
        except Exception:
            self.skipTest("Pillow not installed")
        tmp = tempfile.mkdtemp(prefix="bw_type2_studio_")
        cards_dir = os.path.join(tmp, "anime_feed")
        os.makedirs(cards_dir, exist_ok=True)
        Image.new("RGB", (1080, 1920), (20, 20, 30)).save(
            os.path.join(cards_dir, "01_polaroid.png"))
        watchlist = {
            "id": 47, "name": "Anime picks", "description": "Seed picks",
            "accent": "#7C3AED",
            "items": [
                {"title": "Attack on Titan", "poster_path": "/a.jpg",
                 "overview": "Humanity fights giants behind walls. More text.", "rank": 1,
                 "release_year": 2013, "media_type": "tv"},
                {"title": "Naruto", "poster_path": "/n.jpg",
                 "overview": "A young ninja chases his dream.", "rank": 2,
                 "release_year": 2002, "media_type": "tv"},
            ],
        }
        markers = {
            "capture_type": "story_card",
            "story_card_dir": cards_dir,
            "story_card_mode": "studio_slideshow",
            **story_card_export.watchlist_marker_fields(watchlist),
        }

        with mock.patch.object(story_card_export, "MARKETING_STORY_CARDS_DIR", tmp), \
             mock.patch.object(watcher, "PROCESSED_DIR", tmp), \
             mock.patch("video.edit.music_selector.select_music_for_list", return_value=None), \
             mock.patch.object(story_card_cards, "fetch_image_bytes", return_value=None), \
             mock.patch("slideshow.slideshow.build_slideshow", return_value="x") as build, \
             mock.patch("video.edit.niche_styler.get_style",
                        return_value=("neutral", None, None)):
            out = watcher._render_story_card_slideshow(
                "/in/anime_feed_1.mp4", "anime_feed", markers)
            names = [os.path.basename(p)
                     for p in story_card_export.exported_cards("anime_feed")]

        self.assertTrue(out.endswith("anime_feed_1_slideshow.mp4"))
        self.assertEqual(names, [
            "01_cover.png", "02_body_01.png", "03_body_02.png", "04_cta.png",
        ])
        build.assert_called_once()
        frames = build.call_args[0][0]
        self.assertEqual([f["role"] for f in frames], ["cover", "body", "body", "cta"])
        self.assertTrue(all(f.get("pre_rendered") for f in frames))
        self.assertEqual(frames[0]["headline"], "Anime picks")
        self.assertEqual(frames[1]["title"], "Attack on Titan")
        self.assertEqual(frames[2]["title"], "Naruto")
        self.assertEqual(frames[3]["text"], "Open the full watchlist")
        self.assertEqual(build.call_args.kwargs["seconds_per_frame"], 2.0)
        self.assertEqual(markers["story_card_count"], 4)
        self.assertEqual(markers["story_card_body_count"], 2)
        self.assertEqual(markers["story_card_mode"], "studio_slideshow")
        # Cover survived the regeneration; body/CTA cards are valid 1080x1920 PNGs.
        with Image.open(os.path.join(cards_dir, "02_body_01.png")) as body:
            self.assertEqual(body.size, (1080, 1920))
        with Image.open(os.path.join(cards_dir, "04_cta.png")) as cta:
            self.assertEqual(cta.size, (1080, 1920))

    def test_slideshow_seconds_no_card_cap(self):
        from video.choreography.story_card_cards import slideshow_seconds_for_cards

        for count in (3, 5, 7, 10, 17, 25):
            self.assertEqual(slideshow_seconds_for_cards(count), 2.0)
        temp_cases = {1: 6.0, 2: 3.0}
        for count, seconds in temp_cases.items():
            self.assertEqual(slideshow_seconds_for_cards(count), seconds)
            self.assertEqual(seconds * count, 6.0)

    def test_no_card_cap_renders_every_watchlist_item(self):
        from video.choreography import story_card_cards

        try:
            from PIL import Image
        except Exception:
            self.skipTest("Pillow not installed")
        tmp = tempfile.mkdtemp(prefix="bw_type2_nocap_")
        items = [
            {"title": f"Pick {i}", "poster_path": f"/p{i}.jpg",
             "overview": f"Hook {i}.", "rank": i}
            for i in range(1, 13)
        ]
        watchlist = {"id": 1, "name": "Long list", "accent": "#7C3AED", "items": items}
        tiny = Image.new("RGB", (20, 30), (10, 10, 10))
        with mock.patch.object(story_card_export, "MARKETING_STORY_CARDS_DIR", tmp), \
             mock.patch.object(story_card_cards, "render_cover_card", return_value=tiny), \
             mock.patch.object(story_card_cards, "render_body_card", return_value=tiny), \
             mock.patch.object(story_card_cards, "render_cta_card", return_value=tiny):
            paths = story_card_cards.prepare_studio_cards(
                "anime_feed", watchlist=watchlist, items=watchlist["items"])

        names = [os.path.basename(p) for p in paths]
        self.assertEqual(len(names), 14)  # cover + 12 items + CTA (no cap)
        self.assertEqual(names[0], "01_cover.png")
        self.assertEqual(names[1], "02_body_01.png")
        self.assertEqual(names[12], "13_body_12.png")
        self.assertEqual(names[13], "14_cta.png")

    def test_no_cards_falls_back_to_recording(self):
        from video.edit import watcher

        with mock.patch.object(story_card_export, "MARKETING_STORY_CARDS_DIR",
                               tempfile.mkdtemp(prefix="bw_type2_empty_")):
            self.assertIsNone(
                watcher._render_story_card_slideshow("/in/anime_feed_1.mp4", "anime_feed", {}))


if __name__ == "__main__":
    unittest.main()
