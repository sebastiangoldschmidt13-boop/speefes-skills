"""Settling: bodies rest on the ground and on each other, never below the surface, with the lowest centre of mass."""
import _env  # noqa: F401
import math
import unittest

import numpy as np

from bfs import settle as st


def flat_map(size=6.0, cell=0.05):
    n = int(size / cell)
    return st.HeightMap.from_ground((-size / 2, -size / 2), (n, n), cell, lambda x, y: 0.0 * x)


def stick(length=1.0, r=0.02, angle_deg=0.0, centre=(0.0, 0.0, 1.0), n=21):
    a = math.radians(angle_deg)
    t = np.linspace(-length / 2, length / 2, n)
    pts = np.stack([centre[0] + t * math.cos(a), centre[1] + t * math.sin(a), np.full(n, centre[2])], axis=1)
    return pts, np.full(n, r)


class HeightMapBasics(unittest.TestCase):
    def test_sampling_follows_the_ground_function_and_clamps_at_the_edge(self):
        hm = st.HeightMap.from_ground((0, 0), (40, 40), 0.1, lambda x, y: 0.5 * x)
        self.assertAlmostEqual(float(hm.sample(1.0, 2.0)), 0.5, places=6)
        self.assertAlmostEqual(float(hm.sample(-5.0, 2.0)), 0.0, places=6)          # outside: the edge value
        hm2 = st.HeightMap.from_ground((0, 0), (10, 10), 0.1, lambda x, y: 0.0)         # a scalar-returning ground function
        self.assertEqual(float(hm2.sample(0.3, 0.3)), 0.0)

    def test_deposit_only_raises_the_surface(self):
        hm = flat_map()
        before = hm.h.copy()
        pts, rad = stick(centre=(0, 0, 0.1))
        hm.deposit(pts, rad)
        self.assertTrue((hm.h >= before - 1e-12).all())
        self.assertGreater(float(hm.sample(0.0, 0.0)), 0.1)
        self.assertEqual(float(hm.sample(2.0, 2.0)), 0.0)
        hm.deposit(stick(centre=(0, 0, -5.0))[0], 0.02)                                # a body below the surface changes nothing
        self.assertGreater(float(hm.sample(0.0, 0.0)), 0.1)


class OneBody(unittest.TestCase):
    def test_a_stick_on_flat_ground_rests_flat_with_its_axis_on_the_ground_by_its_radius(self):
        hm = flat_map()
        pts, rad = stick(r=0.03, centre=(0, 0, 2.0))
        move = st.settle_body(pts, rad, hm)
        q = st.apply_move(move, pts)
        self.assertTrue(np.allclose(q[:, 2], 0.03, atol=1e-6))
        self.assertAlmostEqual(move.tilt_deg, 0.0, places=6)

    def test_no_point_ends_below_the_surface_on_rough_ground(self):
        rng = np.random.default_rng(4)
        bump = rng.random((60, 60)) * 0.2
        hm = st.HeightMap(-1.5, -1.5, 0.05, bump)
        for k in range(8):
            pts, rad = stick(length=rng.uniform(0.4, 1.4), r=0.02, angle_deg=rng.uniform(0, 180), centre=(rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5), 1.0))
            move = st.settle_body(pts, rad, hm)
            q = st.apply_move(move, pts)
            clearance = q[:, 2] - rad - hm.support(q[:, 0], q[:, 1], rad)
            self.assertGreaterEqual(float(clearance.min()), -1e-9)
            self.assertLessEqual(move.contacts, len(pts))
            self.assertGreaterEqual(move.contacts, 1)                                   # it touches something

    def test_a_stick_over_a_step_leans_on_it_and_has_a_lower_centre_than_balancing_flat(self):
        n = 120
        hm = st.HeightMap.from_ground((-3, -3), (n, n), 0.05, lambda x, y: np.where(x > 0, 0.3, 0.0))
        pts, rad = stick(length=2.0, r=0.02, centre=(0, 0, 1.0))
        move = st.settle_body(pts, rad, hm, max_tilt_deg=40)
        flat = st.settle_body(pts, rad, hm, max_tilt_deg=0.0, tilt_steps=1)
        self.assertGreater(abs(move.tilt_deg), 5.0)
        self.assertLess(move.energy, flat.energy - 0.01)
        q = st.apply_move(move, pts)
        self.assertLess(float(q[0, 2]), 0.2)                                            # the low end is on the ground
        self.assertGreater(float(q[-1, 2]), 0.3)                                        # the other end is up on the step

    def test_the_tilt_limit_is_respected(self):
        n = 120
        hm = st.HeightMap.from_ground((-3, -3), (n, n), 0.05, lambda x, y: np.where(x > 0, 1.0, 0.0))     # a metre-high step
        move = st.settle_body(*stick(length=1.0, centre=(0, 0, 3.0)), hm, max_tilt_deg=20)
        self.assertLessEqual(abs(move.tilt_deg), 20.0 + 1e-9)

    def test_a_move_applies_to_other_points_of_the_same_body(self):
        hm = flat_map()
        pts, rad = stick(centre=(0.3, 0.2, 2.0))
        move = st.settle_body(pts, rad, hm)
        twig = np.array([[0.3, 0.2 + 0.1, 2.0 + 0.1]])                                  # a twig tip a bit above and beside the stick
        moved = st.apply_move(move, twig)
        self.assertAlmostEqual(float(moved[0, 2]), 0.02 + 0.1, places=6)                # lifted by the same amount as the stick


class ManyBodies(unittest.TestCase):
    def test_a_second_stick_crossing_the_first_lies_on_top_of_it(self):
        hm = flat_map()
        first = stick(length=1.5, r=0.04, angle_deg=0, centre=(0, 0, 1.0))
        second = stick(length=1.5, r=0.04, angle_deg=90, centre=(0, 0, 1.0))
        out = st.drop_bodies([first, second], hm, max_tilt_deg=30)
        (q1, _), (q2, _) = out
        self.assertTrue(np.allclose(q1[:, 2], 0.04, atol=1e-6))
        mid = q2[len(q2) // 2, 2]
        self.assertGreaterEqual(mid, 0.04 + 0.04 + 0.04 - 1e-6)                          # over the first stick's top (0.08) by its own radius
        self.assertGreater(abs(out[1][1].tilt_deg), 0.0)                                  # one end rests on the ground side: it tilts

    def test_dropping_many_sticks_builds_a_mound_thickest_where_most_land(self):
        rng = np.random.default_rng(1)
        hm = flat_map(8.0, 0.05)
        bodies = []
        for _ in range(120):
            c = rng.normal(0, 0.6, 2)
            bodies.append(stick(length=rng.uniform(0.6, 1.4), r=0.02, angle_deg=rng.uniform(0, 180), centre=(c[0], c[1], 1.0)))
        st.drop_bodies(bodies, hm, max_tilt_deg=35)
        mid = float(hm.sample(0.0, 0.0))
        rim = float(hm.sample(2.5, 2.5))
        self.assertGreater(mid, 0.15)                                                     # several layers deep in the middle
        self.assertAlmostEqual(rim, 0.0, places=3)

    def test_accept_skips_a_body_and_leaves_the_surface_alone(self):
        hm = flat_map()
        out = st.drop_bodies([stick(centre=(0, 0, 1.0))], hm, accept=lambda q: False)
        self.assertEqual(out, [None])
        self.assertEqual(float(hm.sample(0, 0)), 0.0)


if __name__ == "__main__":
    unittest.main()
