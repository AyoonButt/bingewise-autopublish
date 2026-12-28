import os
from dotenv import load_dotenv

load_dotenv()

APP_PACKAGE = "com.bingewise.app"
ADB_DEVICE_SERIAL = os.getenv("ADB_DEVICE_SERIAL", "")

INCOMING_DIR  = "./incoming_videos"
PROCESSED_DIR = "./processed_videos"
LOGS_DIR      = "./logs"

# Device-side screenrecord output path. Distinct from the hook-clip path below so
# the feed clip (recorded inside Choreography._run_recording) and any other
# recording never overwrite each other before auto_capture.py pulls them.
REMOTE_RECORDING_PATH = "/sdcard/bw_cap.mp4"

# Used only by video/mockup/capture_hooks.py — the one-time, per-niche "generic bad
# feed" hook clip capture (recording a local mockup page, not the BingeWise app).
HOOK_REMOTE_RECORDING_PATH = "/sdcard/bw_cap_hook.mp4"

# Pre-built per-niche hook clips live here, named "<niche_slug>_hook.mp4".
# auto_capture.py prepends the matching clip (if present) to every future
# capture for that niche — captured once by video/mockup/capture_hooks.py, reused
# on every run, not regenerated per video.
HOOKS_DIR = "./assets/hooks"

R2_ACCOUNT_ID  = os.getenv("R2_ACCOUNT_ID", "")
R2_ACCESS_KEY  = os.getenv("R2_ACCESS_KEY", "")
R2_SECRET_KEY  = os.getenv("R2_SECRET_KEY", "")
R2_BUCKET      = os.getenv("R2_BUCKET", "bingewise-clips")
R2_PUBLIC_BASE = os.getenv("R2_PUBLIC_BASE", "")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
TMDB_API_KEY   = os.getenv("TMDB_API_KEY", "")

# Caption/hook generation provider chain:
#   auto    -> Gemini (if key) -> OpenAI-compatible LLM (if configured) -> local template
#   gemini  -> Gemini -> template fallback
#   openai  -> OpenAI-compatible LLM -> template fallback
#   template-> deterministic local captions/hooks only (no network)
CAPTION_PROVIDER = os.getenv("CAPTION_PROVIDER", "auto").strip().lower()
# OpenAI-compatible endpoint: OpenAI, Groq, OpenRouter, Ollama, llama.cpp, etc.
LLM_API_KEY = os.getenv("LLM_API_KEY", os.getenv("OPENAI_API_KEY", ""))
LLM_BASE_URL = os.getenv(
    "LLM_BASE_URL", os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
).rstrip("/")
LLM_MODEL = os.getenv("LLM_MODEL", os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))

# -------------------------------------------------------------------
# Marketing Studio pipeline (marketing/) — Lemmy + TMDB watchlist
# sourcing -> PostFormat run plans -> slideshow Reel -> R2/IG/TikTok.
# TMDB_API_KEY above is shared with the rest of the repo.
# -------------------------------------------------------------------
LEMMY_INSTANCE = os.getenv("LEMMY_INSTANCE", "lemmy.world")
MARKETING_OUTPUT_DIR = os.getenv("MARKETING_OUTPUT_DIR", "./marketing_out")
MARKETING_SLIDESHOW_SECONDS_PER_FRAME = float(os.getenv("MARKETING_SLIDESHOW_SECONDS_PER_FRAME", "2.0"))

# Engine bridge (marketing/bridge.py): shared run queue between Marketing
# Studio (control plane) and the video flow. ENGINE_QUEUE_ONLY=1 makes
# video/edit/watcher.py register draft video runs instead of publishing to
# Instagram immediately -- the engine/queue decides when they go out.
MARKETING_QUEUE_DIR = os.getenv("MARKETING_QUEUE_DIR", "./marketing_out/queue")
MARKETING_STORY_CARDS_DIR = os.getenv("MARKETING_STORY_CARDS_DIR", "./marketing_out/story_cards")

