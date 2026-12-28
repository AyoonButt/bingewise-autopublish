"""
verify_feed.py — score a capture's first feed refresh against a niche.

Reads `<recording>.markers.json` `feed_titles` (written by the web capture as
"Title [g1,g2] | ...") and reports how many served titles carry the niche's
target genre ids. Also echoes the vibe audit fields, so one command answers
"did the capture's taste signals work and did the feed match?".

Usage:
    python3 video/verify_feed.py incoming_videos/anime_feed_20261215_043406.markers.json --slug anime_feed
    python3 video/verify_feed.py <markers> --genres 16,10765 --threshold 0.4 --json

Exit code: 0 when the match rate >= threshold, 1 otherwise (CI-friendly).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def parse_feed_titles(raw: str) -> list:
    """[(title, {genre ids})] from the markers' pipe-separated audit string."""
    entries = []
    for part in (raw or "").split("|"):
        part = part.strip()
        if not part:
            continue
        title, _, rest = part.partition("[")
        genres = set()
        if rest:
            for g in rest.rstrip("]").split(","):
                g = g.strip()
                if g.isdigit():
                    genres.add(int(g))
        entries.append((html.unescape(title.strip()), genres))
    return entries


def target_genres_for_slug(slug: str) -> list:
    from video.choreography.web_lookbook_loader import get_web_choreography

    chor = get_web_choreography(slug)
    # Welcome mood picks merge into preferredGenres in the app, so the niche's
    # effective target genres include the configured mood genre ids.
    return sorted(set(chor.PREFERRED_GENRE_IDS or []) | set(chor.MOOD_GENRE_IDS or []))


def score(markers: dict, target: list) -> dict:
    target_set = set(target)
    entries = parse_feed_titles(markers.get("feed_titles", ""))
    matches = [title for title, genres in entries if genres & target_set]
    misses = [title for title, genres in entries if not (genres & target_set)]
    total = len(entries)
    return {
        "total": total,
        "matched": len(matches),
        "rate": (len(matches) / total) if total else 0.0,
        "matches": matches,
        "misses": misses,
    }


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("markers", help="path to a .markers.json sidecar")
    parser.add_argument("--slug", default=None, help="lookbook niche slug (target genres from it)")
    parser.add_argument("--genres", default=None, help="comma-separated target genre ids (overrides --slug)")
    parser.add_argument("--threshold", type=float, default=0.4, help="pass threshold for the match rate (default 0.4)")
    parser.add_argument("--json", action="store_true", help="machine-readable report")
    args = parser.parse_args(argv)

    with open(args.markers, "r") as fh:
        markers = json.load(fh)

    if args.genres:
        target = [int(g) for g in args.genres.split(",") if g.strip().isdigit()]
    elif args.slug:
        target = target_genres_for_slug(args.slug)
    else:
        parser.error("pass --slug or --genres")
    if not target:
        parser.error("target genre list is empty")

    report = score(markers, target)
    report.update({
        "targetGenres": target,
        "threshold": args.threshold,
        "pass": report["rate"] >= args.threshold,
        "vibeDecisions": markers.get("vibe_decisions"),
        "vibeLikedGenres": markers.get("vibe_liked_genres"),
        "vibeEmpty": bool(markers.get("vibe_empty")),
        "welcomeMoods": markers.get("welcome_moods"),
        "welcomeMoodLabels": markers.get("welcome_mood_labels"),
        "welcomeMoodGenres": markers.get("welcome_mood_genres"),
        "accountDeleted": markers.get("account_deleted"),
    })

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Feed niche match: {report['matched']}/{report['total']} = "
              f"{report['rate']:.0%} (threshold {args.threshold:.0%})")
        print("target genres:", target)
        if report["matches"]:
            print("matched:", ", ".join(report["matches"]))
        if report["misses"]:
            print("missed: ", ", ".join(report["misses"]))
        print("vibe decisions:", report["vibeDecisions"])
        print("vibe liked genres:", report["vibeLikedGenres"],
              "(empty deck)" if report["vibeEmpty"] else "")
        print("welcome moods:", report["welcomeMoods"] or "(none)",
              "genres:", report["welcomeMoodGenres"] or "(none)")
        print("account deleted:", report["accountDeleted"])
        print("PASS" if report["pass"] else "FAIL")
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
