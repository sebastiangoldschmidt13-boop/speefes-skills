"""The difference map finds the tile that is wrong and says what is wrong with it."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import diffmap as dm


def base(size=(60, 100)):
    rng = np.random.default_rng(2)
    w, h = size
    img = 0.3 + 0.15 * rng.random((h, w, 1)).repeat(3, axis=2).astype(np.float32)
    return np.clip(img, 0, 1)


class Tiles(unittest.TestCase):
    def test_identical_pictures_have_no_difference(self):
        a = base()
        t = dm.tile_stats(a, a, 3, 5)
        self.assertEqual(len(t), 15)
        self.assertTrue(all(x["score"] == 0 for x in t))

    def test_a_dark_tile_is_found_where_it_is_and_called_too_dark(self):
        a = base()
        b = a.copy()
        b[40:60, 20:40] *= 0.3                                                     # row 2, col 1 of a 3 x 5 grid
        t = dm.tile_stats(a, b, 3, 5)
        worst = max(t, key=lambda x: x["score"])
        self.assertEqual((worst["row"], worst["col"]), (2, 1))
        self.assertLess(worst["light"], -0.5)
        self.assertIn("too dark", dm.sentence(worst, 5, 3))

    def test_a_smooth_tile_has_too_little_detail_and_a_warm_tile_is_warm(self):
        a = base()
        b = a.copy()
        b[0:20, 0:20] = b[0:20, 0:20].mean()
        t = dm.tile_stats(a, b, 3, 5)
        first = t[0]
        self.assertLess(first["detail"], -0.5)
        self.assertIn("too little fine detail", dm.sentence(first, 5, 3))
        c = a.copy()
        c[..., 0] = np.clip(c[..., 0] + 0.2, 0, 1)
        warm = dm.tile_stats(a, c, 3, 5)[0]
        self.assertGreater(warm["warm"], 0.1)
        self.assertIn("too warm", dm.sentence(warm, 5, 3))

    def test_different_sizes_are_refused(self):
        with self.assertRaises(dm.DiffError):
            dm.tile_stats(base((60, 100)), base((50, 100)), 3, 5)


class Sheet(unittest.TestCase):
    def test_the_sheet_has_three_panels_and_marks_the_worst_tile(self):
        a = base()
        b = a.copy()
        b[40:60, 20:40] *= 0.2
        tiles = dm.tile_stats(a, b, 3, 5)
        img = dm.sheet(a, b, tiles, 3, 5, top=1)
        self.assertEqual(img.shape[0], 100)
        self.assertEqual(img.shape[1], 3 * 60 + 2 * 6)
        panel3 = img[:, 2 * 66:]
        self.assertGreater(float(np.abs(panel3 - b).max()), 0.3)                    # tinted or outlined


class Files(unittest.TestCase):
    def test_run_writes_a_new_sheet_and_json_and_refuses_to_overwrite(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            a = base()
            b = a * 0.6
            Image.fromarray((a * 255).astype(np.uint8)).save(d / "a.png")
            Image.fromarray((b * 255).astype(np.uint8)).save(d / "b.png")
            res = dm.run(d / "a.png", d / "b.png", d / "sheet.png", (3, 5), 3, (60, 100), d / "t.json")
            self.assertTrue((d / "sheet.png").exists() and (d / "t.json").exists())
            self.assertEqual(len(res["worst"]), 3)
            self.assertEqual(dm.main([str(d / "a.png"), str(d / "b.png"), "--out", str(d / "sheet.png")]), 2)
            self.assertEqual(dm.main([str(d / "a.png"), str(d / "nope.png"), "--out", str(d / "s2.png")]), 2)
            self.assertEqual(dm.main([str(d / "a.png"), str(d / "b.png"), "--out", str(d / "s3.png"), "--size", "60,100", "--grid", "3,5"]), 0)


if __name__ == "__main__":
    unittest.main()
