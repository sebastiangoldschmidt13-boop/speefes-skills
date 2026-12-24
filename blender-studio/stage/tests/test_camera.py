import math
import unittest

import _env  # noqa: F401  (puts the repo root on sys.path)
from stage import camera as cam


def close(a, b, tol=1e-6):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


class FieldOfView(unittest.TestCase):
    def test_50mm_on_36mm_is_about_39_6_degrees(self):
        # By hand: atan(18 / 50) = atan(0.36) = 19.7989 degrees, doubled = 39.598.
        self.assertAlmostEqual(cam.hfov_from_lens(50, 36), 39.598, places=2)

    def test_vertical_fov_uses_sensor_height_at_16_9(self):
        h = cam.sensor_height_mm(36, (16, 9))
        self.assertAlmostEqual(h, 20.25)
        # 2 * atan(10.125 / 50) = 2 * 11.4458 = 22.8917
        self.assertAlmostEqual(cam.vfov_from_lens(50, h), 22.892, places=2)

    def test_wider_lens_wider_angle(self):
        self.assertGreater(cam.hfov_from_lens(16, 36), cam.hfov_from_lens(35, 36))
        self.assertGreater(cam.hfov_from_lens(35, 36), cam.hfov_from_lens(135, 36))

    def test_bad_input_raises(self):
        with self.assertRaises(ValueError):
            cam.fov_deg(0, 36)
        with self.assertRaises(ValueError):
            cam.fov_deg(50, -1)


class DistanceRule(unittest.TestCase):
    def test_known_value(self):
        # 1.8 m at fill 0.80, 50 mm, 36 mm wide sensor, 16:9: d = 1.8 * 50 / (0.80 * 20.25) = 5.5556 m
        self.assertAlmostEqual(cam.distance_for_shot(1.8, 0.80, 50, 36, (16, 9)), 5.5555556, places=5)

    def test_matches_the_addendum_formula_written_out(self):
        h, fill, f = 1.7, 0.55, 35
        vfov = 2 * math.atan((36 * 9 / 16) / (2 * f))
        expected = h / (fill * 2 * math.tan(vfov / 2))
        self.assertAlmostEqual(cam.distance_for_shot(h, fill, f, 36, (16, 9)), expected, places=9)

    def test_pinhole_projection_round_trip(self):
        # Independent check: project the subject's top and bottom through a pinhole camera at the computed distance.
        subject_h, fill, focal, sensor_w = 0.7, 0.80, 85, 36
        d = cam.distance_for_shot(subject_h, fill, focal, sensor_w, (16, 9))
        sensor_h = 20.25
        y_top, y_bottom = focal * (subject_h / 2) / d, focal * (-subject_h / 2) / d  # image-plane heights in mm
        self.assertAlmostEqual((y_top - y_bottom) / sensor_h, fill, places=9)
        self.assertAlmostEqual(cam.fill_at_distance(subject_h, d, focal, sensor_w), fill, places=9)

    def test_scaling_laws(self):
        base = cam.distance_for_shot(1.8, 0.5, 50, 36)
        self.assertAlmostEqual(cam.distance_for_shot(1.8, 0.5, 100, 36), 2 * base, places=9)   # twice the focal, twice as far
        self.assertAlmostEqual(cam.distance_for_shot(1.8, 0.25, 50, 36), 2 * base, places=9)   # half the fill, twice as far
        self.assertAlmostEqual(cam.distance_for_shot(3.6, 0.5, 50, 36), 2 * base, places=9)    # twice the subject, twice as far

    def test_aspect_changes_sensor_height(self):
        d169 = cam.distance_for_shot(1.8, 0.5, 50, 36, (16, 9))
        d43 = cam.distance_for_shot(1.8, 0.5, 50, 36, (4, 3))
        self.assertAlmostEqual(cam.sensor_height_mm(36, (4, 3)), 27.0)
        self.assertAlmostEqual(d43 / d169, 20.25 / 27.0, places=9)  # taller sensor, closer camera for the same fill

    def test_bad_input_raises(self):
        with self.assertRaises(ValueError):
            cam.distance_for_shot(0, 0.5, 50, 36)
        with self.assertRaises(ValueError):
            cam.distance_for_shot(1.8, 0, 50, 36)


# Shot-size numbers come from the fixture (the same cameras.json shape the stage reads); every expected value below is
# computed from the rule, framed height = subject height * framed_fraction, never typed in by hand.
MCU_FRAC = _env.CAMERAS["shot_sizes"]["MCU"]["framed_fraction"]
MCU_FILL = _env.CAMERAS["shot_sizes"]["MCU"]["subject_fill"]
SENSOR_H = 36 * 9 / 16   # 20.25 mm


