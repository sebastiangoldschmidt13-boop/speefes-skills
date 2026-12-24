"""Headless: a skinned character builds, its face is found from its own textures, and face parts go on it."""

import json
import unittest
from pathlib import Path

import _env

from bfs import blender_run, facemap, paths

BLENDER_OK = Path(blender_run.BLENDER).is_file() if hasattr(blender_run, "BLENDER") else True
SKIN = _env.CODE_ROOT / "library" / "textures" / "skins" / "steve_default_64.png"


@unittest.skipUnless(BLENDER_OK and SKIN.is_file(), "needs blender.exe and the Steve skin")
class SkinnedFace(_env.TempRootsCase):
    def run_script(self, script, args):
        result = blender_run.run(_env.CODE_ROOT / "bfs" / "blender" / script, args, timeout=300)
        self.assertTrue(result.ok, blender_run.log_tail(result.log_path))
        return result

    def test_skin_build_scan_and_face_parts(self):
        work = self.repo / "projects" / "T1"
        work.mkdir(parents=True)
        character = work / "CHR-901_steve-skin_v001.blend"
        self.run_script("build_character_skin.py", ["--skin", SKIN, "--out", character, "--no-preview"])
        self.assertTrue(character.is_file())
        face_file = work / "face.json"
        self.run_script("face_scan.py", ["--blend", character, "--out", face_file,
                                         "--picture", self.repo / "renders" / "_checks" / "face.png"])
        face = facemap.load(face_file)
        left = facemap.to_world(face["eyes"]["L"]["box"], face["head_box"])
        right = facemap.to_world(face["eyes"]["R"]["box"], face["head_box"])
        self.assertGreater(left["x"], 0.05)
        self.assertLess(right["x"], -0.05)
        self.assertAlmostEqual(left["z"], right["z"], delta=0.02)
        self.assertGreater(face["eyes"]["L"]["iris_colour"][2], face["eyes"]["L"]["iris_colour"][0])   # blue irises
        parts = work / "T1_SC01_SH010_anim_v001.blend"
        report = work / "parts.json"
        self.run_script("add_face_parts.py", ["--blend", character, "--map", face_file,
                                              "--parts", "brows,lids,pupils,glow", "--out", parts, "--report", report])
        made = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(sorted(made["bones_added"]), ["brow.L", "brow.R", "look.L", "look.R",
                                                       "pupil.L", "pupil.R"])
        self.assertEqual(sorted(made["objects"]), ["BFS_brows", "BFS_eyes", "BFS_lids"])
        self.assertEqual(sorted(made["glow"]), ["L", "R"])
        self.assertGreater(min(made["pupils"]["travel_m"]["left"], made["pupils"]["travel_m"]["right"]), 0.01)
        plan = work / "plan.json"
        plan.write_text(json.dumps({"schema": "bs.mood-plan.v1", "seconds": 2.0, "base": "idle-breathe",
                                    "ranges": [{"from_s": 0, "to_s": 2.0, "mood": "scared"}],
                                    "looks": [{"at_s": 0.5, "x": -1.0, "y": 0.0, "hold_s": 1.0}]}), encoding="utf-8")
        mood_report = work / "mood.json"
        self.run_script("apply_mood.py", ["--blend", parts, "--plan", plan, "--out",
                                          work / "T1_SC01_SH010_anim_v002.blend", "--report", mood_report])
        got = json.loads(mood_report.read_text(encoding="utf-8"))
        for want in ("mesh lids", "moving pupils", "pupils", "glowing eyes", "brow bones"):
            self.assertIn(want, got["shown"])
        held = got["facts_by_frame"]["25"]            # one second in: the plan sends the eyes to the character's right
        for side in ("L", "R"):
            self.assertEqual(held[f"look_{side}_moved_m"], [0.0, 0.0])                # the iris stays still
            self.assertAlmostEqual(held[f"pupil_{side}_moved_m"][0], -made["pupils"]["gaze_m"][0], delta=0.001)
            self.assertAlmostEqual(min(held[f"pupil_{side}_scale"]), 0.26 / 0.36, delta=0.01)  # scared: smallest pupil
            self.assertAlmostEqual(max(held[f"pupil_{side}_scale"]), 1.0, places=3)   # depth is not scaled


