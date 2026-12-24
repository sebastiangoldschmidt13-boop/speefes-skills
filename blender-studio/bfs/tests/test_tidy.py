"""Tidying: the plan lists only what can be made again, keeps what a kept film needs, and apply deletes only the plan."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

from bfs import tidy


def build(root: Path):
    r = root / "renders"
    for sub in ("_reel/film_v001", "_reel/film_v002_cut", "A_SC02_SH010_check_v001", "A_SC02_SH010_final_v001",
                "A_SC02_SH010_check_v002", "A_SC02_SH010_preview_v002", "A_SC02_SH010_final_v002", "B_SC02_SH010_final_v001",
                "_checks"):
        (r / sub).mkdir(parents=True)
        (r / sub / "frame_0001.jpg").write_bytes(b"x" * 100)
    for name in ("film_v001.mp4", "film_v002.mp4", "film_v002_cut.mp4", "film_v002_phone.mp4", "film_v001_phone.mp4",
                 "other_v001.mp4"):
        (r / name).write_bytes(b"v" * 1000)
    (root / "projects" / "X").mkdir(parents=True)
    (root / "projects" / "X" / "segments.json").write_text(json.dumps({"schema": "bs.segments.v1", "segments": [
        {"film_first": 1, "film_last": 5, "take": "projects/A/take/A_take_v002.json"}, {"black": True}]}), encoding="utf-8")


class Tidy(unittest.TestCase):
    def test_the_plan_lists_only_what_can_be_made_again_and_keeps_what_a_kept_film_needs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            build(root)
            data = tidy.plan(root, [root / "projects/X/segments.json"], names=["film"], codes=["A"])
            listed = {i["path"].replace("\\", "/") for i in data["items"]}
            self.assertEqual({p for p in listed if p.startswith("renders/_reel")},
                             {"renders/_reel/film_v001", "renders/_reel/film_v002_cut"})
            self.assertEqual({p for p in listed if p.endswith(".mp4")},
                             {"renders/film_v001.mp4", "renders/film_v001_phone.mp4", "renders/film_v002_cut.mp4"})
            self.assertIn("renders/A_SC02_SH010_check_v001", listed)
            self.assertIn("renders/A_SC02_SH010_preview_v002", listed)
            self.assertNotIn("renders/A_SC02_SH010_check_v002", listed)       # a kept film uses take 2
            self.assertNotIn("renders/A_SC02_SH010_final_v002", listed)
            self.assertNotIn("renders/B_SC02_SH010_final_v001", listed)       # code B was not asked for
            self.assertFalse({"renders/_checks", "renders/other_v001.mp4", "renders/film_v002.mp4"} & listed)

    def test_apply_needs_yes_and_deletes_only_the_plan(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            build(root)
            data = tidy.plan(root, names=["film"], codes=[], reel_pieces=True)
            with self.assertRaises(tidy.TidyError):
                tidy.apply(data, root, yes=False)
            data["items"].append({"kind": "x", "path": "projects/X/segments.json", "bytes": 1, "why": "trap"})
            result = tidy.apply(data, root, yes=True)
            self.assertTrue((root / "projects/X/segments.json").exists())
            self.assertEqual(len(result["skipped"]), 1)
            self.assertFalse((root / "renders/_reel/film_v001").exists())
            self.assertTrue((root / "renders/film_v002.mp4").exists())
            self.assertTrue((root / "renders/_checks").exists())
            self.assertGreater(result["freed_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
