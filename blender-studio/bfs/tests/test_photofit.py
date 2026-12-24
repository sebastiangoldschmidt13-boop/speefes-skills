"""Reading a photo: a camera built from known truth is recovered, heights, distances, direction and detail follow from it."""
import _env  # noqa: F401
import math
import unittest

import numpy as np

from bfs import photofit as pf, sunfit

TRUTH = dict(fov=62.0, pitch=3.0, height=1.7)


def camera(fov=TRUTH["fov"], pitch=TRUTH["pitch"], height=TRUTH["height"], size=(900, 1600)):
    return sunfit.CameraModel(position=(0.0, 0.0, height), pitch=pitch, fov_v=fov, size=size)


def observe(cam, name, x, y, h):
    """A vertical object of height h standing on the ground at world (x, y): its foot and head pixels."""
    foot = sunfit.pixel_of(cam, [[x, y, 0.0]])[0]
    head = sunfit.pixel_of(cam, [[x, y, h]])[0]
    return {"name": name, "foot": [float(foot[0]), float(foot[1])], "head": [float(head[0]), float(head[1])], "height_m": h}


class Geometry(unittest.TestCase):
    def test_height_from_pixels_recovers_the_real_height_for_the_true_camera(self):
        cam = camera()
        for x, y, h in ((3.0, 14.0, 2.55), (-2.0, 40.0, 1.8), (0.5, 6.0, 1.0)):
            o = observe(cam, "o", x, y, h)
            self.assertAlmostEqual(pf.height_from_pixels(cam, o["foot"], o["head"]), h, places=6)

    def test_distance_and_scale(self):
        cam = camera()
        self.assertAlmostEqual(pf.distance_of(cam, sunfit.pixel_of(cam, [[3.0, 14.0, 0.0]])[0]), math.hypot(3.0, 14.0), places=6)
        self.assertIsNone(pf.distance_of(cam, (450, 100)))                                   # above the horizon
        mpp = pf.metres_per_pixel(cam, 10.0)
        self.assertAlmostEqual(pf.feature_pixels(cam, mpp * 20, 10.0), 20.0, places=6)

    def test_the_detail_plan_names_how_to_build_each_thing(self):
        plan = {r["name"]: r for r in pf.detail_plan(camera(), [("leaf", 0.06, 4.0), ("twig", 0.02, 15.0), ("grain", 0.002, 20.0)])}
        self.assertEqual(plan["leaf"]["build_as"], "geometry")
        self.assertEqual(plan["twig"]["build_as"], "bump or colour texture")
        self.assertEqual(plan["grain"]["build_as"], "average colour only")

    def test_known_ground_distance_between_two_pixels(self):
        cam = camera()
        a, b = sunfit.pixel_of(cam, [[0.0, 5.0, 0.0]])[0], sunfit.pixel_of(cam, [[1.85, 5.0, 0.0]])[0]
        self.assertAlmostEqual(pf.distance_between(cam, a, b), 1.85, places=6)

    def test_bearing_and_blender_yaw(self):
        cam = camera()
        px = sunfit.pixel_of(cam, [[3.7, 14.2, 0.0]])[0]
        b = pf.bearing_of(cam, px)
        self.assertAlmostEqual(b, math.degrees(math.atan2(3.7, 14.2)), places=6)
        self.assertAlmostEqual(pf.facing_yaw_to_blender(b), -b)                     # positive Blender yaw turns left, so away needs minus
        self.assertAlmostEqual(pf.facing_yaw_to_blender(b, away=False), 180.0 - b)


