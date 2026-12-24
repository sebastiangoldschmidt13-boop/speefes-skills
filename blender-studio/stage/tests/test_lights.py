import copy
import math
import unittest

import _env
from stage import camera as cam
from stage import lights as lit


def planck_xy(kelvin):
    """Independent check: integrate Planck's law against the Wyman, Sloan and Shirley (2013) analytic fit of the
    CIE 1931 colour matching functions (JCGT 2(2)), 360..830 nm. Returns CIE xy."""
    def g(lam, mu, s1, s2):
        s = s1 if lam < mu else s2
        return math.exp(-0.5 * ((lam - mu) / s) ** 2)

    c2 = 1.4388e-2
    big_x = big_y = big_z = 0.0
    for lam in range(360, 831):
        xb = 1.056 * g(lam, 599.8, 37.9, 31.0) + 0.362 * g(lam, 442.0, 16.0, 26.7) - 0.065 * g(lam, 501.1, 20.4, 26.2)
        yb = 0.821 * g(lam, 568.8, 46.9, 40.5) + 0.286 * g(lam, 530.9, 16.3, 31.1)
        zb = 1.217 * g(lam, 437.0, 11.8, 36.0) + 0.681 * g(lam, 459.0, 26.0, 13.8)
        lm = lam * 1e-9
        spd = 1.0 / (lm ** 5 * (math.exp(c2 / (lm * kelvin)) - 1.0))
        big_x += spd * xb
        big_y += spd * yb
        big_z += spd * zb
    total = big_x + big_y + big_z
    return big_x / total, big_y / total


def close(a, b, tol=1e-6):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


class KelvinColour(unittest.TestCase):
    def test_range_and_normalisation(self):
        for k in (1700, 2700, 3200, 3500, 5600, 6500, 10000, 20000):
            rgb = lit.kelvin_to_rgb(k)
            self.assertEqual(len(rgb), 3)
            self.assertAlmostEqual(max(rgb), 1.0, places=12)
            self.assertTrue(all(0.0 <= c <= 1.0 for c in rgb), (k, rgb))

    def test_6500_is_close_to_neutral(self):
        rgb = lit.kelvin_to_rgb(6500)
        self.assertLess(max(rgb) - min(rgb), 0.08, rgb)

    def test_warm_lamps_are_orange(self):
        for k in (2700, 3200, 3500):
            r, g, b = lit.kelvin_to_rgb(k)
            self.assertTrue(r > g > b, (k, (r, g, b)))
        self.assertGreater(lit.kelvin_to_rgb(2700)[0] / lit.kelvin_to_rgb(2700)[2],
                           lit.kelvin_to_rgb(3200)[0] / lit.kelvin_to_rgb(3200)[2])

    def test_cool_light_is_blue(self):
        r, g, b = lit.kelvin_to_rgb(10000)
        self.assertGreater(b, r)

    def test_red_over_blue_falls_monotonically(self):
        ratios = [lit.kelvin_to_rgb(k)[0] / lit.kelvin_to_rgb(k)[2] for k in range(2000, 12001, 500)]
        self.assertTrue(all(a > b for a, b in zip(ratios, ratios[1:])), ratios)

    def test_clamps_outside_the_valid_range(self):
        self.assertEqual(lit.kelvin_to_rgb(500), lit.kelvin_to_rgb(lit.KELVIN_MIN))
        self.assertEqual(lit.kelvin_to_rgb(90000), lit.kelvin_to_rgb(lit.KELVIN_MAX))

    def test_chromaticity_matches_independent_planck_integration(self):
        # Two unrelated approximations of the same physics (Kim et al. spline vs Planck integral with the Wyman CMF fit).
        for k in (2700, 3200, 3500, 5600, 6500, 10000):
            x, y = lit.kelvin_to_xy(k)
            px, py = planck_xy(k)
            self.assertAlmostEqual(x, px, delta=0.006, msg=f"x at {k} K")
            self.assertAlmostEqual(y, py, delta=0.006, msg=f"y at {k} K")

    def test_6500_k_chromaticity_is_near_published_planckian_point(self):
        x, y = lit.kelvin_to_xy(6500)  # published Planckian locus at 6500 K: about (0.3135, 0.3237)
        self.assertAlmostEqual(x, 0.3135, delta=0.001)
        self.assertAlmostEqual(y, 0.3237, delta=0.001)

    def test_resolve_kelvin(self):
        table = {"tungsten": 3200}
        self.assertEqual(lit.resolve_kelvin("tungsten", table), 3200.0)
        self.assertEqual(lit.resolve_kelvin(4500, table), 4500.0)
        with self.assertRaises(KeyError):
            lit.resolve_kelvin("moonlight", table)


