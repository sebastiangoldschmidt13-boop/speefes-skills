"""Face scan: eyes and mouth found on pixel faces, and the face map file."""

import unittest

import _env

from bfs import facemap

C = {"s": (1.0, 0.88, 0.67), "h": (0.24, 0.17, 0.17), "w": (0.98, 0.99, 1.0), "y": (1.0, 0.88, 0.4),
     "p": (0.46, 0.11, 0.71), "q": (0.36, 0.09, 0.57), "b": (0.28, 0.24, 0.57), "m": (0.45, 0.24, 0.2),
     "r": (0.95, 0.1, 0.1), "d": (0.6, 0.4, 0.28), "k": (0.1, 0.07, 0.06), "g": (0.25, 0.55, 0.2), ".": None}


def picture(art, scale=8):
    rows = [r.replace(" ", "") for r in art]
    return [[C[rows[y // scale][x // scale]] for x in range(len(rows[0]) * scale)] for y in range(len(rows) * scale)]


# the owner's face: a white hat brim, hair over the top of two eyes of different colours, no mouth
HAT = ["rrrrrrrr", "wwwwwwww", "wwwwwwww", "hhhhhhhh", "hhhhhhhh", "hyhhhqhh", "wyshhpwh", "ssssssss"]
STEVE = ["kkkkkkkk", "kkkkkkkk", "kssssssk", "ssssssss", "swbssbws", "sssddsss", "ssmmmmss", "ssssssss"]


class Scan(unittest.TestCase):
    def test_two_eyes_of_different_colours_under_a_white_hat(self):
        got = facemap.scan(picture(HAT))
        self.assertIsNotNone(got["eyes"])
        left, right = got["eyes"]["L"], got["eyes"]["R"]
        for eye in (left, right):
            self.assertGreaterEqual(eye["box"][1], 0.6, "the hat must not be taken for the eyes")
        self.assertGreater(left["box"][0], right["box"][0])                 # character's left is on the picture's right
        self.assertGreater(left["iris_colour"][2], left["iris_colour"][1])  # purple
        self.assertGreater(right["iris_colour"][0], right["iris_colour"][2])  # yellow
        self.assertIsNone(got["mouth"])

    def test_a_plain_face_with_a_mouth(self):
        got = facemap.scan(picture(STEVE))
        self.assertEqual(got["sure"], "good", got)
        self.assertAlmostEqual(got["eyes"]["R"]["box"][0], 0.125, places=3)
        self.assertAlmostEqual(got["eyes"]["L"]["box"][2], 0.875, places=3)
        self.assertAlmostEqual(got["eyes"]["L"]["box"][1], 0.5, places=3)
        self.assertGreater(got["eyes"]["L"]["iris_colour"][2], 0.4)           # blue
        self.assertIsNotNone(got["mouth"])
        self.assertGreaterEqual(got["mouth"]["box"][1], 0.74)

    def test_dark_eyes_without_whites(self):
        art = ["gggggggg", "gggggggg", "gggggggg", "ggkggkgg", "gggggggg", "gggggggg", "gggggggg", "gggggggg"]
        got = facemap.scan(picture(art))
        self.assertAlmostEqual(got["eyes"]["R"]["box"][1], 0.375, places=3)
        self.assertEqual([got["eyes"]["R"]["box"][0], got["eyes"]["L"]["box"][2]], [0.25, 0.75])

    def test_a_blank_head_says_it_found_nothing(self):
        got = facemap.scan(picture(["ssss"] * 4))
        self.assertEqual((got["eyes"], got["sure"]), (None, "none"))

    def test_a_broken_picture_is_refused(self):
        for bad in ([], [[None, None]], [[(0, 0, 0)], []]):
            with self.assertRaises(facemap.FaceMapError):
                facemap.scan(bad)


class MapFile(unittest.TestCase):
    def good(self):
        got = facemap.scan(picture(STEVE))
        return dict(got, schema=facemap.SCHEMA, head_box=[[-0.25, -0.25, 1.35], [0.25, 0.25, 1.85]])

    def test_a_map_validates_and_turns_into_metres(self):
        m = facemap.validate(self.good())
        eye = facemap.to_world(m["eyes"]["R"]["box"], m["head_box"])
        self.assertAlmostEqual(eye["x"], -0.25 + 0.25 * 0.5, places=3)
        self.assertAlmostEqual(eye["z"], 1.85 - 0.5625 * 0.5, places=3)
        self.assertAlmostEqual(eye["height"], 0.0625, places=3)

    def test_bad_maps_are_refused(self):
        for change in ({"schema": "x"}, {"head_box": [[0, 0, 0], [0, 1, 1]]}, {"eyes": {"L": {}}},
                       {"mouth": {"box": [0.5, 0.5, 0.4, 0.6]}}, {"skin": [1, 1]}):
            with self.assertRaises(facemap.FaceMapError, msg=str(change)):
                facemap.validate(dict(self.good(), **change))

    def test_a_hand_file_wins_and_is_marked(self):
        got = facemap.apply_hand(self.good(), {"mouth": None})
        self.assertEqual((got["mouth"], got["sure"]), (None, "hand"))
        with self.assertRaises(facemap.FaceMapError):
            facemap.apply_hand(self.good(), {"nose": 1})

    def test_every_eye_and_pupil_shape_fits_its_square_and_has_area(self):
        for shape in facemap.PUPIL_SHAPES + facemap.EYE_SHAPES:
            if shape == "none":
                continue
            pts = facemap.outline(shape)
            self.assertGreaterEqual(len(pts), 4, shape)
            self.assertTrue(all(abs(x) <= 0.5001 and abs(z) <= 0.5001 for x, z in pts), shape)
            area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2.0
            self.assertGreater(area, 0.15, shape)
            self.assertAlmostEqual(sum(x for x, _ in pts), 0.0, places=6, msg=f"{shape} is not mirrored left to right")
            self.assertEqual(len({(round(x, 6), round(z, 6)) for x, z in pts}), len(pts), f"{shape} repeats a corner")
        with self.assertRaises(facemap.FaceMapError):
            facemap.outline("blob")

    def test_the_head_bone_is_found_on_other_rigs(self):
        self.assertEqual(facemap.find_head(["root", "head", "Head_End"]), "head")
        self.assertEqual(facemap.find_head(["mixamorig:Hips", "mixamorig:Head", "mixamorig:HeadTop_End"]),
                         "mixamorig:Head")
        self.assertEqual(facemap.find_head(["LowerTorso", "UpperTorso", "Head"]), "Head")
        self.assertEqual(facemap.find_head(["Bip01_Head", "Bip01_Neck"]), "Bip01_Head")
        self.assertIsNone(facemap.find_head(["bone", "headlight", "forehead"]))

    def test_the_check_picture_is_a_png(self):
        data = facemap.marked_png(picture(STEVE), facemap.scan(picture(STEVE)), scale=2)
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(int.from_bytes(data[16:20], "big"), 128)


if __name__ == "__main__":
    unittest.main()
