"""
test_capture_types.py — capture-type principles (2026-12-11 correction):
type-driven capture (web_base), type-aware processing (niche_styler):
type4/type5 window clips, type3 silent voiceover stripping.
Offline: fake wav fixtures via stdlib wave, no browser/network.
"""

import inspect
import os
import sys
import tempfile
import time
import unittest
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from video.choreography.web_base import WebChoreography
from video.edit.edit_spec import Segment
from video.edit.niche_styler import build_edit_spec


def _make_wav(path, seconds=0.5):
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * int(16000 * seconds))
    return path


class StylerCaptureTypeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="bw_capture_types_")
        self.intro_wav = _make_wav(os.path.join(self._tmp, "intro.wav"))
        self.end_wav = _make_wav(os.path.join(self._tmp, "end.wav"))
        self.voiceovers = {"intro": self.intro_wav, "end": self.end_wav}

    def test_type1_keeps_full_timeline_and_voiceover(self):
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 100.0)], markers={"feed_start": 50.0},
            voiceovers=self.voiceovers, capture_type="type1")
        self.assertEqual([(s.start, s.end) for s in spec.segments], [(0.0, 100.0)])
        self.assertTrue(any(c.duck_music for c in spec.audio_cues))

    def test_type3_strips_voiceover_cues(self):
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 100.0)],
            markers={"feed_start": 50.0, "capture_type": "type3"},
            voiceovers=self.voiceovers)
        baseline = build_edit_spec(
            "anime_feed", [Segment(0.0, 100.0)],
            markers={"feed_start": 50.0, "capture_type": "type1"},
            voiceovers=self.voiceovers)
        self.assertTrue(any(c.duck_music for c in baseline.audio_cues))
        self.assertFalse(any(c.duck_music for c in spec.audio_cues))
        self.assertEqual(spec.music_path, baseline.music_path)  # music untouched

    def test_type4_clips_to_watchlist_window(self):
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 100.0)],
            markers={"capture_type": "type4", "watchlist_start": 10.0, "watchlist_end": 20.0},
            capture_type="type4")
        self.assertEqual([(s.start, s.end) for s in spec.segments], [(9.5, 21.0)])

    def test_type5_clips_to_search_save_window(self):
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 100.0)],
            markers={"capture_type": "type5", "search_start": 30.0, "saved_end": 40.0},
            capture_type="type5")
        self.assertEqual([(s.start, s.end) for s in spec.segments], [(29.5, 40.9)])

    def test_type5_preserves_hook_slot_before_search_window(self):
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 100.0)],
            markers={"capture_type": "type5", "hook_end": 2.0,
                     "search_start": 30.0, "saved_end": 36.0},
            capture_type="type5", voiceovers={})
        self.assertEqual([(s.start, s.end) for s in spec.segments],
                         [(0.0, 2.0), (29.5, 36.9)])
        total = sum(s.end - s.start for s in spec.segments)
        self.assertGreaterEqual(total, 5.0)
        self.assertLessEqual(total, 15.0)

    def test_type5_custom_hook_skips_generated_cover_and_generic_pain_line(self):
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 100.0)],
            markers={"capture_type": "type5", "hook_end": 2.0,
                     "search_start": 30.0, "saved_end": 36.0,
                     "search_query": "Demon Slayer",
                     "hook_asset": "phone_trailer.mp4"},
            capture_type="type5", voiceovers={},
            story_cards={"intro": "/tmp/cover.png", "cta": "/tmp/cta.png"})
        self.assertNotIn("intro", [o.role for o in spec.image_overlays])
        # Type 5 CTA is a title-led card, not the watchlist story-card CTA.
        cta = next(o for o in spec.image_overlays if o.role == "cta")
        self.assertIn(os.path.join("marketing_out", "cta"), cta.path)
        self.assertIn("search_save_", os.path.basename(cta.path))
        self.assertNotIn("story_cards", cta.path)
        self.assertEqual(cta.duration, 1.2)
        self.assertIsNone(spec.end_card)
        texts = [o.text for o in spec.overlays]
        self.assertNotIn("Tired of scrolling past anime that never hits?", texts)
        self.assertIn("Saw the trailer for Demon Slayer.", texts)

    def test_type5_cta_never_uses_watchlist_story_card(self):
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 100.0)],
            markers={"capture_type": "type5", "hook_end": 2.0,
                     "search_start": 30.0, "saved_end": 36.0,
                     "search_query": "Dune"},
            capture_type="type5", voiceovers={},
            story_cards={"intro": "/tmp/cover.png", "cta": "/tmp/cta.png"})
        self.assertNotIn("intro", [o.role for o in spec.image_overlays])
        cta = next(o for o in spec.image_overlays if o.role == "cta")
        self.assertNotIn("story_cards", cta.path)
        self.assertIn("search_save_", os.path.basename(cta.path))

    def test_type5_adds_title_hook_caption_from_markers(self):
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 100.0)],
            markers={"capture_type": "type5", "hook_end": 2.0,
                     "search_start": 30.0, "saved_end": 36.0,
                     "search_query": "Demon Slayer"},
            capture_type="type5", voiceovers={})
        texts = [o.text for o in spec.overlays]
        self.assertIn("Saw the trailer for Demon Slayer.", texts)
        self.assertIn("Found it. Saved it.", texts)
        hook_ov = next(o for o in spec.overlays if "trailer" in o.text)
        self.assertAlmostEqual(hook_ov.start, 0.15)
        self.assertAlmostEqual(hook_ov.duration, 1.65)

    def test_capture_type_from_markers_when_param_absent(self):
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 100.0)],
            markers={"capture_type": "type5", "search_start": 30.0, "saved_end": 40.0})
        self.assertEqual([(s.start, s.end) for s in spec.segments], [(29.5, 40.9)])

    def test_type1_composed_timeline_from_onboarding_markers(self):
        markers = {
            "capture_type": "type1",
            "hook_end": 2.0,
            "welcome_end": 17.2,
            "vibe_start": 32.8,
            "vibe_like_1": 51.0,
            "vibe_like_2": 60.0,
            "vibe_end": 65.0,
            "recommended_reveal": 159.8,
            "recommended_hold_end": 162.8,
            "feed_start": 159.8,          # remapped to reveal by sidecar
            "actual_feed_start": 169.5,
            "feed_end": 196.3,
            "explore_start": 199.0,
            "explore_end": 228.6,
        }
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 233.5, 1.5)],
            markers=markers, voiceovers=self.voiceovers, capture_type="type1",
            variant="full")
        # Composed from selected beats, not the full 233s recording.
        starts = [s.start for s in spec.segments]
        self.assertEqual(starts, sorted(starts))
        self.assertTrue(any(0.0 <= s.start < 2.0 for s in spec.segments))  # hook
        self.assertTrue(any(abs(s.start - 15.9) < 0.05 for s in spec.segments))  # mood
        self.assertTrue(any(s.start <= 51.0 <= s.end for s in spec.segments))  # like 1
        self.assertTrue(any(s.start <= 159.8 <= s.end for s in spec.segments))  # reveal
        self.assertTrue(any(s.start <= 169.5 <= s.end for s in spec.segments))  # feed
        total = sum(s.end - s.start for s in spec.segments)
        self.assertGreaterEqual(total, 7.0)
        self.assertLessEqual(total, 20.0)
        self.assertIsNotNone(spec.transition_start)
        self.assertIsNotNone(spec.music_path)
        self.assertTrue(os.path.exists(spec.music_path))
        from video.edit.music_selector import load_track_library
        self.assertIn(os.path.basename(spec.music_path), load_track_library())

    def test_type1_react_to_reveal_variant_is_short_and_payoff_early(self):
        markers = {
            "capture_type": "type1",
            "hook_end": 2.0,
            "welcome_end": 17.2,
            "vibe_start": 32.8,
            "vibe_like_1": 51.0,
            "vibe_like_2": 60.0,
            "vibe_end": 65.0,
            "recommended_reveal": 159.8,
            "recommended_hold_end": 162.8,
            "feed_start": 159.8,
            "actual_feed_start": 169.5,
            "feed_end": 196.3,
            "explore_start": 199.0,
            "explore_end": 228.6,
        }
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 233.5, 1.5)],
            markers=markers, voiceovers=self.voiceovers, capture_type="type1",
            variant="react_to_reveal")
        starts = [s.start for s in spec.segments]
        self.assertEqual(starts, sorted(starts))
        self.assertEqual(spec.edit_variant, "react_to_reveal")
        # Hook stays, welcome/explore and the onboarding preview are dropped:
        # 2 like taps + actual feed scrolling are the payoff.
        self.assertTrue(any(s.start == 0.0 for s in spec.segments))
        self.assertFalse(any(abs(s.start - 15.9) < 0.05 for s in spec.segments))
        self.assertFalse(any(abs(s.start - 199.0) < 0.05 for s in spec.segments))
        self.assertEqual(sum(1 for s in spec.segments if s.start <= 51.0 <= s.end), 1)
        self.assertEqual(sum(1 for s in spec.segments if s.start <= 60.0 <= s.end), 1)
        self.assertFalse(any(s.start <= 159.8 <= s.end for s in spec.segments))
        self.assertTrue(any(s.start <= 169.5 <= s.end for s in spec.segments))
        total = sum((s.end - s.start) / s.speed for s in spec.segments)
        self.assertGreaterEqual(total, 7.0)
        self.assertLessEqual(total, 13.0)
        self.assertIsNotNone(spec.transition_start)
        self.assertLessEqual(spec.transition_start, 4.5)
        overlay_texts = [o.text for o in spec.overlays]
        self.assertIn("Tired of scrolling past anime that never hits?", overlay_texts)
        self.assertNotIn("Your picks, in two taps.", overlay_texts)
        self.assertIn("Your feed, built from your picks.", overlay_texts)

    def test_type3_compact_uses_explore_only_payoff(self):
        markers = {
            "capture_type": "type3", "hook_end": 2.0, "vibe_like_1": 51.0,
            "vibe_like_2": 60.0, "recommended_reveal": 159.8,
            "feed_start": 159.8, "actual_feed_start": 169.5, "feed_end": 196.3,
            "explore_start": 199.0, "explore_scroll_1": 201.5,
            "explore_card_2": 203.5, "explore_end": 209.3,
        }
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 233.5, 1.5)],
            markers=markers, voiceovers=None, capture_type="type3",
            variant="react_to_reveal")
        segs = spec.segments
        # Preview and poster feed are dropped; the Explore trailer feed is the
        # payoff, joined from settled non-black windows around the scroll.
        self.assertFalse(any(s.start <= 159.8 <= s.end for s in segs))
        self.assertFalse(any(s.start <= 169.5 <= s.end for s in segs))
        self.assertEqual([(s.start, s.end) for s in segs], [
            (0.0, 1.5), (50.45, 51.35), (59.45, 60.35),
            (199.0, 201.65), (203.5, 209.3),
        ])
        total = sum((s.end - s.start) / s.speed for s in segs)
        self.assertGreaterEqual(total, 7.0)
        self.assertLessEqual(total, 13.0)
        self.assertFalse(any(c.duck_music for c in spec.audio_cues))
        texts = [o.text for o in spec.overlays]
        self.assertIn("Your trailer feed, built from your picks.", texts)
        self.assertNotIn("Your feed, built from your picks.", texts)

    def test_type3_without_explore_markers_falls_back_to_feed(self):
        markers = {
            "capture_type": "type3", "hook_end": 2.0, "vibe_like_1": 51.0,
            "vibe_like_2": 60.0, "recommended_reveal": 159.8,
            "feed_start": 159.8, "actual_feed_start": 169.5, "feed_end": 196.3,
        }
        spec = build_edit_spec(
            "anime_feed", [Segment(0.0, 233.5, 1.5)],
            markers=markers, voiceovers=None, capture_type="type3",
            variant="react_to_reveal")
        self.assertTrue(any(s.start <= 169.5 <= s.end for s in spec.segments))
        self.assertEqual([o.text for o in spec.overlays if "feed" in o.text],
                         ["Your feed, built from your picks."])

    def test_web_slug_style_alias_resolves_anime_feed(self):
        from video.edit.niche_styler import get_style, resolve_style_slug

        self.assertEqual(resolve_style_slug("anime_feed"), "shonen_action")
        preset, music_path, _hook = get_style("anime_feed")
        self.assertEqual(preset, "vibrant")
        self.assertTrue(music_path and music_path.endswith("anime.mp3"))

    def test_caption_niche_context_falls_back_to_web_lookbook(self):
        from shared.publish.caption_generator import SLUG_TO_STYLE, _niche_context

        genre_prompt, anchors = _niche_context("anime_feed", None)
        self.assertEqual(genre_prompt, "Anime")
        self.assertIn("Demon Slayer", anchors)
        self.assertEqual(SLUG_TO_STYLE.get("anime_feed"), "anime_action")


