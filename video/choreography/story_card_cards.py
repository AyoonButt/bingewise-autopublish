"""
story_card_cards.py — Marketing Studio-style slideshow cards for `story_card`.

Instead of downloading five cover variants from the app's story-card sheet,
a story_card run is now a Reels version of a Marketing Studio slideshow post:

    cover (one story card) -> body HERO card per watchlist item -> CTA card

Web/mobile capture records one cover PNG and saves the seeded watchlist
payload in the markers sidecar. This module renders the per-item body cards
and the CTA end card (1080×1920 PNGs) into the same
`marketing_out/story_cards/<slug>/` folder, so the watcher's existing
slideshow builder + music mux turn them into a Reels slideshow. Every item
in the watchlist is rendered — there is no card count cap; cards hold for 2s
each (minimum 6s total for tiny lists).

The body/CTA layouts mirror the Kotlin Marketing Studio renderers in `web/`
(`HeroVariants.kt` / `CtaFrameRenderer.kt`) and use the bundled Montserrat /
Lora fonts so ffmpeg/PIL output does not depend on host system fonts.
"""

from __future__ import annotations

import io
import logging
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.request
from functools import lru_cache
from typing import Callable, Optional

from PIL import Image, ImageDraw, ImageFont, ImageOps

from video.choreography import story_card_export

log = logging.getLogger(__name__)

WIDTH = 1080
HEIGHT = 1920
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p"

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_FONT_DIR = os.path.join(
    _REPO_ROOT, "web", "composeApp", "src", "commonMain", "composeResources", "font"
)
_BRAND_DIR = os.path.join(_REPO_ROOT, "assets")
_DEFAULT_ACCENT = "#7C3AED"
_BASE_DARK = (14, 14, 19)


# ----------------------------------------------------------------------
# Fonts (bundled with the Marketing Studio, not a system fallback)
# ----------------------------------------------------------------------

@lru_cache(maxsize=64)
def _load_font(name: str, size: int):
    path = os.path.join(_FONT_DIR, name)
    try:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    except Exception as exc:
        log.debug("Font load failed (%s): %s", path, exc)
    try:
        return ImageFont.truetype(name, size)
    except Exception:
        return ImageFont.load_default()


def _extrabold(size: int):
    return _load_font("montserrat_extrabold.ttf", size)


def _regular(size: int):
    return _load_font("montserrat_regular.ttf", size)


def _lora(size: int):
    return _load_font("lora_regular.ttf", size)


# ----------------------------------------------------------------------
# Color / gradient helpers
# ----------------------------------------------------------------------

def _hex_to_rgb(value) -> tuple:
    text = str(value or _DEFAULT_ACCENT).strip().lstrip("#")
    if len(text) == 8:
        text = text[2:]
    if len(text) != 6:
        text = _DEFAULT_ACCENT.lstrip("#")
    try:
        return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (124, 58, 237)


def _mix(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3))


def _vertical_gradient(width: int, height: int, stops: list) -> Image.Image:
    """Fast opaque vertical gradient: 1px strip expanded to width."""
    stops = sorted(stops, key=lambda s: s[0])

    def at(t: float) -> tuple:
        if t <= stops[0][0]:
            return tuple(stops[0][1])
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if t <= p1:
                span = max(1e-6, p1 - p0)
                f = (t - p0) / span
                return tuple(int(round(c0[i] * (1 - f) + c1[i] * f)) for i in range(3))
        return tuple(stops[-1][1])

    strip = Image.new("RGB", (1, height))
    strip.putdata([at(y / max(1, height - 1)) for y in range(height)])
    return strip.resize((width, height), Image.Resampling.NEAREST)


