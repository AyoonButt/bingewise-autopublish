"""
caption_generator.py — generate a TikTok/Reels caption + on-screen hook.

Provider chain (CAPTION_PROVIDER):
  auto (default) -> Gemini if GEMINI_API_KEY -> OpenAI-compatible LLM if
                    configured (LLM_API_KEY / local LLM_BASE_URL) -> local template
  gemini         -> Gemini -> local template
  openai         -> OpenAI-compatible LLM -> local template
  template       -> deterministic local captions/hooks only (no network)

Uses niche-specific tone, hook type, hashtags, and few-shot examples so the
output sounds like a fan, not a streaming service marketer.

Usage:
    caption_generator.generate("shonen_action")
    caption_generator.generate_hook("shonen_action")
    python publish/caption_generator.py shonen_action --provider template
"""

from __future__ import annotations

import os
import sys
import re
import json
import hashlib
import logging
import urllib.request
import urllib.error
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from config import (
    CAPTION_PROVIDER,
    GEMINI_API_KEY,
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
    LLM_TIMEOUT_SECONDS,
)

log = logging.getLogger(__name__)
# "-latest" alias rather than a pinned version - gemini-1.5-flash was retired by Google
# and broke this silently (every hook/caption fell back to a generic default with no
# visible failure besides the log line). The alias tracks whatever the current flash
# model is, so this doesn't quietly break again the next time a version is sunset.
_MODEL = "gemini-flash-latest"

# ---------------------------------------------------------------------------
# Per-cluster caption style config
# Each entry: tone, hook_type, hashtags (3 fixed), examples (2 good), avoid_example
# ---------------------------------------------------------------------------

