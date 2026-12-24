"""bfs.camnudge: a zero nudge changes nothing; a turn keeps the pivot centred and its distance; apply writes a new bake."""
import _env  # noqa: F401
import unittest

import numpy as np

from bfs import camnudge as CN


def look_at(pos, target):
    f = np.asarray(target, float) - pos
    f /= np.linalg.norm(f)
    r = np.cross(f, [0, 0, 1.0]); r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return CN.m2q(np.column_stack([r, u, -f]))


class CamNudge(unittest.TestCase):
    def test_zero_and_turn(self):
        pos, piv = np.array([0.0, -10.0, 2.0]), np.array([0.0, 0.0, 2.0])
        q = look_at(pos, piv)
        p0, q0 = CN.nudge(pos, q, 10.0)
        self.assertTrue(np.allclose(p0, pos) and np.allclose(CN.q2m(q0), CN.q2m(q), atol=1e-6))
        for yaw, pitch, sc in ((90, 0, 1.0), (-20, 6, 1.2), (10, -6, 0.85)):
            p1, q1 = CN.nudge(pos, q, 10.0, yaw, pitch, sc)
            self.assertAlmostEqual(np.linalg.norm(p1 - piv), 10.0 * sc, places=4)
            fwd = CN.q2m(q1) @ np.array([0, 0, -1.0])
            self.assertTrue(np.allclose(p1 + fwd * 10.0 * sc, piv, atol=1e-4))
        self.assertEqual(CN.in_frame(pos, q, 35.0, [piv, piv + [30, 0, 0]]), [True, False])
        self.assertAlmostEqual(CN.subject_distance(pos, q, [piv]), 10.0, places=4)


if __name__ == "__main__":
    unittest.main()
