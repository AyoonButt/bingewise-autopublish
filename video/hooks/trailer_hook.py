"""
trailer_hook.py — per-post hook clips built from the title's real TMDB trailer.

Fetches the title's TMDB videos list, picks the official YouTube trailer and
records an embedded YouTube player inside a vertical 1080x1920 hook layout
(living-room TV, phone mockup, or floating trailer card). No AI generation:
the actual trailer plays in the hook, over the title's blurred TMDB backdrop.

    python3 -m video.hooks.trailer_hook --slug anime_feed \\
        --tmdb-id 1311031 --media-type movie --style tv_trailer

Writes assets/hooks/<slug>/<tmdb_id>/<style>.mp4 plus a .json metadata sidecar
(style, title, query, trailer key/name, start, duration). `web_auto_capture.py`
reads that sidecar when invoked with `--hook <mp4>` so the capture searches the
matching title and writes `hook_title` / `search_query` markers.

Styles:
  tv_trailer    16:9 TV mockup in the lower-center over blurred backdrop
  phone_trailer single phone mockup (same frame as Format B) playing the trailer
  trailer_card  large rounded 16:9 trailer card floating over the backdrop
"""

from __future__ import annotations

import argparse
import http.server
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from config import TMDB_API_KEY  # noqa: E402

log = logging.getLogger(__name__)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOKS_DIR = os.path.join(REPO_ROOT, "assets", "hooks")
TMDB_API = "https://api.themoviedb.org/3"
TMDB_IMAGE = "https://image.tmdb.org/t/p"

WIDTH = 1080
HEIGHT = 1920
DEFAULT_STYLE = "tv_trailer"
HOOK_STYLES = ("tv_trailer", "phone_trailer", "trailer_card")
# When --start is omitted the embed offset is derived from the trailer's actual
# duration so the hook lands in the middle (more likely recognizable action)
# rather than logos/intro. PLAYBACK_LEAD_S accounts for load + warm-up between
# the embed start param and the trimmed hook window.
DEFAULT_START = 15          # fallback embed offset if duration lookup fails
PLAYBACK_LEAD_S = 4.5
DEFAULT_DURATION = 2.0
# The embed needs a few seconds for the player chrome (title/share/More videos)
# to fade before the picture is clean. Playwright videos start slightly before
# our page navigation, hence the absolute trim point.
WARMUP_MS = 7200
TRAILER_TRIM_START = 6.6

_TRAILER_TYPE_PRIORITY = {"trailer": 0, "teaser": 2, "clip": 3, "featurette": 4}


def _api_key() -> str:
    key = (TMDB_API_KEY or os.getenv("TMDB_API_KEY") or "").strip()
    if not key:
        raise SystemExit("TMDB_API_KEY is not configured (config.py / env)")
    return key


def _http_get(url: str, timeout: float = 30.0) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 bingewise-hook/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_title(media_type: str, tmdb_id: int, language: str = "en-US") -> dict:
    """TMDB detail + videos for a title."""
    media = "tv" if str(media_type).lower() == "tv" else "movie"
    params = urllib.parse.urlencode({
        "api_key": _api_key(),
        "language": language,
        "append_to_response": "videos",
    })
    url = f"{TMDB_API}/{media}/{int(tmdb_id)}?{params}"
    data = json.loads(_http_get(url).decode("utf-8"))
    title = (data.get("title") or data.get("name") or "").strip()
    return {
        "tmdb_id": int(tmdb_id),
        "media_type": media,
        "title": title,
        "query": title.split(":", 1)[0].strip() or title,
        "backdrop_path": data.get("backdrop_path"),
        "poster_path": data.get("poster_path"),
        "videos": ((data.get("videos") or {}).get("results") or []),
    }


