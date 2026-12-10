#!/bin/bash
# run_test.sh — keep device awake, run onboarding test, restore sleep setting.
# Usage: ./run_test.sh [slug_or_id]   e.g.  ./run_test.sh neon_cyberpunk

SERIAL="adb-RZGL119GWST-EdSwlv._adb-tls-connect._tcp"
ADB="adb -s $SERIAL"

echo "Keeping screen awake..."
$ADB shell svc power stayon true

echo "Waking device..."
$ADB shell input keyevent 224   # KEYCODE_WAKEUP
sleep 1
$ADB shell input keyevent 82    # KEYCODE_MENU (unlock)
sleep 1

echo "Running onboarding test..."
python3 video/tests/test_onboarding.py "$@"
EXIT=$?

echo "Restoring sleep setting..."
$ADB shell svc power stayon false

exit $EXIT
