"""
base.py — standard recording flow used by all 50 niches.

Every choreography subclass sets these class attributes:
    name             str   — used as output filename prefix
    genre_prompt     str   — passed to caption_generator
    TARGET_GENRE_IDS set   — TMDB IDs we train TOWARD (for not-interested selection)
    GENRES_TO_ENABLE list  — genre names to tap in Prefer mode during onboarding
                             (exact strings from the FlowRow chip list)
    GENRES_TO_DISABLE list — genre names to tap in Avoid mode during onboarding
    SEARCH_TERMS     list  — [{"query": str, "view": "post"|"trailer"}, ...]

Full sequence in order:
    1.  Account creation  (Login screen → "Sign Up" → fill 5 fields + terms checkbox)
    2.  Onboarding wizard (Welcome → BasicPreferences → GenrePreferences → ...
                           → ReviewFinish "Finish Setup")
        Genre screen: toggle Prefer mode, tap chips; toggle Avoid mode, tap chips;
        remaining wizard screens are skipped with "Skip" or "Continue".
    3.  Search — for each SEARCH_TERMS item: search → open detail →
                 tap "View as Post" or "Watch Trailer" → the resulting
                 SingleItemScreen opens; like it there; press back twice
    4.  Home feed — refresh, scroll 10 posts (not-interested within first 10)
    5.  Home feed — 10 more posts
    6.  Explore feed — 5 trailers, refresh, 5 more trailers
    [recording stops here]
    7.  Account deletion — Settings → Account Settings → Delete Account →
                           Dialog 1: enter password + Continue →
                           Dialog 2: "Are you absolutely sure?" → Delete
"""

import time
from abc import ABC
from config import (
    SHARED_COORDS, genre_chip, dropdown_option,
    MOVIE_MIN_OPTIONS, MOVIE_MAX_OPTIONS,
    TV_MIN_OPTIONS, TV_MAX_OPTIONS,
    OLDEST_DATE_OPTIONS, RECENT_DATE_OPTIONS,
    ACCOUNT_EMAIL_DOMAIN, ACCOUNT_PASSWORD,
)


