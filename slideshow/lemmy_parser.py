"""
lemmy_parser.py — port of Marketing Studio's LemmyListParser.kt
(community list posts -> ranked picks, availability-gate confidence,
anchored-comment harvest, TMDB title matching).

Locked rules kept identical to the Kotlin source:
  confidence = min(1, marker + structure + upvote), gate GATE (0.8 in code)
  marker: 0.4 strong list verbs / 0.15 faint | 0
  structure: 0.4 for >=3 parsed lines, 0.2 for 2, 0.05 for 1, 0 otherwise
  upvote: min(0.2, ln(2 + score) / ln(1000))
  TMDB auto thresholds: 0.85 movie / 0.80 tv (see pipeline.MIN_RESOLUTION)

Faithful subset: the franchise-prefix and genre-discover fallbacks in
PipelineService.kt's 8-strategy resolver are NOT ported (documented in
pipeline.py); everything here mirrors the Kotlin parser.
"""

from __future__ import annotations

import math
import re
import unicodedata

from shared.models import AnchoredSuggestion, LemmyCommentView, ParsedPick

GATE = 0.8
MOVIE_THRESHOLD = 0.85
TV_THRESHOLD = 0.80

STRONG_MARKERS = [
    "top 10", "top ten", "top 5", "best ", "greatest", "underrated",
    "hidden gem", "criminally", "must-watch", "must watch", "you should watch",
    "movies like", "films like", "shows like", "ranked", "recommendation",
    "recs for", "anyone who likes",
]
_NUMERIC_LIST = re.compile(r"\b\d{2,}\s+(movies|films|shows|title)", re.IGNORECASE)
_NUMBERED = re.compile(r"^\s*#?(\d{1,3})\s*[.)\]]+\s+")
_BULLET = re.compile(r"^\s*[-*•▪◦·→>]")
_IMAGE_EMBED = re.compile(r"^\s*!\[[^\]]*\]\([^)]*\)\s*$")
_LINK_RESOURCE = re.compile(r"\[[^\]]+\]\((https?://|www\.)[^)]+\)")
_LEADING_NOISE = re.compile(r"^\s*[#*\-\u2022\u25aa\u25e6\u00b7\u2192>\d.)\]]+\s+")
_TRAILING_HASHTAG = re.compile(r"\s*#\w+\s*$")
_TRAILING_NOISE = re.compile(r"\s*(\(\d{1,3}(\.\d+)?\)|\[\(?\d{1,3}\)?\]|\([uo][pn]v?otes?\)|\(v\d+( (views|k|m))?\))")
_OPINION_PARENTHETICAL = re.compile(
    r"\s*\([^)]*\b(scenes? only|not ranked|depends on mood|rest of it|the rest|parts? only|"
    r"episodes? only|only the|just the|anakin|ahsoka|lucas|favorite|favourite|best part|"
    r"imo|imho|fwiw|btw|fyi|laughing because|otherwise|except|including|especially|particularly)\b[^)]*\)\s*$",
    re.IGNORECASE,
)
_SUFFIX_CLEANUP = re.compile(
    r"\s*\((?:film|movie|tv series|series|miniseries|video game|netflix|hulu|peacock|hbo|max|"
    r"disney\+?|disney plus|prime|prime video|paramount\+?|paramount plus|apple tv\+?|apple tv plus|"
    r"crave|fx|ctv|nbc|abc|cbs|syfy|amc|bbc|starz|britbox|shudder|mubi|crunchyroll|funimation|"
    r"the cw|cw|fox|tnt|tbs|usa network|bravo|e!|youtube premium|amazon|fubuhulu|tubi|pluto|roku)\s*\)$",
    re.IGNORECASE,
)
_SEASON_ONLY = re.compile(r"^(season|series)\s*(?:[0-9]{1,2}|[a-z])\s*$", re.IGNORECASE)
_SEASON_PREFIX = re.compile(r"^(season|series|s)\s*(?:[0-9]{1,2}|[0-9]{1,2}[a-z])\s*[:\u2013\u2014\u2015\-|]?\s*", re.IGNORECASE)
_SEASON_SUFFIX = re.compile(r"\s*\(\s*(season|series)\s*(?:[0-9]{1,2}|[0-9]{1,2}[a-z])\s*\)\s*$", re.IGNORECASE)
_DESCRIPTION_FRAGMENT = re.compile(
    r"(shot\s+in|set\s+in|based\s+on|directed\s+by|starring|from\s+each|release[d]?\s+in|"
    r"animation\s+studio|sequel\s+to|prequel\s+to|documentary\s+about|true\s+story|biennial|authorized)"
)
_YEAR_INLINE = re.compile(r"\s*\((19\d{2}|20\d{2})\)")
_HEADER_PREFIX = re.compile(
    r"^(top\s+\d|best\s+\d|my\s+\d|favorite\s+\d|must.?watch|hidden gem|criminally)"
    r"|^(top\s+(ten|five|10|5)|best\s+(ten|five|10|5))"
    r"|^(my\s+)?(favorites?|picks?|recommendations?|suggestions?|watchlist)"
)
_SUPERLATIVE_MEDIA = re.compile(
    r"^(best|greatest|top|worst|underrated|overrated|favorite|favourite|classic)"
    r"\s+(\w+\s+)?(movies?|films?|shows?|series|anime|horror|sci.?fi|comedy|drama|thriller)(\s+of\s+\d{4})?$"
)
_META_COMMENT = re.compile(
    r"^(why not|i also (love|like|recommend)|have you seen|have you watched|it depends|depends on|"
    r"not a (movie|film|show)|not really|great list|thanks|same|agreed|this|that|^btw|^fyi|edit:|"
    r"watchlist|subscribed|following)[a-z0-9 ,'!?.:/-]*$",
    re.IGNORECASE,
)

