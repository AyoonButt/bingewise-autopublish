from __future__ import annotations
import hashlib
import os
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

from config import REACTION_REVEAL_EDIT_VARIANT
from shared.capture_types import normalize_capture_type
from video.edit.edit_spec import EditSpec, Segment, TextOverlay, AudioCue, EndCard, ImageOverlay
from video.edit.video_analyzer import source_to_output_time

log = logging.getLogger(__name__)

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
MUSIC_DIR    = os.path.join(_REPO_ROOT, "assets", "music")
SFX_DIR      = os.path.join(_REPO_ROOT, "assets", "sfx")
BRANDING_DIR = os.path.join(_REPO_ROOT, "assets", "branding")
BADGES_DIR   = os.path.join(_REPO_ROOT, "assets", "badges")

# Color presets: maps preset name → dict with optional "colorbalance" and/or "eq" ffmpeg filter args.
# colorbalance: rs/gs/bs (shadows), rm/gm/bm (midtones), rh/gh/bh (highlights); range -1 to 1
# eq: brightness (-1 to 1), contrast (0–2, default 1), saturation (0–3, default 1)
COLOR_PRESETS: dict[str, dict] = {
    "neutral": {},
    "vibrant": {
        "eq": "saturation=1.3:brightness=0.04:contrast=1.05",
    },
    "cool_blue": {
        "colorbalance": "rs=-0.06:gs=0:bs=0.1:rm=-0.04:gm=0:bm=0.08",
    },
    "dark_teal": {
        "colorbalance": "rs=-0.04:gs=0.06:bs=0.06:rm=-0.03:gm=0.04:bm=0.04",
        "eq": "brightness=-0.06:saturation=0.9",
    },
    "warm": {
        "colorbalance": "rs=0.08:gs=0.04:bs=-0.06:rm=0.05:gm=0.02:bm=-0.04",
    },
    "warm_bright": {
        "colorbalance": "rs=0.1:gs=0.05:bs=-0.08:rm=0.06:gm=0.02:bm=-0.05",
        "eq": "saturation=1.15:brightness=0.05",
    },
    "desaturated": {
        "eq": "saturation=0.7:contrast=1.08:brightness=-0.04",
    },
    "sepia_warm": {
        "colorbalance": "rs=0.12:gs=0.06:bs=-0.1:rm=0.08:gm=0.04:bm=-0.08",
        "eq": "saturation=0.8",
    },
}

# All 50 niches: slug → (color_preset, music_filename, hook_text)
NICHE_STYLES: dict[str, tuple[str, str, str]] = {
    # ── Cluster 1: Core Aesthetic & Genre ────────────────────────────────────
    "neon_cyberpunk":          ("cool_blue",    "sci_fi.mp3",   "Cyberpunk picks, personalized"),
    "cozy_witchcore":          ("warm",         "cozy.mp3",     "Witchy picks, personalized"),
    "tactical_military":       ("desaturated",  "epic.mp3",     "Military picks, ranked for you"),
    "dark_academia":           ("dark_teal",    "cozy.mp3",     "Dark academia picks, curated"),
    "a24_horror":              ("dark_teal",    "dark.mp3",     "Prestige horror, personalized"),
    "y2k_romcom":              ("warm_bright",  "upbeat.mp3",   "Y2K rom-coms, personalized"),
    "giallo_grindhouse":       ("dark_teal",    "dark.mp3",     "Cult horror, curated for you"),
    "epic_fantasy":            ("vibrant",      "epic.mp3",     "Epic fantasy, personalized"),
    "neo_noir":                ("dark_teal",    "thriller.mp3", "Noir picks, curated for you"),
    "heist_capers":            ("cool_blue",    "thriller.mp3", "Heist films, ranked for you"),
    "kaiju_monster":           ("dark_teal",    "sci_fi.mp3",   "Monster movies, curated"),
    "mecha_space_opera":       ("cool_blue",    "sci_fi.mp3",   "Mecha picks, personalized"),
    "vampire_romance":         ("dark_teal",    "romance.mp3",  "Dark romance, personalized"),
    "post_apocalyptic":        ("desaturated",  "sci_fi.mp3",   "Post-apoc picks, your feed"),
    "absurdist_mockumentary":  ("warm_bright",  "upbeat.mp3",   "Comedy picks, ranked for you"),
    # ── Cluster 2: Family, Kids & Animation ──────────────────────────────────
    "wholesome_animation":     ("warm_bright",  "kids.mp3",     "Wholesome picks, personalized"),
    "saturday_cartoon":        ("warm_bright",  "kids.mp3",     "Classic cartoons, curated"),
    "preschool_learning":      ("warm_bright",  "kids.mp3",     "Learning content, personalized"),
    "kid_fantasy":             ("vibrant",      "kids.mp3",     "Fantasy picks for young viewers"),
    "stop_motion":             ("warm",         "cozy.mp3",     "Stop-motion picks, personalized"),
    "adult_animation":         ("cool_blue",    "upbeat.mp3",   "Adult animation, ranked for you"),
    "animated_musical":        ("warm_bright",  "upbeat.mp3",   "Animated musicals, curated"),
    "superhero_blockbuster":   ("vibrant",      "upbeat.mp3",   "Superhero picks, personalized"),
    # ── Cluster 3: Anime ─────────────────────────────────────────────────────
    "shonen_action":           ("vibrant",      "anime.mp3",    "Action anime, ranked for you"),
    "ghibli_slice_of_life":    ("warm_bright",  "anime.mp3",    "Ghibli-style picks, personalized"),
    "isekai_fantasy":          ("cool_blue",    "anime.mp3",    "Isekai picks, curated for you"),
    "sports_anime":            ("vibrant",      "anime.mp3",    "Sports anime, ranked for you"),
    "dark_seinen":             ("dark_teal",    "dark.mp3",     "Dark anime, curated for you"),
    # ── Cluster 4: Romance ───────────────────────────────────────────────────
    "enemies_to_lovers":       ("warm",         "romance.mp3",  "Romance picks, ranked for you"),
    "kdrama_melodrama":        ("warm",         "romance.mp3",  "K-drama picks, just for you"),
    "modern_romcom":           ("warm_bright",  "upbeat.mp3",   "Rom-coms, personalized"),
    "tragic_romance":          ("warm",         "romance.mp3",  "Romantic dramas, curated"),
    "regency_romance":         ("sepia_warm",   "romance.mp3",  "Period romance, personalized"),
    # ── Cluster 5: Genre Deep-Cuts ───────────────────────────────────────────
    "true_crime":              ("desaturated",  "thriller.mp3", "True crime picks, personalized"),
    "legal_drama":             ("desaturated",  "thriller.mp3", "Legal dramas, personalized"),
    "sports_underdog":         ("vibrant",      "upbeat.mp3",   "Underdog stories, curated"),
    "road_trip_coming_of_age": ("warm",         "upbeat.mp3",   "Coming-of-age picks, your way"),
    "musical_biopic":          ("warm",         "upbeat.mp3",   "Music biopics, curated for you"),
    "western_grit":            ("sepia_warm",   "epic.mp3",     "Western picks, your feed"),
    "samurai_wuxia":           ("sepia_warm",   "epic.mp3",     "Samurai picks, curated"),
    "spy_espionage":           ("cool_blue",    "thriller.mp3", "Spy picks, ranked for you"),
    "body_horror":             ("desaturated",  "dark.mp3",     "Body horror picks, your feed"),
    "found_footage":           ("desaturated",  "dark.mp3",     "Found footage, ranked for you"),
    "psychological_thriller":  ("dark_teal",    "thriller.mp3", "Psychological thrillers, your feed"),
    "political_conspiracy":    ("desaturated",  "thriller.mp3", "Conspiracy picks, curated"),
    "survival_disaster":       ("desaturated",  "thriller.mp3", "Survival picks, ranked for you"),
    "time_loop_scifi":         ("cool_blue",    "sci_fi.mp3",   "Mind-bending sci-fi, ranked"),
    "alien_first_contact":     ("cool_blue",    "sci_fi.mp3",   "Sci-fi picks, curated"),
    "prestige_limited":        ("cool_blue",    "thriller.mp3", "Prestige TV picks, curated"),
    "buddy_cop":               ("vibrant",      "upbeat.mp3",   "Buddy cop picks, personalized"),
}

