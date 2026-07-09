import time
from choreography.base import Choreography
from config import SHARED_COORDS, genre_coord


class AnimeFeedChoreography(Choreography):

    name         = "anime_feed"
    genre_prompt = "Anime"

    # TMDB genre IDs: Animation=16, Action=28, Adventure=12
    TARGET_GENRE_IDS = {16, 28, 12}

    # Genre toggle indices in the preferences list (0-indexed).
    # Update these after mapping the first genre toggle with Pointer Location.
    GENRES_TO_ENABLE  = [2, 0, 1]   # Animation, Action, Adventure
    GENRES_TO_DISABLE = [5, 7]      # Family (already on), Romance

    def execute(self, adb, logcat):

        # ------------------------------------------------------------------
        # SHOT 01 — Settings: key in genre/decade/runtime/rating
        # ------------------------------------------------------------------
        adb.tap(*SHARED_COORDS["settings_tab"])
        time.sleep(1.2)

        adb.tap(*SHARED_COORDS["settings_genre_row"])
        time.sleep(1.0)

        for index in self.GENRES_TO_ENABLE:
            adb.tap(*genre_coord(index), delay=0.4)

        for index in self.GENRES_TO_DISABLE:
            adb.tap(*genre_coord(index), delay=0.4)

        adb.press_back()
        time.sleep(0.6)

        # ------------------------------------------------------------------
        # SHOT 02 — Training beat
        # a. Navigate to feed and let it load so Ktor logs the response
        # ------------------------------------------------------------------
        adb.tap(*SHARED_COORDS["home_tab"])
        time.sleep(2.5)   # feed load + Ktor logs response body

        # b & c. Parse logcat to find the least on-niche post
        post_genres = logcat.get_feed_post_genres()
        worst_pos   = logcat.find_worst_match_position(post_genres, self.TARGET_GENRE_IDS)

        # d. Scroll to the worst-match post and swipe it away
        for _ in range(worst_pos - 1):
            adb.scroll_down(distance=900, duration_ms=600, delay=0.8)

        mid_card_y = 1200   # vertical centre of a visible post card
        adb.swipe_left(540, mid_card_y, delay=0.6)

        # e. Confirm the Not Interested dialog
        adb.tap(*SHARED_COORDS["not_interested_confirm"])
        time.sleep(0.6)

        # f. Like 2–3 on-niche posts
        adb.scroll_to_top()
        time.sleep(0.8)

        for _ in range(3):
            adb.tap(*SHARED_COORDS["like_button"])
            time.sleep(1.2)   # let the like animation land on screen
            adb.scroll_down(distance=900, duration_ms=700, delay=0.8)

        # ------------------------------------------------------------------
        # SHOT 03 — Pull to refresh (signals the feed updated)
        # ------------------------------------------------------------------
        adb.scroll_to_top()
        time.sleep(0.5)
        adb.pull_to_refresh(delay=2.5)

        # ------------------------------------------------------------------
        # SHOT 04 — Payoff scroll: pause on each trailer 3s before moving on
        # ------------------------------------------------------------------
        for _ in range(6):
            time.sleep(3.0)
            adb.scroll_down(distance=1400, duration_ms=800, delay=0.5)

        # ------------------------------------------------------------------
        # Account deletion runs here but recording stops in auto_capture.py
        # before this point is reached in the final cut.
        # Implement deletion taps here when ready.
        # ------------------------------------------------------------------
