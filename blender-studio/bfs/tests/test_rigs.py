"""Rig templates (data/rigs/*.json, schema bs.rig.v1) and the walk and door maths in bfs.rigmath.

Pure Python first. The last class runs the two real generators in headless Blender into a temp repo folder (skipped when
Blender is not installed), checks what they report, and pins what bfs rigcheck says about the quadruped.
"""

import ast
import copy
import json
import math
import re
import unittest
from pathlib import Path

import _env  # noqa: F401

from bfs import blender_run, clips, paths, rigcheck, rigmath as rm, rigs

BLENDER_OK = paths.blender_exe().is_file()
CODE_ROOT = Path(__file__).resolve().parents[2]
IDS = ("humanoid-blocky", "quadruped-blocky", "object-hinge")


def literal(path, name):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in {path}")


class Templates(unittest.TestCase):
    def test_three_files_exist_and_validate(self):
        for rid in IDS:
            path = rigs.rig_path(rid)
            self.assertTrue(path.is_file(), path)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(rigs.validate(data), [], rid)
            self.assertEqual(data["id"], rid)
            self.assertEqual(data["schema"], "bs.rig.v1")

    def test_every_parent_exists_one_root_parents_first(self):
        for rid in IDS:
            rig = rigs.load(rid)
            names = rigs.bone_names(rig)
            self.assertEqual(len(names), len(set(names)))
            par = rigs.parents(rig)
            self.assertEqual([n for n, p in par.items() if p is None].__len__(), 1, rid)
            for n, p in par.items():
                if p is not None:
                    self.assertIn(p, par, f"{rid}: {n} -> {p}")
                    self.assertLess(names.index(p), names.index(n), f"{rid}: {p} must come before {n}")

    def test_every_limit_is_within_its_range_and_on_a_bone(self):
        for rid in IDS:
            rig = rigs.load(rid)
            lo_r, hi_r = rig.get("range_deg", [-180, 180])
            for bone, lim in rig["limits"].items():
                self.assertIn(bone, rigs.parents(rig), f"{rid}: {bone}")
                self.assertIn(lim["axis"], "xyz")
                self.assertLessEqual(lim["min_deg"], lim["max_deg"], f"{rid}: {bone}")
                self.assertGreaterEqual(lim["min_deg"], lo_r, f"{rid}: {bone}")
                self.assertLessEqual(lim["max_deg"], hi_r, f"{rid}: {bone}")
                self.assertLessEqual(lim["min_deg"], 0.0, f"{rid}: {bone}: rest pose must be inside the limit")
                self.assertGreaterEqual(lim["max_deg"], 0.0, f"{rid}: {bone}")

    def test_every_clip_listed_exists(self):
        for rid in IDS:
            rig = rigs.load(rid)
            self.assertTrue(rig["clips"], rid)
            self.assertEqual(sorted(rig["clips"]), sorted(rig["clip_defs"]), rid)
            for name in rig["clips"]:
                d = rig["clip_defs"][name]
                if d["kind"] == "data-file":
                    # the humanoid's clips are real clip files, valid clips whose bones are all in the template
                    path = CODE_ROOT / d["path"]
                    self.assertTrue(path.is_file(), path)
                    clip = clips.load_clip(path)
                    self.assertEqual(clip["id"], name)
                    self.assertTrue(set(clip["bones_used"]) <= set(rigs.bone_names(rig)), name)
                else:
                    # a generated clip: the template names the builder, and the builder file names the action
                    builder = CODE_ROOT / d["builder"]
                    self.assertTrue(builder.is_file(), builder)
                    suffix = d["action"].replace("{id}", "")
                    self.assertIn(suffix, builder.read_text(encoding="utf-8"), f"{rid}: builder must name the action {d['action']}")
                    self.assertGreater(d["frames"], 0)
                    self.assertEqual(d["fps"], 24)

    def test_humanoid_template_is_read_from_charlib_not_invented(self):
        rig = rigs.load("humanoid-blocky")
        charlib = CODE_ROOT / "bfs" / "blender" / "charlib.py"
        self.assertEqual(rigs.bone_names(rig), literal(charlib, "BONE_ORDER"))
        self.assertEqual(rigs.parents(rig), literal(charlib, "PARENT"))
        # the source adds no limit constraint anywhere, so the template records none
        self.assertEqual(rig["limits"], {})
        self.assertNotIn("LIMIT_ROTATION", charlib.read_text(encoding="utf-8"))
        self.assertEqual(rig["walk_constants"], clips.WALK)
        self.assertEqual(sorted(rig["contact_bones"]), ["foot.L", "foot.R"])
        self.assertEqual(set(rigs.bone_names(rig)), set(rigcheck.STANDARD_BONES) | {"jaw"})

    def test_quadruped_has_the_requested_parts(self):
        rig = rigs.load("quadruped-blocky")
        names = set(rigs.bone_names(rig))
        for part in ("root", "hips", "spine", "chest", "neck", "head", "jaw", "tail.001", "tail.002"):
            self.assertIn(part, names)
        for leg in rm.LEGS:
            for j in rm.LEG_BONES:
                self.assertIn(f"{j}.{leg}", names)
        self.assertEqual(sorted(rig["contact_bones"]), sorted(f"foot.{leg}" for leg in rm.LEGS))
        self.assertEqual(rig["clips"], ["walk"])
        self.assertEqual(sorted(rig["clip_defs"]["walk"]["bones_keyed"]),
                         sorted(b for b in names if b not in ("root", "jaw")))

    def test_object_hinge_template(self):
        rig = rigs.load("object-hinge")
        self.assertEqual(rigs.bone_names(rig), ["root", "hinge"])
        self.assertEqual(rigs.parents(rig), {"root": None, "hinge": "root"})
        lim = rig["limits"]["hinge"]
        self.assertEqual((lim["min_deg"], lim["max_deg"]), (0, 110))
        self.assertEqual((rm.DOOR_HINGE_MIN_DEG, rm.DOOR_HINGE_MAX_DEG), (0.0, 110.0))
        self.assertEqual(lim["euler_order"][0], "Y", "the hinge axis must be the FIRST axis of the Euler order")
        self.assertEqual(rig["contact_bones"], [])
        self.assertEqual([tuple(k) for k in rig["clip_defs"]["open-close"]["keys_deg"]], [tuple(k) for k in rm.DOOR_KEYS])

    def test_validator_catches_the_faults_it_is_for(self):
        good = rigs.load("quadruped-blocky")

        def broken(fn):
            rig = copy.deepcopy(good)
            fn(rig)
            return rigs.validate(rig)

        def orphan(r):
            r["bones"][3]["parent"] = "no-such-bone"

        def two_roots(r):
            r["bones"][1]["parent"] = None

        def limit_out_of_range(r):
            r["limits"]["head"]["max_deg"] = 200

        def limit_inverted(r):
            r["limits"]["head"]["min_deg"], r["limits"]["head"]["max_deg"] = 10, -10

        def limit_excludes_rest(r):
            r["limits"]["neck"]["min_deg"] = 5

        def limit_on_nothing(r):
            r["limits"]["tail.003"] = {"axis": "x", "min_deg": 0, "max_deg": 1}

        def clip_undefined(r):
            r["clips"].append("gallop")

        def clip_bad_bone(r):
            r["clip_defs"]["walk"]["bones_keyed"].append("wing.L")

        def contact_not_leaf(r):
            r["contact_bones"] = ["knee.FL"]

        def child_before_parent(r):
            r["bones"][0], r["bones"][1] = r["bones"][1], r["bones"][0]

        for fn, word in ((orphan, "not a bone"), (two_roots, "one root"), (limit_out_of_range, "outside the range"),
                         (limit_inverted, "above max"), (limit_excludes_rest, "rest pose"), (limit_on_nothing, "not a bone"),
                         (clip_undefined, "not defined"), (clip_bad_bone, "not a bone"), (contact_not_leaf, "not a leaf"),
                         (child_before_parent, "before its parent")):
            problems = broken(fn)
            self.assertTrue(any(word in p for p in problems), f"{fn.__name__}: {problems}")


