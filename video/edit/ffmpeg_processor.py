"""
ffmpeg_processor.py — formats raw device recordings for TikTok/Reels.

Modes:
  - produce     : full pipeline — freeze trimming, speed ramp, color grade, text overlay, music
  - center_crop : simple centre 9:16 crop (legacy)
  - pan         : animated pan (legacy)
"""

from __future__ import annotations
import os
import re
import sys
import subprocess
import ffmpeg
import logging
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from config import PROCESSED_DIR
from video.edit.edit_spec import EditSpec
from video.edit.niche_styler import COLOR_PRESETS

log = logging.getLogger(__name__)

# Target output dimensions for TikTok / Instagram Reels
OUTPUT_WIDTH  = 1080
OUTPUT_HEIGHT = 1920

# drawtext never auto-wraps, so long overlay text just runs off both frame
# edges at render time. Fraction of OUTPUT_WIDTH text is allowed to fill
# before _wrap_text breaks it onto another line.
TEXT_MAX_WIDTH_FRACTION = 0.9

# Raw adb screenrecord captures include the Android status bar (top) and
# system nav bar (bottom) — crop them out so only app content is visible,
# then scale back up to fill the frame. Approximate for a ~411dpi/1080px-wide
# device (24dp status bar, 48dp 3-button nav bar at that density). Chrome
# height scales with source width (density), so non-1080-wide captures get
# proportionally-sized crops to avoid over-cropping/vertically stretching.
OS_CHROME_TOP_PX    = 65
OS_CHROME_BOTTOM_PX = 130
OS_CHROME_REF_WIDTH = 1080