class Choreography(ABC):

    name:             str
    genre_prompt:     str
    TARGET_GENRE_IDS: set
    GENRES_TO_ENABLE:  list   # e.g. ["Animation", "Action", "Adventure"]
    GENRES_TO_DISABLE: list   # e.g. ["Family", "Romance"]
    SEARCH_TERMS:      list   # [{"query": str, "view": "post"|"trailer"}, ...]

    # BasicPreferences — duration dropdowns (use exact label strings from SetupCommon.kt)
    # Movie: min in ("Any length","1 hour+","1.5 hours+","2 hours+")
    #        max in ("Up to 1.5 hours","Up to 2 hours","Up to 3 hours","Up to 4 hours","Any length")
    # TV:    min in ("Any length","15 min+","30 min+","45 min+","1 hour+")
    #        max in ("Up to 30 min","Up to 45 min","Up to 1 hour","Any length")
    MIN_MOVIE_DURATION: str = "Any length"
    MAX_MOVIE_DURATION: str = "Any length"
    MIN_TV_DURATION:    str = "Any length"
    MAX_TV_DURATION:    str = "Any length"

    # BasicPreferences — date range dropdowns
    # oldest in ("Any Date","1900","1950","1970","1980","1990","2000","2010","2015","2020")
    # recent  in ("Any Date","Up to Today","2030","2025","2024","2023","2020","2015","2010")
    OLDEST_DATE:  str = "Any Date"
    RECENT_DATE:  str = "Any Date"

    # ContentRating screen — one of: "Kids", "Family", "Teen", "Mature", "All"
    CONTENT_RATING: str = "All"

    def execute(self, adb, logcat):
        adb.clear_app_data()
        adb.launch_app()
        time.sleep(3.0)

        self._create_account(adb)
        self._setup_onboarding(adb)
        self._search_and_like(adb)
        self._home_feed(adb, logcat)
        self._explore_feed(adb)

        adb.stop_recording()   # cut here — account deletion is not in the video

        self._delete_account(adb)

    # ------------------------------------------------------------------
    # Step 1 — Account creation
    # Login screen shows first. Tap "Sign Up" to reach RegisterScreen.
    # RegisterScreen fields (top → bottom):
    #   Full Name | Username | Email | Password | Confirm Password | ToS checkbox
    # "Create Account" button is only enabled when all fields valid + checkbox ticked.
    # ------------------------------------------------------------------

    def _create_account(self, adb):
        ts    = int(time.time())
        email = f"bw{ts}@{ACCOUNT_EMAIL_DOMAIN}"
        uname = f"bwdemo{ts}"

        # Login screen → "Sign Up" link at bottom
        adb.tap(*SHARED_COORDS["signup_button"])
        time.sleep(1.2)

        adb.tap(*SHARED_COORDS["name_field"])
        adb.type_text("BingeWise Demo")

        adb.tap(*SHARED_COORDS["username_field"])
        adb.type_text(uname)

        adb.tap(*SHARED_COORDS["email_field"])
        adb.type_text(email)

        adb.tap(*SHARED_COORDS["password_field"])
        adb.type_text(ACCOUNT_PASSWORD)

        adb.tap(*SHARED_COORDS["confirm_password_field"])
        adb.type_text(ACCOUNT_PASSWORD)

        # Terms of Service checkbox — must be ticked before button enables
        adb.tap(*SHARED_COORDS["terms_checkbox"])
        time.sleep(0.4)

        adb.tap(*SHARED_COORDS["create_account_submit"])
        time.sleep(3.0)   # network round-trip for register API

    # ------------------------------------------------------------------
    # Step 2 — Onboarding wizard
    # Screens in order: Welcome → BasicPreferences → GenrePreferences →
    #   StreamingServices → AccountPrivacy → ContentRating →
    #   NotificationsSetup → ReviewFinish
    #
    # We only interact with GenrePreferences; all others are skipped.
    # GenrePreferences has a "Prefer / Avoid" toggle button pair at the top,
    # then a FlowRow of chip buttons for each genre name.
    # ------------------------------------------------------------------

    def _setup_onboarding(self, adb):
        # Welcome screen — tap Continue
        adb.tap(*SHARED_COORDS["onboarding_continue"])
        time.sleep(1.0)

        # BasicPreferences — set Language = English, Region = United States, then continue
        adb.tap(*SHARED_COORDS["basic_language_field"])
        time.sleep(0.5)
        adb.type_text("English")
        time.sleep(0.8)
        adb.tap(*SHARED_COORDS["basic_dropdown_first"])   # select "English" from results
        time.sleep(0.5)

        adb.tap(*SHARED_COORDS["basic_region_field"])
        time.sleep(0.5)
        adb.type_text("United States")
        time.sleep(0.8)
        adb.tap(*SHARED_COORDS["basic_dropdown_first"])   # select "United States" from results
        time.sleep(0.5)

        # Movie duration — min then max
        adb.tap(*SHARED_COORDS["movie_min_field"])
        time.sleep(0.6)
        adb.tap(*dropdown_option(MOVIE_MIN_OPTIONS, self.MIN_MOVIE_DURATION))
        time.sleep(0.4)

        adb.tap(*SHARED_COORDS["movie_max_field"])
        time.sleep(0.6)
        adb.tap(*dropdown_option(MOVIE_MAX_OPTIONS, self.MAX_MOVIE_DURATION))
        time.sleep(0.4)

        # TV episode duration — min then max
        adb.tap(*SHARED_COORDS["tv_min_field"])
        time.sleep(0.6)
        adb.tap(*dropdown_option(TV_MIN_OPTIONS, self.MIN_TV_DURATION))
        time.sleep(0.4)

        adb.tap(*SHARED_COORDS["tv_max_field"])
        time.sleep(0.6)
        adb.tap(*dropdown_option(TV_MAX_OPTIONS, self.MAX_TV_DURATION))
        time.sleep(0.4)

        # Date range — oldest then most recent
        adb.tap(*SHARED_COORDS["oldest_date_field"])
        time.sleep(0.6)
        adb.tap(*dropdown_option(OLDEST_DATE_OPTIONS, self.OLDEST_DATE))
        time.sleep(0.4)

        adb.tap(*SHARED_COORDS["recent_date_field"])
        time.sleep(0.6)
        adb.tap(*dropdown_option(RECENT_DATE_OPTIONS, self.RECENT_DATE))
        time.sleep(0.4)

        adb.tap(*SHARED_COORDS["onboarding_continue"])
        time.sleep(1.0)

        # GenrePreferences screen
        # --- Prefer mode (default active) ---
        # Tap chips for genres we want to enable
        for genre_name in self.GENRES_TO_ENABLE:
            adb.tap(*genre_chip(genre_name), delay=0.5)

        # Switch to Avoid mode
        adb.tap(*SHARED_COORDS["genre_avoid_button"])
        time.sleep(0.5)

        for genre_name in self.GENRES_TO_DISABLE:
            adb.tap(*genre_chip(genre_name), delay=0.5)

        adb.tap(*SHARED_COORDS["onboarding_continue"])
        time.sleep(1.0)

        # StreamingServices — select all 7 default en-US providers then continue
        for i in range(1, 8):
            adb.tap(*SHARED_COORDS[f"streaming_row_{i}"], delay=0.4)
        adb.tap(*SHARED_COORDS["onboarding_continue"])
        time.sleep(1.0)

        # AccountPrivacy — default is public; just continue
        adb.tap(*SHARED_COORDS["onboarding_continue"])
        time.sleep(1.0)

        # ContentRating — tap the appropriate level on the horizontal track, then continue
        _rating_coord_key = {
            "Kids":   "rating_kids",
            "Family": "rating_family",
            "Teen":   "rating_teen",
            "Mature": "rating_mature",
            "All":    "rating_all",
        }[self.CONTENT_RATING]
        adb.tap(*SHARED_COORDS[_rating_coord_key])
        time.sleep(0.4)
        adb.tap(*SHARED_COORDS["onboarding_continue"])
        time.sleep(1.0)

        # NotificationsSetup — all notifications default to enabled; just continue
        adb.tap(*SHARED_COORDS["onboarding_continue"])
        time.sleep(1.0)

        # ReviewFinish — tap "Finish Setup"
        adb.tap(*SHARED_COORDS["onboarding_finish"])
        time.sleep(2.0)

    # ------------------------------------------------------------------
    # Step 3 — Search, open detail, tap View as Post / Watch Trailer, like
    # Search screen: OutlinedTextField at top, results in a LazyVerticalGrid.
    # Detail screen (PosterDetailScreen): ActionButtonsRow at bottom has
    #   OutlinedButton "View as Post"  |  Button "Watch Trailer"  (side by side)
    # After tapping either, a SingleItemScreen opens — like button is there.
    # ------------------------------------------------------------------

    def _search_and_like(self, adb):
        for item in self.SEARCH_TERMS:
            adb.tap(*SHARED_COORDS["search_tab"])
            time.sleep(0.8)

            adb.tap(*SHARED_COORDS["search_input"])
            time.sleep(0.5)
            adb.type_text(item["query"])
            adb.press_enter()
            time.sleep(2.0)

            # Tap the first result card in the grid
            adb.tap(*SHARED_COORDS["first_search_result"])
            time.sleep(1.5)

            # ActionButtonsRow: left = "View as Post", right = "Watch Trailer"
            if item["view"] == "post":
                adb.tap(*SHARED_COORDS["view_as_post_button"])
            else:
                adb.tap(*SHARED_COORDS["watch_trailer_button"])
            time.sleep(2.0)   # SingleItemScreen opens (may load video)

            # Like the post/trailer in the SingleItemScreen
            adb.tap(*SHARED_COORDS["result_like_button"])
            time.sleep(0.8)

            # Back to search results, then back to search home
            adb.press_back()
            time.sleep(0.6)
            adb.press_back()
            time.sleep(0.5)

    # ------------------------------------------------------------------
    # Step 4 — Home feed: refresh → scroll 10 → not interested → 10 more
    # ------------------------------------------------------------------

    def _home_feed(self, adb, logcat):
        adb.tap(*SHARED_COORDS["home_tab"])
        time.sleep(2.0)
        adb.pull_to_refresh(delay=3.0)

        posts     = logcat.get_feed_posts()
        worst_pos = logcat.find_worst_match_position(posts, self.TARGET_GENRE_IDS)

        # Scroll to worst post (cap at 9 to stay within first 10)
        scrolls_to_worst = min(worst_pos - 1, 9)
        for _ in range(scrolls_to_worst):
            time.sleep(3.0)
            adb.scroll_down(distance=1400, duration_ms=800)

        # Not interested on current card
        adb.swipe_left(540, 1200)
        adb.tap(*SHARED_COORDS["not_interested_confirm"])
        time.sleep(0.8)

        # Finish first 10
        for _ in range(10 - scrolls_to_worst):
            time.sleep(3.0)
            adb.scroll_down(distance=1400, duration_ms=800)

        # 10 more
        for _ in range(10):
            time.sleep(3.0)
            adb.scroll_down(distance=1400, duration_ms=800)

    # ------------------------------------------------------------------
    # Step 5 — Explore feed: 5 trailers, refresh, 5 more
    # ------------------------------------------------------------------

    def _explore_feed(self, adb):
        adb.tap(*SHARED_COORDS["explore_tab"])
        time.sleep(2.0)

        for _ in range(5):
            time.sleep(3.0)
            adb.scroll_down(distance=1400, duration_ms=800)

        adb.pull_to_refresh(delay=2.5)

        for _ in range(5):
            time.sleep(3.0)
            adb.scroll_down(distance=1400, duration_ms=800)

    # ------------------------------------------------------------------
    # Step 6 — Account deletion (off-camera)
    # Path: Settings tab → "Account Settings" row →
    #       AccountSettingsScreen → "Delete Account" row (Danger Zone) →
    #       Dialog 1: type password + tap "Continue" →
    #       Dialog 2: tap "Delete"
    # ------------------------------------------------------------------

    def _delete_account(self, adb):
        adb.tap(*SHARED_COORDS["settings_tab"])
        time.sleep(1.2)

        # "Account Settings" menu row in the main settings list
        adb.tap(*SHARED_COORDS["settings_account_row"])
        time.sleep(1.0)

        # "Delete Account" row in the Danger Zone card
        adb.tap(*SHARED_COORDS["delete_account_button"])
        time.sleep(0.8)

        # Dialog 1 — enter password then tap "Continue"
        adb.tap(*SHARED_COORDS["delete_password_field"])
        adb.type_text(ACCOUNT_PASSWORD)
        time.sleep(0.4)
        adb.tap(*SHARED_COORDS["delete_dialog_continue"])
        time.sleep(0.8)

        # Dialog 2 — "Are you absolutely sure?" → tap "Delete"
        adb.tap(*SHARED_COORDS["delete_final_confirm"])
        time.sleep(2.0)