class FramedRegion(unittest.TestCase):
    """An MCU frames head and chest: the distance rule gets the framed height, not the whole body."""

    def test_mcu_region_of_a_1_8_m_figure(self):
        r = cam.framed_region_for(1.8, MCU_FRAC)
        framed = 1.8 * MCU_FRAC
        self.assertAlmostEqual(r["height_m"], framed, places=9)
        self.assertAlmostEqual(r["top_z_m"], 1.8, places=9)
        self.assertAlmostEqual(r["bottom_z_m"], 1.8 - framed, places=9)
        self.assertAlmostEqual(r["centre_z_m"], 1.8 - framed / 2.0, places=9)

    def test_feet_height_moves_the_region(self):
        r = cam.framed_region_for(1.8, 0.35, base_z_m=0.5)
        framed = 1.8 * 0.35
        self.assertAlmostEqual(r["top_z_m"], 0.5 + 1.8, places=9)
        self.assertAlmostEqual(r["height_m"], framed, places=9)
        self.assertAlmostEqual(r["centre_z_m"], 0.5 + 1.8 - framed / 2.0, places=9)

    def test_whole_body_fraction_is_the_whole_subject(self):
        r = cam.framed_region_for(1.8, 1.0)
        self.assertEqual((r["height_m"], r["bottom_z_m"]), (1.8, 0.0))

    def test_bad_fraction_raises(self):
        for bad in (0, -0.1, 1.2):
            with self.assertRaises(ValueError):
                cam.framed_region_for(1.8, bad)
        with self.assertRaises(ValueError):
            cam.framed_region_for(0, 0.5)

    def test_headroom_when_centred(self):
        self.assertAlmostEqual(cam.headroom_when_centred(MCU_FILL), (1 - MCU_FILL) / 2, places=12)   # MCU
        self.assertAlmostEqual(cam.headroom_when_centred(1.00), 0.0, places=12)    # CU: the head touches the top
        self.assertAlmostEqual(cam.headroom_when_centred(0.55), 0.225, places=12)

    def test_mcu_distance_uses_the_framed_height(self):
        # d = framed height * focal / (fill * sensor height): the thin-lens form of the addendum rule
        focal = 35
        r = cam.framed_region_for(1.8, MCU_FRAC)
        want = r["height_m"] * focal / (MCU_FILL * SENSOR_H)
        self.assertAlmostEqual(cam.distance_for_shot(r["height_m"], MCU_FILL, focal, 36), want, places=9)
        # the whole body at the same fill needs 1/MCU_FRAC times the distance; the old 0.7 m region is a fixed 0.7 m height
        self.assertAlmostEqual(cam.distance_for_shot(1.8, MCU_FILL, focal, 36), want / MCU_FRAC, places=9)
        self.assertAlmostEqual(cam.distance_for_shot(0.7, MCU_FILL, focal, 36), 0.7 * focal / (MCU_FILL * SENSOR_H), places=9)

    def test_target_distance_adds_the_front_depth_along_the_view_axis(self):
        self.assertAlmostEqual(cam.target_distance(2.4, 0.27, 0.0), 2.4 + 0.27, places=9)
        self.assertAlmostEqual(cam.target_distance(2.4, 0.0, 40.0), 2.4, places=9)
        self.assertAlmostEqual(cam.target_distance(2.0, 0.4, 60.0), 2.2, places=9)   # cos 60 = 0.5
        self.assertAlmostEqual(cam.target_distance(2.0, -0.1, 0.0), 1.9, places=9)   # a leaning-back head: closer
        with self.assertRaises(ValueError):
            cam.target_distance(0, 0.2)

    def test_front_plane_rule_puts_the_head_top_at_the_headroom_by_pinhole_projection(self):
        # Independent check by projecting the front-top edge of a deep head through a pinhole camera.
        focal = 35.0
        r = cam.framed_region_for(1.8, MCU_FRAC)
        plane = cam.distance_for_shot(r["height_m"], MCU_FILL, focal, 36)
        front = 0.27
        d_target = cam.target_distance(plane, front)
        dz = r["top_z_m"] - r["centre_z_m"]                    # head top above the aim point: half the framed height
        y_mm = focal * dz / (d_target - front)                  # the front-top edge is `front` nearer than the aim point
        self.assertAlmostEqual(0.5 - y_mm / SENSOR_H, (1 - MCU_FILL) / 2, places=9)
        # without the correction (camera at the plane distance from the aim point) the same head top lands higher
        y_naive = focal * dz / (plane - front)
        self.assertLess(0.5 - y_naive / SENSOR_H, (1 - MCU_FILL) / 2 - 0.02)


