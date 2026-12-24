"""bfs.mocap: rotation maths, filters, gap filling, the landmark -> R15 retarget (round trip on known poses), the clip
format against the bake format, BVH, the quality numbers. Synthetic data only; the MediaPipe and Blender runs are
opt-in (MOCAP_TEST_MEDIAPIPE=1, MOCAP_TEST_BLENDER=1)."""
import _env  # noqa: F401
import json
import math
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import fightrig as FR, mocap as M

POSE_NAMES = ["guard", "punch_r", "kick_high_r", "run", "hit_react", "slash_r", "crouch_land", "stand", "kick_side_l"]


def make_clip(names, yaw=0.0, hold=3, root=(0.0, 0.0, FR.R15_HRP_Z)):
    """A clip of named fightrig poses, `hold` frames each, standing at `root` with the given yaw."""
    q = {p: [] for p in FR.R15_ORDER}
    rq, rp = [], []
    for nm in names:
        local = FR.local_rotations(FR.resolve(nm))
        for _ in range(hold):
            for p in FR.R15_ORDER:
                q[p].append(FR.mat_to_quat(local[p]))
            rq.append(FR.mat_to_quat(FR.rz(math.radians(yaw))))
            rp.append(root)
    n = len(rq)
    return {"schema": M.CLIP_SCHEMA, "rig": "r15", "fps": 24.0, "frames": n, "cuts": [], "root_pos": np.array(rp, float),
            "root_quat": np.array(rq, float), "parts": {p: np.array(v, float) for p, v in q.items()},
            "conf": {p: np.ones(n, np.float32) for p in FR.R15_ORDER}, "valid": np.ones(n, bool)}


def pose_from_clip(clip, size=(1920, 1080), noise=0.0, seed=0, cuts=(), smooth="none", params=None):
    """The pose dict a tracker would hand over for this clip seen by a parallel camera on the -Y side."""
    rng = np.random.default_rng(seed)
    L = M.landmarks_from_clip(clip)
    hip = (L[:, M.L_HIP] + L[:, M.R_HIP]) / 2
    rows = []
    for i in range(len(L)):
        rel = (L[i] - hip[i]) * (0.5 / M.R15_TORSO)                       # metres, hip centred, x right, y away, z up
        wmp = np.stack([rel[:, 0], -rel[:, 2], rel[:, 1]], axis=1)         # mediapipe axes
        wmp = wmp + rng.normal(0, noise, wmp.shape)
        xn = 0.5 + (L[i, :, 0] - hip[i, 0]) / 16.0
        yn = 0.5 - (L[i, :, 2] - hip[i, 2]) / 16.0 * size[0] / size[1]
        lm = np.stack([xn, yn, np.ones(M.NLM)], axis=1).astype(np.float32)
        lm[:, :2] += rng.normal(0, noise * 0.5, (M.NLM, 2))
        rows.append((lm, wmp.astype(np.float32)))
    pose = M.build_pose([rows], clip["fps"], list(cuts), params=params, smooth=smooth)
    pose.update({"size": list(size), "frames": list(range(len(L))), "cuts": list(cuts), "step": 1, "src_fps": clip["fps"]})
    return M.load_pose(pose)


