import math
import unittest

import numpy as np

import _env  # noqa: F401

from bfs import accuracy, avatar, body, fit, layout, match, realcheck, skindetail, take as takes

CAM = {"pos": (0.0, -4.0, 1.6), "look": (0.0, 0.0, 0.8), "lens": 40.0}
FACE = [(-0.25, -0.25, 1.35), (-0.25, -0.25, 1.71), (0.25, -0.25, 1.35), (0.25, -0.25, 1.71), (0.0, -0.25, 1.53)]


def seen(cam, point):
    p = takes.project(cam, point)
    return [p[0], 1 - p[1]]


class Placement(unittest.TestCase):
    def test_a_floor_rectangle_comes_back_from_its_picture_points(self):
        corners = fit.rectangle(0.4, 0.8, math.radians(20), 2.0, 0.9)
        got = layout.footprint(CAM, [seen(CAM, c) for c in corners])
        self.assertAlmostEqual(got["width"], 2.0, delta=0.01)
        self.assertAlmostEqual(got["wide"], 0.9, delta=0.01)
        self.assertAlmostEqual(got["middle"][0], 0.4, delta=0.01)
        turn = math.degrees(math.atan2(got["across"][1], got["across"][0]))
        self.assertAlmostEqual(turn, 20.0, delta=0.5)

    def test_a_height_is_read_from_the_picture(self):
        foot = (0.3, 0.2, 0.0)
        top = seen(CAM, (0.3, 0.2, 0.75))
        self.assertAlmostEqual(layout.height_at(CAM, foot, top[1]), 0.75, delta=0.005)

    def test_a_box_at_a_depth_projects_back_onto_itself(self):
        spot = layout.place(CAM, [0.3, 0.2, 0.6, 0.7], 5.0)
        for corner, want in zip(spot["corners"], ((0.3, 0.7), (0.6, 0.7), (0.6, 0.2), (0.3, 0.2))):
            for a, b in zip(seen(CAM, corner), want):
                self.assertAlmostEqual(a, b, delta=0.002)

    def test_a_layout_is_checked(self):
        good = {"schema": layout.SCHEMA, "wall": {}, "floor": {}, "world": [0, 0, 0], "lamps": [],
                "pieces": [{"id": "bed", "kind": "bed", "ground": [[0, 1], [1, 1], [1, .8], [0, .8]]}]}
        layout.validate(good)
        for bad in ({"id": "x", "kind": "avatar", "box": [0, 0, 1, 1], "depth": 2}, {"id": "x", "kind": "bed", "ground": [[0, 1]]},
                    {"id": "x", "kind": "spaceship", "box": [0, 0, 1, 1], "depth": 2}):
            with self.assertRaises(layout.LayoutError):
                layout.validate(dict(good, pieces=[bad]))


