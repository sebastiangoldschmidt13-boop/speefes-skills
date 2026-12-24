"""Tree skeletons: seeded, standing on the origin, tapering, connected, thinner twigs off thicker limbs, lod thins them."""
import _env  # noqa: F401
import math
import unittest

import numpy as np

from bfs import treegen as tg


class Skeleton(unittest.TestCase):
    def setUp(self):
        self.tree = tg.grow(3, height=22.0)

    def test_the_same_seed_gives_the_same_tree_and_another_seed_another(self):
        again = tg.grow(3, height=22.0)
        for key in self.tree:
            self.assertTrue(np.array_equal(self.tree[key], again[key]), key)
        other = tg.grow(4, height=22.0)
        self.assertFalse(len(other["start"]) == len(self.tree["start"]) and np.allclose(other["end"], self.tree["end"]))

    def test_it_stands_on_the_origin_and_is_about_as_tall_as_asked(self):
        lo, hi = tg.bounds(self.tree)
        self.assertAlmostEqual(float(self.tree["start"][0, 2]), 0.0, places=9)
        self.assertGreater(float(hi[2]), 17.0)
        self.assertLess(float(hi[2]), 26.0)
        self.assertGreater(tg.summary(self.tree)["spread"], 4.0)           # a crown, not a pole
        self.assertTrue(np.all(np.isfinite(self.tree["start"])) and np.all(np.isfinite(self.tree["end"])))

    def test_every_segment_tapers_and_is_not_thicker_than_its_start(self):
        self.assertTrue(np.all(self.tree["r1"] <= self.tree["r0"] + 1e-12))
        self.assertTrue(np.all(self.tree["r1"] > 0))
        self.assertTrue(np.all(self.tree["r0"] <= tg.summary(self.tree)["widest_radius"] + 1e-12))

    def test_the_trunk_is_the_thickest_and_twigs_are_thinner_than_limbs(self):
        o, r = self.tree["order"], self.tree["r0"]
        self.assertGreater(float(r[o == 0].max()), float(r[o == 1].max()))
        self.assertGreater(float(r[o == 1].mean()), float(r[o == 3].mean()))
        self.assertTrue(set(np.unique(o)) <= set(range(5)))
        self.assertGreater(int((o >= 2).sum()), int((o == 1).sum()))        # more branches and twigs than limbs

    def test_it_is_one_connected_piece(self):
        s, e, par = self.tree["start"], self.tree["end"], self.tree["parent"]
        for i in range(len(s)):
            if par[i] >= 0:
                gap = np.linalg.norm(s[i] - e[par[i]])
                near_parent_start = np.linalg.norm(s[i] - s[par[i]])
                # a segment starts at the end of the one before it, or (for a side branch) on the parent's line
                self.assertTrue(gap < 1e-9 or near_parent_start < 4.0, (i, gap))
        self.assertEqual(int(par[0]), -1)

    def test_the_segment_cap_is_kept_and_the_trunk_is_never_cut(self):
        small = tg.grow(3, height=22.0, max_segments=300)
        self.assertLessEqual(len(small["start"]), 300)
        self.assertGreater(int((small["order"] == 0).sum()), 10)
        self.assertLessEqual(tg.summary(self.tree)["segments"], tg.MAX_SEGMENTS)

    def test_lower_detail_has_fewer_segments_and_orders(self):
        counts = [len(tg.grow(7, height=24.0, lod=l)["start"]) for l in (0, 1, 2)]
        self.assertGreater(counts[0], counts[1])
        self.assertGreater(counts[1], counts[2])
        self.assertLessEqual(int(tg.grow(7, 24.0, 2)["order"].max()), 2)

    def test_a_tree_has_hundreds_of_segments_not_tens(self):
        self.assertGreater(len(self.tree["start"]), 250)


class Shape(unittest.TestCase):
    def test_trunks_curve_flare_and_some_fork(self):
        widest_foot = []
        forks = 0
        for seed in range(12):
            t = tg.grow(seed, height=22.0)
            first, second = t["r0"][0], t["r0"][4]
            widest_foot.append(first > second * 0.99)
            if int(((t["order"] == 1) & (t["start"][:, 2] > 8) & (t["start"][:, 2] < 16) & (t["r0"] > 0.06)).sum()):
                forks += 1
            trunk = t["end"][t["order"] == 0]
            line = np.linalg.norm(trunk[-1, :2] - t["start"][0, :2])
            self.assertLess(line, 8.0)                                               # curved, not fallen over
        self.assertTrue(all(widest_foot))                                            # the foot is the widest part
        self.assertGreater(forks, 1)                                                 # not every tree, but several, are forked

    def test_saplings_are_small_thin_and_still_branched(self):
        s = tg.sapling(2, 6.0)
        lo, hi = tg.bounds(s)
        self.assertLess(float(hi[2]), 8.0)
        self.assertLess(tg.summary(s)["widest_radius"], 0.12)
        self.assertGreater(len(s["start"]), 20)