@lru_cache(maxsize=4)
def _scrim_overlay() -> Image.Image:
    """Dark top/bottom gradient scrim over hero artwork (multiply-friendly)."""
    alpha_stops = [
        (0.0, 0.62), (0.24, 0.10), (0.56, 0.12), (0.78, 0.74), (1.0, 0.95),
    ]

    def alpha_at(t: float) -> float:
        if t <= alpha_stops[0][0]:
            return alpha_stops[0][1]
        for (p0, a0), (p1, a1) in zip(alpha_stops, alpha_stops[1:]):
            if t <= p1:
                f = (t - p0) / max(1e-6, p1 - p0)
                return a0 * (1 - f) + a1 * f
        return alpha_stops[-1][1]

    strip = Image.new("RGBA", (1, HEIGHT))
    strip.putdata([
        (0, 0, 0, int(round(255 * alpha_at(y / max(1, HEIGHT - 1)))))
        for y in range(HEIGHT)
    ])
    return strip.resize((WIDTH, HEIGHT), Image.Resampling.NEAREST)


def _accent_canvas(accent, *, cta: bool = False) -> Image.Image:
    rgb = _hex_to_rgb(accent)
    top = _mix(rgb, _BASE_DARK, 0.30 if not cta else 0.20)
    bottom = _mix(rgb, _BASE_DARK, 0.22 if not cta else 0.18)
    mid = _BASE_DARK if cta else (10, 10, 14)
    return _vertical_gradient(WIDTH, HEIGHT, [
        (0.0, top), (0.30, mid), (0.70, mid), (1.0, bottom),
    ]).convert("RGBA")


# ----------------------------------------------------------------------
# Image fetching / background
# ----------------------------------------------------------------------

def fetch_image_bytes(url: str, timeout: int = 15) -> Optional[bytes]:
    if not url:
        return None
    try:
        if os.path.isfile(url):
            with open(url, "rb") as fh:
                return fh.read()
    except Exception:
        pass
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "BingeWiseAutopublish/1.0"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception as exc:
        log.debug("Story-card image fetch failed %s: %s", url, exc)
        return None


def _candidate_url(value, size: str) -> Optional[str]:
    if not value:
        return None
    text = str(value)
    if text.startswith(("http://", "https://")) or os.path.isfile(text):
        return text
    if text.startswith("/"):
        return f"{TMDB_IMAGE_BASE}/{size}{text}"
    return None


def _open_image(data: Optional[bytes]) -> Optional[Image.Image]:
    if not data:
        return None
    try:
        return Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        return None


def _item_background(item: dict, fetch: Callable) -> Optional[Image.Image]:
    backdrop = (
        item.get("backdrop_url") or item.get("backdropUrl")
        or item.get("backdrop_path") or item.get("backdropPath")
    )
    poster = (
        item.get("poster_url") or item.get("posterUrl")
        or item.get("poster_path") or item.get("posterPath")
    )
    for value, size in ((backdrop, "w780"), (poster, "w500")):
        url = _candidate_url(value, size)
        if not url:
            continue
        img = _open_image(fetch(url))
        if img is not None:
            try:
                return ImageOps.fit(img, (WIDTH, HEIGHT), Image.Resampling.LANCZOS)
            except Exception:
                return img.resize((WIDTH, HEIGHT))
    return None


# ----------------------------------------------------------------------
# Text layout
# ----------------------------------------------------------------------

def _wrap_text(draw, text: str, font, max_width: float, max_lines: int = 3):
    """Greedy word wrap. Returns (lines, truncated)."""
    text = " ".join(str(text or "").split())
    if not text:
        return [], False
    words = text.split(" ")
    lines: list = []
    current = ""
    truncated = False
    for word in words:
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width:
            current = trial
            continue
        if current:
            lines.append(current)
            if len(lines) >= max_lines:
                truncated = True
                current = ""
                break
        current = word
    if current and len(lines) < max_lines:
        lines.append(current)
    elif current:
        truncated = True
    if truncated and lines:
        last = lines[-1]
        while last and draw.textlength(last + "…", font=font) > max_width:
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        lines[-1] = last.rstrip(" ,.;:-") + "…"
    return lines, truncated


def _fit_lines(draw, text: str, font_factory: Callable, start_size: int,
               min_size: int, max_width: float, max_lines: int = 3):
    """Shrink font size until the full text fits in max_lines (or min_size)."""
    size = start_size
    while True:
        font = font_factory(size)
        lines, truncated = _wrap_text(draw, text, font, max_width, max_lines)
        if not truncated or size <= min_size:
            return font, lines
        size = max(min_size, size - 3)


