"""
buffer_publisher.py — Buffer GraphQL publisher, ported from Marketing
Studio's data/BufferApi.kt + BufferRouting.kt + the caption/meta builders
in ui/PipelineSection.kt (`queueViaBuffer`, `buildCaption*`,
`generateTags`, `generateDescription`).

Reuse notes (no logic reinvented):
  * Queries, payload shape, channel routing (Pinterest = cover only), and
    per-platform caption/meta rules are the studio's, verbatim in structure.
  * Media hosting differs in one place: the browser studio uploads PNG
    snapshots to Cloudinary (signed) because it cannot use boto3/R2. This
    server-side publisher uploads local files via the existing
    publish/r2_uploader instead; http(s) URLs pass through untouched.
  * Video assets: the studio only ever sends images, so its CreatePostInput
    hardcodes `{image: {url}}`. For video runs we emit `{video: {url}}` —
    flagged UNVERIFIED against the live Buffer API; verify on a test
    channel before connecting a real one (see docs/MARKETING_ENGINE_PLAN.md).

Usage:
    buffer_publisher.publish_run_via_buffer(plan)   # plan = marketing run dict
    python publish/buffer_publisher.py <plan.json>
"""

from __future__ import annotations

import logging
import os
from collections import Counter
from dataclasses import dataclass

log = logging.getLogger(__name__)

BUFFER_API_BASE = "https://api.buffer.com"
GRAPHQL_PATH = "/graphql"

ACCOUNT_QUERY = "query { account { id email organizations { id name } } }"
CHANNELS_QUERY = "query Channels($orgId: OrganizationId!) { channels(input: { organizationId: $orgId }) { id service name } }"
CHANNEL_QUERY = "query Channel($channelId: ChannelId!) { channel(input: { id: $channelId }) { metadata { ... on PinterestMetadata { boards { serviceId } } } } }"
CREATE_POST_MUTATION = (
    "mutation CreatePost($input: CreatePostInput!) { createPost(input: $input) { "
    "... on PostActionSuccess { post { id status text } } ... on MutationError { message } } }"
)

_TIMEOUT = 30


def _default_session():
    import requests

    return requests.Session()


# ---------------------------------------------------------------------------
# Parsers (BufferApi.kt parse*)
# ---------------------------------------------------------------------------

def _gql_error(payload: dict) -> str | None:
    errors = payload.get("errors") or []
    return errors[0].get("message") if errors else None


def parse_organizations(payload: dict) -> list[str]:
    err = _gql_error(payload)
    if err:
        raise RuntimeError(f"Buffer: {err}")
    account = (payload.get("data") or {}).get("account") or {}
    orgs = [o.get("id", "") for o in (account.get("organizations") or [])]
    if not orgs or not payload.get("data", {}).get("account"):
        raise RuntimeError("Buffer: unexpected response")
    return orgs


def parse_channels(payload: dict) -> list[dict]:
    err = _gql_error(payload)
    if err:
        raise RuntimeError(f"Buffer: {err}")
    data = payload.get("data") or {}
    if "channels" not in data:
        raise RuntimeError("Buffer: unexpected response")
    return [
        {"id": c.get("id", ""), "service": c.get("service", ""), "formatted_username": c.get("name", "")}
        for c in data.get("channels") or []
    ]


def parse_pinterest_boards(payload: dict) -> list[str]:
    err = _gql_error(payload)
    if err:
        raise RuntimeError(f"Buffer: {err}")
    channel = ((payload.get("data") or {}).get("channel") or {})
    boards = ((channel.get("metadata") or {}).get("boards") or [])
    return [b.get("serviceId", "") for b in boards]


def parse_create_post(payload: dict) -> dict:
    union = ((payload.get("data") or {}).get("createPost") or {})
    post = union.get("post")
    if post:
        return {"success": True, "id": post.get("id"), "status": post.get("status")}
    if union.get("message"):
        return {"success": False, "message": union["message"]}
    err = _gql_error(payload)
    if err:
        return {"success": False, "message": err}
    return {"success": False, "message": f"unexpected Buffer response: {payload}"}