class Pile(unittest.TestCase):
    def test_branches_lie_along_x_and_merge_into_one_skeleton(self):
        pile = tg.branch_pile(1, 6)
        self.assertEqual(len(pile), 6)
        for t in pile:
            lo, hi = tg.bounds(t)
            self.assertGreater(float(hi[0] - lo[0]), float(hi[2] - lo[2]) * 0.8)       # longer along x than tall
        merged = tg.merge(pile, offsets=[(0, i * 2.0, 0) for i in range(6)])
        self.assertEqual(len(merged["start"]), sum(len(t["start"]) for t in pile))
        self.assertGreaterEqual(float(merged["start"][:, 1].max()), 8.0)


class Character(unittest.TestCase):
    def mean_stat(self, key, **kw):
        return float(np.mean([tg.trunk_stats(tg.grow(seed, height=22.0, **kw))[key] for seed in range(12)]))

    def test_default_trees_are_unchanged_by_the_new_options(self):
        a = tg.grow(3, height=20.0)
        b = tg.grow(3, height=20.0, crook=0.0, lean_deg=0.0, kinks=0, thick=1.0)
        self.assertTrue(np.array_equal(a["start"], b["start"]) and np.array_equal(a["r0"], b["r0"]))

    def test_crook_makes_trunks_less_straight(self):
        straight = self.mean_stat("sinuosity")
        crooked = self.mean_stat("sinuosity", crook=0.8)
        self.assertGreater(crooked, straight + 0.003)
        self.assertGreater(self.mean_stat("max_deviation_m", crook=0.8), self.mean_stat("max_deviation_m") + 0.2)

    def test_lean_tilts_the_trunk_towards_the_chosen_direction(self):
        def top_x(direction):
            return float(np.mean([tg.grow(seed, height=22.0, lean_deg=12.0, lean_dir=direction)["end"][tg.grow(seed, height=22.0, lean_deg=12.0, lean_dir=direction)["order"] == 0][-1][0] for seed in range(8)]))
        self.assertGreater(top_x(0.0), 1.0)
        self.assertLess(top_x(math.pi), -1.0)
        self.assertGreater(tg.trunk_stats(tg.grow(2, height=22.0, lean_deg=12.0, lean_dir=0.0))["lean_deg"], 3.0)

    def test_kinks_add_sudden_bends(self):
        plain = tg.trunk_stats(tg.grow(4, height=22.0))["sharpest_turn_deg"]
        kinked = tg.trunk_stats(tg.grow(4, height=22.0, kinks=3, crook=0.5))
        self.assertGreater(kinked["sharpest_turn_deg"], max(plain, 4.0))
        self.assertGreaterEqual(kinked["kinks"], 2)

    def test_thick_makes_limbs_and_branches_thicker_but_not_the_trunk(self):
        a, b = tg.grow(5, height=20.0), tg.grow(5, height=20.0, thick=1.6)
        self.assertAlmostEqual(float(a["r0"][a["order"] == 0].max()), float(b["r0"][b["order"] == 0].max()), places=9)
        self.assertGreater(float(b["r0"][b["order"] == 1].mean()), float(a["r0"][a["order"] == 1].mean()) * 1.3)

    def test_a_crooked_leaning_tree_is_still_one_connected_piece_and_deterministic(self):
        kw = dict(crook=0.7, lean_deg=8.0, lean_dir=1.0, kinks=2, thick=1.3)
        t, u = tg.grow(6, height=22.0, **kw), tg.grow(6, height=22.0, **kw)
        self.assertTrue(np.array_equal(t["end"], u["end"]))
        par = t["parent"]
        self.assertTrue(((par >= -1) & (par < np.arange(len(par)))).all())
        self.assertEqual(int((par == -1).sum()), 1)

    def test_trunk_stats_of_a_perfectly_straight_trunk(self):
        t = {"start": np.array([[0, 0, 0.0], [0, 0, 1.0]]), "end": np.array([[0, 0, 1.0], [0, 0, 2.0]]), "r0": np.array([.1, .1]),
             "r1": np.array([.1, .1]), "order": np.array([0, 0]), "parent": np.array([-1, 0])}
        st = tg.trunk_stats(t)
        self.assertAlmostEqual(st["sinuosity"], 1.0)
        self.assertAlmostEqual(st["max_deviation_m"], 0.0)
        self.assertAlmostEqual(st["lean_deg"], 0.0)
        self.assertEqual(st["kinks"], 0)


if __name__ == "__main__":
    unittest.main()
