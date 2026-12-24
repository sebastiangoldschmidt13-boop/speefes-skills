"""Night GFX finish: streaks run along rows only, the zoom keeps the centre and protected boxes sharp, new files only."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from bfs import nightfx as nf


def dot_image(w=200, h=100):
    a = np.zeros((h, w, 3), dtype=np.float32)
    a[48:52, 98:102] = 1.0
    return a


def stripes(w=240, h=160):
    a = np.zeros((h, w, 3), dtype=np.uint8)
    a[:, ::6] = 255
    return Image.fromarray(a)


class Streaks(unittest.TestCase):
    def test_streak_spreads_along_the_row_not_the_column(self):
        out = nf.streaks(dot_image())
        self.assertGreater(out[50, 130].sum(), 0.01)        # 30 px along the row
        self.assertLess(out[90, 100].sum(), 1e-6)           # 40 px down the column: nothing

    def test_dark_pixels_make_no_streak(self):
        a = np.full((60, 80, 3), 0.5, dtype=np.float32)
        self.assertTrue(np.allclose(nf.streaks(a, thresh=0.86), a))

    def test_hblur_keeps_the_total(self):
        a = dot_image()
        self.assertAlmostEqual(float(nf.hblur(a, 5).sum()), float(a.sum()), places=2)


class Zoom(unittest.TestCase):
    def test_mask_is_zero_at_the_centre_and_one_at_the_corner(self):
        m = nf.zoom_mask(200, 100, 0.5, 0.5)
        self.assertEqual(m[50, 100], 0.0)
        self.assertEqual(m[0, 0], 1.0)

    def test_protected_box_stays_sharp(self):
        im = stripes()
        out = np.asarray(nf.zoom_blur(im, 0.5, 0.5, 0.05, protect=[(0.8, 0.0, 1.0, 0.3)]))
        src = np.asarray(im)
        self.assertTrue(np.array_equal(out[0:48, 192:], src[0:48, 192:]))       # protected corner unchanged
        self.assertFalse(np.array_equal(out[120:, :40], src[120:, :40]))        # other corner blurred

    def test_centre_unchanged(self):
        im = stripes()
        out = np.asarray(nf.zoom_blur(im, 0.5, 0.5, 0.05))
        self.assertTrue(np.array_equal(out[75:85, 115:125], np.asarray(im)[75:85, 115:125]))


class Cli(unittest.TestCase):
    def test_finish_writes_new_files_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "in.png"
            Image.fromarray((np.random.default_rng(2).random((90, 160, 3)) * 255).astype(np.uint8)).save(src)
            out = Path(d) / "out.png"
            self.assertEqual(nf.main(["finish", "--in", str(src), "--out", str(out), "--small", "80", "45"]), 0)
            self.assertTrue(out.is_file())
            self.assertEqual(Image.open(Path(d) / "out_80x45.jpg").size, (80, 45))
            with self.assertRaises(SystemExit):
                nf.main(["finish", "--in", str(src), "--out", str(out)])

    def test_same_input_same_output(self):
        im = stripes()
        a = np.asarray(nf.finish(im))
        b = np.asarray(nf.finish(im))
        self.assertTrue(np.array_equal(a, b))


if __name__ == "__main__":
    unittest.main()