_DEFAULT_STYLE = ("neutral", None, "Your personalized watchlist")

# Web lookbook slugs map to existing mobile niche styles (music/color/hook copy)
# so web captures get the same music bed/caption tone instead of the default.
WEB_SLUG_STYLE_ALIASES: dict[str, str] = {
    "anime_feed": "shonen_action",
    "horror_feed": "a24_horror",
    "romcom_feed": "modern_romcom",
    "scifi_feed": "time_loop_scifi",
    "thriller_feed": "psychological_thriller",
    "mcu": "superhero_blockbuster",
    "mcu_feed": "superhero_blockbuster",
    # New web-native niches (56-99)
    "anime_romance_feed": "ghibli_slice_of_life",
    "anime_slice_of_life_feed": "ghibli_slice_of_life",
    "anime_comedy_feed": "shonen_action",
    "anime_horror_feed": "dark_seinen",
    "anime_mecha_feed": "mecha_space_opera",
    "anime_music_feed": "ghibli_slice_of_life",
    "anime_kids_feed": "kid_fantasy",
    "kdrama_romance_feed": "kdrama_melodrama",
    "kdrama_thriller_feed": "psychological_thriller",
    "cdrama_wuxia_feed": "samurai_wuxia",
    "jdrama_slice_feed": "kdrama_melodrama",
    "bollywood_masala_feed": "musical_biopic",
    "telenovela_drama_feed": "kdrama_melodrama",
    "nordic_noir_feed": "neo_noir",
    "british_crime_feed": "neo_noir",
    "japanese_cinema_feed": "prestige_limited",
    "supernatural_horror_feed": "a24_horror",
    "zombie_survival_feed": "post_apocalyptic",
    "slasher_horror_feed": "giallo_grindhouse",
    "folk_horror_feed": "a24_horror",
    "crime_procedural_feed": "true_crime",
    "courtroom_drama_feed": "legal_drama",
    "heist_thriller_feed": "heist_capers",
    "space_opera_feed": "mecha_space_opera",
    "dystopian_scifi_feed": "post_apocalyptic",
    "superhero_animation_feed": "superhero_blockbuster",
    "urban_fantasy_feed": "epic_fantasy",
    "dark_fantasy_feed": "epic_fantasy",
    "portal_fantasy_feed": "isekai_fantasy",
    "black_romance_feed": "modern_romcom",
    "second_chance_romance_feed": "enemies_to_lovers",
    "workplace_comedy_feed": "absurdist_mockumentary",
    "standup_comedy_feed": "absurdist_mockumentary",
    "sitcom_comfort_feed": "absurdist_mockumentary",
    "family_drama_feed": "prestige_limited",
    "medical_drama_feed": "prestige_limited",
    "teen_drama_feed": "road_trip_coming_of_age",
    "bedtime_kids_feed": "preschool_learning",
    "family_movie_night_feed": "wholesome_animation",
    "science_kids_feed": "preschool_learning",
    "martial_arts_feed": "samurai_wuxia",
    "treasure_adventure_feed": "epic_fantasy",
    "sports_documentary_feed": "sports_underdog",
    "motorsport_feed": "sports_underdog",
}


def resolve_style_slug(slug: str) -> str:
    """Resolve a web lookbook slug to its mobile NICHE_STYLES alias."""
    return WEB_SLUG_STYLE_ALIASES.get(slug, slug)


def get_style(slug: str) -> tuple:
    """Return (color_preset, music_path_or_None, hook_text) for a niche slug."""
    style_slug = resolve_style_slug(slug)
    if style_slug not in NICHE_STYLES:
        log.warning("niche_styler: unknown slug '%s', using default style", slug)
        preset, music_file, hook_text = _DEFAULT_STYLE
    else:
        preset, music_file, hook_text = NICHE_STYLES[style_slug]

    music_path = None
    if music_file:
        candidate = os.path.join(MUSIC_DIR, music_file)
        if os.path.exists(candidate):
            music_path = candidate
        else:
            log.warning("niche_styler: music file not found: %s — continuing without music", candidate)

    return preset, music_path, hook_text


# ─────────────────────────────────────────────────────────────────────────
# Full edit scripts — hook/payoff/CTA copy and timed SFX cues, all positioned
# relative to capture-time markers (see video/choreography/base.py's capture_markers
# and video/capture/mobile/auto_capture.py's markers sidecar) rather than fixed timestamps,
# since actual clip lengths vary run to run. Sparse on purpose: only niches
# with a full storyboard get an entry here — every other niche keeps the plain
# hook+CTA behavior below.
# ─────────────────────────────────────────────────────────────────────────

@dataclass
class ScriptedCue:
    marker_key: str          # source-time marker this cue fires at
    sfx_filename: str        # relative to assets/sfx/ — skipped if missing on disk
    volume: float = 0.85


@dataclass
class NicheScript:
    hook_text: str
    payoff_text: Optional[str] = None
    payoff_marker_key: str = "feed_start"
    payoff_duration: float = 2.5
    # Spoken by the end voiceover (TTS), not burned in as on-screen text — the
    # end card renders logo + tagline only.
    cta_lines: list = field(default_factory=list)
    end_card_duration: float = 3.0
    cues: list = field(default_factory=list)          # list[ScriptedCue]
    chime_filename: Optional[str] = None               # fires at end-card start


