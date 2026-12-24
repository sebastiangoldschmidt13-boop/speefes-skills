"""Cinematic moves, living light, focus and recipes: the maths, the data and what a shot resolves to."""

import json
import math
import unittest
from pathlib import Path

from stage import cine
from stage import shot as shotmod

DATA = Path(__file__).resolve().parents[2] / "data"


def resolve(extra):
    return shotmod.resolve_shot(dict({"style": "minecraft-blocky", "frames": 49}, **extra), str(DATA))


def reach(row, target):
    return math.dist(row["location"], target)


class Library(unittest.TestCase):
    def test_every_file_loads_and_recipes_point_at_real_things(self):
        for kind, load, least in (("moves", cine.load_move, 14), ("lights", cine.load_fx, 7), ("recipes", cine.load_recipe, 7)):
            files = sorted((DATA / "cine" / kind).glob("*.json"))
            self.assertGreaterEqual(len(files), least, kind)
            for f in files:
                load(f.stem, str(DATA))
        rigs = json.loads((DATA / "presets" / "lighting.json").read_text(encoding="utf-8"))["rigs"]
        for f in (DATA / "cine" / "recipes").glob("*.json"):
            r = cine.load_recipe(f.stem, str(DATA))["shot"]
            self.assertIn(r["rig"], rigs, f.stem)
            plan = resolve({"cine": f.stem})                      # every recipe resolves on a real style and rig
            self.assertEqual(plan["cine"]["recipe"], f.stem)

    def test_bad_data_is_refused(self):
        for bad in ({"id": "x", "keys": [{"t": 0}]}, {"id": "x", "keys": [{"t": 0}, {"t": 0.5}]},
                    {"id": "x", "keys": [{"t": 0, "spin": 1}, {"t": 1}]}):
            with self.assertRaises(cine.CineError, msg=str(bad)):
                cine.check_move(bad)
        with self.assertRaises(cine.CineError):
            cine.check_fx({"id": "x", "kind": "colour"})
        with self.assertRaises(cine.CineError):
            cine.load_move("no-such-move", str(DATA))


class Moves(unittest.TestCase):
    def test_push_in_ends_closer_and_orbit_goes_round(self):
        plan = resolve({"cine_move": "push-in"})
        target = plan["camera"]["target"]
        self.assertGreater(reach(plan["frames"][0], target), reach(plan["frames"][-1], target) * 1.3)
        orbit = resolve({"cine_move": "orbit-left"})["frames"]
        self.assertGreater(orbit[0]["location"][0], 0.1)
        self.assertLess(orbit[-1]["location"][0], -0.1)

    def test_dolly_zoom_keeps_the_subject_size(self):
        rows = resolve({"cine_move": "dolly-zoom"})["frames"]
        self.assertGreater(rows[-1]["distance_m"], rows[0]["distance_m"] * 1.7)
        self.assertAlmostEqual(rows[-1]["lens_mm"] / rows[0]["lens_mm"], rows[-1]["distance_m"] / rows[0]["distance_m"], places=5)
        self.assertAlmostEqual(rows[-1]["expected_fill"], rows[0]["expected_fill"], places=2)

    def test_no_move_takes_the_camera_into_the_floor(self):
        for f in (DATA / "cine" / "moves").glob("*.json"):
            for size in ("MS", "WS", "CU"):
                plan = resolve({"cine_move": {"id": f.stem, "amount": 3.0}, "shot_size": size})
                lowest = min(row["location"][2] for row in plan["frames"])
                self.assertGreaterEqual(lowest, shotmod.CAMERA_FLOOR_M - 1e-6, f"{f.stem} {size}")
        self.assertTrue(any("above the floor" in w for w in resolve({"cine_move": {"id": "hero-rise", "amount": 3.0}})["warnings"]))

    def test_amount_scales_and_handheld_repeats_with_the_seed(self):
        full = resolve({"cine_move": "orbit-left"})["frames"][0]["location"][0]
        half = resolve({"cine_move": {"id": "orbit-left", "amount": 0.5}})["frames"][0]["location"][0]
        self.assertLess(abs(half), abs(full) * 0.7)
        a = resolve({"cine_move": "handheld", "seed": 3})["frames"]
        self.assertEqual(a, resolve({"cine_move": "handheld", "seed": 3})["frames"])
        self.assertNotEqual(a[10]["location"], resolve({"cine_move": "handheld", "seed": 4})["frames"][10]["location"])


class LightAndFocus(unittest.TestCase):
    def test_flicker_flash_and_fades(self):
        plan = resolve({"rig": "ember-firelight", "light_fx": ["campfire-flicker"]})
        energy = plan["light_anim"]["key"]["energy"]
        self.assertGreater(max(energy) - min(energy), 0.2)
        self.assertGreaterEqual(min(energy), 0.0)
        strike = resolve({"light_fx": [{"id": "lightning", "at_s": 1.0}]})["light_anim"]
        self.assertEqual(strike["key"]["energy"][0], 1.0)
        self.assertGreater(strike["key"]["energy"][24], 10)
        self.assertIsNotNone(strike["key"]["colour"][24])
        fade = resolve({"light_fx": ["lights-up"]})["light_anim"]["key"]["energy"]
        self.assertEqual(fade[0], 0.0)
        self.assertAlmostEqual(fade[-1], 1.0)
        with self.assertRaises(cine.CineError):
            resolve({"light_fx": [{"id": "alarm-pulse", "light": "moon"}]})

    def test_a_rack_focus_travels(self):
        plan = resolve({"focus": {"fstop": 1.8, "rack": [{"t": 0, "depth_m": 2.0}, {"t": 1, "depth_m": 0.0}]}})
        d = plan["focus"]["distance_m"]
        self.assertAlmostEqual(d[0] - d[-1], 2.0, places=2)
        self.assertEqual(plan["focus"]["fstop"], 1.8)
        for bad in ({"motion_blur": "yes"}, {"focus": {"fstop": 0}}, {"cine_move": {"id": "push-in", "amount": 9}}):
            with self.assertRaises(ValueError, msg=str(bad)):
                resolve(bad)

    def test_a_recipe_fills_in_and_the_shot_wins(self):
        plan = resolve({"cine": "campfire-talk"})
        self.assertEqual((plan["lighting"]["rig"], plan["cine"]["move"]), ("ember-firelight", "orbit-left"))
        own = resolve({"cine": "campfire-talk", "rig": "soft-wrap"})
        self.assertEqual(own["lighting"]["rig"], "soft-wrap")

    def test_a_plain_shot_is_unchanged(self):
        plan = resolve({})
        self.assertEqual((plan["light_anim"], plan["focus"], plan["motion_blur"]), ({}, None, False))
        self.assertNotIn("lens_mm", plan["frames"][0])


if __name__ == "__main__":
    unittest.main()
