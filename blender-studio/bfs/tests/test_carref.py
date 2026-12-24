"""Tests for bfs.carref: camera solve from landmarks on a known synthetic camera, back-projection round trip, the
move-to-ray correction, silhouette IoU bands and the gates' nearer/further. Pure Python (numpy, OpenCV, SciPy): no
Blender, no reference images."""

import unittest

import numpy as np

from _env import TempRootsCase  # noqa: F401

from bfs import carref as cr

W, H = 3840, 2160


def car_points():
    """A box of car-like landmarks: wheels, lamps, roof corners, tail."""
    pts = []
    for x in (0.0, -2.55):
        for y in (-0.95, 0.95):
            pts += [(x, y, 0.33), (x, y, 0.0)]
    pts += [(0.85, 0.6, 0.55), (0.85, -0.6, 0.55), (-3.55, 0.5, 0.6), (-3.55, -0.5, 0.6), (-1.6, 0.6, 1.2),
            (-1.6, -0.6, 1.2), (-3.65, 0.0, 0.17), (0.9, 0.0, 0.2)]
    return np.array(pts, float)


def true_params():
    from scipy.spatial.transform import Rotation
    # camera 7 m in front-right, 1.5 m up, looking at the car's middle; OpenCV world->camera
    C = np.array([4.5, -5.5, 1.5])
    target = np.array([-1.3, 0.0, 0.5])
    z = (target - C) / np.linalg.norm(target - C)
    x = np.cross(z, [0, 0, 1.0])
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.vstack([x, y, z])
    t = -R @ C
    f = 85 / 36.0 * W
    return np.r_[Rotation.from_matrix(R).as_rotvec(), t, f], C


class SolveTests(unittest.TestCase):
    def test_recovers_known_camera(self):
        p, C = true_params()
        X = car_points()
        U, depth = cr.project(X, p, W, H)
        self.assertTrue((depth > 0).all())
        est, _ = cr.solve_camera(X, U, W, H)
        U2, _ = cr.project(X, est, W, H)
        self.assertLess(np.abs(U2 - U).max(), 0.5)
        cam = cr.to_blender(est, W)
        self.assertAlmostEqual(cam["lens"], 85.0, delta=0.5)
        self.assertLess(np.linalg.norm(np.array(cam["location"]) - C), 0.02)

    def test_camera_never_below_ground(self):
        p, C = true_params()
        X = car_points()[[8, 9, 10, 11, 12, 13]]            # lamps, tail and roof only: near-flat from some views
        U, _ = cr.project(X, p, W, H)
        est, _ = cr.solve_camera(X, U, W, H)
        self.assertGreater(cr.to_blender(est, W)["location"][2], 0.05)

    def test_too_few_points(self):
        with self.assertRaises(cr.CarRefError):
            cr.solve_camera(car_points()[:3], np.zeros((3, 2)), W, H)

    def test_backproject_round_trip(self):
        p, _ = true_params()
        cam = cr.to_blender(p, W)
        X = car_points()
        U, _ = cr.project(X, p, W, H)
        for Xi, u in zip(X, U):
            got = cr.backproject(cam, u[0], u[1], "x", Xi[0], W, H)
            self.assertLess(np.linalg.norm(got - Xi), 1e-3)

    def test_move_to_ray_finds_the_offset(self):
        p, _ = true_params()
        cam = cr.to_blender(p, W)
        X = car_points()
        U, _ = cr.project(X, p, W, H)
        wrong = X[6] + np.array([0.0, 0.0, 0.05])          # model lamp 5 cm too high
        mv = cr.move_to_ray(wrong, U[6], cam, W, H)
        self.assertLess(np.linalg.norm(wrong + mv - X[6]), 0.01)

    def test_solve_frames_reports_missing_and_moves(self):
        p, _ = true_params()
        X = car_points()
        U, _ = cr.project(X, p, W, H)
        names = [f"p{i}" for i in range(len(X))]
        ref = {"size": [W, H], "frames": {"f": {"points": {n: u.tolist() for n, u in zip(names, U)},
                                                "anchors": names[:8]}}}
        ref["frames"]["f"]["points"]["ghost"] = [10, 10]
        model = {n: x.tolist() for n, x in zip(names, X)}
        res = cr.solve_frames(ref, model)
        fr = res["frames"]["f"]
        self.assertEqual(fr["missing"], ["ghost"])
        self.assertLess(fr["rms_px_all"], 1.0)


class SilhouetteGateTests(unittest.TestCase):
    def test_iou_bands(self):
        a = np.zeros((100, 200), bool)
        b = np.zeros((100, 200), bool)
        a[20:80, 20:180] = True
        b[20:80, 20:170] = True                            # reference narrower on the right
        iou, bands, _, _ = cr.iou_bands(a, b, floor_cut=0.0)
        self.assertAlmostEqual(iou, 150 / 160, places=2)
        self.assertGreater(bands["right"]["only_model_px"], 0)
        self.assertEqual(bands["left"]["only_model_px"], 0)

    def test_gates_order_and_since_last(self):
        match = {"size": [W, H], "frames": {"f": {"camera": {}, "rms_px_anchor": 8.0, "points": {
            "a": {"err_px": 100.0, "move_m": [0, 0, 0.05]}, "b": {"err_px": 5.0, "move_m": [0, 0, 0]}}}}}
        sil = {"f": {"iou": 0.9}}
        dims = {"length": {"m": 4.52, "target": 4.52, "delta_mm": 2.0}}
        g1 = cr.gates(match, sil, dims)
        self.assertEqual(g1["rows"][0]["item"], "f:a")        # worst first
        self.assertFalse(g1["all_pass"])
        match["frames"]["f"]["points"]["a"]["err_px"] = 20.0
        sil["f"]["iou"] = 0.95
        g2 = cr.gates(match, sil, dims, prev=g1)
        since = {r["item"]: r.get("since_last") for r in g2["rows"]}
        self.assertEqual(since["f:a"], "nearer")
        self.assertTrue(g2["all_pass"])



