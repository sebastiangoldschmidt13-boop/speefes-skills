"""Looks: every look names real things, and build runs the studio's tools in the right order."""

import json
import tempfile
import unittest
from pathlib import Path

import _env

from bfs import look, naming
from stage import shot as shotmod

DATA = _env.CODE_ROOT / "data"
NAMES = {k: Path(f"C:/out/{k}.blend") for k in ("parts", "mood", "hair", "shade")}
OPTS = {"blend": "c.blend", "face": "f.json", "hair": "h.json", "mood": "happy", "plan": None, "base": None, "seconds": 2.0}


class Looks(unittest.TestCase):
    def test_every_look_loads_and_its_shot_resolves(self):
        files = sorted((DATA / "looks").glob("*.json"))
        self.assertGreaterEqual(len(files), 6)
        for f in files:
            got = look.load(f.stem)
            shot = look.stage_shot(got, "T1_SC01_SH900", "x.blend", 2.0)
            shot.pop("subject")
            plan = shotmod.resolve_shot(shot, str(DATA))
            self.assertEqual(len(plan["frames"]), 49, f.stem)

    def test_realism_and_cartoon_really_differ(self):
        real, toon = look.load("realistic"), look.load("cartoon")
        self.assertLess(real["mood"]["express"], toon["mood"]["express"])
        self.assertEqual((real["mood"]["hold"], toon["mood"]["hold"]), (1, 2))
        self.assertIsNone(real["shading"])
        self.assertEqual(toon["shading"], "toon-3band")
        self.assertNotEqual(real["hair"]["preset"], toon["hair"]["preset"])

    def test_bad_looks_are_refused(self):
        good = look.load("cartoon")
        for change in ({"hair": {"preset": "wig"}}, {"face": {"eye_shape": "triangle"}}, {"shading": "neon-paint"},
                       {"mood": {"express": 9}}, {"shot": {"cine": "nothing"}}, {"shot": {"music": 1}}):
            with self.assertRaises(ValueError, msg=str(change)):
                look.validate(dict(good, **change))

    def test_every_file_name_is_one_the_studio_tools_accept(self):
        with tempfile.TemporaryDirectory() as d:
            names, shot, number = look.file_names(d, "MINE")
            for path in names.values():
                self.assertTrue(naming.classify(path.name, "shot-file")["ok"], path.name)
            self.assertEqual((number, shot.name), ("001", "MINE_SC01_SH900_stage_v001.json"))
            names["hair"].write_text("x")
            self.assertEqual(look.file_names(d, "MINE")[2], "002")

    def test_the_steps_run_in_order_and_each_reads_the_last_file(self):
        face_map = {"eyes": {"L": 1}, "method": "scan"}
        plan = look.steps(look.load("cartoon"), face_map, OPTS, NAMES)
        self.assertEqual([p[0] for p in plan], ["face parts", "mood", "hair", "shading"])
        for before, after in zip(plan, plan[1:]):
            made = before[2][before[2].index("--out") + 1]
            self.assertEqual(after[2][after[2].index("--blend") + 1], made)
        self.assertIn("brows,pupils,lids,mouth", plan[0][2])
        rig = look.steps(look.load("horror"), {"eyes": {"L": 1}, "method": "face rig groups"}, OPTS, NAMES)
        self.assertIn("brows,pupils,glow,mouth", rig[0][2])
        plain = look.steps(look.load("realistic"), {"eyes": None}, dict(OPTS, hair=None), NAMES)
        self.assertEqual([p[0] for p in plain], ["mood"])


if __name__ == "__main__":
    unittest.main()
