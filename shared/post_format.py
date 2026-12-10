"""
post_format.py — the six editorial post formats, ported from Marketing
Studio's runs/PostFormat.kt + model/{PlatformPreset,StoryCardVariant}.kt
(tables from post_formats_design.md §3/§4).

These are code enums, never DB tables: only the resolved strings land
in a run plan.
"""

from __future__ import annotations

from enum import Enum


class PlatformPreset(Enum):
    PINTEREST = ("Pinterest", 1000, 1500, "pinterest")
    INSTAGRAM = ("Instagram", 1080, 1350, "instagram")
    TIKTOK = ("TikTok", 1080, 1920, "tiktok")

    def __init__(self, label: str, width: int, height: int, buffer_service: str):
        self.label = label
        self.width = width
        self.height = height
        self.buffer_service = buffer_service

    @classmethod
    def from_label(cls, label: str) -> "PlatformPreset | None":
        for preset in cls:
            if preset.label.lower() == label.lower() or preset.name.lower() == label.lower():
                return preset
        return None


class StoryCardVariant(Enum):
    COLLAGE = "Collage"
    HERO = "Hero"
    FAN = "Fan"
    MARQUEE_LIGHTBOX = "Marquee Lightbox"
    RED_CARPET_GALLERY = "Red Carpet Gallery"
    EDITORIAL_SPREAD = "Editorial Spread"
    POLAROID_SCATTER = "Polaroid Scatter"
    PODIUM_3D = "Podium 3D"
    VHS_RETRO = "VHS Retro"
    FILM_STRIP = "Film Strip"
    STREAMING_UI = "Streaming UI"
    CTA = "Call to Action"


_COVER_VARIANTS = [v for v in StoryCardVariant if v is not StoryCardVariant.CTA]


class PostFormat(Enum):
    """intent, default platform, badge mode, needs CTA — PostFormat.kt."""

    COUNTDOWN = ("Top-N — rank is the message", PlatformPreset.INSTAGRAM, "rank", True)
    TRY_THESE = ("Anchor-led — if you like X, try Y", PlatformPreset.INSTAGRAM, "none", True)
    SPOTLIGHT = ("One pick per post, deeper why", PlatformPreset.TIKTOK, "none", True)
    VERSUS = ("Two picks compared", PlatformPreset.INSTAGRAM, "labels", True)
    THEME = ("Hidden-gems batch, no order value", PlatformPreset.PINTEREST, "none", False)
    BUNDLE = ("Genre / decade / franchise / awards", PlatformPreset.PINTEREST, "small", False)

    def __init__(self, intent: str, default_platform: PlatformPreset, badge_mode: str, needs_cta: bool):
        self.intent = intent
        self.default_platform = default_platform
        self.badge_mode = badge_mode
        self.needs_cta = needs_cta

    @property
    def cover_variants(self) -> list[StoryCardVariant]:
        # Kotlin: every format allows all variants except CTA as cover.
        return list(_COVER_VARIANTS)

    @property
    def default_cover_variant(self) -> StoryCardVariant:
        # Kotlin defaultCoverVariant = coverVariants.first() == COLLAGE.
        return _COVER_VARIANTS[0]


# §4 default body frames when a variant sits in the cover slot.
_DEFAULT_COVER_FRAMES = {
    StoryCardVariant.HERO: 1,
    StoryCardVariant.EDITORIAL_SPREAD: 3,
    StoryCardVariant.PODIUM_3D: 3,
    StoryCardVariant.FAN: 5,
    StoryCardVariant.MARQUEE_LIGHTBOX: 7,
    StoryCardVariant.RED_CARPET_GALLERY: 6,
    StoryCardVariant.POLAROID_SCATTER: 5,
    StoryCardVariant.VHS_RETRO: 5,
    StoryCardVariant.FILM_STRIP: 6,
    StoryCardVariant.STREAMING_UI: 6,
    StoryCardVariant.COLLAGE: 5,
    StoryCardVariant.CTA: 1,  # always a single frame, never used as cover
}


def default_cover_frames(variant: StoryCardVariant) -> int:
    return _DEFAULT_COVER_FRAMES[variant]


# §6 data-display rules per format (post_formats_design.md): never render two
# competing ordering signals — rank shown ⇒ no per-item rating.
DISPLAY_RULES: dict[PostFormat, dict] = {
    PostFormat.COUNTDOWN: {"show_rank": True, "show_rating": False, "show_year": True, "show_runtime": False},
    PostFormat.TRY_THESE: {"show_rank": False, "show_rating": "cover_anchor_only", "show_year": False, "show_runtime": False},
    PostFormat.SPOTLIGHT: {"show_rank": False, "show_rating": True, "show_year": True, "show_runtime": True},
    PostFormat.VERSUS: {"show_rank": "labels", "show_rating": True, "show_year": True, "show_runtime": False},
    PostFormat.THEME: {"show_rank": False, "show_rating": False, "show_year": True, "show_runtime": False},
    PostFormat.BUNDLE: {"show_rank": "small", "show_rating": False, "show_year": True, "show_runtime": True},
}
