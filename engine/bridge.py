"""
bridge.py — Phase 1 engine bridge: the shared run contract + on-disk queue
between Marketing Studio (control plane) and the autopublish video flow.

Architecture (see web/BUILD_PROGRESS.md for the studio side):

    Marketing Studio UI / CLI ──writes──▶ shared run queue (JSON per run)
    video/edit/watcher.py (video flow) ────▶        ▲
                                                 │ reads
                                    queue publisher / Buffer adapter

One run record, two media types:
  slideshow : story-card frames (marketing/runs.create_run plan)
  video     : rendered mp4 from the video generation pipeline (video/capture/ + video/edit/)

Shared run JSON contract (fields both sides must agree on):
  run_id        str   unique id (queue filename stem)
  media_type    "slideshow" | "video"
  status        "draft" | "queued" | "published" | "failed"
  platform      e.g. "Instagram" (PlatformPreset label)
  scheduled_at  ISO-8601 string | null (null = publish ASAP when consumed)
  caption       str
  # slideshow-only:
  post_format, cover_variant, badge_mode, frame_count, copy_lines,
  frames[{index, role, title, poster_url|local_path, hook, ...}], media_urls
  # video-only:
  video_url     public R2 URL | null (Buffer/direct publishers pull from this)
  video_path    local mp4 path (autopublish host only)
  source_slug   niche slug the capture was made for

The Kotlin studio's SocialPostRun (draft|rendered|queued|published|failed)
maps onto status 1:1; adopting this JSON in the studio UI is a follow-up —
this module is the Python-side contract + queue both flows already produce.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid

from shared.capture_types import normalize_capture_type

log = logging.getLogger(__name__)

STATUSES = ("draft", "queued", "published", "failed")
MEDIA_TYPES = ("slideshow", "video")
_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")


def new_run_id(prefix: str = "run") -> str:
    stamp = time.strftime("%Y%m%d%H%M%S")
    return f"{prefix}_{stamp}_{uuid.uuid4().hex[:8]}"


def normalize_plan(plan: dict, default_media_type: str = "slideshow") -> dict:
    """Fill contract defaults on any run-shaped dict (idempotent)."""
    plan.setdefault("run_id", new_run_id())
    plan.setdefault("media_type", default_media_type)
    plan.setdefault("status", "draft")
    plan.setdefault("scheduled_at", None)
    plan.setdefault("platform", "Instagram")
    plan.setdefault("caption", "")
    return plan


def build_video_run(
    slug: str,
    caption: str,
    video_url: str | None = None,
    video_path: str | None = None,
    platform: str = "Instagram",
    scheduled_at: str | None = None,
    title: str | None = None,
    capture_type: str | None = None,
    welcome_moods: str | None = None,
    welcome_mood_genres: str | None = None,
    evaluation: dict | None = None,
) -> dict:
    """Video-flow side of the contract: one captured/processed mp4 as a run.

    `capture_type` uses canonical names (reaction_reveal / story_card /
    silent_reveal / shared_watchlist / search_save; legacy type1..type5 are
    normalized). The welcome mood-picker audit fields and evaluation summary
    are carried through so queued runs stay inspectable even though the
    publisher branches only on media_type.
    """
    resolved_capture_type = normalize_capture_type(capture_type) if capture_type else None
    return normalize_plan({
        "run_id": new_run_id("vid"),
        "media_type": "video",
        "status": "draft",
        "platform": platform,
        "scheduled_at": scheduled_at,
        "caption": caption,
        "title": title or slug.replace("_", " ").title(),
        "source_slug": slug,
        "video_url": video_url,
        "video_path": video_path,
        "capture_type": resolved_capture_type,
        "welcome_moods": welcome_moods,
        "welcome_mood_genres": welcome_mood_genres,
        "evaluation": evaluation,
    }, default_media_type="video")


class RunQueue:
    """One JSON file per run in a directory; atomic writes (tmp + rename)."""

    def __init__(self, queue_dir: str):
        self.dir = queue_dir
        os.makedirs(self.dir, exist_ok=True)

    def _path(self, run_id: str) -> str:
        safe = "".join(c for c in str(run_id) if c.isalnum() or c in "_-")
        return os.path.join(self.dir, f"{safe}.json")

    def save(self, plan: dict) -> dict:
        plan = normalize_plan(plan)
        path = self._path(plan["run_id"])
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(plan, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
        plan["_queue_path"] = path
        return plan

    def enqueue(self, plan: dict) -> dict:
        return self.save(plan)

    def load(self, run_id: str) -> dict:
        with open(self._path(run_id)) as fh:
            return json.load(fh)

    def list_runs(self, media_type: str | None = None, status: str | None = None) -> list[dict]:
        out: list[dict] = []
        if not os.path.isdir(self.dir):
            return out
        for name in sorted(os.listdir(self.dir)):
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(self.dir, name)) as fh:
                    run = json.load(fh)
            except (OSError, json.JSONDecodeError) as exc:
                log.warning("Skipping unreadable queue file %s: %s", name, exc)
                continue
            if media_type and run.get("media_type") != media_type:
                continue
            if status and run.get("status") != status:
                continue
            out.append(run)
        out.sort(key=lambda r: (r.get("scheduled_at") or "", r.get("run_id", "")))
        return out

    def update(self, run_id: str, **fields) -> dict:
        run = self.load(run_id)
        run.update(fields)
        run.pop("_queue_path", None)
        return self.save(run)

    def set_status(self, run_id: str, status: str, **extra) -> dict:
        if status not in STATUSES:
            raise ValueError(f"unknown run status {status!r} (want one of {STATUSES})")
        return self.update(run_id, status=status, **extra)

    def schedule(self, run_id: str, scheduled_at: str | None) -> dict:
        return self.update(run_id, scheduled_at=scheduled_at)

    def approve(self, run_id: str) -> dict:
        """Phase 6 human-in-the-loop gate: draft -> queued (approved to publish)."""
        run = self.load(run_id)
        if run.get("status") != "draft":
            raise ValueError(f"run {run_id} is {run.get('status')!r}, only drafts can be approved")
        return self.set_status(run_id, "queued", approved=True)


def _card_variant_name(filename: str) -> str:
    """Variant part of NN_<variant>.png (or the stem for legacy filenames)."""
    stem = os.path.splitext(filename)[0]
    match = re.match(r"^\d+_(.+)$", stem)
    return match.group(1) if match else stem


def _card_sort_key(filename: str):
    stem = os.path.splitext(filename)[0]
    match = re.match(r"^(\d+)_", stem)
    return (0, int(match.group(1)), filename) if match else (1, 0, filename)


def story_card_frames(export_dir: str) -> list[dict]:
    """Frames from a story-card PNG export folder.

    The studio renders one PNG per frame (cover, body HEROes, optional CTA);
    dropped into this folder they become slideshow/video frames in filename
    order: first file = cover, a `cta*` variant file (e.g. `cta.png` or
    `09_cta.png`) = CTA, rest = body. Filenames become placeholder titles the
    caller can override via the plan's copy_lines.
    """
    if not os.path.isdir(export_dir):
        raise FileNotFoundError(f"story-card export dir not found: {export_dir}")
    files = sorted(
        (f for f in os.listdir(export_dir) if f.lower().endswith(_IMAGE_EXTS)),
        key=_card_sort_key,
    )
    if not files:
        raise ValueError(f"no story-card images (*{', *'.join(_IMAGE_EXTS)}) in {export_dir}")

    def _frame(i: int, name: str, role: str) -> dict:
        stem = os.path.splitext(name)[0]
        variant = _card_variant_name(name)
        frame = {
            "index": i, "role": role, "title": stem,
            "poster_url": os.path.join(export_dir, name),
            "hook": "", "show_rank": False, "show_rating": False, "show_year": False,
        }
        if role == "cover":
            frame.update({"headline": stem, "eyebrow": "WATCHLIST"})
            frame.pop("title", None)
        if role == "cta":
            frame.update({"text": stem, "watchlist": "", "variant": variant})
            frame.pop("title", None)
        return frame

    frames: list[dict] = []
    body = files[1:]
    cta_name = next(
        (f for f in body if _card_variant_name(f).lower().startswith("cta")), None
    )
    if cta_name:
        body = [f for f in body if f != cta_name]
    frames.append(_frame(0, files[0], "cover"))
    for name in body:
        frames.append(_frame(len(frames), name, "body"))
    if cta_name:
        frames.append(_frame(len(frames), cta_name, "cta"))
    return frames


def enqueue_video_run(queue_dir: str, **kwargs) -> dict:
    """Build + enqueue a video run (what the watcher calls in queue-only mode)."""
    run = build_video_run(**kwargs)
    return RunQueue(queue_dir).enqueue(run)


def import_studio_run(studio_run: dict) -> dict:
    """Map a Marketing Studio SocialPostRun JSON export onto the shared contract.

    The studio (Kotlin) serializes its runs with fields postId / postFormat /
    platform / coverVariant / badgeMode / frameCount / needsCta / copyLines
    (a JSON *string*) / itemIds / status. Frames-as-PNGs live in the studio's
    generated_assets store, so an imported run carries no frames until the
    story-card export (Phase 3) drops PNGs the publisher can consume — the
    mapping preserves everything the run record itself knows.
    """
    copy_lines = studio_run.get("copyLines") or studio_run.get("copy_lines") or {}
    if isinstance(copy_lines, str):
        try:
            copy_lines = json.loads(copy_lines) if copy_lines.strip() else {}
        except json.JSONDecodeError:
            copy_lines = {"headline": copy_lines}
    post_id = studio_run.get("postId") or studio_run.get("post_id")
    run = normalize_plan({
        "run_id": (f"studio_{post_id}" if post_id is not None else new_run_id("studio")),
        "media_type": studio_run.get("mediaType") or "slideshow",
        "status": studio_run.get("status") or "draft",
        "platform": studio_run.get("platform") or "Instagram",
        "scheduled_at": studio_run.get("scheduledAt") or studio_run.get("scheduled_at"),
        "watchlist_name": studio_run.get("watchlistName") or "",
        "post_format": studio_run.get("postFormat") or studio_run.get("post_format"),
        "cover_variant": studio_run.get("coverVariant") or studio_run.get("cover_variant"),
        "badge_mode": studio_run.get("badgeMode") or studio_run.get("badge_mode"),
        "frame_count": studio_run.get("frameCount") or studio_run.get("frame_count"),
        "needs_cta": studio_run.get("needsCta", studio_run.get("needs_cta", True)),
        "copy_lines": copy_lines,
        "caption": copy_lines.get("headline", "") if isinstance(copy_lines, dict) else "",
        "frames": studio_run.get("frames") or [],
        "media_urls": studio_run.get("mediaUrls") or studio_run.get("media_urls") or [],
        "item_ids": studio_run.get("itemIds") or studio_run.get("item_ids") or [],
        "deep_link": studio_run.get("deepLink") or studio_run.get("deep_link"),
        "source": "web",
    })
    return run


def with_story_cards(plan: dict, frames: list[dict]) -> dict:
    """Phase 3: prefer studio story-card PNGs over TMDB posters in a plan.

    Replaces each frame's poster_url with the export PNG at the same role
    position (cover→cover, bodies in order, cta→cta). Frames beyond the
    export keep their TMDB posters. Returns the mutated plan.
    """
    by_role: dict[str, list[dict]] = {}
    for frame in frames:
        by_role.setdefault(frame.get("role", "body"), []).append(frame)
    body_iter = iter(by_role.get("body", []))
    cta_iter = iter(by_role.get("cta", []))
    cover_list = by_role.get("cover", [])
    for frame in plan.get("frames") or []:
        role = frame.get("role", "body")
        replacement = None
        if role == "cover" and cover_list:
            replacement = cover_list.pop(0)
        elif role == "body":
            replacement = next(body_iter, None)
        elif role == "cta":
            replacement = next(cta_iter, None)
        if replacement and replacement.get("poster_url"):
            frame["poster_url"] = replacement["poster_url"]
            frame["story_card"] = True
    plan["media_urls"] = [f["poster_url"] for f in plan.get("frames") or [] if f.get("poster_url")]
    return plan


def story_card_paths_for_slug(cards_root: str, slug: str) -> dict:
    """Phase 3 lookup: <cards_root>/<slug>/ story-card export -> {intro, cta}.

    Cover frame = intro card, cta frame = CTA card (bridge.story_card_frames
    roles). Returns {} when no export exists for the slug — callers treat
    that as "no story cards", never an error.
    """
    slug_dir = os.path.join(cards_root, slug)
    if not os.path.isdir(slug_dir):
        return {}
    try:
        frames = story_card_frames(slug_dir)
    except (FileNotFoundError, ValueError):
        return {}
    paths: dict = {}
    for frame in frames:
        if frame["role"] == "cover":
            paths["intro"] = frame["poster_url"]
        elif frame["role"] == "cta":
            paths["cta"] = frame["poster_url"]
    return paths


def queue_stats(queue: RunQueue) -> dict:
    """Phase 6 observability: counts by status × media_type × platform."""
    stats: dict = {"total": 0, "by_status": {}, "by_media_type": {}, "by_platform": {}}
    for run in queue.list_runs():
        stats["total"] += 1
        for key, field in (("by_status", "status"), ("by_media_type", "media_type"), ("by_platform", "platform")):
            value = run.get(field) or "(none)"
            stats[key][value] = stats[key].get(value, 0) + 1
    return stats