def _draw_tracked_centered(draw, text: str, center_y: float, font, fill, tracking: float):
    total = sum(draw.textlength(ch, font=font) for ch in text)
    total += tracking * max(0, len(text) - 1)
    x = WIDTH / 2 - total / 2
    for ch in text:
        draw.text((x, center_y), ch, font=font, fill=fill, anchor="lm")
        x += draw.textlength(ch, font=font) + tracking


def _draw_pill(draw, text: str, font, bg, fg, *, center_y: float, center_x: float | None = None,
               left: float | None = None, pad_x: int = 24, pad_y: int = 11):
    bbox = draw.textbbox((0, 0), text, font=font, anchor="mm")
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    w = tw + pad_x * 2
    h = th + pad_y * 2
    x = (center_x - w / 2) if center_x is not None else left
    y = center_y - h / 2
    draw.rounded_rectangle([x, y, x + w, y + h], radius=h / 2, fill=bg)
    draw.text((x + w / 2, y + h / 2), text, font=font, fill=fg, anchor="mm")
    return x + w


def _hook_text(overview: str, max_len: int = 150) -> str:
    text = " ".join(str(overview or "").split())
    if not text:
        return ""
    first = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0].strip()
    if len(first) > max_len:
        cut = first[:max_len].rsplit(" ", 1)[0]
        return cut.rstrip(" ,.;:-") + "…"
    return first


def _meta_line(item: dict) -> str:
    year = item.get("release_year") or item.get("releaseYear")
    media_type = str(item.get("media_type") or item.get("mediaType") or "").lower()
    kind = "TV" if media_type in ("tv", "series") else ("Movie" if media_type == "movie" else "")
    parts = [str(year)] if year else []
    if kind:
        parts.append(kind)
    return "  ·  ".join(parts)


def _paste_cover(canvas: Image.Image, accent, items: list, fetch: Callable) -> Image.Image:
    bg = None
    for item in items:
        bg = _item_background(item, fetch)
        if bg is not None:
            break
    if bg is None:
        return _accent_canvas(accent)
    base = bg.convert("RGBA")
    return Image.alpha_composite(base, _scrim_overlay())


# ----------------------------------------------------------------------
# Card renderers
# ----------------------------------------------------------------------

def render_body_card(item: dict, watchlist: dict, index: int, total: int,
                     image_fetcher: Optional[Callable] = None) -> Image.Image:
    """One HERO body card: full-bleed artwork, rank badge, title + hook + year."""
    fetch = image_fetcher or fetch_image_bytes
    accent = watchlist.get("accent") or watchlist.get("coverColor") or _DEFAULT_ACCENT
    accent_rgb = _hex_to_rgb(accent)
    canvas = _paste_cover(Image.new("RGBA", (WIDTH, HEIGHT)), accent, [item], fetch)
    draw = ImageDraw.Draw(canvas)

    # Shared chrome + rank/counter + footer.
    _draw_tracked_centered(draw, "BINGEWISE", 96, _extrabold(30), (244, 244, 246), 10)
    rank = item.get("rank") or item.get("position") or index
    _draw_pill(draw, f"#{rank}", _extrabold(30), accent_rgb, (255, 255, 255),
               center_y=158, left=72, pad_x=26, pad_y=12)
    draw.text((WIDTH - 72, 158), f"{index} / {total}", font=_regular(26),
              fill=(225, 225, 230), anchor="rm")
    draw.text((WIDTH / 2, 1842), "Check out this watchlist on BingeWise",
              font=_regular(27), fill=(196, 196, 204), anchor="mm")

    margin = 72
    max_w = WIDTH - margin * 2
    title = str(item.get("title") or "").strip()
    hook = _hook_text(item.get("overview") or item.get("description") or "")
    meta = _meta_line(item)

    title_font, title_lines = _fit_lines(
        draw, title, _extrabold, 84, 54, max_w, max_lines=3)
    title_lh = int(round(title_font.size * 1.12))
    hook_font = _lora(36)
    hook_lines = []
    if hook:
        hook_lines, _ = _wrap_text(draw, hook, hook_font, max_w, max_lines=3)
    hook_lh = int(round(hook_font.size * 1.38))
    meta_font = _regular(27)
    meta_lh = 36

    parts = []
    if title_lines:
        parts.append(("title", title_lines, title_font, title_lh))
    if hook_lines:
        parts.append(("hook", hook_lines, hook_font, hook_lh))
    if meta:
        parts.append(("meta", [meta], meta_font, meta_lh))
    gap = 24
    total_h = sum(len(lines) * lh for _, lines, _, lh in parts)
    total_h += gap * max(0, len(parts) - 1)
    y = 1772 - total_h
    for part_idx, (kind, lines, font, lh) in enumerate(parts):
        fill = {
            "title": (255, 255, 255),
            "hook": (232, 232, 236),
            "meta": (194, 194, 202),
        }[kind]
        for line in lines:
            draw.text((WIDTH / 2, y + lh / 2), line, font=font, fill=fill, anchor="mm")
            y += lh
        if part_idx < len(parts) - 1:
            y += gap

    return canvas.convert("RGB")