class _VibeLocator:
    def __init__(self, page, kind, name=None):
        self.page = page
        self.kind = kind
        self.name = name

    @property
    def first(self):
        return self

    def nth(self, n):
        return self

    def count(self):
        if self.kind == "img":
            return 1 if self.page.deck_active else 0
        if self.kind == "span":
            return 0
        return 1

    def is_visible(self):
        return bool(self.page.deck_active and self.kind == "role"
                    and self.name in ("Not for me", "Skip", "Love it"))

    def get_attribute(self, attr):
        if self.kind == "img" and attr == "alt":
            return self.page.current_title if self.page.deck_active else ""
        return None

    def inner_text(self, timeout=None):
        return self.page.current_title

    def click(self, timeout=None):
        if self.kind != "role" or not self.page.deck_active:
            raise RuntimeError("not clickable")
        self.page.actions.append(self.name)
        self.page.deck_active = False  # deck transitions to calibration after decision
        self.page.url = "https://example.test/onboarding/taste-calibration"


class _VibePage:
    def __init__(self, titles):
        self.titles = list(titles)
        self.idx = 0
        self.deck_active = True
        self.url = "https://example.test/onboarding/vibe-check"
        self.actions = []

    @property
    def current_title(self):
        return self.titles[min(self.idx, len(self.titles) - 1)]

    def set_default_timeout(self, ms):
        pass

    def on(self, event, cb):
        pass

    def get_by_role(self, role, name=None, exact=False):
        return _VibeLocator(self, "role", name=name)

    def locator(self, selector):
        if selector == "img[alt]":
            return _VibeLocator(self, "img")
        if selector == "span.rounded-full":
            return _VibeLocator(self, "span")
        return _VibeLocator(self, "other")


