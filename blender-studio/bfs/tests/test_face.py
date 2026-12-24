"""bfs.face (pure maths: curve value to eye rotation and lid scale), the bs.* curve contract with voicelab.gaze,
bfs.face_proof (measuring), and one real headless run: build the face-rig blocky base, key it, measure the evaluated mesh."""

import json
import math
import unittest
from pathlib import Path

import _env  # noqa: F401

import numpy as np

from bfs import blender_run, characters, curves, face, face_proof, paths, rigcheck
from voicelab import gaze

BLENDER_OK = paths.blender_exe().is_file()
APPLY_FACE = Path(__file__).resolve().parents[1] / "blender" / "apply_face.py"


def face_bundle(frames=12, fps=24, yaw=None, pitch=None, lid=None, jaw=None):
    out = {"schema": face.FACE_SCHEMA, "fps": fps, "frames": frames, "gaze": None, "blink": None, "mouth": None}
    if yaw is not None:
        out["gaze"] = {"schema": face.GAZE_SCHEMA, "fps": fps, "frames": frames, "yaw_deg": yaw, "pitch_deg": pitch}
    if lid is not None:
        out["blink"] = {"schema": face.BLINK_SCHEMA, "fps": fps, "frames": frames, "lid_scale": lid}
    if jaw is not None:
        out["mouth"] = {"schema": curves.MOUTH_SCHEMA, "fps": fps, "frames": frames, "jaw_open": jaw}
    return out


class GazeMapping(unittest.TestCase):
    def test_signs_follow_the_curves_convention(self):
        # yaw positive = the character's left (+X): rotate the forward vector (0,-1,0) about +Z by the yaw
        (ax, ang), (ax2, ang2) = face.gaze_rotation(2.0, 0.0)
        self.assertEqual((ax, ax2), ("Z", "X"))
        self.assertAlmostEqual(math.degrees(ang), 2.0)
        self.assertAlmostEqual(ang2, 0.0)
        x = -math.sin(ang) * -1.0                     # x of R_z(ang) applied to (0,-1,0)
        self.assertGreater(x, 0.0)
        # pitch positive = up: the X rotation is NEGATIVE (a positive X rotation of -Y looks down)
        self.assertAlmostEqual(math.degrees(face.gaze_rotation(0.0, 1.5)[1][1]), -1.5)

    def test_caps_and_scale(self):
        yaw, pitch = face.clamp_gaze(40.0, -40.0)
        self.assertEqual((yaw, pitch), (face.GAZE_YAW_MAX_DEG, -face.GAZE_PITCH_MAX_DEG))
        self.assertEqual(face.clamp_gaze(3.0, 1.0, scale=0.5), (1.5, 0.5))
        self.assertEqual(face.clamp_gaze(3.0, 1.0, scale=0.0), (0.0, 0.0))
        self.assertEqual(face.clamp_gaze(3.0, 1.0, yaw_max=2.0, pitch_max=0.5), (2.0, 0.5))
        with self.assertRaises(face.FaceError):
            face.clamp_gaze(float("nan"), 0.0)
        with self.assertRaises(face.FaceError):
            face.clamp_gaze(1.0, 1.0, scale=-1.0)

    def test_eye_shift_follows_the_pivot_depth(self):
        dx, dz = face.eye_shift_m(4.0, 2.0)
        self.assertAlmostEqual(dx, face.EYE_PIVOT_DEPTH_M * math.sin(math.radians(4.0)), places=9)
        self.assertAlmostEqual(dz, face.EYE_PIVOT_DEPTH_M * math.sin(math.radians(2.0)), places=9)
        self.assertGreater(dx, 0.010)         # 4 degrees slides the block about a centimetre
        self.assertLess(dx, 0.011)
        self.assertEqual(face.eye_shift_m(0.0, 0.0), (0.0, 0.0))
        self.assertLess(face.eye_shift_m(-4.0, 0.0)[0], 0.0)