@unittest.skipUnless(BLENDER_OK and SKIN.is_file(), "needs blender.exe and the Steve skin")
class Hair(_env.TempRootsCase):
    def run_script(self, script, args):
        result = blender_run.run(_env.CODE_ROOT / "bfs" / "blender" / script, args, timeout=300)
        self.assertTrue(result.ok, blender_run.log_tail(result.log_path))

    def test_hair_is_found_and_hangs_while_the_head_bows(self):
        work = self.repo / "projects" / "T1"
        work.mkdir(parents=True)
        character = work / "CHR-903_steve-skin_v001.blend"
        self.run_script("build_character_skin.py", ["--skin", SKIN, "--out", character, "--no-preview"])
        hair_file = work / "hair.json"
        self.run_script("hair_scan.py", ["--blend", character, "--out", hair_file])
        found = json.loads(hair_file.read_text(encoding="utf-8"))
        self.assertEqual(found["method"], "colours")
        self.assertLess(sum(found["colour"]), 1.0, "Steve's hair is dark brown")
        self.assertGreater(found["coverage"]["back"], 0.5)
        self.assertTrue(found["places"]["back"])
        moved = work / "T1_SC01_SH010_anim_v001.blend"
        self.run_script("apply_mood.py", ["--blend", character, "--mood", "sad", "--base", "idle-breathe", "--out", moved])
        report = work / "hair_report.json"
        self.run_script("hair_physics.py", ["--blend", moved, "--map", hair_file, "--preset", "realistic-long",
                                            "--sides", "back", "--out", work / "T1_SC01_SH010_anim_v002.blend",
                                            "--report", report])
        got = json.loads(report.read_text(encoding="utf-8"))
        bowed = got["head_pitch_range_deg"][1]
        self.assertGreater(bowed, 15)
        self.assertEqual(len(got["locks"]), 3)
        for lock in got["locks"]:                       # bowed head, hair still hangs much closer to straight down
            self.assertLess(lock["first_segment_lean_deg"]["mean"], bowed * 0.6, lock)


RENAME = '''
import json, sys
import bpy
blend, out, table = sys.argv[sys.argv.index("--") + 1:][:3]
bpy.ops.wm.open_mainfile(filepath=blend)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
for ours, theirs in json.load(open(table, encoding="utf-8"))["map"].items():
    if ours in arm.data.bones:
        arm.data.bones[ours].name = theirs
bpy.ops.wm.save_as_mainfile(filepath=out)
'''


@unittest.skipUnless(BLENDER_OK, "needs blender.exe")
class EveryModel(_env.TempRootsCase):
    def run_script(self, script, args):
        path = script if Path(script).is_absolute() else _env.CODE_ROOT / "bfs" / "blender" / script
        result = blender_run.run(path, args, timeout=300)
        self.assertTrue(result.ok, blender_run.log_tail(result.log_path))
        return result

    def load(self, path):
        return json.loads(path.read_text(encoding="utf-8"))

    def test_rig_eyes_get_pupils_and_other_bone_names_take_moods(self):
        work = self.repo / "projects" / "T1"
        work.mkdir(parents=True)
        rig = work / "CHR-902_blocky-face_v001.blend"
        self.run_script("build_character.py", ["--kind", "blocky", "--jaw-style", "strip", "--face-rig", "--out", rig,
                                               "--no-preview"])
        face_file = work / "face.json"
        self.run_script("face_scan.py", ["--blend", rig, "--out", face_file])
        self.assertEqual(self.load(face_file)["method"], "face rig groups")
        parts = work / "T1_SC01_SH010_anim_v001.blend"
        self.run_script("add_face_parts.py", ["--blend", rig, "--map", face_file, "--parts", "brows,pupils",
                                              "--out", parts])
        report = work / "mood.json"
        plan = work / "plan.json"
        plan.write_text(json.dumps({"schema": "bs.mood-plan.v1", "seconds": 2.0, "base": "idle-breathe",
                                    "pupils": [{"at_s": 0.5, "size": 2.5, "hold_s": 1.0}]}), encoding="utf-8")
        self.run_script("apply_mood.py", ["--blend", parts, "--plan", plan, "--report", report])
        got = self.load(report)
        for want in ("face rig lids", "face rig eyes", "pupils", "brow bones"):
            self.assertIn(want, got["shown"])
        big = max(got["facts_by_frame"]["25"]["pupil_L_scale"])
        self.assertGreater(big, 1.2)
        self.assertLess(big, 2.5)                              # held at what the iris can take

        table = _env.CODE_ROOT / "data" / "proportions" / "bone-maps" / "mixamo.json"
        script = self._tmp / "rename.py"
        script.write_text(RENAME, encoding="utf-8")
        renamed = work / "T1_SC01_SH010_anim_v002.blend"
        self.run_script(script, [rig, renamed, table])
        other_face = work / "face_other.json"
        self.run_script("face_scan.py", ["--blend", renamed, "--out", other_face])
        self.assertEqual(self.load(other_face)["head_bone"], "mixamorig:Head")
        other = work / "mood_other.json"
        self.run_script("apply_mood.py", ["--blend", renamed, "--mood", "sad", "--base", "idle-breathe",
                                          "--report", other])
        got = self.load(other)
        self.assertEqual(got["bone_names"], "mixamo")
        self.assertEqual([s for s in got["skipped"] if s.startswith("bone ")], [])
        self.assertGreater(got["facts_by_frame"]["25"]["head_forward_deg"], 20)
        self.assertLess(got["facts_by_frame"]["25"]["hands_apart_m"], 0.9)          # arms hang, found by the other names


if __name__ == "__main__":
    unittest.main()
