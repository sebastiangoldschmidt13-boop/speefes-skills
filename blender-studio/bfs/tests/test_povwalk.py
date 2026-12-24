"""POV walk planner: steps follow the stride, surfaces are found, looks aim at targets, faults are named."""
import _env  # noqa: F401
import json
import math
import tempfile
import unittest
from pathlib import Path

from bfs import povwalk as pw


def plan(**kw):
    p = {"schema": pw.SCHEMA, "fps": 24, "seconds": 6.0, "seed": 1, "path": [[0, 0], [0, 10]], "eye": 1.6, "stride": 0.6,
         "speed": [[0, 0], [0.5, 0], [1.0, 1.0], [5.0, 1.0], [5.5, 0]], "surfaces": [{"surface": "water", "ellipse": [0, 3, 1, 1]}]}
    p.update(kw)
    return p


class Compile(unittest.TestCase):
    def test_frames_steps_and_surfaces(self):
        w = pw.compile_walk(plan())
        self.assertEqual(len(w["frame_data"]), 144)
        gaps = [b["t"] - a["t"] for a, b in zip(w["steps"], w["steps"][1:]) if not b.get("settle")]
        self.assertTrue(all(0.5 < g < 0.75 for g in gaps[1:-1]), gaps)        # 0.6 m at 1 m/s
        self.assertIn("water", {s["surface"] for s in w["steps"]})
        self.assertIn("carpet", {s["surface"] for s in w["steps"]})
        self.assertEqual([s["foot"] for s in w["steps"][:4]], ["L", "R", "L", "R"])
        self.assertEqual(pw.check(w)["exit"], 0)

    def test_standing_has_no_bob_walking_does(self):
        w = pw.compile_walk(plan())
        z_still = [f[2] for f in w["frame_data"][:10]]
        z_walk = [f[2] for f in w["frame_data"][40:100]]
        self.assertLess(max(z_still) - min(z_still), 0.01)
        self.assertGreater(max(z_walk) - min(z_walk), 0.015)

    def test_look_aims_at_target(self):
        w = pw.compile_walk(plan(looks=[{"t0": 2.0, "t1": 3.0, "target": [-3.0, 4.0, 1.6], "in": 0.3, "out": 0.3}]))
        x, y, z, yaw, pitch, roll = w["frame_data"][int(2.6 * 24)]
        want = math.degrees(math.atan2(3.0 + x, 4.0 - y))      # target to the left: positive yaw
        self.assertAlmostEqual(yaw, want, delta=2.0)

    def test_turns_are_rate_limited_unless_snap(self):
        def fastest(w):
            fd = w["frame_data"]
            return max(abs(b[3] - a[3]) * 24 for a, b in zip(fd, fd[1:]))
        fast = [{"t0": 2.0, "t1": 2.5, "yaw": 170, "in": 0.2, "out": 0.2}]
        w = pw.compile_walk(plan(looks=fast))
        self.assertLessEqual(fastest(w), pw.TURN_LIMIT_DEG_S + 1)
        self.assertEqual(pw.check(w)["exit"], 0)
        fast[0]["snap"] = True
        self.assertGreater(fastest(pw.compile_walk(plan(looks=fast))), pw.TURN_LIMIT_DEG_S * 1.5)

    def test_check_flags_a_whip_pan_in_a_hand_made_walk(self):
        w = pw.compile_walk(plan())
        w["frame_data"][50][3] += 30.0
        self.assertEqual(pw.check(w)["exit"], 1)

    def test_flicker_expands_into_shared_keys(self):
        w = pw.compile_walk(plan(lights=[{"objects": ["L1"], "keys": [[0, 1.0]], "flicker": {"t0": 1, "t1": 2, "rate": 10, "seed": 2}}]))
        keys = w["lights"][0]["keys"]
        self.assertGreater(len(keys), 5)
        self.assertTrue(all(0 <= v <= 1 for _, v in keys))
        self.assertEqual(keys[-1][1], 1.0)

    def test_breaths_and_gasps(self):
        w = pw.compile_walk(plan(breath=[[0, 3.0, 0.4]], gasps=[4.0]))
        kinds = [b["kind"] for b in w["breaths"]]
        self.assertIn("in", kinds)
        self.assertIn("gasp", kinds)


class Cli(unittest.TestCase):
    def test_plan_writes_once_and_bad_schema_exits_2(self):
        with tempfile.TemporaryDirectory() as t:
            pp = Path(t) / "p.json"
            pp.write_text(json.dumps(plan()))
            out = Path(t) / "w.json"
            self.assertEqual(pw.main(["plan", "--plan", str(pp), "--out", str(out)]), 0)
            self.assertEqual(pw.main(["plan", "--plan", str(pp), "--out", str(out)]), 2)
            pp.write_text(json.dumps({"schema": "x"}))
            self.assertEqual(pw.main(["plan", "--plan", str(pp), "--out", str(Path(t) / "w2.json")]), 2)


if __name__ == "__main__":
    unittest.main()