class _VibeWeb:
    def __init__(self, page):
        self.page = page

    def exists_text(self, text, timeout=1000):
        if text == "Vibe Check":
            return True
        return False

    def wait(self, seconds):
        pass

    def click_text(self, text, exact=False, timeout=1000):
        pass

    def click_button(self, name, **kwargs):
        pass


class VibeDeckCaptureLoopTest(unittest.TestCase):
    def test_deck_end_breaks_without_timeout_retries_and_marks_likes(self):
        from video.choreography.web_base import WebChoreography

        page = _VibePage(["Demon Slayer"])
        web = _VibeWeb(page)
        c = WebChoreography()
        c.VIBE_LIKE_KEYWORDS = ["Demon Slayer"]
        c._recording_start = time.time()
        c._step_vibe_check(web)
        self.assertEqual(page.actions, ["Love it"])
        self.assertIn("vibe_like_1", c.capture_markers)
        self.assertIn("vibe_deck_complete", c.capture_markers)
        self.assertIn("vibe_decisions", c.capture_markers)
        self.assertIn("Demon Slayer:like", c.capture_markers["vibe_decisions"])


class WebLookbookCatalogTest(unittest.TestCase):
    def test_web_lookbook_has_99_unique_niches(self):
        import yaml
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "video", "lookbook.web.yaml"), "r") as fh:
            niches = yaml.safe_load(fh)["niches"]
        self.assertEqual(len(niches), 99)
        self.assertEqual([n["id"] for n in niches], list(range(1, 100)))
        self.assertEqual(len({n["slug"] for n in niches}), 99)
        valid_ratings = {"Kids", "Family", "Teen", "Mature", "All"}
        for n in niches:
            self.assertTrue(n["genre_prompt"], n["slug"])
            self.assertTrue(n["streaming_services"], n["slug"])
            self.assertIn(n["content_rating"], valid_ratings, n["slug"])
            self.assertTrue(1 <= len(n["moods"]) <= 3, n["slug"])
            self.assertGreaterEqual(len(n["vibe_like_keywords"]), 3, n["slug"])
            self.assertTrue(n["preferred_genre_ids"], n["slug"])
            self.assertTrue(n["search_terms"], n["slug"])
            for term in n["search_terms"]:
                self.assertIn(term.get("action", "like"), {"like", "save", "track"}, n["slug"])
        from video.choreography.web_lookbook_loader import all_web_choreographies
        allc = all_web_choreographies()
        self.assertEqual(len(allc), 99)
        self.assertEqual(len({c.name for c in allc}), 99)

    def test_shonen_and_romance_anime_niches_load_route_and_style(self):
        from video.choreography.web_lookbook_loader import get_web_choreography
        from video.edit.niche_styler import get_style
        from shared.publish.caption_generator import SLUG_TO_STYLE, _niche_context

        shonen = get_web_choreography("shonen_action_web")
        romance = get_web_choreography("anime_romance_feed")
        self.assertEqual(shonen.genre_prompt, "Shonen Action Anime")
        self.assertEqual(romance.genre_prompt, "Romance Anime")
        self.assertIn(10749, romance.PREFERRED_GENRE_IDS)
        self.assertIn("cozy", romance.MOODS)
        self.assertTrue(romance.SEED_SEARCH_LIKES)
        self.assertTrue(shonen.SEED_SEARCH_LIKES)
        self.assertEqual(romance.SEARCH_TERMS[0]["query"], "Your Name")
        for slug, chor in (("shonen_action", shonen), ("anime_romance_feed", romance)):
            preset, music_path, _hook = get_style(slug)
            self.assertTrue(preset)
            self.assertTrue(music_path and os.path.exists(music_path), slug)
            self.assertIn(slug, SLUG_TO_STYLE)
            prompt, anchors = _niche_context(slug, chor.genre_prompt)
            self.assertEqual(prompt, chor.genre_prompt)
            self.assertTrue(anchors)


