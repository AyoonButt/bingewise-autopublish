"""
Focused test for the StreamingServices onboarding step only.
Clears app, creates a throwaway account, skips through Welcome + BasicPreferences
quickly, then runs the full streaming services step (popular checkboxes +
ADDITIONAL_SUBSCRIPTIONS search) and taps Next.

Run:
    python3 test_streaming.py
"""
import os, sys, time, logging
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from video.capture.mobile.adb_controller import ADBController
from config import ACCOUNT_EMAIL_DOMAIN, ACCOUNT_PASSWORD

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

from video.choreography.lookbook_loader import get_choreography
chor = get_choreography("shonen_action")
log.info("Choreography: %s  additional=%s", chor.name, chor.ADDITIONAL_SUBSCRIPTIONS)

adb = ADBController()
adb.clear_app_data()
adb.launch_app()
time.sleep(3.0)

# ── Account creation (reuse base method) ──────────────────────────────────────
log.info("── Create account ──")
chor._create_account(adb)

# ── Welcome ───────────────────────────────────────────────────────────────────
log.info("── Welcome → Start Personalization ──")
adb.wait_for_text("Start Personalization")
adb.tap_text("Start Personalization");  time.sleep(1.0)

# ── BasicPreferences — tap Next immediately, all defaults are fine ────────────
log.info("── BasicPreferences → Next ──")
adb.wait_for_text("Next", timeout=8.0)
adb.tap_text("Next");  time.sleep(1.5)

# ── StreamingServices — the step under test ───────────────────────────────────
log.info("── StreamingServices: popular checkboxes ──")
adb.wait_for_text("Netflix", timeout=12.0);  time.sleep(0.3)
for service, fallback in chor.STREAMING_SERVICES:
    found = adb.tap_text(service, timeout=8, delay=0.5)
    if not found and fallback:
        found = adb.tap_text(fallback, contains=True, timeout=5, delay=0.5)
    log.info("  %s → %s", service, "OK" if found else "NOT FOUND")
    time.sleep(0.4)

log.info("── StreamingServices: additional subscriptions ──")
if chor.ADDITIONAL_SUBSCRIPTIONS:
    adb.scroll_down(distance=800);  time.sleep(0.5)
for service_name in chor.ADDITIONAL_SUBSCRIPTIONS:
    log.info("  searching: %s", service_name)
    found_field = adb.tap_content_desc("Search for streaming service", timeout=4.0)
    if not found_field:
        log.warning("  search field not found by content-desc, trying first edittext")
        adb.tap_first_edittext(timeout=4)
    time.sleep(0.8)
    adb.type_text(service_name)
    time.sleep(0.2)
    adb.close_keyboard_if_visible()
    time.sleep(0.5)
    found_result = adb.tap_text(service_name, contains=True, n=1, timeout=5.0)
    if not found_result:
        log.warning("  result not found for: %s", service_name)
        if not adb.tap_content_desc("Clear", timeout=2.0):
            adb.close_keyboard_if_visible()
    else:
        log.info("  tapped result for: %s", service_name)
    time.sleep(0.5)

if chor.ADDITIONAL_SUBSCRIPTIONS:
    adb.close_keyboard_if_visible()
    time.sleep(0.6)

log.info("── StreamingServices: scroll + reorder + browse ──")
adb.scroll_down();  time.sleep(0.5)
service_order = [name for name, _ in chor.STREAMING_SERVICES]
adb.reorder_list_items(service_order)
adb.swipe(540, 1700, 540, 1100, duration_ms=1200, delay=0.3)
time.sleep(0.5)

log.info("── StreamingServices: tapping Next ──")
adb.tap_text("Next");  time.sleep(1.0)

log.info("Done — streaming services step complete. Check device.")