class Gait(unittest.TestCase):
    def test_ik_reaches_its_target_and_keeps_the_bone_lengths(self):
        for knee_dir in (-1, 1):
            for target in ((0.0, 0.08), (0.12, 0.08), (-0.15, 0.15), (0.0, 0.2)):
                hip = (0.0, 0.42)
                p1, p2, knee, reached = rm.ik2(hip, (hip[0] + target[0], target[1]), knee_dir=knee_dir)
                self.assertTrue(reached)
                ankle = (knee[0] + rm.L2 * math.cos(p2), knee[1] + rm.L2 * math.sin(p2))
                self.assertAlmostEqual(ankle[0], hip[0] + target[0], places=9)
                self.assertAlmostEqual(ankle[1], target[1], places=9)
                self.assertAlmostEqual(math.hypot(knee[0] - hip[0], knee[1] - hip[1]), rm.L1, places=9)
        # the two knee directions put the knee on opposite sides of the hip-to-ankle line
        _, _, kf, _ = rm.ik2((0, 0.42), (0, 0.08), knee_dir=-1)
        _, _, kh, _ = rm.ik2((0, 0.42), (0, 0.08), knee_dir=+1)
        self.assertLess(kf[0], 0)
        self.assertGreater(kh[0], 0)

    def test_ik_says_when_the_target_is_out_of_reach(self):
        _, _, _, reached = rm.ik2((0, 0.42), (0, 0.0), l1=0.1, l2=0.1)
        self.assertFalse(reached)

    def test_rest_legs_stand_on_the_ground_and_are_bent(self):
        for leg in rm.LEGS:
            rest = rm.rest_leg(leg)
            self.assertAlmostEqual(rest["ankle"][1], rm.ANKLE_Z)
            self.assertAlmostEqual(rm.foot_lowest_z(rest["ankle"][1], 0.0), 0.0, places=12)
            self.assertLess(math.hypot(rest["ankle"][0] - rest["hip"][0], rest["ankle"][1] - rest["hip"][1]), rm.L1 + rm.L2 - 0.02)

    def test_four_beats_twelve_frames_apart_in_diagonal_pairs(self):
        self.assertEqual(rm.FRAMES, 48)
        self.assertEqual(rm.FPS, 24)
        # a footfall is the first stance frame: the leg was in the swing on the frame before
        footfalls = {}
        for leg in rm.LEGS:
            ff = [f for f in range(rm.FRAMES) if rm.is_stance(f, leg) and not rm.is_stance(f - 1, leg)]
            self.assertEqual(len(ff), 1, leg)
            footfalls[leg] = ff[0]
        self.assertEqual(footfalls, rm.PHASE_FRAMES)
        order = sorted(footfalls, key=footfalls.get)
        self.assertEqual(order, ["HL", "FR", "HR", "FL"])
        beats = [footfalls[b] for b in order]
        self.assertEqual([b - a for a, b in zip(beats, beats[1:] + [beats[0] + rm.FRAMES])], [12, 12, 12, 12])
        # diagonal pairs: HL with FR and HR with FL land on consecutive beats; the two pairs are half a cycle apart
        self.assertEqual(footfalls["FR"] - footfalls["HL"], rm.BEAT)
        self.assertEqual(footfalls["FL"] - footfalls["HR"], rm.BEAT)
        self.assertEqual(footfalls["HR"] - footfalls["HL"], rm.FRAMES // 2)
        self.assertEqual(footfalls["FL"] - footfalls["FR"], rm.FRAMES // 2)

    def test_stance_and_swing_counts_and_support(self):
        for leg in rm.LEGS:
            self.assertEqual(len(rm.stance_frames(leg)), rm.STANCE_FRAMES)
        self.assertEqual(rm.STANCE_FRAMES + rm.SWING_FRAMES, rm.FRAMES)
        for f in range(rm.FRAMES):
            down = sum(rm.is_stance(f, leg) for leg in rm.LEGS)
            self.assertGreaterEqual(down, 2, f"frame {f}: fewer than two feet down")

    def test_foot_contact_rule_every_stance_frame(self):
        report = rm.contact_report()
        for leg, r in report.items():
            self.assertEqual(r["stance"], 30, leg)
            self.assertEqual(r["passed"], r["stance"], leg)
            self.assertLessEqual(r["worst_m"], rm.CONTACT_TOLERANCE_M)
            self.assertLess(r["worst_m"], 1e-9, "the maths puts the sole exactly on the ground")
            self.assertGreaterEqual(r["swing_min_z"], -1e-9, f"{leg}: a swinging foot goes through the floor")

    def test_the_contact_rule_can_fail(self):
        # a foot 12 mm up, or 12 mm down, is outside the 10 mm rule; a foot tilted 12 degrees on the ground is not flat
        self.assertGreater(abs(rm.foot_lowest_z(rm.ANKLE_Z + 0.012, 0.0)), rm.CONTACT_TOLERANCE_M)
        self.assertGreater(abs(rm.foot_lowest_z(rm.ANKLE_Z - 0.012, 0.0)), rm.CONTACT_TOLERANCE_M)
        self.assertLess(abs(rm.foot_lowest_z(rm.ANKLE_Z + 0.009, 0.0)), rm.CONTACT_TOLERANCE_M)
        self.assertNotEqual(round(rm.foot_lowest_z(rm.ANKLE_Z, math.radians(12)), 4), 0.0)

    def test_stance_ankle_height_and_slide(self):
        for leg in rm.LEGS:
            ys = []
            for f in rm.stance_frames(leg):
                dy, z, pitch = rm.foot_target(f, leg)
                self.assertAlmostEqual(z, rm.ANKLE_Z)
                self.assertEqual(pitch, 0.0)
                ys.append(dy)
            steps = [round(b - a, 9) for a, b in zip(ys, ys[1:])]
            # a constant slide backward (+Y) of stride / stance frames per frame: the body does not travel in place
            self.assertTrue(all(abs(s - 2 * rm.STRIDE_HALF / rm.STANCE_FRAMES) < 1e-8 for s in steps if s > 0))
            self.assertAlmostEqual(max(ys) - min(ys), 2 * rm.STRIDE_HALF * 29 / 30, places=9)

    def test_swing_lifts_and_returns(self):
        dy_end_of_stance = rm.foot_target(rm.PHASE_FRAMES["HL"] + rm.STANCE_FRAMES - 1, "HL")
        dy_mid_swing = rm.foot_target(rm.PHASE_FRAMES["HL"] + rm.STANCE_FRAMES + rm.SWING_FRAMES // 2, "HL")
        self.assertGreater(dy_mid_swing[1], rm.ANKLE_Z + 0.9 * rm.LIFT_M)
        self.assertAlmostEqual(dy_mid_swing[0], 0.0, places=9)
        self.assertGreater(dy_end_of_stance[0], 0.9 * rm.STRIDE_HALF)

    def test_walk_loops(self):
        for leg in rm.LEGS:
            a, b = rm.leg_pose(0, leg), rm.leg_pose(rm.FRAMES, leg)
            for j in rm.LEG_BONES:
                self.assertAlmostEqual(a[j], b[j], places=9)
        da, db = rm.decor(0), rm.decor(rm.FRAMES)
        for k in da:
            self.assertAlmostEqual(da[k], db[k], places=9)

    def test_ik_always_reaches_during_the_cycle(self):
        for leg in rm.LEGS:
            for f in range(rm.FRAMES):
                self.assertTrue(rm.leg_pose(f, leg)["reached"], (leg, f))

    def test_every_keyed_value_is_inside_the_template_limits(self):
        rig = rigs.load("quadruped-blocky")
        lim = rig["limits"]
        for leg in rm.LEGS:
            for f in range(rm.FRAMES + 1):
                p = rm.leg_pose(f, leg)
                for j in rm.LEG_BONES:
                    b = lim[f"{j}.{leg}"]
                    self.assertGreaterEqual(p[j], b["min_deg"], (leg, j, f))
                    self.assertLessEqual(p[j], b["max_deg"], (leg, j, f))
        for f in range(rm.FRAMES + 1):
            for key, value in rm.decor(f).items():
                bone = {"hips_yaw": "hips", "spine_yaw": "spine", "chest_yaw": "chest", "neck_pitch": "neck",
                        "head_pitch": "head", "tail1_yaw": "tail.001", "tail2_pitch": "tail.002"}[key]
                self.assertGreaterEqual(value, lim[bone]["min_deg"])
                self.assertLessEqual(value, lim[bone]["max_deg"])

    def test_knees_never_straighten_past_the_template_stop(self):
        # the knee bend (angle between the two bones) must stay positive over the whole cycle: no hyperextension
        for leg in rm.LEGS:
            rest = rm.rest_leg(leg)
            rest_bend = rest["phi2"] - rest["phi1"]
            for f in range(rm.FRAMES):
                bend = rest_bend + math.radians(rm.leg_pose(f, leg)["knee"])
                self.assertGreater(abs(bend), math.radians(5), (leg, f))
                self.assertEqual(math.copysign(1, bend), math.copysign(1, rest_bend))

    def test_body_size(self):
        self.assertAlmostEqual(rm.BODY_LEN, 0.9)
        self.assertAlmostEqual(rm.SHOULDER_Z, 0.6)
        rig = rigs.load("quadruped-blocky")
        self.assertEqual(rig["gait"]["footfall_frames_0_based"], rm.PHASE_FRAMES)
        self.assertEqual(rig["gait"]["stance_frames"], rm.STANCE_FRAMES)
        self.assertEqual(rig["dimensions_m"]["shoulder_height"], 0.6)
        self.assertEqual(rig["dimensions_m"]["body_length"], 0.9)


class Door(unittest.TestCase):
    def test_keys_closed_open_closed(self):
        keys = dict(rm.door_key_angles())
        self.assertEqual(keys[0], 0.0)
        self.assertEqual(keys[48], 0.0)
        self.assertEqual(keys[24], 110.0)
        self.assertEqual(sorted(keys), [0, 24, 48])
        self.assertTrue(all(rm.DOOR_HINGE_MIN_DEG <= a <= rm.DOOR_HINGE_MAX_DEG for a in keys.values()))

    def test_size(self):
        self.assertEqual((rm.DOOR_W, rm.DOOR_H), (0.9, 2.0))


def facts_for(rig, feet_z=0.0):
    """Made-up rigcheck facts for a template: every bone with its parent, every limit as a LIMIT_ROTATION in radians."""
    bones = []
    for b in rig["bones"]:
        cons = []
        lim = rig["limits"].get(b["name"])
        if lim:
            c = {"type": "LIMIT_ROTATION", "name": "bs_limit", "enabled": True}
            for a in "xyz":
                c.update({f"use_limit_{a}": a == lim["axis"], f"min_{a}": 0.0, f"max_{a}": 0.0})
            c[f"min_{lim['axis']}"] = math.radians(lim["min_deg"])
            c[f"max_{lim['axis']}"] = math.radians(lim["max_deg"])
            cons.append(c)
        bones.append({"name": b["name"], "parent": b["parent"], "length": 0.2, "head": [0, 0, 0.5], "tail": [0, 0, 0.7],
                      "ik_limit": {"x": False, "y": False, "z": False}, "constraints": cons})
    return {
        "blender": "test", "file": "x.blend", "unit_scale": 1.0, "armature_object_count": 1, "armature_data_count": 1,
        "armatures": [{"name": "rig", "scale": [1, 1, 1], "bones": bones, "props": {}}],
        "meshes": [{"name": "mesh", "scale": [1, 1, 1], "rest_min_z": feet_z,
                    "rest_min_z_by_group": {c: feet_z for c in rig["contact_bones"]}}],
    }


def bone_of(facts, name):
    return next(b for b in facts["armatures"][0]["bones"] if b["name"] == name)


class RigcheckTemplates(unittest.TestCase):
    def test_each_template_passes_its_own_perfect_facts(self):
        for rid in IDS:
            rig = rigs.load(rid)
            res = rigcheck.evaluate(facts_for(rig), rig, "test")
            self.assertTrue(res["ok"], (rid, res["failures"]))
            self.assertEqual(res["rig"]["id"], rid)

    def test_humanoid_template_behaves_like_the_old_check(self):
        rig = rigs.load("humanoid-blocky")
        res = rigcheck.evaluate(facts_for(rig), rig, "test")
        self.assertIsNone(res["checks"]["hinge_limits"]["pass"])
        self.assertEqual(res["checks"]["hinge_limits"]["status"], "absent")
        self.assertEqual(len(res["warnings"]), 1)
        self.assertNotIn("template_limits", res["checks"])
        old = rigcheck.evaluate(facts_for(rig))                  # no template: the constants
        for key in ("one_armature", "standard_bones", "no_zero_length", "feet_at_ground", "scale_one", "hinge_limits"):
            self.assertEqual(old["checks"][key], res["checks"][key], key)

    def test_quadruped_uses_its_own_foot_and_knee_bones(self):
        rig = rigs.load("quadruped-blocky")
        res = rigcheck.evaluate(facts_for(rig), rig, "test")
        self.assertEqual(sorted(res["checks"]["feet_at_ground"]["foot_lowest_z_m"]), sorted(rig["contact_bones"]))
        self.assertEqual(sorted(res["checks"]["hinge_limits"]["bones"]), ["knee.FL", "knee.FR", "knee.HL", "knee.HR"])
        self.assertEqual(res["checks"]["standard_bones"]["required"], 21)

    def test_the_quadruped_fails_when_it_should(self):
        rig = rigs.load("quadruped-blocky")
        f = facts_for(rig)
        f["armatures"][0]["bones"] = [b for b in f["armatures"][0]["bones"] if b["name"] != "tail.002"]
        self.assertIn("tail.002", rigcheck.evaluate(f, rig)["checks"]["standard_bones"]["missing"])
        f = facts_for(rig)
        bone_of(f, "knee.FL")["parent"] = "chest"
        res = rigcheck.evaluate(f, rig)
        self.assertFalse(res["checks"]["standard_bones"]["pass"])
        self.assertIn("knee.FL", res["checks"]["standard_bones"]["parent_mismatch"])
        f = facts_for(rig, feet_z=0.05)                                       # standing 5 cm in the air
        self.assertFalse(rigcheck.evaluate(f, rig)["checks"]["feet_at_ground"]["pass"])
        f = facts_for(rig)
        bone_of(f, "knee.HR")["constraints"] = []
        res = rigcheck.evaluate(f, rig)
        self.assertFalse(res["ok"])
        self.assertFalse(res["checks"]["hinge_limits"]["pass"])
        self.assertEqual(res["checks"]["hinge_limits"]["status"], "partial")
        self.assertIn("knee.HR", res["checks"]["template_limits"]["mismatches"])
        f = facts_for(rig)                                                    # a limit of the wrong size is not the template's
        bone_of(f, "knee.FR")["constraints"][0]["max_x"] = math.radians(120)
        res = rigcheck.evaluate(f, rig)
        self.assertFalse(res["checks"]["hinge_limits"]["pass"])
        self.assertFalse(res["checks"]["hinge_limits"]["bones"]["knee.FR"]["matches_template"])
        f = facts_for(rig)
        bone_of(f, "knee.FL")["constraints"][0]["enabled"] = False            # a muted limit does not count
        self.assertFalse(rigcheck.evaluate(f, rig)["checks"]["hinge_limits"]["pass"])

    def test_door_has_no_feet_and_needs_its_hinge_limit(self):
        rig = rigs.load("object-hinge")
        res = rigcheck.evaluate(facts_for(rig), rig)
        self.assertTrue(res["ok"])
        self.assertIsNone(res["checks"]["feet_at_ground"]["pass"])
        f = facts_for(rig)
        bone_of(f, "hinge")["constraints"] = []
        res = rigcheck.evaluate(f, rig)
        self.assertFalse(res["ok"])
        self.assertFalse(res["checks"]["hinge_limits"]["pass"])

    def test_which_template_is_chosen(self):
        facts = facts_for(rigs.load("quadruped-blocky"))
        self.assertEqual(rigcheck.resolve_rig("x/ANM-001_a_v001.blend", facts)[0]["id"], "quadruped-blocky")
        self.assertEqual(rigcheck.resolve_rig("x/OBJ-001_a_v001.blend", facts)[0]["id"], "object-hinge")
        self.assertEqual(rigcheck.resolve_rig("x/CHR-001_a_v001.blend", facts)[0]["id"], "humanoid-blocky")
        self.assertEqual(rigcheck.resolve_rig("x/other.blend", facts)[1], "default")
        self.assertEqual(rigcheck.resolve_rig("x/ANM-001_a_v001.blend", facts, "object-hinge")[1], "--rig argument")
        facts["armatures"][0]["props"] = {"bfs_rig": "object-hinge"}      # the property beats the file name
        rig, how = rigcheck.resolve_rig("x/ANM-001_a_v001.blend", facts)
        self.assertEqual((rig["id"], how), ("object-hinge", "armature property bfs_rig"))
        with self.assertRaises(rigcheck.RigcheckError):
            rigcheck.resolve_rig("x/ANM-001_a_v001.blend", facts, "no-such-rig")


@unittest.skipUnless(BLENDER_OK, "Blender is not installed here")
class Generators(_env.TempRootsCase):
    """Runs the real generators in headless Blender into the temp repo (BFS_REPO_ROOT)."""

    def _run(self, script, out, extra=()):
        res = blender_run.run(CODE_ROOT / "bfs" / "blender" / script, ["--out", out, *extra], timeout=300)
        text = Path(res.log_path).read_text(encoding="utf-8", errors="replace")
        return res, text

    def test_quadruped_builds_passes_its_gates_and_rigcheck_reports_the_humanoid_only_checks(self):
        out = paths.characters_dir() / "ANM-001_blocky-quad_v001.blend"
        res, text = self._run("build_animal.py", out)
        self.assertTrue(res.ok, text[-1500:])
        self.assertIn("BFS_ANIMAL_OK", text)
        self.assertTrue(out.is_file())
        report = json.loads((paths.logs_dir() / "ANM-001_blocky-quad_v001.report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["failed_gates"], [])
        for leg, r in report["contact"].items():
            self.assertEqual((r["passed"], r["stance_frames"]), (30, 30), leg)
            self.assertLess(r["worst_abs_m"], rm.CONTACT_TOLERANCE_M)
            self.assertLess(r["pure_python_max_diff_m"], 1e-4, "the mesh must agree with the pure-Python maths")
        self.assertAlmostEqual(report["limit_probe"]["knee.FL"]["evaluated_deg"], 75.0, places=2)
        self.assertAlmostEqual(report["limit_probe"]["knee.HL"]["evaluated_deg"], -75.0, places=2)
        self.assertEqual(report["action"], "ANM-001_walk")
        # a second run into the same file must refuse, not overwrite
        before = out.stat().st_size, out.stat().st_mtime_ns
        res2, text2 = self._run("build_animal.py", out)
        self.assertNotIn("BFS_ANIMAL_OK", text2)
        self.assertIn("already exists", text2)
        self.assertEqual((out.stat().st_size, out.stat().st_mtime_ns), before)
        # rigcheck reads the template named in the file (property bfs_rig) and passes the animal on its own bones
        verdict = rigcheck.check(out, timeout=120)
        self.assertTrue(verdict["ok"], verdict["failures"])
        self.assertEqual(verdict["rig"], {"id": "quadruped-blocky", "chosen_by": "armature property bfs_rig"})
        self.assertTrue(verdict["checks"]["feet_at_ground"]["pass"])
        self.assertEqual(sorted(verdict["checks"]["feet_at_ground"]["foot_lowest_z_m"]), ["foot.FL", "foot.FR", "foot.HL", "foot.HR"])
        self.assertTrue(verdict["checks"]["hinge_limits"]["pass"])
        self.assertEqual(verdict["checks"]["template_limits"]["matched"], 20)
        # held to the humanoid template instead, it fails, as it should
        wrong = rigcheck.check(out, timeout=120, rig="humanoid-blocky")
        self.assertFalse(wrong["ok"])
        self.assertFalse(wrong["checks"]["standard_bones"]["pass"])

    def test_a_failed_gate_stops_the_build_before_the_save(self):
        # a template whose hip limit is tighter than the walk needs: the keyed values leave the limit, the gate fails
        rig = json.loads(rigs.rig_path("quadruped-blocky").read_text(encoding="utf-8"))
        rig["limits"]["hip.FL"]["max_deg"] = 5
        tight = self._tmp / "tight-quad.json"
        tight.write_text(json.dumps(rig), encoding="utf-8")
        out = paths.characters_dir() / "ANM-002_tight-quad_v001.blend"
        res, text = self._run("build_animal.py", out, ["--rig", str(tight)])
        self.assertIn("BFS_ANIMAL_FAILED", text)
        self.assertNotIn("BFS_ANIMAL_OK", text)
        self.assertFalse(out.exists(), "a build that fails a gate must not save")
        self.assertNotEqual(res.returncode, 0)

    def test_door_builds_swings_0_110_0_and_stops_at_the_limit(self):
        out = paths.library_dir() / "props" / "OBJ-001_door-hinge_v001.blend"
        res, text = self._run("build_object.py", out)
        self.assertTrue(res.ok, text[-1500:])
        self.assertTrue(out.is_file())
        report = json.loads((paths.logs_dir() / "OBJ-001_door-hinge_v001.report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["failed_gates"], [])
        ang = report["angles_by_frame_deg"]
        self.assertAlmostEqual(ang["0"]["measured_edge_deg"], 0.0, places=2)
        self.assertAlmostEqual(ang["24"]["measured_edge_deg"], 110.0, places=2)
        self.assertAlmostEqual(ang["48"]["measured_edge_deg"], 0.0, places=2)
        self.assertAlmostEqual(report["limit_probe"]["130.0"]["edge_deg"], 110.0, places=2)
        self.assertAlmostEqual(report["limit_probe"]["-20.0"]["edge_deg"], 0.0, places=2)
        self.assertEqual(report["clearance"]["panel_into_jamb_frames"], 0)
        verdict = rigcheck.check(out, timeout=120)
        self.assertTrue(verdict["ok"], verdict["failures"])
        self.assertEqual(verdict["rig"]["id"], "object-hinge")
        self.assertIsNone(verdict["checks"]["feet_at_ground"]["pass"], "a door has no feet: not applicable")
        self.assertTrue(verdict["checks"]["hinge_limits"]["pass"])
        self.assertFalse(rigcheck.check(out, timeout=120, rig="humanoid-blocky")["ok"], "a door is not a humanoid")


if __name__ == "__main__":
    unittest.main()
