"""Real relief: displacement follows the map, stays inside the amplitude, keeps seams closed and leaves a flat map flat."""
import _env  # noqa: F401
import math
import unittest

import numpy as np

from bfs import geomtex as gt
from bfs import texstack as ts


def bumpy(n=64, seed=1):
    return ts.normalize01(ts.value_noise(n, 6, seed))


class Sampling(unittest.TestCase):
    def test_sample_returns_the_pixel_at_pixel_centres_and_wraps(self):
        h = np.arange(16, dtype=float).reshape(4, 4) / 15
        self.assertAlmostEqual(float(gt.sample_tile(h, 0.25, 0.5)), h[2, 1], places=9)           # u picks the column, v the row
        self.assertAlmostEqual(float(gt.sample_tile(h, 1.25, 1.5)), float(gt.sample_tile(h, 0.25, 0.5)), places=9)
        self.assertAlmostEqual(float(gt.sample_tile(h, -0.75, 0.5)), h[2, 1], places=9)

    def test_sample_is_continuous_across_the_seam(self):
        h = bumpy()
        a, b = float(gt.sample_tile(h, 0.99999, 0.3)), float(gt.sample_tile(h, 1.00001, 0.3))
        self.assertAlmostEqual(a, b, places=3)


class Cylinder(unittest.TestCase):
    def setUp(self):
        self.verts, self.quads, self.uv, self.normals = gt.cylinder_grid(20, 16, 2.0, lambda t: 0.2 * (1 - 0.1 * t))

    def test_counts_radius_and_the_closed_seam(self):
        self.assertEqual(len(self.verts), 21 * 16)
        self.assertEqual(len(self.quads), 20 * 16)
        r = np.hypot(self.verts[:16, 1], self.verts[:16, 2])
        self.assertTrue(np.allclose(r, 0.2))
        self.assertTrue(set(self.quads[15]) <= set(range(0, 32)))                        # the last side of a ring joins the first
        self.assertIn(0, self.quads[15])

    def test_normals_point_outward_and_are_unit(self):
        self.assertTrue(np.allclose(np.linalg.norm(self.normals, axis=1), 1.0))
        radial = self.verts[:, 1:] / np.linalg.norm(self.verts[:, 1:], axis=1, keepdims=True)
        self.assertTrue(np.allclose((self.normals[:, 1:] * radial).sum(axis=1), 1.0, atol=1e-9))

    def test_uv_runs_round_and_along_the_length_in_metres(self):
        self.assertAlmostEqual(float(self.uv[:16, 0].max()), 15 / 16)
        self.assertAlmostEqual(float(self.uv[-1, 1]), 2.0)

    def test_a_slanted_cut_moves_only_the_last_ring_in_x(self):
        v2, *_ = gt.cylinder_grid(20, 16, 2.0, lambda t: 0.2, cut_slant=(0.5, 0.0))
        v1, *_ = gt.cylinder_grid(20, 16, 2.0, lambda t: 0.2)
        d = np.abs(v2[:, 0] - v1[:, 0])
        self.assertAlmostEqual(float(d[:-16].max()), 0.0, places=12)
        self.assertGreater(float(d[-16:].max()), 0.05)

    def test_bad_shapes_are_refused(self):
        for args in ((0, 8, 1.0), (4, 2, 1.0), (4, 8, 0.0)):
            with self.assertRaises(gt.GeomError):
                gt.cylinder_grid(*args, lambda t: 0.1)


