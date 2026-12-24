"""Blocky hair: the forehead sizes order, the fringe stays above the eyes, every pixel stands off the head."""
import unittest

import _env  # noqa: F401

from bfs import cast, facegeo, hairstyle, pixelhair, stylekit


class Pixels(unittest.TestCase):
    def test_a_smaller_forehead_shows_less_skin(self):
        for cut in pixelhair.CUTS:
            low, high = pixelhair.mask(cut, "small"), pixelhair.mask(cut, "large")
            self.assertGreaterEqual(len(low["front"]), len(high["front"]), cut)
        self.assertLess(pixelhair.visible_forehead("fringe", "small"), pixelhair.visible_forehead("fringe", "large") + 8)
        with self.assertRaises(pixelhair.PixelHairError):
            pixelhair.mask("mohawk")

    def test_the_fringe_never_covers_the_eyes(self):
        for cut in pixelhair.CUTS:
            for size, spec in pixelhair.FOREHEADS.items():
                rows = [v for _, v in pixelhair.mask(cut, size)["front"]]
                self.assertLessEqual((max(rows, default=-1) + 1) * 4, spec["eye_top"], f"{cut} {size}")

    def test_every_pixel_stands_out_of_the_head(self):
        for box in pixelhair.boxes("fringe", "small"):
            far = max(abs(box["centre"][0]) + box["size"][0] / 2, abs(box["centre"][1]) + box["size"][1] / 2)
            high = box["centre"][2] + box["size"][2] / 2
            self.assertTrue(far > pixelhair.HALF or high > pixelhair.TOP, box)


class Gear(unittest.TestCase):
    def test_hair_lies_flat_under_a_headband(self):
        plain = pixelhair.boxes("fringe", "small")
        worn = pixelhair.boxes("fringe", "small", gear=["headband"])
        count = lambda boxes: sum(1 for b in boxes if b["face"] == "front" and b["v"] == 1)
        self.assertGreater(count(plain), 0)
        self.assertEqual(count(worn), 0)


class Style(unittest.TestCase):
    def test_a_blocky_look_from_a_cast_look_paints_and_checks(self):
        before = cast.look_of("crowd2")
        look = stylekit.derive("crowd2", "t-blocky", accessories=["scarf:30,60,200"])
        self.assertEqual(look["style"], "blocky")
        self.assertEqual(look["accessories"][0]["colour"], [30, 60, 200])
        small = cast.paint(look)
        hair = look["hair"]["colour"]
        near = sum(abs(int(small[8 + 0, 8 + 3, i]) - hair[i]) for i in range(3))
        self.assertLess(near, 140)                                     # the fringe is painted on the forehead
        self.assertEqual(hairstyle.measure(look)["faults"], [])
        self.assertEqual(facegeo.geometry(look)["eye_top"], 20)
        self.assertEqual(cast.look_of("crowd2"), before)                # the base look is untouched

    def test_bad_asks_are_refused(self):
        for bad in (dict(name="Bad Name"), dict(name="a_b"), dict(name="x", accessories=["crown"]), dict(name="x", cut="mohawk")):
            with self.assertRaises((stylekit.StyleKitError, cast.CastError)):
                stylekit.derive("crowd2", **bad)


if __name__ == "__main__":
    unittest.main()
