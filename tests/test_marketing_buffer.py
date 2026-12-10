"""
test_marketing_buffer.py — Phase 2 Buffer adapter tests (port of the
studio's BufferApi.kt / BufferRouting.kt / queueViaBuffer caption logic)
plus studio-run import and story-card frame application. All offline.
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.bridge import RunQueue, import_studio_run, story_card_frames, with_story_cards
from shared.publish.buffer_publisher import (
    BufferApi,
    BufferPostMeta,
    build_caption,
    create_post_input,
    frames_to_send,
    generate_description,
    parse_channels,
    parse_create_post,
    publish_run_via_buffer,
)


class FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class FakeBufferSession:
    def __init__(self):
        self.posts = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.posts.append((url, json, headers))
        query = json.get("query", "")
        if "account" in query:
            return FakeResp({"data": {"account": {"id": "a1", "organizations": [{"id": "org-1"}]}}})
        if "Channels" in query:
            return FakeResp({"data": {"channels": [
                {"id": "ch-ig", "service": "instagram", "name": "@bingewise"},
                {"id": "ch-pin", "service": "pinterest", "name": "BingeWise"},
            ]}})
        if "CreatePost" in query:
            return FakeResp({"data": {"createPost": {"post": {"id": "post-1", "status": "queued", "text": "x"}}}})
        return FakeResp({})


class CreatePostInputTest(unittest.TestCase):
    def test_image_assets_and_queue_mode(self):
        payload = create_post_input("ch-ig", "hello", ["https://x/1.png", "https://x/2.png"], None)
        self.assertEqual(payload["mode"], "addToQueue")
        self.assertEqual(payload["schedulingType"], "automatic")
        self.assertEqual(payload["assets"], [{"image": {"url": "https://x/1.png"}},
                                              {"image": {"url": "https://x/2.png"}}])
        self.assertNotIn("metadata", payload)
        self.assertNotIn("dueAt", payload)

    def test_scheduled_meta_and_video_kind(self):
        meta = BufferPostMeta(pinterest_board_id="b1", pinterest_title="T", pinterest_url="https://deep")
        payload = create_post_input("ch-pin", "hi", ["https://x/v.mp4"], "2026-12-24T18:00:00Z",
                                    meta=meta, media_kind="video")
        self.assertEqual(payload["mode"], "customScheduled")
        self.assertEqual(payload["dueAt"], "2026-12-24T18:00:00Z")
        self.assertEqual(payload["assets"], [{"video": {"url": "https://x/v.mp4"}}])
        self.assertEqual(payload["metadata"]["pinterest"],
                         {"boardServiceId": "b1", "title": "T", "url": "https://deep"})

    def test_parsers(self):
        channels = parse_channels({"data": {"channels": [{"id": "1", "service": "instagram", "name": "n"}]}})
        self.assertEqual(channels[0]["formatted_username"], "n")
        ok = parse_create_post({"data": {"createPost": {"post": {"id": "p1"}}}})
        self.assertTrue(ok["success"] and ok["id"] == "p1")
        bad = parse_create_post({"data": {"createPost": {"message": "nope"}}})
        self.assertFalse(bad["success"])
        self.assertEqual(bad["message"], "nope")

    def test_api_profiles_and_schedule_flow(self):
        session = FakeBufferSession()
        api = BufferApi("tok", session=session)
        profiles = api.profiles()
        self.assertEqual([p["service"] for p in profiles], ["instagram", "pinterest"])
        result = api.schedule("ch-ig", "text", ["https://x/1.png"], link_url="https://deep")
        self.assertTrue(result["success"])
        sent = session.posts[-1]
        self.assertEqual(sent[2]["Authorization"], "Bearer tok")
        self.assertEqual(sent[1]["variables"]["input"]["text"], "text\nhttps://deep")


class RoutingAndCaptionTest(unittest.TestCase):
    def test_pinterest_cover_only(self):
        frames = [{"index": 0, "role": "cover"}, {"index": 1, "role": "body"}, {"index": 2, "role": "cta"}]
        self.assertEqual(len(frames_to_send(frames, "Pinterest")), 1)
        self.assertEqual(len(frames_to_send(frames, "Instagram")), 3)

    def test_generate_description(self):
        items = [
            {"genre_ids": [18, 53], "release_year": 1994, "vote_average": 8.0, "media_type": "movie"},
            {"genre_ids": [18], "release_year": 2010, "vote_average": 9.0, "media_type": "movie"},
        ]
        desc = generate_description(items)
        self.assertIn("2 curated picks", desc)
        self.assertIn("drama", desc)
        self.assertIn("1990s\u20132010s", desc)

    def test_platform_captions(self):
        cp = {"headline": "7 picks, ranked"}
        ig = build_caption("Instagram", cp, [], "https://deep/1")
        self.assertIn("Save this for your next movie night \u2022 Link in bio", ig)
        tt = build_caption("TikTok", cp, [], None)
        self.assertIn("Follow for more recommendations", tt)
        pin = build_caption("Pinterest", cp, [], None)
        self.assertTrue(pin.startswith("7 picks, ranked"))
        self.assertLessEqual(len(pin), 320)


class FakeBufferApi:
    def __init__(self):
        self.scheduled = None

    def profiles(self):
        return [{"id": "ch-ig", "service": "instagram", "formatted_username": "@bw"},
                {"id": "ch-tt", "service": "tiktok", "formatted_username": "@bw"}]

    def pinterest_boards(self, channel_id):
        return ["board-1"]

    def schedule(self, profile_id, text, media_urls, scheduled_at_iso=None, meta=None, media_kind="image"):
        self.scheduled = {"profile_id": profile_id, "text": text, "media_urls": media_urls,
                          "scheduled_at": scheduled_at_iso, "meta": meta, "media_kind": media_kind}
        return {"success": True, "id": "buf-1", "status": "queued"}


class PublishViaBufferTest(unittest.TestCase):
    def test_slideshow_queues_with_instagram_meta(self):
        api = FakeBufferApi()
        plan = {
            "run_id": "r1", "media_type": "slideshow", "platform": "Instagram",
            "copy_lines": {"headline": "3 picks, ranked"},
            "frames": [
                {"index": 0, "role": "cover", "poster_url": "https://img/c.png"},
                {"index": 1, "role": "body", "title": "Alien", "poster_url": "https://img/p.png",
                 "release_year": 1979, "vote_average": 8.5, "media_type": "movie"},
            ],
        }
        result = publish_run_via_buffer(plan, api=api)
        self.assertEqual(result["buffer_post_id"], "buf-1")
        self.assertEqual(api.scheduled["media_kind"], "image")
        self.assertEqual(len(api.scheduled["media_urls"]), 2)
        self.assertEqual(api.scheduled["meta"].instagram_post_type, "post")
        self.assertIn("3 picks, ranked", api.scheduled["text"])

    def test_video_run_sends_video_asset(self):
        api = FakeBufferApi()
        plan = {"run_id": "r2", "media_type": "video", "platform": "TikTok",
                "copy_lines": {"headline": "Watch this"}, "video_url": "https://r2/v.mp4",
                "scheduled_at": "2026-12-24T18:00:00Z"}
        result = publish_run_via_buffer(plan, api=api)
        self.assertEqual(result["video_url"], "https://r2/v.mp4")
        self.assertEqual(api.scheduled["media_kind"], "video")
        self.assertEqual(api.scheduled["scheduled_at"], "2026-12-24T18:00:00Z")
        self.assertEqual(api.scheduled["meta"].tiktok_title, "Watch this")

    def test_missing_channel_raises(self):
        class NoChannels(FakeBufferApi):
            def profiles(self):
                return []

        plan = {"run_id": "r3", "media_type": "video", "platform": "Instagram",
                "video_url": "https://r2/v.mp4", "copy_lines": {"headline": "x"}}
        with self.assertRaises(RuntimeError):
            publish_run_via_buffer(plan, api=NoChannels())

    def test_local_media_uploaded_via_injected_uploader(self):
        api = FakeBufferApi()
        plan = {"run_id": "r4", "media_type": "video", "platform": "Instagram",
                "video_path": "/tmp/local.mp4", "copy_lines": {"headline": "x"}}
        result = publish_run_via_buffer(plan, api=api, upload_media=lambda p: "https://r2/up.mp4")
        self.assertEqual(result["video_url"], "https://r2/up.mp4")


class StudioImportAndCardsTest(unittest.TestCase):
    def test_import_studio_run_maps_fields(self):
        studio = {
            "postId": 77, "watchlistId": 5, "postFormat": "COUNTDOWN", "platform": "Instagram",
            "coverVariant": "COLLAGE", "badgeMode": "rank", "frameCount": 6, "needsCta": True,
            "copyLines": '{"eyebrow": "WATCHLIST", "headline": "5 picks, ranked", "cta": "Open"}',
            "itemIds": [1, 2, 3], "status": "draft",
        }
        run = import_studio_run(studio)
        self.assertEqual(run["run_id"], "studio_77")
        self.assertEqual(run["media_type"], "slideshow")
        self.assertEqual(run["post_format"], "COUNTDOWN")
        self.assertEqual(run["copy_lines"]["headline"], "5 picks, ranked")
        self.assertEqual(run["caption"], "5 picks, ranked")
        self.assertEqual(run["item_ids"], [1, 2, 3])
        with tempfile.TemporaryDirectory() as td:
            q = RunQueue(td)
            q.enqueue(run)
            self.assertEqual(q.load("studio_77")["post_format"], "COUNTDOWN")

    def test_with_story_cards_replaces_posters(self):
        with tempfile.TemporaryDirectory() as td:
            for name in ("01_cover.png", "02_a.png", "03_b.png"):
                with open(os.path.join(td, name), "wb") as fh:
                    fh.write(b"x")
            plan = {"frames": [
                {"index": 0, "role": "cover", "poster_url": "https://tmdb/c.png"},
                {"index": 1, "role": "body", "poster_url": "https://tmdb/a.png"},
                {"index": 2, "role": "body", "poster_url": "https://tmdb/b.png"},
                {"index": 3, "role": "cta"},
            ]}
            out = with_story_cards(plan, story_card_frames(td))
            self.assertTrue(out["frames"][0]["poster_url"].endswith("01_cover.png"))
            self.assertTrue(out["frames"][0]["story_card"])
            self.assertTrue(out["frames"][2]["poster_url"].endswith("03_b.png"))
            self.assertEqual(len(out["media_urls"]), 3)


if __name__ == "__main__":
    unittest.main()