def rank_trailers(videos: list) -> list[dict]:
    """Rank official YouTube trailer candidates from TMDB's videos list.

    Prefers official full "Official Trailer" over character/clip/teaser/
    featurette videos, penalizing subtitled/dub/VS/theme-song variants.
    The generator tries them in order and falls back when an embed is blank.
    """
    candidates = [
        v for v in (videos or [])
        if str(v.get("site") or "").lower() == "youtube" and v.get("key")
    ]
    if not candidates:
        return []

    def score(v: dict) -> tuple:
        name = str(v.get("name") or "").strip().lower()
        vtype = str(v.get("type") or "").strip().lower()
        s = float(_TRAILER_TYPE_PRIORITY.get(vtype, 6))
        if not v.get("official"):
            s += 4.0
        if "official trailer" in name:
            s -= 1.5
        elif "main trailer" in name:
            s -= 1.0
        elif "trailer" in name:
            s -= 0.5
        for token, penalty in (
            ("vs ", 4.0), ("vs trailer", 4.0), ("theme song", 4.0),
            ("behind", 3.0), ("featurette", 3.0), ("clip", 2.5),
            ("teaser", 2.0), ("first look", 2.0), ("subtitled", 1.2),
            (" dub", 0.8), ("key visual", 0.8),
        ):
            if token in name:
                s += penalty
        if len(name) > 42:
            s += 0.4
        return (s, len(name))

    return sorted(candidates, key=score)


def pick_trailer_key(videos: list) -> Optional[dict]:
    """Pick the best official YouTube trailer from TMDB's videos list."""
    ranked = rank_trailers(videos)
    return ranked[0] if ranked else None


def _video_looks_blank(path: str) -> bool:
    """True when the central trailer area is uniformly black (embed failed)."""
    try:
        from PIL import Image, ImageStat
    except Exception:
        return False
    tmp = tempfile.mkdtemp(prefix="bw_hook_check_")
    try:
        for t in (0.2, 0.8, 1.5):
            frame = os.path.join(tmp, f"f_{t}.png")
            res = subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-ss", f"{t}", "-i", path,
                 "-frames:v", "1", frame],
                capture_output=True, text=True,
            )
            if res.returncode != 0 or not os.path.exists(frame):
                return True
            im = Image.open(frame).convert("RGB")
            w, h = im.size
            # The trailer picture always lives strictly inside the central
            # band for all three styles; stay inside the TV/phone/card screen
            # so the blurred backdrop can't mask a black embed.
            crop = im.crop((int(w * 0.32), int(h * 0.44),
                            int(w * 0.68), int(h * 0.55)))
            stat = ImageStat.Stat(crop)
            mean = sum(stat.mean) / 3.0
            std = sum(stat.stddev) / 3.0
            if mean >= 2.0 or std >= 2.0:
                return False
        return True
    except Exception:
        return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def compute_middle_start(trailer_duration: float,
                         clip_duration: float = DEFAULT_DURATION,
                         lead: float = PLAYBACK_LEAD_S) -> int:
    """Embed `start` offset so the trimmed clip lands mid-trailer.

    The player needs `lead` seconds to load/warm up before the recorded hook
    window, so subtract that from the desired mid-point and clamp to a valid
    non-negative embed start.
    """
    if not trailer_duration or trailer_duration <= 0:
        return 0
    target = min(
        max(trailer_duration * 0.5, 0.0),
        max(0.0, trailer_duration - max(0.0, clip_duration) - 0.5),
    )
    return max(0, int(round(target - lead)))


def fetch_trailer_duration(key: str, timeout_s: float = 15.0) -> Optional[float]:
    """Ask the embedded YouTube player for the trailer length (seconds)."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return None
    html_dir = tempfile.mkdtemp(prefix="bw_yt_dur_")
    server = None
    try:
        html = f"""<!doctype html><html><body><div id="yt"></div>
