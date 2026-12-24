"""Dreamcore check: a soft, centred, glowing hallway stand-in passes; each broken trait fails with its fix."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from bfs import dreamcore as dc


def hallway(w=480, h=270, seed=3):
    """Muted mint walls, a glowing door at the centre with a soft halo, warm-ish highlights, light grain, vignette."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.empty((h, w, 3), np.float32)
    img[:] = (0.40, 0.48, 0.44)                                  # muted mint, cool-ish
    r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2))
    img *= (1 - 0.3 * np.clip(r - 0.3, 0, 1))[..., None]         # vignette
    d = np.hypot(xx - w / 2, yy - h / 2)
    halo = np.exp(-(d / (0.08 * w)) ** 2)
    img += halo[..., None] * np.array([0.36, 0.30, 0.22])        # warm glow round the door
    door = (abs(xx - w / 2) < 0.025 * w) & (abs(yy - h / 2) < 0.08 * h)
    img[door] = 1.0
    img += rng.normal(0, 0.008, (h, w, 1))
    return np.clip(img, 0, 1)


class Measure(unittest.TestCase):
    def test_good_hallway_passes(self):
        rep = dc.judge(dc.measure(hallway()))
        bad = [c["check"] for c in rep["checks"] if not c["pass"]]
        self.assertEqual(bad, [], rep["checks"])
        self.assertEqual(rep["exit"], 0)
        self.assertTrue(rep["house_values"])

    def test_dark_frame_without_glow_fails(self):
        img = hallway() * 0.35
        rep = dc.judge(dc.measure(img))
        fails = {c["check"] for c in rep["checks"] if not c["pass"]}
        self.assertIn("luma_mean", fails)
        self.assertIn("glow_fraction", fails)
        self.assertEqual(rep["exit"], 1)
        self.assertTrue(all(c["fix"] for c in rep["checks"] if not c["pass"]))

    def test_saturated_and_red_frames_fail(self):
        img = hallway()
        img[:, : img.shape[1] // 3] = (0.35, 0.05, 0.05)        # a big dark-red wall
        fails = {c["check"] for c in dc.judge(dc.measure(img))["checks"] if not c["pass"]}
        self.assertIn("horror_red", fails)
        self.assertIn("sat_accent", fails)

    def test_off_centre_light_fails_balance_and_symmetry(self):
        img = hallway()
        img[:, : img.shape[1] // 2] *= 0.3
        fails = {c["check"] for c in dc.judge(dc.measure(img))["checks"] if not c["pass"]}
        self.assertIn("centre_balance", fails)
        self.assertIn("symmetry", fails)

    def test_cool_highlights_fail_split_tone_on_dusk_only(self):
        img = hallway()[..., ::-1].copy()                       # swap red and blue: cold highlights
        dusk = {c["check"]: c["pass"] for c in dc.judge(dc.measure(img), "dusk")["checks"]}
        day = {c["check"]: c["pass"] for c in dc.judge(dc.measure(img), "day")["checks"]}
        self.assertFalse(dusk["split_tone"])
        self.assertTrue(day["split_tone"])

    def test_heavy_noise_fails_grain(self):
        img = np.clip(hallway() + np.random.default_rng(1).normal(0, 0.08, (270, 480, 1)), 0, 1)
        fails = {c["check"] for c in dc.judge(dc.measure(img))["checks"] if not c["pass"]}
        self.assertIn("grain", fails)


class Cli(unittest.TestCase):
    def test_check_writes_a_new_report_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as t:
            png = Path(t) / "h.png"
            Image.fromarray((hallway() * 255).astype(np.uint8)).save(png)
            out = Path(t) / "r" / "rep.json"
            self.assertEqual(dc.main(["check", "--image", str(png), "--out", str(out)]), 0)
            self.assertTrue(out.exists())
            self.assertEqual(dc.main(["check", "--image", str(png), "--out", str(out)]), 2)

    def test_unreadable_picture_exits_2(self):
        with tempfile.TemporaryDirectory() as t:
            bad = Path(t) / "x.png"
            bad.write_text("not a picture")
            self.assertEqual(dc.main(["check", "--image", str(bad)]), 2)

    def test_unknown_profile_is_refused(self):
        with self.assertRaises(dc.DreamError):
            dc.judge(dc.measure(hallway()), "night")


if __name__ == "__main__":
    unittest.main()
