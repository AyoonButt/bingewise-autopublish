#!/usr/bin/env python3
"""audit_web_niches.py — guest onboarding + Recommended For You audit for the
web lookbook (99 niches).

What it does per niche:
  - opens the REAL web onboarding as a guest (no account creation/deletion)
  - selects the niche's welcome moods, region/language, rating, providers and
    extra subscriptions, and plays the Vibe Check deck
  - stops at Recommended For You and captures the preview titles + genre ids
  - verifies the preview against the niche's target genres and writes a small
    JSON/Markdown report with clear improvement flags

No video is recorded, nothing is uploaded, and no accounts are created. Disk
usage is limited to the report directory (a few MB at most for all 99 niches).

Usage:
  WEB_BASE_URL=http://localhost:3000 python3 scripts/audit_web_niches.py --all
  WEB_BASE_URL=http://localhost:3000 python3 scripts/audit_web_niches.py \
      --slugs shonen_action,anime_romance_feed --concurrency 2
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from config import EVAL_FEED_MATCH_THRESHOLD, TMDB_API_KEY  # noqa: E402
from video.capture.web.web_controller import WebController  # noqa: E402
from video.choreography.web_lookbook_loader import (  # noqa: E402
    all_web_choreographies,
    get_web_choreography,
)
from video.verify_feed import score as score_feed  # noqa: E402
from video.verify_feed import target_genres_for_slug  # noqa: E402

log = logging.getLogger("niche_audit")

RATING_AGES = {"Kids": 0, "Family": 7, "Teen": 13, "Mature": 17, "All": 99}
# Genre ids that are too broad to prove semantic fit on their own (drama,
# comedy, thriller, mystery, action/adventure, soap, family). A preview title
# matching only these is reported as generic rather than truly on-niche.
BROAD_GENRE_IDS = {18, 35, 28, 12, 10759, 10766, 10751}
# Backend virtual genres (9001+). Real TMDB ids above 9000 (Romance 10749,
# Music 10402, War 10752, TV genres 10759-10768) still need taxonomies mapped.
VIRTUAL_GENRE_IDS = {9001, 9002, 9003, 9004, 9005, 9006, 9007, 9008, 9009, 9010, 9011, 9013, 9015}
# Virtual genres that only ever match movies / TV. Drop the impossible side
# before comparing a TV preview (otherwise movie-only tags like Bollywood 9005
# or Music 10402 can never match any TV row and falsely tank specificity).
TV_UNSUPPORTED_GENRE_IDS = {10402, 10770, 9005, 9006, 9007, 9010}

MOVIE_TO_TV_GENRE_IDS = {
    28: [10759], 12: [10759], 14: [10765], 27: [9648, 10765],
    53: [80, 9648], 878: [10765], 10749: [10766, 18],
    10752: [10768], 36: [10768, 18],
    10402: [], 10770: [],
}


def _map_genres_for_tv(ids: list[int]) -> list[int]:
    out: list[int] = []
    for raw in ids:
        try:
            gid = int(raw)
        except Exception:
            continue
        if gid in VIRTUAL_GENRE_IDS:
            mapped = [] if gid in TV_UNSUPPORTED_GENRE_IDS else [gid]
        else:
            mapped = MOVIE_TO_TV_GENRE_IDS.get(gid, [gid])
        for m in mapped:
            if m not in out:
                out.append(m)
    return out


PROVIDER_ALIASES = {
    "viki": "rakuten viki",
    "paramount+": "paramount plus",
    "max": "hbo max",
}


def _norm_provider(name: str) -> str:
    text = str(name or "").strip().lower()
    text = text.replace("disney+", "disney plus")
    text = text.replace("paramount+", "paramount plus")
    if text.startswith("amazon prime"):
        text = "amazon prime video"
    text = re.sub(r"\s+", " ", text)
    return PROVIDER_ALIASES.get(text, text)


def _state_from_localstorage(web) -> dict:
    """Read the persisted zustand onboarding store from the page."""
    try:
        raw = web.page.evaluate(
            "() => { try { return JSON.parse(localStorage.getItem('bingewise-onboarding') || 'null'); } catch (e) { return null; } }"
        )
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    state = raw.get("state") if isinstance(raw.get("state"), dict) else raw
    return state if isinstance(state, dict) else {}


def _collect_recommended_items(choreo, payloads: list) -> list[dict]:
    """Dedup preview posts from the captured /recommendations/preview JSON."""
    items: list[dict] = []
    seen: set = set()
    for payload in payloads or []:
        for post in choreo._posts_from_payload(payload):
            if not isinstance(post, dict):
                continue
            title = str(post.get("title") or post.get("name") or "").strip()
            if not title:
                continue
            key = post.get("tmdbId") or post.get("tmdb_id") or title.lower()
            if key in seen:
                continue
            seen.add(key)
            gids = list(choreo._genre_ids_of(post))
            virtual = post.get("virtualGenreIds") or post.get("virtual_genre_ids") or []
            for gid in virtual:
                try:
                    gval = int(gid)
                except Exception:
                    continue
                if gval not in gids:
                    gids.append(gval)
            items.append({
                "title": title,
                "genres": gids,
                "media_type": post.get("type") or post.get("mediaType"),
                "tmdb_id": post.get("tmdbId") or post.get("tmdb_id"),
                "vote_average": post.get("voteAverage"),
            })
    return items


def _attach_preview_capture(web, sink: list) -> None:
    """Capture /recommendations/preview responses with their media type."""
    def _on_response(resp):
        try:
            if "/recommendations/preview" in resp.url and resp.ok:
                media = "tv" if re.search(r"[?&]mediaType=tv\b", resp.url) else "movie"
                sink.append({"media_type": media, "payload": resp.json()})
        except Exception:
            pass
    try:
        web.page.on("response", _on_response)
    except Exception as exc:
        log.warning("Could not attach preview response listener: %s", exc)


def _collect_recommended_by_media(choreo, responses: list) -> tuple[list[dict], list[dict]]:
    """Split captured preview responses into deduped movie/TV lists."""
    by_media: dict[str, list[dict]] = {"movie": [], "tv": []}
    seen: dict[str, set] = {"movie": set(), "tv": set()}
    for entry in responses or []:
        if isinstance(entry, dict) and "payload" in entry:
            media = entry.get("media_type") if entry.get("media_type") in ("movie", "tv") else "movie"
            payloads = [entry.get("payload")]
        else:
            media = "movie"
            payloads = [entry]
        for item in _collect_recommended_items(choreo, payloads):
            item["media_type"] = media
            key = item.get("tmdb_id") or item["title"].lower()
            if key in seen[media]:
                continue
            seen[media].add(key)
            by_media[media].append(item)
    return by_media["movie"], by_media["tv"]


def _score_items(items: list[dict], targets: list[int], threshold: float) -> dict:
    raw_titles = " | ".join(
        f"{item['title']} [{','.join(str(g) for g in item.get('genres') or [])}]"
        for item in items
    )
    score = score_feed({"feed_titles": raw_titles}, targets) if (items and targets) else {
        "total": len(items), "matched": 0, "rate": 0.0, "matches": [], "misses": [],
    }
    return {
        "count": len(items),
        "feed_titles": raw_titles,
        "target_genres": targets,
        "matched": score.get("matched", 0),
        "total": score.get("total", len(items)),
        "rate": round(float(score.get("rate") or 0.0), 4),
        "threshold": threshold,
        "match_pass": bool(items and targets and score["rate"] >= threshold),
        "matches": score.get("matches", []),
        "misses": score.get("misses", []),
    }


def _specific_match(items: list[dict], specific_targets: list[int]) -> dict:
    if not specific_targets:
        return {"matched": 0, "total": len(items), "rate": None}
    spec = set(specific_targets)
    matched = sum(1 for item in items if set(item.get("genres") or []) & spec)
    total = len(items)
    return {
        "matched": matched,
        "total": total,
        "rate": round(matched / total, 4) if total else None,
    }


_ANCHOR_NEIGHBOR_CACHE: dict[str, list[str]] = {}


def _anchor_type(key: str) -> Optional[str]:
    parts = str(key or "").strip().split(":", 1)
    if len(parts) != 2 or not parts[0].isdigit():
        return None
    media = parts[1].strip().lower()
    return media if media in ("movie", "tv") else None


def _anchor_neighbors_by_type(anchor_keys: list[str], api_key: Optional[str] = None) -> dict[str, set[str]]:
    """Resolve TMDB recommendation neighborhoods for anchor titles (cached per anchor)."""
    key_value = api_key or os.getenv("TMDB_API_KEY") or TMDB_API_KEY
    out: dict[str, set[str]] = {"movie": set(), "tv": set()}
    if not key_value:
        return out
    import urllib.parse
    import urllib.request
    for raw in anchor_keys:
        media = _anchor_type(raw)
        if not media:
            continue
        tmdb_id = str(raw).strip().split(":", 1)[0]
        cache_key = f"{tmdb_id}:{media}"
        keys = _ANCHOR_NEIGHBOR_CACHE.get(cache_key)
        if keys is None:
            keys = []
            for endpoint in ("recommendations", "similar"):
                url = (
                    f"https://api.themoviedb.org/3/{media}/{tmdb_id}/{endpoint}"
                    f"?api_key={urllib.parse.quote(key_value)}&language=en-US"
                )
                try:
                    with urllib.request.urlopen(url, timeout=15) as resp:
                        payload = json.load(resp)
                    results = payload.get("results") or []
                    keys = [
                        f"{item.get('id')}:{media}"
                        for item in results[:20]
                        if isinstance(item, dict) and item.get("id")
                    ]
                    if keys:
                        break
                except Exception as exc:
                    log.warning("Anchor neighborhood lookup failed for %s: %s", cache_key, exc)
            _ANCHOR_NEIGHBOR_CACHE[cache_key] = keys
        out[media].update(keys)
    anchors = set(anchor_keys)
    for media in out:
        out[media] -= anchors
    return out


def _anchor_match(items: list[dict], neighbor_keys: set[str], anchor_keys: set[str]) -> dict:
    if not neighbor_keys:
        return {"matched": 0, "total": len(items), "rate": None}
    matched = 0
    for item in items:
        key = f"{item.get('tmdb_id')}:{str(item.get('media_type') or '').lower()}"
        if key in neighbor_keys and key not in anchor_keys:
            matched += 1
    total = len(items)
    return {
        "matched": matched,
        "total": total,
        "rate": round(matched / total, 4) if total else None,
    }


def _dom_preview_titles(web) -> list[str]:
    """Fallback scrape of the Recommended For You grid titles."""
    selectors = (
        "div.grid.grid-cols-3 p.line-clamp-2",
        "div.grid.grid-cols-3 > div p:nth-of-type(1)",
    )
    for selector in selectors:
        try:
            loc = web.page.locator(selector)
            titles = [t.strip() for t in loc.all_inner_texts() if t.strip()]
            if titles:
                return titles
        except Exception:
            continue
    return []


def _wait_for_recommended(web, choreo, preview_responses: list,
                          timeout_s: float = 45.0) -> tuple[list[dict], list[dict], list[str]]:
    """Wait for the Recommended For You preview to finish loading, retrying
    once via its own button if the first preview request failed."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            url = web.page.url
        except Exception:
            url = ""
        if "/onboarding/recommended-for-you" not in url:
            # _step_taste_calibration already gave calibration its chance to
            # auto-advance; if it is still stuck there, force the preview route
            # instead of idling for the full 45s deadline.
            try:
                web.goto("/onboarding/recommended-for-you")
            except Exception:
                pass
            web.wait(0.5)
            continue
        try:
            skeleton = web.page.locator(
                '[aria-label="Loading your recommendations"]').count() > 0
        except Exception:
            skeleton = False
        try:
            heading = web.page.get_by_text("Recommended For You", exact=False).count() > 0
        except Exception:
            heading = False
        try:
            failed = (
                web.page.get_by_text("Failed to load preview", exact=False).count() > 0
                or web.page.get_by_text("No preview available", exact=False).count() > 0
                or web.page.get_by_role("button", name="Try again").count() > 0
            )
        except Exception:
            failed = False
        if heading and not skeleton and (len(preview_responses) >= 2 or failed):
            web.wait(0.6)
            break
        web.wait(0.4)

    # Give the response listeners a final moment to flush both preview calls.
    web.wait(0.5)
    movie_items, tv_items = _collect_recommended_by_media(choreo, preview_responses)
    if not (movie_items or tv_items):
        # Retry: click the page's own Try again button if present, otherwise
        # reload Recommended For You once (transient backend/rate-limit/network).
        try:
            before = len(preview_responses)
            retried = False
            retry = web.page.get_by_role("button", name="Try again")
            if retry.count() > 0 and retry.first.is_visible():
                retry.first.click(timeout=1500)
                retried = True
            else:
                web.goto("/onboarding/recommended-for-you")
                web.wait(0.6)
                retried = True
            if retried:
                retry_deadline = time.time() + 22.0
                while time.time() < retry_deadline:
                    try:
                        skeleton = web.page.locator(
                            '[aria-label="Loading your recommendations"]').count() > 0
                    except Exception:
                        skeleton = False
                    if not skeleton and len(preview_responses) - before >= 2:
                        web.wait(0.6)
                        break
                    if not skeleton and time.time() > retry_deadline - 17.0:
                        # one media response is enough; give it a short settle
                        if len(preview_responses) > before:
                            web.wait(0.6)
                            break
                    web.wait(0.5)
                movie_items, tv_items = _collect_recommended_by_media(
                    choreo, preview_responses)
        except Exception:
            pass
    dom_titles = _dom_preview_titles(web)
    return movie_items, tv_items, dom_titles

