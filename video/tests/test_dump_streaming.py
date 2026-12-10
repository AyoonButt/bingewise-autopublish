"""
Gets to the StreamingServices screen, dumps the accessibility tree,
and prints all nodes — to identify the exact class/content-desc of the search field.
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

# Welcome
adb.wait_for_text("Start Personalization")
adb.tap_text("Start Personalization"); time.sleep(1.0)

# BasicPreferences — tap Next immediately
adb.wait_for_text("Next", timeout=8.0)
adb.tap_text("Next"); time.sleep(1.5)

# Now on StreamingServices — wait for Netflix to confirm screen loaded
adb.wait_for_text("Netflix", timeout=12.0)
time.sleep(0.5)

log.info("=== Dumping StreamingServices accessibility tree ===")
root = adb.dump_ui()

print("\n=== ALL NODES (class | text | content-desc | bounds) ===")
for node in root.iter("node"):
    cls = node.get("class", "")
    txt = node.get("text", "")
    cd  = node.get("content-desc", "")
    bounds = node.get("bounds", "")
    if txt or cd:
        print(f"  {cls!r:50s} | {txt!r:40s} | {cd!r:40s} | {bounds}")

print("\n=== EditText nodes ===")
for node in root.iter("node"):
    if "edit" in node.get("class","").lower():
        print(f"  class={node.get('class')!r} text={node.get('text','')!r} cd={node.get('content-desc','')!r} focusable={node.get('focusable')} bounds={node.get('bounds')}")

print("\n=== Nodes matching 'search' or 'streaming' or 'service' ===")
for node in root.iter("node"):
    combined = (node.get("text","") + node.get("content-desc","")).lower()
    if any(k in combined for k in ["search", "streaming", "service", "add other"]):
        print(f"  class={node.get('class')!r} text={node.get('text','')!r} cd={node.get('content-desc','')!r} bounds={node.get('bounds')}")
