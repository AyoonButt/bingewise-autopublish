"""
test_reddit_sourcing.py — Reddit list sourcing via agent-reach
(docs/REDDIT_SOURCING_PLAN.md Phases 1-2). All offline: fake reddit client,
fake TMDB, canned fixtures in tests/fixtures/reddit/ (captured live
2026-12-10, trimmed to the first 3 items each).
"""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from slideshow import reddit_parser as rp
from shared.clients import AgentReachRedditApi, RedditSourceError
from shared.models import RedditPostView, TmdbTitle, Watchlist, WatchlistItem, clean_reddit_title, parse_count_token
from slideshow.pipeline import MarketingPipeline, PipelineReport

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "reddit")

LIST_TEXT = """# Top 10 Horror Movies : r/HorrorMovies

Posted by **u/op** in r/HorrorMovies · 42 points · 3 comments · March 1, 2025 at 1:00 AM UTC

Here are my top ten:

* Hidden
* Dead End
* The Devil's Candy
* The House on Sorority Row
* The Dark and the Wicked

## Top comments (2 shown)

**u/c1** · 99 points · March 1, 2025 at 2:00 AM UTC
> Ravenous (1999)
> May (2002)
"""

LINK_TEXT = """# 10 Horror Movies Better Than They Get Credit For : r/horror

Posted by **u/op2** in r/horror · 195 points · 119 comments · March 30, 2025 at 2:04 AM UTC

Come give these ones a chance.

https://collider.com/horror-movies-better-than-they-get-credit-for/

## Top comments (49 shown of 119 reported)

**u/critic** · 286 points · March 30, 2025 at 2:15 AM UTC
> From the article:
>
> 10) Darkness Falls
> 9) As Above, So Below
> 8) Dark Skies
> 7) Silver Bullet
> 6) The Bay
"""

ANCHORED_TEXT = """# What are the best sci-fi thrillers like Arrival? : r/MovieSuggestions

Posted by **u/seeker** in r/MovieSuggestions · 17 points · 4 comments · February 16, 2020 at 6:50 AM UTC

Looking for movies like Arrival, please.

## Top comments (3 shown of 4 reported)

**u/fan1** · 88 points · February 16, 2020 at 7:48 AM UTC
> 1. Annihilation
> 2. Ex Machina
> 3. Under the Skin

**u/chatty** · 40 points · February 16, 2020 at 8:01 AM UTC
> I just watched this last night and absolutely loved it!!

**u/fan2** · 12 points · February 16, 2020 at 9:12 AM UTC
> Coherence
"""


def make_post(title, url, text, subreddit="HorrorMovies", score=None):
    post = RedditPostView.from_agentreach_json(
        {"title": title, "url": url, "author": "u/op", "published_at": "2025-03-01T00:00:00Z", "text": text})
    if score is not None:
        post.score = score
    return post


def list_post():
    return make_post("Top 10 Horror Movies : r/HorrorMovies",
                     "https://www.reddit.com/r/HorrorMovies/comments/abc/top_10/", LIST_TEXT)


class FakeTmdb:
    def search_movie(self, query, year=None):
        return [TmdbTitle(id=abs(hash(query)) % 99999, title=query.strip(), poster_path="/p.jpg",
                          popularity=10.0, release_date="2000-01-01")]

    def search_tv(self, query, year=None):
        return []

    def discover_movies(self, sort_by="vote_average.desc", vote_count_gte=500, limit=20):
        return []


class FakeReddit:
    def __init__(self, posts, error=None):
        self._posts = posts
        self._error = error

    def search(self, query, limit=25):
        if self._error:
            raise self._error
        return self._posts[:limit]

    def subreddit(self, name, limit=25):
        if self._error:
            raise self._error
        return [p for p in self._posts if p.subreddit.lower() == name.lower()][:limit]

    def read(self, target):
        for p in self._posts:
            if p.url == target:
                return p
        raise RedditSourceError("NOT_FOUND", target)


