"""
publisher.py — publish a Marketing Studio run plan through autopublish's
existing, proven video path:

    plan frames -> slideshow Reel (marketing/slideshow.py)
                -> R2 upload (publish/r2_uploader.upload)
                -> Instagram Reel (publish/instagram_publisher.publish)
                -> TikTok (publish/tiktok_publisher.publish, opt-in)

All three publisher functions are injectable; the real ones are imported
lazily so unit tests and plan-only runs need no boto3/Meta/TikTok creds.
Default is Instagram only — matching video/edit/watcher.py, which publishes
Reels and has never wired TikTok into the watcher loop.
"""

from __future__ import annotations

import logging
import os
import tempfile

from slideshow.slideshow import build_slideshow, download_posters

log = logging.getLogger(__name__)


def publish_plan(
    plan: dict,
    *,
    upload=None,
    publish_ig=None,
    publish_tiktok=None,
    include_tiktok: bool = False,
    seconds_per_frame: float = 2.0,
    fetch=None,
) -> dict:
    """Render + upload + publish one plan. Returns {video_url, caption, ...}."""
    size = plan.get("platform_size") or {"width": 1080, "height": 1920}
    frames = plan.get("frames", [])

    workdir = tempfile.mkdtemp(prefix="bw_marketing_pub_")
    downloaded = download_posters(frames, os.path.join(workdir, "posters"), fetch=fetch)
    if not downloaded:
        raise RuntimeError("No frame posters could be downloaded/localized — nothing to publish")
    kept_frames = [f for f, _ in downloaded]
    paths = [p for _, p in downloaded]

    video_path = os.path.join(workdir, "slideshow.mp4")
    build_slideshow(
        kept_frames, paths, video_path,
        width=int(size["width"]), height=int(size["height"]),
        seconds_per_frame=seconds_per_frame,
    )

    if upload is None:
        from shared.publish import r2_uploader

        upload = r2_uploader.upload
    if publish_ig is None:
        from shared.publish import instagram_publisher

        publish_ig = instagram_publisher.publish
    if publish_tiktok is None:
        from shared.publish import tiktok_publisher

        publish_tiktok = tiktok_publisher.publish

    caption = plan.get("caption", "")
    video_url = upload(video_path)
    log.info("Slideshow uploaded: %s", video_url)

    result: dict = {"video_url": video_url, "caption": caption}
    result["instagram_id"] = publish_ig(video_url, caption)
    log.info("Instagram published: %s", result["instagram_id"])
    if include_tiktok:
        result["tiktok_id"] = publish_tiktok(video_url, caption)
        log.info("TikTok published: %s", result["tiktok_id"])
    return result


def publish_queued_run(plan: dict, queue=None, *, include_tiktok: bool = False,
                       provider: str = "direct", **injectables) -> dict:
    """Publish one queued run by media_type, then record status on the queue.

    provider="direct" (default, legacy): slideshow -> publish_plan (renders
      frames, uploads, IG[/TikTok]); video -> R2 unless video_url, then IG[/TikTok].
    provider="buffer": both media types queue to Buffer via
      publish/buffer_publisher (Phase 2 single-scheduler path).
    Injectables: upload / publish_ig / publish_tiktok / fetch / buffer_api /
      upload_media.
    On failure the run is marked failed (with error) and the exception re-raised.
    """
    media_type = plan.get("media_type", "slideshow")
    run_id = plan.get("run_id", "?")
    try:
        if provider == "buffer":
            from shared.publish import buffer_publisher

            result = buffer_publisher.publish_run_via_buffer(
                plan,
                api=injectables.get("buffer_api"),
                upload_media=injectables.get("upload_media"),
            )
        elif media_type == "video":
            upload = injectables.get("upload")
            if upload is None:
                from shared.publish import r2_uploader

                upload = r2_uploader.upload
            publish_ig = injectables.get("publish_ig")
            if publish_ig is None:
                from shared.publish import instagram_publisher

                publish_ig = instagram_publisher.publish
            publish_tiktok = injectables.get("publish_tiktok")
            if publish_tiktok is None:
                from shared.publish import tiktok_publisher

                publish_tiktok = tiktok_publisher.publish

            video_url = plan.get("video_url")
            if not video_url:
                video_path = plan.get("video_path")
                if not video_path or not os.path.exists(video_path):
                    raise RuntimeError(f"video run {run_id} has no video_url and no local video_path")
                video_url = upload(video_path)
            caption = plan.get("caption", "")
            result = {
                "video_url": video_url, "caption": caption,
                "instagram_id": publish_ig(video_url, caption),
            }
            log.info("Video run %s published to Instagram: %s", run_id, result["instagram_id"])
            if include_tiktok:
                result["tiktok_id"] = publish_tiktok(video_url, caption)
        elif media_type == "slideshow":
            result = publish_plan(plan, include_tiktok=include_tiktok, **injectables)
        else:
            raise ValueError(f"unknown media_type {media_type!r} on run {run_id}")
    except Exception as exc:
        if queue is not None:
            queue.set_status(run_id, "failed", error=str(exc))
        raise

    if queue is not None:
        queue.set_status(run_id, "published", **result)
    return result


def publish_all_pending(queue, *, media_type: str | None = None, include_tiktok: bool = False,
                        provider: str = "direct", statuses=("draft",), **injectables) -> list[dict]:
    """Publish pending runs in the queue (scheduled_at order).

    statuses defaults to ("draft",) — the manual CLI publish is itself the
    operator's approval. The Phase 4 scheduler passes ("queued",) so only
    approved runs go out unattended (Phase 6 gate).
    """
    results: list[dict] = []
    pending = [
        run for status in statuses
        for run in queue.list_runs(media_type=media_type, status=status)
    ]
    for run in pending:
        try:
            results.append(publish_queued_run(run, queue=queue, include_tiktok=include_tiktok,
                                              provider=provider, **injectables))
        except Exception as exc:  # per-run failure already recorded on the queue
            log.error("Queued run %s failed: %s", run.get("run_id"), exc)
    return results
