"""Tests for check_curve.py. Standard library only.

Run:  python -m unittest discover -s skills\\bfs-voice-lines\\tests -v   (from the repo root)
"""
import copy
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "tools"))
import check_curve as cc  # noqa: E402

N = 48
MOUTH = {"schema": "bfs.anim-curve.v1", "fps": 24, "frames": N, "duration_s": 2.0,
         "jaw_open": [0.5] * N, "round": [0.1] * N, "source": "IKF_SC01_SH010_vo_001.wav", "backend": "sapi"}
IDLE = {"schema": "bfs.idle.v1", "fps": 24, "frames": 144,
        "breath": [math.sin(2 * math.pi * 0.25 * i / 24) for i in range(144)],
        "head_yaw_deg": [0.0] * 144, "head_pitch_deg": [0.0] * 144, "blinks": [30, 126], "seed": 1}


def mutate(base, **changes):
    data = copy.deepcopy(base)
    data.update(changes)
    return data


class Mouth(unittest.TestCase):
    def test_good(self):
        self.assertEqual(cc.check(MOUTH), [])

    def test_wrong_length_fails(self):
        self.assertTrue(any("jaw_open" in e for e in cc.check(mutate(MOUTH, jaw_open=[0.5] * (N - 1)))))

    def test_out_of_range_fails(self):
        self.assertTrue(any("between 0 and 1" in e for e in cc.check(mutate(MOUTH, round=[1.5] * N))))

    def test_duration_must_match_frames(self):
        self.assertTrue(any("duration_s" in e for e in cc.check(mutate(MOUTH, duration_s=5.0))))

    def test_non_number_fails(self):
        bad = [0.5] * N
        bad[3] = "open"
        self.assertTrue(any("non-numbers" in e for e in cc.check(mutate(MOUTH, jaw_open=bad))))

    def test_missing_backend_fails(self):
        data = copy.deepcopy(MOUTH)
        del data["backend"]
        self.assertTrue(any("backend" in e for e in cc.check(data)))


class Idle(unittest.TestCase):
    def test_good(self):
        self.assertEqual(cc.check(IDLE), [])

    def test_blink_outside_frames_fails(self):
        self.assertTrue(any("outside" in e for e in cc.check(mutate(IDLE, blinks=[30, 500]))))

    def test_blinks_must_be_ordered(self):
        self.assertTrue(any("in order" in e for e in cc.check(mutate(IDLE, blinks=[90, 30]))))

    def test_seed_must_be_whole(self):
        self.assertTrue(any("seed" in e for e in cc.check(mutate(IDLE, seed="one"))))

    def test_metrics_blink_interval(self):
        self.assertEqual(cc.metrics(IDLE)["blink_interval_s"], 4.0)

    def test_metrics_breath_rate_is_near_the_true_rate(self):
        self.assertAlmostEqual(cc.metrics(IDLE)["breath_rate_hz"], 0.25, delta=0.03)

    def test_metrics_empty_for_a_mouth_file(self):
        self.assertEqual(cc.metrics(MOUTH), {})

    def test_metrics_skips_what_it_cannot_measure(self):
        self.assertNotIn("blink_interval_s", cc.metrics(mutate(IDLE, blinks=[30])))


class Schema(unittest.TestCase):
    def test_unknown_schema_fails(self):
        self.assertTrue(cc.check({"schema": "other"}))

    def test_non_object_fails(self):
        self.assertTrue(cc.check([1, 2]))

    def test_bad_fps_fails(self):
        self.assertTrue(any("fps" in e for e in cc.check(mutate(MOUTH, fps=0))))

    def test_zero_frames_fails(self):
        self.assertTrue(cc.check(mutate(MOUTH, frames=0)))


class CommandLine(unittest.TestCase):
    def run_tool(self, data, *flags):
        path = Path(tempfile.mkdtemp()) / "curve.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return subprocess.run([sys.executable, str(SKILL / "tools" / "check_curve.py"), str(path), *flags],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def test_good_exits_zero(self):
        done = self.run_tool(MOUTH)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("GOOD", done.stdout)

    def test_bad_exits_one(self):
        self.assertEqual(self.run_tool(mutate(MOUTH, frames=7)).returncode, 1)

    def test_metrics_flag_prints_json(self):
        done = self.run_tool(IDLE, "--metrics")
        self.assertEqual(done.returncode, 0)
        self.assertIn("blink_interval_s", done.stdout.splitlines()[-1])

    def test_missing_file_exits_two(self):
        done = subprocess.run([sys.executable, str(SKILL / "tools" / "check_curve.py"), "nope.json"],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