class ModelParseTest(unittest.TestCase):
    def test_count_tokens(self):
        self.assertEqual(parse_count_token("195"), 195)
        self.assertEqual(parse_count_token("1,234"), 1234)
        self.assertEqual(parse_count_token("1.2k"), 1200)
        self.assertEqual(parse_count_token("2.5M"), 2500000)
        self.assertEqual(parse_count_token("garbage"), 0)

    def test_from_agentreach_header(self):
        post = make_post("10 Horror Movies That Are Better Than They Get Credit For : r/horror",
                         "https://www.reddit.com/r/horror/comments/xyz/10_horror/", LINK_TEXT)
        self.assertEqual(post.score, 195)
        self.assertEqual(post.num_comments, 119)
        self.assertEqual(post.subreddit, "horror")
        self.assertEqual(post.author, "op")
        self.assertEqual(clean_reddit_title(post.title),
                         "10 Horror Movies That Are Better Than They Get Credit For")

    def test_score_from_comment_header_not_post(self):
        blocks = rp.comments_of(list_post())
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].author, "c1")
        self.assertEqual(blocks[0].score, 99)
        self.assertIn("Ravenous (1999)", blocks[0].body)


class ParserTest(unittest.TestCase):
    def test_op_list_excludes_comment_lists(self):
        picks = rp.parse_list(list_post())
        titles = [p.title_candidate for p in picks]
        self.assertEqual(titles, ["Hidden", "Dead End", "The Devil's Candy",
                                  "The House on Sorority Row", "The Dark and the Wicked"])
        self.assertNotIn("Ravenous", titles)  # comment list must not merge in

    def test_confidence_gate_passes_list_post(self):
        post = list_post()
        conf = rp.compute_list_confidence(post, len(rp.parse_list(post)))
        self.assertGreaterEqual(conf, 0.8)

    def test_top_comment_list_picks_for_link_post(self):
        post = make_post("10 Horror Movies Better Than They Get Credit For : r/horror",
                         "https://www.reddit.com/r/horror/comments/xyz/10_horror/", LINK_TEXT)
        self.assertEqual(rp.parse_list(post), [])  # OP body is just a URL
        picks = rp.top_comment_list_picks(post)
        self.assertEqual([p.title_candidate for p in picks],
                         ["Darkness Falls", "As Above, So Below", "Dark Skies",
                          "Silver Bullet", "The Bay"])


class HarvestTest(unittest.TestCase):
    def test_harvest_skips_conversational_and_ranks_by_score(self):
        post = make_post("What are the best sci-fi thrillers like Arrival? : r/MovieSuggestions",
                         "https://www.reddit.com/r/MovieSuggestions/comments/def/best/", ANCHORED_TEXT,
                         subreddit="MovieSuggestions")
        suggestions = rp.harvest_top_comments(post)
        titles = [s.title_candidate for s in suggestions]
        self.assertIn("Annihilation", titles)
        self.assertIn("Ex Machina", titles)
        self.assertIn("Coherence", titles)
        self.assertNotIn("I just watched this last night and absolutely loved it!!", titles)
        self.assertEqual(titles[0], "Annihilation")  # highest-scored block first

    def test_harvest_rejects_prose_fragments(self):
        text = """# Best thrillers like Arrival? : r/MovieSuggestions

Posted by **u/seeker** in r/MovieSuggestions · 9 points · 3 comments · February 16, 2020

## Top comments (3 shown)

**u/fan1** · 30 points · February 16, 2020
> Annihilation, one of my favorite movies, along with Arrival

**u/fan2** · 20 points · February 16, 2020
> Ex Machina
"""
        post = make_post("Best thrillers like Arrival? : r/MovieSuggestions",
                         "https://www.reddit.com/r/MovieSuggestions/comments/ghi/best/", text,
                         subreddit="MovieSuggestions")
        titles = [s.title_candidate for s in rp.harvest_top_comments(post)]
        self.assertIn("Annihilation", titles)
        self.assertIn("Ex Machina", titles)
        self.assertNotIn("one of my favorite movies", titles)
        self.assertNotIn("along with Arrival", titles)