def render_cover_card(watchlist: dict, items: list,
                      image_fetcher: Optional[Callable] = None) -> Image.Image:
    """Fallback cover when the app story-card PNG wasn't downloaded."""
    fetch = image_fetcher or fetch_image_bytes
    accent = watchlist.get("accent") or watchlist.get("coverColor") or _DEFAULT_ACCENT
    accent_rgb = _hex_to_rgb(accent)
    canvas = _paste_cover(Image.new("RGBA", (WIDTH, HEIGHT)), accent, items, fetch)
    draw = ImageDraw.Draw(canvas)

    _draw_tracked_centered(draw, "BINGEWISE", 96, _extrabold(30), (244, 244, 246), 10)
    draw.text((WIDTH / 2, 1842), "Check out this watchlist on BingeWise",
              font=_regular(27), fill=(196, 196, 204), anchor="mm")

    margin = 72
    max_w = WIDTH - margin * 2
    name = str(watchlist.get("name") or "Watchlist").strip()
    description = str(watchlist.get("description") or "").strip()
    count = max(1, len(items))

    name_font, name_lines = _fit_lines(draw, name, _extrabold, 78, 52, max_w, max_lines=2)
    name_lh = int(round(name_font.size * 1.12))
    desc_font = _lora(34)
    desc_lines = []
    if description:
        desc_lines, _ = _wrap_text(draw, description, desc_font, max_w, max_lines=3)
    desc_lh = int(round(desc_font.size * 1.38))
    pill_font = _extrabold(28)
    pill_h = 58

    parts = []
    if name_lines:
        parts.append(("name", name_lines, name_font, name_lh))
    if desc_lines:
        parts.append(("desc", desc_lines, desc_font, desc_lh))
    gap = 26
    total_h = sum(len(lines) * lh for _, lines, _, lh in parts)
    total_h += gap * max(0, len(parts) - 1) + gap + pill_h
    y = HEIGHT * 0.64 - total_h / 2
    for kind, lines, font, lh in parts:
        fill = (255, 255, 255) if kind == "name" else (226, 226, 232)
        for line in lines:
            draw.text((WIDTH / 2, y + lh / 2), line, font=font, fill=fill, anchor="mm")
            y += lh
        y += gap
    label = f"{count} TITLE" if count == 1 else f"{count} TITLES"
    _draw_pill(draw, label, pill_font, accent_rgb, (255, 255, 255),
               center_y=y + pill_h / 2, center_x=WIDTH / 2, pad_x=34, pad_y=14)
    return canvas.convert("RGB")


