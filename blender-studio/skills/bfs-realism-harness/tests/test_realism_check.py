"""Tests for realism_check.py. Standard library only.

Run:  python -m unittest discover -s skills\\bfs-realism-harness\\tests -v   (from the repo root)
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "tools"))
import realism_check as rc  # noqa: E402

TIERS = rc.load_tiers()

GOOD_HUMAN = {"walk_speed_mps": 1.4, "foot_slide_m": 0.004, "loop_closure_m": 0.002, "jaw_sync_ms": 20,
              "blink_interval_s": 4.0, "blink_duration_ms": 200, "breath_rate_hz": 0.25,
              "step_cadence_error_pct": 5, "head_yaw_speed_walk_dps": 40}


def status_of(report, metric):
    return next(r["status"] for r in report["results"] if r["metric"] == metric)


class Bands(unittest.TestCase):
    def test_max_band(self):
        lim = {"pass": 0.01, "warn": 0.03}
        self.assertEqual(rc.band("max", lim, 0.01), "pass")
        self.assertEqual(rc.band("max", lim, 0.02), "warn")
        self.assertEqual(rc.band("max", lim, 0.031), "fail")

    def test_abs_max_ignores_sign(self):
        lim = {"pass": 40, "warn": 80}
        self.assertEqual(rc.band("abs_max", lim, -30), "pass")
        self.assertEqual(rc.band("abs_max", lim, -70), "warn")
        self.assertEqual(rc.band("abs_max", lim, -90), "fail")

    def test_range_band(self):
        lim = {"pass": [1.2, 1.6], "warn": [0.9, 2.0]}
        self.assertEqual(rc.band("range", lim, 1.4), "pass")
        self.assertEqual(rc.band("range", lim, 1.0), "warn")
        self.assertEqual(rc.band("range", lim, 3.0), "fail")


class TiersFile(unittest.TestCase):
    def test_three_tiers_each_with_all_metrics(self):
        self.assertEqual(set(TIERS["tiers"]), {"stylised", "realistic"})
        names = set(TIERS["units"])
        for name, tier in TIERS["tiers"].items():
            self.assertEqual(set(tier["metrics"]), names, name)

    def test_every_threshold_carries_its_basis_and_is_marked_unverified(self):
        for name, tier in TIERS["tiers"].items():
            for metric, d in tier["metrics"].items():
                self.assertTrue(any(w in d["basis"] for w in ("unverified", "secondary", "sourced", "human band")),
                                f"{name}.{metric} has no stated basis")

    def test_warn_band_contains_pass_band(self):
        for name, tier in TIERS["tiers"].items():
            for metric, d in tier["metrics"].items():
                if d["kind"] == "range":
                    self.assertLessEqual(d["warn"][0], d["pass"][0], f"{name}.{metric}")
                    self.assertGreaterEqual(d["warn"][1], d["pass"][1], f"{name}.{metric}")
                else:
                    self.assertGreaterEqual(d["warn"], d["pass"], f"{name}.{metric}")

    def test_realistic_is_stricter_than_stylised(self):
        h, b = TIERS["tiers"]["realistic"]["metrics"], TIERS["tiers"]["stylised"]["metrics"]
        for metric in ("foot_slide_m", "loop_closure_m", "step_cadence_error_pct"):
            self.assertLess(h[metric]["pass"], b[metric]["pass"], metric)


class SourcedValues(unittest.TestCase):
    """The human tier carries the values Research/Realism-Facts.md gave, with the sign rule for lip sync."""

    def test_human_walk_range_is_the_sourced_one(self):
        self.assertEqual(TIERS["tiers"]["realistic"]["metrics"]["walk_speed_mps"]["pass"], [1.1, 1.65])

    def test_human_breath_is_12_to_18_a_minute(self):
        self.assertEqual(TIERS["tiers"]["realistic"]["metrics"]["breath_rate_hz"]["pass"], [0.2, 0.3])

    def test_jaw_sync_is_signed_early_sound_is_positive(self):
        lim = TIERS["tiers"]["realistic"]["metrics"]["jaw_sync_ms"]
        self.assertEqual(lim["pass"], [-60, 40])
        report = rc.check(TIERS, "realistic", {"jaw_sync_ms": -50})
        self.assertEqual(status_of(report, "jaw_sync_ms"), "pass")
        self.assertEqual(status_of(rc.check(TIERS, "realistic", {"jaw_sync_ms": 100}), "jaw_sync_ms"), "fail")
        self.assertEqual(status_of(rc.check(TIERS, "realistic", {"jaw_sync_ms": -100}), "jaw_sync_ms"), "warn")

    def test_foot_slide_limits_are_below_the_detection_threshold_of_21_mm(self):
        lim = TIERS["tiers"]["realistic"]["metrics"]["foot_slide_m"]
        self.assertLess(lim["warn"], 0.0295)
        self.assertIn("21 mm", lim["basis"])
        self.assertIn("house values", lim["basis"])

    def test_every_secondary_basis_says_so(self):
        for tier in TIERS["tiers"].values():
            for d in tier["metrics"].values():
                if "Realism-Facts" in d["basis"]:
                    self.assertTrue(any(w in d["basis"] for w in ("secondary", "sourced", "unverified")))


class Aliases(unittest.TestCase):
    def test_old_and_loose_names_map_to_the_tier(self):
        for alias, tier in (("human", "realistic"), ("blocky", "stylised"), ("grounded", "realistic"),
                            ("Realistic", "realistic")):
            self.assertEqual(rc.canonical_tier(alias), tier, alias)

    def test_check_accepts_an_alias(self):
        self.assertEqual(rc.check(TIERS, "human", GOOD_HUMAN)["tier"], "realistic")


class CheckHuman(unittest.TestCase):
    def test_clean_numbers_pass(self):
        report = rc.check(TIERS, "realistic", GOOD_HUMAN)
        self.assertEqual(report["overall"], "pass")

    def test_foot_slide_fails(self):
        data = dict(GOOD_HUMAN, foot_slide_m=0.2)
        report = rc.check(TIERS, "realistic", data)
        self.assertEqual(report["overall"], "fail")
        self.assertEqual(status_of(report, "foot_slide_m"), "fail")

    def test_a_warn_is_not_a_fail(self):
        data = dict(GOOD_HUMAN, jaw_sync_ms=44)
        report = rc.check(TIERS, "realistic", data)
        self.assertEqual(report["overall"], "warn")

    def test_missing_metric_is_not_measured_never_a_pass(self):
        report = rc.check(TIERS, "realistic", {"foot_slide_m": 0.001})
        self.assertEqual(status_of(report, "jaw_sync_ms"), "not measured")
        self.assertEqual(report["overall"], "pass")

    def test_nothing_measured(self):
        self.assertEqual(rc.check(TIERS, "realistic", {"metrics": {}})["overall"], "nothing measured")

    def test_unknown_metric_is_reported_not_checked(self):
        report = rc.check(TIERS, "realistic", dict(GOOD_HUMAN, arm_swing_deg=30))
        self.assertEqual(report["not_checked"], ["arm_swing_deg"])

    def test_non_number_fails(self):
        for bad in ("fast", True, None, float("nan")):
            report = rc.check(TIERS, "realistic", dict(GOOD_HUMAN, foot_slide_m=bad))
            self.assertEqual(status_of(report, "foot_slide_m"), "fail", repr(bad))

    def test_nested_metrics_key(self):
        report = rc.check(TIERS, "realistic", {"metrics": GOOD_HUMAN, "note": "x"})
        self.assertEqual(report["overall"], "pass")

    def test_unknown_tier_raises(self):
        with self.assertRaises(ValueError):
            rc.check(TIERS, "cartoon", GOOD_HUMAN)

    def test_blocky_walk_speed_accepts_roblox_scale(self):
        self.assertEqual(status_of(rc.check(TIERS, "stylised", {"walk_speed_mps": 4.48}), "walk_speed_mps"), "pass")
        self.assertEqual(status_of(rc.check(TIERS, "realistic", {"walk_speed_mps": 4.48}), "walk_speed_mps"), "fail")


if __name__ == "__main__":
    unittest.main()