CAPTION_STYLES: dict[str, dict] = {
    "anime_action": {
        "tone": (
            "High-energy, hyperbolic, community insider. "
            "Sound like a fan who is obsessed, not a streaming service."
        ),
        "hook_type": "POV hook or social proof via a known title name",
        "hashtags": ["#anime", "#animetiktok", "#animerecommendation"],
        "examples": [
            (
                "POV: your anime feed finally knows the difference between "
                "Naruto and Demon Slayer energy \U0001f440\n"
                "Built around shonen, not “popular anime.”\n"
                "Comment your current hyperfixation \U0001f447\n\n"
                "#anime #shonen #animerecommendation #animetiktok #demonslayer"
            ),
            (
                "This app gave me a sports anime feed and I’ve cried "
                "6 times this week so that tracks ⚡\n"
                "Stop scrolling random recommendations.\n"
                "Link in bio to build yours \U0001f447\n\n"
                "#sportsanime #haikyuu #anime #animefyp #animerecommendation"
            ),
        ],
        "avoid_example": (
            "Level up your anime game! BingeWise gives you personalized "
            "anime recommendations. Download now! #anime #streaming"
        ),
    },

    "anime_atmospheric": {
        "tone": (
            "Aesthetic and emotionally specific. Cozy or deeply unsettling "
            "depending on the niche — never generic."
        ),
        "hook_type": "Audience qualification or atmospheric description",
        "hashtags": ["#anime", "#animefyp", "#animerecommendation"],
        "examples": [
            (
                "If you’ve ever paused a Ghibli film just to look at "
                "the background art, BingeWise built a feed for you \U0001f33f\n"
                "Link in bio \U0001f48c\n\n"
                "#ghibli #studioghibli #cozyanime #animefyp #animerecommendation"
            ),
            (
                "Dark anime that makes you stare at the ceiling afterward "
                "— your feed, curated \U0001f5a4\n"
                "Not filtered for comfort.\n"
                "Drop your most disturbing watch below \U0001f447\n\n"
                "#seinen #darkanime #psychologicalanime #anime #animerecommendation"
            ),
        ],
        "avoid_example": (
            "Discover amazing anime with BingeWise! Personalized "
            "recommendations just for you. Download today! #anime"
        ),
    },

    "horror_elevated": {
        "tone": (
            "Cerebral and quietly unsettling. For people who consider "
            "A24 films character studies, not just scary movies."
        ),
        "hook_type": "Audience qualification — call out your exact viewer and exclude casuals",
        "hashtags": ["#horrortok", "#elevatedhorror", "#horrormovies"],
        "examples": [
            (
                "This is for people who think Hereditary was a character "
                "study, not a horror movie \U0001f441\n"
                "BingeWise filters out jump-scare slop.\n"
                "Tag someone who’d watch Midsommar in daylight\n\n"
                "#a24 #elevatedhorror #horrortok #a24horror #horrorfilm"
            ),
            (
                "For when you need to feel existentially disturbed, "
                "not just scared \U0001f56f\n"
                "Your elevated horror feed, curated.\n"
                "Comment your favorite ending that broke you\n\n"
                "#horrortok #elevatedhorror #horrorfilm #a24 #horrorcommunity"
            ),
        ],
        "avoid_example": (
            "Find the scariest horror movies with BingeWise! "
            "Personalized horror recommendations. Download now! #horror"
        ),
    },

    "horror_cult": {
        "tone": (
            "Dry, self-aware, mildly campy. Giallo and found-footage fans "
            "have strong taste and don’t trust mainstream picks."
        ),
        "hook_type": "Contrarian take or strong community identity statement",
        "hashtags": ["#horrortok", "#horrorcommunity", "#horrorfilm"],
        "examples": [
            (
                "Your found footage feed looks like a fever dream "
                "and that’s exactly the point \U0001f4fc\n"
                "BingeWise knows the difference between Blair Witch "
                "and shaky cam filler.\n"
                "Drop your go-to below \U0001f447\n\n"
                "#foundfootage #horrortok #horrorfilm #horrorcommunity #scaryfilm"
            ),
            (
                "Italian horror from 1977 you’ve never heard of > "
                "everything on trending right now, sorry not sorry \U0001f3ac\n"
                "Link in bio for the rabbit hole\n\n"
                "#giallo #culthorror #horrortok #vintagehorror #horrorfyp"
            ),
        ],
        "avoid_example": (
            "Explore cult horror films with BingeWise! Get personalized "
            "recommendations today. Download now! #horror #cult"
        ),
    },

    "romance_period": {
        "tone": (
            "Emotionally specific and trope-aware. BookTok language — "
            "use trope names as hooks. Never clinical or generic."
        ),
        "hook_type": "Trope identity or emotionally specific detail (the hand-flex scene, the slow burn payoff)",
        "hashtags": ["#slowburn", "#periodromance", "#booktok"],
        "examples": [
            (
                "If you’ve rewatched the hand-flex scene from "
                "Pride & Prejudice more than once, this feed was built "
                "for you \U0001f48c\n"
                "BingeWise actually learns what slow burn means.\n"
                "Link in bio\n\n"
                "#regencyromance #slowburn #bridgerton #periodromance #booktok"
            ),
            (
                "A hand almost touching another hand is the entire love scene "
                "and I will not hear otherwise \U0001f56f\n"
                "Your period romance feed, finally curated right.\n"
                "Tag your slow burn partner \U0001f447\n\n"
                "#historicalromance #slowburn #romantasy #booktok #periodromance"
            ),
        ],
        "avoid_example": (
            "Find the best romance movies with BingeWise! Personalized "
            "recommendations for romance fans. Download now! #romance"
        ),
    },

    "romance_modern": {
        "tone": (
            "Playful, banter-forward, self-aware about tropes. "
            "K-drama and rom-com fans are trope-literate — lean into it."
        ),
        "hook_type": "Relatable pain point or trope name as community signal",
        "hashtags": ["#romancetok", "#slowburn", "#romcom"],
        "examples": [
            (
                "Nobody told me the enemies-to-lovers trope had this many "
                "subgenres but BingeWise figured it out \U0001f62d\n"
                "Your feed if you’ve ever rage-watched a rom-com\n"
                "Link in bio \U0001f48c\n\n"
                "#enemiestolover #romcom #romanticfilm #romancetok #slowburn"
            ),
            (
                "K-dramas that hit different because the chemistry is "
                "actually built — not just declared \U0001f4ab\n"
                "BingeWise found the ones worth losing sleep over.\n"
                "Drop your comfort show below \U0001f447\n\n"
                "#kdrama #kdramamoment #koreandrama #kdramatiktok #romancerecommendation"
            ),
        ],
        "avoid_example": (
            "Discover amazing romance with BingeWise! Personalized picks "
            "for rom-com fans. Download today! #romance #romcom"
        ),
    },

    "thriller_crime": {
        "tone": (
            "Dry, ominous, understated. Cold case investigator register — "
            "not sensational, never hype."
        ),
        "hook_type": "Community identity statement or rhetorical question with an obvious answer",
        "hashtags": ["#crimetok", "#thriller", "#crimemovie"],
        "examples": [
            (
                "For people who read case files recreationally and consider "
                "it a personality trait \U0001f50d\n"
                "Your true crime feed, curated to go deeper than Netflix trending.\n"
                "Drop your favorite cold case show below \U0001f447\n\n"
                "#truecrime #crimetok #truecrimetiktok #docuseries #truecrimecommunity"
            ),
            (
                "This feed operates like a detective board — "
                "nothing gets in without a reason \U0001f9e9\n"
                "BingeWise doesn’t mix your noir with procedural filler.\n"
                "Comment your most rewatched heist film\n\n"
                "#neonoir #heist #thriller #thrillerfilm #crimemovie"
            ),
        ],
        "avoid_example": (
            "Explore the best crime movies with BingeWise! Get personalized "
            "thriller recommendations. Download now! #thriller #crime"
        ),
    },

    "sci_fi_fantasy": {
        "tone": (
            "Cinematic and detail-obsessed. These fans notice world-building "
            "and resent lazy genre entries."
        ),
        "hook_type": "Specificity signal — reference a detail only true fans notice",
        "hashtags": ["#scifi", "#fantasy", "#scifimovie"],
        "examples": [
            (
                "Built for people who’ve rewatched Blade Runner 2049 "
                "three times just for the details \U0001f306\n"
                "Your sci-fi feed, no algorithm required.\n"
                "Link in bio \U0001f447\n\n"
                "#scifi #cyberpunk #sciencefiction #bladerunner #scifimovie"
            ),
            (
                "This is the epic fantasy feed for people who actually "
                "read the lore \U0001f409\n"
                "BingeWise built it around titles that earn their runtime.\n"
                "Tag your watch party \U0001f447\n\n"
                "#epicfantasy #fantasy #fantasyfilm #fantasymovie #fantasyrecommendation"
            ),
        ],
        "avoid_example": (
            "Discover amazing sci-fi and fantasy with BingeWise! "
            "Get personalized recommendations. Download now! #scifi #fantasy"
        ),
    },

    "kids_family": {
        "tone": (
            "Warm, reassuring, addressed to the parent making the download "
            "decision — not the child. Problem-solution around guilt-free screen time."
        ),
        "hook_type": "Before/after contrast or relatable parenting pain point",
        "hashtags": ["#familymovies", "#kidsMovies", "#animation"],
        "examples": [
            (
                "Screen time they’ll ask to rewatch vs screen time "
                "that just eats minutes — BingeWise knows the difference \U0001f31f\n"
                "Built for everyone in the room.\n"
                "Comment what your kid would pick if they could choose anything \U0001f447\n\n"
                "#familymovies #kidsMovies #animation #bluey #familytime"
            ),
            (
                "Finally a recommendation feed that doesn’t sneak "
                "sketchy content next to Bluey \U0001f605\n"
                "BingeWise keeps it actually wholesome.\n"
                'Save this for the next "what should we watch" moment \U0001f4be\n\n'
                "#kidsMovies #familymovies #animation #watchingwithkids #parentingwin"
            ),
        ],
        "avoid_example": (
            "Find the best kids content with BingeWise! Personalized "
            "recommendations for the whole family. Download now! #kids #family"
        ),
    },

    "action_adventure": {
        "tone": (
            "Intense and earned. These fans respect craft — "
            "choreography, stakes, runtime. Never hype for hype’s sake."
        ),
        "hook_type": "Specificity signal — name what the genre does well that casuals miss",
        "hashtags": ["#actionmovie", "#actionfilm", "#filmrecommendation"],
        "examples": [
            (
                "The kind of samurai film where every fight scene has "
                "actual stakes — your feed \U0001f5e1️\n"
                "BingeWise built it around wuxia and martial arts "
                "that earn their runtime.\n"
                "Drop your most rewatched fight scene below \U0001f447\n\n"
                "#samurai #wuxia #martialarts #actionfilm #actionmovie"
            ),
            (
                "Western films where the silence does more than the shooting "
                "— curated \U0001f920\n"
                "This feed knows the genre, not just the aesthetic.\n"
                "Comment your go-to classic\n\n"
                "#western #westernfilm #classicfilm #cowboy #actionmovie"
            ),
        ],
        "avoid_example": (
            "Get amazing action recommendations with BingeWise! Personalized "
            "picks for action fans. Download now! #action #adventure"
        ),
    },

    "drama_comedy": {
        "tone": (
            "Relatable, slice-of-life, often self-deprecating. "
            "Specificity of niche identity is the differentiator here."
        ),
        "hook_type": "Audience identity statement or relatable self-awareness about the niche",
        "hashtags": ["#drama", "#filmrecommendation", "#movierecommendation"],
        "examples": [
            (
                "Dark academia feed for people who romanticize studying "
                "at 1am with candles lit \U0001f56f\n"
                "BingeWise found everything that matches the aesthetic.\n"
                "Save for your next moody night \U0001f5a4\n\n"
                "#darkacademia #booktok #moodymovies #drama #filmrecommendation"
            ),
            (
                "For people who thought they’d seen everything in "
                "the mockumentary genre — this feed found more \U0001f602\n"
                "Link in bio \U0001f447\n\n"
                "#mockumentary #comedy #comedyfilm #filmrecommendation #funnyfilm"
            ),
        ],
        "avoid_example": (
            "Discover amazing dramas with BingeWise! Get personalized "
            "recommendations. Download now! #drama #comedy"
        ),
    },
}

