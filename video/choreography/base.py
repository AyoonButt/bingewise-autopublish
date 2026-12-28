"""
base.py — generic execute() used by every lookbook niche.

All UI interaction is text-based via ADBController.tap_text / tap_content_desc /
tap_nav_item — no coordinate mapping required.  Scroll gestures use safe
centre-of-screen defaults that work on any portrait device.

Shot sequence
─────────────
1  Account creation       — old app: signup form → register; new app: cold start
                            opens the Welcome wizard (mood tiles) and account is
                            created from the "Save these picks" overlay at the end
2  Onboarding wizard      — v2: Welcome (mood tiles) → Region/Language → Content
                            Rating → Streaming Providers → Stay Connected → Vibe
                            Check → Taste Calibration → Recommended For You
                            (legacy fallback: BasicPreferences → StreamingServices →
                            GenrePreferences → ContentRating → NotificationsSetup →
                            AccountPrivacy → ReviewFinish); configures the account
                            only, NEVER recorded
3  Search & like          — one or two SEARCH_TERMS items: search → detail → like
4  Training pathway       — off-camera only, see _run_training(): like+save on-niche
                            posts, Not Interested on others, seed trailer signal
5  Recording pathway      — on-camera, see _run_recording():
                            [recording starts here — feed clip]
                            Home feed (10 posts), Explore feed (10 trailers)
                            [recording stops here — feed clip]
6  Account deletion       — Settings → Account Settings → Delete Account (off-camera)

One raw clip comes off the device per run (the feed clip) — auto_capture.py
prepends the pre-built per-niche hook clip (video/mockup/capture_hooks.py) to it and
concatenates them into one file before it lands in incoming_videos/, so
everything downstream of that (watcher.py, ffmpeg_processor) still only ever
sees a single raw video.
"""

import logging
import time
from abc import ABC

from config import ACCOUNT_EMAIL_DOMAIN, ACCOUNT_PASSWORD
from shared.moods import (
    MAX_MOODS,
    MOOD_CATALOG,
    MOOD_LABELS,
    mood_genre_ids,
    normalize_mood_ids,
)

log = logging.getLogger(__name__)


