"""
test_marketing_studio.py — unit tests for the Marketing Studio pipeline
integration (marketing/). Mirrors the Kotlin suites in
../web/composeApp/src/wasmJsTest (LemmyListParserTest,
RunSelectionTest) and covers the pipeline/runs/slideshow/publisher wiring
with fake clients — no network, no device, no publishing credentials.

Run:  python3 -m unittest discover -s tests -v
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from slideshow import lemmy_parser as lp
from shared.clients import LemmyApi, TmdbApi
from shared.models import LemmyCommentView, LemmyPostView, TmdbTitle, Watchlist, WatchlistItem
from slideshow.pipeline import MarketingPipeline
from shared.post_format import PostFormat, PlatformPreset, StoryCardVariant, default_cover_frames
from slideshow.runs import copy_lines, create_run
from slideshow.slideshow import build_slideshow, escape_drawtext, frame_filter


def make_post(title="Top 5 sci-fi movies", body=None, score=200, post_id=42):
    return LemmyPostView(
        post_id=post_id, title=title, body=body, url=None, deleted=False, removed=False,
        creator_name="cinephile", community_name="movies",
        community_actor_id="https://lemmy.world/c/movies", score=score, num_comments=10,
    )


def make_comment(content, path="0.5", score=10, deleted=False, creator="anon"):
    return LemmyCommentView(
        comment_id=1, path=path, content=content, deleted=deleted, removed=False,
        creator_name=creator, score=score,
    )


def make_hit(tmdb_id=603, title="The Matrix", poster="/p.jpg", vote_average=8.7, vote_count=24000, popularity=80.0, name=None):
    return TmdbTitle(
        id=tmdb_id, title=title if name is None else None, name=name,
        poster_path=poster, vote_average=vote_average, vote_count=vote_count,
        popularity=popularity, release_date="1999-03-31",
    )


class FakeLemmy:
    def __init__(self, views=(), comments=()):
        self._views = list(views)
        self._comments = list(comments)

    def list_community_top(self, instance, community, limit=50):
        return self._views

    def list_comments(self, instance, post_id, limit=50, sort="Top"):
        return self._comments


class FakeTmdb:
    """Returns one exact-match hit per query unless overridden per-table."""

    def __init__(self, table=None, discover=()):
        self.table = table or {}  # substring -> hits
        self._discover = list(discover)
        self.calls = []

    def _hits(self, query):
        for needle, hits in self.table.items():
            if needle.lower() in query.lower():
                return list(hits)
        return [make_hit(tmdb_id=abs(hash(query)) % 100000, title=query.strip(), poster="/x.jpg")]

    def search_movie(self, query, year=None):
        self.calls.append(("movie", query, year))
        return self._hits(query)

    def search_tv(self, query, year=None):
        self.calls.append(("tv", query, year))
        return []

    def discover_movies(self, sort_by="vote_average.desc", vote_count_gte=500, limit=20):
        return self._discover[:limit]


class ParserTest(unittest.TestCase):
    def test_skips_resource_lines_and_prose(self):
        picks = lp.parse_list(
            "Streams:\n"
            "* [HIDIVE](https://www.hidive.com/tv/oshi-no-ko)\n\n"
            "Show Information:\n"
            "* [MyAnimeList](https://myanimelist.net/anime/52034)\n"
            "We are starting 7:30pm Eastern\n"
            "Come early to make sure you catch the start of the movie\n"
        )
        self.assertEqual(picks, [])

    def test_skips_bare_headings_and_compound_links(self):
        picks = lp.parse_list(
            "Show Information\n"
            "* [HIDIVE](https://www.hidive.com/tv/oshi-no-ko) and [Crunchyroll](https://crunchyroll.com/series/oshi-no-ko)\n"
            "We are starting 7:30pm Eastern\n"
        )
        self.assertEqual(picks, [])

    def test_keeps_season_prefixed_and_numbered_titles(self):
        picks = lp.parse_list("Season 2: Severance\n1. The Matrix (1999)\n2. Alien\nShow Information\n")
        self.assertEqual([p.title_candidate for p in picks], ["Severance", "The Matrix (1999)", "Alien"])
        self.assertEqual([p.rank for p in picks], [1, 1, 2])

    def test_rejects_prose_fragments(self):
        picks = lp.parse_list(
            "Show Information and stream links\n"
            "We are starting 7:30pm Eastern\n"
            "Come early to make sure you catch the start of the show\n"
            "Original title for later\n"
        )
        self.assertEqual(picks, [])

    def test_skips_markdown_image_lines(self):
        picks = lp.parse_list("![](https://img.example/x.jpg)\n1. Alien\n")
        self.assertEqual([p.title_candidate for p in picks], ["Alien"])

    def test_excludes_post_title_itself(self):
        title = "My favorite movies"
        picks = lp.parse_list(f"{title}\n1. Alien\n2. Arrival\n", post_title=title)
        self.assertEqual([p.title_candidate for p in picks], ["Alien", "Arrival"])

    def test_confidence_formula_and_gate(self):
        strong = lp.compute_list_confidence("Top 10 movies of all time", "body", 5, 500)
        self.assertGreaterEqual(strong, lp.GATE)
        self.assertLessEqual(strong, 1.0)
        weak = lp.compute_list_confidence("hello there", "", 0, 0)
        self.assertLess(weak, lp.GATE)
        # marker 0 + structure 0 + upvote min(0.2, ln(2)/ln(1000))
        self.assertAlmostEqual(weak, 0.6931471805599453 / 6.907755278982137, places=6)

    def test_clean_title_strips_vote_noise_and_platform_suffix(self):
        self.assertEqual(lp.clean_title("Dune (Netflix)"), "Dune")
        self.assertEqual(lp.clean_title("great movie!"), "")
        self.assertEqual(lp.clean_title("https://example.com/movie"), "")
        self.assertEqual(lp.clean_title("Severance"), "Severance")

    def test_resolve_match_thresholds(self):
        self.assertEqual(lp.resolve_match("Alien", "Alien"), 1.0)
        self.assertEqual(lp.resolve_match("Alien (1979)", "Alien"), 0.98)
        self.assertGreaterEqual(lp.resolve_match("Matrix", "The Matrix"), 0.85)
        self.assertLess(lp.resolve_match("Alien", "Zebra Crossing"), 0.5)
        self.assertEqual(lp.resolve_match("", "Alien"), 0.0)


class AnchoredTest(unittest.TestCase):
    def test_is_anchored_request(self):
        self.assertTrue(lp.is_anchored_request(
            "What are some movies that are best experienced going in completely blind?", ""))
        self.assertTrue(lp.is_anchored_request("Recommend me a horror movie like Hereditary", None))
        self.assertFalse(lp.is_anchored_request("Top 10 horror movies ranked", "1. Alien\n2. Hereditary"))
        long_title = ("Discussion thread about that one scene in the new film where the "
                      "character says something about movies like waves crashing " * 1)[:120]
        self.assertFalse(lp.is_anchored_request(long_title, "body"))

    def test_harvest_top_level_only_ranked_by_score(self):
        comments = [
            make_comment("Oldboy", path="0.5", score=80),
            make_comment("Coherence", path="0.9", score=40),
            make_comment("Fight Club", path="0.5.12", score=999),  # nested reply
            make_comment("The Matrix", path="0.7", score=500, deleted=True),
            make_comment("I think you should watch this one!", path="0.3", score=900),
        ]
        out = lp.harvest_anchored_comments(comments)
        self.assertEqual([s.title_candidate for s in out], ["Oldboy", "Coherence"])
        self.assertTrue(all(s.confidence >= 0.5 for s in out))

    def test_harvest_comma_separated_titles(self):
        out = lp.harvest_anchored_comments([make_comment("Moon, Ex Machina", score=5)])
        self.assertEqual([s.title_candidate for s in out], ["Moon", "Ex Machina"])


class PipelineTest(unittest.TestCase):
    BODY = "1. The Matrix (1999)\n2. Alien\n3. Obscure Thing\n"

    def test_community_resolves_auto_rejects_weak(self):
        tmdb = FakeTmdb(table={
            "matrix": [make_hit(603, "The Matrix")],
            "alien": [make_hit(679, "Alien")],
            "obscure": [make_hit(1, "Zebra Crossing")],
        })
        pipe = MarketingPipeline(lemmy=FakeLemmy([make_post(body=self.BODY)]), tmdb=tmdb)
        report = pipe.run_community("lemmy.world", "movies")
        self.assertEqual(report.fetched_count, 1)
        self.assertEqual(report.passed_gate_count, 1)
        self.assertEqual(report.resolved_count, 2)
        self.assertEqual(len(report.watchlists), 1)
        wl = report.watchlists[0]
        self.assertEqual([i.title for i in wl.items], ["The Matrix", "Alien"])
        self.assertTrue(all(i.review_state == "auto" for i in wl.items))
        self.assertEqual([i.title for i in wl.unresolved_items], ["Obscure Thing"])
        self.assertTrue(any("below minimum" in w for w in report.warnings))

    def test_community_dedupes_and_drops_posterless(self):
        body = "1. The Matrix (1999)\n2. The Matrix\n3. Alien\n"
        tmdb = FakeTmdb(table={
            "matrix": [make_hit(603, "The Matrix")],
            "alien": [make_hit(679, "Alien", poster=None)],
        })
        pipe = MarketingPipeline(lemmy=FakeLemmy([make_post(body=body)]), tmdb=tmdb)
        wl = pipe.run_community("lemmy.world", "movies").watchlists[0]
        self.assertEqual([i.title for i in wl.items], ["The Matrix"])
        self.assertEqual(len(wl.unresolved_items), 2)  # duplicate + posterless

    def test_no_tmdb_key_stores_unresolved(self):
        pipe = MarketingPipeline(lemmy=FakeLemmy([make_post(body=self.BODY)]))
        report = pipe.run_community("lemmy.world", "movies")
        wl = report.watchlists[0]
        self.assertEqual(wl.items, [])
        self.assertEqual(len(wl.unresolved_items), 3)
        self.assertTrue(any("No TMDB API key" in w for w in report.warnings))

    def test_gate_blocks_weak_post(self):
        post = make_post(title="random thoughts", body="just chatting here\nnothing listed", score=1)
        pipe = MarketingPipeline(lemmy=FakeLemmy([post]), tmdb=FakeTmdb())
        report = pipe.run_community("lemmy.world", "movies")
        self.assertEqual(report.passed_gate_count, 0)
        self.assertEqual(report.watchlists, [])

    def test_anchored_pipeline_builds_answers_watchlist(self):
        request = make_post(
            title="What are some movies that are best experienced going in completely blind?",
            body=None, score=300, post_id=77)
        other = make_post(title="Top 10 movies", score=10, post_id=78)
        comments = [make_comment("Oldboy", "0.1", 90), make_comment("Moon", "0.2", 50)]
        pipe = MarketingPipeline(lemmy=FakeLemmy([request, other], comments), tmdb=FakeTmdb())
        report = pipe.run_anchored("lemmy.world", "moviesuggestions")
        self.assertEqual(report.source_post_id, 77)
        self.assertEqual(len(report.watchlists), 1)
        wl = report.watchlists[0]
        self.assertTrue(wl.name.startswith("Answers \u00b7"))
        self.assertEqual(wl.source_params["type"], "lemmy_anchor")
        self.assertEqual([i.title for i in wl.items], ["Oldboy", "Moon"])

    def test_anchored_no_request_post(self):
        pipe = MarketingPipeline(lemmy=FakeLemmy([make_post(title="Top 10 movies")]), tmdb=FakeTmdb())
        report = pipe.run_anchored("lemmy.world", "movies")
        self.assertEqual(report.watchlists, [])
        self.assertTrue(any("request post found" in w for w in report.warnings))

    def test_vote_aggregate_ordering_and_poster_filter(self):
        hits = [
            make_hit(1, "Bravo", poster="/b.jpg", vote_average=8.0, vote_count=900),
            make_hit(2, "Alpha", poster="/a.jpg", vote_average=9.0, vote_count=100),
            make_hit(3, "NoPoster", poster=None, vote_average=9.5, vote_count=5000),
            make_hit(4, "Charlie", poster="/c.jpg", vote_average=8.0, vote_count=2000),
        ]
        pipe = MarketingPipeline(tmdb=FakeTmdb(discover=hits))
        # Kotlin takes `count` from the sorted hits first, then drops posterless.
        wl = pipe.build_vote_aggregate(count=3, vote_count_gte=100)
        self.assertEqual(wl.ordering_by, "vote-aggregate")
        self.assertEqual(wl.source_kind, "tmdb")
        self.assertEqual([i.title for i in wl.items], ["Alpha", "Charlie"])
        self.assertEqual([i.rank for i in wl.items], [1, 2])


class RunsTest(unittest.TestCase):
    def _watchlist(self, n=4):
        items = [
            WatchlistItem(rank=i + 1, title=f"Pick {i + 1}", tmdb_id=i + 1,
                          poster_path=f"/p{i}.jpg", release_year=2000 + i, overview="A great film.")
            for i in range(n)
        ]
        return Watchlist(name="Test list", items=items)

    def test_countdown_frame_count(self):
        plan = create_run(self._watchlist(4), PostFormat.COUNTDOWN)
        self.assertEqual(plan["frame_count"], 6)  # cover + 4 body + CTA
        self.assertEqual(plan["badge_mode"], "rank")
        self.assertEqual(plan["platform"], "Instagram")
        self.assertEqual(plan["cover_variant"], "COLLAGE")
        self.assertEqual(plan["frames"][0]["role"], "cover")
        self.assertEqual(plan["frames"][-1]["role"], "cta")
        body = [f for f in plan["frames"] if f["role"] == "body"]
        self.assertEqual(len(body), 4)
        self.assertTrue(all(f["show_rating"] is False for f in body))

    def test_spotlight_and_versus_fixed_bodies(self):
        spot = create_run(self._watchlist(4), PostFormat.SPOTLIGHT)
        self.assertEqual(spot["frame_count"], 3)
        self.assertEqual(spot["platform"], "TikTok")
        versus = create_run(self._watchlist(4), PostFormat.VERSUS)
        self.assertEqual(versus["frame_count"], 4)
        self.assertEqual(versus["badge_mode"], "labels")

    def test_try_these_excludes_cover_from_body(self):
        plan = create_run(self._watchlist(5), PostFormat.TRY_THESE)
        body_titles = [f["title"] for f in plan["frames"] if f["role"] == "body"]
        self.assertEqual(body_titles, ["Pick 2", "Pick 3", "Pick 4", "Pick 5"])
        self.assertEqual(plan["copy_lines"]["headline"], "If you like this vibe, try these 4.")

    def test_selection_order_preserved_mirrors_kotlin(self):
        wl = self._watchlist(4)
        selected = [wl.items[2], wl.items[0]]
        plan = create_run(wl, PostFormat.COUNTDOWN, selected_items=selected)
        self.assertEqual(plan["item_titles"], ["Pick 3", "Pick 1"])
        self.assertEqual(plan["frame_count"], 4)  # Kotlin RunSelectionTest

    def test_copy_lines_strings_and_defaults(self):
        self.assertEqual(copy_lines(PostFormat.COUNTDOWN, "X", 4).headline, "4 picks, ranked")
        self.assertIsNone(copy_lines(PostFormat.THEME, "X", 4).cta)
        self.assertEqual(PostFormat.COUNTDOWN.default_cover_variant, StoryCardVariant.COLLAGE)
        self.assertNotIn(StoryCardVariant.CTA, PostFormat.THEME.cover_variants)
        self.assertEqual(default_cover_frames(StoryCardVariant.HERO), 1)
        self.assertEqual(default_cover_frames(StoryCardVariant.COLLAGE), 5)
        self.assertEqual(PlatformPreset.from_label("instagram"), PlatformPreset.INSTAGRAM)

    def test_caption_and_media_urls(self):
        plan = create_run(self._watchlist(2), PostFormat.COUNTDOWN)
        self.assertIn("2 picks, ranked", plan["caption"])
        self.assertIn("Pick 1", plan["caption"])
        self.assertEqual(plan["media_urls"][0], "https://image.tmdb.org/t/p/w500/p0.jpg")


class SlideshowTest(unittest.TestCase):
    def test_escape_and_filter(self):
        self.assertEqual(escape_drawtext("it's 50%: a,b"), "it\\'s 50\\%\\: a\\,b")
        body = frame_filter(1080, 1920, "Alien", "A classic", "body")
        self.assertIn("scale=1080:1920", body)
        self.assertIn("crop=1080:1920", body)
        self.assertIn("drawtext", body)
        self.assertIn("fontfile=", body)
        self.assertIn("eq=brightness=-0.18", body)
        cover = frame_filter(1080, 1920, "Headline", "Eyebrow", "cover")
        self.assertNotIn("brightness=-0.18", cover)

    def test_build_slideshow_prerendered_cards_skip_drawtext_and_dim(self):
        cmds = []
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "card.png")
            with open(p, "wb") as fh:
                fh.write(b"x")
            frames = [
                {"role": "cover", "pre_rendered": True},
                {"role": "body", "pre_rendered": True, "title": "Alien"},
                {"role": "cta", "pre_rendered": True},
            ]
            build_slideshow(frames, [p, p, p], os.path.join(td, "out.mp4"),
                            runner=lambda c: cmds.append(c))
        for clip_cmd in cmds[:-1]:
            vf = clip_cmd[clip_cmd.index("-vf") + 1]
            self.assertNotIn("drawtext", vf)
            self.assertNotIn("brightness=-0.18", vf)

    def test_build_slideshow_command_construction(self):
        cmds = []
        with tempfile.TemporaryDirectory() as td:
            posters = []
            for i in range(2):
                p = os.path.join(td, f"p{i}.jpg")
                with open(p, "wb") as fh:
                    fh.write(b"x")
                posters.append(p)
            frames = [{"role": "cover", "headline": "H", "eyebrow": "E"},
                      {"role": "body", "title": "Alien", "hook": "classic", "rank": 1, "show_rank": True}]
            out = os.path.join(td, "out.mp4")
            build_slideshow(frames, posters, out, runner=lambda c: cmds.append(c))
        self.assertEqual(len(cmds), 3)  # 2 clips + concat
        self.assertIn("concat", cmds[-1])

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg binary not installed")
    def test_build_slideshow_real_encode(self):
        with tempfile.TemporaryDirectory() as td:
            posters = []
            for i, color in enumerate(("red", "blue")):
                p = os.path.join(td, f"p{i}.png")
                subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=540x960",
                                "-frames:v", "1", p], check=True, capture_output=True)
                posters.append(p)
            frames = [{"role": "cover", "headline": "H", "eyebrow": "E"},
                      {"role": "body", "title": "Alien", "hook": "", "rank": 1, "show_rank": False}]
            out = os.path.join(td, "out.mp4")
            build_slideshow(frames, posters, out, seconds_per_frame=1.0)
            self.assertGreater(os.path.getsize(out), 0)
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=nw=1:nk=1", out],
                capture_output=True, text=True, check=True)
            # 2 stills × 1.0s each (the -loop 1 fix; was 0.067s/2 frames)
            self.assertGreaterEqual(float(probe.stdout.strip()), 1.8)


class ClientsTest(unittest.TestCase):
    def test_lemmy_topall_and_limit_clamp(self):
        captured = {}

        class FakeResp:
            def raise_for_status(self):
                pass

            def json(self):
                return {"posts": []}

        class FakeSession:
            def get(self, url, params=None, timeout=None):
                captured["url"] = url
                captured["params"] = params
                return FakeResp()

        LemmyApi(session=FakeSession()).list_community_top("lemmy.world", "movies", limit=999)
        self.assertEqual(captured["params"]["sort"], "TopAll")
        self.assertEqual(captured["params"]["limit"], 50)
        self.assertIn("lemmy.world/api/v3/post/list", captured["url"])

    def test_tmdb_search_params(self):
        captured = {}

        class FakeResp:
            def raise_for_status(self):
                pass

            def json(self):
                return {"results": [{"id": 603, "title": "The Matrix", "poster_path": "/p.jpg"}]}

        class FakeSession:
            def get(self, url, params=None, timeout=None):
                captured["url"] = url
                captured["params"] = params
                return FakeResp()

        hits = TmdbApi("TESTKEY", session=FakeSession()).search_movie("Matrix", 1999)
        self.assertEqual(captured["params"]["api_key"], "TESTKEY")
        self.assertEqual(captured["params"]["year"], 1999)
        self.assertEqual(hits[0].display_title(), "The Matrix")
        self.assertEqual(hits[0].inferred_type(), "movie")


class PublisherTest(unittest.TestCase):
    def test_publish_plan_wires_existing_publishers(self):
        from engine import publisher as pub

        plan = {
            "caption": "2 picks, ranked",
            "platform_size": {"width": 1080, "height": 1920},
            "frames": [
                {"index": 0, "role": "cover", "headline": "H", "poster_url": "https://x/p0.jpg"},
                {"index": 1, "role": "body", "title": "Alien", "poster_url": "https://x/p1.jpg"},
            ],
        }
        calls = {}

        def fake_build(frames, paths, out, width, height, seconds_per_frame):
            with open(out, "wb") as fh:
                fh.write(b"mp4")
            calls["built"] = (len(frames), width, height)
            return out

        with mock.patch.object(pub, "build_slideshow", fake_build):
            result = pub.publish_plan(
                plan,
                upload=lambda p: calls.__setitem__("upload", p) or "https://r2.example/slideshow.mp4",
                publish_ig=lambda url, cap: calls.__setitem__("ig", (url, cap)) or "ig-123",
                publish_tiktok=lambda url, cap: calls.__setitem__("tt", (url, cap)) or "tt-9",
                fetch=lambda url: b"poster-bytes",
            )
        self.assertEqual(result["video_url"], "https://r2.example/slideshow.mp4")
        self.assertEqual(result["instagram_id"], "ig-123")
        self.assertNotIn("tiktok_id", result)  # TikTok is opt-in, like the watcher
        self.assertEqual(calls["ig"][1], "2 picks, ranked")
        self.assertEqual(calls["built"], (2, 1080, 1920))


if __name__ == "__main__":
    unittest.main()
