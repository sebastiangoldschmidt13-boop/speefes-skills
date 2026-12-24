"""Animation clips: schema, amplitude scaling, loop closure, and the walk against the live walk code.

The walk check imports bfs\\blender\\charlib with a stand-in for Blender and runs the real make_walk, so the numbers
compared are the ones the base characters really carry. One test runs apply_clip.py in real headless Blender (it skips
when blender.exe is not installed)."""

import importlib.util
import json
import math
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import _env  # noqa: F401

from bfs import clipgen, clips, paths

DATA = _env.CODE_ROOT / "data" / "animations"
EXPECTED_IDS = ["idle-breathe", "idle-weight-shift", "nod-yes", "wave-hand", "shrug", "walk-cycle", "turn-head-left"]
# six arcade clips, added 2026-12-04 by the Arcade pack (skills/arcade-motion writes them here)
ARCADE_IDS = ["arcade-squash-land", "arcade-anticipate-shot", "arcade-hop-pop", "arcade-idle-bob",
              "arcade-hit-recoil", "arcade-celebrate-wiggle"]
CATALOGUE_IDS = EXPECTED_IDS + ARCADE_IDS
BLENDER_OK = paths.blender_exe().is_file()
BLOCKY = _env.CODE_ROOT / "library" / "characters" / "CHR-001_blocky-base_v004.blend"


def all_clips():
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(DATA.glob("*.json"))}


class Schema(unittest.TestCase):
    def test_the_seven_clips_and_the_six_arcade_clips_exist_and_validate(self):
        found = all_clips()
        self.assertEqual(sorted(found), sorted(CATALOGUE_IDS))
        for cid, clip in found.items():
            with self.subTest(clip=cid):
                clips.validate_clip(clip)
                self.assertEqual(clip["id"], cid)
                self.assertEqual(clip["fps"], 24)
                self.assertIn(clip["loop"], (True, False))
                self.assertTrue(0.0 <= clip["minimal_movement"] <= 1.0)
                self.assertTrue(clip["basis"])
                self.assertEqual(set(clip["bones_used"]), {row[1] for row in clip["keyframes"]})

    def test_durations_and_loops_as_asked(self):
        c = all_clips()
        want = {"idle-breathe": (4.0, True), "idle-weight-shift": (6.0, True), "nod-yes": (0.8, False),
                "wave-hand": (1.6, False), "shrug": (1.0, False), "walk-cycle": (2.0, True),
                "turn-head-left": (1.2, False)}
        for cid, (dur, loop) in want.items():
            self.assertEqual((c[cid]["duration_s"], c[cid]["loop"]), (dur, loop), cid)
        self.assertEqual(clips.frame_count(c["walk-cycle"]), 48)

    def test_bones_follow_the_brief(self):
        c = all_clips()
        self.assertEqual(set(c["idle-breathe"]["bones_used"]), {"chest", "shoulder.L", "shoulder.R"})
        self.assertEqual(c["idle-weight-shift"]["bones_used"], ["hips"])
        self.assertEqual(c["nod-yes"]["bones_used"], ["head"])
        self.assertEqual(c["turn-head-left"]["bones_used"], ["head"])
        self.assertEqual(set(c["wave-hand"]["bones_used"]), {"upper_arm.R", "forearm.R"})
        self.assertTrue({"shoulder.L", "shoulder.R"} <= set(c["shrug"]["bones_used"]))

    def test_files_match_the_generator(self):
        for clip in clipgen.build_all():
            self.assertEqual(json.loads((DATA / (clip["id"] + ".json")).read_text(encoding="utf-8")), clip, clip["id"])

    def test_bad_clips_are_refused(self):
        good = clipgen.build_all()[2]            # nod-yes
        for mutate, why in [
            (lambda c: c.update(schema="x"), "schema"),
            (lambda c: c.update(fps=30), "fps"),
            (lambda c: c.update(minimal_movement=1.5), "minimal_movement range"),
            (lambda c: c.update(loop="yes"), "loop type"),
            (lambda c: c.update(basis=""), "basis"),
            (lambda c: c["keyframes"].append([999, "head", "rot_x_deg", 1.0]), "frame past the end"),
            (lambda c: c["keyframes"].append([3, "head", "rot_q_deg", 1.0]), "unknown channel"),
            (lambda c: c["keyframes"].append([3, "tail", "rot_x_deg", 1.0]), "unknown bone"),
            (lambda c: c["keyframes"].append([4, "head", "rot_x_deg", 2.0]), "duplicate key"),
        ]:
            clip = json.loads(json.dumps(good))
            mutate(clip)
            with self.assertRaises(clips.ClipError, msg=why):
                clips.validate_clip(clip)


