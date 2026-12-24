import math
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from bfs import spatial as S

FFMPEG = r"C:\ai_engine\tools\ffmpeg.exe"


def click(n=2400):
    x = np.zeros(n)
    x[100] = 1.0
    x[101] = -0.6
    return x


def first_above(x, thr=0.02):
    return int(np.argmax(np.abs(x) > thr))


class BinauralTests(unittest.TestCase):
    def test_itd_matches_woodworth(self):
        y = S.binaural(click(), 90.0, 0.0, 1.0)             # hard left
        dl, dr = first_above(y[:, 0]), first_above(y[:, 1])
        self.assertLess(dl, dr)                              # left ear first
        expect = (S.HEAD_R / S.C_AIR) * (math.pi / 2 + 1) * S.SR
        self.assertAlmostEqual(dr - dl, expect, delta=2.0)   # about 31.6 samples (0.66 ms)

    def test_right_source_mirrors(self):
        y = S.binaural(click(), -90.0, 0.0, 1.0)
        self.assertLess(first_above(y[:, 1]), first_above(y[:, 0]))
        self.assertGreater(np.abs(y[:, 1]).max(), np.abs(y[:, 0]).max())

    def test_front_has_no_itd_and_equal_levels(self):
        y = S.binaural(click(), 0.0, 0.0, 1.0)
        self.assertEqual(first_above(y[:, 0]), first_above(y[:, 1]))
        self.assertAlmostEqual(np.abs(y[:, 0]).max(), np.abs(y[:, 1]).max(), places=6)

    def test_head_shadow_dulls_far_ear(self):
        rng = np.random.default_rng(1)
        noise = rng.normal(0, 1, 48000)
        y = S.binaural(noise, 90.0, 0.0, 1.0)
        hf = lambda a: np.sqrt(np.mean(np.diff(a) ** 2)) / np.sqrt(np.mean(a ** 2))
        self.assertLess(hf(y[:, 1]), 0.75 * hf(y[:, 0]))     # far (right) ear has less top end
        self.assertLess(S.to_db(np.sqrt(np.mean(y[:, 1] ** 2))), S.to_db(np.sqrt(np.mean(y[:, 0] ** 2))) - 4.0)

    def test_distance_law(self):
        x = np.sin(2 * math.pi * 500 * np.arange(4800) / S.SR)
        a = np.abs(S.binaural(x, 0, 0, 1.0)).max()
        b = np.abs(S.binaural(x, 0, 0, 2.0, air=False)).max()
        self.assertAlmostEqual(S.to_db(b) - S.to_db(a), -6.02, delta=0.5)

    def test_rear_is_duller_than_front(self):
        rng = np.random.default_rng(2)
        noise = rng.normal(0, 1, 48000)
        f, r = S.binaural(noise, 0, 0, 1), S.binaural(noise, 180, 0, 1)
        hf = lambda a: np.sqrt(np.mean(np.diff(a) ** 2)) / np.sqrt(np.mean(a ** 2))
        self.assertLess(hf(r[:, 0]), 0.8 * hf(f[:, 0]))


class GeometryTests(unittest.TestCase):
    def test_direction_signs(self):
        L = [0, 0, 1.6, 0, 0, 0]
        self.assertAlmostEqual(S.direction(L, (-2, 0.001, 1.6))[0], 90.0, delta=0.1)   # to the left of +y
        self.assertAlmostEqual(S.direction(L, (2, 0.001, 1.6))[0], -90.0, delta=0.1)
        self.assertAlmostEqual(abs(S.direction(L, (0, -3, 1.6))[0]), 180.0, delta=0.1)
        L2 = [0, 0, 1.6, 90, 0, 0]                                                     # turned left 90: left is now ahead
        self.assertAlmostEqual(S.direction(L2, (-2, 0.001, 1.6))[0], 0.0, delta=0.1)
        self.assertGreater(S.direction(L, (0, 2, 3.6))[1], 40)

    def test_head_frame(self):
        p = S.head_to_world([1, 2, 1.6, 90, 0, 0], (0, 1, 0))                          # 1 m in front of a head turned left
        self.assertAlmostEqual(p[0], 0.0, delta=1e-6)
        self.assertAlmostEqual(p[1], 2.0, delta=1e-6)

    def test_reflections_come_after_direct_and_stay_quieter(self):
        room = {"x0": -0.85, "x1": 0.85, "y0": -2.0, "y1": 19.0, "z0": 0.0, "z1": 2.45}
        L = [0, 0, 1.58, 0, 0, 0]
        y = S.render_event(click(), L, (0.0, 4.0, 1.0), room)
        self.assertGreater(len(y), len(click()))
        direct_i = first_above(y[:, 0], 0.01)
        self.assertGreater(np.abs(y[direct_i:direct_i + 4, 0]).max(), 0.12)
        tail = np.abs(y[direct_i + 200:, :]).max()
        self.assertLess(tail, 0.6 * np.abs(y[:, 0]).max())
        self.assertGreater(tail, 0.01)                                                 # but reflections exist


