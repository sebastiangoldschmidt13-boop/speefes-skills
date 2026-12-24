"""Tests for bfs.accessory: the catalogue, bone names on the three rigs, argument parsing, the plan, and the judging of
measured numbers. Pure Python: no Blender runs here. The Blender proof is the real-file check (see the skill
bfs-accessories)."""

import unittest

from _env import TempRootsCase  # noqa: F401  (sets temp roots for anything that reads them)

from bfs import accessory as acc


BLOCK = ["root", "hips", "spine", "chest", "neck", "head", "jaw", "shoulder.L", "upper_arm.L", "forearm.L", "hand.L",
         "shoulder.R", "upper_arm.R", "forearm.R", "hand.R", "thigh.L", "shin.L", "foot.L", "thigh.R", "shin.R", "foot.R"]
R15 = ["HumanoidRootPart", "LowerTorso", "UpperTorso", "Head", "LeftUpperArm", "LeftLowerArm", "LeftHand",
       "RightUpperArm", "RightLowerArm", "RightHand", "LeftUpperLeg", "LeftLowerLeg", "LeftFoot", "RightUpperLeg",
       "RightLowerLeg", "RightFoot"]
RIGIFY = ["root", "DEF-spine", "DEF-spine.001", "DEF-spine.002", "DEF-spine.003", "DEF-spine.004", "DEF-spine.005",
          "DEF-spine.006", "DEF-upper_arm.L", "DEF-forearm.L", "DEF-hand.L", "DEF-upper_arm.R", "DEF-forearm.R",
          "DEF-hand.R"]

REQUIRED_ITEMS = {"cap", "hood", "headband", "glasses", "scarf", "sash", "belt", "cape", "backpack",
                  "shoulder-pads", "wrist-band"}


def measure(pairs):
    """A measure dict for judge() from (name, item, bone, expect, textured, [(pose, sink, float)]) tuples."""
    objects = []
    for name, item, bone, expect, textured, poses in pairs:
        objects.append({"name": name, "item": item, "bone": bone, "expect_bone": expect, "parent_type": "BONE",
                        "textured": textured, "material": "m",
                        "poses": [{"pose": p, "sink_m": s, "float_m": f, "verts": 10} for p, s, f in poses]})
    return {"objects": objects, "missing_bones": []}


class CatalogueTests(unittest.TestCase):
    def test_every_required_item_is_listed_with_a_bone_and_texture(self):
        self.assertTrue(REQUIRED_ITEMS <= set(acc.ITEMS))
        for name in REQUIRED_ITEMS:
            spec = acc.ITEMS[name]
            self.assertIn(spec["texture"], acc.TEXTURES)
            keys = [spec["bone"] + ".L"] if spec.get("sides") else [spec["bone"]]
            self.assertTrue(all(k in acc.KEYS for k in keys), name)
            self.assertEqual(len(spec["colour"]), 3)
            self.assertTrue(all(0.0 <= c <= 1.0 for c in spec["colour"]))

    def test_sided_items_are_the_shoulder_pads_and_wrist_bands(self):
        sided = {n for n, s in acc.ITEMS.items() if s.get("sides")}
        self.assertEqual(sided, {"shoulder-pads", "wrist-band"})

    def test_limits_are_stated_and_within_the_scene_check_limits(self):
        self.assertLessEqual(acc.SINK_LIMIT_M, 0.02)     # the scene check flags 2 cm inside
        self.assertLess(acc.FLOAT_LIMIT_M, 0.03)


class BoneNames(unittest.TestCase):
    def test_block_rig(self):
        got = acc.bones_for(BLOCK)
        self.assertEqual(got["head"], "head")
        self.assertEqual(got["neck"], "neck")
        self.assertEqual(got["upper_arm.L"], "upper_arm.L")

    def test_r15_has_no_neck_and_no_chest_so_they_fall_back(self):
        got = acc.bones_for(R15)
        self.assertEqual(got["head"], "Head")
        self.assertEqual(got["neck"], "Head")          # fallback: a neck band rides on the head
        self.assertEqual(got["chest"], "UpperTorso")   # fallback: the chest rides on the upper torso
        self.assertEqual(got["spine"], "UpperTorso")
        self.assertEqual(got["hips"], "LowerTorso")
        self.assertEqual(got["upper_arm.R"], "RightUpperArm")

    def test_rigify_deform_bones_are_found_by_extra_aliases(self):
        got = acc.bones_for(RIGIFY)
        self.assertEqual(got["upper_arm.L"], "DEF-upper_arm.L")
        self.assertEqual(got["head"], "DEF-spine.006")

    def test_unknown_rig_gives_none_not_a_guess(self):
        self.assertIsNone(acc.resolve_bone("head", ["bone_1", "bone_2"]))

    def test_side_needed_for_sided_items(self):
        self.assertEqual(acc.bone_key_for("shoulder-pads", "L"), "upper_arm.L")
        with self.assertRaises(acc.AccessoryError):
            acc.bone_key_for("shoulder-pads", None)
        self.assertEqual(acc.bone_key_for("cap"), "head")