class Scaling(unittest.TestCase):
    def test_minimal_scales_every_key_by_the_same_factor(self):
        for cid, clip in all_clips().items():
            base = clips.scaled_keyframes(clip, 1.0)
            for factor in (0.0, 0.25, 0.5, 1.0):
                with self.subTest(clip=cid, factor=factor):
                    scaled = clips.scaled_keyframes(clip, factor)
                    self.assertEqual(len(scaled), len(base))
                    for (f0, b0, c0, v0), (f1, b1, c1, v1) in zip(base, scaled):
                        self.assertEqual((f0, b0, c0), (f1, b1, c1))      # frames, bones, channels never change
                        self.assertAlmostEqual(v1, v0 * factor, places=9)

    def test_the_bone_plan_scales_too(self):
        clip = all_clips()["wave-hand"]
        full, half = clips.bone_plan(clip, 1.0), clips.bone_plan(clip, 0.5)
        for bone in clip["bones_used"]:
            for (f0, v0), (f1, v1) in zip(full[bone]["rot"], half[bone]["rot"]):
                self.assertEqual(f0, f1)
                for a, b in zip(v0, v1):
                    self.assertAlmostEqual(b, a * 0.5, places=9)

    def test_clip_setting_and_caller_factor_multiply(self):
        clip = json.loads(json.dumps(all_clips()["nod-yes"]))
        clip["minimal_movement"] = 0.5
        self.assertAlmostEqual(clips.effective_scale(clip, 0.5), 0.25)
        self.assertEqual(clips.scaled_keyframes(clip, 0.0)[1][3], 0.0)
        with self.assertRaises(clips.ClipError):
            clips.effective_scale(clip, 1.5)

    def test_a_rotation_is_read_at_the_frames_of_every_channel_of_the_bone(self):
        clip = {"schema": clips.SCHEMA, "id": "t", "name": "t", "duration_s": 1.0, "fps": 24, "loop": False,
                "bones_used": ["hips"], "minimal_movement": 1.0, "basis": "test",
                "keyframes": [[0, "hips", "rot_z_deg", 0.0], [24, "hips", "rot_z_deg", 24.0],
                              [12, "hips", "rot_x_deg", 10.0]]}
        clips.validate_clip(clip)
        rot = dict(clips.bone_plan(clip)["hips"]["rot"])
        self.assertEqual(sorted(rot), [0, 12, 24])
        self.assertEqual(rot[12], (10.0, 0.0, 12.0))            # rz sampled linearly between its own keys
        self.assertEqual(rot[0], (10.0, 0.0, 0.0))              # rx is held before its first key
        self.assertNotIn("loc", clips.bone_plan(clip)["hips"])


