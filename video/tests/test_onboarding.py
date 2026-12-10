"""
Quick test: clear app → create account → onboarding wizard only.
Run from project root:
    python3 test_onboarding.py                  # first niche in lookbook
    python3 test_onboarding.py anime_niche       # by slug
    python3 test_onboarding.py 1                 # by id
"""
import os, sys, time, logging
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from video.capture.mobile.adb_controller import ADBController
from video.choreography.lookbook_loader import get_choreography, all_choreographies

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

# Resolve choreography from CLI arg or default to first in lookbook
arg = sys.argv[1] if len(sys.argv) > 1 else None
if arg is None:
    chor = all_choreographies()[0]
elif arg.isdigit():
    chor = get_choreography(int(arg))
else:
    chor = get_choreography(arg)

log.info("Choreography: %s (genres: %s)", chor.name, chor.GENRES_TO_ENABLE)

adb = ADBController()

log.info("Clearing app data and launching...")
adb.clear_app_data()
adb.launch_app()
time.sleep(3.0)

log.info("── Create account ──")
chor._create_account(adb)

log.info("── Onboarding ──")
chor._setup_onboarding(adb)

log.info("Done — check device for home screen.")
