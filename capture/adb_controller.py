import subprocess
import time
import os
from config import ADB_DEVICE_SERIAL, APP_PACKAGE


class ADBController:

    def __init__(self):
        self.serial = ADB_DEVICE_SERIAL
        self._record_pid = None
        self._recording = False

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _adb(self, *args, capture=False):
        cmd = ["adb"]
        if self.serial:
            cmd += ["-s", self.serial]
        cmd += list(args)
        if capture:
            return subprocess.run(cmd, capture_output=True, text=True)
        subprocess.run(cmd, check=True)

    def _shell(self, *args, capture=False):
        return self._adb("shell", *args, capture=capture)

    # ------------------------------------------------------------------
    # App lifecycle
    # ------------------------------------------------------------------

    def launch_app(self):
        """Force-stop then launch the app cleanly."""
        self._shell("am", "force-stop", APP_PACKAGE)
        time.sleep(1.0)
        self._shell(
            "monkey", "-p", APP_PACKAGE,
            "--pct-syskeys", "0", "-v", "1"
        )
        time.sleep(2.0)

    def clear_app_data(self):
        """Wipe all app data — use before account creation flows."""
        self._shell("pm", "clear", APP_PACKAGE)
        time.sleep(1.0)

    # ------------------------------------------------------------------
    # Screen recording
    # ------------------------------------------------------------------

    def start_recording(self, remote_path="/sdcard/bw_cap.mp4", bitrate=8000000):
        """Start screenrecord in the background. Returns immediately."""
        proc = subprocess.Popen(
            self._build_cmd(
                "shell", "screenrecord",
                "--bit-rate", str(bitrate),
                "--size", "1080x1920",
                remote_path
            ),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        self._record_pid = proc.pid
        self._remote_path = remote_path
        self._recording = True
        time.sleep(0.5)

    def stop_recording(self):
        """Stop the background screenrecord process. Safe to call multiple times."""
        if not self._recording:
            return
        self._recording = False
        self._shell("pkill", "-SIGINT", "screenrecord")
        time.sleep(2.0)  # give it time to finalise the mp4

    def _build_cmd(self, *args):
        cmd = ["adb"]
        if self.serial:
            cmd += ["-s", self.serial]
        return cmd + list(args)

    # ------------------------------------------------------------------
    # File transfer
    # ------------------------------------------------------------------

    def pull(self, remote_path, local_dir):
        """Pull a file from the device to local_dir. Returns local path."""
        filename = os.path.basename(remote_path)
        local_path = os.path.join(local_dir, filename)
        self._adb("pull", remote_path, local_path)
        return local_path

    def delete_remote(self, remote_path):
        """Delete a file from device storage."""
        self._shell("rm", "-f", remote_path)

    # ------------------------------------------------------------------
    # Input — taps and swipes
    # ------------------------------------------------------------------

    def tap(self, x, y, delay=0.3):
        """Tap at (x, y) and wait delay seconds."""
        self._shell("input", "tap", str(x), str(y))
        time.sleep(delay)

    def swipe(self, x1, y1, x2, y2, duration_ms=600, delay=0.3):
        """Swipe from (x1,y1) to (x2,y2) over duration_ms milliseconds."""
        self._shell(
            "input", "swipe",
            str(x1), str(y1), str(x2), str(y2),
            str(duration_ms)
        )
        time.sleep(delay)

    def long_press(self, x, y, duration_ms=800, delay=0.3):
        """Long press at (x, y)."""
        self._shell(
            "input", "swipe",
            str(x), str(y), str(x), str(y),
            str(duration_ms)
        )
        time.sleep(delay)

    def type_text(self, text, delay=0.3):
        """Type text. Spaces must be passed as %s."""
        escaped = text.replace(" ", "%s").replace("@", "%40")
        self._shell("input", "text", escaped)
        time.sleep(delay)

    def press_back(self, delay=0.4):
        self._shell("input", "keyevent", "4")
        time.sleep(delay)

    def press_enter(self, delay=0.3):
        self._shell("input", "keyevent", "66")
        time.sleep(delay)

    def press_home(self, delay=0.5):
        self._shell("input", "keyevent", "3")
        time.sleep(delay)

    # ------------------------------------------------------------------
    # Feed gestures
    # ------------------------------------------------------------------

    def scroll_down(self, distance=1400, duration_ms=800, delay=0.5):
        """Scroll the feed downward (swipe up)."""
        self.swipe(540, 1800, 540, 1800 - distance, duration_ms, delay)

    def scroll_to_top(self):
        """Jump to the top of a scrollable list."""
        self._shell("input", "keyevent", "122")
        time.sleep(0.5)

    def pull_to_refresh(self, delay=2.0):
        """Pull down to trigger a feed refresh and wait for reload."""
        self.swipe(540, 300, 540, 900, 400)
        time.sleep(delay)

    def swipe_left(self, x, y, distance=900, duration_ms=400, delay=0.5):
        """Swipe left from (x,y) — used for not-interested dismissal."""
        self.swipe(x, y, x - distance, y, duration_ms, delay)

    # ------------------------------------------------------------------
    # Device state
    # ------------------------------------------------------------------

    def wake_device(self):
        """Wake the screen if it's off."""
        self._shell("input", "keyevent", "224")
        time.sleep(0.5)
        self._shell("input", "keyevent", "82")  # unlock (swipe unlock)
        time.sleep(0.8)

    def is_connected(self):
        """Return True if the target device is listed by adb."""
        result = subprocess.run(
            ["adb", "devices"], capture_output=True, text=True
        )
        serial = self.serial or ""
        return serial in result.stdout or (
            not serial and "device" in result.stdout
        )