_HEADING_KEYWORDS = [
    "streams", "streaming", "show information", "where to watch", "watch information",
    "movie info", "film info", "series info", "episode info", "honorable mentions",
    "watch now", "sources", "links", "details", "resources", "recommendations",
    "newsletter", "author", "source", "click here", "read more", "full list",
    "discussingfilm", "screenrant", "looper", "variety", "hollywood reporter",
    "the best ", "my top ", "my favorite ", "my must-watch", "my all-time",
]
_BLACKLISTED_SOURCES = [
    "screenrant", "looper", "discussingfilm", "variety", "hollywood reporter",
    "apple podcasts", "spotify", "youtube", "newsletter", "subscribe", "follow us",
    "click here", "read more", "full list", "letterboxd", "imdb", "tmdb",
    "login", "sign up", "free trial", "my interests", "promosky", "discord",
]
_CONVERSATIONAL_BLACKSET = [
    "thank you", "thanks", "agreed", "well said", "true", "this", "that", "same", "lol", "lmao",
    "i love it", "i hate it", "must watch", "good list", "great list", "my favorite", "my fav",
    "highly recommend", "been a fan", "national treasure", "this is amazing",
    "congrats", "congratulations", "sorry", "correction", "just my opinion",
    "apparently", "reportedly", "via @", "year:", "edit:", "update:",
    "honestly", "personally", "imo", "imho", "fwiw", "btw", "fyi",
    "still love", "still watch", "still enjoy", "still think",
    "i'm really", "i'm so", "i'm not", "i'm just", "you had me", "you must", "you don't",
    "not gonna", "not counting", "made a", "made my", "sound like", "sounds like",
    "looks like", "feels like", "ranked by", "ranked my", "ranked our",
    "best part", "worst part", "favorite part",
    "end of", "start of", "middle of", "beginning of", "opening of", "first part of",
    "last part of", "mid part of", "midpoint of", "finale of", "climax of", "halfway through",
    "first half of", "second half of", "part one", "part two", "part 1", "part 2",
    "act one", "act two", "act 1", "act 2",
]
_SINGLE_WORD_BLACKLIST = {
    "sword", "gunpla", "same", "this", "that", "what", "how", "why", "when", "where",
    "who", "which", "yes", "no", "maybe", "thanks", "thank", "sorry", "hello", "hey",
    "lol", "lmao", "true", "false", "right", "wrong", "good", "bad", "great", "nice",
    "cool", "wow", "oh", "ah", "ok", "okay", "sure", "fine", "well", "just", "also",
    "here", "there", "then", "now", "new", "old", "big", "small", "long", "short",
    "first", "last", "next", "back", "more", "less", "best", "worst", "better",
    "worse", "top", "bottom", "high", "low", "tier", "problematic", "pronouns",
}
_PROSE_MARKERS = [
    "we are ", "we're ", "after that", "come early", "make sure", "starting ",
    "able to ", "here: ", "vote in ", "channel", "edit: ", "https://", "http://",
    "just watched", "just saw", "i think", "i feel", "i love", "i hate",
    "this is a ", "that is a ", "it was ", "amazing!", "incredible!", "fantastic!",
]
_NON_TITLE_TOKENS = [
    "show information", "movie info", "film info", "series info", "episode info",
    "where to watch", "watch information", "watch now", "streaming", "streams",
    "details", "links", "sources", "resources", "watchlist", "we are", "we're",
    "spoilers", "upcoming", "episode", "season", "original title",
    "end of", "start of", "middle of", "beginning of", "opening of", "first part of",
    "last part of", "mid part of", "midpoint of", "finale of", "climax of", "halfway through",
    "top ", "bottom of", "first half of", "second half of", "part one", "part two",
    "part 1", "part 2", "act one", "act two", "act 1", "act 2",
    "silver tier", "gold tier", "bronze tier", "platinum tier", "s tier", "a tier",
    "b tier", "c tier", "d tier", "f tier",
    "best anime movies", "best anime shows", "best anime series", "anime movies",
    "anime shows", "anime series", "pronouns:", "he/him", "she/her", "they/them",
    "friday: off", "monday: off",
]

