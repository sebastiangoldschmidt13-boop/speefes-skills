"""The valley height field: the same seed gives the same ground, the floor is flat, the banks rise, the track is level."""
import _env  # noqa: F401
import unittest

import numpy as np

from bfs import terrainfield as tf


class Valley(unittest.TestCase):
    def test_same_seed_same_ground_and_another_seed_another(self):
        x, y = np.meshgrid(np.linspace(-30, 30, 31), np.linspace(0, 80, 41))
        a = tf.height(x, y)
        self.assertTrue(np.array_equal(a, tf.height(x, y)))
        other = {**tf.PARAMS, "seed": 99}
        self.assertGreater(float(np.abs(a - tf.height(x, y, other)).max()), 0.05)
        self.assertTrue(np.all(np.isfinite(a)))

    def test_the_banks_rise_on_both_sides_and_stop_at_the_maximum(self):
        y = 20.0
        c = float(tf.valley_center(y))
        floor = float(tf.floor_height(y))
        for side in (-1, 1):
            z = [float(tf.valley_height(c + side * d, y)) - floor for d in (0, 8, 16, 30, 60, 200)]
            self.assertLess(z[0], 1.0)                                    # the floor
            self.assertTrue(all(b > a - 1.2 for a, b in zip(z, z[1:])), z)      # noise may dip, the trend rises
            self.assertGreater(z[4], 10.0)
            self.assertLess(z[5], tf.PARAMS["bank_max"] + 3.0)            # the side stops rising

    def test_the_track_is_level_across_and_climbs_gently_along(self):
        for y in (3.0, 12.0, 30.0, 60.0):
            c = float(tf.track_center(y))
            across = [float(tf.height(c + d, y)) for d in (-1.2, -0.4, 0.4, 1.2)]
            self.assertLess(max(across) - min(across), 0.35, (y, across))
        z0, z1 = float(tf.height(tf.track_center(2.0), 2.0)), float(tf.height(tf.track_center(42.0), 42.0))
        self.assertAlmostEqual((z1 - z0) / 40.0, tf.PARAMS["slope_long"], delta=0.02)

    def test_ruts_cut_into_the_track_only(self):
        y = 10.0
        c = float(tf.track_center(y))
        in_rut = float(tf.rut_depth(c + 0.5 * tf.PARAMS["rut_gauge"], y))
        between = float(tf.rut_depth(c, y))
        self.assertGreater(in_rut, 0.02)
        self.assertGreater(in_rut, between * 3)
        self.assertEqual(float(tf.track_mask(c + 20.0, y)), 0.0)         # far off the track the mask is zero
        self.assertEqual(float(tf.track_mask(c, y)), 1.0)

    def test_the_slopes_are_walkable_on_the_floor_and_steep_on_the_banks(self):
        y = 15.0
        c = float(tf.valley_center(y))
        floor = float(tf.slope_degrees(c + 1.0, y))
        bank = float(tf.slope_degrees(c + 18.0, y))
        self.assertLess(floor, 12.0)
        self.assertGreater(bank, 22.0)
        self.assertLess(bank, 60.0)

    def test_the_grid_has_the_asked_shape(self):
        gx, gy, gz = tf.grid(-5, 5, 0, 10, 0.5)
        self.assertEqual(gx.shape, (21, 21))
        self.assertEqual(gz.shape, gx.shape)


class Rays(unittest.TestCase):
    def test_a_ray_lands_on_the_ground_where_the_height_says(self):
        o = np.array([0.0, 0.0, 1.55 + float(tf.height(0.0, 0.0))])
        d = np.array([0.15, 1.0, -0.09])
        hit = tf.ray_hit(o, d)
        self.assertIsNotNone(hit)
        self.assertAlmostEqual(float(hit[2]), float(tf.height(hit[0], hit[1])), places=4)
        self.assertGreater(float(hit[1]), 5.0)
        self.assertGreater(float(hit[0]), 0.0)                      # the ray leans right
        self.assertIsNone(tf.ray_hit(o, np.array([0.0, 1.0, 0.3])))   # looking up: no ground

    def test_a_ray_towards_a_rising_floor_lands_sooner_than_on_flat_ground(self):
        o = np.array([0.0, 0.0, 1.55])
        d = np.array([0.0, 1.0, -0.1])
        hit = tf.ray_hit(o, d)
        self.assertAlmostEqual(float(hit[1]), 1.55 / (0.1 + tf.PARAMS["slope_long"]), delta=0.6)   # 10 m, not 15.5 m


class Tread(unittest.TestCase):
    TRACKS = [((0.0, 0.0), (0.0, 4.0)), ((1.8, 0.0), (1.8, 4.0))]

    def test_marks_lie_under_the_tracks_only(self):
        self.assertGreater(float(tf.tread_imprint(0.0, 2.0, self.TRACKS)), 0.005)
        self.assertEqual(float(tf.tread_imprint(0.9, 2.0, self.TRACKS)), 0.0)           # between the two tracks
        self.assertEqual(float(tf.tread_imprint(0.0, 6.0, self.TRACKS)), 0.0)           # past the end
        self.assertEqual(float(tf.tread_imprint(0.5, 2.0, self.TRACKS)), 0.0)           # beside it (width is 0.42)

    def test_the_marks_repeat_every_pad_length(self):
        ys = np.linspace(1.0, 3.0, 400)
        d = tf.tread_imprint(np.zeros_like(ys), ys, self.TRACKS)
        a = d[(ys > 1.5) & (ys < 2.5)]
        self.assertGreater(a.max() - a.min(), 0.004)                                       # ridges and troughs
        shifted = tf.tread_imprint(np.zeros_like(ys), ys + 0.09, self.TRACKS)
        mid = (ys > 1.5) & (ys < 2.5)
        self.assertLess(float(np.abs(d[mid] - shifted[mid]).mean()), 0.0025)             # a pad further on looks the same

    def test_the_depth_is_never_negative_or_deeper_than_the_setting(self):
        x, y = np.meshgrid(np.linspace(-1, 3, 80), np.linspace(-1, 5, 120))
        d = tf.tread_imprint(x, y, self.TRACKS)
        self.assertGreaterEqual(float(d.min()), 0.0)
        self.assertLessEqual(float(d.max()), 0.022 + 1e-9)


class Noise(unittest.TestCase):
    def test_value_noise_is_in_range_and_smooth(self):
        x = np.linspace(0, 10, 2000)
        n = tf.value_noise(x, np.zeros_like(x), 3)
        self.assertTrue(0.0 <= n.min() and n.max() <= 1.0)
        self.assertLess(float(np.abs(np.diff(n)).max()), 0.02)

    def test_fbm_is_centred(self):
        x, y = np.meshgrid(np.linspace(0, 200, 120), np.linspace(0, 200, 120))
        self.assertLess(abs(float(tf.fbm(x, y, 1).mean())), 0.15)


if __name__ == "__main__":
    unittest.main()
