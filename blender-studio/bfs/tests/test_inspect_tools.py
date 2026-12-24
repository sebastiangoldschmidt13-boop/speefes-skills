"""Inspection tools: raytrace (ray maths, occlusion through a set box and effects, hidden-run finder), rigid (rig family
from joint names, R15 mapping, rbxmx and glTF readers) and track (bake tracks, compare, HSV blob tracking on a video)."""
import _env  # noqa: F401
import json
import struct
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from bfs import fightperf, raytrace as RT, rigid, track

I3 = np.eye(3)


def tiny_perf():
    cam = {"u": 0, "tgt": "mid.chest", "d": 12, "yaw": 180, "pitch": 5, "lens": 30}
    return {"schema": "bs.fightperf.v1", "fps": 24, "duration": 1.0, "props": [],
            "actors": {"W": {"name": "W", "face": "smile", "colors": {}}, "M": {"name": "M", "face": "smirk", "colors": {}}},
            "shots": [{"n": 1, "t0": 0.0, "t1": 1.0, "light": "warm", "cam": [cam],
                       "actors": {"W": [{"u": 0, "at": [-2, 0], "yaw": -90, "pose": "guard"}],
                                  "M": [{"u": 0, "at": [2, 0], "yaw": 90, "pose": "guard"}]},
                       "fx": [{"type": "burst", "u0": 0.2, "u1": 0.8, "at": "M.head", "color": [1, 1, 1], "size": 1}]}]}


class RayMaths(unittest.TestCase):
    def test_box_hit_and_miss(self):
        c = np.array([[0.0, 5, 0]]); R = I3[None]; h = np.array([[1.0, 1, 1]])
        hit, t = RT.ray_boxes(np.zeros(3), np.array([0.0, 10, 0]), c, R, h)
        self.assertTrue(hit[0]); self.assertAlmostEqual(t[0], 0.4, places=6)
        hit, _ = RT.ray_boxes(np.zeros(3), np.array([10.0, 0, 0]), c, R, h)
        self.assertFalse(hit[0])
        hit, _ = RT.ray_boxes(np.zeros(3), np.array([0.0, 3, 0]), c, R, h)    # segment ends before the box
        self.assertFalse(hit[0])

    def test_rotated_box(self):
        a = np.pi / 4
        Rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
        c = np.array([[0.0, 5, 0]]); h = np.array([[0.2, 3, 0.2]])           # a thin slab turned 45 degrees
        hit, _ = RT.ray_boxes(np.array([1.5, 0, 0]), np.array([0.0, 10, 0]), c, Rz[None], h)
        self.assertTrue(hit[0], "the turned slab reaches x=1.5 near y=6.5")
        hit, _ = RT.ray_boxes(np.array([1.5, 0, 0]), np.array([0.0, 10, 0]), c, I3[None], h)
        self.assertFalse(hit[0], "unturned it does not")

    def test_ellipsoid(self):
        c = np.array([[0.0, 5, 0]]); rad = np.array([[0.5, 0.5, 2.0]])
        hit, t = RT.ray_ellipsoids(np.zeros(3), np.array([0.0, 10, 0]), c, I3[None], rad)
        self.assertTrue(hit[0]); self.assertAlmostEqual(t[0], 0.45, places=6)
        hit, _ = RT.ray_ellipsoids(np.array([0.0, 0, 1.5]), np.array([0.0, 10, 0]), c, I3[None], rad)
        self.assertTrue(hit[0], "tall axis reaches z=1.5")
        hit, _ = RT.ray_ellipsoids(np.array([1.0, 0, 0]), np.array([0.0, 10, 0]), c, I3[None], rad)
        self.assertFalse(hit[0])

    def test_qmat_identity_and_turn(self):
        self.assertTrue(np.allclose(RT.qmat([1, 0, 0, 0]), I3))
        q = [np.cos(np.pi / 4), 0, 0, np.sin(np.pi / 4)]                    # 90 degrees about z
        self.assertTrue(np.allclose(RT.qmat(q) @ [1, 0, 0], [0, 1, 0]))

    def test_unproject_round_trip(self):
        q = np.array([0.9, 0.1, 0.3, 0.2]); q /= np.linalg.norm(q)
        cam, R = np.array([1.0, 2, 3]), RT.qmat(q)
        for x, y, dpt in ((0.3, 0.7, 8.0), (0.5, 0.5, 2.0), (1.2, -0.1, 15.0)):
            p = RT.Scene.unproject(x, y, dpt, cam, R, 30)
            self.assertTrue(np.allclose(RT.Scene.project(p, cam, R, 30), (x, y, dpt)))

    def test_hidden_runs(self):
        frames = list(range(0, 20, 2))
        pf = {f: {"W": 0.9} for f in frames}
        for f in (6, 8, 10, 12):
            pf[f] = {"W": 0.1, "M": 0.2}
        pf[16] = {"W": 0.1}                                                  # a single bad sample is not a run
        runs = RT.hidden_runs(pf, frames, worst=0.35)
        self.assertEqual(len(runs), 1)
        self.assertEqual((runs[0]["f0"], runs[0]["f1"]), (6, 12))
        self.assertAlmostEqual(runs[0]["mean_best"], 0.2)