class WebChoreographyTypeTest(unittest.TestCase):
    def test_default_capture_type_is_type1(self):
        self.assertEqual(WebChoreography.CAPTURE_TYPE, "reaction_reveal")

    def test_execute_accepts_capture_type_override(self):
        sig = inspect.signature(WebChoreography.execute)
        self.assertIn("capture_type", sig.parameters)

    def test_niche_virtual_genres_for_targeted_categories(self):
        from video.choreography.web_lookbook_loader import get_web_choreography

        def virt(slug):
            return get_web_choreography(slug)._niche_virtual_genres()

        self.assertEqual(virt("anime_feed"), [9001])
        self.assertEqual(virt("anime_romance_feed"), [9001])
        self.assertEqual(virt("kdrama_melodrama"), [9002])
        self.assertEqual(virt("kdrama_romance_feed"), [9002])
        self.assertEqual(virt("cdrama_wuxia_feed"), [9003])
        self.assertEqual(virt("jdrama_slice_feed"), [9004])
        self.assertEqual(virt("bollywood_masala_feed"), [9005])
        self.assertEqual(virt("telenovela_drama_feed"), [9008])
        self.assertEqual(virt("horror_feed"), [])

    def test_provider_name_normalization_for_exact_tile_clicks(self):
        norm = WebChoreography._norm_provider_name
        self.assertEqual(norm("Rakuten Viki"), "rakuten viki")
        self.assertEqual(norm("Viki"), "rakuten viki")
        self.assertEqual(norm("Paramount Plus"), "paramount plus")
        self.assertEqual(norm("Paramount+"), "paramount plus")
        self.assertEqual(norm("HBO Max"), "hbo max")
        self.assertEqual(norm("Max"), "hbo max")
        self.assertEqual(norm("  BritBox "), "britbox")
        self.assertEqual(norm("Disney+"), "disney plus")

    def test_seed_search_likes_is_opt_in(self):
        # Default is off (variety goal); anime_feed explicitly enables it in
        # lookbook.web.yaml to make the narrow anime feed deterministic.
        from video.choreography.web_anime_feed import WebAnimeFeedChoreography

        self.assertTrue(WebAnimeFeedChoreography.SEED_SEARCH_LIKES)
        self.assertFalse(WebChoreography.SEED_SEARCH_LIKES)
        self.assertTrue(hasattr(WebChoreography, "_delete_account_via_api"))

    def test_hero_and_seed_titles_split(self):
        choreo = WebChoreography()
        choreo.VIBE_LIKE_KEYWORDS = [f"Title {i}" for i in range(10)]
        hero, seeds = choreo._hero_and_seed_titles()
        self.assertEqual(hero, "Title 0")
        self.assertNotIn(hero, seeds)
        self.assertEqual(seeds, [f"Title {i}" for i in range(1, 8)])


