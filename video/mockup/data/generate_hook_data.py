"""
generate_hook_data.py — builds mockup/data/<slug>.json for every lookbook niche.

Each file is the poster list the "generic bad feed" mockup page renders for that
niche — mostly popular titles in genres the niche's own onboarding config
*avoids* (settings.genres_avoid), with a small shuffled-in fraction from its
*enabled* genres (settings.genres_enable) so the feed isn't unrealistically
100% wrong — it reads as "sort of gets it, but mostly doesn't," which is the
more relatable version of the pain point.

Run once when a niche is added or its genres_avoid/genres_enable lists
change — not part of the per-video capture flow. Requires TMDB_API_KEY in .env.

Usage:
    python mockup/data/generate_hook_data.py                  # all niches
    python mockup/data/generate_hook_data.py --niche giallo_grindhouse
"""

import argparse
import json
import logging
import os
import random
import sys

import requests
import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))
from config import TMDB_API_KEY

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

DATA_DIR = os.path.dirname(__file__)
LOOKBOOK_PATH = os.path.join(os.path.dirname(os.path.dirname(DATA_DIR)), "lookbook.yaml")

TMDB_DISCOVER_URL = "https://api.themoviedb.org/3/discover/movie"

# Standard TMDB movie genre ids — matches the fixed genre chip list in
# video/choreography/lookbook_loader.py's _VALID_GENRES.
GENRE_NAME_TO_ID = {
    "Action": 28, "Adventure": 12, "Animation": 16, "Comedy": 35, "Crime": 80,
    "Documentary": 99, "Drama": 18, "Family": 10751, "Fantasy": 14,
    "History": 36, "Horror": 27, "Music": 10402, "Mystery": 9648,
    "Romance": 10749, "Science Fiction": 878, "TV Movie": 10770,
    "Thriller": 53, "War": 10752, "Western": 37,
}

TITLES_PER_NICHE = 18

# A feed that's 100% wrong-genre reads as unrealistic and undersells the pain
# point. Mixing in a handful of on-niche titles — scattered, not clustered —
# reads as "it sort of gets it, but mostly doesn't," which is the more
# relatable version of algorithm frustration.
ON_NICHE_FRACTION = 0.2


def fetch_titles_for_genres(genre_names: list, count: int) -> list:
    """Popular movies matching any of the given genre names, as [{title, poster_path}]."""
    genre_ids = [str(GENRE_NAME_TO_ID[g]) for g in genre_names if g in GENRE_NAME_TO_ID]
    if not genre_ids:
        return []

    resp = requests.get(TMDB_DISCOVER_URL, params={
        "api_key": TMDB_API_KEY,
        "with_genres": "|".join(genre_ids),  # OR — any of these genres
        "sort_by": "popularity.desc",
        "include_adult": "false",
    }, timeout=15)
    resp.raise_for_status()

    results = resp.json().get("results", [])
    return [
        {"title": r["title"], "poster_path": r["poster_path"]}
        for r in results[:count]
        if r.get("poster_path")
    ]


def generate_for_niche(niche: dict):
    slug = niche["slug"]
    avoid_genres = niche.get("settings", {}).get("genres_avoid", [])
    enable_genres = niche.get("settings", {}).get("genres_enable", [])

    if not avoid_genres:
        log.warning("skipping %s — no genres_avoid configured", slug)
        return

    on_niche_count = round(TITLES_PER_NICHE * ON_NICHE_FRACTION) if enable_genres else 0
    off_niche_count = TITLES_PER_NICHE - on_niche_count

    titles = fetch_titles_for_genres(avoid_genres, off_niche_count)
    if enable_genres:
        titles += fetch_titles_for_genres(enable_genres, on_niche_count)
    random.shuffle(titles)  # scatter the on-niche titles rather than clustering them

    if not titles:
        log.warning("skipping %s — TMDB returned no results for genres %s", slug, avoid_genres)
        return

    out_path = os.path.join(DATA_DIR, f"{slug}.json")
    with open(out_path, "w") as f:
        json.dump(titles, f, indent=2)
    log.info("wrote %s (%d titles, avoid genres: %s)", out_path, len(titles), avoid_genres)


def main():
    if not TMDB_API_KEY:
        log.error("TMDB_API_KEY is not set in .env")
        sys.exit(1)

    parser = argparse.ArgumentParser(description="Generate per-niche hook mockup data")
    parser.add_argument("--niche", help="Only generate for this slug (default: all)")
    args = parser.parse_args()

    with open(LOOKBOOK_PATH, "r") as f:
        niches = yaml.safe_load(f).get("niches", [])

    if args.niche:
        niches = [n for n in niches if n["slug"] == args.niche]
        if not niches:
            log.error("no niche with slug '%s' in lookbook.yaml", args.niche)
            sys.exit(1)

    for niche in niches:
        generate_for_niche(niche)


if __name__ == "__main__":
    main()