NICHE_SCRIPTS: dict[str, NicheScript] = {
    "giallo_grindhouse": NicheScript(
        hook_text="",
        payoff_text="Your personal horror feed. No filler. No algorithms pushing rom-coms.",
        payoff_marker_key="feed_start",
        payoff_duration=2.5,
        cta_lines=["Stop searching. Start streaming.", "Download BingeWise for free."],
        end_card_duration=3.0,
        cues=[
            ScriptedCue(marker_key="feed_start", sfx_filename="beat_drop.mp3", volume=1.0),
        ],
        chime_filename="chime.mp3",
    ),
    "saturday_cartoon": NicheScript(
        hook_text="",
        payoff_text="The Saturday-morning lineup you grew up with, always on.",
        payoff_marker_key="feed_start",
        payoff_duration=2.5,
        cta_lines=["Stop scrolling. Start streaming.", "Download BingeWise for free."],
        end_card_duration=3.0,
        cues=[
            ScriptedCue(marker_key="feed_start", sfx_filename="beat_drop.mp3", volume=1.0),
        ],
        chime_filename="chime.mp3",
    ),
}


# ─────────────────────────────────────────────────────────────────────────
# Voiceover beats (see publish/tts_generator.py — audio generated by the
# watcher and passed in via build_edit_spec's `voiceovers` dict):
#   intro — spoken right as the hook→feed transition plays: "Introducing
#           BingeWise". Lands the reveal that the reel has been selling.
#   end   — spoken over the end card, replacing the old burned-in CTA text
#           (which no longer renders — the end card shows logo + tagline only).
# Both duck the music bed under their span via AudioCue.duck_music.
# ─────────────────────────────────────────────────────────────────────────
INTRO_VOICEOVER_TEXT = "Use BingeWise"
INTRO_VOICEOVER_LEAD = 0.2   # seconds after the transition dip begins
END_VOICEOVER_LEAD   = 0.4   # seconds after the end card starts

END_TAGLINE          = "Your feed, built for you"
NON_SCRIPTED_END_VOICEOVER = "Download BingeWise for free. Link in bio."

# Branding card (logo + store badges) shown over the last stretch of every
# niche's video, scripted or not — see _build_end_card().
END_CARD_DURATION = 3.0

# Shown over the "generic bad feed" mockup clip (see video/mockup/capture_hooks.py) to
# spell out the pain point the mockup is illustrating, before the "Introducing
# BingeWise" transition reveals the real feed. Only used when markers has
# "hook_end" — niches captured without the mockup hook clip keep the
# single-overlay behavior below.
PAIN_POINT_TEXT = "Tired of scrolling past stuff you'd never watch?"
# Each niche adapts the on-screen hook line to its own genre, staying in the
# same "Tired of scrolling…" style as the epic_fantasy hookadd clip's base
# pattern. This is the single hook every video shows — no second generated hook.
PAIN_POINT_OVERRIDES = {
    "neon_cyberpunk":          "Tired of scrolling past cyberpunk that never feels neon?",
    "cozy_witchcore":          "Tired of scrolling past witchy picks that never feel cozy?",
    "tactical_military":       "Tired of scrolling past action that never feels tactical?",
    "dark_academia":           "Tired of scrolling past academia that never feels dark?",
    "a24_horror":              "Tired of scrolling past horror that never scares you?",
    "y2k_romcom":              "Tired of scrolling past rom-coms that never feel Y2K?",
    "giallo_grindhouse":       "Tired of scrolling past horror that never scares you?",
    "epic_fantasy":            "Tired of scrolling past fantasy that never feels epic?",
    "neo_noir":                "Tired of scrolling past noir that never feels moody?",
    "heist_capers":            "Tired of scrolling past heists that never feel clever?",
    "kaiju_monster":           "Tired of scrolling past monster movies that never deliver?",
    "mecha_space_opera":       "Tired of scrolling past mecha that never feels colossal?",
    "vampire_romance":         "Tired of scrolling past romance that isn't dark enough?",
    "post_apocalyptic":        "Tired of scrolling past wasteland picks that never hit?",
    "absurdist_mockumentary":  "Tired of scrolling past comedy that isn't actually funny?",
    "wholesome_animation":     "Tired of scrolling past animation that isn't wholesome?",
    "saturday_cartoon":        "Looking for the best animated movies?",
    "preschool_learning":      "Tired of scrolling past kids' shows that don't teach?",
    "kid_fantasy":             "Tired of scrolling past fantasy kids actually love?",
    "stop_motion":             "Tired of scrolling past stop-motion that never charms you?",
    "adult_animation":         "Tired of scrolling past animation that isn't for adults?",
    "animated_musical":        "Tired of scrolling past musicals that don't make you sing?",
    "superhero_blockbuster":   "Tired of scrolling past superhero flicks that all feel the same?",
    "shonen_action":           "Tired of scrolling past anime that never gets your blood up?",
    "ghibli_slice_of_life":    "Tired of scrolling past anime that isn't cozy enough?",
    "isekai_fantasy":          "Tired of scrolling past isekai that never feels fresh?",
    "sports_anime":            "Tired of scrolling past anime that never gets competitive?",
    "dark_seinen":             "Tired of scrolling past anime that isn't dark enough?",
    "enemies_to_lovers":       "Tired of scrolling past romance without real tension?",
    "kdrama_melodrama":        "Tired of scrolling past dramas that never make you cry?",
    "modern_romcom":           "Tired of scrolling past rom-coms that aren't actually funny?",
    "tragic_romance":          "Tired of scrolling past love stories that never break your heart?",
    "regency_romance":         "Tired of scrolling past period romance that feels cheap?",
    "true_crime":              "Tired of scrolling past true crime that never grips you?",
    "legal_drama":             "Tired of scrolling past legal dramas that never feel tense?",
    "sports_underdog":         "Tired of scrolling past underdog stories that never inspire?",
    "road_trip_coming_of_age": "Tired of scrolling past coming-of-age that never resonates?",
    "musical_biopic":          "Tired of scrolling past biopics that never move you?",
    "western_grit":            "Tired of scrolling past westerns that never feel gritty?",
    "samurai_wuxia":           "Tired of scrolling past samurai films that never feel sharp?",
    "spy_espionage":           "Tired of scrolling past spy films that never feel smart?",
    "body_horror":             "Tired of scrolling past horror that never makes you squirm?",
    "found_footage":           "Tired of scrolling past found footage that never scares you?",
    "psychological_thriller":  "Tired of scrolling past thrillers that never mess with your head?",
    "political_conspiracy":    "Tired of scrolling past conspiracies that never feel real?",
    "survival_disaster":       "Tired of scrolling past survival films that never raise the stakes?",
    "time_loop_scifi":         "Tired of scrolling past sci-fi that never bends your mind?",
    "alien_first_contact":     "Tired of scrolling past aliens that never feel alien?",
    "prestige_limited":        "Tired of scrolling past TV that never feels prestige?",
    "buddy_cop":               "Tired of scrolling past buddy-cop films with zero chemistry?",
    # Web lookbook slugs
    "anime_feed":              "Tired of scrolling past anime that never hits?",
    "horror_feed":             "Tired of scrolling past horror that never scares you?",
    "romcom_feed":             "Tired of scrolling past rom-coms that aren't actually funny?",
    "scifi_feed":              "Tired of scrolling past sci-fi that never bends your mind?",
    "thriller_feed":           "Tired of scrolling past thrillers that never grip you?",
}

