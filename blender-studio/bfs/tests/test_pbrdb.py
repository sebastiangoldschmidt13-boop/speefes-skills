"""The material database and checker: ranges are sane, wet is darker and glossier, bad materials are named."""
import _env  # noqa: F401
import unittest

from bfs import pbrdb as pb


class Database(unittest.TestCase):
    def test_every_material_is_complete_and_its_mid_albedo_lies_in_its_range(self):
        lim = pb.load()["limits"]
        for m in pb.load()["materials"]:
            self.assertIn(m["kind"], ("dielectric", "metal"), m["id"])
            lo, hi = m["albedo_range"]
            self.assertLessEqual(lo, hi, m["id"])
            y = pb.luminance(pb.hex_to_linear(m["albedo_hex"]))
            if m["kind"] == "dielectric" and not m.get("transmission"):
                self.assertGreaterEqual(y, lo, m["id"])                     # the mid colour lies inside its own range, no slack
                self.assertLessEqual(y, hi, m["id"])
                self.assertGreaterEqual(lo, 0.0)
                self.assertLessEqual(hi, lim["dielectric_albedo_max"] + 0.0001, m["id"])
            self.assertEqual(len(m["roughness"]), 2)
            self.assertTrue(0.0 <= m["roughness"][0] <= m["roughness"][1] <= 1.0, m["id"])
            self.assertTrue(lim["ior_min"] <= m["ior"] <= lim["ior_max"], m["id"])
        self.assertEqual(len(pb.ids()), len(set(pb.ids())))

    def test_unknown_ids_are_refused_with_the_known_list(self):
        with self.assertRaises(pb.PbrError) as ctx:
            pb.get("unobtainium")
        self.assertIn("bark_beech", str(ctx.exception))

    def test_snow_is_the_brightest_and_rubber_among_the_darkest(self):
        ys = {m: pb.luminance(pb.linear_albedo(m)) for m in pb.ids() if pb.get(m)["kind"] == "dielectric" and not pb.get(m).get("transmission")}
        self.assertEqual(max(ys, key=ys.get), "snow_fresh")
        self.assertLess(ys["rubber_black"], ys["soil_dry"])
        self.assertLess(ys["mud_wet"], ys["soil_dry"])


class Helpers(unittest.TestCase):
    def test_wet_is_darker_and_glossier(self):
        dry, wet = pb.principled_inputs("soil_dry"), pb.principled_inputs("soil_dry", 1.0)
        self.assertLess(pb.luminance(wet["Base Color"]), pb.luminance(dry["Base Color"]) * 0.6)
        self.assertLess(wet["Roughness"], dry["Roughness"])
        metal = pb.principled_inputs("steel_bare", 1.0)
        self.assertEqual(metal["Base Color"], pb.principled_inputs("steel_bare")["Base Color"])        # wetting a metal does not darken it
        self.assertEqual(metal["Metallic"], 1.0)

    def test_the_inputs_name_glass_coat_and_transmission(self):
        self.assertEqual(pb.principled_inputs("glass_clear")["Transmission Weight"], 1.0)
        self.assertEqual(pb.principled_inputs("paint_yellow_gloss")["Coat Weight"], 1.0)
        self.assertEqual(pb.principled_inputs("water")["Roughness"], 0.0)

    def test_fresnel_reflectance_at_normal_incidence(self):
        self.assertAlmostEqual(pb.f0_from_ior(1.5), 0.04, places=3)
        self.assertAlmostEqual(pb.f0_from_ior(1.333), 0.02, places=3)

    def test_the_nearest_material_to_a_colour(self):
        self.assertEqual(pb.nearest(pb.hex_to_linear("#2b2320"), among={"soil_dry", "mud_wet", "snow_fresh"}), "mud_wet")
        self.assertEqual(pb.nearest(pb.hex_to_linear("#e0e2e4")), "snow_fresh")


class Checker(unittest.TestCase):
    def row(self, **kw):
        base = {"name": "m", "base_color": [0.2, 0.15, 0.1], "roughness": 0.7, "metallic": 0.0, "ior": 1.5, "transmission": 0.0, "emission": 0.0}
        base.update(kw)
        return base

    def test_a_sane_material_has_no_problem(self):
        self.assertEqual(pb.check_row(self.row()), [])

    def test_too_dark_too_white_and_blown_are_named(self):
        self.assertTrue(any("darker than any natural surface" in p for p in pb.check_row(self.row(base_color=[0.002, 0.002, 0.002]))))
        self.assertTrue(any("brighter than fresh snow" in p for p in pb.check_row(self.row(base_color=[0.95, 0.95, 0.95]))))
        self.assertTrue(any("pure white" in p for p in pb.check_row(self.row(base_color=[0.99, 0.5, 0.5]))))

    def test_a_mirror_a_half_metal_a_dark_metal_and_emission_are_named(self):
        self.assertTrue(any("mirror" in p for p in pb.check_row(self.row(roughness=0.0))))
        self.assertEqual(pb.check_row(self.row(roughness=0.0, transmission=1.0)), [])                 # glass may be smooth
        self.assertTrue(any("neither a metal nor a dielectric" in p for p in pb.check_row(self.row(metallic=0.5))))
        self.assertTrue(any("metal" in p for p in pb.check_row(self.row(metallic=1.0, base_color=[0.02, 0.02, 0.02]))))
        self.assertTrue(any("emission" in p for p in pb.check_row(self.row(emission=2.0))))

    def test_a_textured_colour_is_not_judged_but_its_roughness_is(self):
        rows = [self.row(base_color=None, textured=True, roughness=0.0)]
        report = pb.check_scene(rows)
        self.assertEqual(len(report["problems"]), 1)
        self.assertIn("mirror", report["problems"][0])
        self.assertFalse(report["clean"])
        self.assertTrue(pb.check_scene([self.row()])["clean"])


if __name__ == "__main__":
    unittest.main()
