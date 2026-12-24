"""Bone chains (fingers, tails): the placement maths and the shipped specs."""

import math
import unittest

import _env  # noqa: F401

from bfs import chains

DATA = _env.CODE_ROOT / "data" / "chains"


def length(a, b):
    return math.dist(a, b)


class Plan(unittest.TestCase):
    def setUp(self):
        self.spec = chains.load_spec(DATA / "fingers-human.json")
        self.left = chains.plan(self.spec, "hand.L", [0.5, 0.0, 1.0], [0.6, 0.0, 0.9])

    def test_every_shipped_spec_loads(self):
        for path in sorted(DATA.glob("*.json")):
            self.assertEqual(chains.load_spec(path)["id"], path.stem)

    def test_bones_are_chained_parent_first(self):
        seen = {"hand.L"}
        for bone in self.left:
            self.assertIn(bone["parent"], seen, bone["name"])
            seen.add(bone["name"])
        self.assertEqual(len(self.left), 2 + 3 * 4)
        self.assertIn("index.03.L", seen)

    def test_lengths_scale_with_the_parent(self):
        hand = length([0.5, 0, 1.0], [0.6, 0, 0.9])
        big = chains.plan(self.spec, "hand.L", [0, 0, 1], [0.2, 0, 0.8])
        small = next(b for b in self.left if b["name"] == "index.01.L")
        large = next(b for b in big if b["name"] == "index.01.L")
        self.assertAlmostEqual(length(small["head"], small["tail"]), 0.22 * hand, places=5)
        self.assertAlmostEqual(length(large["head"], large["tail"]) / length(small["head"], small["tail"]),
                               length([0, 0, 1], [0.2, 0, 0.8]) / hand, places=4)

    def test_the_right_side_mirrors_the_left(self):
        right = chains.plan(self.spec, "hand.R", [-0.5, 0.0, 1.0], [-0.6, 0.0, 0.9])
        for l_bone, r_bone in zip(self.left, right):
            self.assertAlmostEqual(l_bone["head"][0], -r_bone["head"][0], places=5)
            self.assertAlmostEqual(l_bone["head"][1], r_bone["head"][1], places=5)
            self.assertAlmostEqual(l_bone["head"][2], r_bone["head"][2], places=5)

    def test_start_along_one_begins_at_the_tip(self):
        blocky = chains.load_spec(DATA / "fingers-blocky.json")
        bones = chains.plan(blocky, "hand.L", [0, 0, 1], [0, 0, 0.9])
        middle = next(b for b in bones if b["name"] == "middle.01.L")
        self.assertAlmostEqual(middle["head"][2], 0.9, places=5)

    def test_bad_specs_are_refused(self):
        base = chains.load_spec(DATA / "tail-simple.json")
        for change in ({"schema": "x"}, {"chains": []}, {"chains": [{"name": "a.b", "segments": [0.1]}]},
                       {"chains": [{"name": "a", "segments": []}]},
                       {"chains": [{"name": "a", "segments": [0.1]}, {"name": "a", "segments": [0.1]}]}):
            with self.assertRaises(chains.ChainError, msg=str(change)):
                chains.validate(dict(base, **change))


if __name__ == "__main__":
    unittest.main()