class Fitting(unittest.TestCase):
    def test_the_camera_angle_is_found_again(self):
        truth = match.solve(FACE, [0.44, 0.3, 0.56, 0.47], (140.0, 6.0), 34.0)
        corners = fit.rectangle(-0.8, -0.9, math.radians(150), 2.05, 0.9)
        ground = [seen(truth, c) for c in corners]
        got = fit.camera(FACE, [0.44, 0.3, 0.56, 0.47], ground, (2.05, 0.9), (132.0, 11.0, 40.0), behind=-3.0)
        self.assertLess(got["worst_error"], 0.012, got)
        # turning the camera and the floor thing together draws the same picture: only their difference is fixed
        relative = fit.turn_between(got["view"][0], got["rectangle"]["turn_deg"])
        self.assertAlmostEqual(relative, 150.0 - 140.0, delta=4)
        self.assertAlmostEqual(got["view"][1], 6.0, delta=4)         # the lens is only loosely fixed: not asserted

    def test_facing_and_movement(self):
        front = fit.facing_of({"pos": (0.0, -3.0, 1.5), "look": (0.0, 0.0, 1.5), "lens": 50}, FACE)
        self.assertEqual((front["side"], front["looks"]), ("front", "toward"))
        behind = fit.facing_of({"pos": (0.0, 3.0, 1.5), "look": (0.0, 0.0, 1.5), "lens": 50}, FACE)
        self.assertEqual((behind["side"], behind["looks"]), ("back", "away"))
        side = fit.facing_of({"pos": (3.0, 0.0, 1.5), "look": (0.0, 0.0, 1.5), "lens": 50}, FACE)
        self.assertEqual(side["side"], "profile")
        self.assertIn(side["looks"], ("left", "right"))
        self.assertEqual(fit.screen_move((0.5, 0.5), (0.6, 0.51)), "right")
        self.assertEqual(fit.screen_move((0.5, 0.5), (0.5, 0.501)), "still")
        self.assertAlmostEqual(fit.turn_between(170, -170), 20)

    def test_a_foot_goes_where_the_picture_shows_it(self):
        spot = (0.2, -0.3, 0.112)
        target = fit.limb_target(CAM, seen(CAM, spot), 0.112)
        for a, b in zip(target, spot):
            self.assertAlmostEqual(a, b, delta=0.002)
        self.assertEqual(fit.parse_point("foot.L=0.4,0.9@floor"), ("foot", "L", (0.4, 0.9), 0.112))
        with self.assertRaises(fit.FitError):
            fit.parse_point("tail=1,2@3")


class Body(unittest.TestCase):
    START = {"turn": 0.0, "hips_drop": 0.3, "bends": {"spine": [5, 0, 0]}, "hands": {"L": [0.3, -0.5, 0.7], "R": [-0.3, -0.5, 0.7]},
             "feet": {"L": [0.1, -0.4, 0.1], "R": [-0.1, -0.4, 0.1]}, "elbows": {"L": [1, 0, 0], "R": [-1, 0, 0]}}

    def test_parameters_go_in_and_come_back(self):
        names, values, steps, priors = body.parameters(self.START)
        self.assertEqual(len(names), len(values))
        values[names.index("turn")] = 25.0
        values[names.index("hands.L.2")] = 0.9
        pose = body.values_of(self.START, names, values)
        self.assertEqual((pose["turn"], pose["hands"]["L"][2]), (25.0, 0.9))
        self.assertAlmostEqual(pose["bends"]["chest"][0], 0.45 * 5)

    def test_depth_inside_a_turned_box(self):
        box = {"centre": [0, 0, 0.5], "size": [2.0, 1.0, 0.2], "turn": 90}
        self.assertAlmostEqual(body.depth_in((0.0, 0.0, 0.5), box), 0.1)
        self.assertEqual(body.depth_in((0.8, 0.0, 0.5), box), 0.0)                # turned: x is now the short side
        self.assertGreater(body.depth_in((0.0, 0.8, 0.5), box), 0.0)

    def test_the_pose_goes_into_a_new_take(self):
        job = {"head_moves": [{"t": 0.0, "add": [0, 0, 0]}, {"t": 1.0, "add": [2, 0, -3]}]}
        values = dict(self.START, bends={"spine": [5, 0, 0], "chest": [2, 0, 0], "head": [1, 0, 10]})
        spec = {"seconds": 2.0, "body": {}, "hands": {}, "feet": {}}
        out = body.into_take(spec, job, values)
        self.assertEqual(out["body"]["head"][1]["rot"], [3.0, 0.0, 7.0])
        self.assertEqual(out["hands"]["L"][0]["pole"], [1.0, 0.0, 0.0])
        self.assertEqual(out["feet"]["R"][0]["pole"], [-0.25, -1.0, 0.0])           # knees forward unless said
        self.assertEqual(out["feet"]["L"][0]["pitch"], 0.0)
        self.assertEqual(spec["body"], {})
        with self.assertRaises(body.BodyError):
            body.check_job({"schema": body.SCHEMA, "points": {"wing": {"at": [0, 0]}}, "start": self.START})


