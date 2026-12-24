"""Crew briefs carry the rules, and the guard sees a changed, removed or added shared file."""
import tempfile
import unittest
from pathlib import Path

import _env  # noqa: F401

from bfs import crew, verify


class Briefs(unittest.TestCase):
    def test_a_builder_brief_keeps_the_worker_in_its_own_folder(self):
        text = crew.brief("builder", "REMZ", task="shots 1 to 2")
        self.assertIn("projects\\REMZ\\", text)
        self.assertIn("renders\\_checks\\remz_*", text)
        self.assertIn("never `--preset final`".lower(), text.lower())
        self.assertIn("bfs.standard check", text)

    def test_a_verifier_brief_asks_every_question_and_forbids_editing(self):
        text = crew.brief("verifier", "VERA", pack="renders\\_checks\\p1")
        for key in verify.QUESTIONS:
            self.assertIn(f"`{key}`", text)
        self.assertIn("never judge work you built", text)
        self.assertIn("renders\\_checks\\p1", text)

    def test_missing_parts_are_refused(self):
        for args in (("builder", "A"), ("verifier", "A"), ("builder", "../x")):
            with self.assertRaises(crew.CrewError):
                crew.brief(*args)


class Guard(unittest.TestCase):
    def test_changed_removed_and_added_files_are_named(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "bfs").mkdir()
            (root / "bfs" / "a.py").write_text("1")
            (root / "bfs" / "b.py").write_text("2")
            (root / "bfs" / "__pycache__").mkdir()
            before = crew.snapshot(root, ("bfs", "CLAUDE.md"))
            self.assertEqual(sorted(before["files"]), ["bfs/a.py", "bfs/b.py"])
            (root / "bfs" / "a.py").write_text("changed")
            (root / "bfs" / "b.py").unlink()
            (root / "bfs" / "c.py").write_text("3")
            (root / "bfs" / "__pycache__" / "x.pyc").write_text("4")
            self.assertEqual(crew.compare(before, crew.snapshot(root, ("bfs", "CLAUDE.md"))),
                             {"changed": ["bfs/a.py"], "removed": ["bfs/b.py"], "added": ["bfs/c.py"]})


if __name__ == "__main__":
    unittest.main()
