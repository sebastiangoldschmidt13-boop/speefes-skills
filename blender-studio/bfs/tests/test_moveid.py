"""bfs.moveid: pose -> label mapping and ground truth from a spec, features and rule labels on a tiny synthetic bake,
clean-up, move segments, scoring, and comparing two move lists."""
import _env  # noqa: F401
import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import fightperf, fightrig as FR, mocap, moveid as MV

ACT = {"W": {"name": "W", "face": "smile", "colors": {"skin": [0.9, 0.7, 0.55], "shirt": [0.6, 0.6, 0.6]}}}


def perf():
    cam = {"u": 0, "tgt": [0, 0, 3], "d": 14, "yaw": 180, "pitch": 5, "lens": 30}
    keys = [{"u": 0.0, "at": [0, 0], "yaw": 0, "pose": "guard"},
            {"u": 0.125, "pose": "punch_r"},
            {"u": 0.25, "pose": "guard"},
            {"u": 0.375, "pose": "kick_high_r"},
            {"u": 0.5, "pose": "guard"},
            {"u": 0.625, "pose": "punch_l"},
            {"u": 0.75, "pose": "tumble", "z": 6.0, "ground": False, "tilt": [-100, 0]},
            {"u": 1.0, "pose": "guard"}]
    return {"schema": "bs.fightperf.v1", "fps": 24, "duration": 8.0, "actors": ACT, "props": [],
            "shots": [{"n": 1, "t0": 0.0, "t1": 8.0, "light": "warm", "cam": [cam], "actors": {"W": keys}}]}


class Mapping(unittest.TestCase):
    def test_pose_class(self):
        self.assertEqual(MV.pose_class("punch_r"), "punch_r")
        self.assertEqual(MV.pose_class("punch_r~"), "punch_l")
        self.assertEqual(MV.pose_class("kick_side_l~"), "kick_r")
        self.assertEqual(MV.pose_class("guard~"), "guard")
        self.assertEqual(MV.pose_class(["kick_high_r", {"head": [5]}]), "kick_r")
        self.assertEqual(MV.pose_class("dash"), "run")
        self.assertEqual(MV.pose_class("lying_side"), "fall")
        self.assertIsNone(MV.pose_class("cast_forward"))
        self.assertIsNone(MV.pose_class({"ra": [10]}))

    def test_every_known_pose_is_mapped_or_deliberately_not(self):
        unmapped = {p for p in FR.POSES if p not in MV.BASE_CLASS}
        self.assertTrue(unmapped <= {"kneel_cast", "kneel_hand_down", "crouch_land", "throw_windup", "throw_release",
                                     "arm_raise_hand", "reach_r", "grab_both", "power_hand", "cast_forward"})

    def test_ground_truth_frames_and_carry(self):
        gt = MV.ground_truth(perf(), "W")
        self.assertEqual([g[0] for g in gt], [0, 24, 48, 72, 96, 120, 144, 191])
        self.assertEqual([g[1] for g in gt], ["guard", "punch_r", "guard", "kick_r", "guard", "punch_l", "hit_react", "guard"])
        p = perf()
        p["shots"][0]["actors"]["W"][1].pop("pose")     # carries the key before
        self.assertEqual(MV.ground_truth(p, "W")[1][1], "guard")

    def test_ground_truth_uses_the_frame_a_shot_really_starts_on(self):
        p = perf()
        p["shots"] = [dict(p["shots"][0], t0=0.0, t1=1.0), dict(p["shots"][0], n=2, t0=1.0 + 0.3 / 24, t1=3.0)]
        gt = MV.ground_truth(p, "W")
        self.assertIn(25, [g[0] for g in gt])          # ceil(1.3 frames after 24): the shot's first baked frame


