"""Walk sound: pan follows where the camera looks, the mix is levelled and not clipped, steps stand out."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import povwalk as pw
from bfs import walksound as ws


def walk(**sounds):
    p = {"schema": pw.SCHEMA, "fps": 24, "seconds": 4.0, "seed": 1, "path": [[0, 0], [0, 10]], "stride": 0.6,
         "speed": [[0, 0], [0.3, 0], [0.8, 1.0], [3.5, 1.0]], "sounds": sounds}
    return pw.compile_walk(p)


class Pan(unittest.TestCase):
    def test_source_on_the_left_is_louder_left(self):
        L = ws.Listener(walk())
        gl, gr, d, behind = L.gains(0.0, (-2.0, 0.0, 1.6))
        self.assertGreater(gl, gr * 3)
        self.assertFalse(behind)
        gl2, gr2, _, behind2 = L.gains(0.0, (0.0, -5.0, 1.6))
        self.assertTrue(behind2)

    def test_farther_is_quieter(self):
        L = ws.Listener(walk())
        near = sum(L.gains(0.0, (0, 2, 1.6))[:2])
        far = sum(L.gains(0.0, (0, 8, 1.6))[:2])
        self.assertGreater(near, far * 2)


class MixCheck(unittest.TestCase):
    def test_mix_is_levelled_and_checks_clean(self):
        w = walk(clock={"pos": [-0.8, 2, 1.6]}, drip={"pos": [0, 3, 0]})
        x = ws.mix(w, "calm", 1)
        self.assertEqual(x.shape, (int(4.0 * ws.SR), 2))
        self.assertLessEqual(np.max(np.abs(x)), ws.db(-1.0) + 1e-6)
        rep = ws.check(x, w)
        self.assertEqual(rep["faults"], [], rep)

    def test_silence_and_wrong_length_fail(self):
        w = walk()
        rep = ws.check(np.zeros((int(3.0 * ws.SR), 2)), w)
        self.assertEqual(rep["exit"], 1)
        self.assertTrue(any("length" in f for f in rep["faults"]))
        self.assertTrue(any("silent" in f for f in rep["faults"]))

    def test_wav_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "a.wav"
            ws.write_wav(p, np.zeros((480, 2)))
            with self.assertRaises(ws.SoundError):
                ws.write_wav(p, np.zeros((480, 2)))
            self.assertEqual(ws.read_wav(p).shape, (480, 2))


if __name__ == "__main__":
    unittest.main()