class SceneJudging(unittest.TestCase):
    REPORT = {"pairs": [{"a": "bed", "b": "hero", "depth_m": 0.09, "frame": 8, "objects": ["m", "c"]},
                        {"a": "chair", "b": "floor", "depth_m": 0.005, "frame": 8, "objects": ["l", "f"]}],
              "support": [{"group": "patient", "on": "bed", "gap_m": 0.08, "frame": 8}, {"group": "stand", "on": None, "gap_m": 0.0, "frame": 8}],
              "objects": [{"group": "lamp", "kind": "device", "objects": 4, "untextured": ["a", "b", "c"], "flat": [], "hard_edged": []},
                          {"group": "bed", "kind": "bed", "objects": 2, "untextured": [], "flat": ["x"], "hard_edged": []}]}

    def test_inside_and_floating_are_named(self):
        words = " | ".join(realcheck.physics(self.REPORT))
        self.assertIn("bed is 9 cm inside the character", words)
        self.assertIn("patient floats: 8 cm above the bed", words)
        self.assertNotIn("chair", words)
        own = dict(self.REPORT, self=[{"parts": ["hand.L", "thigh.R"], "depth_m": 0.08, "frame": 3}])
        self.assertIn("hand.L is 8 cm inside its thigh.R", " ".join(realcheck.physics(own)))
        self.assertLess(realcheck.scores(own)["position"], realcheck.scores(self.REPORT)["position"] + 1e-9)
        marks = realcheck.scores(self.REPORT)
        self.assertLess(marks["position"], 50)
        making = " | ".join(realcheck.making(self.REPORT))
        self.assertIn("one plain colour", making)
        self.assertIn("bed: 1 flat", making)


class Accuracy(unittest.TestCase):
    def test_an_object_is_placed_sized_and_lit(self):
        same = accuracy.element_check([0.2, 0.2, 0.4, 0.5], [0.2, 0.2, 0.4, 0.5])
        self.assertEqual((same["place"], same["size"], same["words"]), (100, 100, []))
        off = accuracy.element_check([0.2, 0.2, 0.4, 0.5], [0.4, 0.2, 0.8, 0.5])
        self.assertLess(off["score"], 50)
        self.assertIn("left", " ".join(off["words"]))
        dark = np.full((60, 80, 3), 40, np.uint8)
        light = np.full((60, 80, 3), 120, np.uint8)
        row = accuracy.element_check([0, 0, 1, 1], [0, 0, 1, 1], light, dark)
        self.assertIn("brighter", " ".join(row["words"]))
        head_only = accuracy.element_check([0, 0, 1, 1], None, light, light, geometry=False)
        self.assertIsNone(head_only["place"])

    def test_totals_ignore_what_was_not_measured_and_report_progress(self):
        self.assertEqual(accuracy.overall({"picture": 80, "film": None}), 80.0)
        before = {"overall": 70.0, "areas": {"picture": 70, "pose": 90}}
        now = {"overall": 78.0, "areas": {"picture": 82, "pose": 80}}
        words = " | ".join(accuracy.since(before, now))
        self.assertIn("overall: 70.0 -> 78.0 (nearer)", words)
        self.assertIn("pose: 90 -> 80 (further)", words)
        self.assertEqual(accuracy.pose_score({"parts": [{"off": 0.0}], "inside": []}), 100.0)


