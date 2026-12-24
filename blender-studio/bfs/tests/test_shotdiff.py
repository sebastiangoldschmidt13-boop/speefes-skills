"""Shot ranking: alike pictures score near 0, a brighter, shifted or standing-still film scores worse, missing frames count."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import shotdiff

H, W = 36, 64


PACE = [0, 1, 1, 4, 4, 4, 5, 8, 8, 9, 12, 12]   # pixels moved so far: an uneven pace, so the motion curve rises and falls


def stack(n, base=60, block=None, move=False, shift=0):
    """n pictures: a grey field with a white block at x=block (moving right on an uneven pace when move)."""
    frames = np.full((n, H, W, 3), base, dtype=np.uint8)
    for i in range(n):
        x = (block if block is not None else 10) + shift + (PACE[i % len(PACE)] if move else 0)
        frames[i, 10:22, x:x + 8] = 255
    return frames


class Pure(unittest.TestCase):
    def test_same_frames_score_zero(self):
        a = stack(8, move=True)
        gaps = shotdiff.measure(a, a.copy())
        value, reasons = shotdiff.score({**gaps, "missing": 0.0})
        self.assertLess(value, 0.02)
        self.assertEqual(reasons, [])

    def test_brighter_and_tinted_pictures_show_in_those_gaps(self):
        a = stack(6, base=60)
        b = np.clip(a.astype(int) + 40, 0, 255).astype(np.uint8)
        self.assertGreater(shotdiff.brightness_gap(a, b), 0.05)
        red = a.copy()
        red[..., 0] = np.clip(red[..., 0].astype(int) + 60, 0, 255)
        self.assertGreater(shotdiff.colour_gap(a, red), shotdiff.colour_gap(a, a))
        self.assertGreater(shotdiff.colour_gap(a, red), 0.03)

    def test_layout_and_subject_see_a_block_in_another_place(self):
        a = stack(8, block=4, move=True)
        b = stack(8, block=40, move=True)
        gaps = shotdiff.measure(a, b)
        self.assertGreater(gaps["layout"], 0.04)
        self.assertGreater(gaps["subject"], 0.25)
        value, reasons = shotdiff.score({**gaps, "missing": 0.0})
        self.assertGreater(value, shotdiff.CLOSE)
        self.assertIn("subject", [r["metric"] for r in reasons])   # a small block moved: the subject gap names it

    def test_standing_still_against_movement_is_a_motion_gap(self):
        moving, still = stack(10, move=True), stack(10, move=False)
        gaps = shotdiff.measure(moving, still)
        self.assertEqual(gaps["motion_curve"], 1.0)
        self.assertGreater(gaps["motion_amount"], 1.0)

    def test_two_still_shots_have_no_motion_gaps(self):
        a = stack(6)
        gaps = shotdiff.measure(a, a.copy())
        self.assertIsNone(gaps["motion_curve"])
        self.assertIsNone(gaps["motion_amount"])
        self.assertIsNone(gaps["subject"])

    def test_motion_with_another_rhythm_lowers_the_correlation(self):
        ref = np.array([0.01, 0.05, 0.01, 0.05, 0.01, 0.05])
        ours = np.array([0.05, 0.01, 0.05, 0.01, 0.05, 0.01])
        self.assertAlmostEqual(shotdiff.motion_curve_gap(ref, ref), 0.0, places=5)
        self.assertGreater(shotdiff.motion_curve_gap(ref, ours), 1.5)

    def test_unaligned_stacks_are_refused(self):
        with self.assertRaises(shotdiff.DiffError):
            shotdiff.measure(stack(3), stack(4))

    def test_worst_frame_is_the_one_that_differs_most(self):
        a = stack(5)
        b = a.copy()
        b[3] = 0
        self.assertEqual(shotdiff.worst_frame(a, b, [10, 12, 14, 16, 18]), 16)

    def test_ranking_puts_far_first_then_not_rendered_then_close_then_no_take(self):
        rows = [{"score": 0.2, "status": "compared"}, {"score": None, "status": "no take"},
                {"score": 0.9, "status": "compared"}, {"score": None, "status": "not rendered"}]
        order = [(r["status"], r["score"]) for r in shotdiff.ranked(rows)]
        self.assertEqual(order, [("compared", 0.9), ("not rendered", None), ("compared", 0.2), ("no take", None)])

    def test_missing_frames_alone_count_in_the_score(self):
        value, reasons = shotdiff.score({"missing": 1.0})
        self.assertEqual(value, 1.0)
        self.assertEqual(reasons[0]["metric"], "missing")


class EndToEnd(unittest.TestCase):
    def test_a_run_reads_the_reference_and_our_frames_and_ranks_them(self):
        from PIL import Image
        size = (64, 36)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "final").mkdir()
            good = stack(6, move=True)
            for i in range(6):                  # segment 0 renders the same pictures as the reference
                Image.fromarray(good[i]).save(root / "final" / f"frame_{i + 1:04d}.png")
            # film frames 1-6 are segment 0; 7-12 is segment 1 (take b, nothing rendered)
            segments = [{"shots": [1], "film_first": 1, "film_last": 6, "take": "a.json", "take_first": 1},
                        {"shots": [2], "film_first": 7, "film_last": 12, "take": "b.json", "take_first": 1},
                        {"shots": [3], "film_first": 13, "film_last": 14, "take": None}]
            png_root = lambda segment: (lambda preset: root / preset if segment["take"] == "a.json" else root / "none")

            def reader(video, frames, sz):
                return {f: stack(12, move=True)[(f - 1) % 12].tobytes() for f in frames}


            # sidebyside.picture looks for .jpg; our files are .png, so lift them to jpg names
            for i in range(6):
                Image.fromarray(good[i]).save(root / "final" / f"frame_{i + 1:04d}.jpg", quality=100)
            result = shotdiff.run("ref.mp4", segments, step=1, size=size, resolve=png_root, read_reference=reader)
            by_shot = {tuple(r["shots"]): r for r in result["rows"]}
            self.assertEqual(by_shot[(1,)]["status"], "compared")
            self.assertLess(by_shot[(1,)]["score"], 0.2)          # jpeg noise only
            self.assertEqual(by_shot[(2,)]["status"], "not rendered")
            self.assertEqual(by_shot[(3,)]["status"], "no take")
            self.assertEqual([tuple(r["shots"]) for r in result["rows"]][0], (2,))
            self.assertIn("look first", shotdiff.table(result))

    def test_a_film_file_replaces_the_take_frames_and_sees_the_grade(self):
        size = (64, 36)
        segments = [{"shots": [1], "film_first": 1, "film_last": 6, "take": None}]
        plain = stack(6, move=True)
        graded = np.clip(plain.astype(int) + 60, 0, 255).astype(np.uint8)              # a grade the take frames do not have
        ref = lambda video, frames, sz: {f: plain[f - 1].tobytes() for f in frames}
        same = shotdiff.run("ref.mp4", segments, step=1, size=size, film="same.mp4", read_reference=ref, read_film=ref)
        lit = shotdiff.run("ref.mp4", segments, step=1, size=size, film="lit.mp4", read_reference=ref,
                           read_film=lambda v, fr, sz: {f: graded[f - 1].tobytes() for f in fr})
        self.assertEqual(same["rows"][0]["status"], "compared")           # a segment with no take still compares in the film
        self.assertLess(same["rows"][0]["score"], 0.05)
        self.assertGreater(lit["rows"][0]["gaps"]["brightness"], same["rows"][0]["gaps"]["brightness"] + 0.1)
        self.assertEqual(same["ours"], "same.mp4")
        short = shotdiff.run("ref.mp4", segments, step=1, size=size, film="cut.mp4", read_reference=ref,
                             read_film=lambda v, fr, sz: {f: plain[f - 1].tobytes() for f in fr if f < 4})
        self.assertEqual(short["rows"][0]["missing"], [4, 5, 6])          # frames the film lacks are counted, not filled in

    def test_a_shot_filter_that_matches_nothing_is_an_error(self):
        with self.assertRaises(shotdiff.DiffError):
            shotdiff.run("ref.mp4", [{"shots": [1], "film_first": 1, "film_last": 2, "take": None}], shots={9},
                         read_reference=lambda *a: {})


if __name__ == "__main__":
    unittest.main()