# ---------------------------------------------------------------------------
# Slug → style mapping (all 50 niches)
# ---------------------------------------------------------------------------

SLUG_TO_STYLE: dict[str, str] = {
    # Anime
    "shonen_action":           "anime_action",
    "sports_anime":            "anime_action",
    "mecha_space_opera":       "anime_action",
    "isekai_fantasy":          "anime_atmospheric",
    "dark_seinen":             "anime_atmospheric",
    "ghibli_slice_of_life":    "anime_atmospheric",
    # Horror
    "a24_horror":              "horror_elevated",
    "psychological_thriller":  "horror_elevated",
    "body_horror":             "horror_elevated",
    "giallo_grindhouse":       "horror_cult",
    "found_footage":           "horror_cult",
    # Romance — period/literary
    "regency_romance":         "romance_period",
    "tragic_romance":          "romance_period",
    "vampire_romance":         "romance_period",
    # Romance — modern
    "enemies_to_lovers":       "romance_modern",
    "kdrama_melodrama":        "romance_modern",
    "modern_romcom":           "romance_modern",
    "y2k_romcom":              "romance_modern",
    # Thriller / crime
    "neo_noir":                "thriller_crime",
    "heist_capers":            "thriller_crime",
    "legal_drama":             "thriller_crime",
    "political_conspiracy":    "thriller_crime",
    "spy_espionage":           "thriller_crime",
    "true_crime":              "thriller_crime",
    # Sci-fi / fantasy
    "neon_cyberpunk":          "sci_fi_fantasy",
    "post_apocalyptic":        "sci_fi_fantasy",
    "alien_first_contact":     "sci_fi_fantasy",
    "time_loop_scifi":         "sci_fi_fantasy",
    "kaiju_monster":           "sci_fi_fantasy",
    "epic_fantasy":            "sci_fi_fantasy",
    # Kids / family
    "wholesome_animation":     "kids_family",
    "saturday_cartoon":        "kids_family",
    "preschool_learning":      "kids_family",
    "kid_fantasy":             "kids_family",
    "animated_musical":        "kids_family",
    "stop_motion":             "kids_family",
    # Action / adventure
    "tactical_military":       "action_adventure",
    "samurai_wuxia":           "action_adventure",
    "western_grit":            "action_adventure",
    "superhero_blockbuster":   "action_adventure",
    "buddy_cop":               "action_adventure",
    "survival_disaster":       "action_adventure",
    # Drama / comedy / other
    "dark_academia":           "drama_comedy",
    "cozy_witchcore":          "drama_comedy",
    "road_trip_coming_of_age": "drama_comedy",
    "sports_underdog":         "drama_comedy",
    "prestige_limited":        "drama_comedy",
    "absurdist_mockumentary":  "drama_comedy",
    "musical_biopic":          "drama_comedy",
    "adult_animation":         "drama_comedy",
    # Web lookbook slugs (bingewise-web onboarding v2 niches)
    "anime_feed":              "anime_action",
    "horror_feed":             "horror_elevated",
    "romcom_feed":             "romance_modern",
    "scifi_feed":              "sci_fi_fantasy",
    "thriller_feed":           "thriller_crime",
    # New web-native lookbook niches (adapted from legacy/curated)
    "anime_romance_feed": "anime_atmospheric",
    "anime_slice_of_life_feed": "anime_atmospheric",
    "anime_comedy_feed": "anime_action",
    "anime_horror_feed": "anime_atmospheric",
    "anime_mecha_feed": "anime_action",
    "anime_music_feed": "anime_atmospheric",
    "anime_kids_feed": "kids_family",
    "kdrama_romance_feed": "romance_modern",
    "kdrama_thriller_feed": "horror_elevated",
    "cdrama_wuxia_feed": "action_adventure",
    "jdrama_slice_feed": "romance_modern",
    "bollywood_masala_feed": "drama_comedy",
    "telenovela_drama_feed": "romance_modern",
    "nordic_noir_feed": "thriller_crime",
    "british_crime_feed": "thriller_crime",
    "japanese_cinema_feed": "drama_comedy",
    "supernatural_horror_feed": "horror_elevated",
    "zombie_survival_feed": "sci_fi_fantasy",
    "slasher_horror_feed": "horror_cult",
    "folk_horror_feed": "horror_elevated",
    "crime_procedural_feed": "thriller_crime",
    "courtroom_drama_feed": "thriller_crime",
    "heist_thriller_feed": "thriller_crime",
    "space_opera_feed": "anime_action",
    "dystopian_scifi_feed": "sci_fi_fantasy",
    "superhero_animation_feed": "action_adventure",
    "urban_fantasy_feed": "sci_fi_fantasy",
    "dark_fantasy_feed": "sci_fi_fantasy",
    "portal_fantasy_feed": "anime_atmospheric",
    "lgbtq_romance_feed": "romance_modern",
    "black_romance_feed": "romance_modern",
    "second_chance_romance_feed": "romance_modern",
    "workplace_comedy_feed": "drama_comedy",
    "standup_comedy_feed": "drama_comedy",
    "sitcom_comfort_feed": "drama_comedy",
    "family_drama_feed": "drama_comedy",
    "medical_drama_feed": "drama_comedy",
    "teen_drama_feed": "drama_comedy",
    "bedtime_kids_feed": "kids_family",
    "family_movie_night_feed": "kids_family",
    "science_kids_feed": "kids_family",
    "martial_arts_feed": "action_adventure",
    "treasure_adventure_feed": "sci_fi_fantasy",
    "sports_documentary_feed": "drama_comedy",
    "motorsport_feed": "drama_comedy",
}


