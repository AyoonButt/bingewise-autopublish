import os
from dotenv import load_dotenv

load_dotenv()

APP_PACKAGE = "com.bingewise.app"
ADB_DEVICE_SERIAL = os.getenv("ADB_DEVICE_SERIAL", "")

INCOMING_DIR  = "./incoming_videos"
PROCESSED_DIR = "./processed_videos"
LOGS_DIR      = "./logs"

R2_ACCOUNT_ID  = os.getenv("R2_ACCOUNT_ID", "")
R2_ACCESS_KEY  = os.getenv("R2_ACCESS_KEY", "")
R2_SECRET_KEY  = os.getenv("R2_SECRET_KEY", "")
R2_BUCKET      = os.getenv("R2_BUCKET", "bingewise-clips")
R2_PUBLIC_BASE = os.getenv("R2_PUBLIC_BASE", "")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN", "")
META_IG_USER_ID   = os.getenv("META_IG_USER_ID", "")

TIKTOK_ACCESS_TOKEN = os.getenv("TIKTOK_ACCESS_TOKEN", "")

# -------------------------------------------------------------------
# Shared coordinates — map these once using Pointer Location on your
# recording device (Developer Options → Pointer Location)
# -------------------------------------------------------------------
SHARED_COORDS = {
    "home_tab":               (108, 2300),
    "settings_tab":           (864, 2300),
    "settings_genre_row":     (540,  890),
    "genre_search_field":     (540,  320),
    "back_button":            (60,   140),
    "like_button":            (160, 1420),
    "not_interested_confirm": (540, 1680),
    "pull_to_refresh_start":  (540,  300),
    "pull_to_refresh_end":    (540,  900),
    "feed_scroll_from":       (540, 1800),
    "feed_scroll_to":         (540,  400),
}

# Y position of the first genre toggle in the preferences list.
# Map this one manually — all others are derived from spacing.
FIRST_GENRE_Y = 445
GENRE_SPACING = 85


def genre_coord(index: int) -> tuple[int, int]:
    """Return the tap coordinate for the genre toggle at the given list index."""
    return (540, FIRST_GENRE_Y + index * GENRE_SPACING)
