"""Wind gusts and travelling waves: deterministic, bounded, and the shipped presets."""

import unittest

import _env  # noqa: F401

from bfs import wind

DATA = _env.CODE_ROOT / "data"


class Presets(unittest.TestCase):
    def test_every_shipped_preset_loads(self):
        for folder, schema, least in (("wind", wind.WIND_SCHEMA, 4), ("waves", wind.WAVE_SCHEMA, 3),
                                      ("water", wind.WATER_SCHEMA, 2)):
            files = sorted((DATA / folder).glob("*.json"))
            self.assertGreaterEqual(len(files), least, folder)
            for path in files:
                self.assertEqual(wind.load(path, schema)["id"], path.stem)

    def test_bad_values_are_refused(self):
        good = wind.load(DATA / "wind" / "breeze.json", wind.WIND_SCHEMA)
        for change in ({"gust": 2.0}, {"direction": [0, 0, 0]}, {"schema": "x"}, {"sway_deg": -1}):
            with self.assertRaises(wind.WindError, msg=str(change)):
                wind.validate(dict(good, **change), wind.WIND_SCHEMA)
        wave = wind.load(DATA / "waves" / "flag-flap.json", wind.WAVE_SCHEMA)
        with self.assertRaises(wind.WindError):
            wind.validate(dict(wave, axis="w"), wind.WAVE_SCHEMA)


class Gusts(unittest.TestCase):
    def setUp(self):
        self.p = wind.load(DATA / "wind" / "gusty.json", wind.WIND_SCHEMA)

    def test_same_seed_same_gusts_other_seed_differs(self):
        a = wind.strength_series(self.p, 96, 24, seed=3)
        self.assertEqual(a, wind.strength_series(self.p, 96, 24, seed=3))
        self.assertNotEqual(a, wind.strength_series(self.p, 96, 24, seed=4))

    def test_bounded_and_moving(self):
        a = wind.strength_series(self.p, 240, 24)
        top = self.p["strength"] * (1 + self.p["gust"])
        self.assertTrue(all(0.0 <= v <= top + 1e-9 for v in a))
        self.assertGreater(max(a) - min(a), 0.2 * self.p["strength"])
        s = wind.sway_series(self.p, 240, 24)
        self.assertTrue(all(0.0 <= v <= self.p["sway_deg"] + 1e-9 for v in s))

    def test_no_gust_is_constant(self):
        still = dict(self.p, gust=0.0)
        self.assertEqual(len(set(round(v, 9) for v in wind.strength_series(still, 48, 24))), 1)


class Waves(unittest.TestCase):
    def setUp(self):
        self.p = wind.load(DATA / "waves" / "tail-sway.json", wind.WAVE_SCHEMA)

    def test_amplitude_grows_along_the_chain_and_stays_bounded(self):
        series = wind.wave_series(self.p, 5, 120, 24)
        peaks = [max(abs(v) for v in s) for s in series]
        self.assertTrue(all(a < b for a, b in zip(peaks, peaks[1:])), peaks)
        self.assertLessEqual(peaks[-1], self.p["amp_deg"] + 1e-9)

    def test_the_wave_travels_toward_the_tip(self):
        count = 4
        delay = 1.0 / (self.p["wavelength_bones"] * self.p["freq_hz"])   # seconds from one bone to the next
        share = lambda i: ((i + 1) / count) ** self.p["growth"]
        for i in range(count - 1):
            for t in (0.1, 0.55, 1.3):
                here = wind.wave_angle(self.p, i, count, t) / share(i)
                later = wind.wave_angle(self.p, i + 1, count, t + delay) / share(i + 1)
                self.assertAlmostEqual(here, later, places=6, msg=f"bone {i} t {t}")
        self.assertGreater(delay, 0.0)

    def test_a_wave_needs_a_bone(self):
        with self.assertRaises(wind.WindError):
            wind.wave_series(self.p, 0, 10, 24)


if __name__ == "__main__":
    unittest.main()
