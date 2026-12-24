"""The body: proportions add up, limbs keep their lengths, feet stand on the ground, poses differ, build changes thickness."""
import _env  # noqa: F401
import math
import unittest

import numpy as np

from bfs import humanbody as hb


def dist(j, a, b):
    return float(np.linalg.norm(j[a] - j[b]))


class Proportions(unittest.TestCase):
    def test_the_segment_fractions_add_up_to_the_height(self):
        f = hb.FRACTION
        self.assertAlmostEqual(f["foot_height"] + f["shank"] + f["thigh"] + f["trunk"] + f["neck"] + f["head"], 1.0, delta=0.005)

    def test_the_head_top_is_at_the_asked_height_for_every_pose(self):
        for pose in hb.POSES:
            for height in (1.55, 1.75, 1.95):
                body = hb.parts(height, 0.5, pose)
                top = body["skeleton"]["head_top"][2]
                self.assertAlmostEqual(top, height, delta=height * 0.06, msg=(pose, height))

    def test_limb_lengths_are_kept_in_every_pose(self):
        H = 1.8
        for pose in hb.POSES:
            j = hb.skeleton(H, pose)
            for side in "LR":
                self.assertAlmostEqual(dist(j, f"hip_{side}", f"knee_{side}"), hb.FRACTION["thigh"] * H, delta=0.02, msg=(pose, side))
                self.assertAlmostEqual(dist(j, f"knee_{side}", f"ankle_{side}"), hb.FRACTION["shank"] * H, delta=0.02)
                self.assertAlmostEqual(dist(j, f"shoulder_{side}", f"elbow_{side}"), hb.FRACTION["upper_arm"] * H, delta=0.005)
                self.assertAlmostEqual(dist(j, f"elbow_{side}", f"wrist_{side}"), hb.FRACTION["forearm"] * H, delta=0.005)

    def test_the_feet_stand_on_the_ground_and_the_knees_are_between_hip_and_ankle(self):
        for pose in hb.POSES:
            j = hb.skeleton(1.75, pose)
            for side in "LR":
                self.assertAlmostEqual(j[f"ankle_{side}"][2], hb.FRACTION["foot_height"] * 1.75, places=6)
                self.assertLess(j[f"knee_{side}"][2], j[f"hip_{side}"][2])
                self.assertGreater(j[f"knee_{side}"][2], j[f"ankle_{side}"][2])

    def test_left_and_right_are_mirror_images_when_standing(self):
        j = hb.skeleton(1.75, "stand")
        for name in ("hip", "knee", "ankle", "shoulder", "elbow", "wrist"):
            l, r = j[f"{name}_L"], j[f"{name}_R"]
            self.assertAlmostEqual(l[0], -r[0], places=6, msg=name)
            self.assertAlmostEqual(l[1], r[1], places=6, msg=name)
            self.assertAlmostEqual(l[2], r[2], places=6, msg=name)

    def test_walking_puts_one_foot_ahead_and_swings_the_arms_against_the_legs(self):
        j = hb.skeleton(1.75, "walk")
        self.assertGreater(abs(j["ankle_L"][1] - j["ankle_R"][1]), 0.2)
        leg_ahead_left = j["ankle_L"][1] > j["ankle_R"][1]
        arm_ahead_left = j["wrist_L"][1] > j["wrist_R"][1]
        self.assertNotEqual(leg_ahead_left, arm_ahead_left)                 # the arm opposite the leading leg swings forward

    def test_working_leans_the_trunk_and_bends_the_arms_forward(self):
        stand, work = hb.skeleton(1.75, "stand"), hb.skeleton(1.75, "work")
        self.assertGreater(work["neck_base"][1], stand["neck_base"][1] + 0.05)
        self.assertGreater(work["wrist_L"][1], stand["wrist_L"][1] + 0.2)


class Shapes(unittest.TestCase):
    def test_build_makes_the_body_thicker_not_taller(self):
        slight, heavy = hb.parts(1.75, 0.0), hb.parts(1.75, 1.0)
        self.assertAlmostEqual(hb.total_height(slight), hb.total_height(heavy), places=6)
        thigh = lambda b: [c for c in b["capsules"] if c[0] == "thigh_L"][0][3]
        self.assertGreater(thigh(heavy), thigh(slight) * 1.2)
        belly = lambda b: b["torso_rings"][2][3]
        self.assertGreater(belly(heavy), belly(slight))

    def test_the_parts_are_complete_and_symmetrical_in_size(self):
        body = hb.parts(1.8, 0.5, "stand")
        names = [c[0] for c in body["capsules"]]
        for part in ("thigh", "shank", "upper_arm", "forearm", "hand"):
            self.assertIn(f"{part}_L", names)
            self.assertIn(f"{part}_R", names)
        self.assertIn("neck", names)
        self.assertEqual([e[0] for e in body["ellipsoids"]], ["head", "foot_L", "foot_R"])
        self.assertEqual(len(body["torso_rings"]), 6)
        self.assertTrue(all(c[3] >= c[4] > 0 for c in body["capsules"]))          # each limb tapers

    def test_the_torso_rings_climb_and_the_shoulders_are_wider_than_the_hips(self):
        rings = hb.parts(1.75)["torso_rings"]
        zs = [r[0] for r in rings]
        self.assertTrue(all(b > a for a, b in zip(zs, zs[1:])))
        self.assertGreater(rings[3][2], rings[0][2])

    def test_bad_input_is_refused_and_the_command_runs(self):
        with self.assertRaises(hb.BodyError):
            hb.skeleton(1.75, "dance")
        with self.assertRaises(hb.BodyError):
            hb.parts(1.75, 1.5)
        self.assertEqual(hb.main(["show", "--height", "1.8", "--pose", "walk"]), 0)
        self.assertEqual(hb.main(["show", "--pose", "nope"]), 2)


if __name__ == "__main__":
    unittest.main()
