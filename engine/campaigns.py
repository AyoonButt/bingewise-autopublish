"""
campaigns.py — Phase 5 niche campaign templates: one week of engine runs for
an autopublish niche slug, derived from the EXISTING caption style clusters
(publish/caption_generator.SLUG_TO_STYLE) and lookbook genre prompts
(video/choreography/lookbook_loader) — no new taxonomy invented here.

A template says: for this niche's audience cluster, post slideshows on these
weekdays in this format and a captured video on that weekday. plan_week()
materializes draft runs (slideshow shells with copy_lines, video shells via
bridge.build_video_run) the operator approves/schedules in the queue.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone

from .bridge import RunQueue, build_video_run, new_run_id, normalize_plan
from shared.post_format import PostFormat
from slideshow.runs import copy_lines

log = logging.getLogger(__name__)

# weekday: Mon=0 .. Sun=6
CLUSTER_TEMPLATES: dict[str, dict] = {
    "anime_action":      {"format": PostFormat.COUNTDOWN, "slideshow_days": [0, 3], "video_days": [4]},
    "anime_atmospheric": {"format": PostFormat.THEME, "slideshow_days": [2], "video_days": [5]},
    "horror_elevated":   {"format": PostFormat.COUNTDOWN, "slideshow_days": [4], "video_days": [0]},
    "horror_cult":       {"format": PostFormat.THEME, "slideshow_days": [3], "video_days": [5]},
    "romance_period":    {"format": PostFormat.BUNDLE, "slideshow_days": [1], "video_days": [6]},
    "romance_modern":    {"format": PostFormat.TRY_THESE, "slideshow_days": [0, 2], "video_days": [4]},
    "thriller_crime":    {"format": PostFormat.COUNTDOWN, "slideshow_days": [1], "video_days": [3]},
    "sci_fi_fantasy":    {"format": PostFormat.BUNDLE, "slideshow_days": [2], "video_days": [5]},
    "kids_family":       {"format": PostFormat.THEME, "slideshow_days": [6], "video_days": [0]},
    "action_adventure":  {"format": PostFormat.COUNTDOWN, "slideshow_days": [3], "video_days": [1]},
    "drama_comedy":      {"format": PostFormat.TRY_THESE, "slideshow_days": [4], "video_days": [2]},
}
_DEFAULT_TEMPLATE = CLUSTER_TEMPLATES["drama_comedy"]


def _style_for_slug(slug: str) -> str:
    try:
        from shared.publish.caption_generator import SLUG_TO_STYLE

        return SLUG_TO_STYLE.get(slug, "drama_comedy")
    except Exception:
        return "drama_comedy"  # same default caption_generator itself uses


def template_for_slug(slug: str) -> dict:
    style = _style_for_slug(slug)
    template = dict(CLUSTER_TEMPLATES.get(style, _DEFAULT_TEMPLATE))
    template["style"] = style
    try:
        from video.choreography.lookbook_loader import get_choreography

        chor = get_choreography(slug)
        template["genre_prompt"] = chor.genre_prompt
        template["search_terms"] = [st.get("query", "") for st in (chor.SEARCH_TERMS or [])]
    except Exception:
        template["genre_prompt"] = slug.replace("_", " ").title()
        template["search_terms"] = []
    return template


def _monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _at(day: date, hour: int = 18) -> str:
    return datetime.combine(day, time(hour=hour), tzinfo=timezone.utc).isoformat()


def plan_week(slug: str, week_start: date | None = None) -> list[dict]:
    """Draft runs for one week (Mon-Sun) of this niche's campaign template."""
    template = template_for_slug(slug)
    fmt: PostFormat = template["format"]
    genre_prompt = template["genre_prompt"]
    monday = _monday_of(week_start or date.today())
    name = f"{genre_prompt} \u2014 {slug}"

    runs: list[dict] = []
    for weekday in template["slideshow_days"]:
        day = monday + timedelta(days=weekday)
        copy = copy_lines(fmt, name, 5)
        runs.append(normalize_plan({
            "run_id": new_run_id("slideshow"),
            "media_type": "slideshow",
            "status": "draft",
            "platform": fmt.default_platform.label,
            "scheduled_at": _at(day),
            "watchlist_name": name,
            "post_format": fmt.name,
            "cover_variant": fmt.default_cover_variant.name,
            "badge_mode": fmt.badge_mode,
            "needs_cta": fmt.needs_cta,
            "copy_lines": copy.to_dict(),
            "caption": copy.headline,
            "frames": [],
            "media_urls": [],
            "source_slug": slug,
            "campaign_style": template["style"],
            "search_terms": template["search_terms"],
        }))
    for weekday in template["video_days"]:
        day = monday + timedelta(days=weekday)
        run = build_video_run(
            slug=slug,
            caption=f"{genre_prompt} feed \u2014 scheduled draft (capture pending)",
            platform=fmt.default_platform.label,
            scheduled_at=_at(day),
            title=f"{genre_prompt} video ({slug})",
        )
        run["campaign_style"] = template["style"]
        run["search_terms"] = template["search_terms"]
        runs.append(run)
    runs.sort(key=lambda r: r.get("scheduled_at") or "")
    return runs


def enqueue_week(queue: RunQueue, slug: str, week_start: date | None = None) -> list[dict]:
    return [queue.enqueue(run) for run in plan_week(slug, week_start)]