@dataclass
class BufferPostMeta:
    pinterest_board_id: str | None = None
    pinterest_title: str | None = None
    pinterest_url: str | None = None
    tiktok_title: str | None = None
    instagram_post_type: str | None = None
    instagram_should_share_to_feed: bool = True
    instagram_first_comment: str | None = None


def create_post_input(channel_id: str, text: str, media_urls: list[str],
                      scheduled_at_iso: str | None, meta: BufferPostMeta | None = None,
                      media_kind: str = "image") -> dict:
    """Port of BufferApi.kt createPostInput(). media_kind: "image" | "video"."""
    meta = meta or BufferPostMeta()
    payload: dict = {
        "channelId": channel_id,
        "text": text,
        "schedulingType": "automatic",
        "mode": "addToQueue" if scheduled_at_iso is None else "customScheduled",
    }
    if scheduled_at_iso:
        payload["dueAt"] = scheduled_at_iso
    kind_key = "video" if media_kind == "video" else "image"
    payload["assets"] = [{kind_key: {"url": url}} for url in media_urls]

    has_meta = bool(meta.pinterest_board_id or (meta.tiktok_title or "").strip() or meta.instagram_post_type)
    if has_meta:
        metadata: dict = {}
        if meta.pinterest_board_id:
            pinterest = {"boardServiceId": meta.pinterest_board_id}
            if meta.pinterest_title and meta.pinterest_title.strip():
                pinterest["title"] = meta.pinterest_title
            if meta.pinterest_url and meta.pinterest_url.strip():
                pinterest["url"] = meta.pinterest_url
            metadata["pinterest"] = pinterest
        if meta.tiktok_title and meta.tiktok_title.strip():
            metadata["tiktok"] = {"title": meta.tiktok_title}
        if meta.instagram_post_type:
            instagram = {"type": meta.instagram_post_type,
                         "shouldShareToFeed": meta.instagram_should_share_to_feed}
            if meta.instagram_first_comment and meta.instagram_first_comment.strip():
                instagram["firstComment"] = meta.instagram_first_comment
            metadata["instagram"] = instagram
        payload["metadata"] = metadata
    return payload


