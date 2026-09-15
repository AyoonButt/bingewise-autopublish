import os
import subprocess
import tempfile
import threading
import json
import re
from config import ADB_DEVICE_SERIAL


class LogcatReader:

    def __init__(self):
        self.serial = ADB_DEVICE_SERIAL
        self._stream_proc = None
        self._stream_path = None
        self._stream_thread = None

    def _adb(self, *args):
        cmd = ["adb"]
        if self.serial:
            cmd += ["-s", self.serial]
        return subprocess.run(
            cmd + list(args),
            capture_output=True, text=True
        )

    def clear(self):
        """Flush the logcat buffer — call before launching the app."""
        self._adb("logcat", "-c")

    def start_streaming(self):
        """Start a persistent background `adb logcat` process writing to a local
        file for the rest of the run. get_feed_posts() reads from this file
        instead of re-querying the device's own ring buffer on demand.

        The device's ring buffer gets evicted by unrelated app traffic
        (interactions/save, trailer likes, TMDB detail lookups, etc.) well
        before training calls get_feed_posts() — HomeViewModel only fetches
        the feed once and caches it (hasInitiallyLoaded=true), so the response
        we actually need was logged minutes earlier and several hundred log
        lines back by the time we go looking for it. A bounded `-t N -d`
        on-device re-query can't recover something already evicted; streaming
        to our own file from the start of the run means nothing is ever lost.
        """
        fd, path = tempfile.mkstemp(prefix="bw_logcat_", suffix=".txt")
        os.close(fd)
        self._stream_path = path
        cmd = ["adb"]
        if self.serial:
            cmd += ["-s", self.serial]
        cmd += ["logcat", "-s", "App"]

        # Read via a PIPE and write to the file ourselves with an explicit flush
        # after every line, rather than handing adb the file descriptor directly
        # (stdout=open(path, "w")) - a raw redirect leaves *adb's own* write
        # buffering in control of when bytes actually land on disk, which can lag
        # well behind real time when stdout isn't a TTY. get_feed_posts() reads
        # this file while the capture is still running, so an unflushed buffer
        # means it can see an empty/stale file despite streaming being active.
        self._stream_proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, bufsize=1
        )

        def _pump():
            with open(path, "w") as f:
                for line in self._stream_proc.stdout:
                    f.write(line)
                    f.flush()

        self._stream_thread = threading.Thread(target=_pump, daemon=True)
        self._stream_thread.start()

    def stop_streaming(self):
        """Stop the background logcat stream and clean up its temp file."""
        if self._stream_proc:
            self._stream_proc.terminate()
            try:
                self._stream_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._stream_proc.kill()
            self._stream_proc = None
        if self._stream_thread:
            self._stream_thread.join(timeout=5)
            self._stream_thread = None
        if self._stream_path and os.path.exists(self._stream_path):
            os.remove(self._stream_path)
        self._stream_path = None

    # Matches the fixed-width logcat line prefix, e.g.
    # "08-04 02:25:18.724  9834 17047 D App     : " — stripped from every line
    # before reconstructing a log message, since Android's Log.d() re-prefixes
    # each embedded newline in a multi-line message as its own logcat entry
    # (Ktor's Logging plugin logs pretty-printed/indented JSON bodies, so a
    # single response body is spread across many separate prefixed lines).
    _PREFIX_RE = re.compile(r'^.*?\bD App\s*:\s?')

    def get_feed_posts(self) -> list:
        """
        Parse the most recent Ktor BODY log for the recommendations/recent-posts
        response. Returns a list of dicts in feed order:
            [{"postId": int, "genreIds": [int, ...], "voteAverage": float, "popularity": float}, ...]

        Relies on LogLevel.BODY being active in the debug build.
        Returns [] if the log cannot be parsed.

        Filters on logcat tag "App", not "Ktor" — the app's debugLog() always
        tags Android log lines "App" and puts "Ktor: " as a prefix *inside* the
        message body (see shared/.../util/Logger.kt + HttpClientFactory.kt), so
        it's not a real logcat tag.

        Reconstructs the response body from between "BODY START"/"BODY END"
        markers rather than regexing the raw dump directly — the body itself is
        pretty-printed JSON, so in the raw dump it's split across many separate
        logcat lines, each with its own prefix interleaved between the JSON
        tokens; a regex expecting compact/contiguous JSON can't bridge that.
        Also handles both known response shapes: getRecentPosts returns
        {"posts": [...], ...} (ContentResponse); getRecommendations/
        getGuestRecommendations return a bare [...] array.
        """
        if self._stream_path and os.path.exists(self._stream_path):
            with open(self._stream_path, "r", errors="replace") as f:
                raw_stdout = f.read()
        else:
            raw_stdout = self._adb("logcat", "-t", "3000", "-s", "App", "-d").stdout

        lines = [self._PREFIX_RE.sub("", line, count=1) for line in raw_stdout.splitlines()]

        # Walk the log looking for a response FROM the recent-posts/recommendations
        # endpoints; keep the LAST matching BODY START..BODY END block (most recent
        # page/refresh wins if the same log has several).
        body_lines = None
        pending = False
        capturing = False
        current = []
        for line in lines:
            if line.startswith("FROM: ") and ("/api/posts/recent" in line or "/api/recommendations" in line):
                pending = True
            elif line.startswith("BODY START"):
                if pending:
                    capturing = True
                    current = []
                pending = False
            elif line.startswith("BODY END"):
                if capturing:
                    body_lines = current
                capturing = False
            elif capturing:
                current.append(line)

        if not body_lines:
            return []

        try:
            parsed = json.loads("\n".join(body_lines))
        except json.JSONDecodeError:
            return []

        raw_posts = parsed.get("posts", []) if isinstance(parsed, dict) else parsed
        if not isinstance(raw_posts, list):
            return []

        posts = []
        for p in raw_posts:
            post_id = p.get("postId")
            genre_ids_raw = p.get("genreIds", "")
            if not post_id or not genre_ids_raw:
                continue
            try:
                genre_ids = [int(g.strip()) for g in genre_ids_raw.split(",") if g.strip()]
            except ValueError:
                continue

            # voteAverage is TMDB's field name; fall back to "rating" if the DTO renames it
            vote = p.get("voteAverage") or p.get("rating") or 0.0
            pop  = p.get("popularity") or 0.0

            posts.append({
                "postId":      int(post_id),
                "genreIds":    genre_ids,
                "voteAverage": float(vote),
                "popularity":  float(pop),
            })

        return posts

    def find_worst_match_position(self, posts: list, target_genre_ids: set) -> int:
        """
        Return the 1-indexed feed position of the post to mark as Not Interested.

        Selection logic (two-tier):
          1. Genre overlap — pick the post with the fewest genre IDs that match
             the target set.  A clearly off-niche post wins here.
          2. Rating × popularity tiebreaker — when multiple posts tie on genre
             overlap (including the case where every post already matches the
             target genres), pick whichever has the lowest combined score so the
             feed keeps the best-performing content.

        Falls back to position 1 if posts is empty or parsing failed.
        """
        if not posts:
            return 1

        def sort_key(p):
            genre_score = len(set(p["genreIds"]) & target_genre_ids)
            quality     = p["voteAverage"] * p["popularity"]
            return (genre_score, quality)

        worst = min(posts, key=sort_key)
        return posts.index(worst) + 1
