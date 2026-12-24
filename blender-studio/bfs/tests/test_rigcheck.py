"""bfs.rigcheck: the judging is pure Python (tested with made-up facts); one test runs real headless Blender
on a character built in a temp folder, then on copies that are deliberately broken or limited."""

import copy
import json
import unittest
from pathlib import Path

import _env  # noqa: F401

from bfs import blender_run, characters, paths, rigcheck
from bfs.__main__ import main

BLENDER_OK = paths.blender_exe().is_file()


def good_facts():
    names = list(rigcheck.STANDARD_BONES) + ["jaw"]
    bones = [{"name": n, "parent": None, "length": 0.2, "head": [0, 0, 1], "tail": [0, 0, 1.2],
              "ik_limit": {"x": False, "y": False, "z": False}, "constraints": []} for n in names]
    return {
        "blender": "test", "file": "x.blend", "unit_scale": 1.0, "armature_object_count": 1, "armature_data_count": 1,
        "armatures": [{"name": "rig", "scale": [1, 1, 1], "bones": bones}],
        "meshes": [{"name": "mesh", "scale": [1, 1, 1], "rest_min_z": 0.0,
                    "rest_min_z_by_group": {"foot.L": 0.0, "foot.R": 0.001}}],
    }


def bone(facts, name):
    return next(b for b in facts["armatures"][0]["bones"] if b["name"] == name)


class Evaluate(unittest.TestCase):
    def test_good_rig_passes_and_reports_absent_limits(self):
        res = rigcheck.evaluate(good_facts())
        self.assertTrue(res["ok"], res["failures"])
        self.assertEqual(res["checks"]["hinge_limits"]["status"], "absent")
        self.assertIsNone(res["checks"]["hinge_limits"]["pass"])
        self.assertEqual(len(res["warnings"]), 1)

    def test_two_armatures_fail(self):
        f = good_facts()
        f["armature_object_count"] = 2
        self.assertFalse(rigcheck.evaluate(f)["checks"]["one_armature"]["pass"])
        f["armature_object_count"] = 0
        f["armatures"] = []
        res = rigcheck.evaluate(f)
        self.assertFalse(res["ok"])
        self.assertFalse(res["checks"]["standard_bones"]["pass"])

    def test_missing_bone_and_jaw(self):
        f = good_facts()
        f["armatures"][0]["bones"] = [b for b in f["armatures"][0]["bones"] if b["name"] not in ("jaw", "shin.L")]
        res = rigcheck.evaluate(f)
        self.assertFalse(res["ok"])
        self.assertEqual(sorted(res["checks"]["standard_bones"]["missing"]), ["jaw", "shin.L"])
        self.assertFalse(res["checks"]["standard_bones"]["has_jaw"])

    def test_zero_length_bone(self):
        f = good_facts()
        bone(f, "hand.L")["length"] = 0.0
        res = rigcheck.evaluate(f)
        self.assertFalse(res["checks"]["no_zero_length"]["pass"])
        self.assertEqual(res["checks"]["no_zero_length"]["offenders"], ["hand.L"])

    def test_feet_tolerance_edges(self):
        f = good_facts()
        f["meshes"][0]["rest_min_z_by_group"]["foot.L"] = 0.0199
        self.assertTrue(rigcheck.evaluate(f)["checks"]["feet_at_ground"]["pass"])
        f["meshes"][0]["rest_min_z_by_group"]["foot.L"] = 0.0201
        self.assertFalse(rigcheck.evaluate(f)["checks"]["feet_at_ground"]["pass"])
        f["meshes"][0]["rest_min_z_by_group"]["foot.L"] = -0.05          # sunk into the floor
        self.assertFalse(rigcheck.evaluate(f)["checks"]["feet_at_ground"]["pass"])

    def test_feet_fall_back_to_bones_without_weights(self):
        f = good_facts()
        f["meshes"] = []
        bone(f, "foot.L")["head"] = [0, 0, 0.0]
        bone(f, "foot.R")["head"] = [0, 0, 0.3]
        res = rigcheck.evaluate(f)
        self.assertFalse(res["checks"]["feet_at_ground"]["pass"])
        self.assertIn("bone", res["checks"]["feet_at_ground"]["basis"])

    def test_scale(self):
        f = good_facts()
        f["armatures"][0]["scale"] = [1.0, 1.0, 100.0]
        res = rigcheck.evaluate(f)
        self.assertFalse(res["checks"]["scale_one"]["pass"])
        self.assertEqual(res["checks"]["scale_one"]["offenders"], ["rig"])
        f = good_facts()
        f["unit_scale"] = 0.01
        self.assertFalse(rigcheck.evaluate(f)["checks"]["scale_one"]["pass"])

    def test_hinge_limits_present_partial_absent(self):
        f = good_facts()
        for n in ("shin.L", "shin.R", "forearm.L", "forearm.R"):
            bone(f, n)["constraints"] = [{"type": "LIMIT_ROTATION", "enabled": True, "use_limit_x": True,
                                          "use_limit_y": False, "use_limit_z": False}]
        res = rigcheck.evaluate(f)
        self.assertEqual(res["checks"]["hinge_limits"]["status"], "present")
        self.assertEqual(res["warnings"], [])
        self.assertEqual(res["checks"]["hinge_limits"]["bones"]["shin.L"]["axes"], ["x"])
        bone(f, "forearm.R")["constraints"] = []
        self.assertEqual(rigcheck.evaluate(f)["checks"]["hinge_limits"]["status"], "partial")
        bone(f, "forearm.R")["ik_limit"] = {"x": True, "y": False, "z": False}         # an IK limit counts too
        self.assertEqual(rigcheck.evaluate(f)["checks"]["hinge_limits"]["status"], "present")
        bone(f, "shin.L")["constraints"][0]["enabled"] = False                         # a muted constraint does not
        self.assertEqual(rigcheck.evaluate(f)["checks"]["hinge_limits"]["status"], "partial")
        # a limit constraint with no axis switched on limits nothing
        bone(f, "shin.R")["constraints"][0].update({"use_limit_x": False})
        self.assertEqual(rigcheck.evaluate(f)["checks"]["hinge_limits"]["bones"]["shin.R"]["limited"], False)

    def test_evaluate_does_not_mutate_input(self):
        f = good_facts()
        before = copy.deepcopy(f)
        rigcheck.evaluate(f)
        self.assertEqual(f, before)

    def test_missing_file_is_an_error(self):
        with self.assertRaises(rigcheck.RigcheckError):
            rigcheck.collect_facts("C:/no/such/file.blend")


