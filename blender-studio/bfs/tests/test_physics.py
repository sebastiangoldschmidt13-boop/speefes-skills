"""Secondary motion (jiggle): the damped spring in bfs/physics.py, and the jiggle presets in data/jiggle."""

import math
import unittest

import _env  # noqa: F401

from bfs import physics

DATA = _env.CODE_ROOT / "data" / "jiggle"


class Spring(unittest.TestCase):
    def test_constant_target_settles_on_it(self):
        out = physics.follow([10.0] * 96, 24, 2.5, 0.25)
        self.assertAlmostEqual(out[-1], 10.0, delta=0.01)
        self.assertEqual(out[0], 10.0)                       # starts at rest on the first value: no jump at frame 0

    def test_zeta_sets_overshoot(self):
        step = [0.0] + [10.0] * 95
        low = physics.overshoot_ratio(step, physics.follow(step, 24, 2.5, 0.1))
        mid = physics.overshoot_ratio(step, physics.follow(step, 24, 2.5, 0.3))
        high = physics.overshoot_ratio(step, physics.follow(step, 24, 2.5, 0.6))
        crit = physics.overshoot_ratio(step, physics.follow(step, 24, 2.5, 1.0))
        self.assertGreater(low, 0.3)                         # lightly damped: a clear wobble past the target
        self.assertGreater(low, mid)
        self.assertGreater(mid, high)
        self.assertLess(crit, 0.01)                          # critically damped: no overshoot

    def test_lags_a_moving_target(self):
        target = [10.0 * math.sin(2 * math.pi * 1.0 * n / 24) for n in range(48)]
        out = physics.follow(target, 24, 2.5, 0.25)
        _, target_peak = physics.peak(target)
        _, response_peak = physics.peak(out)
        self.assertGreaterEqual(response_peak, target_peak)  # the response peaks later than the target

    def test_limit_clamps_the_response(self):
        out = physics.follow([100.0] * 96, 24, 2.5, 0.25, limit_deg=10.0)
        self.assertLessEqual(max(abs(v) for v in out), 10.0 + 1e-9)
        self.assertAlmostEqual(max(out), 10.0, delta=1e-9)

    def test_gain_scales_the_target(self):
        full = physics.follow([10.0] * 96, 24, 2.5, 0.25, gain=1.0)
        half = physics.follow([10.0] * 96, 24, 2.5, 0.25, gain=0.5)
        self.assertAlmostEqual(half[-1], 0.5 * full[-1], delta=0.01)

    def test_undamped_stays_bounded_at_the_top_frequency(self):
        target = [5.0 * math.sin(2 * math.pi * 0.7 * n / 24) for n in range(240)]
        out = physics.follow(target, 24, 6.0, 0.0, limit_deg=1000.0)
        self.assertTrue(all(math.isfinite(v) for v in out))
        self.assertLess(max(abs(v) for v in out), 100.0)

    def test_empty_target_gives_empty_response(self):
        self.assertEqual(physics.follow([], 24, 2.0, 0.3), [])

    def test_too_fast_a_spring_for_the_frame_rate_is_refused(self):
        with self.assertRaises(physics.JiggleError):
            physics.follow([0.0, 1.0], 1, 2.0, 0.2)          # 2 Hz at 1 fps with 8 substeps is not stable

    def test_peak_and_overshoot_helpers(self):
        self.assertEqual(physics.peak([]), (0.0, 0))
        self.assertEqual(physics.peak([1.0, -3.0, 2.0]), (3.0, 1))
        self.assertEqual(physics.overshoot_ratio([0.0, 10.0], [0.0, 10.0]), 0.0)
        self.assertAlmostEqual(physics.overshoot_ratio([0.0, 10.0], [0.0, 12.0]), 0.2)


class Presets(unittest.TestCase):
    def test_every_shipped_preset_loads(self):
        files = sorted(DATA.glob("*.json"))
        self.assertGreaterEqual(len(files), 7)
        for path in files:
            preset = physics.load_preset(path)
            self.assertEqual(preset["id"], path.stem)

    def test_bad_values_are_refused(self):
        good = {"schema": "bs.jiggle.v1", "id": "x", "freq_hz": 2.0, "zeta": 0.3, "gain": 1.0, "limit_deg": 10}
        physics.validate(dict(good))
        for key, bad in (("freq_hz", 9.0), ("zeta", 2.0), ("gain", 3.0), ("limit_deg", 0.0), ("schema", "bs.other.v1")):
            broken = dict(good)
            broken[key] = bad
            with self.assertRaises(physics.JiggleError, msg=key):
                physics.validate(broken)
        missing = dict(good)
        del missing["zeta"]
        with self.assertRaises(physics.JiggleError):
            physics.validate(missing)


if __name__ == "__main__":
    unittest.main()
