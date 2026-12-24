"""Hair: finding it from colours and names, and how a lock swings."""

import unittest

import _env

from bfs import hair

SKIN, BROWN, RED, WHITE = (1.0, 0.85, 0.65), (0.25, 0.17, 0.14), (0.9, 0.08, 0.08), (0.97, 0.98, 1.0)


def grid(rows):
    key = {"s": SKIN, "h": BROWN, "r": RED, "w": WHITE, ".": None}
    return [[key[c] for c in row] for row in rows]


def hatted():
    """A head under a red and white hat with brown hair below it at the back and sides."""
    side = grid(["rrrrrrrr", "wwwwwwww", "hhhhhhhh", "hhhhhhhh", "hhhhhhhh", "hhhsssss", "hhssssss", "ssssssss"])
    return {"front": grid(["rrrrrrrr", "wwwwwwww", "hhhhhhhh", "hhsssshh", "ssssssss", "ssssssss", "ssssssss", "ssssssss"]),
            "back": grid(["rrrrrrrr", "wwwwwwww", "hhhhhhhh", "hhhhhhhh", "hhhhhhhh", "hhhhhhhh", "hhhhhhhh", "ssssssss"]),
            "left": side, "right": side, "top": grid(["rrrrrrrr"] * 8)}


class Finding(unittest.TestCase):
    def test_names(self):
        for yes in ("hair", "CHR-001_hair", "Front_Bangs", "ponytail.01", "hair_tuft"):
            self.assertTrue(hair.is_hair_name(yes), yes)
        for no in ("chair", "skin", "head", "hairless_body"):
            self.assertFalse(hair.is_hair_name(no), no)

    def test_painted_hair_is_found_under_a_hat(self):
        got = hair.find_painted(hatted(), SKIN)
        self.assertLess(sum(got["colour"]), 1.0, got)                    # the brown, not the red or white
        self.assertEqual(got["sure"], "good")
        self.assertGreater(got["coverage"]["back"], 0.5)
        self.assertAlmostEqual(got["headwear"][0], RED[0], places=3)

    def test_a_big_hat_does_not_win_over_the_hair_around_the_face(self):
        views = hatted()
        views["back"] = grid(["rrrrrrrr"] * 5 + ["wwwwwwww", "hhhhhhhh", "ssssssss"])
        got = hair.find_painted(views, SKIN)
        self.assertLess(sum(got["colour"]), 1.0, got)

    def test_a_bald_head_has_none(self):
        bare = {v: grid(["ssss"] * 4) for v in hair.VIEWS}
        self.assertEqual(hair.find_painted(bare, SKIN)["sure"], "none")

    def test_locks_hang_from_the_bottom_of_the_hair(self):
        places = hair.lock_places(hatted()["back"], [BROWN], 3)
        self.assertEqual(len(places), 3)
        self.assertTrue(all(abs(bottom - 7 / 8) < 1e-9 for _, bottom in places))
        self.assertEqual(hair.lock_places(grid(["ssssssss"] * 8), [BROWN], 3), [])


def still(n, pitch=0.0, roll=0.0):
    return [{"pitch": pitch, "roll": roll, "pos": (0.0, 0.0, 1.6)} for _ in range(n)]


class Swinging(unittest.TestCase):
    def setUp(self):
        self.real = hair.load_preset("realistic-long")
        self.toon = hair.load_preset("cartoon-bouncy")

    def test_every_preset_loads_and_bad_ones_are_refused(self):
        files = sorted((_env.CODE_ROOT / "data" / "hair").glob("*.json"))
        self.assertGreaterEqual(len(files), 5)
        for f in files:
            self.assertEqual(hair.load_preset(f.stem)["id"], f.stem)
        for change in ({"zeta": 0}, {"segments": 1.5}, {"hold": 9}, {"schema": "x"}):
            with self.assertRaises(hair.HairError, msg=str(change)):
                hair.validate(dict(self.real, **change))

    def test_a_still_head_in_still_air_does_not_move_hair(self):
        got = hair.simulate(still(48), "back", self.real)
        self.assertTrue(all(abs(a) < 1e-9 for row in got for a in row))
        self.assertEqual(len(got[0]), 4)

    def test_hair_stays_hanging_when_the_head_nods_back_to_front(self):
        got = hair.simulate(still(96, pitch=-20.0), "back", self.real)      # head tipped back
        self.assertAlmostEqual(got[-1][0], 20.0 * 0.95, delta=0.5)          # the lock turns away to stay vertical

    def test_hair_never_goes_into_the_head_or_past_its_limit(self):
        for side, (axis, away) in hair.SWING.items():
            key = "pitch" if axis == "x" else "roll"
            for tilt in (-80.0, 80.0):
                got = hair.simulate(still(96, **{key: tilt}), side, self.toon, wind=[1.0] * 96)
                hang = -tilt * self.toon["gravity"] * away
                inward = -hair.INTO_HEAD_DEG if side == "front" else min(-hair.INTO_HEAD_DEG, hang - hair.INTO_HEAD_DEG)
                for row in got:
                    self.assertLessEqual(max(a * away for a in row), self.toon["limit_deg"] + 1e-6, side)
                    self.assertGreaterEqual(row[0] * away, max(-self.toon["limit_deg"], inward) - 1e-6, side)

    def test_back_hair_hangs_when_the_head_bows_but_a_fringe_stays_off_the_face(self):
        back = hair.simulate(still(96, pitch=25.0), "back", self.real)
        self.assertAlmostEqual(back[-1][0], -25.0 * self.real["gravity"], delta=0.5)
        fringe = hair.simulate(still(96, pitch=-25.0), "front", self.real)      # head tipped back, gravity pulls to face
        self.assertGreaterEqual(fringe[-1][0] * -1.0, -hair.INTO_HEAD_DEG - 1e-6)

    def test_wind_blows_every_side_away_from_the_head(self):
        for side, (_, away) in hair.SWING.items():
            got = hair.simulate(still(48), side, self.real, wind=[1.0] * 48)
            self.assertGreater(got[-1][0] * away, 5.0, side)

    def test_cartoon_hair_bounces_and_moves_on_twos(self):
        head = still(12) + [{"pitch": 0.0, "roll": 0.0, "pos": (0.0, -0.15, 1.6)} for _ in range(60)]   # a lunge forward
        toon = hair.simulate(head, "back", self.toon)
        real = hair.simulate(head, "back", hair.load_preset("realistic-short"))
        self.assertTrue(all(toon[i] == toon[i - 1] for i in range(1, 72, 2)))
        swing = lambda rows: sum(abs(rows[i][-1] - rows[i - 1][-1]) for i in range(30, 72))
        self.assertGreater(swing(toon), swing(real))                      # still moving after the realistic hair settled

    def test_the_same_seed_gives_the_same_wind(self):
        self.assertEqual(hair.wind_series("breeze", 24, 24, 3), hair.wind_series("breeze", 24, 24, 3))
        self.assertNotEqual(hair.wind_series("breeze", 24, 24, 3), hair.wind_series("breeze", 24, 24, 4))
        self.assertEqual(set(hair.wind_series("none", 8, 24, 1)), {0.0})


if __name__ == "__main__":
    unittest.main()
