"""
web_base.py — Playwright-driven choreography for bingewise-web mobile UI.

This targets the NEW onboarding (v2):
  welcome -> region-language -> ratings -> streaming -> stay-connected
          -> vibe-check -> taste-calibration -> recommended-for-you

It produces the same contract as the mobile capture:
- one raw mp4 in incoming_videos/ (handled by web_auto_capture)
- capture_markers (seconds from recording start) for niche_styler

Design notes:
- Deterministic where possible (niche-configured picks) so content is repeatable.
- No logcat; taste seeding uses onboarding + search/likes.
- Safe defaults: notifications/stay-connected off, no credentials shown.
"""

from __future__ import annotations

import logging
import os
import re
import time
from typing import Optional

from config import ACCOUNT_EMAIL_DOMAIN, ACCOUNT_PASSWORD

log = logging.getLogger(__name__)


class WebChoreography:
    name: str = "web_generic"
    genre_prompt: str = "Movies"

    # Onboarding config (web v2)
    LANGUAGE: str = "en"
    REGION: str = "US"
    CONTENT_LANGUAGE_PREFERENCE: str = "ANY"  # ANY | PREFER_SELECTED | ONLY_SELECTED
    CONTENT_RATING: str = "All"  # Kids|Family|Teen|Mature|All
    STREAMING_SERVICES: list = None          # list[str]
    ADDITIONAL_SUBSCRIPTIONS: list = None    # list[str]
    STAY_CONNECTED: bool = False

    # Taste seeding / training
    VIBE_LIKE_KEYWORDS: list = None          # titles to like in vibe-check
    VIBE_AVOID_KEYWORDS: list = None
    PREFERRED_GENRE_IDS: list = None         # informational / heuristics
    SEARCH_TERMS: list = None                # [{"query": str, "action": "like"|"open"}]

    # Capture tuning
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
        self.SEARCH_TERMS = list(self.SEARCH_TERMS or [])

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
    def execute(self, web):
        """Run full flow. `web` is a WebController with started session."""
        ts = int(time.time())
        email = f"bw{ts}@{ACCOUNT_EMAIL_DOMAIN}"
        username = f"bwdemo{ts}"
        password = ACCOUNT_PASSWORD

        self._register(web, name="Alex Rivera", username=username, email=email, password=password)
        self._complete_onboarding(web)
        self._search_and_seed(web)
        self._record_feed_and_explore(web)
        # Best-effort cleanup (off-camera in effect because recording may have ended; caller controls)
        try:
            self._delete_account(web, password=password)
        except Exception as e:
            log.warning("Account deletion failed (non-fatal): %s", e)

    # ------------------------------------------------------------------
    # Auth
    # ------------------------------------------------------------------
    def _register(self, web, name: str, username: str, email: str, password: str):
        web.goto("/auth/register")
        web.wait(1.0)
        # If redirected to onboarding gate (guest gate), follow through to register link.
        if "/onboarding" in web.page.url and "fresh=1" in web.page.url:
            # register page in gate mode redirects to /onboarding?fresh=1; use sign in/up flow from welcome
            web.goto("/onboarding")
            web.wait(1.0)
        # Ensure on register page
        if "/auth/register" not in web.page.url:
            web.goto("/auth/register?signup=prompt")
            web.wait(1.0)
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

        # Welcome
        if web.exists_text("Continue setup", timeout=1500):
            web.click_button("Continue setup")
            web.wait(1.0)
        elif web.exists_text("Get Started", timeout=3000):
            web.click_button("Get Started")
            web.wait(1.0)
        elif web.exists_text("Start Personalizing", timeout=1500):
            web.click_button("Start Personalizing")
            web.wait(1.0)

        self._step_region_language(web)
        self._step_ratings(web)
        self._step_streaming(web)
        self._step_stay_connected(web)
        self._step_vibe_check(web)
        self._step_taste_calibration(web)
        self._step_recommended_for_you(web)

    def _step_region_language(self, web):
        if "/onboarding/region-language" not in web.page.url:
            # try to navigate via flow
            if web.exists_text("Region & Language", timeout=1000):
                pass
            else:
                web.goto("/onboarding/region-language")
        web.wait(1.0)
        # Select language by opening combobox (SearchableSelect shows selected name)
        try:
            # Language combobox: first combobox on page
            combos = web.page.get_by_role("combobox")
            if combos.count() >= 1:
                combos.nth(0).click()
                web.wait(0.3)
                # type to filter then pick
                try:
                    web.page.get_by_placeholder("Search languages...").fill(self._language_name())
                except Exception:
                    pass
                web.wait(0.3)
                web.page.get_by_role("option").first.click()
                web.wait(0.3)
        except Exception as e:
            log.warning("Language select failed: %s", e)
        try:
            combos = web.page.get_by_role("combobox")
            if combos.count() >= 2:
                combos.nth(1).click()
                web.wait(0.3)
                try:
                    web.page.get_by_placeholder("Search countries/regions...").fill(self._region_name())
                except Exception:
                    pass
                web.wait(0.3)
                web.page.get_by_role("option").first.click()
                web.wait(0.3)
        except Exception as e:
            log.warning("Region select failed: %s", e)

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

    def _step_ratings(self, web):
        web.wait(0.8)
        if "/onboarding/ratings" not in web.page.url:
            web.goto("/onboarding/ratings")
            web.wait(1.0)
        # click rating label/button
        try:
            web.click_text(self.CONTENT_RATING, exact=False, timeout=3000)
        except Exception:
            log.warning("Rating '%s' not found, leaving default", self.CONTENT_RATING)
        web.wait(0.3)
        web.click_button("Next")
        web.wait(1.0)

    def _step_streaming(self, web):
        web.wait(0.8)
        if "/onboarding/streaming" not in web.page.url:
            web.goto("/onboarding/streaming")
            web.wait(1.0)
        # select providers by visible name
        for name in self.STREAMING_SERVICES:
            try:
                web.page.get_by_text(name, exact=False).first.click(timeout=2500)
                web.wait(0.2)
            except Exception:
                log.warning("Provider not found: %s", name)
        # add additional subscriptions via search if present
        for name in self.ADDITIONAL_SUBSCRIPTIONS:
            try:
                search = web.page.get_by_placeholder("Search", exact=False)
                if search.count() > 0:
                    search.first.fill(name)
                    web.wait(0.8)
                    web.page.get_by_text(name, exact=False).nth(0).click(timeout=2500)
                    web.wait(0.3)
            except Exception as e:
                log.warning("Additional subscription '%s' failed: %s", name, e)
        web.wait(0.3)
        try:
            web.click_button("Next")
        except Exception:
            web.click_text("Next", exact=False)
        web.wait(1.0)

    def _step_stay_connected(self, web):
        web.wait(0.8)
        if "/onboarding/stay-connected" not in web.page.url:
            web.goto("/onboarding/stay-connected")
            web.wait(1.0)
        if not self.STAY_CONNECTED:
            # turn off master toggle if currently enabled
            try:
                toggle = web.page.get_by_role("button", name="Enable web alerts")
                # it's a toggle button with aria-pressed
                pressed = toggle.get_attribute("aria-pressed")
                if pressed == "true":
                    toggle.click()
                    web.wait(0.3)
            except Exception:
                # fallback: try clicking the toggle by role button that is pressed
                try:
                    btn = web.page.locator('button[aria-pressed="true"]').first
                    if btn.count() > 0:
                        btn.click()
                        web.wait(0.3)
                except Exception:
                    pass
        else:
            # leave on but do not grant browser permission prompt (avoid block)
            pass
        web.click_button("Next")
        web.wait(1.0)

    def _step_vibe_check(self, web):
        web.wait(0.8)
        if "/onboarding/vibe-check" not in web.page.url:
            web.goto("/onboarding/vibe-check")
            web.wait(1.0)
        self.mark("vibe_start")

        max_actions = 12
        actions = 0
        liked = 0
        # Wait for deck
        for _ in range(20):
            if web.exists_text("Vibe Check", timeout=500):
                break
            web.wait(0.3)
        web.wait(1.0)

        while actions < max_actions:
            # Finished?
            if web.exists_text("Vibe locked in", timeout=500) or "/onboarding/taste-calibration" in web.page.url:
                break
            # If no current card / loading
            if web.exists_text("Loading", timeout=200):
                web.wait(0.5)
                continue

            title = self._current_vibe_title(web)
            if not title:
                # Try to click like/skip anyway if buttons exist
                if not web.exists_text("I'd watch this", timeout=800):
                    web.wait(0.5)
                    # maybe moved on
                    if "/onboarding/taste-calibration" in web.page.url or "/onboarding/recommended-for-you" in web.page.url:
                        break
                    continue

            decision = self._vibe_decision(title or "")
            try:
                if decision == "like":
                    web.page.get_by_role("button", name="I'd watch this").click(timeout=3000)
                    liked += 1
                    log.info("Vibe like: %s", title)
                else:
                    web.page.get_by_role("button", name="Not for me").click(timeout=3000)
                    log.info("Vibe skip: %s", title)
            except Exception as e:
                log.warning("Vibe action failed: %s", e)
                # fallback by text
                try:
                    if decision == "like":
                        web.click_text("I'd watch this")
                    else:
                        web.click_text("Not for me")
                except Exception:
                    web.wait(0.5)
            actions += 1
            web.wait(0.8)

            # after enough likes, the page may advance; allow it
            if liked >= 2 and web.exists_text("Vibe locked in", timeout=300):
                break

        # If "Vibe locked in" screen shown, click Continue
        if web.exists_text("Vibe locked in", timeout=1500):
            try:
                web.click_button("Continue")
            except Exception:
                web.click_text("Continue")
            web.wait(1.0)

        self.mark("vibe_end")

    def _current_vibe_title(self, web) -> Optional[str]:
        # The card renders title as h3
        try:
            h3 = web.page.locator("h3")
            if h3.count() > 0:
                # pick the visible one with reasonable length
                for i in range(h3.count()):
                    t = h3.nth(i).inner_text().strip()
                    if t and t.lower() not in {"vibe check"} and len(t) < 120:
                        return t
        except Exception:
            return None
        return None

    def _vibe_decision(self, title: str) -> str:
        t = title.lower()
        for kw in self.VIBE_AVOID_KEYWORDS:
            if kw.lower() in t:
                return "skip"
        for kw in self.VIBE_LIKE_KEYWORDS:
            if kw.lower() in t:
                return "like"
        # Default heuristic: like early to progress, then be selective
        # Favor action/animation/anime-ish hints when no explicit keywords
        positive_hints = ["anime", "slayer", "dragon", "attack", "hero", "war", "action", "adventure", "star", "man"]
        if any(h in t for h in positive_hints):
            return "like"
        # be conservative
        return "skip" if len(self.VIBE_LIKE_KEYWORDS) > 0 else "like"

    def _step_taste_calibration(self, web):
        web.wait(0.8)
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
        # wait for posters to load
        for _ in range(30):
            if web.exists_text("Building your first picks", timeout=300):
                web.wait(0.5)
                continue
            # poster images or titles rendered
            if web.page.locator("img").count() >= 2:
                break
            web.wait(0.5)
        web.wait(2.0)  # let reveal sit (good payoff footage)
        self.mark("recommended_reveal")

        # Finalize/save
        try:
            if web.exists_text("Save my taste profile", timeout=2000):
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
        # ensure we get to feed
        for _ in range(20):
            if "/feed" in web.page.url:
                break
            web.wait(0.5)
        if "/feed" not in web.page.url:
            web.goto("/feed")
            web.wait(1.5)

    # ------------------------------------------------------------------
    # Search / seeding
    # ------------------------------------------------------------------
    def _search_and_seed(self, web):
        for term in self.SEARCH_TERMS[:2]:
            query = term.get("query") if isinstance(term, dict) else str(term)
            if not query:
                continue
            try:
                self._search_and_like_one(web, query)
            except Exception as e:
                log.warning("Search seed failed for '%s': %s", query, e)

    def _search_and_like_one(self, web, query: str):
        web.goto("/search")
        web.wait(1.5)
        # search input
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
        # click first result card
        try:
            # prefer a link/card containing text
            cards = web.page.locator('a[href*="/title/"], a[href*="/movie/"], a[href*="/tv/"]')
            if cards.count() > 0:
                cards.first.click()
            else:
                web.page.locator("img").nth(1).click()
        except Exception:
            pass
        web.wait(2.0)
        # like/save if buttons exist
        for name in ["Like", "Save", "Add to watchlist", "Watchlist"]:
            try:
                btn = web.page.get_by_role("button", name=name)
                if btn.count() > 0:
                    btn.first.click(timeout=1500)
                    web.wait(0.5)
                    break
            except Exception:
                continue
        web.wait(0.8)

    # ------------------------------------------------------------------
    # Recording pass: feed + explore
    # ------------------------------------------------------------------
    def _record_feed_and_explore(self, web):
        # Feed
        web.goto("/feed")
        web.wait(2.5)
        self.mark("feed_start")
        for i in range(self.FEED_SCROLLS):
            web.wait(2.5)
            web.swipe_up()
            web.wait(0.8)
        self.mark("feed_end")

        # Explore
        web.goto("/explore")
        web.wait(2.5)
        self.mark("explore_start")
        for i in range(self.EXPLORE_SCROLLS):
            web.wait(2.5)
            web.swipe_up()
            web.wait(0.8)
        self.mark("explore_end")

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------
    def _delete_account(self, web, password: str):
        web.goto("/settings/account")
        web.wait(1.5)
        if not web.exists_text("Delete Account", timeout=5000):
            return
        # open delete section
        try:
            web.click_button("Delete Account")
        except Exception:
            web.click_text("Delete Account")
        web.wait(0.5)
        # fill password and reason
        try:
            web.page.get_by_label("Password").last.fill(password)
        except Exception:
            try:
                web.page.locator('input[type="password"]').last.fill(password)
            except Exception:
                pass
        try:
            # confirm/delete button - be specific
            btn = web.page.get_by_role("button", name="Delete Account")
            if btn.count() > 1:
                btn.last.click()
            else:
                # there may be a confirm button with different label
                for label in ["Delete account", "Permanently delete", "Confirm"]:
                    if web.exists_text(label, timeout=300):
                        web.click_button(label)
                        break
        except Exception as e:
            log.warning("Delete confirmation click issue: %s", e)
        web.wait(2.0)