class ClientTest(unittest.TestCase):
    def test_search_parses_items_and_builds_argv(self):
        seen = {}

        def runner(argv, timeout):
            seen["argv"] = argv
            return json.dumps({"ok": True, "items": [{
                "title": "Top 10 Horror Movies : r/HorrorMovies",
                "url": "https://www.reddit.com/r/HorrorMovies/comments/abc/x/",
                "author": "u/op", "published_at": "2025-03-01T00:00:00Z", "text": LIST_TEXT}]})

        api = AgentReachRedditApi(binary="agent-reach", runner=runner)
        posts = api.search("top 10 horror", limit=5)
        self.assertEqual(seen["argv"], ["agent-reach", "reddit", "search", "top 10 horror", "--limit", "5"])
        self.assertEqual(posts[0].subreddit, "HorrorMovies")
        self.assertEqual(posts[0].score, 42)

    def test_error_fixture_maps_to_code(self):
        with open(os.path.join(FIXTURES, "error_rate_limited.json")) as fh:
            payload = fh.read()
        api = AgentReachRedditApi(runner=lambda argv, timeout: payload)
        with self.assertRaises(RedditSourceError) as ctx:
            api.search("anything")
        self.assertEqual(ctx.exception.code, "RATE_LIMITED")

    def test_missing_binary_is_need_setup(self):
        def runner(argv, timeout):
            raise FileNotFoundError("agent-reach")

        api = AgentReachRedditApi(runner=runner)
        with self.assertRaises(RedditSourceError) as ctx:
            api.search("anything")
        self.assertEqual(ctx.exception.code, "NEED_SETUP")


class PipelineRedditTest(unittest.TestCase):
    def test_community_list_flow(self):
        bad = make_post("What is this about?", "https://www.reddit.com/r/HorrorMovies/comments/bad/x/",
                        "# What is this about?\n\nPosted by **u/x** in r/HorrorMovies · 3 points · 1 comment · March 1, 2025\n\nhello world this is off topic budget election stuff")
        pipe = MarketingPipeline(reddit_api=FakeReddit([list_post(), bad]), tmdb=FakeTmdb())
        report = pipe.run_reddit_community(subreddit="HorrorMovies", query="top 10")
        self.assertEqual(report.filtered_by_quality, 1)
        self.assertEqual(len(report.watchlists), 1)
        wl = report.watchlists[0]
        self.assertEqual(wl.source_kind, "reddit")
        self.assertEqual(wl.source_params["type"], "reddit")
        self.assertEqual(wl.source_params["permalink"],
                         "https://www.reddit.com/r/HorrorMovies/comments/abc/top_10/")
        self.assertGreaterEqual(len(wl.items), 5)

    def test_community_link_post_uses_top_comment_list(self):
        post = make_post("10 Horror Movies Better Than They Get Credit For : r/horror",
                         "https://www.reddit.com/r/horror/comments/xyz/10_horror/", LINK_TEXT,
                         subreddit="horror")
        pipe = MarketingPipeline(reddit_api=FakeReddit([post]), tmdb=FakeTmdb())
        report = pipe.run_reddit_community(subreddit="horror", query="better than they get credit")
        self.assertEqual(len(report.watchlists), 1)
        self.assertEqual(report.watchlists[0].source_params["type"], "reddit_comment_list")
        self.assertGreaterEqual(len(report.watchlists[0].items), 5)

    def test_anchored_flow(self):
        post = make_post("What are the best sci-fi thrillers like Arrival? : r/MovieSuggestions",
                         "https://www.reddit.com/r/MovieSuggestions/comments/def/best/", ANCHORED_TEXT,
                         subreddit="MovieSuggestions")
        pipe = MarketingPipeline(reddit_api=FakeReddit([post], ), tmdb=FakeTmdb())
        report = pipe.run_reddit_anchored(subreddit="MovieSuggestions", query="movies like Arrival")
        self.assertEqual(len(report.watchlists), 1)
        wl = report.watchlists[0]
        self.assertEqual(wl.source_params["type"], "reddit_anchor")
        self.assertTrue(wl.name.startswith("Answers"))
        titles = [i.title for i in wl.items]
        self.assertIn("Annihilation", titles)

    def test_fetch_failure_is_warning_not_exception(self):
        fake = FakeReddit([], error=RedditSourceError("RATE_LIMITED", "slow down"))
        pipe = MarketingPipeline(reddit_api=fake, tmdb=FakeTmdb())
        report = pipe.run_reddit_community(query="anything")
        self.assertEqual(report.watchlists, [])
        self.assertTrue(any("Reddit fetch failed" in w and "RATE_LIMITED" in w for w in report.warnings))


