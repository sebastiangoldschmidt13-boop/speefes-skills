import unittest

import numpy as np
from PIL import Image

import _env
from stage import imgstats


def flat(value, h=36, w=64):
    return np.full((h, w, 3), value, dtype=np.float64)


class Stats(_env.TempCase):
    def test_flat_grey_stats(self):
        s = imgstats.stats(flat(0.5))
        self.assertAlmostEqual(s["mean_luma"], 0.5, places=9)  # weights sum to 1.0
        self.assertAlmostEqual(s["std"], 0.0, places=9)
        self.assertEqual(s["dark_frac"], 0.0)
        self.assertEqual(s["clipped_frac"], 0.0)
        self.assertAlmostEqual(s["warmth_r_over_b"], 1.0, places=6)

    def test_black_is_black_and_mid_grey_is_not(self):
        self.assertFalse(imgstats.not_black(imgstats.stats(flat(0.0))))
        self.assertFalse(imgstats.not_black(imgstats.stats(flat(0.01))))
        self.assertTrue(imgstats.not_black(imgstats.stats(flat(0.4))))

    def test_mostly_black_with_a_bright_patch_counts_as_not_black_only_if_bright_enough(self):
        img = flat(0.0)
        img[:, :20] = 0.9
        s = imgstats.stats(img)
        self.assertTrue(imgstats.not_black(s))
        self.assertGreater(s["dark_frac"], 0.6)

    def test_luma_weights(self):
        img = np.zeros((1, 1, 3))
        img[0, 0] = (1.0, 0.0, 0.0)
        self.assertAlmostEqual(imgstats.luma(img)[0, 0], 0.2126)
        img[0, 0] = (0.0, 1.0, 0.0)
        self.assertAlmostEqual(imgstats.luma(img)[0, 0], 0.7152)

    def test_png_round_trip(self):
        arr = (np.random.default_rng(1).random((9, 16, 3)) * 255).astype(np.uint8)
        path = self.tmp / "t.png"
        Image.fromarray(arr, "RGB").save(path)
        loaded = imgstats.load_rgb(path)
        self.assertEqual(loaded.shape, (9, 16, 3))
        self.assertTrue(np.allclose(loaded, arr / 255.0))

    def test_warmth(self):
        img = flat(0.5)
        img[..., 0] = 0.8
        img[..., 2] = 0.4
        self.assertAlmostEqual(imgstats.stats(img)["warmth_r_over_b"], 2.0, places=6)


class Differ(unittest.TestCase):
    def test_identical_images_do_not_differ(self):
        a = flat(0.4)
        d = imgstats.differ(imgstats.stats(a), imgstats.stats(a), a, a)
        self.assertFalse(d["differ"])
        self.assertEqual(d["metrics_passed"], 0)
        self.assertEqual(d["mean_abs_pixel_diff"], 0.0)

    def test_bright_flat_vs_dark_high_contrast_differ(self):
        bright = flat(0.5)
        dark = flat(0.0)
        dark[:, :16] = 0.8
        d = imgstats.differ(imgstats.stats(bright), imgstats.stats(dark))
        self.assertTrue(d["differ"], d)

    def test_one_metric_alone_is_not_enough(self):
        a, b = flat(0.40), flat(0.46)  # mean luma moves 0.06, dark fraction and contrast do not
        d = imgstats.differ(imgstats.stats(a), imgstats.stats(b))
        self.assertEqual(d["metrics_passed"], 1)
        self.assertFalse(d["differ"])


class Silhouette(unittest.TestCase):
    def test_known_block(self):
        m = np.zeros((36, 64, 3))
        m[4:30, 20:44, :] = 1.0                    # rows 4..29, columns 20..43
        s = imgstats.silhouette_extent(m)
        self.assertEqual(s["top_row"], 4)
        self.assertAlmostEqual(s["top_frac"], 4 / 36)
        self.assertAlmostEqual(s["bottom_frac"], 30 / 36)
        self.assertAlmostEqual(s["left_frac"], 20 / 64)
        self.assertAlmostEqual(s["right_frac"], 44 / 64)
        self.assertAlmostEqual(s["coverage"], 26 * 24 / (36 * 64))

    def test_antialiased_edge_below_half_does_not_count(self):
        m = np.zeros((36, 64, 3))
        m[10:20, 10:20, :] = 1.0
        m[9, 10:20, :] = 0.3                       # a faint edge row: under the 0.5 level
        self.assertEqual(imgstats.silhouette_extent(m)["top_row"], 10)

    def test_empty_mask(self):
        s = imgstats.silhouette_extent(np.zeros((36, 64, 3)))
        self.assertIsNone(s["top_frac"])
        self.assertEqual(s["coverage"], 0.0)


if __name__ == "__main__":
    unittest.main()
