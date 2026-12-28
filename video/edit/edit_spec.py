from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Segment:
    start: float   # source timestamp (seconds)
    end: float
    speed: float = 1.0
    source: int = 0   # index into produce()'s extra_inputs list, 0 = the main input_path
    # Dual/split-screen segments (Format B shared_watchlist): show a second
    # source simultaneously beside the main source for the same output window.
    # layout="split" = full-height side-by-side panels; layout="phones" = two
    # phone mockups (two_phone_hook frame) for the Format B two-phone opener.
    layout: str = "single"        # "single" | "split" | "phones"
    pair_source: Optional[int] = None
    pair_start: Optional[float] = None
    pair_end: Optional[float] = None


@dataclass
class TextOverlay:
    text: str
    x: str = "(w-text_w)/2"
    y: str = "h*0.85"
    start: float = 0.5          # output timestamp (seconds)
    duration: float = 3.0
    fontsize: int = 52
    fontcolor: str = "white"
    box: bool = True
    boxcolor: str = "black@0.5"


@dataclass
class ImageOverlay:
    """Full-frame story-card image (Marketing Studio render) shown for a timed
    window — intro cover card at the top, or CTA card replacing the branding
    end card at the close. Same PNG the app/studio slideshow uses."""
    path: str
    start: float = 0.0         # output timestamp (seconds)
    duration: float = 2.5
    role: str = "intro"        # intro | cta


@dataclass
class AudioCue:
    """A short audio clip mixed in on top of the background music at a specific
    output timestamp (tap clicks, a beat-drop, an end chime, a TTS voiceover
    line, etc.)."""
    path: str
    start: float          # output timestamp (seconds)
    volume: float = 0.8
    # Voiceover-only: duck the background music under this cue's span.
    # duration is the cue clip's own length (seconds) — required for ducking
    # since the duck window is [start, start+duration).
    duck_music: bool = False
    duck_amount: float = 0.0    # fraction to cut music volume by, e.g. 0.3 = -30%
    duration: Optional[float] = None


@dataclass
class EndCard:
    """Branding card composited over the last `duration` seconds: background
    darkened, logo + optional store badges overlaid. badge_paths/logo_path are
    skipped individually (not fatal) if the file doesn't exist on disk —
    see niche_styler.build_edit_spec."""
    logo_path: Optional[str] = None
    badge_paths: list = field(default_factory=list)
    tagline: Optional[str] = None   # short line rendered between the logo and store badges
    start: float = 0.0     # output timestamp (seconds)
    duration: float = 3.0
    darken: float = 0.5    # 0-1


@dataclass
class EditSpec:
    segments: list = field(default_factory=list)   # list[Segment]
    overlays: list = field(default_factory=list)   # list[TextOverlay]
    music_path: Optional[str] = None
    music_volume: float = 0.22
    color_preset: str = "neutral"
    # Fade in/out duration (seconds) applied to both video and audio at the very
    # start/end of the clip, so TikTok/Reels auto-repeat lands on a soft cut
    # instead of a hard jump. Clamped against short outputs in ffmpeg_processor.
    loop_fade_duration: float = 0.35
    # Output timestamp (seconds) where a quick dip-to-black transition plays —
    # the "Introducing BingeWise" reveal beat between the hook and the feed.
    # None disables it. Clamped against short outputs in ffmpeg_processor.
    transition_start: Optional[float] = None
    # Optional richer edit-script elements — empty/None for every niche that
    # doesn't have a full NICHE_SCRIPTS entry in niche_styler.py.
    audio_cues: list = field(default_factory=list)   # list[AudioCue]
    end_card: Optional[EndCard] = None
    image_overlays: list = field(default_factory=list)   # list[ImageOverlay] — story cards
    # Optional backdrop (e.g. the generated story-card cover) blurred behind the
    # two-phone hook template (Segment.layout == "phones").
    hook_backdrop_path: Optional[str] = None
    edit_variant: Optional[str] = None   # e.g. react_to_reveal / full