def _niche_context(slug: str, genre_prompt: Optional[str]) -> tuple:
    """Resolve (genre_prompt, title_anchors) from mobile then web lookbooks.

    Web lookbook slugs (anime_feed, horror_feed, ...) are not in the mobile
    lookbook.yaml; fall back to the web loader so captions/hooks get the right
    genre prompt and search-term anchors instead of generic defaults.
    """
    niche_genre_prompt = genre_prompt or slug.replace("_", " ").title()
    title_anchors: list = []
    errors = []
    for loader_name in ("lookbook_loader", "web_lookbook_loader"):
        try:
            if loader_name == "lookbook_loader":
                from video.choreography.lookbook_loader import get_choreography
                chor = get_choreography(slug)
            else:
                from video.choreography.web_lookbook_loader import get_web_choreography
                chor = get_web_choreography(slug)
            niche_genre_prompt = chor.genre_prompt
            title_anchors = [
                (st.get("query") if isinstance(st, dict) else str(st))
                for st in (chor.SEARCH_TERMS or [])
                if (st.get("query") if isinstance(st, dict) else st)
            ]
            return niche_genre_prompt, title_anchors
        except Exception as exc:
            errors.append(str(exc))
    log.warning("Could not load niche '%s' from lookbook (%s) — using defaults",
                slug, "; ".join(errors))
    return niche_genre_prompt, title_anchors