class OnABake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name) / "bake"
        fightperf.bake(perf(), cls.dir)
        cls.sk = MV.load_skeleton(cls.dir, "W")
        cls.lab, cls.F, cls.segs = MV.identify(cls.sk)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_skeleton_and_features_shapes(self):
        self.assertEqual(self.sk["n"], 192)
        self.assertTrue(self.sk["valid"].all())
        for k in ("v_h", "up", "lean", "rh_ext", "lf_up", "foot_lo_min", "ph"):
            self.assertEqual(self.F[k].shape, (192,))
        self.assertAlmostEqual(float(self.F["up"][0]), 0.97, delta=0.04)         # standing: the spine is upright
        self.assertLess(float(self.F["foot_lo_min"][0]), 0.05)                   # on the floor
        self.assertGreater(float(self.F["rh_ext"][24]), 0.95)                    # the punch arm is out straight
        self.assertGreater(float(self.F["rf_up"][72]), -0.3)                     # the kicking ankle is up
        self.assertGreater(float(self.F["foot_lo_min"][144]), 1.0)               # the tumble is off the floor

    def test_labels_at_the_keys(self):
        at = lambda f: MV.LABELS[self.lab[f]]
        self.assertEqual(at(0), "guard")
        self.assertEqual(at(24), "punch_r")
        self.assertEqual(at(48), "guard")
        self.assertEqual(at(72), "kick_r")
        self.assertEqual(at(120), "punch_l")
        self.assertEqual(at(144), "hit_react")

    def test_moves_and_peaks(self):
        doc = MV.moves_doc(self.sk, self.lab, self.F, self.segs)
        labels = [m["label"] for m in doc["moves"]]
        for want in ("punch_r", "kick_r", "punch_l", "hit_react"):
            self.assertIn(want, labels)
        pr = next(m for m in doc["moves"] if m["label"] == "punch_r")
        self.assertLessEqual(abs(pr["peak"] - 24), 3)
        self.assertEqual(sum(s["f1"] - s["f0"] + 1 for s in doc["segments"]), 192)
        json.dumps(doc)

    def test_score_against_the_spec(self):
        res, pooled = MV.evaluate(self.dir, perf(), ["W"])
        self.assertGreaterEqual(pooled["accuracy"], 0.85)
        self.assertEqual(res["W"]["n"], 8)

    def test_cli_bake_and_compare(self):
        out = Path(self.tmp.name) / "m.json"
        self.assertEqual(MV.main(["bake", "--bake", str(self.dir), "--actor", "W", "--out", str(out)]), 0)
        doc = json.loads(out.read_text())
        self.assertEqual(doc["schema"], MV.SCHEMA)
        self.assertEqual(MV.main(["compare", str(out), str(out), "--out", str(Path(self.tmp.name) / "c.json")]), 0)

    def test_clip_from_bake_equals_pose_route(self):
        clip = mocap.clip_from_bake(self.dir, "W")
        lab2, _, _ = MV.identify(MV.skeleton_from_clip(clip))
        self.assertTrue((lab2 == self.lab).all())


class Pieces(unittest.TestCase):
    def test_clean_removes_flicker_only(self):
        lab = np.array([0] * 6 + [4] + [0] * 6 + [5] * 4 + [0] * 3)
        out = MV.clean(lab, np.ones(len(lab), bool), min_run=2)
        self.assertEqual(int(out[6]), 0)
        self.assertTrue((out[13:17] == 5).all())

    def test_score_counts(self):
        pred = np.array([MV.LI["guard"]] * 3 + [MV.LI["punch_r"]] * 3 + [MV.LI["kick_r"]] * 3)
        gt = [(0, "guard", "g"), (3, "punch_r", "p"), (4, "punch_r", "p"), (6, "punch_r", "p"), (8, None, "x")]
        sc = MV.score(pred, gt, tol=0)
        self.assertEqual(sc["n"], 4)
        self.assertEqual(sc["per_label"]["punch_r"]["support"], 3)
        self.assertAlmostEqual(sc["per_label"]["punch_r"]["recall"], 2 / 3, places=3)
        self.assertAlmostEqual(sc["per_label"]["punch_r"]["precision"], 1.0, places=3)
        self.assertAlmostEqual(sc["per_label"]["kick_r"]["precision"], 0.0, places=3)
        self.assertAlmostEqual(sc["accuracy"], 0.75, places=3)

    def test_compare_offsets_and_unmatched(self):
        mk = lambda peaks, fps=24.0: {"fps": fps, "moves": [{"label": l, "peak": p} for l, p in peaks]}
        a = mk([("punch_r", 10), ("kick_r", 50), ("punch_l", 90)])
        b = mk([("punch_r", 13), ("kick_r", 47), ("slash", 120)])
        r = MV.compare(a, b, max_offset=6)
        self.assertEqual(r["summary"]["matched"], 2)
        offs = sorted(m["offset_frames"] for m in r["matches"])
        self.assertEqual(offs, [-3.0, 3.0])
        self.assertEqual([m["label"] for m in r["unmatched_ref"]], ["punch_l"])
        self.assertEqual([m["label"] for m in r["unmatched_remake"]], ["slash"])
        # a different fps on the second list: matched by time
        c = mk([("punch_r", 6)], fps=12.0)
        self.assertEqual(MV.compare(a, c, 3)["matches"][0]["offset_frames"], 2.0)

    def test_grad_does_not_cross_breaks(self):
        x = np.concatenate([np.zeros(5), np.full(5, 100.0)])
        brk = np.zeros(10, bool)
        brk[5] = True
        g = MV._grad(x, 24.0, brk, np.ones(10, bool))
        self.assertTrue(np.allclose(g, 0.0))


if __name__ == "__main__":
    unittest.main()
