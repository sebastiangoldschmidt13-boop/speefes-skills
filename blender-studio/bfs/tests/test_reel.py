"""The edit step: every film frame once, nothing invented, and the joined film has the shots in order (real ffmpeg)."""
import json
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

import numpy as np

import _env  # noqa: F401

from bfs import deliver, paths, reel, review


def seg(first, last, **kw):
    return {"film_first": first, "film_last": last, **kw}


class Coverage(unittest.TestCase):
    def test_every_frame_once(self):
        self.assertEqual(reel.coverage([seg(1, 4, take="a"), seg(5, 6, black=True)], 6), [])

    def test_gaps_overlaps_and_ends_are_named(self):
        text = " ".join(reel.coverage([seg(1, 3, take="a"), seg(3, 4, take="b"), seg(8, 9, take="c")], 8))
        self.assertIn("already used", text)
        self.assertIn("5-8 have nothing", text)
        self.assertIn("not inside 1-8", text)

    def test_a_segment_is_a_take_or_black(self):
        self.assertTrue(reel.coverage([seg(1, 2)], 2))
        self.assertTrue(reel.coverage([seg(1, 2, take="a", black=True)], 2))

    def test_plan_reads_segment_files_and_refuses_a_hole(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "s.json"
            path.write_text(json.dumps({"schema": "bs.segments.v1", "segments": [
                dict(seg(3, 4, take="b", take_first=1), score=5, note="x"), seg(1, 2, take="a", take_first=1)]}))
            got = reel.plan([path], 6, black=[(5, 6)])
            self.assertEqual([s["film_first"] for s in got["segments"]], [1, 3, 5])
            self.assertNotIn("note", got["segments"][1])
            with self.assertRaises(reel.ReelError):
                reel.plan([path], 6)


class Assemble(unittest.TestCase):
    def setUp(self):
        self.work = paths.repo_root() / "renders" / "_checks" / f"reeltest_{uuid.uuid4().hex[:8]}"
        self.work.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.work, True)
        self.addCleanup(shutil.rmtree, paths.repo_root() / "renders" / "_reel" / self.work.name, True)

    def frames(self, name, level, numbers):
        from PIL import Image
        folder = self.work / name
        folder.mkdir()
        for n in numbers:
            Image.fromarray(np.full((72, 128, 3), level, np.uint8)).save(folder / f"frame_{n:04d}.jpg", quality=95)
        return folder

    def resolver(self, folders):
        return lambda s, preset, fps: {"folder": folders[s["take"]], "count": 20, "grade": "clean"}

    def film(self, segments, frames):
        return {"schema": reel.SCHEMA, "fps": 30, "size": [128, 72], "frames": frames, "audio": None, "segments": segments}

    @unittest.skipUnless(Path(str(deliver.FFMPEG)).is_file() or shutil.which(str(deliver.FFMPEG)), "no ffmpeg")
    def test_shots_come_out_in_order_with_the_right_length(self):
        folders = {"bright": self.frames("bright", 200, range(3, 8)), "dark": self.frames("dark", 60, range(1, 5))}
        film = self.film([seg(1, 5, take="bright", take_first=3), seg(6, 9, take="dark", take_first=1),
                          seg(10, 12, black=True)], 12)
        out = paths.repo_root() / "renders" / f"{self.work.name}.mp4"
        self.addCleanup(lambda: out.unlink(missing_ok=True))
        report = reel.assemble(film, "preview", out, resolve=self.resolver(folders), log=lambda *a: None)
        self.assertEqual(report["cuts"], [1, 6, 10])
        means = [float(p.mean()) for p in review.decode(out)]
        self.assertEqual(len(means), 12)
        self.assertTrue(all(m > 150 for m in means[:5]), means)
        self.assertTrue(all(25 < m < 110 for m in means[5:9]), means)
        self.assertTrue(all(m < 10 for m in means[9:]), means)

    def test_a_missing_frame_stops_the_film(self):
        folders = {"a": self.frames("a", 100, [1, 2, 4])}
        film = self.film([seg(1, 4, take="a", take_first=1)], 4)
        self.assertEqual(reel.status(film, "preview", resolve=self.resolver(folders))["missing_frames"], 1)
        with self.assertRaises(reel.ReelError):
            reel.assemble(film, "preview", self.work / "x.mp4", resolve=self.resolver(folders))

    def test_a_take_too_short_is_refused(self):
        film = self.film([seg(1, 30, take="a", take_first=1)], 30)
        with self.assertRaises(reel.ReelError):
            reel.facts(film, "preview", resolve=self.resolver({"a": self.work}))


if __name__ == "__main__":
    unittest.main()