# ---------------------------------------------------------------------------
# Prompt builder
# ---------------------------------------------------------------------------

def _build_prompt(style: dict, genre_prompt: str, title_anchors: list) -> str:
    examples_block = "\n---\n".join(style["examples"])
    anchor_text = (
        ", ".join(f'"{t}"' for t in title_anchors[:2])
        if title_anchors else "not specified"
    )
    fixed_hashtags = " ".join(style["hashtags"])

    return (
        f"You are a TikTok/Reels content strategist who writes captions for a streaming "
        f"recommendation app called BingeWise. You understand {genre_prompt} culture deeply "
        f"and write like a passionate fan, never like a streaming service marketer.\n\n"
        f"NICHE: {genre_prompt}\n"
        f"TITLES IN THIS FEED: {anchor_text}\n\n"
        f"TONE: {style['tone']}\n"
        f"HOOK STYLE: {style['hook_type']}\n\n"
        f"RULES:\n"
        f"- First line must be ≤100 characters — it is the only text visible before “more”\n"
        f"- Total caption body: 150–280 characters (not counting hashtags)\n"
        f"- End with exactly 5 hashtags on a new line. Always include: {fixed_hashtags}. "
        f"Add 2 more niche-specific or title-based hashtags.\n"
        f"- Include a specific CTA — NOT “download now”, “follow us”, or “check us out”\n"
        f"- NEVER open with: “your next binge”, “discover”, “find your”, “introducing BingeWise”\n\n"
        f"GOOD EXAMPLES FOR THIS STYLE:\n"
        f"---\n"
        f"{examples_block}\n"
        f"---\n\n"
        f"AVOID (generic, low-performing):\n"
        f"\"{style['avoid_example']}\"\n\n"
        f"Write ONE caption for a 30–60 second BingeWise app demo showing the "
        f"{genre_prompt} recommendation feed. "
        f"Return only the caption text — no quotes, no labels, no explanation."
    )


