"""
bluesky_parser.py — port of Marketing Studio's BlueskyListParser
(MediaListParser.kt): conversational Bluesky posts are parsed via quoted /
year / comma extraction when structured lists are absent, recommendation
requests are rejected as sources, and anchored thread replies are harvested
(direct replies only, score-weighted) — mirroring the Lemmy anchored flow.

All shared title hygiene delegates to slideshow.lemmy_parser (the Kotlin
delegate), so there is exactly one implementation of clean_title etc.
"""

from __future__ import annotations

import math
import re

from . import lemmy_parser as lp
from shared.models import AnchoredSuggestion, BluThreadView, ParsedPick

_NUMBERED = re.compile(r"^\s*\d{1,3}\s*[.)]\s+.*")
_BULLET = re.compile(r"^\s*[-*•▪◦·→>]\s+.*")
_REQUEST = re.compile(r"\b(i need|need|looking for|give me|recommend(?:ation|ations)?|what should i watch)\b", re.I)
_METADATA = re.compile(r"\b(recommend(?:ation|ations)?|give me|looking for|what should i watch|movie recommendations?)\b", re.I)
_DESCRIPTION = re.compile(
    r"\b(shot in|set in|based on|authorized|directed by|starring|from each|release in|released in|"
    r"animation studio|sequel to|prequel to|episode|season|biennial|documentary about|true story|"
    r"available on|on hulu|on netflix|on disney)\b", re.I)
_QUOTED_TITLE = re.compile(r"[\"“'‘]([^\"”'’]{2,80})[\"”'’]")
_YEAR_TITLE = re.compile(r"([A-Z][^()]{2,60})\s*\((\d{4})\)")
_QUESTION_ANSWER = re.compile(r"(?:best|favorite|fav|worst)\s+\w+\s+(?:movie|film|show|series)\?\s*['\"]?([^'\"\n\r?]{2,60})['\"]?", re.I)
_STANDALONE_NUMBERED = re.compile(r"^\s*#?\d{1,3}\s*[.)]?\s+")
_BULLET_TITLE = re.compile(r"^\s*[-*•▪◦·→>]\s+['\"]?([^'\"\n]{2,80})['\"]?\s*$")
_NUMBERED_TITLE = re.compile(r"^\s*#?(\d{1,3})\s*[.)]?\s+['\"]?([^'\"\n]{2,80})['\"]?\s*$")

_NON_TITLE = [
    "superhero movies", "marvel movies", "dc movies", "action movies", "horror movies",
    "comedy movies", "anime movies", "animated movies", "what to watch",
    "movie recommendations", "film recommendations", "end of", "start of", "middle of",
    "beginning of", "opening of", "first part of", "last part of", "mid part of",
    "midpoint of", "finale of", "climax of", "halfway through", "top ", "bottom of",
    "first half of", "second half of", "part one", "part two", "part 1", "part 2",
    "act one", "act two", "act 1", "act 2",
]
_CONVERSATIONAL = [
    "i think", "i feel", "i love", "i hate", "i just", "i was", "i am", "you should",
    "you need", "you have", "do you", "does anyone", "can someone", "has anyone",
    "is there", "are there", "the fact", "the thing", "the best", "the worst",
    "this is", "that is", "it is", "there is", "there are", "just watched", "just saw",
    "just finished", "finally watched",
]
_REPLY_CONVERSATIONAL = _CONVERSATIONAL + [
    "i remember", "i re-watch", "still way", "weird considering", "loved this",
    "hated this", "great film", "great movie", "the author", "audiences just",
    "maybe time", "also really", "i miss", "curious-", "congrats", "congratulations",
    "sorry,", "sorry ", "correction:", "reportedly,", "personally,", "personally ",
    "honestly,", "honestly ", "weirdly,", "weirdly ", "apparently,", "apparently ",
    "via @", "imo", "imho", "fwiw", "btw", "fyi", "still love", "still watch",
    "still enjoy", "still think", "he could", "she could", "they could", "we could",
    "i'm really", "i'm so", "i'm not", "i'm just", "you had me", "you must",
    "you don't", "not gonna", "not counting", "made a", "made my", "sound like",
    "sounds like", "looks like", "feels like", "ranked by", "ranked my", "ranked our",
]
_PRONOUNS = [" i ", " my ", " me ", " we ", " our ", " you ", " your ", " he ", " she ", " it ", " they ", " them ", " him ", " her "]
_VERBS = [" think ", " feel ", " love ", " hate ", " watch ", " watched ", " remember ",
          " re-watch ", " considering ", " happened ", " released ", " better ", " worse ", " interesting "]