class Placement(unittest.TestCase):
    def test_cardinal_positions(self):
        self.assertTrue(close(cam.camera_placement(0, 0, 5)["location"], (0, -5, 0)))
        self.assertTrue(close(cam.camera_placement(90, 0, 5)["location"], (5, 0, 0)))
        self.assertTrue(close(cam.camera_placement(180, 0, 5)["location"], (0, 5, 0)))
        self.assertTrue(close(cam.camera_placement(-90, 0, 5)["location"], (-5, 0, 0)))
        self.assertTrue(close(cam.camera_placement(0, 90, 5)["location"], (0, 0, 5)))

    def test_target_offsets_location(self):
        p = cam.camera_placement(0, 0, 4, target=(1, 2, 3))
        self.assertTrue(close(p["location"], (1, -2, 3)))

    def test_minus_z_axis_points_at_the_target(self):
        for az, el, d, tgt in [(0, 0, 5, (0, 0, 0)), (40, 35, 3, (0, 0, 1.4)), (-120, 10, 7, (1, 2, 3)),
                               (200, 60, 2, (0, 0, 0)), (15, 80, 4, (0, 0, 0)), (90, -20, 3, (0, 0, 1))]:
            p = cam.camera_placement(az, el, d, tgt)
            forward = cam.mat_vec(p["matrix"], (0, 0, -1))
            want = [(t - l) / d for t, l in zip(tgt, p["location"])]
            self.assertTrue(close(forward, want, 1e-9), (az, el, forward, want))

    def test_camera_is_not_rolled(self):
        for az, el in [(0, 0), (40, 35), (-120, 10), (15, 80)]:
            m = cam.camera_placement(az, el, 4, (0, 0, 1))["matrix"]
            right = cam.mat_vec(m, (1, 0, 0))
            up = cam.mat_vec(m, (0, 1, 0))
            self.assertAlmostEqual(right[2], 0.0, places=9)  # horizon stays level
            self.assertGreaterEqual(up[2], -1e-9)             # up stays up

    def test_rotation_is_orthonormal(self):
        m = cam.camera_placement(33, 22, 5)["matrix"]
        cols = [tuple(m[r][c] for r in range(3)) for c in range(3)]
        for i in range(3):
            self.assertAlmostEqual(sum(x * x for x in cols[i]), 1.0, places=9)
            for j in range(i + 1, 3):
                self.assertAlmostEqual(sum(a * b for a, b in zip(cols[i], cols[j])), 0.0, places=9)

    def test_known_blender_euler_values(self):
        # A Blender camera at rotation (90, 0, 0) sits on -Y looking along +Y; rotation (90, 0, 90) looks along -X.
        self.assertTrue(close(cam.camera_placement(0, 0, 5)["rotation_euler_deg"], (90, 0, 0), 1e-6))
        self.assertTrue(close(cam.camera_placement(90, 0, 5)["rotation_euler_deg"], (90, 0, 90), 1e-6))

    def test_euler_round_trip(self):
        for az, el in [(0, 0), (40, 35), (-120, 10), (15, 80), (200, -30)]:
            p = cam.camera_placement(az, el, 4, (0, 0, 1))
            back = cam.euler_xyz_deg_to_matrix(p["rotation_euler_deg"])
            for r in range(3):
                self.assertTrue(close(back[r], p["matrix"][r], 1e-9))

    def test_straight_down_does_not_fail(self):
        p = cam.camera_placement(0, 90, 5)
        forward = cam.mat_vec(p["matrix"], (0, 0, -1))
        self.assertTrue(close(forward, (0, 0, -1), 1e-9))

    def test_bad_distance_raises(self):
        with self.assertRaises(ValueError):
            cam.camera_placement(0, 0, 0)


