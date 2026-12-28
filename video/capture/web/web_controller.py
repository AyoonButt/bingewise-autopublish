"""
web_controller.py — Playwright-based controller for bingewise-web mobile UI.

Provides a small API used by web choreographies. One controller = one isolated
browser context (fresh session). Video is recorded by Playwright when enabled;
call close() to finalize the video file, then use saved_video_path().
"""

from __future__ import annotations

import logging
import os
import time
from typing import Optional

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import (
    WEB_BASE_URL,
    WEB_HEADLESS,
    WEB_VIEWPORT_WIDTH,
    WEB_VIEWPORT_HEIGHT,
    WEB_DEVICE_SCALE_FACTOR,
    WEB_USER_AGENT,
    WEB_RECORD_VIDEO,
    WEB_NAV_TIMEOUT_MS,
    WEB_ACTION_TIMEOUT_MS,
    WEB_RECORDINGS_DIR,
)

log = logging.getLogger(__name__)

# Visible touch/tap ripple so recorded demos show cause and effect (research:
# show the tap; interface changing by itself reads as fake/confusing).
_TAP_INDICATOR_SCRIPT = """
(() => {
  if (window.__bwTapIndicatorInstalled) return;
  window.__bwTapIndicatorInstalled = true;
  const show = (x, y) => {
    const el = document.createElement('div');
    el.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;'
      + 'left:' + x + 'px;top:' + y + 'px;width:38px;height:38px;'
      + 'margin:-19px 0 0 -19px;border-radius:9999px;'
      + 'background:rgba(255,255,255,0.35);border:2px solid rgba(255,255,255,0.9);'
      + 'box-shadow:0 0 0 6px rgba(255,255,255,0.18);'
      + 'transition:transform 260ms ease-out,opacity 260ms ease-out;';
    document.documentElement.appendChild(el);
    requestAnimationFrame(() => { el.style.transform = 'scale(1.35)'; el.style.opacity = '0'; });
    setTimeout(() => el.remove(), 320);
  };
  window.addEventListener('pointerdown', (e) => show(e.clientX, e.clientY), true);
  window.addEventListener('mousedown', (e) => {
    if (!window.PointerEvent) show(e.clientX, e.clientY);
  }, true);
})();
"""

# Suppress cookie consent, guest, and "Get the BingeWise app" banners before
# first paint (localStorage persisted state), plus a defensive DOM dismissal
# sweep if a banner still renders before hydration finishes.
_BANNER_SUPPRESSION_SCRIPT = """
(() => {
  const values = {
    'bw-consent': JSON.stringify({state: {adConsent: true, analyticsConsent: false}, version: 0}),
    'bw-mobile-app-banner-dismissed': '1',
    'bw-guest-banner-dismissed': '1',
    'bw-guest-resume-banner-dismissed': '1'
  };
  const apply = () => {
    try {
      for (const [k, v] of Object.entries(values)) {
        if (localStorage.getItem(k) !== v) localStorage.setItem(k, v);
      }
    } catch (e) {}
  };
  const sweep = () => {
    try {
      document.querySelectorAll('button').forEach((b) => {
        if (!b || b.offsetParent === null) return;
        const text = (b.textContent || '').trim();
        if (text === 'Accept essential only' || text === 'Not now') {
          b.click();
          return;
        }
        if ((b.getAttribute('aria-label') || '') === 'Dismiss') {
          const box = b.closest('div.fixed') || b.parentElement;
          const txt = (box && box.textContent) || '';
          if (/Get the BingeWise app|browsing as a guest|Finish setup/.test(txt)) b.click();
        }
      });
    } catch (e) {}
  };
  apply();
  const start = () => {
    apply();
    let n = 0;
    const t = setInterval(() => {
      apply();
      sweep();
      if (++n > 15) clearInterval(t);
    }, 400);
  };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start, {once: true});
  } else {
    start();
  }
  window.addEventListener('pageshow', apply);
})();
"""


