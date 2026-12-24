"""The shot loop: which frames are missing, where the cuts fall, swapping a take, and the next film version."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

from bfs import shotloop


SEGMENTS = [{"film_first": 1, "film_last": 10, "take": "a.json", "shots": [1]},
            {"film_first": 11, "film_last": 20, "take": "b.json", "take_first": 6, "shots": [2]},
            {"film_first": 21, "film_last": 30, "black": True}]


class ShotLoop(unittest.TestCase):
    def test_frames_a_segment_uses_and_which_are_missing(self):
        self.assertEqual(shotloop.needed(SEGMENTS[1]), list(range(6, 16)))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for preset, frames in (("final", (6, 7)), ("check", (8,))):
                (root / preset).mkdir()
                for k in frames:
                    (root / preset / f"frame_{k:04d}.jpg").write_bytes(b"x")

            class Names(dict):
                pass
            resolve = lambda s: {"frames": lambda preset: root / preset}
            self.assertEqual(shotloop.missing(SEGMENTS[1], resolve), [9, 10, 11, 12, 13, 14, 15])

    def test_cuts_inside_a_take_land_on_the_right_film_frame(self):
        cuts = {"a.json": [4], "b.json": [6, 9, 99]}
        found = shotloop.cut_frames(SEGMENTS, lambda take: cuts[take])
        self.assertEqual(found, [1, 4, 11, 14, 21])         # 6 is the take's first frame: not a cut; 99 is outside

    def test_swap_changes_one_shot_only_and_refuses_a_shared_segment(self):
        made = shotloop.swap(SEGMENTS, 2, "c.json", 3)
        self.assertEqual((made[1]["take"], made[1]["take_first"], made[0]["take"]), ("c.json", 3, "a.json"))
        self.assertEqual(SEGMENTS[1]["take"], "b.json")
        with self.assertRaises(shotloop.LoopError):
            shotloop.swap(SEGMENTS, 9, "c.json")
        with self.assertRaises(shotloop.LoopError):
            shotloop.swap([{"film_first": 1, "film_last": 2, "take": "a.json", "shots": [1, 2]}], 1, "c.json")

    def test_the_next_film_version_never_reuses_a_number(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("film_v001.mp4", "film_v007_cut.mp4", "film_v003_phone.mp4", "other_v009.mp4"):
                (root / name).write_bytes(b"x")
            self.assertEqual(shotloop.next_version("film", root), 8)
            self.assertEqual(shotloop.next_version("fresh", root), 1)

    def test_failures_are_read_from_the_reports(self):
        with tempfile.TemporaryDirectory() as folder:
            reports = Path(folder)
            (reports / "a_take_v001.json").write_text(json.dumps({"rules": [
                {"id": "body-natural", "status": "fail", "why": ["arm inside chest"]}, {"id": "sound", "status": "not run"}]}))
            rows = shotloop.failures([{"take": "projects/A/take/a_take_v001.json", "shots": [1]},
                                      {"take": "projects/A/take/b_take_v001.json", "shots": [2]}], reports)
            self.assertEqual(rows, [([1], "body-natural", ["arm inside chest"]), ([2], "no report", [])])


if __name__ == "__main__":
    unittest.main()