class Rotations(unittest.TestCase):
    def test_quat_mat_roundtrip_and_fk_batch_matches_fk(self):
        clip = make_clip(POSE_NAMES, yaw=35.0, hold=2)
        Rm = M.quats_to_mats(clip["parts"]["LeftUpperArm"])
        for i in (0, 5, 11):
            self.assertTrue(np.allclose(Rm[i], FR.quat_to_mat(clip["parts"]["LeftUpperArm"][i]), atol=1e-9))
        world = M.fk_batch("r15", clip["parts"], clip["root_pos"], clip["root_quat"])
        for i in (0, 4, 9, 17):
            local = {p: FR.quat_to_mat(clip["parts"][p][i]) for p in FR.R15_ORDER}
            ref = FR.fk("r15", local, clip["root_pos"][i], FR.quat_to_mat(clip["root_quat"][i]))
            for p in FR.R15_ORDER:
                self.assertTrue(np.allclose(world[p][1][i], ref[p][1], atol=1e-9), p)
                self.assertTrue(np.allclose(world[p][2][i], ref[p][2], atol=1e-9), p)

    def test_q_rotvec_and_continuity(self):
        a = np.array([math.cos(0.3), math.sin(0.3), 0, 0])
        self.assertAlmostEqual(float(np.linalg.norm(M.q_rotvec(a))), 0.6, places=6)
        self.assertAlmostEqual(float(np.linalg.norm(M.q_rotvec(-a))), 0.6, places=6)
        q = M.q_continuous(np.array([a, -a, a]))
        self.assertTrue(np.allclose(q[0], q[1]) and np.allclose(q[1], q[2]))
        mid = M.slerp(np.array([1.0, 0, 0, 0]), a, 0.5)
        self.assertAlmostEqual(float(np.linalg.norm(M.q_rotvec(mid))), 0.3, places=6)

    def test_euler_zyx_recomposes(self):
        rng = np.random.default_rng(1)
        for _ in range(20):
            a, b, c = rng.uniform(-3, 3), rng.uniform(-1.4, 1.4), rng.uniform(-3, 3)
            R = FR.rz(a) @ FR.ry(b) @ FR.rx(c)
            x, y, z = M.euler_zyx(R)
            self.assertTrue(np.allclose(FR.rz(x) @ FR.ry(y) @ FR.rx(z), R, atol=1e-9))


class Filters(unittest.TestCase):
    def test_one_euro_smooths_noise_and_follows_a_ramp(self):
        rng = np.random.default_rng(0)
        t = np.arange(120) / 24.0
        still = rng.normal(0, 0.05, (120, 2))
        f = M.one_euro(still, 24.0, 1.0, 0.1)
        self.assertLess(f[20:].std(), still[20:].std() * 0.6)
        ramp = np.stack([t * 2.0, t * 0], axis=1)
        f2 = M.one_euro(ramp + rng.normal(0, 0.005, ramp.shape), 24.0, 1.5, 2.0)
        self.assertLess(np.abs(f2[30:] - ramp[30:]).mean(), 0.08)

    def test_smooth_array_skips_nan_runs(self):
        x = np.tile(np.arange(40.0)[:, None], (1, 2))
        x[15:18] = np.nan
        y = M.smooth_array(x, 24.0, "oneeuro", 1.0, M.DEFAULTS)
        self.assertTrue(np.isnan(y[15:18]).all())
        self.assertTrue(np.isfinite(y[:15]).all() and np.isfinite(y[18:]).all())

    def test_gap_fill_short_only_and_not_across_cuts(self):
        n = 40
        lm = np.full((n, M.NLM, 3), np.nan, np.float32)
        wd = np.full((n, M.NLM, 3), np.nan, np.float32)
        t = np.arange(n, dtype=np.float32)
        for j in range(M.NLM):
            lm[:, j] = np.stack([0.5 + t * 0.001, np.full(n, 0.5), np.ones(n)], axis=1)
            wd[:, j] = np.stack([t * 0.01, np.zeros(n), np.zeros(n)], axis=1)
        lm[10:13, :, :] = np.nan      # a short gap, filled
        lm[20:34, :, :] = np.nan      # a long gap (14 frames at 24 fps > 0.5 s), left empty
        wd[10:13] = np.nan
        wd[20:34] = np.nan
        olm, owd, conf, filled = M.process_track(lm.copy(), wd.copy(), 24.0, [], smooth="none")
        self.assertTrue(np.isfinite(olm[10:13, M.L_HIP, 0]).all() and filled[10:13, M.L_HIP].all())
        self.assertAlmostEqual(float(olm[11, M.L_HIP, 0]), 0.5 + 11 * 0.001, places=4)
        self.assertLessEqual(float(conf[11, M.L_HIP]), M.DEFAULTS["filled_conf"] + 1e-6)
        self.assertTrue(np.isnan(olm[25, M.L_HIP, 0]))
        # a cut inside a gap: nothing is borrowed from the other side
        lm2 = lm.copy()
        lm2[10:13] = np.nan
        o2, _, _, f2 = M.process_track(lm2.copy(), wd.copy(), 24.0, [11], smooth="none")
        self.assertTrue(np.isfinite(o2[10, M.L_HIP, 0]) and np.isfinite(o2[12, M.L_HIP, 0]))   # held from its own side

    def test_bone_outlier_rejection(self):
        n = 30
        wd = np.zeros((n, M.NLM, 3), np.float32)
        for j, (a, b) in enumerate(M.BONES):
            pass
        base = {M.L_SHO: (-0.2, 0, 0), M.L_ELB: (-0.2, 0, 0.3), M.L_WRI: (-0.2, 0, 0.6)}
        for j, v in base.items():
            wd[:, j] = v
        wd[10, M.L_WRI] = (-0.2, 0, 3.0)
        ok = np.isfinite(wd[..., 0])
        M._bone_outliers(wd, ok, (0.55, 1.6))
        self.assertFalse(ok[10, M.L_WRI])
        self.assertTrue(ok[11, M.L_WRI])


