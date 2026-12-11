"""
pipeline.py — Marketing Studio's watchlist sourcing pipeline, ported from
PipelineService.kt (Lemmy half) + VoteAggregateService.kt:

  community : fetch top posts -> parse -> list_confidence gate -> TMDB resolve
              -> one watchlist per gate-passing post (source_kind=lemmy)
  anchored  : "movies like X" request post -> harvest top-level comments
              -> TMDB resolve -> "Answers · ..." watchlist (type=lemmy_anchor)
  vote      : TMDB discover vote_average.desc -> ordering_by=vote-aggregate

Resolution policy (PipelineService.resolveItem / resolveAndBuild, simplified):
  strategies = literal, year-stripped, abbreviation-expanded (the Kotlin
  8-strategy chain also tries quoted/colon/slash splits, a genre-discover
  fallback and a ~100-entry franchise-prefix table — deliberately not
  ported here; add strategies to _resolve_pick if recall drops).
  score = resolve_match + ln(popularity+1)/20; best wins; early stop >= 0.9.
  quality < 0.50 rejected entirely; auto >= 0.85 movie / 0.80 tv else pending.
  Posterless resolved items and duplicate TMDB ids are dropped to
  `unresolved_items`, keeping the first (highest-ranked).

PostQualityFilter (Kotlin pre-ingestion classifier) is not ported: the
confidence gate + parser noise filters carry this headless version.
Bluesky sourcing is out of scope (locked decision in BUILD_PROGRESS.md:
Lemmy editorial + TMDB vote-aggregate two-signal model).

Clients are injectable: tests pass fakes with the same method surface
(LemmyApi.list_community_top/list_comments, TmdbApi.search_movie/search_tv/
discover_movies). When `tmdb` is None and `tmdb_api_key` is blank, items
stay unresolved with a warning — same as the Kotlin no-key path.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field

from . import lemmy_parser as lp
from . import quality as quality_filter
from . import reddit_parser as rp
from shared.models import ParsedPick, Watchlist, WatchlistItem, clean_reddit_title

log = logging.getLogger(__name__)

MIN_RESOLUTION_CONFIDENCE = 0.50

_YEAR_INLINE = re.compile(r"\s*\((19\d{2}|20\d{2})\)")
_PAREN_YEAR = re.compile(r"\((\d{4})(?:\s*[-\u2013\u2014]\s*\d{4})?\)")
_COVER_PALETTE = ["#1F2937", "#7C3AED", "#0EA5E9", "#0F766E", "#B91C1C", "#A16207", "#7E22CE"]


@dataclass
class PipelineReport:
    fetched_count: int = 0
    filtered_by_quality: int = 0
    passed_gate_count: int = 0
    resolved_count: int = 0
    pending_count: int = 0
    warnings: list[str] = field(default_factory=list)
    watchlists: list[Watchlist] = field(default_factory=list)
    source_post_id: int | None = None

    def to_dict(self) -> dict:
        return {
            "fetched_count": self.fetched_count,
            "filtered_by_quality": self.filtered_by_quality,
            "passed_gate_count": self.passed_gate_count,
            "resolved_count": self.resolved_count,
            "pending_count": self.pending_count,
            "warnings": self.warnings,
            "source_post_id": self.source_post_id,
            "watchlists": [w.to_dict() for w in self.watchlists],
        }


def _round2(x: float) -> float:
    return round(x * 100) / 100


def _clean_for_storage(title: str) -> str:
    return _YEAR_INLINE.sub("", title).strip().rstrip(".")


def _extract_year(candidate: str) -> int | None:
    m = _YEAR_INLINE.search(candidate) or _PAREN_YEAR.search(candidate)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None
    return None


class MarketingPipeline:
    def __init__(self, lemmy=None, tmdb=None, tmdb_api_key: str = "",
                 bluesky_api=None, tastedive_api=None, tastedive_api_key: str = "",
                 reddit_api=None,
                 apply_quality_filter: bool = True):
        self._lemmy = lemmy
        self._tmdb = tmdb
        self._tmdb_api_key = tmdb_api_key
        self._bluesky_api = bluesky_api
        self._tastedive_api = tastedive_api
        self._tastedive_api_key = tastedive_api_key
        self._reddit_api = reddit_api
        self._apply_quality_filter = apply_quality_filter

    # -- client accessors (lazy real clients; fakes inject directly) ----------------

    @property
    def lemmy(self):
        if self._lemmy is None:
            from shared.clients import LemmyApi

            self._lemmy = LemmyApi()
        return self._lemmy

    @property
    def tmdb(self):
        if self._tmdb is None and self._tmdb_api_key:
            from shared.clients import TmdbApi

            self._tmdb = TmdbApi(self._tmdb_api_key)
        return self._tmdb

    @property
    def reddit(self):
        if self._reddit_api is None:
            from shared.clients import AgentReachRedditApi

            self._reddit_api = AgentReachRedditApi()
        return self._reddit_api

    # -- community list pipeline ----------------------------------------------------

    def run_community(self, instance: str, community: str) -> PipelineReport:
        community = community.strip().removeprefix("!")
        report = PipelineReport()
        try:
            views = self.lemmy.list_community_top(instance, community)
        except Exception as exc:  # fetch failure mirrors Kotlin's report-back
            report.warnings.append(f"Fetch failed for {community}@{instance}: {exc}")
            return report
        report.fetched_count = len(views)
        if not views:
            report.warnings.append(f"No posts returned for {community}@{instance}.")

        gate_passing: list[tuple] = []  # (view, picks, confidence)
        for view in views:
            if view.deleted or view.removed:
                continue
            # Phase 5: PostQualityFilter pre-ingestion classifier (Kotlin parity).
            if self._apply_quality_filter:
                q = quality_filter.evaluate(view.title, view.body, view.community_name, view.score)
                if not q.passed:
                    report.filtered_by_quality += 1
                    continue
            picks = lp.parse_list(view.body or view.title, view.title)
            confidence = lp.compute_list_confidence(view.title, view.body, len(picks), view.score)
            if confidence >= lp.GATE:
                report.passed_gate_count += 1
                gate_passing.append((view, picks, confidence))

        if report.filtered_by_quality > 0:
            report.warnings.append(
                f"{report.filtered_by_quality} posts filtered by content classifier (non-media content)."
            )

        if not gate_passing:
            report.warnings.append(
                f"No post cleared the list_confidence gate ({lp.GATE}) for {community}@{instance}."
            )
            return report

        for view, picks, confidence in gate_passing:
            items, unresolved, resolved, pending = self._resolve_and_build(picks, report.warnings)
            report.resolved_count += resolved
            report.pending_count += pending
            ordering = "ranked" if any(p.rank > 0 for p in picks) else "unordered"
            report.watchlists.append(Watchlist(
                name=view.title,
                description=(
                    f"From {view.title} ({view.community_name}@{instance}) "
                    f"\u2014 confidence {_round2(confidence)}"
                ),
                cover_color=_COVER_PALETTE[max(0, view.post_id) % len(_COVER_PALETTE)],
                source_kind="lemmy",
                source_params={
                    "type": "lemmy", "author": view.creator_name,
                    "community": view.community_name, "permalink": view.permalink,
                    "ordering": ordering,
                },
                ordering_by=ordering,
                items=items,
                unresolved_items=unresolved,
            ))
        report.source_post_id = gate_passing[0][0].post_id
        return report

    # -- anchored-comment harvest -----------------------------------------------------

    def run_anchored(self, instance: str, community: str, leaf_limit: int = 50) -> PipelineReport:
        community = community.strip().removeprefix("!")
        report = PipelineReport()
        try:
            views = self.lemmy.list_community_top(instance, community)
        except Exception as exc:
            report.warnings.append(f"Fetch failed for {community}@{instance}: {exc}")
            return report
        report.fetched_count = len(views)

        candidates = [
            v for v in views
            if not v.deleted and not v.removed and lp.is_anchored_request(v.title, v.body)
        ]
        if not candidates:
            report.warnings.append(
                f'No "movies like X" request post found in {community}@{instance} top feed.'
            )
            return report
        request = max(candidates, key=lambda v: v.score)
        report.source_post_id = request.post_id

        try:
            comments = self.lemmy.list_comments(instance, request.post_id, leaf_limit)
        except Exception as exc:
            report.warnings.append(f"Comment fetch failed for post {request.post_id}: {exc}")
            comments = []
        report.fetched_count = len(comments)

        suggestions = lp.harvest_anchored_comments(comments)
        if not suggestions:
            report.warnings.append(
                f"No usable top-level suggestions harvested for {request.title}. "
                "Try a different community or query."
            )
            return report
        report.passed_gate_count = 1

        picks = [
            ParsedPick(rank=i + 1, raw_text=s.raw_text, title_candidate=s.title_candidate,
                       parsed_media_type=None, confidence=s.confidence)
            for i, s in enumerate(suggestions)
        ]
        items, unresolved, resolved, pending = self._resolve_and_build(picks, report.warnings)
        report.resolved_count, report.pending_count = resolved, pending

        clean_name = re.sub(r"\s+", " ", request.title).strip()
        report.watchlists.append(Watchlist(
            name=f"Answers \u00b7 {clean_name}",
            description=(
                f"Anchored harvest: {request.title} "
                f"({request.community_name}@{instance}) \u2014 "
                f"{len(suggestions)} suggestions by community vote"
            ),
            cover_color=_COVER_PALETTE[max(0, request.post_id) % len(_COVER_PALETTE)],
            source_kind="lemmy",
            source_params={
                "type": "lemmy_anchor", "author": request.creator_name,
                "community": request.community_name, "permalink": request.permalink,
                "post_id": request.post_id, "ordering": "unordered",
            },
            ordering_by="unordered",
            items=items,
            unresolved_items=unresolved,
        ))
        return report

    # -- TMDB vote-aggregate -----------------------------------------------------------

    def build_vote_aggregate(self, count: int = 12, vote_count_gte: int = 500,
                             name: str | None = None) -> Watchlist:
        if self.tmdb is None:
            raise ValueError("No TMDB client/key configured for vote-aggregate build")
        hits = self.tmdb.discover_movies("vote_average.desc", vote_count_gte, count * 2)
        hits.sort(key=lambda h: (-(h.vote_average or 0.0), -(h.vote_count or 0)))
        items = [
            WatchlistItem(
                rank=i + 1, title=h.display_title(), tmdb_id=h.id,
                media_type=h.inferred_type(), poster_path=h.poster_path,
                backdrop_path=h.backdrop_path, overview=h.overview,
                release_year=h.year(), vote_average=h.vote_average,
                vote_count=h.vote_count, review_state="auto", resolution_confidence=1.0,
            )
            for i, h in enumerate(hits[:count]) if h.poster_path
        ]
        # Re-rank after poster filter so ranks stay dense 1..N.
        for i, item in enumerate(items):
            item.rank = i + 1
        return Watchlist(
            name=name.strip() if name and name.strip() else f"TMDB Top {count}",
            description=f"TMDB discover \u00b7 sort vote_average.desc \u00b7 vote_count >= {vote_count_gte}",
            cover_color="#0EA5E9",
            source_kind="tmdb",
            source_params={"type": "tmdb", "sort": "vote_average.desc", "vote_count_gte": vote_count_gte},
            ordering_by="vote-aggregate",
            items=items,
        )

    # -- Bluesky anchored harvest (PipelineService.runBlueskyAnchoredPipeline) ----------

    def _bluesky(self, handle: str = "", app_password: str = "", warnings: list[str] | None = None):
        if self._bluesky_api is not None:
            return self._bluesky_api
        if handle and app_password:
            from shared.clients import BlueskyApi, BlueskySessionApi

            try:
                session = BlueskySessionApi().create_session(handle, app_password)
                self._bluesky_api = BlueskyApi(access_jwt=session.get("accessJwt", ""))
                return self._bluesky_api
            except Exception as exc:
                if warnings is not None:
                    warnings.append(f"Bluesky authentication failed: {exc}")
                return None
        from shared.clients import BlueskyApi

        self._bluesky_api = BlueskyApi()
        return self._bluesky_api

    def run_bluesky_anchored(self, query: str, reply_limit: int = 50,
                             handle: str = "", app_password: str = "") -> PipelineReport:
        from . import bluesky_parser as bp

        report = PipelineReport()
        api = self._bluesky(handle, app_password, report.warnings)
        if api is None:
            return report
        try:
            posts, _cursor = api.search_posts(query if query.strip() else "movies like", reply_limit)
        except Exception as exc:
            report.warnings.append(f"Bluesky request search failed: {exc}")
            return report
        report.fetched_count = len(posts)

        candidates = [p for p in posts if lp.is_anchored_request(p.text, p.text)]
        if not candidates:
            report.warnings.append(f"No Bluesky recommendation-request post found for '{query}'.")
            return report
        request = max(candidates, key=lambda p: p.engagement)
        report.source_post_id = abs(hash(request.uri))
        post_title = next((ln.strip() for ln in request.text.splitlines() if ln.strip()), "")

        try:
            thread = api.get_post_thread(request.uri, reply_limit)
            suggestions = bp.harvest_thread_replies(thread, post_title)
        except Exception as exc:
            report.warnings.append(f"Bluesky thread fetch failed: {exc}")
            suggestions = []
        if not suggestions:
            report.warnings.append(
                "No usable direct replies harvested from the Bluesky thread. "
                "Try a different post or community."
            )
            return report
        report.passed_gate_count = 1

        picks = [
            ParsedPick(rank=i + 1, raw_text=s.raw_text, title_candidate=s.title_candidate,
                       parsed_media_type=None, confidence=s.confidence)
            for i, s in enumerate(suggestions)
        ]
        items, unresolved, resolved, pending = self._resolve_and_build(picks, report.warnings)
        report.resolved_count, report.pending_count = resolved, pending
        report.watchlists.append(Watchlist(
            name=f"Answers \u00b7 {post_title}",
            description=f"Bluesky thread harvest: {post_title} \u2014 {len(suggestions)} direct replies",
            cover_color=_COVER_PALETTE[report.source_post_id % len(_COVER_PALETTE)],
            source_kind="bluesky",
            source_params={"type": "bluesky_thread", "permalink": request.permalink,
                           "post_uri": request.uri, "ordering": "unordered"},
            ordering_by="unordered",
            items=items,
            unresolved_items=unresolved,
        ))
        return report

    # -- TasteDive similar-titles watchlist (TasteDiveApi.getSimilar) -------------------

    def build_tastedive_watchlist(self, query: str, type_: str | None = None, count: int = 12,
                                  name: str | None = None) -> Watchlist:
        if self._tastedive_api is None and self._tastedive_api_key:
            from shared.clients import TasteDiveApi

            self._tastedive_api = TasteDiveApi(self._tastedive_api_key)
        if self._tastedive_api is None:
            raise ValueError("No TasteDive client/key configured for tastedive build")
        data = self._tastedive_api.get_similar(query, type_, limit=max(1, min(20, count * 2)))
        picks = [
            ParsedPick(rank=i + 1, raw_text=i2.get("teaser") or "", title_candidate=i2["name"],
                       parsed_media_type="tv" if i2.get("type") == "show" else "movie", confidence=1.0)
            for i, i2 in enumerate(data.get("results") or [])
            if i2.get("name")
        ]
        warnings: list[str] = []
        items, unresolved, _resolved, _pending = self._resolve_and_build(picks, warnings)
        return Watchlist(
            name=(name.strip() if name and name.strip() else f"Similar to {query}"),
            description=f"TasteDive similar \u00b7 q={query}" + (f" \u00b7 type={type_}" if type_ else ""),
            cover_color="#7C3AED",
            source_kind="tastedive",
            source_params={"type": "tastedive", "query": query, "media_type": type_},
            ordering_by="editorial",
            items=items,
            unresolved_items=unresolved,
        )

    # -- Reddit sourcing via agent-reach (docs/REDDIT_SOURCING_PLAN.md) ----------------

    def _fetch_reddit_posts(self, subreddit: str, query: str, limit: int):
        subreddit = (subreddit or "").strip().removeprefix("r/")
        if query and query.strip():
            posts = self.reddit.search(query.strip(), limit)
        elif subreddit:
            posts = self.reddit.subreddit(subreddit, limit)
        else:
            posts = self.reddit.search("best movies", limit)
        if subreddit:
            wanted = subreddit.lower()
            posts = [p for p in posts if not p.subreddit or p.subreddit.lower() == wanted]
        return posts, subreddit

    def run_reddit_community(self, subreddit: str = "", query: str = "", limit: int = 25) -> PipelineReport:
        report = PipelineReport()
        try:
            views, subreddit = self._fetch_reddit_posts(subreddit, query, limit)
        except Exception as exc:  # fail soft: agent-reach errors are warnings, not crashes
            report.warnings.append(f"Reddit fetch failed: {exc}")
            return report
        report.fetched_count = len(views)
        if not views:
            report.warnings.append("No Reddit posts returned (check agent-reach login/rate limit).")

        gate_passing: list[tuple] = []  # (post, picks, confidence, source_type)
        for post in views:
            title = clean_reddit_title(post.title)
            selftext = rp.selftext_of(post)
            picks = rp.parse_list(post)
            source_type = "reddit"
            if len(picks) < 2:
                comment_picks = rp.top_comment_list_picks(post)
                if len(comment_picks) >= 3:
                    picks, source_type = comment_picks, "reddit_comment_list"
            if self._apply_quality_filter:
                # Link posts carry the list in the top comment, not the OP body
                # (often just a URL) — judge quality on where the list lives.
                qbody = selftext
                if source_type == "reddit_comment_list":
                    blocks = rp.comments_of(post)
                    qbody = blocks[0].body if blocks else selftext
                q = quality_filter.evaluate(title, qbody, subreddit or post.subreddit, post.score)
                if not q.passed:
                    report.filtered_by_quality += 1
                    continue
            confidence = rp.compute_list_confidence(post, len(picks))
            if source_type == "reddit_comment_list" and len(picks) >= 5:
                # An explicit numbered ranking in the top comment is stronger
                # evidence than the (often link-only) OP title marker the
                # shared formula scores — anchored harvest bypasses the gate
                # on the same reasoning. Scoped to this subtype only.
                confidence = max(confidence, 0.85)
            if confidence >= lp.GATE:
                report.passed_gate_count += 1
                gate_passing.append((post, picks, confidence, source_type))

        if report.filtered_by_quality > 0:
            report.warnings.append(
                f"{report.filtered_by_quality} posts filtered by content classifier (non-media content).")

        if not gate_passing:
            report.warnings.append(
                f"No post cleared the list_confidence gate ({lp.GATE}) for r/{subreddit or '*'} query={query!r}.")
            return report

        for post, picks, confidence, source_type in gate_passing:
            items, unresolved, resolved, pending = self._resolve_and_build(picks, report.warnings)
            report.resolved_count += resolved
            report.pending_count += pending
            ordering = "ranked" if any(p.rank > 0 for p in picks) else "unordered"
            title = clean_reddit_title(post.title)
            report.watchlists.append(Watchlist(
                name=title,
                description=(
                    f"From {title} (r/{post.subreddit or subreddit}) "
                    f"\u2014 confidence {_round2(confidence)}"),
                cover_color=_COVER_PALETTE[abs(hash(post.url)) % len(_COVER_PALETTE)],
                source_kind="reddit",
                source_params={
                    "type": source_type, "author": post.author,
                    "subreddit": post.subreddit or subreddit, "permalink": post.url,
                    "ordering": ordering,
                },
                ordering_by=ordering,
                items=items,
                unresolved_items=unresolved,
            ))
        report.source_post_id = abs(hash(gate_passing[0][0].url))
        return report

    def run_reddit_anchored(self, subreddit: str = "", query: str = "", limit: int = 25) -> PipelineReport:
        report = PipelineReport()
        try:
            views, subreddit = self._fetch_reddit_posts(
                subreddit, query if query.strip() else "movies like", limit)
        except Exception as exc:  # fail soft, as in run_reddit_community
            report.warnings.append(f"Reddit fetch failed: {exc}")
            return report
        report.fetched_count = len(views)

        candidates = [
            v for v in views
            if lp.is_anchored_request(clean_reddit_title(v.title), rp.selftext_of(v))
        ]
        if not candidates:
            report.warnings.append(
                f"No recommendation-request post found for query={query!r} in r/{subreddit or '*'}.")
            return report
        # Search text only excerpts top comments (unlike Lemmy's full comment
        # API), so pick the candidate by harvest yield, score as tiebreak.
        # Fetch fuller comments via read() only for sparse threads (<=3 tries).
        request, suggestions = None, []
        for candidate in sorted(candidates, key=lambda v: v.score, reverse=True)[:3]:
            blocks = rp.comments_of(candidate)
            if len(blocks) < 3:
                try:
                    fuller = self.reddit.read(candidate.url)
                    if fuller and len(rp.comments_of(fuller)) > len(blocks):
                        candidate = fuller
                except Exception as exc:
                    report.warnings.append(f"Reddit read for fuller comments failed: {exc}")
            harvested = rp.harvest_top_comments(candidate)
            if len(harvested) > len(suggestions):
                request, suggestions = candidate, harvested
        if request is None:
            request = max(candidates, key=lambda v: v.score)
            suggestions = rp.harvest_top_comments(request)
        report.source_post_id = abs(hash(request.url))
        post_title = clean_reddit_title(request.title)
        if not suggestions:
            report.warnings.append(
                "No usable top-comment suggestions harvested from the Reddit thread. "
                "Try a different post or subreddit.")
            return report
        report.passed_gate_count = 1

        picks = [
            ParsedPick(rank=i + 1, raw_text=s.raw_text, title_candidate=s.title_candidate,
                       parsed_media_type=None, confidence=s.confidence)
            for i, s in enumerate(suggestions)
        ]
        items, unresolved, resolved, pending = self._resolve_and_build(picks, report.warnings)
        report.resolved_count, report.pending_count = resolved, pending
        report.watchlists.append(Watchlist(
            name=f"Answers \u00b7 {post_title}",
            description=(
                f"Reddit anchored harvest: {post_title} "
                f"(r/{request.subreddit or subreddit}) \u2014 "
                f"{len(suggestions)} suggestions from top comments "
                f"(public-web text may truncate comments)"),
            cover_color=_COVER_PALETTE[report.source_post_id % len(_COVER_PALETTE)],
            source_kind="reddit",
            source_params={
                "type": "reddit_anchor", "author": request.author,
                "subreddit": request.subreddit or subreddit, "permalink": request.url,
                "ordering": "unordered",
            },
            ordering_by="unordered",
            items=items,
            unresolved_items=unresolved,
        ))
        return report

    # -- resolution ---------------------------------------------------------------------

    def _resolve_and_build(self, picks: list[ParsedPick], warnings: list[str]):
        resolved_items: list[WatchlistItem] = []
        unresolved: list[WatchlistItem] = []
        resolved_count = 0
        pending_count = 0
        built: list[WatchlistItem] = []

        if self.tmdb is not None:
            for pick in picks:
                item = self._resolve_pick(pick, warnings)
                if item is None:
                    pending_count += 1
                    built.append(WatchlistItem(
                        rank=pick.rank, title=_clean_for_storage(pick.title_candidate),
                        media_type=pick.parsed_media_type or "movie",
                        source_title_candidate=pick.title_candidate,
                    ))
                else:
                    if item.review_state == "auto":
                        resolved_count += 1
                    else:
                        pending_count += 1
                    built.append(item)
        else:
            warnings.append("No TMDB API key configured \u2014 items stored unresolved.")
            for pick in picks:
                built.append(WatchlistItem(
                    rank=pick.rank, title=_clean_for_storage(pick.title_candidate),
                    media_type=pick.parsed_media_type or "movie",
                    source_title_candidate=pick.title_candidate,
                ))

        seen: set[int] = set()
        dedup = 0
        for item in built:
            if item.tmdb_id == 0:
                unresolved.append(item)
            elif not item.poster_path:
                warnings.append(f'Removed "{item.title}" \u2014 no poster image on TMDB.')
                unresolved.append(item)
            elif item.tmdb_id in seen:
                dedup += 1
                unresolved.append(item)
            else:
                seen.add(item.tmdb_id)
                resolved_items.append(item)
        if dedup:
            warnings.append(f"{dedup} duplicate TMDB entries removed.")
        return resolved_items, unresolved, resolved_count, pending_count

    def _search(self, query: str, year: int | None, type_hint: str | None, warnings: list[str], label: str):
        movies, tv = [], []
        def _safe(fn):
            try:
                return fn()
            except Exception as exc:
                warnings.append(f"TMDB search failed ({label}): {exc}")
                return []
        if type_hint != "tv":
            movies = _safe(lambda: self.tmdb.search_movie(query, year))
        if type_hint != "movie":
            tv = _safe(lambda: self.tmdb.search_tv(query, year))
        if not movies and not tv and year is not None:
            if type_hint != "tv":
                movies = _safe(lambda: self.tmdb.search_movie(query, None))
            if type_hint != "movie":
                tv = _safe(lambda: self.tmdb.search_tv(query, None))
        if type_hint is not None and not movies and not tv:
            movies = _safe(lambda: self.tmdb.search_movie(query, None))
            tv = _safe(lambda: self.tmdb.search_tv(query, None))
        return movies, tv

    def _resolve_pick(self, pick: ParsedPick, warnings: list[str]) -> WatchlistItem | None:
        raw = pick.title_candidate
        year = _extract_year(raw)
        strategies = [raw]
        year_stripped = _YEAR_INLINE.sub("", raw).strip()
        if year_stripped != raw:
            strategies.append(year_stripped)
        expanded = lp.expand_abbreviations(raw)
        if expanded != raw:
            strategies.append(expanded)
        strategies = list(dict.fromkeys(s for s in strategies if len(s) >= 2))

        best = None  # (media_type, hit, quality, combined)
        for query in strategies:
            movies, tv = self._search(query, year, pick.parsed_media_type, warnings, query[:20])
            candidates = (
                [("movie", h, lp.resolve_match(query, h.display_title())) for h in movies]
                + [("tv", h, lp.resolve_match(query, h.display_title())) for h in tv]
            )
            for media_type, hit, quality in candidates:
                combined = quality + math.log((hit.popularity or 1.0) + 1.0) / 20.0
                if best is None or combined > best[3]:
                    best = (media_type, hit, quality, combined)
            if best is not None and best[2] >= 0.9:
                break

        if best is None:
            return None
        media_type, hit, quality, _ = best
        if quality < MIN_RESOLUTION_CONFIDENCE:
            warnings.append(
                f'Rejected "{raw[:40]}" \u2014 TMDB match quality {quality:.2f} '
                f"below minimum ({MIN_RESOLUTION_CONFIDENCE})."
            )
            return None
        threshold = lp.TV_THRESHOLD if media_type == "tv" else lp.MOVIE_THRESHOLD
        return WatchlistItem(
            rank=pick.rank, title=hit.display_title(), tmdb_id=hit.id,
            media_type=media_type, poster_path=hit.poster_path,
            backdrop_path=hit.backdrop_path, overview=hit.overview,
            release_year=hit.year(), vote_average=hit.vote_average,
            vote_count=hit.vote_count,
            review_state="auto" if quality >= threshold else "pending",
            resolution_confidence=quality,
            source_title_candidate=raw,
        )
