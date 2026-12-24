"""The cast: every shipped look paints a rich skin with eyes where the face parts expect them, and the parity check
names what is missing."""
import unittest

import _env  # noqa: F401

from bfs import cast, skindetail


class Looks(unittest.TestCase):
    def test_every_shipped_look_paints_a_rich_skin(self):
        names = sorted(p.stem for p in cast.LOOKS.glob("*.json"))
        self.assertGreaterEqual(len(names), 7)
        for name in names:
            look = cast.look_of(name)
            small = cast.paint(look)
            self.assertEqual(small.shape, (64, 64, 4))
            fine = skindetail.detail(small, 4)
            got = cast.skin_measures(fine)
            self.assertEqual(got["texture_px"], 256)
            self.assertGreater(got["colours"], 40, name)
            self.assertGreater(got["contrast"], 2.0, name)
            iris = look["eyes"]["iris"]
            for col in (2, 5):                                          # eyes at the owner's places on the face
                row = 8 + cast.eye_row(look) + 1                        # the lower, full-colour iris row
                self.assertLess(max(abs(int(small[row, 8 + col, i]) - iris[i]) for i in range(3)), 8, name)

    def test_looks_differ_from_each_other(self):
        looks = [cast.look_of(p.stem) for p in cast.LOOKS.glob("*.json")]
        kinds = [(l["hair"]["style"], l["outfit"]["style"]) for l in looks]
        self.assertEqual(len(kinds), len(set(kinds)))

    def test_a_bad_look_is_refused(self):
        look = cast.look_of("rival")
        for change in (dict(hair={"style": "mohawk", "colour": [1, 2, 3]}), dict(details=["tail"])):
            with self.assertRaises(cast.CastError):
                cast.check_look(dict(look, **change))


class Parity(unittest.TestCase):
    owner = {"face": list(cast.FACE_PARTS), "texture_px": 256, "colours": 200, "contrast": 8.0, "hair_verts": 100,
             "detail_pieces": 0}

    def good(self, **change):
        return dict({"face": list(cast.FACE_PARTS), "texture_px": 256, "colours": 150, "contrast": 6.0, "hair_verts": 300,
                     "detail_pieces": 5}, **change)

    def test_a_full_character_passes_and_a_flat_one_is_named(self):
        self.assertEqual(cast.parity(self.good(), self.owner), [])
        faults = " ".join(cast.parity(self.good(face=[], texture_px=64, colours=20, hair_verts=0, detail_pieces=1), self.owner))
        for word in ("brows", "eyes", "texture px", "colours", "hair", "details"):
            self.assertIn(word, faults)

    def test_closed_eyes_need_no_eye_parts(self):
        face = ["BFS_brows", "BFS_mouth"]
        faults = cast.parity(self.good(face=face, eyes_closed=True), self.owner)
        self.assertEqual([f for f in faults if "eyes" in f], [])
        self.assertEqual(len([f for f in faults if "lids" in f]), 0)


if __name__ == "__main__":
    unittest.main()
