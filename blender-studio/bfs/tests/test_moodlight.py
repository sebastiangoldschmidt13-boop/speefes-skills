import unittest

import _env  # noqa: F401

from bfs import moodlight, take as takes


def small_take():
    keys = lambda x: [{"t": 0.0, "pos": [x, -2, 2], "look": [0, 0, 1], "colour": [1, 1, 1], "power": 10},
                      {"t": 6.0, "pos": [x + 1, -2, 2], "look": [0, 0, 1], "colour": [1, 1, 1], "power": 10}]
    return {"seconds": 6.0, "fps": 30,
            "lights": [{"name": n, "keys": keys(i)} for i, n in enumerate(("moon", "key", "rim", "rim2", "eyes"))],
            "set_lights": {}, "world": [],
            "vfx": [{"kind": "strike", "from_s": 1.0}, {"kind": "crawl", "from_s": 4.0}, {"kind": "debris",
                                                                                          "from_s": 4.0}]}


LINE = "0:moonlit-watch,3:wrath:0.5"


class Data(unittest.TestCase):
    def test_every_mood_and_style_is_complete(self):
        moods, bolts = moodlight.load("moods"), moodlight.load("bolts")
        self.assertGreaterEqual(len(moods["moods"]), 7)
        for mood in moods["moods"].values():
            self.assertIn(mood["bolts"], bolts["styles"])
            self.assertEqual(set(mood["set"]), {"SET_window", "SET_torch"})

    def test_a_mood_missing_a_lamp_is_refused(self):
        moods = moodlight.load("moods")
        del moods["moods"]["wrath"]["lamps"]["rim"]
        with self.assertRaises(moodlight.MoodLightError):
            moodlight.validate_moods(moods)


class Lines(unittest.TestCase):
    def test_parse(self):
        line = moodlight.parse_line(LINE, moodlight.load("moods"))
        self.assertEqual([e["mood"] for e in line], ["moonlit-watch", "wrath"])
        self.assertEqual(line[1]["ease_s"], 0.5)

    def test_bad_lines_are_refused(self):
        moods = moodlight.load("moods")
        for text in ("1:wrath", "0:wrath,0:dread", "0:happy-party", "0:wrath,2:dread:9"):
            with self.assertRaises(moodlight.MoodLightError):
                moodlight.parse_line(text, moods)

    def test_times_hold_then_ease(self):
        line = moodlight.parse_line(LINE, moodlight.load("moods"))
        self.assertEqual(moodlight.key_times(line, 6.0), [(0.0, 0), (3.0, 0), (3.5, 1), (6.0, 1)])


class Applying(unittest.TestCase):
    def setUp(self):
        self.moods = moodlight.load("moods")
        self.lit = moodlight.apply(small_take(), moodlight.parse_line(LINE, self.moods), self.moods)

    def test_colour_and_power_change_but_the_lamps_keep_moving(self):
        key = next(item for item in self.lit["lights"] if item["name"] == "key")
        power = takes.curve_of(key["keys"], "power")
        wanted = self.moods["moods"]
        self.assertAlmostEqual(power(1.0), wanted["moonlit-watch"]["lamps"]["key"]["power"], places=1)
        self.assertAlmostEqual(power(5.0), wanted["wrath"]["lamps"]["key"]["power"], places=1)
        before = takes.curve_of(small_take()["lights"][1]["keys"], "pos")
        self.assertAlmostEqual(takes.curve_of(key["keys"], "pos")(3.5)[0], before(3.5)[0], places=2)

    def test_set_and_dark_follow(self):
        torch = takes.curve_of(self.lit["set_lights"]["SET_torch"], "scale")
        self.assertAlmostEqual(torch(5.0), self.moods["moods"]["wrath"]["set"]["SET_torch"], places=3)
        self.assertEqual(self.lit["world"][0]["t"], 0.0)

    def test_electricity_takes_the_style_of_the_mood_it_starts_in(self):
        bolts = moodlight.load("bolts")["styles"]
        strike, crawl, debris = self.lit["vfx"]
        self.assertEqual(strike["colour"], bolts["storm-blue"]["shell"])
        self.assertEqual(strike["core_colour"], bolts["storm-blue"]["core"])
        self.assertEqual(crawl["colour"], bolts["wrath-crimson"]["crawl"])
        self.assertNotIn("colour", debris)

    def test_a_lamp_without_a_role_is_refused(self):
        take = small_take()
        take["lights"].append({"name": "mystery", "keys": take["lights"][0]["keys"]})
        with self.assertRaises(moodlight.MoodLightError):
            moodlight.apply(take, moodlight.parse_line(LINE, self.moods), self.moods)