class LidMapping(unittest.TestCase):
    def test_endpoints_and_linearity(self):
        c = 19.55
        self.assertEqual(face.lid_bone_scale(0.0, c), 1.0)            # open = the rest scale
        self.assertAlmostEqual(face.lid_bone_scale(1.0, c), c)
        self.assertAlmostEqual(face.lid_bone_scale(0.5, c), 1.0 + 0.5 * (c - 1.0))
        self.assertEqual(face.lid_bone_scale(-3.0, c), 1.0)           # clamped
        self.assertAlmostEqual(face.lid_bone_scale(7.0, c), c)
        vals = [face.lid_bone_scale(i / 10.0, c) for i in range(11)]
        steps = [b - a for a, b in zip(vals, vals[1:])]
        self.assertTrue(all(abs(s - steps[0]) < 1e-9 for s in steps))  # a straight ramp in lid_scale is a straight ramp in scale
        for bad in (float("nan"), None, "1", True):
            with self.assertRaises(face.FaceError):
                face.lid_bone_scale(bad, c)

    def test_round_trip(self):
        for v in (0.0, 0.25, 0.8, 1.0):
            self.assertAlmostEqual(face.lid_scale_from_bone_scale(face.lid_bone_scale(v, 12.0), 12.0), v)

    def test_closed_scale_covers_the_eye(self):
        eye_h = 0.07875
        c = face.lid_closed_scale(eye_h)
        closed_h = face.LID_THIN_H_M * c
        self.assertAlmostEqual(closed_h, face.LID_REST_GAP_M + face.LID_THIN_H_M + eye_h + face.LID_OVER_BOTTOM_M)
        self.assertAlmostEqual(c, 19.55, places=2)
        # at rest the lid sits above the eye with room for 2 degrees of pitch up (5.2 mm)
        self.assertGreater(face.LID_REST_GAP_M, face.eye_shift_m(0.0, face.GAZE_PITCH_MAX_DEG)[1])
        self.assertGreater(face.LID_OVER_BOTTOM_M, face.eye_shift_m(0.0, face.GAZE_PITCH_MAX_DEG)[1])
        self.assertGreater(face.LID_SIDE_M, face.eye_shift_m(face.GAZE_YAW_MAX_DEG, 0.0)[0])
        with self.assertRaises(face.FaceError):
            face.lid_closed_scale(0.0)


class Validation(unittest.TestCase):
    def test_wrong_schema_and_lengths(self):
        good = face_bundle(yaw=[0.0] * 12, pitch=[0.0] * 12)
        face.validate_face(good)
        bad = json.loads(json.dumps(good))
        bad["gaze"]["yaw_deg"] = [0.0] * 11
        with self.assertRaises(curves.CurveError):
            face.validate_face(bad)
        bad = json.loads(json.dumps(good))
        bad["schema"] = "bs.gaze.v1"
        with self.assertRaises(curves.CurveError):
            face.validate_face(bad)
        with self.assertRaises(curves.CurveError):
            face.validate_face(face_bundle())                          # nothing in it
        with self.assertRaises(curves.CurveError):
            face.validate_face(face_bundle(lid=[0.0] * 11 + [1.5]))    # lid_scale above 1

    def test_voicelab_output_passes_the_bfs_validators(self):
        g = gaze.gaze_curve(frames=48, seed=3)
        b = gaze.blink_curve(frames=48, seed=3)
        self.assertEqual((g["schema"], b["schema"], gaze.FACE_SCHEMA), (face.GAZE_SCHEMA, face.BLINK_SCHEMA, face.FACE_SCHEMA))
        face.validate_gaze(g)
        face.validate_blink(b)
        mouth = {"schema": curves.MOUTH_SCHEMA, "fps": 24, "frames": 10, "jaw_open": [0.0] * 5 + [0.8] * 5, "round": [0.0] * 10}
        bundle = gaze.face_bundle(g, b, gaze.fit_mouth(mouth, 48, 20))
        res = face.validate_face(bundle)
        self.assertEqual(res["frames"], 48)
        self.assertEqual(len(res["mouth"]["jaw_open"]), 48)


