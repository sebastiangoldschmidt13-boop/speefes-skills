"""Cut timing: the shared 24 fps frame rule, cut detection on a synthetic 60 fps anime-on-3s video, flashes that are not cuts,
cut matching and the hand-label scorer."""
import _env  # noqa: F401
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

os.environ["BFS_VIDCACHE"] = tempfile.mkdtemp(prefix="bfs-vc-")

from bfs import cutcheck  # noqa: E402
from bfs.vidframes import Track, f24_of, native  # noqa: E402


def shot_image(k, size=(320, 180)):
    """A soft structured picture that differs a lot from shot to shot (blobs + a hue)."""
    rs = np.random.RandomState(100 + k)
    low = rs.rand(9, 16, 3).astype(np.float32)
    im = cv2.resize(low, size, interpolation=cv2.INTER_CUBIC)
    im = np.clip(im * 255, 0, 255).astype(np.uint8)
    return im


def synth_video(path, plan, fps=60, size=(320, 180), hold=3):
    """plan: list of ('shot', k, n_native_frames) | ('white'|'black', n) | ('invert', k, n). Drawings change every `hold` frames,
    a rectangle steps 10 px per drawing so held frames are exact repeats and drawing changes are visible."""
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    i = 0
    seen = {}      # drawings already shown per shot id, so a shot that resumes after a flash carries on from where it was
    for item in plan:
        kind = item[0]
        n = item[-1]
        for j in range(n):
            if kind in ("shot", "invert"):
                im = shot_image(item[1], size).copy()
                jj = seen.get(item[1], 0)
                seen[item[1]] = jj + 1
                x = 20 + 10 * (jj // hold) % 200
                cv2.rectangle(im, (x, 70), (x + 60, 120), (255, 255, 255), -1)
                if kind == "invert":
                    im = 255 - im
            elif kind == "white":
                im = np.full((size[1], size[0], 3), 250, np.uint8)
            else:
                im = np.full((size[1], size[0], 3), 4, np.uint8)
            w.write(im)
            i += 1
    w.release()
    return i


class Rule(unittest.TestCase):
    def test_half_frames_round_up_like_the_bake(self):
        # bake f0 = round half up of refbreak cut / 2.5: 48 -> 19, 236 -> 94, 534 -> 214
        self.assertEqual([f24_of(n, 60) for n in (48, 236, 534)], [19, 94, 214])
        # 24 fps frame f is the native frame nearest f/24 s, halves up (python round() would give 2 for 2.5)
        self.assertEqual([native(f, 60) for f in (1, 3, 5, 7)], [3, 8, 13, 18])
        self.assertEqual(f24_of(native(37, 60), 60), 37)


class Detect(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bfs-cut-"))
        self.v = self.tmp / "a.mp4"

    def test_two_cuts_found_at_the_right_24fps_frames(self):
        synth_video(self.v, [("shot", 1, 90), ("shot", 2, 120), ("shot", 3, 90)])
        T = Track(self.v)
        self.assertEqual(T.n, 300)
        self.assertEqual(T.n24, 120)
        nat = cutcheck.detect_native(T)
        self.assertEqual(nat, [90, 210])
        self.assertEqual(cutcheck.detect(T), [36, 84])

    def test_a_flash_in_the_middle_of_a_shot_is_not_a_cut(self):
        synth_video(self.v, [("shot", 1, 60), ("white", 6), ("shot", 1, 60), ("shot", 2, 90)])
        T = Track(self.v)
        self.assertEqual(cutcheck.detect_native(T), [126])

    def test_matching_reports_offsets_missing_and_extra(self):
        res, extra = cutcheck.match([10, 40, 90], [11, 41, 70], tol=2)
        self.assertEqual([r["offset"] for r in res[:2]], [1, 1])
        self.assertIsNone(res[2]["remake"])
        self.assertEqual(extra, [70])

    def test_cli_against_a_bake(self):
        synth_video(self.v, [("shot", 1, 90), ("shot", 2, 120)])
        bake = self.tmp / "bake"
        bake.mkdir()
        json.dump({"shots": [{"n": 1, "f0": 0, "f1": 37}, {"n": 2, "f0": 37, "f1": 80}]}, open(bake / "bake.json", "w"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            res, extra = cutcheck.main([str(self.v), "--bake", str(bake), "--tol", "2"])
        self.assertEqual(res[0]["offset"], 1)       # the bake cuts one frame after the video's 36
        self.assertIn("matched 1", buf.getvalue())

    def test_hand_label_scorer(self):
        labels = {"items": [{"label": "Y", "truth_native": 100, "native": 100}, {"label": "Y", "truth_native": 300, "native": 300},
                            {"label": "N", "native": 500, "truth_native": 500}, {"label": "?", "native": 700, "truth_native": 700}]}
        r = cutcheck.evaluate([101, 502, 900], labels)
        self.assertEqual((r["tp"], r["fn"], r["fp"], r["tn"]), (1, 1, 1, 0))


if __name__ == "__main__":
    unittest.main()
