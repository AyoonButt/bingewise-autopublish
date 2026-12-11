"""
test_marketing_phases.py — Phases 3-6: story-card video cards, hosted API,
scheduler/approval, PostQualityFilter, Bluesky/TasteDive ports, campaigns.
All offline (fake clients/sessions, mocked publishers, tmp queues).
"""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from slideshow import bluesky_parser as bp
from slideshow import quality
from engine.bridge import RunQueue, build_video_run, queue_stats, story_card_paths_for_slug
from engine.campaigns import enqueue_week, plan_week, template_for_slug
from shared.clients import BlueskyApi, TasteDiveApi
from shared.models import BluThreadView, LemmyPostView, TmdbTitle, ParsedPick
from slideshow.pipeline import MarketingPipeline
from engine.scheduler import is_due, run_due_once


def make_post(title, body, community="movies", score=50):
    return LemmyPostView(
        post_id=1, title=title, body=body, url=None, deleted=False, removed=False,
        creator_name="u", community_name=community,
        community_actor_id="https://lemmy.world/c/movies", score=score, num_comments=0,
    )


class FakeTmdb:
    def search_movie(self, query, year=None):
        return [TmdbTitle(id=abs(hash(query)) % 99999, title=query.strip(), poster_path="/p.jpg",
                          popularity=10.0, release_date="2000-01-01")]
    def search_tv(self, query, year=None):
        return []
    def discover_movies(self, sort_by="vote_average.desc", vote_count_gte=500, limit=20):
        return []


class QualityTest(unittest.TestCase):
    def test_list_post_passes(self):
        r = quality.evaluate("Top 5 sci-fi movies", "1. The Matrix\n2. Alien\n3. Arrival", "movies", 100)
        self.assertTrue(r.passed, r.signals)
        self.assertGreaterEqual(r.score, 0.7)

    def test_offtopic_short_question_fails(self):
        r = quality.evaluate("What is this about?", "hello world this is off topic budget election stuff",
                             "movies", 3)
        self.assertFalse(r.passed, r.signals)

    def test_pipeline_filters_before_gate(self):
        body = "1. The Matrix\n2. Alien\n3. Arrival\n"
        good = make_post("Top 5 sci-fi movies", body)
        bad = make_post("What is this about?", "hello world this is off topic budget election stuff")
        lemmy = mock.Mock()
        lemmy.list_community_top.return_value = [good, bad]
        pipe = MarketingPipeline(lemmy=lemmy, tmdb=FakeTmdb())
        report = pipe.run_community("lemmy.world", "movies")
        self.assertEqual(report.filtered_by_quality, 1)
        self.assertEqual(len(report.watchlists), 1)


class BlueskyParserTest(unittest.TestCase):
    def test_structured_list(self):
        picks = bp.parse_list("My top picks:\n1. The Matrix\n2. Alien\n3. Arrival")
        self.assertEqual([p.title_candidate for p in picks], ["The Matrix", "Alien", "Arrival"])

    def test_request_without_list_rejected(self):
        self.assertEqual(bp.parse_list("I need movie recommendations please"), [])

    def test_quoted_conversational_extraction(self):
        picks = bp.parse_list('Been thinking about "The Matrix" and "Alien" lately')
        titles = [p.title_candidate for p in picks]
        self.assertIn("The Matrix", titles)
        self.assertIn("Alien", titles)

    def test_harvest_thread_replies(self):
        thread = BluThreadView.from_api_json({
            "post": {"uri": "at://x/1", "author": {"handle": "op"}, "record": {"text": "movies like X?"}},
            "replies": [
                {"post": {"uri": "at://x/2", "author": {"handle": "a", "displayName": "A"},
                          "record": {"text": "\u2022 'Flow'\n\u2022 'Moon'"}, "likeCount": 10}},
                {"post": {"uri": "at://x/3", "author": {"handle": "b"}, "record": {"text": "Oldboy"},
                          "likeCount": 50}},
                {"post": {"uri": "at://x/4", "author": {"handle": "c"},
                          "record": {"text": "I think you should really watch this one, it changed my life!"}}},
            ],
        })
        out = bp.harvest_thread_replies(thread, "movies like X?")
        titles = [s.title_candidate for s in out]
        self.assertEqual(titles[0], "Oldboy")  # highest score first
        self.assertIn("Flow", titles)
        self.assertIn("Moon", titles)
        self.assertEqual(len(out), 3)


