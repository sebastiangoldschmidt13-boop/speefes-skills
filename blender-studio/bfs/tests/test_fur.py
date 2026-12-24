import math
import random
import unittest

import _env  # noqa: F401

from bfs import fur

UP = (0.0, 0.0, 1.0)


class Presets(unittest.TestCase):
    def test_every_preset_is_complete(self):
        presets = fur.load()
        self.assertGreaterEqual(len(presets), 6)
        for name in ("velvet", "short-plush", "fluffy", "wool", "sleek", "mane"):
            self.assertIn(name, presets)

    def test_a_bigger_model_gets_longer_wider_fewer_strands(self):
        base = fur.load()["fluffy"]
        big = fur.scaled(base, 2.0)
        self.assertAlmostEqual(big["length_m"], base["length_m"] * 2)
        self.assertAlmostEqual(big["per_m2"], base["per_m2"] / 4)
        with self.assertRaises(fur.FurError):
            fur.scaled(base, 100)


class Strands(unittest.TestCase):
    def test_strands_are_shared_by_area_and_capped_evenly(self):
        counts, kept = fur.share_out([1.0, 3.0, 0.0], 1000)
        self.assertEqual(counts, [1000, 3000, 0])
        self.assertEqual(kept, 1.0)
        counts, kept = fur.share_out([1.0, 3.0], 1000, most=400)
        self.assertEqual(sum(counts), 400)
        self.assertAlmostEqual(counts[1] / counts[0], 3.0, delta=0.05)
        counts, _ = fur.share_out([0.0004] * 100, 1000)          # tiny faces still add up
        self.assertEqual(sum(counts), 40)

    def test_a_strand_starts_at_its_root_and_stays_outside_the_surface(self):
        for name, preset in fur.load().items():
            rng = random.Random(3)
            for _ in range(40):
                points = fur.strand((0.1, 0.2, 0.3), UP, preset, (0.0, 0.0, -1.0), rng)
                self.assertEqual(points[0], (0.1, 0.2, 0.3), name)
                self.assertEqual(len(points), fur.POINTS)
                self.assertTrue(all(p[2] >= 0.3 - 1e-9 for p in points), name)

    def test_combing_lays_the_coat_over(self):
        preset = dict(fur.load()["sleek"], scatter=0.0, curl_m=0.0)
        points = fur.strand((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), preset, (0.0, 0.0, -1.0), random.Random(1))
        self.assertLess(points[-1][2], -0.6 * preset["length_m"])
        self.assertGreater(points[-1][0], 0.0)

    def test_the_same_seed_grows_the_same_coat(self):
        preset = fur.load()["wool"]
        roots = [(i * 0.01, 0.0, 0.0) for i in range(30)]
        a = fur.grow(roots, [UP] * 30, preset, seed=5)
        self.assertEqual(a, fur.grow(roots, [UP] * 30, preset, seed=5))
        self.assertNotEqual(a, fur.grow(roots, [UP] * 30, preset, seed=6))

    def test_clumping_pulls_tips_together_and_leaves_roots(self):
        preset = dict(fur.load()["mane"], clump=1.0, clump_m=10.0, scatter=0.8)
        rng = random.Random(2)
        made = [fur.strand((i * 0.001, 0.0, 0.0), UP, preset, (0, 0, -1), rng) for i in range(20)]
        tight = fur.clump(made, [UP] * 20, preset, random.Random(2))
        spread = lambda strands: max(math.dist(strands[0][-1], s[-1]) for s in strands)
        self.assertLess(spread(tight), spread(made))
        self.assertEqual([s[0] for s in tight], [s[0] for s in made])

    def test_thickness_runs_from_root_to_tip(self):
        preset = fur.load()["fluffy"]
        widths = fur.radii(preset)
        self.assertAlmostEqual(widths[0], preset["root_m"])
        self.assertAlmostEqual(widths[-1], preset["tip_m"])


class Surfaces(unittest.TestCase):
    def test_eyes_and_mouths_stay_bare(self):
        for name in ("CHR_eye", "left eyes", "ANM-001.nose", "Mouth_inner", "claws"):
            self.assertTrue(fur.bare(name), name)
        for name in ("ANM-001_tan", "skin", "eyelash_cover_slip", "grip"):
            self.assertFalse(fur.bare(name), name)
        self.assertTrue(fur.bare("ANM-001_dark", ("dark",)))

    def test_soft_stretched_and_missing_pictures_are_named(self):
        base = {"object": "o", "material": "m", "image": "i.png", "texels_per_m": 600, "stretch": 1.1}
        self.assertEqual(fur.judge_textures([base]), [])
        self.assertIn("soft", fur.judge_textures([dict(base, texels_per_m=40)])[0])
        self.assertEqual(fur.judge_textures([dict(base, texels_per_m=40, pixel_art=True)]), [])
        self.assertIn("stretched", fur.judge_textures([dict(base, stretch=4.0)])[0])
        self.assertIn("missing", fur.judge_textures([dict(base, missing=True)])[0])


if __name__ == "__main__":
    unittest.main()