_TITLE_REQ_MARKERS = [
    "recommend me", "anyone recommend", "does anyone recommend", "can anyone recommend",
    "movies like", "films like", "shows like", "tv shows like", "movie like",
    "any movies like", "any shows like", "any movies that", "anything like",
    "someone recommend", "what are some", "what to watch", "looking for",
    "recs for", "similar to", "like x but", "like these", "that feel like",
    "movies that feel like", "shows that feel like", "films that feel like",
    "what else should i", "what else is like", "reminds me of", "in the same vein",
    "name your", "share your", "list your", "give me your", "what are your",
    "what's your", "drop your", "favorite ", "favourite ", "greatest ", "worst ",
]
_TITLE_REQ_MARKERS_START = [
    "recommend me", "anyone recommend", "does anyone recommend", "can anyone recommend",
    "someone recommend", "what are some", "what to watch", "looking for",
    "recs for", "any movies like", "any shows like", "any movies that",
    "movies like", "films like", "shows like", "tv shows like", "movie like",
    "what else should i", "what else is like", "reminds me of",
    "name your", "share your", "list your", "give me your",
    "what are your", "what's your", "drop your",
]
_BODY_REQ_MARKERS = [
    "anyone recommend", "does anyone recommend", "can anyone recommend", "recommend me",
    "movies like", "films like", "shows like", "tv shows like", "anything like",
    "looking for", "what to watch", "recs for", "what are some", "similar to",
    "like x but", "in the same vein", "that feel like", "who likes",
]
_CONVERSATIONAL_COMMENT = [
    "i think", "i feel", "i love", "i hate", "i just", "i was", "i am", "i have",
    "i've seen", "i've been", "i'd be", "i'd love", "i'd watch", "you should",
    "you need", "you have", "do you", "does anyone", "can someone", "has anyone",
    "is there", "are there", "the fact", "the thing", "the best", "the worst",
    "this is", "that is", "it is", "there is", "there are", "just don",
    "just learned", "just found", "just saw", "welp,", "damn,", "damn ",
    "lol", "lmao", "haha", "sorry,", "sorry ", "correction:", "correction,",
    "reportedly,", "reportedly ", "apparently,", "apparently ",
    "honestly,", "honestly ", "personally,", "personally ",
    "congrats", "congratulations", "great list", "good list", "via @",
]
_COMMENT_PRONOUNS = [" i ", " my ", " me ", " we ", " our ", " you ", " your ", " he ", " she ", " it ", " they ", " them ", " him ", " her "]
_COMMENT_VERBS = [
    " think ", " feel ", " love ", " hate ", " watch ", " watched ", " remember ",
    " re-watch ", " considering ", " happened ", " released ", " learned ",
    " found ", " cancelled ", " let ", " take ", " solve ", " fixed ",
]

