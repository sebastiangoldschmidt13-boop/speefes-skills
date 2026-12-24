"""refbreak metric v3: the same movement drawn on threes at 60 fps and drawn every frame at 20 fps reads as the same
motion per second (v2 sampled every 3rd frame and read the 60 fps clip about 3x faster)."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import refbreak


def _clip(path, fps, hold):
    import cv2
    rng = np.random.default_rng(5)
    bg = (rng.random((180, 320, 3)) * 120 + 60).astype(np.uint8)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (320, 180))
    n = int(2.0 * fps)
    for f in range(n):
        t = (f // hold) * hold / fps                     # the drawing changes every `hold` frames
        im = bg.copy()
        x = int(40 + 100 * t)                            # 100 px a second
        im[60:120, x:x + 50] = (230, 230, 230)
        vw.write(im)
    vw.release()


class RefbreakMotion(unittest.TestCase):
    def test_threes_at_60_match_ones_at_20(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            _clip(d / "threes60.mp4", 60, 3)
            _clip(d / "ones20.mp4", 20, 1)
            a = refbreak.analyse(d / "threes60.mp4", d / "a")
            b = refbreak.analyse(d / "ones20.mp4", d / "b")
            self.assertGreaterEqual(a["metric"], 3)   # v4 changed only the minimum shot length
            ma = np.mean([s["motion"] for s in a["shots"]]) * 60
            mb = np.mean([s["motion"] for s in b["shots"]]) * 20
            self.assertLess(abs(ma - mb) / max(ma, mb), 0.25, (ma, mb))


class RefbreakMinShot(unittest.TestCase):
    """metric v4: the 0.15 s minimum shot length is the same time at every frame rate. int(0.15 * 24) = 3 frames made it
    0.125 s at 24 fps, so a 3-frame flash in a 24 fps remake read as two cuts while the same flash at 60 fps read as one."""

    def _jumps(self, n, at):
        g = np.zeros((n, 108, 192), np.uint8)
        for k in at:
            g[k:] = (g[k - 1].astype(int) + 120) % 256
        return g

    def test_same_minimum_in_seconds(self):
        c24, _, _ = refbreak.detect_cuts(self._jumps(40, (5, 8, 12, 20, 29)), 24)
        self.assertEqual(c24, [5, 12, 20, 29])                 # 8 is 3 frames (0.125 s) after 5: merged
        c60, _, _ = refbreak.detect_cuts(self._jumps(40, (5, 8, 12, 20, 29)), 60)
        self.assertEqual(c60, [5, 20, 29])                     # 9-frame minimum at 60 fps, unchanged


if __name__ == "__main__":
    unittest.main()
