"""
clients.py — Lemmy + TMDB HTTP clients (requests), ported from Marketing
Studio's source/LemmyApi.kt and source/TmdbApi.kt.

Live-verified Lemmy quirks from BUILD_PROGRESS.md (2026-09-15) are baked in:
  post/list sort must be TopAll (Top -> 400); limit clamps to 1..50;
  comment depth is in `path` ("0.5" top-level), there is no parent_id.

`session` is injectable (any requests.Session-shaped object with
.get(url, params=..., timeout=...)) so tests run offline with fakes.
CORS/dev-proxy routing from the Kotlin wasmJs client is not needed in
Python and is not ported.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess

from .models import BluThreadView, BlueskyPost, LemmyCommentView, LemmyPostView, RedditPostView, TmdbTitle

log = logging.getLogger(__name__)

_TIMEOUT = 30


def _default_session():
    import requests

    return requests.Session()


def _clamp_limit(limit: int) -> int:
    return max(1, min(50, int(limit)))


class LemmyApi:
    def __init__(self, session=None):
        self._session = session or _default_session()

    def _get_json(self, url: str, params: dict) -> dict:
        resp = self._session.get(url, params=params, timeout=_TIMEOUT)
        resp.raise_for_status()
        return resp.json()

    def list_community_top(self, instance: str, community_name: str, limit: int = 50) -> list[LemmyPostView]:
        data = self._get_json(
            f"https://{instance}/api/v3/post/list",
            {"type_": "All", "sort": "TopAll", "limit": _clamp_limit(limit), "community_name": community_name},
        )
        return [LemmyPostView.from_api_json(v) for v in data.get("posts", [])]

    def list_comments(self, instance: str, post_id: int, limit: int = 50, sort: str = "Top") -> list[LemmyCommentView]:
        data = self._get_json(
            f"https://{instance}/api/v3/comment/list",
            {"post_id": post_id, "type_": "All", "sort": sort, "limit": _clamp_limit(limit)},
        )
        return [LemmyCommentView.from_api_json(v) for v in data.get("comments", [])]


TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"


class TmdbApi:
    def __init__(self, api_key: str, session=None):
        self._api_key = api_key
        self._session = session or _default_session()

    def _get_json(self, path: str, params: dict | None = None) -> dict:
        merged = {"api_key": self._api_key, **(params or {})}
        resp = self._session.get(f"{TMDB_BASE}{path}", params=merged, timeout=_TIMEOUT)
        resp.raise_for_status()
        return resp.json()

    def search_movie(self, query: str, year: int | None = None) -> list[TmdbTitle]:
        params: dict = {"query": query, "language": "en-US", "include_adult": "false"}
        if year is not None:
            params["year"] = year
        return [TmdbTitle.from_api_json(r) for r in self._get_json("/search/movie", params).get("results", [])]

    def search_tv(self, query: str, year: int | None = None) -> list[TmdbTitle]:
        params = {"query": query, "language": "en-US", "include_adult": "false"}
        if year is not None:
            params["first_air_date_year"] = year
        return [TmdbTitle.from_api_json(r) for r in self._get_json("/search/tv", params).get("results", [])]

    def discover_movies(self, sort_by: str = "vote_average.desc", vote_count_gte: int = 500, limit: int = 20) -> list[TmdbTitle]:
        data = self._get_json("/discover/movie", {"sort_by": sort_by, "vote_count.gte": vote_count_gte, "page": 1})
        return [TmdbTitle.from_api_json(r) for r in data.get("results", [])][:limit]

    def movie_similar(self, tmdb_id: int) -> list[TmdbTitle]:
        return [TmdbTitle.from_api_json(r) for r in self._get_json(f"/movie/{tmdb_id}/similar").get("results", [])]

    def tv_similar(self, tmdb_id: int) -> list[TmdbTitle]:
        return [TmdbTitle.from_api_json(r) for r in self._get_json(f"/tv/{tmdb_id}/similar").get("results", [])]


BLUESKY_BASE = "https://bsky.social"
TASTEDIVE_BASE = "https://tastedive.com"

_BSKY_NUMBERED = re.compile(r"^\s*\d{1,3}\s*[.)]\s+.*")
_BSKY_BULLET = re.compile(r"^\s*[-*•▪◦·→>]\s+.*")
_BSKY_QUOTED = re.compile(r"[\"“][^\"”]{2,80}[\"”]")
_BSKY_YEAR = re.compile(r"[A-Z][^()]{2,60}\s*\(\d{4}\)")
_BSKY_MEDIA = re.compile(r"\b(movie|film|show|anime|series|watch|director|actor)\b", re.I)


def _bsky_is_likely_list_post(post: BlueskyPost) -> bool:
    text = (post.text or "").strip()
    if not text:
        return False
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if any(_BSKY_NUMBERED.match(ln) for ln in lines) or any(_BSKY_BULLET.match(ln) for ln in lines):
        return True
    if _BSKY_QUOTED.search(text) or _BSKY_YEAR.search(text):
        return True
    short_lines = sum(1 for ln in lines if 3 <= len(ln) <= 60)
    return bool(_BSKY_MEDIA.search(text)) and short_lines >= 3


class BlueskySessionApi:
    def __init__(self, session=None):
        self._session = session or _default_session()

    def create_session(self, identifier: str, app_password: str) -> dict:
        resp = self._session.post(
            f"{BLUESKY_BASE}/xrpc/com.atproto.server.createSession",
            json={"identifier": identifier, "password": app_password},
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json()


class BlueskyApi:
    """Port of SourceProvider.kt BlueskyApi (search/thread, no dev proxy)."""

    def __init__(self, access_jwt: str = "", session=None):
        self._session = session or _default_session()
        self._jwt = access_jwt
        self.last_queries_tried = 0
        self.last_pages_fetched = 0
        self.last_posts_evaluated = 0

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._jwt}"} if self._jwt else {}

    def _get_json(self, path: str, params: dict) -> dict:
        resp = self._session.get(f"{BLUESKY_BASE}{path}", params=params,
                                 headers=self._headers(), timeout=_TIMEOUT)
        resp.raise_for_status()
        return resp.json()

    def search_posts(self, query: str, limit: int = 50, cursor: str | None = None) -> tuple[list[BlueskyPost], str | None]:
        params = {"q": (query or "").strip() or "movies", "limit": max(1, min(100, int(limit))),
                  "sort": "top", "lang": "en"}
        if cursor:
            params["cursor"] = cursor
        data = self._get_json("/xrpc/app.bsky.feed.searchPosts", params)
        return [BlueskyPost.from_api_json(p) for p in data.get("posts", [])], data.get("cursor")

    def search_posts_paginated(self, query: str, limit: int = 50, max_pages: int = 2) -> list[BlueskyPost]:
        all_posts: list[BlueskyPost] = []
        cursor = None
        for _ in range(max_pages):
            posts, cursor = self.search_posts(query, limit, cursor)
            if not posts:
                break
            all_posts += posts
            self.last_pages_fetched += 1
            if cursor is None:
                break
        return all_posts

    def get_post_thread(self, uri: str, depth: int = 6) -> BluThreadView:
        data = self._get_json("/xrpc/app.bsky.feed.getPostThread",
                              {"uri": uri, "depth": max(0, min(100, int(depth)))})
        return BluThreadView.from_api_json(data.get("thread") or {})

    def search_posts_with_fallbacks(self, primary_query: str, fallback_queries: list[str], limit: int) -> list[BlueskyPost]:
        self.last_queries_tried = 0
        self.last_pages_fetched = 0
        self.last_posts_evaluated = 0
        seen: set[str] = set()
        aggregated: list[BlueskyPost] = []
        queries = list(dict.fromkeys(q for q in [primary_query, *fallback_queries] if q and q.strip()))
        for query in queries:
            self.last_queries_tried += 1
            posts = self.search_posts_paginated(query, limit, max_pages=2)
            self.last_posts_evaluated += len(posts)
            for post in posts:
                if post.uri not in seen and _bsky_is_likely_list_post(post):
                    seen.add(post.uri)
                    aggregated.append(post)
        return aggregated


class TasteDiveApi:
    """Port of TasteDiveApi.kt (similar titles; browser headers unnecessary server-side)."""

    def __init__(self, api_key: str, session=None):
        self._api_key = api_key
        self._session = session or _default_session()

    def get_similar(self, query: str, type_: str | None = None, limit: int = 20, info: int = 1) -> dict:
        params = {"q": (query or "").strip(), "k": self._api_key,
                  "limit": max(1, min(20, int(limit))), "info": info}
        if type_:
            params["type"] = type_
        resp = self._session.get(f"{TASTEDIVE_BASE}/api/similar", params=params, timeout=_TIMEOUT)
        resp.raise_for_status()
        similar = (resp.json() or {}).get("Similar") or {}
        return {
            "info": [self._item(i) for i in (similar.get("Info") or [])],
            "results": [self._item(i) for i in (similar.get("Results") or [])],
        }

    @staticmethod
    def _item(payload: dict) -> dict:
        return {
            "name": payload.get("Name", "") or "",
            "type": payload.get("Type", "") or "",
            "teaser": payload.get("wTeaser"),
            "url": payload.get("wUrl"),
            "youtube_url": payload.get("yUrl"),
            "youtube_id": payload.get("yID"),
        }


class RedditSourceError(Exception):
    """agent-reach failure, carrying its machine error code (RATE_LIMITED, NEED_LOGIN, ...)."""

    def __init__(self, code: str, message: str = ""):
        self.code = code or "UNKNOWN"
        super().__init__(f"{self.code}: {message}" if message else self.code)


def _default_reddit_runner(argv: list[str], timeout: float) -> str:
    result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    return result.stdout


class AgentReachRedditApi:
    """Reddit sourcing via the `agent-reach` CLI (subprocess, JSON stdout).

    `runner(argv, timeout) -> stdout` is injectable so tests run offline with
    canned output, mirroring the session-injectable HTTP clients above. Any
    failure raises RedditSourceError; callers fail soft (see pipeline).
    """

    def __init__(self, binary: str | None = None, runner=None, timeout: float | None = None):
        self._binary = binary or os.getenv("AGENT_REACH_BIN", "agent-reach")
        self._runner = runner or _default_reddit_runner
        self._timeout = timeout if timeout is not None else float(os.getenv("REDDIT_TIMEOUT_SECONDS", "120"))

    def _call(self, action: str, *args: str) -> dict:
        argv = [self._binary, "reddit", action, *args]
        try:
            out = self._runner(argv, self._timeout)
        except FileNotFoundError as exc:
            raise RedditSourceError("NEED_SETUP", f"agent-reach binary not found: {exc}") from exc
        except subprocess.TimeoutExpired as exc:
            raise RedditSourceError("TIMEOUT", f"agent-reach reddit {action} timed out after {self._timeout}s") from exc
        try:
            data = json.loads(out)
        except (ValueError, TypeError) as exc:
            raise RedditSourceError("BAD_OUTPUT", "agent-reach returned non-JSON output") from exc
        if not data.get("ok"):
            err = data.get("error") or {}
            raise RedditSourceError(err.get("code", "UNKNOWN"), err.get("hint") or err.get("message") or "")
        return data

    def search(self, query: str, limit: int = 25) -> list[RedditPostView]:
        data = self._call("search", query, "--limit", str(max(1, int(limit))))
        return [RedditPostView.from_agentreach_json(i) for i in data.get("items") or []]

    def read(self, target: str) -> RedditPostView:
        data = self._call("read", target)
        items = data.get("items") or []
        if not items:
            raise RedditSourceError("NOT_FOUND", target)
        return RedditPostView.from_agentreach_json(items[0])

    def subreddit(self, name: str, limit: int = 25) -> list[RedditPostView]:
        name = name.strip().removeprefix("r/")
        data = self._call("subreddit", name, "--limit", str(max(1, int(limit))))
        return [RedditPostView.from_agentreach_json(i) for i in data.get("items") or []]


def poster_url(poster_path: str | None, image_base: str = TMDB_IMAGE_BASE) -> str | None:
    if not poster_path:
        return None
    if poster_path.startswith("http"):
        return poster_path
    return f"{image_base.rstrip('/')}{poster_path}"