class BufferApi:
    """Buffer GraphQL client (BufferApi.kt). Token = personal API key."""

    def __init__(self, token: str, session=None, base: str = BUFFER_API_BASE):
        self._token = token
        self._session = session or _default_session()
        self._base = base.rstrip("/")

    def _gql(self, query: str, variables: dict | None = None) -> dict:
        resp = self._session.post(
            f"{self._base}{GRAPHQL_PATH}",
            json={"query": query, "variables": variables},
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json()

    def profiles(self) -> list[dict]:
        orgs = parse_organizations(self._gql(ACCOUNT_QUERY))
        if not orgs:
            raise RuntimeError("Buffer: account has no organization")
        return parse_channels(self._gql(CHANNELS_QUERY, {"orgId": orgs[0]}))

    def pinterest_boards(self, channel_id: str) -> list[str]:
        return parse_pinterest_boards(self._gql(CHANNEL_QUERY, {"channelId": channel_id}))

    def schedule(self, profile_id: str, text: str, media_urls: list[str],
                 scheduled_at_iso: str | None = None, link_url: str | None = None,
                 meta: BufferPostMeta | None = None, media_kind: str = "image") -> dict:
        full_text = text if not (link_url or "").strip() else text.rstrip() + "\n" + link_url
        variables = {"input": create_post_input(profile_id, full_text, media_urls,
                                                scheduled_at_iso, meta, media_kind)}
        return parse_create_post(self._gql(CREATE_POST_MUTATION, variables))


# ---------------------------------------------------------------------------
# Routing (BufferRouting.kt)
# ---------------------------------------------------------------------------

def buffer_profile_for(profiles: list[dict], platform_label: str) -> dict | None:
    from shared.post_format import PlatformPreset

    preset = PlatformPreset.from_label(platform_label)
    if preset is None:
        return None
    for p in profiles:
        if (p.get("service") or "").lower() == preset.buffer_service.lower():
            return p
    return None


def frames_to_send(frames: list[dict], platform_label: str) -> list[dict]:
    from shared.post_format import PlatformPreset

    ordered = sorted(
        [f for f in frames if f.get("role") in ("cover", "body", "cta")],
        key=lambda f: f.get("index", 0),
    )
    if (PlatformPreset.from_label(platform_label) is PlatformPreset.PINTEREST):
        return ordered[:1]
    return ordered


# ---------------------------------------------------------------------------
# Captions (PipelineSection.kt generateDescription/generateTags/buildCaption*)
# ---------------------------------------------------------------------------

TMDB_GENRE_TAGS = {
    28: "Action", 12: "Adventure", 16: "Animation", 35: "Comedy", 80: "Crime",
    99: "Documentary", 18: "Drama", 10751: "Family", 14: "Fantasy", 36: "History",
    27: "Horror", 10402: "Music", 9648: "Mystery", 10749: "Romance", 878: "SciFi",
    10770: "TvMovie", 53: "Thriller", 10752: "War", 37: "Western", 10759: "Action",
    10762: "Kids", 10763: "News", 10764: "Reality", 10765: "SciFi",
    10766: "Soap", 10767: "Talk", 10768: "War",
}
# TMDB tv-genre 10759 is Action&Adventure — studio map value kept as-is.


def _genre_ids_of(item: dict) -> list[int]:
    raw = item.get("genre_ids")
    if raw is None:
        return []
    if isinstance(raw, str):
        return [int(x) for x in raw.split(",") if x.strip().lstrip("-").isdigit()]
    return [int(x) for x in raw]


def generate_description(items: list[dict]) -> str:
    if not items:
        return ""
    genre_counts: Counter = Counter()
    for item in items:
        for gid in _genre_ids_of(item):
            tag = TMDB_GENRE_TAGS.get(gid)
            if tag:
                genre_counts[tag] += 1
    top_genres = [g.lower() for g, _ in genre_counts.most_common(2)]
    years = sorted(i["release_year"] for i in items if i.get("release_year"))
    if len(years) >= 2 and years[-1] - years[0] > 10:
        decade_range = f"{(years[0] // 10) * 10}s\u2013{(years[-1] // 10) * 10}s"
    elif years:
        decade_range = f"{(years[0] // 10) * 10}s"
    else:
        decade_range = ""
    ratings = [i["vote_average"] for i in items if i.get("vote_average")]
    rating_str = f"averaging {int(sum(ratings) / len(ratings) * 10) / 10}/10" if ratings and (sum(ratings) / len(ratings)) > 0 else ""
    genre_str = f"{top_genres[0]} and {top_genres[1]}" if len(top_genres) >= 2 else (top_genres[0] if top_genres else "")
    text = f"{len(items)} curated picks"
    if genre_str:
        text += f" spanning {genre_str}"
    if decade_range:
        text += f" from the {decade_range}"
    if rating_str:
        text += f", {rating_str} on TMDB"
    return text


def generate_tags(items: list[dict], platform_label: str) -> str:
    from shared.post_format import PlatformPreset

    preset = PlatformPreset.from_label(platform_label)
    if preset is PlatformPreset.PINTEREST:
        return ""
    tags: list[str] = []
    genre_counts: Counter = Counter()
    for item in items:
        for gid in _genre_ids_of(item):
            tag = TMDB_GENRE_TAGS.get(gid)
            if tag:
                genre_counts[tag] += 1
    for genre, _ in genre_counts.most_common(2):
        tags.append(f"#{genre}")
    has_movies = any(i.get("media_type") == "movie" for i in items)
    has_tv = any(i.get("media_type") == "tv" for i in items)
    if has_movies and has_tv:
        tags.append("#MoviesAndTV")
    elif has_movies:
        tags.append("#Movies")
    elif has_tv:
        tags.append("#TVShows")
    if preset is PlatformPreset.INSTAGRAM:
        tags += ["#Watchlist", "#WhatToWatch"]
    elif preset is PlatformPreset.TIKTOK:
        tags += ["#MovieTok", "#WhatToWatch"]
    return " ".join(list(dict.fromkeys(tags))[:5])


def _headline(copy_lines: dict | None) -> str:
    return (copy_lines or {}).get("headline", "") or ""


def build_caption_instagram(copy_lines: dict | None, description: str, deep_link: str | None, tags: str) -> str:
    # Studio joins headline/description with \n and CTA block with \n\n.
    head = _headline(copy_lines)
    cta = "Save this for your next movie night" + (" \u2022 Link in bio" if deep_link else "")
    text = head
    if description.strip():
        text += ("\n" if text else "") + description
    text += ("\n\n" if text else "") + cta
    if tags.strip():
        text += ("\n" if text else "") + tags
    return text.strip()


def build_caption_tiktok(copy_lines: dict | None, description: str, deep_link: str | None, tags: str) -> str:
    text = _headline(copy_lines)
    if description.strip():
        text += ("\n" if text else "") + description
    text += ("\n\n" if text else "") + "Follow for more recommendations"
    if tags.strip():
        text += ("\n" if text else "") + tags
    return text.strip()


def build_caption_pinterest(copy_lines: dict | None, description: str, deep_link: str | None, tags: str) -> str:
    text = _headline(copy_lines)
    if description.strip():
        text += (". " if text else "") + description
    text += (". " if text else "") + "Discover the full curated list and save your favorites."
    return text.strip()[:320]


def build_caption_generic(copy_lines: dict | None, description: str, deep_link: str | None, tags: str) -> str:
    text = _headline(copy_lines)
    if description.strip():
        text += ("\n" if text else "") + description
    if deep_link:
        text += ("\n" if text else "") + deep_link
    if tags.strip():
        text += ("\n\n" if text else "") + tags
    return text.strip()


def build_caption(platform_label: str, copy_lines: dict | None, items: list[dict],
                  deep_link: str | None) -> str:
    """Port of queueViaBuffer's per-platform caption switch."""
    from shared.post_format import PlatformPreset

    preset = PlatformPreset.from_label(platform_label)
    description = generate_description(items)
    tags = generate_tags(items, platform_label)
    if preset is PlatformPreset.INSTAGRAM:
        return build_caption_instagram(copy_lines, description, deep_link, tags)
    if preset is PlatformPreset.TIKTOK:
        return build_caption_tiktok(copy_lines, description, deep_link, tags)
    if preset is PlatformPreset.PINTEREST:
        return build_caption_pinterest(copy_lines, description, deep_link, tags)
    return build_caption_generic(copy_lines, description, deep_link, tags)


# ---------------------------------------------------------------------------
# Run publishing (queueViaBuffer flow, server-side hosting)
# ---------------------------------------------------------------------------

def _buffer_token() -> str:
    try:
        from config import BUFFER_API_TOKEN

        return BUFFER_API_TOKEN or ""
    except Exception:
        return os.getenv("BUFFER_API_TOKEN", "")


def _default_upload_media(source: str) -> str:
    if source.startswith("http://") or source.startswith("https://"):
        return source
    from shared.publish import r2_uploader

    return r2_uploader.upload(source)


def publish_run_via_buffer(plan: dict, *, api: BufferApi | None = None, upload_media=None) -> dict:
    """Queue one run (slideshow or video) to Buffer. Raises on failure."""
    from shared.post_format import PlatformPreset

    upload_media = upload_media or _default_upload_media
    platform_label = plan.get("platform") or "Instagram"
    preset = PlatformPreset.from_label(platform_label)
    if preset is None:
        raise ValueError(f"unknown platform {platform_label!r} on run {plan.get('run_id')}")
    media_type = plan.get("media_type", "slideshow")
    copy_lines = plan.get("copy_lines") or {}
    deep_link = plan.get("deep_link")

    if media_type == "video":
        source = plan.get("video_url") or plan.get("video_path")
        if not source:
            raise RuntimeError(f"video run {plan.get('run_id')} has no video_url/video_path")
        media_urls = [upload_media(source)]
        media_kind = "video"
        items = plan.get("items") or []
    else:
        frames = frames_to_send(plan.get("frames") or [], platform_label)
        if not frames:
            raise RuntimeError(f"slideshow run {plan.get('run_id')} has no frames to send")
        media_urls = []
        for frame in frames:
            source = frame.get("poster_url") or frame.get("backdrop_url")
            if not source:
                raise RuntimeError(f"run {plan.get('run_id')} frame {frame.get('index')} has no media")
            media_urls.append(upload_media(source))
        media_kind = "image"
        items = plan.get("items") or [
            {"title": f.get("title"), "release_year": f.get("release_year"),
             "vote_average": f.get("vote_average"), "media_type": f.get("media_type"),
             "genre_ids": f.get("genre_ids")}
            for f in frames if f.get("role") == "body"
        ]

    if api is None:
        token = _buffer_token()
        if not token:
            raise RuntimeError("Buffer API key missing — set BUFFER_API_TOKEN in .env")
        api = BufferApi(token)

    profiles = api.profiles()
    profile = buffer_profile_for(profiles, platform_label)
    if profile is None:
        services = ", ".join(p.get("service", "") for p in profiles) or "none"
        raise RuntimeError(
            f"run {plan.get('run_id')}: no Buffer {preset.label} channel connected (Buffer returned: {services})."
        )

    text = build_caption(platform_label, copy_lines, items, deep_link) or plan.get("caption", "")
    headline = _headline(copy_lines)
    if preset is PlatformPreset.PINTEREST:
        boards = api.pinterest_boards(profile["id"])
        if not boards:
            raise RuntimeError(
                f"run {plan.get('run_id')}: Pinterest channel has no board — create one in Buffer first."
            )
        meta = BufferPostMeta(pinterest_board_id=boards[0],
                              pinterest_title=headline[:100] if headline.strip() else None,
                              pinterest_url=deep_link or None)
    elif preset is PlatformPreset.TIKTOK:
        meta = BufferPostMeta(tiktok_title=headline[:100] if headline.strip() else None)
    elif preset is PlatformPreset.INSTAGRAM:
        meta = BufferPostMeta(instagram_post_type="post")
    else:
        meta = BufferPostMeta()

    result = api.schedule(profile["id"], text, media_urls,
                          scheduled_at_iso=plan.get("scheduled_at"), meta=meta,
                          media_kind=media_kind)
    if not result.get("success"):
        raise RuntimeError(
            f"run {plan.get('run_id')}: Buffer failed ({result.get('message') or result.get('code')})"
        )
    log.info("Buffer queued run %s -> %s @%s (post %s)",
             plan.get("run_id"), preset.label, profile.get("formatted_username"), result.get("id"))
    return {
        "buffer_post_id": result.get("id"),
        "buffer_status": result.get("status"),
        "platform": preset.label,
        "media_count": len(media_urls),
        "video_url": media_urls[0] if media_kind == "video" else None,
    }


if __name__ == "__main__":
    import argparse
    import json as _json
    import sys as _sys

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", help="Run plan JSON file")
    args = parser.parse_args()
    with open(args.plan) as fh:
        _plan = _json.load(fh)
    print(_json.dumps(publish_run_via_buffer(_plan), indent=2))
    _sys.exit(0)
