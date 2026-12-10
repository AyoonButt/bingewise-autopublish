"""
slideshow.py — render a run plan as a slideshow Reel (mp4) with ffmpeg.

This is the bridge into autopublish's existing publish path: the plan's
frame posters (TMDB image URLs, or local files in tests) become
1080x1920 (or the plan platform's size) stills with the title/hook
burned in via drawtext, held for `seconds_per_frame`, then concatenated
into one mp4 that publish.r2_uploader + instagram_publisher /
tiktok_publisher already know how to ship.

Poster download and the ffmpeg runner are injectable for tests. Requires
an `ffmpeg` binary (same requirement as video/edit/ffmpeg_processor.py).
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile

log = logging.getLogger(__name__)


def escape_drawtext(text: str) -> str:
    """Escape text for ffmpeg's drawtext filter (single-pass filter arg)."""
    t = " ".join(str(text).split())
    out = []
    for ch in t:
        if ch in ("\\", ":", "'", "%", ",", ";", "[", "]"):
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def frame_filter(width: int, height: int, top_text: str, bottom_text: str, role: str) -> str:
    """scale/crop to platform size, dim slightly, burn title lines."""
    chain = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
    if role == "body":
        chain += ",eq=brightness=-0.18:saturation=1.1"
    filters = [chain, "format=yuv420p"]
    if top_text:
        filters.append(
            f"drawtext=text='{escape_drawtext(top_text)}':fontsize=72:fontcolor=white:"
            f"borderw=3:bordercolor=black:x=(w-text_w)/2:y={max(40, height // 12)}"
        )
    if bottom_text:
        filters.append(
            f"drawtext=text='{escape_drawtext(bottom_text)}':fontsize=54:fontcolor=white:"
            f"borderw=2:bordercolor=black:x=(w-text_w)/2:y=h-{max(120, height // 10)}"
        )
    return ",".join(filters)


def _default_fetch(url: str) -> bytes:
    import requests

    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    return resp.content


def download_posters(frames: list[dict], dest_dir: str, fetch=None) -> list[tuple[dict, str]]:
    """Download each frame's poster_url into dest_dir. Returns [(frame, path)]."""
    fetch = fetch or _default_fetch
    os.makedirs(dest_dir, exist_ok=True)
    out: list[tuple[dict, str]] = []
    for frame in frames:
        url = frame.get("poster_url") or frame.get("backdrop_url")
        if not url:
            continue
        if os.path.exists(url):  # local file path (tests / staged assets)
            out.append((frame, url))
            continue
        path = os.path.join(dest_dir, f"frame_{frame.get('index', len(out))}.jpg")
        try:
            with open(path, "wb") as fh:
                fh.write(fetch(url))
            out.append((frame, path))
        except Exception as exc:
            log.warning("Poster download failed for frame %s (%s): %s", frame.get("index"), url, exc)
    return out


def _run(cmd: list[str], runner) -> None:
    if runner is not None:
        runner(cmd)
        return
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({cmd[1] if len(cmd) > 1 else ''}): {result.stderr[-2000:]}")


def build_slideshow(
    frames: list[dict],
    poster_paths: list[str],
    out_path: str,
    width: int = 1080,
    height: int = 1920,
    seconds_per_frame: float = 2.0,
    ffmpeg_bin: str = "ffmpeg",
    runner=None,
) -> str:
    """Encode one still per frame, then concat. `runner(cmd)` replaces
    subprocess execution (tests assert on the command construction)."""
    if shutil.which(ffmpeg_bin) is None and runner is None:
        raise RuntimeError(
            f"ffmpeg binary not found ({ffmpeg_bin!r}) — install ffmpeg (same requirement as video/edit/ffmpeg_processor.py)"
        )
    if not frames or len(frames) != len(poster_paths):
        raise ValueError("frames/poster_paths length mismatch")

    tmpdir = tempfile.mkdtemp(prefix="bw_slideshow_")
    clips: list[str] = []
    try:
        for i, (frame, src) in enumerate(zip(frames, poster_paths)):
            role = frame.get("role", "body")
            if role == "cover":
                top, bottom = frame.get("headline", ""), frame.get("eyebrow", "")
            elif role == "cta":
                top, bottom = frame.get("text", ""), frame.get("watchlist", "")
            else:
                label = frame.get("title", "")
                rank = frame.get("rank")
                if frame.get("show_rank") and rank:
                    label = f"#{rank} {label}"
                top, bottom = label, frame.get("hook", "")
            clip = os.path.join(tmpdir, f"clip_{i:02d}.mp4")
            _run([
                ffmpeg_bin, "-y", "-i", src,
                "-vf", frame_filter(width, height, top, bottom, role),
                "-t", str(seconds_per_frame), "-r", "30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", clip,
            ], runner)
            clips.append(clip)

        list_path = os.path.join(tmpdir, "concat.txt")
        with open(list_path, "w") as fh:
            for clip in clips:
                fh.write(f"file '{clip}'\n")
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        _run([
            ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", list_path,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", out_path,
        ], runner)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return out_path