class PowerRule(unittest.TestCase):
    def test_energy_for(self):
        self.assertEqual(lit.energy_for(1000, 1.0, 3.0, 3.0), 1000.0)
        self.assertAlmostEqual(lit.energy_for(1000, 0.25, 3.5, 3.0), 1000 * 0.25 * (3.5 / 3.0) ** 2, places=9)

    def test_inverse_square_doubling_distance_quadruples_watts(self):
        a = lit.energy_for(1000, 1.0, 3.0, 3.0)
        b = lit.energy_for(1000, 1.0, 6.0, 3.0)
        self.assertAlmostEqual(b / a, 4.0, places=9)

    def test_rig_energies_follow_the_rule(self):
        rig = {l["name"]: l for l in lit.rig_from_preset("cinematic-three-point", 1000, 3.0, _env.LIGHTING)}
        self.assertAlmostEqual(rig["key"]["energy_w"], 1000.0, places=9)
        self.assertAlmostEqual(rig["fill"]["energy_w"], 1000 * 0.25 * (3.5 / 3.0) ** 2, places=9)  # 340.28 W
        self.assertAlmostEqual(rig["rim"]["energy_w"], 600.0, places=9)

    def test_reference_arguments_scale_everything(self):
        base = {l["name"]: l["energy_w"] for l in lit.rig_from_preset("cinematic-three-point", 1000, 3.0, _env.LIGHTING)}
        double = {l["name"]: l["energy_w"] for l in lit.rig_from_preset("cinematic-three-point", 2000, 3.0, _env.LIGHTING)}
        for name in base:
            self.assertAlmostEqual(double[name], 2 * base[name], places=9)
        far = {l["name"]: l["energy_w"] for l in lit.rig_from_preset("cinematic-three-point", 1000, 6.0, _env.LIGHTING)}
        for name, light in zip(base, lit.rig_from_preset("cinematic-three-point", 1000, 6.0, _env.LIGHTING)):
            self.assertAlmostEqual(far[name], base[name] * (3.0 / 6.0) ** 2, places=9)

    def test_moving_a_light_farther_raises_its_watts_by_distance_squared(self):
        moved = copy.deepcopy(_env.LIGHTING)
        moved["rigs"]["cinematic-three-point"]["key"]["distance_m"] = 6.0
        key = [l for l in lit.rig_from_preset("cinematic-three-point", 1000, 3.0, moved) if l["name"] == "key"][0]
        self.assertAlmostEqual(key["energy_w"], 4000.0, places=9)


class Exposure(unittest.TestCase):
    def test_white_card_value_scales_with_watts_and_inverse_square(self):
        self.assertAlmostEqual(lit.key_white_card_linear(50, 3.0), 0.5, places=9)       # the probe measurement
        self.assertAlmostEqual(lit.key_white_card_linear(100, 3.0), 1.0, places=9)
        self.assertAlmostEqual(lit.key_white_card_linear(1000, 3.0), 10.0, places=9)
        self.assertAlmostEqual(lit.key_white_card_linear(1000, 6.0), 2.5, places=9)

    def test_auto_key_exposure(self):
        self.assertAlmostEqual(lit.auto_key_exposure_ev(1000, 3.0), -math.log2(10.0), places=9)   # -3.32 EV
        self.assertAlmostEqual(lit.auto_key_exposure_ev(100, 3.0), 0.0, places=9)                 # already at 1.0
        self.assertGreater(lit.auto_key_exposure_ev(50, 3.0), 0.0)                                # a dim key needs lifting

    def test_exposed_white_card_lands_on_one(self):
        for w, d in ((1000, 3.0), (400, 4.0), (60, 2.0)):
            ev = lit.auto_key_exposure_ev(w, d)
            self.assertAlmostEqual(lit.key_white_card_linear(w, d) * 2 ** ev, 1.0, places=9)