class VibeSelectionPolicyTest(unittest.TestCase):
    """Mirror the deck engine's signal semantics (web + mobile VibeDeckEngine):
    like reinforces, skip is neutral, not-for-me soft-avoids genres."""

    def _choreo(self):
        choreo = WebChoreography()
        choreo.PREFERRED_GENRE_IDS = [16, 28, 12]   # Animation, Action, Adventure
        choreo.AVOID_GENRE_IDS = [10751]            # Family
        choreo.VIBE_LIKE_KEYWORDS = ["Demon Slayer"]
        choreo.VIBE_AVOID_KEYWORDS = ["Peppa"]
        return choreo

    def test_preferred_genre_is_liked(self):
        self.assertEqual(self._choreo()._vibe_decision("Some Show", [16]), "like")

    def test_preferred_genre_beats_avoid_genre(self):
        # Mixed card: never soft-avoid a genre we like.
        self.assertEqual(self._choreo()._vibe_decision("Mixed", [10751, 16]), "like")

    def test_liked_genre_reinforces_future_cards(self):
        self.assertEqual(
            self._choreo()._vibe_decision("Another", [18], liked_genres={18}), "like")

    def test_avoid_genre_is_rejected(self):
        self.assertEqual(self._choreo()._vibe_decision("Family Movie", [10751]), "dislike")

    def test_avoid_keyword_is_rejected(self):
        self.assertEqual(self._choreo()._vibe_decision("Peppa Pig", []), "dislike")

    def test_like_keyword_is_liked(self):
        self.assertEqual(self._choreo()._vibe_decision("Demon Slayer", []), "like")

    def test_off_niche_is_neutral_skip(self):
        # Neutral consumes the card without polluting taste weights.
        self.assertEqual(self._choreo()._vibe_decision("Random Drama", [18]), "skip")

    def test_action_labels_match_current_ui(self):
        self.assertEqual(WebChoreography.VIBE_ACTION_LABELS,
                         {"like": "Love it", "skip": "Skip", "dislike": "Not for me"})


