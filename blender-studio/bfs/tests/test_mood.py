"""Moods and behaviour: the data, the feeling over time, and the clip and face track that come out."""

import copy
import itertools
import json
import unittest

import _env

from bfs import clips, mood

DATA = _env.CODE_ROOT / "data"


def base(name="walk-cycle"):
    return clips.load_clip(DATA / "animations" / f"{name}.json")


class Data(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.moods = mood.load_moods()

    def test_moods_and_behaviours_load_and_point_at_real_stage_presets(self):
        self.assertGreaterEqual(len(self.moods), 16)
        presets = DATA / "presets"
        names = {"angle": json.loads((presets / "angles.json").read_text(encoding="utf-8"))["angles"],
                 "lighting_rig": json.loads((presets / "lighting.json").read_text(encoding="utf-8"))["rigs"],
                 "motion_style": json.loads((presets / "motion-styles.json").read_text(encoding="utf-8"))["styles"],
                 "grade": json.loads((presets / "grades.json").read_text(encoding="utf-8"))["grades"]}
        for m in self.moods.values():
            for key, value in m.get("stage", {}).items():
                known = names[key]
                ids = set(known) if isinstance(known, dict) else {x["id"] for x in known}
                self.assertIn(value, ids, f"{m['id']}: {key}")
        files = sorted((DATA / "behaviours").glob("*.json"))
        self.assertGreaterEqual(len(files), 5)
        for path in files:
            mood.load_behaviour(path.stem, self.moods)

    def test_bad_moods_are_refused(self):
        good = self.moods["happy"]
        for change in ({"posture": {"thigh": {"rot_x_deg": 5}}}, {"posture": {"head": {"out_deg": 5}}},
                       {"posture": {"head": {"rot_x_deg": 200}}}, {"motion": {"tempo": 5}},
                       {"motion": {"tempo": 1, "sway_deg": 2}}, {"face": {"mouth": 0.5}},
                       {"face": {"blinks_per_min": 10, "ears": 1}}, {"stage": {"music": "x"}}):
            with self.assertRaises(mood.MoodError, msg=str(change)):
                mood.validate_mood(dict(copy.deepcopy(good), **change))
        with self.assertRaises(mood.MoodError):
            mood.validate_behaviour(dict(mood.load_behaviour("plain", self.moods), default_mood="hungry"), self.moods)


class Feelings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.moods = mood.load_moods()
        cls.plain = mood.load_behaviour("plain", cls.moods)

    def test_a_feeling_rises_holds_and_fades(self):
        self.assertEqual(mood.envelope(0.5, 1.0, 0.5, 1.0, 1.0, 1.0), 0.0)
        self.assertAlmostEqual(mood.envelope(1.25, 1.0, 0.5, 1.0, 1.0, 0.8), 0.4)
        self.assertEqual(mood.envelope(2.0, 1.0, 0.5, 1.0, 1.0, 0.8), 0.8)
        self.assertAlmostEqual(mood.envelope(3.0, 1.0, 0.5, 1.0, 1.0, 0.8), 0.4)
        self.assertEqual(mood.envelope(4.0, 1.0, 0.5, 1.0, 1.0, 0.8), 0.0)

    def test_an_event_moves_the_character_and_it_comes_back(self):
        plan = {"schema": mood.PLAN_SCHEMA, "seconds": 8, "events": [{"at_s": 1.0, "event": "sees-monster"}]}
        mood.validate_plan(plan, self.moods, self.plain)
        self.assertEqual(mood.weights(plan, self.plain, 0.5), {"neutral": 1.0})
        self.assertEqual(mood.weights(plan, self.plain, 2.0), {"scared": 1.0})
        self.assertEqual(mood.weights(plan, self.plain, 7.0), {"neutral": 1.0})
        for t in (1.05, 2.9, 3.4):
            self.assertAlmostEqual(sum(mood.weights(plan, self.plain, t).values()), 1.0)

    def test_two_feelings_share_and_never_add_past_one(self):
        plan = {"schema": mood.PLAN_SCHEMA, "seconds": 4,
                "ranges": [{"from_s": 0, "to_s": 4, "mood": "happy"}, {"from_s": 0, "to_s": 4, "mood": "scared"}]}
        w = mood.weights(plan, self.plain, 1.0)
        self.assertEqual(set(w), {"happy", "scared"})
        self.assertAlmostEqual(w["happy"], 0.5)

    def test_the_same_event_lands_differently_on_different_characters(self):
        plan = {"schema": mood.PLAN_SCHEMA, "seconds": 4, "events": [{"at_s": 0.0, "event": "sees-monster"}]}
        hero = mood.load_behaviour("hero", self.moods)
        timid = mood.load_behaviour("timid", self.moods)
        self.assertIn("determined", mood.weights(plan, hero, 1.0))
        self.assertIn("scared", mood.weights(plan, timid, 1.0))

    def test_unknown_events_and_moods_are_refused(self):
        for extra in ({"events": [{"at_s": 0, "event": "sees-cake"}]},
                      {"ranges": [{"from_s": 0, "to_s": 1, "mood": "hungry"}]},
                      {"ranges": [{"from_s": 1, "to_s": 0.5, "mood": "sad"}]}):
            with self.assertRaises(mood.MoodError, msg=str(extra)):
                mood.validate_plan(dict({"schema": mood.PLAN_SCHEMA, "seconds": 2}, **extra), self.moods, self.plain)


class Output(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.moods = mood.load_moods()
        cls.plain = mood.load_behaviour("plain", cls.moods)
        cls.walk = base()
        cls.built = {m: mood.build(mood.single(m, 4.0), cls.walk, cls.moods, cls.plain) for m in cls.moods}

    def test_every_mood_gives_a_valid_clip(self):
        for m, built in self.built.items():
            clips.validate_clip(built["clip"])
            self.assertEqual(clips.frame_count(built["clip"]), 96, m)
            self.assertEqual(len(built["face"]["blink"]), 97, m)

    def test_neutral_is_the_base_walk_unchanged(self):
        out = clips.per_frame_values(self.built["neutral"]["clip"])
        src = clips.per_frame_values(self.walk)
        for f in (0, 7, 24, 48):
            for bone, chans in src[f].items():
                for channel, v in chans.items():
                    self.assertAlmostEqual(out[f][bone][channel], v, places=4, msg=f"{f} {bone} {channel}")

    def test_every_pair_of_moods_differs(self):
        numbers = {m: mood.measures(b) for m, b in self.built.items()}
        for a, b in itertools.combinations(sorted(numbers), 2):
            different = [k for k in numbers[a] if abs(numbers[a][k] - numbers[b][k]) > 0.5
                         or (k in ("tempo", "mouth", "brow_raise", "lid_mean") and abs(numbers[a][k] - numbers[b][k]) > 0.02)]
            self.assertGreaterEqual(len(different), 2, f"{a} and {b} look the same: {numbers[a]}")

    def test_the_numbers_point_the_right_way(self):
        n = {m: mood.measures(b) for m, b in self.built.items()}
        self.assertGreater(n["sad"]["head_pitch_deg"], n["neutral"]["head_pitch_deg"] + 10)
        self.assertLess(n["proud"]["head_pitch_deg"], n["neutral"]["head_pitch_deg"] - 5)
        self.assertGreater(n["happy"]["arm_swing_deg"], n["neutral"]["arm_swing_deg"] * 1.2)
        self.assertLess(n["sad"]["arm_swing_deg"], n["neutral"]["arm_swing_deg"] * 0.6)
        self.assertGreater(n["scared"]["shake_deg"], 3)
        self.assertGreater(n["nervous"]["blinks"], n["scared"]["blinks"])
        self.assertGreater(n["tired"]["lid_mean"], 0.4)
        self.assertLess(n["angry"]["brow_tilt_deg"], -20)
        self.assertGreater(n["sad"]["brow_tilt_deg"], 20)
        self.assertLess(n["tired"]["tempo"], 1.0)
        self.assertGreater(n["excited"]["tempo"], 1.2)

    def test_arms_move_outward_on_both_sides(self):
        values = mood.posture_values(self.moods["angry"])
        self.assertLess(values[("upper_arm.L", "rot_y_deg")], 0)
        self.assertGreater(values[("upper_arm.R", "rot_y_deg")], 0)
        self.assertEqual(values[("upper_arm.L", "rot_y_deg")], -values[("upper_arm.R", "rot_y_deg")])

    def test_legs_get_only_the_base_movement_scaled(self):
        for m, built in self.built.items():
            self.assertNotIn(("root", "rot_x_deg"), {(r[1], r[2]) for r in built["clip"]["keyframes"]}, m)
        src = clips.per_frame_values(self.walk)
        sad = self.built["sad"]
        out = clips.per_frame_values(sad["clip"])
        tempo = sad["report"]["tempo"]
        for f in (5, 20, 60):
            want = mood.base_sample(src, 48, True, f * tempo, "thigh.L", "rot_x_deg") * 0.7
            self.assertAlmostEqual(out[f]["thigh.L"]["rot_x_deg"], want, places=3)

    def test_a_blink_always_closes_the_eye_and_the_same_seed_repeats(self):
        built = self.built["nervous"]
        self.assertGreater(built["face"]["blinks"], 1)
        self.assertEqual(max(built["face"]["blink"]), 1.0)
        again = mood.build(mood.single("nervous", 4.0), self.walk, self.moods, self.plain)
        self.assertEqual(again["face"], built["face"])

    def test_expressiveness_shrinks_the_feeling(self):
        quiet = dict(self.plain, expressiveness=0.5)
        small = mood.measures(mood.build(mood.single("sad", 4.0), self.walk, self.moods, quiet))
        big = mood.measures(self.built["sad"])
        self.assertAlmostEqual(small["head_pitch_deg"], big["head_pitch_deg"] / 2, places=1)

    def test_the_eyes_move_as_the_mood_says_and_pupils_change_size(self):
        n = {m: mood.measures(b) for m, b in self.built.items()}
        self.assertGreater(n["nervous"]["eye_travel"], n["determined"]["eye_travel"] * 5)
        self.assertLess(n["sad"]["look_y"], -0.5)
        self.assertGreater(n["bored"]["look_x"], 0.4)
        self.assertGreater(n["excited"]["pupil"], 1.3)
        self.assertLess(n["scared"]["pupil"], 0.7)
        for built in self.built.values():
            face = built["face"]
            self.assertTrue(all(-1 <= v <= 1 for v in face["look_x"] + face["look_y"]))
            self.assertEqual(len(face["look_x"]), face["frames"])

    def test_a_look_in_the_plan_sends_the_eyes_there_and_back(self):
        plan = mood.single("determined", 4.0)
        plan["looks"] = [{"at_s": 1.0, "x": -1.0, "y": 0.5, "hold_s": 1.0}]
        face = mood.build(plan, self.walk, self.moods, self.plain)["face"]
        self.assertAlmostEqual(face["look_x"][36], -1.0, places=3)
        self.assertAlmostEqual(face["look_y"][36], 0.5, places=3)
        self.assertLess(abs(face["look_x"][12]), 0.2)
        self.assertLess(abs(face["look_x"][84]), 0.2)
        with self.assertRaises(mood.MoodError):
            mood.validate_plan(dict(plan, looks=[{"at_s": 1, "x": 2}]), self.moods, self.plain)

    def test_pupils_follow_the_shot_and_the_light(self):
        plan = mood.single("neutral", 4.0)
        plan["pupils"] = [{"at_s": 0.5, "size": 2.0, "hold_s": 0.5}, {"at_s": 2.0, "size": 0.3, "hold_s": 0.5}]
        sizes = mood.build(plan, self.walk, self.moods, self.plain)["face"]["pupil"]
        self.assertAlmostEqual(sizes[0], 1.0, places=3)
        self.assertAlmostEqual(sizes[22], 2.0, places=3)            # held big
        self.assertAlmostEqual(sizes[58], 0.3, places=3)            # held small
        self.assertAlmostEqual(sizes[90], 1.0, places=3)            # back to the mood's size
        dark = mood.build(dict(mood.single("neutral", 2.0), light=0.0), self.walk, self.moods, self.plain)["face"]["pupil"]
        bright = mood.build(dict(mood.single("neutral", 2.0), light=1.0), self.walk, self.moods, self.plain)["face"]["pupil"]
        self.assertAlmostEqual(dark[10], 1.3, places=3)
        self.assertAlmostEqual(bright[10], 0.7, places=3)
        for bad in ({"light": 2}, {"pupils": [{"at_s": 0, "size": 9}]}, {"pupils": [{"size": 1}]}):
            with self.assertRaises(mood.MoodError, msg=str(bad)):
                mood.validate_plan(dict(mood.single("neutral", 2.0), **bad), self.moods, self.plain)

    def test_on_twos_holds_every_pose_for_two_frames(self):
        built = mood.hold(self.built["excited"], 2)
        clips.validate_clip(built["clip"])
        values = {(f, b, c): v for f, b, c, v in built["clip"]["keyframes"]}
        for (f, b, c), v in values.items():
            if f % 2:
                self.assertEqual(v, values[(f - 1, b, c)])
        self.assertTrue(any(v != values[(0, b, c)] for (f, b, c), v in values.items() if f == 2))
        self.assertTrue(all(built["face"]["blink"][i] == built["face"]["blink"][i - 1] for i in range(1, 97, 2)))
        self.assertIs(mood.hold(self.built["calm"], 1), self.built["calm"])
        with self.assertRaises(mood.MoodError):
            mood.hold(self.built["calm"], 9)

    def test_it_works_on_an_idle_base_too(self):
        built = mood.build(mood.single("excited", 2.0), base("idle-breathe"), self.moods, self.plain)
        clips.validate_clip(built["clip"])
        self.assertIn("upper_arm.R", built["clip"]["bones_used"])


if __name__ == "__main__":
    unittest.main()
