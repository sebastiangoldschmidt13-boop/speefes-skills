"""The layered framework: every stage names a skill and a tool that exist, requests land on the right framework, and
a stage is done only with proof."""
import re
import tempfile
import unittest
from pathlib import Path

import _env  # noqa: F401

from bfs import mind, paths


class Framework(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = mind.load()

    def test_every_stage_names_a_real_skill_and_tool(self):
        root = paths.repo_root()
        for f in self.data["frameworks"]:
            for s in f["stages"]:
                self.assertTrue((root / "skills" / s["skill"] / "SKILL.md").is_file(), f"{f['id']}: no skill {s['skill']}")
                module = re.match(r"python -m (bfs)\.(\w+)", s["command"])
                if module:
                    self.assertTrue((root / "bfs" / f"{module.group(2)}.py").is_file(), s["command"])
                else:
                    self.assertTrue((root / s["command"].split()[1].replace("\\", "/")).is_file(), s["command"])

    def test_connectors_and_layers_are_complete(self):
        self.assertEqual([l["id"] for l in self.data["layers"]], [f"L{i}" for i in range(8)])
        for c in self.data["connectors"]:
            self.assertIn(c["use"], ("allowed", "limited", "off"))
        off = {c["name"] for c in self.data["connectors"] if c["use"] == "off"}
        self.assertIn("ElevenLabs", off)
        self.assertTrue(any("live Blender" in n for n in off))

    def test_requests_find_their_frameworks(self):
        first = lambda text: [f["id"] for f in mind.frameworks_for(text, self.data)][0]
        self.assertEqual(first("remake this tiktok one to one"), "remake-from-reference")
        self.assertEqual(first("make a new character with better hair"), "new-character")
        self.assertEqual(first("render and show the final video"), "finish-film")
        self.assertEqual(mind.frameworks_for("hello there", self.data), [])

    def test_a_stage_is_done_only_with_evidence(self):
        plan = mind.make_plan("animate a fight", self.data)
        self.assertTrue(plan["stages"])
        stage = plan["stages"][0]["id"]
        with self.assertRaises(mind.MindError):
            mind.mark_done(plan, stage, "no/such/file.json")
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as f:
            path = f.name
        self.addCleanup(lambda: Path(path).unlink(missing_ok=True))
        done = mind.mark_done(plan, stage, path)
        got = mind.status(done)
        self.assertNotIn(stage, got["open"])
        self.assertFalse(got["complete"])
        self.assertIn("| Stage |", mind.sheet(done))


if __name__ == "__main__":
    unittest.main()
