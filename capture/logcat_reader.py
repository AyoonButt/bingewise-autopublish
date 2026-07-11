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
        """Flush the logcat buffer — call before launching the app."""
        self._adb("logcat", "-c")

    def get_feed_posts(self) -> list:
        """
        Parse the most recent Ktor BODY log for the recommendations/recent-posts
        response. Returns a list of dicts in feed order:
            [{"postId": int, "genreIds": [int, ...], "voteAverage": float, "popularity": float}, ...]

        Relies on LogLevel.BODY being active in the debug build.
        Returns [] if the log cannot be parsed.
        """
        result = self._adb("logcat", "-t", "1000", "-s", "Ktor", "-d")
        raw = result.stdout

        matches = re.findall(
            r'\[(\{.*?"genreIds".*?\}(?:,\s*\{.*?\})*)\]',
            raw,
            re.DOTALL
        )
        if not matches:
            return []

        try:
            raw_posts = json.loads("[" + matches[-1] + "]")
        except json.JSONDecodeError:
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
