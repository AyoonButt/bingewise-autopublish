"""
scheduler.py — Phase 4/6 due-run worker: publishes queue runs whose
scheduled time has arrived, with approval gating and bounded retries.

Semantics:
  * A run is DUE when scheduled_at is null (ASAP) or <= now (UTC).
  * Status gate: with require_approval=True (default) only "queued"
    (operator-approved, bridge.RunQueue.approve) runs publish unattended;
    drafts wait. The manual CLI --publish-queue publishes drafts directly.
  * Retries: a failed publish increments run["attempts"]; below
    max_attempts the run goes back to draft with scheduled_at pushed out by
    backoff_minutes * attempts; at the cap it stays "failed" (terminal,
    visible in the UI/queue stats).
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def is_due(run: dict, now: datetime | None = None) -> bool:
    scheduled = _parse_iso(run.get("scheduled_at"))
    if scheduled is None:
        return True
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return scheduled <= now


def run_due_once(queue, *, provider: str = "direct", include_tiktok: bool = False,
                 require_approval: bool = True, max_attempts: int = 3,
                 backoff_minutes: float = 5.0, now: datetime | None = None, **injectables) -> dict:
    from engine.publisher import publish_queued_run

    statuses = ("queued",) if require_approval else ("draft", "queued")
    published: list[str] = []
    retried: list[str] = []
    failed: list[str] = []
    skipped_not_due = 0

    for status in statuses:
        for run in queue.list_runs(status=status):
            if not is_due(run, now):
                skipped_not_due += 1
                continue
            run_id = run.get("run_id", "?")
            try:
                publish_queued_run(run, queue=queue, include_tiktok=include_tiktok,
                                   provider=provider, **injectables)
                published.append(run_id)
            except Exception as exc:
                attempts = int(run.get("attempts", 0) or 0) + 1
                if attempts < max_attempts:
                    retry_at = (now or datetime.now(timezone.utc)) + timedelta(minutes=backoff_minutes * attempts)
                    queue.update(run_id, status="draft", attempts=attempts,
                                 scheduled_at=retry_at.isoformat(), error=str(exc))
                    retried.append(run_id)
                    log.warning("Run %s failed (attempt %d/%d), retry at %s: %s",
                                run_id, attempts, max_attempts, retry_at.isoformat(), exc)
                else:
                    queue.set_status(run_id, "failed", attempts=attempts, error=str(exc))
                    failed.append(run_id)
                    log.error("Run %s failed permanently (attempts=%d): %s", run_id, attempts, exc)
    return {"published": published, "retried": retried, "failed": failed,
            "skipped_not_due": skipped_not_due}


def run_forever(queue, *, interval_seconds: float = 60.0, **kwargs) -> None:
    log.info("Scheduler started (queue=%s interval=%ss)", queue.dir, interval_seconds)
    try:
        while True:
            result = run_due_once(queue, **kwargs)
            if result["published"] or result["retried"] or result["failed"]:
                log.info("Scheduler pass: %s", result)
            time.sleep(interval_seconds)
    except KeyboardInterrupt:
        log.info("Scheduler stopped")
