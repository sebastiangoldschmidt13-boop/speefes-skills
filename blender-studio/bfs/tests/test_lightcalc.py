"""Light from physics: known sun positions, a redder and weaker low sun, black-body colours, haze laws."""
import _env  # noqa: F401
import datetime as dt
import math
import unittest

from bfs import lightcalc as lc


class Sun(unittest.TestCase):
    def test_noon_on_the_equinox_at_the_equator_is_overhead(self):
        az, el = lc.sun_position(0.0, 0.0, dt.datetime(2026, 3, 20, 12, 7))
        self.assertGreater(el, 87.0)

    def test_midwinter_noon_in_central_europe_is_low_and_south(self):
        az, el = lc.sun_position(48.0, 11.0, dt.datetime(2026, 12, 21, 12, 16), utc_offset_hours=1.0)         # solar noon at 11 degrees east, UTC+1
        self.assertAlmostEqual(el, 90 - 48 - 23.44, delta=0.8)               # about 18.5 degrees
        self.assertAlmostEqual(az, 180.0, delta=3.0)

    def test_morning_is_east_and_afternoon_is_west(self):
        am = lc.sun_position(48.0, 11.0, dt.datetime(2026, 6, 21, 8, 0), 2.0)[0]
        pm = lc.sun_position(48.0, 11.0, dt.datetime(2026, 6, 21, 17, 0), 2.0)[0]
        self.assertLess(am, 180.0)
        self.assertGreater(pm, 180.0)

    def test_the_sun_is_below_the_horizon_at_midnight(self):
        self.assertLess(lc.sun_position(48.0, 11.0, dt.datetime(2026, 12, 4, 0, 30), 1.0)[1], 0.0)

    def test_declination_at_the_solstices(self):
        self.assertAlmostEqual(lc.declination(dt.date(2026, 12, 21)), -23.4, delta=0.4)
        self.assertAlmostEqual(lc.declination(dt.date(2026, 6, 21)), 23.4, delta=0.4)

    def test_the_latitude_clue_from_a_low_december_sun(self):
        lat = lc.latitude_for_noon_elevation(18.5, dt.date(2026, 12, 4))
        self.assertGreater(lat, 44.0)
        self.assertLess(lat, 50.0)


class Colour(unittest.TestCase):
    def test_air_mass_is_one_overhead_and_about_three_at_eighteen_degrees(self):
        self.assertAlmostEqual(lc.air_mass(90.0), 1.0, delta=0.01)
        self.assertAlmostEqual(lc.air_mass(18.0), 3.1, delta=0.2)
        self.assertEqual(lc.air_mass(-5.0), float("inf"))

    def test_a_low_sun_is_weaker_and_redder_than_a_high_one(self):
        self.assertGreater(lc.sun_irradiance(60.0), lc.sun_irradiance(18.0) * 1.2)
        self.assertGreater(lc.sun_irradiance(18.0), lc.sun_irradiance(4.0))
        high, low = lc.sun_colour(70.0), lc.sun_colour(5.0)
        self.assertGreater(low[0] / low[2], high[0] / high[2])
        self.assertEqual(max(low), 1.0)
        self.assertEqual(lc.sun_irradiance(-3.0), 0.0)

    def test_the_overhead_clear_sun_is_about_a_thousand_watts(self):
        self.assertAlmostEqual(lc.sun_irradiance(90.0, 0.05), 1000.0, delta=150.0)

    def test_black_bodies_get_bluer_with_temperature(self):
        warm, cool = lc.kelvin_to_rgb(3000), lc.kelvin_to_rgb(9000)
        self.assertGreater(warm[0], warm[2])
        self.assertGreater(cool[2], cool[0])
        with self.assertRaises(lc.LightError):
            lc.kelvin_to_rgb(500)

    def test_ev_of_a_scene(self):
        self.assertAlmostEqual(lc.ev100(12.5 * 2 ** 10 / 100.0), 10.0, places=6)


class Haze(unittest.TestCase):
    def test_koschmieder_round_trip_and_contrast(self):
        beta = lc.extinction_from_visibility(400.0)
        self.assertAlmostEqual(lc.visibility_from_extinction(beta), 400.0, places=6)
        self.assertAlmostEqual(lc.contrast_at(400.0, beta), 0.02, places=6)
        self.assertGreater(lc.contrast_at(10.0, beta), lc.contrast_at(100.0, beta))

    def test_the_extinction_is_recovered_from_contrasts_at_distances(self):
        beta = 0.011
        samples = [(d, 0.9 * math.exp(-beta * d)) for d in (15, 40, 90, 160)]
        self.assertAlmostEqual(lc.fit_extinction(samples), beta, places=6)
        with self.assertRaises(lc.LightError):
            lc.fit_extinction([(10, 0.5)])

    def test_the_sky_settings_carry_the_sun_numbers(self):
        s = lc.blender_sky_settings(18.5)
        self.assertGreater(s["sun_irradiance_w_m2"], 100.0)
        self.assertEqual(len(s["sun_colour"]), 3)


class CommandLine(unittest.TestCase):
    def test_the_sun_command_runs_and_a_bad_haze_call_is_refused(self):
        self.assertEqual(lc.main(["sun", "--lat", "48", "--lon", "11", "--when", "2026-12-04T11:30", "--utc-offset", "1"]), 0)
        self.assertEqual(lc.main(["haze", "--visibility", "400"]), 0)
        self.assertEqual(lc.main(["haze"]), 2)


if __name__ == "__main__":
    unittest.main()
