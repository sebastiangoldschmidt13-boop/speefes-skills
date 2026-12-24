import json
import math
import os
import unittest

import _env
from stage import camera as cam
from stage import presets as pre
from stage import shot as shotmod

ANGLES_FILE = _env.REPO_ROOT / "data" / "presets" / "angles.json"
BASIS = "house choice, to be judged by eye"


def close(a, b, tol=1e-9):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


class Roll(unittest.TestCase):
    def test_zero_roll_is_identical_to_no_roll(self):
        a = cam.camera_placement(30, 10, 4, (0, 0, 1))
        b = cam.camera_placement(30, 10, 4, (0, 0, 1), roll_deg=0)
        self.assertEqual(a["matrix"], b["matrix"])

    def test_two_degree_roll_known_axes(self):
        p = cam.camera_placement(0, 0, 5, roll_deg=2)
        right = cam.mat_vec(p["matrix"], (1, 0, 0))
        up = cam.mat_vec(p["matrix"], (0, 1, 0))
        self.assertTrue(close(right, (math.cos(math.radians(2)), 0.0, math.sin(math.radians(2)))))   # (0.99939, 0, 0.03490)
        self.assertAlmostEqual(right[2], 0.0348995, places=6)
        self.assertAlmostEqual(up[2], 0.9993908, places=6)

    def test_roll_keeps_the_view_direction_and_position(self):
        flat = cam.camera_placement(40, 20, 3.5, (0, 0, 1.4))
        rolled = cam.camera_placement(40, 20, 3.5, (0, 0, 1.4), roll_deg=7)
        self.assertEqual(flat["location"], rolled["location"])
        self.assertTrue(close(cam.mat_vec(rolled["matrix"], (0, 0, -1)), flat["forward"]))

    def test_roll_tilts_the_horizon_clockwise_for_positive_values(self):
        right = cam.mat_vec(cam.camera_placement(0, 0, 5, roll_deg=3)["matrix"], (1, 0, 0))
        self.assertGreater(right[2], 0)   # right edge of the frame is raised
        right = cam.mat_vec(cam.camera_placement(0, 0, 5, roll_deg=-3)["matrix"], (1, 0, 0))
        self.assertLess(right[2], 0)

    def test_rolled_matrix_is_orthonormal_and_euler_round_trips(self):
        for az, el, roll in [(0, 0, 2), (35, 5, -3), (-120, 40, 10), (10, -15, 2)]:
            p = cam.camera_placement(az, el, 4, (0, 0, 1), roll_deg=roll)
            cols = [tuple(p["matrix"][r][c] for r in range(3)) for c in range(3)]
            for i in range(3):
                self.assertAlmostEqual(sum(x * x for x in cols[i]), 1.0, places=9)
                for j in range(i + 1, 3):
                    self.assertAlmostEqual(sum(a * b for a, b in zip(cols[i], cols[j])), 0.0, places=9)
            back = cam.euler_xyz_deg_to_matrix(p["rotation_euler_deg"])
            for r in range(3):
                self.assertTrue(close(back[r], p["matrix"][r], 1e-9))


class AnglesFile(unittest.TestCase):
    def setUp(self):
        if not ANGLES_FILE.is_file():
            self.skipTest("data\\presets\\angles.json not present")
        self.data = json.loads(ANGLES_FILE.read_text(encoding="utf-8"))

    def test_five_angles_each_with_the_stated_basis(self):
        self.assertEqual(self.data["schema"], "bs.angles.v1")
        self.assertEqual(set(self.data["angles"]), {"eye-level", "low-angle", "high-angle", "three-quarter", "dutch-small"})
        for name, spec in self.data["angles"].items():
            self.assertEqual(spec["basis"], BASIS, name)
            for key in ("azimuth_deg", "elevation_deg", "roll_deg"):
                self.assertIn(key, spec, name)

    def test_values_have_the_intended_meaning(self):
        a = self.data["angles"]
        self.assertEqual((a["eye-level"]["azimuth_deg"], a["eye-level"]["elevation_deg"], a["eye-level"]["roll_deg"]), (0, 0, 0))
        self.assertLess(a["low-angle"]["elevation_deg"], 0)
        self.assertGreater(a["high-angle"]["elevation_deg"], 0)
        self.assertNotEqual(a["three-quarter"]["azimuth_deg"], 0)
        self.assertTrue(0 < a["dutch-small"]["roll_deg"] <= 3)   # "very small"
        self.assertEqual(self.data["default"], "eye-level")

    def test_angle_from_preset(self):
        self.assertEqual(cam.angle_from_preset("low-angle", self.data), {"azimuth_deg": 0.0, "elevation_deg": -15.0, "roll_deg": 0.0})
        with self.assertRaises(KeyError):
            cam.angle_from_preset("worm-eye", self.data)


