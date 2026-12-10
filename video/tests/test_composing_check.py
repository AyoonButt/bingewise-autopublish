"""
After typing via keyevent, dump the full EditText XML node attributes
to see if composing text or other state is visible in the a11y tree.
Also try sending KEYCODE_ESCAPE (111) after typing to cancel composing,
then re-check.
"""
import os, sys, time, logging
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from video.capture.mobile.adb_controller import ADBController
from video.choreography.lookbook_loader import get_choreography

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

for service, fallback in chor.STREAMING_SERVICES:
    found = adb.tap_text(service, timeout=8, delay=0.5)
    if not found and fallback:
        adb.tap_text(fallback, contains=True, timeout=5, delay=0.5)
    time.sleep(0.4)

adb.scroll_down(distance=800); time.sleep(0.5)

if not adb.tap_content_desc("Search for streaming service", timeout=4.0):
    adb.tap_first_edittext(timeout=4)
time.sleep(0.8)

SERVICE = "Crunchyroll"
log.info("=== Typing '%s' via keyevent ===", SERVICE)
adb.type_text_via_keyevent(SERVICE)

# Immediately dump and print ALL attributes of EditText node
log.info("=== Dump 0.1s after typing ===")
time.sleep(0.1)
root = adb.dump_ui()
for node in root.iter("node"):
    if "EditText" in node.get("class", ""):
        log.info("EditText attrs: %s", dict(node.attrib))
        break

log.info("=== Dump 1.0s after typing ===")
time.sleep(0.9)
root = adb.dump_ui()
for node in root.iter("node"):
    if "EditText" in node.get("class", ""):
        log.info("EditText attrs: %s", dict(node.attrib))
        break

log.info("=== Dump 2.0s after typing ===")
time.sleep(1.0)
root = adb.dump_ui()
for node in root.iter("node"):
    if "EditText" in node.get("class", ""):
        log.info("EditText attrs: %s", dict(node.attrib))
        break

# Now try ESCAPE to cancel composing and dump again
log.info("=== Sending KEYCODE_ESCAPE (111) to cancel composing ===")
adb._shell("input", "keyevent", "111")
time.sleep(0.3)
root = adb.dump_ui()
for node in root.iter("node"):
    if "EditText" in node.get("class", ""):
        log.info("EditText after ESCAPE: %s", dict(node.attrib))
        break

# Also print any node that contains 'crunchyroll' or 'crunchyrollr'
log.info("=== All nodes with 'crunchyroll' in text or content-desc ===")
root = adb.dump_ui()
for node in root.iter("node"):
    t = node.get("text", "").lower()
    cd = node.get("content-desc", "").lower()
    if "crunchyroll" in t or "crunchyroll" in cd:
        log.info("  class=%s text=%r cd=%r bounds=%s",
                 node.get("class"), node.get("text"), node.get("content-desc"), node.get("bounds"))
