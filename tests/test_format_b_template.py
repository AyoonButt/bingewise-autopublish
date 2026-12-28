"""
test_format_b_template.py — Format B programmatic template
(video/edit/format_b.py): spec building, hook matrix, source indexing,
dry-run CLI. Offline — no ffmpeg rendering (render path is exercised
manually; produce() itself is covered by the synthetic end-to-end check
in the session notes, not here).
"""

import contextlib
import io
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from video.edit.format_b import HOOK_MATRIX, build_format_b_spec, main


class FormatBSpecTest(unittest.TestCase):
    def test_hook_matrix_complete(self):
        self.assertEqual(sorted(HOOK_MATRIX), ["B1", "B2", "B3", "B4", "B5"])
        for text in HOOK_MATRIX.values():
            self.assertTrue(text.strip())

    def test_full_template_sources_and_order(self):
        spec = build_format_b_spec(has_hook=True, has_screen_b=True)
        # 0=screen-a, 1=hook, 2=screen-b -> hook, list, add, payoff
        self.assertEqual([s.source for s in spec.segments], [1, 0, 2, 0])
        texts = [o.text for o in spec.overlays]
        self.assertEqual(texts[0], HOOK_MATRIX["B1"])
        self.assertIn("One shared list. We both add.", texts)
        self.assertIn("She adds it from her phone.", texts)
        self.assertIn("That's the movie.", texts)
        self.assertIn("Tag your movie-night co-pilot.", texts)

    def test_overlay_timing_is_cumulative(self):
        spec = build_format_b_spec(has_hook=True, has_screen_b=True)
        by_text = {o.text: o for o in spec.overlays}
        # hook 0-2, list 2-6, add 6-9, payoff 9-11 (defaults)
        self.assertAlmostEqual(by_text[HOOK_MATRIX["B1"]].start, 0.2)
        self.assertAlmostEqual(by_text["One shared list. We both add."].start, 2.2)
        self.assertAlmostEqual(by_text["She adds it from her phone."].start, 6.2)
        self.assertAlmostEqual(by_text["That's the movie."].start, 9.3)
        self.assertAlmostEqual(by_text["Tag your movie-night co-pilot."].start, 9.0)

    def test_no_hook_no_screen_b_uses_screen_a_only(self):
        spec = build_format_b_spec()
        self.assertEqual([s.source for s in spec.segments], [0, 0, 0])
        self.assertNotIn(HOOK_MATRIX["B1"], [o.text for o in spec.overlays])
        self.assertAlmostEqual(spec.overlays[0].start, 0.2)  # list caption first

    def test_screen_b_without_hook_gets_source_1(self):
        spec = build_format_b_spec(has_screen_b=True)
        self.assertEqual([s.source for s in spec.segments], [0, 1, 0])

    def test_hook_text_overrides_matrix_and_id(self):
        spec = build_format_b_spec(has_hook=True, hook_id="B3", hook_text="Custom hook!")
        self.assertEqual(spec.overlays[0].text, "Custom hook!")
        spec_b3 = build_format_b_spec(has_hook=True, hook_id="B3")
        self.assertEqual(spec_b3.overlays[0].text, HOOK_MATRIX["B3"])

    def test_sfx_toggle(self):
        self.assertTrue(build_format_b_spec(with_sfx=True).audio_cues)
        self.assertEqual(build_format_b_spec(with_sfx=False).audio_cues, [])

    def test_custom_trims_shift_overlays(self):
        spec = build_format_b_spec(
            has_hook=False, list_trim=(10.0, 13.0), add_trim=(20.0, 25.0), payoff_trim=(30.0, 34.0))
        by_text = {o.text: o for o in spec.overlays}
        self.assertAlmostEqual(by_text["One shared list. We both add."].start, 0.2)
        self.assertAlmostEqual(by_text["She adds it from her phone."].start, 3.2)
        self.assertAlmostEqual(by_text["That's the movie."].start, 8.3)


class FormatBCLITest(unittest.TestCase):
    def _dry_run(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(argv)
        return rc, json.loads(buf.getvalue())

    def test_dry_run_full(self):
        rc, summary = self._dry_run([
            "--dry-run", "--screen-a", "a.mp4", "--screen-b", "b.mp4",
            "--hook", "h.mp4", "--hook-id", "B4",
        ])
        self.assertEqual(rc, 0)
        self.assertEqual([s["source"] for s in summary["segments"]], [1, 0, 2, 0])
        self.assertEqual(summary["overlays"][0]["text"], HOOK_MATRIX["B4"])
        self.assertEqual(summary["total_duration"], 2.0 + 4.0 + 3.0 + 2.0)

    def test_dry_run_screen_b_without_hook(self):
        rc, summary = self._dry_run(["--dry-run", "--screen-a", "a.mp4", "--screen-b", "b.mp4"])
        self.assertEqual(rc, 0)
        self.assertEqual([s["source"] for s in summary["segments"]], [0, 1, 0])

    def test_invalid_trim_exits(self):
        with self.assertRaises(SystemExit):
            main(["--dry-run", "--screen-a", "a.mp4", "--list-start", "5", "--list-end", "5"])

    def test_unknown_hook_id_exits(self):
        with self.assertRaises(SystemExit):
            main(["--dry-run", "--screen-a", "a.mp4", "--hook-id", "B9"])


if __name__ == "__main__":
    unittest.main()
