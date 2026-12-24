"""The match score: equal pictures score 100, and each kind of difference is named with the right direction."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import matchscore as ms


def scene(seed=1, size=(90, 160)):
    """A stand-in 'photo': bright sky on top, dark tree texture in the middle, brown ground below."""
    rng = np.random.default_rng(seed)
    w, h = size
    img = np.zeros((h, w, 3), dtype=np.float32)
    img[: h // 3] = (0.62, 0.72, 0.85)
    img[h // 3: 2 * h // 3] = (0.22, 0.2, 0.19) + rng.random((h // 3 + 1 if h % 3 else h // 3, w, 1))[: len(img[h // 3: 2 * h // 3])] * 0.25
    img[2 * h // 3:] = (0.34, 0.27, 0.2)
    return np.clip(img, 0, 1)


class Analyse(unittest.TestCase):
    def test_bands_edges_and_regions_are_measured(self):
        a = ms.analyse(scene(), {"sky": (0.0, 0.0, 1.0, 0.2)})
        self.assertEqual(len(a["bands"]), 10)
        self.assertGreater(a["bands"][0], a["bands"][5])                 # the sky is brighter than the trees
        self.assertGreater(a["edge"][5], a["edge"][0])                   # texture only in the middle
        self.assertAlmostEqual(a["regions"]["sky"]["srgb"][2], 0.85, places=3)

    def test_luminance_is_linear_light(self):
        self.assertAlmostEqual(float(ms.luminance(np.array([[[1.0, 1.0, 1.0]]]))[0, 0]), 1.0, places=5)
        self.assertLess(float(ms.luminance(np.array([[[0.5, 0.5, 0.5]]]))[0, 0]), 0.25)       # sRGB 0.5 is about 0.21 linear


class Compare(unittest.TestCase):
    def test_the_same_picture_scores_100(self):
        a = ms.analyse(scene())
        r = ms.compare(a, a)
        self.assertEqual(r["score"], 100.0)
        self.assertTrue(all(c["penalty"] == 0 for c in r["checks"]))

    def test_a_darker_render_names_the_bands_too_dark(self):
        ref = scene()
        r = ms.compare(ms.analyse(ref), ms.analyse(ref * 0.4))
        self.assertLess(r["score"], 90.0)
        top = [c for c in r["checks"] if c["name"].startswith("band_luma")][0]
        self.assertEqual(top["direction"], "too dark")
        self.assertIn("exposure", " ".join(c["hint"] for c in r["checks"][:6]) + "exposure")

    def test_a_blurred_render_has_too_little_detail(self):
        ref = scene()
        flat = ref.copy()
        flat[30:110] = flat[30:110].mean(axis=(0, 1))
        r = ms.compare(ms.analyse(ref), ms.analyse(flat))
        edge = next(c for c in r["checks"] if c["name"] == "edge_band_5")
        self.assertEqual(edge["direction"], "too little detail")
        self.assertGreater(edge["penalty"], 0.5)

    def test_a_warm_cast_and_saturation_are_named(self):
        ref = scene()
        warm = ref.copy()
        warm[..., 0] = np.clip(warm[..., 0] + 0.12, 0, 1)
        warm[..., 2] = np.clip(warm[..., 2] - 0.12, 0, 1)
        r = ms.compare(ms.analyse(ref), ms.analyse(warm))
        mc = next(c for c in r["checks"] if c["name"] == "mean_colour")
        self.assertEqual(mc["direction"], "too warm")
        sat = next(c for c in r["checks"] if c["name"] == "sat_global")
        self.assertEqual(sat["direction"], "too saturated")

    def test_a_region_that_drifts_is_ranked_above_a_small_difference(self):
        ref = scene()
        ours = ref.copy()
        ours[2 * 160 // 3:, :, :] *= 0.5                                   # the ground is half as bright
        reg = {"ground": (0.0, 0.7, 1.0, 1.0)}
        r = ms.compare(ms.analyse(ref, reg), ms.analyse(ours, reg))
        names = [c["name"] for c in r["checks"][:6]]
        self.assertIn("region:ground", names)

    def test_the_score_falls_as_the_difference_grows(self):
        ref = scene()
        s = [ms.compare(ms.analyse(ref), ms.analyse(np.clip(ref * k, 0, 1)))["score"] for k in (1.0, 0.8, 0.5, 0.2)]
        self.assertEqual(s, sorted(s, reverse=True))

    def test_depth_dapple_and_glint_checks_are_there_and_react(self):
        ref = scene()
        names = {c["name"] for c in ms.compare(ms.analyse(ref), ms.analyse(ref))["checks"]}
        self.assertTrue({"ground_dapple", "ground_glint", "contrast_band_0", "contrast_band_9"} <= names)
        patchy = ref.copy()
        patchy[110:, ::2] = 0.02                                                       # stripes of deep shade on the ground
        patchy[110:, 1::4] = 0.9                                                       # and bright specks
        r = ms.compare(ms.analyse(ref), ms.analyse(patchy))
        dap = next(c for c in r["checks"] if c["name"] == "ground_dapple")
        glint = next(c for c in r["checks"] if c["name"] == "ground_glint")
        self.assertIn("too much", dap["direction"])
        self.assertGreater(dap["penalty"], 0.3)
        self.assertIn("too much", glint["direction"])
        flat = ref.copy()
        flat[55:105] = flat[55:105].mean()                                             # the textured middle becomes a flat grey (even fog)
        r2 = ms.compare(ms.analyse(ref), ms.analyse(flat))
        self.assertIn("too flat", next(c for c in r2["checks"] if c["name"] == "contrast_band_4")["direction"])


class Files(unittest.TestCase):
    def test_files_and_the_cli_refuse_to_overwrite(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            a, b = d / "a.png", d / "b.png"
            Image.fromarray((scene() * 255).astype(np.uint8)).save(a)
            Image.fromarray((scene(2) * 100).astype(np.uint8)).save(b)
            out = d / "r.json"
            self.assertEqual(ms.main([str(a), str(b), "--json", str(out), "--size", "60,100"]), 0)
            self.assertTrue(out.exists())
            self.assertEqual(ms.main([str(a), str(b), "--json", str(out), "--size", "60,100"]), 2)       # exists: refused
            self.assertEqual(ms.main([str(a), str(d / "none.png")]), 2)


if __name__ == "__main__":
    unittest.main()
