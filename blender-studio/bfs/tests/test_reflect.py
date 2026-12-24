"""Reflection geometry: Fresnel curves, mirror images, puddles and glints."""
import _env  # noqa: F401
import math
import unittest

import numpy as np

from bfs import reflect as rf, sunfit


class Fresnel(unittest.TestCase):
    def test_water_reflects_two_percent_straight_on_and_almost_all_at_grazing(self):
        self.assertAlmostEqual(rf.fresnel_dielectric(0.0, 1.333), 0.0200, places=3)
        self.assertGreater(rf.fresnel_dielectric(88.0, 1.333), 0.65)
        values = [rf.fresnel_dielectric(a, 1.333) for a in (0, 30, 60, 80, 89)]
        self.assertTrue(all(b >= a for a, b in zip(values, values[1:])))

    def test_glass_at_normal_incidence_is_four_percent(self):
        self.assertAlmostEqual(rf.fresnel_dielectric(0.0, 1.5), 0.04, places=3)

    def test_schlick_is_close_to_the_exact_curve(self):
        f0 = ((1.5 - 1) / (1.5 + 1)) ** 2
        for a in (0, 40, 70, 85):
            self.assertAlmostEqual(rf.fresnel_schlick(a, f0), rf.fresnel_dielectric(a, 1.5), delta=0.05)

    def test_brewster_angle_of_water_and_glass(self):
        self.assertAlmostEqual(rf.brewster_angle(1.333), 53.1, delta=0.2)
        self.assertAlmostEqual(rf.brewster_angle(1.5), 56.3, delta=0.2)


class Mirror(unittest.TestCase):
    def test_reflecting_a_vector_and_a_point(self):
        r = rf.reflect_vector((1, 0, -1), (0, 0, 1))
        self.assertTrue(np.allclose(r, (1, 0, 1)))
        self.assertTrue(np.allclose(rf.mirror_point((2, 3, 5), (0, 0, 1), (0, 0, 1)), (2, 3, -3)))
        self.assertTrue(np.allclose(rf.mirror_point((2, 3, 1), (0, 0, 1), (0, 0, 2)), (2, 3, 1)))     # a point on the plane stays

    def test_a_point_above_the_water_shows_in_the_puddle_below_its_own_foot(self):
        cam = sunfit.CameraModel(position=(0, 0, 1.6), pitch=0.0, fov_v=67, size=(900, 1600))
        point = (1.0, 12.0, 2.0)
        direct = sunfit.pixel_of(cam, [point])[0]
        foot = sunfit.pixel_of(cam, [[1.0, 12.0, 0.0]])[0]
        shown = rf.puddle_pixel(cam, point, 0.0)
        self.assertEqual((shown[0] - 450 > 0), (direct[0] - 450 > 0))          # on the same side of the picture centre
        self.assertGreater(shown[1], direct[1])                                  # the reflection hangs below the object
        self.assertGreater(shown[1], foot[1])                                    # and below the point's own foot on the water

    def test_a_point_behind_the_camera_has_no_reflection_in_view(self):
        cam = sunfit.CameraModel(position=(0, 0, 1.6), pitch=0.0, fov_v=67, size=(900, 1600))
        self.assertIsNone(rf.puddle_pixel(cam, (0.0, -5.0, 1.0), 0.0))

    def test_a_higher_camera_looks_at_water_nearer_the_normal(self):
        self.assertLess(rf.view_angle_from_normal(8.0, 20.0), rf.view_angle_from_normal(1.5, 20.0))
        self.assertAlmostEqual(rf.view_angle_from_normal(1.5, 1000.0), 90.0, delta=0.2)


class Glint(unittest.TestCase):
    def test_the_glint_normal_is_the_half_vector(self):
        n = rf.glint_normal(0.0, 30.0, 180.0, 30.0)               # sun and viewer mirror each other about the vertical
        self.assertTrue(np.allclose(n, (0, 0, 1), atol=1e-9))
        self.assertAlmostEqual(rf.tilt_of_normal(n), 0.0, places=6)

    def test_a_low_sun_behind_the_scene_needs_a_tilted_facet_for_a_viewer_looking_down(self):
        n = rf.glint_normal(-9.3, 18.5, 0.0, 5.0)                 # sun ahead and low; the viewer's eye 5 degrees up from the ground point
        self.assertGreater(rf.tilt_of_normal(n), 20.0)

    def test_the_forest_geometry_sun_ahead_viewer_looking_back_from_a_low_eye(self):
        n = rf.glint_normal(-9.3, 18.5, 180.0, 5.0)          # sun ahead; the way back to the eye is azimuth 180, a little up
        self.assertGreater(rf.tilt_of_normal(n), 15.0)
        self.assertLess(rf.tilt_of_normal(n), 40.0)

    def test_opposite_directions_have_no_half_vector(self):
        with self.assertRaises(rf.ReflectError):
            rf.glint_normal(0.0, 0.0, 180.0, 0.0)


class CommandLine(unittest.TestCase):
    def test_the_commands_run(self):
        self.assertEqual(rf.main(["fresnel", "--ior", "1.333", "--angles", "0,45,85"]), 0)
        self.assertEqual(rf.main(["puddle", "--cam", "67,0,1.6", "--point", "1,12,2"]), 0)
        self.assertEqual(rf.main(["glint", "--sun-az", "0", "--sun-el", "30", "--view-az", "180", "--view-el", "30"]), 0)
        self.assertEqual(rf.main(["glint", "--sun-az", "0", "--sun-el", "0", "--view-az", "180", "--view-el", "0"]), 2)


if __name__ == "__main__":
    unittest.main()