# Lot/noise abbreviations expanded by tokens() before stemming (LemmyListParser.ABBREVIATIONS).
ABBREVIATIONS = {
    "dr.": "doctor", "mr.": "mister", "mrs.": "mistress", "ms.": "miss", "st.": "saint",
    "jr.": "junior", "sr.": "senior", "vs.": "versus", "vs": "versus",
    "inc.": "incorporated", "llc": "llc", "etc.": "etc",
    "tng": "the next generation", "ds9": "deep space nine", "sg1": "sg 1",
    "btas": "the animated series", "tvs": "the visual series", "og": "original",
    "rotk": "return of the king", "fotr": "fellowship of the ring", "t2t": "the two towers",
    "got": "game of thrones", "bbt": "big bang theory", "himym": "how i met your mother",
    "twd": "the walking dead", "gotg": "guardians of the galaxy",
    "sw": "star wars", "st": "star trek", "swr": "star wars rebels",
    "tfa": "the force awakens", "tlj": "the last jedi", "tros": "the rise of skywalker",
    "tlc": "the last of us", "bob": "breaking bad",
}


def _strip_emoji(text: str) -> str:
    out = []
    for ch in text:
        if unicodedata.category(ch) in ("So", "Cn"):
            continue
        cp = ord(ch)
        if 0x2600 <= cp <= 0x27BF or cp in (0x200D, 0xFE0F) or 0x1F000 <= cp <= 0x1FAFF:
            continue
        out.append(ch)
    return "".join(out)


def _hint_type(title: str) -> str | None:
    t = f" {title} ".lower()
    for hint in (" tv", " series", " season", " miniseries", " limited series", " show"):
        if hint in t:
            return "tv"
    for hint in (" movie", " film"):
        if hint in t:
            return "movie"
    return None


def _looks_like_resource_line(line: str) -> bool:
    t = line.strip()
    return "http://" in t or "https://" in t or bool(_LINK_RESOURCE.search(t))


def _is_section_heading(line: str) -> bool:
    t = line.strip()
    if t.endswith(":"):
        t = t[:-1]
    if not t:
        return False
    lower = t.lower()
    if any(k in lower for k in _HEADING_KEYWORDS):
        return True
    if any(k in lower for k in _BLACKLISTED_SOURCES):
        return True
    words = [w for w in re.split(r"\s+", t) if w]
    if len(words) > 6:
        return False
    return (
        lower.endswith(("information", "details", "links", "streaming", "sources", "watch"))
        or bool(_HEADER_PREFIX.match(lower))
        or bool(_SUPERLATIVE_MEDIA.match(lower))
    )


def _strip_season_prefix(raw: str) -> str:
    t = raw.strip()
    if not t:
        return ""
    if _SEASON_ONLY.match(t):
        return ""
    stripped_prefix = _SEASON_PREFIX.sub("", t, count=1).strip()
    stripped_suffix = _SEASON_SUFFIX.sub("", t).strip()
    if stripped_prefix and stripped_prefix != t:
        candidate = stripped_prefix
    elif stripped_suffix and stripped_suffix != t:
        candidate = stripped_suffix
    else:
        candidate = t
    if candidate.startswith("-"):
        candidate = candidate[1:]
    if candidate.startswith(":"):
        candidate = candidate[1:]
    return candidate.strip()


