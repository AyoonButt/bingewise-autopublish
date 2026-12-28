import subprocess
import time
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from config import ADB_DEVICE_SERIAL, APP_PACKAGE


class ADBController:

    def __init__(self):
        self.serial = ADB_DEVICE_SERIAL
        self._record_pid = None
        self._recording = False

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _adb(self, *args, capture=False, _retry=True):
        import logging as _log
        cmd = ["adb"]
        if self.serial:
            cmd += ["-s", self.serial]
        cmd += list(args)
        if capture:
            return subprocess.run(cmd, capture_output=True, text=True)
        result = subprocess.run(cmd)
        if result.returncode != 0 and _retry:
            # Device may have briefly disconnected — wait up to 60 s for it to return
            _log.getLogger(__name__).warning(
                "ADB command failed (exit %d), waiting for device to reconnect…",
                result.returncode
            )
            deadline = time.time() + 60
            while time.time() < deadline:
                time.sleep(2)
                check = subprocess.run(
                    ["adb", "devices"], capture_output=True, text=True
                )
                if self.serial and self.serial in check.stdout:
                    _log.getLogger(__name__).info("Device reconnected, retrying command")
                    time.sleep(1)
                    return self._adb(*args, capture=capture, _retry=False)
            # Still not connected — raise so the caller knows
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
        self._shell("pkill", "-2", "screenrecord", capture=True)  # ignore non-zero (can't kill other-uid procs)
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

    def pull_dir(self, remote_dir, local_dir):
        """Pull a whole device directory into local_dir. Returns local_dir."""
        os.makedirs(local_dir, exist_ok=True)
        self._adb("pull", remote_dir, local_dir)
        return local_dir

    def clear_dir(self, remote_dir):
        """Remove a device directory (and its contents) so a run starts clean."""
        self._shell("rm", "-rf", remote_dir)

    def open_url(self, url, delay=2.0):
        """Open a deep link / URL via an ACTION_VIEW intent."""
        self._shell("am", "start", "-a", "android.intent.action.VIEW", "-d", url)
        time.sleep(delay)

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
        """Type text, handling special characters that input text can't encode."""
        if "@" in text:
            # Split on @ and inject KEYCODE_AT (77) between parts
            parts = text.split("@")
            for i, part in enumerate(parts):
                if part:
                    self._shell("input", "text", part.replace(" ", "%s"))
                if i < len(parts) - 1:
                    self._shell("input", "keyevent", "77")  # KEYCODE_AT
        else:
            self._shell("input", "text", text.replace(" ", "%s"))
        time.sleep(delay)

    # Letter/digit keycodes for type_text_via_keyevent — bypasses Samsung autocorrect
    _KEYEVENT_MAP = {
        'a':29,'b':30,'c':31,'d':32,'e':33,'f':34,'g':35,'h':36,'i':37,'j':38,
        'k':39,'l':40,'m':41,'n':42,'o':43,'p':44,'q':45,'r':46,'s':47,'t':48,
        'u':49,'v':50,'w':51,'x':52,'y':53,'z':54,
        '0':7,'1':8,'2':9,'3':10,'4':11,'5':12,'6':13,'7':14,'8':15,'9':16,
        ' ':62,
    }

    def type_text_via_keyevent(self, text, delay=0.3):
        """Type text character-by-character via keyevent codes (lowercase).
        Bypasses Samsung keyboard word-level autocorrect that corrupts input text."""
        codes = [str(self._KEYEVENT_MAP[c]) for c in text.lower() if c in self._KEYEVENT_MAP]
        if codes:
            self._shell("input", "keyevent", *codes)
        time.sleep(delay)

    def clear_focused_edittext(self, max_chars=60, delay=0.2):
        """Clear the currently focused EditText.
        Tries the Clear (X) icon first; falls back to MOVE_END + backspaces."""
        if self.tap_content_desc("Clear", timeout=1.0):
            time.sleep(delay)
            return
        self._shell("input", "keyevent", "123")  # KEYCODE_MOVE_END
        self._shell("input", "keyevent", *["67"] * max_chars)
        time.sleep(delay)

    def get_focused_edittext_value(self) -> str:
        """Return the current text value of the first EditText on screen."""
        root = self.dump_ui()
        for node in root.iter("node"):
            if "EditText" in node.get("class", ""):
                return node.get("text", "")
        return ""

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

    def scroll_to_bottom(self, duration_ms=800, max_scrolls=15, delay=0.6,
                         swipe_start_y=1800, swipe_end_y=400):
        """Scroll down repeatedly until the page stops moving (true bottom reached).

        swipe_start_y / swipe_end_y control where each scroll gesture fires.
        Pass swipe_start_y < the inner-list top (~798 px) when you need to keep an
        inner LazyColumn at position 0 and scroll it separately afterward.
        """
        remote = "/sdcard/bw_ui.xml"
        local = os.path.join(tempfile.gettempdir(), "bw_ui.xml")
        prev_xml = None
        for _ in range(max_scrolls):
            self._shell("uiautomator", "dump", remote)
            time.sleep(0.15)
            self._adb("pull", remote, local)
            with open(local, "r", encoding="utf-8", errors="replace") as f:
                cur_xml = f.read()
            if cur_xml == prev_xml:
                break
            prev_xml = cur_xml
            self.swipe(540, swipe_start_y, 540, swipe_end_y, duration_ms)
            time.sleep(delay)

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
        """Wake the screen if it's off and extend screen timeout to 30 minutes."""
        # Keep screen on for the entire capture run (restore manually afterwards)
        self._shell("settings", "put", "system", "screen_off_timeout", "1800000")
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

    # ------------------------------------------------------------------
    # UI hierarchy — text-based element finding (no coordinate mapping)
    # ------------------------------------------------------------------

    def dump_ui(self) -> ET.Element:
        """Dump the current on-screen UI to XML and return the parsed root.

        If uiautomator returns 255 (screen off), wake the device and retry once.
        """
        remote = "/sdcard/bw_ui.xml"
        local  = os.path.join(tempfile.gettempdir(), "bw_ui.xml")
        result = subprocess.run(
            ["adb", "-s", self.serial, "shell", "uiautomator", "dump", remote]
            if self.serial else ["adb", "shell", "uiautomator", "dump", remote]
        )
        if result.returncode == 255:
            # Screen went to sleep — wake it and retry
            self.wake_device()
            time.sleep(1.0)
            self._shell("uiautomator", "dump", remote)
        elif result.returncode != 0:
            self._shell("uiautomator", "dump", remote)  # re-raises on failure
        time.sleep(0.15)
        self._adb("pull", remote, local)
        return ET.parse(local).getroot()

    @staticmethod
    def _bounds_center(bounds: str) -> tuple:
        """Parse '[x1,y1][x2,y2]' → integer center (cx, cy)."""
        nums = list(map(int, re.findall(r"\d+", bounds)))
        return ((nums[0] + nums[2]) // 2, (nums[1] + nums[3]) // 2)

    def _find_nodes(self, root, text=None, content_desc=None,
                    resource_id=None, contains=False) -> list:
        results = []
        for node in root.iter("node"):
            if text is not None:
                val = node.get("text", "")
                hit = (text.lower() in val.lower()) if contains else (val == text)
            elif content_desc is not None:
                val = node.get("content-desc", "")
                hit = (content_desc.lower() in val.lower()) if contains else (val == content_desc)
            elif resource_id is not None:
                val = node.get("resource-id", "")
                hit = val.endswith(resource_id)
            else:
                hit = False
            if hit:
                results.append(node)
        return results

    def find_element(self, text=None, content_desc=None, resource_id=None,
                     contains=False, n=0):
        """Return (x, y) center of the nth matching element, or None."""
        root   = self.dump_ui()
        nodes  = self._find_nodes(root, text=text, content_desc=content_desc,
                                   resource_id=resource_id, contains=contains)
        target = nodes[n] if -len(nodes) <= n < len(nodes) else None
        return self._bounds_center(target.get("bounds", "[0,0][0,0]")) if target else None

    def find_and_tap(self, text=None, content_desc=None, contains=False,
                     n=0, delay=0.4, timeout=12.0):
        """Dump once, find element in that root, tap — returns (coord, root) or (None, root).

        Avoids the double-dump bug in find_element: find_element does its own internal
        dump_ui() call which can race with the Compose accessibility tree update and miss
        elements that were present in the immediately preceding dump.  By sharing the root
        across both the find and the tap we eliminate the second dump entirely.
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            root = self.dump_ui()
            nodes = self._find_nodes(root, text=text, content_desc=content_desc,
                                     contains=contains)
            if -len(nodes) <= n < len(nodes):
                coord = self._bounds_center(nodes[n].get("bounds", "[0,0][0,0]"))
                self.tap(*coord, delay=delay)
                return coord, root
            time.sleep(0.5)
        return None, None

    def tap_text(self, text, n=0, contains=False, delay=0.4, timeout=8.0) -> bool:
        """Wait up to timeout seconds for element with given text to appear, then tap it."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            root = self.dump_ui()
            nodes = self._find_nodes(root, text=text, contains=contains)
            if -len(nodes) <= n < len(nodes):
                coord = self._bounds_center(nodes[n].get("bounds", "[0,0][0,0]"))
                self.tap(*coord, delay=delay)
                return True
            time.sleep(0.5)
        return False

    def tap_content_desc(self, desc, n=0, contains=False, delay=0.4, timeout=8.0) -> bool:
        """Wait for element with given content-desc, then tap it."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            root = self.dump_ui()
            nodes = self._find_nodes(root, content_desc=desc, contains=contains)
            if -len(nodes) <= n < len(nodes):
                coord = self._bounds_center(nodes[n].get("bounds", "[0,0][0,0]"))
                self.tap(*coord, delay=delay)
                return True
            time.sleep(0.5)
        return False

    def tap_resource_id(self, resource_id, n=0, delay=0.4, timeout=8.0) -> bool:
        """Tap element matching a resource-id suffix (e.g. 'search_input')."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            root = self.dump_ui()
            nodes = self._find_nodes(root, resource_id=resource_id)
            if -len(nodes) <= n < len(nodes):
                coord = self._bounds_center(nodes[n].get("bounds", "[0,0][0,0]"))
                self.tap(*coord, delay=delay)
                return True
            time.sleep(0.5)
        return False

    def tap_nav_item(self, label, delay=0.5) -> bool:
        """Tap a bottom navigation item by label — picks the element with the
        highest Y coordinate (bottom of screen) to avoid content area matches."""
        root = self.dump_ui()
        candidates = (
            self._find_nodes(root, text=label) +
            self._find_nodes(root, content_desc=label)
        )
        if not candidates:
            return False
        def _cy(node):
            nums = list(map(int, re.findall(r"\d+", node.get("bounds", "[0,0][0,0]"))))
            return (nums[1] + nums[3]) // 2
        best = max(candidates, key=_cy)
        self.tap(*self._bounds_center(best.get("bounds")), delay=delay)
        return True

    def tap_first_result(self, query: str, delay=1.5, timeout=10.0) -> bool:
        """Tap the first media result card after a search.

        Waits for the 'Movies & TV Shows' section header to confirm results have
        loaded and the media section exists, then taps the first clickable node
        below that header.  This skips any People row that appears above the
        media section.  Falls back to a text-contains match if the header is
        absent (e.g. no people results and header not rendered yet).
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            root = self.dump_ui()

            # Find the 'Movies & TV Shows' section header y-coordinate
            header_y = None
            for nd in root.iter("node"):
                if nd.get("text") == "Movies & TV Shows":
                    nums = list(map(int, re.findall(r"\d+", nd.get("bounds", ""))))
                    if len(nums) >= 4:
                        header_y = (nums[1] + nums[3]) // 2
                        break

            if header_y is not None:
                # Tap first clickable node below the section header. Results render in a
                # 3-column LazyVerticalGrid; cards in the same visual row aren't always
                # exactly the same height (a longer title wraps to 2 lines, etc.), so
                # their cy centers can differ by a pixel or two — a strict sort on exact
                # (cy, cx) is fooled by that and picks whichever card has the numerically
                # smallest cy, not the true leftmost card in the top row (confirmed live:
                # this was landing on the 3rd/top-right card). Bucket by row using a
                # tolerance instead: take every candidate within ROW_TOLERANCE of the
                # minimum cy as "the top row," then pick the leftmost (smallest cx) among
                # those.
                ROW_TOLERANCE = 60
                candidates = []
                for nd in root.iter("node"):
                    if nd.get("clickable") != "true":
                        continue
                    nums = list(map(int, re.findall(r"\d+", nd.get("bounds", "[0,0][0,0]"))))
                    if len(nums) < 4:
                        continue
                    cy = (nums[1] + nums[3]) // 2
                    cx = (nums[0] + nums[2]) // 2
                    if cy > header_y + 30:
                        candidates.append((cy, cx, nd))
                if candidates:
                    min_cy = min(c[0] for c in candidates)
                    top_row = [c for c in candidates if c[0] <= min_cy + ROW_TOLERANCE]
                    top_row.sort(key=lambda x: x[1])
                    self.tap(*self._bounds_center(top_row[0][2].get("bounds")), delay=delay)
                    return True

            # Fallback: tap first clickable node whose text contains the query
            for nd in root.iter("node"):
                txt = nd.get("text", "")
                if query.lower() in txt.lower() and nd.get("clickable") == "true":
                    nums = list(map(int, re.findall(r"\d+", nd.get("bounds", ""))))
                    if len(nums) >= 4 and (nums[1] + nums[3]) // 2 > 200:
                        self.tap(*self._bounds_center(nd.get("bounds")), delay=delay)
                        return True

            time.sleep(0.5)
        return False

    def wait_for_text(self, text, timeout=10.0, contains=False) -> bool:
        """Block until text appears on screen. Returns True if found.

        Uses a single dump_ui() per poll (not find_element which does a second
        internal dump) to avoid the double-dump race where consecutive dumps get
        different accessibility trees during Compose recompositions.
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            root = self.dump_ui()
            if self._find_nodes(root, text=text, contains=contains):
                return True
            time.sleep(0.5)
        return False

    def wait_for_stable_element(self, text=None, content_desc=None, contains=False,
                                stable_count=2, poll=0.5, timeout=20.0):
        """Return coords only after the element appears in `stable_count` consecutive polls."""
        deadline = time.time() + timeout
        streak = 0
        last_coord = None
        while time.time() < deadline:
            root = self.dump_ui()
            nodes = self._find_nodes(root, text=text, content_desc=content_desc,
                                     contains=contains)
            if nodes:
                coord = self._bounds_center(nodes[0].get("bounds", "[0,0][0,0]"))
                streak += 1
                last_coord = coord
                if streak >= stable_count:
                    return last_coord
            else:
                streak = 0
                last_coord = None
            time.sleep(poll)
        return None

    def tap_first_edittext(self, n=0, delay=0.4, timeout=8.0) -> bool:
        """Tap the nth EditText on screen (last resort when label text/desc not found)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            root = self.dump_ui()
            nodes = [nd for nd in root.iter("node") if "EditText" in nd.get("class", "")]
            if len(nodes) > n:
                self.tap(*self._bounds_center(nodes[n].get("bounds")), delay=delay)
                return True
            time.sleep(0.5)
        return False

    def reorder_list_items(self, target_order: list, max_rounds: int = 10) -> bool:
        """Reorder a ReorderableList to match target_order.

        Compose's drag-handle Icon (contentDescription="Drag to reorder") is not
        exposed in the uiautomator accessibility tree because pointerInput gestures
        aren't reflected as accessibility actions.  Instead we locate each item by
        its text or content-desc, read its y-center from bounds, and swipe from the
        left side of the row (where the drag handle sits physically) to the target
        row's y position.

        The drag handle in ReorderableList.kt sits in a Row with 16dp horizontal
        padding.  At 2.625× density (Galaxy A36, 1080px wide) that is ~42px from
        the left edge of the card.  We use x=70 as a safe centre for the handle.

        Duration uses 12× distance with a 2500 ms floor so that movement in the
        first 400 ms (Android long-press timeout) stays within touchSlop and
        detectDragGesturesAfterLongPress fires before the gesture becomes a scroll.
        """
        import logging as _logging
        _log = _logging.getLogger(__name__)

        HANDLE_X = 70  # physical x of drag handle (left side of each row)

        for round_num in range(max_rounds):
            root = self.dump_ui()

            # Locate each target item by text or content-desc; record its y-centre.
            positions = {}  # name -> cy
            for nd in root.iter("node"):
                label = nd.get("text") or nd.get("content-desc", "")
                if label in target_order and label not in positions:
                    nums = list(map(int, re.findall(r"\d+", nd.get("bounds", ""))))
                    if len(nums) >= 4:
                        positions[label] = (nums[1] + nums[3]) // 2

            if not positions:
                _log.warning(
                    "reorder_list_items: none of %s found on screen", target_order
                )
                return False

            # Build current visual order (top → bottom)
            current_order = sorted(
                [n for n in target_order if n in positions],
                key=lambda n: positions[n]
            )
            target_subset = [n for n in target_order if n in current_order]

            if current_order == target_subset:
                _log.info("reorder_list_items: order correct after %d round(s)", round_num)
                return True

            # Drag the first out-of-place item to its correct slot
            moved = False
            for t_idx, t_name in enumerate(target_subset):
                if t_idx >= len(current_order) or current_order[t_idx] != t_name:
                    try:
                        c_idx = current_order.index(t_name)
                    except ValueError:
                        continue

                    from_cy = positions[t_name]
                    to_cy   = positions[current_order[t_idx]]

                    distance    = abs(to_cy - from_cy)
                    duration_ms = max(2500, int(distance * 12))

                    _log.info(
                        "reorder_list_items: '%s' pos %d→%d  y %d→%d  dur=%d ms",
                        t_name, c_idx, t_idx, from_cy, to_cy, duration_ms
                    )
                    self._shell("input", "swipe",
                                str(HANDLE_X), str(from_cy),
                                str(HANDLE_X), str(to_cy),
                                str(duration_ms))
                    time.sleep(2.0)
                    moved = True
                    break

            if not moved:
                return True

        _log.warning("reorder_list_items: max rounds reached without converging")
        return False

    def tap_bottom_right_icon(self, n=0, delay=0.4, timeout=8.0, min_y=1300) -> bool:
        """Tap the nth clickable in the bottom-right action column (trailer like = n=0).

        The trailer action buttons have contentDescription=null so text/desc matching is
        impossible. The action icons (Like, Comment, Save, Info, ...) live in a Column
        aligned to BottomEnd. We collect all clickables in the right half of the screen
        below min_y and sort by y ascending — the topmost matching candidate is index 0.

        min_y defaults to 1300 (tuned for the SingleTrailerView reached via search-and-
        like, where the action column sits lower on screen) but is NOT universal — on the
        Explore feed's trailer view the same column sits higher (Like/Comment centers
        around y=1023/1203), so with the default threshold n=0 silently resolves to Save
        instead of Like. Pass a lower min_y for that screen (see _like_current_trailer).
        Confirmed live on-device: tapping the true topmost icon in that column lands on
        the heart/Like button correctly.
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            root = self.dump_ui()
            candidates = []
            for nd in root.iter("node"):
                if nd.get("clickable") != "true":
                    continue
                nums = list(map(int, re.findall(r"\d+", nd.get("bounds", "[0,0][0,0]"))))
                if len(nums) < 4:
                    continue
                cx = (nums[0] + nums[2]) // 2
                cy = (nums[1] + nums[3]) // 2
                if cx > 540 and cy > min_y:
                    candidates.append((cy, cx, nd))
            candidates.sort()
            if len(candidates) > n:
                cy, cx, _ = candidates[n]
                self.tap(cx, cy, delay=delay)
                return True
            time.sleep(0.5)
        return False

    def tap_checkbox(self, n=0, delay=0.4, timeout=8.0) -> bool:
        """Tap the nth CheckBox on screen (checkboxes have no text/desc)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            root = self.dump_ui()
            nodes = [nd for nd in root.iter("node") if "CheckBox" in nd.get("class", "")]
            if len(nodes) > n:
                self.tap(*self._bounds_center(nodes[n].get("bounds")), delay=delay)
                return True
            time.sleep(0.5)
        return False

    def press_tab(self, delay=0.3):
        """Press Tab to advance focus to the next form field."""
        self._shell("input", "keyevent", "61")   # KEYCODE_TAB
        time.sleep(delay)

    def press_ime_action(self, delay=0.3):
        """Press the keyboard action button (Next/Done) via KEYCODE_ENTER.
        Triggers the field's keyboardActions.onNext or onDone handler."""
        self._shell("input", "keyevent", "66")   # KEYCODE_ENTER
        time.sleep(delay)

    def dismiss_keyboard(self, delay=0.4):
        """Hide the soft keyboard by tapping the back button on the nav bar."""
        self._shell("input", "keyevent", "4")   # KEYCODE_BACK
        time.sleep(delay)

    def is_keyboard_visible(self) -> bool:
        """Return True if the soft keyboard is currently shown."""
        result = self._shell("dumpsys", "input_method", capture=True)
        return bool(result and "mInputShown=true" in result.stdout)

    def close_keyboard_if_visible(self, delay=0.4):
        """Press BACK only if keyboard is shown — safe to call anywhere."""
        if self.is_keyboard_visible():
            self._shell("input", "keyevent", "4")
            time.sleep(delay)
            return True
        return False

    def dismiss_coachmark_if_present(self, delay=0.3, timeout=0.4) -> bool:
        """Tap past a first-visit coachmark tooltip if one is currently showing —
        "Got it" is the shared dismiss button across every coachmark (see
        composeApp's CoachmarkController). Every automation account is fresh
        (clear_app_data before signup), so every coachmark is still unseen and
        WILL fire on a screen's first visit; left alone it can sit on top of the
        real target button and eat the next tap, or just show up in the
        recording. timeout is short on purpose — a single quick check, not a
        wait, since most calls find nothing there at all."""
        return self.tap_text("Got it", timeout=timeout, delay=delay)
