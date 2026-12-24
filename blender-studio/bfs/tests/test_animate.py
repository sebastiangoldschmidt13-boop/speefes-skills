"""Animation plans, poses, speech over moods and the drawn mouth (pure Python)."""
import _env  # noqa: F401
import unittest

from bfs import animate, clips, mood, mouthshape

PLAN = {"schema": "bs.animation.v1", "seconds": 5.0,
        "steps": [{"at_s": 0.0, "walk_to": [0.0, -1.2], "speed": 0.8},
                  {"at_s": 2.0, "pose": "wave", "hold_s": 1.0},
                  {"at_s": 3.4, "turn_to_deg": 90, "over_s": 0.4},
                  {"at_s": 3.6, "hold": "sword", "hand": "R", "for_s": 1.0}]}


def series(clip, bone, channel):
    return {f: v for f, b, c, v in clip["keyframes"] if b == bone and c == channel}


class Poses(unittest.TestCase):
    def test_every_pose_loads(self):
        poses = animate.load_poses()
        self.assertGreaterEqual(len(poses), 15)

    def test_unknown_bone_is_refused(self):
        with self.assertRaises(animate.AnimationError):
            animate.validate_pose({"schema": "bs.pose.v1", "id": "x", "title": "x", "basis": "x",
                                   "bones": {"tail": [0, 0, 0]}})


class Compile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.built = animate.compile_plan(PLAN, 0.75, clip_id="test")

    def test_a_valid_locked_clip(self):
        clip = self.built["clip"]
        clips.validate_clip(clip)
        self.assertTrue(clip["locked"])
        self.assertEqual(clips.frame_count(clip), 120)

    def test_the_root_ends_where_the_walk_goes_and_turns(self):
        y = series(self.built["clip"], "root", "loc_y_m")
        self.assertAlmostEqual(y[120], -1.2, places=4)
        turn = series(self.built["clip"], "root", "rot_z_deg")
        self.assertAlmostEqual(turn[120], 90.0, places=3)
        self.assertAlmostEqual(turn[30], 0.0, places=3)          # walking toward -y faces the camera

    def test_the_walk_is_paced_to_the_legs(self):
        walk = self.built["report"]["walks"][0]
        self.assertAlmostEqual(walk["cycles"], 1.2 / animate.stride_m(0.75), places=2)

    def test_the_arms_rest_by_the_sides_and_the_wave_raises_one(self):
        arm = series(self.built["clip"], "upper_arm.R", "rot_y_deg")
        self.assertAlmostEqual(arm[119], -(animate.A_POSE_DEG - animate.ARM_HANG_DEG), delta=0.01)
        self.assertGreater(arm[60], 80.0)

    def test_props_are_listed_for_their_time(self):
        self.assertEqual(self.built["props"], [{"prop": "sword", "hand": "R", "from_s": 3.6, "to_s": 4.6}])

    def test_a_pose_at_the_start_is_there_at_once(self):
        built = animate.compile_plan({"schema": "bs.animation.v1", "seconds": 2,
                                      "steps": [{"at_s": 0, "pose": "sit", "hold_s": 2}]}, 0.9)
        self.assertAlmostEqual(series(built["clip"], "thigh.L", "rot_x_deg")[0], -88.0, places=3)

    def test_overlapping_walks_are_refused(self):
        bad = {"schema": "bs.animation.v1", "seconds": 8, "steps": [
            {"at_s": 0, "walk_to": [0, -3]}, {"at_s": 1, "walk_to": [1, 0]}]}
        with self.assertRaises(animate.AnimationError):
            animate.compile_plan(bad, 0.8)

    def test_bad_steps_are_refused(self):
        for step in ({"at_s": 0}, {"at_s": 0, "pose": "nope"}, {"at_s": 0, "walk_to": [1, 1], "speed": 9}):
            with self.assertRaises(animate.AnimationError):
                animate.validate({"schema": "bs.animation.v1", "seconds": 3, "steps": [step]}, animate.load_poses())

    def test_a_mood_on_a_locked_clip_keeps_its_pace(self):
        moods = mood.load_moods()
        behaviour = mood.load_behaviour("plain", moods)
        built = mood.build(mood.single("excited", 5.0), self.built["clip"], moods, behaviour)
        self.assertEqual(built["report"]["tempo"], 1.0)
        for name in ("happy", "excited", "sad"):          # posture is added; the resting arm is not scaled
            out = mood.build(mood.single(name, 5.0), self.built["clip"], moods, behaviour)["clip"]
            extra = moods[name]["posture"].get("upper_arm", {}).get("out_deg", 0.0) * behaviour["expressiveness"]
            for frame in (5, 60):
                was = series(self.built["clip"], "upper_arm.R", "rot_y_deg")[frame]
                now = series(out, "upper_arm.R", "rot_y_deg")[frame]
                self.assertAlmostEqual(now, was + extra, delta=abs(extra) * 0.25 + 0.5, msg=f"{name} frame {frame}")


