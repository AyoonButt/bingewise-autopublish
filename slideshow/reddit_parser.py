"""
reddit_parser.py — thin shim over lemmy_parser for agent-reach reddit text
(see docs/REDDIT_SOURCING_PLAN.md). All title hygiene/confidence/harvest rules
stay single-sourced in slideshow.lemmy_parser (the Bluesky delegate pattern).

Observed agent-reach public-web text shape (tests/fixtures/reddit/):

    # <title> : r/<sub>
    Posted by **u/<author>** in r/<sub> · 195 points · 119 comments · <date>
    <selftext lines>
    ## Top comments (49 shown of 119 reported)
    **u/<author>** · 286 points · <date>
    > <comment line, blockquoted>
    ...

The split at "## Top comments" is load-bearing: parsing the whole blob would
merge the OP's list with commenters' rival lists into one bogus ranking.
"""

from __future__ import annotations

import math
import re

from . import bluesky_parser as bp
from . import lemmy_parser as lp
from shared.models import AnchoredSuggestion, ParsedPick, RedditCommentView, RedditPostView, clean_reddit_title, parse_count_token

_COMMENTS_HEADER = re.compile(r"^## Top comments.*$", re.MULTILINE)
_COMMENT_HEADER = re.compile(r"^\*\*(u/[^\*]+)\*\*\s*·\s*([\d,]+(?:\.\d+)?[kKmM]?)\s+points?\b.*$", re.MULTILINE)
_BLOCKQUOTE = re.compile(r"^\s*>\s?")


def split_post_text(text: str) -> tuple[str, str]:
    """(selftext, comments_text) — comments_text is '' when no header present."""
    text = text or ""
    m = _COMMENTS_HEADER.search(text)
    if not m:
        return text, ""
    return text[:m.start()].rstrip(), text[m.end():].strip()


def _strip_agent_header(text: str) -> str:
    """Drop agent-reach's prepended '# title' / 'Posted by ...' lines."""
    kept = []
    for line in text.splitlines():
        if line.startswith("# ") or line.startswith("Posted by **"):
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def strip_blockquote(text: str) -> str:
    return "\n".join(_BLOCKQUOTE.sub("", line) for line in (text or "").splitlines())


def selftext_of(post: RedditPostView) -> str:
    selftext, _ = split_post_text(post.text)
    return _strip_agent_header(selftext)


def parse_comment_blocks(comments_text: str) -> list[RedditCommentView]:
    matches = list(_COMMENT_HEADER.finditer(comments_text or ""))
    blocks: list[RedditCommentView] = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(comments_text)
        body = strip_blockquote(comments_text[m.end():end]).strip()
        blocks.append(RedditCommentView(
            author=m.group(1).removeprefix("u/"),
            score=parse_count_token(m.group(2)),
            body=body,
        ))
    return blocks


def comments_of(post: RedditPostView) -> list[RedditCommentView]:
    _, comments_text = split_post_text(post.text)
    return parse_comment_blocks(comments_text)


def parse_list(post: RedditPostView) -> list[ParsedPick]:
    """OP-body list picks (lemmy_parser rules, blockquote-stripped)."""
    return lp.parse_list(strip_blockquote(selftext_of(post)), clean_reddit_title(post.title))


def compute_list_confidence(post: RedditPostView, parsed_count: int) -> float:
    return lp.compute_list_confidence(
        clean_reddit_title(post.title), selftext_of(post), parsed_count, post.score)


def top_comment_list_picks(post: RedditPostView) -> list[ParsedPick]:
    """Ranked list when the top comment itself is a numbered/bullet list
    (link-post archetype: OP body is just an external URL). Requires >=3
    extracted titles so a stray mention never qualifies."""
    blocks = comments_of(post)
    if not blocks:
        return []
    titles = [t for t in bp._extract_list_titles(blocks[0].body) if not bp._is_metadata(t)]
    if len(titles) < 3:
        return []
    first_line = blocks[0].body.splitlines()[0].strip() if blocks[0].body else ""
    return [
        ParsedPick(rank=i + 1, raw_text=first_line, title_candidate=t,
                   parsed_media_type=lp._hint_type(t), confidence=0.7)
        for i, t in enumerate(titles)
    ]


def harvest_top_comments(post: RedditPostView, post_title: str | None = None) -> list[AnchoredSuggestion]:
    """Anchored harvest over top comments, mirroring lemmy_parser's
    harvest_anchored_comments (conversational filter, score-weighted sort)."""
    normalized_title = (post_title or clean_reddit_title(post.title)).lower().strip()
    out: list[AnchoredSuggestion] = []
    for block in comments_of(post):
        body = block.body.strip()
        if not body:
            continue
        first_line = body.splitlines()[0].strip()
        titles = [t for t in bp._extract_list_titles(body) if not bp._is_metadata(t)]
        if not titles:
            if lp._is_conversational_comment(body, lp.clean_comment(body)):
                continue
            titles = lp.extract_titles_from_comment(body)
        upvote = max(0.0, min(0.45, math.log(2.0 + max(0, block.score)) / math.log(5000.0)))
        for title in titles:
            cleaned = title.strip()
            if not cleaned or cleaned.lower() == normalized_title:
                continue
            if lp.is_blacklisted(cleaned):
                continue
            # Reddit-local prose guard (Lemmy rules are tuned for Lemmy prose):
            # all-lowercase multiword fragments and conversational openers are
            # comment prose, not titles ("one of my favorite movies").
            lower = cleaned.lower()
            if len(cleaned.split()) >= 3 and not any(c.isupper() for c in cleaned):
                continue
            if lower.startswith(("one of my", "my favorite", "along with", "also ", "this is", "that is")):
                continue
            concise = 0.05 if len(cleaned) <= 60 else 0.0
            out.append(AnchoredSuggestion(
                raw_text=first_line,
                title_candidate=cleaned,
                author=block.author,
                comment_id=abs(hash((post.url, block.author, cleaned.lower()))),
                score=block.score,
                confidence=min(1.0, 0.5 + upvote + concise),
            ))
    out.sort(key=lambda s: s.score + s.confidence, reverse=True)
    seen: set[str] = set()
    deduped: list[AnchoredSuggestion] = []
    for s in out:
        key = s.title_candidate.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(s)
    return deduped
