"""Photo finishing: tone and colour follow the reference's numbers, bloom stays near light, a grade is deterministic and new-file only."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import photopost as pp


def ramp_image(w=120, h=80, tint=(1.0, 1.0, 1.0), gain=1.0, seed=0):
    rng = np.random.default_rng(seed)
    base = rng.random((h, w, 1)) ** 2.2 * gain
    return pp.to_srgb8(np.clip(base * np.array(tint)[None, None, :], 0, 1))


class Basics(unittest.TestCase):
    def test_srgb_round_trip(self):
        img = (np.random.default_rng(1).random((20, 30, 3)) * 255).astype(np.uint8)
        self.assertLessEqual(int(np.abs(pp.to_srgb8(pp.to_linear(img)).astype(int) - img.astype(int)).max()), 1)

    def test_white_balance_and_saturation(self):
        grey = np.full((4, 4, 3), 0.2, dtype=np.float32)
        warm = pp.white_balance(grey, (1.2, 1.0, 0.8))
        self.assertGreater(float(warm[0, 0, 0]), float(warm[0, 0, 2]))
        flat = pp.saturation(warm, 0.0)
        self.assertAlmostEqual(float(flat[0, 0, 0]), float(flat[0, 0, 2]), places=6)
        self.assertTrue(np.allclose(pp.saturation(warm, 1.0), warm))


class Matching(unittest.TestCase):
    def test_tone_match_moves_the_percentiles_onto_the_reference(self):
        src = pp.to_linear(ramp_image(gain=1.0, seed=1))
        ref = pp.to_linear(ramp_image(gain=0.35, seed=2))
        ref_stats = pp.stats(ref)
        out = pp.match_tone(src, ref_stats)
        for p in (10, 50, 90):
            want = ref_stats["percentiles"][str(p)]
            got = float(np.percentile(pp.luminance(out), p))
            self.assertAlmostEqual(got / want, 1.0, delta=0.12, msg=str(p))

    def test_tone_match_keeps_the_ordering_of_the_pixels(self):
        src = pp.to_linear(ramp_image(seed=3))
        out = pp.match_tone(src, pp.stats(pp.to_linear(ramp_image(gain=0.3, seed=4))))
        a, b = pp.luminance(src).ravel(), pp.luminance(out).ravel()
        order = np.argsort(a)
        self.assertTrue(np.all(np.diff(b[order]) >= -1e-5))

    def test_colour_match_pulls_a_warm_picture_towards_a_cool_reference(self):
        warm = pp.to_linear(ramp_image(tint=(1.0, 0.8, 0.55), seed=5))
        cool = pp.to_linear(ramp_image(tint=(0.7, 0.85, 1.0), seed=6))
        before = pp.stats(warm)["bands"][4]["ratio"]
        after = pp.stats(pp.match_colour(warm, pp.stats(cool)))["bands"][4]["ratio"]
        want = pp.stats(cool)["bands"][4]["ratio"]
        self.assertGreater(before[0] / before[2], 1.3)
        self.assertLess(abs(after[0] / after[2] - want[0] / want[2]), abs(before[0] / before[2] - want[0] / want[2]) * 0.4)

    def test_strength_zero_changes_nothing(self):
        src = pp.to_linear(ramp_image(seed=7))
        ref = pp.stats(pp.to_linear(ramp_image(gain=0.3, seed=8)))
        self.assertTrue(np.allclose(pp.match_tone(src, ref, 0.0), src))
        self.assertTrue(np.allclose(pp.match_colour(src, ref, 0.0), src, atol=1e-6))


class Light(unittest.TestCase):
    def test_bloom_glows_round_a_bright_spot_and_not_far_from_it(self):
        lin = np.full((100, 100, 3), 0.05, dtype=np.float32)
        lin[40:60, 40:60] = 1.0
        out = pp.bloom(lin, threshold=0.6, strength=0.5)
        self.assertGreater(float(out[50, 66, 0]), float(lin[50, 66, 0]) + 0.01)      # just outside the spot
        self.assertAlmostEqual(float(out[5, 5, 0]), 0.05, delta=0.02)               # far away: no change worth naming
        dark = np.full((50, 50, 3), 0.05, dtype=np.float32)
        self.assertTrue(np.allclose(pp.bloom(dark, 0.6, 0.5), dark))               # nothing bright, nothing added

    def test_sun_glow_is_centred_on_the_pixel(self):
        lin = np.zeros((120, 80, 3), dtype=np.float32)
        out = pp.sun_glow(lin, (30, 40), strength=0.5)
        self.assertGreater(float(out[40, 30, 0]), float(out[40, 70, 0]))
        self.assertGreater(float(out[40, 30, 0]), float(out[110, 30, 0]))

    def test_clarity_adds_bite_to_a_dark_twig_on_a_bright_sky_and_keeps_flat_areas(self):
        lin = np.full((60, 60, 3), 0.7, dtype=np.float32)
        lin[:, 30] = 0.08                                                  # a one-pixel dark twig
        out = pp.clarity(lin, 0.8, sigma=4.0)
        self.assertLess(float(out[30, 30, 0]), float(lin[30, 30, 0]))      # the twig gets darker
        self.assertGreater(float(out[30, 33, 0]), float(lin[30, 33, 0]))   # its neighbours lift
        flat = np.full((20, 20, 3), 0.4, dtype=np.float32)
        self.assertTrue(np.allclose(pp.clarity(flat, 0.8), 0.4, atol=1e-4))

    def test_grade_runs_clarity_and_the_micro_pass_and_raises_edge_density(self):
        rng = np.random.default_rng(3)
        img = (np.clip(0.5 + 0.12 * rng.normal(size=(80, 60, 1)), 0, 1) * np.ones((1, 1, 3)) * 255).astype(np.uint8)
        base = pp.grade(img)
        more = pp.grade(img, clarity_amount=0.6, micro_amount=0.5)
        edge = lambda a: float(np.abs(np.diff(a.astype(np.float32), axis=1)).mean())
        self.assertGreater(edge(more), edge(base))

    def test_sharpen_makes_an_edge_crisper_and_leaves_flat_areas_alone(self):
        lin = np.full((40, 40, 3), 0.3, dtype=np.float32)
        lin[:, 20:] = 0.6
        out = pp.sharpen(lin, 0.8)
        self.assertGreater(float(out[20, 21, 0]), 0.6)                  # an overshoot on the bright side of the edge
        self.assertLess(float(out[20, 18, 0]), 0.3)                     # and an undershoot on the dark side
        self.assertAlmostEqual(float(out[5, 5, 0]), 0.3, places=3)      # far from the edge: unchanged
        self.assertTrue(np.allclose(pp.sharpen(np.full((20, 20, 3), 0.4, dtype=np.float32), 0.8), 0.4, atol=1e-4))

    def test_the_sun_core_is_a_small_bright_disc(self):
        lin = np.zeros((200, 100, 3), dtype=np.float32)
        out = pp.sun_glow(lin, (50, 100), strength=0.0, core=1.0)
        self.assertGreater(float(out[100, 50, 0]), 1.5)                 # bright in the middle
        self.assertLess(float(out[100, 80, 0]), 0.01)                   # and gone a short way off
        self.assertTrue(np.allclose(pp.sun_glow(lin, (50, 100), strength=0.0, core=0.0), 0.0))

    def test_vignette_darkens_the_corners_only(self):
        lin = np.full((60, 80, 3), 0.5, dtype=np.float32)
        out = pp.vignette(lin, 0.3)
        self.assertAlmostEqual(float(out[30, 40, 0]), 0.5, delta=0.01)
        self.assertLess(float(out[0, 0, 0]), 0.42)

    def test_grain_is_seeded_and_small(self):
        lin = np.full((60, 80, 3), 0.3, dtype=np.float32)
        a, b = pp.grain(lin, 0.02, 1), pp.grain(lin, 0.02, 1)
        self.assertTrue(np.array_equal(a, b))
        self.assertFalse(np.array_equal(a, pp.grain(lin, 0.02, 2)))
        self.assertLess(float(np.abs(a - lin).mean()), 0.03)


class Whole(unittest.TestCase):
    def test_grade_returns_a_picture_of_the_same_shape_and_is_repeatable(self):
        img, ref = ramp_image(seed=9), ramp_image(tint=(0.8, 0.9, 1.0), gain=0.4, seed=10)
        a = pp.grade(img, ref, bloom_strength=0.2, grain_amount=0.01, vignette_strength=0.1, sun=(30, 20), sun_strength=0.2)
        b = pp.grade(img, ref, bloom_strength=0.2, grain_amount=0.01, vignette_strength=0.1, sun=(30, 20), sun_strength=0.2)
        self.assertEqual(a.shape, img.shape)
        self.assertEqual(a.dtype, np.uint8)
        self.assertTrue(np.array_equal(a, b))
        self.assertLess(float(pp.luminance(pp.to_linear(a)).mean()), float(pp.luminance(pp.to_linear(img)).mean()))   # the reference is darker

    def test_no_reference_runs_only_the_generic_steps(self):
        img = ramp_image(seed=11)
        self.assertTrue(np.array_equal(pp.grade(img, None), img) or int(np.abs(pp.grade(img, None).astype(int) - img.astype(int)).max()) <= 1)

    def test_an_output_is_a_new_file_under_renders_or_projects(self):
        with self.assertRaises(pp.PostError):
            pp.fresh(Path(tempfile.gettempdir()) / "x.png")


if __name__ == "__main__":
    unittest.main()