class FakeRedditPipeline:
    """Stand-in MarketingPipeline for the /source/reddit endpoint tests."""

    def __init__(self):
        self.calls = []

    def _report(self):
        wl = Watchlist(
            name="Top 10 Horror Movies", source_kind="reddit",
            source_params={"type": "reddit", "author": "op", "subreddit": "HorrorMovies",
                           "permalink": "https://www.reddit.com/r/HorrorMovies/comments/abc/x/",
                           "ordering": "ranked"},
            ordering_by="ranked",
            items=[
                WatchlistItem(rank=1, title="Hidden", tmdb_id=11, poster_path="/h.jpg", review_state="auto"),
                WatchlistItem(rank=2, title="Dead End", tmdb_id=22, poster_path="/d.jpg", review_state="auto"),
            ],
        )
        return PipelineReport(fetched_count=3, passed_gate_count=1, resolved_count=2, watchlists=[wl])

    def run_reddit_community(self, subreddit="", query="", limit=25):
        self.calls.append(("community", subreddit, query, limit))
        return self._report()

    def run_reddit_anchored(self, subreddit="", query="", limit=25):
        self.calls.append(("anchored", subreddit, query, limit))
        return self._report()


class RedditServerTest(unittest.TestCase):
    def _start(self, queue_dir, pipeline, token="sekret"):
        from engine.server import make_server

        server = make_server(queue_dir, host="127.0.0.1", port=0, token=token, pipeline=pipeline)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, f"http://127.0.0.1:{server.server_address[1]}"

    def _req(self, url, body=None, token=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("X-Engine-Token", token)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode())

    def test_source_reddit_enqueues_draft_run(self):
        fake = FakeRedditPipeline()
        with tempfile.TemporaryDirectory() as td:
            server, base = self._start(td, fake)
            try:
                status, _ = self._req(base + "/source/reddit", {"mode": "community"})
                self.assertEqual(status, 401)  # token required

                status, payload = self._req(
                    base + "/source/reddit",
                    {"mode": "community", "subreddit": "r/HorrorMovies", "query": "top 10"},
                    token="sekret")
                self.assertEqual(status, 201, payload)
                self.assertEqual(fake.calls, [("community", "HorrorMovies", "top 10", 12)])
                self.assertEqual(len(payload["queued_runs"]), 1)
                run = payload["queued_runs"][0]
                self.assertEqual(run["status"], "draft")
                self.assertEqual(run["media_type"], "slideshow")

                get_req = urllib.request.Request(base + "/queue?status=draft")
                get_req.add_header("X-Engine-Token", "sekret")
                with urllib.request.urlopen(get_req, timeout=10) as resp:
                    drafts = json.loads(resp.read().decode())
                self.assertEqual([r["run_id"] for r in drafts], [run["run_id"]])
            finally:
                server.shutdown()

    def test_source_reddit_validation_and_no_enqueue(self):
        fake = FakeRedditPipeline()
        with tempfile.TemporaryDirectory() as td:
            server, base = self._start(td, fake)
            try:
                status, _ = self._req(base + "/source/reddit", {"mode": "bogus"}, token="sekret")
                self.assertEqual(status, 400)
                status, _ = self._req(base + "/source/reddit",
                                      {"mode": "anchored", "format": "NOPE"}, token="sekret")
                self.assertEqual(status, 400)

                status, payload = self._req(base + "/source/reddit",
                                            {"mode": "anchored", "enqueue": False}, token="sekret")
                self.assertEqual(status, 200)
                self.assertEqual(payload["queued_runs"], [])
                self.assertEqual(payload["watchlists"][0]["source_params"]["type"], "reddit")
            finally:
                server.shutdown()


class FixtureTest(unittest.TestCase):
    def test_live_list_fixture_parses(self):
        with open(os.path.join(FIXTURES, "search_top10_underrated_horror.json")) as fh:
            data = json.load(fh)
        posts = [RedditPostView.from_agentreach_json(i) for i in data["items"]]
        first = posts[0]
        picks = rp.parse_list(first)
        self.assertGreaterEqual(len(picks), 8)
        titles = [p.title_candidate for p in picks]
        self.assertIn("The Devil's Candy", titles)
        self.assertNotIn("Ravenous", titles)  # OP list only, no comment merge
        self.assertEqual(posts[1].score, 195)
        self.assertEqual(posts[1].subreddit, "horror")

    def test_live_anchored_fixture_is_movie_suggestions(self):
        with open(os.path.join(FIXTURES, "search_movies_like_arrival.json")) as fh:
            data = json.load(fh)
        posts = [RedditPostView.from_agentreach_json(i) for i in data["items"]]
        self.assertTrue(posts)
        self.assertEqual(posts[0].subreddit, "MovieSuggestions")
        suggestions = rp.harvest_top_comments(posts[0])
        self.assertGreaterEqual(len(suggestions), 1)


if __name__ == "__main__":
    unittest.main()