class AmbisonicTests(unittest.TestCase):
    def test_front_left_up(self):
        x = np.ones(10)
        f = S.foa_encode(x, 0, 0, 1)
        self.assertAlmostEqual(f[0, 3], 1.0)
        self.assertAlmostEqual(f[0, 1], 0.0, places=9)
        l = S.foa_encode(x, 90, 0, 1)
        self.assertAlmostEqual(l[0, 1], 1.0)
        u = S.foa_encode(x, 0, 90, 1)
        self.assertAlmostEqual(u[0, 2], 1.0)
        far = S.foa_encode(x, 0, 0, 4)
        self.assertAlmostEqual(far[0, 0], 0.25)


class LoudnessTests(unittest.TestCase):
    def test_sine_and_scaling(self):
        t = np.arange(48000 * 5) / S.SR
        x = 0.1 * np.sin(2 * math.pi * 997 * t)
        a = S.lufs(np.stack([x, x], 1))
        b = S.lufs(np.stack([x, x], 1) * 2)
        self.assertAlmostEqual(b - a, 6.02, delta=0.05)
        self.assertAlmostEqual(S.lufs(x[:, None]), 10 * math.log10(0.5 * 0.1 ** 2), delta=0.1)   # K-weighting is +0.691 dB at 1 kHz

    def test_matches_ffmpeg_ebur128(self):
        if not Path(FFMPEG).exists():
            self.skipTest("ffmpeg not found")
        rng = np.random.default_rng(3)
        n = 48000 * 8
        x = np.stack([rng.normal(0, 0.05, n), rng.normal(0, 0.03, n)], 1) * (0.3 + np.abs(np.sin(np.arange(n) / 20000.0))[:, None])
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "a.wav"
            pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
            with wave.open(str(p), "wb") as w:
                w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000); w.writeframes(pcm.tobytes())
            r = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-i", str(p), "-af", "ebur128=peak=true", "-f", "null", "-"],
                               capture_output=True, timeout=60)
        txt = r.stderr.decode("utf-8", "replace")
        import re
        ff = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", txt)[-1])
        self.assertAlmostEqual(S.lufs(pcm / 32767.0), ff, delta=0.3)

    def test_compressor_ratio_and_quiet_untouched(self):
        n = 48000 * 2
        x = np.zeros((n, 2))
        t = np.arange(n) / S.SR
        quiet = 0.01 * np.sin(2 * math.pi * 300 * t)                  # -40 dBFS peak
        x[:, 0] = x[:, 1] = quiet
        loud = x.copy()
        loud[48000:] = 0.5 * np.sin(2 * math.pi * 300 * t[48000:])[:, None]   # -6 dBFS peak, 24 dB over a -30 threshold
        y, g = S.compress(loud, -30.0, 3.0)
        self.assertAlmostEqual(float(g[10000]), 1.0, places=3)              # quiet part not touched
        self.assertAlmostEqual(S.to_db(g[-1000]), -24 * (1 - 1 / 3.0), delta=1.5)   # settles near -16 dB

    def test_limiter_holds_ceiling(self):
        x = np.zeros((48000, 2))
        x[20000:20400] = 3.0
        y = S.limit(x, -1.5)
        self.assertLessEqual(np.abs(y).max(), S.db(-1.5) + 1e-9)
        self.assertLess(S.true_peak_db(y), -1.0)


if __name__ == "__main__":
    unittest.main()
