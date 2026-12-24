"""Creepy edit: darker and less saturated as time goes on, hits on the slam, black at the end, new folders only."""
import _env  # noqa: F401
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from bfs import creepyedit as ce


def frame(h=96, w=54):
    img = np.zeros((h, w, 3), np.float32)
    img[:] = (0.55, 0.62, 0.50)
    img[h // 3: h // 2, w // 3: 2 * w // 3] = (0.85, 0.3, 0.3)
    return img


EV = {"seconds": 15.0, "flicker": [], "slam": 13.0, "cut": 4.0, "end": 14.5}


def sat(x):
    return float((x.max(-1) - x.min(-1)).mean())


class Grade(unittest.TestCase):
    def test_darker_and_greyer_later(self):
        early, late = ce.grade(frame(), 1.0, EV), ce.grade(frame(), 12.0, EV)
        self.assertGreater(early.mean(), late.mean())
        self.assertGreater(sat(frame()), sat(early))

    def test_slam_frame_differs_and_end_is_black(self):
        calm = ce.grade(frame(), 12.9, EV, seed=1)
        hit = ce.grade(frame(), 13.02, EV, seed=1)
        self.assertGreater(np.abs(hit - calm).mean(), 0.05)
        self.assertLess(ce.grade(frame(), 14.9, EV).max(), 0.01)

    def test_events_read_from_walk(self):
        walk = {"seconds": 15.0, "lights": [{"keys": [[0, 1], [8.6, 0.5], [9.0, 0.7], [9.4, 1]]}],
                "sounds": {"door": {"slam": 13.1}, "phone": {"rings": [[2, 3], [4, 4.3]]}, "end_silence": 14.5}}
        ev = ce.events_from_walk(walk)
        self.assertEqual((ev["slam"], ev["cut"], ev["end"]), (13.1, 4.3, 14.5))
        self.assertEqual(ev["flicker"], [(8.6, 9.0)])


class Apply(unittest.TestCase):
    def test_apply_writes_new_folder_only(self):
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / "f"
            src.mkdir()
            for i in (1, 2):
                Image.fromarray((frame() * 255).astype(np.uint8)).save(src / f"walk_{i:04d}.jpg")
            walk = {"fps": 24, "seconds": 15.0, "sounds": {}, "lights": []}
            rep = ce.apply(src, walk, Path(t) / "o", 1.0)
            self.assertEqual(rep["frames"], 2)
            with self.assertRaises(ce.EditError):
                ce.apply(src, walk, Path(t) / "o", 1.0)


if __name__ == "__main__":
    unittest.main()