class BlueskyTasteDiveClientTest(unittest.TestCase):
    def test_bluesky_search_and_thread_parse(self):
        captured = {}

        class Resp:
            def __init__(self, payload): self._p = payload
            def raise_for_status(self): pass
            def json(self): return self._p

        class Session:
            def get(self, url, params=None, headers=None, timeout=None):
                captured["url"] = url
                captured["params"] = params
                if "searchPosts" in url:
                    return Resp({"posts": [{"uri": "at://1", "author": {"handle": "a"},
                                            "record": {"text": "1. Alien"}, "likeCount": 3}], "cursor": "c2"})
                return Resp({"thread": {"post": {"uri": "at://t", "author": {"handle": "op"},
                                                 "record": {"text": "q?"}},
                                        "replies": [{"post": {"uri": "at://r", "author": {"handle": "x"},
                                                             "record": {"text": "Alien"}}}]}})

        api = BlueskyApi(access_jwt="jwt", session=Session())
        posts, cursor = api.search_posts("movies", limit=999)
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0].engagement, 3)
        self.assertEqual(cursor, "c2")
        self.assertEqual(captured["params"]["limit"], 100)
        thread = api.get_post_thread("at://t")
        self.assertEqual(thread.replies[0].post.text, "Alien")

    def test_tastedive_similar_parse(self):
        class Resp:
            def raise_for_status(self): pass
            def json(self):
                return {"Similar": {"Info": [{"Name": "Inception", "Type": "movie"}],
                                    "Results": [{"Name": "The Matrix", "Type": "movie", "wTeaser": "t"}]}}

        class Session:
            def get(self, url, params=None, timeout=None):
                assert params["limit"] == 20
                return Resp()

        out = TasteDiveApi("key", session=Session()).get_similar("Inception, Interstellar", limit=99)
        self.assertEqual(out["results"][0]["name"], "The Matrix")
        self.assertEqual(out["info"][0]["name"], "Inception")

    def test_tastedive_watchlist_via_pipeline(self):
        td = mock.Mock()
        td.get_similar.return_value = {"results": [{"name": "Alien", "type": "movie"}, {"name": "Arrival", "type": "movie"}]}
        pipe = MarketingPipeline(tmdb=FakeTmdb(), tastedive_api=td)
        wl = pipe.build_tastedive_watchlist("The Matrix")
        self.assertEqual(wl.source_kind, "tastedive")
        self.assertEqual([i.title for i in wl.items], ["Alien", "Arrival"])


class StoryCardVideoTest(unittest.TestCase):
    def test_stylar_applies_intro_cta_cards(self):
        from video.edit.edit_spec import Segment
        from video.edit.niche_styler import build_edit_spec

        spec = build_edit_spec(
            "shonen_action", [Segment(0.0, 10.0)], story_cards={"intro": "/x/cover.png", "cta": "/x/cta.png"})
        roles = [o.role for o in spec.image_overlays]
        self.assertEqual(roles, ["intro", "cta"])
        self.assertEqual(spec.image_overlays[0].duration, 2.5)
        self.assertIsNone(spec.end_card)  # CTA card replaces branding end card

    def test_no_story_cards_keeps_end_card(self):
        from video.edit.edit_spec import Segment
        from video.edit.niche_styler import build_edit_spec

        spec = build_edit_spec("shonen_action", [Segment(0.0, 10.0)])
        self.assertEqual(spec.image_overlays, [])
        self.assertIsNotNone(spec.end_card)

    def test_filter_complex_includes_full_frame_overlay(self):
        from video.edit.edit_spec import EditSpec, ImageOverlay, Segment
        from video.edit.ffmpeg_processor import _build_filter_complex

        spec = EditSpec(
            segments=[Segment(0.0, 5.0)],
            image_overlays=[ImageOverlay(path="/x/cover.png", start=0.0, duration=2.5, role="intro")],
        )
        fc, _v, _a = _build_filter_complex(spec, 1080, 2400, 5.0, None, [], None, [], image_indices=[3])
        self.assertIn("[3:v]scale=", fc)
        self.assertIn("overlay=x=0:y=0", fc)
        self.assertIn("between(t,0.00,2.50)", fc)

    def test_slug_lookup(self):
        with tempfile.TemporaryDirectory() as td:
            slug_dir = os.path.join(td, "neon_noir")
            os.makedirs(slug_dir)
            for name in ("01_cover.png", "02_a.png", "cta_end.png"):
                with open(os.path.join(slug_dir, name), "wb") as fh:
                    fh.write(b"x")
            paths = story_card_paths_for_slug(td, "neon_noir")
            self.assertTrue(paths["intro"].endswith("01_cover.png"))
            self.assertTrue(paths["cta"].endswith("cta_end.png"))
            self.assertEqual(story_card_paths_for_slug(td, "missing_slug"), {})


