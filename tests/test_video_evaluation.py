"""
test_video_evaluation.py — per-type evaluation of processed videos, persisted
reports, aggregate feedback, and watcher integration. Offline: fake probes,
edit specs, and patched watcher stages; no ffmpeg/network.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from video.edit.edit_spec import AudioCue, EditSpec, EndCard, Segment, TextOverlay
from video.evaluate import (
    aggregate_reports,
    evaluate_video,
    format_aggregate_text,
    format_report_text,
    load_evaluation_reports,
    main as eval_main,
    save_evaluation_report,
)


def _probe(duration=12.0, width=1080, height=1920, fps=30.0, audio=True, ok=True):
    return {
        "ok": ok, "width": width, "height": height, "fps": fps,
        "duration": duration, "has_audio": audio, "size_bytes": 500000,
    }


def _music(tmp_dir, name="music.mp3"):
    path = os.path.join(tmp_dir, name)
    with open(path, "wb") as fh:
        fh.write(b"fake-mp3")
    return path


def _good_web_markers(capture_type="type1", extra=None):
    m = {
        "capture_type": capture_type,
        "capture_backend": "web",
        "tap_indicator": True,
        "banner_suppression": True,
        "account_deleted": "deleted",
        "welcome_moods": "asia",
        "welcome_mood_labels": "Anime & Asian drama",
        "welcome_mood_genres": "9001,9002,9003,9004,9015",
        "welcome_start": 5.0,
        "welcome_end": 7.0,
        "vibe_decisions": "Demon Slayer:like",
        "vibe_liked_genres": "16",
        "vibe_empty": False,
        "recommended_start": 40.0,
        "recommended_reveal": 42.0,
        "feed_start": 42.0,
        "feed_titles": "Demon Slayer [16,10765] | Naruto [16,28]",
        "hook_end": 2.0,
    }
    if capture_type in ("type3", "silent_reveal"):
        m["explore_start"] = 6.5
        m["explore_end"] = 12.0
    else:
        m["explore_start"] = 30.0
        m["explore_end"] = 40.0
    if extra:
        m.update(extra)
    return m


def _good_spec(tmp_dir, *, silent=False, reveal=6.0, sources=None):
    music = _music(tmp_dir)
    cues = [AudioCue(path=music, start=1.0, volume=0.5)]
    if not silent:
        cues.append(AudioCue(path=_music(tmp_dir, "vo.wav"), start=2.0,
                             volume=1.0, duck_music=True, duration=1.0))
    segs = sources or [Segment(0.0, 12.0, 1.0, source=0)]
    payoff_caption = ("Your trailer feed, built from your picks."
                      if silent else "Your feed, built from your picks.")
    return EditSpec(
        segments=segs,
        overlays=[
            TextOverlay("Tired of scrolling?", start=0.1, duration=2.0),
            TextOverlay("Your picks, in two taps.", start=3.5, duration=2.0),
            TextOverlay(payoff_caption, start=6.0, duration=1.5),
            TextOverlay("Found it. Saved it.", start=3.0, duration=1.5),
        ],
        music_path=music,
        audio_cues=cues,
        transition_start=reveal,
        end_card=EndCard(start=9.0, duration=3.0),
        edit_variant="react_to_reveal",
    )


class TypeEvaluationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_eval_")

    def test_type1_passes_full_expectations(self):
        report = evaluate_video(
            slug="anime_feed", capture_type="type1",
            processed_path=os.path.join(self.tmp, "anime_feed_out.mp4"),
            markers=_good_web_markers(),
            edit_spec=_good_spec(self.tmp),
            voiceovers={"intro": "a.wav", "end": "b.wav"},
            probe_fn=lambda p: _probe(12.0),
        )
        self.assertTrue(report["passed"], report["checks"])
        self.assertEqual(report["capture_backend"], "web")
        self.assertEqual(report["recommendations"], [])
        self.assertGreaterEqual(report["score"], 95)
        failed = [c["id"] for c in report["checks"] if not c["passed"]]
        self.assertEqual(failed, [])

    def test_type1_failure_generates_actionable_recommendations(self):
        markers = _good_web_markers()
        markers.pop("recommended_reveal")
        markers.pop("recommended_start")
        markers["vibe_decisions"] = ""
        markers["feed_titles"] = "Family Cartoon [10751] | Kids Show [10762]"
        report = evaluate_video(
            slug="anime_feed", capture_type="type1",
            processed_path=os.path.join(self.tmp, "bad.mp4"),
            markers=markers,
            edit_spec=_good_spec(self.tmp, reveal=None),
            voiceovers={},
            probe_fn=lambda p: _probe(26.0),
        )
        self.assertFalse(report["passed"])
        codes = {r["code"] for r in report["recommendations"]}
        for expected in ("onboarding_payoff_missing", "vibe_missing",
                         "feed_match_low", "duration_out_of_range"):
            self.assertIn(expected, codes)
        feed_rec = next(r for r in report["recommendations"] if r["code"] == "feed_match_low")
        self.assertIn("vibe_like_keywords", feed_rec["fields"])
        self.assertEqual(feed_rec["area"], "config")
        self.assertIn("ERROR", format_report_text(report))

    def test_type2_requires_artifact_slideshow_and_cards(self):
        markers = _good_web_markers("type2", extra={
            "story_card_count": 4, "story_card_dir": "/tmp/cards/anime_feed",
        })
        report = evaluate_video(
            slug="anime_feed", capture_type="type2",
            processed_path=os.path.join(self.tmp, "anime_feed_slideshow.mp4"),
            markers=markers, type2_slideshow=True,
            probe_fn=lambda p: _probe(8.0),
        )
        self.assertTrue(report["passed"], report["checks"])
        # Fallback to raw sheet recording without exports fails hard.
        bad_markers = _good_web_markers("type2")
        bad = evaluate_video(
            slug="anime_feed", capture_type="type2",
            processed_path=os.path.join(self.tmp, "anime_feed.mp4"),
            markers=bad_markers, type2_slideshow=False,
            probe_fn=lambda p: _probe(8.0),
        )
        self.assertFalse(bad["passed"])
        codes = {r["code"] for r in bad["recommendations"]}
        self.assertIn("story_card_sheet_fallback", codes)
        self.assertIn("story_cards_missing", codes)

    def test_type3_must_be_silent_with_music(self):
        markers = _good_web_markers("type3")
        report = evaluate_video(
            slug="anime_feed", capture_type="type3",
            processed_path=os.path.join(self.tmp, "silent.mp4"),
            markers=markers, edit_spec=_good_spec(self.tmp, silent=True),
            voiceovers={}, probe_fn=lambda p: _probe(11.0),
        )
        self.assertTrue(report["passed"], report["checks"])
        bad = evaluate_video(
            slug="anime_feed", capture_type="type3",
            processed_path=os.path.join(self.tmp, "voiced.mp4"),
            markers=markers, edit_spec=_good_spec(self.tmp, silent=False),
            voiceovers={"intro": "x.wav"}, probe_fn=lambda p: _probe(11.0),
        )
        self.assertFalse(bad["passed"])
        codes = {r["code"] for r in bad["recommendations"]}
        self.assertIn("silent_voiceover_present", codes)

    def test_type4_requires_dual_format_b(self):
        primary = _good_web_markers("type4", extra={
            "watchlist_start": 10.0, "list_refresh_shown": 12.0,
            "detail_open": 13.0, "watchlist_end": 14.0,
            "seeded_watchlist_id": 36, "hero_title": "Demon Slayer",
        })
        updater = {
            "capture_type": "type4", "search_start": 8.0,
            "detail_open": 9.0, "saved_end": 10.0,
            "seeded_watchlist_id": 36, "hero_title": "Demon Slayer",
        }
        spec = _good_spec(self.tmp, reveal=None, sources=[
            Segment(10.0, 12.0, 1.0, source=0),
            Segment(8.0, 10.0, 1.0, source=1),
            Segment(12.0, 14.0, 1.0, source=0),
        ])
        # Type 4 skips reveal_transition/end_card checks; add a transition anyway.
        spec.transition_start = 1.0
        report = evaluate_video(
            slug="anime_feed", capture_type="type4",
            processed_path=os.path.join(self.tmp, "format_b.mp4"),
            markers=primary, updater_markers=updater, edit_spec=spec,
            dual_type4=True, probe_fn=lambda p: _probe(14.0),
        )
        self.assertTrue(report["passed"], report["checks"])
        bad = evaluate_video(
            slug="anime_feed", capture_type="type4",
            processed_path=os.path.join(self.tmp, "solo.mp4"),
            markers={k: v for k, v in primary.items()
                     if k not in ("watchlist_start", "list_refresh_shown")},
            updater_markers=None, edit_spec=None, dual_type4=False,
            probe_fn=lambda p: _probe(14.0),
        )
        self.assertFalse(bad["passed"])
        codes = {r["code"] for r in bad["recommendations"]}
        self.assertIn("shared_watchlist_sidecar_missing", codes)
        self.assertIn("shared_watchlist_markers_missing", codes)

    def test_type5_requires_search_window_and_successful_like(self):
        markers = _good_web_markers("type5", extra={
            "search_start": 10.0, "detail_open": 12.0, "saved_end": 14.0,
            "like_failed": False,
        })
        spec = _good_spec(self.tmp, reveal=1.0, sources=[
            Segment(0.0, 2.0, 1.0, source=0), Segment(9.5, 15.5, 1.0)])
        report = evaluate_video(
            slug="anime_feed", capture_type="type5",
            processed_path=os.path.join(self.tmp, "type5.mp4"),
            markers=markers, edit_spec=spec,
            probe_fn=lambda p: _probe(10.0),
        )
        self.assertTrue(report["passed"], report["checks"])
        bad_markers = dict(markers, like_failed=True)
        bad = evaluate_video(
            slug="anime_feed", capture_type="type5",
            processed_path=os.path.join(self.tmp, "type5_bad.mp4"),
            markers=bad_markers,
            edit_spec=_good_spec(self.tmp, reveal=1.0,
                                 sources=[Segment(0.0, 40.0, 1.0)]),
            probe_fn=lambda p: _probe(10.0),
        )
        self.assertFalse(bad["passed"])
        codes = {r["code"] for r in bad["recommendations"]}
        self.assertIn("search_save_like_failed", codes)
        self.assertIn("search_save_not_clipped", codes)

    def test_technical_failure_does_not_crash(self):
        report = evaluate_video(
            slug="anime_feed", capture_type="type2",
            processed_path="/missing/file.mp4",
            markers=_good_web_markers("type2"),
            probe_fn=lambda p: (_ for _ in ()).throw(FileNotFoundError("nope")),
        )
        self.assertFalse(report["passed"])
        self.assertTrue(any(c["id"] == "video_exists" and not c["passed"]
                            for c in report["checks"]))


class AggregateFeedbackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_eval_agg_")

    def test_save_load_aggregate_and_cli_report(self):
        good = evaluate_video(
            slug="anime_feed", capture_type="type1",
            processed_path=os.path.join(self.tmp, "good.mp4"),
            markers=_good_web_markers(),
            edit_spec=_good_spec(self.tmp),
            voiceovers={"intro": "a", "end": "b"},
            probe_fn=lambda p: _probe(12.0),
        )
        bad_markers = _good_web_markers()
        bad_markers["feed_titles"] = "Family Cartoon [10751] | Kids Show [10762]"
        bad_markers["vibe_decisions"] = ""
        bad = evaluate_video(
            slug="horror_feed", capture_type="type1",
            processed_path=os.path.join(self.tmp, "bad.mp4"),
            markers=bad_markers,
            edit_spec=_good_spec(self.tmp),
            voiceovers={"intro": "a", "end": "b"},
            probe_fn=lambda p: _probe(24.0),
        )
        p1 = save_evaluation_report(good, self.tmp)
        p2 = save_evaluation_report(bad, self.tmp)
        self.assertTrue(os.path.exists(p1) and os.path.exists(p2))

        reports = load_evaluation_reports(self.tmp)
        self.assertEqual(len(reports), 2)
        summary = aggregate_reports(reports, self.tmp)
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["passed"], 1)
        self.assertEqual(summary["failed"], 1)
        self.assertIn("reaction_reveal", summary["by_type"])
        self.assertEqual(summary["by_type"]["reaction_reveal"]["runs"], 2)
        self.assertIn("feed_niche_match", summary["failed_checks"])
        codes = {a["code"] for a in summary["suggested_actions"]}
        self.assertIn("feed_match_low", codes)
        self.assertIn("duration_out_of_range", codes)
        feed_action = next(a for a in summary["suggested_actions"]
                           if a["code"] == "feed_match_low")
        self.assertIn("vibe_like_keywords", feed_action["fields_to_tune"])
        self.assertIn("horror_feed", feed_action["affects_slugs"])
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "summary.json")))
        self.assertIn("Improvement actions", format_aggregate_text(summary))

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = eval_main(["--report", "--eval-dir", self.tmp, "--json"])
        self.assertEqual(rc, 1)  # failures present
        self.assertIn('"suggested_actions"', buf.getvalue())


class WatcherEvaluationIntegrationTest(unittest.TestCase):
    def test_watcher_evaluates_and_queues_report(self):
        from video.edit import watcher

        tmp = tempfile.mkdtemp(prefix="bw_watch_eval_")
        incoming = os.path.join(tmp, "incoming")
        processed = os.path.join(tmp, "processed")
        evals = os.path.join(tmp, "evals")
        queue = os.path.join(tmp, "queue")
        cards = os.path.join(tmp, "cards")
        for d in (incoming, processed, evals, queue, cards):
            os.makedirs(d, exist_ok=True)

        raw = os.path.join(incoming, "anime_feed_20261222_120000.mp4")
        with open(raw, "wb") as fh:
            fh.write(b"raw")
        markers_path = os.path.splitext(raw)[0] + ".markers.json"
        with open(markers_path, "w") as fh:
            json.dump(_good_web_markers(), fh)

        out_video = os.path.join(processed, "anime_feed_20261222_120000_reels.mp4")
        spec = _good_spec(tmp)

        def fake_produce(raw_path, edit_spec, extra_inputs=None, **kwargs):
            with open(out_video, "wb") as fh:
                fh.write(b"rendered")
            return out_video

        with mock.patch.object(watcher, "wait_for_stable", return_value=True), \
             mock.patch.object(watcher, "PROCESSED_DIR", processed), \
             mock.patch.object(watcher, "EVALUATIONS_DIR", evals), \
             mock.patch.object(watcher, "MARKETING_QUEUE_DIR", queue), \
             mock.patch.object(watcher, "MARKETING_STORY_CARDS_DIR", cards), \
             mock.patch.object(watcher, "ENGINE_QUEUE_ONLY", True), \
             mock.patch.object(watcher.video_analyzer, "build_timeline",
                               return_value=[Segment(0.0, 12.0, 1.0)]), \
             mock.patch.object(watcher.niche_styler, "build_edit_spec",
                               return_value=spec), \
             mock.patch.object(watcher.niche_styler, "intro_voiceover_text",
                               return_value="Use BingeWise"), \
             mock.patch.object(watcher.niche_styler, "end_voiceover_text",
                               return_value="Download BingeWise"), \
             mock.patch.object(watcher, "_synthesize_voiceover",
                               return_value=spec.music_path), \
             mock.patch.object(watcher.ffmpeg_processor, "produce",
                               side_effect=fake_produce), \
             mock.patch.object(watcher.r2_uploader, "upload",
                               return_value="https://r2/out.mp4"), \
             mock.patch.object(watcher.caption_generator, "generate",
                               return_value="caption"), \
             mock.patch("video.evaluate.probe_video",
                       return_value=_probe(12.0)):
            watcher.run_pipeline(raw)

        reports = load_evaluation_reports(evals)
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]["slug"], "anime_feed")
        self.assertEqual(reports[0]["capture_type"], "reaction_reveal")
        self.assertIn("passed", reports[0])
        queued = [f for f in os.listdir(queue) if f.endswith(".json")]
        self.assertEqual(len(queued), 1)
        with open(os.path.join(queue, queued[0])) as fh:
            run = json.load(fh)
        self.assertIn("evaluation", run)
        self.assertIn("score", run["evaluation"])
        self.assertIn("failed_checks", run["evaluation"])


if __name__ == "__main__":
    unittest.main()
