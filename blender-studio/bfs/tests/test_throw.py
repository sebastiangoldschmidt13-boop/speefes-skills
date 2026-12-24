"""A throw: held, released, flying under gravity, hitting its target, ringing, and judged."""
import _env  # noqa: F401
import unittest

from bfs import take as takes, throw
from test_take import small


def held_take():
    hand = [{"t": 0, "at": [0.0, 0.0, 1.5]}, {"t": 2, "at": [0.0, 0.0, 1.5]}]
    return small(hands={"R": hand, "L": hand},
                 sword=[{"t": 0, "grip": [0.0, 0.0, 1.5], "aim": [0, -1, 0]}, {"t": 2, "grip": [0.0, 0.0, 1.5], "aim": [0, -1, 0]}])


class Throw(unittest.TestCase):
    def test_gravity_and_the_velocity_to_a_target_agree(self):
        v = throw.velocity_to([0, 0, 1.5], [0, -4, 1.0], 0.2)
        end = throw.position([0, 0, 1.5], v, 0.2)
        for got, want in zip(end, [0, -4, 1.0]):
            self.assertAlmostEqual(got, want, places=6)

    def test_it_stays_in_the_hand_then_leaves_and_the_tip_reaches_the_target(self):
        made = throw.fly(held_take(), release=10, target=[0.0, -4.0, 1.0], arrive=16, length=0.9)
        path = takes.sword_path(made)
        self.assertAlmostEqual(path[9]["grip"][1], 0.0, places=4)
        tip = throw.add(path[15]["grip"], throw.mul(path[15]["aim"], 0.9))
        for got, want in zip(tip, [0.0, -4.0, 1.0]):
            self.assertAlmostEqual(got, want, delta=0.03)
        self.assertEqual([round(v, 3) for v in path[40]["grip"]], [round(v, 3) for v in path[15]["grip"]])
        self.assertEqual(throw.judge(throw.gaps(made, "R"), 10), [])

    def test_a_thing_that_never_leaves_or_was_never_held_is_a_fault(self):
        self.assertIn("does not leave", " ".join(throw.judge(throw.gaps(held_take(), "R"), 10)))
        self.assertIn("not held", " ".join(throw.judge([0.3] * 5 + [0.5, 0.9, 1.4], 5)))

    def test_after_the_hit_the_tip_stays_and_the_swing_dies_away(self):
        made = throw.stick(held_take(), impact=5, length=0.9, amp=10.0, hz=8.0, decay=0.15)
        path = takes.sword_path(made)
        tips = [throw.add(s["grip"], throw.mul(s["aim"], 0.9)) for s in path[4:]]
        for tip in tips:
            for got, want in zip(tip, tips[0]):
                self.assertAlmostEqual(got, want, delta=0.01)
        self.assertGreater(abs(path[6]["aim"][2]) + abs(path[6]["aim"][0]), 0.02)
        self.assertLess(abs(path[-1]["aim"][2]) + abs(path[-1]["aim"][0]), 0.01)

    def test_bad_frames_are_refused(self):
        with self.assertRaises(throw.ThrowError):
            throw.fly(held_take(), release=900, velocity=[0, -1, 0])
        with self.assertRaises(throw.ThrowError):
            throw.fly(held_take(), release=5)


if __name__ == "__main__":
    unittest.main()