# Muted-first captions so silent/autoplay viewers still get the story.
MUTED_REVEAL_CAPTION = "Your picks, in two taps."
MUTED_FEED_CAPTION = "Your feed, built from your picks."
MUTED_EXPLORE_CAPTION = "Your trailer feed, built from your picks."
TYPE5_ACTION_CAPTION = "Found it. Saved it."
PAIN_POINT_LEAD = 0.3   # start (output seconds) — right as the mockup clip appears
PAIN_POINT_TAIL = 0.2   # gap before hook_end so the two lines don't overlap
HOOK_CAPTION_LEAD = 0.1 # first-frame text can be read immediately on the hook


def _pain_point_text(slug: str) -> str:
    """Resolve the pain-point line for a niche, falling back to the generic one."""
    return PAIN_POINT_OVERRIDES.get(slug, PAIN_POINT_TEXT)


def _output_duration(segments: list) -> float:
    """Total duration of the produced clip, accounting for per-segment speed ramps."""
    return sum((seg.end - seg.start) / seg.speed for seg in segments)


def _resolve_asset(directory: str, filename: Optional[str], label: str) -> Optional[str]:
    if not filename:
        return None
    path = os.path.join(directory, filename)
    if os.path.exists(path):
        return path
    log.warning("niche_styler: %s not found: %s — skipping", label, path)
    return None


def _wav_duration(path: str) -> float:
    """Duration in seconds of a PCM WAV file (every tts_generator.py output)."""
    try:
        import wave
        with wave.open(path, "rb") as wf:
            return wf.getnframes() / wf.getframerate()
    except Exception as exc:
        log.warning("niche_styler: could not read duration of %s (%s) — defaulting to 3s", path, exc)
        return 3.0


def intro_voiceover_text(slug: str) -> str:
    """The spoken reveal line that accompanies the hook→feed transition."""
    return INTRO_VOICEOVER_TEXT


def end_voiceover_text(slug: str) -> str:
    """The spoken end line (replaces the old burned-in CTA text). Scripted niches
    speak their own cta_lines; everyone else gets a generic install CTA."""
    script = NICHE_SCRIPTS.get(slug)
    if script and script.cta_lines:
        return " ".join(script.cta_lines)
    return NON_SCRIPTED_END_VOICEOVER


def _add_voiceover_cues(audio_cues: list, voiceovers: Optional[dict],
                        intro_start: float, end_start: float,
                        total_duration: Optional[float] = None):
    """Append the intro + end TTS lines as ducked voiceover cues. Each is only
    added if its wav path was supplied (generated by the watcher). The end cue
    is clamped so a long CTA never runs past the end of the reel and gets cut
    off mid-sentence."""
    if not voiceovers:
        return
    for key, start in (("intro", intro_start), ("end", end_start)):
        path = voiceovers.get(key)
        if not path or not os.path.exists(path):
            log.warning("niche_styler: %s voiceover missing (%r) — skipping", key, path)
            continue
        dur = _wav_duration(path)
        if key == "end" and total_duration is not None:
            start = min(start, max(total_duration - dur - 0.25, 0.0))
        audio_cues.append(AudioCue(
            path=path,
            start=start,
            volume=1.0,
            duck_music=True,
            duck_amount=0.5,
            duration=dur,
        ))


def _build_end_card(start: float, duration: float, tagline: Optional[str] = END_TAGLINE) -> EndCard:
    """Branding card with the app logo + store badges — shared by every niche,
    scripted or not, so a plain feed capture still closes on a real CTA. Only
    the logo + tagline + badges render; the spoken CTA is a TTS voiceover cue,
    not an on-screen text overlay."""
    logo_path = _resolve_asset(BRANDING_DIR, "logo.png", "logo")
    badge_paths = [
        p for p in (
            _resolve_asset(BADGES_DIR, "app_store.png", "App Store badge"),
            _resolve_asset(BADGES_DIR, "google_play.png", "Google Play badge"),
        ) if p
    ]
    return EndCard(logo_path=logo_path, badge_paths=badge_paths, start=start, duration=duration, darken=0.5, tagline=tagline)


def _build_scripted_edit_spec(
    script: NicheScript, slug: str, segments: list, markers: dict,
    color_preset: str, music_path: Optional[str], total_duration: float,
    feed_start_output: Optional[float], voiceovers: Optional[dict],
    payoff_text_override: Optional[str] = None,
) -> EditSpec:
    """Build the full edit for a niche with a NICHE_SCRIPTS entry, using
    source-time markers (converted to output-time via source_to_output_time)
    to position the cues/payoff overlay against the actual capture."""

    def at(marker_key: str) -> Optional[float]:
        if marker_key not in markers:
            log.warning("niche_styler: marker '%s' missing — skipping dependent effect", marker_key)
            return None
        return source_to_output_time(segments, markers[marker_key])

    overlays = []
    if script.hook_text:
        overlays.append(TextOverlay(
            text=script.hook_text, x="(w-text_w)/2", y="h*0.85",
            start=0.5,
            duration=max((at("hook_end") or 3.5) - 0.5, 1.0),
            fontsize=52, fontcolor="white", box=True, boxcolor="black@0.5",
        ))
    else:
        # No POV hook for this niche — lead with the pain-point line over the
        # mockup "generic bad feed" clip, mirroring the plain path below.
        hook_end_output = at("hook_end")
        if hook_end_output and hook_end_output > PAIN_POINT_LEAD + 1.0:
            overlays.append(TextOverlay(
                text=_pain_point_text(slug), x="(w-text_w)/2", y="h*0.85",
                start=PAIN_POINT_LEAD,
                duration=hook_end_output - PAIN_POINT_LEAD - PAIN_POINT_TAIL,
                fontsize=46, fontcolor="white", box=True, boxcolor="black@0.5",
            ))

    # Payoff overlay — shown right as the feed reveals (feed_start marker),
    # the same beat the intro voiceover + transition dip land on.
    payoff_text = payoff_text_override or script.payoff_text
    if payoff_text and feed_start_output is not None:
        overlays.append(TextOverlay(
            text=payoff_text, x="(w-text_w)/2", y="h*0.85",
            start=feed_start_output + 0.3, duration=script.payoff_duration,
            fontsize=46, fontcolor="white", box=True, boxcolor="black@0.5",
        ))

    end_card_start = max(total_duration - script.end_card_duration, 0.0)

    audio_cues = []
    for cue in script.cues:
        cue_start = at(cue.marker_key)
        sfx_path = _resolve_asset(SFX_DIR, cue.sfx_filename, "SFX cue")
        if cue_start is not None and sfx_path:
            audio_cues.append(AudioCue(path=sfx_path, start=cue_start, volume=cue.volume))

    chime_path = _resolve_asset(SFX_DIR, script.chime_filename, "end-card chime")
    if chime_path:
        audio_cues.append(AudioCue(path=chime_path, start=end_card_start, volume=0.9))

    # Spoken CTA replaces the old cta_lines text overlays — logo + tagline only
    # render on the end card now.
    intro_start = (feed_start_output if feed_start_output is not None else 0.0) + INTRO_VOICEOVER_LEAD
    _add_voiceover_cues(audio_cues, voiceovers, intro_start, end_card_start + END_VOICEOVER_LEAD, total_duration)

    end_card = _build_end_card(end_card_start, script.end_card_duration)

    return EditSpec(
        segments=segments,
        overlays=overlays,
        music_path=music_path,
        music_volume=0.22,
        color_preset=color_preset,
        audio_cues=audio_cues,
        transition_start=feed_start_output,
        end_card=end_card,
    )


