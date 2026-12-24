import json
import math
import tempfile
import unittest
from pathlib import Path

import _env  # noqa: F401

from bfs import curves
from bfs.curves import CurveError


def mouth(frames=24, jaw=None, fps=24):
    return {"schema": "bfs.anim-curve.v1", "fps": fps, "frames": frames, "duration_s": frames / fps,
            "jaw_open": jaw if jaw is not None else [0.0] * frames, "round": [0.0] * frames,
            "source": "x.wav", "backend": "sapi"}


def idle(frames=48, fps=24, blinks=(), yaw=None, pitch=None, breath=None):
    return {"schema": "bfs.idle.v1", "fps": fps, "frames": frames,
            "breath": breath if breath is not None else [0.0] * frames,
            "head_yaw_deg": yaw if yaw is not None else [0.0] * frames,
            "head_pitch_deg": pitch if pitch is not None else [0.0] * frames,
            "blinks": list(blinks), "seed": 1}


class Validation(unittest.TestCase):
    def test_good_files_pass(self):
        self.assertEqual(curves.validate_mouth(mouth())["frames"], 24)
        self.assertEqual(curves.validate_idle(idle(blinks=[5, 30]))["blinks"], [5, 30])

    def test_bad_schema_and_lengths(self):
        m = mouth()
        m["schema"] = "other"
        with self.assertRaises(CurveError):
            curves.validate_mouth(m)
        with self.assertRaises(CurveError):
            curves.validate_mouth(mouth(jaw=[0.0] * 3))
        with self.assertRaises(CurveError):
            curves.validate_mouth(mouth(jaw=["x"] * 24))
        with self.assertRaises(CurveError):
            curves.validate_idle(idle(yaw=[0.0] * 5))
        bad = idle()
        bad["blinks"] = [-1]
        with self.assertRaises(CurveError):
            curves.validate_idle(bad)
        zero = mouth()
        zero["fps"] = 0
        with self.assertRaises(CurveError):
            curves.validate_mouth(zero)
        with self.assertRaises(CurveError):
            curves.validate_mouth([1, 2])

    def test_blinks_past_the_end_are_dropped_and_sorted(self):
        v = curves.validate_idle(idle(frames=48, blinks=[40, 10, 10, 99]))
        self.assertEqual(v["blinks"], [10, 40])

    def test_load_json_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.json"
            p.write_text(json.dumps(mouth()), encoding="utf-8")
            self.assertEqual(curves.load_json(p)["schema"], curves.MOUTH_SCHEMA)