def _load_brand_asset(rel_path: str, target_height: int | None = None,
                      target_width: int | None = None) -> Optional[Image.Image]:
    path = os.path.join(_BRAND_DIR, rel_path)
    if not os.path.exists(path):
        return None
    try:
        img = Image.open(path).convert("RGBA")
    except Exception:
        return None
    if target_width:
        h = max(1, int(round(img.height * target_width / img.width)))
        img = img.resize((target_width, h), Image.Resampling.LANCZOS)
    elif target_height:
        w = max(1, int(round(img.width * target_height / img.height)))
        img = img.resize((w, target_height), Image.Resampling.LANCZOS)
    return img


def _draw_url_button(draw: ImageDraw.ImageDraw, accent_rgb: tuple,
                     center_y: float, url: str = "bingewise.net") -> float:
    """High-contrast rounded 'address bar' button with the website URL.

    Returns the bottom y of the pill. White pill + dark ink URL + accent arrow
    badge reads far better on a moving Reel than small muted text.
    """
    url_font = _extrabold(56)
    tw = draw.textlength(url, font=url_font)
    icon_d = 54
    gap = 20
    pad_x = 44
    pill_h = 120
    pill_w = min(WIDTH - 160, pad_x * 2 + icon_d + gap + tw)
    x0 = (WIDTH - pill_w) / 2
    y0 = center_y - pill_h / 2
    draw.rounded_rectangle(
        [x0, y0, x0 + pill_w, y0 + pill_h], radius=pill_h / 2,
        fill=(255, 255, 255),
        outline=_mix(accent_rgb, (255, 255, 255), 0.55), width=3,
    )
    icon_cx = x0 + pad_x + icon_d / 2
    icon_cy = center_y
    draw.ellipse(
        [icon_cx - icon_d / 2, icon_cy - icon_d / 2,
         icon_cx + icon_d / 2, icon_cy + icon_d / 2],
        fill=accent_rgb,
    )
    # Right-pointing arrow inside the accent badge.
    draw.line([(icon_cx - 11, icon_cy), (icon_cx + 9, icon_cy)],
              fill=(255, 255, 255), width=5)
    draw.line([(icon_cx + 2, icon_cy - 8), (icon_cx + 10, icon_cy)],
              fill=(255, 255, 255), width=5)
    draw.line([(icon_cx + 2, icon_cy + 8), (icon_cx + 10, icon_cy)],
              fill=(255, 255, 255), width=5)
    text_x = icon_cx + icon_d / 2 + gap
    draw.text((text_x, center_y), url, font=url_font,
              fill=(24, 22, 38), anchor="lm")
    return y0 + pill_h


def _draw_store_badges(canvas: Image.Image, top_y: float):
    app_store = _load_brand_asset("badges/app_store.png", target_height=92)
    google_play = _load_brand_asset("badges/google_play.png", target_height=92)
    if app_store is not None and google_play is not None:
        gap = 28
        total_w = app_store.width + gap + google_play.width
        x = int((WIDTH - total_w) / 2)
        canvas.alpha_composite(app_store, (x, int(top_y)))
        canvas.alpha_composite(google_play, (x + app_store.width + gap, int(top_y)))


