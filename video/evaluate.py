"""
evaluate.py — per-video expectation checks for every processed pipeline output.

Every video rendered by video/edit/watcher.py is evaluated against the
expectations for its capture type after processing and before
upload/publish:

  reaction_reveal  (legacy type1) onboarding payoff + feed/explore, early
                    reveal, captions, transition, end card, niche feed match
  story_card       (legacy type2) output-first story-card artifact slideshow
                    (cards exported, no sheet fallback, duration in range)
  silent_reveal    (legacy type3) same payoff as reaction_reveal, no TTS
                    voiceover cues, music bed retained
  shared_watchlist (legacy type4) dual-account Format B (recipient + updater
                    markers, 3-slot edit, seeded watchlist/hero title)
  search_save      (legacy type5) search -> detail -> save/track payoff
                    (search window markers, clipped duration)

Each report contains:
  - checks[]: id, category (technical/capture/processing/content), severity
    (error|warning), passed, expected, actual, detail, recommendation
  - metrics: duration/resolution/fps/audio/feed match/etc.
  - recommendations[]: deduplicated improvement actions grouped by area
    (capture, processing, config) with affected check ids and suggested fields
  - passed / score

Reports are saved per run (default ./logs/evaluations/) and can be aggregated
with `python3 video/evaluate.py --report`, which turns repeated failures into
concrete capture/processing/config feedback (fields to tune, which niches/types
need attention).

CLI:
  python3 video/evaluate.py --video processed_videos/foo.mp4 \
      --markers incoming_videos/foo.markers.json --slug anime_feed \
      --capture-type reaction_reveal [--updater-markers ...] [--json] [--save]
  python3 video/evaluate.py --report [--eval-dir logs/evaluations] [--json]
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import EVAL_FEED_MATCH_THRESHOLD, EVALUATIONS_DIR, REACTION_REVEAL_EDIT_VARIANT  # noqa: E402
from shared.capture_types import capture_type_choices, normalize_capture_type  # noqa: E402
from video.verify_feed import score as score_feed  # noqa: E402
from video.verify_feed import target_genres_for_slug  # noqa: E402

try:
    from video.edit.niche_styler import (
        MUTED_EXPLORE_CAPTION,
        MUTED_FEED_CAPTION,
        MUTED_REVEAL_CAPTION,
        TYPE5_ACTION_CAPTION,
    )
except Exception:  # pragma: no cover - defensive if optional media deps missing
    MUTED_REVEAL_CAPTION = "Your picks, in two taps."
    MUTED_FEED_CAPTION = "Your feed, built from your picks."
    MUTED_EXPLORE_CAPTION = "Your trailer feed, built from your picks."
    TYPE5_ACTION_CAPTION = "Found it. Saved it."

SCHEMA_VERSION = 1

# Content-plan duration windows (seconds) per capture type.
TYPE_DURATION_RANGES = {
    "reaction_reveal": (7.0, 20.0),
    "story_card": (6.0, 600.0),
    "silent_reveal": (7.0, 20.0),
    "shared_watchlist": (10.0, 20.0),
    "search_save": (5.0, 15.0),
}

TYPE_LABELS = {
    "reaction_reveal": "Reaction -> Recommended reveal -> feed",
    "story_card": "Output-first story-card slideshow artifact",
    "silent_reveal": "Silent visual-only reveal",
    "shared_watchlist": "Collaborative shared watchlist (Format B)",
    "search_save": "Search -> detail -> save/track payoff",
}

# Canonical improvement actions. `fields` are lookbook/capture/processor knobs.
REC_CATALOG = {
    "video_missing": ("processing", "Rendered output is missing or unreadable; inspect watcher/ffmpeg logs.", []),
    "video_resolution": ("processing", "Output is not portrait 9:16; check ffmpeg_processor crop/scale settings.", []),
    "video_fps": ("processing", "Output fps drifted outside 24-60; verify capture/crop fps normalization.", []),
    "no_audio": ("processing", "Rendered video has no audio stream; verify music/TTS mux in ffmpeg_processor.", ["music_path"]),
    "duration_out_of_range": ("capture", "Output length is outside the type window; adjust scroll counts/payoff hold or clip windows.", ["feed_scrolls", "explore_scrolls", "include_onboarding_payoff"]),
    "markers_missing": ("capture", "Markers sidecar is missing; capture run did not write/attach timing metadata.", []),
    "capture_type_mismatch": ("capture", "Markers capture_type disagrees with the processed type; select the same --capture-type at capture and processing.", []),
    "account_cleanup": ("capture", "Throwaway account cleanup was not confirmed; check delete/API cleanup paths.", []),
    "welcome_moods_missing": ("capture", "Welcome mood selection was not recorded; verify mood tiles/labels on the welcome screen and niche moods config.", ["moods"]),
    "onboarding_payoff_missing": ("capture", "Recommended-For-You reveal markers are missing; verify onboarding completion and include_onboarding_payoff.", ["include_onboarding_payoff"]),
    "vibe_missing": ("capture", "Vibe Check produced no decisions; verify deck action selectors/keywords and timeouts.", ["vibe_like_keywords", "vibe_avoid_keywords"]),
    "vibe_stall": ("capture", "Vibe Check capture window was unusually long (stalled on hidden/deck-complete actions); check deck completion detection.", []),
    "feed_missing": ("capture", "Feed capture markers/audit are missing; verify feed navigation and recording window.", ["feed_scrolls"]),
    "feed_match_low": ("config", "First feed refresh does not match the niche enough; tune taste inputs then recapture.", ["moods", "vibe_like_keywords", "preferred_genre_ids", "streaming_services", "additional_subscriptions", "seed_search_likes"]),
    "hook_missing": ("capture", "No hook beat/hook clip detected; add assets/hooks/<slug>_hook.mp4 or keep the configured opener.", []),
    "reveal_transition_missing": ("processing", "Reveal transition/payoff beat missing in edit spec; verify marker remapping and transition_start.", []),
    "payoff_late": ("processing", "Recommended-For-You payoff appears too late in the edit; move the reveal near the front (research target <= 4.5s).", ["reaction_reveal_edit_variant", "include_onboarding_payoff"]),
    "variant_mismatch": ("processing", "reaction_reveal/silent_reveal edit does not use the expected variant; check REACTION_REVEAL_EDIT_VARIANT and watcher processing.", ["reaction_reveal_edit_variant"]),
    "muted_caption_missing": ("processing", "Muted-first caption missing; add reveal/feed/action captions for sound-off viewers.", []),
    "first_frame_caption_missing": ("processing", "Hook caption does not start in the first frame; start pain-point overlay at ~0.1s.", []),
    "visible_taps_missing": ("capture", "Visible tap indicator was not enabled; pointer ripple is needed so taps show cause/effect.", []),
    "banner_suppression_missing": ("capture", "Cookie/mobile-app/guest banner suppression was not enabled; banners may appear in the video.", []),
    "story_card_count_low": ("capture", "Story-card slideshow has fewer than 3 card frames (cover + item body + CTA).", []),
    "end_card_missing": ("processing", "End card/CTA overlay missing; verify branding assets or story-card CTA overlay.", []),
    "overlays_missing": ("processing", "No text/image overlays rendered; verify pain-point/payoff copy in niche_styler.", []),
    "music_missing": ("processing", "No music bed in edit spec; verify niche style slug and assets/music files.", []),
    "voiceover_missing": ("processing", "TTS voiceover cues absent for a voiced type; verify TTS provider/voiceover generation.", []),
    "silent_voiceover_present": ("processing", "silent_reveal must be silent, but voiceover cues were rendered; check _strip_voiceovers/TTS skip.", []),
    "story_cards_missing": ("capture", "No story-card PNG exports found; verify Share story card -> Download cover and watcher card render.", []),
    "story_cards_low_variants": ("capture", "Fewer than 3 story card frames exported; slideshow needs cover + item body card(s) + CTA.", []),
    "story_card_sheet_fallback": ("processing", "story_card used the raw sheet recording instead of the exported card artifact slideshow; fix card export/slideshow render.", []),
    "shared_watchlist_sidecar_missing": ("capture", "shared_watchlist dual capture has no .updater.mp4 sidecar; rerun --capture-type shared_watchlist dual capture.", []),
    "shared_watchlist_markers_missing": ("capture", "shared_watchlist recipient/updater markers incomplete; verify watchlist refresh/add and search-save segments.", []),
    "shared_watchlist_seed_missing": ("capture", "Seeded watchlist id or hero title missing; verify API seeding/TMDB resolution.", []),
    "shared_watchlist_not_format_b": ("processing", "shared_watchlist edit does not use the 3-slot Format B template (recipient/list, partner add, payoff).", []),
    "search_save_markers_missing": ("capture", "search_save search/detail/saved markers incomplete; verify search->detail->Track/Save segment.", []),
    "search_save_like_failed": ("capture", "search_save like/save action was not confirmed; verify detail action click and /interactions/save response.", ["search_terms"]),
    "search_save_not_clipped": ("processing", "search_save output was not clipped to the search->save window; check _clip_to_window markers.", []),
    "nin_spec_missing": ("processing", "No edit spec supplied for processing-level checks.", []),
}


def _rec(code: str) -> dict:
    area, message, fields = REC_CATALOG.get(code, ("processing", code, []))
    return {"code": code, "area": area, "message": message, "fields": list(fields)}


def _check(checks: list, check_id: str, category: str, severity: str, ok: bool,
           detail: str = "", expected=None, actual=None,
           rec_code: Optional[str] = None):
    checks.append({
        "id": check_id,
        "category": category,
        "severity": severity,
        "passed": bool(ok),
        "expected": expected,
        "actual": actual,
        "detail": detail,
        "recommendation": _rec(rec_code) if rec_code else None,
    })


def _parse_rate(value) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if "/" in text:
            num, den = text.split("/", 1)
            num_f, den_f = float(num), float(den)
            return num_f / den_f if den_f else None
        return float(text)
    except Exception:
        return None


def probe_video(path: str) -> dict:
    """ffprobe a rendered video. Raises on missing/unreadable input."""
    if not path or not os.path.exists(path):
        raise FileNotFoundError(f"video not found: {path}")
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", path],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "ffprobe failed")[-500:])
    data = json.loads(result.stdout or "{}")
    streams = data.get("streams") or []
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format") or {}
    duration = None
    try:
        duration = float(fmt.get("duration") or (vstream or {}).get("duration"))
    except Exception:
        duration = None
    fps = None
    if vstream:
        fps = _parse_rate(vstream.get("avg_frame_rate")) or _parse_rate(vstream.get("r_frame_rate"))
    return {
        "ok": bool(vstream),
        "width": int(vstream["width"]) if vstream and vstream.get("width") else None,
        "height": int(vstream["height"]) if vstream and vstream.get("height") else None,
        "fps": round(fps, 2) if fps else None,
        "duration": round(duration, 2) if duration is not None else None,
        "has_audio": bool(astream),
        "size_bytes": os.path.getsize(path) if os.path.exists(path) else None,
    }


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _marker_num(markers: dict, key: str) -> Optional[float]:
    val = (markers or {}).get(key)
    return float(val) if _is_number(val) else None


def _has_ducked_voiceover(edit_spec) -> bool:
    if edit_spec is None:
        return False
    return any(getattr(c, "duck_music", False) for c in (edit_spec.audio_cues or []))


def _has_cta(edit_spec) -> bool:
    if edit_spec is None:
        return False
    return edit_spec.end_card is not None or any(
        getattr(o, "role", None) == "cta" for o in (edit_spec.image_overlays or []))


def _edit_spec_summary(edit_spec) -> Optional[dict]:
    if edit_spec is None:
        return None
    segments = edit_spec.segments or []
    overlays = edit_spec.overlays or []
    cues = edit_spec.audio_cues or []
    return {
        "segments": [
            {"start": round(s.start, 2), "end": round(s.end, 2),
             "speed": s.speed, "source": s.source}
            for s in segments
        ],
        "overlay_count": len(overlays),
        "overlay_texts": [o.text for o in overlays[:5]],
        "image_overlays": [
            {"role": getattr(o, "role", None), "duration": o.duration}
            for o in (edit_spec.image_overlays or [])
        ],
        "audio_cue_count": len(cues),
        "has_voiceover": any(getattr(c, "duck_music", False) for c in cues),
        "has_end_card": edit_spec.end_card is not None,
        "has_cta": _has_cta(edit_spec),
        "has_music": bool(edit_spec.music_path and os.path.exists(edit_spec.music_path))
        if edit_spec.music_path else False,
        "music_path": edit_spec.music_path,
        "color_preset": edit_spec.color_preset,
        "transition_start": edit_spec.transition_start,
        "edit_variant": getattr(edit_spec, "edit_variant", None),
    }


def _feed_metrics(slug: str, markers: dict, target_genres=None,
                  threshold: float = EVAL_FEED_MATCH_THRESHOLD) -> dict:
    targets = list(target_genres or [])
    if not targets and slug:
        try:
            targets = target_genres_for_slug(slug)
        except Exception:
            targets = []
    raw = (markers or {}).get("feed_titles")
    if not raw:
        return {"targets": targets, "rate": None, "matched": 0, "total": 0,
                "threshold": threshold, "pass": None, "matches": [], "misses": []}
    report = score_feed(markers, targets) if targets else {
        "total": len([p for p in str(raw).split("|") if p.strip()]),
        "matched": 0, "rate": 0.0, "matches": [], "misses": [],
    }
    report["targets"] = targets
    report["threshold"] = threshold
    report["pass"] = bool(targets) and report["rate"] >= threshold
    return report


def evaluate_video(
    *,
    slug: str,
    capture_type: str = "reaction_reveal",
    processed_path: Optional[str] = None,
    raw_path: Optional[str] = None,
    markers: Optional[dict] = None,
    updater_markers: Optional[dict] = None,
    edit_spec=None,
    voiceovers: Optional[dict] = None,
    story_cards: Optional[dict] = None,
    story_card_slideshow: bool = False,
    dual_shared_watchlist: bool = False,
    target_genres=None,
    feed_threshold: float = EVAL_FEED_MATCH_THRESHOLD,
    probe_fn=None,
    # Legacy keyword aliases (accepted for existing callers/tests)
    type2_slideshow: Optional[bool] = None,
    dual_type4: Optional[bool] = None,
) -> dict:
    """Evaluate one processed video against its capture type's expectations."""
    if probe_fn is None:
        probe_fn = probe_video
    if type2_slideshow is not None:
        story_card_slideshow = bool(type2_slideshow)
    if dual_type4 is not None:
        dual_shared_watchlist = bool(dual_type4)
    resolved_type = normalize_capture_type(capture_type or "reaction_reveal", "reaction_reveal")
    markers = markers if isinstance(markers, dict) else {}
    updater_markers = updater_markers if isinstance(updater_markers, dict) else None
    voiceovers = voiceovers or {}
    story_cards = story_cards or {}
    checks: list = []

    # ── Technical output checks ───────────────────────────────────────
    probe = None
    probe_error = None
    try:
        probe = probe_fn(processed_path)
    except Exception as exc:
        probe_error = str(exc)
    _check(checks, "video_exists", "technical", "error",
           bool(probe and probe.get("ok")),
           detail=probe_error or ("ok" if probe and probe.get("ok") else "no video stream"),
           expected="readable portrait video with a video stream",
           actual=probe, rec_code=None if (probe and probe.get("ok")) else "video_missing")

    if probe and probe.get("ok"):
        w, h = probe.get("width"), probe.get("height")
        aspect_ok = bool(w and h and abs((w / h) - (9 / 16)) <= 0.03)
        _check(checks, "video_resolution", "technical", "error", aspect_ok,
               detail=f"{w}x{h}",
               expected="9:16 portrait (e.g. 1080x1920)", actual=f"{w}x{h}",
               rec_code=None if aspect_ok else "video_resolution")
        fps = probe.get("fps")
        fps_ok = bool(fps and 24 <= fps <= 60)
        _check(checks, "video_fps", "technical", "error", fps_ok,
               detail=f"{fps} fps", expected="24-60 fps", actual=fps,
               rec_code=None if fps_ok else "video_fps")
        _check(checks, "has_audio", "technical", "error", bool(probe.get("has_audio")),
               expected="audio stream present", actual=bool(probe.get("has_audio")),
               rec_code="no_audio")
        lo, hi = TYPE_DURATION_RANGES.get(resolved_type, (7.0, 20.0))
        dur = probe.get("duration")
        dur_ok = bool(dur is not None and lo <= dur <= hi)
        _check(checks, "video_duration", "technical", "error", dur_ok,
               detail=f"{dur}s (expected {lo:g}-{hi:g}s for {resolved_type})",
               expected=f"{lo:g}-{hi:g}s", actual=dur,
               rec_code=None if dur_ok else "duration_out_of_range")

    # ── Capture metadata checks ───────────────────────────────────────
    has_markers = bool(markers)
    _check(checks, "markers_present", "capture", "error", has_markers,
           detail="markers sidecar loaded" if has_markers else "markers sidecar missing",
           expected="markers sidecar", actual=has_markers,
           rec_code=None if has_markers else "markers_missing")
    if has_markers:
        raw_marker_type = markers.get("capture_type")
        marker_type = normalize_capture_type(raw_marker_type) if raw_marker_type else ""
        type_ok = not marker_type or marker_type == resolved_type
        _check(checks, "capture_type_matches_markers", "capture",
               "error" if resolved_type == "silent_reveal" else "warning",
               type_ok,
               detail=f"markers={raw_marker_type or 'unset'} "
                      f"(normalized={marker_type or 'unset'}) processed={resolved_type}",
               expected=resolved_type, actual=raw_marker_type or None,
               rec_code=None if type_ok else "capture_type_mismatch")
        direct_watchlist = str(markers.get("capture_backend") or "").lower() in (
            "watchlist", "watchlist_direct")
        if direct_watchlist:
            # Rendered directly from an existing watchlist payload (no device/
            # browser capture): account cleanup / mood picker / web banner
            # checks don't apply. Verify the source list is populated instead.
            from video.choreography.story_card_export import watchlist_from_markers
            source_wl = watchlist_from_markers(markers)
            _check(checks, "watchlist_source_present", "capture", "error",
                   bool(source_wl and source_wl.get("items")),
                   detail=f"watchlist={markers.get('story_watchlist_name') or (source_wl or {}).get('name')} "
                          f"items={len((source_wl or {}).get('items') or [])}",
                   expected="existing watchlist payload with items",
                   actual=len((source_wl or {}).get("items") or []),
                   rec_code=None if (source_wl and source_wl.get("items")) else "story_cards_missing")
        else:
            deleted = markers.get("account_deleted")
            _check(checks, "account_cleanup", "capture", "warning",
                   deleted == "deleted",
                   detail=f"account_deleted={deleted}",
                   expected="deleted", actual=deleted,
                   rec_code=None if deleted == "deleted" else "account_cleanup")
            moods = markers.get("welcome_moods")
            resumed = markers.get("welcome_resumed")
            _check(checks, "welcome_moods_recorded", "capture", "warning",
                   bool(moods) or bool(resumed),
                   detail=f"welcome_moods={moods or ''} resumed={bool(resumed)}",
                   expected="mood ids or resumed flag in markers",
                   actual=moods or ("resumed" if resumed else None),
                   rec_code=None if (moods or resumed) else "welcome_moods_missing")
            if str(markers.get("capture_backend") or "").lower() == "web":
                taps_ok = markers.get("tap_indicator") is True
                _check(checks, "visible_tap_indicator", "capture", "warning", taps_ok,
                       detail="tap ripple enabled" if taps_ok else "tap_indicator marker missing/false",
                       expected="tap_indicator=true", actual=markers.get("tap_indicator"),
                       rec_code=None if taps_ok else "visible_taps_missing")
                banners_ok = markers.get("banner_suppression") is True
                _check(checks, "banner_suppression", "capture", "warning", banners_ok,
                       detail="cookie/mobile-app/guest banners suppressed before paint" if banners_ok
                       else "banner_suppression marker missing/false",
                       expected="banner_suppression=true", actual=markers.get("banner_suppression"),
                       rec_code=None if banners_ok else "banner_suppression_missing")

    # ── Feed/niche expectation (types 1 & 3) ──────────────────────────
    feed = _feed_metrics(slug, markers, target_genres, feed_threshold)
    needs_feed = resolved_type in ("reaction_reveal", "silent_reveal")

    def _onboarding_and_feed_checks():
        payoff_ok = any(k in markers for k in (
            "recommended_reveal", "recommended_start", "onboarding_payoff_start"))
        _check(checks, "onboarding_payoff_captured", "capture", "error", payoff_ok,
               detail="recommended reveal marker present" if payoff_ok else "no reveal/payoff marker",
               expected="recommended_reveal/recommended_start marker", actual=payoff_ok,
               rec_code=None if payoff_ok else "onboarding_payoff_missing")
        vibe_ok = bool(markers.get("vibe_decisions")) and not bool(markers.get("vibe_empty"))
        _check(checks, "vibe_check_completed", "capture", "error", vibe_ok,
               detail=("vibe decisions recorded" if vibe_ok else
                       ("empty deck" if markers.get("vibe_empty") else "vibe_decisions missing")),
               expected="non-empty vibe decisions", actual=markers.get("vibe_decisions"),
               rec_code=None if vibe_ok else "vibe_missing")
        v_start, v_end = _marker_num(markers, "vibe_start"), _marker_num(markers, "vibe_end")
        if v_start is not None and v_end is not None and v_end > v_start:
            vibe_dur = round(v_end - v_start, 2)
            _check(checks, "vibe_capture_duration", "capture", "warning",
                   vibe_dur <= 60.0,
                   detail=f"{vibe_dur}s (vibe_start -> vibe_end)",
                   expected="<= 60s", actual=vibe_dur,
                   rec_code=None if vibe_dur <= 60.0 else "vibe_stall")
        feed_start = _marker_num(markers, "feed_start")
        feed_ok = feed_start is not None or bool(markers.get("feed_titles"))
        _check(checks, "feed_captured", "capture", "error", feed_ok,
               detail="feed marker/audit present" if feed_ok else "no feed_start/feed_titles",
               expected="feed_start marker or feed_titles audit", actual=feed_start,
               rec_code=None if feed_ok else "feed_missing")
        explore_start = _marker_num(markers, "explore_start")
        explore_end = _marker_num(markers, "explore_end")
        explore_ok = (explore_start is not None and explore_end is not None
                      and explore_end > explore_start)
        explore_sev = "error" if resolved_type == "silent_reveal" else "warning"
        _check(checks, "explore_captured", "capture", explore_sev, explore_ok,
               detail=(f"explore {explore_start}s->{explore_end}s"
                       if explore_ok else "no explore_start/explore_end markers"),
               expected="Explore trailer capture markers", actual=explore_start,
               rec_code=None if explore_ok else "explore_missing")
        if feed["targets"]:
            match_ok = bool(feed["pass"])
            _check(checks, "feed_niche_match", "content", "error", match_ok,
                   detail=(f"{feed['matched']}/{feed['total']} ({feed['rate']:.0%}) "
                           f"vs targets {feed['targets']} threshold {feed_threshold:.0%}"),
                   expected=f">= {feed_threshold:.0%} of first feed titles carry target genres",
                   actual=round(feed["rate"], 3) if feed["rate"] is not None else None,
                   rec_code=None if match_ok else "feed_match_low")
        elif needs_feed:
            _check(checks, "feed_niche_match", "content", "warning", False,
                   detail=f"no target genre list resolved for slug={slug!r}",
                   expected="niche target genres", actual=None,
                   rec_code="feed_missing")
        hook_end = _marker_num(markers, "hook_end")
        _check(checks, "hook_beat", "capture", "warning",
               bool(hook_end and hook_end > 0),
               detail=f"hook_end={hook_end}",
               expected="hook clip prepended (hook_end > 0)", actual=hook_end,
               rec_code=None if (hook_end and hook_end > 0) else "hook_missing")
        # Payoff timing (research: app payoff should appear within ~3-4.5s).
        # Compact react_to_reveal is the default expectation; full control mode
        # keeps it as a warning.
        expected_variant = (REACTION_REVEAL_EDIT_VARIANT or "react_to_reveal").lower()
        compact_expected = expected_variant == "react_to_reveal"
        reveal_src = (_marker_num(markers, "recommended_reveal")
                      or _marker_num(markers, "recommended_start"))
        if edit_spec is not None and reveal_src is not None:
            segs = edit_spec.segments or []
            if any(s.start - 0.05 <= reveal_src <= s.end + 0.05 for s in segs):
                try:
                    from video.edit.video_analyzer import source_to_output_time
                    reveal_out = round(source_to_output_time(segs, reveal_src), 2)
                    _check(checks, "payoff_reveal_timing", "processing",
                           "error" if compact_expected else "warning",
                           reveal_out <= 4.5,
                           detail=f"Recommended reveal at {reveal_out}s (output)",
                           expected="<= 4.5s", actual=reveal_out,
                           rec_code=None if reveal_out <= 4.5 else "payoff_late")
                except Exception:
                    pass

    # ── Processing checks (edit spec) ─────────────────────────────────
    spec_summary = _edit_spec_summary(edit_spec)

    def _processing_base_checks(*, silent: bool = False, expect_voiceover: bool = False):
        if edit_spec is None:
            _check(checks, "edit_spec_present", "processing", "warning", False,
                   detail="no edit spec was supplied for evaluation",
                   expected="EditSpec", actual=None, rec_code="nin_spec_missing")
            return
        transition_ok = edit_spec.transition_start is not None
        _check(checks, "reveal_transition", "processing", "error", transition_ok,
               detail=f"transition_start={edit_spec.transition_start}",
               expected="reveal transition_start set", actual=edit_spec.transition_start,
               rec_code=None if transition_ok else "reveal_transition_missing")
        _check(checks, "end_card_or_cta", "processing", "error", _has_cta(edit_spec),
               detail="end card or story-card CTA overlay present",
               expected="end_card or cta image overlay", actual=_has_cta(edit_spec),
               rec_code=None if _has_cta(edit_spec) else "end_card_missing")
        overlays = list(edit_spec.overlays or []) + list(edit_spec.image_overlays or [])
        _check(checks, "overlays_present", "processing", "warning", bool(overlays),
               detail=f"{len(overlays)} overlay(s)",
               expected="captions/payoff/CTA overlays", actual=len(overlays),
               rec_code=None if overlays else "overlays_missing")
        music_ok = bool(edit_spec.music_path and os.path.exists(edit_spec.music_path))
        _check(checks, "music_bed", "processing", "warning", music_ok,
               detail=f"music_path={edit_spec.music_path}",
               expected="existing niche music bed", actual=edit_spec.music_path,
               rec_code=None if music_ok else "music_missing")
        has_vo = _has_ducked_voiceover(edit_spec)
        if silent:
            _check(checks, "silent_no_voiceover", "processing", "error", not has_vo,
                   detail="voiceover cues stripped" if not has_vo else "voiceover cues present",
                   expected="no ducked voiceover cues", actual=has_vo,
                   rec_code=None if not has_vo else "silent_voiceover_present")
        elif expect_voiceover:
            _check(checks, "voiceover_cues", "processing", "warning", has_vo,
                   detail="ducked TTS voiceover cue(s) present" if has_vo else "no voiceover cues",
                   expected="intro/end TTS voiceover cues", actual=has_vo,
                   rec_code=None if has_vo else "voiceover_missing")

    # ── Type-specific expectation sets ────────────────────────────────
    if resolved_type in ("reaction_reveal", "silent_reveal"):
        _onboarding_and_feed_checks()
        _processing_base_checks(silent=(resolved_type == "silent_reveal"),
                                expect_voiceover=(resolved_type == "reaction_reveal"))
        if edit_spec is not None:
            compact_expected = (REACTION_REVEAL_EDIT_VARIANT or "react_to_reveal").lower() != "full"
            sev = "error" if compact_expected else "warning"
            actual_variant = getattr(edit_spec, "edit_variant", None)
            if actual_variant is not None:
                variant_ok = str(actual_variant).lower() == (REACTION_REVEAL_EDIT_VARIANT or "react_to_reveal")
                _check(checks, "edit_variant", "processing", sev, variant_ok,
                       detail=f"edit_variant={actual_variant} expected={REACTION_REVEAL_EDIT_VARIANT}",
                       expected=REACTION_REVEAL_EDIT_VARIANT, actual=actual_variant,
                       rec_code=None if variant_ok else "variant_mismatch")
            o_texts = [o.text for o in (edit_spec.overlays or [])]
            segs = edit_spec.segments or []
            def _in_cut(key: str) -> bool:
                val = markers.get(key) if markers else None
                return bool(isinstance(val, (int, float)) and not isinstance(val, bool)
                            and any(s.start - 0.05 <= float(val) <= s.end + 0.05
                                    for s in segs))
            preview_in_cut = _in_cut("recommended_reveal") or _in_cut("recommended_start")
            explore_in_cut = _in_cut("explore_start")
            if explore_in_cut and not preview_in_cut:
                captions_ok = MUTED_EXPLORE_CAPTION in o_texts
                expected_captions = f"{MUTED_EXPLORE_CAPTION!r} (explore-only cut)"
                detail_caption = ("muted explore caption present" if captions_ok
                                  else f"overlays={o_texts}")
            else:
                captions_ok = (MUTED_FEED_CAPTION in o_texts
                               and (MUTED_REVEAL_CAPTION in o_texts or not preview_in_cut))
                expected_captions = (
                    f"{MUTED_FEED_CAPTION!r} (feed-only cut)"
                    if not preview_in_cut
                    else f"{MUTED_REVEAL_CAPTION!r} + {MUTED_FEED_CAPTION!r}"
                )
                detail_caption = ("muted feed caption present" if captions_ok
                                  else f"overlays={o_texts}")
            _check(checks, "muted_captions", "processing", sev, captions_ok,
                   detail=detail_caption,
                   expected=expected_captions,
                   actual=o_texts,
                   rec_code=None if captions_ok else "muted_caption_missing")
            hook_cap_ok = any((o.start <= 0.2 and o.duration >= 0.8)
                              for o in (edit_spec.overlays or []))
            _check(checks, "first_frame_caption", "processing", sev, hook_cap_ok,
                   detail="hook pain-point caption starts in first frame"
                   if hook_cap_ok else "no overlay starting within 0.2s",
                   expected="caption start <= 0.2s", actual=min(
                       (o.start for o in (edit_spec.overlays or [])), default=None),
                   rec_code=None if hook_cap_ok else "first_frame_caption_missing")
        if resolved_type == "silent_reveal":
            _check(checks, "silent_music_bed", "processing", "error",
                   bool(edit_spec and edit_spec.music_path),
                   detail="music retained for silent reveal"
                   if (edit_spec and edit_spec.music_path) else "no music path",
                   expected="music bed without TTS", actual=bool(edit_spec and edit_spec.music_path),
                   rec_code=None if (edit_spec and edit_spec.music_path) else "music_missing")
            _check(checks, "silent_no_voiceovers_rendered", "processing", "error",
                   not bool(voiceovers),
                   detail=f"voiceovers={list(voiceovers)}",
                   expected="empty voiceovers dict", actual=list(voiceovers),
                   rec_code=None if not voiceovers else "silent_voiceover_present")

    elif resolved_type == "story_card":
        marker_count = markers.get("story_card_count")
        card_count = marker_count if _is_number(marker_count) else 0
        folder_count = 0
        if markers.get("story_card_dir"):
            try:
                from video.choreography.story_card_export import exported_cards
                folder_count = len(exported_cards(slug))
            except Exception:
                folder_count = 0
        card_count = max(card_count, folder_count)
        _check(checks, "story_card_exports", "capture", "error", card_count >= 1,
               detail=f"{card_count} story card(s)",
               expected=">= 1 exported story-card PNG", actual=card_count,
               rec_code=None if card_count >= 1 else "story_cards_missing")
        _check(checks, "story_card_variants", "capture", "warning", card_count >= 3,
               detail=f"{card_count} story card(s)",
               expected=">= 3 cards (cover + item body cards + CTA)", actual=card_count,
               rec_code=None if card_count >= 3 else "story_cards_low_variants")
        slideshow_ok = bool(story_card_slideshow or (
            processed_path and ("_slideshow" in os.path.basename(processed_path))))
        _check(checks, "artifact_first_slideshow", "processing", "error", slideshow_ok,
               detail="story-card slideshow output" if slideshow_ok else "raw sheet recording fallback",
               expected="slideshow rendered from exported cards", actual=slideshow_ok,
               rec_code=None if slideshow_ok else "story_card_sheet_fallback")
        _check(checks, "no_tts_expected", "processing", "warning", not bool(voiceovers),
               detail=f"voiceovers={list(voiceovers)}",
               expected="no TTS for artifact slideshow", actual=list(voiceovers),
               rec_code=None if not voiceovers else "silent_voiceover_present")

    elif resolved_type == "shared_watchlist":
        paired = bool(dual_shared_watchlist or updater_markers)
        _check(checks, "shared_watchlist_dual_paired", "capture", "error", paired,
               detail="updater sidecar paired" if paired else "no updater recording/sidecar",
               expected="primary + .updater.mp4 sidecar", actual=paired,
               rec_code=None if paired else "shared_watchlist_sidecar_missing")
        primary_required = ("watchlist_start", "list_refresh_shown",
                            "detail_open", "watchlist_end")
        missing_primary = [k for k in primary_required if k not in markers]
        _check(checks, "shared_watchlist_recipient_markers", "capture", "error",
               not missing_primary,
               detail=f"missing={missing_primary}",
               expected=f"markers {primary_required}", actual=missing_primary,
               rec_code=None if not missing_primary else "shared_watchlist_markers_missing")
        updater_required = ("search_start", "detail_open", "saved_end")
        missing_updater = ([k for k in updater_required if k not in (updater_markers or {})]
                           if updater_markers is not None else list(updater_required))
        _check(checks, "shared_watchlist_updater_markers", "capture", "error",
               not missing_updater,
               detail=f"missing={missing_updater}",
               expected=f"updater markers {updater_required}", actual=missing_updater,
               rec_code=None if not missing_updater else "shared_watchlist_markers_missing")
        seed_ok = bool(markers.get("seeded_watchlist_id") and markers.get("hero_title"))
        _check(checks, "shared_watchlist_seeded", "capture", "error", seed_ok,
               detail=f"watchlist={markers.get('seeded_watchlist_id')} hero={markers.get('hero_title')}",
               expected="seeded_watchlist_id + hero_title", actual=seed_ok,
               rec_code=None if seed_ok else "shared_watchlist_seed_missing")
        if edit_spec is not None:
            sources = [s.source for s in (edit_spec.segments or [])]
            pair_sources = [getattr(s, "pair_source", None)
                            for s in (edit_spec.segments or [])
                            if getattr(s, "pair_source", None) is not None]
            has_updater_source = (1 in sources) or (1 in pair_sources)
            has_split = any(getattr(s, "layout", "single") in ("split", "phones")
                            for s in (edit_spec.segments or []))
            format_b_ok = (len(sources) >= 3 and sources[0] == 0
                           and has_updater_source and sources[-1] == 0)
            _check(checks, "shared_watchlist_format_b_edit", "processing", "error", format_b_ok,
                   detail=f"segment sources={sources} pair_sources={pair_sources} split={has_split}",
                   expected="3-slot Format B: recipient(0) -> updater(1)/dual-split -> payoff(0)",
                   actual=sources,
                   rec_code=None if format_b_ok else "shared_watchlist_not_format_b")
            _check(checks, "shared_watchlist_no_tts", "processing", "warning",
                   not _has_ducked_voiceover(edit_spec),
                   detail="no voiceover cues expected for Format B",
                   expected="no TTS cues", actual=_has_ducked_voiceover(edit_spec),
                   rec_code=None if not _has_ducked_voiceover(edit_spec) else "silent_voiceover_present")
            overlays = list(edit_spec.overlays or []) + list(edit_spec.image_overlays or [])
            _check(checks, "shared_watchlist_captions", "processing", "warning", bool(overlays),
                   detail=f"{len(overlays)} caption overlay(s)",
                   expected="Format B caption overlays present", actual=len(overlays),
                   rec_code=None if overlays else "overlays_missing")
        hook_end = _marker_num(markers, "hook_end")
        _check(checks, "hook_beat", "capture", "warning",
               bool(hook_end and hook_end > 0),
               detail=f"hook_end={hook_end}",
               expected="hook/framing opener captured", actual=hook_end,
               rec_code=None if (hook_end and hook_end > 0) else "hook_missing")

    elif resolved_type == "search_save":
        required = ("search_start", "detail_open", "saved_end")
        missing = [k for k in required if k not in markers]
        _check(checks, "search_save_search_markers", "capture", "error", not missing,
               detail=f"missing={missing}",
               expected=f"markers {required}", actual=missing,
               rec_code=None if not missing else "search_save_markers_missing")
        _check(checks, "search_save_like_confirmed", "capture", "error",
               not bool(markers.get("like_failed")),
               detail="like failed marker present" if markers.get("like_failed") else "no like_failed",
               expected="no like_failed marker", actual=bool(markers.get("like_failed")),
               rec_code="search_save_like_failed" if markers.get("like_failed") else None)
        hook_end = _marker_num(markers, "hook_end")
        _check(checks, "hook_beat", "capture", "warning",
               bool(hook_end and hook_end > 0),
               detail=f"hook_end={hook_end}",
               expected="live-action/framing opener captured", actual=hook_end,
               rec_code=None if (hook_end and hook_end > 0) else "hook_missing")
        if edit_spec is not None:
            s0, s1 = _marker_num(markers, "search_start"), _marker_num(markers, "saved_end")
            texts = [o.text for o in (edit_spec.overlays or [])]
            action_cap_ok = TYPE5_ACTION_CAPTION in texts
            _check(checks, "search_save_action_caption", "processing", "warning",
                   action_cap_ok,
                   detail="search_save action caption present" if action_cap_ok
                   else f"overlays={texts}",
                   expected=f"{TYPE5_ACTION_CAPTION!r}", actual=texts,
                   rec_code=None if action_cap_ok else "muted_caption_missing")
            if s0 is not None and s1 is not None and s1 > s0:
                window_lo, window_hi = s0 - 0.6, s1 + 1.6
                segs = edit_spec.segments or []
                hook_limit = min(hook_end, 2.5) + 0.05 if (hook_end and hook_end > 0.25) else 0.0

                def _segment_in_type5_window(s) -> bool:
                    if (hook_limit > 0 and abs(s.start) <= 0.01
                            and 0 < s.end <= hook_limit):
                        return True
                    return (window_lo - 0.01 <= s.start <= window_hi + 0.01
                            and window_lo - 0.01 <= s.end <= window_hi + 0.01)

                clipped_ok = bool(segs) and all(_segment_in_type5_window(s) for s in segs)
                _check(checks, "search_save_window_clipped", "processing", "error", clipped_ok,
                       detail=f"segments={[(round(s.start, 2), round(s.end, 2)) for s in segs]}",
                       expected=(f"hook [0, {hook_limit:.2f}] + segments inside "
                                 f"[{window_lo:.2f}, {window_hi:.2f}]s"),
                       actual=[(s.start, s.end) for s in segs],
                       rec_code=None if clipped_ok else "search_save_not_clipped")
            else:
                _check(checks, "search_save_window_clipped", "processing", "warning", False,
                       detail="missing search_start/saved_end markers for window check",
                       expected="search window markers", actual=None,
                       rec_code="search_save_markers_missing")
            _processing_base_checks(expect_voiceover=False)

    else:
        _check(checks, "known_capture_type", "capture", "error", False,
               detail=f"unknown capture_type={resolved_type!r}",
               expected=sorted(TYPE_DURATION_RANGES), actual=resolved_type,
               rec_code="capture_type_mismatch")

    # ── Score + recommendations ───────────────────────────────────────
    total_weight = sum(2 if c["severity"] == "error" else 1 for c in checks)
    passed_weight = sum((2 if c["severity"] == "error" else 1)
                        for c in checks if c["passed"])
    score = round(100.0 * passed_weight / total_weight) if total_weight else 0
    errors_failed = [c["id"] for c in checks
                     if c["severity"] == "error" and not c["passed"]]
    warnings_failed = [c["id"] for c in checks
                       if c["severity"] == "warning" and not c["passed"]]

    recs_by_code: dict = {}
    for c in checks:
        rec = c.get("recommendation")
        if not rec or c["passed"]:
            continue
        entry = recs_by_code.setdefault(rec["code"], {
            "code": rec["code"], "area": rec["area"],
            "message": rec["message"], "fields": list(rec["fields"]),
            "checks": [], "severity": c["severity"],
        })
        entry["checks"].append(c["id"])
        if c["severity"] == "error":
            entry["severity"] = "error"

    report = {
        "schema_version": SCHEMA_VERSION,
        "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "slug": slug,
        "capture_type": resolved_type,
        "type_label": TYPE_LABELS.get(resolved_type, resolved_type),
        "capture_backend": markers.get("capture_backend"),
        "processed_path": processed_path,
        "raw_path": raw_path,
        "passed": not errors_failed,
        "score": score,
        "checks": checks,
        "metrics": {
            "video": probe,
            "probe_error": probe_error,
            "feed": feed,
            "edit_spec": spec_summary,
            "markers_keys": sorted(k for k in markers.keys()
                                   if k not in ("feed_titles", "vibe_decisions")),
            "vibe_decisions": markers.get("vibe_decisions"),
            "welcome_moods": markers.get("welcome_moods"),
            "welcome_mood_genres": markers.get("welcome_mood_genres"),
            "story_card_count": markers.get("story_card_count"),
            "story_cards_context": story_cards,
            "voiceovers": sorted(voiceovers.keys()),
            "failed_errors": errors_failed,
            "failed_warnings": warnings_failed,
        },
        "recommendations": list(recs_by_code.values()),
    }
    return report