# Evaluation: reaction_reveal edit variant. react_to_reveal = research-backed
# best variant (hook -> 2 Vibe like taps -> Recommended reveal -> feed excerpt);
# full = hook -> mood pick -> Vibe -> reveal -> feed -> explore control.
# TYPE1_EDIT_VARIANT kept as legacy env alias.
REACTION_REVEAL_EDIT_VARIANT = os.getenv(
    "REACTION_REVEAL_EDIT_VARIANT",
    os.getenv("TYPE1_EDIT_VARIANT", "react_to_reveal"),
).strip().lower()
TYPE1_EDIT_VARIANT = REACTION_REVEAL_EDIT_VARIANT

# Per-run video evaluation reports + aggregate feedback (video/evaluate.py).
EVALUATIONS_DIR = os.getenv("EVALUATIONS_DIR", "./logs/evaluations")
EVAL_FEED_MATCH_THRESHOLD = float(os.getenv("EVAL_FEED_MATCH_THRESHOLD", "0.4"))
EVAL_STRICT = os.getenv("EVAL_STRICT", "0").strip().lower() in {"1", "true", "yes", "on"}
ENGINE_QUEUE_ONLY = os.getenv("ENGINE_QUEUE_ONLY", "0").strip().lower() in {"1", "true", "yes", "on"}
# VALIDATE_ONLY=1: render + evaluate locally, then skip R2 upload, caption,
# queueing and publishing; marker snapshot is kept under logs/validation_markers
# and the raw/processed media is deleted (local QA without R2/storage cost).
VALIDATE_ONLY = os.getenv("VALIDATE_ONLY", "0").strip().lower() in {"1", "true", "yes", "on"}

META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN", "")
META_IG_USER_ID   = os.getenv("META_IG_USER_ID", "")

# Buffer (engine scheduler, Phase 2) — personal API key from shared.publish.buffer.com/settings/api.
# Server-side equivalent of the studio's local.properties buffer.apiKey.
BUFFER_API_TOKEN = os.getenv("BUFFER_API_TOKEN", "")

TIKTOK_ACCESS_TOKEN = os.getenv("TIKTOK_ACCESS_TOKEN", "")

# Throwaway account credentials used during recording runs
ACCOUNT_EMAIL_DOMAIN = os.getenv("ACCOUNT_EMAIL_DOMAIN", "mailinator.com")
ACCOUNT_PASSWORD     = os.getenv("ACCOUNT_PASSWORD", "TestPass123!")

# Phase 5 sources (marketing/) — Bluesky anchored harvest + TasteDive similar.
# Server-side equivalents of the studio's local.properties bluesky.*/tastedive.*.
BLUESKY_HANDLE = os.getenv("BLUESKY_HANDLE", "")
BLUESKY_APP_PASSWORD = os.getenv("BLUESKY_APP_PASSWORD", "")
TASTEDIVE_API_KEY = os.getenv("TASTEDIVE_API_KEY", "")

# Reddit sourcing (docs/REDDIT_SOURCING_PLAN.md) — via the agent-reach CLI
# subprocess; no Reddit credentials (public-web backend by default).
AGENT_REACH_BIN = os.getenv("AGENT_REACH_BIN", "agent-reach")
REDDIT_TIMEOUT_SECONDS = int(os.getenv("REDDIT_TIMEOUT_SECONDS", "120"))