def render_cta_card(watchlist: dict, total_items: int,
                    image_fetcher: Optional[Callable] = None) -> Image.Image:
    """CTA end card: accent gradient, logo, watchlist name, store badges."""
    accent = watchlist.get("accent") or watchlist.get("coverColor") or _DEFAULT_ACCENT
    accent_rgb = _hex_to_rgb(accent)
    canvas = _accent_canvas(accent, cta=True)
    draw = ImageDraw.Draw(canvas)

    _draw_tracked_centered(draw, "BINGEWISE", 96, _extrabold(30), (244, 244, 246), 10)
    draw.text((WIDTH / 2, 1842), "Check out this watchlist on BingeWise",
              font=_regular(27), fill=(196, 196, 204), anchor="mm")

    logo = _load_brand_asset("branding/logo.png", target_width=360)
    if logo is not None:
        x = int((WIDTH - logo.width) / 2)
        canvas.alpha_composite(logo, (x, 450))

    y = 870
    name = str(watchlist.get("name") or "Watchlist").strip()
    margin = 72
    max_w = WIDTH - margin * 2
    name_font, name_lines = _fit_lines(draw, name, _extrabold, 64, 44, max_w, max_lines=2)
    name_lh = int(round(name_font.size * 1.12))
    for line in name_lines:
        draw.text((WIDTH / 2, y + name_lh / 2), line, font=name_font,
                  fill=(255, 255, 255), anchor="mm")
        y += name_lh
    y += 30
    count = max(1, int(total_items or 0))
    pill = f"{count} TITLE" if count == 1 else f"{count} TITLES"
    _draw_pill(draw, pill, _extrabold(28), accent_rgb, (255, 255, 255),
               center_y=y + 28, center_x=WIDTH / 2, pad_x=34, pad_y=14)
    y += 96

    draw.text((WIDTH / 2, y), "Open the full watchlist",
              font=_regular(42), fill=(248, 248, 250), anchor="mm")
    y += 80
    y = _draw_url_button(draw, accent_rgb, y + 60)
    y += 44
    _draw_store_badges(canvas, y)
    return canvas.convert("RGB")


def render_search_save_cta_card(title: str = "",
                                accent: str = _DEFAULT_ACCENT) -> Image.Image:
    """Type 5 CTA end card — single-title/search format, NOT a watchlist card.

    No watchlist name, item count or "Open the full watchlist" copy: it leads
    with the searched title and a prominent bingewise.net button + app badges.
    """
    accent_rgb = _hex_to_rgb(accent)
    canvas = _accent_canvas(accent, cta=True)
    draw = ImageDraw.Draw(canvas)

    _draw_tracked_centered(draw, "BINGEWISE", 96, _extrabold(30), (244, 244, 246), 10)
    draw.text((WIDTH / 2, 1842), "Search, save, and track any title on BingeWise",
              font=_regular(27), fill=(196, 196, 204), anchor="mm")

    logo = _load_brand_asset("branding/logo.png", target_width=340)
    if logo is not None:
        x = int((WIDTH - logo.width) / 2)
        canvas.alpha_composite(logo, (x, 350))

    _draw_tracked_centered(draw, "FOUND IT ON BINGEWISE", 790, _extrabold(28),
                           (224, 216, 244), 8)

    heading = " ".join(str(title or "").split()).strip() or "Your next watch"
    if ":" in heading:
        heading = heading.split(":", 1)[0].strip()
    max_w = WIDTH - 144
    title_font, lines = _fit_lines(draw, heading, _extrabold, 78, 50, max_w, max_lines=2)
    lh = int(round(title_font.size * 1.12))
    y = 846.0
    for line in lines:
        draw.text((WIDTH / 2, y + lh / 2), line, font=title_font,
                  fill=(255, 255, 255), anchor="mm")
        y += lh
    y += 22
    draw.text((WIDTH / 2, y), "See where to watch. Save it for later.",
              font=_regular(38), fill=(236, 232, 244), anchor="mm")
    y += 62
    y = _draw_url_button(draw, accent_rgb, y + 60)
    y += 46
    _draw_store_badges(canvas, y)
    return canvas.convert("RGB")


# ----------------------------------------------------------------------
# Card set assembly
# ----------------------------------------------------------------------

def slideshow_seconds_for_cards(card_count: int, bpm: Optional[float] = None) -> float:
    """Hold every card for 2s (no card-count cap). Tiny runs still meet the
    6s minimum by stretching their cards slightly.

    When a selected track's BPM is supplied, cards are held for a whole
    number of beats close to 2s (within ~1.75-2.45s) so cuts land on the
    music instead of drifting against it.
    """
    if card_count <= 0:
        return 2.0
    if card_count < 3:
        return round(6.0 / card_count, 4)
    if not bpm or bpm <= 0:
        return 2.0
    bpm = float(bpm)
    low, high = 1.75, 2.45
    min_beats = max(1, int(low * bpm / 60.0) - 1)
    max_beats = max(min_beats + 1, int(high * bpm / 60.0) + 1)
    candidates = list(range(min_beats, max_beats + 1))
    valid = [b for b in candidates if low <= b * 60.0 / bpm <= high]
    pool = valid or candidates
    beats = min(pool, key=lambda b: abs(b * 60.0 / bpm - 2.0))
    return round(beats * 60.0 / bpm, 4)


