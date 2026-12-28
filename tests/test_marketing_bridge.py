"""
test_marketing_bridge.py — Phase 1 engine bridge tests: shared run contract,
on-disk queue, story-card frames, queue publisher, CLI queue commands, and
the watcher ENGINE_QUEUE_ONLY branch (video flow -> draft queue run).

Run:  python3 -m unittest discover -s tests -v
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.bridge import (
    RunQueue,
    build_video_run,
    enqueue_video_run,
    normalize_plan,
    story_card_frames,
)
from shared.models import Watchlist, WatchlistItem
from shared.post_format import PostFormat
from slideshow.runs import create_run
from slideshow.slideshow import download_posters


class ContractTest(unittest.TestCase):
    def test_video_run_shape(self):
        run = build_video_run("shonen_action", "cap here", video_url="https://r2/v.mp4",
                              video_path="/tmp/v.mp4")
        self.assertEqual(run["media_type"], "video")
        self.assertEqual(run["status"], "draft")
        self.assertEqual(run["source_slug"], "shonen_action")
        self.assertEqual(run["video_url"], "https://r2/v.mp4")
        self.assertTrue(run["run_id"].startswith("vid_"))
        self.assertIsNone(run["scheduled_at"])

    def test_slideshow_plan_is_a_run(self):
        wl = Watchlist(name="L", items=[WatchlistItem(rank=1, title="Alien", tmdb_id=1, poster_path="/p.jpg")])
        plan = create_run(wl, PostFormat.COUNTDOWN)
        self.assertEqual(plan["media_type"], "slideshow")
        self.assertTrue(plan["run_id"].startswith("slideshow_"))
        self.assertEqual(plan["status"], "draft")
        self.assertIn("scheduled_at", plan)

    def test_normalize_plan_defaults(self):
        plan = normalize_plan({"caption": "x"})
        self.assertEqual(plan["media_type"], "slideshow")
        self.assertEqual(plan["status"], "draft")
        again = normalize_plan(plan)
        self.assertEqual(again["run_id"], plan["run_id"])


class QueueTest(unittest.TestCase):
    def test_enqueue_list_status_schedule(self):
        with tempfile.TemporaryDirectory() as td:
            q = RunQueue(os.path.join(td, "queue"))
            run = q.enqueue(build_video_run("neon_noir", "cap", video_url="https://r2/v.mp4"))
            self.assertEqual(len(q.list_runs()), 1)
            self.assertEqual(q.load(run["run_id"])["source_slug"], "neon_noir")

            q.schedule(run["run_id"], "2026-12-24T18:00:00Z")
            self.assertEqual(q.load(run["run_id"])["scheduled_at"], "2026-12-24T18:00:00Z")

            q.set_status(run["run_id"], "queued")
            self.assertEqual(q.list_runs(status="draft"), [])
            self.assertEqual(len(q.list_runs(status="queued")), 1)
            self.assertEqual(len(q.list_runs(media_type="video")), 1)
            self.assertEqual(q.list_runs(media_type="slideshow"), [])

            with self.assertRaises(ValueError):
                q.set_status(run["run_id"], "bogus-status")

    def test_enqueue_video_run_helper(self):
        with tempfile.TemporaryDirectory() as td:
            run = enqueue_video_run(td, slug="heist_capers", caption="cap")
            path = os.path.join(td, f"{run['run_id']}.json")
            self.assertTrue(os.path.exists(path))


class StoryCardsTest(unittest.TestCase):
    def _make_cards(self, td):
        for name in ("01_cover.png", "02_alien.png", "03_arrival.jpg", "cta_end.png", "notes.txt"):
            with open(os.path.join(td, name), "wb") as fh:
                fh.write(b"png")

    def test_frames_roles_and_order(self):
        with tempfile.TemporaryDirectory() as td:
            self._make_cards(td)
            frames = story_card_frames(td)
            self.assertEqual([f["role"] for f in frames], ["cover", "body", "body", "cta"])
            self.assertTrue(all(os.path.exists(f["poster_url"]) for f in frames))
            self.assertEqual(frames[1]["title"], "02_alien")

    def test_prefixed_cta_variant_is_detected(self):
        with tempfile.TemporaryDirectory() as td:
            for name in ("01_cover.png", "02_body_01.png", "03_cta.png"):
                with open(os.path.join(td, name), "wb") as fh:
                    fh.write(b"png")
            frames = story_card_frames(td)
            self.assertEqual([f["role"] for f in frames], ["cover", "body", "cta"])
            self.assertEqual(frames[2]["variant"], "cta")

    def test_local_frames_skip_download(self):
        with tempfile.TemporaryDirectory() as td:
            self._make_cards(td)
            frames = story_card_frames(td)

            def _no_fetch(url):  # pragma: no cover - must not be called for local files
                raise AssertionError(f"fetch called for local story card: {url}")

            downloaded = download_posters(frames, os.path.join(td, "out"), fetch=_no_fetch)
            self.assertEqual(len(downloaded), 4)

    def test_missing_dir_and_empty_dir(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                story_card_frames(os.path.join(td, "nope"))
            with self.assertRaises(ValueError):
                story_card_frames(td)


class QueuePublisherTest(unittest.TestCase):
    def test_video_run_with_url_skips_upload(self):
        calls = {}
        with tempfile.TemporaryDirectory() as td:
            q = RunQueue(td)
            run = q.enqueue(build_video_run("spy_espionage", "cap", video_url="https://r2/v.mp4"))
            from engine.publisher import publish_queued_run

            result = publish_queued_run(
                run, queue=q,
                upload=lambda p: calls.__setitem__("upload", p) or "https://r2/other.mp4",
                publish_ig=lambda u, c: calls.__setitem__("ig", (u, c)) or "ig-1",
                publish_tiktok=lambda u, c: "tt-1",
            )
            self.assertNotIn("upload", calls)
            self.assertEqual(calls["ig"], ("https://r2/v.mp4", "cap"))
            self.assertEqual(result["instagram_id"], "ig-1")
            self.assertEqual(q.load(run["run_id"])["status"], "published")

    def test_video_run_uploads_local_path(self):
        calls = {}
        with tempfile.TemporaryDirectory() as td:
            video_path = os.path.join(td, "v.mp4")
            with open(video_path, "wb") as fh:
                fh.write(b"mp4")
            q = RunQueue(os.path.join(td, "q"))
            run = q.enqueue(build_video_run("spy_espionage", "cap", video_path=video_path))
            from engine.publisher import publish_queued_run

            publish_queued_run(
                run, queue=q,
                upload=lambda p: calls.__setitem__("upload", p) or "https://r2/up.mp4",
                publish_ig=lambda u, c: "ig-2",
            )
            self.assertEqual(calls["upload"], video_path)
            self.assertEqual(q.load(run["run_id"])["video_url"], "https://r2/up.mp4")

    def test_failure_marks_run_failed(self):
        with tempfile.TemporaryDirectory() as td:
            q = RunQueue(td)
            run = q.enqueue(build_video_run("spy_espionage", "cap", video_url="https://r2/v.mp4"))
            from engine.publisher import publish_queued_run

            def _boom(u, c):
                raise RuntimeError("IG down")

            with self.assertRaises(RuntimeError):
                publish_queued_run(run, queue=q, publish_ig=_boom)
            saved = q.load(run["run_id"])
            self.assertEqual(saved["status"], "failed")
            self.assertIn("IG down", saved["error"])

    def test_slideshow_run_via_publish_plan(self):
        with tempfile.TemporaryDirectory() as td:
            cards = os.path.join(td, "cards")
            os.makedirs(cards)
            for name in ("01_cover.png", "02_alien.png"):
                with open(os.path.join(cards, name), "wb") as fh:
                    fh.write(b"png")
            from engine import publisher as pub

            plan = {
                "run_id": "slideshow_test", "media_type": "slideshow", "status": "draft",
                "caption": "cap", "platform_size": {"width": 1080, "height": 1920},
                "frames": story_card_frames(cards),
            }
            q = RunQueue(os.path.join(td, "q"))
            q.enqueue(plan)

            def fake_build(frames, paths, out, width, height, seconds_per_frame):
                with open(out, "wb") as fh:
                    fh.write(b"mp4")
                return out

            with mock.patch.object(pub, "build_slideshow", fake_build):
                result = pub.publish_queued_run(
                    plan, queue=q,
                    upload=lambda p: "https://r2/s.mp4",
                    publish_ig=lambda u, c: "ig-3",
                    fetch=lambda url: b"x",
                )
            self.assertEqual(result["instagram_id"], "ig-3")
            self.assertEqual(q.load("slideshow_test")["status"], "published")


class WatcherQueueOnlyTest(unittest.TestCase):
    """video/edit/watcher.py with ENGINE_QUEUE_ONLY: draft video run, no IG publish."""

    def _run_pipeline(self, queue_only: bool, queue_dir: str):
        from video.edit import watcher

        raw = "/tmp/incoming_test/shonen_action_20260726_025432.mp4"
        with tempfile.TemporaryDirectory() as td:
            processed = os.path.join(td, "processed.mp4")
            with open(processed, "wb") as fh:
                fh.write(b"mp4")
            with (
                mock.patch.object(watcher, "ENGINE_QUEUE_ONLY", queue_only),
                mock.patch.object(watcher, "MARKETING_QUEUE_DIR", queue_dir),
                mock.patch.object(watcher, "wait_for_stable", return_value=True),
                mock.patch.object(watcher.video_analyzer, "build_timeline", return_value={}),
                mock.patch.object(watcher, "_synthesize_voiceover", return_value=processed),
                mock.patch.object(watcher.niche_styler, "intro_voiceover_text", return_value="hi"),
                mock.patch.object(watcher.niche_styler, "end_voiceover_text", return_value="bye"),
                mock.patch.object(watcher.niche_styler, "build_edit_spec", return_value={}),
                mock.patch.object(watcher.ffmpeg_processor, "produce", return_value=processed),
                mock.patch.object(watcher.r2_uploader, "upload", return_value="https://r2.example/v.mp4"),
                mock.patch.object(watcher.caption_generator, "generate", return_value="test caption"),
                mock.patch.object(watcher.instagram_publisher, "publish", return_value="ig-9") as ig,
                mock.patch.object(watcher, "_cleanup") as cleanup,
            ):
                watcher.run_pipeline(raw)
                return ig, cleanup

    def test_queue_only_registers_draft_run_and_skips_publish(self):
        with tempfile.TemporaryDirectory() as td:
            queue_dir = os.path.join(td, "queue")
            ig, cleanup = self._run_pipeline(True, queue_dir)
            ig.assert_not_called()
            cleanup.assert_not_called()
            runs = RunQueue(queue_dir).list_runs()
            self.assertEqual(len(runs), 1)
            run = runs[0]
            self.assertEqual(run["media_type"], "video")
            self.assertEqual(run["status"], "draft")
            self.assertEqual(run["source_slug"], "shonen_action")
            self.assertEqual(run["caption"], "test caption")
            self.assertEqual(run["video_url"], "https://r2.example/v.mp4")

    def test_default_mode_still_publishes_immediately(self):
        with tempfile.TemporaryDirectory() as td:
            ig, cleanup = self._run_pipeline(False, os.path.join(td, "queue"))
            ig.assert_called_once()
            cleanup.assert_called_once()


class CliBridgeTest(unittest.TestCase):
    def test_storycards_mode_enqueues_and_list_queue(self):
        import contextlib
        import io

        import engine.__main__ as cli

        with tempfile.TemporaryDirectory() as td:
            cards = os.path.join(td, "cards")
            os.makedirs(cards)
            for name in ("01_cover.png", "02_alien.png"):
                with open(os.path.join(cards, name), "wb") as fh:
                    fh.write(b"png")
            queue_dir = os.path.join(td, "queue")
            with mock.patch.object(cli, "_queue_dir", return_value=queue_dir):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = cli.main(["--mode", "storycards", "--story-cards-dir", cards])
                self.assertEqual(rc, 0)
                runs = RunQueue(queue_dir).list_runs()
                self.assertEqual(len(runs), 1)
                self.assertEqual(runs[0]["media_type"], "slideshow")
                self.assertEqual(len(runs[0]["frames"]), 2)

                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = cli.main(["--list-queue"])
                self.assertEqual(rc, 0)
                self.assertIn("runs=1", out.getvalue())


if __name__ == "__main__":
    unittest.main()