# -------------------------------------------------------------------
# Web (bingewise-web mobile UI) capture settings
# -------------------------------------------------------------------
WEB_BASE_URL = os.getenv("WEB_BASE_URL", "http://localhost:3000").rstrip("/")
WEB_HEADLESS = os.getenv("WEB_HEADLESS", "1").strip().lower() not in {"0", "false", "no"}
WEB_MAX_CONCURRENCY = int(os.getenv("WEB_MAX_CONCURRENCY", "2"))
WEB_VIEWPORT_WIDTH = int(os.getenv("WEB_VIEWPORT_WIDTH", "390"))
WEB_VIEWPORT_HEIGHT = int(os.getenv("WEB_VIEWPORT_HEIGHT", "844"))
WEB_DEVICE_SCALE_FACTOR = float(os.getenv("WEB_DEVICE_SCALE_FACTOR", "3"))
WEB_USER_AGENT = os.getenv(
    "WEB_USER_AGENT",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1",
)
WEB_RECORD_VIDEO = os.getenv("WEB_RECORD_VIDEO", "1").strip().lower() not in {"0", "false", "no"}
WEB_NAV_TIMEOUT_MS = int(os.getenv("WEB_NAV_TIMEOUT_MS", "30000"))
WEB_ACTION_TIMEOUT_MS = int(os.getenv("WEB_ACTION_TIMEOUT_MS", "10000"))
# Optional: where to store raw web recordings before concat into INCOMING_DIR
WEB_RECORDINGS_DIR = os.getenv("WEB_RECORDINGS_DIR", "./web_recordings")

# -------------------------------------------------------------------
# Shared coordinates — map once with Pointer Location
# (Developer Options → Pointer Location → ON, tap element, read X,Y)
# Coordinates marked MAP need to be set before first run.
# -------------------------------------------------------------------
SHARED_COORDS = {
    # Bottom nav tabs (TabConfig: Home=0, Explore=1, Search=2, Following=3, Settings=4)
    "home_tab":               (108,  2300),   # MAP
    "explore_tab":            (324,  2300),   # MAP
    "search_tab":             (540,  2300),   # MAP
    "following_tab":          (756,  2300),   # MAP
    "settings_tab":           (972,  2300),   # MAP

    # RegisterScreen — 5 fields top-to-bottom + ToS checkbox
    "signup_button":          (540,  1700),   # MAP — "Sign Up" text link on LoginScreen
    "name_field":             (540,   500),   # MAP — Full Name
    "username_field":         (540,   620),   # MAP — Username
    "email_field":            (540,   740),   # MAP — Email
    "password_field":         (540,   860),   # MAP — Password
    "confirm_password_field": (540,   980),   # MAP — Confirm Password
    "terms_checkbox":         (100,  1080),   # MAP — ToS checkbox (left side of row)
    "create_account_submit":  (540,  1180),   # MAP — "Create Account" button

    # Onboarding wizard (SetupConfig: 8 screens)
    # Most screens have both "Skip" and "Continue/Next"; GenrePreferences has "Continue" only.
    "onboarding_continue":    (540,  1750),   # MAP — "Continue" / "Next" / "Done"
    "onboarding_skip":        (540,  1850),   # MAP — "Skip" button (appears on skippable screens)
    "onboarding_finish":      (540,  1750),   # MAP — "Finish Setup" on ReviewFinish screen

    # BasicPreferences screen — Language and Region SearchableDropdown fields
    "basic_language_field":   (540,   500),   # MAP — language SearchableDropdown text field
    "basic_region_field":     (540,   700),   # MAP — region SearchableDropdown text field
    # First item in the dropdown list that appears after typing
    "basic_dropdown_first":   (540,   900),   # MAP — first filtered result in either dropdown

    # BasicPreferences — movie duration ExposedDropdownMenuBox fields (left col = min, right col = max)
    "movie_min_field":        (270,  1100),   # MAP — "Minimum" movie length dropdown
    "movie_max_field":        (810,  1100),   # MAP — "Maximum" movie length dropdown
    # BasicPreferences — TV episode duration fields
    "tv_min_field":           (270,  1350),   # MAP — "Minimum" TV episode length dropdown
    "tv_max_field":           (810,  1350),   # MAP — "Maximum" TV episode length dropdown
    # BasicPreferences — date range fields
    "oldest_date_field":      (540,  1600),   # MAP — "Oldest Release Date" dropdown
    "recent_date_field":      (540,  1800),   # MAP — "Most Recent Release Date" dropdown

    # StreamingServices screen — 7 provider rows (top 7 for en-US: Netflix, Prime, HBO Max,
    # Disney+, Hulu, Apple TV+, Peacock). Each full row is tappable (toggles the checkbox).
    # Rows are inside a Card with padding(20dp); each row is ~64px tall.
    # Map Y for each row; X=270 hits the checkbox reliably.
    "streaming_row_1": (270,  600),   # MAP — Netflix
    "streaming_row_2": (270,  664),   # MAP — Amazon Prime Video
    "streaming_row_3": (270,  728),   # MAP — HBO Max
    "streaming_row_4": (270,  792),   # MAP — Disney+
    "streaming_row_5": (270,  856),   # MAP — Hulu
    "streaming_row_6": (270,  920),   # MAP — Apple TV+
    "streaming_row_7": (270,  984),   # MAP — Peacock

    # ContentRating screen — horizontal 5-stop track; labels are weight(1f) across full width.
    # On a 1080px screen each column is ~216px; centres at 108, 324, 540, 756, 972.
    # Y depends on scroll position — map once with Pointer Location.
    "rating_kids":    (108,  900),   # MAP — "Kids / Ages 0+"
    "rating_family":  (324,  900),   # MAP — "Family / Ages 7+"
    "rating_teen":    (540,  900),   # MAP — "Teen / Ages 13+"
    "rating_mature":  (756,  900),   # MAP — "Mature / Ages 17+"
    "rating_all":     (972,  900),   # MAP — "All / No filter"

    "genre_prefer_button":    (270,   300),   # MAP — "Prefer" toggle button (left of pair)
    "genre_avoid_button":     (810,   300),   # MAP — "Avoid" toggle button (right of pair)

    # Search flow
    "search_input":           (540,   160),   # MAP — OutlinedTextField at top of SearchScreen
    "first_search_result":    (270,   500),   # MAP — first card in LazyVerticalGrid (left col)

    # PosterDetailScreen — ActionButtonsRow at bottom
    "view_as_post_button":    (270,  1700),   # MAP — OutlinedButton "View as Post" (left)
    "watch_trailer_button":   (810,  1700),   # MAP — filled Button "Watch Trailer" (right)

    # SingleItemScreen — opened after tapping either action button
    "result_like_button":     (160,  1420),   # MAP — like/heart button

    # Home feed
    "like_button":            (160,  1420),   # MAP — like button on feed card
    "not_interested_confirm": (540,  1680),   # MAP — confirm in Not Interested bottom sheet

    # Settings → AccountSettingsScreen → delete flow
    "settings_account_row":   (540,   400),   # MAP — "Account Settings" row in SettingsScreen
    "delete_account_button":  (540,  1400),   # MAP — "Delete Account" row in Danger Zone card
    # Dialog 1 — password entry
    "delete_password_field":  (540,   900),   # MAP — password TextField in delete Dialog 1
    "delete_dialog_continue": (720,  1100),   # MAP — "Continue" button in delete Dialog 1
    # Dialog 2 — final confirmation ("Are you absolutely sure?")
    "delete_final_confirm":   (720,  1100),   # MAP — "Delete" button in delete Dialog 2

    # Misc
    "back_button":            (60,    140),
}

