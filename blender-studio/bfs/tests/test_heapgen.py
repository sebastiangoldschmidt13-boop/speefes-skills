"""The brush heap: deterministic, a mound (high in the middle), nothing below the ground, sticks that follow the throw direction."""
import _env  # noqa: F401
import math
import unittest

import numpy as np

from bfs import heapgen as hg

FLAT = lambda x, y: 0.0
SLOPE = lambda x, y: 0.1 * x


class Shape(unittest.TestCase):
    def test_the_same_seed_gives_the_same_heap_and_another_seed_a_different_one(self):
        a = hg.heap_segments((0, 0), (3, 2), 0, 1.0, 30, 1, FLAT)
        b = hg.heap_segments((0, 0), (3, 2), 0, 1.0, 30, 1, FLAT)
        c = hg.heap_segments((0, 0), (3, 2), 0, 1.0, 30, 2, FLAT)
        self.assertTrue(np.array_equal(a["start"], b["start"]))
        self.assertFalse(a["start"].shape == c["start"].shape and np.array_equal(a["start"], c["start"]))

    def test_arrays_line_up_and_radii_are_positive_and_taper(self):
        s = hg.heap_segments((0, 0), (3, 2), 0, 1.0, 20, 3, FLAT)
        n = len(s["start"])
        self.assertGreater(n, 100)
        for k in ("end", "r0", "r1", "sides"):
            self.assertEqual(len(s[k]), n)
        self.assertTrue((s["r0"] > 0).all() and (s["r1"] > 0).all())
        self.assertTrue((s["r1"] <= s["r0"] + 1e-12).all())
        self.assertEqual(set(np.unique(s["sides"])) - {3, 5}, set())

    def test_the_heap_is_higher_in_the_middle_than_at_the_rim(self):
        s = hg.heap_segments((0, 0), (4, 3), 0, 1.4, 200, 4, FLAT)
        mid = np.concatenate([s["start"], s["end"]])
        r = np.hypot(mid[:, 0] / 4.0, mid[:, 1] / 3.0)
        self.assertGreater(float(mid[r < 0.4, 2].mean()), float(mid[r > 0.8, 2].mean()))
        self.assertLess(float(mid[:, 2].max()), 1.4 + 2.5)                          # sticks poke up a little, not metres

    def test_nothing_goes_below_the_ground_even_on_a_slope(self):
        s = hg.heap_segments((2, 0), (3, 2), 20, 1.0, 40, 5, SLOPE)
        for pts in (s["start"], s["end"]):
            ground = np.array([SLOPE(x, y) for x, y, _ in pts])
            self.assertTrue((pts[:, 2] >= ground - 0.08).mean() > 0.97)             # a stick end may dip a few cm; nearly all are above

    def test_heap_height_profile(self):
        self.assertAlmostEqual(float(hg.heap_height(0, 0, (0, 0), (3, 2), 0, 1.0)), 1.0, places=6)
        self.assertEqual(float(hg.heap_height(5, 0, (0, 0), (3, 2), 0, 1.0)), 0.0)
        self.assertLess(float(hg.heap_height(2, 0, (0, 0), (3, 2), 0, 1.0)), 1.0)


class Direction(unittest.TestCase):
    def test_sticks_follow_the_throw_direction_when_one_is_given(self):
        s = hg.heap_segments((0, 0), (4, 4), 0, 1.0, 120, 6, FLAT, len_range=(2.0, 3.0), along_deg=0.0, spread=0.3)
        long_seg = (s["r0"] > 0.012)
        d = (s["end"] - s["start"])[long_seg][:, :2]
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        self.assertGreater(float(np.abs(d[:, 0]).mean()), 0.8)                       # mostly along x
        free = hg.heap_segments((0, 0), (4, 4), 0, 1.0, 120, 6, FLAT, len_range=(2.0, 3.0))
        df = (free["end"] - free["start"])[free["r0"] > 0.012][:, :2]
        df /= np.linalg.norm(df, axis=1, keepdims=True)
        self.assertLess(float(np.abs(df[:, 0]).mean()), 0.8)

    def test_a_small_length_range_makes_thin_short_cuttings(self):
        s = hg.heap_segments((0, 0), (1, 1), 0, 0.3, 40, 7, FLAT, len_range=(0.3, 1.0))
        self.assertLess(float(s["r0"].max()), 0.02)


class Settled(unittest.TestCase):
    def test_a_settled_heap_stays_near_its_target_height_and_all_sticks_are_placed(self):
        s = hg.heap_segments((0, 0), (3.8, 3.0), 0, 1.15, 150, 20, FLAT, len_range=(0.7, 2.8), along_deg=15)
        info = hg.summary(s)
        self.assertEqual(info["sticks"], 150)
        self.assertLess(info["top_z"], 1.15 * 2.2)                                  # the target is a soft cap: sticks lean on the pile's edge
        self.assertGreater(info["top_z"], 0.4)                                      # but they did pile up

    def test_settling_changes_the_heap_and_unsettled_still_works(self):
        a = hg.heap_segments((0, 0), (3, 2), 0, 1.0, 40, 3, FLAT, settle=True)
        b = hg.heap_segments((0, 0), (3, 2), 0, 1.0, 40, 3, FLAT, settle=False)
        self.assertFalse(a["start"].shape == b["start"].shape and np.allclose(a["start"], b["start"]))
        self.assertGreater(len(b["start"]), 100)

    def test_twig_tips_never_hang_below_a_sloping_ground(self):
        s = hg.heap_segments((2, 0), (3, 2), 20, 1.0, 60, 5, SLOPE)
        for pts in (s["start"], s["end"]):
            ground = np.array([SLOPE(x, y) for x, y, _ in pts])
            self.assertGreaterEqual(float((pts[:, 2] - ground).min()), -0.02)


class Edges(unittest.TestCase):
    def test_bad_inputs_are_refused_and_zero_sticks_is_empty(self):
        for kw in ({"height": 0}, {"half_axes": (0, 1)}, {"len_range": (2.0, 1.0)}):
            args = dict(centre=(0, 0), half_axes=(2, 2), yaw_deg=0, height=1.0, count=5, seed=1, ground_fn=FLAT)
            args.update(kw)
            with self.assertRaises(ValueError):
                hg.heap_segments(**args)
        s = hg.heap_segments((0, 0), (2, 2), 0, 1.0, 0, 1, FLAT)
        self.assertEqual(len(s["start"]), 0)
        self.assertEqual(hg.summary(s)["segments"], 0)

    def test_summary_reports_the_footprint(self):
        s = hg.heap_segments((10, 5), (3, 2), 0, 1.0, 50, 8, FLAT)
        info = hg.summary(s)
        self.assertEqual(info["sticks"], 50)
        self.assertTrue(info["x_range"][0] < 10 < info["x_range"][1])


if __name__ == "__main__":
    unittest.main()
