"""
runs.py — publish-ready run planning, ported from RunService.kt
(createForWatchlist + copyLines) and post_formats_design.md §5/§6.

Swiper skeleton: cover (frame 0) + body frames + optional CTA frame.
frame_count = 1 + bodyCount + (1 if needs_cta), MAX_FRAMES = 8, with
TRY_THESE excluding the cover item from the body, SPOTLIGHT = 1 body,
VERSUS = 2 body (RunService.kt:50-55).

A "plan" is the JSON contract shared with the Marketing Studio UI and
with this repo's slideshow/publisher path: frames in order (poster URLs
already resolved), copy_lines, and a Buffer-style caption
(text = headline + body lines, media = frame posters in order).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from engine.bridge import new_run_id
from shared.clients import TMDB_IMAGE_BASE, poster_url
from shared.models import Watchlist, WatchlistItem
from shared.post_format import DISPLAY_RULES, PlatformPreset, PostFormat, StoryCardVariant

MAX_FRAMES = 8


@dataclass
class CopyLines:
    eyebrow: str = ""
    headline: str = ""
    cta: str | None = None
    subhead: str = ""
    hooks: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        out: dict = {"eyebrow": self.eyebrow, "headline": self.headline, "cta": self.cta}
        if self.subhead:
            out["subhead"] = self.subhead
        if self.hooks:
            out["hooks"] = self.hooks
        return out


def copy_lines(fmt: PostFormat, name: str, count: int) -> CopyLines:
    """Exact strings from RunService.kt copyLines()."""
    if fmt is PostFormat.COUNTDOWN:
        return CopyLines(eyebrow="WATCHLIST \u00b7 CURATED", headline=f"{count} picks, ranked",
                         cta="Open the full watchlist")
    if fmt is PostFormat.TRY_THESE:
        return CopyLines(eyebrow=f"WATCHLIST \u00b7 {name}",
                         headline=f"If you like this vibe, try these {count}.",
                         cta="Open the full watchlist")
    if fmt is PostFormat.SPOTLIGHT:
        return CopyLines(eyebrow=f"WATCHLIST \u00b7 {name}", headline="One to watch tonight",
                         cta="Add to your watchlist")
    if fmt is PostFormat.VERSUS:
        return CopyLines(eyebrow=f"WATCHLIST \u00b7 {name}", headline="Which one wins?",
                         cta="Open the full watchlist")
    if fmt is PostFormat.THEME:
        return CopyLines(eyebrow=f"WATCHLIST \u00b7 {name}", headline=f"Hidden gems from {name}")
    return CopyLines(eyebrow=f"WATCHLIST \u00b7 {name}", headline=f"The bundle: {name}")


def _hook_for(item: WatchlistItem, custom_hooks: list[str], index: int) -> str:
    if index < len(custom_hooks) and custom_hooks[index]:
        return custom_hooks[index]
    overview = (item.overview or "").strip()
    if not overview:
        return ""
    first = re.split(r"(?<=[.!?])\s+", overview, maxsplit=1)[0].strip()
    return first[:90]


def _frame_item(item: WatchlistItem, fmt: PostFormat, image_base: str, hook: str, frame_index: int) -> dict:
    rules = DISPLAY_RULES[fmt]
    frame: dict = {
        "index": frame_index,
        "role": "body",
        "rank": item.rank,
        "title": item.title,
        "media_type": item.media_type,
        "tmdb_id": item.tmdb_id,
        "poster_url": poster_url(item.poster_path, image_base),
        "backdrop_url": poster_url(item.backdrop_path, image_base) if item.backdrop_path else None,
        "hook": hook,
        "show_rank": rules["show_rank"],
        "show_rating": rules["show_rating"],
        "show_year": rules["show_year"],
    }
    if rules["show_year"] and item.release_year is not None:
        frame["release_year"] = item.release_year
    show_rating = rules["show_rating"] is True
    if fmt is PostFormat.VERSUS and rules["show_rating"] is True:
        show_rating = True
    if show_rating and item.vote_average is not None:
        frame["vote_average"] = item.vote_average
    return frame


def create_run(
    watchlist: Watchlist,
    fmt: PostFormat,
    cover_variant: StoryCardVariant | None = None,
    platform: PlatformPreset | None = None,
    selected_items: list[WatchlistItem] | None = None,
    custom_copy: CopyLines | None = None,
    deep_link: str | None = None,
    image_base: str = TMDB_IMAGE_BASE,
) -> dict:
    """Port of RunService.createForWatchlist — returns the plan dict."""
    items = list(selected_items) if selected_items is not None else list(watchlist.items)
    n = len(items)
    if fmt is PostFormat.TRY_THESE:
        body_count = max(0, min(n - 1, MAX_FRAMES))
        body_items = items[1:1 + body_count]
    elif fmt is PostFormat.SPOTLIGHT:
        body_count = 1
        body_items = items[:1]
    elif fmt is PostFormat.VERSUS:
        body_count = 2
        body_items = items[:2]
    else:
        body_count = min(n, MAX_FRAMES)
        body_items = items[:body_count]

    variant = cover_variant if cover_variant in fmt.cover_variants else fmt.default_cover_variant
    preset = platform or fmt.default_platform
    copy = custom_copy or copy_lines(fmt, watchlist.name, body_count)
    # TRY_THESE/SPOTLIGHT covers show the anchor/first pick's rating (design §6).
    effective_body_count = len(body_items)

    frames: list[dict] = []
    cover_item = items[0] if items else None
    frames.append({
        "index": 0, "role": "cover", "variant": variant.name,
        "eyebrow": copy.eyebrow, "headline": copy.headline, "subhead": copy.subhead,
        "title": cover_item.title if cover_item else watchlist.name,
        "poster_url": poster_url(cover_item.poster_path, image_base) if cover_item else None,
        "backdrop_url": poster_url(cover_item.backdrop_path, image_base) if cover_item and cover_item.backdrop_path else None,
    })
    for i, item in enumerate(body_items):
        frame = _frame_item(item, fmt, image_base, _hook_for(item, copy.hooks, i), len(frames))
        if fmt is PostFormat.TRY_THESE:
            frame["show_rating"] = "cover_anchor_only"
        frames.append(frame)
    if fmt.needs_cta:
        frames.append({
            "index": len(frames), "role": "cta", "variant": StoryCardVariant.CTA.name,
            "text": copy.cta or "", "watchlist": watchlist.name, "deep_link": deep_link,
        })

    frame_count = 1 + body_count + (1 if fmt.needs_cta else 0)
    media_urls = [f["poster_url"] for f in frames if f.get("poster_url")]
    return {
        # Shared engine contract (marketing/bridge.py): every plan is a run.
        "run_id": new_run_id("slideshow"),
        "media_type": "slideshow",
        "scheduled_at": None,
        "watchlist_name": watchlist.name,
        "post_format": fmt.name,
        "intent": fmt.intent,
        "platform": preset.label,
        "platform_size": {"width": preset.width, "height": preset.height},
        "cover_variant": variant.name,
        "badge_mode": fmt.badge_mode,
        "frame_count": frame_count,
        "body_frame_count": effective_body_count,
        "needs_cta": fmt.needs_cta,
        "status": "draft",
        "copy_lines": copy.to_dict(),
        "item_titles": [i.title for i in items],
        "frames": frames,
        "media_urls": media_urls,
        "deep_link": deep_link,
        "caption": build_caption(copy, body_items, fmt, deep_link=deep_link),
    }


def build_caption(copy: CopyLines, body_items: list[WatchlistItem], fmt: PostFormat,
                  deep_link: str | None = None) -> str:
    """Buffer mapping (design §5): text = headline/subhead + body lines + CTA."""
    lines: list[str] = []
    if copy.headline:
        lines.append(copy.headline)
    if copy.subhead:
        lines.append(copy.subhead)
    for item in body_items:
        line = item.title
        if DISPLAY_RULES[fmt]["show_year"] and item.release_year:
            line += f" ({item.release_year})"
        hook = _hook_for(item, copy.hooks, body_items.index(item))
        lines.append(f"- {line}" + (f" \u2014 {hook}" if hook else ""))
    if fmt.needs_cta and copy.cta:
        lines.append(copy.cta + (f": {deep_link}" if deep_link else ""))
    hashtags = ["#BingeWise", "#movienight", f"#{fmt.name.capitalize()}"]
    lines.append(" ".join(hashtags))
    return "\n".join(lines)
