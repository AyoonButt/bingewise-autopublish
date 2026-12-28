"""
two_phone_hook.py — two-phone opening template for Format B (shared_watchlist).

Renders a 1080x1920 RGBA PNG "device frame" with two phone mockups side by
side. The phone screens are transparent rounded-rect windows, so ffmpeg can
place the recipient recording in the left phone and the updater recording in
the right phone and then overlay this frame on top for the bezels, dynamic
islands and rounded screen corners.

When a generated story-card cover is available it is used as a blurred,
darkened backdrop behind the phones; otherwise a dark branded gradient is
used. Geometry constants are imported by ffmpeg_processor so the frame and
the composited screens stay in lockstep.
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from typing import Optional

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

log = logging.getLogger(__name__)

WIDTH = 1080
HEIGHT = 1920

# 9:16 screen windows inside each phone (468x832 = exact 9:16).
SCREEN_W = 468
SCREEN_H = 832
BEZEL = 14
OUTER_W = SCREEN_W + 2 * BEZEL   # 496
OUTER_H = SCREEN_H + 2 * BEZEL   # 860
GAP = 36
OUTER_MARGIN = (WIDTH - (2 * OUTER_W + GAP)) // 2   # 26
LEFT_OUTER_X = OUTER_MARGIN
RIGHT_OUTER_X = LEFT_OUTER_X + OUTER_W + GAP
OUTER_Y = 520
LEFT_SCREEN_X = LEFT_OUTER_X + BEZEL
RIGHT_SCREEN_X = RIGHT_OUTER_X + BEZEL
SCREEN_Y = OUTER_Y + BEZEL

# Single centered phone (payoff segment) keeps the same phone/screen size and
# vertical placement as the dual-phone layout.
SINGLE_OUTER_X = (WIDTH - OUTER_W) // 2
SINGLE_SCREEN_X = SINGLE_OUTER_X + BEZEL

_GEOMETRY_KEY = (
    f"v3:{WIDTH}x{HEIGHT}:{SCREEN_W}x{SCREEN_H}:{LEFT_OUTER_X}:"
    f"{RIGHT_OUTER_X}:{SINGLE_OUTER_X}:{OUTER_Y}"
)


def _vertical_gradient(stops: list[tuple[float, tuple[int, int, int]]]) -> Image.Image:
    """1px-wide vertical gradient expanded to the full frame."""
    strip = Image.new("RGB", (1, HEIGHT))
    pixels = []
    for y in range(HEIGHT):
        t = y / max(1, HEIGHT - 1)
        color = stops[-1][1]
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if t <= p1:
                span = max(1e-6, p1 - p0)
                f = max(0.0, min(1.0, (t - p0) / span))
                color = tuple(int(round(c0[i] * (1 - f) + c1[i] * f)) for i in range(3))
                break
        pixels.append(color)
    strip.putdata(pixels)
    return strip.resize((WIDTH, HEIGHT), Image.Resampling.NEAREST)


def _radial_glow(color: tuple[int, int, int], max_alpha: int,
                  center: tuple[float, float], diameter: int) -> Image.Image:
    """Soft coloured glow layer (transparent around the edges)."""
    mask = ImageOps.invert(Image.radial_gradient("L"))
    mask = mask.resize((diameter, diameter), Image.Resampling.BICUBIC)
    mask = mask.point(lambda v: int(v * max_alpha / 255))
    glow = Image.new("RGBA", (diameter, diameter), color + (0,))
    glow.putalpha(mask)
    layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    x = int(center[0] * WIDTH - diameter / 2)
    y = int(center[1] * HEIGHT - diameter / 2)
    layer.paste(glow, (x, y), glow)
    return layer


def _dark_background() -> Image.Image:
    bg = _vertical_gradient([
        (0.0, (9, 9, 18)),
        (0.55, (17, 14, 30)),
        (1.0, (8, 8, 15)),
    ]).convert("RGBA")
    bg = Image.alpha_composite(bg, _radial_glow((124, 58, 237), 92, (0.14, 0.10), 1080))
    bg = Image.alpha_composite(bg, _radial_glow((245, 158, 11), 48, (0.92, 0.86), 960))
    return bg


def _blurred_backdrop(path: str) -> Image.Image:
    img = Image.open(path).convert("RGB")
    img = ImageOps.fit(
        img, (WIDTH, HEIGHT),
        method=Image.Resampling.LANCZOS, centering=(0.5, 0.45),
    )
    img = img.filter(ImageFilter.GaussianBlur(radius=42))
    img = ImageEnhance.Brightness(img).enhance(0.38)
    img = ImageEnhance.Color(img).enhance(1.08)
    bg = img.convert("RGBA")
    # Cool tint + scrims top and bottom so the caption and phone frames pop.
    bg = Image.alpha_composite(bg, Image.new("RGBA", (WIDTH, HEIGHT), (8, 8, 20, 120)))
    scrim = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    sp = scrim.load()
    for y in range(HEIGHT):
        if y < 540:
            a = int(190 * (1 - y / 540))
        elif y > 1320:
            a = int(205 * min(1.0, (y - 1320) / 420))
        else:
            a = 0
        for x in range(0, WIDTH, 4):
            for dx in range(4):
                if x + dx < WIDTH:
                    sp[x + dx, y] = (4, 4, 12, a)
    bg = Image.alpha_composite(bg, scrim)
    return bg


def render_frame(backdrop_path: Optional[str], out_path: str,
                 mode: str = "dual") -> str:
    """Draw the phone-frame PNG (transparent screen window(s)).

    mode="dual"   -> two phones side by side (left = recipient, right = updater)
    mode="single" -> one centered phone (payoff)
    No camera notch/island is drawn so the app's own header stays visible.
    """
    bg = None
    if backdrop_path and os.path.exists(backdrop_path):
        try:
            bg = _blurred_backdrop(backdrop_path)
        except Exception as exc:
            log.warning("two-phone hook backdrop failed (%s); using gradient", exc)
    img = bg or _dark_background()

    if mode == "single":
        outer_xs = (SINGLE_OUTER_X,)
        screen_xs = (SINGLE_SCREEN_X,)
    else:
        outer_xs = (LEFT_OUTER_X, RIGHT_OUTER_X)
        screen_xs = (LEFT_SCREEN_X, RIGHT_SCREEN_X)

    # Soft drop shadow behind the phone(s).
    shadow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    for ox in outer_xs:
        sd.rounded_rectangle(
            (ox - 10, OUTER_Y - 2, ox + OUTER_W + 10, OUTER_Y + OUTER_H + 20),
            radius=70, fill=(0, 0, 0, 175),
        )
    shadow = shadow.filter(ImageFilter.GaussianBlur(28))
    img = Image.alpha_composite(img, shadow)

    draw = ImageDraw.Draw(img)
    for ox in outer_xs:
        # Side buttons poking slightly outside the body.
        draw.rounded_rectangle(
            (ox - 5, OUTER_Y + 150, ox + 2, OUTER_Y + 210),
            radius=3, fill=(58, 58, 72, 255),
        )
        draw.rounded_rectangle(
            (ox - 5, OUTER_Y + 232, ox + 2, OUTER_Y + 296),
            radius=3, fill=(58, 58, 72, 255),
        )
        draw.rounded_rectangle(
            (ox + OUTER_W - 2, OUTER_Y + 190, ox + OUTER_W + 5, OUTER_Y + 276),
            radius=3, fill=(58, 58, 72, 255),
        )
        # Body + metallic rim.
        draw.rounded_rectangle(
            (ox, OUTER_Y, ox + OUTER_W, OUTER_Y + OUTER_H),
            radius=62, fill=(17, 17, 24, 255), outline=(82, 82, 100, 255), width=3,
        )
        draw.rounded_rectangle(
            (ox + 5, OUTER_Y + 5, ox + OUTER_W - 5, OUTER_Y + OUTER_H - 5),
            radius=57, outline=(34, 34, 45, 255), width=2,
        )

    # Punch transparent screen window(s) (rounded corners are masked by the
    # frame overlay in ffmpeg).
    for sx in screen_xs:
        draw.rounded_rectangle(
            (sx - 3, SCREEN_Y - 3, sx + SCREEN_W + 2, SCREEN_Y + SCREEN_H + 2),
            radius=49, outline=(68, 68, 86, 255), width=3,
        )
    alpha = img.getchannel("A")
    ad = ImageDraw.Draw(alpha)
    for sx in screen_xs:
        ad.rounded_rectangle(
            (sx, SCREEN_Y, sx + SCREEN_W - 1, SCREEN_Y + SCREEN_H - 1),
            radius=46, fill=0,
        )
    img.putalpha(alpha)

    img.save(out_path, "PNG", compress_level=6)
    return out_path


def ensure_frame(backdrop_path: Optional[str] = None, mode: str = "dual") -> str:
    """Return the cached frame PNG path for this backdrop + layout mode."""
    key = [_GEOMETRY_KEY, mode]
    if backdrop_path and os.path.exists(backdrop_path):
        try:
            st = os.stat(backdrop_path)
            key += [os.path.abspath(backdrop_path), str(st.st_size), str(int(st.st_mtime))]
        except OSError:
            pass
    digest = hashlib.sha1("|".join(key).encode("utf-8")).hexdigest()[:16]
    out_path = os.path.join(tempfile.gettempdir(), f"bingewise_phone_hook_{digest}.png")
    if not os.path.exists(out_path):
        tmp_path = out_path + f".{os.getpid()}.tmp.png"
        render_frame(backdrop_path, tmp_path, mode=mode)
        os.replace(tmp_path, out_path)
    return out_path