class Maths(unittest.TestCase):
    def test_jaw_angles_scale_and_clamp(self):
        angles = curves.jaw_angles(mouth(frames=4, jaw=[0.0, 0.5, 1.0, 1.7]), jaw_max_deg=20)
        self.assertEqual(angles, [0.0, 10.0, 20.0, 20.0])
        self.assertEqual(curves.jaw_angles(mouth(frames=2, jaw=[-0.5, 0.25]), jaw_max_deg=40), [0.0, 10.0])

    def test_head_angles(self):
        yaw, pitch = curves.head_angles(idle(frames=3, yaw=[1, 2, 3], pitch=[0, -1, 1]), 2.0, 0.5)
        self.assertEqual(yaw, [2.0, 4.0, 6.0])
        self.assertEqual(pitch, [0.0, -0.5, 0.5])

    def test_blink_keys_shape(self):
        keys = curves.blink_keys([10], 48)
        self.assertEqual(keys, [(8, 0.0), (10, 1.0), (11, 1.0), (14, 0.0)])

    def test_blink_keys_clip_and_merge(self):
        keys = dict(curves.blink_keys([0, 3], 20))
        self.assertEqual(keys[0], 1.0)             # clipped pre-key at 0 loses to the closed key
        self.assertEqual(keys[3], 1.0)
        late = curves.blink_keys([19], 20)
        self.assertTrue(all(0 <= f <= 19 for f, _ in late))

    def test_to_scene_frame(self):
        self.assertEqual(curves.to_scene_frame(0, 24, 24, 1), 1)
        self.assertEqual(curves.to_scene_frame(24, 24, 24, 101), 125)
        self.assertEqual(curves.to_scene_frame(24, 24, 30, 1), 31)       # resampled to 30 fps
        self.assertEqual(curves.to_scene_frame(12, 24, 12, 1), 7)

    def test_keep_indices_straight_line_keeps_ends_only(self):
        self.assertEqual(curves.keep_indices([0, 1, 2, 3, 4], 0.01), [0, 4])
        self.assertEqual(curves.keep_indices([5.0], 0.1), [0])
        self.assertEqual(curves.keep_indices([], 0.1), [])

    def test_keep_indices_error_is_bounded(self):
        vals = [10 * math.sin(i / 6.0) for i in range(120)]
        eps = 0.3
        idx = curves.keep_indices(vals, eps)
        self.assertLess(len(idx), len(vals))
        for a, b in zip(idx, idx[1:]):
            for i in range(a, b + 1):
                t = (i - a) / (b - a)
                lerp = vals[a] + (vals[b] - vals[a]) * t
                self.assertLessEqual(abs(vals[i] - lerp), eps + 1e-9)

    def test_keys_from_values(self):
        keys = curves.keys_from_values([0, 0, 10, 0, 0], 24, 24, start_frame=5, eps=0.1)
        self.assertEqual(keys[0], (5, 0))
        self.assertIn((7, 10), keys)
        self.assertEqual(keys[-1], (9, 0))


class JawCap(unittest.TestCase):
    """The jaw ceiling (apply_curves --max-jaw-deg, default 8 degrees): no curve can pass it."""

    def test_default_ceiling_is_eight_degrees(self):
        self.assertEqual(curves.DEFAULT_MAX_JAW_DEG, 8.0)

    def test_effective_scale_is_the_smaller_of_the_two(self):
        self.assertEqual(curves.effective_jaw_max(22.0, 8.0), 8.0)
        self.assertEqual(curves.effective_jaw_max(5.0, 8.0), 5.0)
        self.assertEqual(curves.effective_jaw_max(22.0, None), 22.0)
        self.assertEqual(curves.effective_jaw_max(22.0, 0.0), 0.0)

    def test_negative_ceiling_is_refused(self):
        with self.assertRaises(CurveError):
            curves.effective_jaw_max(22.0, -1.0)
        with self.assertRaises(CurveError):
            curves.cap_jaw([1.0], -0.1)

    def test_cap_jaw_clamps_both_sides(self):
        self.assertEqual(curves.cap_jaw([-3.0, 0.0, 4.0, 8.0, 8.5, 90.0], 8.0), [0.0, 0.0, 4.0, 8.0, 8.0, 8.0])

    def test_no_mouth_curve_can_open_past_the_ceiling(self):
        wild = [0.0, 0.5, 1.0, 1.7, 5.0, 1e9]      # jaw_open far outside 0..1
        for jaw_max in (8.0, 22.0, 40.0, 1000.0):
            angles = curves.jaw_angles(mouth(frames=6, jaw=wild), jaw_max_deg=jaw_max, max_jaw_deg=8.0)
            self.assertLessEqual(max(angles), 8.0, jaw_max)
            self.assertGreaterEqual(min(angles), 0.0)

    def test_ceiling_keeps_the_shape_of_the_curve(self):
        angles = curves.jaw_angles(mouth(frames=3, jaw=[0.0, 0.5, 1.0]), jaw_max_deg=22.0, max_jaw_deg=8.0)
        self.assertEqual(angles, [0.0, 4.0, 8.0])           # scaled, not clipped: 0.5 is still half of 1.0

    def test_without_a_ceiling_the_old_behaviour_stays(self):
        angles = curves.jaw_angles(mouth(frames=3, jaw=[0.0, 0.5, 1.0]), jaw_max_deg=22.0)
        self.assertEqual(angles, [0.0, 11.0, 22.0])

    def test_the_pilot_peak_would_have_been_21_degrees_and_is_now_8(self):
        # PILOT_SC01_SH010 frame 8: jaw_open 0.967 at 22 degrees per 1.0 gave 21.27; the ceiling brings it under 8
        peak = curves.jaw_angles(mouth(frames=1, jaw=[0.967]), jaw_max_deg=22.0)[0]
        self.assertAlmostEqual(peak, 21.274, places=3)
        capped = curves.jaw_angles(mouth(frames=1, jaw=[0.967]), jaw_max_deg=22.0, max_jaw_deg=curves.DEFAULT_MAX_JAW_DEG)[0]
        self.assertLessEqual(capped, 8.0)
        self.assertAlmostEqual(capped, 7.736, places=3)

    def test_plan_applies_the_ceiling_to_the_keys(self):
        jaw = [0.0] * 10 + [1.0] * 4 + [0.0] * 10
        p = curves.plan(mouth(24, jaw), None, scene_fps=24, jaw_max_deg=40, max_jaw_deg=8.0)
        self.assertEqual(max(v for _, v in p["jaw"]), 8.0)
        self.assertLessEqual(max(v for _, v in p["jaw"]), 8.0)
        # keys are still found at the same frames as without the ceiling: only the height changes
        free = curves.plan(mouth(24, jaw), None, scene_fps=24, jaw_max_deg=40)
        self.assertEqual([f for f, _ in p["jaw"]], [f for f, _ in free["jaw"]])
        self.assertEqual(max(v for _, v in free["jaw"]), 40.0)

    def test_plan_ceiling_zero_freezes_the_jaw(self):
        p = curves.plan(mouth(24, [1.0] * 24), None, jaw_max_deg=22, max_jaw_deg=0.0)
        self.assertTrue(all(v == 0.0 for _, v in p["jaw"]))


