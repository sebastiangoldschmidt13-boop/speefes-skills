"""The grades, run for real through ffmpeg: a finishing step must never repaint the picture."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from bfs import deliver, grade, paths

try:
    import numpy as np
    from PIL import Image
except ImportError:                                           # pragma: no cover
    np = Image = None

GRADES = json.loads((Path(grade.__file__).resolve().parents[1] / "data" / "cinematic" / "grades.json")
                    .read_text(encoding="utf-8"))["grades"]


@unittest.skipUnless(Path(deliver.FFMPEG).is_file() and np is not None, "needs ffmpeg, numpy and pillow")
class Colour(unittest.TestCase):
    def graded(self, picture, graph, folder):
        source, out = Path(folder) / "in.png", Path(folder) / "out.png"
        Image.fromarray(picture).save(source)
        subprocess.run([str(deliver.FFMPEG), "-v", "error", "-y", "-i", str(source), "-filter_complex", graph, "-map",
                        "[out]", "-frames:v", "1", str(out)], check=True, capture_output=True)
        return np.asarray(Image.open(out).convert("RGB"), dtype=float)

    def picture(self, rgb):
        data = np.zeros((96, 96, 3), dtype=np.uint8)
        data[:, :] = rgb
        data[40:56, 40:56] = (250, 250, 250)                    # a bright spot for the glow to work on
        return data

    def test_glow_keeps_grey_grey_and_blue_blue(self):
        with tempfile.TemporaryDirectory() as folder:
            grey = self.graded(self.picture((90, 90, 90)), grade.chain({"bloom": 0.4}), folder)[10, 10]
            self.assertLess(max(abs(grey[0] - grey[1]), abs(grey[2] - grey[1])), 4.0, grey)
            blue = self.graded(self.picture((30, 45, 70)), grade.chain({"bloom": 0.4}), folder)[10, 10]
            self.assertGreater(blue[1], blue[0] * 1.2, blue)          # green stays above red, as it went in
            self.assertGreater(blue[2], blue[1] * 1.2, blue)

    def test_the_crisp_finish_changes_no_hue(self):
        with tempfile.TemporaryDirectory() as folder:
            got = self.graded(self.picture((90, 90, 90)), grade.chain(GRADES["crisp"]), folder)
            middle = got[28, 48]
            self.assertLess(max(abs(middle[0] - middle[1]), abs(middle[2] - middle[1])), 4.0, middle)

    def test_every_grade_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, spec in GRADES.items():
                got = self.graded(self.picture((60, 70, 90)), grade.chain(spec), folder)
                self.assertEqual(got.shape, (96, 96, 3), name)


if __name__ == "__main__":
    unittest.main()
