"""Materials answer a load in the right order; the bend keeps lengths; dents press in with a lip."""
import math
import unittest

import _env  # noqa: F401

from bfs import bend


class Answers(unittest.TestCase):
    def test_small_pushes_spring_back_and_big_ones_stay_or_break(self):
        self.assertEqual(bend.answer("steel", 4)["kept"], 0.0)
        kept = bend.answer("steel", 40)
        self.assertFalse(kept["broken"])
        self.assertTrue(0 < kept["kept"] < 40)
        self.assertEqual(bend.answer("wood", 40)["result"], "splinters")
        self.assertEqual(bend.answer("glass", 10)["result"], "shatters")
        self.assertLess(bend.answer("steel", -40)["kept"], 0)
        self.assertGreater(bend.answer("gold", 40)["kept"], bend.answer("plastic", 40)["kept"])
        with self.assertRaises(bend.BendError):
            bend.answer("rubberwood", 5)

    def test_it_rings_around_what_it_keeps_and_settles(self):
        kept = bend.answer("steel", 40)["kept"]
        self.assertAlmostEqual(bend.settle("steel", 40, 0.0), 40.0)
        self.assertAlmostEqual(bend.settle("steel", 40, 3.0), kept, places=3)


class Shapes(unittest.TestCase):
    def test_the_middle_line_keeps_its_length(self):
        pts = [bend.bend_point(i / 200 * 2.0, 0.0, 2.0, 0.5, 70.0, 0.3) for i in range(201)]
        total = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        self.assertAlmostEqual(total, 2.0, places=3)

    def test_the_end_turns_by_the_angle(self):
        a, b = bend.bend_point(1.8, 0.0, 2.0, 0.5, 40.0, 0.2), bend.bend_point(2.0, 0.0, 2.0, 0.5, 40.0, 0.2)
        self.assertAlmostEqual(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])), 40.0, places=4)

    def test_no_angle_no_change(self):
        self.assertEqual(bend.bend_point(0.7, 0.1, 1.0, 0.5, 0.0, 0.3), (0.7, 0.1))

    def test_a_dent_presses_in_with_a_lip(self):
        self.assertAlmostEqual(bend.dent_push(0.0, 0.1, 0.02), 0.02)
        self.assertLess(bend.dent_push(0.115, 0.1, 0.02), 0.0)
        self.assertEqual(bend.dent_push(0.3, 0.1, 0.02), 0.0)


if __name__ == "__main__":
    unittest.main()
