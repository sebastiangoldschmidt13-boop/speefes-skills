"""Eye proportions: the pupil against the iris and the whole eye, and the range moods may move it in."""
import _env  # noqa: F401
import unittest

from bfs import eyes


def eye(pupil=0.023, iris=0.063, whole=0.105, **extra):
    return dict({"eye_w": whole, "iris_w": iris, "pupil_w": pupil}, **extra)


class Proportions(unittest.TestCase):
    def test_a_third_of_the_iris_passes_and_a_half_is_too_big(self):
        self.assertTrue(eyes.judge({"eyes": {"L": eye(), "R": eye()}})["ok"])
        faults = eyes.judge({"eyes": {"L": eye(pupil=0.0315)}})["faults"]
        self.assertTrue(any("pupil_to_iris" in f for f in faults))

    def test_a_dot_pupil_and_unequal_pupils_are_faults(self):
        self.assertFalse(eyes.judge({"eyes": {"L": eye(pupil=0.008)}})["ok"])
        faults = eyes.judge({"eyes": {"L": eye(pupil=0.019), "R": eye(pupil=0.026)}})["faults"]
        self.assertTrue(any("differ" in f for f in faults))

    def test_the_pupil_sits_in_the_middle(self):
        off = eye(iris_mid=[0.0, 0.0], pupil_mid=[0.02, 0.0])
        self.assertTrue(any("off_centre" in f for f in eyes.judge({"eyes": {"L": off}})["faults"]))

    def test_moods_may_only_move_the_pupil_inside_its_range(self):
        low, high = eyes.scale_range(0.36)
        self.assertAlmostEqual(low * 0.36, 0.26)
        self.assertAlmostEqual(high * 0.36, 0.46)
        wild = {"eyes": {"L": eye()}, "animated": {"L": {"min": 0.5, "max": 1.6}}}
        self.assertFalse(eyes.judge(wild)["ok"])
        kept = {"eyes": {"L": eye(pupil=0.063 * 0.36)}, "animated": {"L": {"min": low, "max": high}}}
        self.assertTrue(eyes.judge(kept)["ok"])
        with self.assertRaises(eyes.EyeError):
            eyes.scale_range(0.0)

    def test_the_build_size_for_a_tall_iris(self):
        self.assertAlmostEqual(eyes.pupil_size_for(0.063, 0.11), 0.36)
        self.assertAlmostEqual(eyes.pupil_size_for(0.1, 0.05), 0.72)
        with self.assertRaises(eyes.EyeError):
            eyes.pupil_size_for(0, 1)


def pose(blink=0.0, iris=(0.0, 0.0, 0.06, 0.11), pupil=(0.02, 0.043, 0.04, 0.063), lid=None, lid_y=-0.2):
    parts = {"eye": [-0.002, -0.002, 0.103, 0.112], "iris": list(iris), "pupil": list(pupil),
             "depth": {"iris": -0.256, "pupil": -0.258}}
    if lid:
        parts["lid"], parts["depth"]["lid"] = list(lid), lid_y
    return {"name": "state", "blink": blink, "eyes": {"L": parts}}


class Motion(unittest.TestCase):
    def test_a_clean_eye_passes_open_looking_and_shut(self):
        left = dict(pose(pupil=(0.032, 0.043, 0.052, 0.063)), name="left")
        shut = dict(pose(1.0, lid=(-0.01, -0.01, 0.11, 0.12), lid_y=-0.262), name="blink")
        self.assertEqual(eyes.judge_motion([pose(), left, shut])["faults"], [])

    def test_faults_are_named(self):
        gone = pose(iris=(0.08, 0.0, 0.14, 0.11), pupil=(0.1, 0.043, 0.12, 0.063))
        self.assertIn("iris leaves the eye", " ".join(eyes.judge_motion([gone])["faults"]))
        loose = pose(pupil=(0.055, 0.043, 0.075, 0.063))
        self.assertIn("pupil leaves the iris", " ".join(eyes.judge_motion([loose])["faults"]))
        half = pose(1.0, lid=(-0.01, 0.05, 0.11, 0.12), lid_y=-0.262)
        self.assertIn("covers only", " ".join(eyes.judge_motion([half])["faults"]))
        under = pose(1.0, lid=(-0.01, -0.01, 0.11, 0.12), lid_y=-0.25)
        self.assertIn("shows through", " ".join(eyes.judge_motion([under])["faults"]))
        stuck = [pose(), dict(pose(), name="left")]
        self.assertIn("do not visibly look", " ".join(eyes.judge_motion(stuck)["faults"]))
        crossed = [dict(pose(), eyes={"L": pose()["eyes"]["L"], "R": pose()["eyes"]["L"]}),
                   dict(pose(), name="left", eyes={"L": pose(pupil=(0.032, 0.043, 0.052, 0.063))["eyes"]["L"],
                                                   "R": pose(pupil=(0.008, 0.043, 0.028, 0.063))["eyes"]["L"]})]
        self.assertIn("different ways", " ".join(eyes.judge_motion(crossed)["faults"]))

    def test_timed_blinks_shut_fully_and_slow_ones_last_longer(self):
        track = {"blink": [0.0] * 150}
        out = eyes.apply_blinks(track, [{"t": 1.0}, {"t": 3.0, "slow": True}], 30)
        report = eyes.blink_report(out["blink"], 30)
        self.assertEqual(report["blinks"], 2)
        self.assertTrue(report["full"])
        self.assertGreater(report["list"][1]["frames"], report["list"][0]["frames"])
        self.assertEqual(track["blink"], [0.0] * 150)


if __name__ == "__main__":
    unittest.main()