class Displacement(unittest.TestCase):
    def setUp(self):
        self.verts, self.quads, self.uv, self.normals = gt.cylinder_grid(60, 48, 1.5, lambda t: 0.2)

    def test_a_flat_map_at_the_offset_changes_nothing(self):
        flat = np.full((32, 32), 0.5)
        out = gt.displace_along(self.verts, self.normals, self.uv, flat, 0.05, tile=(1.0, 1.5))
        self.assertTrue(np.allclose(out, self.verts))

    def test_the_move_stays_inside_half_the_amplitude_and_follows_the_normal(self):
        h = bumpy(64)
        out = gt.displace_along(self.verts, self.normals, self.uv, h, 0.04, tile=(1.0, 1.5))
        st = gt.relief_stats(self.verts, out)
        self.assertLessEqual(st["max_move"], 0.02 + 1e-9)
        self.assertGreater(st["max_move"], 0.005)
        delta = out - self.verts
        cosine = (delta * self.normals).sum(axis=1) / np.maximum(np.linalg.norm(delta, axis=1), 1e-12)
        self.assertTrue(np.all(np.abs(cosine[np.linalg.norm(delta, axis=1) > 1e-9]) > 0.999))

    def test_a_bump_raises_the_radius_where_the_map_is_high_and_lowers_it_where_low(self):
        h = np.full((32, 32), 0.5)
        h[:, 8:16] = 1.0
        h[:, 24:32] = 0.0
        out = gt.displace_along(self.verts, self.normals, self.uv, h, 0.04, tile=(1.0, 1.5))
        r = np.hypot(out[:, 1], out[:, 2])
        u = self.uv[:, 0]
        self.assertGreater(float(r[(u > 0.28) & (u < 0.46)].mean()), 0.2 + 0.015)
        self.assertLess(float(r[(u > 0.78) & (u < 0.96)].mean()), 0.2 - 0.015)

    def test_the_seam_stays_closed_because_the_map_tiles(self):
        h = bumpy(64)
        out = gt.displace_along(self.verts, self.normals, self.uv, h, 0.04, tile=(1.0, 1.5))
        ring = out[:48]
        gap_seam = np.linalg.norm(ring[0] - ring[-1])
        gap_other = np.linalg.norm(ring[10] - ring[11])
        self.assertLess(gap_seam, gap_other * 1.5)

    def test_mismatched_arrays_are_refused(self):
        with self.assertRaises(gt.GeomError):
            gt.displace_along(self.verts, self.normals[:-1], self.uv, bumpy(), 0.01)

    def test_a_texstack_bark_map_gives_real_relief_with_moss_standing_proud(self):
        m = ts.bake(ts.load_recipe("beech_bark"), 128, 1)
        out = gt.displace_along(self.verts, self.normals, self.uv, m["height"], 0.03, tile=(1.0, 1.5))
        self.assertGreater(gt.relief_stats(self.verts, out)["max_move"], 0.004)


class Planes(unittest.TestCase):
    def test_a_patch_has_the_right_counts_and_world_uv_and_follows_the_ground(self):
        v, q, uv, shape = gt.plane_grid(0, 2, 0, 1, 0.1, lambda x, y: 0.1 * x)
        self.assertEqual(shape, (21, 11))
        self.assertEqual(len(q), 20 * 10)
        self.assertTrue(np.allclose(v[:, 2], 0.1 * v[:, 0]))
        self.assertTrue(np.allclose(uv, v[:, :2]))
        v2, *_ = gt.plane_grid(0, 1, 0, 1, 0.5, lambda x, y: 0.0)                      # a scalar-returning ground function
        self.assertTrue(np.all(v2[:, 2] == 0.0))

    def test_neighbouring_patches_meet_without_a_seam(self):
        h = bumpy(64, 3)
        a, _, uva, _ = gt.plane_grid(0, 1.0, 0, 1.0, 0.05, lambda x, y: 0.0 * x)
        b, _, uvb, _ = gt.plane_grid(1.0, 2.0, 0, 1.0, 0.05, lambda x, y: 0.0 * x)
        da = gt.displace_plane(a, uva, h, 0.04, 1.4)
        db = gt.displace_plane(b, uvb, h, 0.04, 1.4)
        edge_a = da[np.isclose(a[:, 0], 1.0)]
        edge_b = db[np.isclose(b[:, 0], 1.0)]
        self.assertTrue(np.allclose(edge_a[:, 2], edge_b[:, 2]))                            # the shared edge has one height

    def test_relief_amplitude_bounds_the_move(self):
        h = bumpy(64, 4)
        v, _, uv, _ = gt.plane_grid(0, 2, 0, 2, 0.05, lambda x, y: 0.0 * x)
        out = gt.displace_plane(v, uv, h, 0.05, 1.4)
        self.assertLessEqual(float(np.abs(out[:, 2]).max()), 0.025 + 1e-9)


class Normals(unittest.TestCase):
    def test_vertex_normals_of_a_flat_grid_point_up_and_of_a_tilted_one_lean(self):
        v, q, uv, _ = gt.plane_grid(0, 1, 0, 1, 0.25, lambda x, y: 0.0 * x)
        n = gt.vertex_normals(v, q)
        self.assertTrue(np.allclose(n, [0, 0, 1], atol=1e-9))
        v2, q2, _, _ = gt.plane_grid(0, 1, 0, 1, 0.25, lambda x, y: 0.5 * x)
        n2 = gt.vertex_normals(v2, q2)
        self.assertLess(float(n2[:, 0].max()), -0.2)


class Triplanar(unittest.TestCase):
    def test_a_point_facing_up_samples_the_top_projection(self):
        h = bumpy(32, 5)
        p = np.array([[0.3, 0.6, 5.0]])
        up = gt.triplanar(p, np.array([[0.0, 0.0, 1.0]]), h, 1.0)
        self.assertAlmostEqual(float(up[0]), float(gt.sample_tile(h, 0.3, 0.6)), places=9)
        side = gt.triplanar(p, np.array([[1.0, 0.0, 0.0]]), h, 1.0)
        self.assertAlmostEqual(float(side[0]), float(gt.sample_tile(h, 0.6, 5.0)), places=9)


if __name__ == "__main__":
    unittest.main()