class ClipFarTest(unittest.TestCase):
    def test_far_leak_dropped_near_miss_kept(self):
        model = np.zeros((500, 500), bool); model[50:450, 50:450] = True   # 400 px: kernel 17, reach 8 px
        vid = model.copy(); vid[50:450, 450:452] = True       # a 2 px miss right at the edge: a real model error
        vid[0:10, 0:500] = True                                # a strip 40 px away: a GrabCut leak
        out, dropped = cr.clip_far(model, vid, 0.04)
        self.assertTrue(out[200, 451])
        self.assertFalse(out[5, 200])
        self.assertEqual(dropped, 5000)
        self.assertEqual(cr.clip_far(model, vid, 0)[1], 0)


class DiagnoseTest(unittest.TestCase):
    def test_finds_a_misread_point(self):
        rng = np.random.default_rng(3)
        X = rng.uniform([-3.5, -1, 0], [1, 1, 1.3], (10, 3))
        rvec, tvec = cr.look_at(np.array([4.0, -6.0, 1.2]), np.array([-1.2, 0, 0.5]))
        p = np.r_[rvec, tvec, 3840 * 70 / 36]
        U = cr.project(X, p, 3840, 2160)[0]
        U[4] += [140, -90]                                   # one point read in the wrong place
        names = [f"p{i}" for i in range(10)]
        ref = {"size": [3840, 2160], "frames": {"f": {"points": {n: u.tolist() for n, u in zip(names, U)}}}}
        d = cr.diagnose(ref, {n: x.tolist() for n, x in zip(names, X)}, "f")
        self.assertIn("p4", d["verdict"])
        self.assertLess(d["leave_one_out"]["p4"]["rest_rms"], 2.0)


class AuditTest(unittest.TestCase):
    def test_built_flat_missing_skip(self):
        det = {"details": [
            {"id": "A", "name": "vent", "seen": ["f1"], "objects": ["SPR_vent"]},
            {"id": "B", "name": "grille", "seen": ["f1", "f2"], "objects": ["SPR_grille"]},
            {"id": "C", "name": "handle", "seen": ["f2"], "objects": ["SPR_handle"]},
            {"id": "D", "name": "badge", "seen": ["f1"], "objects": [], "status": "skip", "why": "mark"}]}
        man = {"SPR_vent_L": {"flat": False}, "SPR_vent_R": {"flat": True}, "SPR_grille": {"flat": True}}
        r = cr.audit(det, man)
        st = {row["id"]: row["status"] for row in r["rows"]}
        self.assertEqual(st, {"A": "built", "B": "flat", "C": "missing", "D": "skip"})
        self.assertEqual(r["coverage"], {"f1": 0.5, "f2": 0.0})
        self.assertFalse(r["all_built"])

if __name__ == "__main__":
    unittest.main()


class LinesTest(unittest.TestCase):
    def _cam(self):
        # camera 10 m behind the car on the -x axis looking +x (Blender: -Z forward, Y up)
        from scipy.spatial.transform import Rotation
        R = np.column_stack([[0, -1, 0], [0, 0, 1], [-1, 0, 0]]).astype(float)   # cam x,y,z axes in world
        q = Rotation.from_matrix(R).as_quat()
        return {"location": [-10.0, 0.0, 0.5], "rotation_quaternion": [q[3], q[0], q[1], q[2]], "lens": 50.0}

    def test_project_roundtrip(self):
        cam = self._cam()
        X = np.array([[-3.5, 0.4, 0.6], [-3.5, -0.4, 0.3]])
        P = cr.blender_project(cam, X, 3840, 2160)
        for (u, v), x in zip(P, X):
            back = cr.backproject(cam, u, v, "x", -3.5, 3840, 2160)
            np.testing.assert_allclose(back, x, atol=1e-6)

    def test_lines_score_perfect_and_off(self):
        cam = self._cam()
        line3d = np.array([[-3.5, y, 0.35] for y in np.linspace(-0.6, 0.6, 13)])
        px = cr.blender_project(cam, line3d, 3840, 2160).tolist()
        ref = {"size": [3840, 2160], "frames": {"t": {"lines": {"lip": {"px": px}}}}}
        match = {"size": [3840, 2160], "frames": {"t": {"camera": cam}}}
        r = cr.lines_score(ref, {"lip": {"points": line3d.tolist()}}, match)
        self.assertEqual(r["accuracy"], 1.0)
        off = line3d + np.array([0, 0, 0.10])                 # 10 cm too high: well outside 0.5 % of the width
        r = cr.lines_score(ref, {"lip": {"points": off.tolist()}}, match)
        self.assertLess(r["accuracy"], 0.05)
        self.assertGreater(r["frames"]["t"]["lines"]["lip"]["mean_px"], 19.2)

    def test_point_polyline_distance(self):
        d = cr.point_polyline_distance([[5, 3], [20, 0]], [[0, 0], [10, 0]])
        np.testing.assert_allclose(d, [3, 10])
