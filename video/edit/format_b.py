"""
format_b.py — Format B (Collaborative Group Watchlist) programmatic template.

Builds the B1 storyboard (docs/bingewise-video-content-plan.md §Step 4) as an
EditSpec over up to three recordings and renders it through the normal
ffmpeg pipeline (video/edit/ffmpeg_processor.produce):

    [hook clip] -> [shared list opens] -> [partner adds / you tap] -> [payoff hold]

    source 0 = --screen-a   (produce() main input; list + payoff trims)
    source 1 = --hook       (optional live-action opener, slot 1)
    source 2 = --screen-b   (optional second-phone recording for the add slot;
                             when absent the add slot trims from --screen-a)

Variants are data, per the content plan's one-variable rule: --hook-id B1..B5
(or --hook-text), --slug (niche music/color via niche_styler.get_style),
trim points (--list-*/--add-*/--payoff-*), and caption overrides. Punch-in
zooms on taps are not in Segment yet — pre-crop inputs with
ffmpeg_processor.center_crop if a close-up is needed.

Examples:
    # Dry-run: print the spec without rendering (no files are probed)
    python3 video/edit/format_b.py --dry-run --screen-a a.mp4 --screen-b b.mp4 --hook h.mp4

    # Render (inputs must share resolution/fps; trims are validated vs ffprobe)
    python3 video/edit/format_b.py --screen-a list_and_payoff.mp4 \
        --screen-b partner_adds.mp4 --hook couch_hook.mp4 \
        --slug horror --hook-id B4 \
        --list-start 1 --list-end 5 --add-start 0 --add-end 3 \
        --payoff-start 8 --payoff-end 10 --out processed_videos/format_b_horror.mp4
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

log = logging.getLogger(__name__)

from video.edit.edit_spec import AudioCue, EditSpec, Segment, TextOverlay  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TAP_SFX = os.path.join(REPO_ROOT, "assets", "sfx", "tap_click.mp3")

# Hook matrix (content plan Step 3, Format B) — on-screen first-frame lines.
HOOK_MATRIX = {
    "B1": "We picked Friday's movie in 10 seconds.",
    "B2": "\"I don't mind, you pick.\" 30 minutes later…",
    "B3": "Partner pick locked. No veto needed.",
    "B4": "Our horror list ended the Friday argument.",
    "B5": "Send this to the person who picks every time.",
}

# Format B on-screen story script. `{title}` is filled from the capture's
# hero title (e.g. "Demon Slayer") so the beats name what is on screen:
# promise -> shared list -> she adds it -> it lands on my list -> pick locked
# -> share prompt.
DEFAULT_LIST_CAPTION = "One shared list. We both add."
DEFAULT_ADD_CAPTION = "She adds {title} from her phone."
DEFAULT_REFRESH_CAPTION = "It's already on my list."
DEFAULT_PAYOFF_CAPTION = "{title}. Locked in."
DEFAULT_PAYOFF_FALLBACK = "That's the movie."
DEFAULT_END_CAPTION = "Tag your movie-night co-pilot."


def _resolve_copy(text: str, title: str, fallback: str = "") -> str:
    """Fill `{title}` in a caption; use `fallback` when no title is known."""
    if not text:
        return text
    clean_title = (title or "").strip()
    if "{title}" in text:
        if clean_title:
            return text.replace("{title}", clean_title)
        return fallback or text.replace("{title}", "it")
    return text


def _style_for(slug: str) -> tuple[str, str | None]:
    """(color_preset, music_path) for a niche slug; neutral defaults otherwise."""
    if slug:
        from video.edit.niche_styler import get_style

        preset, music_path, _hook_text = get_style(slug)
        return preset, music_path
    music = os.path.join(REPO_ROOT, "assets", "music", "upbeat.mp3")
    return "neutral", (music if os.path.exists(music) else None)


def build_format_b_spec(
    *,
    slug: str = "",
    hook_id: str = "B1",
    hook_text: str | None = None,
    has_hook: bool = False,
    has_inline_hook: bool = False,
    inline_hook_dur: float = 2.0,
    has_screen_b: bool = False,
    hook_dur: float = 2.0,
    list_trim: tuple[float, float] = (0.0, 4.0),
    add_trim: tuple[float, float] = (4.0, 7.0),
    payoff_trim: tuple[float, float] = (7.0, 9.0),
    # Optional true dual-screen slot: primary [split_trim] + updater
    # [split_pair_trim] rendered simultaneously side-by-side.
    split_trim: tuple[float, float] | None = None,
    split_pair_trim: tuple[float, float] | None = None,
    split_pair_source: int | None = None,
    # Two-phone hook opener: primary + updater simultaneous windows rendered
    # inside two phone mockups (Segment.layout="phones").
    phone_hook_trim: tuple[float, float] | None = None,
    phone_hook_pair_trim: tuple[float, float] | None = None,
    phone_hook_pair_source: int | None = None,
    # Narrative script: title fills `{title}` tokens; refresh_offset is the
    # split-relative second where the recipient's refreshed list appears (adds
    # the "It's already on my list." beat before the payoff).
    title: str = "",
    refresh_offset: float | None = None,
    list_caption: str = DEFAULT_LIST_CAPTION,
    add_caption: str = DEFAULT_ADD_CAPTION,
    refresh_caption: str = DEFAULT_REFRESH_CAPTION,
    payoff_caption: str = DEFAULT_PAYOFF_CAPTION,
    end_caption: str = DEFAULT_END_CAPTION,
    with_sfx: bool = True,
    music_path: str | None = None,
) -> EditSpec:
    """Pure spec builder (no file I/O beyond style/music lookup)."""
    hook_line = hook_text or HOOK_MATRIX.get((hook_id or "B1").upper(), HOOK_MATRIX["B1"])
    resolved_list = _resolve_copy(list_caption, title)
    resolved_add = _resolve_copy(add_caption, title)
    resolved_refresh = _resolve_copy(refresh_caption, title)
    resolved_payoff = _resolve_copy(payoff_caption, title, fallback=DEFAULT_PAYOFF_FALLBACK)
    resolved_end = _resolve_copy(end_caption, title)
    # produce() extra_inputs are indexed 1..n in the order provided, so assign
    # source indexes dynamically from what is actually present.
    hook_src = 1 if has_hook else None
    screen_b_src = (1 + (1 if has_hook else 0)) if has_screen_b else 0

    segments: list[Segment] = []
    overlays: list[TextOverlay] = []
    cues: list[AudioCue] = []
    cursor = 0.0

    def caption(text: str, start: float, duration: float, y: str = "h*0.30") -> None:
        if text:
            overlays.append(TextOverlay(text, y=y, start=start, duration=max(0.5, duration)))

    phone_framed = False
    if phone_hook_trim and phone_hook_pair_trim and phone_hook_pair_source is not None:
        # Two-phone opener: both recordings play simultaneously inside two
        # phone mockups (left = recipient, right = updater). The phone-frame
        # presentation then stays on for the split and the single-phone payoff.
        hook_len = min(
            float(phone_hook_trim[1] - phone_hook_trim[0]),
            float(phone_hook_pair_trim[1] - phone_hook_pair_trim[0]),
        )
        if hook_len > 0.05:
            phone_framed = True
            segments.append(Segment(
                phone_hook_trim[0], round(phone_hook_trim[0] + hook_len, 4), 1.0,
                source=0, layout="phones",
                pair_source=phone_hook_pair_source,
                pair_start=phone_hook_pair_trim[0],
                pair_end=round(phone_hook_pair_trim[0] + hook_len, 4),
            ))
            caption(hook_line, 0.1, max(0.5, hook_len - 0.2), y="h*0.08")
            cursor += hook_len
    elif has_inline_hook and inline_hook_dur and inline_hook_dur > 0.05:
        # Hook clip is prepended inside the primary recording (source 0,
        # [0, hook_end]) — include it as the opener slot without an extra input.
        hook_len = min(float(inline_hook_dur), 2.5)
        segments.append(Segment(0.0, hook_len, 1.0, source=0))
        caption(hook_line, 0.1, max(0.5, hook_len - 0.2))
        cursor += hook_len
    elif has_hook:
        segments.append(Segment(0.0, hook_dur, 1.0, source=hook_src))
        caption(hook_line, 0.2, hook_dur - 0.3)
        cursor += hook_dur

    if split_trim and split_pair_trim and split_pair_source is not None:
        # True two-video-at-once segment: primary (recipient list) and updater
        # (partner add/search) play simultaneously in a side-by-side split.
        split_len = split_trim[1] - split_trim[0]
        segments.append(Segment(
            split_trim[0], split_trim[1], 1.0, source=0,
            layout="phones" if phone_framed else "split",
            pair_source=split_pair_source,
            pair_start=split_pair_trim[0], pair_end=split_pair_trim[1],
        ))
        # Phones occupy the vertical centre; captions live in the top band.
        first_dur = min(2.6, max(1.2, split_len * 0.42))
        caption(resolved_list, cursor + 0.2, first_dur, y="h*0.11")
        if refresh_offset is not None and 0.8 < refresh_offset < split_len - 0.8:
            # Three beats: list -> she adds it -> it lands on my list.
            add_start = min(first_dur + 0.1, max(0.9, refresh_offset - 0.5))
            add_dur = max(0.8, refresh_offset - add_start - 0.1)
            caption(resolved_add, cursor + add_start, add_dur, y="h*0.11")
            caption(resolved_refresh, cursor + refresh_offset,
                    max(0.8, split_len - refresh_offset), y="h*0.11")
        elif split_len > first_dur + 1.0:
            caption(resolved_add, cursor + first_dur + 0.1,
                    max(0.8, split_len - first_dur - 0.3), y="h*0.11")
        if with_sfx and os.path.exists(TAP_SFX):
            cues.append(AudioCue(TAP_SFX, start=cursor + max(0.5, split_len - 0.8), volume=0.8))
        cursor += split_len
    else:
        list_len = list_trim[1] - list_trim[0]
        segments.append(Segment(list_trim[0], list_trim[1], 1.0, source=0))
        caption(resolved_list, cursor + 0.2, list_len - 0.4)
        cursor += list_len

        add_len = add_trim[1] - add_trim[0]
        segments.append(Segment(add_trim[0], add_trim[1], 1.0, source=screen_b_src))
        caption(resolved_add, cursor + 0.2, add_len - 0.4)
        if with_sfx and os.path.exists(TAP_SFX):
            cues.append(AudioCue(TAP_SFX, start=cursor + 0.1, volume=0.8))
        cursor += add_len

    payoff_start_out = cursor
    payoff_len = payoff_trim[1] - payoff_trim[0]
    segments.append(Segment(
        payoff_trim[0], payoff_trim[1], 1.0, source=0,
        layout="phone" if phone_framed else "single",
    ))
    # Phone-framed payoff keeps captions in the top band above the phone so
    # the detail screen stays visible; full-bleed payoff keeps captions over it.
    if phone_framed:
        # Leave the final 2.2s clear so the title payoff and the share prompt
        # play as two distinct beats instead of stacking.
        caption(resolved_payoff, cursor + 0.3, max(0.8, payoff_len - 2.85), y="h*0.10")
        cursor += payoff_len
        if resolved_end:
            caption(resolved_end, max(payoff_start_out, cursor - 2.2), 2.0, y="h*0.22")
    else:
        caption(resolved_payoff, cursor + 0.3, payoff_len - 0.6)
        cursor += payoff_len
        if resolved_end:
            caption(resolved_end, max(payoff_start_out, cursor - 2.0), 1.8, y="h*0.55")

    preset, default_music_path = _style_for(slug)
    resolved_music_path = music_path if music_path is not None else default_music_path
    return EditSpec(
        segments=segments,
        overlays=overlays,
        music_path=resolved_music_path,
        color_preset=preset,
        audio_cues=cues,
    )


def _marker_time(markers: dict, keys: tuple[str, ...], fallback: float) -> float:
    """First numeric marker among `keys`, else `fallback`."""
    for key in keys:
        value = (markers or {}).get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return float(fallback)


def _num_or_none(markers: dict | None, key: str):
    value = (markers or {}).get(key)
    if isinstance(value, bool):
        return None
    return float(value) if isinstance(value, (int, float)) else None


def build_format_b_spec_from_markers(
    *,
    slug: str = "",
    primary_markers: dict | None = None,
    updater_markers: dict | None = None,
    hook_id: str = "B1",
    hook_text: str | None = None,
    with_sfx: bool = True,
) -> tuple[EditSpec, dict]:
    """Derive a Format B spec from a type4 dual capture's marker sidecars.

    New dual captures are rendered as a true **two-videos-at-once** edit:
    the recipient list view (source 0) and the updater search -> detail ->
    Track title -> add flow (source 1) play simultaneously side-by-side for
    the shared-add window, aligned by the capture clock offset. Then the
    recipient's refreshed-list + newly-added-hero detail is the payoff.

    The captured updater and recipient recordings are synchronized via
    `dual_clock_offset_ms` (B_start - A_start): updater_time =
    (primary_time - hook_end) + offset. Older captures without that marker
    still render — either synchronized with offset=0 or falling back to the
    sequential list -> add -> payoff slots when markers are incomplete.

    Returns `(spec, meta)` with the derived trims/clock data for logs/tests.
    """
    pm = primary_markers or {}
    um = updater_markers or {}

    hook_end = _num_or_none(pm, "hook_end") or 0.0
    has_inline_hook = hook_end > 0.25
    inline_hook_dur = min(hook_end, 2.5) if has_inline_hook else 0.0
    hook_seconds = inline_hook_dur

    delta_s = float((_num_or_none(pm, "dual_clock_offset_ms")
                     or _num_or_none(um, "dual_clock_offset_ms") or 0.0)) / 1000.0

    watch_start = _marker_time(pm, ("watchlist_start",), 0.0)
    list_refresh_start = _marker_time(
        pm, ("list_refresh_start", "list_refresh_shown", "detail_open", "watchlist_end"),
        watch_start + 4.0)
    list_refresh_shown = _marker_time(
        pm, ("list_refresh_shown", "detail_open", "watchlist_end"),
        max(list_refresh_start, watch_start + 4.5))
    detail_open = _marker_time(pm, ("detail_open", "watchlist_end"), list_refresh_shown)
    watchlist_end = _marker_time(pm, ("watchlist_end", "detail_open"), detail_open + 1.5)

    add_start = _marker_time(um, ("search_start", "detail_open"), 0.0)
    add_end = _marker_time(um, ("saved_end", "detail_open"), add_start + 3.0)
    if add_end <= add_start:
        add_end = add_start + 3.0

    # ── True simultaneous split-screen window ──────────────────────────────
    # Mapped updater search_start -> primary time: p = u + hook_end - delta.
    # The split also stays up through the recipient's refresh reveal + hold, so
    # you SEE the new item land on the first/recipient screen before the edit
    # merges back to one full-screen payoff.
    split_trim = None
    split_pair_trim = None
    mapped_search = _num_or_none(um, "search_start")
    mapped_saved = _num_or_none(um, "saved_end")
    refresh_hold_s = 2.4
    refresh_shown_raw = _num_or_none(pm, "list_refresh_shown")
    if (mapped_search is not None and mapped_saved is not None
            and mapped_saved > mapped_search + 0.5):
        p_search = mapped_search + hook_seconds - delta_s
        p_saved = mapped_saved + hook_seconds - delta_s
        split_start = max(watch_start, p_search)
        split_end = p_saved
        if refresh_shown_raw is not None and refresh_shown_raw > split_start:
            split_end = max(split_end, refresh_shown_raw + refresh_hold_s)
        # Keep the dual window under 14s; if the refresh reveal would fall
        # outside it, trim from the front so the new item is still seen on the
        # first/recipient screen before the edit merges to one full screen.
        if split_end - split_start > 14.0:
            split_start = split_end - 14.0
        if split_end - split_start >= 1.5:
            pair_start = split_start - hook_seconds + delta_s
            pair_end = pair_start + (split_end - split_start)
            split_trim = (round(split_start, 4), round(split_end, 4))
            split_pair_trim = (round(pair_start, 4), round(pair_end, 4))

    # Two-phone hook opener: use the first `hook_seconds` of the synced split
    # window inside two phone mockups, then expand to the full split-screen for
    # the rest (no repeated footage, same real-time sync).
    phone_hook_trim = None
    phone_hook_pair_trim = None
    hook_from_split = False
    if (split_trim and split_pair_trim and has_inline_hook
            and inline_hook_dur >= 0.5
            and (split_trim[1] - split_trim[0]) >= inline_hook_dur + 3.0):
        hook_from_split = True
        phone_hook_trim = (split_trim[0], round(split_trim[0] + inline_hook_dur, 4))
        phone_hook_pair_trim = (
            split_pair_trim[0],
            round(split_pair_trim[0] + inline_hook_dur, 4),
        )
        split_trim = (phone_hook_trim[1], split_trim[1])
        split_pair_trim = (phone_hook_pair_trim[1], split_pair_trim[1])

    if split_trim:
        list_trim = (watch_start, split_trim[0])
        add_trim = split_pair_trim
        payoff_start = max(
            split_trim[1],
            list_refresh_start,
            list_refresh_shown - 0.8,
        )
        payoff_end = watchlist_end
        if payoff_end <= payoff_start + 1.0:
            payoff_end = payoff_start + 3.0
        if payoff_end - payoff_start > 7.5:
            payoff_end = payoff_start + 7.5
        # Pull the total back under 20s if a slow capture pushed it over.
        if hook_from_split:
            total = ((phone_hook_trim[1] - phone_hook_trim[0])
                     + (split_trim[1] - split_trim[0])
                     + (payoff_end - payoff_start))
        else:
            total = hook_seconds + (split_trim[1] - split_trim[0]) + (payoff_end - payoff_start)
        if total > 20.0:
            overflow = total - 20.0
            payoff_len = payoff_end - payoff_start
            if payoff_len > 3.0:
                cut = min(overflow, payoff_len - 3.0)
                payoff_end -= cut
                overflow -= cut
            if overflow > 0:
                split_len = split_trim[1] - split_trim[0]
                cut = min(overflow, max(0.0, split_len - 3.0))
                split_trim = (split_trim[0], round(split_trim[1] - cut, 4))
                split_pair_trim = (split_pair_trim[0], round(split_pair_trim[1] - cut, 4))
        trims = {
            "list_trim": list_trim,
            "add_trim": add_trim,
            "payoff_trim": (payoff_start, payoff_end),
            "split_trim": split_trim,
            "split_pair_trim": split_pair_trim,
            "split_pair_source": 1,
        }
        if phone_hook_trim and phone_hook_pair_trim:
            trims["phone_hook_trim"] = phone_hook_trim
            trims["phone_hook_pair_trim"] = phone_hook_pair_trim
        if refresh_shown_raw is not None and split_trim:
            # Split-relative output second where the recipient's refreshed list
            # appears (lead by 0.5s so the copy lands with the visual change).
            rel = (refresh_shown_raw - 0.5) - split_trim[0]
            if 0.8 < rel < (split_trim[1] - split_trim[0]) - 0.8:
                trims["split_refresh_offset"] = round(rel, 3)
    else:
        # Sequential fallback (old captures / missing updater markers).
        list_end = list_refresh_start
        if list_end > watch_start + 5.0:
            list_end = watch_start + 5.0
        if list_end <= watch_start:
            list_end = watch_start + 4.0
        payoff_start = max(
            _marker_time(pm, ("list_refresh_shown", "detail_open"), list_end),
            list_end)
        payoff_end = watchlist_end
        if payoff_end <= payoff_start:
            payoff_end = payoff_start + 2.0
        if payoff_end - payoff_start > 7.5:
            payoff_end = payoff_start + 7.5
        trims = {
            "list_trim": (watch_start, list_end),
            "add_trim": (add_start, add_end),
            "payoff_trim": (payoff_start, payoff_end),
        }

    if has_inline_hook:
        trims["hook_trim"] = (0.0, inline_hook_dur)

    hero_title = str(
        pm.get("hero_title")
        or um.get("hero_title")
        or um.get("added_title")
        or pm.get("added_title")
        or ""
    ).strip()
    if ":" in hero_title:
        hero_title = hero_title.split(":", 1)[0].strip()

    # Content-aware music bed for the shared-watchlist/Format B video: derive
    # the profile from the capture markers (vibe picks, hero/added title,
    # feed/explore audits) instead of the legacy slug->one-track default.
    selected_music_path = None
    music_selection = None
    try:
        from video.edit.music_selector import select_music_for_list
        music_markers = dict(pm or {})
        for key in ("added_title", "hero_title", "search_query", "hook_title"):
            if not music_markers.get(key) and um.get(key):
                music_markers[key] = um.get(key)
        music_markers.setdefault("capture_type", "shared_watchlist")
        music_selection = select_music_for_list(slug, markers=music_markers)
        if (music_selection and music_selection.get("path")
                and os.path.exists(music_selection["path"])):
            selected_music_path = music_selection["path"]
            log.info("format_b: selected music %s for %s — %s",
                     music_selection.get("filename"), slug,
                     "; ".join(music_selection.get("reasons") or []))
    except Exception as exc:
        log.warning("format_b: music selection failed (%s) — using niche default", exc)

    spec = build_format_b_spec(
        slug=slug,
        hook_id=hook_id,
        hook_text=hook_text,
        has_hook=False,
        has_inline_hook=has_inline_hook,
        inline_hook_dur=inline_hook_dur,
        has_screen_b=True,
        list_trim=trims["list_trim"],
        add_trim=trims["add_trim"],
        payoff_trim=trims["payoff_trim"],
        split_trim=trims.get("split_trim"),
        split_pair_trim=trims.get("split_pair_trim"),
        split_pair_source=(1 if trims.get("split_trim") else None),
        phone_hook_trim=trims.get("phone_hook_trim"),
        phone_hook_pair_trim=trims.get("phone_hook_pair_trim"),
        phone_hook_pair_source=(1 if trims.get("phone_hook_trim") else None),
        title=hero_title,
        refresh_offset=trims.get("split_refresh_offset"),
        with_sfx=with_sfx,
        music_path=selected_music_path,
    )
    if trims.get("split_trim"):
        spec.edit_variant = "format_b_dual_split"
    elif has_inline_hook:
        spec.edit_variant = "format_b_inline_hook"
    else:
        spec.edit_variant = "format_b"
    meta = {"screen_b_source": 1, "dual_clock_offset_ms": int(round(delta_s * 1000)), **trims}
    if music_selection:
        meta["music_filename"] = music_selection.get("filename")
        meta["music_score"] = music_selection.get("score")
    return spec, meta


def _probe_duration(path: str) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        capture_output=True, text=True, timeout=60,
    )
    if out.returncode != 0 or not out.stdout.strip():
        raise SystemExit(f"error: ffprobe failed for {path}: {out.stderr.strip()[:200]}")
    return float(out.stdout.strip())


def _spec_summary(spec: EditSpec) -> dict:
    segments = []
    for s in spec.segments:
        row = {"source": s.source, "start": s.start, "end": s.end, "speed": s.speed}
        if getattr(s, "layout", "single") != "single":
            row.update({
                "layout": s.layout,
                "pair_source": s.pair_source,
                "pair_start": s.pair_start,
                "pair_end": s.pair_end,
            })
        segments.append(row)
    return {
        "segments": segments,
        "overlays": [
            {"text": o.text, "start": o.start, "duration": o.duration, "y": o.y}
            for o in spec.overlays
        ],
        "audio_cues": [
            {"path": c.path, "start": c.start, "volume": c.volume} for c in spec.audio_cues
        ],
        "music_path": spec.music_path,
        "color_preset": spec.color_preset,
        "total_duration": sum(s.end - s.start for s in spec.segments),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--screen-a", required=True, help="primary recording: list open + payoff trims (source 0)")
    p.add_argument("--screen-b", default=None, help="optional second-phone recording for the add slot")
    p.add_argument("--hook", default=None, help="optional live-action hook clip (first slot, --hook-dur seconds)")
    p.add_argument("--hook-dur", type=float, default=2.0)
    p.add_argument("--slug", default="", help="niche slug for music/color preset (niche_styler)")
    p.add_argument("--hook-id", default="B1", help="hook matrix id B1..B5 (ignored when --hook-text given)")
    p.add_argument("--hook-text", default=None, help="custom on-screen hook line")
    p.add_argument("--list-start", type=float, default=0.0)
    p.add_argument("--list-end", type=float, default=4.0)
    p.add_argument("--add-start", type=float, default=4.0)
    p.add_argument("--add-end", type=float, default=7.0)
    p.add_argument("--payoff-start", type=float, default=7.0)
    p.add_argument("--payoff-end", type=float, default=9.0)
    p.add_argument("--title", default="", help="hero title injected into {title} captions")
    p.add_argument("--list-caption", default=DEFAULT_LIST_CAPTION)
    p.add_argument("--add-caption", default=DEFAULT_ADD_CAPTION)
    p.add_argument("--refresh-caption", default=DEFAULT_REFRESH_CAPTION)
    p.add_argument("--payoff-caption", default=DEFAULT_PAYOFF_CAPTION)
    p.add_argument("--end-caption", default=DEFAULT_END_CAPTION)
    p.add_argument("--no-sfx", action="store_true", help="skip tap-click cues")
    p.add_argument("--out", default=None, help="final mp4 path (default: produce() output next to --screen-a)")
    p.add_argument("--dry-run", action="store_true", help="print spec JSON and exit (no probing/rendering)")
    args = p.parse_args(argv)

    for name, start, end in (
        ("list", args.list_start, args.list_end),
        ("add", args.add_start, args.add_end),
        ("payoff", args.payoff_start, args.payoff_end),
    ):
        if end <= start:
            p.error(f"--{name}-end ({end}) must be greater than --{name}-start ({start})")
    if not args.hook_text and (args.hook_id or "B1").upper() not in HOOK_MATRIX:
        p.error(f"--hook-id must be one of {sorted(HOOK_MATRIX)} (or pass --hook-text)")

    spec = build_format_b_spec(
        slug=args.slug,
        hook_id=args.hook_id,
        hook_text=args.hook_text,
        has_hook=bool(args.hook),
        has_screen_b=bool(args.screen_b),
        hook_dur=args.hook_dur,
        list_trim=(args.list_start, args.list_end),
        add_trim=(args.add_start, args.add_end),
        payoff_trim=(args.payoff_start, args.payoff_end),
        title=args.title,
        list_caption=args.list_caption,
        add_caption=args.add_caption,
        refresh_caption=args.refresh_caption,
        payoff_caption=args.payoff_caption,
        end_caption=args.end_caption,
        with_sfx=not args.no_sfx,
    )

    if args.dry_run:
        print(json.dumps(_spec_summary(spec), indent=2))
        return 0

    extras_src: list[tuple[int, str]] = []
    if args.hook:
        extras_src.append((1, args.hook))
    if args.screen_b:
        extras_src.append(((2 if args.hook else 1), args.screen_b))
    sources = {0: args.screen_a, **dict(extras_src)}

    for src_idx, path in sources.items():
        if not os.path.exists(path):
            p.error(f"source {src_idx} file not found: {path}")
    durations = {idx: _probe_duration(path) for idx, path in sources.items()}
    slot_sources = [(s, sources[s.source]) for s in spec.segments]
    for seg, path in slot_sources:
        dur = durations[seg.source]
        if seg.end > dur:
            p.error(
                f"trim {seg.start}-{seg.end}s exceeds duration of {path} ({dur:.2f}s) "
                f"for source {seg.source}; fix --*-start/--*-end or use a longer recording")

    from video.edit.ffmpeg_processor import produce

    extra_inputs = [path for _idx, path in sorted(extras_src)]
    rendered = produce(args.screen_a, spec, extra_inputs=extra_inputs or None)
    final = rendered
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        shutil.move(rendered, args.out)
        final = args.out
    print(json.dumps({"output": final, **_spec_summary(spec)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