def cards_are_complete(paths: list) -> bool:
    variants = [story_card_export.card_variant_name(p).lower() for p in paths]
    return bool(paths) and any(v.startswith("body") for v in variants) and any(
        v.startswith("cta") for v in variants)


def prepare_studio_cards(slug: str, watchlist: Optional[dict], items: Optional[list],
                         cover_path: Optional[str] = None,
                         image_fetcher: Optional[Callable] = None,
                         max_items: Optional[int] = None) -> list:
    """Render cover (existing PNG or fallback) + body per item + CTA into the
    slug's story-card folder. Returns the exported card paths in order.

    By default all watchlist items are rendered (no cap); pass max_items only
    when a caller explicitly wants a temporary subset.
    """
    watchlist = watchlist or {}
    items = [i for i in (items or watchlist.get("items") or []) if isinstance(i, dict)]
    if max_items is not None:
        items = items[:max_items]
    if not items:
        return []

    base_fetch = image_fetcher or fetch_image_bytes
    memo: dict = {}

    def cached_fetch(url: str) -> Optional[bytes]:
        if url not in memo:
            try:
                memo[url] = base_fetch(url)
            except Exception:
                memo[url] = None
        return memo[url]

    cover_bytes = None
    if cover_path and os.path.exists(cover_path):
        try:
            with open(cover_path, "rb") as fh:
                cover_bytes = fh.read()
        except Exception:
            cover_bytes = None

    tmpdir = tempfile.mkdtemp(prefix="bw_studio_cards_")
    try:
        staged: list = []
        cover_tmp = os.path.join(tmpdir, "cover.png")
        if cover_bytes:
            with open(cover_tmp, "wb") as fh:
                fh.write(cover_bytes)
        else:
            render_cover_card(watchlist, items, image_fetcher=cached_fetch).save(
                cover_tmp, "PNG")
        staged.append((cover_tmp, "cover"))

        for i, item in enumerate(items, start=1):
            body_tmp = os.path.join(tmpdir, f"body_{i:02d}.png")
            render_body_card(item, watchlist, i, len(items),
                             image_fetcher=cached_fetch).save(body_tmp, "PNG")
            staged.append((body_tmp, f"body_{i:02d}"))

        cta_tmp = os.path.join(tmpdir, "cta.png")
        render_cta_card(watchlist, len(items), image_fetcher=cached_fetch).save(
            cta_tmp, "PNG")
        staged.append((cta_tmp, "cta"))

        story_card_export.reset_cards(slug)
        exported = []
        for idx, (path, variant) in enumerate(staged):
            exported.append(story_card_export.store_card(path, slug, idx, variant))
        log.info("story_card studio slideshow cards rendered: %s (%d cards: cover + %d body + CTA)",
                 story_card_export.cards_dir(slug), len(exported), len(items))
        return exported
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def ensure_studio_cards(slug: str, markers: Optional[dict],
                        image_fetcher: Optional[Callable] = None) -> list:
    """Ensure the slug folder has a full cover→body→CTA set when the markers
    carry a seeded watchlist payload. Empty list if no item payload exists.

    The cover is rendered with the same design system as the body cards and
    CTA (full-bleed backdrop + watchlist title/count) instead of preserving an
    arbitrary app share-card variant, so image slideshows and Format B burn-ins
    share one consistent card look.
    """
    watchlist = story_card_export.watchlist_from_markers(markers)
    if not watchlist or not watchlist.get("items"):
        return []
    existing = story_card_export.exported_cards(slug)
    if cards_are_complete(existing):
        return existing
    return prepare_studio_cards(
        slug, watchlist=watchlist, items=watchlist.get("items"),
        cover_path=None, image_fetcher=image_fetcher,
    )