def _apply_story_cards(spec: EditSpec, total_duration: float, story_cards: Optional[dict],
                       *, intro_duration: float = 2.5,
                       include_cta: bool = True,
                       cta_duration: float = 3.0) -> EditSpec:
    """Phase 3: burn Marketing Studio story-card PNGs into the video — cover
    card as an intro, CTA card replacing the branding end card (the card
    is already branded; keeping the logo/badge end card underneath would
    double-brand the close). Missing/empty mapping = spec unchanged.

    Format B passes `include_cta=False` so the CTA card cannot cover the
    refreshed-list/hero-detail payoff, and `intro_duration=hook_end` so the
    intro card only replaces the hook slot instead of eating into the next cut.
    """
    if not story_cards:
        return spec
    intro = story_cards.get("intro")
    if intro:
        spec.image_overlays.append(ImageOverlay(
            path=intro, start=0.0, duration=max(0.5, float(intro_duration)),
            role="intro"))
    cta = story_cards.get("cta")
    if include_cta and cta and total_duration > 0:
        duration = min(float(cta_duration), total_duration)
        spec.image_overlays.append(ImageOverlay(
            path=cta, start=max(total_duration - duration, 0.0), duration=duration, role="cta"))
        spec.end_card = None
    return spec


def apply_story_cards(spec: EditSpec, total_duration: float, story_cards: Optional[dict],
                      *, intro_duration: float = 2.5, include_cta: bool = True,
                      cta_duration: float = 3.0) -> EditSpec:
    """Public seam so non-styler specs (e.g. Format B) can use the same cover
    intro / CTA story-card overlays as the standard reel path."""
    return _apply_story_cards(
        spec, total_duration, story_cards,
        intro_duration=intro_duration, include_cta=include_cta,
        cta_duration=cta_duration)