def save_evaluation_report(report: dict, out_dir: str = EVALUATIONS_DIR) -> str:
    """Persist one evaluation JSON; safe filename from slug/type/time."""
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(report.get("processed_path") or "video"))[0]
    safe_slug = "".join(c if c.isalnum() or c in "_-" else "_"
                        for c in (report.get("slug") or "unknown"))
    safe_stem = "".join(c if c.isalnum() or c in "_-" else "_" for c in stem)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_slug}_{report.get('capture_type', 'reaction_reveal')}_{safe_stem}_{stamp}.json"
    path = os.path.join(out_dir, filename)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    return path


def load_evaluation_reports(eval_dir: str = EVALUATIONS_DIR) -> list:
    reports = []
    if not os.path.isdir(eval_dir):
        return reports
    for path in sorted(glob.glob(os.path.join(eval_dir, "*.json"))):
        if os.path.basename(path).startswith("summary"):
            continue
        try:
            with open(path) as fh:
                data = json.load(fh)
            if isinstance(data, dict) and "checks" in data and "capture_type" in data:
                data["capture_type"] = normalize_capture_type(
                    data.get("capture_type"), data.get("capture_type"))
                data["_path"] = path
                reports.append(data)
        except Exception:
            continue
    return reports


def aggregate_reports(reports: list, eval_dir: Optional[str] = None) -> dict:
    """Aggregate per-run reports into pass rates + improvement feedback."""
    total = len(reports)
    passed = sum(1 for r in reports if r.get("passed"))
    scores = [float(r.get("score") or 0) for r in reports]
    avg_score = round(sum(scores) / total, 1) if total else 0.0

    by_type: dict = {}
    by_slug: dict = {}
    by_backend: dict = {}
    failed_checks: Counter = Counter()
    failed_check_severity: dict = {}
    rec_rollup: dict = {}

    for r in reports:
        ctype = r.get("capture_type") or "unknown"
        slug = r.get("slug") or "unknown"
        backend = r.get("capture_backend") or "unknown"

        def _bucket(mapping, key):
            b = mapping.setdefault(key, {
                "runs": 0, "passed": 0, "avg_score": 0.0,
                "failed_checks": {}, "errors": 0, "warnings": 0,
                "slugs": set(),
            })
            return b

        for mapping, key in ((by_type, ctype), (by_slug, slug), (by_backend, backend)):
            b = _bucket(mapping, key)
            b["runs"] += 1
            b["passed"] += 1 if r.get("passed") else 0
            b["avg_score"] += float(r.get("score") or 0)
            if slug not in ("unknown",):
                b["slugs"].add(slug)
            for c in r.get("checks", []):
                if not c.get("passed"):
                    b["failed_checks"][c["id"]] = b["failed_checks"].get(c["id"], 0) + 1
                    if c.get("severity") == "error":
                        b["errors"] += 1
                    else:
                        b["warnings"] += 1

        for c in r.get("checks", []):
            if c.get("passed"):
                continue
            failed_checks[c["id"]] += 1
            failed_check_severity[c["id"]] = c.get("severity")
            rec = c.get("recommendation")
            if rec:
                entry = rec_rollup.setdefault(rec["code"], {
                    "code": rec["code"], "area": rec["area"],
                    "message": rec["message"], "fields": list(rec.get("fields") or []),
                    "checks": [], "count": 0, "error_count": 0,
                    "types": set(), "slugs": set(), "examples": [],
                })
                entry["count"] += 1
                if c.get("severity") == "error":
                    entry["error_count"] += 1
                if c["id"] not in entry["checks"]:
                    entry["checks"].append(c["id"])
                entry["types"].add(ctype)
                entry["slugs"].add(slug)
                if len(entry["examples"]) < 3:
                    entry["examples"].append({
                        "slug": slug, "capture_type": ctype,
                        "check": c["id"], "detail": c.get("detail"),
                        "actual": c.get("actual"), "expected": c.get("expected"),
                    })

    def _finalize_buckets(mapping):
        out = {}
        for key, b in mapping.items():
            runs = b["runs"] or 1
            out[key] = {
                "runs": b["runs"],
                "passed": b["passed"],
                "pass_rate": round(b["passed"] / runs, 3),
                "avg_score": round(b["avg_score"] / runs, 1),
                "errors": b["errors"],
                "warnings": b["warnings"],
                "failed_checks": dict(sorted(b["failed_checks"].items(),
                                             key=lambda kv: (-kv[1], kv[0]))),
                "slugs": sorted(b["slugs"]) if isinstance(b["slugs"], set) else [],
            }
        return out

    recommendations = []
    for code, entry in rec_rollup.items():
        item = dict(entry)
        item["types"] = sorted(item["types"])
        item["slugs"] = sorted(item["slugs"])
        recommendations.append(item)
    recommendations.sort(key=lambda r: (-r["error_count"], -r["count"], r["code"]))

    # Per-niche/type suggested actions: concrete next steps from rollups.
    suggested_actions = []
    for rec in recommendations:
        action = {
            "code": rec["code"],
            "area": rec["area"],
            "message": rec["message"],
            "fields_to_tune": rec["fields"],
            "occurrences": rec["count"],
            "errors": rec["error_count"],
            "affects_types": rec["types"],
            "affects_slugs": rec["slugs"],
            "examples": rec["examples"],
        }
        if rec["code"] == "duration_out_of_range":
            action["suggestion"] = (
                "If too long: reduce feed_scrolls/explore_scrolls or tighten "
                "type clip windows in niche_styler; if too short: add scrolls or "
                "hold the Recommended reveal longer.")
        elif rec["code"] == "feed_match_low":
            action["suggestion"] = (
                "Strengthen niche config (moods, vibe_like_keywords, "
                "preferred_genre_ids, streaming_services/additional_subscriptions); "
                "consider seed_search_likes only for very specific niches.")
        elif rec["code"] in ("vibe_missing", "onboarding_payoff_missing"):
            action["suggestion"] = (
                "Re-QA onboarding selectors/timeouts against the live app; "
                "ensure Vibe Check deck completes and Recommended reveal loads "
                "before feed_start is captured.")
        elif rec["code"] == "welcome_moods_missing":
            action["suggestion"] = (
                "Verify welcome mood tile labels/ids in shared/moods.py match the "
                "app and that `moods` is set in the niche config.")
        elif rec["code"] == "story_card_sheet_fallback":
            action["suggestion"] = (
                "Fix story-card export/slideshow rendering before falling back to "
                "the recorded sheet; check exported PNG folder and build_slideshow.")
        elif rec["code"] in ("shared_watchlist_sidecar_missing", "shared_watchlist_markers_missing"):
            action["suggestion"] = (
                "Rerun --capture-type shared_watchlist with both contexts; verify the main "
                "and .updater recordings + marker sidecars are written together.")
        suggested_actions.append(action)

    summary = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "eval_dir": eval_dir or EVALUATIONS_DIR,
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 3) if total else 0.0,
        "avg_score": avg_score,
        "by_type": _finalize_buckets(by_type),
        "by_slug": _finalize_buckets(by_slug),
        "by_backend": _finalize_buckets(by_backend),
        "failed_checks": dict(failed_checks.most_common()),
        "failed_check_severity": failed_check_severity,
        "recommendations": recommendations,
        "suggested_actions": suggested_actions,
    }
    out_path = os.path.join(eval_dir or EVALUATIONS_DIR, "summary.json")
    try:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w") as fh:
            json.dump(summary, fh, indent=2, ensure_ascii=False)
    except Exception:
        pass
    return summary