class Direction(unittest.TestCase):
    def test_a_box_seen_from_14_degrees_off_its_rear(self):
        width, depth, phi = 1.6, 2.4, math.radians(14.0)
        # weak perspective: the rear face looks width*cos(phi) wide, the side face depth*sin(phi)
        rear_px, side_px = 100 * width * math.cos(phi), 100 * depth * math.sin(phi)
        self.assertAlmostEqual(pf.yaw_from_faces(rear_px, side_px, width, depth), 14.0, places=6)
        self.assertAlmostEqual(pf.yaw_from_faces(160.0, 0.0, width, depth), 0.0, places=9)
        with self.assertRaises(pf.FitError):
            pf.yaw_from_faces(0.0, 10.0, 1.0, 1.0)

    def test_the_yaw_recovered_from_real_projection_on_the_line_of_sight(self):
        cam = camera(pitch=0.0)
        phi = math.radians(14.0)
        w, d, h = 1.6, 2.4, 1.5
        cx, cy = 0.0, 150.0                          # on the camera's axis and far (weak perspective): the angle to the line of sight is the yaw itself
        a = (cx - w / 2 * math.cos(phi), cy + w / 2 * math.sin(phi))              # the rear face's two ends
        b = (cx + w / 2 * math.cos(phi), cy - w / 2 * math.sin(phi))
        c = (b[0] + d * math.sin(phi), b[1] + d * math.cos(phi))                  # the end of the side face
        px = lambda p: sunfit.pixel_of(cam, [[p[0], p[1], h]])[0]
        rear_w = abs(px(b)[0] - px(a)[0])
        side_w = abs(px(c)[0] - px(b)[0])
        self.assertAlmostEqual(pf.yaw_from_faces(rear_w, side_w, w, d), 14.0, delta=0.7)
        near = 30.0                                     # closer, the same box reads a few degrees low: the approximation needs distance
        a, b, c = [(p[0], p[1] - 150.0 + near) for p in (a, b, c)]
        rear_n, side_n = abs(px(b)[0] - px(a)[0]), abs(px(c)[0] - px(b)[0])
        self.assertLess(pf.yaw_from_faces(rear_n, side_n, w, d), 14.0 - 0.5)

    def test_off_axis_the_angle_is_to_the_line_of_sight_not_to_the_camera_axis(self):
        phi_to_sight = 14.0
        bearing = math.degrees(math.atan2(3.7, 14.2))
        heading_from_axis = phi_to_sight - bearing                                # how the box is turned against +y
        self.assertAlmostEqual(heading_from_axis, 14.0 - 14.6, delta=0.1)


class Fitting(unittest.TestCase):
    def observations(self, **kw):
        cam = camera(**kw)
        objs = [observe(cam, "machine", 3.0, 14.0, 2.55), observe(cam, "worker", -1.0, 42.0, 1.8), observe(cam, "post", 1.0, 6.0, 1.2),
                observe(cam, "tree", -3.0, 25.0, 3.0)]
        return {"size": [900, 1600], "objects": objs}

    def test_the_true_camera_is_recovered_from_objects_at_four_depths(self):
        r = pf.fit_camera(self.observations())
        self.assertAlmostEqual(r["fov_v"], TRUTH["fov"], delta=TRUTH["fov"] * 0.05)
        self.assertAlmostEqual(r["pitch"], TRUTH["pitch"], delta=0.8)
        self.assertAlmostEqual(r["height"], TRUTH["height"], delta=0.12)
        self.assertFalse(r["weak"])
        self.assertTrue(all(abs(o["error_pct"]) < 4 for o in r["objects"]))

    def test_a_little_pixel_noise_still_gives_a_close_camera(self):
        obs = self.observations()
        rng = np.random.default_rng(4)
        for o in obs["objects"]:
            o["foot"] = [v + rng.normal(0, 1.0) for v in o["foot"]]
            o["head"] = [v + rng.normal(0, 1.0) for v in o["head"]]
        r = pf.fit_camera(obs)
        self.assertAlmostEqual(r["fov_v"], TRUTH["fov"], delta=TRUTH["fov"] * 0.12)
        self.assertAlmostEqual(r["height"], TRUTH["height"], delta=0.35)

    def test_a_horizon_row_and_a_known_distance_also_constrain_it(self):
        cam = camera()
        a, b = sunfit.pixel_of(cam, [[0.0, 5.0, 0.0]])[0], sunfit.pixel_of(cam, [[1.85, 5.0, 0.0]])[0]
        obs = self.observations()
        obs["horizon_y"] = 800 + cam.focal_px * math.tan(math.radians(TRUTH["pitch"]))
        obs["known_distances"] = [{"a": [float(a[0]), float(a[1])], "b": [float(b[0]), float(b[1])], "metres": 1.85}]
        r = pf.fit_camera(obs)
        self.assertAlmostEqual(r["pitch"], TRUTH["pitch"], delta=0.5)

    def test_objects_at_one_depth_are_flagged_weak(self):
        cam = camera()
        obs = {"size": [900, 1600], "objects": [observe(cam, "a", 3.0, 14.0, 2.5), observe(cam, "b", -2.0, 15.0, 1.8)]}
        r = pf.fit_camera(obs)
        self.assertTrue(r["weak"])
        self.assertIn("prior", r["note"])

    def test_too_few_measurements_are_refused(self):
        with self.assertRaises(pf.FitError):
            pf.fit_camera({"size": [900, 1600], "objects": [observe(camera(), "a", 3.0, 14.0, 2.5)]})

    def test_the_summary_names_every_object(self):
        text = pf.summary(pf.fit_camera(self.observations()))
        for name in ("machine", "worker", "post", "tree"):
            self.assertIn(name, text)