class Composition(unittest.TestCase):
    def test_left_third_shift(self):
        # d = 5 m, 50 mm, 36 mm sensor: frame width = 5 * 36 / 50 = 3.6 m. Left third: (0.5 - 1/3) * 3.6 = 0.6 m.
        self.assertAlmostEqual(cam.thirds_offset(5, 50, 36, position_frac=1 / 3), 0.6, places=9)
        self.assertAlmostEqual(cam.thirds_offset(5, 50, 36, position_frac=2 / 3), -0.6, places=9)
        self.assertAlmostEqual(cam.thirds_offset(5, 50, 36, position_frac=0.5), 0.0, places=12)

    def test_shift_lands_the_subject_on_the_third_by_pinhole_projection(self):
        d, focal, sensor_w = 4.0, 85, 36
        shift = cam.thirds_offset(d, focal, sensor_w, position_frac=0.333)
        # aim moved right by `shift`, so the subject sits `shift` to the left of the view axis
        x_sensor = focal * (-shift) / d
        self.assertAlmostEqual(0.5 + x_sensor / sensor_w, 0.333, places=9)

    def test_vertical_upper_third(self):
        d, focal, sensor_w = 4.0, 85, 36
        shift = cam.thirds_offset(d, focal, sensor_w, position_frac=1 / 3, axis="y")
        self.assertLess(shift, 0)  # subject high in frame, so the aim point sits below it
        frame_h = cam.frame_size_at(d, focal, sensor_w)[1]
        self.assertAlmostEqual(shift, -(0.5 - 1 / 3) * frame_h, places=9)

    def test_bad_axis(self):
        with self.assertRaises(ValueError):
            cam.thirds_offset(5, 50, 36, axis="z")

    def test_headroom_aim(self):
        top, frame_h, headroom = 1.8, 0.875, 0.10
        aim = cam.aim_for_headroom(top, frame_h, headroom)
        self.assertAlmostEqual(aim, 1.45, places=9)
        frame_top = aim + frame_h / 2
        self.assertAlmostEqual((frame_top - top) / frame_h, headroom, places=9)

    def test_frame_size(self):
        w, h = cam.frame_size_at(5, 50, 36, (16, 9))
        self.assertAlmostEqual(w, 3.6)
        self.assertAlmostEqual(h, 2.025)


class Movement(unittest.TestCase):
    def test_static_is_constant(self):
        keys = cam.movement_keys("static", 5)
        self.assertEqual([k["frame"] for k in keys], [1, 2, 3, 4, 5])
        self.assertTrue(all(k["scale"] == 1.0 for k in keys))

    def test_dolly_in_three_frames_covers_the_whole_move(self):
        keys = cam.movement_keys("dolly-in", 3)
        self.assertEqual([k["frame"] for k in keys], [1, 2, 3])
        self.assertAlmostEqual(keys[0]["scale"], 1.0, places=9)
        self.assertAlmostEqual(keys[1]["scale"], 0.9, places=9)  # smoothstep(0.5) = 0.5
        self.assertAlmostEqual(keys[2]["scale"], 0.8, places=9)

    def test_dolly_in_48_frames_is_monotonic_and_eased(self):
        keys = cam.movement_keys("dolly-in", 48)
        scales = [k["scale"] for k in keys]
        self.assertTrue(all(a >= b for a, b in zip(scales, scales[1:])))
        self.assertAlmostEqual(scales[-1], 0.8, places=9)
        # ease in-out: the first step is smaller than a linear step would be
        self.assertLess(scales[0] - scales[1], 0.2 / 47)

    def test_single_frame_is_the_start(self):
        self.assertAlmostEqual(cam.movement_keys("dolly-in", 1)[0]["scale"], 1.0)

    def test_first_frame_offset(self):
        self.assertEqual(cam.movement_keys("dolly-in", 3, first_frame=101)[0]["frame"], 101)

    def test_custom_table_and_linear_ease(self):
        table = {"push": {"start_scale": 1.0, "end_scale": 0.5, "ease": "linear"}}
        self.assertAlmostEqual(cam.movement_keys("push", 3, table)[1]["scale"], 0.75, places=9)

    def test_errors(self):
        with self.assertRaises(KeyError):
            cam.movement_keys("whip-pan", 3)
        with self.assertRaises(ValueError):
            cam.movement_keys("static", 0)
        with self.assertRaises(ValueError):
            cam.ease(0.5, "bounce")

    def test_ease_curves(self):
        self.assertAlmostEqual(cam.ease(0.25, "in-out"), 0.15625)
        self.assertAlmostEqual(cam.ease(0.5, "in-out"), 0.5)
        self.assertAlmostEqual(cam.ease(0.5, "in"), 0.25)
        self.assertAlmostEqual(cam.ease(0.5, "out"), 0.75)


if __name__ == "__main__":
    unittest.main()
