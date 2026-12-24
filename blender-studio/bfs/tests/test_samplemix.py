import json
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from bfs import samplemix as M
from bfs import spatial as S

SR = 48000


def burst(rng, dur, decay=0.03, f_lo=None):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = rng.normal(0, 1, n) * np.exp(-t / decay)
    return x / np.max(np.abs(x))


def put(total, events):
    x = np.zeros(int(total * SR))
    for t, seg in events:
        i = int(t * SR)
        x[i:i + len(seg)] += seg[: len(x) - i]
    return x


def write(path, x):
    pcm = (np.clip(x, -1, 1) * 0.9 * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())


def make_bank(folder):
    rng = np.random.default_rng(7)
    folder = Path(folder)
    write(folder / f"{M.BANK['step_carpet']}.wav", put(14, [(0.3 + 0.7 * k, burst(rng, 0.4, 0.05)) for k in range(18)]))
    write(folder / f"{M.BANK['step_water']}.wav", put(14, [(0.3 + 0.7 * k, burst(rng, 0.4, 0.04)) for k in range(18)]))
    sh = lambda d: np.sin(np.pi * np.arange(int(d * SR)) / int(d * SR)) * rng.normal(0, 1, int(d * SR))
    write(folder / f"{M.BANK['breath']}.wav", put(10, [(0.3 + 1.0 * k, sh(0.6) / 4) for k in range(8)]))
    write(folder / f"{M.BANK['gasp']}.wav", put(2, [(0.3, burst(rng, 0.8, 0.2))]))
    write(folder / f"{M.BANK['clock']}.wav", put(15, [(1.0 + k, burst(rng, 0.2, 0.02)) for k in range(13)]))
    t = np.arange(12 * SR) / SR
    write(folder / f"{M.BANK['phone']}.wav", 0.5 * np.sin(2 * np.pi * 1900 * t) * (np.sin(2 * np.pi * 20 * t) > 0))
    ticks = [(0.5 + 0.9 * k, np.sin(2 * np.pi * 1500 * np.arange(int(0.5 * SR)) / SR) * np.exp(-np.arange(int(0.5 * SR)) / SR / 0.06)) for k in range(14)]
    write(folder / f"{M.BANK['drip']}.wav", put(14, ticks))
    write(folder / f"{M.BANK['slam']}.wav", put(5, [(1.0, burst(rng, 1.5, 0.15))]))
    write(folder / f"{M.BANK['bulb']}.wav", put(3, [(0.2, burst(rng, 0.6, 0.05))]))
    write(folder / f"{M.BANK['drone']}.wav", 0.4 * np.convolve(rng.normal(0, 1, 9 * SR), np.ones(200) / 200, "same"))
    write(folder / f"{M.BANK['heartbeat']}.wav", put(3, [(0.05, burst(rng, 0.25, 0.06)), (0.37, burst(rng, 0.25, 0.06))]))


def mini_walk(seconds=4.0, fps=24):
    n = int(seconds * fps)
    fd = [[0.0, -0.8 + 1.0 * i / fps, 1.58, 0.0, 0.0, 0.0] for i in range(n)]
    return {
        "schema": "bs.povwalk.walk.v1", "fps": fps, "frames": n, "seconds": seconds, "frame_data": fd,
        "steps": [{"t": 0.8, "foot": "L", "pos": [-0.1, -0.3], "surface": "carpet"}, {"t": 1.4, "foot": "R", "pos": [0.1, 0.3], "surface": "water"},
                  {"t": 2.0, "foot": "L", "pos": [-0.1, 0.9], "surface": "carpet"}],
        "breaths": [{"t": 0.0, "kind": "in", "dur": 0.9, "intensity": 0.35}, {"t": 1.0, "kind": "out", "dur": 1.1, "intensity": 0.35},
                    {"t": 3.2, "kind": "gasp", "dur": 0.3, "intensity": 1.0}],
        "lights": [{"objects": ["DRMC_lamp_00"], "keys": [[0, 1.0], [2.5, 1.0], [2.51, 0.0]]}],
        "sounds": {"clock": {"pos": [-0.8, 3.0, 1.6], "stop": 3.0}, "phone": {"pos": [-0.6, 3.0, 0.6], "rings": [[1.0, 1.4], [1.6, 1.9]]},
                   "drip": {"pos": [0.3, 5.0, 0.0], "seed": 3}, "door": {"pos": [0.0, 18.0, 1.0], "open_until": 3.0, "slam": 3.0},
                   "hum": {"lamp_prefix": "DRMC_lamp_", "lamp_ys": [1.0, 3.0], "z": 2.4},
                   "drone": {"start": 1.0, "peak": 2.9, "cut": 3.0, "tail": 1.0}, "end_silence": 3.6},
    }


class SampleMixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.bank = Path(cls.td.name) / "bank"
        cls.bank.mkdir()
        make_bank(cls.bank)
        cls.walk = mini_walk()
        sc = M.build(cls.walk, M.Bank(cls.bank), seed=1)
        cls.stereo, cls.foa, cls.rep, cls.stems = M.finish(sc, -15.0)

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def test_loudness_and_peak(self):
        self.assertAlmostEqual(S.lufs(self.stereo), -15.0, delta=0.6)
        self.assertLessEqual(S.true_peak_db(self.stereo), -1.9)
        self.assertEqual(self.stereo.shape, (int(4.0 * SR), 2))
        self.assertEqual(self.foa.shape, (int(4.0 * SR), 4))

    def test_check_has_no_faults(self):
        res = M.check(self.stereo, self.walk, self.rep, self.stems)
        self.assertEqual(res["faults"], [], res)

    def test_slam_is_loudest_and_arrives_after_travel_time(self):
        slam = [e for e in self.rep["events"] if e["label"] == "door slam"][0]
        self.assertAlmostEqual(slam["arrive"] - slam["t"], slam["dist_m"] / 343.0, delta=0.002)
        peaks = {}
        for e in self.rep["events"]:
            if "peak_dbfs" in e:
                peaks[e["stem"]] = max(peaks.get(e["stem"], -999), e["peak_dbfs"])
        self.assertEqual(max(peaks, key=peaks.get), "slam")

    def test_transients_land_on_the_event_time(self):
        for e in self.rep["events"]:
            if e["stem"] in ("steps_carpet", "steps_water"):
                t0 = M.onset_in(self.stems[e["stem"]], e["arrive"], 24)
                self.assertIsNotNone(t0)
                self.assertLess(abs(t0 - e["arrive"]), 0.0105, e)

    def test_left_clock_is_louder_in_the_left_ear(self):
        e = [x for x in self.rep["events"] if x["stem"] == "clock"][0]
        self.assertGreater(e["az_deg"], 8)                           # clock at x=-0.8 is to the left
        i = int(e["arrive"] * SR)
        seg = self.stems["clock"][i:i + int(0.08 * SR)]
        self.assertGreater(np.sum(seg[:, 0] ** 2), 1.05 * np.sum(seg[:, 1] ** 2))

    def test_breath_follows_the_head(self):
        e = [x for x in self.rep["events"] if x["stem"] == "breath"][0]
        self.assertLess(abs(e["az_deg"]), 5)                         # mouth is dead ahead
        self.assertLess(e["dist_m"], 0.2)
        self.assertLess(e["el_deg"], -20)                            # and below the ears

    def test_same_seed_same_sound(self):
        sc = M.build(self.walk, M.Bank(self.bank), seed=1)
        st2, _, _, _ = M.finish(sc, -15.0)
        self.assertTrue(np.allclose(self.stereo, st2))

    def test_reports_every_event_with_a_level(self):
        self.assertGreater(len(self.rep["events"]), 15)
        for e in self.rep["events"]:
            self.assertIn("spl_1m", e)
        self.assertEqual(self.rep["compressor"]["ratio"], 2.5)

    def test_cli_mix_never_overwrites(self):
        wp = Path(self.td.name) / "walk.json"
        wp.write_text(json.dumps(self.walk), encoding="utf-8")
        out = Path(self.td.name) / "o.wav"
        rc = M.main(["mix", "--walk", str(wp), "--bank", str(self.bank), "--out", str(out), "--foa", str(Path(self.td.name) / "f.wav"),
                     "--report", str(Path(self.td.name) / "r.json")])
        self.assertEqual(rc, 0)
        with wave.open(str(Path(self.td.name) / "f.wav")) as w:
            self.assertEqual(w.getnchannels(), 4)
        self.assertEqual(M.main(["mix", "--walk", str(wp), "--bank", str(self.bank), "--out", str(out)]), 2)

    def test_missing_bank_file_is_a_clear_error(self):
        empty = Path(self.td.name) / "empty"
        empty.mkdir()
        with self.assertRaises(M.MixError):
            M.build(self.walk, M.Bank(empty))


class SliceTests(unittest.TestCase):
    def test_onsets_and_single_hit(self):
        rng = np.random.default_rng(1)
        x = put(5, [(1.0, burst(rng, 0.3, 0.03)), (2.0, burst(rng, 0.3, 0.03)), (3.0, burst(rng, 0.3, 0.03))])
        ons = M.find_onsets(x, 0.3, 0.3)
        self.assertEqual(len(ons), 3)
        for o, want in zip(ons, (1.0, 2.0, 3.0)):
            self.assertAlmostEqual(o, want, delta=0.03)
        seg, tr = M.cut(x, ons[0] - 0.02, 0.5)
        self.assertTrue(M.single_hit(seg, tr))
        self.assertAlmostEqual(tr / SR, 0.02, delta=0.012)

    def test_double_hit_rejected(self):
        rng = np.random.default_rng(2)
        x = put(3, [(1.0, burst(rng, 0.2, 0.03) * 0.3), (1.15, burst(rng, 0.2, 0.03))])
        seg, tr = M.cut(x, 0.98, 0.5)
        self.assertFalse(M.single_hit(seg, tr, within=0.09))

    def test_stretch_changes_length(self):
        rng = np.random.default_rng(3)
        x = rng.normal(0, 0.3, SR)
        y = M.stretch(x, 2.0)
        self.assertAlmostEqual(len(y) / SR, 2.0, delta=0.1)


if __name__ == "__main__":
    unittest.main()
