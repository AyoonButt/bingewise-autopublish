"""Tests for the no-account guest onboarding audit script (scripts/audit_web_niches.py)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import audit_web_niches as audit
from video.choreography.web_base import WebChoreography
from video.choreography.web_lookbook_loader import get_web_choreography


class AuditHelperTest(unittest.TestCase):
    def test_collect_recommended_items_dedupes_and_merges_virtual_genres(self):
        choreo = WebChoreography()
        payloads = [
            {"posts": [
                {"tmdbId": 1, "title": "Your Name.", "genreIds": [16, 10749], "type": "movie"},
                {"tmdbId": 2, "title": "Frieren", "genreIds": [16], "virtualGenreIds": [9001], "type": "tv"},
            ]},
            [{"tmdbId": 1, "title": "Your Name.", "genreIds": [16], "type": "movie"},
             {"tmdbId": 3, "title": "Weathering with You", "genre_ids": [16, 18], "type": "movie"}],
        ]
        items = audit._collect_recommended_items(choreo, payloads)
        self.assertEqual([i["title"] for i in items],
                         ["Your Name.", "Frieren", "Weathering with You"])
        self.assertEqual(items[0]["genres"], [16, 10749])
        self.assertEqual(items[1]["genres"], [16, 9001])
        self.assertEqual(items[2]["genres"], [16, 18])

    def test_tv_mapping_translates_real_tmdb_ids_above_9000_but_not_virtual(self):
        self.assertEqual(audit._map_genres_for_tv([10749]), [10766, 18])
        self.assertEqual(audit._map_genres_for_tv([10752, 10402]), [10768])
        self.assertEqual(audit._map_genres_for_tv([9002, 18]), [9002, 18])
        # Movie-only virtual genres and Music/TV-Movie have no TV equivalent.
        self.assertEqual(audit._map_genres_for_tv([9005, 10402, 35]), [35])
        self.assertEqual(audit._map_genres_for_tv([9004, 9009, 9008, 9011, 9013]),
                         [9004, 9009, 9008, 9011, 9013])

    def test_rating_ui_markers_match_page_copy(self):
        self.assertEqual(WebChoreography._rating_ui_marker("Teen"), "Content 13 and below")
        self.assertEqual(WebChoreography._rating_ui_marker("Mature"), "Content 17 and below")
        self.assertEqual(WebChoreography._rating_ui_marker("Kids"), "Only kids content")
        self.assertEqual(WebChoreography._rating_ui_marker("All"), "All content shown")

    def test_lookbook_anchor_config_and_anchor_match(self):
        for slug in (
            "absurdist_mockumentary", "sports_underdog", "road_trip_coming_of_age",
            "workplace_comedy_feed", "sitcom_comfort_feed", "family_drama_feed",
        ):
            choreo = get_web_choreography(slug)
            self.assertTrue(choreo.ANCHOR_TMDB_KEYS, slug)
            for key in choreo.ANCHOR_TMDB_KEYS:
                self.assertIn(audit._anchor_type(key), ("movie", "tv"))
        items = [
            {"tmdb_id": 10, "title": "A", "media_type": "movie", "genres": []},
            {"tmdb_id": 11, "title": "B", "media_type": "movie", "genres": []},
            {"tmdb_id": 12, "title": "Anchor", "media_type": "movie", "genres": []},
        ]
        result = audit._anchor_match(items, {"10:movie", "12:movie"}, {"12:movie"})
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["total"], 3)
        self.assertIsNone(audit._anchor_match(items, set(), {"12:movie"})["rate"])

    def test_provider_name_normalization(self):
        self.assertEqual(audit._norm_provider("Disney+"), "disney plus")
        self.assertEqual(audit._norm_provider(" Disney Plus "), "disney plus")
        self.assertEqual(audit._norm_provider("Amazon Prime Video"), "amazon prime video")
        self.assertEqual(audit._norm_provider("Viki"), "rakuten viki")
        self.assertEqual(audit._norm_provider("Paramount+"), "paramount plus")
        self.assertEqual(audit._norm_provider("Max"), "hbo max")

    def test_collect_recommended_by_media_separates_and_dedupes(self):
        choreo = WebChoreography()
        responses = [
            {"media_type": "movie", "payload": {"posts": [
                {"tmdbId": 10, "title": "Psycho", "genreIds": [27, 53]},
                {"tmdbId": 11, "title": "Rear Window", "genreIds": [53, 9648]},
            ]}},
            {"media_type": "tv", "payload": {"posts": [
                {"tmdbId": 10, "title": "Movie ID clash", "genreIds": [18]},
                {"tmdbId": 20, "title": "Columbo", "genreIds": [80, 18, 9648]},
            ]}},
            {"media_type": "movie", "payload": {"posts": [
                {"tmdbId": 10, "title": "Psycho", "genreIds": [27, 53]},
            ]}},
        ]
        movies, tv = audit._collect_recommended_by_media(choreo, responses)
        self.assertEqual([m["title"] for m in movies], ["Psycho", "Rear Window"])
        self.assertEqual([t["title"] for t in tv], ["Movie ID clash", "Columbo"])
        self.assertTrue(all(m["media_type"] == "movie" for m in movies))
        self.assertTrue(all(t["media_type"] == "tv" for t in tv))

    def test_specific_match_excludes_broad_only_titles(self):
        items = [
            {"title": "Psycho", "genres": [27, 53, 9648]},
            {"title": "Columbo", "genres": [80, 18, 9648]},
            {"title": "Halloween", "genres": [27, 53]},
        ]
        result = audit._specific_match(items, [27])
        self.assertEqual(result["matched"], 2)
        self.assertEqual(result["total"], 3)
        self.assertAlmostEqual(result["rate"], 0.6667, places=3)
        self.assertEqual(audit._specific_match(items, [])["rate"], None)

    def test_write_reports_groups_flags_and_counts(self):
        results = [
            {
                "slug": "anime_feed", "genre_prompt": "Anime", "status": "PASS",
                "flags": [], "duration_s": 60.0, "error": None,
                "onboarding": {"providers_selected": ["Netflix"]},
                "recommended": {"count": 2, "matched": 2, "total": 2, "rate": 1.0,
                                "matches": ["Frieren", "Naruto"],
                                "items": [{"title": "Frieren"}, {"title": "Naruto"}]},
            },
            {
                "slug": "anime_romance_feed", "genre_prompt": "Romance Anime",
                "status": "NEEDS_TUNING",
                "flags": ["preview_match_low:1/4<40%", "provider_not_selected:Viki"],
                "duration_s": 62.0, "error": None,
                "onboarding": {"providers_selected": ["Netflix"],
                               "providers_missing": ["Viki"]},
                "recommended": {"count": 4, "matched": 1, "total": 4, "rate": 0.25,
                                "matches": ["Your Name."], "misses": ["Some Drama"],
                                "items": [{"title": "Your Name."}]},
            },
        ]
        with tempfile.TemporaryDirectory() as td:
            summary_json, summary_md = audit._write_reports(
                results, td, "2026-01-01T00:00:00", 0.4)
            data = json.load(open(summary_json))
            self.assertEqual(data["total"], 2)
            self.assertEqual(data["counts"], {"PASS": 1, "NEEDS_TUNING": 1, "FAIL": 0})
            self.assertTrue(os.path.exists(os.path.join(td, "niches", "anime_feed.json")))
            md = open(summary_md).read()
            self.assertIn("NEEDS_TUNING: **1**", md)
            self.assertIn("`preview_match_low`", md)
            self.assertIn("`anime_romance_feed`", md)
            self.assertIn("providers missing: Viki", md)


if __name__ == "__main__":
    unittest.main()