class ParseAdd(unittest.TestCase):
    def test_colour_belongs_to_the_item_before_it(self):
        got = acc.parse_add(["--item", "cap", "--colour", "0.1,0.2,0.3", "--item", "sash"])
        self.assertEqual(got, [{"item": "cap", "colour": [0.1, 0.2, 0.3]}, {"item": "sash", "colour": None}])

    def test_unknown_item_is_refused(self):
        with self.assertRaises(acc.AccessoryError):
            acc.parse_add(["--item", "tiara"])

    def test_colour_out_of_range_is_refused(self):
        with self.assertRaises(acc.AccessoryError):
            acc.parse_colour("1.5,0,0")
        with self.assertRaises(acc.AccessoryError):
            acc.parse_colour("0.1,0.2")
        with self.assertRaises(acc.AccessoryError):
            acc.parse_add(["--colour", "0,0,0"])

    def test_no_items_is_refused(self):
        with self.assertRaises(acc.AccessoryError):
            acc.parse_add([])


class Plan(unittest.TestCase):
    def test_sided_item_makes_two_objects(self):
        plan = acc.make_plan([{"item": "wrist-band", "colour": None}], "a.blend", "b.blend")
        keys = [(o["key"], o["side"]) for o in plan["objects"]]
        self.assertEqual(keys, [("forearm.L", "L"), ("forearm.R", "R")])
        self.assertEqual(acc.validate_plan(plan), [])

    def test_default_colour_comes_from_the_catalogue(self):
        plan = acc.make_plan([{"item": "cape", "colour": None}], "a", "b")
        self.assertEqual(plan["objects"][0]["colour"], acc.ITEMS["cape"]["colour"])

    def test_bad_plan_is_reported(self):
        bad = {"schema": acc.SCHEMA, "objects": [{"item": "x", "shape": "nope", "texture": "knit"}]}
        self.assertTrue(acc.validate_plan(bad))
        self.assertTrue(acc.validate_plan({"schema": "other"}))


class Judging(unittest.TestCase):
    def test_a_good_piece_passes(self):
        verdict = acc.judge(measure([("ACC_cape_sheet", "cape", "chest", "chest", True,
                                      [("rest", 0.0, 0.002), ("head-turn", 0.001, 0.004)])]))
        self.assertTrue(verdict["ok"])
        self.assertTrue(verdict["items"]["cape"]["ok"])

    def test_sunk_beyond_the_limit_fails(self):
        verdict = acc.judge(measure([("ACC_cap_dome", "cap", "head", "head", True, [("rest", 0.012, 0.001)])]))
        self.assertFalse(verdict["ok"])
        self.assertTrue(any(c["check"] == "sink" and not c["ok"] for c in verdict["checks"]))

    def test_sink_at_the_limit_passes(self):
        verdict = acc.judge(measure([("ACC_a", "belt", "hips", "hips", True, [("rest", acc.SINK_LIMIT_M, 0.0)])]))
        self.assertTrue(verdict["ok"])

    def test_floating_fails(self):
        verdict = acc.judge(measure([("ACC_b", "sash", "hips", "hips", True, [("rest", 0.0, 0.03)])]))
        self.assertFalse(verdict["ok"])
        self.assertTrue(any(c["check"] == "float" and not c["ok"] for c in verdict["checks"]))

    def test_untextured_fails(self):
        verdict = acc.judge(measure([("ACC_c", "scarf", "neck", "neck", False, [("rest", 0.0, 0.001)])]))
        self.assertFalse(verdict["ok"])

    def test_wrong_bone_fails(self):
        verdict = acc.judge(measure([("ACC_d", "cap", "chest", "head", True, [("rest", 0.0, 0.001)])]))
        self.assertFalse(verdict["ok"])

    def test_no_pose_measured_is_not_checked_and_not_ok(self):
        verdict = acc.judge(measure([("ACC_e", "cap", "head", "head", True, [])]))
        self.assertFalse(verdict["ok"])
        self.assertTrue(any(c["check"] == "pose" and not c["ok"] for c in verdict["checks"]))

    def test_missing_bone_is_listed_as_not_checked(self):
        m = measure([("ACC_f", "cap", "head", "head", True, [("rest", 0.0, 0.001)])])
        m["missing_bones"] = ["wrist-band L: forearm.L"]
        verdict = acc.judge(m)
        self.assertIn("no bone for wrist-band L: forearm.L: that accessory is not made", verdict["not_checked"])

    def test_nothing_measured_is_not_ok(self):
        self.assertFalse(acc.judge({"objects": []})["ok"])


class BlenderSideKnowsEveryShape(unittest.TestCase):
    def test_each_catalogue_shape_has_a_fit_and_a_thickness_entry(self):
        text = acc.ADD_SCRIPT.read_text(encoding="utf-8")
        for spec in acc.ITEMS.values():
            self.assertIn('"' + spec["shape"] + '": (', text, spec["shape"])


if __name__ == "__main__":
    unittest.main()
