"""The material table obeys everyday physics, and the guardrail catches what breaks it."""
import unittest
from unittest import mock

import _env  # noqa: F401

from bfs import bend, matter


class Table(unittest.TestCase):
    def test_every_value_says_where_it_comes_from(self):
        data = matter.table()
        for kind in ("solids", "liquids"):
            for name, row in data[kind].items():
                for field, got in row.items():
                    if not isinstance(got, dict):
                        continue
                    self.assertIn(got["confidence"], ("stated by source", "from memory, not looked up", "your judgement"), f"{name} {field}")
                    if got["confidence"] == "stated by source":
                        self.assertTrue(got["source"].startswith("http"), f"{name} {field}: {got['source']}")
        for name in data["liquids"]:
            for field in ("density", "viscosity_mpas", "surface_mnm", "mixes_with_water"):
                matter.value(name, field, "liquids")

    def test_floating_scratching_weight_and_falling(self):
        self.assertTrue(matter.floats("wood", "water")["floats"])
        self.assertFalse(matter.floats("steel", "water")["floats"])
        self.assertTrue(matter.floats("steel", "mercury")["floats"])
        self.assertAlmostEqual(matter.floats("ice", "sea_water")["under"], 0.89, delta=0.02)
        self.assertEqual(matter.scratches("diamond", "glass"), "diamond")
        self.assertEqual(matter.scratches("glass", "copper"), "glass")
        self.assertGreater(matter.mass("gold", 0.001), 2 * matter.mass("iron", 0.001))
        self.assertAlmostEqual(matter.fall(1.0)["seconds"], 0.4515, delta=0.001)

    def test_liquids_stack_mix_and_spread(self):
        glass = matter.layers([("olive_oil", 0.3), ("water", 1.0), ("mercury", 0.1), ("ethanol", 0.2)])
        self.assertEqual([g["liquids"][0] for g in glass], ["mercury", "water", "olive_oil"])
        self.assertIn("ethanol", glass[1]["liquids"])
        self.assertLess(glass[1]["density"], 998.2)
        self.assertGreater(matter.spread_seconds("honey", 0.35, 0.5), 20 * matter.spread_seconds("water", 0.35, 0.5))


class Guardrail(unittest.TestCase):
    def test_the_studio_tools_obey_the_table(self):
        self.assertEqual(matter.check_tools(), [])

    def test_a_bendy_pane_of_glass_is_caught(self):
        wrong = dict(bend.MATERIALS, glass=dict(bend.MATERIALS["glass"], limit=60.0, breaks="tears"))
        with mock.patch.object(bend, "MATERIALS", wrong):
            self.assertTrue(any("glass is brittle" in f for f in matter.check_tools()))

    def test_scene_rules(self):
        box = {"name": "crate", "matter": "wood", "volume": 0.125, "open_edges": 0, "z": [0.5, 1.0]}
        sunk = dict(box, in_liquid="water:1.2")                                   # wood held fully under
        self.assertTrue(any("floats" in f for f in matter.judge_scene([sunk])["faults"]))
        self.assertEqual(matter.judge_scene([dict(box, in_liquid="water:0.86")])["faults"], [])
        heavy = {"name": "bar", "matter": "gold", "volume": 0.01, "open_edges": 0, "z": [0, 0.1], "held": 1}
        self.assertTrue(any("kg" in f for f in matter.judge_scene([heavy])["faults"]))
        pane = {"name": "pane", "matter": "glass", "volume": 0.001, "z": [0, 1], "bent": {"result": "stays bent"}}
        self.assertTrue(any("brittle" in f for f in matter.judge_scene([pane])["faults"]))
        self.assertEqual(matter.judge_scene([{"name": "untagged", "matter": None}])["checked"], 0)


if __name__ == "__main__":
    unittest.main()
