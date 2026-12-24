"""Tests for bfs.cvtools on synthetic images and videos (temp dirs, no real media)."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from _env import CODE_ROOT  # noqa: F401  (puts the repo on sys.path)

from bfs import cvtools as cv


def texture(w=480, h=270, seed=1):
    rng = np.random.default_rng(seed)
    t = cv2.GaussianBlur(rng.random((h, w, 3)).astype(np.float32), (0, 0), 2.0)
    t = (t - t.min()) / (t.max() - t.min())
    return (t * 200 + 20).astype(np.uint8)


def write_frames(folder, frames):
    Path(folder).mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(frames):
        cv2.imwrite(str(Path(folder) / f"frame_{i:05d}.jpg"), f, [cv2.IMWRITE_JPEG_QUALITY, 95])


def shifted(tex, dx, dy):
    return np.roll(np.roll(tex, dy, axis=0), dx, axis=1)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cvtools-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cmd(self, *argv):
        a = cv.build_parser().parse_args([str(x) for x in argv])
        return cv.COMMANDS[a.cmd](a)

    def img(self, name, im):
        p = self.tmp / name
        cv.imwrite(p, im)
        return p


class TestMeasures(Base):
    def test_palette_two_colours(self):
        im = np.zeros((90, 160, 3), np.uint8)
        im[:, :80] = (0, 0, 255)  # red (BGR)
        im[:, 80:] = (255, 0, 0)  # blue
        r = self.run_cmd("palette", self.img("p.png", im), "--k", 2, "--out", self.tmp / "sw.png")
        self.assertEqual({c["hex"] for c in r["colours"]}, {"#ff0000", "#0000ff"})
        self.assertAlmostEqual(r["colours"][0]["share"], 0.5, delta=0.02)
        self.assertTrue((self.tmp / "sw.png").exists())

    def test_ssim_identity_and_difference(self):
        a = texture()
        self.assertAlmostEqual(cv.ssim(a, a), 1.0, places=4)
        self.assertLess(cv.ssim(a, texture(seed=2)), 0.4)
        self.assertAlmostEqual(cv.hist_distance(a, a), 0.0, places=4)
        self.assertGreater(cv.hist_distance(np.full_like(a, 20), np.full_like(a, 230)), 0.9)

    def test_compare_command(self):
        a = texture()
        b = np.clip(a.astype(int) + 40, 0, 255).astype(np.uint8)
        r = self.run_cmd("compare", self.img("a.png", a), self.img("b.png", b), "--out", self.tmp / "d.png")
        self.assertGreater(r["mean_dE"], 5)
        self.assertGreater(r["ssim"], 0.5)  # same structure, brighter
        same = self.run_cmd("compare", self.tmp / "a.png", self.tmp / "a.png")
        self.assertEqual(same["ssim"], 1.0)
        self.assertEqual(same["edge_iou"], 1.0)
        self.assertEqual(same["mean_dE"], 0.0)

    def test_edge_tolerance(self):
        a = np.zeros((270, 480, 3), np.uint8)
        cv2.rectangle(a, (100, 80), (300, 200), (255, 255, 255), 2)
        b = shifted(a, 1, 1)
        s = cv.edge_scores(a, b)
        self.assertLess(s["edge_iou"], 0.7)
        self.assertGreater(s["edge_f1_tol2"], 0.95)

    def test_composition_thirds_and_tilt(self):
        im = np.full((270, 480, 3), 30, np.uint8)
        cv2.circle(im, (160, 90), 30, (255, 255, 255), -1)  # on the top-left power point
        r = self.run_cmd("composition", self.img("c.png", im), "--out", self.tmp / "c_out.png")
        self.assertEqual(r["nearest_power_point"], "top-left")
        self.assertGreater(r["thirds_score"], 0.6)
        centre = np.full((270, 480, 3), 30, np.uint8)
        cv2.circle(centre, (240, 135), 30, (255, 255, 255), -1)
        self.assertLess(self.run_cmd("composition", self.img("c2.png", centre))["thirds_score"], r["thirds_score"])
        tilted = np.full((270, 480, 3), 40, np.uint8)
        cv2.line(tilted, (0, 120), (479, 120 + int(479 * np.tan(np.radians(5)))), (255, 255, 255), 3)
        t = self.run_cmd("composition", self.img("t.png", tilted))["horizon_tilt_deg"]
        self.assertIsNotNone(t)
        self.assertAlmostEqual(t, 5.0, delta=1.0)  # right side lower is positive

    def test_silhouette_methods(self):
        bg = texture(seed=3) // 8 + 100
        bg[:] = 110
        im = bg.copy()
        cv2.rectangle(im, (180, 60), (300, 230), (40, 200, 40), -1)
        p = self.img("s.png", im)
        for m in ("threshold", "saliency", "rect"):
            r = self.run_cmd("silhouette", p, "--method", m, "--out", self.tmp / f"s_{m}.png")
            self.assertTrue(r["found"], m)
            self.assertGreater(r["fill_ratio"], 0.85, m)
            x0, y0, x1, y1 = r["bbox_norm"]
            self.assertAlmostEqual((x0 + x1) / 2, 0.5, delta=0.08, msg=m)

    def test_sharpness(self):
        sharp = texture(960, 540, seed=4)
        sharp = cv2.addWeighted(sharp, 1.5, cv2.GaussianBlur(sharp, (0, 0), 3), -0.5, 0)
        blur = cv2.GaussianBlur(sharp, (0, 0), 5)
        self.assertGreater(cv.lap_var(sharp), 10 * cv.lap_var(blur))
        frames = [sharp.copy() for _ in range(12)]
        frames[6] = blur
        write_frames(self.tmp / "fr", frames)
        r = self.run_cmd("sharpness", self.tmp / "fr", "--abs", 0, "--out", self.tmp / "sh.jpg")
        self.assertEqual([f["item"] for f in r["flagged"]], [6])
        mid = (cv.lap_var(sharp) + cv.lap_var(blur)) / 2
        self.assertTrue(self.run_cmd("sharpness", self.img("blur.png", blur), "--abs", mid)["blurry"])
        self.assertFalse(self.run_cmd("sharpness", self.img("sharp.png", sharp), "--abs", mid)["blurry"])


class TestVideo(Base):
    def test_motion_camera_vs_subject(self):
        tex = texture()
        write_frames(self.tmp / "pan", [shifted(tex, 3 * i, 0) for i in range(10)])  # scene slides right
        r = self.run_cmd("motion", self.tmp / "pan", "--f0", 0, "--f1", 10, "--out", self.tmp / "m.png")
        self.assertEqual(r["camera_direction"], "right")
        self.assertAlmostEqual(r["camera_magnitude"], 3.0, delta=0.6)
        self.assertEqual(r["dominant"], "camera")
        frames = []
        for i in range(10):
            f = tex.copy()
            f[40 + 8 * i:120 + 8 * i, 200:300] = texture(100, 80, seed=9)  # a patch falls, background static
            frames.append(f)
        write_frames(self.tmp / "fall", frames)
        r2 = self.run_cmd("motion", self.tmp / "fall", "--f0", 0, "--f1", 10)
        self.assertEqual(r2["subject_direction"], "down")
        self.assertLess(r2["camera_magnitude"], 0.3)
        self.assertEqual(r2["dominant"], "subject")

    def test_motion_mp4(self):
        tex = texture()
        p = self.tmp / "pan.mp4"
        vw = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), 24, (480, 270))
        for i in range(12):
            vw.write(shifted(tex, 0, 2 * i))
        vw.release()
        r = self.run_cmd("motion", p, "--f0", 0, "--f1", 12)
        self.assertEqual(r["camera_direction"], "down")

    def test_diffvideo_finds_bad_frames(self):
        base = [shifted(texture(), i, 0) for i in range(20)]
        bad = [f.copy() for f in base]
        for i in (7, 13):
            bad[i] = texture(seed=50 + i)
        write_frames(self.tmp / "A", base)
        write_frames(self.tmp / "B", bad)
        r = self.run_cmd("diffvideo", self.tmp / "A", self.tmp / "B", "--frames", "0-20", "--worst", 2, "--out", self.tmp / "dv")
        self.assertEqual({w["frame"] for w in r["worst_by_ssim"]}, {7, 13})
        self.assertGreater(r["ssim_mean"], 0.6)
        self.assertTrue((self.tmp / "dv" / "diffvideo_sheet.jpg").exists())
        data = json.loads((self.tmp / "dv" / "diffvideo.json").read_text())
        self.assertEqual(len(data["per_frame"]), 20)
        # shift: B read one frame later
        s = self.run_cmd("diffvideo", self.tmp / "A", self.tmp / "A", "--frames", "0-10", "--shift", 1)
        self.assertLess(s["ssim_mean"], 0.99)

    def test_frame_source_mp4_matches_frame_numbers(self):
        p = self.tmp / "num.mp4"
        vw = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), 48, (160, 90))  # 48 fps source read at 24
        for i in range(96):
            vw.write(np.full((90, 160, 3), min(255, i * 2), np.uint8))
        vw.release()
        fs = cv.FrameSource(p)
        self.assertEqual(fs.n, 48)
        got = [int(fs.get(f)[0, 0, 0]) for f in (0, 1, 2, 10, 11, 40, 5)]  # sequential, skipping, and a seek back
        want = [min(255, 2 * f * 2) for f in (0, 1, 2, 10, 11, 40, 5)]
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, delta=8)


if __name__ == "__main__":
    unittest.main(verbosity=1)