class SearchTrainingIntentTest(unittest.TestCase):
    """Training must write a real taste signal: Track title only opens a
    sheet, so like/save intents must target Like/Save first."""

    def test_like_intent_prefers_like(self):
        self.assertEqual(WebChoreography._detail_actions("like")[0], ("Like", True))

    def test_save_intent_prefers_save(self):
        self.assertEqual(WebChoreography._detail_actions("save")[0], ("Save", False))

    def test_type5_default_is_track_payoff(self):
        self.assertEqual(WebChoreography._detail_actions(None)[0], ("Track title", False))

    def test_unknown_intent_falls_back_to_like(self):
        self.assertEqual(WebChoreography._detail_actions("bogus")[0], ("Like", True))

    def test_terms_use_prefixed_markers_and_actions(self):
        choreo = WebChoreography()
        choreo.SEARCH_TERMS = [
            {"query": "A", "action": "like"},
            {"query": "B", "action": "save"},
            {"query": "C", "action": "like"},  # only the first two run
        ]
        calls = []
        choreo._record_search_save_segment = (
            lambda web, query=None, action=None, marker_prefix="":
            calls.append((query, action, marker_prefix)))
        choreo._tune_feed_via_search(web=None)
        self.assertEqual(calls, [("A", "like", "seed1_"), ("B", "save", "seed2_")])