def _is_metadata(title: str) -> bool:
    return bool(_METADATA.search(title) or _DESCRIPTION.search(title))


def _hint_media(title: str) -> str | None:
    t = f" {title} ".lower()
    if any(h in t for h in (" tv", " series", " season", " show", " anime")):
        return "tv"
    if any(h in t for h in (" movie", " film")):
        return "movie"
    return None


def _has_list_structure(text: str) -> bool:
    return any(_NUMBERED.match(ln.strip()) or _BULLET.match(ln.strip()) for ln in text.splitlines())


def _is_recommendation_request(text: str) -> bool:
    return bool(_REQUEST.search(text)) and not _has_list_structure(text)


def is_conversational_reply(raw: str, cleaned: str) -> bool:
    lower = raw.lower().strip()
    if len(cleaned) > 80:
        return True
    if any(lower.startswith(m) or m in lower for m in _REPLY_CONVERSATIONAL):
        return True
    padded = f" {lower} "
    if any(p in padded for p in _PRONOUNS) and any(v in padded for v in _VERBS):
        return True
    trimmed_end = lp._strip_emoji(raw.rstrip()).rstrip()
    if trimmed_end.endswith(("!", "?")):
        return True
    words = [w for w in re.split(r"\s+", raw) if w]
    if len(words) >= 4:
        lowercase_words = sum(1 for w in words if w[:1].islower() and len(w) > 2)
        if lowercase_words > len(words) * 0.6:
            return True
    return False


def _looks_like_conversational(text: str) -> bool:
    lower = text.lower()
    return any(lower.startswith(m) for m in _CONVERSATIONAL) or lower.startswith(
        ("the best", "the worst", "the fact", "the thing", "i think", "i feel", "i love"))


def _extract_comma_separated(line: str) -> list[str]:
    after_colon = line.split(":", 1)[1].strip() if ":" in line else line.strip()
    cleaned = []
    for item in after_colon.split(","):
        item = item.strip()
        for prefix in ("and ", "And ", "AND ", "or ", "Or "):
            if item.startswith(prefix):
                item = item[len(prefix):]
                break
        item = item.rstrip(".!?;:").strip()
        if item:
            cleaned.append(item)
    return [
        item for item in cleaned
        if 2 <= len(item) <= 60 and item[:1].isupper()
        and not _looks_like_conversational(item) and not _is_metadata(item)
    ]


def _looks_like_title_mention(line: str) -> bool:
    lower = line.lower()
    if lower.startswith(("http", "@", "#")):
        return False
    if any(tok in lower for tok in _NON_TITLE):
        return False
    if not any(c.isupper() for c in line):
        return False
    return not any(lower.startswith(m) for m in _CONVERSATIONAL)


def extract_conversational_picks(text: str) -> list[ParsedPick]:
    picks: list[ParsedPick] = []
    seen: set[str] = set()

    def _add(title: str, raw_text: str, confidence: float, media_type: str | None):
        key = title.lower()
        if key not in seen:
            seen.add(key)
            picks.append(ParsedPick(len(picks) + 1, raw_text, title, media_type, confidence))

    for match in _QUOTED_TITLE.finditer(text):
        title = match.group(1).strip()
        if 2 <= len(title) <= 80 and not _is_metadata(title) and not lp.is_blacklisted(title):
            _add(title, match.group(0), 0.7, _hint_media(lp.clean_title(title) or title))
    for match in _YEAR_TITLE.finditer(text):
        title = match.group(1).strip()
        if 2 <= len(title) <= 80 and not _is_metadata(title) and not lp.is_blacklisted(title):
            _add(title, match.group(0), 0.75, _hint_media(title))
    for match in _QUESTION_ANSWER.finditer(text):
        title = match.group(1).strip().strip("'\"")
        if 2 <= len(title) <= 60 and not lp.is_blacklisted(title):
            _add(title, match.group(0), 0.7, _hint_media(title))
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in lines:
        items = _extract_comma_separated(line)
        if len(items) >= 2:
            for item in items:
                _add(item, line, 0.65, _hint_media(item))
            break
    if not picks:
        for line in lines:
            stripped = _STANDALONE_NUMBERED.sub("", line).strip()
            if 3 <= len(stripped) <= 60 and not _is_metadata(stripped) and _looks_like_title_mention(stripped):
                _add(stripped, line, 0.65, _hint_media(stripped))
    return picks