class SchedulerTest(unittest.TestCase):
    def test_is_due(self):
        self.assertTrue(is_due({"scheduled_at": None}))
        self.assertTrue(is_due({"scheduled_at": "2020-01-01T00:00:00Z"}))
        self.assertFalse(is_due({"scheduled_at": "2999-01-01T00:00:00Z"}))

    def test_approval_gate_and_retry(self):
        with tempfile.TemporaryDirectory() as td:
            q = RunQueue(td)
            draft = q.enqueue(build_video_run("neon_noir", "cap", video_url="https://r2/v.mp4"))
            approved = q.enqueue(build_video_run("neon_noir", "cap2", video_url="https://r2/v2.mp4"))
            q.approve(approved["run_id"])

            calls = []
            def fake_publish(run, queue=None, **kw):
                calls.append(run["run_id"])
                if run["run_id"] == approved["run_id"]:
                    raise RuntimeError("boom")
                return {"video_url": "https://r2/v.mp4", "instagram_id": "ig"}

            with mock.patch("engine.publisher.publish_queued_run", fake_publish):
                result = run_due_once(q, require_approval=True, max_attempts=3)
            # draft untouched under approval gate; approved failed once -> back to draft with attempts=1
            self.assertNotIn(draft["run_id"], calls)
            self.assertEqual(result["retried"], [approved["run_id"]])
            saved = q.load(approved["run_id"])
            self.assertEqual(saved["status"], "draft")
            self.assertEqual(saved["attempts"], 1)
            self.assertIsNotNone(saved["scheduled_at"])

            # second failure cycle reaches cap -> terminal failed (make due again)
            q.update(approved["run_id"], attempts=2, scheduled_at="2020-01-01T00:00:00+00:00")
            with mock.patch("engine.publisher.publish_queued_run", fake_publish):
                result = run_due_once(q, require_approval=False, max_attempts=3)
            self.assertEqual(result["failed"], [approved["run_id"]])
            self.assertEqual(q.load(approved["run_id"])["status"], "failed")


class Phase6Test(unittest.TestCase):
    def test_approve_and_stats(self):
        with tempfile.TemporaryDirectory() as td:
            q = RunQueue(td)
            run = q.enqueue(build_video_run("heist_capers", "cap"))
            q.approve(run["run_id"])
            with self.assertRaises(ValueError):
                q.approve(run["run_id"])  # no longer draft
            stats = queue_stats(q)
            self.assertEqual(stats["total"], 1)
            self.assertEqual(stats["by_status"], {"queued": 1})
            self.assertEqual(stats["by_media_type"], {"video": 1})


class CampaignTest(unittest.TestCase):
    def test_plan_week_has_slideshow_and_video(self):
        runs = plan_week("neon_cyberpunk", date(2026, 12, 7))  # a Monday
        media = {r["media_type"] for r in runs}
        self.assertEqual(media, {"video", "slideshow"})
        for run in runs:
            self.assertEqual(run["status"], "draft")
            self.assertTrue(run["scheduled_at"].startswith("2026-12-"))
        template = template_for_slug("neon_cyberpunk")
        self.assertIn("genre_prompt", template)

    def test_enqueue_week(self):
        with tempfile.TemporaryDirectory() as td:
            q = RunQueue(td)
            runs = enqueue_week(q, "heist_capers", date(2026, 12, 7))
            self.assertEqual(len(q.list_runs(status="draft")), len(runs))
            self.assertGreaterEqual(len(runs), 2)


