"""Tests for the content-aware list music selector + beat-synced mux timing."""
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from video.edit import music_selector as ms
from video.choreography.story_card_cards import slideshow_seconds_for_cards


def _wl(name, desc, items):
    return {
        "name": name, "description": desc,
        "items": [{"title": t, "overview": o} for t, o in items],
    }


class ManifestTest(unittest.TestCase):
    def test_all_audio_assets_have_manifest_metadata(self):
        lib = ms.load_track_library()
        self.assertGreaterEqual(len(lib), 9)
        for filename, track in lib.items():
            self.assertTrue(os.path.exists(track["path"]), filename)
            self.assertGreater(track["bpm"], 0)
            self.assertGreater(len(track["tags"]), 3, filename)
            self.assertTrue(0.0 <= track["energy"] <= 1.0)
            self.assertTrue(0.0 <= track["valence"] <= 1.0)

    def test_unknown_mp3_gets_fallback_track_entry(self):
        entry = ms._fallback_track_entry("cozy_anime_loop.mp3")
        self.assertIn("cozy", entry["tags"])
        self.assertIn("anime", entry["tags"])
        self.assertGreater(entry["bpm"], 0)


class ProfileTest(unittest.TestCase):
    def test_content_and_markers_shape_the_profile(self):
        cozy = ms.build_list_profile(
            "anime_feed",
            _wl("Cozy slice-of-life anime", "Gentle comfort anime for autumn", [
                ("Laid-Back Camp", "Cozy girls camping in winter, relaxing slice of life."),
                ("My Neighbor Totoro", "A gentle, heartwarming Studio Ghibli animation."),
            ]),
            {"welcome_moods": "cozy"},
        )
        action = ms.build_list_profile(
            "anime_feed",
            _wl("Dark action anime", "Grim psychological horror anime", [
                ("Attack on Titan", "Humanity fights man-eating giants in a dark, brutal war."),
                ("Tokyo Ghoul", "A student becomes a flesh-eater in a bleak, violent horror."),
            ]),
            {"welcome_moods": "thrill"},
        )
        self.assertGreater(cozy["tags"].get("cozy", 0), 0.5)
        self.assertGreater(cozy["tags"].get("anime", 0), 0.5)
        self.assertGreater(action["tags"].get("dark", 0), 0.5)
        self.assertGreater(action["tags"].get("anime", 0), 0.5)
        self.assertLess(cozy["energy"], action["energy"])
        self.assertNotEqual(cozy["signature"], action["signature"])


