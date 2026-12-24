"""Layered textures from physical masks: tileable, deterministic, layers go where their rules say, maps are valid PBR data."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from bfs import texstack as ts


def seam_ok(a):
    """A tileable field has no more jump across the wrap seam than between ordinary neighbours."""
    ordinary = float(np.abs(np.diff(a, axis=1)).mean()) + 1e-9
    seam_x = float(np.abs(a[:, 0] - a[:, -1]).mean())
    ordinary_y = float(np.abs(np.diff(a, axis=0)).mean()) + 1e-9
    seam_y = float(np.abs(a[0] - a[-1]).mean())
    return seam_x < 3.0 * ordinary and seam_y < 3.0 * ordinary_y


class Fields(unittest.TestCase):
    def test_value_noise_is_in_range_deterministic_and_tileable(self):
        a = ts.value_noise(128, 4, 1)
        self.assertGreaterEqual(float(a.min()), 0.0)
        self.assertLessEqual(float(a.max()), 1.0)
        self.assertTrue(np.array_equal(a, ts.value_noise(128, 4, 1)))
        self.assertFalse(np.array_equal(a, ts.value_noise(128, 4, 2)))
        self.assertTrue(seam_ok(a))

    def test_streak_noise_changes_slowly_down_and_fast_across(self):
        a = ts.value_noise(128, (2, 24), 3, octaves=1)
        self.assertGreater(float(np.abs(np.diff(a, axis=1)).mean()), 3 * float(np.abs(np.diff(a, axis=0)).mean()))
        self.assertTrue(seam_ok(a))

    def test_voronoi_distance_is_tileable_and_values_are_per_cell(self):
        d, v = ts.voronoi(128, 8, 1)
        self.assertGreaterEqual(float(d.min()), 0.0)
        self.assertLess(float(d.max()), 1.5)
        self.assertTrue(seam_ok(d))
        self.assertLessEqual(len(np.unique(v)), 64)

    def test_stamps_cover_part_of_the_tile_and_later_ones_lie_over_earlier(self):
        tone, h, cover = ts.stamps(128, 80, [0.05, 0.1], 0.4, 1)
        self.assertTrue(0.05 < cover.mean() < 0.9)
        self.assertTrue(np.all(h[cover == 0] == 0))
        self.assertTrue(np.array_equal(ts.stamps(128, 80, [0.05, 0.1], 0.4, 1)[2], cover))
        self.assertTrue(((tone >= 0) & (tone <= 1)).all())

    def test_blur_keeps_the_mean_and_smooths(self):
        a = ts.value_noise(64, 16, 5, octaves=1)
        b = ts.blur(a, 3.0)
        self.assertAlmostEqual(float(a.mean()), float(b.mean()), places=6)
        self.assertLess(float(b.std()), float(a.std()))


class Physics(unittest.TestCase):
    def test_thermal_erosion_conserves_mass_and_lowers_the_steepest_slope(self):
        h = np.zeros((64, 64))
        h[20:44, 20:44] = 1.0                                              # a steep-sided plateau
        e = ts.thermal_erosion(h, iterations=40, talus=0.05)
        self.assertAlmostEqual(float(h.sum()), float(e.sum()), places=6)
        self.assertLess(float(np.abs(np.diff(e, axis=1)).max()), float(np.abs(np.diff(h, axis=1)).max()))
        self.assertGreater(float(e.min()), -1e-9)

    def test_flat_ground_does_not_erode(self):
        h = np.full((32, 32), 0.4)
        self.assertTrue(np.allclose(ts.thermal_erosion(h, 10, 0.01), h))

    def test_water_collects_in_a_pit_and_not_on_a_ridge(self):
        yy, xx = np.mgrid[0:64, 0:64]
        h = np.zeros((64, 64))
        h += np.exp(-((xx - 20) ** 2 + (yy - 32) ** 2) / 30.0) * -1.0        # a pit at x=20
        h += np.exp(-((xx - 44) ** 2 + (yy - 32) ** 2) / 30.0) * 1.0         # a bump at x=44
        w = ts.wetness(h - h.min(), sigma=8.0)
        self.assertGreater(float(w[32, 20]), float(w[32, 44]) + 0.2)

    def test_curvature_is_positive_on_a_bump_and_negative_in_a_pit(self):
        yy, xx = np.mgrid[0:64, 0:64]
        h = np.exp(-((xx - 32) ** 2 + (yy - 32) ** 2) / 40.0)
        c = ts.curvature(h, 1.0)
        self.assertGreater(float(c[32, 32]), 0.3)
        self.assertLess(float(ts.curvature(-h, 1.0)[32, 32]), -0.3)

    def test_normals_are_unit_flat_height_points_straight_up_and_a_slope_tilts(self):
        n = ts.normals(np.full((32, 32), 0.5))
        self.assertTrue(np.allclose(n, [0, 0, 1], atol=1e-9))
        ramp = np.tile(np.linspace(0, 0.4, 32), (32, 1))
        n2 = ts.normals(ramp)
        self.assertTrue(np.allclose(np.linalg.norm(n2, axis=-1), 1.0))
        self.assertLess(float(n2[16, 16, 0]), -0.01)                           # rising to the right: the normal leans left


class Masks(unittest.TestCase):
    def setUp(self):
        self.ctx = ts.context(96, 1, {"scale": 3, "wrap": True})

    def test_rules_are_in_range_and_unknown_rules_are_refused(self):
        for rule in ("all", "concave", "convex", "wet", "up", "slope", {"rule": "noise", "scale": 5}, {"rule": "height", "lo": 0.3, "hi": 0.6}):
            m = ts.mask_from(rule, self.ctx)
            self.assertEqual(m.shape, (96, 96))
            self.assertGreaterEqual(float(m.min()), 0.0)
            self.assertLessEqual(float(m.max()), 1.0)
        with self.assertRaises(ts.TexError):
            ts.mask_from("nonsense", self.ctx)

    def test_products_invert_and_max_combine(self):
        a, b = ts.mask_from("concave", self.ctx), ts.mask_from("up", self.ctx)
        self.assertTrue(np.allclose(ts.mask_from({"mul": ["concave", "up"]}, self.ctx), a * b))
        self.assertTrue(np.allclose(ts.mask_from({"invert": "up"}, self.ctx), 1 - b))
        self.assertTrue(np.allclose(ts.mask_from({"max": ["concave", "up"]}, self.ctx), np.maximum(a, b)))

    def test_up_faces_the_sky_at_the_top_of_a_wrapped_tile(self):
        up = self.ctx["up"]
        self.assertGreater(float(up[:5].mean()), 0.9)
        self.assertLess(float(up[-5:].mean()), 0.1)

    def test_wrap_u_puts_the_sky_at_a_quarter_round_for_a_log(self):
        ctx = ts.context(96, 1, {"scale": 3, "wrap": "u"})
        up = ctx["up"]
        self.assertGreater(float(up[:, 22:26].mean()), 0.98)                       # u = 0.25 faces up
        self.assertLess(float(up[:, 70:74].mean()), 0.05)                          # u = 0.75 faces the ground
        self.assertTrue(np.allclose(up[0], up[50]))                                 # the same all along the log


def recipe(**over):
    r = {"schema": ts.SCHEMA, "id": "t", "macro": {"scale": 3}, "blend_depth": 0.1,
         "layers": [{"name": "base", "albedo": [[0, "#3a3a3a"], [1, "#707070"]], "roughness": [0.7, 0.9]},
                    {"name": "moss", "albedo": [[0, "#3b4a1a"], [1, "#6b7f1f"]], "roughness": [0.8, 0.95], "height": 0.8, "strength": 1.0,
                     "mask": {"rule": "up", "lo": 0.5, "hi": 0.8}}]}
    r.update(over)
    return r


class Stack(unittest.TestCase):
    def test_layer_weights_sum_to_one_and_the_masked_layer_appears_only_where_its_mask_is_on(self):
        m = ts.bake(recipe(macro={"scale": 3, "wrap": True}), 96, 1)
        self.assertTrue(np.allclose(m["weights"].sum(axis=0), 1.0))
        up = m["context"]["up"]
        top, bottom = m["weights"][1][up > 0.95], m["weights"][1][up < 0.05]
        self.assertGreater(float(top.mean()), 0.5)
        self.assertLess(float(bottom.mean()), 0.05)

    def test_a_base_layer_alone_gives_a_valid_albedo(self):
        r = recipe()
        r["layers"] = r["layers"][:1]
        m = ts.bake(r, 64, 2)
        self.assertTrue(np.allclose(m["weights"][0], 1.0))
        lum = float((m["albedo"] * [0.2126, 0.7152, 0.0722]).sum(axis=-1).mean())
        self.assertTrue(0.02 < lum < 0.9)

    def test_maps_have_valid_ranges_and_shapes(self):
        m = ts.bake(recipe(), 64, 3)
        self.assertEqual(m["albedo"].shape, (64, 64, 3))
        self.assertEqual(m["normal"].shape, (64, 64, 3))
        self.assertTrue(np.allclose(np.linalg.norm(m["normal"], axis=-1), 1.0))
        self.assertGreaterEqual(float(m["roughness"].min()), 0.04)
        self.assertLessEqual(float(m["roughness"].max()), 1.0)
        for k in ("height", "ao"):
            self.assertTrue(0.0 <= float(m[k].min()) and float(m[k].max()) <= 1.0)

    def test_the_same_seed_bakes_the_same_maps_and_a_new_seed_a_new_one(self):
        a, b, c = ts.bake(recipe(), 64, 1), ts.bake(recipe(), 64, 1), ts.bake(recipe(), 64, 2)
        self.assertTrue(np.array_equal(a["albedo"], b["albedo"]))
        self.assertFalse(np.array_equal(a["albedo"], c["albedo"]))

    def test_wet_darkening_makes_wet_places_darker_and_glossier(self):
        dry = ts.bake(recipe(wet_darkening=0.0), 64, 4)
        wet = ts.bake(recipe(wet_darkening=1.0), 64, 4)
        self.assertLess(float(wet["albedo"].mean()), float(dry["albedo"].mean()))
        self.assertLess(float(wet["roughness"].mean()), float(dry["roughness"].mean()))

    def test_height_blend_gives_a_sharper_transition_than_a_plain_mix(self):
        sharp = ts.bake(recipe(blend_depth=0.03, macro={"scale": 3, "wrap": True}), 96, 1)["weights"][1]
        soft = ts.bake(recipe(blend_depth=0.5, macro={"scale": 3, "wrap": True}), 96, 1)["weights"][1]
        inbetween = lambda w: float(((w > 0.1) & (w < 0.9)).mean())
        self.assertLess(inbetween(sharp), inbetween(soft))

    def test_a_stamped_layer_lives_only_where_its_shapes_are(self):
        r = recipe()
        r["layers"][1] = {"name": "leaves", "albedo": [[0, "#6a3a1c"], [1, "#a2602a"]], "roughness": [0.6, 0.8], "height": 0.9, "strength": 1.0,
                          "stamps": {"kind": "leaf", "count": 40, "length": [0.08, 0.14], "aspect": 0.4}}
        m = ts.bake(r, 96, 1)
        _, _, cover = ts.stamps(96, 40, [0.08, 0.14], 0.4, 1 + 400 + 1)
        self.assertLess(float(m["weights"][1][cover == 0].max()), 1e-6)
        self.assertGreater(float(m["weights"][1][cover > 0].mean()), 0.3)


class Recipes(unittest.TestCase):
    def test_every_house_recipe_is_valid_and_bakes_to_a_plausible_albedo(self):
        names = ts.list_recipes()
        self.assertTrue({"beech_bark", "forest_mud", "leaf_litter_slope"} <= set(names))
        for n in names:
            r = ts.load_recipe(n)
            m = ts.bake(r, 96, 1)
            lum = float((m["albedo"] * [0.2126, 0.7152, 0.0722]).sum(axis=-1).mean())
            self.assertTrue(0.02 < lum < 0.9, f"{n}: mean albedo luminance {lum:.3f} is outside what natural dielectrics reach")
            self.assertTrue(np.allclose(m["weights"].sum(axis=0), 1.0), n)

    def test_bad_recipes_are_refused_with_a_reason(self):
        with self.assertRaises(ts.TexError):
            ts.validate({"schema": "x"})
        with self.assertRaises(ts.TexError):
            ts.validate(recipe(layers=[]))
        bad = recipe()
        bad["layers"][0]["albedo"] = [[1.5, "#ffffff"]]
        with self.assertRaises(ts.TexError):
            ts.validate(bad)
        dup = recipe()
        dup["layers"][1]["name"] = "base"
        with self.assertRaises(ts.TexError):
            ts.validate(dup)
        with self.assertRaises(ts.TexError):
            ts.load_recipe("no_such_recipe")


class Files(unittest.TestCase):
    def test_write_maps_makes_five_pngs_and_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            maps = ts.bake(recipe(), 48, 1)
            files = ts.write_maps(maps, d, "t")
            self.assertEqual(set(files), set(ts.MAPS))
            self.assertTrue(all(Path(p).exists() for p in files.values()))
            with self.assertRaises(ts.TexError):
                ts.write_maps(maps, d, "t")
            from PIL import Image
            n = np.asarray(Image.open(files["normal"]).convert("RGB"), dtype=float) / 255 * 2 - 1
            self.assertGreater(float(n[..., 2].mean()), 0.5)                       # mostly pointing out of the surface

    def test_cli_lists_bakes_and_reports_errors(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ts.main(["--list"]), 0)
            (Path(d) / "r.json").write_text(json.dumps(recipe()), encoding="utf-8")
            self.assertEqual(ts.main([str(Path(d) / "r.json"), "--out", str(Path(d) / "o"), "--size", "32"]), 0)
            self.assertEqual(ts.main([str(Path(d) / "r.json"), "--out", str(Path(d) / "o"), "--size", "32"]), 2)       # files exist
            self.assertEqual(ts.main(["nope", "--out", str(Path(d) / "p")]), 2)
            self.assertEqual(ts.main([]), 2)


if __name__ == "__main__":
    unittest.main()
