"""
models.py — Marketing Studio domain models, ported from the Kotlin app
(../web/composeApp/.../mkt/local/model/LocalModels.kt and
mkt/source/{LemmyApi,TmdbApi}.kt) into plain dataclasses.

Only the pipeline-relevant subset is ported: parsed picks, normalized
Lemmy views, TMDB titles, and the materialized watchlist. The Kotlin
app's localStorage/OPFS store (StudioDb) and Compose rendering stay in
the sibling repo; here a watchlist is just the JSON-serializable value
the pipeline hands to runs/slideshow/publish.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field


def epoch_millis() -> int:
    return int(time.time() * 1000)


# ---------------------------------------------------------------------------
# Parser output (LemmyListParser.ParsedPick / AnchoredSuggestion)
# ---------------------------------------------------------------------------

@dataclass
class ParsedPick:
    rank: int
    raw_text: str
    title_candidate: str
    parsed_media_type: str | None = None  # "movie" | "tv" | None
    confidence: float = 0.0


@dataclass
class AnchoredSuggestion:
    raw_text: str
    title_candidate: str
    author: str
    comment_id: int
    score: int
    confidence: float


# ---------------------------------------------------------------------------
# Lemmy normalized views (LemmyPostView / LemmyCommentView)
# ---------------------------------------------------------------------------

@dataclass
class LemmyPostView:
    post_id: int
    title: str
    body: str | None
    url: str | None
    deleted: bool
    removed: bool
    creator_name: str
    community_name: str
    community_actor_id: str
    score: int
    num_comments: int

    @property
    def permalink(self) -> str:
        return f"{self.community_actor_id}/post/{self.post_id}"

    @classmethod
    def from_api_json(cls, view: dict) -> "LemmyPostView":
        post = view.get("post", {})
        counts = view.get("counts", {})
        return cls(
            post_id=int(post.get("id", 0)),
            title=post.get("name", "") or "",
            body=post.get("body"),
            url=post.get("url"),
            deleted=bool(post.get("deleted", False)),
            removed=bool(post.get("removed", False)),
            creator_name=(view.get("creator") or {}).get("name", ""),
            community_name=(view.get("community") or {}).get("name", ""),
            community_actor_id=(view.get("community") or {}).get("actor_id", ""),
            score=int(counts.get("score", 0) or 0),
            num_comments=int(counts.get("comments", 0) or 0),
        )


@dataclass
class LemmyCommentView:
    comment_id: int
    # Dot-separated chain, e.g. "0.5" = top-level, "0.5.12" = reply.
    # Lemmy comment/list carries no parent_id; depth lives in path.
    path: str | None
    content: str
    deleted: bool
    removed: bool
    creator_name: str
    score: int

    @property
    def is_top_level(self) -> bool:
        if not self.path:
            return True
        return self.path.count(".") == 1

    @classmethod
    def from_api_json(cls, view: dict) -> "LemmyCommentView":
        comment = view.get("comment", {})
        counts = view.get("counts", {})
        return cls(
            comment_id=int(comment.get("id", 0)),
            path=comment.get("path"),
            content=comment.get("content", "") or "",
            deleted=bool(comment.get("deleted", False)),
            removed=bool(comment.get("removed", False)),
            creator_name=(view.get("creator") or {}).get("name", ""),
            score=int(counts.get("score", 0) or 0),
        )


# ---------------------------------------------------------------------------
# TMDB (TmdbTitle)
# ---------------------------------------------------------------------------

@dataclass
class TmdbTitle:
    id: int
    media_type: str | None = None
    title: str | None = None
    name: str | None = None
    overview: str | None = None
    poster_path: str | None = None
    backdrop_path: str | None = None
    release_date: str | None = None
    first_air_date: str | None = None
    vote_average: float | None = None
    vote_count: int | None = None
    popularity: float | None = None
    genre_ids: list[int] = field(default_factory=list)
    original_language: str | None = None

    def inferred_type(self) -> str:
        if self.media_type:
            return self.media_type
        if self.title is not None and self.name is None:
            return "movie"
        if self.name is not None and self.title is None:
            return "tv"
        return "movie"

    def display_title(self) -> str:
        # Kotlin TmdbTitle.displayTitle() is `name ?: title` — kept as-is.
        return self.name or self.title or ""

    def air_date(self) -> str | None:
        return self.release_date or self.first_air_date

    def year(self) -> int | None:
        date = self.air_date()
        if date and len(date) >= 4:
            try:
                return int(date[:4])
            except ValueError:
                return None
        return None

    @classmethod
    def from_api_json(cls, payload: dict) -> "TmdbTitle":
        return cls(
            id=int(payload.get("id", 0)),
            media_type=payload.get("media_type"),
            title=payload.get("title"),
            name=payload.get("name"),
            overview=payload.get("overview"),
            poster_path=payload.get("poster_path"),
            backdrop_path=payload.get("backdrop_path"),
            release_date=payload.get("release_date"),
            first_air_date=payload.get("first_air_date"),
            vote_average=payload.get("vote_average"),
            vote_count=payload.get("vote_count"),
            popularity=payload.get("popularity"),
            genre_ids=[int(g) for g in (payload.get("genre_ids") or [])],
            original_language=payload.get("original_language"),
        )


# ---------------------------------------------------------------------------
# Bluesky normalized views (BlueskyPostView / BlueskyThreadView)
# ---------------------------------------------------------------------------

@dataclass
class BlueskyPost:
    uri: str
    author_handle: str
    display_name: str | None
    text: str
    like_count: int = 0
    repost_count: int = 0
    reply_count: int = 0
    indexed_at: str | None = None

    @property
    def engagement(self) -> int:
        return self.like_count + self.repost_count + self.reply_count

    @property
    def permalink(self) -> str:
        short = self.uri.rsplit("/", 1)[-1] if "/" in self.uri else self.uri
        return f"https://bsky.app/profile/{self.author_handle}/post/{short}"

    @classmethod
    def from_api_json(cls, payload: dict) -> "BlueskyPost":
        author = payload.get("author") or {}
        record = payload.get("record") or {}
        return cls(
            uri=payload.get("uri", "") or "",
            author_handle=author.get("handle", "") or "",
            display_name=author.get("displayName"),
            text=record.get("text", "") or "",
            like_count=int(payload.get("likeCount", 0) or 0),
            repost_count=int(payload.get("repostCount", 0) or 0),
            reply_count=int(payload.get("replyCount", 0) or 0),
            indexed_at=payload.get("indexedAt"),
        )


@dataclass
class BluThreadView:
    post: BlueskyPost
    replies: list["BluThreadView"] = field(default_factory=list)

    @classmethod
    def from_api_json(cls, payload: dict) -> "BluThreadView":
        return cls(
            post=BlueskyPost.from_api_json(payload.get("post") or {}),
            replies=[cls.from_api_json(r) for r in (payload.get("replies") or [])],
        )


# ---------------------------------------------------------------------------
# Reddit normalized views (agent-reach reddit search/read items)
# ---------------------------------------------------------------------------

_COUNT_TOKEN = re.compile(r"([\d,]+(?:\.\d+)?)\s*([kKmM])?")
_POINTS_RE = re.compile(r"·\s*([\d,]+(?:\.\d+)?[kKmM]?)\s+points?\b")
_COMMENTS_RE = re.compile(r"·\s*([\d,]+(?:\.\d+)?[kKmM]?)\s+comments?\b")
_SUBREDDIT_URL_RE = re.compile(r"/r/([A-Za-z0-9_]+)/")
_SUBREDDIT_TITLE_RE = re.compile(r":\s*r/([A-Za-z0-9_]+)\s*$")
_SUBREDDIT_HEADER_RE = re.compile(r"\bin r/([A-Za-z0-9_]+)\b")
_TITLE_SUFFIX_RE = re.compile(r"\s*:\s*r/[A-Za-z0-9_]+\s*$")


def parse_count_token(token: str) -> int:
    """'195' | '1,234' | '1.2k' | '2.5M' -> int (0 on garbage)."""
    m = _COUNT_TOKEN.search(token or "")
    if not m:
        return 0
    try:
        value = float(m.group(1).replace(",", ""))
    except ValueError:
        return 0
    suffix = (m.group(2) or "").lower()
    if suffix == "k":
        value *= 1_000
    elif suffix == "m":
        value *= 1_000_000
    return int(value)


def clean_reddit_title(title: str) -> str:
    """Drop the agent-reach search-title suffix ' : r/<sub>' (end-anchored)."""
    return _TITLE_SUFFIX_RE.sub("", title or "").strip()


@dataclass
class RedditCommentView:
    author: str
    score: int
    body: str


@dataclass
class RedditPostView:
    title: str
    url: str
    author: str = ""
    published_at: str | None = None
    text: str = ""
    score: int = 0
    subreddit: str = ""
    num_comments: int = 0

    @classmethod
    def from_agentreach_json(cls, payload: dict) -> "RedditPostView":
        text = payload.get("text") or ""
        url = payload.get("url") or ""
        title = payload.get("title") or ""

        def _header_count(pattern) -> int:
            m = pattern.search(text)
            return parse_count_token(m.group(1)) if m else 0

        subreddit = ""
        m = _SUBREDDIT_URL_RE.search(url) or _SUBREDDIT_TITLE_RE.search(title) or _SUBREDDIT_HEADER_RE.search(text)
        if m:
            subreddit = m.group(1)

        published_at = payload.get("published_at")
        if not published_at:
            published_at = ((payload.get("raw") or {}).get("source") or {}).get("published")

        author = (payload.get("author") or "").removeprefix("u/")
        return cls(
            title=title,
            url=url,
            author=author,
            published_at=published_at,
            text=text,
            score=_header_count(_POINTS_RE),
            subreddit=subreddit,
            num_comments=_header_count(_COMMENTS_RE),
        )


# ---------------------------------------------------------------------------
# Materialized watchlist (LocalWatchlist / LocalWatchlistItem subset)
# ---------------------------------------------------------------------------

@dataclass
class WatchlistItem:
    rank: int
    title: str
    tmdb_id: int = 0  # 0 = unresolved
    media_type: str = "movie"
    poster_path: str | None = None
    backdrop_path: str | None = None
    overview: str | None = None
    release_year: int | None = None
    vote_average: float | None = None
    vote_count: int | None = None
    review_state: str = "pending"  # auto | pending
    resolution_confidence: float | None = None
    source_title_candidate: str | None = None

    def to_dict(self) -> dict:
        return {
            "rank": self.rank,
            "title": self.title,
            "tmdb_id": self.tmdb_id,
            "media_type": self.media_type,
            "poster_path": self.poster_path,
            "backdrop_path": self.backdrop_path,
            "overview": self.overview,
            "release_year": self.release_year,
            "vote_average": self.vote_average,
            "vote_count": self.vote_count,
            "review_state": self.review_state,
            "resolution_confidence": self.resolution_confidence,
            "source_title_candidate": self.source_title_candidate,
        }


@dataclass
class Watchlist:
    name: str
    description: str | None = None
    source_kind: str = "lemmy"  # lemmy | tmdb
    source_params: dict = field(default_factory=dict)
    ordering_by: str = "unordered"  # ranked | unordered | vote-aggregate | editorial
    items: list[WatchlistItem] = field(default_factory=list)
    unresolved_items: list[WatchlistItem] = field(default_factory=list)
    cover_color: str | None = None
    is_public: bool = True

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "source_kind": self.source_kind,
            "source_params": self.source_params,
            "ordering_by": self.ordering_by,
            "cover_color": self.cover_color,
            "is_public": self.is_public,
            "items": [i.to_dict() for i in self.items],
            "unresolved_items": [i.to_dict() for i in self.unresolved_items],
        }