def _audit_one(slug: str, threshold: float) -> dict:
    started = time.time()
    result: dict = {
        "slug": slug,
        "genre_prompt": "",
        "status": "FAIL",
        "flags": [],
        "duration_s": 0.0,
        "onboarding": {},
        "recommended": {},
        "error": None,
    }
    preview_responses: list = []
    web: Optional[WebController] = None
    try:
        choreo = get_web_choreography(slug)
        result["genre_prompt"] = choreo.genre_prompt
        web = WebController(run_id=f"audit_{slug}_{int(time.time())}")
        web.start(record=False)
        choreo._recording_start = web._start_time
        choreo.capture_markers["recording_start"] = 0.0

        # Guest onboarding path: never calls _register (no account created).
        web.goto("/onboarding")
        web.wait(1.0)
        choreo._preset_consent(web)
        # Attach before onboarding so Recommended For You preview responses
        # (movie + TV) are captured separately.
        _attach_preview_capture(web, preview_responses)

        choreo._step_welcome(web)
        choreo._step_region_language(web)
        choreo._step_ratings(web)
        choreo._step_streaming(web)
        choreo._step_vibe_check(web)
        choreo._step_taste_calibration(web)

        movie_items, tv_items, dom_titles = _wait_for_recommended(
            web, choreo, preview_responses)
        items = movie_items + tv_items
        state = _state_from_localstorage(web)
        markers = dict(choreo.capture_markers or {})

        expected_moods = list(choreo.MOODS or [])
        selected_moods = [m.strip() for m in str(markers.get("welcome_moods") or "").split(",") if m.strip()]
        mood_genres = []
        for part in str(markers.get("welcome_mood_genres") or "").split(","):
            part = part.strip()
            if part.isdigit():
                mood_genres.append(int(part))
        expected_rating_age = RATING_AGES.get(choreo.CONTENT_RATING)
        try:
            actual_rating = int(state.get("contentRating")) if state.get("contentRating") is not None else None
        except Exception:
            actual_rating = None

        provider_details = state.get("selectedProvidersDetails") or []
        selected_provider_names = []
        if isinstance(provider_details, list):
            for entry in provider_details:
                if isinstance(entry, dict):
                    name = entry.get("providerName") or entry.get("name")
                    if name:
                        selected_provider_names.append(str(name))
        selected_norm = {_norm_provider(n) for n in selected_provider_names}
        expected_providers = []
        for name in list(choreo.STREAMING_SERVICES or []) + list(choreo.ADDITIONAL_SUBSCRIPTIONS or []):
            if name and _norm_provider(name) not in {_norm_provider(x) for x in expected_providers}:
                expected_providers.append(name)
        missing_providers = [
            name for name in expected_providers
            if _norm_provider(name) not in selected_norm
        ]

        decisions_raw = str(markers.get("vibe_decisions") or "")
        decisions = [p.strip() for p in decisions_raw.split("|") if p.strip()]
        like_count = sum(1 for d in decisions if d.endswith(":like"))
        active_provider_ids = state.get("orderedSelectedProviders") or state.get("selectedProviders") or []

        store_pref = sorted(
            int(g) for g in (state.get("preferredGenres") or [])
            if isinstance(g, (int, float)) and int(g) > 0)
        targets = store_pref or target_genres_for_slug(slug)
        tv_targets = _map_genres_for_tv(targets)
        movie_score = _score_items(movie_items, targets, threshold)
        tv_score = _score_items(tv_items, tv_targets, threshold)
        total_count = movie_score["total"] + tv_score["total"]
        total_matched = movie_score["matched"] + tv_score["matched"]
        overall = {
            "count": len(items),
            "feed_titles": " | ".join(x for x in (movie_score["feed_titles"], tv_score["feed_titles"]) if x),
            "target_genres": targets,
            "matched": total_matched,
            "total": total_count,
            "rate": round(total_matched / total_count, 4) if total_count else 0.0,
            "threshold": threshold,
            "match_pass": bool(total_count and total_matched / total_count >= threshold),
            "matches": list(movie_score["matches"]) + list(tv_score["matches"]),
            "misses": list(movie_score["misses"]) + list(tv_score["misses"]),
        }
        specific_targets = sorted(set(targets) - BROAD_GENRE_IDS)
        tv_specific_targets = sorted(set(tv_targets) - BROAD_GENRE_IDS)
        movie_specific = _specific_match(movie_items, specific_targets)
        tv_specific = _specific_match(tv_items, tv_specific_targets)
        overall_specific = _specific_match(items, specific_targets)
        anchor_keys = [str(k) for k in (getattr(choreo, "ANCHOR_TMDB_KEYS", []) or [])]
        anchor_types = {t for t in (_anchor_type(k) for k in anchor_keys) if t}
        anchor_neighbors = _anchor_neighbors_by_type(anchor_keys) if anchor_keys else {"movie": set(), "tv": set()}
        movie_anchor = (
            _anchor_match(movie_items, anchor_neighbors.get("movie", set()), set(anchor_keys))
            if "movie" in anchor_types else {"matched": 0, "total": len(movie_items), "rate": None}
        )
        tv_anchor = (
            _anchor_match(tv_items, anchor_neighbors.get("tv", set()), set(anchor_keys))
            if "tv" in anchor_types else {"matched": 0, "total": len(tv_items), "rate": None}
        )
        score = overall
        match_pass = overall["match_pass"]

        result["onboarding"] = {
            "moods_expected": expected_moods,
            "moods_selected": selected_moods,
            "mood_genres": mood_genres,
            "mood_genres_in_store": sorted(
                g for g in (state.get("preferredGenres") or []) if isinstance(g, (int, float))
            ),
            "store_preferred_genres": sorted(
                g for g in (state.get("preferredGenres") or []) if isinstance(g, (int, float))
            ),
            "store_vibe_liked_genres": sorted(
                g for g in (state.get("vibeLikedGenres") or []) if isinstance(g, (int, float))
            ),
            "store_vibe_soft_avoided_genres": sorted(
                g for g in (state.get("vibeSoftAvoidedGenres") or [])
                if isinstance(g, (int, float))
            ),
            "store_liked_tmdb_keys": list(state.get("vibeLikedTmdbKeys") or []),
            "store_disliked_tmdb_keys": list(state.get("vibeDislikedTmdbKeys") or []),
            "rating_expected": choreo.CONTENT_RATING,
            "rating_actual_age": actual_rating,
            "providers_expected": expected_providers,
            "providers_selected": selected_provider_names,
            "providers_missing": missing_providers,
            "provider_ids": active_provider_ids,
            "vibe_decisions": decisions_raw,
            "vibe_liked_genres": markers.get("vibe_liked_genres") or "",
            "vibe_empty": bool(markers.get("vibe_empty")),
            "vibe_like_count": like_count,
            "seed_search_likes_configured": bool(choreo.SEED_SEARCH_LIKES),
            "seed_search_likes_skipped_guest": bool(choreo.SEED_SEARCH_LIKES),
        }
        result["recommended"] = {
            "count": len(items),
            "items": items,
            "movie_items": movie_items,
            "tv_items": tv_items,
            "dom_titles": dom_titles,
            "feed_titles": overall["feed_titles"],
            "target_genres": targets,
            "matched": overall["matched"],
            "total": overall["total"],
            "rate": overall["rate"],
            "threshold": threshold,
            "match_pass": match_pass,
            "matches": overall["matches"],
            "misses": overall["misses"],
            "movie": movie_score,
            "tv": tv_score,
            "tv_target_genres": tv_targets,
            "specific_targets": specific_targets,
            "tv_specific_targets": tv_specific_targets,
            "specific": overall_specific,
            "movie_specific": movie_specific,
            "tv_specific": tv_specific,
            "anchor_keys": anchor_keys,
            "anchor_neighbors": {k: len(v) for k, v in anchor_neighbors.items()},
            "movie_anchor": movie_anchor,
            "tv_anchor": tv_anchor,
        }

        flags: list[str] = []
        missing_moods = [m for m in expected_moods if m not in selected_moods]
        if missing_moods:
            flags.append("mood_not_selected:" + ",".join(missing_moods))
        if expected_rating_age is not None and actual_rating != expected_rating_age:
            flags.append(f"rating_mismatch:{choreo.CONTENT_RATING}!=age{actual_rating}")
        if missing_providers:
            flags.append("provider_not_selected:" + ",".join(missing_providers))
        if not decisions:
            flags.append("vibe_empty")
        elif like_count == 0:
            flags.append("vibe_no_likes")
        if not items:
            flags.append("preview_empty")
        elif not match_pass:
            flags.append(
                f"preview_match_low:{overall.get('matched', 0)}/{overall.get('total', len(items))}"
                f"<{threshold:.0%}")
        has_specific = bool(specific_targets or tv_specific_targets or anchor_keys)
        if not has_specific and items:
            flags.append("broad_target_config")
        elif items:
            if movie_items and specific_targets and movie_specific.get("rate") is not None and movie_specific["rate"] < threshold:
                flags.append(
                    f"preview_movie_specific_low:{movie_specific['matched']}/{movie_specific['total']}"
                    f"<{threshold:.0%}")
            if tv_items and tv_specific_targets and tv_specific.get("rate") is not None and tv_specific["rate"] < threshold:
                flags.append(
                    f"preview_tv_specific_low:{tv_specific['matched']}/{tv_specific['total']}"
                    f"<{threshold:.0%}")
            if movie_items and "movie" in anchor_types and movie_anchor.get("rate") is not None and movie_anchor["rate"] < threshold:
                flags.append(
                    f"preview_movie_anchor_low:{movie_anchor['matched']}/{movie_anchor['total']}"
                    f"<{threshold:.0%}")
            if tv_items and "tv" in anchor_types and tv_anchor.get("rate") is not None and tv_anchor["rate"] < threshold:
                flags.append(
                    f"preview_tv_anchor_low:{tv_anchor['matched']}/{tv_anchor['total']}"
                    f"<{threshold:.0%}")
        result["flags"] = flags

        if not items:
            result["status"] = "FAIL"
        elif flags:
            result["status"] = "NEEDS_TUNING"
        else:
            result["status"] = "PASS"
    except Exception as exc:
        result["status"] = "FAIL"
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["flags"] = list(result.get("flags") or []) + ["exception"]
        log.warning("Audit failed for %s: %s", slug, result["error"])
    finally:
        if web is not None:
            try:
                web.close()
            except Exception:
                pass
    result["duration_s"] = round(time.time() - started, 2)
    return result


