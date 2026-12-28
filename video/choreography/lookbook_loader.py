"""
lookbook_loader.py — builds Choreography subclasses dynamically from lookbook.yaml.

Usage:
    from video.choreography.lookbook_loader import get_choreography, all_choreographies

    chor = get_choreography("neon_cyberpunk")   # by slug
    chor = get_choreography(1)                  # by id
    all  = all_choreographies()                 # list of all 50, sorted by id
"""

import os

import yaml

from shared.moods import derive_moods_for_genres, normalize_mood_ids
from video.choreography.base import Choreography

_LOOKBOOK_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "lookbook.yaml")

# All genres available in GenrePreferencesScreen (hardcoded in app):
_VALID_GENRES = {
    "Action", "Adventure", "Animation", "Comedy", "Crime", "Documentary",
    "Drama", "Family", "Fantasy", "History", "Horror", "Music", "Mystery",
    "Romance", "Science Fiction", "TV Movie", "Thriller", "War", "Western",
}


def _class_name(slug: str) -> str:
    return "".join(part.capitalize() for part in slug.split("_")) + "Choreography"


def _make_class(niche: dict) -> type:
    prefs    = niche.get("prefs", {})
    settings = niche.get("settings", {})
    slug     = niche["slug"]

    genres_enable  = [g for g in settings.get("genres_enable", []) if g in _VALID_GENRES]
    genres_disable = [g for g in settings.get("genres_avoid",  []) if g in _VALID_GENRES]

    target_genre_ids = set(niche.get("target_genre_ids", []))
    # Welcome-screen mood tiles. Explicit `moods` wins; otherwise derive from
    # the niche's genres so legacy lookbooks still select relevant welcome tiles.
    moods = normalize_mood_ids(niche.get("moods"))
    if not moods and niche.get("moods") is None:
        moods = derive_moods_for_genres(
            genre_ids=target_genre_ids, genre_names=genres_enable)

    search_terms = [
        {"query": st["query"], "view": st["view"]}
        for st in niche.get("search_terms", [])
    ]

    attrs = {
        "name":             slug,
        "genre_prompt":     niche["genre_prompt"],
        "TARGET_GENRE_IDS": target_genre_ids,
        "MOODS":            moods,
        "GENRES_TO_ENABLE":  genres_enable,
        "GENRES_TO_DISABLE": genres_disable,
        "SEARCH_TERMS":      search_terms,
        # BasicPreferences duration dropdowns
        "MIN_MOVIE_DURATION": prefs.get("min_movie",  "Any length"),
        "MAX_MOVIE_DURATION": prefs.get("max_movie",  "Any length"),
        "MIN_TV_DURATION":    prefs.get("min_tv",     "Any length"),
        "MAX_TV_DURATION":    prefs.get("max_tv",     "Any length"),
        # BasicPreferences date range dropdowns
        "OLDEST_DATE":  prefs.get("oldest_date", "Any Date"),
        "RECENT_DATE":  prefs.get("recent_date", "Any Date"),
        # ContentRating screen
        "CONTENT_RATING": prefs.get("content_rating", "All"),
        # StreamingServices — extra services added via the "Add Other Services" search field
        "ADDITIONAL_SUBSCRIPTIONS": niche.get("additional_subscriptions", []),
    }

    return type(_class_name(slug), (Choreography,), attrs)


def _load() -> tuple:
    """Parse lookbook.yaml and return (by_slug, by_id) dicts of Choreography classes."""
    with open(_LOOKBOOK_PATH, "r") as f:
        data = yaml.safe_load(f)

    by_slug: dict[str, type] = {}
    by_id:   dict[int, type] = {}

    for niche in data.get("niches", []):
        cls             = _make_class(niche)
        by_slug[niche["slug"]] = cls
        by_id[int(niche["id"])]  = cls

    return by_slug, by_id


def get_choreography(slug_or_id) -> Choreography:
    """Return an instantiated Choreography for a slug string or integer id."""
    by_slug, by_id = _load()

    if isinstance(slug_or_id, int):
        cls = by_id.get(slug_or_id)
        if cls is None:
            raise KeyError(f"No lookbook niche with id={slug_or_id}")
    else:
        cls = by_slug.get(slug_or_id)
        if cls is None:
            raise KeyError(f"No lookbook niche with slug='{slug_or_id}'")

    return cls()


def all_choreographies() -> list:
    """Return an instantiated Choreography for every niche, sorted by id."""
    _, by_id = _load()
    return [by_id[k]() for k in sorted(by_id.keys())]
