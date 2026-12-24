"""The finished-video check: sharpness, cuts and flashes, size and sound."""
import _env  # noqa: F401
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import deliver, qa_video


def moving(count, shift=1, level=100):
    base = np.tile(np.arange(192, dtype=np.float32), (108, 1))
    return [np.clip(np.roll(base, i * shift, axis=1) * 0.4 + level * 0.3, 0, 255) for i in range(count)]


class Pictures(unittest.TestCase):
    def test_a_sharp_picture_scores_higher_than_a_soft_one(self):
        sharp = (np.indices((72, 128)).sum(axis=0) % 2 * 255).astype(np.uint8)
        soft = np.full((72, 128), 128, np.uint8)
        self.assertGreater(qa_video.laplacian_variance(sharp), 100 * (qa_video.laplacian_variance(soft) + 1))

    def test_a_cut_is_found_and_smooth_motion_is_not(self):
        smooth = np.stack(moving(30))
        self.assertEqual(qa_video.find_cuts(smooth), [])
        other = [np.full((108, 192), 230.0) for _ in range(10)]
        self.assertEqual(qa_video.find_cuts(np.stack(moving(15) + other)), [16])

    def test_a_flash_is_not_a_cut(self):
        frames = moving(24)
        frames[12] = np.full((108, 192), 250.0)
        frames[13] = np.full((108, 192), 200.0)
        self.assertEqual(qa_video.find_cuts(np.stack(frames)), [])


@unittest.skipUnless(Path(deliver.FFMPEG).is_file(), "no ffmpeg")
class Videos(unittest.TestCase):
    def test_a_small_silent_video_is_faulted(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "a.mp4"
            subprocess.run([deliver.FFMPEG, "-n", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=24:d=1",
                            "-pix_fmt", "yuv420p", str(out)], check=True, capture_output=True, timeout=120)
            report = qa_video.check(out)
            self.assertFalse(report["ok"])
            self.assertTrue(any("below" in f for f in report["faults"]))
            self.assertIn("no sound", report["faults"])
            self.assertGreater(report["sharpness"], 1.0)


if __name__ == "__main__":
    unittest.main()