class SceneTrace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        fightperf.bake(tiny_perf(), d / "bake")
        cls.bake = d / "bake"
        cls.sc = RT.Scene(cls.bake, None, "r15")
        cls.f = 12

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_actors_project_in_frame(self):
        cam, R, lens = self.sc.camera(self.f)
        for a in ("W", "M"):
            head = self.sc.actor_parts(a, self.f)["Head"][1]
            x, y, dpt = self.sc.project(head, cam, R, lens)
            self.assertIsNotNone(x)
            self.assertTrue(0 < x < 1 and 0 < y < 1 and dpt > 0, (a, x, y, dpt))

    def test_wall_between_camera_and_actor_blocks(self):
        cam, R, lens = self.sc.camera(self.f)
        head = self.sc.actor_parts("M", self.f)["Head"][1]
        T, names, _ = self.sc.trace(cam, head, [], [])
        self.assertEqual((T, names), (1.0, []))
        mid = (cam + head) / 2
        wall = [("wall", mid, I3, np.array([3.0, 3.0, 3.0]))]
        T, names, _ = self.sc.trace(cam, head, wall, [])
        self.assertEqual(T, 0.0); self.assertEqual(names, ["wall"])

    def test_effect_dims_but_does_not_block(self):
        cam, R, lens = self.sc.camera(self.f)
        head = self.sc.actor_parts("M", self.f)["Head"][1]
        mid = (cam + head) / 2
        fx = [(0, "dust", "box", mid, I3, np.array([2.0, 2.0, 2.0]), 0.6)]
        T, names, fxn = self.sc.trace(cam, head, [], fx)
        self.assertAlmostEqual(T, 0.4); self.assertEqual(names, []); self.assertEqual(fxn, ["fx:dust"])
        T, _, _ = self.sc.trace(cam, head, [], fx, exclude_fx=(0,))
        self.assertEqual(T, 1.0)

    def test_reports_run(self):
        frames = list(range(0, self.sc.N, 4))
        rows, per_frame = RT.actor_report(self.sc, frames)
        self.assertTrue(rows and rows[0]["best_readable"] > 0.5, rows)
        self.assertEqual(RT.hidden_runs(per_frame, frames, 0.35), [])
        fxr = RT.fx_report(self.sc, list(range(self.sc.N)))
        self.assertTrue(any(r["fx"] == "burst" or r["frames"] > 0 for r in fxr), fxr)

    def test_track_bake_and_compare(self):
        tr = track.bake_tracks(self.bake, list(range(0, 24, 2)), ["M.head", "W.chest"])
        self.assertGreaterEqual(len(tr["M.head"]), 10)
        a = tr["M.head"]
        self.assertTrue(all(0 <= v[0] <= 1 for v in a.values()))
        same = track.compare(a, a)
        self.assertEqual(same["mean_dist"], 0.0)
        far = track.compare(a, tr["W.chest"])
        self.assertGreater(far["mean_dist"], 0.05, "the two fighters stand apart on screen")