def _compose_type_timeline(segments: list, markers: Optional[dict],
                           capture_type: str, variant: Optional[str] = None) -> list:
    """Marker-driven timeline for reaction_reveal / silent_reveal.

    `react_to_reveal` (default; research-backed):
      hook → up to 2 Vibe like taps → actual personalized surface:
        • reaction_reveal (Type 1): poster feed scrolling
        • silent_reveal (Type 3): Explore trailer feed (clean settled cuts)
      Skips the onboarding "Recommended For You" preview card (it repeats
      the feed's first batch) and keeps the payoff early (~3s).
    `full` (control):
      hook → welcome mood pick → Vibe reactions → Recommended reveal → feed
      excerpt → optional explore.

    Uses source-time markers from the sidecar; falls back to the original
    timeline when onboarding markers are absent (manual/old/mobile captures).
    Legacy type1/type3 inputs are normalized to reaction_reveal/silent_reveal.
    """
    capture_type = normalize_capture_type(capture_type, "reaction_reveal")
    if not markers or capture_type not in ("reaction_reveal", "silent_reveal"):
        return segments
    if not any(k in markers for k in (
            "recommended_reveal", "recommended_start", "welcome_end",
            "welcome_moods_picked", "vibe_like_1")):
        return segments

    resolved_variant = (variant or REACTION_REVEAL_EDIT_VARIANT or "react_to_reveal").lower()
    if capture_type == "silent_reveal" and variant is None:
        resolved_variant = REACTION_REVEAL_EDIT_VARIANT or "react_to_reveal"

    def num(key: str) -> Optional[float]:
        val = (markers or {}).get(key)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return None
        return float(val)

    def add_window(start: Optional[float], end: Optional[float]):
        if start is None or end is None:
            return
        start = max(0.0, float(start))
        end = float(end)
        if end - start >= 0.25:
            windows.append((start, end))

    def _window_total(ws):
        return sum(max(0.0, b - a) for a, b in ws)

    like_markers = sorted(
        ((int(m.group(1)), float(v)) for k, v in (markers or {}).items()
         for m in [re.match(r"^vibe_like_(\d+)$", k)] if m and not isinstance(v, bool)
         and isinstance(v, (int, float))),
        key=lambda item: item[0])

    reveal = num("recommended_reveal") or num("recommended_start") or num("feed_start")
    hold_end = num("recommended_hold_end")
    feed_start = num("actual_feed_start")
    if feed_start is None:
        candidate = num("feed_start")
        if candidate is not None and (reveal is None or candidate > reveal + 1.0):
            feed_start = candidate

    windows: list = []
    hook_end = num("hook_end")

    def _add_hook(cap: float = 1.5):
        if hook_end and hook_end > 0.25:
            add_window(0.0, min(hook_end, cap))

    def _add_vibe_likes(width_before: float, width_after: float):
        if like_markers:
            picked = []
            for _idx, t in like_markers:
                if all(abs(t - prev) > 1.0 for prev in picked):
                    picked.append(t)
                if len(picked) >= 2:
                    break
            for _idx, t in like_markers:
                if len(picked) >= 2:
                    break
                if t not in picked:
                    picked.append(t)
            for t in picked:
                add_window(t - width_before, t + width_after)
            return True
        vibe_start, vibe_end = num("vibe_start"), num("vibe_end")
        if vibe_end is not None:
            add_window(max(vibe_start or 0.0, vibe_end - 2.0), vibe_end)
            return True
        if vibe_start is not None:
            add_window(vibe_start, vibe_start + 2.0)
            return True
        return False

    def _add_reveal(max_hold: float = 3.2):
        if reveal is None:
            return
        reveal_end = hold_end if (hold_end is not None and hold_end > reveal) else reveal + 3.0
        reveal_end = min(reveal_end, reveal + max_hold)
        add_window(reveal - 0.2, reveal_end)

    def _add_feed(duration: float = 5.4):
        if feed_start is None:
            return
        feed_end = num("feed_end")
        clip_end = feed_start + duration
        if feed_end is not None:
            clip_end = min(clip_end, feed_end)
        add_window(feed_start, clip_end)

    def _add_explore_compact() -> bool:
        """Explore-only payoff for the silent compact cut.

        Capture waits for each trailer to actually play before/after the
        scroll, so the timeline joins the settled (non-black) windows:
          trailer 1 playing → scroll start (+ tiny handoff)
          trailer 2 playing → explore_end (CTA overlays its tail).
        Falls back to a continuous explore window for older captures.
        """
        estart, eend = num("explore_start"), num("explore_end")
        if estart is None or eend is None or eend <= estart + 1.0:
            return False
        scroll1 = num("explore_scroll_1")
        card2 = num("explore_card_2")
        if (scroll1 is not None and card2 is not None
                and estart < scroll1 < card2 < eend):
            first_end = min(scroll1 + 0.15, card2 - 0.2)
            add_window(estart, first_end)
            add_window(card2, eend)
            return True
        add_window(estart, min(estart + 8.5, eend))
        return True

    if resolved_variant == "react_to_reveal":
        # Research-backed: hook → 2 fast Vibe reactions → actual app payoff.
        # Skip onboarding form screens and the onboarding preview.
        _add_hook(cap=1.5)
        _add_vibe_likes(0.55, 0.35)
        # Type 1 uses the poster feed; Type 3 (silent) uses the Explore
        # trailer deck. Both keep ~5.5s visible before the 3s story CTA.
        used_explore = False
        if capture_type == "silent_reveal":
            used_explore = _add_explore_compact()
        if not used_explore:
            _add_feed(duration=8.5)
        if not windows or _window_total(windows) < 5.0:
            windows = []
            # Insufficient signals for the lean cut: fall through to full.
        else:
            log.info("niche_styler: composed %s timeline (react_to_reveal): %d window(s)",
                     capture_type, len(windows))
            return _merge_timeline_windows(windows, segments)
    else:
        # Full control: hook → welcome mood pick → Vibe reactions → reveal →
        # feed → optional explore (max ~16s pre-end-card).
        _add_hook(cap=2.5)

        welcome_end = num("welcome_end")
        if welcome_end is not None:
            add_window(welcome_end - 1.3, welcome_end)
        else:
            welcome_start = num("welcome_start")
            if welcome_start is not None:
                add_window(welcome_start, welcome_start + 1.5)

        _add_vibe_likes(0.75, 0.75)
        _add_reveal(max_hold=3.2)
        _add_feed(duration=5.4)

        explore_start = num("explore_start")
        if explore_start is not None:
            remaining = 16.0 - _window_total(windows)
            if remaining >= 1.0:
                explore_end = num("explore_end")
                clip_end = explore_start + min(2.0, remaining)
                if explore_end is not None:
                    clip_end = min(clip_end, explore_end)
                add_window(explore_start, clip_end)

    if not windows:
        return segments
    return _merge_timeline_windows(windows, segments)


def _merge_timeline_windows(windows: list, fallback_segments: list) -> list:
    """Sort/clip windows into ordered non-overlapping source segments."""
    merged: list = []
    for start, end in sorted(windows):
        if merged and start < merged[-1][1]:
            start = merged[-1][1]
        if end - start >= 0.25:
            merged.append((start, end))
    total = sum(b - a for a, b in merged)
    if total < 5.0:
        return fallback_segments
    composed = [Segment(round(a, 3), round(b, 3), 1.0, source=0) for a, b in merged]
    log.info("niche_styler: composed timeline: %d window(s), output≈%.2fs",
             len(composed), _output_duration(composed))
    return composed


def _clip_to_window(segments: list, markers: Optional[dict], capture_type: str) -> list:
    """Type-focused trim (processing side): story_card keeps the story-card
    sheet window, shared_watchlist the watchlist segment window, search_save the
    search->save window. Capture itself records the full process; markers
    (source seconds) define the window. Falls back to the unclipped timeline
    when markers are missing. Legacy type2/type4/type5 are normalized."""
    if not markers:
        return segments
    capture_type = normalize_capture_type(capture_type, "reaction_reveal")
    window = None
    if capture_type == "story_card" and "story_start" in markers and "story_end" in markers:
        window = (max(0.0, markers["story_start"] - 0.5), markers["story_end"] + 1.0)
    elif capture_type == "shared_watchlist" and "watchlist_start" in markers and "watchlist_end" in markers:
        window = (max(0.0, markers["watchlist_start"] - 0.5), markers["watchlist_end"] + 1.0)
    elif capture_type == "search_save" and "search_start" in markers and "saved_end" in markers:
        # Shorter tail after saved_end leaves room in the 15s type window for
        # the streaming-availability reveal before the closing CTA.
        window = (max(0.0, markers["search_start"] - 0.5), markers["saved_end"] + 0.9)
    if not window:
        return segments
    w0, w1 = window
    clipped = []
    if capture_type == "search_save" and markers:
        hook_end = markers.get("hook_end")
        if (isinstance(hook_end, (int, float)) and not isinstance(hook_end, bool)
                and hook_end > 0.25):
            clipped.append(Segment(0.0, min(float(hook_end), 2.5), 1.0, source=0))
    for seg in segments:
        a, b = max(seg.start, w0), min(seg.end, w1)
        if b > a:
            # Play clipped action windows at source speed: freeze detection
            # (8x/1.5x) compresses a normal 8-11s search→save interaction
            # below the 5-15s type window and looks like a jump-cut blur.
            clipped.append(Segment(a, b, 1.0, seg.source))
    return clipped or segments


def _strip_voiceovers(spec: EditSpec) -> EditSpec:
    """Type 3 (silent reveal): drop ducked TTS voiceover cues, keep music/SFX."""
    spec.audio_cues = [c for c in spec.audio_cues if not getattr(c, "duck_music", False)]
    return spec



