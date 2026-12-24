"""Crossing lines: the triangle crossing is exact, a closed box pair gives a closed curve, and the verdicts and drawing follow."""
import _env  # noqa: F401
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import numpy as np

from bfs import crossline as cl

A = [(0, 0, 0), (2, 0, 0), (0, 2, 0)]                       # in the plane z = 0
B = [(0.5, 0.5, -1), (1.5, 0.5, -1), (1.0, 0.5, 1)]         # stands in the plane y = 0.5 and passes through A


def box(lo, size=1.0):
    """12 triangles of an axis box."""
    x0, y0, z0 = lo
    x1, y1, z1 = x0 + size, y0 + size, z0 + size
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6),
             (3, 0, 4), (3, 4, 7)]
    return np.array([[v[i] for i in f] for f in faces], dtype=float)


class Triangles(unittest.TestCase):
    def test_a_known_crossing(self):
        seg = cl.tri_tri_segment(A, B)
        ends = sorted(map(tuple, np.round(seg, 6)))
        self.assertEqual(ends, [(0.75, 0.5, 0.0), (1.25, 0.5, 0.0)])
        again = cl.tri_tri_segment(B, A)                                  # the other way round: the same line
        self.assertAlmostEqual(float(np.linalg.norm(again[1] - again[0])), 0.5, places=6)

    def test_apart_touching_and_coplanar_are_not_crossings(self):
        self.assertIsNone(cl.tri_tri_segment(A, [(x, y, z + 5) for x, y, z in B]))
        touch = [(0.5, 0.5, 0), (0.7, 0.4, 1), (0.6, 0.6, 1)]            # one vertex on A, the rest above
        self.assertIsNone(cl.tri_tri_segment(A, touch))
        self.assertIsNone(cl.tri_tri_segment(A, [(0.2, 0.2, 0), (1, 0.2, 0), (0.2, 1, 0)]))   # coplanar
        self.assertIsNone(cl.tri_tri_segment(A, [(0, 0, 0), (1, 0, 0), (2, 0, 0)]))            # a degenerate triangle

    def test_a_crossing_that_misses_the_other_triangle_is_none(self):
        far = [(5, 0.5, -1), (6, 0.5, -1), (5.5, 0.5, 1)]
        self.assertIsNone(cl.tri_tri_segment(A, far))


class Meshes(unittest.TestCase):
    def test_two_overlapping_boxes_cross_in_a_closed_curve(self):
        a, b = box((0, 0, 0)), box((0.3, 0.2, 0.1))
        pairs = cl.overlap_pairs(a, b)
        segments, truncated = cl.crossing_segments(a, b, pairs)
        self.assertFalse(truncated)
        self.assertGreater(len(segments), 6)
        counts = Counter(tuple(np.round(p, 6)) for seg in segments for p in seg)
        self.assertTrue(all(c == 2 for c in counts.values()), counts)      # every end meets exactly one other end
        total = float(np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1).sum())
        self.assertGreater(total, 2.0)

    def test_boxes_apart_and_one_inside_the_other_have_no_crossing(self):
        a = box((0, 0, 0))
        self.assertEqual(len(cl.crossing_segments(a, box((3, 0, 0)), cl.overlap_pairs(a, box((3, 0, 0))))[0]), 0)
        inner = box((0.25, 0.25, 0.25), 0.5)                              # wholly inside: surfaces never meet
        self.assertEqual(len(cl.crossing_segments(a, inner, cl.overlap_pairs(a, inner))[0]), 0)

    def test_the_limit_truncates_and_says_so(self):
        a, b = box((0, 0, 0)), box((0.3, 0.2, 0.1))
        segments, truncated = cl.crossing_segments(a, b, cl.overlap_pairs(a, b), limit=3)
        self.assertEqual((len(segments), truncated), (3, True))


