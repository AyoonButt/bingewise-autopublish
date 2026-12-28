"""
watchlist_reel.py — run the story_card Reels pipeline on an EXISTING watchlist.

No screen recording or device/browser capture needed: fetch a watchlist by id
(or load a JSON payload / markers sidecar that already carries one), render
the Marketing Studio-style card set (cover → one body card per watchlist item
→ CTA), choose the music for that list, render the beat-synced slideshow,
evaluate it, and optionally upload to R2 + register a draft engine queue run.

Examples:
    # local render + evaluation only (no R2/queue)
    python3 -m video.edit.watchlist_reel --watchlist-id 47 --slug anime_feed --render-only

    # full pipeline: render + eval + R2 upload + caption + draft queue run
    python3 -m video.edit.watchlist_reel --watchlist-id 48 --slug anime_feed

    # from a saved watchlist payload (public API JSON or normalized payload)
    python3 -m video.edit.watchlist_reel --watchlist-json mcu_watchlist.json --slug mcu

    # private existing watchlist: pass a Bearer token (or BINGEWISE_ACCESS_TOKEN)
    python3 -m video.edit.watchlist_reel --watchlist-id 123 --slug horror_feed --token "$TOKEN"
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

log = logging.getLogger(__name__)


def slugify_list(text: str, fallback: str = "watchlist") -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
    return slug[:48].strip("_") or fallback


def load_watchlist_payload(*, watchlist_id: Optional[int] = None,
                           json_path: Optional[str] = None,
                           markers_path: Optional[str] = None,
                           base_url: Optional[str] = None,
                           access_token: Optional[str] = None) -> Optional[dict]:
    """Load an existing watchlist from a backend id, JSON file, or markers file."""
    from video.choreography import story_card_export

    if watchlist_id:
        return story_card_export.fetch_watchlist(
            watchlist_id, base_url=base_url, access_token=access_token)
    if json_path:
        with open(json_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, list):
            data = {"watchlist": {"name": os.path.splitext(os.path.basename(json_path))[0]},
                    "items": data}
        if not isinstance(data, dict):
            raise ValueError(f"watchlist JSON must be an object/list: {json_path}")
        wl = data.get("watchlist") if isinstance(data.get("watchlist"), dict) else data
        return story_card_export.normalize_watchlist_payload(
            data, wl.get("id") if isinstance(wl, dict) else None)
    if markers_path:
        with open(markers_path, "r", encoding="utf-8") as fh:
            markers = json.load(fh)
        return story_card_export.watchlist_from_markers(markers)
    raise ValueError("provide --watchlist-id, --watchlist-json, or --markers")


def render_watchlist_reel(watchlist: dict, slug: Optional[str] = None,
                          cover_path: Optional[str] = None,
                          image_fetcher=None) -> dict:
    """Render cards + music + slideshow for one existing watchlist payload.

    Returns {"slug", "markers", "cards", "processed_path", "report", "report_path"}.
    """
    from video.choreography import story_card_cards, story_card_export
    from video.edit import watcher
    from video import evaluate as eval_mod

    if not isinstance(watchlist, dict):
        raise ValueError("watchlist payload is missing")
    watchlist = story_card_export.normalize_watchlist_payload(
        watchlist, watchlist.get("id"))
    items = list(watchlist.get("items") or [])
    if not items:
        raise ValueError("watchlist has no resolved items to render")

    resolved_slug = (slug or "").strip() or slugify_list(watchlist.get("name"))
    cards = story_card_cards.prepare_studio_cards(
        resolved_slug, watchlist=watchlist, items=items,
        cover_path=cover_path, image_fetcher=image_fetcher)
    if not cards:
        raise RuntimeError(f"no cards rendered for watchlist {watchlist.get('id')}")

    markers = {
        "capture_type": "story_card",
        "capture_backend": "watchlist",
        "story_card_mode": "studio_slideshow",
        "story_card_dir": story_card_export.cards_dir(resolved_slug),
        "story_card_body_count": len(items),
        "story_card_count": len(cards),
    }
    markers.update(story_card_export.watchlist_marker_fields(watchlist))
    pseudo_raw = f"{resolved_slug}_{watchlist.get('id') or 'list'}.mp4"
    processed_path = watcher._render_story_card_slideshow(
        pseudo_raw, resolved_slug, markers)
    if not processed_path:
        raise RuntimeError("slideshow render failed")

    report = None
    report_path = None
    try:
        report = eval_mod.evaluate_video(
            slug=resolved_slug, capture_type="story_card",
            processed_path=processed_path, raw_path=pseudo_raw,
            markers=markers, story_card_slideshow=True, voiceovers={},
        )
        report_path = eval_mod.save_evaluation_report(report, eval_mod.EVALUATIONS_DIR)
        log.info(eval_mod.format_report_text(report))
    except Exception as exc:
        log.warning("evaluation failed (non-fatal): %s", exc)

    return {
        "slug": resolved_slug,
        "watchlist_name": watchlist.get("name") or "",
        "watchlist_id": watchlist.get("id"),
        "card_count": len(cards),
        "item_count": len(items),
        "cards": cards,
        "markers": markers,
        "processed_path": processed_path,
        "report": report,
        "report_path": report_path,
    }


def upload_and_queue(rendered: dict, *, caption: Optional[str] = None,
                     queue_dir: Optional[str] = None) -> dict:
    """Upload the rendered Reel to R2, generate caption, queue a draft video run."""
    from config import MARKETING_QUEUE_DIR
    from engine.bridge import enqueue_video_run
    from shared.publish import caption_generator, r2_uploader

    slug = rendered["slug"]
    markers = rendered["markers"]
    video_url = r2_uploader.upload(rendered["processed_path"])
    cap = caption if caption is not None else caption_generator.generate(slug)
    report = rendered.get("report") or {}
    metrics = report.get("metrics") or {}
    evaluation = {
        "passed": report.get("passed"),
        "score": report.get("score"),
        "failed_checks": metrics.get("failed_errors", []),
        "failed_warnings": metrics.get("failed_warnings", []),
        "recommendations": [r["code"] for r in report.get("recommendations", [])],
    } if report else None
    run = enqueue_video_run(
        queue_dir or MARKETING_QUEUE_DIR,
        slug=slug,
        caption=cap,
        video_url=video_url,
        video_path=rendered["processed_path"],
        capture_type="story_card",
        title=rendered.get("watchlist_name") or None,
        welcome_moods=markers.get("welcome_moods"),
        welcome_mood_genres=markers.get("welcome_mood_genres"),
        evaluation=evaluation,
    )
    return {"video_url": video_url, "caption": cap, "run": run}


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--watchlist-id", type=int, help="existing backend watchlist id")
    src.add_argument("--watchlist-json", help="saved watchlist JSON payload")
    src.add_argument("--markers", help="markers sidecar that already carries story_watchlist")
    parser.add_argument("--slug", default=None,
                        help="niche/content slug for card folder + caption/music context "
                             "(default: slugified watchlist name)")
    parser.add_argument("--cover", default=None,
                        help="optional existing cover PNG (otherwise render a fallback cover)")
    parser.add_argument("--base-url", default=None, help="backend API base URL override")
    parser.add_argument("--token", default=None,
                        help="Bearer token for a private watchlist (or BINGEWISE_ACCESS_TOKEN)")
    parser.add_argument("--render-only", action="store_true",
                        help="render + evaluate locally only (no R2 upload/caption/queue)")
    parser.add_argument("--caption", default=None, help="caption override for queue draft")
    parser.add_argument("--queue-dir", default=None, help="engine queue dir override")
    parser.add_argument("--json", action="store_true", help="print JSON summary")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(message)s")
    try:
        watchlist = load_watchlist_payload(
            watchlist_id=args.watchlist_id, json_path=args.watchlist_json,
            markers_path=args.markers, base_url=args.base_url,
            access_token=args.token,
        )
    except Exception as exc:
        print(f"error loading watchlist: {exc}", file=sys.stderr)
        return 2
    if not watchlist or not watchlist.get("items"):
        print("error: watchlist not found (or private without --token) or has no items", file=sys.stderr)
        return 2

    rendered = render_watchlist_reel(
        watchlist, slug=args.slug, cover_path=args.cover)
    result = dict(rendered)
    if not args.render_only:
        try:
            result.update(upload_and_queue(
                rendered, caption=args.caption, queue_dir=args.queue_dir))
        except Exception as exc:
            print(f"error during upload/queue: {exc}", file=sys.stderr)
            return 1

    report = result.get("report") or {}
    selection_summary = {
        "file": result["markers"].get("story_card_music"),
        "bpm": result["markers"].get("story_card_music_bpm"),
        "score": result["markers"].get("story_card_music_score"),
        "reasons": result["markers"].get("story_card_music_reasons"),
    }
    summary = {
        "slug": result["slug"],
        "watchlist": result["watchlist_name"],
        "items": result["item_count"],
        "cards": result["card_count"],
        "processed_path": result["processed_path"],
        "music": selection_summary,
        "evaluation": {
            "passed": report.get("passed"), "score": report.get("score"),
            "report_path": result.get("report_path"),
        } if report else None,
        "video_url": result.get("video_url"),
        "caption": result.get("caption"),
        "queue_run_id": (result.get("run") or {}).get("run_id"),
    }
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(f"rendered: {result['processed_path']}")
        print(f"cards: {result['card_count']} (cover + {result['item_count']} items + CTA)")
        print(f"music: {selection_summary['file']} "
              f"(bpm={selection_summary['bpm']}, score={selection_summary['score']}) — "
              f"{selection_summary['reasons']}")
        if report:
            print(f"evaluation: {'PASS' if report.get('passed') else 'FAIL'} "
                  f"score={report.get('score')} report={result.get('report_path')}")
        if result.get("video_url"):
            print(f"R2: {result['video_url']}")
        if summary["queue_run_id"]:
            print(f"queue: {summary['queue_run_id']} (draft; publish with "
                  f"`python3 -m engine --publish-queue`)")
        if args.render_only:
            print("render-only: skipped upload/caption/queue")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
