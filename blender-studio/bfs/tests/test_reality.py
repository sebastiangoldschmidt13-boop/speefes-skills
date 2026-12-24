"""Tests for bfs.reality: the hull and distance maths, balance, speed and acceleration, planted feet, floating groups,
scale, and the whole judge on pass and fail examples. Pure Python; no Blender runs here."""

import json
import unittest
from pathlib import Path
from unittest import mock

from _env import TempRootsCase  # noqa: F401

from bfs import reality as R


class Hull(unittest.TestCase):
    def test_square_hull_has_four_corners(self):
        h = R.hull([(0, 0), (1, 0), (1, 1), (0, 1), (0.5, 0.5)])
        self.assertEqual(sorted(h), [(0, 0), (0, 1), (1, 0), (1, 1)])

    def test_inside_point_is_zero_distance(self):
        h = R.hull([(0, 0), (1, 0), (0, 1)])
        self.assertEqual(R.distance_to_hull((0.2, 0.2), h), 0.0)

    def test_outside_point_is_distance_to_nearest_edge(self):
        h = R.hull([(0, 0), (1, 0), (1, 1), (0, 1)])
        self.assertAlmostEqual(R.distance_to_hull((1.3, 0.5), h), 0.3)
        self.assertAlmostEqual(R.distance_to_hull((1.3, 1.4), h), 0.5, places=6)

    def test_one_and_two_contacts(self):
        self.assertAlmostEqual(R.distance_to_hull((3, 4), [(0, 0)]), 5.0)
        self.assertAlmostEqual(R.distance_to_hull((0.5, 1.0), [(0, 0), (1, 0)]), 1.0)


class Balance(unittest.TestCase):
    feet = [[-0.1, 0.0], [0.1, 0.0], [-0.1, 0.1], [0.1, 0.1]]

    def test_centre_over_the_feet_passes(self):
        res = R.balance_faults([{"frame": 1, "com": [0.0, 0.05, 0.9], "contacts": self.feet, "speed": 0.0,
                                 "hips_z": 0.7}])
        self.assertEqual(res["faults"], [])
        self.assertEqual(res["judged"], 1)

    def test_centre_far_outside_the_feet_fails_with_the_text(self):
        res = R.balance_faults([{"frame": 7, "com": [0.5, 0.05, 0.9], "contacts": self.feet, "speed": 0.0,
                                 "hips_z": 0.7}])
        self.assertEqual(len(res["faults"]), 1)
        self.assertIn("frame 7: the character would fall over (centre of mass 40 cm outside its feet)",
                      res["faults"][0])

    def test_margin_is_twelve_centimetres(self):
        inside_margin = R.balance_faults([{"frame": 1, "com": [0.1 + 0.11, 0.05, 0.9], "contacts": self.feet,
                                           "speed": 0.0, "hips_z": 0.7}])
        outside = R.balance_faults([{"frame": 1, "com": [0.1 + 0.13, 0.05, 0.9], "contacts": self.feet,
                                     "speed": 0.0, "hips_z": 0.7}])
        self.assertEqual(inside_margin["faults"], [])
        self.assertEqual(len(outside["faults"]), 1)

    def test_fast_frame_is_not_judged(self):
        res = R.balance_faults([{"frame": 2, "com": [5.0, 0.0, 0.9], "contacts": self.feet, "speed": 1.5,
                                 "hips_z": 0.7}])
        self.assertEqual(res["faults"], [])
        self.assertTrue(any("not judged" in n for n in res["notes"]))

    def test_seated_hero_is_not_judged(self):
        res = R.balance_faults([{"frame": 3, "com": [5.0, 0.0, 0.5], "contacts": self.feet, "speed": 0.0,
                                 "hips_z": 0.36}])
        self.assertEqual(res["faults"], [])
        self.assertTrue(any("not standing" in n for n in res["notes"]))

    def test_in_the_air_is_not_judged_and_a_cut_frame_is_skipped(self):
        res = R.balance_faults([{"frame": 4, "com": [0.0, 0.0, 1.0], "contacts": [], "speed": 0.0, "hips_z": 0.9},
                                {"frame": 10, "com": [9.0, 0.0, 0.9], "contacts": self.feet, "speed": 0.0,
                                 "hips_z": 0.9}], cuts=[10])
        self.assertEqual(res["faults"], [])
        self.assertEqual(res["judged"], 0)