# -------------------------------------------------------------------
# BasicPreferences dropdown option coordinates.
# Each ExposedDropdownMenuBox opens a popup list; tap the desired item.
# Map each option once with Pointer Location (open dropdown, tap each item in turn).
# X is always 540 (centre); only Y varies per option.
# -------------------------------------------------------------------

MOVIE_MIN_OPTIONS: dict = {
    "Any length":  (540, 0),   # MAP
    "1 hour+":     (540, 0),   # MAP
    "1.5 hours+":  (540, 0),   # MAP
    "2 hours+":    (540, 0),   # MAP
}

MOVIE_MAX_OPTIONS: dict = {
    "Up to 1.5 hours": (540, 0),   # MAP
    "Up to 2 hours":   (540, 0),   # MAP
    "Up to 3 hours":   (540, 0),   # MAP
    "Up to 4 hours":   (540, 0),   # MAP
    "Any length":      (540, 0),   # MAP
}

TV_MIN_OPTIONS: dict = {
    "Any length":  (540, 0),   # MAP
    "15 min+":     (540, 0),   # MAP
    "30 min+":     (540, 0),   # MAP
    "45 min+":     (540, 0),   # MAP
    "1 hour+":     (540, 0),   # MAP
}

TV_MAX_OPTIONS: dict = {
    "Up to 30 min":  (540, 0),   # MAP
    "Up to 45 min":  (540, 0),   # MAP
    "Up to 1 hour":  (540, 0),   # MAP
    "Any length":    (540, 0),   # MAP
}

