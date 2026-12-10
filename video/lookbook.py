"""
lookbook.py — load and query the production lookbook.

Usage:
    from lookbook import get_niche, all_niches

    niche = get_niche("anime_feed")     # by slug
    niche = get_niche(24)               # by id
    niches = all_niches()               # all 50 entries
    niches = all_niches(cluster="Anime")
"""

import os
import yaml

_LOOKBOOK_PATH = os.path.join(os.path.dirname(__file__), "lookbook.yaml")
_data = None


def _load():
    global _data
    if _data is None:
        with open(_LOOKBOOK_PATH, "r") as f:
            _data = yaml.safe_load(f)
    return _data


def all_niches(cluster: str = None) -> list:
    """Return all niche dicts, optionally filtered by cluster name."""
    niches = _load()["niches"]
    if cluster:
        niches = [n for n in niches if n.get("cluster") == cluster]
    return niches


def get_niche(key) -> dict:
    """
    Look up a niche by slug (str) or id (int).
    Raises KeyError if not found.
    """
    for niche in all_niches():
        if isinstance(key, int) and niche["id"] == key:
            return niche
        if isinstance(key, str) and niche["slug"] == key:
            return niche
    raise KeyError(f"No niche found for key: {key!r}")