class Blobs(unittest.TestCase):
    def picture(self, box, colour=(220, 160, 20)):
        img = np.full((200, 120, 3), (60, 55, 50), dtype=np.uint8)
        x0, y0, x1, y1 = box
        img[y0:y1, x0:x1] = colour
        return img

    def test_a_yellow_box_is_found_with_its_bbox_and_centre(self):
        b = pf.color_blob(self.picture((40, 60, 80, 120)), (35, 60))
        self.assertTrue(b["found"])
        self.assertEqual(b["bbox"], [40, 60, 79, 119])
        self.assertEqual((b["width"], b["height"]), (40, 60))
        self.assertAlmostEqual(b["centroid"][0], 59.5, places=1)

    def test_nothing_yellow_gives_found_false_and_a_window_limits_the_search(self):
        grey = np.full((50, 50, 3), 90, dtype=np.uint8)
        self.assertFalse(pf.color_blob(grey, (35, 60))["found"])
        img = self.picture((40, 60, 80, 120))
        self.assertFalse(pf.color_blob(img, (35, 60), window=(0, 0, 30, 30))["found"])
        self.assertTrue(pf.color_blob(img, (35, 60), window=(30, 50, 100, 150))["found"])

    def test_two_pictures_give_the_offset_and_the_size_ratios(self):
        a = pf.color_blob(self.picture((40, 60, 80, 120)), (35, 60))
        b = pf.color_blob(self.picture((50, 70, 110, 160)), (35, 60))          # shifted and 1.5 x 1.5 times as big
        r = pf.compare_blobs(a, b)
        self.assertTrue(r["comparable"])
        self.assertAlmostEqual(r["width_ratio"], 1.5, places=2)
        self.assertAlmostEqual(r["height_ratio"], 1.5, places=2)
        self.assertAlmostEqual(r["area_ratio"], 2.25, places=2)
        self.assertGreater(r["offset_distance_px"], 10.0)
        self.assertFalse(pf.compare_blobs(a, {"found": False})["comparable"])


class Landmarks(unittest.TestCase):
    def test_reprojection_error_of_a_perfect_and_a_shifted_landmark(self):
        cam = camera()
        world = [3.0, 14.0, 1.0]
        px = sunfit.pixel_of(cam, [world])[0]
        r = pf.reprojection_errors(cam, [{"name": "ok", "world": world, "pixel": [float(px[0]), float(px[1])]},
                                         {"name": "off", "world": world, "pixel": [float(px[0]) + 3, float(px[1]) + 4]},
                                         {"name": "behind", "world": [0, -9, 1.0], "pixel": [450, 800]}])
        by = {row["name"]: row for row in r["rows"]}
        self.assertAlmostEqual(by["ok"]["error_px"], 0.0, places=1)
        self.assertAlmostEqual(by["off"]["error_px"], 5.0, places=1)
        self.assertEqual(by["behind"]["error_px"], float("inf"))
        self.assertAlmostEqual(r["mean_px"], 2.5, places=1)                                    # the unusable one is left out of the mean


if __name__ == "__main__":
    unittest.main()
