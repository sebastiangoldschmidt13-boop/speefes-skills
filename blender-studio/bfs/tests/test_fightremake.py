"""Fight remake chain: fightrig poses, fightperf bake (hide, light_at, check), refbreak compare, rbxscene export
with a joint round trip (Roblox joint maths puts every part where the Blender FK does)."""
import _env  # noqa: F401
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from bfs import fightperf, fightrig as FR, rbxscene, refbreak

ACT = {"W": {"name": "W", "face": "smile", "colors": {"skin": [0.9, 0.7, 0.55], "shirt": [0.6, 0.6, 0.6]}},
       "M": {"name": "M", "face": "smirk", "colors": {"skin": [0.85, 0.65, 0.5], "shirt": [0.1, 0.1, 0.1]}}}


def perf():
    cam = {"u": 0, "tgt": "mid.chest", "d": 12, "yaw": 180, "pitch": 5, "lens": 30}
    return {"schema": "bs.fightperf.v1", "fps": 24, "duration": 2.0, "actors": ACT, "props": [], "shots": [
        {"n": 1, "t0": 0.0, "t1": 1.0, "light": "warm", "cam": [cam],
         "actors": {"W": [{"u": 0, "at": [-2, 0], "yaw": -90, "pose": "guard"}, {"u": 1, "pose": "punch_r"}],
                    "M": [{"u": 0, "at": [2, 0], "yaw": 90, "pose": "guard~", "hide": True},
                          {"u": 0.5, "pose": "hit_react"}]},
         "fx": [{"type": "burst", "u0": 0.5, "u1": 1.0, "at": "M.head", "color": [1, 0.9, 0.8], "size": 1}],
         "screen": [{"kind": "flash", "u0": 0.5, "u1": 0.7, "color": [1, 1, 1], "alpha": 1, "shape": "decay"}]},
        {"n": 2, "t0": 1.0, "t1": 2.0, "light": "warm", "light_at": [[0.5, "dark_purple"]], "cam": [cam],
         "actors": {"W": [{"u": 0, "at": [-2, 0], "yaw": -90, "pose": "kick_high_r"}],
                    "M": [{"u": 0, "at": [2, 0], "yaw": 90, "pose": "knockback_air", "z": 1.5, "ground": False}]}}]}


