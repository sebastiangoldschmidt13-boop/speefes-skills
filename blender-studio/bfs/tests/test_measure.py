"""Measuring a built scene: the point list, the printed tables, and the refusals (the Blender side is run by hand)."""
import _env  # noqa: F401
import unittest

from bfs import measure


class Measure(unittest.TestCase):
    def test_points_are_parsed_and_bad_ones_refused(self):
        self.assertEqual(measure.parse_points("0.1,0.2;0.5,1"), [(0.1, 0.2), (0.5, 1.0)])
        for bad in ("0.1", "a,b", "1.2,0.5", ""):
            with self.assertRaises(measure.MeasureError):
                measure.parse_points(bad)

    def test_tables_name_every_part_and_hit(self):
        parts = {"mode": "parts", "frame": 1, "data": {"CHR_mesh": {"head": [[-0.2, 0.8, 0.6], [0.3, 1.3, 1.0]]}}}
        text = measure.table(parts)
        self.assertIn("CHR_mesh", text)
        self.assertIn("head", text)
        hits = {"mode": "hits", "frame": 1, "data": [{"point": [0.1, 0.2], "object": "SET_floor", "at": [0, 0, 1], "normal": [0, -1, 0]}]}
        self.assertIn("SET_floor", measure.table(hits))

    def test_modes_need_their_options(self):
        with self.assertRaises(measure.MeasureError):
            measure.measure(measure.Path("x.blend"), "boxes", 1)
        with self.assertRaises(measure.MeasureError):
            measure.measure(measure.Path("x.blend"), "hits", 1, points="nope")
        with self.assertRaises(measure.MeasureError):
            measure.measure(measure.Path("x.blend"), "other", 1)


if __name__ == "__main__":
    unittest.main()