class Motion(unittest.TestCase):
    def track(self, pts, start=1):
        return [{"frame": start + i, "p": p} for i, p in enumerate(pts)]

    def test_slow_hand_passes(self):
        res = R.track_faults(self.track([[0, 0, 1], [0.05, 0, 1], [0.10, 0, 1]]), fps=30)
        self.assertEqual(res["faults"], [])

    def test_fast_hand_fails_over_25_mps(self):
        res = R.track_faults(self.track([[0, 0, 1], [1.0, 0, 1]]), fps=30, name="hand.R")
        self.assertEqual(len(res["faults"]), 1)
        self.assertIn("hand.R moves at 30 m/s", res["faults"][0])

    def test_acceleration_over_15_g_fails_and_gentle_passes(self):
        jerk = [[0, 0, 1], [0.0, 0, 1], [0.5, 0, 1]]        # 0 -> 0 -> 0.5 m per frame at 30 fps: 15 m/s per frame
        res = R.track_faults(self.track(jerk), fps=30, name="head")
        self.assertTrue(any("accelerates" in f for f in res["faults"]))
        gentle = [[0, 0, 1], [0.01, 0, 1], [0.02, 0, 1]]
        self.assertEqual(R.track_faults(self.track(gentle), fps=30)["faults"], [])

    def test_cut_frames_are_left_out(self):
        jumpy = [[0, 0, 1], [1.0, 0, 1], [2.0, 0, 1]]
        res = R.track_faults(self.track(jumpy), fps=30, cuts=[2])
        self.assertEqual(res["faults"], [])

    def test_a_gap_in_the_track_breaks_the_chain(self):
        rows = [{"frame": 1, "p": [0, 0, 1]}, {"frame": 2, "p": None}, {"frame": 3, "p": [1.0, 0, 1]}]
        self.assertEqual(R.track_faults(rows, fps=30)["faults"], [])

    def test_planted_foot_that_slides_fails(self):
        track = [{"frame": 1, "p": [0.0, 0.0, 0.01]}, {"frame": 2, "p": [0.06, 0.0, 0.01]}]
        res = R.planted_faults(track, floor=0.0, fps=30, name="L foot")
        self.assertEqual(len(res["faults"]), 1)
        self.assertIn("L foot is planted and slides 6.0 cm", res["faults"][0])

    def test_planted_foot_that_stays_passes(self):
        track = [{"frame": 1, "p": [0.0, 0.0, 0.01]}, {"frame": 2, "p": [0.01, 0.0, 0.01]}]
        self.assertEqual(R.planted_faults(track, 0.0, 30, "R foot")["faults"], [])

    def test_a_raised_foot_may_slide(self):
        track = [{"frame": 1, "p": [0.0, 0.0, 0.3]}, {"frame": 2, "p": [0.2, 0.0, 0.3]}]
        self.assertEqual(R.planted_faults(track, 0.0, 30, "R foot")["faults"], [])


class Floating(unittest.TestCase):
    def pieces(self, *spec):
        return [{"name": n, "floor_gap": g, "gap": g} for n, g in spec]

    def test_piece_on_the_floor_passes(self):
        res = R.floating_faults(self.pieces(("SET_table", 0.0)), [], 0.0)
        self.assertEqual(res["faults"], [])

    def test_piece_touching_a_grounded_piece_passes(self):
        pcs = self.pieces(("SET_chair", 0.4), ("SET_table", 0.0))
        res = R.floating_faults(pcs, [["SET_chair", "SET_table", 0.005]], 0.0)
        self.assertEqual(res["faults"], [])

    def test_a_group_touching_only_itself_floats(self):
        pcs = self.pieces(("SET_shelf", 1.0), ("SET_book", 1.2))
        res = R.floating_faults(pcs, [["SET_shelf", "SET_book", 0.0]], 0.0)
        self.assertEqual(len(res["faults"]), 1)
        self.assertIn("2 set pieces float", res["faults"][0])
        self.assertIn("SET_shelf (", res["faults"][0])

    def test_wall_grounds_a_group(self):
        pcs = self.pieces(("SET_lamp", 1.0), ("SET_wall", 0.0))
        res = R.floating_faults(pcs, [["SET_lamp", "SET_wall", 0.01]], 0.0, wall_names=["SET_wall"])
        self.assertEqual(res["faults"], [])

    def test_effects_are_noted_not_faulted(self):
        res = R.floating_faults(self.pieces(("SET_spark_1", 2.0)), [], 0.0)
        self.assertEqual(res["faults"], [])
        self.assertTrue(res["notes"])

    def test_fault_lists_at_most_eight_names(self):
        pcs = [(f"SET_box{i}", 1.0 + i * 0.01) for i in range(10)]
        res = R.floating_faults(self.pieces(*pcs), [], 0.0)
        self.assertIn("and 2 more", res["faults"][0])
        self.assertEqual(res["faults"][0].count("SET_box"), 8)


