"""
music_selector.py — pick + mux the right music bed for a specific watchlist/list.

The old path mapped slug -> one hard-coded track (every anime_feed list got
anime.mp3, every horror_feed list got dark.mp3, ...). That ignores what is
actually on the list: a cozy anime list, a horror anime list and a shonen
action anime list are different content even though they share a niche slug.

This module builds a lightweight, deterministic content profile for the list:

  - niche context (slug + lookbook genre_prompt / preferred genres / moods)
  - watchlist name + description
  - every item's title + overview, matched against a transparent mood/genre
    keyword lexicon (anime, action, horror, thriller, romance, comedy, kids,
    sci-fi, cozy, etc.)
  - marker signals: picked welcome moods + vibe-liked genre ids

Then scores each track in assets/music/track_manifest.json on:
  - tag affinity (does this track fit these themes?)
  - energy fit (is the list intense/quiet vs the track's energy?)
  - valence fit (dark/tense vs bright/feel-good)
  - a small prior for the niche's legacy default track (stable for generic lists)
and picks the highest-scoring track, deterministically rotating only among
near-exact ties using a hash of this list's signature.

The result carries BPM + a sensible start offset + loudness-normalized mux
arguments, so the slideshow can:
  - hold each card on a musical beat grid (4-6 beats/card, ~1.8-2.5s)
  - skip dead intros (e.g. romance.mp3 starts 8s in)
  - normalize volume + fade in/out so quiet tracks (sci_fi.mp3) and loud tracks
    (anime.mp3) don't sit 13 dB apart.

CLI:
    python3 -m video.edit.music_selector --slug anime_feed
    python3 -m video.edit.music_selector --slug horror_feed --watchlist-id 47
    python3 -m video.edit.music_selector --slug anime_feed --watchlist-json wl.json
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import logging
import os
import re
import subprocess
from collections import defaultdict
from functools import lru_cache
from typing import Optional

from shared.capture_types import normalize_capture_type
from shared.moods import normalize_mood_ids

log = logging.getLogger(__name__)

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MUSIC_DIR = os.path.join(_REPO_ROOT, "assets", "music")
MANIFEST_PATH = os.path.join(MUSIC_DIR, "track_manifest.json")

# ---------------------------------------------------------------------------
# List-content keyword lexicon → track tag vocabulary.
# Keep these transparent and additive: a title/overview can match several tags.
# ---------------------------------------------------------------------------

_TAG_KEYWORDS: dict[str, tuple[str, ...]] = {
    "anime": (
        "anime", "shonen", "shounen", "manga", "ghibli", "isekai", "otaku",
        "waifu", "naruto", "demon slayer", "attack on titan", "jujutsu kaisen",
        "one piece", "dragon ball", "my hero academia", "chainsaw man",
        "tokyo ghoul", "fullmetal alchemist", "hunter x hunter", "bleach",
        "k-drama", "kdrama", "k drama", "studio ghibli",
    ),
    "animation": (
        "animation", "animated", "cartoon", "cartoons", "stop-motion",
        "stop motion", "puppet", "puppets", "claymation",
    ),
    "action": (
        "action", "fight", "fights", "fighting", "battle", "battles", "war",
        "warrior", "warriors", "samurai", "martial arts", "swordsman",
        "superhero", "superheroes", "marvel", "mcu", "avengers", "avenger",
        "comic book", "comic-book", "iron man", "captain america",
        "black panther", "spider-man", "spiderman", "wolverine", "deadpool",
        "x-men", "xmen", "hulk", "thor", "loki", "ant-man", "antman",
        "captain marvel", "guardians of the galaxy", "doctor strange",
        "thanos", "wakanda", "asgard", "explosion", "explosions", "combat",
        "military", "soldier", "soldiers", "assassin", "mission", "chase",
        "showdown", "duel", "duels",
    ),
    "adventure": (
        "adventure", "adventures", "quest", "journey", "pirate", "pirates",
        "treasure", "explorer", "expedition", "survival", "voyage", "odyssey",
    ),
    "fantasy": (
        "fantasy", "magic", "magical", "dragon", "dragons", "witch", "witches",
        "wizard", "wizards", "spell", "spells", "kingdom", "fairy", "fairy tale",
        "mythical", "mythology", "supernatural", "demon", "demons", "devil",
        "vampire", "vampires", "elf", "elves", "sorcerer", "enchant",
    ),
    "epic": (
        "epic", "legendary", "mythic", "grand", "saga", "destiny", "empire",
        "throne", "clash", "defiant", "epoch", "monumental",
        "infinity saga", "infinity war", "endgame", "thanos", "avengers",
    ),
    "heroic": (
        "hero", "heroes", "heroic", "chosen one", "savior", "protector",
        "knight", "knights", "champion", "legend",
    ),
    "energetic": (
        "energetic", "fast-paced", "fast paced", "intense", "adrenaline",
        "action-packed", "high-stakes", "high stakes", "explosive", "frantic",
        "relentless",
    ),
    "sci_fi": (
        "sci-fi", "sci fi", "scifi", "science fiction", "cyberpunk", "space",
        "spaceship", "alien", "aliens", "robot", "robots", "android",
        "androids", "futuristic", "time travel", "dystopian", "dystopia",
        "artificial intelligence", "mecha", "multiverse", "simulation",
        "virtual reality", "technology", "neon", "mars", "planet", "galaxy",
        "spacecraft", "hologram", "holograms", "cosmic", "infinity stones",
        "guardians of the galaxy", "asgard", "thanos",
    ),
    "futuristic": (
        "futuristic", "cyberpunk", "neon", "android", "androids", "robots",
        "spacecraft", "spaceship", "hologram", "holograms", "virtual reality",
        "metaverse", "cybernetic", "ai", "artificial intelligence",
    ),
    "space": (
        "space", "spaceship", "planet", "planets", "galaxy", "mars",
        "astronaut", "cosmos", "orbit", "spacecraft", "interstellar",
    ),
    "ambient": (
        "ambient", "meditative", "contemplative", "atmospheric", "dreamlike",
        "ethereal", "cerebral", "introspective", "quiet",
    ),
    "horror": (
        "horror", "scary", "scare", "ghost", "ghosts", "haunted", "possession",
        "possessed", "exorcism", "exorcist", "slasher", "monster", "monsters",
        "zombie", "zombies", "gore", "nightmare", "nightmares", "curse",
        "cursed", "occult", "terrifying", "gruesome", "body horror", "demonic",
        "satanic", "mutilation", "killer", "blood",
    ),
    "creepy": (
        "creepy", "eerie", "unsettling", "haunted", "sinister", "spooky",
        "macabre", "gothic", "chilling", "disturbing", "possession", "occult",
    ),
    "dark": (
        "dark", "grim", "brutal", "disturbing", "psychological", "sinister",
        "bleak", "nihilistic", "death", "violent", "violence", "revenge",
        "corruption", "evil", "trauma", "grief", "depressing", "hopeless",
        "suffering", "abuse", "tragic",
    ),
    "tense": (
        "tense", "suspense", "suspenseful", "danger", "dangerous", "trapped",
        "hunted", "race against time", "stakes", "threatening", "claustrophobic",
        "paranoia", "paranoid", "chase", "escape", "survival", "high-stakes",
    ),
    "thriller": (
        "thriller", "suspense", "suspenseful", "murder", "serial killer",
        "investigation", "detective", "crime", "conspiracy", "assassin",
        "assassination", "spy", "espionage", "heist", "kidnapping", "kidnap",
        "fbi", "cia", "noir", "mystery", "missing", "interrogation",
    ),
    "crime": (
        "crime", "criminal", "mafia", "gangster", "gangsters", "cartel",
        "police", "cop", "cops", "detective", "lawyer", "legal", "court",
        "prison", "heist", "murder", "serial killer", "investigation", "fbi",
        "cia", "true crime", "murderer", "robbery",
    ),
    "mystery": (
        "mystery", "mysteries", "secret", "secrets", "hidden", "puzzle",
        "puzzle-box", "clue", "clues", "riddle", "riddles", "unknown",
        "enigma", "detective", "investigation", "whodunit",
    ),
    "mysterious": (
        "mysterious", "enigmatic", "strange", "surreal", "unexplained",
        "secretive", "unknown", "weird", "cryptic",
    ),
    "noir": (
        "noir", "neo-noir", "neo noir", "gritty", "hardboiled", "femme fatale",
        "private eye", "femme-fatale",
    ),
    "romance": (
        "romance", "romantic", "love", "lover", "lovers", "dating", "date",
        "relationship", "relationships", "wedding", "weddings", "kiss", "kisses",
        "marriage", "soulmate", "crush", "crushes", "period romance", "regency",
        "slow burn", "valentine", "courtship", "rom-com", "romcom",
        "romantic comedy", "enemies to lovers", "friends to lovers",
    ),
    "warm": (
        "warm", "heartwarming", "heartfelt", "tender", "sweet", "gentle",
        "kindness", "compassion", "feel-good", "feelgood", "hopeful", "hope",
        "uplifting", "comforting",
    ),
    "emotional": (
        "emotional", "tearjerker", "tear-jerking", "moving", "touching",
        "poignant", "tragic", "tragedy", "heartbreaking", "heartbreak", "grief",
        "loss", "bittersweet", "melancholy", "melancholic", "sentimental",
        "emotional damage",
    ),
    "intimate": (
        "intimate", "personal", "tender", "quiet", "slow-burn", "slow burn",
        "character study", "low-key",
    ),
    "drama": (
        "drama", "dramatic", "family drama", "courtroom", "legal drama",
        "period drama", "prestige", "character study", "realistic",
        "emotional", "tragedy",
    ),
    "comedy": (
        "comedy", "comedies", "funny", "hilarious", "laugh", "laughs", "sitcom",
        "mockumentary", "parody", "spoof", "absurd", "absurdist", "witty",
        "banter", "rom-com", "romcom", "romantic comedy", "slapstick",
        "screwball", "humor", "humour",
    ),
    "playful": (
        "playful", "whimsical", "zany", "quirky", "silly", "mischievous",
        "lighthearted", "light-hearted", "fun", "colorful", "vibrant", "romp",
    ),
    "kids": (
        "kids", "kid", "children", "children's", "preschool", "toddler",
        "toddlers", "young viewers", "young audiences", "elementary",
        "peppa", "cocomelon", "bluey", "disney", "pixar", "dreamworks",
        "barney", "childhood",
    ),
    "family": (
        "family", "families", "parents", "parenting", "mother", "father",
        "daughter", "son", "sister", "brother", "sibling", "siblings",
        "friendship", "friends", "community", "generations", "grandparents",
        "together",
    ),
    "wholesome": (
        "wholesome", "heartwarming", "family-friendly", "family friendly",
        "feel-good", "feelgood", "kindness", "gentle", "cozy", "comfort",
        "innocent", "sweet", "uplifting",
    ),
    "innocent": (
        "innocent", "pure", "childlike", "gentle", "wholesome", "sweet",
        "playful",
    ),
    "cartoon": (
        "cartoon", "cartoons", "animated", "animation", "stop-motion",
        "stop motion", "puppet", "puppets",
    ),
    "bright": (
        "bright", "colorful", "vibrant", "sunny", "vivid", "cheerful",
        "joyful", "radiant", "pastel",
    ),
    "light": (
        "light", "lighthearted", "light-hearted", "easy", "easygoing",
        "breezy", "fun", "casual", "comfort", "palette cleanser",
    ),
    "upbeat": (
        "upbeat", "happy", "joyful", "cheerful", "fun", "exciting", "lively",
        "bouncy", "energetic", "positive", "optimistic", "exuberant",
        "feel-good",
    ),
    "happy": (
        "happy", "happiness", "joy", "joyful", "cheerful", "delight",
        "delightful", "smile",
    ),
    "fun": (
        "fun", "playful", "enjoyable", "entertaining", "silly", "whimsical",
        "party", "blast",
    ),
    "feelgood": (
        "feel-good", "feelgood", "uplifting", "heartwarming", "cheerful",
        "joyful", "comfort", "inspiring", "satisfying",
    ),
    "optimistic": (
        "optimistic", "hope", "hopeful", "uplifting", "positive", "bright",
        "inspiring", "triumph", "triumphant", "overcome",
    ),
    "cozy": (
        "cozy", "cosy", "comfort", "comforting", "slice of life",
        "slice-of-life", "slow living", "small town", "cafe", "café", "bakery",
        "cottage", "autumn", "winter", "healing", "peaceful", "relaxing",
        "warm", "together",
    ),
    "calm": (
        "calm", "peaceful", "quiet", "serene", "tranquil", "relaxing",
        "soothing", "gentle", "slow", "meditative", "contemplative",
        "atmospheric", "gentle",
    ),
    "soft": (
        "soft", "gentle", "tender", "delicate", "subtle", "quiet", "mellow",
        "soothing", "low-key",
    ),
    "music": (
        "music", "musical", "musicals", "musician", "musicians", "band",
        "bands", "singer", "singing", "song", "songs", "concert", "concerts",
        "dance", "dancing", "dancer", "broadway", "soundtrack", "melody",
        "rock", "pop star", "rapper", "composer", "opera",
    ),
}

_COMPILED_TAG_PATTERNS: dict[str, re.Pattern] = {}


def _compile_patterns():
    for tag, words in _TAG_KEYWORDS.items():
        alternatives = []
        for word in words:
            escaped = re.escape(word).replace(r"\ ", r"\s+").replace(r"\-", r"[-\s]?")
            alternatives.append(escaped)
        _COMPILED_TAG_PATTERNS[tag] = re.compile(
            r"(?<![A-Za-z0-9])(?:" + "|".join(alternatives) + r")(?![A-Za-z0-9])",
            re.IGNORECASE,
        )


_compile_patterns()

# Per-tag energy/valence priors used to derive a target for the list.
_TAG_ENERGY: dict[str, float] = {
    "energetic": 0.95, "action": 0.85, "anime": 0.80, "epic": 0.80,
    "heroic": 0.82, "thriller": 0.75, "tense": 0.78, "horror": 0.72,
    "creepy": 0.62, "dark": 0.45, "crime": 0.62, "noir": 0.55,
    "upbeat": 0.78, "happy": 0.70, "fun": 0.68, "playful": 0.62,
    "feelgood": 0.65, "optimistic": 0.68, "bright": 0.72, "light": 0.48,
    "kids": 0.52, "family": 0.48, "wholesome": 0.38, "innocent": 0.35,
    "cartoon": 0.55, "adventure": 0.72, "fantasy": 0.58, "comedy": 0.60,
    "drama": 0.50, "emotional": 0.45, "music": 0.58, "romance": 0.38,
    "warm": 0.35, "intimate": 0.22, "cozy": 0.18, "calm": 0.12,
    "soft": 0.20, "ambient": 0.22, "sci_fi": 0.38, "futuristic": 0.45,
    "space": 0.32, "technology": 0.42, "mystery": 0.50, "mysterious": 0.40,
    "animation": 0.55,
}

_TAG_VALENCE: dict[str, float] = {
    "upbeat": 0.90, "happy": 0.92, "fun": 0.82, "playful": 0.78,
    "feelgood": 0.85, "optimistic": 0.88, "bright": 0.82, "light": 0.68,
    "comedy": 0.72, "kids": 0.88, "family": 0.68, "wholesome": 0.78,
    "innocent": 0.88, "cartoon": 0.78, "music": 0.60, "romance": 0.62,
    "warm": 0.70, "emotional": 0.45, "intimate": 0.50, "drama": 0.42,
    "cozy": 0.70, "calm": 0.60, "soft": 0.58, "ambient": 0.50,
    "mystery": 0.38, "mysterious": 0.40, "sci_fi": 0.52,
    "futuristic": 0.50, "space": 0.45, "technology": 0.45,
    "adventure": 0.68, "fantasy": 0.62, "anime": 0.62, "action": 0.55,
    "heroic": 0.68, "epic": 0.55, "energetic": 0.68, "thriller": 0.32,
    "tense": 0.25, "horror": 0.25, "creepy": 0.25, "dark": 0.20,
    "crime": 0.35, "noir": 0.30, "animation": 0.62,
}

_MOOD_TAG_BIAS: dict[str, dict[str, float]] = {
    "laugh": {"comedy": 1.0, "playful": 0.8, "upbeat": 0.7, "happy": 0.5},
    "thrill": {"thriller": 1.0, "tense": 0.8, "mystery": 0.6, "dark": 0.4,
               "crime": 0.4},
    "cozy": {"cozy": 1.0, "warm": 0.7, "romance": 0.5, "soft": 0.6,
             "calm": 0.3},
    "mind": {"sci_fi": 1.0, "mystery": 0.6, "mysterious": 0.5,
             "futuristic": 0.4},
    "family": {"family": 1.0, "kids": 0.8, "wholesome": 0.7, "playful": 0.5},
    "asia": {"anime": 0.8, "animation": 0.5, "romance": 0.25, "action": 0.2,
             "drama": 0.2},
}

_GENRE_ID_TAGS: dict[int, dict[str, float]] = {
    12: {"adventure": 0.8},
    14: {"fantasy": 0.8},
    16: {"animation": 0.7},
    18: {"drama": 0.6},
    27: {"horror": 0.9},
    28: {"action": 0.8},
    35: {"comedy": 0.8},
    36: {"drama": 0.4, "epic": 0.3},
    37: {"action": 0.6, "adventure": 0.5},
    53: {"thriller": 0.9, "tense": 0.7},
    80: {"crime": 0.8, "thriller": 0.5},
    99: {"drama": 0.3},
    878: {"sci_fi": 0.9, "futuristic": 0.6},
    9648: {"mystery": 0.8, "thriller": 0.4},
    10402: {"music": 0.9},
    10749: {"romance": 0.9},
    10751: {"family": 0.9, "wholesome": 0.5},
    10752: {"action": 0.6, "epic": 0.5},
    10759: {"action": 0.8, "adventure": 0.8},
    10762: {"kids": 0.9, "family": 0.5},
    10765: {"sci_fi": 0.6, "fantasy": 0.6},
    10766: {"romance": 0.8, "drama": 0.4},
    10768: {"thriller": 0.8, "tense": 0.6},
    9001: {"anime": 0.9, "animation": 0.5},
    9002: {"romance": 0.5, "drama": 0.3},
    9003: {"romance": 0.5, "drama": 0.3},
    9004: {"romance": 0.5, "drama": 0.3},
}


# ---------------------------------------------------------------------------
# Manifest loading
# ---------------------------------------------------------------------------

def _fallback_track_entry(filename: str) -> dict:
    """Reasonable metadata for a new MP3 dropped in assets/music/ without a
    manifest row: derive tags from the filename and use neutral defaults."""
    stem = os.path.splitext(filename)[0].lower()
    tags: dict[str, float] = {}
    for tag in _TAG_KEYWORDS:
        if tag in stem or stem in tag:
            tags[tag] = 0.8
    if not tags:
        tags = {"music": 0.4}
    return {
        "title": stem.replace("_", " ").title(),
        "artist": "Unknown",
        "bpm": 100,
        "energy": 0.5,
        "valence": 0.5,
        "start_offset": 0.0,
        "tags": tags,
    }


@lru_cache(maxsize=4)
def _load_manifest_from(path: str) -> dict:
    data = {"target_lufs": -15.0, "tracks": {}}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                data.update(loaded)
        except Exception as exc:
            log.warning("Music manifest could not be read (%s): %s", path, exc)
    return data


def load_track_library(music_dir: Optional[str] = None,
                       manifest_path: Optional[str] = None) -> dict:
    """Return {filename: track_meta} for the MP3s present in the music dir."""
    directory = music_dir or MUSIC_DIR
    manifest = _load_manifest_from(manifest_path or MANIFEST_PATH)
    entries = manifest.get("tracks") or {}
    library: dict[str, dict] = {}
    if os.path.isdir(directory):
        for filename in sorted(os.listdir(directory)):
            if not filename.lower().endswith((".mp3", ".m4a", ".wav", ".aac", ".ogg")):
                continue
            path = os.path.join(directory, filename)
            if not os.path.isfile(path):
                continue
            meta = dict(entries.get(filename) or _fallback_track_entry(filename))
            meta["path"] = path
            meta["filename"] = filename
            meta["tags"] = {
                str(k): float(v) for k, v in (meta.get("tags") or {}).items()
                if isinstance(v, (int, float))
            }
            meta["bpm"] = float(meta.get("bpm") or 100)
            meta["energy"] = float(meta.get("energy", 0.5))
            meta["valence"] = float(meta.get("valence", 0.5))
            meta["start_offset"] = float(meta.get("start_offset") or 0.0)
            meta["legacy"] = bool(meta.get("legacy", False))
            library[filename] = meta
    return library


# ---------------------------------------------------------------------------
# List profile
# ---------------------------------------------------------------------------

def _add_text(raw: dict, text, weight: float):
    text = str(text or "")
    if not text.strip() or weight <= 0:
        return
    for tag, pattern in _COMPILED_TAG_PATTERNS.items():
        hits = len(pattern.findall(text))
        if hits:
            raw[tag] += weight * (1.0 + 0.25 * min(3, hits - 1))


def _add_tag_map(raw: dict, mapping: dict, weight: float):
    for tag, value in (mapping or {}).items():
        if value:
            raw[tag] += weight * float(value)


def _parse_int_list(value) -> list[int]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        parts = value
    else:
        parts = re.split(r"[,|\s]+", str(value))
    out = []
    for part in parts:
        try:
            out.append(int(str(part).strip()))
        except Exception:
            continue
    return out


def _split_marker_items(raw) -> list[dict]:
    """Parse pipe-separated marker audit strings into content items.

    Handles `Title [16,10749]` feed/explore audit entries and
    `Title:like` / `Title:skip` vibe decisions. Skips negative decisions.
    """
    items: list[dict] = []
    if not raw:
        return items
    for chunk in str(raw).split("|"):
        text = html.unescape(chunk.strip())
        if not text:
            continue
        genre_ids: list[int] = []
        match = re.match(r"^(.*?)\s*\[([0-9,\s]+)\]\s*$", text)
        if match:
            text = match.group(1).strip()
            genre_ids = _parse_int_list(match.group(2))
        decision = None
        if ":" in text:
            base, suffix = text.rsplit(":", 1)
            if suffix.strip().lower() in ("like", "skip", "dislike"):
                decision = suffix.strip().lower()
                text = base.strip()
        if not text or decision in ("skip", "dislike"):
            continue
        items.append({"title": text, "overview": "", "genre_ids": genre_ids})
    return items


def _marker_content_items(markers: Optional[dict]) -> list[dict]:
    """Titles actually shown in THIS captured video, when no watchlist items
    are supplied (Types 1/3/4/5 carry marker audits, not a watchlist object).

    Type 3 (silent explore-only) uses explore_titles first so its music matches
    the trailer deck shown on screen; Type 1 uses the poster feed; Type 5 uses
    the searched/hooked title.
    """
    if not isinstance(markers, dict):
        return []
    raw_type = markers.get("capture_type")
    capture_type = (
        normalize_capture_type(str(raw_type), "reaction_reveal")
        if raw_type else ""
    )
    # Prefer only the content actually shown on screen for this capture type;
    # mixing every audit key would drown Type 3's Explore deck in Type 1's
    # anime poster-feed titles (and vice versa).
    if capture_type == "silent_reveal":
        if markers.get("explore_titles"):
            pipe_keys = ("explore_titles",)
        else:
            pipe_keys = ("feed_titles", "vibe_decisions")
    elif capture_type == "search_save":
        pipe_keys = ("hook_title", "search_query", "hero_title",
                     "hook_query", "added_title")
        if not any(markers.get(k) for k in pipe_keys):
            pipe_keys = ("vibe_decisions", "feed_titles")
    elif capture_type == "shared_watchlist":
        pipe_keys = ("hero_title", "added_title", "search_query",
                     "vibe_decisions", "feed_titles")
    else:
        if markers.get("feed_titles"):
            pipe_keys = ("feed_titles",)
        else:
            pipe_keys = ("explore_titles", "vibe_decisions")
    items: list[dict] = []
    seen: set[str] = set()
    for key in pipe_keys:
        for item in _split_marker_items(markers.get(key)):
            norm = item["title"].lower().strip()
            if not norm or norm in seen:
                continue
            seen.add(norm)
            items.append(item)
    return items


def build_list_profile(slug: str, watchlist: Optional[dict] = None,
                       markers: Optional[dict] = None,
                       niche_config: Optional[dict] = None) -> dict:
    """Turn niche + watchlist + capture markers into a transparent profile.

    Returns {"tags": {tag: weight 0..1}, "energy": 0..1, "valence": 0..1,
             "signature": str, "top_tags": [...]}.
    """
    watchlist = watchlist if isinstance(watchlist, dict) else {}
    markers = markers if isinstance(markers, dict) else {}
    niche_config = niche_config if isinstance(niche_config, dict) else {}
    watch_items = [i for i in list(watchlist.get("items") or [])
                   if isinstance(i, dict)]
    marker_items = _marker_content_items(markers)
    # Watchlist items remain the primary list signal; captured marker audits
    # cover non-slideshow types so their music matches what is on screen.
    items: list[dict] = []
    seen_titles: set[str] = set()
    for item in watch_items:
        key = str(item.get("title") or "").strip().lower()
        if not key or key in seen_titles:
            continue
        seen_titles.add(key)
        items.append({**item, "_content_weight": 1.0})
    marker_weight = 0.8 if watch_items else 1.0
    for item in marker_items:
        key = item["title"].strip().lower()
        if not key or key in seen_titles:
            continue
        seen_titles.add(key)
        items.append({**item, "_content_weight": marker_weight})

    raw: dict[str, float] = defaultdict(float)

    # 1) Niche / lookbook prior (keeps generic/empty lists anchored).
    slug_text = str(slug or "").replace("_", " ")
    _add_text(raw, slug_text, 1.5)
    niche_genre_prompt = niche_config.get("genre_prompt")
    if niche_genre_prompt:
        _add_text(raw, niche_genre_prompt, 1.25)
    configured_moods = normalize_mood_ids(niche_config.get("moods"))
    configured_genres = _parse_int_list(niche_config.get("preferred_genre_ids"))

    # 2) The actual list content (main signal).
    _add_text(raw, watchlist.get("name"), 1.2)
    _add_text(raw, watchlist.get("description"), 0.9)
    for item in items:
        if not isinstance(item, dict):
            continue
        weight = float(item.get("_content_weight") or 1.0)
        _add_text(raw, item.get("title"), 1.0 * weight)
        # Overviews are long: one strong hit + small extra per repeated hit.
        _add_text(raw, item.get("overview"), 0.55 * weight)
        for gid in item.get("genre_ids") or []:
            _add_tag_map(raw, _GENRE_ID_TAGS.get(int(gid), {}), 0.18 * weight)

    # 3) Capture signals: picked welcome moods and liked genre ids.
    picked_moods = normalize_mood_ids(markers.get("welcome_moods")) or configured_moods
    for mood in picked_moods:
        _add_tag_map(raw, _MOOD_TAG_BIAS.get(mood, {}), 1.3)

    liked_genres = _parse_int_list(markers.get("vibe_liked_genres"))
    for gid in sorted(set(liked_genres)):
        _add_tag_map(raw, _GENRE_ID_TAGS.get(gid, {}), 0.55)
    for gid in sorted(set(configured_genres)):
        _add_tag_map(raw, _GENRE_ID_TAGS.get(gid, {}), 0.30)

    # Normalize to 0..1 relative to the dominant tag.
    if raw:
        top = max(raw.values())
        tags = {tag: round(min(1.0, score / top), 4)
                for tag, score in raw.items() if score >= top * 0.06}
    else:
        tags = {}

    def weighted_prior(table: dict) -> float:
        total = sum(tags.values())
        if total <= 0:
            return 0.5
        return sum(tags[t] * table.get(t, 0.5) for t in tags) / total

    energy = round(max(0.15, min(0.92, weighted_prior(_TAG_ENERGY))), 4)
    valence = round(max(0.10, min(0.94, weighted_prior(_TAG_VALENCE))), 4)

    sig_parts = [
        str(slug or ""),
        str(watchlist.get("name") or ""),
    ]
    if marker_items and not watch_items:
        sig_parts.append(str((markers or {}).get("capture_type") or ""))
    sig_parts.append(
        "|".join(str(i.get("title") or "") for i in items if isinstance(i, dict)))
    signature_src = "|".join(sig_parts)
    signature = hashlib.md5(signature_src.encode("utf-8")).hexdigest()

    top_tags = [t for t, _ in sorted(tags.items(), key=lambda kv: -kv[1])[:8]]
    return {
        "tags": tags,
        "energy": energy,
        "valence": valence,
        "signature": signature,
        "top_tags": top_tags,
        "picked_moods": picked_moods,
        "liked_genres": liked_genres,
    }


# ---------------------------------------------------------------------------
# Track scoring / selection
# ---------------------------------------------------------------------------

def _default_track_for_slug(slug: str) -> Optional[str]:
    try:
        from video.edit.niche_styler import get_style
        _preset, music_path, _hook = get_style(slug)
        return os.path.basename(music_path) if music_path else None
    except Exception:
        return None


def score_tracks(profile: dict, library: dict, *, slug: str = "",
                 default_track: Optional[str] = None) -> list[dict]:
    tags = profile.get("tags") or {}
    weight_sum = sum(tags.values()) or 1.0
    energy_target = float(profile.get("energy", 0.5))
    valence_target = float(profile.get("valence", 0.5))

    ranked = []
    for filename, track in library.items():
        track_tags = track.get("tags") or {}
        tag_fit = sum(weight * track_tags.get(tag, 0.0)
                      for tag, weight in tags.items()) / weight_sum
        energy_fit = 1.0 - min(1.0, abs(float(track.get("energy", 0.5)) - energy_target))
        valence_fit = 1.0 - min(1.0, abs(float(track.get("valence", 0.5)) - valence_target))
        prior = 0.045 if default_track and filename == default_track else 0.0
        # The original 9 Kevin MacLeod beds stay available (and are still used
        # by legacy get_style flows), but the newer curated Scott Buckley
        # tracks are higher production quality and should win when comparable.
        legacy_penalty = 0.14 if track.get("legacy") else 0.0
        score = (0.60 * tag_fit + 0.21 * energy_fit + 0.14 * valence_fit
                 + prior - legacy_penalty)

        matched_tags = sorted(
            ((tag, weight * track_tags.get(tag, 0.0))
             for tag, weight in tags.items() if track_tags.get(tag, 0.0) > 0),
            key=lambda kv: -kv[1],
        )[:5]
        ranked.append({
            "filename": filename,
            "score": round(score, 4),
            "breakdown": {
                "tags": round(tag_fit, 4),
                "energy": round(energy_fit, 4),
                "valence": round(valence_fit, 4),
                "prior": round(prior, 4),
                "legacy_penalty": round(legacy_penalty, 4),
            },
            "matched_tags": [t for t, _ in matched_tags],
            "_track": track,
        })
    ranked.sort(key=lambda r: (-r["score"], r["filename"]))
    return ranked


def select_music_for_list(slug: str, watchlist: Optional[dict] = None,
                          markers: Optional[dict] = None,
                          niche_config: Optional[dict] = None,
                          items: Optional[list] = None,
                          music_dir: Optional[str] = None,
                          manifest_path: Optional[str] = None) -> Optional[dict]:
    """Pick the best-fit track for this specific list.

    Returns None only when no audio tracks exist. Otherwise a dict with the
    track path/metadata, selected score, runner-up scores, BPM/start_offset,
    and a human-readable reason list for logs/debugging.
    """
    if items is not None:
        watchlist = dict(watchlist or {})
        watchlist["items"] = list(items)
    library = load_track_library(music_dir=music_dir, manifest_path=manifest_path)
    if not library:
        log.warning("music_selector: no audio tracks found in %s", music_dir or MUSIC_DIR)
        return None

    if niche_config is None and slug:
        try:
            from video.choreography.web_lookbook_loader import get_web_choreography
            chor = get_web_choreography(slug)
            niche_config = {
                "genre_prompt": getattr(chor, "genre_prompt", None),
                "moods": getattr(chor, "MOODS", None),
                "preferred_genre_ids": getattr(chor, "PREFERRED_GENRE_IDS", None),
            }
        except Exception:
            try:
                from video.choreography.lookbook_loader import get_choreography
                chor = get_choreography(slug)
                niche_config = {
                    "genre_prompt": getattr(chor, "genre_prompt", None),
                    "moods": getattr(chor, "MOODS", None),
                    "preferred_genre_ids": getattr(chor, "PREFERRED_GENRE_IDS", None),
                }
            except Exception:
                niche_config = {}

    profile = build_list_profile(slug, watchlist=watchlist, markers=markers,
                                 niche_config=niche_config)
    default_track = _default_track_for_slug(slug)
    ranked = score_tracks(profile, library, slug=slug, default_track=default_track)
    if not ranked:
        return None

    best = ranked[0]
    # Rotate among near-identical scores by a stable list hash so similar lists
    # don't all lock to one track, while re-renders of the same list are stable.
    tied = [r for r in ranked if best["score"] - r["score"] <= 0.004]
    if len(tied) > 1:
        digest = int(profile["signature"][:8], 16)
        chosen = tied[digest % len(tied)]
    else:
        chosen = best

    # Marker-derived (non-watchlist) edits (Types 1/3/4/5) often share the same
    # niche/mood priors, so the top track can be identical across consecutive
    # videos even when the captured content differs. Pick deterministically
    # from the top-fit shortlist using the capture signature so same-content
    # re-renders stay stable while different captures don't all reuse one bed.
    watch_items = list((watchlist or {}).get("items") or []) if isinstance(watchlist, dict) else []
    marker_content = bool(_marker_content_items(markers))
    if not watch_items and marker_content:
        shortlist = [
            r for r in ranked
            if not r["_track"].get("legacy")
            and best["score"] - r["score"] <= 0.07
        ]
        if len(shortlist) > 1:
            # Include capture timing so separate recordings of similar niche
            # lists rotate across shortlisted tracks; re-rendering the exact
            # same raw capture keeps its timestamps and picks the same bed.
            capture_token = str(
                markers.get("welcome_start")
                or markers.get("recording_start")
                or markers.get("hook_end")
                or ""
            )
            digest = int(hashlib.md5(
                f"{profile['signature']}|{markers.get('capture_type') or ''}|{capture_token}"
                .encode("utf-8")
            ).hexdigest()[:8], 16)
            chosen = shortlist[digest % len(shortlist)]

    track = chosen["_track"]
    reasons = []
    if profile["top_tags"]:
        reasons.append("list tags: " + ", ".join(profile["top_tags"][:5]))
    if chosen["matched_tags"]:
        reasons.append("track matches: " + ", ".join(chosen["matched_tags"][:4]))
    reasons.append(
        f"energy {track['energy']:.2f} vs list {profile['energy']:.2f}"
    )
    reasons.append(
        f"valence {track['valence']:.2f} vs list {profile['valence']:.2f}"
    )
    if default_track and chosen["filename"] == default_track:
        reasons.append("niche default")
    if chosen["filename"] != best["filename"]:
        reasons.append(f"shortlisted for variety (top fit {best['filename']})")

    others = [r for r in ranked if r["filename"] != chosen["filename"]]
    selection = {
        "path": track["path"],
        "filename": chosen["filename"],
        "title": track.get("title") or chosen["filename"],
        "artist": track.get("artist") or "",
        "score": chosen["score"],
        "runner_up": (
            {"filename": others[0]["filename"], "score": others[0]["score"]}
            if others else None
        ),
        "ranked": [
            {"filename": r["filename"], "score": r["score"],
             "breakdown": r["breakdown"]}
            for r in ranked[:5]
        ],
        "bpm": track.get("bpm") or 100.0,
        "energy": track.get("energy", 0.5),
        "valence": track.get("valence", 0.5),
        "legacy": bool(track.get("legacy", False)),
        "start_offset": track.get("start_offset", 0.0),
        "profile": {
            "top_tags": profile["top_tags"],
            "energy": profile["energy"],
            "valence": profile["valence"],
            "moods": profile["picked_moods"],
        },
        "reasons": reasons,
    }
    log.info(
        "Music selected for %s: %s (%.3f) — %s; runner-up=%s",
        slug or "list", selection["filename"], selection["score"],
        "; ".join(reasons),
        selection["runner_up"],
    )
    return selection


# ---------------------------------------------------------------------------
# Audio mux (normalized + faded + start offset)
# ---------------------------------------------------------------------------

def _probe_duration(path: str) -> Optional[float]:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path],
            capture_output=True, text=True, timeout=30,
        )
        if r.returncode == 0 and r.stdout.strip():
            return float(r.stdout.strip())
    except Exception:
        pass
    return None


def mux_music_track(video_path: str, out_path: str, selection: Optional[dict],
                    duration: Optional[float] = None,
                    target_lufs: float = -15.0) -> Optional[str]:
    """Mux the selected track under the video with loudness normalization,
    skip the track's dead intro, and fade in/out at the video edges.

    Returns out_path on success, None on missing input or ffmpeg failure.
    """
    if not selection or not selection.get("path"):
        return None
    track_path = selection["path"]
    if not os.path.exists(track_path) or not os.path.exists(video_path):
        return None
    total = duration if duration and duration > 0 else _probe_duration(video_path)
    start = max(0.0, float(selection.get("start_offset") or 0.0))

    def _run(music_filter: str) -> subprocess.CompletedProcess:
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-i", video_path,
            "-stream_loop", "-1",
        ]
        if start > 0:
            cmd += ["-ss", f"{start:.3f}"]
        cmd += [
            "-i", track_path,
            "-map", "0:v:0", "-map", "1:a:0",
            "-af", music_filter,
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
        ]
        if total:
            cmd += ["-t", f"{total:.3f}"]
        cmd += ["-movflags", "+faststart", out_path]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=300)

    fade_filters = []
    if total:
        fade_filters.append("afade=t=in:st=0:d=0.35")
        fade_filters.append(f"afade=t=out:st={max(0.0, total - 1.1):.3f}:d=1.1")
    primary = f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11"
    if fade_filters:
        primary += "," + ",".join(fade_filters)
    try:
        result = _run(primary)
        if result.returncode != 0:
            # Some short/odd sample-rate clips can make loudnorm unhappy —
            # retry with a simple gain cap + fades.
            log.debug("loudnorm mux failed for %s: %s", selection.get("filename"),
                      (result.stderr or "")[-300:])
            fallback = "volume=0.8,alimiter=limit=0.9"
            if fade_filters:
                fallback += "," + ",".join(fade_filters)
            result = _run(fallback)
        if result.returncode != 0:
            log.warning("story_card music mux failed (%s): %s",
                        selection.get("filename"), (result.stderr or "")[-300:])
            return None
        return out_path
    except Exception as exc:
        log.warning("story_card music mux error (%s): %s",
                    selection.get("filename"), exc)
        return None


# ---------------------------------------------------------------------------
# CLI diagnostics
# ---------------------------------------------------------------------------

def _cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--watchlist-id", type=int, default=None)
    parser.add_argument("--watchlist-json", default=None,
                        help="path to a JSON watchlist payload (name/description/items)")
    parser.add_argument("--markers", default=None,
                        help="path to a markers sidecar JSON")
    parser.add_argument("--json", action="store_true", help="print full selection JSON")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    watchlist = None
    if args.watchlist_id:
        from video.choreography.story_card_export import fetch_watchlist
        watchlist = fetch_watchlist(args.watchlist_id)
    elif args.watchlist_json:
        with open(args.watchlist_json, "r", encoding="utf-8") as fh:
            watchlist = json.load(fh)
    markers = None
    if args.markers:
        with open(args.markers, "r", encoding="utf-8") as fh:
            markers = json.load(fh)

    selection = select_music_for_list(args.slug, watchlist=watchlist, markers=markers)
    if not selection:
        print("No track selected (music library empty?)")
        return 1
    if args.json:
        print(json.dumps(selection, indent=2, ensure_ascii=False))
    else:
        print(f"Selected: {selection['filename']} — {selection['title']} "
              f"[{selection['score']:.3f}] bpm={selection['bpm']:g} "
              f"start={selection['start_offset']:g}s")
        print("Reasons:")
        for reason in selection["reasons"]:
            print(f"  - {reason}")
        print("Profile:", json.dumps(selection["profile"], ensure_ascii=False))
        print("Top candidates:")
        for row in selection["ranked"]:
            print(f"  {row['score']:.3f} {row['filename']} {row['breakdown']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
