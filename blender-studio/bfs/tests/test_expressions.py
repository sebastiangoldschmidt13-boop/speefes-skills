"""Facial expressions: the data, the time line, and the checks on a posed face."""
import _env  # noqa: F401
import unittest

from bfs import expressions

KNOWN = expressions.load_all()


def track(count=60):
    return {"frames": count, "fps": 30, "blink": [0.1] * count, "mouth": [0.0] * count, "smile": [0.0] * count,
            "brow_raise": [0.0] * count, "brow_inner_up_deg": [0.0] * count, "pupil": [1.0] * count,
            "look_x": [0.0] * count, "look_y": [0.0] * count}


class Data(unittest.TestCase):
    def test_the_shipped_expressions_are_valid_and_cover_the_basics(self):
        for ident in ("neutral", "calm-closed", "happy", "laugh", "determined", "angry", "battle-cry", "focused",
                      "surprised", "scared", "sad", "tired", "smug", "wink"):
            self.assertIn(ident, KNOWN)

    def test_bad_values_are_refused(self):
        base = dict(KNOWN["neutral"])
        for face in ({"lid": 2}, {"smirk": 1}, {"mouth_L": 0.2}, {"lid": True}):
            with self.assertRaises(expressions.ExpressionError):
                expressions.validate(dict(base, face=face))


class Timeline(unittest.TestCase):
    def test_a_time_line_eases_from_the_mood_into_each_expression(self):
        out = expressions.apply(track(), [{"t": 0.5, "id": "angry"}, {"t": 1.5, "id": "calm-closed", "ease_s": 0.2}], 30)
        self.assertEqual(out["blink"][0], 0.1)                                      # before the first: the mood
        self.assertAlmostEqual(out["blink"][30], KNOWN["angry"]["face"]["lid"], places=3)
        self.assertAlmostEqual(out["blink"][-1], 1.0, places=3)
        mid = out["blink"][int(1.6 * 30)]
        self.assertTrue(KNOWN["angry"]["face"]["lid"] < mid < 1.0)
        self.assertEqual(len(out["lid_tilt"]), 60)
        self.assertEqual(track()["blink"][30], 0.1)

    def test_one_eye_can_differ(self):
        out = expressions.apply(track(), [{"t": 0.0, "id": "wink"}], 30)
        self.assertAlmostEqual(out["blink_L"][-1], 1.0)
        self.assertAlmostEqual(out["blink_R"][-1], 0.05)

    def test_bad_time_lines_are_refused(self):
        for line in ([{"t": 0, "id": "nope"}], [{"t": 1, "id": "sad"}, {"t": 1, "id": "sad"}],
                     [{"t": 0, "id": "sad", "ease_s": 0}]):
            with self.assertRaises(expressions.ExpressionError):
                expressions.apply(track(), line, 30)

    def test_the_sheet_has_one_frame_per_expression(self):
        ids, frames = expressions.sheet_track(KNOWN)
        self.assertEqual(frames["frames"], len(ids))
        self.assertEqual(frames["blink_L"][ids.index("wink")], 1.0)


class Posed(unittest.TestCase):
    EYE = {"eye": [0, 0, 0.1, 0.11], "pupil": [0.03, 0.04, 0.05, 0.06], "depth": {"pupil": -0.258, "lid": -0.262}}

    def test_open_eyes_show_pupils_and_shut_eyes_are_covered(self):
        shut = {"L": dict(self.EYE, lid=[-0.01, -0.01, 0.11, 0.12])}
        self.assertEqual(expressions.judge_pose(KNOWN["calm-closed"], shut), [])
        self.assertTrue(expressions.judge_pose(KNOWN["neutral"], shut))
        open_eye = {"L": dict(self.EYE, lid=[-0.01, 0.1, 0.11, 0.12])}
        self.assertEqual(expressions.judge_pose(KNOWN["neutral"], open_eye), [])
        brow = {"L": dict(self.EYE, brow=[0.0, 0.03, 0.1, 0.07])}
        self.assertIn("brow", expressions.judge_pose(KNOWN["neutral"], brow)[0])


if __name__ == "__main__":
    unittest.main()