<script src="https://www.youtube.com/iframe_api"></script><script>
window.__duration = null; window.__err = null;
function onYouTubeIframeAPIReady() {{
  window.player = new YT.Player('yt', {{
    videoId: {json.dumps(key)},
    playerVars: {{ controls: 0, mute: 1, playsinline: 1 }},
    events: {{
      onReady: function(e) {{ window.__duration = e.target.getDuration(); }},
      onError: function(e) {{ window.__err = e.data; }}
    }}
  }});
}}
</script></body></html>"""
        with open(os.path.join(html_dir, "duration.html"), "w") as f:
            f.write(html)
        server, port = _serve_dir(html_dir)
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--autoplay-policy=no-user-gesture-required", "--mute-audio"],
            )
            page = browser.new_page(viewport={"width": 640, "height": 360})
            page.goto(f"http://127.0.0.1:{port}/duration.html",
                      wait_until="domcontentloaded")
            deadline = time.time() + timeout_s
            while time.time() < deadline:
                page.wait_for_timeout(400)
                try:
                    duration = page.evaluate("window.__duration")
                    error = page.evaluate("window.__err")
                except Exception:
                    duration, error = None, None
                if duration and float(duration) > 1:
                    browser.close()
                    return float(duration)
                if error:
                    log.warning("YouTube player error %s while reading duration for %s", error, key)
                    break
            browser.close()
    except Exception as exc:
        log.warning("trailer duration lookup failed for %s: %s", key, exc)
    finally:
        if server is not None:
            server.shutdown()
        shutil.rmtree(html_dir, ignore_errors=True)
    return None


def _backdrop_url(info: dict) -> Optional[str]:
    path = info.get("backdrop_path") or info.get("poster_path")
    if not path:
        return None
    size = "w1280" if info.get("backdrop_path") else "w780"
    return f"{TMDB_IMAGE}/{size}{path}"


def _download_image(url: str, dest: str) -> bool:
    if not url:
        return False
    try:
        with open(dest, "wb") as f:
            f.write(_http_get(url))
        return os.path.getsize(dest) > 1000
    except Exception as exc:
        log.warning("hook backdrop download failed (%s): %s", url, exc)
        return False


def _embed_url(key: str, start: int) -> str:
    params = urllib.parse.urlencode({
        "autoplay": "1",
        "mute": "1",
        "controls": "0",
        "playsinline": "1",
        "rel": "0",
        "modestbranding": "1",
        "iv_load_policy": "3",
        "fs": "0",
        "disablekb": "1",
        "start": str(max(0, int(start))),
    })
    return f"https://www.youtube.com/embed/{key}?{params}"


_COMMON_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: 1080px; height: 1920px; overflow: hidden; background: #05050a; }
body { position: relative; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
.bg {
  position: absolute; inset: -80px;
  background: #0b0b14 center/cover no-repeat;
  filter: blur(44px) brightness(.34) saturate(1.15);
  transform: scale(1.12);
}
.bg.plain { background: radial-gradient(80% 60% at 25% 15%, #231447 0%, transparent 60%), linear-gradient(160deg, #0b0b16, #141021 55%, #07070d); filter: none; transform: none; }
.scrim {
  position: absolute; inset: 0;
  background:
    radial-gradient(75% 55% at 50% 48%, rgba(0,0,0,0) 0%, rgba(3,3,8,.55) 100%),
    linear-gradient(180deg, rgba(4,4,10,.62) 0%, rgba(4,4,10,.05) 28%, rgba(4,4,10,.05) 68%, rgba(4,4,10,.82) 100%);
}
iframe { border: 0; display: block; }
"""


