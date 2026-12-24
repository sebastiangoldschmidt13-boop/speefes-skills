"""The held-thing keys follow the hand, and the check names a floating, misplaced or sunk object."""
import unittest

import _env  # noqa: F401

from bfs import hold


def rows(n=7):
    return [{"frame": i + 1, "palm": [0.1 * i, 0.0, 1.0], "axis": [0.0, 0.0, 2.0]} for i in range(n)]


class Keys(unittest.TestCase):
    def test_keys_follow_the_hand_and_keep_the_last_frame(self):
        keys = hold.held_keys(rows(), 30)
        self.assertEqual([k["t"] for k in keys], [0.0, round(2 / 30, 4), round(4 / 30, 4), round(6 / 30, 4)])
        self.assertEqual(keys[-1]["grip"], [0.6, 0.0, 1.0])
        self.assertEqual(keys[0]["aim"], [0.0, 0.0, 1.0])                       # made a unit direction

    def test_a_fixed_aim_and_a_single_frame(self):
        keys = hold.held_keys(rows(1), 30, aim=(1.0, 0.0, 0.0))
        self.assertEqual(len(keys), 2)
        self.assertEqual(keys[0]["aim"], [1.0, 0.0, 0.0])
        with self.assertRaises(hold.HoldError):
            hold.held_keys([], 30)

    def test_the_new_take_uses_the_prop_and_the_hand_leads(self):
        spec = {"fps": 30, "assets": {"sword": "a.blend"}, "hands": {"R": [{"t": 0, "at": [0, 0, 0], "grab": 1}]},
                "sword": []}
        out = hold.follow_take(spec, "library/props/letter.blend", rows(), "R")
        self.assertEqual(out["assets"]["sword"], "library/props/letter.blend")
        self.assertEqual(out["hands"]["R"][0]["grab"], 0)
        self.assertEqual(spec["assets"]["sword"], "a.blend")                    # the old take is untouched


class Judge(unittest.TestCase):
    def test_a_held_thing_passes_and_faults_are_named(self):
        good = [{"frame": f, "palm_m": 0.01, "touch_m": 0.004, "inside": {}} for f in (1, 4, 7)]
        self.assertTrue(hold.judge(good)["ok"])
        bad = [{"frame": 1, "palm_m": 0.2, "touch_m": 0.08, "inside": {"head": 0.06}}]
        words = " ".join(hold.judge(bad)["faults"])
        self.assertIn("out of the palm", words)
        self.assertIn("floats 8 cm", words)
        self.assertIn("inside the head", words)

    def test_nothing_measured_is_not_ok(self):
        self.assertFalse(hold.judge([])["ok"])

    def test_vector_text(self):
        self.assertEqual(hold.vector("0,1,-2.5"), (0.0, 1.0, -2.5))
        with self.assertRaises(hold.HoldError):
            hold.vector("1,2")


if __name__ == "__main__":
    unittest.main()