# ---------------------------------------------------------------------------
# On-screen video hook (burned into the first 3 seconds via ffmpeg drawtext) —
# distinct from generate() below, which writes the Instagram caption. This carries
# more weight than the caption for actually stopping the scroll: hook text in the
# first frame lifts 3-second retention ~50%, and on Instagram specifically a lot of
# viewers browse muted, so on-screen text is often the only "audio" they get.
#
# Grounded in formula types shown to outperform generic reveals by 35-45% on 3-second
# retention. The old static per-niche text ("X picks, personalized") was the generic-
# reveal pattern these are proven to beat - but the claim being made still has to be
# one BingeWise can actually back up. The recommendation system is early-stage, so the
# hook can't claim the algorithm "knows" or "understands" nuance about a title - it can
# only honestly claim that a feed for this specific niche/style exists, which is a real,
# working feature (niche-based browsing) and exactly what the footage demonstrates.
# ---------------------------------------------------------------------------

_HOOK_FORMULAS = (
    "Niche Existence (\"Turns out there's a whole feed for giallo horror\")",
    "Audience Qualification (\"A feed for people who think Hereditary is a character study\")",
    "Contrarian Claim, about generic apps not the movie (\"Most apps mix your noir with random thrillers - this one doesn't\")",
    "Mistake Warning (\"Stop getting random horror recs - there's a feed just for giallo\")",
    "POV Identity (\"POV: you found the feed built for giallo people\")",
)


def _build_hook_prompt(style: dict, genre_prompt: str, title_anchors: list) -> str:
    anchor_text = (
        ", ".join(f'"{t}"' for t in title_anchors[:2])
        if title_anchors else "not specified"
    )
    formulas_block = "\n".join(f"- {f}" for f in _HOOK_FORMULAS)

    return (
        f"You are writing the ON-SCREEN TEXT OVERLAY for a BingeWise Reel — the words "
        f"burned into the video itself, visible for 3 seconds starting at the very first "
        f"frame, before the viewer has read anything else. This single line decides "
        f"whether they keep watching or scroll past.\n\n"
        f"WHAT THIS HOOK IS ACTUALLY SELLING: not the movie, and not algorithmic "
        f"intelligence — the movie is just proof this niche/style is real and has its own "
        f"feed. BingeWise's recommendation system is early-stage, so the hook must NEVER "
        f"claim the app 'knows', 'understands', 'gets', or 'proves' something about a "
        f"title's meaning — that implies a level of understanding it can't back up yet. "
        f"The one honest, deliverable claim is that niche-based browsing exists: a whole "
        f"feed for THIS specific style/aesthetic, which is exactly what the footage shows.\n\n"
        f"NICHE: {genre_prompt}\n"
        f"TITLES IN THIS SPECIFIC FEED: {anchor_text}\n\n"
        f"TONE: {style['tone']}\n"
        f"THIS NICHE'S HOOK STYLE: {style['hook_type']}\n\n"
        f"Pick whichever of these proven formulas best fits the tone and hook style above, "
        f"and write ONE line in it — notice none of them claim the app understands "
        f"anything, they just claim this niche has a feed:\n"
        f"{formulas_block}\n\n"
        f"RULES:\n"
        f"- Must contain 'feed' (or a clear equivalent like 'watchlist') — that's the word "
        f"that tells a viewer this is an app experience, not a movie-facts post.\n"
        f"- Maximum 40 characters, ideally 25-35. This is a headline, not a sentence — it "
        f"must read in under a second.\n"
        f"- If a specific title is given above, use it as proof this niche exists and has "
        f"real content — not as proof the app understands the title. 'A feed exists for "
        f"Suspiria-style horror' is honest; 'your feed knows Suspiria isn't a slasher' "
        f"overclaims what an early-stage rec system can back up.\n"
        f"- Plain text only — no emoji, no hashtags, no quotation marks (burned-in video "
        f"text can't render emoji reliably).\n"
        f"- NEVER use: '[niche] picks', 'personalized', 'curated for you', 'ranked for "
        f"you', 'your next binge', 'discover', 'introducing BingeWise', 'knows', "
        f"'understands', 'gets it right', 'proves' — the first group is the generic-"
        f"reveal pattern these formulas beat, the second group overclaims intelligence "
        f"the app doesn't have yet.\n\n"
        f"Return ONLY the hook line itself. No quotes, no explanation, no alternatives."
    )