class MouthStrip(unittest.TestCase):
    """Blocky base: the mouth value (jaw_open, 0..1) maps to a strip height in metres, clamped. House numbers."""

    def test_the_two_house_numbers(self):
        self.assertEqual(curves.MOUTH_OPEN_H_M, 0.04)           # the owner's "about 0.04 m at the peak"
        self.assertEqual(curves.MOUTH_CLOSED_H_M, 0.008)        # a thin closed line, this build's own choice
        self.assertLess(curves.MOUTH_CLOSED_H_M, curves.MOUTH_OPEN_H_M)

    def test_closed_open_and_the_middle(self):
        self.assertEqual(curves.mouth_strip_height_m(0.0), curves.MOUTH_CLOSED_H_M)
        self.assertAlmostEqual(curves.mouth_strip_height_m(1.0), 0.04, places=12)
        self.assertAlmostEqual(curves.mouth_strip_height_m(0.5), 0.024, places=12)
        self.assertAlmostEqual(curves.mouth_strip_height_m(0.967), 0.008 + 0.967 * 0.032, places=12)   # the pilot's peak

    def test_clamped_to_the_range_whatever_the_curve_says(self):
        lo, hi = curves.MOUTH_CLOSED_H_M, curves.MOUTH_OPEN_H_M
        for wild in (-5.0, -1e-9, 1.0000001, 1.7, 5.0, 1e9, float("inf")):
            h = curves.mouth_strip_height_m(wild)
            self.assertGreaterEqual(h, lo, wild)
            self.assertLessEqual(h, hi, wild)
        self.assertEqual(curves.mouth_strip_height_m(-3.0), lo)
        self.assertEqual(curves.mouth_strip_height_m(9.0), hi)

    def test_monotone_and_whole_numbers_work(self):
        hs = [curves.mouth_strip_height_m(i / 20.0) for i in range(21)]
        self.assertEqual(hs, sorted(hs))
        self.assertEqual(curves.mouth_strip_height_m(1), curves.mouth_strip_height_m(1.0))

    def test_bad_input_is_refused(self):
        for bad in (float("nan"), "0.5", None, True):
            with self.assertRaises(CurveError):
                curves.mouth_strip_height_m(bad)
        with self.assertRaises(CurveError):
            curves.mouth_strip_height_m(0.5, closed_m=0.05, open_m=0.04)
        with self.assertRaises(CurveError):
            curves.mouth_strip_height_m(0.5, closed_m=-0.01, open_m=0.04)

    def test_the_inverse_round_trips_and_clamps(self):
        for v in (0.0, 0.25, 0.5, 0.967, 1.0):
            self.assertAlmostEqual(curves.mouth_open_value(curves.mouth_strip_height_m(v)), v, places=12)
        self.assertEqual(curves.mouth_open_value(0.0), 0.0)
        self.assertEqual(curves.mouth_open_value(1.0), 1.0)
        with self.assertRaises(CurveError):
            curves.mouth_open_value(0.02, closed_m=0.04, open_m=0.04)

    def test_per_frame_heights_from_a_mouth_curve(self):
        hs = curves.mouth_strip_heights(mouth(frames=4, jaw=[0.0, 0.5, 1.0, 1.7]))
        self.assertEqual(len(hs), 4)
        self.assertEqual(hs[0], curves.MOUTH_CLOSED_H_M)
        self.assertAlmostEqual(hs[1], 0.024, places=12)
        self.assertEqual(hs[2], hs[3])                          # 1.7 is clamped to 1.0
        self.assertLessEqual(max(hs), curves.MOUTH_OPEN_H_M + 1e-12)

    def test_the_strip_never_depends_on_the_jaw_degree_ceiling(self):
        # the shape key value that apply_curves keys is deg / effective scale, i.e. jaw_open itself
        for jaw_max, ceiling in ((22.0, 8.0), (40.0, 8.0), (5.0, 8.0)):
            scale = curves.effective_jaw_max(jaw_max, ceiling)
            degs = curves.jaw_angles(mouth(frames=3, jaw=[0.0, 0.5, 1.0]), jaw_max_deg=jaw_max, max_jaw_deg=ceiling)
            self.assertEqual([d / scale for d in degs], [0.0, 0.5, 1.0])


