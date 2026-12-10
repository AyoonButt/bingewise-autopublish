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
    search_terms: [{"query": "Demon Slayer", "action":"like"}]
    include_onboarding_payoff: true
    feed_scrolls: 8
    explore_scrolls: 8
"""

from __future__ import annotations

import os
import yaml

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
        "PREFERRED_GENRE_IDS": _coerce_list(niche.get("preferred_genre_ids") or niche.get("target_genre_ids")),
        "SEARCH_TERMS": _coerce_list(niche.get("search_terms")),
        "INCLUDE_ONBOARDING_PAYOFF": bool(niche.get("include_onboarding_payoff", True)),
        "FEED_SCROLLS": int(niche.get("feed_scrolls", 8)),
        "EXPLORE_SCROLLS": int(niche.get("explore_scrolls", 8)),
    }
    # fallback seeding from search terms
    if not attrs["VIBE_LIKE_KEYWORDS"] and attrs["SEARCH_TERMS"]:
        attrs["VIBE_LIKE_KEYWORDS"] = [t.get("query") for t in attrs["SEARCH_TERMS"] if isinstance(t, dict) and t.get("query")]
    return type(_class_name(slug), (WebChoreography,), attrs)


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


def get_web_choreography(slug_or_id) -> WebChoreography:
    by_slug, by_id = _load()
    if isinstance(slug_or_id, int):
        cls = by_id.get(slug_or_id)
        if not cls:
            raise KeyError(f"No web lookbook niche with id={slug_or_id}")
    else:
        cls = by_slug.get(slug_or_id)
        if not cls:
            raise KeyError(f"No web lookbook niche with slug='{slug_or_id}'")
    return cls()


def all_web_choreographies() -> list[WebChoreography]:
    _, by_id = _load()
    return [by_id[k]() for k in sorted(by_id.keys())]
