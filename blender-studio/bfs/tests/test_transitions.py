"""Camera shots and their switches: whip, flash, momentum, the 30-degree and 180-degree rules."""
import _env  # noqa: F401
import json
import unittest
from pathlib import Path

from bfs import take, transitions

CODE = Path(__file__).resolve().parents[2]
EYE = (0.0, -0.26, 1.47)


def key(t, pos, look=(0.0, -0.2, 1.4), lens=35):
    return {"t": t, "pos": list(pos), "look": list(look), "lens": lens}


def build(second, way="cut", x=0.4, **extra):
    first = {"from_s": 0.0, "keys": [key(0, (x, -4.0, 1.4)), key(1, (x, -3.6, 1.4))]}
    data = {"schema": take.SCHEMA, "code": "ABC", "version": 1, "fps": 30, "seconds": 2.0, "resolution": [320, 180],
            "assets": {"character": "a", "set": "b", "sword": "c"},
            "camera": {"smooth_s": 0.0, "shots": [first, {"from_s": 1.0, "in": dict({"type": way}, **extra),
                                                          "keys": second}]},
            "sword": [{"t": 0, "grip": [0, 0, 1], "aim": [0, 0, -1]}], "hands": {"R": [{"t": 0, "at": [0, 0, 1]}]},
            "feet": {"R": [{"t": 0, "at": [0, 0, 0.1]}]}}
    return take.validate(data)


def rows(data, speed=1.0):
    path = take.camera_path(data)
    return transitions.check(path, take.shots(data), [EYE] * len(path), [speed] * len(path), data["fps"],
                             dict(transitions.NUMBERS))


class Shots(unittest.TestCase):
    def test_shots_split_the_frames_and_already_move_at_both_ends(self):
        data = build([key(1, (2.0, -2.0, 1.2)), key(2, (2.2, -1.8, 1.2))])
        listed = take.shots(data)
        self.assertEqual([(s["first"], s["last"]) for s in listed], [(1, 30), (31, 60)])
        self.assertEqual(take.cuts(data), [31])
        path = take.camera_path(data)
        step = lambda i: take.length(take.sub(path[i + 1]["pos"], path[i]["pos"]))
        self.assertAlmostEqual(step(0), step(14), places=4)                  # no start from rest
        self.assertAlmostEqual(step(28), step(14), places=4)                 # no stop before the cut
        report = take.smoothness(path, 30)
        self.assertTrue(report["speed"]["ok"], "the jump at the cut is not counted as speed")

    def test_a_whip_turns_the_same_way_on_both_sides(self):
        data = build([key(1, (2.0, -2.5, 1.2)), key(2, (2.2, -2.3, 1.2))], "whip", over_s=0.2, yaw_deg=24)
        path = take.camera_path(data)
        self.assertGreater(path[29]["whip"], 20)
        self.assertLess(path[30]["whip"], -20)
        self.assertEqual(path[10]["whip"], 0.0)
        self.assertTrue(rows(data)[0]["checks"]["whip_carries"]["ok"])

    def test_a_flash_is_brightest_at_the_cut(self):
        data = build([key(1, (2.0, -2.5, 1.2)), key(2, (2.2, -2.3, 1.2))], "flash", over_s=0.1, stops=2.5)
        path = take.camera_path(data)
        self.assertGreater(path[29]["flash"], 1.5)
        self.assertAlmostEqual(path[29]["flash"], path[30]["flash"], places=6)
        self.assertEqual(path[0]["flash"], 0.0)
        self.assertTrue(rows(data)[0]["ok"])

    def test_a_shot_needs_two_keys_and_a_known_transition(self):
        with self.assertRaises(take.TakeError):
            build([key(1, (2, -2, 1))])
        with self.assertRaises(take.TakeError):
            build([key(1, (2, -2, 1)), key(2, (2, -2, 1))], "star-wipe")


class Rules(unittest.TestCase):
    def test_a_good_cut_passes(self):
        data = build([key(1, (2.6, -2.4, 1.4)), key(2, (2.8, -2.2, 1.4))])
        row = rows(data)[0]
        self.assertTrue(row["ok"], json.dumps(row))

    def test_a_tiny_change_of_view_is_a_jump_cut(self):
        row = rows(build([key(1, (0.6, -3.5, 1.4)), key(2, (0.6, -3.3, 1.4))]))[0]
        self.assertFalse(row["checks"]["different_enough"]["ok"])

    def test_a_punch_in_is_different_enough(self):
        row = rows(build([key(1, (0.4, -3.6, 1.4), lens=75), key(2, (0.4, -3.4, 1.4), lens=75)], "push"))[0]
        self.assertTrue(row["checks"]["different_enough"]["ok"])
        self.assertTrue(row["checks"]["momentum"]["ok"])

    def test_crossing_the_line_is_caught(self):
        row = rows(build([key(1, (-2.6, -2.4, 1.4)), key(2, (-2.8, -2.2, 1.4))], x=1.6))[0]
        self.assertFalse(row["checks"]["same_side"]["ok"])

    def test_a_cut_on_action_needs_action(self):
        data = build([key(1, (2.6, -2.4, 1.4)), key(2, (2.8, -2.2, 1.4))], "action")
        self.assertTrue(rows(data, 1.0)[0]["checks"]["on_action"]["ok"])
        self.assertFalse(rows(data, 0.0)[0]["checks"]["on_action"]["ok"])

    def test_research_numbers_are_read(self):
        numbers = transitions.numbers()
        self.assertGreaterEqual(numbers["min_angle_deg"], 30)
        if transitions.DATA.is_file():
            data = json.loads(transitions.DATA.read_text(encoding="utf-8"))
            self.assertEqual(data["schema"], "bs.camera-transitions.v1")

    def test_the_shipped_take_switches_cleanly(self):
        found = sorted((CODE / "projects" / "CINE" / "take").glob("CINE_take_v*.json"))
        if not found:
            self.skipTest("no take file")
        data = take.load(found[-1])
        path = take.camera_path(data)
        out = transitions.check(path, take.shots(data), [EYE] * len(path), [1.0] * len(path), data["fps"])
        self.assertEqual([r["time_s"] for r in out if not r["checks"]["shot_length"]["ok"]], [])


if __name__ == "__main__":
    unittest.main()