def format_report_text(report: dict) -> str:
    status = "PASS" if report.get("passed") else "FAIL"
    lines = [
        f"[{status}] {report.get('slug')} {report.get('capture_type')} "
        f"score={report.get('score')} — {report.get('type_label')}",
    ]
    video = (report.get("metrics") or {}).get("video") or {}
    if video:
        lines.append(
            f"  video: {video.get('width')}x{video.get('height')} "
            f"{video.get('fps')}fps {video.get('duration')}s "
            f"audio={video.get('has_audio')}")
    for c in report.get("checks", []):
        if not c.get("passed"):
            mark = "ERROR" if c.get("severity") == "error" else "WARN "
            lines.append(f"  [{mark}] {c['id']}: {c.get('detail')}")
    if report.get("recommendations"):
        lines.append("  Recommendations:")
        for r in report["recommendations"]:
            fields = f" fields={r['fields']}" if r.get("fields") else ""
            lines.append(f"   - {r['code']} ({r['area']}): {r['message']}{fields}")
    return "\n".join(lines)


def format_aggregate_text(summary: dict) -> str:
    lines = [
        f"Evaluations: {summary['total']} run(s), {summary['passed']} passed "
        f"({summary['pass_rate']:.0%}), avg score {summary['avg_score']}",
    ]
    if summary.get("by_type"):
        lines.append("By type:")
        for ctype, b in summary["by_type"].items():
            lines.append(
                f"  {ctype}: {b['passed']}/{b['runs']} passed "
                f"(avg {b['avg_score']}), failed: {b['failed_checks'] or '{}'}")
    if summary.get("by_slug"):
        bad = {s: b for s, b in summary["by_slug"].items()
               if b["pass_rate"] < 1.0}
        if bad:
            lines.append("Niches needing attention:")
            for slug, b in sorted(bad.items(),
                                  key=lambda kv: kv[1]["pass_rate"]):
                lines.append(
                    f"  {slug}: {b['passed']}/{b['runs']} passed, "
                    f"failed checks={b['failed_checks']}")
    if summary.get("suggested_actions"):
        lines.append("Improvement actions (capture/processing/config):")
        for a in summary["suggested_actions"]:
            lines.append(
                f"  - [{a['area']}] {a['code']} x{a['occurrences']} "
                f"(errors={a['errors']}) types={a['affects_types']} "
                f"slugs={a['affects_slugs'][:6]}")
            lines.append(f"    {a['message']}")
            if a.get("fields_to_tune"):
                lines.append(f"    tune: {', '.join(a['fields_to_tune'])}")
            if a.get("suggestion"):
                lines.append(f"    next: {a['suggestion']}")
    else:
        lines.append("No improvement actions recorded.")
    return "\n".join(lines)