class Scale(unittest.TestCase):
    def test_hero_height_range(self):
        self.assertEqual(R.scale_faults(1.8, [])["faults"], [])
        self.assertTrue(R.scale_faults(0.9, [])["faults"])
        self.assertTrue(R.scale_faults(2.6, [])["faults"])

    def test_chair_height_checked_by_name_only(self):
        ok = R.scale_faults(1.8, [{"name": "SET_chair_a", "height": 0.9, "width": 0.5, "length": 0.5}])
        bad = R.scale_faults(1.8, [{"name": "SET_chair_b", "height": 2.5, "width": 0.5, "length": 0.5}])
        other = R.scale_faults(1.8, [{"name": "SET_lamp", "height": 2.5, "width": 0.5, "length": 0.5}])
        self.assertEqual(ok["faults"], [])
        self.assertEqual(len(bad["faults"]), 1)
        self.assertEqual(other["faults"], [])

    def test_bed_must_be_longer_than_1_4_metres(self):
        short = R.scale_faults(1.8, [{"name": "SET_bed_frame", "height": 0.5, "width": 1.0, "length": 1.0}])
        self.assertTrue(short["faults"])

    def test_cup_under_30_cm(self):
        self.assertEqual(R.scale_faults(1.8, [{"name": "SET_cup", "height": 0.1, "width": 0.1,
                                               "length": 0.1}])["faults"], [])
        self.assertTrue(R.scale_faults(1.8, [{"name": "SET_cup", "height": 0.5, "width": 0.1,
                                              "length": 0.1}])["faults"])

    def test_a_huge_set_piece_fails_but_floor_and_wall_do_not(self):
        big = R.scale_faults(1.8, [{"name": "SET_strip", "height": 1, "width": 80, "length": 80}])
        floor = R.scale_faults(1.8, [{"name": "SET_floor", "height": 0, "width": 200, "length": 200}])
        self.assertTrue(big["faults"])
        self.assertEqual(floor["faults"], [])


def facts_fixture(hero_hips=0.7, foot_slide=0.0, floating=False):
    frames = [{"frame": 1, "com": [0.0, 0.0, 0.9], "contacts": [[-0.1, 0], [0.1, 0]], "speed": 0.0, "hips_z": hero_hips},
              {"frame": 2, "com": [0.0, 0.0, 0.9], "contacts": [[-0.1, 0], [0.1, 0]], "speed": 0.0, "hips_z": hero_hips}]
    foot = [{"frame": 1, "p": [0.0, 0.0, 0.01]}, {"frame": 2, "p": [foot_slide, 0.0, 0.01]}]
    pieces = [{"name": "SET_table", "min_z": 0.0, "floor_gap": 0.0, "gap": 0.0}]
    if floating:
        pieces.append({"name": "SET_shelf", "min_z": 1.0, "floor_gap": 1.0, "gap": 1.0})
    return {"floor_z": 0.0, "fps": 30, "cuts": [],
            "hero": {"name": "CHR-001_rig", "height_m": 1.8, "frames": frames,
                     "tracks": {"hips": [{"frame": 1, "p": [0, 0, 0.7]}, {"frame": 2, "p": [0, 0, 0.7]}],
                                "head": [{"frame": 1, "p": [0, 0, 1.6]}, {"frame": 2, "p": [0, 0, 1.6]}],
                                "hand.L": [], "hand.R": [], "foot.L": foot, "foot.R": foot}},
            "held": {"name": None, "track": []},
            "set": {"pieces": pieces, "touches": [], "objects": [{"name": "SET_table", "height": 0.8, "width": 1.0,
                                                                   "length": 1.0}],
                    "wall_names": []}}


class WholeJudge(unittest.TestCase):
    def test_a_clean_take_has_no_faults(self):
        out = R.judge(facts_fixture())
        self.assertEqual(out["faults"], [])
        self.assertTrue(out["not_checked"])

    def test_a_bad_take_gives_faults(self):
        out = R.judge(facts_fixture(foot_slide=0.09, floating=True))
        text = " | ".join(out["faults"])
        self.assertIn("L foot is planted and slides 9.0 cm", text)
        self.assertIn("set pieces float", text)

    def test_accept_moves_a_matching_fault_to_notes(self):
        out = R.judge(facts_fixture(floating=True), accept=["float"])
        self.assertEqual(out["faults"], [])
        self.assertTrue(any("accepted" in n for n in out["notes"]))

    def test_floor_override_changes_the_planted_test(self):
        facts = facts_fixture(foot_slide=0.09)
        out = R.judge(facts, floor=0.5)           # the feet are 50 cm below this floor: not planted
        self.assertFalse(any("planted" in f for f in out["faults"]))

    def test_seated_take_is_judged_as_not_standing(self):
        out = R.judge(facts_fixture(hero_hips=0.36))
        self.assertTrue(any("not standing" in n for n in out["notes"]))
        self.assertFalse(any("fall over" in f for f in out["faults"]))


class CommandExit(TempRootsCase):
    def test_missing_take_is_exit_two_and_prints_json(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = R.main(["check", "--take", str(Path(self._tmp) / "nope.json")])
        self.assertEqual(code, 2)
        self.assertIn("error", json.loads(buf.getvalue()))


if __name__ == "__main__":
    unittest.main()