class Speech(unittest.TestCase):
    def setUp(self):
        self.moods = mood.load_moods()
        self.behaviour = mood.load_behaviour("plain", self.moods)
        self.base = clips.load_clip(mood.data_dir("animations") / "idle-breathe.json")

    def test_the_mouth_follows_the_line_and_the_smile_stays(self):
        curve = {"fps": 24, "frames": 24, "jaw_open": [0.0, 0.9] * 12, "round": [0.5] * 24}
        built = mood.build(mood.single("happy", 3.0), self.base, self.moods, self.behaviour, speech=[(1.0, curve)])
        face = built["face"]
        self.assertAlmostEqual(face["mouth"][25], 0.9, places=3)
        self.assertGreater(face["smile"][25], 0.3)
        self.assertAlmostEqual(face["mouth"][0], face["mouth"][70], places=3)       # back to the mood's mouth
        self.assertEqual(built["report"]["speech"][0]["cut_off_s"], 0.0)

    def test_a_line_longer_than_the_shot_is_reported(self):
        curve = {"fps": 24, "frames": 72, "jaw_open": [0.5] * 72, "round": [0.0] * 72}
        built = mood.build(mood.single("sad", 2.0), self.base, self.moods, self.behaviour, speech=[(0.5, curve)])
        self.assertGreater(built["report"]["speech"][0]["cut_off_s"], 1.0)

    def test_every_mood_has_a_smile_value(self):
        for name, data in self.moods.items():
            self.assertIn("smile", data["face"], name)


class Mouth(unittest.TestCase):
    FACE = {"head_box": [[-0.25, -0.25, 1.35], [0.25, 0.25, 1.83]],
            "eyes": {"L": {"box": [0.62, 0.65, 0.83, 0.88]}, "R": {"box": [0.17, 0.65, 0.38, 0.88]}}, "mouth": None}

    def test_it_sits_between_chin_and_eyes_and_never_leaves_them(self):
        plan = mouthshape.layout(self.FACE)
        eyes_low = 1.83 - 0.88 * 0.48
        for key in (None,) + mouthshape.KEYS:
            for _, top, bottom in mouthshape.columns(plan, key):
                self.assertGreaterEqual(bottom, 1.35 - 1e-6, key)
                self.assertLessEqual(top, eyes_low + 1e-3, key)
        self.assertGreater(plan["open_down"], 0.015)

    def test_smile_lifts_the_corners(self):
        plan = mouthshape.layout(self.FACE)
        rest, smile = mouthshape.columns(plan), mouthshape.columns(plan, "smile")
        self.assertGreater(smile[0][1], rest[0][1])
        self.assertLess(smile[6][1], rest[6][1])

    def test_a_painted_mouth_is_covered(self):
        face = dict(self.FACE, mouth={"box": [0.35, 0.9, 0.65, 0.97]})
        self.assertIsNotNone(mouthshape.layout(face)["cover"])

    def test_key_values_split_smile_and_frown(self):
        values = mouthshape.key_values({"mouth": [0.2], "smile": [-0.6]})
        self.assertEqual((values["smile"], values["frown"]), ([0.0], [0.6]))


if __name__ == "__main__":
    unittest.main()
