"""
web_base.py — Playwright-driven choreography for bingewise-web mobile UI.

This targets the NEW onboarding (v2):
  welcome (mood tiles) -> region-language -> ratings -> streaming
          -> vibe-check -> taste-calibration -> recommended-for-you
          -> stay-connected

Welcome now opens with the mood picker ("What sounds good tonight?"): up to
three tiles whose genres join preferredGenres before the vibe deck loads. The
choreography clicks the niche's configured MOODS (see lookbook.web.yaml) and
lists them in the markers sidecar for audit; VIBE decisions include those same
mood genre ids on top of PREFERRED_GENRE_IDS.

It produces the same contract as the mobile capture:
- one raw mp4 in incoming_videos/ (handled by web_auto_capture)
- capture_markers (seconds from recording start) for niche_styler

Design notes:
- Deterministic where possible (niche-configured picks) so content is repeatable.
- No logcat; taste seeding uses onboarding + search/likes.
- Safe defaults: notifications/stay-connected off, no credentials shown.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from config import ACCOUNT_EMAIL_DOMAIN, ACCOUNT_PASSWORD, TMDB_API_KEY, WEB_ACTION_TIMEOUT_MS
from shared.capture_types import normalize_capture_type
from shared.moods import (
    MAX_MOODS,
    MOOD_CATALOG,
    MOOD_LABELS,
    mood_genre_ids,
    normalize_mood_ids,
)

log = logging.getLogger(__name__)


class WebChoreography:
    name: str = "web_generic"
    genre_prompt: str = "Movies"

    # Onboarding config (web v2)
    LANGUAGE: str = "en"
    REGION: str = "US"
    CONTENT_LANGUAGE_PREFERENCE: str = "ANY"  # ANY | PREFER_SELECTED | ONLY_SELECTED
    CONTENT_RATING: str = "All"  # Kids|Family|Teen|Mature|All
    CONTENT_RATING_AGES = {"Kids": 0, "Family": 7, "Teen": 13, "Mature": 17, "All": 99}
    STREAMING_SERVICES: list = None          # list[str]
    ADDITIONAL_SUBSCRIPTIONS: list = None    # list[str]
    STAY_CONNECTED: bool = False

    # Welcome-screen mood tiles to select (ids from shared.moods, max 3).
    MOODS: list = None

    # Exact static chip labels from bingewise-web stores/onboarding-store GENRES,
    # plus the TV-only genre ids the vibe deck also deals (mixed movie/TV slate).
    _GENRE_ID_NAMES = {28: "Action", 12: "Adventure", 16: "Animation", 35: "Comedy",
                       80: "Crime", 99: "Documentary", 18: "Drama", 10751: "Family",
                       14: "Fantasy", 36: "History", 27: "Horror", 10402: "Music",
                       9648: "Mystery", 10749: "Romance", 878: "Science Fiction",
                       10770: "TV Movie", 53: "Thriller", 10752: "War", 37: "Western",
                       # TV
                       10759: "Action & Adventure", 10762: "Kids", 10763: "News",
                       10764: "Reality", 10765: "Sci-Fi & Fantasy", 10766: "Soap",
                       10767: "Talk", 10768: "War & Politics"}

    # Taste seeding / training
    VIBE_LIKE_KEYWORDS: list = None          # titles to like in vibe-check
    VIBE_AVOID_KEYWORDS: list = None
    PREFERRED_GENRE_IDS: list = None         # decision-time genre likes (card chips)
    AVOID_GENRE_IDS: list = None             # decision-time genre skips (card chips)
    ANCHOR_TMDB_KEYS: list = None            # curated "tmdbId:type" anchor titles for similarity
    SEARCH_TERMS: list = None                # [{"query": str, "action": "like"|"open"}]

    # Vibe selection strategy (experimental, default off; see lookbook.web.yaml)
    # strict_mixed: after a like, skip mixed cards whose niche genres are less
    #   than half the card, so a like doesn't store off-niche genres as liked.
    # reject_to_expand: force "Not for me" on the first two off-niche cards to
    #   widen the deck 6 -> 8 (the engine's expansion trigger), reaching later
    #   probe clusters (Animation is 7th) at the cost of soft-avoiding those
    #   clusters' genres.
    VIBE_STRICT_MIXED: bool = False
    VIBE_REJECT_TO_EXPAND: bool = False
    # reject_offniche: "Not for me" every off-niche card (mirrors the manual
    # strategy that reliably yields a niche feed: like the niche, reject the
    # rest). Strongest negative shaping, and it also triggers 6 -> 8 expansion.
    VIBE_REJECT_OFFNICHE: bool = False

    # Capture tuning
    # Canonical capture intents: reaction_reveal | story_card | silent_reveal |
    # shared_watchlist | search_save (legacy type1..type5 accepted).
    CAPTURE_TYPE: str = "reaction_reveal"
    SEED_SEARCH_LIKES: bool = False  # opt-in: post-onboarding search->Track tuning for very specific feeds
    INCLUDE_ONBOARDING_PAYOFF: bool = True
    FEED_SCROLLS: int = 8
    EXPLORE_SCROLLS: int = 8

    def __init__(self):
        self.capture_markers: dict = {}
        self._recording_start: Optional[float] = None
        self.STREAMING_SERVICES = list(self.STREAMING_SERVICES or ["Netflix", "Hulu"])
        self.ADDITIONAL_SUBSCRIPTIONS = list(self.ADDITIONAL_SUBSCRIPTIONS or [])
        self.VIBE_LIKE_KEYWORDS = list(self.VIBE_LIKE_KEYWORDS or [])
        self.VIBE_AVOID_KEYWORDS = list(self.VIBE_AVOID_KEYWORDS or [])
        self.PREFERRED_GENRE_IDS = list(self.PREFERRED_GENRE_IDS or [])
        self.AVOID_GENRE_IDS = list(self.AVOID_GENRE_IDS or [])
        self.ANCHOR_TMDB_KEYS = [str(k).strip() for k in (self.ANCHOR_TMDB_KEYS or []) if str(k).strip()]
        self.MOODS = normalize_mood_ids(self.MOODS)
        self.MOOD_GENRE_IDS = mood_genre_ids(self.MOODS)
        self.SEARCH_TERMS = list(self.SEARCH_TERMS or [])
        self._seeded_watchlist_id: Optional[int] = None

    # ------------------------------------------------------------------
    # Markers (seconds from recording start)
    # ------------------------------------------------------------------
    def mark_recording_start(self):
        self._recording_start = time.time()
        self.capture_markers["recording_start"] = 0.0

    def mark(self, key: str):
        if self._recording_start is None:
            return
        self.capture_markers[key] = max(0.0, time.time() - self._recording_start)
        log.info("marker %s=%.2fs", key, self.capture_markers[key])

    # ------------------------------------------------------------------
    # Entry
    # ------------------------------------------------------------------
    def execute(self, web, capture_type: Optional[str] = None):
        """Run the flow for ONE capture type (the recording is shot with a
        specific type's intent, per the content plan storyboards):

          reaction_reveal (legacy type1) — register -> onboarding (vibe-check
                  personalizes) -> recommended reveal -> feed/explore scroll.
                  (No post-onboarding search-and-like seeding: the new
                  onboarding adjusts recommendations via vibe-check +
                  taste-calibration, not search likes.)
          silent_reveal (legacy type3) — same onboarding capture, plus the
                  personalized Explore trailer feed; processing is silent
                  (no TTS) and uses the clean Explore trailer cut as payoff —
                  see capture_type in markers/styler.
          story_card (legacy type2) — register -> onboarding -> API-seeded
                  watchlist -> Single cover card from the story-card sheet +
                  seeded watchlist items in markers (watcher renders one body
                  card per item + CTA for the Marketing Studio-style Reel).
          shared_watchlist (legacy type4) — register -> onboarding -> API-seeded
                  watchlist -> watchlist open/scroll/detail segment.
          search_save (legacy type5) — register -> onboarding -> search ->
                  detail -> Track title payoff segment.

        The FULL session is recorded (web_auto_capture keeps everything);
        per-type trims happen in processing (niche_styler) via markers.
        `web` is a WebController with started session.
        """
        resolved = normalize_capture_type(
            capture_type or getattr(self, "CAPTURE_TYPE", None) or "reaction_reveal",
            "reaction_reveal",
        )
        self._capture_type = resolved
        ts = int(time.time())
        email = f"bw{ts}@{ACCOUNT_EMAIL_DOMAIN}"
        username = f"bwdemo{ts}"
        password = ACCOUNT_PASSWORD
        self._capture_credentials = (username, password)

        self._register(web, name="Alex Rivera", username=username, email=email, password=password)
        self._preset_consent(web)
        self._complete_onboarding(web)
        try:
            if resolved == "shared_watchlist":
                self._seeded_watchlist_id = self._seed_watchlist_via_api(username, password)
                self._record_watchlist_segment(web)
            elif resolved == "story_card":
                watchlist_name = f"{self.genre_prompt} picks"
                self._seeded_watchlist_id = self._seed_watchlist_via_page(
                    web, self.VIBE_LIKE_KEYWORDS, name=watchlist_name)
                if not self._seeded_watchlist_id:
                    self._seeded_watchlist_id = self._seed_watchlist_via_api(
                        username, password)
                self._record_story_card_segment(web)
            elif resolved == "search_save":
                self._record_search_save_segment(
                    web, query=getattr(self, "SEARCH_QUERY_OVERRIDE", None))
            else:  # reaction_reveal / silent_reveal
                if getattr(self, "SEED_SEARCH_LIKES", False):
                    # Very specific feeds only: search-and-like tuning on top of
                    # onboarding personalization (providers like Crunchyroll for
                    # anime usually matter more — see streaming step).
                    try:
                        self._tune_feed_via_search(web)
                    except Exception as e:
                        log.warning("Search-like tuning failed (non-fatal): %s", e)
                # Capture both surfaces for every type1/type3 run: Type 1
                # edits the poster feed, Type 3 edits the Explore trailer
                # feed, and the full control variant may use both.
                self._record_feed_and_explore(web, include_explore=True)
        except Exception as e:
            log.warning("Capture-type segment failed (%s, non-fatal): %s", resolved, e)
        # Best-effort cleanup (off-camera in effect because recording may have ended; caller controls)
        try:
            self._delete_account(web, password=password)
        except Exception as e:
            log.warning("Account deletion failed (non-fatal): %s", e)

    def _preset_consent(self, web):
        """Pre-seed persisted banner-dismissal state in localStorage before
        recording segments: ad consent accepted (analytics off), guest banner
        dismissed (both variants), and the mobile-app install banner dismissed.
        Also performs a defensive DOM dismissal if a banner is already visible."""
        try:
            web.page.evaluate(
                """() => {
                    const values = {
                        'bw-consent': JSON.stringify({state: {adConsent: true, analyticsConsent: false}, version: 0}),
                        'bw-mobile-app-banner-dismissed': '1',
                        'bw-guest-banner-dismissed': '1',
                        'bw-guest-resume-banner-dismissed': '1'
                    };
                    for (const [k, v] of Object.entries(values)) localStorage.setItem(k, v);
                }"""
            )
        except Exception as e:
            log.warning("Consent/banner preset failed (banner may appear): %s", e)
        self._dismiss_banners(web)

    def _dismiss_banners(self, web, *, timeout: int = 800):
        """Best-effort DOM dismissal of cookie / mobile-app / guest banners.
        Safe to call before any recorded mark; no-op when banners are absent."""
        try:
            for name in ("Accept essential only", "Not now"):
                try:
                    loc = web.page.get_by_role("button", name=name, exact=True)
                    if loc.count() > 0 and loc.first.is_visible():
                        loc.first.click(timeout=timeout)
                        log.info("Dismissed banner via button %r", name)
                        web.wait(0.2)
                except Exception:
                    pass
            try:
                loc = web.page.get_by_role("button", name="Dismiss")
                count = min(loc.count(), 4)
                for i in range(count):
                    try:
                        btn = loc.nth(i)
                        if btn.is_visible():
                            text = btn.evaluate(
                                "el => (el.closest('div.fixed') || el.parentElement || el).textContent || ''"
                            )
                            if re.search(r"Get the BingeWise app|browsing as a guest|Finish setup",
                                         text or ""):
                                btn.click(timeout=timeout)
                                log.info("Dismissed banner via Dismiss button")
                                web.wait(0.2)
                    except Exception:
                        pass
            except Exception:
                pass
        except Exception as e:
            log.debug("Banner dismissal skipped: %s", e)

    # ------------------------------------------------------------------
    # Auth
    # ------------------------------------------------------------------
    def _register(self, web, name: str, username: str, email: str, password: str):
        web.goto("/auth/register")
        # Bare /auth/register redirects fresh visitors client-side to
        # /onboarding?fresh=1 AFTER domcontentloaded — wait for the URL/form
        # to settle instead of racing the redirect (fill on an unmounting
        # form times out). The form lives at ?signup=prompt.
        for _ in range(20):
            if web.page.get_by_label("Full Name").count() > 0:
                break
            if "/auth/register" in web.page.url and "signup=prompt" in web.page.url:
                break
            web.wait(0.5)
        if "/auth/register" not in web.page.url or "signup=prompt" not in web.page.url:
            web.goto("/auth/register?signup=prompt")
        web.wait(1.0)
        for _ in range(20):
            if web.page.get_by_label("Full Name").count() > 0:
                break
            web.wait(0.5)
        web.page.get_by_label("Full Name").fill(name)
        web.page.get_by_label("Username").fill(username)
        web.page.get_by_label("Email").fill(email)
        web.page.get_by_label("Password").fill(password)
        # submit
        web.click_button("Create Account")
        # wait for either feed/onboarding or error
        web.wait(2.0)
        for _ in range(30):
            url = web.page.url
            if "/onboarding" in url or "/feed" in url:
                log.info("Registered and landed on %s", url)
                return
            if web.exists_text("already exists", timeout=300):
                raise RuntimeError("Account already exists")
            web.wait(0.5)
        log.warning("Post-register landing unclear, current url=%s", web.page.url)

    # ------------------------------------------------------------------
    # Onboarding v2
    # ------------------------------------------------------------------
    def _complete_onboarding(self, web):
        # Ensure we're on onboarding welcome
        if "/onboarding" not in web.page.url:
            web.goto("/onboarding")
        web.wait(1.0)

        self._step_welcome(web)
        self._step_region_language(web)
        self._step_ratings(web)
        self._step_streaming(web)
        self._step_vibe_check(web)
        self._step_taste_calibration(web)
        self._step_recommended_for_you(web)
        self._step_stay_connected(web)

    # ------------------------------------------------------------------
    # Welcome (v2 mood picker)
    # ------------------------------------------------------------------
    def _step_welcome(self, web):
        """Select the niche's welcome mood tiles, then continue.

        Current welcome: "What sounds good tonight?" grid of tile buttons
        (laugh/thrill/cozy/mind/family/asia) + single CTA "Continue" /
        "Continue (N selected)". Picking a mood merges its genres into
        preferredGenres; it does not touch vibe signals. If saved progress
        exists we Resume Setup (moods already folded into preferences) rather
        than Start Fresh, which would clear them. Legacy "Get Started" /
        "Start Personalizing" remains as a fallback for old builds.
        """
        self.mark("welcome_start")
        resumed = False
        if web.exists_text("Resume Setup", timeout=900):
            log.info("Welcome: resuming saved setup (moods already saved)")
            web.click_button("Resume Setup")
            resumed = True
            self.capture_markers["welcome_resumed"] = True
        else:
            selected = self._select_welcome_moods(web)
            self.capture_markers["welcome_moods"] = ",".join(selected)
            self.capture_markers["welcome_mood_labels"] = ",".join(
                MOOD_LABELS[m] for m in selected)
            self.capture_markers["welcome_mood_genres"] = ",".join(
                str(g) for g in mood_genre_ids(selected))
            if selected:
                log.info("Welcome moods selected: %s -> genres %s",
                         selected, mood_genre_ids(selected))
            self.mark("welcome_moods_picked")
            # Current CTA is "Continue" or "Continue (N selected)".
            clicked = self._click_welcome_continue(web)
            if not clicked:
                # Legacy welcome copy on older builds.
                if web.exists_text("Get Started", timeout=1500):
                    web.click_button("Get Started")
                elif web.exists_text("Start Personalizing", timeout=1000):
                    web.click_button("Start Personalizing")
                else:
                    log.warning("Welcome CTA not found (Continue/Get Started)")
        self.mark("welcome_end")
        web.wait(1.0)
        # Wait for the next wizard screen (region-language).
        for _ in range(20):
            if "/onboarding/region-language" in web.page.url:
                break
            if web.exists_text("Where are you watching from?", timeout=200):
                break
            web.wait(0.3)
        if resumed:
            log.info("Welcome: resumed setup; current url=%s", web.page.url)

    def _select_welcome_moods(self, web) -> list:
        """Click each configured mood tile; returns the ids actually selected."""
        selected: list = []
        for mood_id in self.MOODS[:MAX_MOODS]:
            label = MOOD_CATALOG[mood_id]["label"]
            ok = False
            try:
                tile = web.page.get_by_role("button", name=label, exact=True).first
                if tile.count() > 0:
                    if self._robust_click(web, tile, label):
                        ok = True
                        # Verify aria-pressed when present.
                        try:
                            pressed = tile.get_attribute("aria-pressed")
                            if pressed == "false":
                                log.warning("Mood tile %r did not toggle selected", label)
                        except Exception:
                            pass
            except Exception as exc:
                log.warning("Mood tile %r lookup failed: %s", label, exc)
            if not ok:
                try:
                    web.click_text(label, exact=True, timeout=1500)
                    ok = True
                except Exception:
                    log.warning("Mood tile not found on welcome: %s (%s)", label, mood_id)
            if ok:
                selected.append(mood_id)
                web.wait(0.25)
        return selected

    def _click_welcome_continue(self, web) -> bool:
        """Click the welcome CTA, handling "Continue (N selected)" labels."""
        try:
            import re as _re
            btn = web.page.get_by_role(
                "button", name=_re.compile(r"^Continue(\s*\(\d+\s+selected\))?$")).first
            if btn.count() > 0:
                return self._robust_click(web, btn, "Continue")
        except Exception as exc:
            log.warning("Continue CTA lookup failed: %s", exc)
        try:
            return self._robust_click(
                web, web.page.get_by_role("button", name="Continue", exact=False).first,
                "Continue")
        except Exception:
            return False

    def _step_region_language(self, web):
        if "/onboarding/region-language" not in web.page.url:
            # try to navigate via flow
            if web.exists_text("Region & Language", timeout=1000):
                pass
            else:
                web.goto("/onboarding/region-language")
        # SearchableSelect triggers are buttons with aria-haspopup="listbox"
        # (not role=combobox); options are plain buttons in the dropdown.
        # The dropdown search input commits the highlighted option on Enter.
        self._pick_searchable_select(web, 0, "Search languages...", self._language_name())
        self._pick_searchable_select(web, 1, "Search countries/regions...", self._region_name())

        # Content language preference
        pref_label = {
            "ANY": "Any language",
            "PREFER_SELECTED": "Mostly my language",
            "ONLY_SELECTED": "Only my language",
        }.get(self.CONTENT_LANGUAGE_PREFERENCE, "Any language")
        try:
            web.click_text(pref_label, exact=False, timeout=2000)
        except Exception:
            pass
        web.wait(0.3)
        web.click_button("Next")
        web.wait(1.0)

    def _language_name(self):
        # minimal mapping; extend as needed
        mapping = {"en": "English", "es": "Spanish", "fr": "French", "de": "German", "ja": "Japanese", "ko": "Korean"}
        return mapping.get(self.LANGUAGE, "English")

    def _region_name(self):
        mapping = {"US": "United States", "GB": "United Kingdom", "CA": "Canada", "AU": "Australia"}
        return mapping.get(self.REGION, "United States")

    def _pick_searchable_select(self, web, index: int, placeholder: str, value: str):
        try:
            triggers = web.page.locator('[aria-haspopup="listbox"]')
            if triggers.count() <= index:
                log.warning("SearchableSelect trigger %d not found", index)
                return
            triggers.nth(index).click()
            web.wait(0.4)
            try:
                web.page.get_by_placeholder(placeholder).first.fill(value, timeout=2500)
            except Exception:
                pass
            web.wait(0.4)
            web.press("Enter")  # commits the highlighted (first filtered) option
            web.wait(0.4)
        except Exception as e:
            log.warning("SearchableSelect pick failed (%s): %s", placeholder, e)

    @classmethod
    def _rating_ui_marker(cls, label: str) -> str:
        age = cls.CONTENT_RATING_AGES.get(label)
        if age == 99:
            return "All content shown"
        if age == 0:
            return "Only kids content"
        return f"Content {age} and below"

    def _rating_selected_in_ui(self, web, label: str) -> bool:
        """Read the selected-rating summary card (state is not persisted until
        Next, so localStorage cannot confirm the click yet)."""
        if label not in self.CONTENT_RATING_AGES:
            return False
        try:
            return bool(web.exists_text(self._rating_ui_marker(label), timeout=200))
        except Exception:
            return False

    def _step_ratings(self, web):
        web.wait(0.8)
        if "/onboarding/ratings" not in web.page.url:
            web.goto("/onboarding/ratings")
            web.wait(1.0)
        label = self.CONTENT_RATING
        selected = False
        # Rating buttons include the age inside the button ("13 Teen"), so an
        # exact accessible-name match misses; target the label inside the
        # button. The page renders before React hydrates, so clicks can be
        # silently dropped — verify the selection card and retry until it
        # reflects the expected rating instead of falling through to the
        # default "All" (99) for the whole audit.
        deadline = time.time() + 12.0
        while time.time() < deadline:
            if self._rating_selected_in_ui(web, label):
                selected = True
                break
            btn = None
            try:
                candidate = web.page.get_by_role("button").filter(
                    has=web.page.get_by_text(label, exact=True))
                if candidate.count() > 0:
                    btn = candidate.first
            except Exception:
                btn = None
            if btn is not None:
                self._robust_click(web, btn, label)
            else:
                try:
                    web.click_text(label, exact=True, timeout=1500)
                except Exception:
                    try:
                        web.click_text(label, exact=False, timeout=1500)
                    except Exception:
                        pass
            for _ in range(4):
                web.wait(0.25)
                if self._rating_selected_in_ui(web, label):
                    selected = True
                    break
            if selected:
                break
        if not selected:
            log.warning("Rating '%s' not confirmed in UI after retries", label)
        web.wait(0.2)
        web.click_button("Next")
        web.wait(1.0)

    @staticmethod
    def _norm_provider_name(name: str) -> str:
        text = re.sub(r"\s+", " ", str(name or "").strip().lower())
        text = text.replace("disney+", "disney plus")
        text = text.replace("paramount+", "paramount plus")
        if text == "viki":
            text = "rakuten viki"
        if text == "max":
            text = "hbo max"
        if text == "mubi":
            text = "mubi"
        return text

    def _click_provider_tile(self, web, name: str, timeout_s: float = 0.0) -> bool:
        """Click a streaming ProviderTile by its aria-label, preferring an exact
        match over substring matches (e.g. "BritBox" over "Britbox Apple TV
        Channel", "HBO Max" over "HBO Max Free")."""
        target = self._norm_provider_name(name)
        if not target:
            return False
        deadline = time.time() + max(0.0, float(timeout_s))
        while True:
            exact = None
            partial = None
            try:
                tiles = web.page.locator('[role="button"][aria-label]')
                count = min(tiles.count(), 80)
                for i in range(count):
                    tile = tiles.nth(i)
                    label = tile.get_attribute("aria-label") or ""
                    norm = self._norm_provider_name(label)
                    if not norm:
                        continue
                    if norm == target:
                        exact = tile
                        break
                    if partial is None and (target in norm or norm in target):
                        partial = tile
            except Exception:
                pass
            locator = exact or partial
            if locator is not None:
                try:
                    if locator.is_visible():
                        return self._robust_click(web, locator, name)
                except Exception:
                    pass
            if time.time() >= deadline:
                return False
            web.wait(0.25)

    def _step_streaming(self, web):
        web.wait(0.8)
        if "/onboarding/streaming" not in web.page.url:
            web.goto("/onboarding/streaming")
            web.wait(1.0)
        selected: list = []
        missing: list = []
        seen = set()

        def _select_provider(name: str, *, search: bool) -> bool:
            key = self._norm_provider_name(name)
            if not key or key in seen:
                return True
            ok = self._click_provider_tile(web, name, timeout_s=6.0 if search else 10.0)
            if not ok and not search:
                try:
                    web.page.get_by_text(name, exact=False).first.click(timeout=2500)
                    ok = True
                except Exception:
                    ok = False
            if not ok and search:
                try:
                    web.page.get_by_text(name, exact=False).nth(0).click(timeout=2500)
                    ok = True
                except Exception:
                    ok = False
            if ok:
                seen.add(key)
                selected.append(name)
            else:
                missing.append(name)
            return ok

        for name in self.STREAMING_SERVICES:
            if not _select_provider(name, search=False):
                log.warning("Provider not found: %s", name)
            web.wait(0.2)

        for name in self.ADDITIONAL_SUBSCRIPTIONS:
            try:
                search = web.page.get_by_placeholder("Add another service")
                if search.count() == 0:
                    search = web.page.get_by_placeholder("Search", exact=False)
                if search.count() > 0:
                    search.first.fill(name)
                    if not _select_provider(name, search=True):
                        log.warning("Additional subscription '%s' failed", name)
                    web.wait(0.3)
                else:
                    missing.append(name)
                    log.warning("Additional subscription '%s' failed: no search input", name)
            except Exception as e:
                if name not in missing:
                    missing.append(name)
                log.warning("Additional subscription '%s' failed: %s", name, e)
        self.capture_markers["streaming_services_selected"] = ",".join(selected)
        if missing:
            self.capture_markers["streaming_services_missing"] = ",".join(missing)
        web.wait(0.3)
        try:
            web.click_button("Next")
        except Exception:
            web.click_text("Next", exact=False)
        web.wait(1.0)

    def _step_stay_connected(self, web):
        # Current web flow places Stay Connected AFTER Recommended For You.
        if "/feed" in web.page.url:
            return
        web.wait(0.8)
        if "/onboarding/stay-connected" not in web.page.url:
            web.goto("/onboarding/stay-connected")
            web.wait(1.0)
        if not self.STAY_CONNECTED:
            # Turn off master toggle if enabled (button[aria-pressed], no
            # accessible name on the current web UI).
            try:
                toggle = web.page.get_by_role("button", name="Enable web alerts")
                if toggle.count() > 0:
                    pressed = toggle.first.get_attribute("aria-pressed")
                    if pressed == "true":
                        toggle.first.click(timeout=2000)
                        web.wait(0.3)
                else:
                    btn = web.page.locator('button[aria-pressed="true"]').first
                    if btn.count() > 0:
                        btn.click(timeout=2000)
                        web.wait(0.3)
            except Exception as e:
                log.warning("Stay Connected toggle off failed (non-fatal): %s", e)
        else:
            # leave on but do not grant browser permission prompt (avoid block)
            pass
        try:
            web.click_button("Next")
        except Exception:
            try:
                web.click_button("Start Watching")
            except Exception:
                web.click_text("Next", exact=False)
        web.wait(1.0)
        for _ in range(20):
            if "/feed" in web.page.url:
                break
            web.wait(0.3)
        if "/feed" not in web.page.url:
            web.goto("/feed")
            web.wait(1.5)

    def _seed_lookbook_preferred_genres(self, web) -> list:
        """Merge the lookbook's PREFERRED_GENRE_IDS (and anchor seeds) into the
        web onboarding store's preferredGenres before Vibe Check (the legacy
        mobile flow had a genre-preference step; web onboarding v2 only has
        mood tiles). This makes the Vibe Check slate and Recommended For You
        preview honor both the selected moods and the niche configuration."""
        ids = []
        for raw in self.PREFERRED_GENRE_IDS or []:
            try:
                gid = int(raw)
            except Exception:
                continue
            if gid > 0 and gid not in ids:
                ids.append(gid)
        anchors = []
        for raw in self.ANCHOR_TMDB_KEYS or []:
            key = str(raw).strip()
            if key and key not in anchors:
                anchors.append(key)
        if not ids and not anchors:
            return []
        try:
            merged = web.page.evaluate(
                """({ids, anchors}) => {
                    try {
                        const key = 'bingewise-onboarding';
                        const raw = JSON.parse(localStorage.getItem(key) || '{}');
                        const state = (raw && raw.state && typeof raw.state === 'object') ? raw.state : raw;
                        const cur = Array.isArray(state.preferredGenres)
                            ? state.preferredGenres.map(Number).filter((n) => Number.isFinite(n) && n > 0)
                            : [];
                        const merged = Array.from(new Set([...cur, ...ids]));
                        state.preferredGenres = merged;
                        state.anchorTmdbKeys = anchors;
                        if (raw && raw.state) raw.state = state; else Object.assign(raw, state);
                        localStorage.setItem(key, JSON.stringify(raw));
                        return merged;
                    } catch (e) { return null; }
                }""",
                {"ids": ids, "anchors": anchors},
            )
            if isinstance(merged, list) and (merged or anchors):
                if merged:
                    self.capture_markers["seeded_preferred_genres"] = ",".join(str(int(x)) for x in merged)
                if anchors:
                    self.capture_markers["seeded_anchor_keys"] = ",".join(anchors)
                log.info(
                    "Seeded lookbook preferred genres into onboarding store: %s anchors=%d",
                    merged, len(anchors)
                )
                return [int(x) for x in merged] if merged else ids
        except Exception as exc:
            log.warning("Could not seed lookbook preferred genres/anchors: %s", exc)
        return []

    def _step_vibe_check(self, web):
        web.wait(0.8)
        # Restore the legacy lookbook seeding flow: merge the niche's preferred
        # genres and anchors into the onboarding store (on top of Welcome mood
        # genres) before the Vibe Check slate request.
        seeded = self._seed_lookbook_preferred_genres(web)
        if seeded:
            try:
                web.goto("/onboarding/vibe-check")
                web.wait(0.8)
            except Exception as exc:
                log.warning("Vibe check reload after preferred-genre seed failed: %s", exc)
        # The poster-only deck hides genre chips, so capture the slate API
        # response (title -> genreIds) before the page requests it.
        vibe_slate_payloads: list = []
        self._capture_json_responses(web, "/vibe-slate", vibe_slate_payloads)
        if "/onboarding/vibe-check" not in web.page.url:
            web.goto("/onboarding/vibe-check")
            web.wait(1.0)
        self.mark("vibe_start")
        decisions_log: list = []
        # Bound every un-timed locator call (get_attribute/inner_text without an
        # explicit timeout) so a wedged renderer can never stall the deck step.
        try:
            web.page.set_default_timeout(5000)
        except Exception:
            pass

        def _debug_dump(tag: str):
            self._debug_dump(web, f"vibe_{tag}")

        # Deck engine (web + mobile VibeDeckEngine): 6 cards, widened to 8
        # only on weak signal (0 likes + >=2 rejects after 6 shown). Play to
        # completion so vibeLikedGenres fully populate the preview.
        max_actions = 24
        actions = 0
        vibe_deadline = time.time() + 120  # never stall a capture in the deck
        liked = 0
        rejects = 0
        consecutive_failures = 0
        self._vibe_liked_genres = set()
        # Wait for deck
        for _ in range(20):
            if web.exists_text("Vibe Check", timeout=500):
                break
            web.wait(0.3)
        web.wait(1.0)
        _debug_dump("start")

        def _deck_finished() -> bool:
            url = web.page.url
            if any(part in url for part in (
                    "/onboarding/taste-calibration", "/onboarding/recommended-for-you")):
                return True
            for marker_text in ("Vibe locked in", "Finish Setup", "Save these picks",
                                "Start Exploring", "Calibrating your taste"):
                if web.exists_text(marker_text, timeout=120):
                    return True
            return False

        def _vibe_action_button(name: str):
            """Return the deck action button, never the OnboardingShell top-bar
            "Skip" button. Deck Skip shares its row parent with "Love it"."""
            try:
                if name == "Skip":
                    love = web.page.get_by_role("button", name="Love it", exact=True)
                    if love.count() > 0:
                        row = love.first.locator("xpath=..")
                        deck_skip = row.get_by_role("button", name="Skip", exact=True)
                        if deck_skip.count() > 0:
                            return deck_skip.first
                    return None
                btns = web.page.get_by_role("button", name=name, exact=True)
                return btns.first if btns.count() > 0 else None
            except Exception:
                return None

        def _vibe_action_visible() -> bool:
            for name in ("Not for me", "Love it", "Skip"):
                try:
                    btn = _vibe_action_button(name)
                    if btn is not None and btn.is_visible():
                        return True
                except Exception:
                    pass
            return False

        while actions < max_actions and time.time() < vibe_deadline:
            # Finished? The deck's last decision navigates straight to
            # taste-calibration (which itself auto-advances to recommended).
            if _deck_finished():
                break
            # If no current card / loading
            if web.exists_text("Loading", timeout=200):
                web.wait(0.5)
                continue

            # Wait until card actions are actually visible/actionable —
            # deck transitions leave buttons mid-animation, and blind clicks
            # burn multi-second timeouts per card. If they never appear after
            # a full wait, the deck has ended/advanced: stop instead of
            # retrying hidden buttons for 20s each.
            actionable = False
            for _ in range(16):
                if _deck_finished():
                    break
                if _vibe_action_visible():
                    actionable = True
                    break
                web.wait(0.5)
            if _deck_finished():
                break
            if not actionable:
                log.info("Vibe deck actions no longer visible after wait — ending deck")
                break

            title = self._current_vibe_title(web)
            # Slate genres are authoritative (chips aren't rendered anymore);
            # recomputed each card because the slate response may land after
            # the first card renders. Fall back to chip parsing for old builds.
            slate_genres = self._vibe_slate_genres(vibe_slate_payloads)
            genre_ids = slate_genres.get((title or "").lower()) or self._current_vibe_genre_ids(web)
            if not title:
                # Try to click like/skip anyway if buttons exist
                if not web.exists_text("I'd watch", timeout=800):
                    web.wait(0.5)
                    # maybe moved on
                    if "/onboarding/taste-calibration" in web.page.url or "/onboarding/recommended-for-you" in web.page.url:
                        break
                    continue

            decision = self._vibe_decision(title or "", genre_ids, self._vibe_liked_genres)
            decision, rejects = self._apply_strategy(
                decision, title or "", genre_ids, liked, rejects)
            if decision != "like" and liked == 0 and actions >= 4:
                # Safety net: the 6-card deck should never produce a user
                # vector with zero likes (all-neutral runs leave the feed on
                # the permanent "recommendations are being prepared" state).
                decision = "like"
                log.info("Vibe seed-like (no likes yet): %s", title)
            label = self.VIBE_ACTION_LABELS[decision]
            # exact=True so "Skip" never matches the "Skip setup" link;
            # .first because the deck can render the same action twice
            # (strict-mode violation otherwise).
            action_btn = _vibe_action_button(label)
            ok = bool(action_btn is not None and self._robust_click(web, action_btn, label))
            if not ok:
                _debug_dump(f"fail_{actions}")
                consecutive_failures += 1
                if _deck_finished() or consecutive_failures >= 2:
                    log.info("Vibe action failed repeatedly (deck likely ended) — stopping")
                    break
                web.wait(0.5)
                actions += 1
                continue
            consecutive_failures = 0
            decisions_log.append(f"{title}:{decision}")
            if decision == "like":
                liked += 1
                # Time of the like decision for timeline composition and audit.
                self.mark(f"vibe_like_{liked}")
                # Reinforce only the niche-defining genres. Adding every genre
                # of a liked popular title cascades (one Interstellar like made
                # every Drama/Adventure card "on-niche").
                preferred = set(self.PREFERRED_GENRE_IDS or [])
                gained = (set(genre_ids or []) & preferred) if preferred else set(genre_ids or [])
                self._vibe_liked_genres = self._vibe_liked_genres | gained
                log.info("Vibe like: %s (niche genres=%s, marker vibe_like_%d)",
                         title, sorted(self._vibe_liked_genres), liked)
            else:
                log.info("Vibe %s: %s", decision, title)
            actions += 1
            web.wait(0.5)

        self.mark("vibe_deck_complete")
        # Align Recommended For You preferences to the niche lookbook BEFORE
        # calibration can auto-advance and fire a preview request with the
        # mood/vibe-polluted genre set.
        if not getattr(self, "_preview_prefs_applied", False):
            self._apply_lookbook_preview_preferences(web)
            self._preview_prefs_applied = True
        # If "Vibe locked in" screen shown, click Continue
        if web.exists_text("Vibe locked in", timeout=1500):
            try:
                web.click_button("Continue")
            except Exception:
                web.click_text("Continue")
            web.wait(1.0)

        try:
            web.page.set_default_timeout(WEB_ACTION_TIMEOUT_MS)
        except Exception:
            pass

        # String metadata (kept verbatim by the markers sidecar writer) so a
        # run can be audited without re-watching the recording.
        if not decisions_log:
            self.capture_markers["vibe_empty"] = True
            log.warning("Vibe deck produced no decisions (empty slate or unreachable actions)")
        self.capture_markers["vibe_decisions"] = " | ".join(decisions_log)
        self.capture_markers["vibe_liked_genres"] = ",".join(
            str(g) for g in sorted(self._vibe_liked_genres))
        self.mark("vibe_end")

    _UI_ALT_TEXTS = {"bingewise", "logo", "avatar", "profile", "back", "home"}

    def _current_vibe_title(self, web) -> Optional[str]:
        # Current deck is poster-only (VibeCheckPage): the card's title is the
        # poster <img alt="...">. Cards render stacked as third, second, active,
        # so the ACTIVE card is the LAST deck image in DOM order. (The old text
        # selector matched unrelated chrome like "Product".)
        try:
            imgs = web.page.locator("img[alt]")
            for i in range(imgs.count() - 1, -1, -1):
                alt = (imgs.nth(i).get_attribute("alt") or "").strip()
                if alt and len(alt) < 120 and alt.lower() not in self._UI_ALT_TEXTS:
                    return alt
        except Exception:
            pass
        # Older builds exposed a text title; keep as fallback.
        try:
            title_p = web.page.locator("p.text-base.font-semibold")
            if title_p.count() > 0:
                t = title_p.first.inner_text(timeout=1000).strip()
                if t and len(t) < 120:
                    return t
        except Exception:
            pass
        try:
            h3 = web.page.locator("h3")
            if h3.count() > 0:
                for i in range(h3.count()):
                    t = h3.nth(i).inner_text().strip()
                    if t and t.lower() not in {"vibe check"} and len(t) < 120:
                        return t
        except Exception:
            return None
        return None

    def _current_vibe_genre_ids(self, web) -> list:
        """Genre ids from the vibe card's chips (rounded-full spans whose text
        is a known genre name). Empty list on any failure."""
        try:
            by_name = {name: gid for gid, name in self._GENRE_ID_NAMES.items()}
            spans = web.page.locator("span.rounded-full")
            ids = []
            for i in range(min(spans.count(), 12)):
                try:
                    t = spans.nth(i).inner_text(timeout=500).strip()
                except Exception:
                    continue
                if t in by_name and by_name[t] not in ids:
                    ids.append(by_name[t])
            return ids
        except Exception:
            return []

    # Vibe deck actions as the current web UI labels them (VibeCheckPage):
    # "Not for me" = NOT_INTERESTED, "Skip" = neutral, "Love it" = LIKE.
    VIBE_ACTION_LABELS = {
        "like": "Love it",
        "skip": "Skip",
        "dislike": "Not for me",
    }

    # ------------------------------------------------------------------
    # Debug / network-level verification helpers
    # ------------------------------------------------------------------
    def _robust_click(self, web, locator, label: str) -> bool:
        """Click despite overlays/animations: normal, then a DOM click (fires
        the element's handler even when a fixed nav covers it), then forced.
        A forced click dispatches at the element's coordinates, so it can hit
        whatever overlay covers it — that's why it is last."""
        try:
            locator.click(timeout=2500)
            return True
        except Exception as e:
            log.warning("Click %r failed (normal): %s", label, str(e).splitlines()[0])
        try:
            locator.evaluate("el => el.click()")
            return True
        except Exception as e:
            log.warning("DOM click %r failed: %s", label, str(e).splitlines()[0])
        try:
            locator.click(timeout=2500, force=True)
            return True
        except Exception as e:
            log.warning("Forced click %r failed: %s", label, str(e).splitlines()[0])
        return False

    def _debug_dump(self, web, tag: str):
        """Save page HTML + screenshot when BW_CAPTURE_DEBUG_DIR is set.
        Never breaks a capture."""
        debug_dir = os.getenv("BW_CAPTURE_DEBUG_DIR")
        if not debug_dir:
            return
        os.makedirs(debug_dir, exist_ok=True)
        try:
            with open(os.path.join(debug_dir, f"{tag}.html"), "w") as fh:
                fh.write(web.page.content())
        except Exception:
            pass
        try:
            web.page.screenshot(path=os.path.join(debug_dir, f"{tag}.png"))
        except Exception:
            pass

    def _capture_json_responses(self, web, url_fragment: str, sink: list):
        """Append parsed JSON bodies of successful responses whose URL
        contains url_fragment to sink. Non-fatal: never breaks a capture."""
        def _on_response(resp):
            try:
                if url_fragment in resp.url and resp.ok:
                    sink.append(resp.json())
            except Exception:
                pass
        try:
            web.page.on("response", _on_response)
        except Exception as e:
            log.warning("Could not attach response listener for %s: %s", url_fragment, e)

    @staticmethod
    def _posts_from_payload(payload) -> list:
        """PostDto list from a bare list or an envelope ({posts|content|data})."""
        if isinstance(payload, list):
            return [p for p in payload if isinstance(p, dict)]
        if isinstance(payload, dict):
            for key in ("posts", "content", "data", "recommendations"):
                value = payload.get(key)
                if isinstance(value, list):
                    return [p for p in value if isinstance(p, dict)]
        return []

    @staticmethod
    def _genre_ids_of(post: dict) -> list:
        gids = post.get("genreIds", post.get("genre_ids"))
        if isinstance(gids, str):
            return [int(g) for g in re.split(r"[,\s]+", gids) if g.strip().isdigit()]
        if isinstance(gids, list):
            return [int(g) for g in gids if str(g).isdigit()]
        return []

    def _vibe_slate_genres(self, slate_payloads: list) -> dict:
        """title(lower) -> genre ids from the /vibe-slate response(s)."""
        by_title = {}
        for payload in slate_payloads:
            for post in self._posts_from_payload(payload):
                title = str(post.get("title") or post.get("name") or "").strip().lower()
                if title:
                    by_title[title] = self._genre_ids_of(post)
        return by_title

    def _apply_strategy(self, decision: str, title: str, genre_ids: Optional[list],
                        liked: int, rejects: int) -> tuple:
        """Experimental reject strategies applied after the base policy.

        A reject ("Not for me") soft-avoids every genre on the card, so cards
        carrying a preferred/liked genre are never rejected. Returns
        (decision, rejects).
        """
        niche_core = (set(self.PREFERRED_GENRE_IDS or [])
                      or set(getattr(self, "MOOD_GENRE_IDS", []) or []))
        niche_overlap = bool(
            set(genre_ids or []) & (niche_core | self._vibe_liked_genres))
        if decision == "dislike":
            return decision, rejects + 1
        if decision != "skip" or niche_overlap:
            return decision, rejects
        if self.VIBE_REJECT_OFFNICHE:
            # Manual strategy that works: like the niche, reject all the rest.
            # Also forces the engine's 6 -> 8 expansion.
            log.info("Vibe reject off-niche: %s", title)
            return "dislike", rejects + 1
        if self.VIBE_REJECT_TO_EXPAND and liked == 0 and rejects < 2:
            # The engine expands 6 -> 8 only on 0 likes + >=2 rejects; that is
            # the only way to reach later probe clusters (Animation is 7th).
            log.info("Vibe probe-reject to widen the deck: %s", title)
            return "dislike", rejects + 1
        return decision, rejects

    def _vibe_decision(self, title: str, genre_ids: Optional[list] = None,
                       liked_genres: Optional[set] = None) -> str:
        """Mirror the deck engine's signal semantics for this niche.

        like    -> reinforces the card's cluster + genres (best signal)
        skip    -> neutral: consumes the card without polluting taste
        dislike -> excludes the title and soft-avoids its genres

        The engine deals a fresh cluster early (coverage probe) and then
        exploits liked clusters, so the policy is: like anything on-niche,
        stay neutral otherwise, and only reject clearly off-niche cards whose
        genres never overlap what we already liked or prefer.
        """
        t = title.lower()
        gids = set(genre_ids or [])
        # When a niche defines explicit preferred genres, those are the niche
        # definition for capture decisions. Mood genres remain the fallback
        # when no preferred genres are configured (e.g. standalone tests or
        # legacy entries). This prevents broad welcome-mood tags (Drama /
        # Mystery / Thriller / Comedy) from making every popular card "on
        # niche" and polluting the app's vibeLikedGenres/preview.
        niche_preferred = set(self.PREFERRED_GENRE_IDS or [])
        preferred = niche_preferred or set(getattr(self, "MOOD_GENRE_IDS", []) or [])
        avoid = set(self.AVOID_GENRE_IDS or [])
        liked_genres = set(liked_genres or ())

        # Never soft-avoid a title carrying a genre we like: "Not for me"
        # demotes every genre on the card in the backend soft-avoid set.
        on_niche = bool(gids & (preferred | liked_genres))

        if any(kw.lower() in t for kw in self.VIBE_AVOID_KEYWORDS):
            # Explicit avoid title: never like it, but stay neutral when it
            # carries a genre we would otherwise pollute.
            return "skip" if on_niche else "dislike"

        if on_niche:
            if (self.VIBE_STRICT_MIXED and liked_genres
                    and len(gids & (preferred | liked_genres)) * 2 < len(gids)):
                # Mixed card: liking it would store its off-niche genres as
                # liked preferences. After the first like, wait for a purer one.
                return "skip"
            return "like"

        if any(kw.lower() in t for kw in self.VIBE_LIKE_KEYWORDS):
            return "like"

        if gids & avoid:
            return "dislike"

        # Off-probe cluster with no overlap: neutral, not a rejection.
        return "skip"

    def _niche_virtual_genres(self) -> list:
        """Virtual 9000+ genre ids appropriate for this niche (anime, K/C/J
        drama, Bollywood, telenovela). These cannot be inferred from real TMDB
        ids alone — anime needs 9001 even though its real genres are just
        Animation/Sci-Fi & Fantasy."""
        text = f"{getattr(self, 'name', '')} {getattr(self, 'genre_prompt', '')}".lower()
        out = []
        def add(gid):
            if gid not in out:
                out.append(gid)
        if any(k in text for k in ("anime", "ghibli", "shonen", "shounen", "isekai", "mecha", "otaku")):
            add(9001)
        if "kdrama" in text or "k-drama" in text or "k drama" in text or "korean drama" in text:
            add(9002)
        if "cdrama" in text or "c-drama" in text or "c drama" in text or "xianxia" in text or "chinese drama" in text or "chinese wuxia" in text:
            add(9003)
        if "jdrama" in text or "j-drama" in text or "j drama" in text or "japanese drama" in text:
            add(9004)
        if "bollywood" in text:
            add(9005)
        if "tollywood" in text:
            add(9006)
        if "kollywood" in text:
            add(9007)
        if "telenovela" in text:
            add(9008)
        return out

    def _preview_preferences(self) -> tuple[list, list, list]:
        preferred = []
        for raw in list(self.PREFERRED_GENRE_IDS or []) + self._niche_virtual_genres():
            try:
                gid = int(raw)
            except Exception:
                continue
            if gid > 0 and gid not in preferred:
                preferred.append(gid)
        soft_avoid = []
        for raw in self.AVOID_GENRE_IDS or []:
            try:
                gid = int(raw)
            except Exception:
                continue
            if gid > 0 and gid not in soft_avoid:
                soft_avoid.append(gid)
        anchors = []
        for raw in self.ANCHOR_TMDB_KEYS or []:
            key = str(raw).strip()
            if key and key not in anchors:
                anchors.append(key)
        return preferred, soft_avoid, anchors

    def _write_preview_preferences(self, web, preferred: list, soft_avoid: list,
                                   anchors: list) -> bool:
        try:
            return bool(web.page.evaluate(
                """({preferred, softAvoid, anchors}) => {
                    try {
                        const key = 'bingewise-onboarding';
                        const raw = JSON.parse(localStorage.getItem(key) || '{}');
                        const state = (raw && raw.state && typeof raw.state === 'object') ? raw.state : raw;
                        state.preferredGenres = preferred;
                        state.vibeLikedGenres = [];
                        state.vibeLikedTmdbKeys = [];
                        state.vibeDislikedTmdbKeys = [];
                        state.vibeSoftAvoidedGenres = softAvoid;
                        state.anchorTmdbKeys = anchors;
                        if (raw && raw.state) raw.state = state; else Object.assign(raw, state);
                        localStorage.setItem(key, JSON.stringify(raw));
                        return true;
                    } catch (e) { return false; }
                }""",
                {"preferred": preferred, "softAvoid": soft_avoid, "anchors": anchors},
            ))
        except Exception as exc:
            log.warning("Could not apply lookbook preview preferences: %s", exc)
            return False

    def _read_preview_preferences(self, web):
        try:
            got = web.page.evaluate(
                """() => {
                    try {
                        const raw = JSON.parse(localStorage.getItem('bingewise-onboarding') || '{}');
                        const state = (raw && raw.state && typeof raw.state === 'object') ? raw.state : raw;
                        const nums = (v) => Array.isArray(v) ? v.map(Number) : [];
                        const strs = (v) => Array.isArray(v) ? v.map(String) : [];
                        return {
                            preferred: nums(state.preferredGenres),
                            soft: nums(state.vibeSoftAvoidedGenres),
                            anchors: strs(state.anchorTmdbKeys),
                        };
                    } catch (e) { return null; }
                }"""
            )
            return got if isinstance(got, dict) else None
        except Exception:
            return None

    def _apply_lookbook_preview_preferences(self, web) -> list:
        """Before Recommended For You, align onboarding taste with the niche
        lookbook: preferredGenres = lookbook preferred_genre_ids + niche virtual
        genres; soft-avoid = lookbook avoid_genre_ids; clear Vibe Check genre
        pollution. The write directly edits the persisted Zustand store, so
        reload the calibration route and verify the prefs survived; a pending
        page store update can otherwise overwrite them with the mood/vibe set."""
        preferred, soft_avoid, anchors = self._preview_preferences()
        applied_ok = False
        for attempt in range(3):
            if not self._write_preview_preferences(web, preferred, soft_avoid, anchors):
                web.wait(0.2)
                continue
            try:
                if "/onboarding/taste-calibration" in web.page.url:
                    web.page.reload(wait_until="domcontentloaded")
                else:
                    web.goto("/onboarding/taste-calibration")
            except Exception as exc:
                log.warning("Preview-pref reload failed: %s", exc)
            web.wait(0.5)
            state = self._read_preview_preferences(web)
            if (state
                    and sorted(state.get("preferred") or []) == sorted(preferred)
                    and sorted(state.get("soft") or []) == sorted(soft_avoid)
                    and sorted(state.get("anchors") or []) == sorted(anchors)):
                applied_ok = True
                break
            log.warning("Preview preferences overwritten after reload (attempt %d): got %s",
                        attempt + 1, state)
        if applied_ok:
            self.capture_markers["preview_preferred_genres"] = ",".join(str(g) for g in preferred)
            self.capture_markers["preview_soft_avoid_genres"] = ",".join(str(g) for g in soft_avoid)
            if anchors:
                self.capture_markers["preview_anchor_keys"] = ",".join(anchors)
            log.info("Preview preferences aligned to lookbook: preferred=%s softAvoid=%s anchors=%d",
                     preferred, soft_avoid, len(anchors))
        else:
            log.warning("Preview preferences could not be persisted: preferred=%s softAvoid=%s anchors=%s",
                        preferred, soft_avoid, anchors)
        return preferred

    def _step_taste_calibration(self, web):
        web.wait(0.8)
        if not getattr(self, "_preview_prefs_applied", False):
            self._apply_lookbook_preview_preferences(web)
            self._preview_prefs_applied = True
        # calibration auto-advances; wait for it
        if "/onboarding/taste-calibration" in web.page.url:
            self.mark("calibration_start")
            for _ in range(30):
                if "/onboarding/recommended-for-you" in web.page.url:
                    break
                web.wait(0.3)
            self.mark("calibration_end")
        else:
            # maybe already past it
            pass

    def _step_recommended_for_you(self, web):
        web.wait(1.0)
        if "/onboarding/recommended-for-you" not in web.page.url:
            web.goto("/onboarding/recommended-for-you")
            web.wait(1.0)
        self.mark("recommended_start")
        # Wait for the REAL preview: skeleton posters (aria-label "Loading
        # your recommendations") gone AND Finish Setup visible. Capturing
        # during skeleton load yields generic-looking footage.
        for _ in range(40):
            try:
                skeleton = web.page.locator('[aria-label="Loading your recommendations"]').count() > 0
            except Exception:
                skeleton = False
            if not skeleton and web.exists_text("Finish Setup", timeout=200):
                break
            web.wait(0.5)
        self.mark("recommended_reveal")
        web.wait(3.0)  # payoff hold (content plan: >=1.5s clean)
        self.mark("recommended_hold_end")

        # Finalize/save — current product: "Finish Setup" (signed-in needsSetup
        # user finalizes via POST /api/users/{id}/onboarding/finalize then lands
        # on the saved state with "Start Exploring" -> Stay Connected last).
        try:
            if web.exists_text("Finish Setup", timeout=2000):
                web.click_button("Finish Setup")
                web.wait(2.5)
            elif web.exists_text("Save my taste profile", timeout=2000):
                web.click_button("Save my taste profile")
                web.wait(2.0)
            elif web.exists_text("Go to my feed", timeout=2000):
                web.click_button("Go to my feed")
                web.wait(2.0)
            elif web.exists_text("See my feed", timeout=2000):
                web.click_button("See my feed")
                web.wait(2.0)
        except Exception as e:
            log.warning("Finalize CTA click failed: %s", e)
        # Current web flow lands on stay-connected after save; older builds
        # went straight to /feed. Advance through either.
        for _ in range(20):
            if "/onboarding/stay-connected" in web.page.url or "/feed" in web.page.url:
                break
            if web.exists_text("Start Exploring", timeout=300):
                try:
                    web.click_button("Start Exploring")
                except Exception:
                    pass
            web.wait(0.5)
        if web.exists_text("Start Exploring", timeout=300):
            try:
                web.click_button("Start Exploring")
                web.wait(1.5)
            except Exception:
                pass

    def _tune_feed_via_search(self, web):
        """Opt-in feed tuning (SEED_SEARCH_LIKES): search, open the first result
        and actually like/save it for the first two SEARCH_TERMS so very
        specific feeds (e.g. anime) sharpen beyond onboarding vibes + provider
        selection.

        Likes go through the same /api/interactions/save path as feed likes
        (likeState=true) which invalidates the recommendation cache and
        propagates to the ML feedback summary; UserVectorBuilder folds the
        interaction into the canonical user vector on the next rebuild
        (like weight 1.0, save 1.2). Recorded in full-process captures;
        processing trims by capture_type markers as usual.
        """
        for i, term in enumerate(self.SEARCH_TERMS[:2], start=1):
            query = term.get("query") if isinstance(term, dict) else str(term)
            action = (term.get("action") if isinstance(term, dict) else None) or "like"
            if not query:
                continue
            outcome = {}
            try:
                # Prefixed markers (seed1_*, seed2_*) so the second term
                # doesn't overwrite the first term's window in the sidecar.
                outcome = self._record_search_save_segment(
                    web, query, action=action, marker_prefix=f"seed{i}_") or {}
            except Exception as e:
                log.warning("Search-like tuning failed for '%s': %s", query, e)
            if outcome.get("verified"):
                continue
            # UI click didn't persist a taste signal (overlay swallowing the
            # tap, missing post row, ...): write the same interaction via API.
            hit = self._tmdb_search_first(query)
            creds = getattr(self, "_capture_credentials", None)
            log.info("Seed fallback for %r: ui_outcome=%s hit=%s creds=%s action=%s",
                     query, outcome, bool(hit), bool(creds), action)
            if not hit:
                log.warning("Search-like fallback: no TMDB hit for %r", query)
                continue
            if action not in ("like", "save"):
                continue
            # Preferred: the same write from the authenticated page context.
            if self._save_interaction_via_page(web, hit["tmdbId"], like=(action == "like")):
                continue
            # Last resort: direct API with account credentials.
            if creds:
                self._save_interaction_via_api(
                    creds[0], creds[1], hit["tmdbId"], like=(action == "like"))

    # ------------------------------------------------------------------
    # Search -> detail -> save segment (Type 5 payoff)
    # ------------------------------------------------------------------
    # Detail actions per intent, in preference order: (button name, exact).
    #   like  -> Like writes like_state via /api/interactions/save (vector 1.0)
    #   save  -> Save writes save_state (vector 1.2, strongest positive)
    #   track -> Track title is the Type 5 visual payoff; it only opens the
    #            tracking sheet, so it must never stand in for a like.
    DETAIL_ACTIONS = {
        "like": (("Like", True), ("Save", False)),
        "save": (("Save", False), ("Like", True)),
        "track": (("Track title", False), ("Like", True), ("Save", False)),
    }

    @classmethod
    def _detail_actions(cls, action: Optional[str]) -> list:
        key = (action or "track").lower()
        return list(cls.DETAIL_ACTIONS.get(key, cls.DETAIL_ACTIONS["like"]))

    def _record_search_save_segment(self, web, query: Optional[str] = None,
                                    action: Optional[str] = None,
                                    marker_prefix: str = ""):
        """/search -> open first result -> perform the intent's detail action.

        Markers <prefix>search_start / detail_open / saved_end let processing
        trim to this segment (training passes seed1_/seed2_ so terms don't
        overwrite each other). `action`: like | save | track (default track
        for the Type 5 payoff; training passes the SEARCH_TERMS action). Only
        like/save write taste signals the recommendation vector consumes.
        """
        def mark(key: str):
            self.mark(f"{marker_prefix}{key}")

        if not query:
            first = self.SEARCH_TERMS[0] if self.SEARCH_TERMS else None
            query = (first.get("query") if isinstance(first, dict) else first) or self.genre_prompt
        # Record what was searched so the edit script can name the title.
        self.capture_markers["search_query"] = str(query)
        self.capture_markers["hero_title"] = str(query)
        web.goto("/search")
        web.wait(1.5)
        mark("search_start")
        try:
            inp = web.page.get_by_placeholder("Search", exact=False).first
            inp.fill(query)
        except Exception:
            try:
                web.page.locator('input[type="search"], input').first.fill(query)
            except Exception as e:
                log.warning("Search input not found: %s", e)
                return
        web.press("Enter")
        web.wait(2.0)
        try:
            cards = web.page.locator('a[href*="/post/"], a[href*="/title/"], a[href*="/movie/"], a[href*="/tv/"]')
            if cards.count() > 0:
                cards.first.click()
            else:
                web.page.locator("img").nth(1).click()
        except Exception:
            pass
        web.wait(2.0)
        mark("detail_open")

        # A search result can be a TMDB title with no post row yet; like/save
        # only attach to a real post. "View as Post" creates it when offered.
        try:
            vap = web.page.get_by_role("button", name="View as Post")
            if vap.count() > 0:
                vap.first.click(timeout=3000)
                web.wait(2.5)
                mark("detail_post_created")
        except Exception:
            pass

        # The detail/post view can still be loading; wait for one of the
        # intended action buttons before clicking.
        for _ in range(12):
            try:
                if any(web.page.get_by_role("button", name=n, exact=e).count() > 0
                       for n, e in self._detail_actions(action)):
                    break
            except Exception:
                pass
            web.wait(1.0)

        # Show streaming availability (TMDB/JustWatch) from the detail page
        # BEFORE opening the tracking sheet, so the providers card is on
        # screen cleanly in the clip. Skipped when the title has no providers.
        providers = self._reveal_watch_providers(web)
        if providers:
            log.info("Search segment: streaming availability shown: %s",
                     ", ".join(providers))

        # Record the /interactions/save status so a like can be verified at
        # the persistence layer, not just by button appearance.
        save_statuses: list = []

        def _on_save_response(resp):
            try:
                if "/interactions/save" in resp.url:
                    save_statuses.append(resp.status)
            except Exception:
                pass
        try:
            web.page.on("response", _on_save_response)
        except Exception:
            pass

        def _on_request(req):
            try:
                if "/interactions/" in req.url or req.url.rstrip("/").endswith("/like"):
                    log.info("Search segment request: %s %s", req.method, req.url)
            except Exception:
                pass
        try:
            web.page.on("request", _on_request)
        except Exception:
            pass

        # Poster-detail actions (current UI: PosterActions). Exact "Like" so an
        # already-liked title ("Unlike") is never toggled off.
        clicked = None
        for name, exact in self._detail_actions(action):
            try:
                btn = web.page.get_by_role("button", name=name, exact=exact)
                if btn.count() > 0:
                    if self._robust_click(web, btn.first, name):
                        clicked = name
                        break
                    log.warning("Search segment: %s exists but is not clickable", name)
            except Exception as e:
                log.warning("Search segment: %s lookup failed: %s", name, e)
                continue

        verified = None
        if clicked == "Like":
            # The like only counts once likeState=true is persisted. Verify at
            # the network layer (POST /interactions/save < 300) and fall back
            # to the aria-label flip ("Like" -> "Unlike").
            verified = False
            for _ in range(10):
                if save_statuses:
                    verified = save_statuses[-1] < 300
                    break
                try:
                    if web.page.get_by_role("button", name="Unlike", exact=True).count() > 0:
                        verified = True
                        break
                except Exception:
                    pass
                web.wait(0.5)
            mark("like_verified" if verified else "like_failed")
            if verified:
                log.info("Search segment: like registered (%s) save_status=%s",
                         query, save_statuses)
            else:
                log.warning("Search segment: like NOT confirmed for %r "
                            "(save_status=%s, button still 'Like')", query, save_statuses)
                self._debug_dump(web, f"like_unconfirmed_{marker_prefix or 'type5'}")
        elif clicked:
            log.info("Search segment detail action: %s (%s)", clicked, query)
        else:
            log.warning("Search segment: no detail action found for %r", query)
            self._debug_dump(web, f"search_noaction_{marker_prefix or 'type5'}")
        web.wait(0.5)
        # Close the Track title / tracking sheet so the detail page is visible
        # again before the closing CTA.
        try:
            for btn_name in ("Done", "Close"):
                btn = web.page.get_by_role("button", name=btn_name, exact=True)
                if btn.count() > 0 and btn.first.is_visible():
                    btn.first.click(timeout=2000)
                    web.wait(0.35)
                    break
        except Exception as exc:
            log.debug("Tracking sheet close failed (non-fatal): %s", exc)
        mark("saved_end")
        # verified: True/False for a like, None when the action can't be
        # confirmed from the UI (save/track) so callers can fall back.
        return {"action": clicked, "verified": verified}

    def _reveal_watch_providers(self, web) -> list:
        """Scroll the detail page to the WatchProviders card and scrape the
        provider names it shows. Returns [] when the title has no availability
        data (the page simply omits the card). Non-fatal."""
        try:
            page = web.page
            labels = (
                ("Stream:", True),
                ("Rent:", True),
                ("Buy:", True),
                ("Data provided by JustWatch", False),
            )
            loc = None
            for text, exact in labels:
                try:
                    cand = page.get_by_text(text, exact=exact)
                    if cand.count() > 0:
                        loc = cand.first
                        break
                except Exception:
                    continue
            if loc is None:
                self.capture_markers["providers_available"] = False
                return []
            try:
                loc.evaluate(
                    "el => el.scrollIntoView({behavior: 'smooth', block: 'center'})")
            except Exception:
                try:
                    loc.scroll_into_view_if_needed()
                except Exception:
                    pass
            web.wait(0.8)
            names = []
            try:
                card = loc.locator(
                    'xpath=ancestor::div[contains(@class,"rounded-xl")][1]')
                for el in card.locator('a[title]').all():
                    try:
                        title = (el.get_attribute('title') or '').strip()
                    except Exception:
                        title = ''
                    if title and title not in names:
                        names.append(title)
            except Exception as exc:
                log.debug("provider name scrape failed (non-fatal): %s", exc)
            self.capture_markers["providers_available"] = True
            if names:
                self.capture_markers["stream_providers"] = ", ".join(names[:6])
            self.mark("providers_shown")
            web.wait(1.0)
            return names
        except Exception as exc:
            log.warning("Watch-provider reveal failed (non-fatal): %s", exc)
            return []

    def _record_watchlist_segment(self, web):
        """Type 4 screen segment: open the seeded shared list -> scroll.

        Prefers the API-seeded watchlist (direct /watchlist/<id>); falls back
        to /watchlists first-link. Guarded/non-fatal: a fresh account may
        have no lists yet, in which case this records briefly and moves on.
        """
        self.mark("watchlist_start")
        try:
            if self._seeded_watchlist_id:
                web.goto(f"/watchlist/{self._seeded_watchlist_id}")
                web.wait(2.0)
                self._dismiss_banners(web)
                self.mark("watchlist_open")
                for _ in range(3):
                    web.swipe_up()
                    web.wait(0.8)
                # Payoff action: open the first title from the seeded list.
                try:
                    poster = web.page.locator('a[href*="/post/"]').first
                    if poster.count() > 0:
                        poster.click(timeout=3000)
                        web.wait(2.0)
                        self.mark("watchlist_detail")
                except Exception as e:
                    log.warning("Watchlist detail open failed (non-fatal): %s", e)
                return
            web.goto("/watchlists")
            web.wait(2.0)
            link = web.page.locator('a[href*="/watchlist/"]').first
            if link.count() > 0:
                link.click(timeout=3000)
                web.wait(2.0)
                self._dismiss_banners(web)
                self.mark("watchlist_open")
                for _ in range(3):
                    web.swipe_up()
                    web.wait(0.8)
            else:
                log.warning("No watchlist link found on /watchlists")
        finally:
            self.mark("watchlist_end")

    # ------------------------------------------------------------------
    # Type 2: story-card sheet (web parity with the mobile Story sheet)
    # ------------------------------------------------------------------
    # Variant chips rendered by bingewise-web StoryCardSheet
    # (STORY_VARIANT_OPTIONS in src/lib/og/watchlist.ts). The studio-slideshow
    # flow downloads ONE cover (STORY_COVER_VARIANT); the full list is only a
    # fallback when the seeded watchlist items cannot be fetched.
    STORY_VARIANTS = ["Polaroid", "Collage", "Fan", "Film Strip", "Streaming UI"]
    STORY_COVER_VARIANT = "Polaroid"

    def _download_story_card(self, web, label: str, index: int, variant: str,
                             *, click_required: bool = True):
        """Select a story-card variant (unless it's already the default) and
        download its PNG into the slug's story-card folder."""
        from video.choreography import story_card_export

        clicked = True
        try:
            web.click_button(label, exact=True)
        except Exception as e:
            clicked = False
            log.warning("Story variant %r not selectable: %s", label, e)
        if click_required and not clicked:
            return None
        web.wait(1.2)
        try:
            with web.page.expect_download(timeout=15000) as download_info:
                web.click_button("Download PNG")
            download = download_info.value
            tmp_path = download.path()
            if tmp_path:
                return story_card_export.store_card(tmp_path, self.name, index, variant)
        except Exception as e:
            log.warning("Story card download failed for %r: %s", label, e)
        return None

    def _record_story_card_segment(self, web):
        """Type 2 screen segment: open a populated watchlist -> "Share story
        card" sheet -> download ONE cover card + capture the watchlist items.

        The watcher turns that into a Marketing Studio-style slideshow Reel:
        cover -> one body card per watchlist item -> CTA (see
        video/choreography/story_card_cards.py). If the watchlist payload
        can't be fetched, falls back to cycling every cover variant so the
        legacy artifact slideshow still works. Guarded: a missing
        watchlist/card sheet records briefly and moves on instead of killing
        the run.
        """
        from video.choreography import story_card_cards, story_card_export

        self.mark("story_start")
        try:
            if self._seeded_watchlist_id:
                web.goto(f"/watchlist/{self._seeded_watchlist_id}")
            else:
                web.goto("/watchlists")
                link = web.page.locator('a[href*="/watchlist/"]').first
                if link.count() == 0:
                    log.warning("No watchlist available for story-card capture")
                    return
                link.click(timeout=3000)
            web.wait(2.0)

            self._dismiss_banners(web)
            web.click_button("Share story card")
            web.wait_for_text("Share your watchlist story")
            web.wait(1.5)
            self.mark("story_sheet_open")

            story_card_export.reset_cards(self.name)
            watchlist = None
            if self._seeded_watchlist_id:
                watchlist = story_card_export.fetch_watchlist(self._seeded_watchlist_id)
            items = (watchlist or {}).get("items") or []
            saved = []
            if items:
                # One cover design (not every variant); body cards per item +
                # CTA are rendered from these markers by the watcher.
                cover = self._download_story_card(
                    web, self.STORY_COVER_VARIANT, 0, "cover", click_required=False)
                if cover:
                    saved.append(cover)
                self.capture_markers.update(
                    story_card_export.watchlist_marker_fields(watchlist))
                self.capture_markers["story_card_mode"] = "studio_slideshow"
                self.capture_markers["story_card_body_count"] = len(items)
                log.info("Story-card studio slideshow source: 1 cover + %d item body card(s) + CTA",
                         len(items))
            else:
                log.warning("Watchlist items unavailable for story-card slideshow — "
                            "falling back to story-card variant sheet")
                for i, label in enumerate(self.STORY_VARIANTS):
                    path = self._download_story_card(web, label, i, label)
                    if path:
                        saved.append(path)
                self.capture_markers["story_card_mode"] = "variants"

            self.capture_markers["story_card_dir"] = story_card_export.cards_dir(self.name)
            self.capture_markers["story_card_count"] = len(saved)
            log.info("Story card capture: %d card(s) exported (mode=%s)",
                     len(saved), self.capture_markers.get("story_card_mode"))
        finally:
            self.mark("story_end")

    # ------------------------------------------------------------------
    # Recording pass: feed + explore
    # ------------------------------------------------------------------
    def _wait_for_feed_ready(self, web, timeout_s: float = None) -> bool:
        """Feed can sit on a 'recommendations are being prepared' placeholder
        after Finish Setup while the backend builds the vector. Wait it out
        (Retry button / reload) and dismiss the cookie banner BEFORE the
        recorded feed segment starts, so footage isn't an empty state."""
        if timeout_s is None:
            timeout_s = float(os.getenv("WEB_FEED_READY_TIMEOUT", "90"))
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                accept = web.page.get_by_role("button", name="Accept essential only")
                if accept.count() > 0:
                    accept.first.click(timeout=1500)
                    web.wait(0.5)
            except Exception:
                pass
            if not web.exists_text("Your recommendations are being prepared", timeout=300):
                # Wait for actual feed cards (not the grey skeleton placeholders)
                # before marking feed_start: the skeleton can persist a couple of
                # seconds after the placeholder message disappears.
                for _ in range(40):
                    try:
                        for label in ("Like", "Unlike", "Save", "Unsave"):
                            if web.page.get_by_role("button", name=label, exact=True).count() > 0:
                                return True
                    except Exception:
                        pass
                    web.wait(0.25)
                return True
            try:
                retry = web.page.get_by_role("button", name="Try again")
                if retry.count() > 0:
                    retry.first.click(timeout=1500)
                else:
                    web.goto("/feed")
            except Exception:
                pass
            web.wait(3.0)
        log.warning("Feed not ready after %.0fs (recording placeholder state)", timeout_s)
        return False

    def _wait_for_explore_ready(self, web, timeout_s: float = 45.0) -> bool:
        """Wait for the personalized Explore trailer deck to render cards
        (not the loading spinner / "still personalizing" empty state) before
        recording any Explore footage."""
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            self._dismiss_banners(web)
            try:
                if web.page.locator("[data-trailer-card]").count() > 0:
                    return True
            except Exception:
                pass
            web.wait(0.4)
        log.warning("Explore cards not ready after %.0fs", timeout_s)
        return False

    def _record_feed_and_explore(self, web, include_explore: bool = True):
        # Feed
        feed_payloads: list = []
        self._capture_json_responses(web, "/api/recommendations/", feed_payloads)
        web.goto("/feed")
        web.wait(2.5)
        self._wait_for_feed_ready(web)
        self._dismiss_banners(web)
        self.mark("feed_start")
        # Start scrolling quickly so the compact edit shows real feed motion
        # (first card visible ~0.85s, then one card per ~1.75s).
        for i in range(self.FEED_SCROLLS):
            web.wait(0.85 if i == 0 else 1.2)
            if not web.scroll_reels_down():
                web.swipe_up()
            web.wait(0.55)
        self.mark("feed_end")

        # Audit trail: the first-results titles (with genre ids) the backend
        # actually served, so a run can be judged without watching the video.
        entries: list = []
        seen: set = set()
        for payload in feed_payloads:
            for post in self._posts_from_payload(payload):
                title = str(post.get("title") or "").strip()
                if not title or title in seen:
                    continue
                seen.add(title)
                genres = ",".join(str(g) for g in self._genre_ids_of(post))
                entries.append(f"{title} [{genres}]")
        if entries:
            self.capture_markers["feed_titles"] = " | ".join(entries[:20])
            log.info("Feed first refresh: %s", self.capture_markers["feed_titles"])
        else:
            log.warning("Feed first refresh: no recommendation payload captured")

        if include_explore:
            # Explore trailer deck. Capture only settled, actually-playing
            # trailers: waiting for the pooled player avoids the black/loading
            # iframe gaps seen when scrolling on a fixed timer.
            explore_payloads: list = []
            self._capture_json_responses(web, "/api/recommendations/", explore_payloads)
            web.goto("/explore")
            self._wait_for_explore_ready(web)
            self._dismiss_banners(web)
            first_key = web.wait_for_youtube_playing(timeout_s=30.0)
            if first_key:
                log.info("Explore trailer 1 playing: %s", first_key)
                self.capture_markers["explore_first_key"] = first_key
            else:
                log.warning("Explore trailer 1 never reported playing; fixed wait")
                web.wait(2.0)
            # Lead in after playback starts so the first recorded frame is a
            # rendered trailer, not its initial black frame.
            web.wait(0.5)
            self._dismiss_banners(web)
            self.mark("explore_start")
            web.wait(2.5)
            self.mark("explore_scroll_1")
            if not web.scroll_reels_down():
                web.scroll_down(700)
            second_key = web.wait_for_youtube_playing(
                timeout_s=30.0, exclude_key=first_key)
            if second_key:
                log.info("Explore trailer 2 playing: %s", second_key)
                self.capture_markers["explore_second_key"] = second_key
            else:
                log.warning("Explore trailer 2 never reported playing; fixed wait")
                web.wait(2.0)
            web.wait(0.45)
            self.mark("explore_card_2")
            # Hold the second trailer long enough for the compact explore-only
            # edit (the 3s story CTA overlays the timeline tail).
            web.wait(5.8)
            self.mark("explore_end")

            entries: list = []
            seen: set = set()
            for payload in explore_payloads:
                for post in self._posts_from_payload(payload):
                    title = str(post.get("title") or "").strip()
                    if not title or title in seen:
                        continue
                    seen.add(title)
                    genres = ",".join(str(g) for g in self._genre_ids_of(post))
                    entries.append(f"{title} [{genres}]")
            if entries:
                self.capture_markers["explore_titles"] = " | ".join(entries[:20])
                log.info("Explore first refresh: %s", self.capture_markers["explore_titles"])
            else:
                log.warning("Explore first refresh: no recommendation payload captured")

    # ------------------------------------------------------------------
    # Watchlist seeding via the publish endpoint (Type 4 prerequisite)
    # ------------------------------------------------------------------

    def _api_login(self, base_url: str, username: str, password: str) -> Optional[str]:
        """POST /api/auth/login on the backend API; return accessToken or None."""
        body = json.dumps({"username": username, "password": password}).encode()
        req = urllib.request.Request(
            f"{base_url}/api/auth/login", data=body, method="POST",
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode())
            return data.get("accessToken")
        except Exception as e:
            log.warning("Seed login failed: %s", e)
            return None

    def _tmdb_search_first(self, title: str) -> Optional[dict]:
        """First TMDB movie/tv hit for a title, shaped as a publish item."""
        if not TMDB_API_KEY:
            return None
        qs = urllib.parse.urlencode(
            {"api_key": TMDB_API_KEY, "query": title, "include_adult": "false"})
        req = urllib.request.Request(
            f"https://api.themoviedb.org/3/search/multi?{qs}",
            headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                results = json.loads(resp.read().decode()).get("results") or []
        except Exception as e:
            log.warning("TMDB search failed for %r: %s", title, e)
            return None
        for hit in results:
            media_type = hit.get("media_type")
            if media_type not in ("movie", "tv"):
                continue
            year_raw = (hit.get("release_date") or hit.get("first_air_date") or "")[:4]
            return {
                "tmdbId": hit.get("id"),
                "mediaType": media_type,
                "title": hit.get("title") or hit.get("name") or title,
                "posterPath": hit.get("poster_path"),
                "backdropPath": hit.get("backdrop_path"),
                "overview": hit.get("overview"),
                "releaseYear": int(year_raw) if year_raw.isdigit() else None,
            }
        return None

    def _hero_and_seed_titles(self) -> tuple[Optional[str], list]:
        """Split vibe titles into (hero, seed): hero is the one title NOT in
        the seeded list — it's Tracked/added on camera in the update act and
        revealed on refresh in the recipient act (Type 4 dual capture)."""
        titles = [t for t in (self.VIBE_LIKE_KEYWORDS or []) if t]
        if len(titles) >= 4:
            return titles[0], titles[1:8]
        return None, titles[:8]

    def _save_interaction_via_page(self, web, tmdb_id: int, like: bool = True) -> bool:
        """POST /api/interactions/save from the authenticated page context.

        Uses the browser session (httpOnly cookies) and the user id from the
        persisted session, so it is exactly the write the Like button makes
        (like_state -> UserVectorBuilder + ML feedback propagation) without
        depending on separate API credentials.
        """
        try:
            status = web.page.evaluate(
                """async ({tmdbId, like}) => {
                    const raw = localStorage.getItem('bingewise-session');
                    const user = raw ? (JSON.parse(raw).user || {}) : {};
                    if (!user || !user.userId) return -1;
                    const now = Date.now();
                    const res = await fetch('/api/backend/api/interactions/save', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({
                            interactionId: null,
                            userId: user.userId,
                            postId: null,
                            tmdbId,
                            startTimestamp: now - 1000,
                            endTimestamp: now,
                            likeState: like,
                            saveState: false,
                            commentButtonPressed: false,
                        }),
                    });
                    return res.status;
                }""",
                {"tmdbId": tmdb_id, "like": like},
            )
        except Exception as e:
            log.warning("Interaction save via page failed: %s", e)
            return False
        log.info("Interaction save via page for tmdb %s -> HTTP %s", tmdb_id, status)
        return isinstance(status, int) and 200 <= status < 300

    def _save_interaction_via_api(self, username: str, password: str,
                                  tmdb_id: int, like: bool = True) -> bool:
        """POST /api/interactions/save for a title: the exact same write the
        Like/Save buttons make (like_state feeds UserVectorBuilder + ML
        feedback propagation). Used when the recorded UI click doesn't
        register, so training still changes the algorithm."""
        base = os.getenv("BINGEWISE_API_URL", "https://api-bingewise.com").rstrip("/")
        login_body = json.dumps({"username": username, "password": password}).encode()
        req = urllib.request.Request(
            f"{base}/api/auth/login", data=login_body, method="POST",
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode())
        except Exception as e:
            log.warning("Interaction API login failed: %s", e)
            return False
        token = data.get("accessToken")
        user_id = (data.get("user") or {}).get("id")
        if not token or not user_id:
            log.warning("Interaction API: login response missing token/user id")
            return False
        now = int(time.time() * 1000)
        payload = {
            "interactionId": None, "userId": user_id, "postId": None,
            "tmdbId": tmdb_id, "startTimestamp": now - 1000, "endTimestamp": now,
            "likeState": like, "saveState": False, "commentButtonPressed": False,
        }
        req = urllib.request.Request(
            f"{base}/api/interactions/save", data=json.dumps(payload).encode(),
            method="POST",
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                log.info("Interaction saved via API for tmdb %s (HTTP %s)", tmdb_id, resp.status)
                return True
        except urllib.error.HTTPError as e:
            log.warning("Interaction API failed for tmdb %s: HTTP %s", tmdb_id, e.code)
        except Exception as e:
            log.warning("Interaction API failed for tmdb %s: %s", tmdb_id, e)
        return False

    def _add_watchlist_item_via_api(self, username: str, password: str, watchlist_id: int, title: str) -> bool:
        """POST /api/watchlists/{id}/items (backend) with a Bearer token from a
        direct login — the same endpoint the web app's addItem mutation uses."""
        base = os.getenv("BINGEWISE_API_URL", "https://api-bingewise.com").rstrip("/")
        token = self._api_login(base, username, password)
        if not token:
            return False
        hit = self._tmdb_search_first(title)
        if not hit:
            log.warning("API add-item: no TMDB hit for %r", title)
            return False
        # Hero title should appear FIRST on the recipient's refreshed list:
        # try position=1, fall back to append if the backend rejects it.
        for payload in ({**hit, "position": 1}, hit):
            body = json.dumps(payload).encode()
            req = urllib.request.Request(
                f"{base}/api/watchlists/{watchlist_id}/items", data=body, method="POST",
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    log.info("API added %r to watchlist %s (HTTP %s)", title, watchlist_id, resp.status)
                    return True
            except urllib.error.HTTPError as e:
                if e.code == 400 and "position" in payload:
                    continue
                log.warning("API add-item failed: HTTP %s", e.code)
                return False
            except Exception as e:
                log.warning("API add-item failed: %s", e)
                return False
        return False

    def _seed_watchlist_via_page(self, web, titles: list, name: Optional[str] = None) -> Optional[int]:
        """Seed a public watchlist from the authenticated web page session via
        the app's own backend proxy (/api/backend/api/watchlists/publish), so
        the account/backend match the browser exactly."""
        titles = [t for t in (titles or []) if t]
        if not titles:
            return None
        items = []
        for title in titles:
            hit = self._tmdb_search_first(title)
            if hit:
                hit["position"] = len(items) + 1
                items.append(hit)
            else:
                log.warning("Seed title not resolved on TMDB: %r", title)
        if len(items) < 3:
            log.warning("Only %d seed titles resolved on TMDB; skipping page watchlist seed", len(items))
            return None
        payload = {
            "name": name or f"{self.genre_prompt} picks",
            "description": f"Seeded by web capture choreography ({self.genre_prompt})",
            "coverColor": "#7C3AED",
            "isPublic": True,
            "items": items,
        }
        try:
            result = web.page.evaluate(
                """async (payload) => {
                    const res = await fetch('/api/backend/api/watchlists/publish', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify(payload),
                    });
                    let data = null;
                    try { data = await res.json(); } catch (e) {}
                    return {status: res.status, data};
                }""",
                payload,
            )
        except Exception as e:
            log.warning("Page watchlist seed failed: %s", e)
            return None
        status = result.get("status") if isinstance(result, dict) else None
        data = result.get("data") if isinstance(result, dict) else None
        if not isinstance(status, int) or not (200 <= status < 300):
            log.warning("Page watchlist publish failed: status=%s data=%s", status, str(data)[:300])
            return None
        data = data if isinstance(data, dict) else {}
        watchlist = data.get("watchlist") or {}
        watchlist_id = watchlist.get("id")
        log.info("Seeded watchlist %s via page (%s items, deepLink=%s)",
                 watchlist_id, data.get("addedItems"), data.get("deepLink"))
        return watchlist_id

    def _move_watchlist_item_to_top_via_page(self, web, watchlist_id: int,
                                             title: str, item_id: Optional[int] = None) -> bool:
        """Move the freshly added hero item to position 1 using the authenticated
        page session, so the recipient's refreshed list shows it at the top
        instead of appended below the fold (the TrackSheet add POST has no
        position field; PUT /items/{id}/position does)."""
        if not watchlist_id or not (title or item_id):
            return False
        try:
            result = web.page.evaluate(
                """async ({watchlistId, title, itemId}) => {
                    let id = itemId;
                    if (!id) {
                        const res = await fetch(`/api/backend/api/watchlists/${watchlistId}`);
                        if (!res.ok) return {ok: false, status: res.status};
                        const data = await res.json();
                        const items = data.items || [];
                        const needle = (title || '').toLowerCase();
                        const match = items.find(it => needle && (it.title || '').toLowerCase().includes(needle))
                            || items.find(it => needle && needle.includes((it.title || '').toLowerCase()))
                            || items[items.length - 1];
                        if (!match) return {ok: false, status: 0, reason: 'item not found'};
                        id = match.id;
                    }
                    const r2 = await fetch(`/api/backend/api/watchlists/${watchlistId}/items/${id}/position`, {
                        method: 'PUT',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({newPosition: 1}),
                    });
                    return {ok: r2.ok, status: r2.status, itemId: id};
                }""",
                {"watchlistId": watchlist_id, "title": title, "itemId": item_id},
            )
            ok = bool(isinstance(result, dict) and result.get("ok"))
            log.info("Watchlist reposition-to-top %r in %s -> ok=%s %s",
                     title, watchlist_id, ok, result)
            return ok
        except Exception as e:
            log.warning("Watchlist reposition-to-top failed for %r: %s", title, e)
            return False

    def _add_watchlist_item_via_page(self, web, watchlist_id: int, title: str) -> bool:
        """Add a title to a watchlist using the authenticated page session's
        backend proxy (exact same request the TrackSheet sends)."""
        hit = self._tmdb_search_first(title)
        if not hit:
            return False
        try:
            status = web.page.evaluate(
                """async ({watchlistId, item}) => {
                    const res = await fetch(`/api/backend/api/watchlists/${watchlistId}/items`, {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify(item),
                    });
                    return res.status;
                }""",
                {"watchlistId": watchlist_id, "item": hit},
            )
            log.info("Page add-item for %r to watchlist %s -> HTTP %s", title, watchlist_id, status)
            return isinstance(status, int) and 200 <= status < 300
        except Exception as e:
            log.warning("Page add-item failed for %r: %s", title, e)
            return False

    def _record_watchlist_add_segment(self, web, query: str, watchlist_id: int,
                                      watchlist_name: str) -> dict:
        """On-camera add flow for shared_watchlist updater:

        /search → first result detail → Track title sheet → tap the seeded
        watchlist row → confirm POST /watchlists/{id}/items succeeded.
        Marks search_start, detail_open, track_sheet_open, saved_end.
        """
        outcome = {"verified": False, "title": query, "action": "add_to_list"}
        web.goto("/search")
        web.wait(1.5)
        self.mark("search_start")
        try:
            inp = web.page.get_by_placeholder("Search", exact=False).first
            inp.fill(query)
        except Exception:
            try:
                web.page.locator('input[type="search"], input').first.fill(query)
            except Exception as e:
                log.warning("Watchlist add: search input not found: %s", e)
                return outcome
        web.press("Enter")
        web.wait(2.0)
        # Wait for media results and open the first movie/TV result.
        for _ in range(12):
            try:
                cards = web.page.locator('a[href*="/post/"]')
                if cards.count() > 0:
                    break
            except Exception:
                pass
            web.wait(0.5)
        try:
            cards = web.page.locator('a[href*="/post/"]')
            if cards.count() > 0:
                cards.first.click(timeout=4000)
            else:
                web.page.locator("img").nth(1).click()
        except Exception as e:
            log.warning("Watchlist add: result click failed: %s", e)
        web.wait(2.0)
        self.mark("detail_open")

        # Capture the detail title for recipient reveal matching.
        try:
            h1 = web.page.locator("h1").first
            if h1.count() > 0:
                t = (h1.inner_text(timeout=1200) or "").strip()
                if (t and len(t) < 120
                        and t.lower() not in {"search", "feed", "explore",
                                              "bingewise", "lists", "following"}):
                    outcome["title"] = t
        except Exception:
            pass

        # Wait for actionable poster buttons (Track title has aria-label).
        track_btn = None
        for _ in range(16):
            try:
                btn = web.page.get_by_role("button", name="Track title", exact=True).first
                if btn.count() > 0 and btn.is_visible():
                    track_btn = btn
                    break
            except Exception:
                pass
            web.wait(0.5)
        if track_btn is not None:
            self._robust_click(web, track_btn, "Track title")
        else:
            log.warning("Watchlist add: Track title button not found on detail")
            if not web.exists_text("Track title", timeout=1000):
                return outcome
        web.wait(0.8)

        # TrackSheet: wait for list picker rows.
        for _ in range(12):
            if web.exists_text("Add to a list", timeout=200):
                break
            web.wait(0.4)
        self.mark("track_sheet_open")

        # Listen for the real add request on the app's backend proxy.
        add_statuses: list = []
        add_item_ids: list = []

        def _on_add_response(resp):
            try:
                if (f"/watchlists/{watchlist_id}/items" in resp.url
                        and "/items/" not in resp.url.split("/items", 1)[1]
                        and resp.request.method.upper() == "POST"):
                    add_statuses.append(resp.status)
                    if 200 <= resp.status < 300:
                        try:
                            payload = resp.json()
                            item_id = (payload or {}).get("id") if isinstance(payload, dict) else None
                            if item_id is None and isinstance(payload, dict):
                                item_id = ((payload.get("item") or {}).get("id")
                                           if isinstance(payload.get("item"), dict) else None)
                            if item_id:
                                add_item_ids.append(item_id)
                        except Exception:
                            pass
            except Exception:
                pass
        try:
            web.page.on("response", _on_add_response)
        except Exception:
            pass

        clicked_row = None
        for _ in range(16):
            try:
                rows = web.page.get_by_role(
                    "button", name=re.compile(re.escape(watchlist_name), re.I))
                for i in range(rows.count()):
                    row = rows.nth(i)
                    try:
                        if row.is_visible():
                            clicked_row = row
                            break
                    except Exception:
                        pass
                if clicked_row is not None:
                    break
            except Exception:
                pass
            web.wait(0.5)
        if clicked_row is not None:
            self._robust_click(web, clicked_row, f"watchlist row {watchlist_name!r}")
            web.wait(0.6)
        else:
            log.warning("Watchlist add: seeded list row %r not found in TrackSheet", watchlist_name)

        # Verify add via network status or disabled/check state.
        for _ in range(16):
            if any(200 <= s < 300 for s in add_statuses):
                outcome["verified"] = True
                break
            try:
                if clicked_row is not None and clicked_row.is_disabled():
                    outcome["verified"] = True
                    break
            except Exception:
                pass
            web.wait(0.5)
        log.info("Watchlist add via UI: row_clicked=%s statuses=%s verified=%s title=%r",
                 clicked_row is not None, add_statuses, outcome["verified"], outcome["title"])
        if add_item_ids:
            outcome["item_id"] = add_item_ids[-1]
        if outcome.get("verified"):
            # TrackSheet POST appends at the end; move hero to #1 so the
            # recipient refresh reveal shows the new item at the top.
            outcome["repositioned"] = self._move_watchlist_item_to_top_via_page(
                web, watchlist_id, outcome.get("title") or query, outcome.get("item_id"))
        # Close the tracking sheet cleanly (best-effort).
        try:
            close_btn = web.page.get_by_role("button", name="Close", exact=True).first
            if close_btn.count() > 0 and close_btn.is_visible():
                close_btn.click(timeout=1200)
                web.wait(0.3)
        except Exception:
            pass
        web.wait(0.6)
        self.mark("saved_end")
        return outcome

    def execute_dual(self, web_a, web_b, capture_type: str = "shared_watchlist") -> dict:
        """Simultaneous two-account shared_watchlist capture (updater + recipient).

        A registers/onboards and seeds a public list WITHOUT the hero title;
        B registers/onboards and views the list (before state); A adds the
        hero title on camera (search -> detail -> Track title, then the same
        add synced into the list via the API); B reloads the list and the
        hero title appears (refresh reveal -> detail payoff). Both browsers
        record the whole time; markers are per-account timelines.

        Returns dict with seeded_watchlist_id, hero_title, and per-account
        capture_markers (primary = recipient/B, updater = A).
        """
        password = ACCOUNT_PASSWORD
        capture_type = normalize_capture_type(capture_type, "shared_watchlist")
        self._capture_type = capture_type
        self._recording_start = web_a._start_time
        self.capture_markers["recording_start"] = 0.0
        self._capture_credentials = None  # set per-account below

        other = type(self)()
        other._capture_type = capture_type
        other._recording_start = web_b._start_time
        other.capture_markers["recording_start"] = 0.0
        # Primary=recipient(B) video has the hook prepended; updater(A)=0.
        # u_time = (primary_time - hook_end) + (B_start - A_start). Stored as an
        # int (ms) so the marker writer passes it through verbatim.
        clock_offset_ms = int(round((web_b._start_time - web_a._start_time) * 1000))
        self.capture_markers["dual_clock_offset_ms"] = clock_offset_ms
        other.capture_markers["dual_clock_offset_ms"] = clock_offset_ms
        log.info("shared_watchlist dual: updater start offset=%+dms (B-A)", clock_offset_ms)

        ts_a = int(time.time())
        user_a, email_a = f"bwdemo{ts_a}", f"bw{ts_a}@{ACCOUNT_EMAIL_DOMAIN}"
        self._capture_credentials = (user_a, password)
        self._register(web_a, name="Alex Rivera", username=user_a, email=email_a, password=password)
        self._preset_consent(web_a)
        self._complete_onboarding(web_a)

        ts_b = int(time.time())
        user_b, email_b = f"bwdemo{ts_b}", f"bw{ts_b}@{ACCOUNT_EMAIL_DOMAIN}"
        other._capture_credentials = (user_b, password)
        other._register(web_b, name="Jamie Rivera", username=user_b, email=email_b, password=password)
        other._preset_consent(web_b)
        other._complete_onboarding(web_b)

        hero, seed_titles = self._hero_and_seed_titles()
        watchlist_name = f"{self.genre_prompt} picks"
        seeded_id = self._seed_watchlist_via_page(web_a, seed_titles, name=watchlist_name)
        if not seeded_id:
            log.info("shared_watchlist dual: page seed failed, falling back to direct API seed")
            seeded_id = self._seed_watchlist_via_api(user_a, password, titles=seed_titles)
        self._seeded_watchlist_id = seeded_id
        log.info("shared_watchlist dual: seeded watchlist=%s (%r) hero=%r",
                 seeded_id, watchlist_name, hero)

        if seeded_id:
            # Recipient BEFORE state (hero absent).
            web_b.goto(f"/watchlist/{seeded_id}")
            web_b.wait(2.0)
            other._dismiss_banners(web_b)
            other.mark("watchlist_start")
            # Keep the list at the top for the split-screen window: the dual
            # view shows this page beside the updater searching/adding, and the
            # refresh gesture below requires scrollTop == 0.

            # Updater adds the hero title ON CAMERA through the real UI
            # (search -> detail -> Track title -> tap seeded list row), with
            # API fallback if the UI add wasn't confirmed.
            added_title = hero
            if hero:
                outcome = self._record_watchlist_add_segment(
                    web_a, hero, seeded_id, watchlist_name)
                added_title = outcome.get("title") or hero
                if not outcome.get("verified"):
                    log.warning("shared_watchlist dual: UI add not confirmed; falling back to API add")
                    ok = (self._add_watchlist_item_via_page(web_a, seeded_id, hero)
                          or self._add_watchlist_item_via_api(user_a, password, seeded_id, hero))
                    self.capture_markers["list_add_verified"] = bool(ok)
                else:
                    self.capture_markers["list_add_verified"] = True
                if (self.capture_markers.get("list_add_verified")
                        and not outcome.get("repositioned")):
                    outcome["repositioned"] = self._move_watchlist_item_to_top_via_page(
                        web_a, seeded_id, added_title, outcome.get("item_id"))
                self.capture_markers["list_add_repositioned"] = bool(outcome.get("repositioned"))
                self.capture_markers["added_title"] = added_title

            # Recipient refresh reveal + payoff.
            other.mark("list_refresh_start")
            web_b.goto(f"/watchlist/{seeded_id}")
            web_b.wait(1.5)
            other._dismiss_banners(web_b)
            # The watchlist page is SSR-cached for 60s and skips its initial
            # client refetch when initialData exists, so a plain reload shows
            # the stale 7-item list. Pull-to-refresh runs the app's real client
            # refresh (fresh GET /api/watchlists/{id}) and renders the new item.
            wait_titles = [t for t in (added_title, hero) if t]
            refresh_found = False
            refresh_attempts = 0
            for attempt in range(2):
                refresh_attempts += 1
                try:
                    web_b.pull_to_refresh()
                except Exception as e:
                    log.warning("Recipient pull-to-refresh attempt %d failed: %s", attempt + 1, e)
                web_b.wait(1.2)
                if not wait_titles:
                    refresh_found = True
                    break
                for _ in range(30):
                    if any(web_b.exists_text(t, timeout=200) for t in wait_titles):
                        refresh_found = True
                        break
                    web_b.wait(0.35)
                if refresh_found:
                    break
            other.capture_markers["list_refresh_found"] = bool(refresh_found)
            other.capture_markers["list_refresh_attempts"] = refresh_attempts
            if not refresh_found:
                log.warning("Recipient refresh did not surface %r after %d attempts",
                            wait_titles, refresh_attempts)
            other.mark("list_refresh_shown")
            # Hold the refreshed list with the new hero item visible at #1 long
            # enough to see it land on the split-screen before merging to the
            # full-screen detail payoff (Format B split ends at shown+2.4s).
            web_b.wait(2.6)
            # Open the newly added hero title's detail (not the first old item).
            try:
                clicked = False
                if added_title or hero:
                    pattern = re.compile(re.escape(hero or added_title), re.I)
                    hero_link = web_b.page.locator('a[href*="/post/"]').filter(
                        has_text=pattern).first
                    if hero_link.count() > 0:
                        hero_link.click(timeout=3000)
                        clicked = True
                if not clicked:
                    poster = web_b.page.locator('a[href*="/post/"]').first
                    if poster.count() > 0:
                        poster.click(timeout=3000)
                        clicked = True
                if clicked:
                    # Wait for the detail route (or its intercepted modal) then
                    # give the hero poster/title ~1.6s to paint instead of
                    # waiting for the below-the-fold "Track title" button.
                    for _ in range(25):
                        try:
                            if "/post/" in web_b.page.url:
                                break
                            if web_b.page.locator('[aria-label="Close"]').first.is_visible():
                                break
                        except Exception:
                            pass
                        web_b.wait(0.2)
                    web_b.wait(1.6)
                    other.mark("detail_open")
                    web_b.wait(1.8)
            except Exception as e:
                log.warning("Type4 recipient detail open failed (non-fatal): %s", e)
            other.mark("watchlist_end")
        else:
            log.warning("shared_watchlist dual: seeding failed, recipient segment falls back to /watchlists")
            other._record_watchlist_segment(web_b)

        # Cleanup: recipient first (verified API), then owner via UI+API flow.
        try:
            other.capture_markers["account_deleted"] = other._ensure_account_deleted(user_b, password)
        except Exception as e:
            log.warning("Recipient cleanup failed (non-fatal): %s", e)
        try:
            self._delete_account(web_a, password=password)
        except Exception as e:
            log.warning("Updater cleanup failed (non-fatal): %s", e)

        return {
            "seeded_watchlist_id": seeded_id,
            "hero_title": hero,
            "primary_markers": other.capture_markers,
            "updater_markers": self.capture_markers,
        }

    def _seed_watchlist_via_api(self, username: str, password: str, titles: Optional[list] = None) -> Optional[int]:
        """Seed a public watchlist for this account via POST /api/watchlists/publish
        (the slideshow setup endpoint): login -> resolve vibe titles on TMDB ->
        atomic publish. Returns the new watchlist id, or None (non-fatal)."""
        titles = [t for t in (titles or self.VIBE_LIKE_KEYWORDS or []) if t]
        if not titles:
            log.warning("No VIBE_LIKE_KEYWORDS to seed watchlist with")
            return None
        if not TMDB_API_KEY:
            log.warning("TMDB_API_KEY unset; skipping watchlist seeding")
            return None
        base = os.getenv("BINGEWISE_API_URL", "https://api-bingewise.com").rstrip("/")
        token = self._api_login(base, username, password)
        if not token:
            return None
        items = []
        for title in titles:
            hit = self._tmdb_search_first(title)
            if hit:
                hit["position"] = len(items) + 1
                items.append(hit)
        if len(items) < 3:
            log.warning("Only %d seed titles resolved on TMDB; skipping watchlist seed", len(items))
            return None
        payload = {
            "name": f"{self.genre_prompt} picks",
            "description": f"Seeded by web capture choreography ({self.genre_prompt})",
            "coverColor": "#7C3AED",
            "isPublic": True,
            "items": items,
        }
        body = json.dumps(payload).encode()
        req = urllib.request.Request(
            f"{base}/api/watchlists/publish", data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode())
        except Exception as e:
            log.warning("Watchlist publish failed: %s", e)
            return None
        watchlist = data.get("watchlist") or {}
        watchlist_id = watchlist.get("id")
        log.info("Seeded watchlist %s (%s items, deepLink=%s)",
                 watchlist_id, data.get("addedItems"), data.get("deepLink"))
        return watchlist_id

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------
    def _delete_account_via_api(self, username: str, password: str) -> bool:
        """DELETE /api/users/{id} on the backend with a Bearer token from a
        direct login. Needed because needsSetup accounts are middleware-
        blocked from /settings/account (redirected to /onboarding), so the
        UI delete flow can't complete for interrupted captures."""
        base = os.getenv("BINGEWISE_API_URL", "https://api-bingewise.com").rstrip("/")
        body = json.dumps({"username": username, "password": password}).encode()
        req = urllib.request.Request(
            f"{base}/api/auth/login", data=body, method="POST",
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode())
        except Exception as e:
            log.warning("API delete login failed: %s", e)
            return False
        token = data.get("accessToken")
        user_id = (data.get("user") or {}).get("id")
        if not token or not user_id:
            log.warning("API delete: login response missing token/user id")
            return False
        del_body = json.dumps({"password": password, "reason": None}).encode()
        req = urllib.request.Request(
            f"{base}/api/users/{user_id}", data=del_body, method="DELETE",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                log.info("Account %s deleted via API (HTTP %s)", user_id, resp.status)
                return True
        except urllib.error.HTTPError as e:
            log.warning("API delete failed: HTTP %s", e.code)
            return False
        except Exception as e:
            log.warning("API delete failed: %s", e)
            return False

    # Retry backoff for account cleanup (429/5xx are transient, never proof).
    CLEANUP_RETRY_DELAYS = (0, 5, 15)

    @staticmethod
    def _login_status(base_url: str, username: str, password: str):
        """(status, payload) where status is ok | unauthorized | rate_limited | error.

        `unauthorized` after a delete is the only proof the account is gone;
        429/5xx/network errors prove nothing."""
        body = json.dumps({"username": username, "password": password}).encode()
        req = urllib.request.Request(
            f"{base_url}/api/auth/login", data=body, method="POST",
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return "ok", json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                return "unauthorized", None
            if e.code == 429:
                return "rate_limited", None
            return "error", None
        except Exception as e:
            log.warning("Account check login error: %s", e)
            return "error", None

    def _ensure_account_deleted(self, username: str, password: str) -> str:
        """deleted | failed | unknown.

        If the account still logs in, DELETE it. A 401 afterwards means gone.
        429/5xx are retried with backoff; a persistent failure is reported as
        unknown, never as success."""
        base = os.getenv("BINGEWISE_API_URL", "https://api-bingewise.com").rstrip("/")
        last = "unknown"
        for delay in self.CLEANUP_RETRY_DELAYS:
            if delay:
                time.sleep(delay)
            status, data = self._login_status(base, username, password)
            if status == "unauthorized":
                return "deleted"
            if status in ("rate_limited", "error"):
                last = "unknown" if status == "rate_limited" else "failed"
                log.warning("Account check for %s: %s (will retry)", username, status)
                continue
            token = (data or {}).get("accessToken")
            user_id = ((data or {}).get("user") or {}).get("id")
            if not token or not user_id:
                last = "unknown"
                continue
            del_body = json.dumps({"password": password, "reason": None}).encode()
            req = urllib.request.Request(
                f"{base}/api/users/{user_id}", data=del_body, method="DELETE",
                headers={"Content-Type": "application/json",
                         "Authorization": f"Bearer {token}"})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    log.info("Account %s deleted via API (HTTP %s)", user_id, resp.status)
                return "deleted"
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    last = "unknown"
                    continue
                log.warning("API delete failed: HTTP %s", e.code)
                return "failed"
            except Exception as e:
                log.warning("API delete failed: %s", e)
                last = "unknown"
        return last

    def _delete_account(self, web, password: str):
        # Current settings/account flow: "Delete Account" button expands a
        # confirm form (password input by placeholder, confirm button "Delete").
        web.goto("/settings/account")
        web.wait(1.5)
        creds = getattr(self, "_capture_credentials", None)
        if not web.exists_text("Delete Account", timeout=5000):
            # needsSetup accounts are middleware-redirected to /onboarding
            # before reaching settings — go straight to the API delete.
            log.warning("Delete Account UI not reachable; trying API delete")
            if creds:
                self.capture_markers["account_deleted"] = self._ensure_account_deleted(*creds)
            return
        try:
            web.click_button("Delete Account")
        except Exception:
            web.click_text("Delete Account")
        web.wait(0.5)
        try:
            web.page.get_by_placeholder("Enter your password").first.fill(password, timeout=3000)
        except Exception:
            try:
                web.page.locator('input[type="password"]').last.fill(password)
            except Exception:
                pass
        web.wait(0.3)
        try:
            web.click_button("Delete", exact=True)
        except Exception as e:
            log.warning("Delete confirmation click issue: %s", e)
        web.wait(2.5)
        # API fallback/verification (needsSetup accounts can't reach the
        # settings page; also covers UI flow failures). Idempotent: if the UI
        # delete already worked the login is unauthorized, which is recorded
        # as proof of deletion; 429/5xx is recorded as unknown, never as done.
        if creds:
            state = self._ensure_account_deleted(*creds)
            self.capture_markers["account_deleted"] = state
            log.info("Account deletion state: %s", state)