def _search_save_cta_path(slug: str, title: str) -> str:
    """Render/cache the Type 5 (search→save) CTA card: title-led, no watchlist
    labels, with a prominent bingewise.net button + store badges."""
    from video.choreography.story_card_cards import render_search_save_cta_card

    clean = " ".join(str(title or "").split()).strip()
    digest = hashlib.sha1(f"{slug}|{clean}".encode("utf-8")).hexdigest()[:10]
    out_dir = os.path.join(_REPO_ROOT, "marketing_out", "cta", slug or "default")
    out_path = os.path.join(out_dir, f"search_save_{digest}.png")
    if not os.path.exists(out_path):
        os.makedirs(out_dir, exist_ok=True)
        img = render_search_save_cta_card(clean)
        tmp_path = out_path + f".{os.getpid()}.tmp.png"
        img.save(tmp_path, "PNG")
        os.replace(tmp_path, out_path)
    return out_path


def _attach_search_save_cta(spec: EditSpec, slug: str, title: str,
                            total_duration: float, close_duration: float) -> None:
    """Replace the watchlist story-card CTA with a Type 5 title/search CTA."""
    try:
        cta_path = _search_save_cta_path(slug, title)
        dur = min(max(0.5, float(close_duration)), max(0.5, total_duration))
        spec.image_overlays = [
            o for o in (spec.image_overlays or [])
            if getattr(o, "role", None) != "cta"
        ]
        spec.image_overlays.append(ImageOverlay(
            path=cta_path, start=max(total_duration - dur, 0.0),
            duration=dur, role="cta"))
        spec.end_card = None
    except Exception as exc:
        log.warning("search_save CTA card render failed (%s) — keeping end card", exc)


