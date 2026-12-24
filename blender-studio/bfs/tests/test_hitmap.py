"""bfs.hitmap: an A-B-A white insert is read as one impact frame, a cut is not, and the edit it writes passes editfx."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import editfx, hitmap


def _clip(path, fps=60, n=120):
    import cv2
    rng = np.random.default_rng(3)
    base = (rng.random((180, 320, 3)) * 160 + 40).astype(np.uint8)
    other = (rng.random((180, 320, 3)) * 160 + 40).astype(np.uint8)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (320, 180))
    for f in range(n):
        im = base if f < 90 else other                     # a cut at frame 90
        if 50 <= f < 53:                                   # a white insert of 3 frames, then the same picture again
            im = (im.astype(np.float32) * 0.2 + 230).clip(0, 255).astype(np.uint8)
        vw.write(np.roll(im, f // 4, axis=1))              # a slow pan so frames are not identical
    vw.release()


class Hitmap(unittest.TestCase):
    def test_white_insert_is_one_impact_and_a_cut_is_not(self):
        with tempfile.TemporaryDirectory() as d:
            clip = Path(d) / "ref.mp4"
            _clip(clip)
            m = hitmap.measure(clip)
            hits = hitmap.impacts(m, 60.0)
            self.assertEqual(len(hits), 1, hits)
            f, style, length = hits[0]
            self.assertTrue(49 <= f <= 51 and style == "white" and 2 <= length <= 4, hits[0])
            edit = hitmap.to_edit(hits + [[f + 1, "white", 1]], [], 60.0, 24, 1920, 48)
            impacts = [e for e in edit["effects"] if e["kind"] == "impact"]
            self.assertEqual(len(impacts), 1, "hits inside one film frame merge")
            self.assertEqual(impacts[0]["at"], int(round(f / 60 * 24)) + 1)
            editfx.validate(edit, 48)


if __name__ == "__main__":
    unittest.main()