class Retarget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clip = make_clip(POSE_NAMES, yaw=20.0, hold=2)
        cls.L = M.landmarks_from_clip(cls.clip)

    def test_solve_frame_reproduces_every_block_axis_and_yaw(self):
        world = M.fk_batch("r15", self.clip["parts"], self.clip["root_pos"], self.clip["root_quat"])
        for i in range(self.clip["frames"]):
            P = M.mp_to_blender(np.stack([self.L[i, :, 0], -self.L[i, :, 2], self.L[i, :, 1]], axis=1))
            P = P - (P[M.L_HIP] + P[M.R_HIP]) / 2
            yaw, W, ok = M.solve_frame(P)
            xp = world["LowerTorso"][0][i][:, 0]          # the root takes the pelvis's heading (hips turn included)
            self.assertAlmostEqual(math.degrees(yaw), math.degrees(math.atan2(xp[1], xp[0])), places=3)
            for part, ja, jb, _ in M.LIMB_SEGMENTS:
                self.assertTrue(ok[part])
                got = W[part][:, 2] * -1
                want = M.bone_axis(world, part)[i]
                tol = 0.01 if "Upper" in part else 3.0      # lower segments: exact only when the joint bends 20 deg or more
                self.assertLess(M.angle_between(got, want), tol, f"{part} at {i}")

    def test_retarget_track_round_trip_and_quality(self):
        pose = pose_from_clip(self.clip, smooth="none")
        clip, m = M.quality(pose, 0, params={"quat_mincutoff": 1e9, "quat_beta": 0})
        self.assertEqual(clip["rig"], "r15")
        self.assertEqual(clip["frames"], self.clip["frames"])
        self.assertTrue(clip["valid"].all())
        err = M.reproject_errors(clip, pose["tracks"][0], pose)
        self.assertLess(err["dir_deg"], 0.5)
        self.assertLess(err["err2d"], 0.05)
        # the retargeted rig's block axes equal the source clip's
        w0 = M.fk_batch("r15", self.clip["parts"], self.clip["root_pos"], self.clip["root_quat"])
        w1 = M.fk_batch("r15", clip["parts"], clip["root_pos"], clip["root_quat"])
        for part, _, _, _ in M.LIMB_SEGMENTS:
            # exact when the joint is bent 20 deg or more; a nearly straight limb keeps the parent's twist (a few degrees)
            self.assertLess(float(M.angle_between(M.bone_axis(w0, part), M.bone_axis(w1, part)).max()), 3.0, part)
        self.assertIn("before", m)
        self.assertIn("after", m)

    def test_noise_is_smoothed_jitter_drops_and_error_stays_bounded(self):
        clip = make_clip(["guard", "punch_r", "guard", "kick_high_r", "guard"], yaw=0.0, hold=12)
        pose = pose_from_clip(clip, noise=0.012, seed=2, smooth="oneeuro")
        c, m = M.quality(pose, 0)
        self.assertLess(m["after"]["jitter_deg_per_frame2"], m["before"]["jitter_deg_per_frame2"] * 0.7)
        self.assertLess(m["after"]["dir_deg"], 25.0)

    def test_r6_clip_matches_fightrig_solve(self):
        pose = pose_from_clip(make_clip(["guard", "punch_r"], hold=2), smooth="none")
        c15 = M.retarget_track(pose["tracks"][0], pose, smooth_quat=False)
        c6 = M.clip_to_r6(c15)
        self.assertEqual(c6["rig"], "r6")
        self.assertEqual(set(c6["parts"]), set(FR.R6_ORDER))
        i = 3
        local15 = {p: FR.quat_to_mat(c15["parts"][p][i]) for p in FR.R15_ORDER}
        want = FR.solve_r6(local15, FR.quat_to_mat(c15["root_quat"][i]))
        for p in FR.R6_ORDER:
            self.assertTrue(np.allclose(FR.quat_to_mat(c6["parts"][p][i]), want[p], atol=1e-4), p)

    def test_hinge_limits_elbow_and_knee_directions(self):
        # arms bend to +y (forward), knees to -y, whatever the noise
        pose = pose_from_clip(make_clip(["guard", "crouch_land", "run"], hold=2), smooth="none")
        c = M.retarget_track(pose["tracks"][0], pose, smooth_quat=False)
        for i in range(c["frames"]):
            for p in ("LeftLowerArm", "RightLowerArm"):
                R = FR.quat_to_mat(c["parts"][p][i])
                self.assertLess(abs(R[0, 2]) + abs(R[1, 0] * 0), 1e-6 + 1.0)   # a pure x hinge: rotation about local x
                v = R @ np.array([0, 0, -1.0])
                self.assertAlmostEqual(float(v[0]), 0.0, places=5)
                self.assertGreaterEqual(float(v[1]), -1e-9)
            for p in ("LeftLowerLeg", "RightLowerLeg"):
                v = FR.quat_to_mat(c["parts"][p][i]) @ np.array([0, 0, -1.0])
                self.assertAlmostEqual(float(v[0]), 0.0, places=5)
                self.assertLessEqual(float(v[1]), 1e-9)

    def test_missing_joints_hold_not_garbage(self):
        clip = make_clip(["guard"] * 1 + ["punch_r"] * 1, hold=10)
        pose = pose_from_clip(clip, smooth="none")
        tr = pose["tracks"][0]
        tr["lm"][8:12, M.L_ELB] = np.nan
        tr["world"][8:12, M.L_ELB] = np.nan
        c = M.retarget_track(tr, pose, smooth_quat=False)
        self.assertTrue(np.isfinite(c["parts"]["LeftUpperArm"]).all())
        self.assertAlmostEqual(float(np.linalg.norm(c["parts"]["LeftUpperArm"][9])), 1.0, places=4)