def _looks_like_bare_title(line: str) -> bool:
    normalized = line.lower().strip()
    words = [w for w in re.split(r"\s+", normalized) if w]
    if not words or len(words) > 15:
        return False
    if not any(c.isalpha() for c in normalized):
        return False
    if normalized.startswith("http") or normalized.startswith("www."):
        return False
    if ".com" in normalized or ".org" in normalized or ".net" in normalized:
        return False
    if "://" in normalized or "www" in normalized:
        return False
    if len(words) == 1 and line[:1].islower():
        return False
    if len(normalized) < 3:
        return False
    if normalized.endswith("?") or normalized.endswith("!"):
        return False
    if normalized.startswith(("what", "how", "why")):
        return False
    if normalized.startswith(("does anyone", "can someone")):
        return False
    if normalized.startswith(("is this", "what's yours")):
        return False
    if normalized in _SINGLE_WORD_BLACKLIST:
        return False
    if len(words) >= 4:
        # Use original casing: `normalized` is lowercased, so checking it would
        # reject every >=4-word Title Case title. Sentence-case prose still
        # trips the threshold because most of its words start lowercase.
        orig_words = [w for w in re.split(r"\s+", line.strip()) if w]
        lowercase_words = sum(1 for w in orig_words if w[:1].islower() and len(w) > 2)
        if lowercase_words > len(orig_words) * 0.6:
            return False
    return not any(normalized.startswith(m) or m in normalized for m in _PROSE_MARKERS) and not any(
        normalized == tok or normalized.startswith(tok) or tok in normalized for tok in _NON_TITLE_TOKENS
    )


def is_blacklisted(title: str) -> bool:
    lower = title.lower().strip()
    if any(s in lower for s in _BLACKLISTED_SOURCES):
        return True
    if len(lower) < 2:
        return True
    if "http" in lower and " " not in lower:
        return True
    return any(lower == it or lower.startswith(f"{it} ") or lower.endswith(f" {it}") for it in _CONVERSATIONAL_BLACKSET)


def clean_title(raw: str) -> str:
    t = raw.strip()
    if t.startswith("http") or t.startswith("www."):
        return ""
    if any(x in t for x in (".com", ".org", ".net", ".io")):
        return ""
    if "://" in t or _LINK_RESOURCE.search(t):
        return ""
    t = _strip_emoji(t).strip()
    t = _TRAILING_HASHTAG.sub("", t).strip()
    t = _SUFFIX_CLEANUP.sub("", t).strip()
    if t.endswith((")", "]")):
        t = _TRAILING_NOISE.sub("", t)
    t = _OPINION_PARENTHETICAL.sub("", t).strip()
    t = _strip_season_prefix(t)
    t = _LEADING_NOISE.sub("", t).rstrip("*-.:").strip()
    period_idx = t.find(".")
    if 2 < period_idx < len(t) - 1:
        first_sentence = t[:period_idx].strip()
        if len(first_sentence) >= 3:
            t = first_sentence
    if t.startswith("!["):
        return ""
    if _DESCRIPTION_FRAGMENT.search(t.lower()):
        return ""
    if t.endswith(("?", "!")):
        return ""
    if not _looks_like_bare_title(t):
        return ""
    return t


def compute_list_confidence(title: str, body: str | None, parsed_count: int, score: int) -> float:
    text = " ".join(p for p in (title, body) if p).lower()
    if any(m in text for m in STRONG_MARKERS) or _NUMERIC_LIST.search(text):
        marker = 0.4
    elif "movie" in text or "film" in text or "show" in text:
        marker = 0.15
    else:
        marker = 0.0
    structure = 0.4 if parsed_count >= 3 else 0.2 if parsed_count == 2 else 0.05 if parsed_count == 1 else 0.0
    upvote = min(0.2, math.log(2.0 + max(0, score)) / math.log(1000.0))
    return min(1.0, marker + structure + upvote)


