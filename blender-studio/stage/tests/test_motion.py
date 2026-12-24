import json
import math
import os
import unittest

import _env
from stage import camera as cam
from stage import motion as mot
from stage import presets as pre
from stage import shot as shotmod

STYLES_FILE = _env.REPO_ROOT / "data" / "presets" / "motion-styles.json"
BASIS = "house choice, to be judged by eye"


def norm(v):
    return math.sqrt(sum(c * c for c in v))


def angle_between_deg(a, b):
    """Rotation angle between two 3x3 rotation matrices from R = A^T B. Uses atan2 of the sine (antisymmetric part)
    and cosine (trace) so small angles stay accurate; acos alone loses digits near zero."""
    r = [[sum(a[k][i] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    sin_t = 0.5 * norm((r[2][1] - r[1][2], r[0][2] - r[2][0], r[1][0] - r[0][1]))
    cos_t = 0.5 * (r[0][0] + r[1][1] + r[2][2] - 1.0)
    return math.degrees(math.atan2(sin_t, cos_t))


STEADY = {"allow_movement": True, "drift_cm_per_s": 0.5, "drift_direction_camera": [1.0, 0.0, 0.0], "noise_cm": 0.0, "noise_deg": 0.0}
HANDHELD = {"allow_movement": True, "noise_cm": 1.0, "noise_deg": 0.3, "noise_hz": [0.4, 2.5], "noise_terms": 3}


class Offsets(unittest.TestCase):
    def test_steady_drift_known_numbers(self):
        rows = mot.offsets(STEADY, 49, fps=24)
        self.assertEqual(rows[0]["offset_m"], (0.0, 0.0, 0.0))
        self.assertAlmostEqual(rows[24]["offset_m"][0], 0.005, places=12)   # 1 s at 0.5 cm/s
        self.assertAlmostEqual(rows[48]["offset_m"][0], 0.010, places=12)   # 2 s
        self.assertEqual(rows[48]["rot_deg"], (0.0, 0.0, 0.0))
        self.assertEqual([r["frame"] for r in rows][:3], [1, 2, 3])

    def test_steady_drift_never_exceeds_one_centimetre_per_second(self):
        rows = mot.offsets({**STEADY, "drift_cm_per_s": 1.0}, 241, fps=24)   # 10 s at the maximum rate
        for a, b in zip(rows, rows[1:]):
            speed = norm([q - p for p, q in zip(a["offset_m"], b["offset_m"])]) * 24 * 100   # cm per second
            self.assertLessEqual(speed, 1.0 + 1e-9)
        self.assertAlmostEqual(norm(rows[-1]["offset_m"]), 0.10, places=12)

    def test_steady_direction_is_normalised(self):
        rows = mot.offsets({**STEADY, "drift_direction_camera": [3.0, 4.0, 0.0]}, 25, fps=24)
        self.assertAlmostEqual(norm(rows[24]["offset_m"]), 0.005, places=12)
        self.assertAlmostEqual(rows[24]["offset_m"][0] / rows[24]["offset_m"][1], 0.75, places=9)

    def test_handheld_stays_inside_one_cm_and_point_three_degrees(self):
        rows = mot.offsets(HANDHELD, 2000, fps=24, seed=7)   # 83 seconds
        self.assertLessEqual(max(norm(r["offset_m"]) for r in rows), 0.01 + 1e-12)
        self.assertLessEqual(max(norm(r["rot_deg"]) for r in rows), 0.3 + 1e-12)
        # and it really moves: it reaches a good part of the bound
        self.assertGreater(max(norm(r["offset_m"]) for r in rows), 0.003)
        self.assertGreater(max(norm(r["rot_deg"]) for r in rows), 0.09)

    def test_handheld_is_deterministic_per_seed_and_differs_between_seeds(self):
        a, b, c = mot.offsets(HANDHELD, 50, seed=3), mot.offsets(HANDHELD, 50, seed=3), mot.offsets(HANDHELD, 50, seed=4)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_handheld_is_smooth_no_frame_jump_bigger_than_the_frequency_bound(self):
        # fastest channel 2.5 Hz at 24 fps: per-frame change of a unit sine <= 2*pi*2.5/24 = 0.654 of its amplitude
        rows = mot.offsets(HANDHELD, 500, fps=24, seed=2)
        amp = 0.01 / math.sqrt(3)
        for a, b in zip(rows, rows[1:]):
            for p, q in zip(a["offset_m"], b["offset_m"]):
                self.assertLessEqual(abs(q - p), amp * 2 * math.pi * 2.5 / 24 + 1e-12)

    def test_zero_style_gives_zero_offsets(self):
        rows = mot.offsets({"allow_movement": False, "drift_cm_per_s": 0.0, "noise_cm": 0.0, "noise_deg": 0.0}, 10)
        self.assertTrue(all(r["offset_m"] == (0.0, 0.0, 0.0) and r["rot_deg"] == (0.0, 0.0, 0.0) for r in rows))

    def test_rotation_angle_is_exactly_the_vector_norm(self):
        ident = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
        for v in [(0.1, 0.1, 0.1), (0.3, 0.0, 0.0), (0.0, -0.2, 0.2), (5.0, 3.0, -4.0)]:
            self.assertAlmostEqual(angle_between_deg(ident, mot.small_rotation_matrix(v)), norm(v), places=9)
        self.assertEqual(mot.small_rotation_matrix((0, 0, 0)), ident)

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            mot.offsets(STEADY, 0)
        with self.assertRaises(ValueError):
            mot.offsets(STEADY, 5, fps=0)


class Limits(unittest.TestCase):
    def test_drift_above_one_cm_per_second_is_refused(self):
        with self.assertRaises(ValueError):
            mot.validate_style("fast", {**STEADY, "drift_cm_per_s": 1.01})
        with self.assertRaises(ValueError):
            mot.validate_style("fast", {**STEADY, "drift_max_cm_per_s": 2.0})
        mot.validate_style("ok", {**STEADY, "drift_cm_per_s": 1.0})

    def test_noise_above_the_bounds_is_refused(self):
        with self.assertRaises(ValueError):
            mot.validate_style("big", {**HANDHELD, "noise_cm": 1.5})
        with self.assertRaises(ValueError):
            mot.validate_style("big", {**HANDHELD, "noise_deg": 0.31})
        with self.assertRaises(ValueError):
            mot.validate_style("bad", {**HANDHELD, "noise_hz": [3.0, 1.0]})

    def test_unknown_style(self):
        with self.assertRaises(KeyError):
            mot.style_from_preset("shaky", {"styles": mot.DEFAULT_STYLES})


class StylesFile(unittest.TestCase):
    def setUp(self):
        if not STYLES_FILE.is_file():
            self.skipTest("data\\presets\\motion-styles.json not present")
        self.data = json.loads(STYLES_FILE.read_text(encoding="utf-8"))

    def test_four_styles_with_basis_and_all_within_the_hard_limits(self):
        self.assertEqual(self.data["schema"], "bs.motion-styles.v1")
        self.assertEqual(set(self.data["styles"]), {"locked", "smooth", "steady", "handheld-subtle"})
        for name, spec in self.data["styles"].items():
            self.assertEqual(spec["basis"], BASIS, name)
            mot.validate_style(name, spec)

    def test_style_meanings(self):
        s = self.data["styles"]
        self.assertFalse(s["locked"]["allow_movement"])
        self.assertEqual(s["smooth"]["ease"], "in-out")
        self.assertEqual((s["smooth"]["noise_cm"], s["smooth"]["noise_deg"], s["smooth"]["drift_cm_per_s"]), (0.0, 0.0, 0.0))
        self.assertTrue(0 < s["steady"]["drift_cm_per_s"] <= 1.0)
        self.assertEqual((s["handheld-subtle"]["noise_cm"], s["handheld-subtle"]["noise_deg"]), (1.0, 0.3))


class MotionInShot(_env.TempCase):
    def setUp(self):
        super().setUp()
        self.root = _env.write_data_root(self.tmp / "data")
        styles = json.loads(STYLES_FILE.read_text(encoding="utf-8")) if STYLES_FILE.is_file() else {"styles": mot.DEFAULT_STYLES}
        (self.root / "presets" / "motion-styles.json").write_text(json.dumps(styles), encoding="utf-8")

    def plan(self, **kw):
        return shotmod.resolve_shot({"style": "test-style", **kw}, self.root)

    def test_default_has_no_motion_and_rows_carry_the_base_rotation(self):
        p = self.plan(movement="dolly-in", frames=3)
        self.assertIsNone(p["motion"])
        for row in p["frames"]:
            self.assertEqual(row["matrix"], p["camera"]["matrix"])
            self.assertNotIn("motion_offset_m", row)

    def test_locked_ignores_the_movement_and_says_so(self):
        p = self.plan(movement="dolly-in", frames=5, motion_style="locked")
        self.assertTrue(all(r["scale"] == 1.0 for r in p["frames"]))
        self.assertEqual(len({r["location"] for r in p["frames"]}), 1)
        self.assertEqual(p["movement"]["effective_id"], "static")
        self.assertTrue(any("allows no movement" in w for w in p["warnings"]))
        self.assertTrue(all(r["motion_offset_m"] == (0.0, 0.0, 0.0) for r in p["frames"]))

    def test_locked_with_static_has_no_warning(self):
        self.assertEqual(self.plan(motion_style="locked", frames=3)["warnings"], [])

    def test_smooth_forces_ease_in_out_on_a_linear_movement(self):
        cams = json.loads((self.root / "presets" / "cameras.json").read_text(encoding="utf-8"))
        cams["movements"]["dolly-in"]["ease"] = "linear"
        (self.root / "presets" / "cameras.json").write_text(json.dumps(cams), encoding="utf-8")
        linear = self.plan(movement="dolly-in", frames=5)
        smooth = self.plan(movement="dolly-in", frames=5, motion_style="smooth")
        self.assertAlmostEqual(linear["frames"][1]["scale"], 0.95, places=9)        # linear: 1 - 0.2 * 0.25
        self.assertAlmostEqual(smooth["frames"][1]["scale"], 0.96875, places=9)    # smoothstep(0.25) = 0.15625
        self.assertTrue(all(r["motion_offset_m"] == (0.0, 0.0, 0.0) and r["motion_rot_deg"] == (0.0, 0.0, 0.0) for r in smooth["frames"]))

    def test_smooth_has_no_jitter_so_locations_match_the_plain_eased_dolly(self):
        plain = self.plan(movement="dolly-in", frames=3)
        smooth = self.plan(movement="dolly-in", frames=3, motion_style="smooth")
        for a, b in zip(plain["frames"], smooth["frames"]):
            self.assertEqual(a["location"], b["location"])

    def test_steady_moves_half_a_centimetre_in_the_first_second(self):
        base = self.plan(frames=25)
        steady = self.plan(frames=25, motion_style="steady", fps=24)
        d0 = [steady["frames"][0]["location"][i] - base["frames"][0]["location"][i] for i in range(3)]
        d1 = [steady["frames"][24]["location"][i] - base["frames"][24]["location"][i] for i in range(3)]
        self.assertAlmostEqual(norm(d0), 0.0, places=12)
        self.assertAlmostEqual(norm(d1), 0.005, places=9)
        self.assertAlmostEqual(d1[0], 0.005, places=9)   # camera right axis at azimuth 0 is +X
        for row in steady["frames"]:
            self.assertEqual(row["matrix"], steady["camera"]["matrix"])   # drift moves the camera, it does not turn it

    def test_handheld_stays_within_bounds_in_world_terms(self):
        base = self.plan(frames=400)
        hh = self.plan(frames=400, motion_style="handheld-subtle", seed=5)
        for b, h in zip(base["frames"], hh["frames"]):
            self.assertLessEqual(norm([h["location"][i] - b["location"][i] for i in range(3)]), 0.01 + 1e-9)
            self.assertLessEqual(angle_between_deg(b["matrix"], h["matrix"]), 0.3 + 1e-4)
        self.assertGreater(max(angle_between_deg(b["matrix"], h["matrix"]) for b, h in zip(base["frames"], hh["frames"])), 0.05)

    def test_handheld_euler_matches_its_matrix(self):
        for row in self.plan(frames=20, motion_style="handheld-subtle")["frames"]:
            back = cam.euler_xyz_deg_to_matrix(row["rotation_euler_deg"])
            for r in range(3):
                for c in range(3):
                    self.assertAlmostEqual(back[r][c], row["matrix"][r][c], places=9)

    def test_unknown_style_raises_and_missing_file_falls_back(self):
        with self.assertRaises(KeyError):
            self.plan(motion_style="shaky")
        (self.root / "presets" / "motion-styles.json").unlink()
        p = self.plan(motion_style="steady", frames=2)
        self.assertEqual(p["sources"]["motion_styles"], pre.FALLBACK)


try:
    from test_blender import APPLY, BLENDER, run_blender
except Exception:  # pragma: no cover
    BLENDER = None


@unittest.skipUnless(BLENDER is not None and BLENDER.is_file() and not os.environ.get("STAGE_SKIP_BLENDER"), "Blender 5.2 not available")
class MotionInBlender(_env.TempCase):
    def test_handheld_frames_are_keyed_with_the_planned_rotation(self):
        data = _env.write_data_root(self.tmp / "data")
        styles = json.loads(STYLES_FILE.read_text(encoding="utf-8")) if STYLES_FILE.is_file() else {"styles": mot.DEFAULT_STYLES}
        (data / "presets" / "motion-styles.json").write_text(json.dumps(styles), encoding="utf-8")
        shot = {"schema": "bs.shot.v1", "id": "t", "style": "test-style", "shot_size": "MCU", "resolution": [160, 90], "samples": 1,
                "frames": 3, "motion_style": "handheld-subtle", "seed": 9}
        path = self.tmp / "shot.json"
        path.write_text(json.dumps(shot), encoding="utf-8")
        proc = run_blender(APPLY, ["--shot", path, "--out", self.tmp / "out", "--data-root", data])
        self.assertEqual(proc.returncode, 0, proc.stdout[-2500:] + proc.stderr[-1500:])
        rep = json.loads((self.tmp / "out" / "stage_report.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["motion"], {"style": "handheld-subtle", "fps": 24.0, "seed": 9})
        self.assertEqual(len(rep["frames"]), 3)
        for f in rep["frames"]:
            self.assertLess(f["camera_matrix_error_in_blender"], 1e-5)
            self.assertLessEqual(norm(f["motion_offset_m"]), 0.01 + 1e-12)
        self.assertNotEqual(rep["frames"][0]["motion_rot_deg"], rep["frames"][2]["motion_rot_deg"])


if __name__ == "__main__":
    unittest.main()
