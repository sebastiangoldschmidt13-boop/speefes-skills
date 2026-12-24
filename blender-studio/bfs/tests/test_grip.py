import math
import unittest

from bfs import grip, take

# a simple right arm: bones point down (-Z), the elbow bends back, the handle crosses the palm leaning forward
DOWN = ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))       # columns: x, bone direction (0,0,-1), z
ARM = {"upper_len": 0.28, "lower_len": 0.28, "hand_grip": (0.0, 0.066, 0.0),
       "hand_axis": take.unit((-0.92, 0.16, -0.36)), "forearm_rest": DOWN, "hand_rest": DOWN}
SHOULDER = (-0.25, 0.0, 1.3)


def frame(goal, aim, **more):
    return dict({"frame": 1, "shoulder": SHOULDER, "grip": goal, "aim": take.unit(aim), "pole": (-0.6, 0.6, -0.5),
                 "planted": False}, **more)


def reachable(free=(0.2, 0.3, 0.1, -0.1)):
    """A frame made from a pose the arm really has, so the solver has an exact answer to find."""
    seed = frame((-0.3, -0.3, 1.05), (0.0, -1.0, 0.0))
    got = grip.pose(ARM, seed, free)
    return frame(got["grip"], got["aim"])


class Maths(unittest.TestCase):
    def test_swing_takes_one_direction_onto_the_other(self):
        for a, b in (((0, 0, -1), (1, 1, 0)), ((1, 0, 0), (-1, 0, 0)), ((0, 1, 0), (0, 1, 0))):
            got = grip.apply(grip.swing(a, b), take.unit(a))
            self.assertLess(take.length(take.sub(got, take.unit(b))), 1e-6, (a, b))

    def test_turns(self):
        quarter = grip.about((0, 0, 1), math.pi / 2)
        self.assertAlmostEqual(grip.apply(quarter, (1, 0, 0))[1], 1.0)
        self.assertAlmostEqual(grip.turn_between(grip.IDENTITY, quarter), 90.0, places=5)
        self.assertAlmostEqual(grip.angle_between((1, 0, 0), (0, 3, 0)), 90.0, places=5)

    def test_the_sword_sits_along_the_grip_axis_with_square_axes(self):
        m = grip.sword_in_hand(ARM["hand_axis"])
        x, y, z = (tuple(row[i] for row in m) for i in range(3))
        self.assertLess(take.length(take.sub(z, take.unit(ARM["hand_axis"]))), 1e-6)
        for a, b in ((x, y), (y, z), (x, z)):
            self.assertAlmostEqual(take.dot(a, b), 0.0, places=6)
        self.assertGreater(x[1], 0.0)                      # the crossguard reaches forward along the hand
        with self.assertRaises(grip.GripError):
            grip.sword_in_hand((0.0, 1.0, 0.0))

    def test_planted(self):
        sword = {"grip_z": 0.17, "tip_z": 1.1}
        self.assertTrue(grip.planted({"grip": (0, 0, 0.8), "aim": (0, 0, -1.0)}, sword))
        self.assertFalse(grip.planted({"grip": (0, 0, 1.4), "aim": (0, 0, -1.0)}, sword))
        self.assertFalse(grip.planted({"grip": (0, 0, 0.8), "aim": (1.0, 0, 0)}, sword))


class Solving(unittest.TestCase):
    def test_a_pose_the_arm_has_is_found(self):
        wanted = reachable()
        got = grip.solve(ARM, [wanted])[0]
        self.assertLess(got["miss_m"], 0.005)
        self.assertLess(grip.angle_between(got["aim"], wanted["aim"]), 12.0)

    def test_the_limits_hold_even_when_the_aim_is_impossible(self):
        for aim in ((0, 0, 1), (0, 0, -1), (1, 0, 0), (0, 1, 0)):
            rows = grip.facts(ARM, [frame((-0.3, -0.35, 1.0), aim)], grip.solve(ARM, [frame((-0.3, -0.35, 1.0), aim)]))
            self.assertLessEqual(rows[0]["bend"], grip.LIMITS["bend"] + 0.5, aim)
            self.assertLessEqual(abs(rows[0]["turn"]), grip.LIMITS["turn"] + 0.5, aim)

    def test_the_sword_never_moves_in_the_hand(self):
        got = grip.solve(ARM, [reachable(), reachable((0.1, 0.2, 0.15, -0.05))])
        for pose in got:
            self.assertLess(grip.angle_between(pose["aim"], grip.apply(pose["hand"], ARM["hand_axis"])), 1e-4)
            held = take.add(pose["wrist"], grip.apply(pose["hand"], ARM["hand_grip"]))
            self.assertLess(take.length(take.sub(held, pose["grip"])), 1e-9)

    def test_frames_that_barely_differ_do_not_jump(self):
        frames = [frame((-0.3, -0.3 - 0.004 * i, 1.05), (0.2, -1.0, 0.2), frame=i) for i in range(8)]
        got = grip.solve(ARM, frames)
        for a, b in zip(got, got[1:]):
            self.assertLess(grip.turn_between(a["forearm"], b["forearm"]), 12.0)

    def test_out_of_reach_is_reported(self):
        far = frame((-0.3, -2.0, 1.0), (0, -1, 0))
        self.assertGreater(grip.solve(ARM, [far])[0]["miss_m"], 1.0)


class Judge(unittest.TestCase):
    def report(self, **change):
        row = {"frame": 10, "miss_m": 0.002, "bend": 30.0, "turn": 40.0, "drift_m": 0.0, "drift_deg": 0.0,
               "clear_m": 0.1}
        return {"held": [dict(row, **change)], "aim_off": [], "pops": []}

    def test_clean(self):
        self.assertTrue(grip.judge(self.report())["ok"])

    def test_each_fault(self):
        for change, words in (({"miss_m": 0.05}, "miss the grip"), ({"bend": 70.0}, "wrist"),
                              ({"turn": -140.0}, "forearm too far"), ({"drift_m": 0.01}, "slide"),
                              ({"drift_deg": 4.0}, "turn in the fist"), ({"clear_m": -0.02}, "into the body"),
                              ({"clear_m": None}, "into the body")):
            faults = " ".join(grip.judge(self.report(**change))["faults"])
            self.assertIn(words, faults, change)

    def test_the_blade_giving_way_and_snapping_joints(self):
        report = self.report()
        report["aim_off"] = [{"frame": 5, "deg": 55.0}]
        report["pops"] = [["forearm.R", 7, 50.0, 4.0]]
        faults = " ".join(grip.judge(report)["faults"])
        self.assertIn("from its path", faults)
        self.assertIn("pops", faults)

    def test_a_joint_may_be_fast_when_the_blade_is(self):
        report = self.report()
        report["pops"] = [["forearm.R", 7, 45.0, 30.0]]
        self.assertTrue(grip.judge(report)["ok"])

    def test_nothing_held_is_refused(self):
        with self.assertRaises(grip.GripError):
            grip.judge({"held": []})


class BlockHands(unittest.TestCase):
    def test_a_block_hand_holds_forward_outward_and_toward_the_end_of_the_arm(self):
        right, left = grip.held_direction("R"), grip.held_direction("L")
        self.assertLess(right[1], -0.6)                       # forward
        self.assertLess(right[0], 0.0)                        # outward on the right
        self.assertAlmostEqual(left[0], -right[0])
        self.assertAlmostEqual(sum(v * v for v in right), 1.0)


if __name__ == "__main__":
    unittest.main()
