import json
import unittest

import _env  # noqa: F401

from bfs import paths, projects
from bfs.projects import ProjectError

CODE = "ZTT"


class Projects(_env.TempRootsCase):
    def new(self):
        return projects.new_project(CODE, "Test film", "film")

    def test_roots_are_temp_not_real(self):
        self.assertTrue(str(paths.repo_root()).startswith(str(self._tmp)))
        self.assertTrue(str(paths.vault_twin()).startswith(str(self._tmp)))

    def test_new_project_tree_and_json(self):
        info = self.new()
        root = self.repo / "projects" / CODE
        for sub in ("scenes", "audio/vo", "audio/sfx", "audio/mix", "renders", "handoff"):
            self.assertTrue((root / sub).is_dir(), sub)
        data = json.loads((root / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(data["code"], CODE)
        self.assertEqual(data["target"], "film")
        self.assertEqual(data["fps"], 24)
        self.assertEqual(data["resolution"], {"width": 1920, "height": 1080})
        note = self.vault / "06-Projects" / "Blender-Studio" / "Projects" / CODE / "Project-Memory.md"
        self.assertTrue(note.is_file())
        self.assertEqual(info["note_state"], "written")
        text = note.read_text(encoding="utf-8")
        self.assertIn("type: working", text)
        self.assertIn("department: blender-studio", text)
        self.assertTrue(text.rstrip().endswith("Part of [[Home]]."))

    def test_new_project_validation(self):
        for kwargs in (
            dict(code="zz", title="t", target="film"),
            dict(code="Z", title="t", target="film"),
            dict(code=CODE, title="t", target="movie"),
            dict(code=CODE, title="  ", target="film"),
            dict(code=CODE, title="t", target="film", fps=0),
            dict(code=CODE, title="t", target="film", res="big"),
        ):
            with self.assertRaises(ProjectError, msg=str(kwargs)):
                projects.new_project(**kwargs)
        self.assertFalse((self.repo / "projects" / CODE).exists())

    def test_never_overwrites_a_project(self):
        self.new()
        pj = self.repo / "projects" / CODE / "project.json"
        before = pj.read_text(encoding="utf-8")
        with self.assertRaises(ProjectError):
            self.new()
        self.assertEqual(pj.read_text(encoding="utf-8"), before)

    def test_scene_and_shot(self):
        self.new()
        sc = projects.new_scene(CODE, 1)
        self.assertEqual(sc["scene"], "SC01")
        self.assertTrue((self.repo / "projects" / CODE / "scenes" / "SC01").is_dir())
        self.assertTrue((self.vault / "06-Projects" / "Blender-Studio" / "Projects" / CODE / "SC01-Scene-Memory.md").is_file())
        sh = projects.new_shot(CODE, 1, 10)
        self.assertEqual(sh["shot"], "SH010")
        self.assertTrue((self.repo / "projects" / CODE / "scenes" / "SC01" / "SH010").is_dir())
        self.assertTrue((self.vault / "06-Projects" / "Blender-Studio" / "Projects" / CODE / "SH010-Shot-Card.md").is_file())
        data = projects.load_project(CODE)
        self.assertEqual(data["scenes"]["SC01"]["shots"]["SH010"]["frame_out"], projects.DEFAULT_SHOT_FRAMES)

    def test_shot_needs_scene_and_steps_of_ten(self):
        self.new()
        with self.assertRaises(ProjectError):
            projects.new_shot(CODE, 1, 10)       # no scene yet
        projects.new_scene(CODE, 1)
        with self.assertRaises(ValueError):
            projects.new_shot(CODE, 1, 15)
        with self.assertRaises(ProjectError):
            projects.new_scene(CODE, 1)          # already there
        projects.new_shot(CODE, 1, 10)
        with self.assertRaises(ProjectError):
            projects.new_shot(CODE, 1, 10)

    def test_same_shot_number_in_two_scenes_keeps_both_cards(self):
        self.new()
        projects.new_scene(CODE, 1)
        projects.new_scene(CODE, 2)
        projects.new_shot(CODE, 1, 10)
        second = projects.new_shot(CODE, 2, 10)
        twin = self.vault / "06-Projects" / "Blender-Studio" / "Projects" / CODE
        self.assertTrue((twin / "SH010-Shot-Card.md").is_file())
        self.assertTrue(second["note"].endswith("SC02-SH010-Shot-Card.md"))
        self.assertTrue((twin / "SC02-SH010-Shot-Card.md").is_file())

    def test_existing_note_is_kept(self):
        self.new()
        twin = self.vault / "06-Projects" / "Blender-Studio" / "Projects" / CODE
        note = twin / "SC01-Scene-Memory.md"
        note.write_text("my own words", encoding="utf-8")
        info = projects.new_scene(CODE, 1)
        self.assertEqual(info["note_state"], "kept")
        self.assertEqual(note.read_text(encoding="utf-8"), "my own words")

    def test_next_name_never_overwrites(self):
        self.new()
        projects.new_scene(CODE, 1)
        projects.new_shot(CODE, 1, 10)
        self.assertEqual(projects.next_name(CODE, 1, 10, "anim")["name"], "ZTT_SC01_SH010_anim_v001.blend")
        shot = self.repo / "projects" / CODE / "scenes" / "SC01" / "SH010"
        (shot / "ZTT_SC01_SH010_anim_v001.blend").write_text("x")
        self.assertEqual(projects.next_name(CODE, 1, 10, "anim")["name"], "ZTT_SC01_SH010_anim_v002.blend")
        with self.assertRaises(ProjectError):
            projects.next_name(CODE, 1, 10, "anim", version=1)
        with self.assertRaises(ProjectError):
            projects.next_name(CODE, 1, 20, "anim")         # shot folder missing
        with self.assertRaises(ProjectError):
            projects.next_name("NOPE", 1, 10, "anim")       # project missing

    def test_real_vault_untouched(self):
        # the default vault path must not have grown a project with the test code
        from pathlib import Path
        real = Path(paths.DEFAULT_VAULT_ROOT) / "06-Projects" / "Blender-Studio" / "Projects" / CODE
        self.new()
        self.assertFalse(real.exists())
        self.assertFalse((Path(paths.DEFAULT_REPO_ROOT) / "projects" / CODE).exists())


if __name__ == "__main__":
    unittest.main()
