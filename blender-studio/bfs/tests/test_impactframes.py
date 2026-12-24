"""Impact frames: white / dark / inverted jolts found at the right 24 fps frame, a cut to a sustained white shot rejected,
reference-vs-remake comparison statuses, bake screen flashes and the hand-label scorer."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from test_cutcheck import synth_video  # also points BFS_VIDCACHE at a temp folder
from bfs import impactframes as im  # noqa: E402
from bfs.vidframes import Track  # noqa: E402


class Find(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bfs-imp-"))
        self.v = self.tmp / "a.mp4"

    def events(self, plan):
        synth_video(self.v, plan)
        return im.find(Track(self.v))

    def test_white_flash_inside_a_shot(self):
        ev = self.events([("shot", 1, 90), ("white", 6), ("shot", 1, 90)])
        self.assertEqual([e["kind"] for e in ev], ["flash_white"])
        self.assertAlmostEqual(ev[0]["first"], 36, delta=1)        # native 90 -> 24 fps frame 36
        self.assertLessEqual(ev[0]["last"] - ev[0]["first"], 2)

    def test_cut_to_a_sustained_white_shot_is_not_an_impact(self):
        ev = self.events([("shot", 1, 90), ("white", 90)])
        self.assertEqual(ev, [])

    def test_dark_frame(self):
        ev = self.events([("shot", 1, 90), ("black", 6), ("shot", 1, 90)])
        self.assertEqual([e["kind"] for e in ev], ["flash_dark"])

    def test_inverted_frame(self):
        ev = self.events([("shot", 1, 90), ("invert", 1, 6), ("shot", 1, 90)])
        self.assertEqual([e["kind"] for e in ev], ["invert"])

    def test_a_plain_cut_is_not_an_impact(self):
        self.assertEqual(self.events([("shot", 1, 90), ("shot", 2, 90)]), [])


class Compare(unittest.TestCase):
    def test_statuses(self):
        ref = [{"kind": "flash_white", "first": 10}, {"kind": "invert", "first": 30}, {"kind": "flash_dark", "first": 50}]
        rem = [{"kind": "flash_white", "first": 11}, {"kind": "flash_white", "first": 31}, {"kind": "tint", "first": 80}]
        res, extra = im.compare(ref, rem, tol=2)
        self.assertEqual([r["status"] for r in res], ["matched", "wrong_type", "missing"])
        self.assertEqual(res[0]["offset"], 1)
        self.assertEqual(extra[0]["first"], 80)

    def test_bake_screen_flashes(self):
        d = Path(tempfile.mkdtemp(prefix="bfs-bk-"))
        json.dump({"screen": [{"kind": "flash", "color": [1, 1, 1]}, {"kind": "flash", "color": [0.05, 0, 0.07]},
                              {"kind": "speedlines", "color": [1, 1, 1]}]}, open(d / "bake.json", "w"))
        a = np.zeros(100, np.float32)
        a[20:23] = 1.0
        b = np.zeros(100, np.float32)
        b[60:62] = 0.9
        np.savez(d / "bake.npz", scr0__alpha=a, scr1__alpha=b, scr2__alpha=a)
        ev = im.bake_events(d)
        self.assertEqual([(e["first"], e["last"], e["kind"]) for e in ev], [(20, 22, "flash_white"), (60, 61, "flash_dark")])

    def test_label_scorer(self):
        labels = {"items": [{"label": "Y", "a": 100}, {"label": "Y", "a": 400}, {"label": "N", "a": 700}]}
        r = im.evaluate([{"native": [102, 103]}, {"native": [701, 702]}], labels)
        self.assertEqual((r["tp"], r["fn"], r["fp"], r["tn"]), (1, 1, 1, 0))


if __name__ == "__main__":
    unittest.main()
