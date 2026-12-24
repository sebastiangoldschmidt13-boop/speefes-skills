"""EDL: from a bake and from cuts, CMX3600 write/parse round trip, retiming rules, and a real ffmpeg assembly whose frame count
matches the EDL."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from bfs import edl  # noqa: E402


def fake_bake(shots, frames):
    d = Path(tempfile.mkdtemp(prefix="bfs-edl-"))
    meta = {"fps": 24, "frames": frames, "shots": [{"n": i + 2, "t0": f0 / 24, "t1": f1 / 24, "f0": f0, "f1": f1} for i, (f0, f1) in enumerate(shots)]}
    with open(d / "bake.json", "w") as fh:
        json.dump(meta, fh)
    return d


class Build(unittest.TestCase):
    def test_from_bake_is_contiguous(self):
        e = edl.from_bake(fake_bake([(0, 20), (20, 50), (50, 90)], 90))
        self.assertEqual([(x["rec_in"], x["rec_out"]) for x in e["events"]], [(0, 20), (20, 50), (50, 90)])
        self.assertEqual(e["total"], 90)
        self.assertEqual(edl.validate(e), [])

    def test_from_cuts_drops_cuts_outside_the_clip(self):
        e = edl.from_cuts([30, 30, 0, 200, 60], 120)
        self.assertEqual([(x["rec_in"], x["rec_out"]) for x in e["events"]], [(0, 30), (30, 60), (60, 120)])

    def test_gaps_and_empty_events_are_refused(self):
        with self.assertRaises(ValueError):
            edl.make([{"src_in": 0, "src_out": 10, "rec_in": 0, "rec_out": 10}, {"src_in": 10, "src_out": 20, "rec_in": 12, "rec_out": 20}])
        with self.assertRaises(ValueError):
            edl.make([{"src_in": 5, "src_out": 5, "rec_in": 0, "rec_out": 5}])

    def test_cmx3600_round_trip(self):
        e = edl.from_bake(fake_bake([(0, 19), (19, 94), (94, 1500)], 1500))
        text = edl.to_cmx(e)
        self.assertIn("FCM: NON-DROP FRAME", text)
        self.assertIn("001  AX        V     C        00:00:00:00 00:00:00:19 01:00:00:00 01:00:00:19", text)
        back = edl.from_cmx(text)
        self.assertEqual(back["events"], e["events"])
        self.assertEqual(back["total"], e["total"])
        self.assertEqual(edl.tc(1500, 24), "00:01:02:12")


class Retime(unittest.TestCase):
    def test_moves_only_onto_confirmed_cuts_in_order(self):
        bake = fake_bake([(0, 20), (20, 50), (50, 90), (90, 120)], 120)
        patches, e = edl.retime(bake, [22, 47, 200], tol=6)
        starts = [x["rec_in"] for x in e["events"]]
        self.assertEqual(starts, [0, 22, 47, 90])           # 90 has no cut near it: stays
        self.assertEqual(edl.validate(e), [])
        moved = {(p["shot"], p["field"]): (p["from"], p["to"]) for p in patches}
        self.assertEqual(moved[(3, "f0")], (20, 22))
        self.assertEqual(moved[(2, "f1")], (20, 22))          # the shot before gives up the same frames
        self.assertEqual(moved[(3, "t0")], (20 / 24, round(22 / 24, 3)))
        self.assertNotIn((5, "f0"), moved)
        self.assertEqual(moved[(4, "f0")], (50, 47))
        _, e2 = edl.retime(bake, [51], tol=6)                  # one frame away is the 60 -> 24 fps rounding: left alone
        self.assertEqual([x["rec_in"] for x in e2["events"]], [0, 20, 50, 90])

    def test_score_gate_keeps_a_start_the_picture_does_not_contradict(self):
        bake = fake_bake([(0, 20), (20, 50), (50, 90)], 90)
        score = lambda f: {20: 0.9, 25: 0.95, 50: 0.3, 44: 0.8}.get(f, 0.0)
        patches, e = edl.retime(bake, [25, 44], tol=6, score=score)
        self.assertEqual([x["rec_in"] for x in e["events"]], [0, 20, 44])    # 25 is no better than the bake's 20: kept; 44 beats 50

    def test_never_makes_a_shot_shorter_than_min_len(self):
        bake = fake_bake([(0, 20), (20, 24), (24, 60)], 60)
        patches, e = edl.retime(bake, [21, 22], tol=6, min_len=4)
        self.assertTrue(all(x["rec_out"] - x["rec_in"] >= 4 for x in e["events"]))


class Slice(unittest.TestCase):
    def test_slice_restarts_at_zero_and_skips_used_frames(self):
        e = edl.make([{"src_in": 0, "src_out": 20, "rec_in": 0, "rec_out": 20}, {"src_in": 20, "src_out": 50, "rec_in": 20, "rec_out": 50}])
        s = edl.slice_edl(e, 10, 30)
        self.assertEqual([(x["src_in"], x["src_out"], x["rec_in"], x["rec_out"]) for x in s["events"]], [(10, 20, 0, 10), (20, 50, 10, 20)])
        self.assertEqual(s["total"], 20)
        self.assertEqual(s["audio_start_f"], 10)
        self.assertIn("0.4167", " ".join(edl.command(s, "frames", "o.mp4", "ref.mp4", graph_file="g.txt")))


class Assemble(unittest.TestCase):
    def test_hold_trim_and_frame_count(self):
        d = Path(tempfile.mkdtemp(prefix="bfs-frames-"))
        for i in range(60):
            cv2.imwrite(str(d / f"frame_{i:05d}.jpg"), np.full((72, 128, 3), i * 4, np.uint8))
        e = edl.make([{"src_in": 0, "src_out": 20, "rec_in": 0, "rec_out": 24},      # longer: held 4 frames
                      {"src_in": 20, "src_out": 40, "rec_in": 24, "rec_out": 40},    # shorter: trimmed
                      {"src_in": 40, "src_out": 60, "rec_in": 40, "rec_out": 60}])
        out = d / "cut.mp4"
        r = edl.assemble(e, d, out)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["frames"], 60)
        cap = cv2.VideoCapture(str(out))
        lum = []
        while True:
            ok, im = cap.read()
            if not ok:
                break
            lum.append(float(im.mean()))
        self.assertEqual(len(lum), 60)
        self.assertAlmostEqual(lum[23], 19 * 4, delta=6)      # rec 23 is the held last frame of the first shot (source 19)
        self.assertAlmostEqual(lum[24], 20 * 4, delta=6)      # rec 24 starts the second shot at source 20
        self.assertAlmostEqual(lum[39], 35 * 4, delta=6)      # rec 39 is source 35: the second shot was trimmed at its end
        self.assertAlmostEqual(lum[40], 40 * 4, delta=6)

    def test_script_and_graph_text(self):
        e = edl.make([{"src_in": 0, "src_out": 10, "rec_in": 0, "rec_out": 12}, {"src_in": 10, "src_out": 20, "rec_in": 12, "rec_out": 20}])
        g = edl.filter_graph(e)
        self.assertIn("trim=start_frame=0:end_frame=10", g)
        self.assertIn("tpad=stop_mode=clone:stop=2", g)
        self.assertIn("concat=n=2:v=1:a=0[v]", g)
        sh = edl.script_text(e, "frames", "out.mp4", "ref.mp4")
        self.assertIn("ref.mp4", sh)
        self.assertIn("local use only", sh)


if __name__ == "__main__":
    unittest.main()