def parse_list(body: str | None, post_title: str | None = None) -> list[ParsedPick]:
    if not body or not body.strip():
        return []
    normalized_title = post_title.lower().strip() if post_title else None

    def _is_post_title(candidate: str) -> bool:
        return normalized_title is not None and candidate.lower().strip() == normalized_title

    picks: list[ParsedPick] = []
    fallback_rank = 0
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line or len(line) < 2 or len(line) > 120:
            continue
        if line.startswith(("http", "@", "#")):
            continue
        if _IMAGE_EMBED.match(line) or _looks_like_resource_line(line):
            continue

        numbered = _NUMBERED.match(line)
        if numbered:
            title = clean_title(_strip_season_prefix(line[numbered.end():]))
            if title and not _is_section_heading(title) and not _looks_like_resource_line(title) and not _is_post_title(title):
                try:
                    rank = int(numbered.group(1))
                except ValueError:
                    fallback_rank += 1
                    rank = fallback_rank
                picks.append(ParsedPick(rank, line, title, _hint_type(title), 0.75))
            continue

        bullet = _BULLET.match(line)
        if bullet:
            title = clean_title(_strip_season_prefix(line[bullet.end():]))
            if title and not _is_section_heading(title) and not _looks_like_resource_line(title) and not _is_post_title(title):
                fallback_rank += 1
                picks.append(ParsedPick(fallback_rank, line, title, _hint_type(title), 0.7))
            continue

        if _is_section_heading(line) or _looks_like_resource_line(line) or is_blacklisted(line):
            continue
        stripped = _strip_season_prefix(line)
        if not stripped:
            continue
        if not _looks_like_bare_title(stripped) or _is_section_heading(stripped):
            continue
        title = clean_title(stripped)
        if title and not is_blacklisted(title) and not _is_post_title(title):
            fallback_rank += 1
            picks.append(ParsedPick(fallback_rank, line, title, _hint_type(title), 0.65))
    return picks


def is_anchored_request(title: str, body: str | None) -> bool:
    """True when a post asks for recommendations — answers live in comments."""
    t = title.lower().strip()
    if any(t.startswith(m) for m in _TITLE_REQ_MARKERS_START):
        return True
    if t.endswith("?") and any(m in t for m in _TITLE_REQ_MARKERS):
        return True
    if len(t) < 80 and any(m in t for m in _TITLE_REQ_MARKERS):
        return True
    b = (body or "").lower()
    return len(t) < 80 and any(m in b for m in _BODY_REQ_MARKERS)


