"""Scene planning: shots from cuts, impact frames in the right shot, motion energy ordering, colour naming, the storyboard sheet,
and the type rules."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from test_cutcheck import synth_video  # noqa: F401  (also points BFS_VIDCACHE at a temp folder)
from bfs import cutscene as C  # noqa: E402
from bfs.vidframes import Track  # noqa: E402


class Plan(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bfs-cs-"))
        self.v = self.tmp / "a.mp4"
        synth_video(self.v, [("shot", 1, 90), ("shot", 2, 60), ("white", 6), ("shot", 2, 54), ("shot", 3, 90)])

    def test_shot_list_and_events(self):
        res = C.plan(Track(self.v))
        self.assertEqual(res["schema"], C.SCHEMA)
        self.assertEqual([(s["f0"], s["f1"]) for s in res["shots"]], [(0, 36), (36, 84), (84, 120)])
        self.assertEqual(res["shots"][0]["f0"], 0)
        self.assertEqual(res["shots"][-1]["f1"], res["frames"])
        self.assertTrue(all(a["f1"] == b["f0"] for a, b in zip(res["shots"], res["shots"][1:])))
        self.assertTrue(all(s["type"] in C.TYPES for s in res["shots"]))
        flashed = [s for s in res["shots"] if s["impact_frames"]]
        self.assertEqual(len(flashed), 1)
        self.assertEqual(flashed[0]["impact_frames"][0]["kind"], "flash_white")

    def test_cut_count_matches_the_construction(self):
        res = C.plan(Track(self.v))
        self.assertEqual(res["n_shots"], 3)                  # 1 | 2 (with a flash in it) | 3

    def test_board_writes_json_and_sheets(self):
        out = self.tmp / "board"
        res = C.board(self.v, out, audio=False)
        self.assertTrue((out / "shots.json").exists())
        data = json.load(open(out / "shots.json"))
        self.assertEqual(data["n_shots"], res["n_shots"])
        img = cv2.imread(res["pages"][0])
        self.assertIsNotNone(img)
        self.assertEqual(img.shape[1], 6 * 200)


class Rules(unittest.TestCase):
    def test_colour_names(self):
        self.assertEqual(C.colour_name((0, 0, 255)), "red")
        self.assertEqual(C.colour_name((255, 0, 0)), "blue")
        self.assertEqual(C.colour_name((250, 250, 250)), "white")
        self.assertEqual(C.colour_name((10, 10, 10)), "black")
        self.assertEqual(C.colour_name((0, 255, 0)), "green")

    def test_type_guesses(self):
        p = C.PARAMS
        g = C.guess_type
        self.assertEqual(g(0.2, 0.1, 0.1, 1.0, [{"kind": "flash_white"}], p), "impact_insert")
        self.assertEqual(g(0.1, 0.1, 0.1, 1.0, [], p), "transition")
        self.assertEqual(g(1.0, 0.0, 0.8, 3.0, [], p), "speedline_abstract")
        self.assertEqual(g(2.0, 0.6, 0.1, 1.0, [], p), "close_up")
        self.assertEqual(g(2.0, 0.2, 0.1, 0.5, [], p), "establishing_wide")
        self.assertEqual(g(2.0, 0.2, 0.1, 2.0, [], p), "action")

    def test_motion_energy_orders_fast_over_still(self):
        tmp = Path(tempfile.mkdtemp(prefix="bfs-cs-"))
        w = cv2.VideoWriter(str(tmp / "m.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 24, (320, 180))
        base = (np.random.RandomState(2).rand(9, 16) * 255).astype(np.float32)
        base = cv2.resize(base, (320, 180), interpolation=cv2.INTER_CUBIC).astype(np.uint8)
        for i in range(48):
            sh = 0 if i < 24 else (i - 24) * 6                # still, then panning 6 px per frame
            im = np.roll(base, sh, axis=1)
            w.write(cv2.cvtColor(im, cv2.COLOR_GRAY2BGR))
        w.release()
        T = Track(tmp / "m.mp4")
        self.assertLess(C.motion_energy(T, 2, 22), 0.2)
        self.assertGreater(C.motion_energy(T, 26, 46), 1.0)


if __name__ == "__main__":
    unittest.main()
