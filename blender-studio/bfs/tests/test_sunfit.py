"""Camera rays, projection, ground points and sun angles round-trip, and the Blender settings point the right way."""
import _env  # noqa: F401
import math
import unittest

import numpy as np

from bfs import sunfit as sf


class Camera(unittest.TestCase):
    def setUp(self):
        self.cam = sf.CameraModel(position=(0, 0, 1.55), yaw=0, pitch=0, fov_v=67, size=(900, 1600))

    def test_the_centre_pixel_looks_along_the_camera_and_the_fields_of_view_agree(self):
        d = sf.camera_rays(self.cam, [(450, 800)])[0]
        self.assertTrue(np.allclose(d, (0, 1, 0), atol=1e-9))
        self.assertAlmostEqual(self.cam.fov_h, 2 * math.degrees(math.atan(450 / self.cam.focal_px)), places=6)
        top = sf.camera_rays(self.cam, [(450, 0)])[0]
        self.assertAlmostEqual(math.degrees(math.asin(top[2])), 33.5, places=3)          # half of 67

    def test_a_point_projects_to_a_pixel_and_the_pixel_looks_back_at_it(self):
        cam = sf.CameraModel((1.0, -2.0, 1.8), yaw=12, pitch=-4, fov_v=60, size=(900, 1600))
        point = np.array([[3.0, 14.0, 2.2]])
        px = sf.pixel_of(cam, point)
        ray = sf.camera_rays(cam, px)[0]
        want = (point[0] - cam.position)
        want /= np.linalg.norm(want)
        self.assertTrue(np.allclose(ray, want, atol=1e-9))
        self.assertTrue(np.isnan(sf.pixel_of(cam, [[0, -50, 1.8]])).all())               # behind the camera

    def test_the_ground_point_of_a_pixel_and_back(self):
        px = (300, 1200)
        g = sf.ground_point(self.cam, px)
        self.assertAlmostEqual(float(g[2]), 0.0, places=9)
        back = sf.pixel_of(self.cam, [g])[0]
        self.assertTrue(np.allclose(back, px, atol=1e-6))
        self.assertIsNone(sf.ground_point(self.cam, (450, 300)))                          # above the horizon
        self.assertGreater(float(g[1]), 0.0)
        self.assertLess(float(g[0]), 0.0)                                                 # left of centre is left

    def test_distance_grows_toward_the_horizon(self):
        near = sf.ground_point(self.cam, (450, 1500))[1]
        far = sf.ground_point(self.cam, (450, 900))[1]
        self.assertLess(near, far)

    def test_yaw_turns_right_and_pitch_looks_up(self):
        right = sf.CameraModel(yaw=30).basis()[1]
        self.assertGreater(right[0], 0.4)
        up = sf.CameraModel(pitch=20).basis()[1]
        self.assertGreater(up[2], 0.3)

    def test_the_pitch_that_puts_the_horizon_where_it_is(self):
        pitch = sf.fit_pitch_to_horizon(67, (900, 1600), 900)
        cam = sf.CameraModel(pitch=pitch, fov_v=67)
        far = sf.pixel_of(cam, [[0, 1e6, cam.position[2]]])[0]
        self.assertAlmostEqual(float(far[1]), 900.0, delta=0.5)
        self.assertAlmostEqual(sf.fit_pitch_to_horizon(67, (900, 1600), 800), 0.0, places=9)


class Sun(unittest.TestCase):
    def test_sun_left_of_centre_and_above_the_horizon(self):
        cam = sf.CameraModel(fov_v=67, size=(900, 1600), pitch=0)
        az, el = sf.sun_angles(cam, (253, 437))
        self.assertLess(az, 0)                                    # left
        self.assertAlmostEqual(az, -math.degrees(math.atan(197 / cam.focal_px)), delta=0.6)
        self.assertGreater(el, 15)
        self.assertLess(el, 25)

    def test_the_blender_sun_lamp_shines_from_the_sun(self):
        az, el = -10.0, 22.0
        ex, ey, ez = sf.blender_sun_euler(az, el)
        c, s = np.cos, np.sin
        rx = np.array([[1, 0, 0], [0, c(ex), -s(ex)], [0, s(ex), c(ex)]])
        ry = np.array([[c(ey), 0, s(ey)], [0, 1, 0], [-s(ey), 0, c(ey)]])
        rz = np.array([[c(ez), -s(ez), 0], [s(ez), c(ez), 0], [0, 0, 1]])
        lamp_z = (rz @ ry @ rx) @ np.array([0, 0, 1.0])           # XYZ Euler = Rz Ry Rx
        self.assertTrue(np.allclose(lamp_z, sf.sun_vector(az, el), atol=1e-9))           # the lamp's +Z points at the sun

    def test_a_straight_up_sun_does_not_break_the_angles(self):
        ex, ey, ez = sf.blender_sun_euler(0.0, 90.0)
        self.assertTrue(all(math.isfinite(v) for v in (ex, ey, ez)))


class Compass(unittest.TestCase):
    def test_a_compass_azimuth_becomes_the_scene_azimuth(self):
        self.assertAlmostEqual(sf.scene_azimuth(171.0, 180.0), -9.0, places=9)           # a south-looking camera, sun 9 degrees to its left
        self.assertAlmostEqual(sf.scene_azimuth(10.0, 350.0), 20.0, places=9)           # across north
        self.assertAlmostEqual(sf.scene_azimuth(350.0, 10.0), -20.0, places=9)
        self.assertAlmostEqual(abs(sf.scene_azimuth(0.0, 180.0)), 180.0, places=9)          # straight behind: plus or minus 180


class BlenderCamera(unittest.TestCase):
    def test_lens_follows_the_field_of_view_and_the_camera_looks_down_minus_z(self):
        cam = sf.CameraModel(position=(0, 0, 1.55), yaw=20, pitch=5, fov_v=67)
        b = sf.blender_camera(cam)
        self.assertEqual(b["sensor_fit"], "VERTICAL")
        self.assertAlmostEqual(2 * math.degrees(math.atan(b["sensor_height_mm"] / 2 / b["lens_mm"])), 67.0, places=6)
        ex, ey, ez = b["rotation_euler"]
        c, s = np.cos, np.sin
        rx = np.array([[1, 0, 0], [0, c(ex), -s(ex)], [0, s(ex), c(ex)]])
        ry = np.array([[c(ey), 0, s(ey)], [0, 1, 0], [-s(ey), 0, c(ey)]])
        rz = np.array([[c(ez), -s(ez), 0], [s(ez), c(ez), 0], [0, 0, 1]])
        looks = (rz @ ry @ rx) @ np.array([0, 0, -1.0])
        self.assertTrue(np.allclose(looks, cam.basis()[1], atol=1e-9))


if __name__ == "__main__":
    unittest.main()