def _short_label(slug: str, genre_prompt: str) -> str:
    """Compact human label for a niche, safe for templates/headlines."""
    label = (genre_prompt or slug.replace("_", " ")).strip()
    for cut in (",", ":", " - ", " with ", " about "):
        label = label.split(cut)[0]
    label = label.strip().strip(".")
    if len(label) > 24:
        label = label[:24].rsplit(" ", 1)[0]
    return label or slug.replace("_", " ").title()


def _stable_pick(slug: str, options: tuple) -> str:
    digest = hashlib.md5(slug.encode("utf-8")).hexdigest()
    return options[int(digest[:8], 16) % len(options)]


def _hashtags_for(style: dict, slug: str, limit: int = 5) -> str:
    """3 fixed style hashtags + extras mined from this style's examples."""
    fixed = list(style.get("hashtags", []))[:3]
    extras: list = []
    for example in style.get("examples", []):
        for tag in re.findall(r"#[A-Za-z0-9_]+", example or ""):
            if tag not in fixed and tag not in extras:
                extras.append(tag)
    slug_tag = "#" + re.sub(r"[^a-z0-9]", "", slug.lower())
    if len(fixed) + len(extras) < limit and slug_tag not in fixed + extras:
        extras.append(slug_tag)
    tags = (fixed + extras)[:limit]
    while len(tags) < limit:
        tags.append(slug_tag)
    return " ".join(tags)


def _template_caption(slug: str, style: dict, genre_prompt: str,
                      title_anchors: list) -> str:
    """Deterministic, on-voice caption used when no LLM provider is usable."""
    label = _short_label(slug, genre_prompt)
    lower_label = label.lower()
    first = _stable_pick(slug, (
        f"The {lower_label} feed is for people with very specific taste",
        f"POV: your {lower_label} feed finally matches your watchlist",
        f"Stop settling for random {lower_label} picks",
    ))
    if len(first) > 100:
        first = first[:100].rsplit(" ", 1)[0]
    second = (
        f"BingeWise keeps this {lower_label} feed on theme instead of "
        f"mixing in random trending titles."
    )
    cta = _stable_pick(slug, (
        "Save this for your next watch night and drop your go-to below",
        "Comment the title you rewatch every single time",
        "Tag the friend who needs this feed tonight",
    ))
    body = f"{first}\n{second}\n{cta}"
    if len(body) > 280:
        body = body[:280].rsplit(" ", 1)[0].rstrip(" ,.;")
    if len(body) < 150:
        body += "\nIt stays on theme from the first scroll."
    tags = _hashtags_for(style, slug)
    caption = f"{body}\n\n{tags}"
    log.info("Template caption: slug=%s label=%s", slug, label)
    return caption


def _template_hook(slug: str, style: dict, genre_prompt: str) -> str:
    label = _short_label(slug, genre_prompt).lower()
    hook = _stable_pick(slug, (
        f"There's a whole {label} feed",
        f"POV: you found the {label} feed",
        f"A feed for {label} people",
        f"The {label} feed exists",
    ))
    if len(hook) > 40:
        hook = f"The {label} feed exists"[:40].rsplit(" ", 1)[0]
    return hook


def _is_local_llm_url(base_url: str) -> bool:
    lowered = (base_url or "").lower()
    return any(host in lowered for host in ("://localhost", "://127.0.0.1", "://0.0.0.0", "://[::1]"))


def _provider_order() -> list:
    """Provider chain, controlled by CAPTION_PROVIDER env/config."""
    choice = (CAPTION_PROVIDER or "auto").strip().lower().replace("-", "_")
    if choice in ("template", "local", "off", "none", "disable", "disabled"):
        return ["template"]
    if choice == "gemini":
        return ["gemini", "template"]
    if choice in ("openai", "llm", "openai_compatible", "groq", "ollama", "openrouter"):
        return ["openai", "template"]
    order = []
    if GEMINI_API_KEY:
        order.append("gemini")
    if LLM_API_KEY or _is_local_llm_url(LLM_BASE_URL):
        order.append("openai")
    order.append("template")
    return order


def _gemini_generate(prompt: str) -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured")
    import google.generativeai as genai
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel(_MODEL)
    response = model.generate_content(prompt)
    text = (getattr(response, "text", "") or "").strip()
    if not text:
        raise RuntimeError("Gemini returned an empty response")
    return text


