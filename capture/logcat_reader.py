import subprocess
import json
import re
from config import ADB_DEVICE_SERIAL


class LogcatReader:

    def __init__(self):
        self.serial = ADB_DEVICE_SERIAL

    def _adb(self, *args):
        cmd = ["adb"]
        if self.serial:
            cmd += ["-s", self.serial]
        return subprocess.run(
            cmd + list(args),
            capture_output=True, text=True
        )

    def clear(self):
        """Flush the logcat buffer — call before launching the app so
        only fresh logs are read when the feed loads."""
        self._adb("logcat", "-c")

    def get_feed_post_genres(self) -> dict:
        """
        Parse the most recent Ktor BODY log that contains a recommendations
        or recent-posts response. Returns {postId: [genreId, ...]} in the
        order posts appear in the response (= feed order).

        Relies on LogLevel.BODY being enabled in the debug build, which logs
        the full JSON response body for every HTTP request.
        """
        result = self._adb("logcat", "-t", "1000", "-s", "Ktor", "-d")
        log = result.stdout

        # Ktor logs each response body across multiple lines as raw JSON.
        # We look for a JSON array containing objects that have a "genreIds" key.
        matches = re.findall(
            r'\[(\{.*?"genreIds".*?\}(?:,\s*\{.*?\})*)\]',
            log,
            re.DOTALL
        )

        if not matches:
            return {}

        # Use the most recent match (last in the log)
        try:
            posts = json.loads("[" + matches[-1] + "]")
        except json.JSONDecodeError:
            return {}

        result = {}
        for p in posts:
            post_id = p.get("postId")
            genre_ids_raw = p.get("genreIds", "")
            if not post_id or not genre_ids_raw:
                continue
            try:
                genre_ids = [int(g.strip()) for g in genre_ids_raw.split(",") if g.strip()]
            except ValueError:
                continue
            result[int(post_id)] = genre_ids

        return result

    def find_worst_match_position(
        self,
        post_genres: dict,
        target_genre_ids: set
    ) -> int:
        """
        Score each post by how many of its genre IDs overlap with the
        target set. The post with the lowest overlap score is the least
        on-niche — return its 1-indexed position in the feed.

        Falls back to position 1 if post_genres is empty.
        """
        if not post_genres:
            return 1

        post_ids = list(post_genres.keys())

        scores = {
            pid: len(set(genres) & target_genre_ids)
            for pid, genres in post_genres.items()
        }

        worst_id = min(scores, key=scores.get)
        return post_ids.index(worst_id) + 1