class Loops(unittest.TestCase):
    def test_loop_clips_close(self):
        for cid, clip in all_clips().items():
            if not clip["loop"]:
                continue
            with self.subTest(clip=cid):
                values = clips.per_frame_values(clip)
                first, last = values[0], values[clips.frame_count(clip)]
                self.assertEqual(first.keys(), last.keys())
                for bone, chans in first.items():
                    for channel, v in chans.items():
                        self.assertLessEqual(abs(last[bone][channel] - v), 0.01, f"{bone} {channel}")
                self.assertLessEqual(clips.loop_error(clip), 0.01)

    def test_once_clips_end_where_they_started(self):
        # not required by the brief; recorded so a later clip that holds a pose is a decision, not an accident
        for cid, clip in all_clips().items():
            if not clip["loop"]:
                self.assertLessEqual(clips.loop_error(clip), 0.01, cid)

    def test_proof_frames_include_start_mid_end(self):
        for cid, clip in all_clips().items():
            last = clips.frame_count(clip)
            frames = clips.proof_frames(last)
            self.assertEqual(len(frames), 12, cid)
            self.assertEqual(len(set(frames)), 12, cid)
            self.assertTrue({0, last // 2, last} <= set(frames), cid)
            self.assertEqual(frames, sorted(frames))


class _V(tuple):
    """Stand-in for mathutils.Vector: only equality and indexing are used."""
    def __new__(cls, seq=(0, 0, 0)):
        return super().__new__(cls, tuple(seq))


def _load_charlib():
    """Import bfs\\blender\\charlib with stand-ins for bpy, bmesh and mathutils, so make_walk can run without Blender."""
    fakes = {"bpy": mock.MagicMock(), "bmesh": mock.MagicMock(),
             "mathutils": types.SimpleNamespace(Matrix=mock.MagicMock(), Vector=_V)}
    path = _env.CODE_ROOT / "bfs" / "blender" / "charlib.py"
    saved = {k: sys.modules.get(k) for k in fakes}
    sys.modules.update(fakes)
    try:
        spec = importlib.util.spec_from_file_location("charlib_under_test", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    return mod


class _Bone:
    def __init__(self, log, name):
        self.log, self.name, self.rot, self.loc = log, name, None, None

    def keyframe_insert(self, path, frame):
        if path == "rotation_quaternion":
            self.log["rot"][(self.name, frame)] = self.rot
        elif path == "location":
            self.log["loc"][(self.name, frame)] = self.loc


def run_live_walk(height=1.8, key_step=4):
    """Run charlib.make_walk and return {"rot": {(bone, blender_frame): (axis, radians)}, "loc": {...}}."""
    cl = _load_charlib()
    log = {"rot": {}, "loc": {}}
    bones = {}
    arm = types.SimpleNamespace(
        pose=types.SimpleNamespace(bones=bones),
        animation_data_create=lambda: None,
        animation_data=types.SimpleNamespace(action=mock.MagicMock()))
    for name in cl.BONE_ORDER:
        bones[name] = _Bone(log, name)

    def set_rot(pbone, axis, angle):
        pbone.rot = ({tuple(cl.AXIS_X): "x", tuple(cl.AXIS_Y): "y", tuple(cl.AXIS_Z): "z"}[tuple(axis)], angle)

    def set_off(pbone, vec):
        pbone.loc = tuple(vec)

    with mock.patch.object(cl, "set_world_rotation", set_rot), mock.patch.object(cl, "set_world_offset", set_off):
        cl.make_walk(arm, "CHR-test", height, key_step=key_step)
    return log


class Walk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live = run_live_walk(1.8)
        cls.clip = all_clips()["walk-cycle"]

    def test_same_frames_and_bones_as_charlib(self):
        clip_frames = sorted({row[0] for row in self.clip["keyframes"]})
        live_frames = sorted({f for (_, f) in self.live["rot"]})
        self.assertEqual([f + 1 for f in clip_frames], live_frames)      # Blender frame = clip frame + 1
        self.assertEqual(sorted({b for (b, _) in self.live["rot"]}), sorted(self.clip["bones_used"]))
        self.assertEqual(sorted({b for (b, _) in self.live["loc"]}), ["hips"])

    def test_every_clip_key_equals_the_charlib_value(self):
        checked = 0
        for frame, bone, channel, value in self.clip["keyframes"]:
            blender_frame = frame + 1
            if channel.startswith("rot_"):
                axis, radians = self.live["rot"][(bone, blender_frame)]
                self.assertEqual(channel, f"rot_{axis}_deg", f"{bone} frame {frame}")
                self.assertAlmostEqual(value, math.degrees(radians), delta=1e-5, msg=f"{bone} frame {frame}")
            else:
                vec = self.live["loc"][(bone, blender_frame)]
                self.assertEqual(channel, "loc_z_m")
                self.assertAlmostEqual(value, vec[2], delta=1e-6, msg=f"{bone} frame {frame}")
                self.assertEqual((vec[0], vec[1]), (0, 0))
            checked += 1
        self.assertEqual(checked, len(self.clip["keyframes"]))

    def test_charlib_sets_nothing_the_clip_leaves_out(self):
        in_clip = {(f + 1, b, ch[4] if ch.startswith("rot_") else "loc") for f, b, ch, _ in self.clip["keyframes"]}
        for (bone, frame), (axis, _) in self.live["rot"].items():
            self.assertIn((frame, bone, axis), in_clip)
        for (bone, frame) in self.live["loc"]:
            self.assertIn((frame, bone, "loc"), in_clip)

    def test_python_walk_matches_charlib_at_every_frame(self):
        """walk_values (used to write the clip) against the live code at every frame, not only the keyed ones."""
        every = run_live_walk(1.8, key_step=1)
        for frame in range(0, 49):
            for bone, chans in clips.walk_values(frame, 1.8).items():
                for channel, value in chans.items():
                    if channel.startswith("rot_"):
                        axis, radians = every["rot"][(bone, frame + 1)]
                        self.assertEqual(channel, f"rot_{axis}_deg")
                        self.assertAlmostEqual(value, math.degrees(radians), delta=1e-9, msg=f"{bone} frame {frame}")
                    else:
                        self.assertAlmostEqual(value, every["loc"][(bone, frame + 1)][2], delta=1e-12)


@unittest.skipUnless(BLENDER_OK and BLOCKY.is_file(), "blender.exe or the blocky base is not available")
class RealBlender(_env.TempRootsCase):
    def run_apply(self, minimal):
        from bfs import blender_run
        report = paths.projects_dir() / "_logs" / f"clip-test-{str(minimal).replace('.', '_')}_v001.json"
        res = blender_run.run(_env.CODE_ROOT / "bfs" / "blender" / "apply_clip.py",
                              ["--blend", BLOCKY, "--clip", DATA / "nod-yes.json", "--minimal", minimal,
                               "--report", report], timeout=180, log_path=self._tmp / f"blender-{minimal}.log")
        self.assertTrue(res.ok, blender_run.log_tail(res.log_path))
        return json.loads(report.read_text(encoding="utf-8"))

    def test_apply_keys_the_head_and_minimal_zero_keeps_the_pose(self):
        full = self.run_apply(1.0)
        none = self.run_apply(0.0)
        self.assertEqual(full["keyed"], {"head": ["rot"]})
        self.assertEqual(full["skipped"], [])
        self.assertEqual((full["start_frame"], full["end_frame"]), (1, 20))
        self.assertGreater(full["max_vertex_shift_start_to_mid_m"], 0.005)
        self.assertEqual(none["max_vertex_shift_start_to_mid_m"], 0.0)
        self.assertEqual(none["scale_applied"], 0.0)

    def test_the_library_is_never_written(self):
        from bfs import blender_run
        res = blender_run.run(_env.CODE_ROOT / "bfs" / "blender" / "apply_clip.py",
                              ["--blend", BLOCKY, "--clip", DATA / "nod-yes.json",
                               "--out", paths.library_dir() / "characters" / "IKF_SC01_SH010_anim_v001.blend"],
                              timeout=180, log_path=self._tmp / "blender-lib.log")
        self.assertFalse(res.ok)
        self.assertIn("never saved into library", blender_run.log_tail(res.log_path, 60))
        self.assertFalse((paths.library_dir() / "characters" / "IKF_SC01_SH010_anim_v001.blend").exists())


if __name__ == "__main__":
    unittest.main()
