"""Bone maps, main models and the auto-rig joints (pure Python)."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

from bfs import autorig, bonemap, clips, models

R15 = ["HumanoidRootPart", "LowerTorso", "UpperTorso", "Head", "LeftUpperArm", "LeftLowerArm", "LeftHand",
       "RightUpperArm", "RightLowerArm", "RightHand", "LeftUpperLeg", "LeftLowerLeg", "LeftFoot", "RightUpperLeg",
       "RightLowerLeg", "RightFoot"]


class BoneMaps(unittest.TestCase):
    def test_standard_r15_and_rigify_are_told_apart(self):
        self.assertEqual(bonemap.detect(["head", "hips", "spine"])[0], "standard")
        self.assertEqual(bonemap.detect(R15)[0], "roblox-r15")
        rigify = ["head", "hips", "torso", "upper_arm_fk.L", "thigh_fk.L"]
        self.assertEqual(bonemap.detect(rigify)[0], "rigify")
        self.assertEqual(bonemap.detect(["bone", "bone.001"]), (None, None))

    def test_r15_takes_the_chest_turn_on_the_upper_torso(self):
        data = bonemap.detect(R15)[1]
        plan = {"spine": {"rot": [(0, (1.0, 0.0, 0.0))]}, "chest": {"rot": [(0, (2.0, 0.0, 0.0)), (4, (6.0, 0.0, 0.0))]},
                "brow.L": {"rot": [(0, (0.0, 1.0, 0.0))]}}
        out = bonemap.translate(plan, data)
        self.assertEqual(out["UpperTorso"]["rot"], [(0, (3.0, 0.0, 0.0)), (4, (7.0, 0.0, 0.0))])
        self.assertIn("brow.L", out)
        self.assertNotIn("chest", out)
        self.assertEqual(bonemap.translate(out, data)["UpperTorso"], out["UpperTorso"])

    def test_every_map_covers_the_walk(self):
        walk = clips.load_clip(Path(__file__).resolve().parents[2] / "data" / "animations" / "walk-cycle.json")
        for ident, data in bonemap.available().items():
            for bone in ("hips", "upper_arm.L", "thigh.R", "foot.L"):
                self.assertIn(bone, data["map"], ident)
        self.assertTrue(walk["bones_used"])


class MainModels(unittest.TestCase):
    def test_the_data_file_is_valid_and_its_files_exist(self):
        data = models.load()
        self.assertEqual(data["default_target"], "minecraft")
        for target in data["models"]:
            for kind in models.KINDS:
                self.assertTrue(Path(models.resolve(f"main:{target}", kind)).is_file(), f"{target} {kind}")

    def test_other_values_pass_through_and_unknown_targets_fail(self):
        self.assertEqual(models.resolve("a.blend"), "a.blend")
        with self.assertRaises(models.ModelError):
            models.resolve("main:nobody")

    def test_paths_outside_the_library_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "data").mkdir()
            bad = {"schema": models.SCHEMA, "default_target": "x", "models": {"x": {
                "title": "x", "acting": "../x.blend", "plain": "library/x.blend", "face_map": "library/x.json"}}}
            (Path(d) / "data" / "main-models.json").write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(models.ModelError):
                models.load(d)


class AutoRig(unittest.TestCase):
    def test_part_names(self):
        for name, role in (("Head", "head"), ("HatLayer", "head"), ("Body", "torso"), ("Jacket", "torso"),
                           ("RightArm", "arm.R"), ("left_leg", "leg.L"), ("LeftSleeve", "arm.L"),
                           ("RightPants", "leg.R"), ("arm.L", "arm.L"), ("cube.001", None)):
            self.assertEqual(autorig.part_role(name), role, name)

    def test_parts_give_the_standard_bones_with_joints_in_order(self):
        bounds = {"head": ((-0.25, -0.25, 1.35), (0.25, 0.25, 1.8)), "torso": ((-0.22, -0.11, 0.68), (0.22, 0.11, 1.35)),
                  "arm.L": ((0.22, -0.11, 0.68), (0.44, 0.11, 1.35)), "arm.R": ((-0.44, -0.11, 0.68), (-0.22, 0.11, 1.35)),
                  "leg.L": ((0.0, -0.11, 0.0), (0.22, 0.11, 0.68)), "leg.R": ((-0.22, -0.11, 0.0), (0.0, 0.11, 0.68))}
        bones = autorig.joints_from_parts(bounds)
        for name in clips.STANDARD_BONES:
            self.assertIn(name, bones)
        self.assertGreater(bones["upper_arm.L"][0][2], bones["forearm.L"][0][2])
        self.assertGreater(bones["forearm.L"][0][2], bones["hand.L"][0][2])
        self.assertGreater(bones["thigh.R"][0][2], bones["shin.R"][0][2])
        self.assertGreater(bones["upper_arm.L"][0][0], 0)
        self.assertLess(bones["upper_arm.R"][0][0], 0)

    def test_a_head_and_torso_are_needed(self):
        with self.assertRaises(autorig.RigFitError):
            autorig.joints_from_parts({"head": ((0, 0, 1), (1, 1, 2))})

    def test_shape_mode_needs_arms_on_their_sides(self):
        tips = {"L": (0.7, 0.0, 1.1), "R": (-0.7, 0.0, 1.1)}
        bones = autorig.joints_from_shape(0.0, 1.8, tips)
        self.assertEqual(bones["hand.L"][1], tips["L"])
        with self.assertRaises(autorig.RigFitError):
            autorig.joints_from_shape(0.0, 1.8, {"L": (-0.1, 0, 1), "R": (-0.7, 0, 1)})


if __name__ == "__main__":
    unittest.main()