class Screen(unittest.TestCase):
    def test_clipping_to_the_picture(self):
        inside = cl.clip_to_frame((0.2, 0.2), (0.8, 0.6))
        self.assertTrue(np.allclose(inside[0], (0.2, 0.2)) and np.allclose(inside[1], (0.8, 0.6)))
        half = cl.clip_to_frame((0.5, 0.5), (1.5, 0.5))
        self.assertTrue(np.allclose(half[1], (1.0, 0.5)))
        self.assertIsNone(cl.clip_to_frame((1.2, 0.2), (1.8, 0.9)))
        self.assertIsNone(cl.clip_to_frame((-1, 1.5), (-0.5, 2.0)))
        corner = cl.clip_to_frame((-0.5, 0.5), (0.5, 1.5))                # cuts the top left corner
        self.assertTrue(corner is None or np.allclose(corner[0], corner[1]))      # only the corner point is inside: no length

    def test_pixels_use_the_render_size(self):
        self.assertAlmostEqual(cl.screen_length_px((0, 0), (0.5, 0), (1920, 1080)), 960.0)
        self.assertAlmostEqual(cl.screen_length_px((0, 0), (0, 0.5), (1920, 1080)), 540.0)


class Judging(unittest.TestCase):
    def test_verdicts(self):
        self.assertEqual(cl.verdict(40, 50), "visible")
        self.assertEqual(cl.verdict(5, 50), "barely visible")
        self.assertEqual(cl.verdict(0, 50), "blocked")
        self.assertEqual(cl.verdict(0, 0), "out of frame")

    def test_judge_orders_visible_first_and_summary_names_the_pair(self):
        rows = [{"frame": 1, "oa": "a", "ob": "b", "visible_px": 0.0, "framed_px": 30.0, "length_m": 0.2},
                {"frame": 2, "oa": "a", "ob": "b", "visible_px": 80.0, "framed_px": 90.0, "length_m": 0.5},
                {"frame": 3, "oa": "a", "ob": "b", "visible_px": 0.0, "framed_px": 0.0, "length_m": 0.1}]
        done = cl.judge({"rows": rows, "scene": "x.blend"})
        self.assertEqual([r["frame"] for r in done["rows"]], [2, 1, 3])
        self.assertEqual((done["visible"], done["hidden_or_out"]), (1, 2))
        text = cl.summary(done)
        self.assertIn("1 with a visible crossing line", text)
        self.assertIn("frame   2 visible", text)

    def test_the_pairs_come_from_a_clip_report_once_each(self):
        report = {"pairs": [{"frame": 1, "depth_m": 0.09, "oa": "a", "ob": "b"}, {"frame": 1, "depth_m": 0.05, "oa": "a", "ob": "b"},
                            {"frame": 2, "depth_m": 0.01, "oa": "a", "ob": "b"}, {"frame": 3, "depth_m": 0.07, "oa": "a", "ob": "c"}]}
        self.assertEqual(cl.wanted_pairs(report), [{"frame": 1, "oa": "a", "ob": "b"}, {"frame": 3, "oa": "a", "ob": "c"}])
        self.assertEqual(cl.wanted_pairs(report, {3}), [{"frame": 3, "oa": "a", "ob": "c"}])
        self.assertEqual(cl.wanted_pairs(report, min_depth=0.0)[1]["frame"], 2)


class Drawing(unittest.TestCase):
    def test_lines_are_drawn_on_a_picture_in_the_right_colours(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as folder:
            picture = Path(folder) / "frame.png"
            Image.new("RGB", (200, 100), (10, 10, 10)).save(picture)
            rows = [{"frame": 4, "lines": [[[0.1, 0.5], [0.9, 0.5], True]]}, {"frame": 5, "lines": [[[0.1, 0.1], [0.9, 0.1], True]]}]
            done = cl.draw(picture, rows, Path(folder) / "out" / "x.png", 4)
            self.assertEqual(done["lines"], 1)
            made = Image.open(done["out"]).convert("RGB")
            self.assertEqual(made.getpixel((100, 50)), (255, 0, 255))        # v is up: 0.5 is the middle row
            self.assertEqual(made.getpixel((100, 90)), (10, 10, 10))         # the line of another frame is not drawn

    def test_a_drawing_is_a_new_file_under_renders(self):
        with self.assertRaises(cl.CrossError):
            cl.fresh(Path(tempfile.gettempdir()) / "x.png")


if __name__ == "__main__":
    unittest.main()
