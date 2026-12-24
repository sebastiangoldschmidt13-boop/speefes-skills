"""Scatter: spacing is kept, the allowed area is respected, a seed gives the same points, local spacing thins a patch."""
import _env  # noqa: F401
import unittest

import numpy as np

from bfs import scatter as sc


class Poisson(unittest.TestCase):
    RECT = (0.0, 30.0, 0.0, 30.0)

    def test_no_two_points_are_closer_than_the_radius(self):
        p = sc.poisson(self.RECT, 2.0, seed=4)
        self.assertGreater(len(p), 100)
        self.assertGreaterEqual(float(sc.nearest_distance(p).min()), 2.0 - 1e-9)
        self.assertTrue(np.all((p[:, 0] >= 0) & (p[:, 0] <= 30) & (p[:, 1] >= 0) & (p[:, 1] <= 30)))

    def test_the_density_is_about_right(self):
        p = sc.poisson(self.RECT, 2.0, seed=1)
        area_each = 900.0 / len(p)
        self.assertGreater(area_each, 2.0 ** 2 * 0.6)       # packing is looser than a full circle packing,
        self.assertLess(area_each, 2.0 ** 2 * 1.6)          # and denser than a square grid of that spacing

    def test_the_same_seed_gives_the_same_points_and_another_seed_others(self):
        a, b, c = sc.poisson(self.RECT, 2.5, seed=7), sc.poisson(self.RECT, 2.5, seed=7), sc.poisson(self.RECT, 2.5, seed=8)
        self.assertTrue(np.array_equal(a, b))
        self.assertFalse(len(a) == len(c) and np.allclose(a, c))

    def test_points_stand_only_where_the_rule_allows(self):
        p = sc.poisson(self.RECT, 1.5, seed=2, accept=lambda x, y: x > 20 and y < 10)
        self.assertGreater(len(p), 10)
        self.assertTrue(np.all(p[:, 0] > 20) and np.all(p[:, 1] < 10))
        self.assertEqual(len(sc.poisson(self.RECT, 1.5, accept=lambda x, y: False)), 0)

    def test_a_larger_local_spacing_thins_that_part(self):
        sparse_right = sc.poisson(self.RECT, 1.2, seed=3, radius_fn=lambda x, y: 3.0 if x > 15 else 1.0)
        left, right = int((sparse_right[:, 0] <= 15).sum()), int((sparse_right[:, 0] > 15).sum())
        self.assertGreater(left, right * 3)
        d = sc.nearest_distance(sparse_right[sparse_right[:, 0] > 17])
        self.assertGreaterEqual(float(d[np.isfinite(d)].min()), 1.2 * 3.0 * 0.95)

    def test_the_point_limit_is_kept(self):
        self.assertLessEqual(len(sc.poisson(self.RECT, 0.5, seed=1, max_points=300)), 300)

    def test_sizes_and_turns(self):
        s = sc.jitter_scale(500, 1, 0.8, 1.25)
        self.assertTrue(0.8 <= s.min() and s.max() <= 1.25)
        y = sc.yaw_angles(500, 1)
        self.assertTrue(0 <= y.min() and y.max() < 2 * np.pi)
        self.assertTrue(np.array_equal(y, sc.yaw_angles(500, 1)))


if __name__ == "__main__":
    unittest.main()
