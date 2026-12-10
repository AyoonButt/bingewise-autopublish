from __future__ import annotations
import os
import logging
from dataclasses import dataclass, field
from typing import Optional

from video.edit.edit_spec import EditSpec, TextOverlay, AudioCue, EndCard, ImageOverlay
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


def get_style(slug: str) -> tuple:
    """Return (color_preset, music_path_or_None, hook_text) for a niche slug."""
    if slug not in NICHE_STYLES:
        log.warning("niche_styler: unknown slug '%s', using default style", slug)
        preset, music_file, hook_text = _DEFAULT_STYLE
    else:
        preset, music_file, hook_text = NICHE_STYLES[slug]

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
}
PAIN_POINT_LEAD = 0.3   # start (output seconds) — right as the mockup clip appears
PAIN_POINT_TAIL = 0.2   # gap before hook_end so the two lines don't overlap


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
    if script.payoff_text and feed_start_output is not None:
        overlays.append(TextOverlay(
            text=script.payoff_text, x="(w-text_w)/2", y="h*0.85",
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


def _apply_story_cards(spec: EditSpec, total_duration: float, story_cards: Optional[dict]) -> EditSpec:
    """Phase 3: burn Marketing Studio story-card PNGs into the video — cover
    card as a 2.5s intro, CTA card replacing the branding end card (the card
    is already branded; keeping the logo/badge end card underneath would
    double-brand the close). Missing/empty mapping = spec unchanged."""
    if not story_cards:
        return spec
    intro = story_cards.get("intro")
    if intro:
        spec.image_overlays.append(ImageOverlay(path=intro, start=0.0, duration=2.5, role="intro"))
    cta = story_cards.get("cta")
    if cta and total_duration > 0:
        duration = min(3.0, total_duration)
        spec.image_overlays.append(ImageOverlay(
            path=cta, start=max(total_duration - duration, 0.0), duration=duration, role="cta"))
        spec.end_card = None
    return spec


def build_edit_spec(
    slug: str, segments: list, markers: Optional[dict] = None,
    voiceovers: Optional[dict] = None, story_cards: Optional[dict] = None,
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

    total_duration = _output_duration(segments)

    # The reveal beat: the dip-to-black transition + "Introducing BingeWise"
    # voiceover land where the mockup hook ends and the home feed begins.
    feed_start_output = None
    if markers and "feed_start" in markers:
        feed_start_output = source_to_output_time(segments, markers["feed_start"])

    script = NICHE_SCRIPTS.get(slug)
    if script and markers:
        return _apply_story_cards(_build_scripted_edit_spec(
            script, slug, segments, markers, color_preset, music_path,
            total_duration, feed_start_output, voiceovers,
        ), total_duration, story_cards)

    # When markers has hook_end (the mockup "generic bad feed" clip was
    # prepended — see video/mockup/capture_hooks.py), lead with the niche-adapted
    # pain-point line over that clip as the single hook. Without markers there's
    # no mockup clip to caption, so show it from the top like before.
    pain_point = _pain_point_text(slug)
    hook_end_output = source_to_output_time(segments, markers["hook_end"]) if markers and "hook_end" in markers else None

    if hook_end_output and hook_end_output > PAIN_POINT_LEAD + 1.0:
        pain_overlay = TextOverlay(
            text=pain_point,
            x="(w-text_w)/2",
            y="h*0.85",
            start=PAIN_POINT_LEAD,
            duration=hook_end_output - PAIN_POINT_LEAD - PAIN_POINT_TAIL,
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
            start=0.5,
            duration=3.0,
            fontsize=46,
            fontcolor="white",
            box=True,
            boxcolor="black@0.5",
        )
    overlays = [pain_overlay]

    end_card_start = max(total_duration - END_CARD_DURATION, 0.0)
    end_card = _build_end_card(end_card_start, END_CARD_DURATION)

    # The old "Link in bio" CTA text overlay is gone — the end card shows logo +
    # tagline only, and the CTA is spoken by the end voiceover instead.
    audio_cues = []
    intro_start = (feed_start_output if feed_start_output is not None else 0.0) + INTRO_VOICEOVER_LEAD
    _add_voiceover_cues(audio_cues, voiceovers, intro_start, end_card_start + END_VOICEOVER_LEAD, total_duration)

    return _apply_story_cards(EditSpec(
        segments=segments,
        overlays=overlays,
        music_path=music_path,
        music_volume=0.22,
        color_preset=color_preset,
        audio_cues=audio_cues,
        transition_start=feed_start_output,
        end_card=end_card,
    ), total_duration, story_cards)
