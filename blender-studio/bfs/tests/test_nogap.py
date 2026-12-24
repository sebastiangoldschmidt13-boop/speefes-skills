import unittest

import numpy as np

import _env  # noqa: F401

from bfs import nogap


def facts(**change):
    base = {"fps": 30, "seconds": 3.0, "bright": [0.3] * 90, "change": [0.02] * 90, "loud": [-12.0] * 12, "sound_seconds": 3.0}
    base.update(change)
    return base


class Films(unittest.TestCase):
    def test_a_whole_film_has_no_faults(self):
        self.assertEqual(nogap.judge_film(facts()), [])

    def test_black_frozen_silent_and_short_sound_are_named(self):
        bright = [0.3] * 30 + [0.0] * 6 + [0.3] * 54
        change = [0.02] * 50 + [0.0] * 30 + [0.02] * 10
        loud = [-12.0] * 4 + [-80.0] * 3 + [-12.0] * 3
        faults = " | ".join(nogap.judge_film(facts(bright=bright, change=change, loud=loud, sound_seconds=2.5)))
        for words in ("black picture 1.00 to 1.20", "frozen picture 1.67 to 2.67", "silence 1.00 to 1.75",
                      "the sound ends 0.50 s before"):
            self.assertIn(words, faults)
        self.assertIn("no sound", " ".join(nogap.judge_film(facts(loud=[], sound_seconds=0.0))))

    def test_what_the_reference_has_is_allowed(self):
        bright = [0.3] * 60 + [0.0] * 30
        loud = [-12.0] * 8 + [-80.0] * 4
        allowed = {"black": [(2.0, 3.0)], "still": [(2.0, 3.0)], "quiet": [(2.0, 3.0)], "seconds": 3.0}
        self.assertEqual(nogap.judge_film(facts(bright=bright, loud=loud), allowed), [])
        self.assertIn("should be 4.00", nogap.judge_film(facts(), {"seconds": 4.0})[0])

    def test_allowed_spans_come_from_the_target(self):
        target = {"seconds": 3.0, "sound": {"line": [-10] * 8 + [-90] * 4},
                  "shots": [{"start_s": 0.0, "end_s": 2.0, "frames": [{"mean": 0.3}], "motion": {"energy": 0.2}},
                            {"start_s": 2.0, "end_s": 3.0, "frames": [{"mean": 0.0}], "motion": {"energy": 0.0}}]}
        allowed = nogap.allowed_from(target)
        self.assertEqual(allowed["black"], [(2.0, 3.0)])
        self.assertIn((2.0, 3.0), allowed["quiet"])


class Frames(_env.TempRootsCase):
    def test_missing_and_empty_frames_are_listed(self):
        folder = self._tmp / "frames"
        folder.mkdir()
        for n in (1, 2, 3, 6):
            (folder / f"frame_{n:04d}.jpg").write_bytes(b"x" * (10 if n == 3 else 2000))
        result = nogap.judge_frames({"seconds": 0.2, "fps": 30}, folder)
        self.assertEqual((result["missing"], result["broken"]), (2, 1))
        self.assertIn("2 frames missing: 4-5", result["faults"])
        self.assertIn("1 frames empty: 3", result["faults"])


class Joints(unittest.TestCase):
    def row(self, opening, bridged, seen=None):
        row = {"joint": ["upper_arm.R", "forearm.R"], "opening_m": opening, "frame": 9, "bridged": bridged}
        if seen is not None:
            row["see_through"] = seen
        return row

    def test_an_open_joint_is_a_fault_and_a_bridge_must_prove_itself(self):
        judge = lambda row: nogap.judge_joints({"joints": [row]})
        self.assertEqual(judge(self.row(0.005, False)), [])
        self.assertIn("opens 16.0 cm", judge(self.row(0.16, False))[0])
        self.assertIn("not checked", judge(self.row(0.16, True))[0])          # a bridge alone proves nothing
        self.assertEqual(judge(self.row(0.16, True, 0.0)), [])
        unmeasured = dict(self.row(0.16, False), see_through=None)
        self.assertIn("no bridge", judge(unmeasured)[0])
        self.assertIn("even with its bridge", judge(self.row(0.16, True, 0.4))[0])
        self.assertIn("see-through", judge(self.row(0.16, False, 0.4))[0])

    def test_the_share_of_backdrop_inside_an_outline(self):
        outline = nogap.hull([(10, 10), (50, 10), (50, 50), (10, 50), (30, 30)])
        self.assertEqual(len(outline), 4)
        clear = np.zeros((60, 60), bool)
        self.assertEqual(nogap.share_inside([outline], clear), 0.0)
        clear[:, :30] = True
        self.assertAlmostEqual(nogap.share_inside([outline], clear), 0.5, delta=0.05)
        self.assertIsNone(nogap.share_inside([], clear))
        self.assertIsNone(nogap.share_inside([[(1, 1), (4, 1), (4, 4)]], clear))

    def test_the_limbs_are_covered(self):
        for side in "LR":
            for pair in (("upper_arm", "forearm"), ("forearm", "hand"), ("thigh", "shin"), ("shin", "foot")):
                self.assertIn(tuple(f"{b}.{side}" for b in pair), nogap.JOINTS)


if __name__ == "__main__":
    unittest.main()
