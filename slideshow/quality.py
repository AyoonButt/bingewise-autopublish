"""
quality.py — port of Marketing Studio's PostQualityFilter.kt: pre-ingestion
classifier that decides whether a Lemmy post is worth parsing for titles
(community + proper nouns + list structure + media keywords vs non-media /
question / too-short negatives). Score >= 0.4 proceeds.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MIN_QUALITY_SCORE = 0.4

MEDIA_COMMUNITIES = {
    "moviesuggestions", "movies", "film", "horror", "truefilm", "best anime",
    "tv shows ranked", "sciencefiction", "scifi", "anime", "television", "cinema",
    "flicks", "movielist", "watched", "letterboxd", "moviediscussion", "filmclub",
    "tvseries", "movie recs",
}
MEDIA_KEYWORDS = {
    "movie", "movies", "film", "films", "show", "shows", "series", "anime", "manga",
    "horror", "thriller", "comedy", "drama", "sci-fi", "scifi", "documentary",
    "animated", "watchlist", "rewatch", "binge", "episode", "season", "director",
    "cinematography", "screenplay", "box office", "netflix", "hulu", "hbo",
    "disney", "prime video", "review", "rating", "trailer", "sequel", "prequel",
    "franchise", "trilogy", "quadrology",
}
NON_MEDIA_KEYWORDS = {
    "pirate", "piracy", "streaming site", "ad blocker", "healthcare", "budget",
    "government", "election", "political", "gunpla", "sword", "room decor",
    "decoration", "hot take", "vtuber", "stream on twitch", "birthday",
    "celebration", "commission", "nsfw", "diaper", "abdl", "fumo",
    "renaissance painting", "what would you be", "end of", "start of", "middle of",
    "beginning of", "opening of", "first part of", "last part of", "mid part of",
    "midpoint of", "finale of", "climax of", "halfway through", "first half of",
    "second half of",
}
_QUESTION_PATTERNS = [
    re.compile(r"^\s*(what|how|why|when|where|who|which|do you|does anyone|can someone|is there)\s", re.I),
    re.compile(r"\?\s*$"),
    re.compile(r"^(bs sleep|what's your|what is your|favorite|favourite|best part|worst part)", re.I),
]
_TRIM_PUNCTUATION = re.compile(r"[.,!?:;\"'()\[\]{}\-]+")
_NUMBERED_LINE = re.compile(r"^\s*\d{1,3}\s*[.)\]]+\s+\S+")
_BULLET_LINE = re.compile(r"^\s*[-*•▪◦·→>]\s+\S+")
_LIST_MARKER_PATTERNS = [
    re.compile(r"\btop\s+\d+", re.I), re.compile(r"\bbest\s+\d+", re.I),
    re.compile(r"\branked\b", re.I), re.compile(r"\bfavorite[s]?\b", re.I),
    re.compile(r"\bfavourite[s]?\b", re.I), re.compile(r"\bmust.?watch\b", re.I),
    re.compile(r"\bhidden\s+gem", re.I), re.compile(r"\bunderrated\b", re.I),
    re.compile(r"\b\d+\s+(movies?|films?|shows?|series|anime)\b", re.I),
]
_COMMON_WORDS = {
    "the", "and", "but", "for", "are", "was", "not", "you", "all", "can", "had",
    "her", "one", "our", "out", "day", "get", "has", "him", "his", "how", "its",
    "may", "new", "now", "old", "see", "way", "who", "did", "got", "let", "say",
    "she", "too", "use", "this", "that", "with", "have", "from", "they", "been",
    "said", "each", "make", "like", "just", "over", "such", "take", "than", "them",
    "some", "time", "very", "when", "come", "could", "think", "about", "into",
    "your", "will", "what", "there", "their", "would", "other", "which", "these",
    "first", "after", "being", "where", "those", "going", "still", "every", "since",
    "really", "should", "because", "through", "between",
}


@dataclass
class QualityResult:
    score: float
    passed: bool
    signals: list[str] = field(default_factory=list)


def _count_proper_nouns(text: str) -> int:
    if not text or not text.strip():
        return 0
    count = 0
    for word in text.split():
        if len(word) <= 1:
            continue
        clean = _TRIM_PUNCTUATION.sub("", word)
        if len(clean) > 1 and clean[0].isupper() and any(c.islower() for c in clean[1:]) \
                and clean.lower() not in _COMMON_WORDS:
            count += 1
    return count


def _has_list_structure(text: str) -> bool:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    numbered = sum(1 for ln in lines if _NUMBERED_LINE.match(ln))
    bullets = sum(1 for ln in lines if _BULLET_LINE.match(ln))
    return numbered >= 2 or bullets >= 2


def evaluate(title: str, body: str | None, community: str, score: int) -> QualityResult:
    text = " ".join(p for p in (title, body) if p).lower()
    community_lower = (community or "").lower().strip()
    quality = 0.0
    signals: list[str] = []

    if any(c in community_lower or c in community_lower for c in MEDIA_COMMUNITIES if c and (c in community_lower or community_lower in c)):
        quality += 0.3
        signals.append("community:media")

    proper = _count_proper_nouns(body or "")
    if proper >= 2:
        quality += 0.2
        signals.append(f"properNouns:{proper}")

    has_list = _has_list_structure(body or "")
    if has_list:
        quality += 0.3
        signals.append("listStructure")

    media_count = sum(1 for k in MEDIA_KEYWORDS if k in text)
    if media_count >= 1:
        quality += 0.1
        signals.append(f"mediaKeywords:{media_count}")

    if any(p.search(title.lower()) for p in _LIST_MARKER_PATTERNS):
        quality += 0.1
        signals.append("titleMarkers")

    non_media = sum(1 for k in NON_MEDIA_KEYWORDS if k in text)
    if non_media > 0:
        quality -= 0.3
        signals.append(f"nonMedia:{non_media}")

    if any(p.search(title) for p in _QUESTION_PATTERNS):
        quality -= 0.2
        signals.append("question")

    body_len = len(body) if body else 0
    if body_len < 10:
        quality -= 0.2
        signals.append(f"tooShort:{body_len}")
    if body_len < 50 and not has_list:
        quality -= 0.3
        signals.append("shortNoList")

    return QualityResult(score=max(0.0, min(1.0, quality)), passed=quality >= MIN_QUALITY_SCORE, signals=signals)