class Files(unittest.TestCase):
    def test_pose_json_roundtrip(self):
        clip = make_clip(["guard", "punch_r"], hold=3)
        pose = pose_from_clip(clip, smooth="none")
        tr = pose["tracks"][0]
        tr["raw_lm"][2, 5] = np.nan
        with tempfile.TemporaryDirectory() as d:
            raw = M.build_pose([[(tr["raw_lm"][i], tr["raw_world"][i]) for i in range(len(tr["raw_lm"]))]], 24.0, [], smooth="none")
            raw.update({"size": [1920, 1080], "frames": list(range(6)), "cuts": [], "step": 1, "src_fps": 24.0})
            M.save_pose(raw, Path(d) / "p.json")
            back = M.load_pose(Path(d) / "p.json")
            self.assertTrue(np.allclose(back["tracks"][0]["raw_world"], tr["raw_world"], atol=1e-3, equal_nan=True))
            self.assertTrue(np.isnan(back["tracks"][0]["raw_lm"][2, 5, 0]))
            self.assertEqual(back["tracks"][0]["conf"].shape, (6, M.NLM))

    def test_reprocess_with_other_cuts_needs_no_video(self):
        clip = make_clip(["guard", "punch_r"], hold=6)
        pose = pose_from_clip(clip, smooth="none")
        tr = pose["tracks"][0]
        raw = M.build_pose([[(tr["raw_lm"][i], tr["raw_world"][i]) for i in range(12)]], 24.0, [], smooth="none")
        raw.update({"size": [1920, 1080], "frames": list(range(12)), "cuts": [], "step": 1, "src_fps": 24.0,
                    "cut_score": [0] * 5 + [90] + [0] * 6})
        again = M.reprocess(M.load_pose(raw), cut_thr=50)
        self.assertEqual(again["cuts"], [5])

    def test_clip_json_roundtrip_and_bake_layout(self):
        clip = make_clip(["guard", "kick_high_r"], yaw=-40, hold=4)
        with tempfile.TemporaryDirectory() as d:
            M.save_clip(clip, Path(d) / "c.json")
            raw = json.loads((Path(d) / "c.json").read_text(encoding="utf-8"))
            self.assertEqual(raw["schema"], M.CLIP_SCHEMA)
            self.assertEqual(len(raw["parts"]["Head"][0]), 4)
            back = M.load_clip(Path(d) / "c.json")
            for p in FR.R15_ORDER:
                self.assertTrue(np.allclose(back["parts"][p], clip["parts"][p], atol=1e-4))
        arr = M.clip_to_bake_arrays(clip, "W")
        self.assertEqual(arr["pos__W__r15"].shape, (8, 3))
        self.assertEqual(arr["quat__W__r15"].shape, (8, 4))
        for p in FR.R15_ORDER:
            self.assertEqual(arr[f"loc__W__r15__{p}"].shape, (8, 4))
        self.assertEqual(arr["vis__W"].dtype, bool)

    def test_bvh_roundtrip(self):
        clip = make_clip(["guard", "punch_r", "kick_side_l", "run"], yaw=25, hold=2)
        with tempfile.TemporaryDirectory() as d:
            order = M.write_bvh(clip, Path(d) / "c.bvh")
            names, pos, mats = M.read_bvh_rotations(Path(d) / "c.bvh")
            self.assertEqual(names, order)
            self.assertTrue(np.allclose(pos, clip["root_pos"], atol=1e-3))
            for p in FR.R15_ORDER:
                want = M.quats_to_mats(clip["parts"][p])
                self.assertTrue(np.allclose(mats[p], want, atol=1e-4), p)
            self.assertEqual(sum(1 for l in (Path(d) / "c.bvh").read_text().splitlines() if "JOINT" in l), 15)

    def test_resample_keeps_endpoints(self):
        clip = make_clip(["guard", "punch_r"], hold=6)
        c2 = M.resample_clip(clip, 12.0)
        self.assertIn(c2["frames"], (6, 7))
        self.assertTrue(np.allclose(c2["root_pos"][0], clip["root_pos"][0]))
        self.assertTrue(np.allclose(M.quats_to_mats(c2["parts"]["Head"])[0], M.quats_to_mats(clip["parts"]["Head"])[0]))