def _flatten_comment(raw: str) -> str:
    t = re.sub(r"\s*!\[[^\]]*\]\([^)]*\)\s*", " ", raw)
    t = re.sub(r"\[(.*?)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"@\w+", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip(" *-•.:")


def clean_comment(raw: str) -> str:
    t = clean_title(_flatten_comment(raw))
    if len(t) < 3 or len(t) > 100 or t.startswith("http"):
        return ""
    return t


def extract_titles_from_comment(raw: str) -> list[str]:
    t = _flatten_comment(raw)
    if not t:
        return []
    if "," in t:
        parts = [p.strip() for p in t.split(",") if p.strip()]
        if len(parts) >= 2:
            results = [c for c in (clean_title(p) for p in parts) if c and len(c) >= 3]
            if results:
                return results
    cleaned = clean_title(t)
    return [cleaned] if cleaned and len(cleaned) >= 3 else []


def _is_conversational_comment(raw: str, cleaned: str) -> bool:
    lower = raw.lower().strip()
    if len(cleaned) > 80:
        return True
    if any(lower.startswith(m) or m in lower for m in _CONVERSATIONAL_COMMENT):
        return True
    padded = f" {lower} "
    if any(p in padded for p in _COMMENT_PRONOUNS) and any(v in padded for v in _COMMENT_VERBS):
        return True
    trimmed_end = _strip_emoji(raw.rstrip()).rstrip()
    if trimmed_end.endswith(("!", "?")):
        return True
    words = [w for w in re.split(r"\s+", raw) if w]
    if len(words) >= 4:
        lowercase_words = sum(1 for w in words if w[:1].islower() and len(w) > 2)
        if lowercase_words > len(words) * 0.6:
            return True
    return False


def harvest_anchored_comments(comments: list[LemmyCommentView]) -> list[AnchoredSuggestion]:
    out: list[AnchoredSuggestion] = []
    for view in comments:
        if view.deleted or view.removed or not view.is_top_level:
            continue
        if _is_conversational_comment(view.content, clean_comment(view.content)):
            continue
        titles = extract_titles_from_comment(view.content)
        if not titles:
            continue
        upvote = max(0.0, min(0.45, math.log(2.0 + max(0, view.score)) / math.log(5000.0)))
        for title in titles:
            if _META_COMMENT.match(title):
                continue
            concise = 0.05 if len(title) <= 60 else 0.0
            first_line = view.content.strip().splitlines()[0].strip() if view.content.strip() else ""
            out.append(AnchoredSuggestion(
                raw_text=first_line,
                title_candidate=title,
                author=view.creator_name,
                comment_id=view.comment_id,
                score=view.score,
                confidence=min(1.0, 0.5 + upvote + concise),
            ))
    return sorted(out, key=lambda s: s.score + s.confidence, reverse=True)


def _stem(word: str) -> str:
    if len(word) <= 3:
        return word
    w = word[:-2] if word.endswith("'s") else word
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("ses") and w.endswith("ses") and len(w) > 4:
        return w[:-2]
    if w.endswith("es") and len(w) > 3:
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def _normalize_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _tokens(text: str) -> set[str]:
    t = _normalize_accents(text.lower())
    for abbr, full in ABBREVIATIONS.items():
        t = t.replace(abbr, full)
    t = re.sub(r"[^a-z0-9 ]", " ", t).strip()
    return {_stem(w) for w in t.split() if len(w) > 1}


def _dice(a_lower: str, b_lower: str) -> float:
    a, b = _tokens(a_lower), _tokens(b_lower)
    if not a or not b:
        return 0.0
    dice = (2.0 * len(a & b)) / (len(a) + len(b))
    if dice >= 0.5:
        return dice
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if shorter and shorter <= longer:
        return max(dice, 0.75)
    return dice


def resolve_match(query: str, candidate_title: str) -> float:
    """Lemmy candidate vs TMDB hit similarity. Exact=1.0; callers threshold."""
    if not query.strip() or not candidate_title.strip():
        return 0.0
    if query.lower() == candidate_title.lower():
        return 1.0
    q_lower, c_lower = query.lower(), candidate_title.lower()
    q_no_year = _YEAR_INLINE.sub("", q_lower).strip()
    c_no_year = _YEAR_INLINE.sub("", c_lower).strip()
    if q_no_year == c_no_year:
        return 0.98
    if q_lower in c_lower or c_lower in q_lower:
        return max(0.85, _dice(q_lower, c_lower))
    q_stems, c_stems = _tokens(q_lower), _tokens(c_lower)
    if q_stems and c_stems:
        shorter, longer = (q_stems, c_stems) if len(q_stems) <= len(c_stems) else (c_stems, q_stems)
        if shorter <= longer:
            return max(0.80, _dice(q_lower, c_lower))
    return _dice(q_lower, c_lower)


def expand_abbreviations(text: str) -> str:
    result = text
    for abbr, full in ABBREVIATIONS.items():
        result = re.sub(rf"\b{re.escape(abbr)}\b", full, result, flags=re.IGNORECASE)
    return result