class _FakeLocator:
    def __init__(self, page, kind, name=None):
        self.page = page
        self.kind = kind
        self.name = name

    @property
    def first(self):
        return self

    def count(self):
        if self.kind == "role":
            if self.name == "Like":
                return 0 if self.page.liked else 1
            if self.name == "Unlike":
                return 1 if self.page.liked else 0
            return 0
        return 1

    def fill(self, value):
        self.page.calls.append(("fill", value))

    def click(self, timeout=None):
        self.page.calls.append(("click", self.name or self.kind))
        if self.kind == "role" and self.name == "Like":
            self.page.liked = True


class _FakeLikePage:
    def __init__(self):
        self.liked = False
        self.calls = []

    def get_by_placeholder(self, *a, **k):
        return _FakeLocator(self, "input")

    def get_by_role(self, role, name=None, exact=False):
        return _FakeLocator(self, "role", name=name)

    def locator(self, selector):
        return _FakeLocator(self, "selector")


class _FakeWeb:
    def __init__(self, page):
        self.page = page

    def goto(self, path):
        self.page.calls.append(("goto", path))

    def wait(self, seconds):
        pass

    def press(self, key):
        self.page.calls.append(("press", key))


class SearchLikeVerificationTest(unittest.TestCase):
    def test_like_registers_and_markers_are_prefixed(self):
        page = _FakeLikePage()
        choreo = WebChoreography()
        choreo._recording_start = time.time()

        with self.assertLogs("video.choreography.web_base", level="INFO") as logs:
            choreo._record_search_save_segment(
                _FakeWeb(page), "Demon Slayer", action="like", marker_prefix="seed1_")

        self.assertTrue(page.liked)
        self.assertIn(("click", "Like"), page.calls)
        self.assertIn("like registered", " ".join(logs.output))
        for key in ("seed1_search_start", "seed1_detail_open", "seed1_saved_end"):
            self.assertIn(key, choreo.capture_markers)
        # The searched title is recorded for the per-post edit script.
        self.assertEqual(choreo.capture_markers["search_query"], "Demon Slayer")
        self.assertEqual(choreo.capture_markers["hero_title"], "Demon Slayer")

    def test_unconfirmed_like_logs_warning(self):
        class _DeadClickLocator(_FakeLocator):
            def click(self, timeout=None):
                # Click lands but the like never persists (no state flip).
                self.page.calls.append(("click", self.name or self.kind))

        class NoLikePage(_FakeLikePage):
            def get_by_role(self, role, name=None, exact=False):
                return _DeadClickLocator(self, "role", name=name)

        page = NoLikePage()
        choreo = WebChoreography()
        choreo._recording_start = time.time()
        with self.assertLogs("video.choreography.web_base", level="INFO") as logs:
            choreo._record_search_save_segment(
                _FakeWeb(page), "Mystery Title", action="like")
        self.assertIn("NOT confirmed", " ".join(logs.output))

    def test_reveal_watch_providers_scrolls_and_records_names(self):
        class _ProvAnchor:
            def __init__(self, title): self._title = title
            def get_attribute(self, name):
                return self._title if name == "title" else None

        class _ProvCard:
            def locator(self, selector):
                return self
            def all(self):
                return [_ProvAnchor("Netflix"), _ProvAnchor("Crunchyroll")]

        class _ProvLocator:
            def __init__(self): self.scrolled = False
            @property
            def first(self): return self
            def count(self): return 1
            def evaluate(self, script): self.scrolled = True
            def locator(self, selector): return _ProvCard()

        class _ProvPage:
            def __init__(self): self.loc = _ProvLocator(); self.looked = []
            def get_by_text(self, text, exact=True):
                self.looked.append(text)
                return self.loc

        page = _ProvPage()
        web = _FakeWeb(page)
        choreo = WebChoreography()
        choreo._recording_start = time.time()
        names = choreo._reveal_watch_providers(web)
        self.assertEqual(names, ["Netflix", "Crunchyroll"])
        self.assertTrue(page.loc.scrolled)
        self.assertEqual(choreo.capture_markers["stream_providers"],
                         "Netflix, Crunchyroll")
        self.assertTrue(choreo.capture_markers["providers_available"])
        self.assertIn("providers_shown", choreo.capture_markers)

    def test_reveal_watch_providers_skips_when_card_absent(self):
        class _NoProviders:
            def get_by_text(self, *a, **k):
                class _Z:
                    def count(self): return 0
                return _Z()
        choreo = WebChoreography()
        choreo._recording_start = time.time()
        self.assertEqual(choreo._reveal_watch_providers(_FakeWeb(_NoProviders())), [])
        self.assertFalse(choreo.capture_markers["providers_available"])

    def test_add_watchlist_item_via_api(self):
        import json as _json
        from unittest import mock

        choreo = WebChoreography()
        choreo._api_login = lambda base, u, p: "tok123"
        choreo._tmdb_search_first = lambda title: {
            "tmdbId": 939243, "mediaType": "movie", "title": "Demon Slayer",
            "posterPath": "/p.jpg", "backdropPath": "/b.jpg",
            "overview": "o", "releaseYear": 2019,
        }
        calls = []

        class FakeResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"id": 55}'

        def fake_urlopen(req, timeout=None):
            calls.append(req)
            return FakeResp()

        with mock.patch("video.choreography.web_base.urllib.request.urlopen", fake_urlopen):
            ok = choreo._add_watchlist_item_via_api("user1", "pw", 42, "Demon Slayer")
        self.assertTrue(ok)
        self.assertTrue(calls[0].full_url.endswith("/api/watchlists/42/items"))
        self.assertEqual(calls[0].headers.get("Authorization"), "Bearer tok123")
        body = _json.loads(calls[0].data.decode())
        self.assertEqual(body["tmdbId"], 939243)
        self.assertEqual(body["position"], 1)  # hero lands first on refresh reveal

    def test_preset_consent_writes_bw_consent(self):
        calls = []

        class FakePage:
            def evaluate(self, script):
                calls.append(script)

        class FakeWeb:
            page = FakePage()

        WebChoreography()._preset_consent(FakeWeb())
        self.assertTrue(calls)
        script = calls[0]
        self.assertIn("bw-consent", script)
        self.assertIn("adConsent: true", script)
        self.assertIn("analyticsConsent: false", script)
        self.assertIn("bw-mobile-app-banner-dismissed", script)
        self.assertIn("bw-guest-banner-dismissed", script)
        self.assertIn("bw-guest-resume-banner-dismissed", script)

    def test_vibe_decision_genre_aware(self):
        choreo = WebChoreography()
        choreo.VIBE_LIKE_KEYWORDS = ["Conjuring"]
        choreo.VIBE_AVOID_KEYWORDS = ["Peppa"]
        choreo.PREFERRED_GENRE_IDS = [27, 53]
        choreo.AVOID_GENRE_IDS = [10751]
        self.assertEqual(choreo._vibe_decision("Some Movie", [27]), "like")
        self.assertEqual(choreo._vibe_decision("Some Movie", [10751]), "dislike")
        self.assertEqual(choreo._vibe_decision("Conjuring Tale", [10751]), "like")
        self.assertEqual(choreo._vibe_decision("Plain Title", [18]), "skip")

    def test_web_lookbook_loader_niches(self):
        from video.choreography.web_lookbook_loader import get_web_choreography

        horror = get_web_choreography("horror_feed_web")  # _web suffix normalized
        self.assertEqual(horror.genre_prompt, "Horror")
        self.assertIn("Netflix", horror.STREAMING_SERVICES)
        self.assertIn(10751, horror.AVOID_GENRE_IDS)
        anime = get_web_choreography("anime_feed")
        self.assertTrue(anime.SEED_SEARCH_LIKES)  # explicit for narrow anime feed
        self.assertIn("Crunchyroll", anime.ADDITIONAL_SUBSCRIPTIONS)

    def test_vibe_decision_keywords(self):
        choreo = WebChoreography()
        choreo.VIBE_LIKE_KEYWORDS = ["Demon Slayer", "Attack on Titan"]
        choreo.VIBE_AVOID_KEYWORDS = ["Peppa"]
        self.assertEqual(choreo._vibe_decision("Demon Slayer: Mugen Train"), "like")
        self.assertEqual(choreo._vibe_decision("Peppa Pig"), "dislike")
        # Avoid title carrying a liked genre stays neutral (never soft-avoids it).
        self.assertEqual(choreo._vibe_decision("Peppa Pig", [16],
                                               liked_genres={16}), "skip")


if __name__ == "__main__":
    unittest.main()
