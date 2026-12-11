"""
CLI: python3 -m engine --mode community|anchored|vote [options]

Examples:
    python3 -m engine --mode community --community movies --instance lemmy.world
    python3 -m engine --mode anchored --community moviesuggestions --format TRY_THESE
    python3 -m engine --mode vote --count 12 --format SPOTLIGHT --out plan.json
    python3 -m engine --mode community --community movies --publish [--tiktok]

TMDB_API_KEY is read from config.py/.env (same key the rest of the repo
uses). Without it, items stay unresolved and the plan is still written.
--publish renders the slideshow Reel and ships it via R2 -> Instagram
(--tiktok also posts to TikTok); default is plan-only.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _tmdb_key() -> str:
    try:
        from config import TMDB_API_KEY

        return TMDB_API_KEY or ""
    except Exception:
        return os.getenv("TMDB_API_KEY", "")


def _queue_dir() -> str:
    try:
        from config import MARKETING_QUEUE_DIR

        return MARKETING_QUEUE_DIR
    except Exception:
        return os.getenv("MARKETING_QUEUE_DIR", "./marketing_out/queue")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m engine", description=__doc__)
    parser.add_argument("--mode", choices=["community", "anchored", "vote", "storycards",
                                            "bluesky", "tastedive", "reddit", "reddit-anchored",
                                            "campaign"], default="community")
    parser.add_argument("--slug", default=None, help="campaign mode: niche slug, e.g. neon_cyberpunk")
    parser.add_argument("--query", default=None, help="bluesky/tastedive/reddit mode: search query")
    parser.add_argument("--story-cards-dir", default=None,
                        help="storycards mode: folder of story-card PNG exports (cover first, optional cta*)")
    parser.add_argument("--list-queue", action="store_true", help="List shared engine queue runs and exit")
    parser.add_argument("--publish-queue", action="store_true",
                        help="Publish all draft queue runs (slideshow/video) and exit")
    parser.add_argument("--media-type", choices=["slideshow", "video"], default=None,
                        help="With --publish-queue: only runs of this media_type")
    parser.add_argument("--provider", choices=["direct", "buffer"], default="direct",
                        help="With --publish-queue: direct R2/IG publishers or Buffer scheduler (Phase 2)")
    parser.add_argument("--import-run", default=None,
                        help="Import a Marketing Studio run JSON (SocialPostRun shape) into the queue and exit")
    parser.add_argument("--serve", action="store_true",
                        help="Serve the hosted engine API (marketing/server.py) and exit-ish (blocks)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--static-dir", default=None,
                        help="With --serve: serve the studio Wasm dist from this directory at /")
    parser.add_argument("--schedule-worker", action="store_true",
                        help="Run the due-run scheduler loop (approved runs only by default)")
    parser.add_argument("--interval", type=float, default=60.0, help="Scheduler poll interval seconds")
    parser.add_argument("--allow-drafts", action="store_true",
                        help="With --schedule-worker: also publish unapproved drafts")
    parser.add_argument("--community", default=None, help="Lemmy community (no '!') / reddit subreddit (no 'r/'), e.g. moviesuggestions")
    parser.add_argument("--instance", default=os.getenv("LEMMY_INSTANCE", "lemmy.world"))
    parser.add_argument("--format", default="COUNTDOWN", help="COUNTDOWN|TRY_THESE|SPOTLIGHT|VERSUS|THEME|BUNDLE")
    parser.add_argument("--count", type=int, default=12, help="Vote-aggregate: number of picks")
    parser.add_argument("--min-votes", type=int, default=500, help="Vote-aggregate: vote_count.gte")
    parser.add_argument("--name", default=None, help="Vote-aggregate: watchlist name override")
    parser.add_argument("--deep-link", default=None, help="Watchlist deep link for the CTA frame/caption")
    parser.add_argument("--out", default=None, help="Plan JSON output path (default: marketing_out/<mode>_plan.json)")
    parser.add_argument("--publish", action="store_true", help="Render slideshow and publish via R2 -> Instagram")
    parser.add_argument("--tiktok", action="store_true", help="Also publish to TikTok (with --publish)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    from slideshow.pipeline import MarketingPipeline, PipelineReport
    from shared.post_format import PostFormat
    from slideshow.runs import create_run

    try:
        fmt = PostFormat[args.format.upper()]
    except KeyError:
        parser.error(f"unknown --format {args.format!r} (want one of {[f.name for f in PostFormat]})")

    # Engine queue commands short-circuit the sourcing modes.
    if args.import_run:
        from engine.bridge import RunQueue, import_studio_run

        with open(args.import_run) as fh:
            studio_run = json.load(fh)
        queue = RunQueue(_queue_dir())
        queued = queue.enqueue(import_studio_run(studio_run))
        print(f"imported studio run -> {queued['run_id']} [{queued['media_type']}/{queued['status']}] "
              f"format={queued.get('post_format')} frames={len(queued.get('frames') or [])}")
        return 0

    if args.serve:
        from engine.server import main as serve_main

        return serve_main(["--queue-dir", _queue_dir(), "--host", args.host,
                           "--port", str(args.port), "--static-dir", args.static_dir or ""])

    if args.schedule_worker:
        from engine.bridge import RunQueue
        from engine.scheduler import run_forever

        run_forever(RunQueue(_queue_dir()), interval_seconds=args.interval,
                    provider=args.provider, require_approval=not args.allow_drafts,
                    include_tiktok=args.tiktok)
        return 0

    if args.list_queue or args.publish_queue:
        from engine.bridge import RunQueue
        from engine.publisher import publish_all_pending

        queue = RunQueue(_queue_dir())
        if args.list_queue:
            runs = queue.list_runs()
            print(f"queue={_queue_dir()} runs={len(runs)}")
            for run in runs:
                print(f"  {run.get('run_id')} [{run.get('media_type')}/{run.get('status')}] "
                      f"{run.get('platform', '')} sched={run.get('scheduled_at')} "
                      f"{(run.get('caption') or '')[:60]!r}")
            return 0
        results = publish_all_pending(queue, media_type=args.media_type, include_tiktok=args.tiktok,
                                      provider=args.provider)
        for result in results:
            print(f"  published: {result.get('video_url')} ig={result.get('instagram_id')} "
                  f"tiktok={result.get('tiktok_id', '-')}")
        print(f"published {len(results)} queued run(s)")
        return 0

    if args.mode == "storycards":
        from engine.bridge import RunQueue, new_run_id, story_card_frames
        from slideshow.runs import copy_lines as _copy_lines
        from shared.post_format import PostFormat as _PF

        cards_dir = args.story_cards_dir
        if not cards_dir:
            try:
                from config import MARKETING_STORY_CARDS_DIR

                cards_dir = MARKETING_STORY_CARDS_DIR
            except Exception:
                cards_dir = os.getenv("MARKETING_STORY_CARDS_DIR", "./marketing_out/story_cards")
        frames = story_card_frames(cards_dir)
        body_count = sum(1 for f in frames if f["role"] == "body")
        name = (args.name or "").strip() or os.path.basename(os.path.abspath(cards_dir))
        copy = _copy_lines(fmt, name, body_count)
        preset = fmt.default_platform
        plan = {
            "run_id": new_run_id("slideshow"),
            "media_type": "slideshow",
            "status": "draft",
            "scheduled_at": None,
            "watchlist_name": name,
            "post_format": fmt.name,
            "platform": preset.label,
            "platform_size": {"width": preset.width, "height": preset.height},
            "cover_variant": fmt.default_cover_variant.name,
            "badge_mode": fmt.badge_mode,
            "frame_count": len(frames),
            "body_frame_count": body_count,
            "needs_cta": fmt.needs_cta,
            "copy_lines": copy.to_dict(),
            "frames": frames,
            "media_urls": [f["poster_url"] for f in frames if f.get("poster_url")],
            "deep_link": args.deep_link,
            "caption": copy.headline + (f"\n{args.deep_link}" if args.deep_link else ""),
        }
        queue = RunQueue(_queue_dir())
        queued = queue.enqueue(plan)
        print(f"storycards: {len(frames)} frame(s) from {cards_dir} -> queued run {queued['run_id']}")
        print(f"queue: {_queue_dir()} (publish with --publish-queue)")
        return 0

    if args.mode == "campaign":
        from datetime import date as _date

        from engine.bridge import RunQueue as _RQ
        from engine.campaigns import enqueue_week

        if not args.slug:
            parser.error("--mode campaign requires --slug")
        try:
            start = _date.fromisoformat(args.name) if args.name else None
        except ValueError:
            parser.error(f"--name must be an ISO date (YYYY-MM-DD) for campaign week start, got {args.name!r}")
        runs = enqueue_week(_RQ(_queue_dir()), args.slug, start)
        for run in runs:
            print(f"  queued {run['run_id']} [{run['media_type']}] {run.get('scheduled_at')} "
                  f"{run.get('post_format') or run.get('source_slug')}")
        print(f"campaign {args.slug}: {len(runs)} draft run(s) in {_queue_dir()}")
        return 0

    try:
        from config import BLUESKY_APP_PASSWORD, BLUESKY_HANDLE, TASTEDIVE_API_KEY
        _bsky = (BLUESKY_HANDLE or "", BLUESKY_APP_PASSWORD or "")
        _td_key = TASTEDIVE_API_KEY or ""
    except Exception:
        _bsky, _td_key = ("", ""), ""

    pipeline = MarketingPipeline(tmdb_api_key=_tmdb_key(), tastedive_api_key=_td_key)

    if args.mode == "bluesky":
        report = pipeline.run_bluesky_anchored(args.query or "movies like",
                                                handle=_bsky[0], app_password=_bsky[1])
    elif args.mode == "tastedive":
        try:
            wl = pipeline.build_tastedive_watchlist(args.query or "", name=args.name)
        except ValueError as exc:
            print(f"  error: {exc} (set TASTEDIVE_API_KEY in .env)", file=sys.stderr)
            return 2
        report = PipelineReport(fetched_count=len(wl.items) + len(wl.unresolved_items),
                                passed_gate_count=1, resolved_count=len(wl.items),
                                pending_count=len(wl.unresolved_items), watchlists=[wl])
    elif args.mode == "reddit":
        report = pipeline.run_reddit_community(
            subreddit=args.community or "", query=args.query or "",
            limit=max(1, args.count))
    elif args.mode == "reddit-anchored":
        report = pipeline.run_reddit_anchored(
            subreddit=args.community or "", query=args.query or "",
            limit=max(1, args.count))
    elif args.mode == "vote":
        try:
            watchlist = pipeline.build_vote_aggregate(count=args.count, vote_count_gte=args.min_votes, name=args.name)
        except ValueError as exc:
            print(f"  error: {exc} (set TMDB_API_KEY in .env)", file=sys.stderr)
            return 2
        report = PipelineReport(
            fetched_count=len(watchlist.items), passed_gate_count=1,
            resolved_count=len(watchlist.items), watchlists=[watchlist],
        )
    elif args.mode == "anchored":
        report = pipeline.run_anchored(args.instance, args.community or "movies")
    else:
        report = pipeline.run_community(args.instance, args.community or "movies")

    plans = [create_run(wl, fmt, deep_link=args.deep_link) for wl in report.watchlists]
    out_path = args.out or os.path.join("marketing_out", f"{args.mode}_plan.json")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w") as fh:
        json.dump({"report": report.to_dict(), "plans": plans}, fh, indent=2, ensure_ascii=False)

    print(f"mode={args.mode} fetched={report.fetched_count} gate={report.passed_gate_count} "
          f"resolved={report.resolved_count} pending={report.pending_count} watchlists={len(report.watchlists)}")
    for wl in report.watchlists:
        print(f"  watchlist: {wl.name!r} items={len(wl.items)} unresolved={len(wl.unresolved_items)}")
    for warning in report.warnings:
        print(f"  warning: {warning}")
    print(f"plan written: {out_path} ({len(plans)} run(s), format={fmt.name})")

    if args.publish:
        if not plans:
            print("  --publish: no watchlists to publish", file=sys.stderr)
            return 1
        from engine.publisher import publish_plan

        for plan in plans:
            result = publish_plan(plan, include_tiktok=args.tiktok)
            print(f"  published: {result['video_url']} ig={result.get('instagram_id')} "
                  f"tiktok={result.get('tiktok_id', '-')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