class Plan(unittest.TestCase):
    def test_plan_from_both_files(self):
        jaw = [0.0] * 10 + [1.0] * 4 + [0.0] * 10
        p = curves.plan(mouth(24, jaw), idle(48, blinks=[12], yaw=[float(i) for i in range(48)]),
                        scene_fps=24, start_frame=1, jaw_max_deg=20)
        self.assertEqual(max(v for _, v in p["jaw"]), 20.0)
        self.assertEqual(p["jaw"][0][0], 1)
        self.assertEqual(p["head_yaw"][0], (1, 0.0))
        self.assertEqual(p["head_yaw"][-1][0], 48)
        self.assertTrue(any(v == 1.0 for _, v in p["blink"]))
        self.assertEqual(p["end_frame"], 48)

    def test_plan_with_only_mouth_or_only_idle(self):
        only_mouth = curves.plan(mouth(24, [0.5] * 24))
        self.assertEqual(only_mouth["blink"], [])
        self.assertEqual(only_mouth["head_yaw"], [])
        only_idle = curves.plan(None, idle(30, blinks=[5]))
        self.assertEqual(only_idle["jaw"], [])
        self.assertTrue(only_idle["blink"])

    def test_plan_retimes_to_scene_fps(self):
        p = curves.plan(mouth(24, [0.0] * 12 + [1.0] * 12, fps=24), None, scene_fps=48, start_frame=1)
        self.assertEqual(p["jaw"][-1][0], 1 + 23 * 2)

    def test_plan_start_frame_offset(self):
        p = curves.plan(mouth(24, [1.0] * 24), None, scene_fps=24, start_frame=101)
        self.assertEqual(p["jaw"][0][0], 101)

    def test_empty_plan(self):
        p = curves.plan(None, None, start_frame=7)
        self.assertEqual(p["end_frame"], 7)
        self.assertEqual(p["jaw"], [])


if __name__ == "__main__":
    unittest.main()