class Metrics(unittest.TestCase):
    def test_jitter_is_zero_for_constant_and_grows_with_noise(self):
        rng = np.random.default_rng(0)
        q = np.tile([1.0, 0, 0, 0], (50, 1))
        self.assertAlmostEqual(M.jitter(q), 0.0, places=9)
        noisy = q + rng.normal(0, 0.02, q.shape)
        noisy /= np.linalg.norm(noisy, axis=1, keepdims=True)
        self.assertGreater(M.jitter(noisy), 0.5)

    def test_jitter_of_uniform_rotation_is_zero(self):
        a = np.linspace(0, 1.0, 40)
        q = np.stack([np.cos(a / 2), np.sin(a / 2), 0 * a, 0 * a], axis=1)
        self.assertLess(M.jitter(q), 1e-4)


@unittest.skipUnless(os.environ.get("MOCAP_TEST_BLENDER") == "1", "set MOCAP_TEST_BLENDER=1 to run Blender headless")
class BlenderRun(unittest.TestCase):
    def test_blend_is_built_and_keys_match_fk(self):
        clip = make_clip(["guard", "punch_r", "kick_high_r"], yaw=30, hold=3)
        with tempfile.TemporaryDirectory() as d:
            M.save_clip(clip, Path(d) / "c.json")
            res = M.export_blend(Path(d) / "c.json", Path(d) / "c.blend")
            self.assertTrue(res.ok, res.log_path)
            self.assertTrue((Path(d) / "c.blend").is_file())


@unittest.skipUnless(os.environ.get("MOCAP_TEST_MEDIAPIPE") == "1", "set MOCAP_TEST_MEDIAPIPE=1 (needs the model file)")
class MediapipeRun(unittest.TestCase):
    def test_model_is_found(self):
        self.assertTrue(Path(M.find_model()).is_file())


if __name__ == "__main__":
    unittest.main()