def _write_reports(results: list[dict], report_dir: str, started_at: str,
                   threshold: float) -> tuple[str, str]:
    os.makedirs(report_dir, exist_ok=True)
    niches_dir = os.path.join(report_dir, "niches")
    os.makedirs(niches_dir, exist_ok=True)
    for res in results:
        path = os.path.join(niches_dir, f"{res['slug']}.json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, path)

    counts = {"PASS": 0, "NEEDS_TUNING": 0, "FAIL": 0}
    for res in results:
        counts[res["status"]] = counts.get(res["status"], 0) + 1
    summary = {
        "started_at": started_at,
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "mode": "guest_onboarding_recommended_for_you_no_account_no_r2",
        "threshold": threshold,
        "total": len(results),
        "counts": counts,
        "results": results,
    }
    summary_json = os.path.join(report_dir, "summary.json")
    with open(summary_json, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, ensure_ascii=False)

    lines = [
        "# Web niche onboarding audit",
        "",
        f"- Mode: guest onboarding → **Recommended For You** preview only (no accounts, no video, no R2)",
        f"- Started: {started_at} · Finished: {summary['finished_at']}",
        f"- Total: **{len(results)}** · PASS: **{counts.get('PASS', 0)}** · "
        f"NEEDS_TUNING: **{counts.get('NEEDS_TUNING', 0)}** · FAIL: **{counts.get('FAIL', 0)}**",
        f"- Feed match threshold: {threshold:.0%}",
        "- `target` = overlap with any niche target genre; `specific` = overlap with target genres excluding broad tags "
        "(Drama, Comedy, Action, Adventure, Action & Adventure, Soap, Family). Movie and TV previews are scored separately.",
        "",
        "## Needs improvement (grouped by flag)",
        "",
    ]
    flag_groups: dict[str, list[dict]] = {}
    for res in results:
        if res["status"] == "PASS":
            continue
        for flag in res.get("flags") or ["unknown"]:
            key = flag.split(":", 1)[0]
            flag_groups.setdefault(key, []).append(res)
    if not flag_groups:
        lines.append("_None — all niches passed._")
    else:
        for key in sorted(flag_groups):
            group = flag_groups[key]
            lines.append(f"### `{key}` ({len(group)})")
            for res in group:
                rec = res.get("recommended") or {}
                ob = res.get("onboarding") or {}
                flag_text = ", ".join(res.get("flags") or [])
                detail = res.get("error") or (
                    f"match {rec.get('matched', 0)}/{rec.get('total', 0)} "
                    f"({float(rec.get('rate') or 0):.0%})"
                )
                if rec.get("misses"):
                    detail += "; misses: " + ", ".join(rec["misses"][:4])
                if ob.get("providers_missing"):
                    detail += "; providers missing: " + ", ".join(ob["providers_missing"])
                lines.append(f"- **{res['slug']}** — {detail} · flags: `{flag_text}`")
            lines.append("")

    movie_spec_ok = sum(1 for r in results
                        if (r.get("recommended") or {}).get("movie_specific", {}).get("rate") is not None
                        and r["recommended"]["movie_specific"]["rate"] >= threshold)
    tv_spec_ok = sum(1 for r in results
                     if (r.get("recommended") or {}).get("tv_specific", {}).get("rate") is not None
                     and r["recommended"]["tv_specific"]["rate"] >= threshold)
    lines += [
        f"- Semantic (specific-genre) match ≥{threshold:.0%}: "
        f"**movie preview {movie_spec_ok}/{len(results)}** · **TV preview {tv_spec_ok}/{len(results)}**",
        "",
        "## All niches",
        "",
        "| # | Slug | Status | Target M/T | Specific M/T | Providers | Recommended preview | Flags |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for idx, res in enumerate(results, start=1):
        rec = res.get("recommended") or {}
        ob = res.get("onboarding") or {}
        def _pct(d):
            return f"{float(d.get('rate') or 0):.0%}" if d.get("total") else "—"
        target_pair = f"{_pct(rec.get('movie') or {})} / {_pct(rec.get('tv') or {})}"
        specific_pair = f"{_pct(rec.get('movie_specific') or {})} / {_pct(rec.get('tv_specific') or {})}"
        providers = len(ob.get("providers_selected") or [])
        titles = rec.get("matches") or [i.get("title") for i in (rec.get("items") or [])]
        titles_text = ", ".join(titles[:3]) if titles else "—"
        if rec.get("count") and len(titles) > 3:
            titles_text += "…"
        flags_text = ", ".join(res.get("flags") or []) or res.get("error") or "—"
        lines.append(
            f"| {idx} | `{res['slug']}` | **{res['status']}** | {target_pair} | "
            f"{specific_pair} | {providers} | {titles_text} | {flags_text} |"
        )
    summary_md = os.path.join(report_dir, "summary.md")
    with open(summary_md, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return summary_json, summary_md


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Guest onboarding Recommended-For-You audit for web niches")
    parser.add_argument("--all", action="store_true", help="Audit all web lookbook niches")
    parser.add_argument("--slugs", default=None, help="Comma-separated niche slugs (overrides --all)")
    parser.add_argument("--concurrency", type=int, default=2, help="Parallel browser contexts (default 2, max 4)")
    parser.add_argument("--report-dir", default=None,
                        help="Report directory (default logs/niche_audit/<timestamp>)")
    parser.add_argument("--threshold", type=float, default=EVAL_FEED_MATCH_THRESHOLD,
                        help="Feed/preview target-genre match threshold (default from config)")
    parser.add_argument("--verbose", action="store_true", help="Show detailed browser choreography logs")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.ERROR,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.slugs:
        slugs = [s.strip() for s in args.slugs.split(",") if s.strip()]
    elif args.all:
        slugs = [c.name for c in all_web_choreographies()]
    else:
        parser.error("pass --all or --slugs slug1,slug2")
    if not slugs:
        parser.error("no slugs selected")
    # Validate slugs up front so a typo fails fast instead of after a long run.
    for slug in slugs:
        get_web_choreography(slug)

    concurrency = max(1, min(int(args.concurrency or 1), 4, len(slugs)))
    started_at = datetime.now().isoformat(timespec="seconds")
    report_dir = args.report_dir or os.path.join(
        "logs", "niche_audit", datetime.now().strftime("%Y%m%d_%H%M%S"))

    print(f"Auditing {len(slugs)} web niche(s) — guest onboarding → Recommended For You "
          f"(no accounts, no video, no R2), concurrency={concurrency}")
    results_by_slug: dict[str, dict] = {}
    done = 0
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futs = {pool.submit(_audit_one, slug, args.threshold): slug for slug in slugs}
        for fut in as_completed(futs):
            slug = futs[fut]
            try:
                res = fut.result()
            except Exception as exc:
                res = {
                    "slug": slug, "genre_prompt": "", "status": "FAIL",
                    "flags": ["exception"], "duration_s": 0.0,
                    "onboarding": {}, "recommended": {},
                    "error": f"{type(exc).__name__}: {exc}",
                }
            results_by_slug[slug] = res
            done += 1
            rec = res.get("recommended") or {}
            rate = f"{float(rec.get('rate') or 0):.0%}" if rec.get("count") else "—"
            flags = ",".join(res.get("flags") or []) or res.get("error") or ""
            print(f"[{done}/{len(slugs)}] {res['status']:<12} {slug:<28} "
                  f"match={rate:<4} ({res['duration_s']:.1f}s) {flags}", flush=True)

    ordered = [results_by_slug[s] for s in slugs if s in results_by_slug]
    summary_json, summary_md = _write_reports(ordered, report_dir, started_at, args.threshold)
    counts = {"PASS": 0, "NEEDS_TUNING": 0, "FAIL": 0}
    for res in ordered:
        counts[res["status"]] = counts.get(res["status"], 0) + 1
    print(f"\nDone: total={len(ordered)} PASS={counts['PASS']} "
          f"NEEDS_TUNING={counts['NEEDS_TUNING']} FAIL={counts['FAIL']}")
    print(f"Markdown report: {summary_md}")
    print(f"JSON report:     {summary_json}")
    return 0 if counts["FAIL"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
