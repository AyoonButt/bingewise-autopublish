"""
story_card_export.py — shared Type 2 ("output-first shareable artifact") helpers.

Both capture paths save story-card renders into the same per-niche folder the
Marketing Studio already uses:

    <MARKETING_STORY_CARDS_DIR>/<slug>/01_<variant>.png, 02_<variant>.png, ...

`engine.bridge.story_card_frames` reads that folder in filename order (first =
cover, optional `cta*` = CTA, rest = body), so a capture feeds straight into
`python3 -m engine --mode storycards` (slideshow Reel) with no manual sorting.

Also hosts the small backend helpers shared by the web and mobile
choreographies (API login, TMDB title resolution, atomic watchlist publish).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from config import MARKETING_STORY_CARDS_DIR, TMDB_API_KEY

log = logging.getLogger(__name__)

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")


# ----------------------------------------------------------------------
# Card export folder
# ----------------------------------------------------------------------

def cards_dir(slug: str) -> str:
    """Absolute export folder for one niche slug."""
    return os.path.abspath(os.path.join(MARKETING_STORY_CARDS_DIR, slug))


def reset_cards(slug: str) -> str:
    """Clear stale cards so a new capture run exports a clean, ordered set."""
    path = cards_dir(slug)
    if os.path.isdir(path):
        for name in os.listdir(path):
            if name.lower().endswith(IMAGE_EXTS):
                os.remove(os.path.join(path, name))
    os.makedirs(path, exist_ok=True)
    return path


def store_card(src_path: str, slug: str, index: int, variant: str) -> str:
    """Copy one rendered card into the slug folder as NN_<variant>.png.

    NN keeps filename order deterministic (cover first), while the variant
    name survives as the placeholder title in the slideshow plan.
    """
    out_dir = cards_dir(slug)
    os.makedirs(out_dir, exist_ok=True)
    safe_variant = "".join(c if c.isalnum() or c in "-_" else "_" for c in (variant or "card").lower())
    dest = os.path.join(out_dir, f"{index + 1:02d}_{safe_variant}{os.path.splitext(src_path)[1] or '.png'}")
    shutil.copyfile(src_path, dest)
    log.info("Story card exported: %s", dest)
    return dest


def store_cards_from_files(paths: list, slug: str) -> list:
    """Copy an ordered list of card files into the slug folder."""
    return [store_card(p, slug, i, os.path.splitext(os.path.basename(p))[0])
            for i, p in enumerate(paths)]


def _card_sort_key(filename: str):
    """Sort NN_variant.png numerically so 100_ still follows 99_."""
    import re
    stem = os.path.splitext(filename)[0]
    match = re.match(r"^(\d+)_", stem)
    return (0, int(match.group(1)), filename) if match else (1, 0, filename)


def exported_cards(slug: str) -> list:
    """Current card files for a slug, in slideshow order."""
    path = cards_dir(slug)
    if not os.path.isdir(path):
        return []
    names = sorted(
        (n for n in os.listdir(path) if n.lower().endswith(IMAGE_EXTS)),
        key=_card_sort_key,
    )
    return [os.path.join(path, n) for n in names]


def card_variant_name(path_or_name: str) -> str:
    """`02_body_01.png` -> `body_01`; legacy `cta_end.png` -> `cta_end`."""
    import re
    stem = os.path.splitext(os.path.basename(path_or_name))[0]
    match = re.match(r"^\d+_(.+)$", stem)
    return match.group(1) if match else stem


# ----------------------------------------------------------------------
# Seeded watchlist payload for the Marketing Studio-style Reels slideshow
# (one cover + body card per watchlist item + CTA).
# ----------------------------------------------------------------------

STORY_WATCHLIST_MARKER = "story_watchlist"


def _first(item: dict, *keys):
    for key in keys:
        if key in item and item.get(key) is not None:
            return item.get(key)
    return None


def normalize_watchlist_payload(data: dict, watchlist_id: int | None = None) -> dict:
    """Normalize GET /api/watchlists/{id} into the compact card-render input."""
    watchlist = data.get("watchlist") or data
    items = []
    for i, item in enumerate(data.get("items") or watchlist.get("items") or []):
        if not isinstance(item, dict):
            continue
        overview = str(_first(item, "overview") or "").strip()
        items.append({
            "title": str(_first(item, "title") or "").strip(),
            "poster_path": _first(item, "posterPath", "poster_path"),
            "backdrop_path": _first(item, "backdropPath", "backdrop_path"),
            "overview": overview[:420],
            "release_year": _first(item, "releaseYear", "release_year"),
            "media_type": _first(item, "mediaType", "media_type") or "",
            "rank": _first(item, "position", "rank") or (i + 1),
        })
    return {
        "id": _first(watchlist, "id") or watchlist_id,
        "name": str(_first(watchlist, "name") or "").strip(),
        "description": str(_first(watchlist, "description") or "").strip(),
        "accent": str(_first(watchlist, "coverColor", "cover_color", "accent") or "#7C3AED"),
        "items": items,
    }


def fetch_watchlist(watchlist_id: int, base_url: Optional[str] = None,
                    timeout: int = 20,
                    access_token: Optional[str] = None) -> Optional[dict]:
    """Fetch a seeded/existing watchlist from the backend for card rendering.

    Public lists work without auth. For private lists pass an access token
    (or set BINGEWISE_ACCESS_TOKEN) so the Authorization header is sent.
    """
    if not watchlist_id:
        return None
    base = (base_url or os.getenv("BINGEWISE_API_URL", "https://api-bingewise.com")).rstrip("/")
    token = access_token or os.getenv("BINGEWISE_ACCESS_TOKEN", "")
    headers = {"Accept": "application/json",
               "User-Agent": "BingeWiseAutopublish/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        f"{base}/api/watchlists/{watchlist_id}",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        log.warning("Story-card watchlist fetch failed for %s: %s", watchlist_id, exc)
        return None
    return normalize_watchlist_payload(data, watchlist_id)


def watchlist_marker_fields(watchlist: Optional[dict]) -> dict:
    """Serializable markers carrying the watchlist + items to the watcher."""
    if not watchlist:
        return {}
    if not isinstance(watchlist, dict):
        return {}
    normalized = normalize_watchlist_payload(watchlist, watchlist.get("id"))
    fields = {
        "story_watchlist_id": normalized.get("id"),
        "story_watchlist_name": normalized.get("name") or "",
        STORY_WATCHLIST_MARKER: json.dumps(normalized, ensure_ascii=False),
    }
    return fields


def watchlist_from_markers(markers: Optional[dict]) -> Optional[dict]:
    if not isinstance(markers, dict):
        return None
    raw = markers.get(STORY_WATCHLIST_MARKER)
    if isinstance(raw, dict):
        return normalize_watchlist_payload(raw, raw.get("id"))
    if isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return normalize_watchlist_payload(data, data.get("id"))
        except Exception:
            log.warning("Could not parse %s markers", STORY_WATCHLIST_MARKER)
    raw_items = markers.get("story_watchlist_items")
    if isinstance(raw_items, str) and raw_items.strip():
        try:
            raw_items = json.loads(raw_items)
        except Exception:
            raw_items = None
    if isinstance(raw_items, list) and raw_items:
        return normalize_watchlist_payload({
            "watchlist": {
                "id": markers.get("story_watchlist_id"),
                "name": markers.get("story_watchlist_name") or "",
                "description": markers.get("story_watchlist_description") or "",
                "coverColor": markers.get("story_watchlist_accent") or "#7C3AED",
            },
            "items": raw_items,
        })
    return None


def items_from_markers(markers: Optional[dict]) -> list:
    wl = watchlist_from_markers(markers)
    return list((wl or {}).get("items") or [])


# ----------------------------------------------------------------------
# Backend seeding (watchlist with real titles)
# ----------------------------------------------------------------------

def api_base() -> str:
    return os.getenv("BINGEWISE_API_URL", "https://api-bingewise.com").rstrip("/")


def api_login(base_url: str, username: str, password: str) -> Optional[str]:
    """POST /api/auth/login on the backend API; return accessToken or None."""
    body = json.dumps({"username": username, "password": password}).encode()
    req = urllib.request.Request(
        f"{base_url}/api/auth/login", data=body, method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
        return data.get("accessToken")
    except Exception as e:
        log.warning("Seed login failed: %s", e)
        return None


def tmdb_search_first(title: str) -> Optional[dict]:
    """First TMDB movie/tv hit for a title, shaped as a watchlist publish item."""
    if not TMDB_API_KEY:
        return None
    qs = urllib.parse.urlencode(
        {"api_key": TMDB_API_KEY, "query": title, "include_adult": "false"})
    req = urllib.request.Request(
        f"https://api.themoviedb.org/3/search/multi?{qs}",
        headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            results = json.loads(resp.read().decode()).get("results") or []
    except Exception as e:
        log.warning("TMDB search failed for %r: %s", title, e)
        return None
    for hit in results:
        media_type = hit.get("media_type")
        if media_type not in ("movie", "tv"):
            continue
        year_raw = (hit.get("release_date") or hit.get("first_air_date") or "")[:4]
        return {
            "tmdbId": hit.get("id"),
            "mediaType": media_type,
            "title": hit.get("title") or hit.get("name") or title,
            "posterPath": hit.get("poster_path"),
            "backdropPath": hit.get("backdrop_path"),
            "overview": hit.get("overview"),
            "releaseYear": int(year_raw) if year_raw.isdigit() else None,
        }
    return None


def seed_watchlist(username: str, password: str, genre_prompt: str,
                   titles: list, base_url: Optional[str] = None) -> Optional[int]:
    """Create a public watchlist with resolved titles via POST /api/watchlists/publish
    (same endpoint as the slideshow setup flow). Returns the watchlist id or None."""
    base = (base_url or api_base()).rstrip("/")
    titles = [t for t in (titles or []) if t]
    if not titles:
        log.warning("No titles to seed watchlist with")
        return None
    token = api_login(base, username, password)
    if not token:
        return None
    items = []
    for title in titles:
        hit = tmdb_search_first(title)
        if hit:
            hit["position"] = len(items) + 1
            items.append(hit)
    if len(items) < 3:
        log.warning("Only %d seed titles resolved on TMDB; skipping watchlist seed", len(items))
        return None
    payload = {
        "name": f"{genre_prompt} picks",
        "description": f"Seeded by capture choreography ({genre_prompt})",
        "coverColor": "#7C3AED",
        "isPublic": True,
        "items": items,
    }
    req = urllib.request.Request(
        f"{base}/api/watchlists/publish", data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode())
    except Exception as e:
        log.warning("Watchlist publish failed: %s", e)
        return None
    watchlist = data.get("watchlist") or {}
    log.info("Seeded watchlist %s (%s items)", watchlist.get("id"), data.get("addedItems"))
    return watchlist.get("id")