class ServerTest(unittest.TestCase):
    def _start(self, queue_dir, token=""):
        from engine.server import make_server

        server = make_server(queue_dir, host="127.0.0.1", port=0, token=token)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, f"http://127.0.0.1:{server.server_address[1]}"

    def _req(self, url, method="GET", body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if data:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("X-Engine-Token", token)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode())

    def test_crud_approve_publish(self):
        with tempfile.TemporaryDirectory() as td:
            server, base = self._start(td)
            try:
                status, health = self._req(base + "/health")
                self.assertEqual(status, 200)
                self.assertTrue(health["ok"])

                run = build_video_run("neon_noir", "cap", video_url="https://r2/v.mp4")
                status, created = self._req(base + "/queue", "POST", run)
                self.assertEqual(status, 201)
                rid = created["run_id"]

                status, runs = self._req(base + "/queue?status=draft")
                self.assertEqual(len(runs), 1)

                status, approved = self._req(base + f"/queue/{rid}/approve", "POST", {})
                self.assertEqual(approved["status"], "queued")

                def fake_publish(plan, queue=None, provider="direct", **kw):
                    return {"video_url": plan["video_url"], "instagram_id": "ig-1"}

                with mock.patch("engine.publisher.publish_queued_run", fake_publish):
                    status, result = self._req(base + f"/queue/{rid}/publish?provider=buffer", "POST", {})
                self.assertEqual(status, 200)
                self.assertEqual(result["instagram_id"], "ig-1")
            finally:
                server.shutdown()

    def test_token_auth_and_bind_guard(self):
        from engine.server import make_server

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                make_server(td, host="0.0.0.0", port=0, token="")
            server, base = self._start(td, token="sekret")
            try:
                status, _ = self._req(base + "/health")
                self.assertEqual(status, 401)
                status, health = self._req(base + "/health", token="sekret")
                self.assertEqual(status, 200)
            finally:
                server.shutdown()

    def test_cors_proxy_routes(self):
        calls = []

        def fake_fetch(url, method, data, headers):
            calls.append((url, method, data, headers))
            return 200, {"Content-Type": "application/json"}, b'{"ok":true}'

        with tempfile.TemporaryDirectory() as td:
            server, base = self._start(td)
            try:
                with mock.patch("engine.server._proxy_fetch", fake_fetch):
                    status, payload = self._req(base + "/lemmy/api/v3/post/list?limit=3")
                    self.assertEqual((status, payload), (200, {"ok": True}))
                    status, _ = self._req(base + "/buffer/graphql", "POST", {"query": "x"})
                    self.assertEqual(status, 200)
                    status, _ = self._req(base + "/tastedive/api/similar?q=Arrival")
                    self.assertEqual(status, 200)
                    status, _ = self._req(base + "/api/auth/login", "POST", {"username": "u"})
                    self.assertEqual(status, 200)
            finally:
                server.shutdown()

        self.assertEqual(calls[0][0], "https://lemmy.world/api/v3/post/list?limit=3")
        self.assertEqual(calls[0][1], "GET")
        self.assertEqual(calls[1][0], "https://api.buffer.com/graphql")
        self.assertEqual(calls[1][1], "POST")
        self.assertIn(b'"query"', calls[1][2])
        self.assertEqual(calls[2][0], "https://tastedive.com/api/similar?q=Arrival")
        tastedive_headers = {k.lower(): v for k, v in calls[2][3].items()}
        self.assertEqual(tastedive_headers.get("referer"), "https://tastedive.com/read/api")
        self.assertEqual(calls[3][0], "https://api-bingewise.com/api/auth/login")

    def test_campaign_source_endpoint(self):
        calls = []

        def fake_enqueue_week(queue, slug, start=None):
            calls.append((slug, start))
            return [
                {"run_id": "vid_1", "media_type": "video", "status": "draft", "source_slug": slug},
                {"run_id": "run_1", "media_type": "slideshow", "status": "draft"},
            ]

        with tempfile.TemporaryDirectory() as td:
            server, base = self._start(td)
            try:
                with mock.patch("engine.campaigns.enqueue_week", fake_enqueue_week):
                    status, payload = self._req(base + "/source/campaign", "POST",
                                                {"slug": "neon_cyberpunk", "week_start": "2026-12-14"})
                    self.assertEqual(status, 201, payload)
                    self.assertEqual(payload["count"], 2)
                    self.assertEqual([r["media_type"] for r in payload["queued_runs"]],
                                     ["video", "slideshow"])
                    status, _ = self._req(base + "/source/campaign", "POST", {"slug": ""})
                    self.assertEqual(status, 400)
                    status, _ = self._req(base + "/source/campaign", "POST",
                                          {"slug": "x", "week_start": "nope"})
                    self.assertEqual(status, 400)
            finally:
                server.shutdown()

        self.assertEqual(calls, [("neon_cyberpunk", date(2026, 12, 14))])

    def test_bluesky_anchored_pipeline(self):
        thread = mock.Mock()
        post = mock.Mock(text="What are some movies like Inception?",
                         uri="at://post/1", permalink="https://bsky.app/profile/a/post/1",
                         engagement=42)
        thread.get_post_thread.return_value = BluThreadView.from_api_json({
            "post": {"uri": "at://1", "author": {"handle": "op"}, "record": {"text": "q?"}},
            "replies": [{"post": {"uri": "at://2", "author": {"handle": "x"},
                                  "record": {"text": "Arrival"}, "likeCount": 5}}],
        })
        thread.search_posts.return_value = ([post], None)
        pipe = MarketingPipeline(tmdb=FakeTmdb(), bluesky_api=thread)
        report = pipe.run_bluesky_anchored("movies like")
        self.assertEqual(len(report.watchlists), 1)
        self.assertEqual(report.watchlists[0].source_kind, "bluesky")
        self.assertEqual(report.watchlists[0].items[0].title, "Arrival")


if __name__ == "__main__":
    unittest.main()