class Skins(unittest.TestCase):
    def skin(self):
        s = np.zeros((64, 64, 4), np.uint8)
        for face in skindetail.faces(slim=True):
            if face["layer"] == "base":
                s[face["y"]:face["y"] + face["h"], face["x"]:face["x"] + face["w"]] = (60, 120, 100, 255)
        s[8:16, 8:16] = (220, 170, 130, 255)
        s[12, 10] = s[12, 13] = (20, 60, 200, 255)
        return s

    def test_finer_skins_keep_shape_colour_and_eyes(self):
        small = self.skin()
        big = skindetail.detail(small, 4)
        self.assertEqual(big.shape, (256, 256, 4))
        self.assertTrue(np.array_equal(big[..., 3], np.repeat(np.repeat(small[..., 3], 4, 0), 4, 1)))
        self.assertTrue(np.array_equal(big[48:52, 40:44, :3], np.repeat(np.repeat(small[12:13, 10:11, :3], 4, 0), 4, 1)))
        body_ = big[80:128, 80:112, :3].astype(float)
        self.assertGreater(body_.std(axis=(0, 1)).max(), 3.0)                     # texture where it was flat
        self.assertLess(np.abs(body_.mean(axis=(0, 1)) - (60, 120, 100)).max(), 14.0)
        with self.assertRaises(skindetail.SkinError):
            skindetail.detail(small, 3)

    def test_eyes_can_be_shut_and_arm_width_is_read(self):
        small = self.skin().astype(np.float32) / 255
        shut, count = avatar.shut_eyes(small)
        self.assertEqual(count, 2)
        self.assertLess(float(shut[12, 10, :3].mean()), float(small[10, 10, :3].mean()))
        self.assertEqual(avatar.arms_of(small[..., 3]), "slim")
        wide = small.copy()
        wide[20:32, 54:56, 3] = 1.0
        self.assertEqual(avatar.arms_of(wide[..., 3]), "classic")


class FacingPerReferenceShot(unittest.TestCase):
    def test_one_running_camera_answers_several_reference_shots(self):
        keys = [{"t": 0.0, "pos": [0, -4, 1], "look": [0, 0, 1]}, {"t": 2.0, "pos": [0, -4, 1], "look": [0, 0, 1]}]
        spec = {"fps": 30, "seconds": 2.0, "camera": {"smooth_s": 0.0, "shots": [{"from_s": 0.0, "keys": keys}]}}
        face = [[-0.25, 0, 0.8], [0.25, 0, 0.8], [-0.25, 0, 1.2], [0.25, 0, 1.2], [0, 0, 1]]
        report = {"face_points": [face] * 60}
        target = {"shots": [{"no": 1, "start_s": 0.0, "end_s": 1.0, "moves": "still"},
                            {"no": 2, "start_s": 1.0, "end_s": 2.0, "moves": "still"},
                            {"no": 3, "start_s": 5.0, "end_s": 6.0, "moves": "left"}]}
        out = fit.facing_report(spec, report, target)
        self.assertEqual([row["shot"] for row in out["shots"]], [1, 2])      # shot 3 is past our film
        self.assertEqual(out["faults"], [])


class SceneCheckFrames(unittest.TestCase):
    def test_the_whole_of_a_long_shot_is_looked_at(self):
        keys = [{"t": 0.0, "pos": [0, -4, 1], "look": [0, 0, 1]}, {"t": 2.8, "pos": [0, -4, 1], "look": [0, 0, 1]}]
        spec = {"fps": 30, "seconds": 2.8, "camera": {"shots": [{"from_s": 0.0, "keys": keys}]}}
        frames = realcheck.check_frames(spec)
        self.assertEqual((frames[0], frames[-1]), (1, 84))
        self.assertLessEqual(max(b - a for a, b in zip(frames, frames[1:])), 12)


class OneLimbOnly(unittest.TestCase):
    def test_a_job_can_free_just_one_arm(self):
        start = {"turn": 0, "hips_drop": 0.3, "bends": {}, "hands": {"L": [0, 0, 1], "R": [0, 0, 1]},
                 "feet": {"L": [0, 0, 0.1], "R": [0, 0, 0.1]}, "elbows": {"L": [1, 0, 0], "R": [-1, 0, 0]}}
        names = body.parameters(start)[0]
        job = {"only": ["hands.R", "foot_pitch.L"]}
        self.assertEqual({names[i] for i in body.free_of(job, names)}, {"hands.R.0", "hands.R.1", "hands.R.2", "foot_pitch.L"})
        self.assertEqual(len(body.free_of({}, names)), len(names))
        full = {"schema": body.SCHEMA, "points": {"head": {"at": [0.5, 0.5]}}, "start": start, "only": ["tail"]}
        with self.assertRaises(body.BodyError):
            body.check_job(full)


if __name__ == "__main__":
    unittest.main()
