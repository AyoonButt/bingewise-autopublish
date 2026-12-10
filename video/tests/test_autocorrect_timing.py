"""
Diagnostic: track EditText value every 0.5s for 6s after typing
to find EXACTLY when Samsung keyboard fires autocorrect.
"""
import os, sys, time, logging
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from video.capture.mobile.adb_controller import ADBController
from video.choreography.lookbook_loader import get_choreography
from config import ACCOUNT_EMAIL_DOMAIN, ACCOUNT_PASSWORD

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

chor = get_choreography("shonen_action")
adb = ADBController()
adb.clear_app_data()
adb.launch_app()
time.sleep(3.0)

chor._create_account(adb)
adb.wait_for_text("Start Personalization")
adb.tap_text("Start Personalization"); time.sleep(1.0)
adb.wait_for_text("Next", timeout=8.0)
adb.tap_text("Next"); time.sleep(1.5)
adb.wait_for_text("Netflix", timeout=12.0); time.sleep(0.3)

# Tap all popular checkboxes
for service, fallback in chor.STREAMING_SERVICES:
    found = adb.tap_text(service, timeout=8, delay=0.5)
    if not found and fallback:
        adb.tap_text(fallback, contains=True, timeout=5, delay=0.5)
    time.sleep(0.4)

# Scroll to bring search field into view
adb.scroll_down(distance=800); time.sleep(0.5)

# Tap the search field
if not adb.tap_content_desc("Search for streaming service", timeout=4.0):
    adb.tap_first_edittext(timeout=4)
time.sleep(0.8)

# Type the service name
SERVICE = "Crunchyroll"
log.info("=== Typing '%s' via keyevent ===", SERVICE)
adb.type_text_via_keyevent(SERVICE)
t0 = time.time()

# Poll EditText value every 0.5s for 6s
log.info("=== Polling EditText value over 6s ===")
prev = None
for i in range(12):
    time.sleep(0.5)
    val = adb.get_focused_edittext_value()
    elapsed = time.time() - t0
    if val != prev:
        log.info("  t=%.1fs  EditText changed → %r", elapsed, val)
        prev = val
    else:
        log.info("  t=%.1fs  EditText stable  = %r", elapsed, val)

log.info("=== Done — check what happened ===")