OLDEST_DATE_OPTIONS: dict = {
    "Any Date":  (540, 0),   # MAP
    "1900":      (540, 0),   # MAP
    "1950":      (540, 0),   # MAP
    "1970":      (540, 0),   # MAP
    "1980":      (540, 0),   # MAP
    "1990":      (540, 0),   # MAP
    "2000":      (540, 0),   # MAP
    "2010":      (540, 0),   # MAP
    "2015":      (540, 0),   # MAP
    "2020":      (540, 0),   # MAP
}

RECENT_DATE_OPTIONS: dict = {
    "Any Date":    (540, 0),   # MAP
    "Up to Today": (540, 0),   # MAP
    "2030":        (540, 0),   # MAP
    "2025":        (540, 0),   # MAP
    "2024":        (540, 0),   # MAP
    "2023":        (540, 0),   # MAP
    "2020":        (540, 0),   # MAP
    "2015":        (540, 0),   # MAP
    "2010":        (540, 0),   # MAP
}


def dropdown_option(option_map: dict, label: str) -> tuple:
    """Return (x, y) for a dropdown menu item by its display label."""
    coord = option_map.get(label)
    if coord is None:
        raise KeyError(f"Unknown dropdown option '{label}'")
    if coord == (540, 0):
        raise ValueError(
            f"Dropdown option '{label}' is not yet mapped — open the dropdown with "
            "Pointer Location on and tap each item to record its coordinate."
        )
    return coord


# -------------------------------------------------------------------
# Genre chip coordinates — FlowRow layout; each chip must be mapped
# individually because width varies by label length.
# Exact label strings must match what the app renders.
# Map each one with Pointer Location on the GenrePreferences screen.
# -------------------------------------------------------------------
GENRE_CHIP_COORDS: dict = {
    # Common genres — MAP each
    "Action":        (0, 0),   # MAP
    "Adventure":     (0, 0),   # MAP
    "Animation":     (0, 0),   # MAP
    "Comedy":        (0, 0),   # MAP
    "Crime":         (0, 0),   # MAP
    "Documentary":   (0, 0),   # MAP
    "Drama":         (0, 0),   # MAP
    "Family":        (0, 0),   # MAP
    "Fantasy":       (0, 0),   # MAP
    "History":       (0, 0),   # MAP
    "Horror":        (0, 0),   # MAP
    "Music":         (0, 0),   # MAP
    "Mystery":       (0, 0),   # MAP
    "Romance":       (0, 0),   # MAP
    "Science Fiction": (0, 0), # MAP
    "Thriller":      (0, 0),   # MAP
    "War":           (0, 0),   # MAP
    "Western":       (0, 0),   # MAP
}


def genre_chip(name: str) -> tuple:
    """Return (x, y) for a genre chip by its display label."""
    coord = GENRE_CHIP_COORDS.get(name)
    if coord is None:
        raise KeyError(f"No chip coordinate mapped for genre '{name}'")
    if coord == (0, 0):
        raise ValueError(
            f"Genre chip '{name}' is not yet mapped — run Pointer Location on the "
            "GenrePreferences screen and update GENRE_CHIP_COORDS in config.py"
        )
    return coord


# Y of the first genre toggle in the OLD index-based preferences list.
# Kept for backwards compatibility; prefer genre_chip() for new code.
FIRST_GENRE_Y = 445
GENRE_SPACING = 85


def genre_coord(index: int) -> tuple:
    return (540, FIRST_GENRE_Y + index * GENRE_SPACING)
