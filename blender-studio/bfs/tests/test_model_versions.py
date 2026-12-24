import json
import unittest

import _env

from bfs import models

ENTRY = {"title": "main", "acting": "library/characters/a.blend", "plain": "library/characters/p.blend",
         "face_map": "library/characters/maps/m.json"}


class Versions(_env.TempRootsCase):
    def setUp(self):
        super().setUp()
        for name in ("library/characters/a.blend", "library/characters/g.blend", "library/characters/p.blend",
                     "library/characters/maps/m.json"):
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
        (self.repo / "data").mkdir()
        self.data = self.repo / "data" / "main-models.json"
        self.data.write_text(json.dumps({"schema": models.SCHEMA, "default_target": "minecraft",
                                         "models": {"minecraft": dict(ENTRY)}}))
        self._real, models.data_file = models.data_file, lambda root=None: self.data

    def tearDown(self):
        models.data_file = self._real
        super().tearDown()

    def add(self, name="grip"):
        return models.add_version("minecraft", name, "holds", "library/characters/g.blend",
                                  "library/characters/p.blend", "library/characters/maps/m.json")

    def test_a_version_is_only_used_by_name(self):
        self.add()
        self.assertTrue(models.resolve("main:minecraft", root=self.repo).endswith("a.blend"))
        self.assertTrue(models.resolve("main:minecraft@grip", root=self.repo).endswith("g.blend"))
        self.assertTrue(models.resolve("main:default@grip", root=self.repo).endswith("g.blend"))
        with self.assertRaises(models.ModelError):
            models.resolve("main:minecraft@hd", root=self.repo)

    def test_names_files_and_repeats_are_checked(self):
        self.add()
        with self.assertRaises(models.ModelError):
            self.add()
        with self.assertRaises(models.ModelError):
            self.add("Bad Name")
        with self.assertRaises(models.ModelError):
            models.add_version("minecraft", "gone", "t", "library/characters/none.blend", ENTRY["plain"], ENTRY["face_map"])

    def test_a_take_changes_its_actor_in_a_new_file(self):
        self.add()
        old = self.repo / "projects" / "X" / "take" / "X_take_v001.json"
        old.parent.mkdir(parents=True)
        old.write_text(json.dumps({"version": 1, "assets": {"character": "library/characters/a.blend", "set": "s"}}))
        new = old.with_name("X_take_v002.json")
        done = models.use(old, "main:minecraft@grip", new)
        spec = json.loads(new.read_text())
        self.assertEqual(done["version"], 2)
        self.assertEqual(spec["assets"]["character"], "library/characters/g.blend")
        self.assertEqual(spec["assets"]["set"], "s")
        self.assertEqual(json.loads(old.read_text())["assets"]["character"], "library/characters/a.blend")
        with self.assertRaises(models.ModelError):
            models.use(old, "minecraft", new)


class TheOwnersModels(unittest.TestCase):
    def test_the_main_minecraft_model_is_the_blocky_one(self):
        data = models.load()
        self.assertIn("minecraft-main", data["models"]["minecraft"]["acting"])
        self.assertNotIn("-hd", data["models"]["minecraft"]["acting"])
        self.assertIn("hd", data["models"]["minecraft"]["versions"]["hd"]["acting"])


if __name__ == "__main__":
    unittest.main()
