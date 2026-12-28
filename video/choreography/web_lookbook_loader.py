"""
web_lookbook_loader.py — build WebChoreography classes from a web lookbook YAML.

Default file: lookbook.web.yaml (falls back to lookbook.yaml if it has web keys).

Web schema per niche (recommended):
  - id: 1
    slug: anime_feed
    genre_prompt: "Anime"
    language: en
    region: US
    content_language_preference: ANY
    content_rating: Teen
    streaming_services: ["Netflix", "Hulu"]
    additional_subscriptions: ["Crunchyroll"]
    stay_connected: false
    vibe_like_keywords: ["Demon Slayer", "Attack on Titan"]
    vibe_avoid_keywords: ["Peppa"]
    preferred_genre_ids: [16,28,12]
    anchor_tmdb_keys: ["tmdbId:movie|tv", ...]   # optional anchor-title similarity seeds
    moods: ["asia"]                              # welcome-screen mood tiles (max 3)
    search_terms: [{"query": "Demon Slayer", "action":"like"}]
    include_onboarding_payoff: true
    feed_scrolls: 8
    explore_scrolls: 8
"""

from __future__ import annotations

import os
import yaml

from functools import lru_cache

from shared.capture_types import normalize_capture_type
from shared.moods import derive_moods_for_genres, normalize_mood_ids
from video.choreography.web_base import WebChoreography

_REPO = os.path.dirname(os.path.dirname(__file__))
_DEFAULT_WEB = os.path.join(_REPO, "lookbook.web.yaml")
_DEFAULT_OLD = os.path.join(_REPO, "lookbook.yaml")


def _class_name(slug: str) -> str:
    return "Web" + "".join(part.capitalize() for part in slug.split("_")) + "Choreography"


def _coerce_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


def _make_class(niche: dict) -> type:
    slug = niche["slug"]
    prefs = niche.get("prefs", {}) or {}
    preferred_genre_ids = _coerce_list(
        niche.get("preferred_genre_ids") or niche.get("target_genre_ids"))
    # Welcome mood picks: explicit `moods` wins; otherwise derive from the
    # niche's preferred genres so older web lookbooks still pick relevant tiles.
    moods = normalize_mood_ids(niche.get("moods"))
    if not moods and niche.get("moods") is None:
        moods = derive_moods_for_genres(preferred_genre_ids)
    attrs = {
        "name": slug,
        "genre_prompt": niche.get("genre_prompt", slug.replace("_", " ").title()),
        "LANGUAGE": niche.get("language", prefs.get("language", "en")),
        "REGION": niche.get("region", prefs.get("region", "US")),
        "CONTENT_LANGUAGE_PREFERENCE": niche.get("content_language_preference", "ANY"),
        "CONTENT_RATING": niche.get("content_rating", prefs.get("content_rating", "All")),
        "STREAMING_SERVICES": _coerce_list(niche.get("streaming_services")) or [
            n for n, _ in (niche.get("streaming_services_pairs") or [])
        ] or ["Netflix"],
        "ADDITIONAL_SUBSCRIPTIONS": _coerce_list(niche.get("additional_subscriptions")),
        "STAY_CONNECTED": bool(niche.get("stay_connected", False)),
        "VIBE_LIKE_KEYWORDS": _coerce_list(niche.get("vibe_like_keywords")),
        "VIBE_AVOID_KEYWORDS": _coerce_list(niche.get("vibe_avoid_keywords")),
        "PREFERRED_GENRE_IDS": preferred_genre_ids,
        "AVOID_GENRE_IDS": _coerce_list(niche.get("avoid_genre_ids")),
        "ANCHOR_TMDB_KEYS": [str(k) for k in _coerce_list(niche.get("anchor_tmdb_keys"))],
        "MOODS": moods,
        "SEARCH_TERMS": _coerce_list(niche.get("search_terms")),
        "CAPTURE_TYPE": normalize_capture_type(
            niche.get("capture_type", "reaction_reveal"), "reaction_reveal"),
        "VIBE_STRICT_MIXED": bool(niche.get("vibe_strict_mixed", False)),
        "VIBE_REJECT_TO_EXPAND": bool(niche.get("vibe_reject_to_expand", False)),
        "VIBE_REJECT_OFFNICHE": bool(niche.get("vibe_reject_offniche", False)),
        "SEED_SEARCH_LIKES": bool(niche.get("seed_search_likes", False)),
        "INCLUDE_ONBOARDING_PAYOFF": bool(niche.get("include_onboarding_payoff", True)),
        "FEED_SCROLLS": int(niche.get("feed_scrolls", 8)),
        "EXPLORE_SCROLLS": int(niche.get("explore_scrolls", 8)),
    }
    # fallback seeding from search terms
    if not attrs["VIBE_LIKE_KEYWORDS"] and attrs["SEARCH_TERMS"]:
        attrs["VIBE_LIKE_KEYWORDS"] = [t.get("query") for t in attrs["SEARCH_TERMS"] if isinstance(t, dict) and t.get("query")]
    return type(_class_name(slug), (WebChoreography,), attrs)


@lru_cache(maxsize=1)
def _load() -> tuple[dict[str, type], dict[int, type]]:
    path = _DEFAULT_WEB if os.path.exists(_DEFAULT_WEB) else _DEFAULT_OLD
    with open(path, "r") as f:
        data = yaml.safe_load(f) or {}
    by_slug: dict[str, type] = {}
    by_id: dict[int, type] = {}
    for niche in data.get("niches", []):
        cls = _make_class(niche)
        by_slug[niche["slug"]] = cls
        try:
            by_id[int(niche["id"])] = cls
        except Exception:
            pass
    return by_slug, by_id


def get_web_choreography_class(slug_or_id) -> type:
    """Class (not instance) for a lookbook niche.

    Used by thin legacy aliases (e.g. web_anime_feed) so they inherit the
    lookbook config instead of duplicating it and drifting.
    """
    by_slug, by_id = _load()
    if isinstance(slug_or_id, int):
        cls = by_id.get(slug_or_id)
        if not cls:
            raise KeyError(f"No web lookbook niche with id={slug_or_id}")
    else:
        # CLI names carry a _web suffix (anime_feed_web) that lookbook slugs don't.
        key = slug_or_id[:-4] if isinstance(slug_or_id, str) and slug_or_id.endswith("_web") else slug_or_id
        cls = by_slug.get(key) or by_slug.get(slug_or_id)
        if not cls:
            raise KeyError(f"No web lookbook niche with slug='{slug_or_id}'")
    return cls


def get_web_choreography(slug_or_id) -> WebChoreography:
    return get_web_choreography_class(slug_or_id)()


def all_web_choreographies() -> list[WebChoreography]:
    _, by_id = _load()
    return [by_id[k]() for k in sorted(by_id.keys())]
