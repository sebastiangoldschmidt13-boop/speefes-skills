"""The side by side sheet: which take frame a film frame is, and that nothing is filled in or written over."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

from bfs import sidebyside


SEGMENTS = [{"film_first": 355, "film_last": 368, "take": "a.json", "take_first": 1},
            {"film_first": 369, "film_last": 383, "take": "b.json", "take_first": 6}]


class SideBySide(unittest.TestCase):
    def test_film_frames_map_to_take_frames(self):
        self.assertEqual(sidebyside.place(SEGMENTS, 357)[1], 3)
        self.assertEqual(sidebyside.place(SEGMENTS, 369)[1], 6)
        self.assertEqual(sidebyside.place(SEGMENTS, 400), (None, None))
        self.assertEqual(sidebyside.wanted(10, 14, 2), [10, 12, 14])
        with self.assertRaises(sidebyside.SideError):
            sidebyside.wanted(9, 3, 1)

    def test_final_frames_come_first_and_a_missing_frame_stays_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "check").mkdir()
            (root / "check" / "frame_0003.jpg").write_bytes(b"x")
            where = lambda segment: lambda preset: root / preset
            self.assertEqual(sidebyside.picture(SEGMENTS[0], 3, where), root / "check" / "frame_0003.jpg")
            self.assertIsNone(sidebyside.picture(SEGMENTS[0], 4, where))
            (root / "final").mkdir()
            (root / "final" / "frame_0003.jpg").write_bytes(b"y")
            self.assertEqual(sidebyside.picture(SEGMENTS[0], 3, where), root / "final" / "frame_0003.jpg")

    def test_it_only_writes_new_files_under_renders(self):
        with self.assertRaises(sidebyside.SideError):
            sidebyside.fresh(Path(tempfile.gettempdir()) / "sheet.jpg")


if __name__ == "__main__":
    unittest.main()