class SelectionTest(unittest.TestCase):
    def test_anime_picks_get_curated_orchestral_action_track(self):
        markers = {"welcome_moods": "asia"}
        wl = _wl("Anime picks", "Seeded by web capture", [
            ("Demon Slayer", "Tanjiro and the Demon Slayer Corps battle demons."),
            ("Attack on Titan", "Humanity fights man-eating giants in a brutal war."),
            ("Jujutsu Kaisen", "Sorcerers fight curses in Tokyo."),
            ("One Piece", "A pirate searches for treasure on the Grand Line."),
            ("Naruto", "A young ninja dreams of becoming Hokage."),
        ])
        sel = ms.select_music_for_list("anime_feed", watchlist=wl, markers=markers)
        self.assertEqual(sel["filename"], "ignis.mp3")
        self.assertFalse(sel.get("legacy", False))
        self.assertIn("anime", sel["profile"]["top_tags"])
        self.assertTrue(sel["reasons"])

    def test_horror_list_gets_dark_track(self):
        wl = _wl("Ghost story night", "Haunted house and possession horror picks", [
            ("The Conjuring", "A haunted house and demonic possession terrify a family."),
            ("Hereditary", "A grieving family is haunted by a sinister cult."),
            ("The Exorcist", "An exorcism of a possessed girl."),
            ("Insidious", "A family battles ghosts and astral evil."),
        ])
        sel = ms.select_music_for_list("horror_feed", watchlist=wl)
        self.assertEqual(sel["filename"], "eyes_in_the_void.mp3")
        self.assertEqual(sel["profile"]["top_tags"][0], "horror")

    def test_scifi_list_gets_scifi_track(self):
        wl = _wl("Mind-bending space sci-fi", "Futuristic space adventures", [
            ("Interstellar", "Astronauts travel through a wormhole in space to save humanity."),
            ("Inception", "A thief enters dreams to plant an idea."),
            ("Blade Runner 2049", "A cyberpunk android detective uncovers a mystery."),
            ("Arrival", "A linguist communicates with aliens."),
            ("The Matrix", "A hacker discovers a virtual reality simulation."),
        ])
        sel = ms.select_music_for_list("scifi_feed", watchlist=wl)
        self.assertEqual(sel["filename"], "aphelion.mp3")

    def test_thriller_list_gets_thriller_track(self):
        wl = _wl("True crime investigations", "Detectives solve murders", [
            ("Se7en", "Detectives hunt a serial killer in a grisly murder case."),
            ("Zodiac", "A reporter investigates a serial killer."),
            ("Gone Girl", "A woman disappears and her husband becomes a suspect."),
            ("Prisoners", "A father searches for his kidnapped daughter."),
        ])
        sel = ms.select_music_for_list("thriller_feed", watchlist=wl)
        self.assertEqual(sel["filename"], "nightfall.mp3")

    def test_same_niche_different_list_content_changes_track(self):
        cozy = _wl("Cozy slice-of-life anime", "Gentle comfort anime for autumn", [
            ("Frieren", "A calm fantasy journey about gentle memories and friendship."),
            ("Spy x Family", "A sweet, wholesome family comedy adventure."),
            ("Laid-Back Camp", "Cozy girls camping in winter, relaxing slice of life."),
            ("My Neighbor Totoro", "A gentle, heartwarming Studio Ghibli animation."),
            ("K-On!", "Lighthearted music club comedy with friends."),
            ("A Sign of Affection", "A sweet, warm college romance."),
        ])
        dark = _wl("Dark anime nights", "Grim psychological horror anime", [
            ("Attack on Titan", "Humanity fights man-eating giants in a dark, brutal war."),
            ("Tokyo Ghoul", "A student becomes a flesh-eating ghoul in a bleak, violent horror."),
            ("Death Note", "A student becomes a serial killer with a cursed notebook."),
            ("Monster", "A doctor hunts a terrifying serial killer."),
            ("Chainsaw Man", "Devils and blood-soaked battles with dark humor."),
        ])
        romance = _wl("Romantic anime picks", "Slow burn anime romance", [
            ("Your Name", "Two teens share a mysterious body-swapping romance."),
            ("Fruits Basket", "A girl helps a cursed family in a moving emotional story."),
            ("Clannad", "A tear-jerking high school romance about love and loss."),
            ("Horimiya", "A sweet slice-of-life high school romance."),
            ("A Silent Voice", "A moving story about redemption, friendship and kindness."),
        ])
        markers = {"welcome_moods": "asia"}
        s_cozy = ms.select_music_for_list("anime_feed", watchlist=cozy, markers=markers)
        s_dark = ms.select_music_for_list("anime_feed", watchlist=dark, markers=markers)
        s_rom = ms.select_music_for_list("anime_feed", watchlist=romance, markers=markers)
        self.assertEqual(s_cozy["filename"], "echoes_of_home.mp3")
        self.assertEqual(s_dark["filename"], "hour_of_the_witch.mp3")
        self.assertEqual(s_rom["filename"], "echoes_of_home.mp3")

    def test_mcu_list_gets_heroic_hybrid_action_track(self):
        wl = _wl(
            "MCU picks",
            "Marvel Cinematic Universe essentials: superhero action, cosmic sci-fi and epic team-ups",
            [
                ("Iron Man", "A billionaire genius builds a powered armored suit and becomes a superhero."),
                ("Captain America: The Winter Soldier",
                 "A super-soldier uncovers a conspiracy inside S.H.I.E.L.D. in a tense action thriller."),
                ("The Avengers", "Earth's mightiest heroes assemble to stop an alien invasion."),
                ("Guardians of the Galaxy",
                 "A band of space misfits team up to save the galaxy from a cosmic villain."),
                ("Thor: Ragnarok", "Thor battles a ruthless goddess and teams up with the Hulk in a cosmic adventure."),
                ("Black Panther", "A new king defends Wakanda and its futuristic technology from a rival."),
                ("Doctor Strange", "A surgeon discovers magic and alternate dimensions in a mind-bending adventure."),
                ("Spider-Man: Homecoming", "A young superhero balances high school and battles a villain."),
                ("Avengers: Infinity War", "The Avengers and Guardians unite in an epic battle against Thanos."),
                ("Avengers: Endgame",
                 "The remaining heroes make a final desperate stand to undo the snap and save the universe."),
            ],
        )
        sel = ms.select_music_for_list("mcu", watchlist=wl, markers={"welcome_moods": "thrill"})
        self.assertEqual(sel["filename"], "simulacra.mp3")
        self.assertIn("action", sel["profile"]["top_tags"])
        self.assertIn("sci_fi", sel["profile"]["top_tags"])
        self.assertIn("epic", sel["profile"]["top_tags"])
        # cosmic/mind-bending mood still gets the epic hybrid family, not a legacy bed
        self.assertFalse(sel["legacy"])

    def test_shonen_and_romance_anime_marker_feeds_get_distinct_tracks(self):
        shonen_markers = {
            "capture_type": "reaction_reveal", "welcome_moods": "asia",
            "welcome_start": 10.0, "vibe_liked_genres": "16,28,10759",
            "feed_titles": (
                "Demon Slayer [16,28,10759] | Attack on Titan [16,28,10759] | "
                "Jujutsu Kaisen [16,28] | One Piece [16,10759] | Naruto [16,28]"
            ),
        }
        romance_markers = {
            "capture_type": "reaction_reveal", "welcome_moods": "asia,cozy",
            "welcome_start": 12.0, "vibe_liked_genres": "16,10749,18",
            "feed_titles": (
                "Your Name [16,10749] | Fruits Basket [16,10749,18] | "
                "Clannad [16,10749,18] | Horimiya [16,10749] | A Silent Voice [16,18]"
            ),
        }
        shonen = ms.select_music_for_list("shonen_action", markers=shonen_markers)
        romance = ms.select_music_for_list("anime_romance_feed", markers=romance_markers)
        self.assertFalse(shonen["legacy"])
        self.assertFalse(romance["legacy"])
        self.assertNotEqual(shonen["filename"], romance["filename"])
        self.assertIn("romance", romance["profile"]["top_tags"])
        self.assertIn("action", shonen["profile"]["top_tags"])

    def test_selection_is_stable_for_same_list(self):
        wl = _wl("Anime picks", "Seed", [("Naruto", "A young ninja dreams of becoming Hokage.")])
        a = ms.select_music_for_list("anime_feed", watchlist=wl, markers={"welcome_moods": "asia"})
        b = ms.select_music_for_list("anime_feed", watchlist=wl, markers={"welcome_moods": "asia"})
        self.assertEqual(a["filename"], b["filename"])
        self.assertEqual(a["score"], b["score"])

    def test_marker_profile_uses_the_surface_shown_on_screen(self):
        markers = {
            "capture_type": "silent_reveal",
            "welcome_moods": "asia",
            "welcome_start": 20.0,
            "feed_titles": "Your Name. [16,10749] | Weathering with You [16,18]",
            "explore_titles": "The Hollow [16,18,9648] | The Shack [18,14] | Finch [878,18,12]",
        }
        prof = ms.build_list_profile("anime_feed", markers=markers)
        self.assertIn("drama", prof["tags"])
        self.assertIn("anime", prof["tags"])
        # Explore-only captures should not be drowned by the poster-feed list.
        silent_items = [i["title"] for i in ms._marker_content_items({
            "capture_type": "silent_reveal",
            "feed_titles": "Your Name. [16,18]",
            "explore_titles": "The Shack [18,14] | Finch [878,18,12]",
        })]
        self.assertEqual(silent_items, ["The Shack", "Finch"])
        sel = ms.select_music_for_list("anime_feed", markers=markers)
        self.assertFalse(sel["legacy"])
        self.assertEqual(sel["filename"],
                         ms.select_music_for_list("anime_feed", markers=markers)["filename"])