def _tv_html(embed_url: str) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{_COMMON_CSS}
.tv-wrap {{ position: absolute; left: 50%; top: 690px; transform: translateX(-50%); width: 934px; }}
.tv {{
  position: relative; width: 900px; height: 506px; padding: 14px;
  border: 3px solid #383846; border-radius: 30px; box-sizing: content-box;
  background: linear-gradient(160deg, #181820, #0a0a10 70%);
  box-shadow: 0 46px 120px rgba(0,0,0,.85), 0 0 110px rgba(124,58,237,.16);
  margin: 0 auto;
}}
.tv-screen {{ width: 900px; height: 506px; border-radius: 18px; overflow: hidden; background: #000; position: relative; }}
.tv-screen iframe {{ position: absolute; inset: 0; width: 900px; height: 506px; }}
.tv-neck {{ width: 150px; height: 58px; margin: 0 auto; background: linear-gradient(180deg, #1b1b25, #0c0c12); }}
.tv-base {{ width: 430px; height: 28px; margin: 0 auto; border-radius: 16px; background: linear-gradient(180deg, #252531, #0d0d14); box-shadow: 0 26px 60px rgba(0,0,0,.75); }}
</style></head><body>
<div class="bg"></div><div class="scrim"></div>
<div class="tv-wrap">
  <div class="tv"><div class="tv-screen"><iframe src="{embed_url}" allow="autoplay; encrypted-media; fullscreen"></iframe></div></div>
  <div class="tv-neck"></div><div class="tv-base"></div>
</div>
</body></html>"""


def _card_html(embed_url: str) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{_COMMON_CSS}
.card-wrap {{
  position: absolute; left: 40px; top: 740px; width: 1000px; height: 563px;
  border-radius: 28px; padding: 10px; background: #0b0b10;
  border: 2px solid #3c3c4c; box-shadow: 0 46px 130px rgba(0,0,0,.85), 0 0 100px rgba(124,58,237,.16);
}}
.card-screen {{ width: 100%; height: 100%; border-radius: 18px; overflow: hidden; background: #000; position: relative; }}
.card-screen iframe {{ position: absolute; inset: 0; width: 100%; height: 100%; }}
</style></head><body>
<div class="bg"></div><div class="scrim"></div>
<div class="card-wrap"><div class="card-screen"><iframe src="{embed_url}" allow="autoplay; encrypted-media; fullscreen"></iframe></div></div>
</body></html>"""


def _phone_html(embed_url: str) -> str:
    # Screen-window geometry mirrors video.edit.two_phone_hook single mode.
    from video.edit.two_phone_hook import (
        SCREEN_W, SCREEN_H, SINGLE_SCREEN_X, SCREEN_Y,
    )
    video_h = int(round(SCREEN_W * 9 / 16))
    video_y = SCREEN_Y + (SCREEN_H - video_h) // 2
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ width: 1080px; height: 1920px; overflow: hidden; background: #05050a; }}
.screen-bg {{
  position: absolute; left: {SINGLE_SCREEN_X}px; top: {SCREEN_Y}px;
  width: {SCREEN_W}px; height: {SCREEN_H}px; background: #000; overflow: hidden;
}}
.screen-bg iframe {{ position: absolute; left: 0; top: {video_y - SCREEN_Y}px; width: {SCREEN_W}px; height: {video_h}px; border: 0; display: block; }}
.frame {{ position: absolute; left: 0; top: 0; width: 1080px; height: 1920px; }}
</style></head><body>
<div class="screen-bg"><iframe src="{embed_url}" allow="autoplay; encrypted-media; fullscreen"></iframe></div>
<img class="frame" src="frame.png" alt="">
</body></html>"""


def build_hook_html(style: str, embed_url: str) -> str:
    if style == "tv_trailer":
        return _tv_html(embed_url)
    if style == "trailer_card":
        return _card_html(embed_url)
    if style == "phone_trailer":
        return _phone_html(embed_url)
    raise ValueError(f"unknown hook style {style!r}; choose one of {HOOK_STYLES}")


class _SilentHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def _serve_dir(directory: str):
    handler = lambda *a, **k: _SilentHandler(*a, directory=directory, **k)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


def _record_page(html_dir: str, html_name: str, out_path: str,
                 duration: float = DEFAULT_DURATION) -> str:
    """Record the hook page in headless Chromium and trim to the hook clip."""
    from playwright.sync_api import sync_playwright

    server, port = _serve_dir(html_dir)
    vid_dir = tempfile.mkdtemp(prefix="bw_hook_vid_")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--autoplay-policy=no-user-gesture-required", "--mute-audio"],
            )
            ctx = browser.new_context(
                viewport={"width": WIDTH, "height": HEIGHT},
                device_scale_factor=1,
                record_video_dir=vid_dir,
                record_video_size={"width": WIDTH, "height": HEIGHT},
            )
            page = ctx.new_page()
            page.goto(f"http://127.0.0.1:{port}/{html_name}",
                      wait_until="domcontentloaded")
            page.wait_for_timeout(WARMUP_MS)
            page.wait_for_timeout(int(duration * 1000) + 2200)
            video_path = page.video.path()
            ctx.close()
            browser.close()

        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        tmp_out = out_path + ".tmp.mp4"
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{TRAILER_TRIM_START:.2f}", "-i", video_path,
            "-t", f"{duration:.2f}", "-an",
            "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,"
                   "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-movflags", "+faststart", tmp_out,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg hook encode failed: {res.stderr[-1500:]}")
        os.replace(tmp_out, out_path)
        return out_path
    finally:
        server.shutdown()
        shutil.rmtree(vid_dir, ignore_errors=True)


def default_hook_path(slug: str, tmdb_id: int, style: str) -> str:
    return os.path.join(HOOKS_DIR, slug, str(int(tmdb_id)), f"{style}.mp4")


def metadata_path(hook_path: str) -> str:
    return os.path.splitext(hook_path)[0] + ".json"


def load_hook_metadata(hook_path: str) -> dict:
    """Read the `.json` sidecar written next to a generated hook (if any)."""
    if not hook_path:
        return {}
    path = metadata_path(hook_path)
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        log.warning("could not read hook metadata %s: %s", path, exc)
        return {}


def generate_hook(
    *,
    slug: str,
    tmdb_id: int,
    media_type: str = "movie",
    style: str = DEFAULT_STYLE,
    out: Optional[str] = None,
    start: Optional[int] = None,
    duration: float = DEFAULT_DURATION,
    title: Optional[str] = None,
    language: str = "en-US",
    force: bool = False,
) -> dict:
    """Generate one per-post trailer hook clip (+ JSON metadata sidecar)."""
    if style not in HOOK_STYLES:
        raise ValueError(f"unknown hook style {style!r}; choose one of {HOOK_STYLES}")
    out_path = os.path.abspath(out or default_hook_path(slug, tmdb_id, style))
    meta_file = metadata_path(out_path)
    if not force and os.path.exists(out_path) and os.path.exists(meta_file):
        meta = load_hook_metadata(out_path)
        if meta:
            meta["file"] = out_path
            meta["cached"] = True
            return meta

    info = fetch_title(media_type, tmdb_id, language=language)
    candidates = rank_trailers(info.get("videos") or [])
    if not candidates:
        raise RuntimeError(f"no YouTube trailer found for {media_type} {tmdb_id} ({info.get('title')!r})")
    hook_title = (title or info.get("title") or "").strip()
    query = info.get("query") or hook_title.split(":", 1)[0].strip() or hook_title

    html_dir = tempfile.mkdtemp(prefix="bw_hook_html_")
    try:
        backdrop_url = _backdrop_url(info)
        backdrop_local = None
        if backdrop_url:
            candidate_img = os.path.join(html_dir, "backdrop.jpg")
            if _download_image(backdrop_url, candidate_img):
                backdrop_local = candidate_img

        failed_keys = []
        last_error = None
        for video in candidates:
            # Pick the in-trailer moment: explicit --start wins; otherwise
            # query the player for duration and embed from just before middle.
            trailer_duration = fetch_trailer_duration(video["key"])
            auto_start = start is None
            if auto_start:
                if trailer_duration:
                    embed_start = compute_middle_start(trailer_duration, duration)
                else:
                    embed_start = DEFAULT_START
                    log.warning("Trailer duration unavailable for %s — falling back to start=%ss",
                                video.get("key"), embed_start)
            else:
                embed_start = max(0, int(start))

            embed_url = _embed_url(video["key"], embed_start)
            html = build_hook_html(style, embed_url)
            if style == "phone_trailer":
                from video.edit.two_phone_hook import ensure_frame
                frame_path = ensure_frame(backdrop_local, mode="single")
                shutil.copy(frame_path, os.path.join(html_dir, "frame.png"))
            html = html.replace(
                "background: #0b0b14 center/cover no-repeat;",
                ("background-image: url('backdrop.jpg'); background-size: cover; background-position: center;"
                 if backdrop_local else "background: #0b0b14;"),
            )
            if not backdrop_local:
                html = html.replace('class="bg"', 'class="bg plain"')
            html_name = "hook.html"
            with open(os.path.join(html_dir, html_name), "w") as f:
                f.write(html)

            log.info("Rendering %s hook: %s %s — trailer %s (%s) start=%ss%s",
                     style, media_type, tmdb_id, video.get("key"),
                     video.get("name"), embed_start,
                     f" (auto middle of {trailer_duration:.0f}s)"
                     if auto_start and trailer_duration else "")
            try:
                _record_page(html_dir, html_name, out_path, duration=duration)
            except Exception as exc:
                last_error = exc
                failed_keys.append(video.get("key"))
                log.warning("hook candidate %s failed (%s) — trying next trailer",
                            video.get("key"), exc)
                continue
            if _video_looks_blank(out_path):
                failed_keys.append(video.get("key"))
                last_error = "blank embed"
                log.warning("hook candidate %s (%s) rendered blank — trying next trailer",
                            video.get("key"), video.get("name"))
                try:
                    os.remove(out_path)
                except OSError:
                    pass
                continue

            meta = {
                "hook_version": 1,
                "hook_style": style,
                "hook_title": hook_title,
                "title": hook_title,
                "query": query,
                "slug": slug,
                "tmdb_id": int(tmdb_id),
                "media_type": "movie" if str(media_type).lower() != "tv" else "tv",
                "youtube_key": video.get("key"),
                "youtube_name": video.get("name"),
                "youtube_type": video.get("type"),
                "start": int(embed_start),
                "start_auto_middle": bool(auto_start),
                "trailer_duration": round(float(trailer_duration), 2) if trailer_duration else None,
                "duration": float(duration),
                "file": out_path,
                "candidates_failed": failed_keys,
                "generated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
            }
            with open(meta_file, "w") as f:
                json.dump(meta, f, indent=2)
            log.info("Hook written: %s", out_path)
            return meta

        raise RuntimeError(
            f"all {len(candidates)} trailer candidates failed for {media_type} "
            f"{tmdb_id} (tried {failed_keys}; last error: {last_error})")
    finally:
        shutil.rmtree(html_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a per-post trailer hook clip")
    parser.add_argument("--slug", required=True, help="Niche slug (e.g. anime_feed)")
    parser.add_argument("--tmdb-id", type=int, required=True, help="TMDB movie/tv id")
    parser.add_argument("--media-type", choices=["movie", "tv"], default="movie")
    parser.add_argument("--style", choices=HOOK_STYLES, default=DEFAULT_STYLE)
    parser.add_argument("--out", default=None, help="Output mp4 path (default assets/hooks/<slug>/<tmdb_id>/<style>.mp4)")
    parser.add_argument("--start", type=int, default=None,
                        help="Explicit trailer start offset (seconds) passed to the YouTube embed; "
                             "omitted = auto middle of the actual trailer duration")
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION,
                        help="Hook clip duration in seconds (default 2.0; pipeline caps at 2.5)")
    parser.add_argument("--title", default=None, help="Override title metadata")
    parser.add_argument("--language", default="en-US")
    parser.add_argument("--force", action="store_true", help="Regenerate even if cached")
    parser.add_argument("--list-trailers", action="store_true",
                        help="Print YouTube videos for the title and exit")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    if args.list_trailers:
        info = fetch_title(args.media_type, args.tmdb_id, language=args.language)
        for v in info.get("videos") or []:
            if str(v.get("site")).lower() == "youtube":
                print(f"{v.get('type'):16} off={v.get('official')} {v.get('key')} {v.get('name')}")
        return 0

    meta = generate_hook(
        slug=args.slug,
        tmdb_id=args.tmdb_id,
        media_type=args.media_type,
        style=args.style,
        out=args.out,
        start=args.start,
        duration=args.duration,
        title=args.title,
        language=args.language,
        force=args.force,
    )
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
