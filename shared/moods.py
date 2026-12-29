"""
shared/moods.py — canonical welcome-screen mood picker catalog.

Mirrors the product implementations:
  - bingewise-web:   src/lib/moods.ts
  - mobile KMP app:  WelcomeMoods.kt

The welcome screen writes selected mood genres into the same preferred-genres
channel as the rest of onboarding (deduplicated across moods) and caps
selection at MAX_MOODS. Keep this catalog as the single Python source of truth
for lookbook config, web/mobile capture choreography, and capture audits.

Mood ids and labels must stay in sync with the two app definitions. Genre ids:
  laugh  -> Comedy (35)
  thrill -> Thriller (53), Mystery (9648)
  cozy   -> Romance (10749), Drama (18)
  mind   -> Science Fiction (878), Mystery (9648)
  family -> Family (10751), Animation (16)
  asia   -> Anime (9001), K-Drama (9002), C-Drama (9003), J-Drama (9004),
            Asian Cinema (9015)
"""

from __future__ import annotations

from typing import Iterable, Optional

MAX_MOODS = 3

# Ordered exactly as the app renders the tiles.
MOOD_CATALOG: dict[str, dict] = {
    "laugh": {"label": "Make me laugh", "genre_ids": [35]},
    "thrill": {"label": "Edge of my seat", "genre_ids": [53, 9648]},
    "cozy": {"label": "Something cozy", "genre_ids": [10749, 18]},
    "mind": {"label": "Mind-bending", "genre_ids": [878, 9648]},
    "family": {"label": "Family night", "genre_ids": [10751, 16]},
    "asia": {"label": "Anime & Asian drama", "genre_ids": [9001, 9002, 9003, 9004, 9015]},
}

MOOD_IDS: tuple[str, ...] = tuple(MOOD_CATALOG.keys())
MOOD_LABELS: dict[str, str] = {mid: spec["label"] for mid, spec in MOOD_CATALOG.items()}
LABEL_TO_MOOD_ID: dict[str, str] = {label.lower(): mid for mid, label in MOOD_LABELS.items()}

# Genre name -> mood id fallback for mobile lookbooks that only define
# genres_enable (the legacy lookbook schema).
GENRE_NAME_TO_MOOD: dict[str, str] = {
    "Comedy": "laugh",
    "Thriller": "thrill",
    "Mystery": "thrill",
    "Romance": "cozy",
    "Drama": "cozy",
    "Science Fiction": "mind",
    "Family": "family",
    "Animation": "family",
    "Anime": "asia",
    "K-Drama": "asia",
    "C-Drama": "asia",
    "J-Drama": "asia",
}


def normalize_mood_ids(values: Optional[Iterable]) -> list[str]:
    """Return valid, de-duplicated mood ids in declaration order, capped at MAX_MOODS.

    Accepts mood ids or their display labels (case-insensitive), plus a single
    comma-separated string (handy for markers/env values). Unknown values are
    ignored so a typo in a lookbook never breaks a capture.
    """
    if values is None:
        return []
    if isinstance(values, str):
        raw = [part.strip() for part in values.split(",")]
    else:
        raw = list(values)

    resolved: list[str] = []
    for item in raw:
        if item is None:
            continue
        text = str(item).strip()
        if not text:
            continue
        key = text.lower()
        mood_id = key if key in MOOD_CATALOG else LABEL_TO_MOOD_ID.get(key)
        if mood_id and mood_id not in resolved:
            resolved.append(mood_id)
    return resolved[:MAX_MOODS]


def mood_genre_ids(moods: Optional[Iterable]) -> list[int]:
    """Deduplicated genre ids for the selected moods (order preserved)."""
    ids: list[int] = []
    for mood_id in normalize_mood_ids(moods):
        for gid in MOOD_CATALOG[mood_id]["genre_ids"]:
            if gid not in ids:
                ids.append(gid)
    return ids


def mood_labels(moods: Optional[Iterable]) -> list[str]:
    return [MOOD_LABELS[mid] for mid in normalize_mood_ids(moods)]


def derive_moods_for_genres(genre_ids: Optional[Iterable] = None,
                            genre_names: Optional[Iterable] = None,
                            limit: int = MAX_MOODS) -> list[str]:
    """Best-effort mood derivation for legacy/niche configs.

    Scores each mood by overlap with explicit genre ids plus mapped genre names
    (from the mobile lookbook's `genres_enable`). Returns the highest-scoring
    moods in catalog order, capped at `limit`; empty when nothing overlaps.
    """
    ids = {int(g) for g in (genre_ids or []) if str(g).isdigit()}
    name_moods = {GENRE_NAME_TO_MOOD[name] for name in (genre_names or [])
                  if name in GENRE_NAME_TO_MOOD}
    scored: list[tuple[int, int, str]] = []
    for order, (mid, spec) in enumerate(MOOD_CATALOG.items()):
        score = sum(1 for g in spec["genre_ids"] if g in ids)
        if mid in name_moods:
            score += 2
        if score > 0:
            scored.append((score, order, mid))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [mid for _score, _order, mid in scored[:max(0, limit)]]
