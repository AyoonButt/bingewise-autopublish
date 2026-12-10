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

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self, record: bool = True):
        os.makedirs(WEB_RECORDINGS_DIR, exist_ok=True)
        self._pw = sync_playwright().start()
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
                if self._pw:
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
        self.page.goto(url, wait_until=wait_until)
        return self

    def wait_for_url_contains(self, fragment: str, timeout: int = WEB_NAV_TIMEOUT_MS):
        self.page.wait_for_url(lambda url: fragment in url, timeout=timeout)

    def wait_for_text(self, text: str, timeout: int = WEB_ACTION_TIMEOUT_MS):
        self.page.get_by_text(text, exact=False).first.wait_for(timeout=timeout)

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

    def swipe_up(self):
        # touch-like swipe for mobile feeds
        vp = self.page.viewport_size or {"width": WEB_VIEWPORT_WIDTH, "height": WEB_VIEWPORT_HEIGHT}
        x = vp["width"] // 2
        y1 = int(vp["height"] * 0.75)
        y2 = int(vp["height"] * 0.25)
        self.page.mouse.move(x, y1)
        self.page.mouse.down()
        self.page.mouse.move(x, y2, steps=20)
        self.page.mouse.up()
        return self

    def swipe_down(self):
        vp = self.page.viewport_size or {"width": WEB_VIEWPORT_WIDTH, "height": WEB_VIEWPORT_HEIGHT}
        x = vp["width"] // 2
        y1 = int(vp["height"] * 0.25)
        y2 = int(vp["height"] * 0.75)
        self.page.mouse.move(x, y1)
        self.page.mouse.down()
        self.page.mouse.move(x, y2, steps=20)
        self.page.mouse.up()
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
