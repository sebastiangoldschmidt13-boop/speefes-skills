"""Hits keep momentum, harder and thicker things give less, brittle things break, recoil goes back and returns."""
import math
import unittest

import _env  # noqa: F401

from bfs import impact


class Hits(unittest.TestCase):
    def test_momentum_is_kept_and_energy_only_lost(self):
        got = impact.collide(2.0, 6.0, 10.0, -1.0, 0.5)
        self.assertAlmostEqual(2 * 6 + 10 * -1, 2 * got["after_a"] + 10 * got["after_b"], places=3)
        before = 0.5 * 2 * 36 + 0.5 * 10 * 1
        after = 0.5 * 2 * got["after_a"] ** 2 + 0.5 * 10 * got["after_b"] ** 2
        self.assertAlmostEqual(before - after, got["energy_lost"], places=3)
        wall = impact.collide(1.0, 5.0, None, 0.0, 0.8)
        self.assertAlmostEqual(wall["after_a"], -4.0)
        self.assertGreater(impact.restitution("rubber", "steel"), impact.restitution("lead", "wood"))
        with self.assertRaises(impact.ImpactError):
            impact.collide(0, 1, 1, 0, 0.5)

    def test_bars_answer_like_their_material(self):
        gentle = impact.bar_response(0.02, "steel", 1.0, 0.04, 0.01)
        self.assertEqual(gentle["result"], "springs back")
        self.assertEqual(impact.bar_response(60, "glass", 1.0, 0.04, 0.01)["result"], "shatters")
        self.assertEqual(impact.bar_response(200, "wood", 1.0, 0.04, 0.02)["result"], "splinters")
        aluminium = impact.bar_response(150, "aluminium", 1.0, 0.04, 0.012)
        steel = impact.bar_response(150, "steel", 1.0, 0.04, 0.012)
        self.assertGreater(aluminium["pushed_deg"], steel["pushed_deg"])
        thin = impact.bar_response(80, "steel", 1.0, 0.04, 0.008)
        thick = impact.bar_response(80, "steel", 1.0, 0.04, 0.02)
        self.assertGreater(thin["pushed_deg"], thick["pushed_deg"])

    def test_dents_go_deeper_in_softer_metal(self):
        self.assertGreater(impact.dent_depth(20, 0.01, "aluminium"), impact.dent_depth(20, 0.01, "steel"))
        hit = impact.strike("steel", 1.5, 14, "aluminium", 1.2, 0.04, 0.01)
        self.assertEqual(hit["marks"], "steel")
        self.assertGreater(hit["dent_m"], 0)
        self.assertLessEqual(hit["dent_m"], 0.008)

    def test_recoil(self):
        pistol = impact.recoil(0.008, 360, 1.0, hands=1)
        rifle = impact.recoil(0.008, 360, 4.0, hands=2)
        self.assertGreater(pistol["weapon_speed"], rifle["weapon_speed"])
        self.assertGreater(pistol["climb_deg"], rifle["climb_deg"])
        self.assertAlmostEqual(pistol["momentum"], 2.88)

    def test_curves_start_at_rest_and_die_out(self):
        back = impact.curve("recoil", 0.05, 30, 1.0)
        self.assertEqual(back[0], 0.0)
        self.assertAlmostEqual(max(back), 0.05, delta=0.008)
        self.assertLess(back[-1], 0.001)
        shake = impact.curve("shake", 0.03, 30, 1.0)
        self.assertEqual(shake[0], [0.0, 0.0, 0.0])
        self.assertLess(max(abs(v) for v in shake[-1]), 0.001)
        flinch = impact.curve("flinch", 10, 30, 1.2)
        self.assertGreater(max(flinch), 0)
        self.assertLess(min(flinch), 0)
        self.assertGreater(impact.reaction(400)["hold_frames"], impact.reaction(4)["hold_frames"])


if __name__ == "__main__":
    unittest.main()