def build_edit_spec(
    slug: str, segments: list, markers: Optional[dict] = None,
    voiceovers: Optional[dict] = None, story_cards: Optional[dict] = None,
    capture_type: Optional[str] = None, variant: Optional[str] = None,
) -> EditSpec:
    """
    Build an EditSpec for a niche slug + pre-computed segment timeline.

    Reel structure (no onboarding footage anymore):
      1. Mockup "generic bad feed" hook clip, captioned with the niche-adapted
         pain-point line (see PAIN_POINT_OVERRIDES), then
      2. a dip-to-black transition + "Introducing BingeWise" voiceover (see
         publish/tts_generator.py) revealing, then
      3. the home/explore feed captures, closing on
      4. an end card (logo + tagline + store badges) with the CTA spoken as a
         TTS voiceover rather than burned-in text.

    markers is the source-time dict from auto_capture.py's <raw>.markers.json
    sidecar. If the slug has a NICHE_SCRIPTS entry AND markers were supplied,
    the full scripted edit is built (exact blueprint copy, which also uses the
    niche pain point). Otherwise this falls back to the plain hook+voiceover
    behavior every other niche uses.

    voiceovers is an optional dict {"intro": wav_path, "end": wav_path} of
    pre-generated TTS lines (created by the watcher); each is added as a ducked
    AudioCue. None (e.g. CLI runs) skips the voiceover entirely.
    """
    color_preset, music_path, _ = get_style(slug)
    # Content-aware music bed: pick from THIS capture's list/trailer/search
    # content + moods/genres instead of the legacy slug->one-track default.
    # get_style remains the fallback when the selector has no library match.
    if markers:
        try:
            from video.edit.music_selector import select_music_for_list
            selection = select_music_for_list(slug, markers=markers)
            if selection and selection.get("path") and os.path.exists(selection["path"]):
                music_path = selection["path"]
                markers["edit_music"] = selection.get("filename")
                markers["edit_music_score"] = selection.get("score")
                markers["edit_music_reasons"] = "; ".join(selection.get("reasons") or [])
                log.info("niche_styler: selected music %s for %s — %s",
                         selection.get("filename"), slug,
                         "; ".join(selection.get("reasons") or []))
        except Exception as exc:
            log.warning("niche_styler: music selection failed (%s) — using niche default", exc)
    resolved_type = normalize_capture_type(
        capture_type or (markers or {}).get("capture_type") or "reaction_reveal",
        "reaction_reveal",
    )
    resolved_variant = (variant or REACTION_REVEAL_EDIT_VARIANT or "react_to_reveal").lower() \
        if resolved_type in ("reaction_reveal", "silent_reveal") else None
    # A per-post hook clip (trailer/TV/phone) replaces the generated story-card
    # cover intro and the generic mockup-hook pain line.
    has_custom_hook = bool(markers and (markers.get("hook_asset") or markers.get("hook_style")))
    # Type 5 uses a short title-led CTA card (never the watchlist story-card
    # CTA) so the streaming availability reveal right before it stays readable.
    close_duration = (1.2 if resolved_type == "search_save" else END_CARD_DURATION)
    search_save_title = ""
    if markers:
        search_save_title = str(
            markers.get("search_query") or markers.get("hero_title")
            or markers.get("added_title") or ""
        ).strip()
    story_cards_for_spec = story_cards
    if resolved_type == "search_save":
        # No watchlist labels (name/count/"Open the full watchlist") on Type 5.
        story_cards_for_spec = {}
    elif has_custom_hook and story_cards:
        story_cards_for_spec = {k: v for k, v in story_cards.items() if k != "intro"}
    segments = _compose_type_timeline(segments, markers, resolved_type,
                                      variant=resolved_variant)
    segments = _clip_to_window(segments, markers, resolved_type)

    total_duration = _output_duration(segments)

    # The reveal beat: the dip-to-black transition + "Introducing BingeWise"
    # voiceover land where the mockup hook ends and the payoff surface begins.
    # Compact Type 1/3 cuts skip the onboarding preview: Type 1 anchors to the
    # poster feed (actual_feed_start), Type 3 to the Explore trailer feed.
    def _marker_in_cut(key: str) -> Optional[float]:
        if not markers:
            return None
        val = markers.get(key)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return None
        source_t = float(val)
        if any(s.start - 0.05 <= source_t <= s.end + 0.05 for s in segments):
            return source_t
        return None

    feed_start_output = None
    explore_only_cut = False
    if markers:
        if resolved_type in ("reaction_reveal", "silent_reveal"):
            preview_marker = None
            for key in ("recommended_reveal", "recommended_start"):
                val = markers.get(key)
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    preview_marker = float(val)
                    break
            preview_in_cut = bool(preview_marker is not None and any(
                s.start - 0.05 <= preview_marker <= s.end + 0.05 for s in segments))
            if not preview_in_cut:
                explore_src = _marker_in_cut("explore_start")
                actual_feed_src = _marker_in_cut("actual_feed_start")
                explore_only_cut = bool(
                    resolved_type == "silent_reveal"
                    and explore_src is not None and actual_feed_src is None)
                anchor_src = explore_src if explore_only_cut else actual_feed_src
                if anchor_src is not None:
                    feed_start_output = source_to_output_time(segments, anchor_src)
        if feed_start_output is None and "feed_start" in markers:
            feed_start_output = source_to_output_time(segments, markers["feed_start"])

    script = NICHE_SCRIPTS.get(slug)
    if script and markers:
        spec = _apply_story_cards(_build_scripted_edit_spec(
            script, slug, segments, markers, color_preset, music_path,
            total_duration, feed_start_output, voiceovers,
            payoff_text_override=(MUTED_EXPLORE_CAPTION if explore_only_cut else None),
        ), total_duration, story_cards_for_spec, cta_duration=close_duration)
        if resolved_type == "search_save":
            _attach_search_save_cta(spec, slug, search_save_title,
                                    total_duration, close_duration)
        spec.edit_variant = resolved_variant
        return _strip_voiceovers(spec) if resolved_type == "silent_reveal" else spec

    # When markers has hook_end (the mockup "generic bad feed" clip was
    # prepended — see video/mockup/capture_hooks.py), lead with the niche-adapted
    # pain-point line over that clip as the single hook. Without markers there's
    # no mockup clip to caption, so show it from the top like before.
    pain_point = _pain_point_text(slug)
    hook_end_output = source_to_output_time(segments, markers["hook_end"]) if markers and "hook_end" in markers else None

    if hook_end_output and hook_end_output > HOOK_CAPTION_LEAD + 0.9:
        pain_overlay = TextOverlay(
            text=pain_point,
            x="(w-text_w)/2",
            y="h*0.85",
            start=HOOK_CAPTION_LEAD,
            duration=hook_end_output - HOOK_CAPTION_LEAD - PAIN_POINT_TAIL,
            fontsize=46,
            fontcolor="white",
            box=True,
            boxcolor="black@0.5",
        )
    else:
        pain_overlay = TextOverlay(
            text=pain_point,
            x="(w-text_w)/2",
            y="h*0.85",
            start=0.1,
            duration=3.0,
            fontsize=46,
            fontcolor="white",
            box=True,
            boxcolor="black@0.5",
        )
    overlays = [] if has_custom_hook else [pain_overlay]

    # Muted-first captions for Type 1/3 (research: silent/autoplay viewers
    # need the story in text; reveal benefit + feed proof).
    if resolved_type in ("reaction_reveal", "silent_reveal") and markers:
        def _marker_output(key: str) -> Optional[float]:
            val = markers.get(key)
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                return None
            t = float(val)
            if not any(s.start - 0.05 <= t <= s.end + 0.05 for s in segments):
                return None
            return source_to_output_time(segments, t)

        reveal_t = _marker_output("recommended_reveal") or _marker_output("recommended_start")
        if reveal_t is not None and reveal_t < total_duration - 1.5:
            overlays.append(TextOverlay(
                text=MUTED_REVEAL_CAPTION,
                x="(w-text_w)/2", y="h*0.82",
                start=reveal_t + 0.2, duration=2.0,
                fontsize=44, fontcolor="white", box=True, boxcolor="black@0.5",
            ))
        feed_t = _marker_output("actual_feed_start")
        if feed_t is not None:
            end_limit = max(0.0, total_duration - END_CARD_DURATION - 0.2)
            start = feed_t + 0.2
            dur = min(1.8, end_limit - start)
            if dur >= 0.7:
                overlays.append(TextOverlay(
                    text=MUTED_FEED_CAPTION,
                    x="(w-text_w)/2", y="h*0.82",
                    start=start, duration=dur,
                    fontsize=44, fontcolor="white", box=True, boxcolor="black@0.5",
                ))
        explore_t = _marker_output("explore_start")
        if explore_t is not None:
            end_limit = max(0.0, total_duration - END_CARD_DURATION - 0.2)
            start = explore_t + 0.2
            dur = min(2.2, end_limit - start)
            if dur >= 0.7:
                overlays.append(TextOverlay(
                    text=MUTED_EXPLORE_CAPTION,
                    x="(w-text_w)/2", y="h*0.82",
                    start=start, duration=dur,
                    fontsize=44, fontcolor="white", box=True, boxcolor="black@0.5",
                ))
    elif resolved_type == "search_save" and markers:
        # Type 5 hook caption over the per-post hook slot (trailer/TV/phone):
        # names the searched title when the capture recorded it.
        try:
            hook_end = float(markers.get("hook_end") or 0.0)
        except (TypeError, ValueError):
            hook_end = 0.0
        if hook_end > 0.4:
            hook_len = min(hook_end, 2.5)
            hook_title = str(markers.get("search_query") or markers.get("hook_query")
                             or markers.get("hero_title") or "").strip()
            if ":" in hook_title:
                hook_title = hook_title.split(":", 1)[0].strip()
            hook_line = (f"Saw the trailer for {hook_title}."
                         if hook_title else "Saw the trailer. Had to find it.")
            overlays.append(TextOverlay(
                text=hook_line, x="(w-text_w)/2", y="h*0.10",
                start=0.15, duration=max(0.5, hook_len - 0.35),
                fontsize=48, fontcolor="white", box=True, boxcolor="black@0.5",
            ))
        # Type 5 single-action payoff: keep a muted-first action caption over
        # the search/detail->save window before the end card.
        end_limit = max(0.0, total_duration - close_duration - 0.1)
        start = max(0.2, end_limit - 2.2)
        dur = end_limit - start
        if dur >= 0.7:
            overlays.append(TextOverlay(
                text=TYPE5_ACTION_CAPTION,
                x="(w-text_w)/2", y="h*0.82",
                start=start, duration=dur,
                fontsize=44, fontcolor="white", box=True, boxcolor="black@0.5",
            ))

    end_card_start = max(total_duration - close_duration, 0.0)
    end_card = _build_end_card(end_card_start, close_duration)

    # The old "Link in bio" CTA text overlay is gone — the end card shows logo +
    # tagline only, and the CTA is spoken by the end voiceover instead.
    audio_cues = []
    intro_start = (feed_start_output if feed_start_output is not None else 0.0) + INTRO_VOICEOVER_LEAD
    _add_voiceover_cues(audio_cues, voiceovers, intro_start, end_card_start + END_VOICEOVER_LEAD, total_duration)

    spec = _apply_story_cards(EditSpec(
        segments=segments,
        overlays=overlays,
        music_path=music_path,
        music_volume=0.22,
        color_preset=color_preset,
        audio_cues=audio_cues,
        transition_start=feed_start_output,
        end_card=end_card,
        edit_variant=resolved_variant,
    ), total_duration, story_cards_for_spec, cta_duration=close_duration)
    if resolved_type == "search_save":
        _attach_search_save_cta(spec, slug, search_save_title,
                                total_duration, close_duration)
    return _strip_voiceovers(spec) if resolved_type == "silent_reveal" else spec