def _openai_compatible_generate(prompt: str) -> str:
    """Call any OpenAI-compatible /chat/completions endpoint (OpenAI, Groq,
    OpenRouter, Ollama, llama.cpp, vLLM, LM Studio, ...)."""
    if not LLM_BASE_URL:
        raise RuntimeError("LLM_BASE_URL is not configured")
    url = LLM_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": "You write short-form video captions and on-screen hooks. Return only the requested text."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.8,
    }
    headers = {"Content-Type": "application/json"}
    if LLM_API_KEY:
        headers["Authorization"] = f"Bearer {LLM_API_KEY}"
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_SECONDS) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        raise RuntimeError(f"LLM endpoint HTTP {exc.code}: {detail}") from exc
    text = ""
    try:
        content = body["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        text = (content or "").strip()
    except (KeyError, IndexError, TypeError):
        # Ollama native /api/chat shape.
        try:
            text = (body["message"]["content"] or "").strip()
        except (KeyError, TypeError):
            pass
    if not text:
        raise RuntimeError(f"LLM endpoint returned no text ({url})")
    return text


def _generate_text(prompt: str, slug: str, kind: str) -> tuple:
    """Try each configured provider in order. Returns (text, provider).

    Returns (None, "template") when every network provider failed or none is
    configured; callers build the deterministic template fallback.
    """
    errors = []
    for provider in _provider_order():
        if provider == "template":
            break
        try:
            if provider == "gemini":
                text = _gemini_generate(prompt)
            elif provider == "openai":
                text = _openai_compatible_generate(prompt)
            else:
                continue
            log.info("Generated %s via %s: slug=%s", kind, provider, slug)
            return text, provider
        except Exception as exc:
            errors.append(f"{provider}: {exc}")
            log.warning("%s generation via %s failed for '%s' (%s) — trying next provider",
                        kind.title(), provider, slug, exc)
    if errors:
        log.warning("All LLM providers failed for '%s' (%s); using local template",
                    slug, "; ".join(errors))
    return None, "template"


def generate_hook(slug: str, genre_prompt: Optional[str] = None) -> str:
    """
    Generate the short (~30-40 char) on-screen video hook burned into the first 3
    seconds of the clip. Must be called BEFORE niche_styler.build_edit_spec / the
    ffmpeg burn-in step, since it becomes part of the video pixels.

    Uses the configured provider chain (Gemini -> OpenAI-compatible LLM -> local
    template) since this runs inside the unattended watcher pipeline and a bad
    hook or provider outage shouldn't block publishing.
    """
    niche_genre_prompt, title_anchors = _niche_context(slug, genre_prompt)

    style_key = SLUG_TO_STYLE.get(slug, "drama_comedy")
    style = CAPTION_STYLES[style_key]
    prompt = _build_hook_prompt(style, niche_genre_prompt, title_anchors)

    text, provider = _generate_text(prompt, slug, "hook")
    if text is None:
        hook = _template_hook(slug, style, niche_genre_prompt)
        log.info("Hook (template): slug=%s  style=%s  hook=%r", slug, style_key, hook)
        return hook

    hook = text.splitlines()[0].strip().strip('"').strip("'")

    # Safety net: hard-truncate on a word boundary rather than let a too-long
    # generation slip through and get cut off mid-word by the video frame.
    if len(hook) > 42:
        truncated = hook[:42].rsplit(" ", 1)[0]
        hook = truncated if truncated else hook[:42]

    log.info("Generated hook via %s: slug=%s  style=%s  hook=%r",
             provider, slug, style_key, hook)
    return hook


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate(slug: str, genre_prompt: Optional[str] = None) -> str:
    """
    Generate a niche-specific TikTok/Reels caption.

    Loads title anchors from lookbook search_terms when possible. Uses the
    configured provider chain (Gemini -> OpenAI-compatible LLM -> local template)
    and never raises on quota/network failures.
    """
    niche_genre_prompt, title_anchors = _niche_context(slug, genre_prompt)

    style_key = SLUG_TO_STYLE.get(slug, "drama_comedy")
    style = CAPTION_STYLES[style_key]
    prompt = _build_prompt(style, niche_genre_prompt, title_anchors)

    log.info("Generating caption: slug=%s  style=%s  anchors=%s",
             slug, style_key, title_anchors)
    text, provider = _generate_text(prompt, slug, "caption")
    if text is None:
        return _template_caption(slug, style, niche_genre_prompt, title_anchors)
    caption = text.strip()
    log.info("Caption (%s):\n%s", provider, caption)
    return caption


# ---------------------------------------------------------------------------
# CLI: python publish/caption_generator.py shonen_action
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("slug", help='Niche slug, e.g. "shonen_action"')
    parser.add_argument("--provider", choices=["auto", "gemini", "openai", "template"],
                        help="Override CAPTION_PROVIDER for this run")
    parser.add_argument("--hook", action="store_true", help="Print the on-screen hook instead")
    args = parser.parse_args()
    if args.provider:
        CAPTION_PROVIDER = args.provider
    print(generate_hook(args.slug) if args.hook else generate(args.slug))