def _load_json(path: Optional[str]) -> Optional[dict]:
    if not path:
        return None
    with open(path) as fh:
        return json.load(fh)


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate processed videos per capture type")
    parser.add_argument("--video", help="processed video path to evaluate")
    parser.add_argument("--markers", help="primary markers sidecar JSON")
    parser.add_argument("--updater-markers", help="Type 4 updater markers sidecar JSON")
    parser.add_argument("--slug", default="unknown")
    parser.add_argument("--capture-type", default="reaction_reveal",
                        choices=capture_type_choices(),
                        help="Capture type: reaction_reveal | story_card | silent_reveal | shared_watchlist | search_save (legacy type1-5 accepted)")
    parser.add_argument("--report", action="store_true",
                        help="aggregate saved evaluation reports")
    parser.add_argument("--eval-dir", default=EVALUATIONS_DIR)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--save", action="store_true",
                        help="save single-video report to eval-dir")
    args = parser.parse_args(argv)

    if args.report:
        reports = load_evaluation_reports(args.eval_dir)
        summary = aggregate_reports(reports, args.eval_dir)
        if args.json:
            print(json.dumps(summary, indent=2, ensure_ascii=False))
        else:
            print(format_aggregate_text(summary))
        return 0 if summary["failed"] == 0 or not summary["total"] else 1

    if not args.video:
        parser.error("pass --video or --report")
    markers = _load_json(args.markers)
    updater_markers = _load_json(args.updater_markers)
    report = evaluate_video(
        slug=args.slug,
        capture_type=args.capture_type,
        processed_path=args.video,
        markers=markers,
        updater_markers=updater_markers,
        target_genres=target_genres_for_slug(args.slug) if args.slug != "unknown" else None,
    )
    if args.save:
        path = save_evaluation_report(report, args.eval_dir)
        print(f"Saved evaluation: {path}", file=sys.stderr)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(format_report_text(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