class BeatTimingTest(unittest.TestCase):
    def test_card_duration_snaps_to_whole_beats(self):
        for bpm in (60, 72, 74, 86, 96, 118, 144, 152):
            seconds = slideshow_seconds_for_cards(10, bpm=bpm)
            self.assertGreaterEqual(seconds, 1.6, bpm)
            self.assertLessEqual(seconds, 2.5, bpm)
            beats = seconds * bpm / 60.0
            self.assertAlmostEqual(beats, round(beats), places=2)

    def test_bpm_none_keeps_two_seconds(self):
        self.assertEqual(slideshow_seconds_for_cards(10), 2.0)


class MuxTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_mux_adds_normalized_audio_and_keeps_duration(self):
        tmp = tempfile.mkdtemp(prefix="bw_music_mux_")
        silent = os.path.join(tmp, "silent.mp4")
        out = os.path.join(tmp, "out.mp4")
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", "color=c=black:s=180x320:r=30:d=6",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", silent,
        ], check=True)
        sel = {
            "path": os.path.join(ms.MUSIC_DIR, "sci_fi.mp3"),
            "filename": "sci_fi.mp3", "start_offset": 0.0,
        }
        result = ms.mux_music_track(silent, out, sel, duration=6.0)
        self.assertEqual(result, out)
        self.assertTrue(os.path.exists(out))
        probe = subprocess.run([
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration:stream=codec_type", "-of", "json", out,
        ], capture_output=True, text=True, check=True)
        import json
        info = json.loads(probe.stdout)
        codecs = {s["codec_type"] for s in info["streams"]}
        self.assertIn("audio", codecs)
        self.assertIn("video", codecs)
        self.assertAlmostEqual(float(info["format"]["duration"]), 6.0, delta=0.25)

    def test_missing_inputs_return_none(self):
        self.assertIsNone(ms.mux_music_track("/nope.mp4", "/tmp/o.mp4", None))
        self.assertIsNone(ms.mux_music_track(
            "/nope.mp4", "/tmp/o.mp4",
            {"path": os.path.join(ms.MUSIC_DIR, "anime.mp3")}))


if __name__ == "__main__":
    unittest.main()