class AngleInShot(_env.TempCase):
    def setUp(self):
        super().setUp()
        self.root = _env.write_data_root(self.tmp / "data")
        angles = json.loads(ANGLES_FILE.read_text(encoding="utf-8")) if ANGLES_FILE.is_file() else pre._ANGLES
        (self.root / "presets" / "angles.json").write_text(json.dumps(angles), encoding="utf-8")

    def plan(self, **kw):
        return shotmod.resolve_shot({"style": "test-style", **kw}, self.root)

    def test_default_is_eye_level_and_equals_the_explicit_preset(self):
        default, explicit = self.plan(), self.plan(angle="eye-level")
        self.assertEqual(default["camera"]["angle"], "eye-level")
        self.assertEqual((default["camera"]["azimuth_deg"], default["camera"]["elevation_deg"], default["camera"]["roll_deg"]), (0.0, 0.0, 0.0))
        self.assertEqual(default["camera"]["location"], explicit["camera"]["location"])
        self.assertEqual(default["camera"]["matrix"], explicit["camera"]["matrix"])
        self.assertAlmostEqual(default["camera"]["location"][0], 0.0, places=12)   # square on, in front

    def test_low_angle_puts_the_camera_below_the_aim_point_by_distance_times_sin_15(self):
        c = self.plan(angle="low-angle")["camera"]
        self.assertEqual(c["elevation_deg"], -15.0)
        self.assertAlmostEqual(c["location"][2] - c["target"][2], -c["distance_m"] * math.sin(math.radians(15)), places=9)
        forward = cam.mat_vec(c["matrix"], (0, 0, -1))
        self.assertGreater(forward[2], 0)   # looking up

    def test_high_angle_puts_the_camera_above_by_distance_times_sin_25(self):
        c = self.plan(angle="high-angle")["camera"]
        self.assertAlmostEqual(c["location"][2] - c["target"][2], c["distance_m"] * math.sin(math.radians(25)), places=9)
        self.assertLess(cam.mat_vec(c["matrix"], (0, 0, -1))[2], 0)   # looking down

    def test_three_quarter_swings_the_camera_35_degrees_toward_plus_x(self):
        c = self.plan(angle="three-quarter")["camera"]
        self.assertAlmostEqual(c["location"][0] - c["target"][0], c["distance_m"] * math.sin(math.radians(35)), places=9)
        self.assertAlmostEqual(c["location"][1] - c["target"][1], -c["distance_m"] * math.cos(math.radians(35)), places=9)

    def test_dutch_small_rolls_two_degrees_and_keeps_position_of_eye_level(self):
        d, e = self.plan(angle="dutch-small")["camera"], self.plan()["camera"]
        self.assertEqual(d["roll_deg"], 2.0)
        self.assertEqual(d["location"], e["location"])
        right = cam.mat_vec(d["matrix"], (1, 0, 0))
        self.assertAlmostEqual(right[2], math.sin(math.radians(2)), places=9)

    def test_explicit_camera_fields_win_over_the_preset(self):
        c = self.plan(angle="low-angle", camera={"elevation_deg": 5, "roll_deg": 1})["camera"]
        self.assertEqual((c["elevation_deg"], c["roll_deg"]), (5.0, 1.0))
        self.assertEqual(c["angle"], "low-angle")

    def test_unknown_angle_raises(self):
        with self.assertRaises(KeyError):
            self.plan(angle="worm-eye")

    def test_missing_file_falls_back_to_the_inline_copy_and_says_so(self):
        (self.root / "presets" / "angles.json").unlink()
        p = self.plan(angle="low-angle")
        self.assertEqual(p["sources"]["angles"], pre.FALLBACK)
        self.assertEqual(p["camera"]["elevation_deg"], -15.0)

    def test_angles_do_not_change_distance(self):
        base = self.plan()["camera"]["plane_distance_m"]
        for name in ("low-angle", "high-angle", "three-quarter", "dutch-small"):
            self.assertAlmostEqual(self.plan(angle=name)["camera"]["plane_distance_m"], base, places=9)


try:
    from test_blender import APPLY, BLENDER, run_blender
except Exception:  # pragma: no cover
    BLENDER = None


@unittest.skipUnless(BLENDER is not None and BLENDER.is_file() and not os.environ.get("STAGE_SKIP_BLENDER"), "Blender 5.2 not available")
class AngleInBlender(_env.TempCase):
    def test_rolled_low_angle_camera_matches_the_python_matrix(self):
        data = _env.write_data_root(self.tmp / "data")
        shot = {"schema": "bs.shot.v1", "id": "t", "style": "test-style", "shot_size": "MCU", "resolution": [160, 90], "samples": 1,
                "angle": "low-angle", "camera": {"roll_deg": 2.0}}
        path = self.tmp / "shot.json"
        path.write_text(json.dumps(shot), encoding="utf-8")
        proc = run_blender(APPLY, ["--shot", path, "--out", self.tmp / "out", "--data-root", data])
        self.assertEqual(proc.returncode, 0, proc.stdout[-2500:] + proc.stderr[-1500:])
        rep = json.loads((self.tmp / "out" / "stage_report.json").read_text(encoding="utf-8"))
        self.assertLess(rep["look_at_matrix_max_error"]["camera"], 1e-5)
        self.assertEqual(rep["camera"]["angle"], "low-angle")
        self.assertEqual(rep["camera"]["roll_deg"], 2.0)


if __name__ == "__main__":
    unittest.main()
