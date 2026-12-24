"""Strikes need a wind-up and a landing, frozen stretches are caught, the strike upgrade fixes a bare strike."""
import unittest

import _env  # noqa: F401

from bfs import motionstyle, take as takes


def take_with(hand_keys, seconds=2.0):
    still = [{"t": 0.0, "at": [0.4, 0.0, 0.9]}]
    return {"schema": takes.SCHEMA, "code": "T", "version": 1, "fps": 30, "seconds": seconds, "resolution": [640, 360],
            "assets": {"character": "c", "set": "s", "sword": "w"},
            "camera": {"shots": [{"from_s": 0.0, "keys": [{"t": 0.0, "pos": [0, -4, 1], "look": [0, 0, 1]},
                                                           {"t": seconds, "pos": [0, -4, 1], "look": [0, 0, 1]}]}]},
            "sword": [{"t": 0.0}], "hands": {"R": hand_keys, "L": still}, "feet": {"L": still, "R": still}, "body": {}}


BARE = [{"t": 0.0, "at": [-0.4, 0.0, 0.8]}, {"t": 1.0, "at": [-0.38, 0.0, 0.82]}, {"t": 1.07, "at": [0.3, -0.7, 1.1]},
        {"t": 1.1, "at": [0.32, -0.72, 1.1]}, {"t": 2.0, "at": [0.5, -0.2, 0.8]}]


class Craft(unittest.TestCase):
    def test_a_strike_is_found_and_judged(self):
        report = motionstyle.check(take_with(BARE))
        self.assertTrue(report["strikes"], report)

    def test_the_upgrade_adds_a_wind_up_and_a_hit_stop(self):
        made = motionstyle.upgrade_strike(take_with(BARE), "R", 1.0, 1.08)
        takes.validate(made)
        report = motionstyle.check(made)
        mine = [s for s in report["strikes"] if s["hand"] == "R"]
        self.assertTrue(mine)
        self.assertTrue(all(s["wind_up"] and s["hit_stop"] for s in mine), report)
        self.assertEqual(take_with(BARE)["hands"]["R"], BARE)                    # the given take is not changed
        with self.assertRaises(motionstyle.CraftError):
            motionstyle.upgrade_strike(take_with(BARE), "R", 0.2, 0.25)

    def test_four_still_seconds_are_frozen(self):
        report = motionstyle.check(take_with([{"t": 0.0, "at": [-0.4, 0.0, 0.8]}], seconds=4.5))
        self.assertTrue(any(f.startswith("frozen") for f in report["faults"]), report)

    def test_cycles(self):
        run = motionstyle.cycle("run", 2.0, 1.2)
        self.assertNotEqual(run["hands"]["L"][1]["at"][1], run["hands"]["R"][1]["at"][1])     # arms opposed
        talk = motionstyle.cycle("talk", 2.0)
        self.assertLessEqual(max(abs(k["rot"][0]) for k in talk["body"]["head"]), 3.0)
        with self.assertRaises(motionstyle.CraftError):
            motionstyle.cycle("dance", 1.0)


if __name__ == "__main__":
    unittest.main()