def _wrap_text(text: str, fontsize: int, max_width: float = OUTPUT_WIDTH * TEXT_MAX_WIDTH_FRACTION) -> str:
    """Greedy word-wrap into a '\\n'-joined string drawtext will render as
    multiple lines. ffmpeg has no text-measurement API, so character width is
    estimated (~0.58x fontsize, a reasonable average for the default sans
    font) rather than measured exactly."""
    avg_char_w = fontsize * 0.58
    max_chars = max(1, int(max_width / avg_char_w))
    words = text.split()
    lines, current = [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return "\n".join(lines)


def _output_path(input_path: str) -> str:
    os.makedirs(PROCESSED_DIR, exist_ok=True)
    basename = os.path.splitext(os.path.basename(input_path))[0]
    return os.path.join(os.path.abspath(PROCESSED_DIR), f"{basename}_reels.mp4")


def center_crop(input_path: str) -> str:
    """
    Crop the centre 9:16 region from the input video.
    Works best when the device is recorded in portrait at 1080x1920
    (which is what adb screenrecord --size 1080x1920 produces).
    If the source is already 1080x1920, this is a no-op crop that just
    re-encodes to a clean output file.
    """
    out = _output_path(input_path)
    log.info(f"center_crop: {input_path} → {out}")

    probe  = ffmpeg.probe(input_path)
    vstream = next(s for s in probe["streams"] if s["codec_type"] == "video")
    src_w  = int(vstream["width"])
    src_h  = int(vstream["height"])

    # Calculate crop box centred in the source frame
    crop_h = src_h
    crop_w = int(crop_h * OUTPUT_WIDTH / OUTPUT_HEIGHT)

    if crop_w > src_w:
        crop_w = src_w
        crop_h = int(crop_w * OUTPUT_HEIGHT / OUTPUT_WIDTH)

    x_offset = (src_w - crop_w) // 2
    y_offset = (src_h - crop_h) // 2

    (
        ffmpeg
        .input(input_path)
        .video
        .filter("crop", crop_w, crop_h, x_offset, y_offset)
        .filter("scale", OUTPUT_WIDTH, OUTPUT_HEIGHT)
        .output(
            out,
            vcodec="libx264",
            acodec="aac",
            crf=18,
            preset="fast",
            movflags="+faststart"
        )
        .overwrite_output()
        .run(quiet=True)
    )

    log.info(f"center_crop complete: {out}")
    return out


def pan(input_path: str, direction: str = "left_to_right") -> str:
    """
    Animate a slow pan across the video using the zoompan filter.

    direction options:
      "left_to_right" — pans from left edge to right edge
      "top_to_bottom" — pans from top edge to bottom edge

    Best used when the recording is wider than 9:16 (e.g. landscape capture).
    """
    out = _output_path(input_path)
    log.info(f"pan ({direction}): {input_path} → {out}")

    probe   = ffmpeg.probe(input_path)
    vstream = next(s for s in probe["streams"] if s["codec_type"] == "video")
    src_w   = int(vstream["width"])
    src_h   = int(vstream["height"])
    fps_raw = vstream.get("r_frame_rate", "30/1")
    num, den = map(int, fps_raw.split("/"))
    fps     = num / den

    duration_s = float(probe["format"]["duration"])
    total_frames = int(duration_s * fps)

    # zoompan operates on individual frames; output size is OUTPUT_WIDTH x OUTPUT_HEIGHT
    if direction == "left_to_right":
        # x moves from 0 to (src_w - OUTPUT_WIDTH) over the video duration
        x_expr = f"on*{max(src_w - OUTPUT_WIDTH, 0)}/{total_frames}"
        y_expr = f"{(src_h - OUTPUT_HEIGHT) // 2}"
    elif direction == "top_to_bottom":
        x_expr = f"{(src_w - OUTPUT_WIDTH) // 2}"
        y_expr = f"on*{max(src_h - OUTPUT_HEIGHT, 0)}/{total_frames}"
    else:
        raise ValueError(f"Unknown pan direction: {direction}")

    (
        ffmpeg
        .input(input_path)
        .video
        .filter(
            "zoompan",
            z="1",
            x=x_expr,
            y=y_expr,
            d=1,
            s=f"{OUTPUT_WIDTH}x{OUTPUT_HEIGHT}",
            fps=fps
        )
        .output(
            out,
            vcodec="libx264",
            acodec="aac",
            crf=18,
            preset="fast",
            movflags="+faststart"
        )
        .overwrite_output()
        .run(quiet=True)
    )

    log.info(f"pan complete: {out}")
    return out


def _crop_params(src_w: int, src_h: int) -> tuple[int, int, int, int]:
    """Return (crop_w, crop_h, x_offset, y_offset) for a centre 9:16 crop."""
    crop_h = src_h
    crop_w = int(crop_h * OUTPUT_WIDTH / OUTPUT_HEIGHT)
    if crop_w > src_w:
        crop_w = src_w
        crop_h = int(crop_w * OUTPUT_HEIGHT / OUTPUT_WIDTH)
    return crop_w, crop_h, (src_w - crop_w) // 2, (src_h - crop_h) // 2


def _output_duration(segments: list) -> float:
    return sum((s.end - s.start) / s.speed for s in segments)


def _build_filter_complex(
    edit_spec: EditSpec,
    src_w: int,
    src_h: int,
    out_dur: float,
    music_idx: Optional[int],
    cue_indices: list,
    logo_idx: Optional[int],
    badge_indices: list,
    image_indices: Optional[list] = None,
    frame_idx: Optional[int] = None,
    single_frame_idx: Optional[int] = None,
    crop_os_chrome: bool = True,
) -> tuple:
    """
    Build the -filter_complex string.

    music_idx/cue_indices/logo_idx/badge_indices are the ffmpeg -i input indices
    produce() assigned to each extra stream (None/[] if that stream isn't present
    for this edit) — resolved by the caller since input order has to match the
    actual `-i` flags on the command line.

    Returns (filter_complex_str, video_out_label, audio_out_label_or_None).
    """
    segments      = edit_spec.segments
    overlays      = edit_spec.overlays
    color_preset  = edit_spec.color_preset
    parts = []

    # Clamp so fade-in/out never overlap on a very short clip
    fd = max(min(edit_spec.loop_fade_duration, out_dur / 4), 0.0)

    # 1. Normalize each segment to the final 1080x1920 frame **before** concat
    #    (centre crop -> crop OS chrome -> scale). Normalizing per segment lets
    #    a dual split-screen segment compose two normalized sources side-by-side
    #    while regular slices still concatenate identically.
    cw, ch, cx, cy = _crop_params(src_w, src_h)
    if crop_os_chrome:
        # Android screenrecord captures carry status/nav bars; crop them.
        chrome_scale = src_w / OS_CHROME_REF_WIDTH
        top_crop = min(int(OS_CHROME_TOP_PX * chrome_scale), ch - 1)
        bottom_crop = min(int(OS_CHROME_BOTTOM_PX * chrome_scale), ch - top_crop - 1)
        inner_h = ch - top_crop - bottom_crop
        norm = (
            f"crop={cw}:{ch}:{cx}:{cy},"
            f"crop={cw}:{inner_h}:0:{top_crop},"
            f"scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT},setsar=1,fps=30,format=yuv420p"
        )
    else:
        # Web/browser recordings have no OS chrome — keep the full frame so
        # the app's header and bottom nav stay visible.
        norm = (
            f"crop={cw}:{ch}:{cx}:{cy},"
            f"scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT},setsar=1,fps=30,format=yuv420p"
        )

    # Side-by-side dual-phone panel geometry (9:16 exact panels inside 9:16
    # Reel, with dark bands above/below for captions).
    margin = 12
    panel_w = 522
    panel_h = 928
    panel_y = (OUTPUT_HEIGHT - panel_h) // 2
    panel_x2 = margin + panel_w + margin

    for i, seg in enumerate(segments):
        layout = getattr(seg, "layout", "single")
        has_pair = (
            seg.pair_source is not None
            and seg.pair_start is not None
            and seg.pair_end is not None
        )
        if layout == "phone":
            # Single centered phone mockup (payoff segment) on the same
            # backdrop/frame as the two-phone hook and split.
            dur = (seg.end - seg.start) / max(seg.speed, 0.01)
            a_end = seg.start + dur * seg.speed
            from video.edit.two_phone_hook import (
                SCREEN_W, SCREEN_H, SINGLE_SCREEN_X, SCREEN_Y,
            )
            parts.append(
                f"[{seg.source}:v]trim=start={seg.start:.4f}:end={a_end:.4f},"
                f"setpts=(PTS-STARTPTS)/{seg.speed:.4f},{norm},"
                f"scale={SCREEN_W}:{SCREEN_H}[phone1_a{i}]"
            )
            parts.append(
                f"color=c=0x0A0A12:s={OUTPUT_WIDTH}x{OUTPUT_HEIGHT}:r=30:d={dur:.4f}[phone1_bg{i}]"
            )
            parts.append(
                f"[phone1_bg{i}][phone1_a{i}]overlay=x={SINGLE_SCREEN_X}:y={SCREEN_Y}:shortest=1[phone1_s{i}]"
            )
            if single_frame_idx is not None:
                parts.append(
                    f"[{single_frame_idx}:v]format=rgba,setpts=PTS-STARTPTS[phone1_frame{i}]"
                )
                parts.append(
                    f"[phone1_s{i}][phone1_frame{i}]overlay=x=0:y=0:shortest=1,"
                    f"format=yuv420p[v{i}]"
                )
            else:
                parts.append(f"[phone1_s{i}]format=yuv420p[v{i}]")
        elif layout in ("split", "phones") and has_pair:
            dur = min(seg.end - seg.start, seg.pair_end - seg.pair_start) / max(seg.speed, 0.01)
            a_end = seg.start + dur * seg.speed
            b_start = seg.pair_start
            b_end = b_start + dur * seg.speed
            if layout == "phones":
                # Two-phone hook opener: each recording plays inside a phone
                # screen window; the RGBA frame PNG (bezel, island, rounded
                # corners) is overlaid on top.
                from video.edit.two_phone_hook import (
                    SCREEN_W, SCREEN_H, LEFT_SCREEN_X, RIGHT_SCREEN_X, SCREEN_Y,
                )
                parts.append(
                    f"[{seg.source}:v]trim=start={seg.start:.4f}:end={a_end:.4f},"
                    f"setpts=(PTS-STARTPTS)/{seg.speed:.4f},{norm},"
                    f"scale={SCREEN_W}:{SCREEN_H}[phone_a{i}]"
                )
                parts.append(
                    f"[{seg.pair_source}:v]trim=start={b_start:.4f}:end={b_end:.4f},"
                    f"setpts=(PTS-STARTPTS)/{seg.speed:.4f},{norm},"
                    f"scale={SCREEN_W}:{SCREEN_H}[phone_b{i}]"
                )
                parts.append(
                    f"color=c=0x0A0A12:s={OUTPUT_WIDTH}x{OUTPUT_HEIGHT}:r=30:d={dur:.4f}[phone_bg{i}]"
                )
                parts.append(
                    f"[phone_bg{i}][phone_a{i}]overlay=x={LEFT_SCREEN_X}:y={SCREEN_Y}:shortest=1[phone_l{i}]"
                )
                parts.append(
                    f"[phone_l{i}][phone_b{i}]overlay=x={RIGHT_SCREEN_X}:y={SCREEN_Y}:shortest=1[phone_r{i}]"
                )
                if frame_idx is not None:
                    parts.append(
                        f"[{frame_idx}:v]format=rgba,setpts=PTS-STARTPTS[phone_frame{i}]"
                    )
                    parts.append(
                        f"[phone_r{i}][phone_frame{i}]overlay=x=0:y=0:shortest=1,"
                        f"format=yuv420p[v{i}]"
                    )
                else:
                    parts.append(f"[phone_r{i}]format=yuv420p[v{i}]")
            else:
                parts.append(
                    f"[{seg.source}:v]trim=start={seg.start:.4f}:end={a_end:.4f},"
                    f"setpts=(PTS-STARTPTS)/{seg.speed:.4f},{norm},"
                    f"scale={panel_w}:{panel_h}[split_a{i}]"
                )
                parts.append(
                    f"[{seg.pair_source}:v]trim=start={b_start:.4f}:end={b_end:.4f},"
                    f"setpts=(PTS-STARTPTS)/{seg.speed:.4f},{norm},"
                    f"scale={panel_w}:{panel_h}[split_b{i}]"
                )
                parts.append(
                    f"color=c=0x0E0E13:s={OUTPUT_WIDTH}x{OUTPUT_HEIGHT}:r=30:d={dur:.4f}[split_bg{i}]"
                )
                parts.append(
                    f"[split_bg{i}][split_a{i}]overlay=x={margin}:y={panel_y}:shortest=1[split_t{i}]"
                )
                parts.append(
                    f"[split_t{i}][split_b{i}]overlay=x={panel_x2}:y={panel_y}:shortest=1,"
                    f"format=yuv420p[v{i}]"
                )
        else:
            parts.append(
                f"[{seg.source}:v]trim=start={seg.start:.4f}:end={seg.end:.4f},"
                f"setpts=(PTS-STARTPTS)/{seg.speed:.4f},{norm}[v{i}]"
            )

    # 2. Concat all normalized segments
    n = len(segments)
    concat_inputs = "".join(f"[v{i}]" for i in range(n))
    parts.append(f"{concat_inputs}concat=n={n}:v=1:a=0[vcat]")

    # 3. Color grade (chain depends on which filters the preset uses)
    chain = "vcat"
    preset = COLOR_PRESETS.get(color_preset, {})
    if "colorbalance" in preset:
        parts.append(f"[{chain}]colorbalance={preset['colorbalance']}[vcb]")
        chain = "vcb"
    if "eq" in preset:
        parts.append(f"[{chain}]eq={preset['eq']}[veq]")
        chain = "veq"

    # 3a. Story-card image overlays — full-frame PNGs (intro cover / CTA card).
    # Applied BEFORE captions so Format B/standard captions stay visible over
    # the intro card instead of being painted underneath it.
    for j, idx in enumerate(image_indices or []):
        ov = edit_spec.image_overlays[j]
        enable = f"between(t,{ov.start:.2f},{ov.start + ov.duration:.2f})"
        parts.append(
            f"[{idx}:v]scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}[img{j}]"
        )
        parts.append(f"[{chain}][img{j}]overlay=x=0:y=0:enable='{enable}'[vimg{j}]")
        chain = f"vimg{j}"

    # 4. Text overlays (timed via ffmpeg enable expression) — drawn after story
    #    cards so the hook/caption copy is readable on top of the intro card.
    for j, ov in enumerate(overlays):
        wrapped_text = _wrap_text(ov.text, ov.fontsize)
        safe_text = wrapped_text.replace("\\", "\\\\").replace("'", "’").replace(":", "\\:")
        t_end = ov.start + ov.duration
        enable = f"between(t,{ov.start:.2f},{t_end:.2f})"
        box_str = f":box=1:boxcolor={ov.boxcolor}:boxborderw=16" if ov.box else ""
        parts.append(
            f"[{chain}]drawtext="
            f"text='{safe_text}':"
            f"text_align=C:"
            f"fontsize={ov.fontsize}:"
            f"fontcolor={ov.fontcolor}:"
            f"shadowx=2:shadowy=2:shadowcolor=black@0.8:"
            f"x={ov.x}:y={ov.y}:"
            f"enable='{enable}'"
            f"{box_str}[vt{j}]"
        )
        chain = f"vt{j}"

    # 5b. Transition — quick dip-to-black blink at a given output timestamp (the
    # hook→feed reveal beat), same proven enable-gated eq pattern as the end-card
    # blink below: hard dip to black for ~0.15s, so the cut from the mockup hook
    # into the real app reads as an intentional beat instead of a jarring jump.
    if edit_spec.transition_start is not None:
        t_dip = max(min(0.15, out_dur / 6, edit_spec.transition_start / 2), 0.0)
        if t_dip > 0.01:
            t_enable = f"between(t,{edit_spec.transition_start:.3f},{edit_spec.transition_start + t_dip:.3f})"
            parts.append(f"[{chain}]eq=brightness=-1:enable='{t_enable}'[vtrans]")
            chain = "vtrans"

    # 6. End card — darken the background, then overlay the logo and any store
    # badges, all confined to [start, start+duration). eq's enable-disabled
    # passthrough never changes frame size, so this is safe to chain unconditionally.
    if edit_spec.end_card:
        ec = edit_spec.end_card
        ec_end = ec.start + ec.duration
        enable = f"between(t,{ec.start:.2f},{ec_end:.2f})"
        # Snap transition: a quick blink-to-black right as the end card begins,
        # instead of the darken eq below just stepping to a darker frame
        # instantly (which reads as an abrupt cut mid-scroll). NOTE: this must
        # be a hard `enable`-gated eq, not ffmpeg's `fade` filter — `fade=t=in`
        # renders black for every frame *before* its start time, not just a
        # no-op passthrough, so chaining fade=out+fade=in here previously
        # blacked out the entire video up to the dip window (confirmed via
        # isolated testing), not just the intended ~0.15s blink.
        dip_d = max(min(0.15, ec.duration / 4, ec.start / 2), 0.0)
        if dip_d > 0.01:
            dip_enable = f"between(t,{ec.start:.3f},{ec.start + dip_d:.3f})"
            parts.append(f"[{chain}]eq=brightness=-1:enable='{dip_enable}'[vdip]")
            chain = "vdip"
        if ec.darken > 0:
            parts.append(f"[{chain}]eq=brightness=-{ec.darken:.3f}:enable='{enable}'[vdark]")
            chain = "vdark"
        if logo_idx is not None:
            logo_w = int(OUTPUT_WIDTH * 0.35)
            parts.append(f"[{logo_idx}:v]scale={logo_w}:-1[logoimg]")
            parts.append(f"[{chain}][logoimg]overlay=x=(W-w)/2:y=H*0.32:enable='{enable}'[vlogo]")
            chain = "vlogo"
        if ec.tagline:
            wrapped_tagline = _wrap_text(ec.tagline, 40)
            safe_tagline = wrapped_tagline.replace("\\", "\\\\").replace("'", "’").replace(":", "\\:")
            parts.append(
                f"[{chain}]drawtext="
                f"text='{safe_tagline}':"
                f"text_align=C:"
                f"fontsize=40:"
                f"fontcolor=white:"
                f"shadowx=2:shadowy=2:shadowcolor=black@0.8:"
                f"x=(w-text_w)/2:y=H*0.50:"
                f"enable='{enable}'[vtagline]"
            )
            chain = "vtagline"
        for bi, badge_idx in enumerate(badge_indices):
            badge_w = int(OUTPUT_WIDTH * 0.42)
            parts.append(f"[{badge_idx}:v]scale={badge_w}:-1[badge{bi}]")
            bx = f"(W/2)-{badge_w + 8}" if bi == 0 else "(W/2)+8"
            parts.append(f"[{chain}][badge{bi}]overlay=x={bx}:y=H*0.55:enable='{enable}'[vbadge{bi}]")
            chain = f"vbadge{bi}"

    # 7. Loop fade — soft fade-to-black at both ends so an auto-repeat (TikTok/
    # Reels loop the clip by default) lands on an intentional-looking cut
    # instead of a hard jump between the last frame and the first.
    if fd > 0.01:
        parts.append(
            f"[{chain}]fade=t=in:st=0:d={fd:.3f},"
            f"fade=t=out:st={out_dur - fd:.3f}:d={fd:.3f}[vloop]"
        )
        chain = "vloop"

    video_out = chain

    # 8. Audio — background music (or silence, if there are cues but no music
    # track) with matching fade, then any timed SFX cues mixed on top.
    audio_out = None
    if music_idx is not None:
        fade_str = (
            f",afade=t=in:st=0:d={fd:.3f},afade=t=out:st={out_dur - fd:.3f}:d={fd:.3f}"
            if fd > 0.01 else ""
        )
        parts.append(
            f"[{music_idx}:a]atrim=start=0:end={out_dur:.4f},"
            f"asetpts=PTS-STARTPTS,"
            f"volume={edit_spec.music_volume:.3f}{fade_str}[abase]"
        )
        achain = "abase"

        # Duck background music under any cue that requests it (TTS voiceover
        # lines) — a hard step down/up via `enable`, same proven pattern as
        # the end-card darken/dip eq's above, rather than a smooth crossfade.
        for di, cue in enumerate(edit_spec.audio_cues):
            if cue.duck_music and cue.duration:
                duck_end = cue.start + cue.duration
                duck_vol = max(1.0 - cue.duck_amount, 0.0)
                parts.append(
                    f"[{achain}]volume={duck_vol:.3f}:enable='between(t,{cue.start:.3f},{duck_end:.3f})'[aduck{di}]"
                )
                achain = f"aduck{di}"

        if cue_indices:
            cue_labels = []
            for ci, (cue_idx, cue) in enumerate(zip(cue_indices, edit_spec.audio_cues)):
                delay_ms = max(int(cue.start * 1000), 0)
                parts.append(
                    f"[{cue_idx}:a]adelay={delay_ms}:all=1,volume={cue.volume:.3f}[cue{ci}]"
                )
                cue_labels.append(f"[cue{ci}]")
            mix_inputs = f"[{achain}]" + "".join(cue_labels)
            # normalize=0: amix's default divides every input by the input count,
            # which buries a TTS voiceover under several other cues. With it off,
            # each input keeps its own volume (music bed is already low), so the
            # spoken lines stay prominent without clipping.
            parts.append(
                f"{mix_inputs}amix=inputs={1 + len(cue_indices)}:"
                f"duration=first:normalize=0:dropout_transition=0[aout]"
            )
            audio_out = "aout"
        else:
            audio_out = achain

    return ";".join(parts), video_out, audio_out


def produce(input_path: str, edit_spec: EditSpec, extra_inputs: Optional[list] = None,
            crop_os_chrome: bool = True) -> str:
    """
    Full editing pipeline: speed ramp + color grade + text overlay + background music.
    Uses subprocess ffmpeg with a single -filter_complex pass.
    Source videos are expected to have no audio (adb screenrecord output).

    extra_inputs: optional list of additional video file paths, indexed 1, 2, ...
    (input_path is always index 0) — set Segment.source to pick which one a
    given segment trims from, so footage from more than one file can be
    spliced into a single edit. All sources are assumed to share input_path's
    resolution (only input_path's dimensions are probed for crop/scale math).
    """
    out = _output_path(input_path)
    log.info("produce: %s → %s  preset=%s  music=%s",
             input_path, out, edit_spec.color_preset,
             os.path.basename(edit_spec.music_path) if edit_spec.music_path else "none")

    probe   = ffmpeg.probe(input_path)
    vstream = next(s for s in probe["streams"] if s["codec_type"] == "video")
    src_w   = int(vstream["width"])
    src_h   = int(vstream["height"])

    out_dur = _output_duration(edit_spec.segments)
    log.info("produce: output duration ≈ %.1fs", out_dur)

    cmd = ["ffmpeg", "-y", "-i", input_path]   # input 0: raw video
    next_idx = 1

    for extra_path in (extra_inputs or []):
        cmd += ["-i", extra_path]
        next_idx += 1

    # Audio base: the real music track, or synthesized silence if there are
    # cues to mix but no niche music bed — either way amix has a base to sum
    # against and `duration=first` gives a deterministic output length.
    music_idx = None
    if edit_spec.music_path:
        cmd += ["-stream_loop", "-1", "-i", edit_spec.music_path]
        music_idx = next_idx; next_idx += 1
    elif edit_spec.audio_cues:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
        music_idx = next_idx; next_idx += 1

    cue_indices = []
    for cue in edit_spec.audio_cues:
        cmd += ["-i", cue.path]
        cue_indices.append(next_idx); next_idx += 1

    logo_idx = None
    if edit_spec.end_card and edit_spec.end_card.logo_path:
        cmd += ["-loop", "1", "-i", edit_spec.end_card.logo_path]
        logo_idx = next_idx; next_idx += 1

    badge_indices = []
    if edit_spec.end_card:
        for badge_path in edit_spec.end_card.badge_paths:
            cmd += ["-loop", "1", "-i", badge_path]
            badge_indices.append(next_idx); next_idx += 1

    # Story-card image overlays: allocate looped inputs parallel to the
    # overlays that exist on disk (missing files are skipped, in order).
    image_indices = []
    present_overlays = []
    for ov in edit_spec.image_overlays:
        if os.path.exists(ov.path):
            cmd += ["-loop", "1", "-i", ov.path]
            image_indices.append(next_idx); next_idx += 1
            present_overlays.append(ov)
        else:
            log.warning("produce: story-card image missing, skipping: %s", ov.path)
    if len(present_overlays) != len(edit_spec.image_overlays):
        edit_spec = EditSpec(
            segments=edit_spec.segments, overlays=edit_spec.overlays,
            music_path=edit_spec.music_path, music_volume=edit_spec.music_volume,
            color_preset=edit_spec.color_preset,
            loop_fade_duration=edit_spec.loop_fade_duration,
            transition_start=edit_spec.transition_start,
            audio_cues=edit_spec.audio_cues, end_card=edit_spec.end_card,
            image_overlays=present_overlays,
            hook_backdrop_path=edit_spec.hook_backdrop_path,
        )

    # Phone frame PNGs (RGBA with transparent screen windows) for
    # Segment(layout="phones", dual) and Segment(layout="phone", centered
    # payoff). Rendered/cached from the hook backdrop if set.
    layouts = [getattr(s, "layout", "single") for s in edit_spec.segments]
    frame_idx = None
    single_frame_idx = None
    if "phones" in layouts or "phone" in layouts:
        from video.edit.two_phone_hook import ensure_frame

        backdrop = getattr(edit_spec, "hook_backdrop_path", None)
        if "phones" in layouts:
            frame_path = ensure_frame(backdrop, mode="dual")
            cmd += ["-loop", "1", "-framerate", "30", "-i", frame_path]
            frame_idx = next_idx
            next_idx += 1
        if "phone" in layouts:
            single_frame_path = ensure_frame(backdrop, mode="single")
            cmd += ["-loop", "1", "-framerate", "30", "-i", single_frame_path]
            single_frame_idx = next_idx
            next_idx += 1

    fc, video_out, audio_out = _build_filter_complex(
        edit_spec, src_w, src_h, out_dur,
        music_idx, cue_indices, logo_idx, badge_indices, image_indices,
        frame_idx=frame_idx, single_frame_idx=single_frame_idx,
        crop_os_chrome=crop_os_chrome,
    )

    cmd += ["-filter_complex", fc, "-map", f"[{video_out}]"]
    if audio_out:
        cmd += ["-map", f"[{audio_out}]", "-acodec", "aac"]
    else:
        cmd += ["-an"]
    cmd += ["-vcodec", "libx264", "-crf", "18", "-preset", "fast",
            "-movflags", "+faststart", "-t", f"{out_dur:.4f}", out]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        log.error("ffmpeg produce failed:\n%s", result.stderr[-4000:])
        raise subprocess.CalledProcessError(result.returncode, cmd)

    log.info("produce complete: %s", out)
    return out


def process(input_path: str, mode: str = "center_crop", **kwargs) -> str:
    """
    Main entry point called by the watcher.

    mode: "center_crop" | "pan"
    kwargs: passed through to the chosen mode (e.g. direction="top_to_bottom")
    """
    if mode == "center_crop":
        return center_crop(input_path)
    elif mode == "pan":
        return pan(input_path, **kwargs)
    else:
        raise ValueError(f"Unknown processing mode: {mode}")


# ---------------------------------------------------------------------------
# CLI: python video/edit/ffmpeg_processor.py <input.mp4> [--mode produce --slug SLUG]
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    parser = argparse.ArgumentParser(description="Format a recording for TikTok/Reels")
    parser.add_argument("input", help="Path to raw .mp4 from device")
    parser.add_argument("--mode", default="produce", choices=["produce", "center_crop", "pan"])
    parser.add_argument("--slug", default="shonen_action",
                        help="Niche slug (used with --mode produce)")
    parser.add_argument("--direction", default="left_to_right",
                        help="Pan direction (only used with --mode pan)")
    args = parser.parse_args()

    if args.mode == "produce":
        from video.edit import video_analyzer, niche_styler
        timeline  = video_analyzer.build_timeline(args.input)
        edit_spec = niche_styler.build_edit_spec(args.slug, timeline)
        out = produce(args.input, edit_spec)
    else:
        out = process(args.input, mode=args.mode, direction=args.direction)
    print(f"Output: {out}")