class Plan(unittest.TestCase):
    def test_time_mapping_and_values(self):
        n = 12
        yaw = [0.0] * 4 + [1.0, 2.0, 3.0, 4.0] + [4.0] * 4
        pitch = [0.0] * n
        lid = [0.0] * 3 + [0.5, 1.0, 1.0, 0.5] + [0.0] * 5
        jaw = [0.0] * 6 + [0.5] * 6
        p = face.plan(face_bundle(n, 24, yaw, pitch, lid, jaw), scene_fps=24.0, start_frame=1, closed_scale=11.0)
        # curve frame i lands on scene frame 1 + i
        self.assertEqual(p["eye"][0][0], 1)
        by = {f: (y, pt) for f, y, pt in p["eye"]}
        self.assertEqual(by[1], (0.0, 0.0))
        self.assertIn(4, by)                                         # the ramp's first corner (curve frame 3)
        self.assertNotIn(5, by)                                      # a point on the straight ramp is thinned away
        self.assertAlmostEqual(by[8][0], 4.0)                        # the peak (curve frame 7)
        self.assertEqual(p["lid"][0], (1, 1.0))                      # open = scale 1
        self.assertAlmostEqual(dict(p["lid"])[5], 11.0)              # curve frame 4, closed
        self.assertEqual(dict(p["mouth"])[12], 0.5)
        self.assertEqual(p["end_frame"], 12)
        # the thinned keys reproduce every curve value within the thinning tolerance
        for i, v in enumerate(yaw):
            self.assertLess(abs(face.sample([(f, y) for f, y, _ in p["eye"]], 1 + i) - v), 0.02 + 1e-9)
        for i, v in enumerate(lid):
            self.assertLess(abs(face.sample(p["lid"], 1 + i) - face.lid_bone_scale(v, 11.0)), 0.01 * 10.0 + 1e-9)

    def test_other_fps_and_start_frame(self):
        n = 24
        yaw = [0.0] * 12 + [3.0] * 12
        p = face.plan(face_bundle(n, 24, yaw, [0.0] * n), scene_fps=48.0, start_frame=101)
        frames = [f for f, _, _ in p["eye"]]
        self.assertEqual(frames[0], 101)
        self.assertEqual(frames[-1], 101 + 23 * 2)

    def test_minimal_movement_is_a_setting(self):
        n = 6
        yaw = [0.0, 1.0, 2.0, 3.0, 4.0, 4.0]
        full = face.plan(face_bundle(n, 24, yaw, [0.0] * n))
        half = face.plan(face_bundle(n, 24, yaw, [0.0] * n), gaze_scale=0.5)
        off = face.plan(face_bundle(n, 24, yaw, [0.0] * n), gaze_scale=0.0)
        self.assertAlmostEqual(max(y for _, y, _ in full["eye"]), 4.0)
        self.assertAlmostEqual(max(y for _, y, _ in half["eye"]), 2.0)
        self.assertEqual(max(abs(y) for _, y, _ in off["eye"]), 0.0)
        big = face.plan(face_bundle(n, 24, [90.0] * n, [90.0] * n))                  # a curve cannot pass the caps
        self.assertEqual(max(y for _, y, _ in big["eye"]), face.GAZE_YAW_MAX_DEG)
        self.assertEqual(max(p for _, _, p in big["eye"]), face.GAZE_PITCH_MAX_DEG)
        m = face.plan(face_bundle(n, 24, jaw=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0]), mouth_scale=0.5)
        self.assertAlmostEqual(max(v for _, v in m["mouth"]), 0.5)
        m2 = face.plan(face_bundle(n, 24, jaw=[2.0] * n), mouth_scale=5.0)
        self.assertEqual(max(v for _, v in m2["mouth"]), 1.0)                         # never above the open value

    def test_only_what_is_in_the_bundle_is_planned(self):
        p = face.plan(face_bundle(6, 24, lid=[0.0, 0.0, 1.0, 1.0, 0.0, 0.0]))
        self.assertEqual(p["eye"], [])
        self.assertEqual(p["mouth"], [])
        self.assertGreater(len(p["lid"]), 2)


class ProofMeasuring(unittest.TestCase):
    def test_region_diff_and_dark_counts(self):
        a = np.full((20, 20), 0.9)
        a[5:10, 5:10] = 0.2                       # a dark eye
        b = a.copy()
        box = {"x0": 3, "x1": 12, "y0": 3, "y1": 12}
        self.assertEqual(face_proof.region_diff(a, a, [box]), 0.0)
        b[5:10, 5:10] = 0.9                       # eye covered
        self.assertGreater(face_proof.region_diff(a, b, [box]), face_proof.DIFF_THRESHOLD)
        thr = face_proof.dark_threshold(face_proof.crop(a, box))
        self.assertEqual(face_proof.dark_count(face_proof.crop(a, box), thr), 25)
        self.assertEqual(face_proof.dark_count(face_proof.crop(b, box), thr), 0)
        c = np.roll(a, 2, axis=1)                 # the eye slid 2 px to the right
        x0 = face_proof.dark_centroid_x(face_proof.crop(a, box), thr)
        x1 = face_proof.dark_centroid_x(face_proof.crop(c, box), thr)
        self.assertAlmostEqual(x1 - x0, 2.0, places=6)
        self.assertIsNone(face_proof.dark_centroid_x(np.full((4, 4), 0.9), 0.5))


@unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
class RealFaceRig(_env.TempRootsCase):
    """Builds the face-rig base, keys a short face bundle and reads back what the evaluated mesh really does."""

    def test_build_key_and_measure(self):
        info = characters.build("blocky", timeout=240, card=False, face_rig=True)
        rep = info["report"]
        blend = Path(rep["file"])
        self.assertTrue(blend.is_file())
        self.assertEqual(rep["face_rig"]["bones"], list(face.FACE_BONES))
        self.assertFalse("blink" in rep["shape_keys"])
        self.assertIn("mouth_open", rep["shape_keys"])
        for b in face.FACE_BONES:
            self.assertIn(b, rep["bones"])
        rc = rigcheck.check(blend, timeout=120)
        self.assertTrue(rc["ok"], rc["failures"])
        self.assertEqual(rc["checks"]["standard_bones"]["extra"], sorted(face.FACE_BONES))

        n = 10
        bundle = face_bundle(n, 24, yaw=[0, 0, 4, 4, 4, 4, -4, -4, 0, 0], pitch=[0, 0, 2, 2, 2, 2, -2, -2, 0, 0],
                             lid=[0, 0, 0, 0.5, 1, 1, 0.5, 0, 0, 0], jaw=[0, 0, 0, 0.5, 1, 1, 0.5, 0, 0, 0])
        bundle_path = self._tmp / "face.json"
        bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
        out = paths.projects_dir() / "FACE" / "scenes" / "SC01" / "SH010" / "FACE_SC01_SH010_face_v001.blend"
        report = paths.projects_dir() / "FACE" / "apply.json"      # reports go through the save guard too
        res = blender_run.run(APPLY_FACE, ["--blend", blend, "--face", bundle_path, "--out", out, "--report", report], timeout=180)
        self.assertTrue(res.ok, blender_run.log_tail(res.log_path))
        self.assertTrue(out.is_file(), blender_run.log_tail(res.log_path) + " | " + str(res))
        r = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(r["mouth_driver"], "shape key mouth_open")
        self.assertGreater(r["eye_keys"], 3)
        self.assertGreater(r["lid_keys"], 3)
        self.assertEqual(r["skipped"], [])
        self.assertEqual(r["action"], "CHR-001_face")
        self.assertGreaterEqual(r["linear_keyframes"], 14 * 3)         # every key is LINEAR (no overshoot past the caps)
        m = r["measured"]
        pdx = face.eye_shift_m(4.0, 0.0)[0]
        self.assertAlmostEqual(m["eye_dx_m_range"][1], pdx, delta=0.0008)      # 4 degrees really slides the block ~10 mm
        self.assertAlmostEqual(m["eye_dx_m_range"][0], -pdx, delta=0.0008)
        self.assertAlmostEqual(m["eye_dz_m_range"][1], face.eye_shift_m(0.0, 2.0)[1], delta=0.0008)
        self.assertEqual(m["lid_cover_frac_min"], 0.0)                 # open at rest, eye uncovered
        self.assertEqual(m["lid_cover_frac_max"], 1.0)                 # closed: the whole eye height is under the lid
        self.assertEqual(len(m["frames_lid_covers_eye"]), 2)
        self.assertTrue(m["lid_spans_eye_x_all_frames"])
        self.assertGreater(m["eye_proud_of_face_min_m"], 0.0)          # the tilted eye block stays in front of the face (head frame)
        # the first frame of the clip is the rest pose: nothing moved, lid open
        first = r["per_frame"][0]
        self.assertEqual(first["L"]["eye_dx_m"], 0.0)
        self.assertEqual(first["L"]["lid_cover_frac"], 0.0)
        # a second write to the same name is refused and the first file is untouched. (Blender exits 0 when a --python
        # script raises, so the refusal is read from the log and from the file, not from the exit code.)
        stamp = out.stat().st_mtime_ns
        res2 = blender_run.run(APPLY_FACE, ["--blend", blend, "--face", bundle_path, "--out", out], timeout=120)
        self.assertIn("already exists", Path(res2.log_path).read_text(encoding="utf-8", errors="replace"))
        self.assertEqual(out.stat().st_mtime_ns, stamp)
        # never into library
        lib_out = paths.characters_dir() / "FACE_SC01_SH010_face_v002.blend"
        res3 = blender_run.run(APPLY_FACE, ["--blend", blend, "--face", bundle_path, "--out", lib_out], timeout=120)
        self.assertIn("never writes into", Path(res3.log_path).read_text(encoding="utf-8", errors="replace"))
        self.assertFalse(lib_out.exists())
        # a character without the face rig is refused with a clear message
        plain = characters.build("blocky", timeout=240, card=False)
        plain_out = paths.projects_dir() / "FACE" / "scenes" / "SC01" / "SH010" / "FACE_SC01_SH010_face_v002.blend"
        res4 = blender_run.run(APPLY_FACE, ["--blend", plain["report"]["file"], "--face", bundle_path, "--out", plain_out],
                               timeout=120)
        self.assertIn("no face rig", Path(res4.log_path).read_text(encoding="utf-8", errors="replace"))
        self.assertFalse(plain_out.exists())


if __name__ == "__main__":
    unittest.main()