_NO_TEXT_SELECTION_SCRIPT = """
(() => {
  // Touch-like swipe gestures are mouse drags under Playwright; without this
  // the browser paints blue text-selection highlights on the watchlist page.
  const apply = () => {
    try {
      if (!document.getElementById('bw-no-select-style')) {
        const style = document.createElement('style');
        style.id = 'bw-no-select-style';
        style.textContent = 'html, body, body * {-webkit-user-select: none !important;'
          + ' user-select: none !important; -webkit-touch-callout: none !important;}'
          + ' input, textarea, [contenteditable="true"] {-webkit-user-select: text !important;'
          + ' user-select: text !important;}';
        (document.head || document.documentElement).appendChild(style);
      }
    } catch (e) {}
  };
  apply();
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', apply, {once: true});
  }
  document.addEventListener('selectstart', (e) => {
    const t = e.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
    e.preventDefault();
  }, true);
})();
"""


class WebController:
    def __init__(self, run_id: str = ""):
        self.run_id = run_id or str(int(time.time() * 1000))
        self.base_url = WEB_BASE_URL.rstrip("/")
        self._pw = None
        self._browser = None
        self._context = None
        self.page = None
        self._video_path: Optional[str] = None
        self._start_time: Optional[float] = None
        self.tap_indicator_enabled: bool = False
        self.banner_suppression_enabled: bool = False
        self.text_selection_suppressed: bool = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self, record: bool = True, pw=None):
        os.makedirs(WEB_RECORDINGS_DIR, exist_ok=True)
        # An existing sync_playwright() driver can be shared across controllers
        # (dual-context capture): Playwright's sync API allows only one driver
        # per thread, so a second start() with its own driver fails.
        self._owns_pw = pw is None
        self._pw = pw if pw is not None else sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=WEB_HEADLESS)
        context_kwargs = {
            "viewport": {"width": WEB_VIEWPORT_WIDTH, "height": WEB_VIEWPORT_HEIGHT},
            "device_scale_factor": WEB_DEVICE_SCALE_FACTOR,
            "user_agent": WEB_USER_AGENT,
            "is_mobile": True,
            "has_touch": True,
            "locale": "en-US",
        }
        if record and WEB_RECORD_VIDEO:
            context_kwargs["record_video_dir"] = WEB_RECORDINGS_DIR
            context_kwargs["record_video_size"] = {
                "width": WEB_VIEWPORT_WIDTH,
                "height": WEB_VIEWPORT_HEIGHT,
            }
        self._context = self._browser.new_context(**context_kwargs)
        self._context.set_default_navigation_timeout(WEB_NAV_TIMEOUT_MS)
        self._context.set_default_timeout(WEB_ACTION_TIMEOUT_MS)
        try:
            self._context.add_init_script(_TAP_INDICATOR_SCRIPT)
            self.tap_indicator_enabled = True
        except Exception as e:
            log.warning("Could not install tap indicator script: %s", e)
        try:
            self._context.add_init_script(_BANNER_SUPPRESSION_SCRIPT)
            self.banner_suppression_enabled = True
        except Exception as e:
            log.warning("Could not install banner suppression script: %s", e)
        try:
            self._context.add_init_script(_NO_TEXT_SELECTION_SCRIPT)
            self.text_selection_suppressed = True
        except Exception as e:
            log.warning("Could not install no-text-selection script: %s", e)
        self.page = self._context.new_page()
        self._start_time = time.time()
        log.info("Web session started (run_id=%s)", self.run_id)
        return self

    def close(self):
        video = None
        try:
            if self.page and not self.page.is_closed():
                try:
                    if self.page.video:
                        # path() resolves after page/context close
                        pass
                except Exception:
                    pass
        except Exception:
            pass
        try:
            if self._context:
                # capture video handle before close
                try:
                    if self.page and self.page.video:
                        video = self.page.video
                except Exception:
                    video = None
                self._context.close()
                if video:
                    try:
                        self._video_path = video.path()
                    except Exception as e:
                        log.warning("Could not resolve video path: %s", e)
        finally:
            try:
                if self._browser:
                    self._browser.close()
            finally:
                if getattr(self, "_owns_pw", True) and self._pw:
                    self._pw.stop()
        log.info("Web session closed (run_id=%s, video=%s)", self.run_id, self._video_path)

    def saved_video_path(self) -> Optional[str]:
        return self._video_path

    def elapsed(self) -> float:
        if self._start_time is None:
            return 0.0
        return time.time() - self._start_time

    # ------------------------------------------------------------------
    # Navigation / waits
    # ------------------------------------------------------------------

    def goto(self, path: str, wait_until: str = "domcontentloaded"):
        url = path if path.startswith("http") else f"{self.base_url}{path}"
        log.info("goto %s", url)
        try:
            self.page.goto(url, wait_until=wait_until)
        except PWTimeoutError:
            # Transient backend latency shouldn't kill a whole capture:
            # the navigation often completes despite the timeout.
            log.warning("goto timed out (%s), retrying with commit", url)
            try:
                self.page.goto(url, wait_until="commit")
            except Exception:
                pass  # page may still be usable; steps poll/wait downstream
        return self

    def wait_for_url_contains(self, fragment: str, timeout: int = WEB_NAV_TIMEOUT_MS):
        self.page.wait_for_url(lambda url: fragment in url, timeout=timeout)

    def wait_for_text(self, text: str, timeout: int = WEB_ACTION_TIMEOUT_MS):
        self.page.get_by_text(text, exact=False).first.wait_for(timeout=timeout)

    def wait_for_youtube_playing(
        self, timeout_s: float = 25.0, exclude_key: Optional[str] = None
    ) -> Optional[str]:
        """Wait until the pooled YouTube trailer player is actually PLAYING a
        new video (and its clock has advanced), so recordings start/scroll
        only on a rendered trailer instead of a black loading iframe.

        Reads DOM telemetry published by youtube-player-pool.ts on its sticky
        host element. Returns the playing video key, or None on timeout.
        """
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                loc = self.page.locator(
                    '[data-bw-player][data-bw-player-state="playing"]')
                if loc.count() > 0:
                    host = loc.first
                    key = host.get_attribute("data-bw-player-key")
                    if key and key != exclude_key:
                        raw_time = host.get_attribute("data-bw-player-time")
                        try:
                            current = float(raw_time) if raw_time is not None else 0.0
                        except (TypeError, ValueError):
                            current = 0.0
                        if current >= 0.05:
                            return key
            except Exception:
                pass
            time.sleep(0.15)
        return None

    def wait(self, seconds: float):
        time.sleep(seconds)

    # ------------------------------------------------------------------
    # Interactions
    # ------------------------------------------------------------------

    def click_text(self, text: str, exact: bool = False, timeout: int = WEB_ACTION_TIMEOUT_MS, first: bool = True):
        loc = self.page.get_by_text(text, exact=exact)
        (loc.first if first else loc).click(timeout=timeout)
        return self

    def click_role(self, role: str, name: str = None, exact: bool = False, timeout: int = WEB_ACTION_TIMEOUT_MS, first: bool = True):
        kwargs = {}
        if name is not None:
            kwargs["name"] = name
            kwargs["exact"] = exact
        loc = self.page.get_by_role(role, **kwargs)
        (loc.first if first else loc).click(timeout=timeout)
        return self

    def click_button(self, name: str, exact: bool = False, timeout: int = WEB_ACTION_TIMEOUT_MS):
        self.page.get_by_role("button", name=name, exact=exact).first.click(timeout=timeout)
        return self

    def click_link(self, name: str, exact: bool = False, timeout: int = WEB_ACTION_TIMEOUT_MS):
        self.page.get_by_role("link", name=name, exact=exact).first.click(timeout=timeout)
        return self

    def fill(self, label_or_placeholder: str, value: str, timeout: int = WEB_ACTION_TIMEOUT_MS):
        # try label, then placeholder
        page = self.page
        try:
            loc = page.get_by_label(label_or_placeholder, exact=False).first
            loc.wait_for(timeout=1500)
            loc.fill(value)
            return self
        except Exception:
            pass
        try:
            loc = page.get_by_placeholder(label_or_placeholder, exact=False).first
            loc.wait_for(timeout=1500)
            loc.fill(value)
            return self
        except Exception:
            pass
        # fallback: input near text
        raise RuntimeError(f"Could not find input for '{label_or_placeholder}'")

    def fill_css(self, selector: str, value: str, timeout: int = WEB_ACTION_TIMEOUT_MS):
        self.page.locator(selector).first.fill(value, timeout=timeout)
        return self

    def click_css(self, selector: str, timeout: int = WEB_ACTION_TIMEOUT_MS):
        self.page.locator(selector).first.click(timeout=timeout)
        return self

    def type_text(self, text: str, delay_ms: int = 20):
        self.page.keyboard.type(text, delay=delay_ms)
        return self

    def press(self, key: str):
        self.page.keyboard.press(key)
        return self

    def scroll_down(self, pixels: int = 500):
        self.page.mouse.wheel(0, pixels)
        return self

    def scroll_up(self, pixels: int = 500):
        self.page.mouse.wheel(0, -pixels)
        return self

    def _clear_text_selection(self):
        try:
            self.page.evaluate("() => { try { window.getSelection()?.removeAllRanges(); } catch (e) {} }")
        except Exception:
            pass

    def _drag(self, y1: int, y2: int, steps: int = 20):
        vp = self.page.viewport_size or {"width": WEB_VIEWPORT_WIDTH, "height": WEB_VIEWPORT_HEIGHT}
        x = vp["width"] // 2
        self.page.mouse.move(x, y1)
        self.page.mouse.down()
        self.page.mouse.move(x, y2, steps=steps)
        self.page.mouse.up()
        self._clear_text_selection()

    def swipe_up(self):
        # touch-like swipe for mobile feeds
        vp = self.page.viewport_size or {"width": WEB_VIEWPORT_WIDTH, "height": WEB_VIEWPORT_HEIGHT}
        self._drag(int(vp["height"] * 0.75), int(vp["height"] * 0.25))
        return self

    def scroll_reels_down(self) -> bool:
        """Scroll a CSS overflow-y snap/reels container down by one card.

        Mouse-drag swipes do NOT scroll overflow containers in desktop
        Chromium (the feed uses `overflow-y-scroll snap-y snap-mandatory`), so
        drive `scrollBy` on the container directly; fall back to a wheel event.
        """
        try:
            for selector in (
                'div.overflow-y-scroll.snap-y',
                'div.snap-y.overflow-y-scroll',
                'div[class*="snap-y"][class*="overflow-y-scroll"]',
            ):
                loc = self.page.locator(selector)
                if loc.count() > 0:
                    loc.first.evaluate(
                        "el => el.scrollBy({top: Math.max(1, Math.round(el.clientHeight * 0.92)), "
                        "behavior: 'smooth'})"
                    )
                    return True
        except Exception as e:
            log.debug("scroll_reels_down container scroll failed: %s", e)
        try:
            vp = self.page.viewport_size or {"width": WEB_VIEWPORT_WIDTH, "height": WEB_VIEWPORT_HEIGHT}
            self.page.mouse.move(vp["width"] // 2, int(vp["height"] * 0.55))
            self.page.mouse.wheel(0, 700)
            return True
        except Exception as e:
            log.debug("scroll_reels_down wheel failed: %s", e)
            return False

    def swipe_down(self):
        vp = self.page.viewport_size or {"width": WEB_VIEWPORT_WIDTH, "height": WEB_VIEWPORT_HEIGHT}
        self._drag(int(vp["height"] * 0.25), int(vp["height"] * 0.75))
        return self

    def pull_to_refresh(self, distance: int = 180):
        """Drag down from the top edge to trigger the app's PullToRefresh hook
        (which calls the fresh client API and bypasses the 60s SSR cache)."""
        vp = self.page.viewport_size or {"width": WEB_VIEWPORT_WIDTH, "height": WEB_VIEWPORT_HEIGHT}
        y1 = int(vp["height"] * 0.12)
        y2 = min(int(vp["height"]) - 8, y1 + max(150, int(distance)))
        self._drag(y1, y2, steps=14)
        return self

    def exists_text(self, text: str, timeout: int = 1000) -> bool:
        try:
            self.page.get_by_text(text, exact=False).first.wait_for(timeout=timeout)
            return True
        except PWTimeoutError:
            return False

    def click_if_exists(self, text: str, timeout: int = 1200) -> bool:
        try:
            loc = self.page.get_by_text(text, exact=False).first
            loc.wait_for(timeout=timeout)
            loc.click(timeout=timeout)
            return True
        except Exception:
            return False

    def screenshot(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.page.screenshot(path=path, full_page=False)
        return path