def parse_list(body: str | None, post_title: str | None = None) -> list[ParsedPick]:
    text = (body or "").strip()
    if not text:
        return []
    if lp.is_blacklisted(text) or _is_recommendation_request(text):
        return []
    structured = [
        p for p in lp.parse_list(text, post_title)
        if not _is_metadata(p.title_candidate) and not lp.is_blacklisted(p.title_candidate)
    ]
    conversational = extract_conversational_picks(text)
    if len(structured) >= 2:
        return structured
    if conversational:
        return conversational
    return structured


def compute_list_confidence(title: str, body: str | None, parsed_count: int, score: int) -> float:
    if parsed_count == 0:
        return 0.0
    text = " ".join(p for p in (title, body) if p).lower()
    media_signal = 0.3 if any(w in text for w in ("movie", "film", "show", "anime", "series", "watch")) else 0.0
    if _has_list_structure(body or ""):
        structure = 0.4
    elif media_signal > 0 and parsed_count >= 3:
        structure = 0.45
    elif media_signal > 0 and parsed_count >= 2:
        structure = 0.35
    elif parsed_count >= 2:
        structure = 0.25
    elif parsed_count == 1:
        structure = 0.15
    else:
        structure = 0.0
    upvote = min(0.2, math.log(2.0 + max(0, score)) / math.log(1000.0))
    return min(1.0, media_signal + structure + upvote)


def _extract_list_titles(text: str) -> list[str]:
    titles: list[str] = []
    for line in [ln.strip() for ln in text.splitlines() if ln.strip()]:
        bullet = _BULLET_TITLE.match(line)
        if bullet:
            cleaned = lp.clean_title(bullet.group(1).strip())
            if cleaned and 2 <= len(cleaned) <= 80 and not _is_metadata(cleaned):
                titles.append(cleaned)
            continue
        numbered = _NUMBERED_TITLE.match(line)
        if numbered:
            cleaned = lp.clean_title(numbered.group(2).strip())
            if cleaned and 2 <= len(cleaned) <= 80 and not _is_metadata(cleaned):
                titles.append(cleaned)
    return titles


def harvest_thread_replies(thread: BluThreadView, post_title: str | None = None) -> list[AnchoredSuggestion]:
    normalized_title = post_title.lower().strip() if post_title else None
    out: list[AnchoredSuggestion] = []
    for reply in thread.replies:
        post = reply.post
        text = (post.text or "").strip()
        score = post.like_count + post.repost_count + post.reply_count
        confidence = min(1.0, 0.5 + min(0.45, max(0, score) / 100.0) + 0.05)
        author = post.display_name if post.display_name and post.display_name.strip() else post.author_handle
        first_line = text.splitlines()[0].strip() if text else ""

        list_titles = _extract_list_titles(text)
        if list_titles:
            for title in list_titles:
                if _is_metadata(title):
                    continue
                if normalized_title is not None and title.lower().strip() == normalized_title:
                    continue
                out.append(AnchoredSuggestion(first_line, title, author, abs(hash(post.uri)), score, confidence))
            continue

        if is_conversational_reply(text, text):
            continue
        title = lp.clean_comment(text)
        if not title or _is_metadata(title):
            continue
        if normalized_title is not None and title.lower().strip() == normalized_title:
            continue
        out.append(AnchoredSuggestion(first_line, title, author, abs(hash(post.uri)), score, confidence))
    return sorted(out, key=lambda s: s.score + s.confidence, reverse=True)