class Ratios(unittest.TestCase):
    def setUp(self):
        self.rig = lit.rig_from_preset("cinematic-three-point", 1000, 3.0, _env.LIGHTING)

    def test_key_to_fill_is_four_to_one_two_stops(self):
        ratio = lit.lighting_ratio(self.rig)
        self.assertAlmostEqual(ratio["key_to_fill"], 4.0, places=9)
        self.assertAlmostEqual(ratio["stops"], 2.0, places=9)
        self.assertAlmostEqual(ratio["fill_to_key_percent"], 25.0, places=9)

    def test_ratio_is_from_illumination_not_raw_watts(self):
        by = {l["name"]: l for l in self.rig}
        raw = by["key"]["energy_w"] / by["fill"]["energy_w"]
        self.assertNotAlmostEqual(raw, 4.0, places=3)  # raw watts say 2.94 : 1; the fill is farther away
        self.assertAlmostEqual(lit.illuminance_proxy(by["key"]) / lit.illuminance_proxy(by["fill"]), 4.0, places=9)

    def test_key_to_rim(self):
        self.assertAlmostEqual(lit.lighting_ratio(self.rig)["key_to_rim"], 1 / 0.6, places=9)

    def test_missing_fill_gives_none(self):
        ratio = lit.lighting_ratio([l for l in self.rig if l["name"] != "fill"])
        self.assertIsNone(ratio["key_to_fill"])
        self.assertIsNone(ratio["stops"])


class Geometry(unittest.TestCase):
    def test_positions_follow_the_azimuth_convention(self):
        target = (0.0, 0.0, 1.4)
        rig = {l["name"]: l for l in lit.rig_from_preset("cinematic-three-point", 1000, 3.0, _env.LIGHTING, target)}
        key, fill, rim = rig["key"], rig["fill"], rig["rim"]
        self.assertGreater(key["location"][0], 0)    # +40: toward +X
        self.assertLess(key["location"][1], 0)       # in front (-Y side)
        self.assertGreater(key["location"][2], target[2])
        self.assertLess(fill["location"][0], 0)      # -50: toward -X
        self.assertGreater(rim["location"][1], target[1])  # 150: behind the subject
        for light in rig.values():
            dist = math.dist(light["location"], target)
            self.assertAlmostEqual(dist, light["distance_m"], places=9)

    def test_each_light_points_at_the_target(self):
        target = (0.5, 0.2, 1.1)
        for light in lit.rig_from_preset("cinematic-three-point", 1000, 3.0, _env.LIGHTING, target):
            forward = cam.mat_vec(light["matrix"], (0, 0, -1))
            want = [(t - l) / light["distance_m"] for t, l in zip(target, light["location"])]
            self.assertTrue(close(forward, want, 1e-9))

    def test_light_fields(self):
        light = lit.rig_from_preset("cinematic-three-point", 1000, 3.0, _env.LIGHTING)[0]
        for field in ("name", "type", "location", "rotation_euler_deg", "energy_w", "colour", "size_m"):
            self.assertIn(field, light)
        self.assertEqual(light["type"], "AREA")
        self.assertEqual(light["size_m"], 1.2)
        self.assertEqual(light["kelvin"], 5600.0)
        self.assertEqual(light["colour"], lit.kelvin_to_rgb(5600))

    def test_unknown_rig_and_empty_rig(self):
        with self.assertRaises(KeyError):
            lit.rig_from_preset("nope", 1000, 3.0, _env.LIGHTING)
        empty = copy.deepcopy(_env.LIGHTING)
        empty["rigs"]["notes-only"] = {"note": "no lights here"}
        with self.assertRaises(ValueError):
            lit.rig_from_preset("notes-only", 1000, 3.0, empty)

    def test_numeric_kelvin_in_a_rig_entry(self):
        custom = copy.deepcopy(_env.LIGHTING)
        custom["rigs"]["cinematic-three-point"]["key"]["kelvin"] = 4300
        key = lit.rig_from_preset("cinematic-three-point", 1000, 3.0, custom)[0]
        self.assertEqual(key["kelvin"], 4300.0)
        self.assertIsNone(key["kelvin_name"])


if __name__ == "__main__":
    unittest.main()