class FightRemake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        fightperf.bake(perf(), cls.dir / "bake")
        with np.load(cls.dir / "bake" / "bake.npz") as z:
            cls.Z = {k: z[k] for k in z.files}
        cls.meta = json.loads((cls.dir / "bake" / "bake.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_check_passes_and_catches(self):
        self.assertEqual(fightperf.check(perf()), [])
        bad = perf()
        bad["shots"][1]["light_at"] = [[0.5, "no_such_light"]]
        bad["shots"][0]["actors"]["W"][0]["pose"] = "no_such_pose"
        errs = fightperf.check(bad)
        self.assertTrue(any("light_at" in e for e in errs))
        self.assertTrue(any("pose" in e for e in errs))

    def test_hide_does_not_carry(self):
        vis = self.Z["vis__M"]
        self.assertFalse(vis[:12].any(), "hidden until u=0.5")
        self.assertTrue(vis[12:24].all(), "the next key without hide brings the actor back")

    def test_light_at_switches_inside_shot(self):
        li = self.Z["light"].astype(int)
        names = self.meta["lights"]
        self.assertEqual(names[li[30]], "warm")
        self.assertEqual(names[li[40]], "dark_purple")

    def test_grounded_feet(self):
        local = {p: FR.quat_to_mat(self.Z[f"loc__W__r15__{p}"][5]) for p in FR.RIGS["r15"][1]}
        world = FR.fk("r15", local, self.Z["pos__W__r15"][5], FR.quat_to_mat(self.Z["quat__W__r15"][5]))
        self.assertAlmostEqual(FR.corners("r15", world)[:, 2].min(), 0.0, places=3)

    def test_tilt_and_ground_do_not_carry(self):
        keys = [{"u": 0, "at": [0, 0], "pose": "tumble", "z": 5, "ground": False, "tilt": [60, 0]},
                {"u": 0.5, "pose": "crouch_land", "z": 0.0}, {"u": 1, "pose": "jump_tuck", "z": 3}]
        full = fightperf._carry(keys, fightperf.ACTOR_FIELDS)
        self.assertEqual(full[1]["tilt"], [0.0, 0.0])
        self.assertTrue(full[1]["ground"], "a landing key at z 0 is grounded")
        self.assertFalse(full[2]["ground"], "a key 3 studs up is airborne")

    def test_shot_language_frames_the_face(self):
        import math
        p = perf()
        p["shots"][0]["cam"] = [{"u": 0, "face": "W", "size": "CU", "side": 0, "pitch": 0, "lens": 45}]
        p["shots"][1]["cam"] = [{"u": 0, "face": "W", "size": "WS", "side": 0, "pitch": 0, "lens": 30, "tgt": "mid.chest"}]
        d = self.dir / "bake_sl"
        fightperf.bake(p, d)
        with np.load(d / "bake.npz") as z:
            cp, pw, pm = z["cam_pos"][5], z["pos__W__r15"][5], z["pos__M__r15"][5]
            cp2 = z["cam_pos"][30]
        # W faces +X (yaw -90): a straight-on close-up sits on the +X side, a few studs away
        self.assertGreater(cp[0] - pw[0], 2.0)
        self.assertLess(abs(cp[1] - pw[1]), 1.0)
        # two-shot: camera off the line between them, W on screen left (camera on the -Y side for W at -X, M at +X)
        self.assertLess(cp2[1] - 0.5 * (pw[1] + pm[1]), -3.0)

    def test_refbreak_identical_scores_100(self):
        shot = {"n": 1, "t0": 0.0, "t1": 2.0, "mean_rgb": [200, 150, 120], "tone_grid": [[1, 2, 3], [4, 5, 6], [7, 8, 9]],
                "pan_px_per_frame": [1.0, 0.0], "motion": 0.5, "action_grid": [[0.1] * 3, [0.2] * 3, [0.0333] * 3],
                "flash_frames": [10]}
        b = {"info": {"fps": 24}, "shots": [shot, dict(shot, n=2, t0=2.0, t1=4.0)]}
        p = self.dir / "b.json"
        p.write_text(json.dumps(b), encoding="utf-8")
        r = refbreak.compare(p, p)
        self.assertEqual(r["total"], 100.0)
        self.assertIn("action_placement", r["parts"])
        self.assertAlmostEqual(sum(r["weights"].values()), 1.0)

    def test_shotgrade_moves_colour_toward_reference(self):
        import cv2
        from bfs import shotgrade
        rd = self.dir / "frames"
        rd.mkdir(exist_ok=True)
        for f in range(self.meta["frames"]):
            cv2.imwrite(str(rd / f"frame_{f:05d}.jpg"), np.full((36, 64, 3), (60, 90, 120), np.uint8))
        shot = {"tone_grid": [[1] * 3] * 3, "pan_px_per_frame": [0, 0], "motion": 0, "flash_frames": []}
        ref = {"info": {"fps": 24}, "shots": [dict(shot, n=1, t0=0.0, t1=2.0, mean_rgb=[200, 120, 100])]}
        rp = self.dir / "ref.json"
        rp.write_text(json.dumps(ref), encoding="utf-8")
        out = self.dir / "graded.mp4"
        shotgrade.grade(rd, self.dir / "bake", rp, out, strength=1.0, bloom=0.0)
        cap = cv2.VideoCapture(str(out))
        ok, im = cap.read()
        cap.release()
        self.assertTrue(ok)
        b, g, r = im.reshape(-1, 3).mean(0)
        self.assertGreater(r, 170)   # red pulled up toward 200
        self.assertLess(b, 120)      # blue stays near 100
        rep = json.loads((self.dir / "graded.mp4.grade.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(rep["shots"]), 2)

    def test_rbxscene_roundtrip(self):
        setj = self.dir / "set.json"
        setj.write_text(json.dumps([{"name": "floor", "shape": "box", "centre": [0, 0, -0.5], "size": [40, 40, 1],
                                     "rot": np.eye(3).tolist(), "rgb": [0.5, 0.4, 0.3], "neon": False},
                                    {"name": "win_y_0", "shape": "box", "centre": [0, 20, 10], "size": [6, 0.2, 6],
                                     "rot": np.eye(3).tolist(), "rgb": [1, 1, 1], "neon": True}]), encoding="utf-8")
        for rig in ("r15", "r6"):
            out = rbxscene.export(self.dir / "bake", rig, setj, self.dir / f"t_{rig}.rbxmx", title="T")
            self.assertTrue(rbxscene.check(out)["ok"])
            self.assertLess(_roundtrip_error(out, rig, self.Z), 0.05)


def _cf(e):
    g = lambda k: float(e.find(k).text)
    return np.array([[g(f"R{i}{j}") for j in range(3)] for i in range(3)]), np.array([g("X"), g("Y"), g("Z")])


def _q(qx, qy, qz, qw):
    v = np.array([qw, qx, qy, qz])
    return FR.quat_to_mat(v / np.linalg.norm(v))


def _roundtrip_error(path, rig, Z):
    tree = ET.parse(path)
    mods = {it.find("Properties/string").text: it.find("Properties/ProtectedString").text
            for it in tree.iter("Item") if it.get("class") == "ModuleScript"}
    recs, i = {}, 1
    while f"Actor_W_{i}" in mods:
        src = mods[f"Actor_W_{i}"]
        start = int(src.split("start = ")[1].split(",")[0])
        for k, r in enumerate(src.split('recs = "')[1].rsplit('"', 1)[0].split(";")):
            recs[start + k] = [int(x) for x in r.split(",")] if r else None
        i += 1
    motors = {}
    for it in tree.iter("Item"):
        if it.get("class") == "Motor6D":
            pr = it.find("Properties")
            motors[pr.find("string").text] = (_cf(pr.find("CoordinateFrame[@name='C0']")),
                                              _cf(pr.find("CoordinateFrame[@name='C1']")))
    parts_tab, order, _ = FR.RIGS[rig]
    worst = 0.0
    for f, r in recs.items():
        if not r:
            continue
        world = {"HumanoidRootPart": (_q(*[x / 1e4 for x in r[3:7]]), np.array(r[:3]) / 100)}
        for j, p in enumerate(order):
            parent, joint, *_ = parts_tab[p]
            (C0R, C0p), (C1R, C1p) = motors[joint]
            R0, p0 = world[parent]
            Rj, pj = R0 @ C0R, p0 + R0 @ C0p
            Rj = Rj @ _q(*[x / 1e4 for x in r[7 + 4 * j: 11 + 4 * j]])
            world[p] = (Rj @ C1R.T, pj + Rj @ (-C1R.T @ C1p))
        local = {p: FR.quat_to_mat(Z[f"loc__W__{rig}__{p}"][f]) for p in order}
        fk = FR.fk(rig, local, Z[f"pos__W__{rig}"][f], FR.quat_to_mat(Z[f"quat__W__{rig}"][f]))
        for p in order:
            worst = max(worst, float(np.linalg.norm(world[p][1] - FR.P_B2R @ fk[p][2])))
    return worst


if __name__ == "__main__":
    unittest.main()