class RigIdentify(unittest.TestCase):
    def test_families(self):
        def fam(names, parent=None):
            return rigid.classify({"name": "t", "joints": [(n, parent) for n in names]})
        r = fam(rigid.R15)
        self.assertEqual(r["family"], "roblox_r15"); self.assertEqual(r["r15_mapped"], "16/16")
        self.assertEqual(fam(rigid.R6)["family"], "roblox_r6")
        meta = ["spine", "spine.001", "spine.002", "spine.003", "spine.006", "upper_arm.L", "forearm.L", "hand.L", "upper_arm.R",
                "forearm.R", "hand.R", "thigh.L", "shin.L", "foot.L", "thigh.R", "shin.R", "foot.R"]
        r = fam(meta)
        self.assertEqual(r["family"], "rigify_metarig")
        self.assertEqual(r["r15_map"]["LeftUpperLeg"], "thigh.L")
        self.assertEqual(r["r15_map"]["LeftLowerLeg"], "shin.L")
        self.assertEqual(r["r15_map"]["RightLowerArm"], "forearm.R")
        mix = ["mixamorig:" + n for n in ("Hips", "Spine", "Spine1", "Spine2", "Neck", "Head", "LeftArm", "LeftForeArm", "LeftHand",
                                          "RightArm", "RightForeArm", "RightHand", "LeftUpLeg", "LeftLeg", "LeftFoot", "RightUpLeg",
                                          "RightLeg", "RightFoot")]
        r = fam(mix)
        self.assertEqual(r["family"], "mixamo")
        self.assertEqual(r["r15_map"]["LeftUpperLeg"], "mixamorig:LeftUpLeg", "UpLeg is the thigh, not the shin")
        self.assertEqual(r["r15_map"]["LeftLowerLeg"], "mixamorig:LeftLeg")
        unity = ["Hips", "Spine", "Chest", "Neck", "Head", "LeftUpperArm", "LeftLowerArm", "LeftHand", "LeftUpperLeg", "LeftLowerLeg", "LeftFoot"]
        self.assertEqual(fam(unity)["family"], "unity_humanoid")
        dog = ["root", "spine", "neck", "head", "leg.FL", "leg.FR", "leg.BL", "leg.BR", "tail.001", "tail.002"]
        self.assertEqual(fam(dog)["family"], "quadruped")
        self.assertEqual(fam(["a", "b", "c"])["family"], "custom")

    def test_rbxmx_nested_models_stay_apart(self):
        def motor(name, p0, p1):
            return (f'<Item class="Motor6D"><Properties><string name="Name">{name}</string>'
                    f'<Ref name="Part0">{p0}</Ref><Ref name="Part1">{p1}</Ref></Properties></Item>')

        def part(ref, name, inner=""):
            return f'<Item class="Part" referent="{ref}"><Properties><string name="Name">{name}</string></Properties>{inner}</Item>'

        def r6_model(tag):
            parts = [("HumanoidRootPart", ""), ("Torso", ""), ("Head", ""), ("Left Arm", ""), ("Right Arm", ""), ("Left Leg", ""), ("Right Leg", "")]
            refs = {n: f"{tag}{i}" for i, (n, _) in enumerate(parts)}
            motors = "".join(motor(n, refs["Torso"] if n != "Torso" else refs["HumanoidRootPart"], refs[n]) for n, _ in parts[1:])
            body = "".join(part(refs[n], n, motors if n == "Torso" else "") for n, _ in parts)
            return (f'<Item class="Model" referent="{tag}M"><Properties><string name="Name">{tag}</string></Properties>'
                    f'<Item class="Humanoid"><Properties><string name="Name">Humanoid</string></Properties></Item>{body}</Item>')
        xml = f'<roblox version="4"><Item class="Folder"><Properties><string name="Name">F</string></Properties>{r6_model("A")}{r6_model("B")}</Item></roblox>'
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "two.rbxmx"; p.write_text(xml, encoding="utf-8")
            res = rigid.identify(p)
        self.assertEqual(len(res), 2, [r["name"] for r in res])
        self.assertTrue(all(r["family"] == "roblox_r6" and r["confidence"] == 1.0 for r in res), res)

    def test_gltf_skin(self):
        names = rigid.R15
        nodes = [{"name": n} for n in names]
        nodes[1]["children"] = list(range(2, len(names)))
        gl = {"asset": {"version": "2.0"}, "nodes": nodes, "skins": [{"joints": list(range(len(names)))}]}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.gltf"; p.write_text(json.dumps(gl), encoding="utf-8")
            res = rigid.identify(p)
            js = json.dumps(gl).encode(); js += b" " * (-len(js) % 4)
            glb = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js)) + struct.pack("<II", len(js), 0x4E4F534A) + js
            q = Path(d) / "r.glb"; q.write_bytes(glb)
            res2 = rigid.identify(q)
        for r in (res[0], res2[0]):
            self.assertEqual(r["family"], "roblox_r15"); self.assertEqual(r["r15_mapped"], "16/16")


class RefTracking(unittest.TestCase):
    def test_hsv_blob_follows_and_ignores_far_blob(self):
        with tempfile.TemporaryDirectory() as d:
            vid = Path(d) / "dot.mp4"
            vw = cv2.VideoWriter(str(vid), cv2.VideoWriter_fourcc(*"mp4v"), 24, (320, 180))
            for f in range(24):
                im = np.zeros((180, 320, 3), np.uint8)
                cv2.circle(im, (40 + f * 10, 90), 8, (0, 255, 0), -1)            # green dot moving right
                if f >= 12:
                    cv2.circle(im, (300, 20), 14, (0, 255, 0), -1)              # a bigger green blob far away
                vw.write(im)
            vw.release()
            tr = track.ref_track_hsv(vid, list(range(24)), 45, 75, 120, 120)
        self.assertGreaterEqual(len(tr), 20)
        xs = [tr[f][0] for f in sorted(tr)]
        self.assertTrue(all(b >= a - 0.01 for a, b in zip(xs, xs[1:])), "keeps the moving dot, never jumps to the far blob")
        self.assertAlmostEqual(tr[0][0], 40 / 320, delta=0.02)


if __name__ == "__main__":
    unittest.main()