FIX = (
    "import bpy, sys\n"
    "src, dst, mode = sys.argv[sys.argv.index('--') + 1:]\n"
    "bpy.ops.wm.open_mainfile(filepath=src)\n"
    "rig = [o for o in bpy.data.objects if o.type == 'ARMATURE'][0]\n"
    "if mode == 'scale':\n"
    "    rig.scale = (1.0, 1.0, 2.0)\n"
    "elif mode == 'limits':\n"
    "    bpy.context.view_layer.objects.active = rig\n"
    "    for n in ('shin.L', 'shin.R', 'forearm.L', 'forearm.R'):\n"
    "        c = rig.pose.bones[n].constraints.new('LIMIT_ROTATION')\n"
    "        c.use_limit_x = True\n"
    "        c.min_x = 0.0\n"
    "        c.max_x = 2.4\n"
    "elif mode == 'lift':\n"
    "    for o in bpy.data.objects:\n"
    "        if o.type == 'MESH':\n"
    "            o.location.z += 0.3\n"
    "bpy.ops.wm.save_as_mainfile(filepath=dst)\n"
)


@unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
class RealBlender(_env.TempRootsCase):
    def derive(self, src, mode):
        script = self._tmp / "derive.py"
        script.write_text(FIX, encoding="utf-8")
        dst = self._tmp / f"derived_{mode}.blend"
        res = blender_run.run(script, [src, dst, mode], timeout=120)
        self.assertTrue(res.ok and dst.is_file(), blender_run.log_tail(res.log_path))
        return dst

    def test_built_character_then_broken_copies(self):
        info = characters.build("blocky", timeout=240, card=False)
        blend = Path(info["report"]["file"])
        good = rigcheck.check(blend, timeout=120)
        self.assertTrue(good["ok"], good["failures"])
        self.assertEqual(good["checks"]["standard_bones"]["found"], 21)
        self.assertEqual(good["checks"]["hinge_limits"]["status"], "absent")
        self.assertLess(abs(good["checks"]["feet_at_ground"]["foot_lowest_z_m"]["foot.L"]), 0.005)
        # the file saved a walk; the check still measures the rest pose
        self.assertEqual(good["checks"]["feet_at_ground"]["basis"], "mesh vertices weighted to the foot bone, rest pose")

        bad = rigcheck.check(self.derive(blend, "scale"), timeout=120)
        self.assertFalse(bad["ok"])
        self.assertFalse(bad["checks"]["scale_one"]["pass"])

        lifted = rigcheck.check(self.derive(blend, "lift"), timeout=120)
        self.assertFalse(lifted["checks"]["feet_at_ground"]["pass"])

        limited = rigcheck.check(self.derive(blend, "limits"), timeout=120)
        self.assertEqual(limited["checks"]["hinge_limits"]["status"], "present")
        self.assertEqual(limited["warnings"], [])

    def test_cli_prints_json_and_sets_the_exit_code(self):
        import contextlib
        import io
        info = characters.build("blocky", timeout=240, card=False)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = main(["rigcheck", info["report"]["file"]])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buf.getvalue())["schema"], "bfs.rigcheck.v1")


if __name__ == "__main__":
    unittest.main()
