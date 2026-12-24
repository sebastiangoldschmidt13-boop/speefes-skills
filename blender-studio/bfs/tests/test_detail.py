"""Tests for bfs.detail: the preset file, keyword matching, the periodic fields, the mean-1 multiplier, and the judging of
measured numbers. Pure Python and numpy; no Blender runs here. The Blender proof is the real-file check (skill
bfs-detail-texture)."""

import json
import tempfile
import unittest
from pathlib import Path

from _env import TempRootsCase  # noqa: F401  (sets temp roots for anything that reads them)

import numpy as np

from bfs import detail as D


class PresetFile(unittest.TestCase):
    def test_the_shipped_presets_load_and_cover_every_kind(self):
        presets = D.load_presets()
        kinds = {spec["kind"] for spec in presets["presets"].values()}
        self.assertEqual(kinds, set(D.KINDS))

    def test_tolerances_are_within_the_limit(self):
        for spec in D.load_presets()["presets"].values():
            self.assertLessEqual(spec["tolerance"], D.COLOUR_TOLERANCE)
            self.assertLessEqual(spec["colour_amp"], 0.5)

    def test_bad_presets_are_refused(self):
        good = D.load_presets()
        bad_kind = json.loads(json.dumps(good))
        bad_kind["presets"]["cloth-weave"]["kind"] = "lava"
        with self.assertRaises(D.DetailError):
            D.validate_presets(bad_kind)
        loose = json.loads(json.dumps(good))
        loose["presets"]["stone"]["tolerance"] = 0.2
        with self.assertRaises(D.DetailError):
            D.validate_presets(loose)
        with self.assertRaises(D.DetailError):
            D.validate_presets({"schema": "other", "presets": {}})

    def test_a_missing_file_is_reported(self):
        with self.assertRaises(D.DetailError):
            D.load_presets(Path(tempfile.gettempdir()) / "no-such-detail-presets.json")


class Matching(unittest.TestCase):
    def setUp(self):
        self.presets = D.load_presets()

    def test_names_pick_their_preset(self):
        self.assertEqual(D.choose("Floor_Stone", self.presets), "stone")
        self.assertEqual(D.choose("ACC_cape_mat_mat", self.presets), "cloth-weave")
        self.assertEqual(D.choose("CHR-001_skin-over", self.presets), "skin-fine")
        self.assertEqual(D.choose("Metal_Sword", self.presets), "metal-brushed")

    def test_no_keyword_gives_none(self):
        self.assertIsNone(D.choose("Lamp", self.presets))

    def test_the_longest_keyword_wins(self):
        presets = json.loads(json.dumps(self.presets))
        presets["presets"]["wood-grain"]["keywords"].append("oak")
        self.assertEqual(D.choose("old oak door", presets), "wood-grain")   # 'oak' is the only hit
        presets["presets"]["stone"]["keywords"].append("old oak door")
        self.assertEqual(D.choose("old oak door", presets), "stone")        # the longer keyword wins


class Fields(unittest.TestCase):
    def test_every_kind_gives_a_field_in_0_to_1(self):
        for kind in D.KINDS:
            f = D.field(kind, 64, 3, 6)
            self.assertEqual(f.shape, (64, 64), kind)
            self.assertGreaterEqual(float(f.min()), 0.0, kind)
            self.assertLessEqual(float(f.max()), 1.0 + 1e-12, kind)

    def test_fields_are_deterministic_for_a_seed(self):
        a = D.field("grain", 48, 9, 5)
        b = D.field("grain", 48, 9, 5)
        c = D.field("grain", 48, 10, 5)
        self.assertTrue(np.array_equal(a, b))
        self.assertFalse(np.array_equal(a, c))

    def test_fields_tile_without_a_seam(self):
        f = D.field("stone", 64, 4, 6)
        self.assertLess(abs(float(f[:, 0].mean() - f[:, -1].mean())), 0.2)
        self.assertLess(abs(float(f[0, :].mean() - f[-1, :].mean())), 0.2)

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(D.DetailError):
            D.field("lava", 16, 1, 4)

    def test_multiplier_has_mean_exactly_one_and_stays_within_its_amplitude(self):
        for kind in D.KINDS:
            f = D.field(kind, 64, 2, 6)
            m = D.multiplier(f, 0.08)
            self.assertAlmostEqual(float(m.mean()), 1.0, places=9, msg=kind)
            self.assertLessEqual(float(np.abs(m - 1.0).max()), 0.08 + 1e-9, kind)

    def test_zero_amplitude_is_no_change(self):
        m = D.multiplier(D.field("skin", 32, 1, 3), 0.0)
        self.assertTrue(np.allclose(m, 1.0))

    def test_flat_field_gives_ones(self):
        self.assertTrue(np.allclose(D.multiplier(np.full((8, 8), 0.4), 0.2), 1.0))


class Judging(unittest.TestCase):
    def mat(self, name, mean=1.0, preset="stone", detail=True, flat=False, tol=0.03):
        return {"name": name, "preset": preset, "mean_multiplier": mean, "min_multiplier": mean - 0.05,
                "max_multiplier": mean + 0.05, "tolerance": tol, "detail": detail, "flat": flat}

    def test_good_detail_passes(self):
        verdict = D.judge({"materials": [self.mat("Floor_Stone", mean=1.001)]})
        self.assertTrue(verdict["ok"])

    def test_colour_moved_beyond_tolerance_fails(self):
        verdict = D.judge({"materials": [self.mat("Floor_Stone", mean=1.05)]})
        self.assertFalse(verdict["ok"])
        self.assertTrue(any(c["check"] == "colour" and not c["ok"] for c in verdict["checks"]))

    def test_flat_material_fails(self):
        verdict = D.judge({"materials": [self.mat("Wall", detail=False, flat=True)]})
        self.assertFalse(verdict["ok"])
        self.assertTrue(any(c["check"] == "flat" and not c["ok"] for c in verdict["checks"]))

    def test_skipped_materials_are_listed_not_failed(self):
        verdict = D.judge({"materials": [self.mat("Lamp", preset=None, detail=False, flat=False),
                                         self.mat("Floor_Stone")]})
        self.assertTrue(verdict["ok"])
        self.assertEqual(verdict["skipped"], ["Lamp"])
        self.assertTrue(verdict["not_checked"])

    def test_nothing_to_judge_is_not_ok(self):
        self.assertFalse(D.judge({"materials": []})["ok"])
        self.assertFalse(D.judge({"materials": [self.mat("Lamp", preset=None)]})["ok"])

    def test_apply_refuses_an_unknown_preset_before_blender_runs(self):
        with self.assertRaises(D.DetailError):
            D.validate_presets({"schema": D.PRESETS_SCHEMA, "presets": {"x": {"kind": "weave", "keywords": []}}})


if __name__ == "__main__":
    unittest.main()