class Beats(unittest.TestCase):
    def test_a_beat_rises_holds_and_falls_back(self):
        beats = moodlight.parse_beats("2:3:0.5:1:0.5")
        for t, want in ((1.9, 1.0), (2.25, 2.0), (2.5, 3.0), (3.4, 3.0), (3.75, 2.0), (4.1, 1.0)):
            self.assertAlmostEqual(moodlight.beat_gain(beats, t), want, places=6, msg=t)
        for text in ("2:3", "2:99:0.1:0:0.1", "3:1:0.1:0:0.1,1:1:0.1:0:0.1"):
            with self.assertRaises(moodlight.MoodLightError):
                moodlight.parse_beats(text)

    def test_beats_lift_the_lamps_but_not_the_face_and_one_style_can_rule(self):
        moods = moodlight.load("moods")
        lit = moodlight.apply(small_take(), moodlight.parse_line(LINE, moods), moods,
                              beats=moodlight.parse_beats("1:2:0.1:0.2:0.1"), style="storm-blue")
        lamps = {item["name"]: takes.curve_of(item["keys"], "power") for item in lit["lights"]}
        calm = moods["moods"]["moonlit-watch"]["lamps"]
        self.assertAlmostEqual(lamps["key"](1.2), calm["key"]["power"] * 2, delta=0.5)
        self.assertAlmostEqual(lamps["eyes"](1.2), calm["face"]["power"], delta=0.05)
        blue = moodlight.load("bolts")["styles"]["storm-blue"]
        self.assertEqual(lit["vfx"][1]["colour"], blue["crawl"])        # even inside wrath


class Judging(unittest.TestCase):
    EXPECT = {"cast": "cool", "face_luma": [0.1, 0.5], "face_over_back": 1.2, "crushed": 0.5, "clipped": 0.02}
    GOOD = {"face_luma": 0.3, "face_over_back": 1.5, "crushed": 0.1, "clipped": 0.0, "rgb": [0.2, 0.2, 0.3]}

    def test_good_frame(self):
        self.assertEqual(moodlight.judge_frame(self.GOOD, self.EXPECT), [])

    def test_each_fault(self):
        for change, words in (({"face_luma": 0.02}, "too dark"), ({"face_luma": 0.9}, "blown out"),
                              ({"face_over_back": 1.0}, "stand out"), ({"crushed": 0.8}, "crushed"),
                              ({"clipped": 0.2}, "blown white"), ({"rgb": [0.5, 0.2, 0.1]}, "cast"),
                              ({"face_luma": None}, "not in the frame")):
            got = " ".join(moodlight.judge_frame(dict(self.GOOD, **change), self.EXPECT))
            self.assertIn(words, got, change)

    def test_frames_to_check_sit_inside_each_mood(self):
        line = moodlight.parse_line(LINE, moodlight.load("moods"))
        self.assertEqual(moodlight.check_frames({"seconds": 6.0, "fps": 30}, line),
                         [(46, "moonlit-watch"), (143, "wrath")])

    def test_face_box(self):
        cam = {"pos": (0.0, -3.0, 1.0), "look": (0.0, 0.0, 1.0), "lens": 36.0}
        box = moodlight.face_box(cam, [(-0.2, 0.0, 0.8), (0.2, 0.0, 1.2)])
        self.assertLess(box[0], 0.5)
        self.assertGreater(box[2], 0.5)
        self.assertIsNone(moodlight.face_box(cam, [(0.0, -9.0, 1.0)]))


if __name__ == "__main__":
    unittest.main()