class Choreography(ABC):

    # ── Canonical capture type (legacy type1..type5 accepted) ─────────
    CAPTURE_TYPE: str = "reaction_reveal"
    name:             str
    genre_prompt:     str
    TARGET_GENRE_IDS: set

    GENRES_TO_ENABLE:  list   # e.g. ["Science Fiction", "Thriller", "Action"]
    GENRES_TO_DISABLE: list   # e.g. ["Family", "Romance"]
    MOODS:             list = []   # welcome mood tile ids (shared.moods, max 3)
    VIBE_LIKE_KEYWORDS:  list = []
    VIBE_AVOID_KEYWORDS: list = []
    SEARCH_TERMS:      list   # [{"query": str, "view": "post"|"trailer"}, ...]

    # BasicPreferences duration/date dropdowns — exact label strings from the app
    MIN_MOVIE_DURATION: str = "Any length"
    MAX_MOVIE_DURATION: str = "Any length"
    MIN_TV_DURATION:    str = "Any length"
    MAX_TV_DURATION:    str = "Any length"
    OLDEST_DATE:        str = "Any Date"
    RECENT_DATE:        str = "Any Date"

    # ContentRating screen — one of: "Kids" | "Family" | "Teen" | "Mature" | "All"
    CONTENT_RATING: str = "All"

    # StreamingServices screen — (display_name, contains_fallback) pairs in priority order.
    # The order here defines both the selection sequence and the desired reorder priority.
    STREAMING_SERVICES: list = [
        ("Netflix",             None),
        ("Amazon Prime Video",  "Amazon Prime"),
        ("Disney Plus",         "Disney"),
        ("Hulu",                None),
        ("Apple TV Plus",       None),
    ]

    # Services to add via the "Add Other Services" search field — for services not in the
    # top-7 popular list (e.g. Crunchyroll, Peacock, Paramount+).  Each entry is a search
    # term typed into the field; the first matching result row is tapped.  These are appended
    # after the popular selections in the "Your Services" reorder list.
    ADDITIONAL_SUBSCRIPTIONS: list = []

    def __init__(self):
        # Elapsed-seconds-since-feed-recording-started for a few key moments
        # (home_start, explore_start) — read by auto_capture.py after execute()
        # returns to build the marker sidecar that drives transition/audio-cue
        # timing for niches with a full edit script.
        self.capture_markers: dict = {}
        self._feed_recording_start = None
        self.MOODS = normalize_mood_ids(getattr(self, "MOODS", None))
        self.MOOD_GENRE_IDS = mood_genre_ids(self.MOODS)
        # Welcome moods join preferred genres in the app; include them in the
        # on-device training target set too.
        target = set(getattr(self, "TARGET_GENRE_IDS", set()) or set())
        self.TARGET_GENRE_IDS = target | set(self.MOOD_GENRE_IDS)
        self._deferred_account = False

    def _mark_feed(self, key: str):
        if self._feed_recording_start is not None:
            self.capture_markers[key] = time.time() - self._feed_recording_start

    # ── Entry point ────────────────────────────────────────────────────

    def execute(self, adb, logcat):
        adb.clear_app_data()
        adb.launch_app()
        time.sleep(3.0)

        self._create_account(adb)
        self._setup_onboarding(adb)
        self._search_and_like(adb)

        self._run_training(adb, logcat)
        self._run_recording(adb)

        self._delete_account(adb)

    # ── Training pathway (off-camera only) ─────────────────────────────
    # Isolated from recording on purpose: nothing in this method ever calls
    # adb.start_recording()/stop_recording(), so training can never end up
    # in a raw capture no matter how the recording pathway changes.

    def _run_training(self, adb, logcat):
        self._home_feed_training(adb, logcat)
        self._explore_feed_training(adb, logcat)

        # Reload both feeds one more time here, still off-camera, so the recording
        # pathway starts from a fresh feed load instead of wherever training happened
        # to leave the scroll position - which could be sitting right on an ad, or
        # just stale. Home first since it's recorded first.
        if not adb.tap_nav_item("Home"):
            adb.tap_text("Home")
        time.sleep(2.5)
        adb.dismiss_coachmark_if_present()

        if not adb.tap_nav_item("Explore"):
            adb.tap_text("Explore")
        time.sleep(2.5)
        adb.dismiss_coachmark_if_present()

    # ── Recording pathway (on-camera, feed clip) ───────────────────────
    # Isolated on purpose: the only place that brackets the feed portion of
    # the capture. Onboarding no longer records footage — it only configures
    # the account, so the reel goes straight from the hook into the feeds.

    def _run_recording(self, adb):
        adb.start_recording()
        self._feed_recording_start = time.time()

        # Both feeds are now niche-sharp from the training pathway.
        self._home_feed_record(adb)
        self._explore_feed_record(adb)

        adb.stop_recording()

    # ── Step 1: Account creation ───────────────────────────────────────
    # LoginScreen → tap "Sign Up" → RegisterScreen (5 fields + ToS checkbox)
    # → "Create Account" button

    def _create_account(self, adb):
        ts    = int(time.time())
        email = f"bw{ts}@{ACCOUNT_EMAIL_DOMAIN}"
        uname = f"bwdemo{ts}"
        # Kept for later API steps (watchlist seeding, API delete) that need to
        # act as the same account the UI just created.
        self._capture_credentials = (uname, ACCOUNT_PASSWORD)
        self._capture_email = email

        # New mobile app cold-start opens directly on the Welcome screen (mood
        # picker) as a guest; the account is created from the "Save these picks"
        # overlay on Recommended For You at the end of the wizard.
        if (adb.wait_for_text("What sounds good tonight?", timeout=1.5)
                or adb.wait_for_text(MOOD_LABELS["laugh"], timeout=0.8)):
            log.info("New onboarding welcome detected — account creation deferred to Recommended For You")
            self._deferred_account = True
            return

        # Tap Sign Up and verify Register screen loaded.
        # find_and_tap shares a single dump_ui() root across both the find and the tap,
        # avoiding the double-dump race where a second dump_ui() call misses "Sign Up"
        # (reproduced: consecutive dumps within ~0.1s can return different accessibility trees).
        # Detection uses "Create Account" (standalone Text heading on RegisterScreen) because
        # "Full Name" is an OutlinedTextField label merged into content-desc, not a text= node.
        for attempt in range(3):
            coord, _ = adb.find_and_tap(text="Sign Up", timeout=12.0)
            if coord is None:
                # "Sign Up" not on screen — may already be on Register from a previous tap
                if adb.wait_for_text("Create Account", timeout=3.0):
                    break
                raise RuntimeError("Sign Up not on screen and Register screen not found")
            if adb.wait_for_text("Create Account", timeout=8.0):
                break
            log.warning("Sign Up tap attempt %d: Register screen not confirmed", attempt + 1)
        else:
            raise RuntimeError("Register screen did not appear after 3 Sign Up tap attempts")

        # Compose does not auto-focus fields on screen entry, so tap the first field.
        # OutlinedTextField labels appear as content-desc (merged semantics); fall back
        # to text match, then to first EditText on screen if neither resolves.
        if not adb.tap_content_desc("Full Name", timeout=5.0):
            if not adb.tap_text("Full Name", timeout=5.0):
                adb.tap_first_edittext()
        time.sleep(0.5)

        # Sequence: Full Name →Next→ Username →Next→ Email →Next→
        #           Password →Next→ Confirm Password →Done→ (keyboard closes)
        adb.type_text("Alex Rivera");    adb.press_ime_action()   # → Username
        adb.type_text(uname);           adb.press_ime_action()   # → Email
        adb.type_text(email);           adb.press_ime_action()   # → Password
        adb.type_text(ACCOUNT_PASSWORD); adb.press_ime_action()  # → Confirm Password
        adb.type_text(ACCOUNT_PASSWORD)
        # Use BACK (not Done/keyevent-66) to close the keyboard.
        # ImeAction.Done calls clearFocus() which on this device transfers focus to
        # Full Name and keeps the keyboard open, putting the checkbox behind it.
        # BACK closes the keyboard without triggering that callback.
        adb.dismiss_keyboard()   # keyboard is showing here — BACK closes it safely
        time.sleep(1.0)

        # Scroll down to reveal the I-agree checkbox and Create Account button
        adb.scroll_down(distance=700, duration_ms=1200)
        time.sleep(0.6)

        # I agree — checkbox has no text/desc, found by class
        adb.tap_checkbox()
        time.sleep(0.4)

        # Two "Create Account" nodes exist: the screen title (top) and the button (bottom).
        # n=1 picks the button; tap_text retries for up to its timeout so network latency is fine.
        adb.tap_text("Create Account", n=1, timeout=12.0)
        time.sleep(3.5)   # wait for server + navigation

    # ── Step 2: Onboarding wizard ──────────────────────────────────────
    # Welcome → BasicPreferences → StreamingServices → GenrePreferences →
    # ContentRating → NotificationsSetup → AccountPrivacy → ReviewFinish

    def _setup_onboarding(self, adb):
        # Current mobile app: Welcome is the mood picker ("What sounds good
        # tonight?"). Older builds showed a "Start Personalization" welcome.
        if (adb.wait_for_text("What sounds good tonight?", timeout=2.0)
                or adb.wait_for_text(MOOD_LABELS["laugh"], timeout=1.0)):
            self._setup_onboarding_v2(adb)
            return

        # ── Legacy Welcome ──
        adb.wait_for_text("Start Personalization")
        adb.tap_text("Start Personalization");  time.sleep(1.0)

        # ── BasicPreferences ──
        # Screen order (SetupComponent.kt):
        #   Welcome → BasicPreferences → StreamingServices → GenrePreferences
        #   → ContentRating → NotificationsSetup → AccountPrivacy → ReviewFinish
        #
        # Language and Region are pre-filled from device locale — skip them.
        #
        # Duration pickers are ExposedDropdownMenuBox widgets.  The trigger is the
        # OutlinedTextField that shows the current display text ("Any length").
        # All four start as "Any length"; we process them left→right, top→bottom.
        # idx counts how many fields BEFORE the current one still show "Any length"
        # (unchanged fields stay in the list, so later taps must offset by that count).
        idx = 0
        for val in [self.MIN_MOVIE_DURATION, self.MAX_MOVIE_DURATION,
                    self.MIN_TV_DURATION,    self.MAX_TV_DURATION]:
            if val != "Any length":
                # Tap the nth "Any length" EditText to open its dropdown, then pick
                adb.tap_text("Any length", n=idx);  time.sleep(0.4)
                adb.tap_text(val);                   time.sleep(0.5)
                # After setting, this slot is no longer "Any length" — idx unchanged
            else:
                idx += 1  # field stays default; shift offset for subsequent finds

        # Scroll once to reveal the date range card and the Next button.
        # Available oldest options: "Any Date", "1900","1950","1970","1980","1990",
        #                           "2000","2010","2015","2020"
        # Available recent options: "Any Date","Up to Today","2030","2025","2024",
        #                           "2023","2020","2015","2010"
        adb.scroll_down();  time.sleep(0.5)
        date_idx = 0
        for val, default in [(self.OLDEST_DATE, "Any Date"),
                             (self.RECENT_DATE, "Any Date")]:
            if val != default:
                adb.tap_text("Any Date", n=date_idx);  time.sleep(0.4)
                adb.tap_text(val);                      time.sleep(0.5)
            else:
                date_idx += 1

        adb.tap_text("Next");  time.sleep(1.5)

        # ── StreamingServices ──
        # Checkboxes for the user's existing subscriptions. Not recorded —
        # onboarding configures the account only; the reel footage starts at
        # the home/explore feeds (see _run_recording).

        # The top-7 providers are loaded from the JustWatch API (region-specific).
        # In US: Netflix, Amazon Prime Video, Disney Plus, Apple TV Plus, Apple TV,
        #        fuboTV, Hulu — exact names may vary; try exact then partial fallback.
        # Wait for the API response before tapping; it can take a few seconds on first
        # launch.
        adb.wait_for_text("Netflix", timeout=12.0);  time.sleep(0.3)

        # Tap popular service checkboxes first — they are at the top of the page
        # and visible without any scrolling.  Between each tap we sleep to let
        # the checkbox state + ripple settle before the next dump.
        for service, fallback in self.STREAMING_SERVICES:
            found = adb.tap_text(service, timeout=8, delay=0.5)
            if not found and fallback:
                adb.tap_text(fallback, contains=True, timeout=5, delay=0.5)
            time.sleep(0.4)

        # The "Add Other Services" search card sits below the popular card which
        # fills the entire viewport (7 rows ≈ screen height).  uiautomator only
        # captures on-screen nodes, so the search field is invisible to tap_content_desc
        # until we scroll it into view.  One scroll_down brings the card on screen;
        # scroll_to_bottom() at the end shows the reorder list — two forward scrolls total.
        if self.ADDITIONAL_SUBSCRIPTIONS:
            adb.scroll_down(distance=800);  time.sleep(0.5)
        for service_name in self.ADDITIONAL_SUBSCRIPTIONS:
            if not adb.tap_content_desc("Search for streaming service", timeout=4.0):
                adb.tap_first_edittext(timeout=4)
            time.sleep(0.8)   # wait for keyboard to fully open

            # Commit text directly then immediately close the keyboard. Closing severs
            # Samsung keyboard's IME connection before it can show or commit any
            # autocorrect suggestion. Search results (LazyColumn) stay visible.
            adb.type_text(service_name)
            time.sleep(0.2)
            adb.close_keyboard_if_visible()
            time.sleep(0.5)

            if not adb.tap_text(service_name, contains=True, n=1, timeout=5.0):
                log.warning("Additional subscription not found in search: %s", service_name)
                adb.clear_focused_edittext()
                adb.close_keyboard_if_visible()
            else:
                adb.close_keyboard_if_visible()
            time.sleep(0.5)

        # One outer scroll brings the inner ReorderableList into view (its top lands ~y=1048).
        # Reorder first while all items are visible at position 0, then a single inner-list
        # swipe (y=1700→1100) scrolls the list to reveal Crunchyroll; the excess fling
        # carries the outer page the remaining distance to its true bottom.
        adb.scroll_down();  time.sleep(0.5)
        service_order = [name for name, _ in self.STREAMING_SERVICES]
        adb.reorder_list_items(service_order)
        adb.swipe(540, 1700, 540, 1100, duration_ms=1200, delay=0.3)
        adb.tap_text("Next");  time.sleep(1.0)

        # ── GenrePreferences ──
        # Available chips (hardcoded in app):
        #   Action, Adventure, Animation, Comedy, Crime, Documentary, Drama, Family,
        #   Fantasy, History, Horror, Music, Mystery, Romance, Science Fiction,
        #   TV Movie, Thriller, War, Western
        # After each chip tap, the chip is removed from the FlowRow and appended to the
        # selected-list below — wait for recomposition before tapping the next one.
        adb.wait_for_text("Action", timeout=8.0);  time.sleep(0.3)
        for genre in self.GENRES_TO_ENABLE:
            if not adb.tap_text(genre, timeout=6, delay=0.5):
                log.warning("Genre chip not found: %s", genre)
            time.sleep(0.4)   # recomposition after chip removal

        if self.GENRES_TO_DISABLE:
            adb.tap_text("Avoid", delay=0.5);  time.sleep(1.0)  # mode-switch animation
            for genre in self.GENRES_TO_DISABLE:
                if not adb.tap_text(genre, timeout=6, delay=0.5):
                    log.warning("Avoid genre chip not found: %s", genre)
                time.sleep(0.4)

        # One outer scroll brings the genre reorder list into view. Reorder first while
        # items are at position 0, then swipe the inner list to browse all genres.
        adb.scroll_down();  time.sleep(0.5)
        if self.GENRES_TO_ENABLE:
            adb.reorder_list_items(self.GENRES_TO_ENABLE)
        adb.swipe(540, 1700, 540, 1100, duration_ms=1200, delay=0.3)
        adb.tap_text("Next");  time.sleep(1.0)

        # ── ContentRating ──
        # Levels: Kids (Ages 0+) | Family (Ages 7+) | Teen (Ages 13+) |
        #         Mature (Ages 17+) | All (No filter)
        # The labels are clickable Column composables shown as text nodes.
        # "All" appears twice (option + selected-indicator card); n=0 gets the option.
        adb.tap_text(self.CONTENT_RATING, n=0);  time.sleep(0.4)
        adb.scroll_to_bottom();  time.sleep(0.5)
        adb.tap_text("Next");    time.sleep(1.0)

        # ── NotificationsSetup — defaults are fine ──
        # Single scroll_down (not scroll_to_bottom) — the notification toggles fit
        # within one swipe and scroll_to_bottom fires a second confirmatory swipe.
        adb.scroll_down();  time.sleep(0.5)
        adb.tap_text("Next");    time.sleep(1.0)

        # ── AccountPrivacy — defaults are fine ──
        adb.scroll_down();  time.sleep(0.5)
        adb.tap_text("Next");    time.sleep(1.0)

        # ── ReviewFinish ──
        adb.tap_text("Finish Setup");  time.sleep(2.5)

    # ── Step 2b: Current mobile onboarding v2 (with welcome moods) ─────
    def _setup_onboarding_v2(self, adb):
        """Welcome (mood tiles) → Region/Language → Content Rating →
        Streaming Providers → Stay Connected → Vibe Check → Taste Calibration
        → Recommended For You (account creation overlay)."""
        self._step_welcome_moods(adb)

        if adb.wait_for_text("Where are you watching from?", timeout=10.0):
            adb.tap_text("Next", timeout=5.0);  time.sleep(1.2)
        else:
            log.warning("Region/Language screen not confirmed after welcome")

        if adb.wait_for_text("Content Rating", timeout=10.0):
            if not adb.tap_text(self.CONTENT_RATING, n=0, timeout=4.0):
                log.warning("Content rating option not found: %s", self.CONTENT_RATING)
            time.sleep(0.4)
            adb.tap_text("Next", timeout=5.0);  time.sleep(1.2)
        else:
            log.warning("Content Rating screen not confirmed")

        if adb.wait_for_text("What do you watch on?", timeout=10.0):
            for service in self.STREAMING_SERVICES:
                if not adb.tap_text(service, timeout=5.0, delay=0.4):
                    log.warning("Streaming provider tile not found: %s", service)
                time.sleep(0.3)
            for name in self.ADDITIONAL_SUBSCRIPTIONS:
                if (adb.tap_text("Add another service", timeout=3.0)
                        or adb.tap_content_desc("Add another service", timeout=2.0)
                        or adb.tap_first_edittext(timeout=2.0)):
                    adb.type_text(name)
                    time.sleep(1.8)
                    if not adb.tap_text(name, contains=True, timeout=5.0):
                        log.warning("Additional provider not found in search: %s", name)
                    adb.close_keyboard_if_visible()
                    time.sleep(0.4)
            adb.tap_text("Next", timeout=5.0);  time.sleep(1.2)
        else:
            log.warning("Streaming Providers screen not confirmed")

        if adb.wait_for_text("Stay Connected", timeout=10.0):
            self._dismiss_notification_permission(adb)
            if not adb.tap_text("Start Watching", timeout=4.0):
                adb.tap_text("Next", timeout=4.0)
            time.sleep(1.0)
            self._dismiss_notification_permission(adb)
        else:
            log.warning("Stay Connected screen not confirmed")

        if adb.wait_for_text("Love it", timeout=12.0) or adb.wait_for_text("Vibe Check", timeout=2.0):
            self._step_vibe_check_v2(adb)
        else:
            log.warning("Vibe Check screen not confirmed")

        adb.wait_for_text("Calibrating your taste", timeout=10.0)
        if not adb.wait_for_text("Recommended for you", timeout=25.0):
            adb.wait_for_text("Save these picks", timeout=10.0)
        time.sleep(1.5)

        if self._deferred_account:
            self._complete_account_v2(adb)

    def _step_welcome_moods(self, adb):
        """Select configured welcome mood tiles and tap Continue."""
        if adb.wait_for_text("Resume setup", timeout=0.8):
            log.info("Welcome: resume setup available — resuming saved wizard")
            adb.tap_text("Resume setup", timeout=4.0)
            time.sleep(1.2)
            self.capture_markers["welcome_resumed"] = True
            return

        selected: list = []
        for mood_id in self.MOODS[:MAX_MOODS]:
            label = MOOD_LABELS[mood_id]
            if (adb.tap_text(label, timeout=3.0, delay=0.4)
                    or adb.tap_content_desc(label, timeout=1.5, delay=0.4)):
                selected.append(mood_id)
                time.sleep(0.3)
            else:
                log.warning("Welcome mood tile not found: %s (%s)", label, mood_id)
        self.capture_markers["welcome_moods"] = ",".join(selected)
        self.capture_markers["welcome_mood_labels"] = ",".join(
            MOOD_CATALOG[m]["label"] for m in selected)
        self.capture_markers["welcome_mood_genres"] = ",".join(
            str(g) for g in mood_genre_ids(selected))
        if selected:
            log.info("Welcome moods selected: %s -> genres %s",
                     selected, mood_genre_ids(selected))

        if not adb.tap_text("Continue", timeout=4.0):
            if not adb.tap_text("Continue (", contains=True, timeout=1.5):
                log.warning("Welcome Continue CTA not found")
        time.sleep(1.2)

    @staticmethod
    def _dismiss_notification_permission(adb):
        for label in ("Don’t allow", "Don't allow", "Allow", "Not now"):
            if adb.tap_text(label, timeout=0.4, delay=0.3):
                return True
        return False

    def _step_vibe_check_v2(self, adb):
        """Play the onboarding Vibe Check deck (Love it / Skip / Not for me)
        using the niche keyword policy, without logcat."""
        deadline = time.time() + 90
        actions = 0
        liked = 0
        avoid = [k.lower() for k in self.VIBE_AVOID_KEYWORDS]
        like_kw = [k.lower() for k in self.VIBE_LIKE_KEYWORDS]
        while time.time() < deadline and actions < 20:
            root = adb.dump_ui()
            parts = []
            for node in root.iter("node"):
                for attr in ("text", "content-desc"):
                    val = node.get(attr)
                    if val:
                        parts.append(val)
            blob = " ".join(parts)
            if "Love it" not in blob:
                break
            low = blob.lower()
            if any(k in low for k in avoid):
                decision = "dislike"
            elif any(k in low for k in like_kw):
                decision = "like"
            elif liked == 0 and actions >= 4:
                decision = "like"
            else:
                decision = "skip"
            label = {"like": "Love it", "dislike": "Not for me", "skip": "Skip"}[decision]
            if not adb.tap_text(label, timeout=3.0, delay=0.5):
                log.warning("Vibe action failed: %s", label)
                break
            if decision == "like":
                liked += 1
            actions += 1
            time.sleep(0.7)
        # Empty deck state exposes a Continue button; otherwise the last
        # decision auto-advances to calibration.
        if adb.tap_text("Continue", timeout=1.0, delay=0.4):
            time.sleep(0.8)
        self.capture_markers["vibe_liked_count"] = liked
        log.info("Vibe Check complete: %d action(s), %d like(s)", actions, liked)

    def _complete_account_v2(self, adb):
        """Create the throwaway account from Recommended For You's overlay."""
        username, password = self._capture_credentials
        email = getattr(self, "_capture_email", None) or f"bw{int(time.time())}@{ACCOUNT_EMAIL_DOMAIN}"

        if not adb.wait_for_text("Save these picks", timeout=20.0):
            log.warning("Recommended For You 'Save these picks' not found")
        time.sleep(1.5)
        if not adb.tap_text("Save these picks", timeout=6.0):
            log.warning("Could not tap 'Save these picks'")
        adb.wait_for_text("Create account", timeout=8.0)
        if not adb.tap_text("Create account", timeout=5.0):
            log.warning("Could not tap 'Create account' on save overlay")
        adb.wait_for_text("Create Account", timeout=8.0)

        if not adb.tap_content_desc("Full Name", timeout=5.0):
            if not adb.tap_text("Full Name", timeout=3.0):
                adb.tap_first_edittext(timeout=4.0)
        time.sleep(0.5)
        adb.type_text("Alex Rivera");    adb.press_ime_action()
        adb.type_text(username);         adb.press_ime_action()
        adb.type_text(email);            adb.press_ime_action()
        adb.type_text(password);         adb.press_ime_action()
        adb.type_text(password)
        adb.dismiss_keyboard()
        time.sleep(0.8)
        adb.scroll_down(distance=700, duration_ms=1200)
        time.sleep(0.5)
        adb.tap_checkbox()
        time.sleep(0.3)
        adb.tap_text("Create Account", n=1, timeout=10.0)
        time.sleep(4.0)
        self._deferred_account = False
        log.info("Account created from Recommended For You overlay")

    # ── Step 3: Search and like ────────────────────────────────────────
    # For each SEARCH_TERMS entry: navigate to Search tab → type query →
    # tap first result → "View as Post" or "Watch Trailer" → like → back × 2

    def _search_and_like(self, adb):
        for item in self.SEARCH_TERMS:
            # Navigate to Search tab (bottom nav — pick highest-Y match)
            if not adb.tap_nav_item("Search"):
                adb.tap_text("Search")
            time.sleep(0.8)
            adb.dismiss_coachmark_if_present()

            # Clear any previous query.  The "Clear search" IconButton (content-desc =
            # "Clear search") is only present when the field is non-empty — silently
            # fails on first iteration when the field is already blank.
            adb.tap_content_desc("Clear search", timeout=1.0)
            time.sleep(0.3)

            # Focus the search EditText and type the new query
            adb.tap_first_edittext(timeout=4)
            time.sleep(0.4)
            adb.type_text(item["query"])
            adb.press_enter()
            time.sleep(2.0)

            # Tap first result card
            adb.tap_first_result(item["query"])
            time.sleep(2.5)

            # Detail screen (PosterDetailScreen): "View as Post" / "Watch Trailer"
            # buttons only render when hasVideo=True — wait up to 15s for API load.
            if item["view"] == "post":
                if not adb.tap_text("View as Post", timeout=15.0):
                    log.warning("'View as Post' button not found for: %s", item["query"])
                time.sleep(3.0)   # API call to create post + navigation to HomeScreen
                # PostCard Like button has contentDescription = "Like"
                if not adb.tap_content_desc("Like", timeout=8.0):
                    log.warning("Like button not found for post: %s", item["query"])
            else:
                if not adb.tap_text("Watch Trailer", timeout=15.0):
                    log.warning("'Watch Trailer' button not found for: %s", item["query"])
                # Wait for SingleTrailerView — mute button confirms screen has loaded
                adb.wait_for_stable_element(content_desc="Mute", timeout=15.0)
                time.sleep(1.0)
                # Like button has contentDescription="Like" once app is rebuilt with
                # the updated SingleTrailerActionButton; fall back to position if not.
                # n=0 was Comment (wrong); Like is the next button up so n=1.
                if not adb.tap_content_desc("Like", timeout=3.0):
                    if not adb.tap_bottom_right_icon(n=1, timeout=5.0):
                        log.warning("Trailer like button not found for: %s", item["query"])
            time.sleep(0.8)

            adb.press_back();  time.sleep(0.6)
            adb.press_back();  time.sleep(0.5)

    # ── Step 4: Home feed training (off-camera) ───────────────────────
    # Like + save every on-niche post, swipe Not Interested on every off-niche post.
    # Both signals together push the algorithm hard toward the target niche so the
    # on-camera feed is already focused before recording starts.

    def _home_feed_training(self, adb, logcat):
        if not adb.tap_nav_item("Home"):
            adb.tap_text("Home")
        time.sleep(3.0)
        adb.dismiss_coachmark_if_present()

        posts = logcat.get_feed_posts()

        if posts:
            for post in posts[:10]:
                if set(post["genreIds"]) & self.TARGET_GENRE_IDS:
                    # On-niche — positive signal: like
                    adb.tap_content_desc("Like", timeout=3.0)
                    time.sleep(3.0)
                    adb.scroll_down()
                else:
                    # Off-niche — negative signal: Not Interested (next post slides in, no scroll)
                    adb.swipe_left(540, 1200)
                    time.sleep(0.5)
                    if not adb.tap_text("Mark as Not Interested", timeout=4):
                        log.warning("'Mark as Not Interested' not found — skipping")
                    time.sleep(0.8)
        else:
            log.warning("No feed posts from logcat — fallback: swipe at position 5")
            for _ in range(4):
                time.sleep(3.0)
                adb.scroll_down()
            adb.swipe_left(540, 1200)
            time.sleep(0.5)
            adb.tap_text("Mark as Not Interested", timeout=4)
            time.sleep(0.8)
            for _ in range(5):
                time.sleep(3.0)
                adb.scroll_down()

    # ── Step 5: Explore feed training (off-camera) ────────────────────
    # Like the first 10 trailers the app surfaces, but only the on-niche ones —
    # mirrors the Home feed training gate so off-niche trailers don't get
    # reinforced just because they showed up. Trailer interactions are tracked
    # separately from post interactions, so this pass seeds the trailer signal
    # independently.

    def _like_current_trailer(self, adb):
        # contentDescription is empty on every action icon here (confirmed live
        # on-device), so tap_content_desc("Like") never matches and this always
        # falls through to the positional fallback. This is the Explore feed's
        # trailer view, a different screen from the SingleTrailerView reached via
        # search-and-like — its action column sits higher on screen (Like/Comment
        # centers around y=1023/1203), below tap_bottom_right_icon's default
        # min_y=1300 threshold, which silently excluded them and made n=0 resolve
        # to Save instead of Like. min_y=900 includes the true topmost icon
        # (confirmed live: it's the heart/Like button) as n=0.
        if not adb.tap_content_desc("Like", timeout=3.0):
            if not adb.tap_bottom_right_icon(n=0, timeout=5.0, min_y=900):
                log.warning("Trailer like button not found")

    def _explore_feed_training(self, adb, logcat):
        if not adb.tap_nav_item("Explore"):
            adb.tap_text("Explore")
        time.sleep(2.0)
        adb.dismiss_coachmark_if_present()

        trailers = logcat.get_feed_posts()
        if trailers:
            for trailer in trailers[:5]:
                if set(trailer["genreIds"]) & self.TARGET_GENRE_IDS:
                    self._like_current_trailer(adb)
                time.sleep(3.0)
                adb.scroll_down()
        else:
            log.warning("No trailers from logcat — fallback: liking blind")
            for _ in range(5):
                self._like_current_trailer(adb)
                time.sleep(3.0)
                adb.scroll_down()

        # Refresh to get the next batch
        if not adb.tap_nav_item("Explore"):
            adb.tap_text("Explore")
        time.sleep(2.5)
        adb.dismiss_coachmark_if_present()

        trailers = logcat.get_feed_posts()
        if trailers:
            for trailer in trailers[:5]:
                if set(trailer["genreIds"]) & self.TARGET_GENRE_IDS:
                    self._like_current_trailer(adb)
                time.sleep(3.0)
                adb.scroll_down()
        else:
            log.warning("No trailers from logcat — fallback: liking blind")
            for _ in range(5):
                self._like_current_trailer(adb)
                time.sleep(3.0)
                adb.scroll_down()

    # ── Ad avoidance (on-camera) ────────────────────────────────────────
    # Ads are inserted into both feeds every AD_FREQUENCY items (client-side,
    # position isn't guaranteed to line up with a fixed scroll count — a prior
    # version of _explore_feed_record assumed the ad always landed on a fixed
    # page and that assumption drifted, letting ads slip into recordings).
    # Real ads show a "Sponsored" label; the ad-loading placeholder shows "Ad"
    # (exact match only — "contains" would false-positive on ordinary titles/
    # descriptions that happen to contain those letters, e.g. "Gladiator").

    def _is_ad_on_screen(self, adb):
        return adb.wait_for_text("Sponsored", timeout=0.5) or adb.wait_for_text("Ad", timeout=0.5)

    def _skip_ads(self, adb, max_skips=3):
        """Scroll past any ad/ad-loading placeholder currently on screen, without
        pausing the camera on it. Returns once a non-ad item is showing (or after
        max_skips, in case ads are stacked back-to-back)."""
        for _ in range(max_skips):
            if not self._is_ad_on_screen(adb):
                return
            adb.scroll_down()
            time.sleep(1.0)

    # ── Step 6: Home feed recording (on-camera) ───────────────────────

    def _home_feed_record(self, adb):
        if not adb.tap_nav_item("Home"):
            adb.tap_text("Home")
        time.sleep(3.0)
        adb.dismiss_coachmark_if_present()
        self._mark_feed("home_start")

        shown = 0
        attempts = 0
        while shown < 10 and attempts < 20:
            attempts += 1
            self._skip_ads(adb)
            time.sleep(3.0)
            adb.scroll_down()
            shown += 1

    # ── Step 7: Explore feed recording (on-camera) ────────────────────

    def _explore_feed_record(self, adb):
        if not adb.tap_nav_item("Explore"):
            adb.tap_text("Explore")
        time.sleep(2.0)
        adb.dismiss_coachmark_if_present()
        self._mark_feed("explore_start")

        self._record_trailer_batch(adb, count=5)

        # Re-tap the Explore nav icon to refresh — pull-to-refresh is unreliable on this feed.
        if not adb.tap_nav_item("Explore"):
            adb.tap_text("Explore")
        time.sleep(2.5)
        adb.dismiss_coachmark_if_present()

        self._record_trailer_batch(adb, count=5)

    def _record_trailer_batch(self, adb, count):
        """View `count` real (non-ad) trailers, scrolling past any ad/placeholder
        without pausing on it. Doesn't scroll after the last trailer, so recording
        never lands on whatever comes next."""
        shown = 0
        attempts = 0
        while shown < count and attempts < count + 5:
            attempts += 1
            self._skip_ads(adb)
            shown += 1
            time.sleep(3.0)   # view this trailer
            if shown < count:
                adb.scroll_down()

    # ── Step 7: Account deletion (off-camera) ─────────────────────────
    # Settings tab → Account Settings → Delete Account →
    # Dialog 1: enter password + Continue → Dialog 2: Delete

    def _delete_account(self, adb):
        if not adb.tap_nav_item("Settings"):
            adb.tap_text("Settings")
        time.sleep(1.2)
        adb.dismiss_coachmark_if_present()

        # "Account Settings" is near the bottom of a long scrollable settings list —
        # scroll to bring it into view before tapping.
        adb.scroll_to_bottom();  time.sleep(0.5)
        adb.tap_text("Account Settings");  time.sleep(1.0)

        # "Delete Account" is in the Danger Zone section at the bottom of a scrollable screen
        adb.scroll_down();  time.sleep(0.5)
        adb.tap_text("Delete Account");    time.sleep(0.8)

        # Dialog 1 — password field (label is "Confirm Password" in content-desc) then Continue
        if not adb.tap_content_desc("Confirm Password", timeout=4.0):
            adb.tap_first_edittext()
        time.sleep(0.3)
        adb.type_text(ACCOUNT_PASSWORD);   time.sleep(0.4)
        adb.tap_text("Continue");          time.sleep(0.8)

        # Dialog 2 — final confirmation
        adb.tap_text("Delete");            time.sleep(2.0)
