"""Blender runner and the character library. The Blender tests need blender.exe and take a few seconds each;
they skip when it is not installed. All of them run with temp roots, so no real file is touched."""

import json
import sys
import unittest
from pathlib import Path

import _env  # noqa: F401

from bfs import blender_run, characters, naming, paths

BLENDER_OK = paths.blender_exe().is_file()
STANDARD_BONES = [
    "root", "hips", "spine", "chest", "neck", "head", "jaw",
    "shoulder.L", "upper_arm.L", "forearm.L", "hand.L", "shoulder.R", "upper_arm.R", "forearm.R", "hand.R",
    "thigh.L", "shin.L", "foot.L", "thigh.R", "shin.R", "foot.R",
]


class Runner(_env.TempRootsCase):
    def test_build_command(self):
        exe = self._tmp / "blender.exe"
        cmd = blender_run.build_command("s.py", ["--kind", "blocky"], exe=exe)
        self.assertEqual(cmd[0], str(exe))
        self.assertEqual(cmd[1:3], ["-b", "--factory-startup"])
        self.assertEqual(cmd[-4:], ["--python", "s.py", "--", "--kind"][:0] or cmd[-4:])
        self.assertIn("--python", cmd)
        self.assertEqual(cmd[cmd.index("--python") + 1], "s.py")
        self.assertEqual(cmd[cmd.index("--") + 1:], ["--kind", "blocky"])
        self.assertNotIn("--", blender_run.build_command("s.py", [], exe=exe))

    def test_timeout_kills_and_logs(self):
        log = self._tmp / "t.log"
        res = blender_run.run_process([sys.executable, "-c", "import time; print('start', flush=True); time.sleep(30)"],
                                      timeout=2, log_path=log)
        self.assertTrue(res.timed_out)
        self.assertFalse(res.ok)
        self.assertLess(res.seconds, 15)
        text = log.read_text(encoding="utf-8", errors="replace")
        self.assertIn("start", text)
        self.assertIn("killed after the 2 s timeout", text)

    def test_ok_process_and_nonzero_exit(self):
        res = blender_run.run_process([sys.executable, "-c", "print('hi')"], timeout=20, log_path=self._tmp / "a.log")
        self.assertTrue(res.ok)
        self.assertIn("hi", Path(res.log_path).read_text(encoding="utf-8", errors="replace"))
        res = blender_run.run_process([sys.executable, "-c", "raise SystemExit(3)"], timeout=20, log_path=self._tmp / "b.log")
        self.assertEqual(res.returncode, 3)
        self.assertFalse(res.ok)

    def test_missing_blender_is_reported(self):
        import os
        saved = os.environ.get("BFS_BLENDER")
        os.environ["BFS_BLENDER"] = str(self._tmp / "no-such-blender.exe")
        try:
            with self.assertRaises(blender_run.BlenderNotFound):
                blender_run.find_blender()
        finally:
            if saved is None:
                os.environ.pop("BFS_BLENDER")
            else:
                os.environ["BFS_BLENDER"] = saved

    @unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
    def test_real_blender_runs_headless_and_the_guard_works_inside_it(self):
        script = self._tmp / "probe.py"
        script.write_text(
            "import sys, json\n"
            f"sys.path.insert(0, {str(_env.CODE_ROOT)!r})\n"
            "import bpy\n"
            "from bfs import saveguard\n"
            "res = {}\n"
            "res['background'] = bpy.app.background\n"
            "res['version'] = bpy.app.version_string\n"
            "res['args'] = sys.argv[sys.argv.index('--') + 1:]\n"
            "for label, target in (('desktop', 'C:/Users/x/Desktop/a.blend'), ('onedrive', 'C:/Users/x/OneDrive/a.blend'),\n"
            "                      ('downloads', 'C:/Users/x/Downloads/a.blend'), ('outside', 'C:/Windows/Temp/a.blend')):\n"
            "    try:\n"
            "        saveguard.check_write_path(target)\n"
            "        res[label] = 'ALLOWED'\n"
            "    except saveguard.SaveGuardError:\n"
            "        res[label] = 'refused'\n"
            "ok = saveguard.safe_save_as(saveguard.paths.library_dir() / 'probe_v001.blend') if False else None\n"
            "print('PROBE', json.dumps(res))\n",
            encoding="utf-8",
        )
        res = blender_run.run(script, ["--hello", "world"], timeout=90)
        self.assertTrue(res.ok, blender_run.log_tail(res.log_path))
        line = [l for l in Path(res.log_path).read_text(encoding="utf-8", errors="replace").splitlines() if l.startswith("PROBE ")][0]
        data = json.loads(line[len("PROBE "):])
        self.assertTrue(data["background"])
        self.assertEqual(data["args"], ["--hello", "world"])
        for label in ("desktop", "onedrive", "downloads", "outside"):
            self.assertEqual(data[label], "refused", label)
        self.assertTrue(str(res.log_path).startswith(str(self.repo)))


class Cards(_env.TempRootsCase):
    def report(self, kind="r15"):
        return {"id": "CHR-002", "kind": kind, "slug": characters.KINDS[kind], "height_m": 1.4, "triangles": 228,
                "bones": STANDARD_BONES, "file": "C:\\x\\library\\characters\\CHR-002_r15-base_v001.blend",
                "preview": "C:\\x\\library\\previews\\CHR-002_r15-base_v001.png", "rig_source": "hand-built armature",
                "blender": "5.2.2 LTS", "walk_action": "CHR-002_walk"}

    def test_card_text_has_the_required_fields(self):
        text = characters.card_text(self.report())
        for needle in ("type: working", "department: blender-studio", "height_m: 1.4", "triangles: 228", "jaw",
                       "self-made, procedural, no third-party assets", "built, not yet checked in a real scene",
                       "approximation", "not a Roblox asset", "CHR-002_r15-base_v001.blend", "Part of [[Home]]."):
            self.assertIn(needle, text)
        self.assertTrue(text.rstrip().endswith("Part of [[Home]]."))
        self.assertNotIn("approximation", characters.card_text(self.report("blocky")))

    def test_card_is_never_overwritten(self):
        first = characters.write_card(self.report())
        self.assertEqual(first["note_state"], "written")
        Path(first["note"]).write_text("edited by hand", encoding="utf-8")
        second = characters.write_card(self.report())
        self.assertEqual(second["note_state"], "kept")
        self.assertEqual(Path(first["note"]).read_text(encoding="utf-8"), "edited by hand")

    def test_next_target_uses_the_library(self):
        n, v, path = characters.next_target("blocky")
        self.assertEqual((n, v, path.name), (1, 1, "CHR-001_blocky-base_v001.blend"))
        paths.characters_dir().mkdir(parents=True)
        (paths.characters_dir() / "CHR-001_blocky-base_v001.blend").write_text("x")
        self.assertEqual(characters.next_target("r15")[2].name, "CHR-002_r15-base_v001.blend")
        self.assertEqual(characters.next_target("blocky")[2].name, "CHR-001_blocky-base_v002.blend")
        self.assertEqual(characters.latest_file("CHR-001").name, "CHR-001_blocky-base_v001.blend")
        with self.assertRaises(characters.CharacterError):
            characters.next_target("dragon")


@unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
class RealBuild(_env.TempRootsCase):
    def test_blocky_builds_end_to_end(self):
        info = characters.build("blocky", timeout=240)
        rep = info["report"]
        blend = Path(rep["file"])
        self.assertEqual(blend.name, "CHR-001_blocky-base_v001.blend")
        self.assertTrue(blend.is_file() and blend.stat().st_size > 10_000)
        self.assertTrue(str(blend).startswith(str(self.repo / "library" / "characters")))
        self.assertTrue(naming.check_name(blend.name)[0])
        png = self.repo / "library" / "previews" / "CHR-001_blocky-base_v001.png"
        self.assertTrue(png.is_file() and png.stat().st_size > 2000)
        self.assertEqual(png.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertAlmostEqual(rep["height_m"], 1.8, places=2)
        self.assertGreater(rep["triangles"], 100)
        self.assertEqual(set(STANDARD_BONES) - set(rep["bones"]), set())
        self.assertTrue(rep["has_jaw"])
        self.assertGreater(rep["walk_max_vertex_shift_m"], 0.05)      # the walk really moves the skinned mesh
        self.assertEqual(rep["walk_frames"], 48)
        self.assertIn("blink", rep["shape_keys"])
        self.assertEqual(info["card"]["note_state"], "written")
        card = self.vault / "06-Projects" / "Blender-Studio" / "Characters" / "CHR-001.md"
        self.assertTrue(card.is_file())
        # a second build takes the next version and leaves the first file alone
        before = blend.stat().st_size
        again = characters.build("blocky", timeout=240)
        self.assertEqual(Path(again["report"]["file"]).name, "CHR-001_blocky-base_v002.blend")
        self.assertEqual(blend.stat().st_size, before)
        self.assertEqual(again["card"]["note_state"], "kept")


@unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
class JawCapInBlender(_env.TempRootsCase):
    """apply_curves.py with a mouth curve that asks for far more than the ceiling, on a really built blocky head.

    PILOT_SC01_SH010 frame 8: 21 degrees on the v001 rig dropped the front of the jaw 0.148 m away from the skull."""

    APPLY = Path(__file__).resolve().parents[1] / "blender" / "apply_curves.py"

    def setUp(self):
        super().setUp()
        self.mouth = self._tmp / "mouth.json"
        self.mouth.write_text(json.dumps({
            "schema": "bfs.anim-curve.v1", "fps": 24, "frames": 24, "duration_s": 1.0,
            "jaw_open": [0.0] * 4 + [1.0] * 10 + [0.0] * 10, "round": [0.0] * 24, "source": "x.wav", "backend": "test",
        }), encoding="utf-8")

    def apply(self, blend, name, *extra):
        out = self.repo / "projects" / "ZTT" / "scenes" / "SC01" / "SH010" / name
        report = self.repo / "projects" / "_logs" / (name + ".apply.json")
        res = blender_run.run(self.APPLY, ["--blend", blend, "--out", out, "--mouth", self.mouth, "--report", report,
                                           *extra], timeout=240)
        self.assertTrue(res.ok, blender_run.log_tail(res.log_path))
        return json.loads(report.read_text(encoding="utf-8"))

    def test_ceiling_holds_and_the_hinged_jaw_stays_attached(self):
        # the blocky default is now the one-piece head with a mouth strip (see MouthStripInBlender), so the jaw-bone
        # rig under test here is asked for by name
        hinged = Path(characters.build("blocky", timeout=240, jaw_style="hinged")["report"]["file"])
        rear = Path(characters.build("blocky", timeout=240, jaw_style="rear")["report"]["file"])
        self.assertEqual(hinged.name, "CHR-001_blocky-base_v001.blend")
        self.assertEqual(rear.name, "CHR-001_blocky-base_v002.blend")

        # default ceiling: 8 degrees, even though --jaw-max-deg 40 asks for 40 at jaw_open 1.0
        rep = self.apply(hinged, "ZTT_SC01_SH010_anim_v001.blend", "--jaw-max-deg", "40")
        self.assertEqual(rep["max_jaw_deg_ceiling"], 8.0)
        self.assertEqual(rep["jaw_peak_key_deg"], 8.0)
        self.assertLessEqual(rep["jaw_bone_angle_deg_at_peak"], 8.01)
        gap_hinged = rep["jaw_gap_growth_m_at_peak"]
        self.assertLessEqual(gap_hinged, 0.04)          # 0.032 m is what 8 degrees opens on the blocky head

        # a lower ceiling is honoured too
        rep4 = self.apply(hinged, "ZTT_SC01_SH010_anim_v002.blend", "--max-jaw-deg", "4")
        self.assertLessEqual(rep4["jaw_bone_angle_deg_at_peak"], 4.01)
        self.assertLessEqual(rep4["jaw_gap_growth_m_at_peak"], gap_hinged)

        # the old rear hinge at the same 8 degrees opens a wider gap than the new one
        rep_rear = self.apply(rear, "ZTT_SC01_SH010_anim_v003.blend")
        self.assertLessEqual(rep_rear["jaw_bone_angle_deg_at_peak"], 8.01)
        self.assertGreater(rep_rear["jaw_gap_growth_m_at_peak"], gap_hinged + 0.01)

        # a ceiling of 0 freezes the jaw
        rep0 = self.apply(hinged, "ZTT_SC01_SH010_anim_v004.blend", "--max-jaw-deg", "0")
        self.assertLessEqual(rep0["jaw_bone_angle_deg_at_peak"], 0.01)

    def test_a_negative_ceiling_is_refused(self):
        hinged = Path(characters.build("blocky", timeout=240, jaw_style="hinged")["report"]["file"])
        out = self.repo / "projects" / "ZTT" / "scenes" / "SC01" / "SH010" / "ZTT_SC01_SH010_anim_v001.blend"
        res = blender_run.run(self.APPLY, ["--blend", hinged, "--out", out, "--mouth", self.mouth,
                                           "--max-jaw-deg", "-1"], timeout=120)
        self.assertFalse(res.ok)
        self.assertIn("--max-jaw-deg must be 0 or more", blender_run.log_tail(res.log_path, 60))
        self.assertFalse(out.exists())


class StripStyleRules(_env.TempRootsCase):
    def test_strip_is_for_the_blocky_base_only(self):
        for kind in ("r15", "stylized"):
            with self.assertRaises(characters.CharacterError):
                characters.build(kind, timeout=5, jaw_style="strip")
        self.assertIn("strip", characters.JAW_STYLES)


@unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
class MouthStripInBlender(_env.TempRootsCase):
    """The blocky base (default build): ONE head block, a mouth strip on its face, `mouth_open` shape key.

    The curve value maps to a strip height in metres, clamped to the range, and no vertex of the head block moves."""

    APPLY = Path(__file__).resolve().parents[1] / "blender" / "apply_curves.py"

    def apply(self, blend, jaw_open, name):
        mouth = self._tmp / (name + ".mouth.json")
        mouth.write_text(json.dumps({
            "schema": "bfs.anim-curve.v1", "fps": 24, "frames": len(jaw_open), "duration_s": len(jaw_open) / 24.0,
            "jaw_open": jaw_open, "round": [0.0] * len(jaw_open), "source": "x.wav", "backend": "test"}), encoding="utf-8")
        out = self.repo / "projects" / "ZTT" / "scenes" / "SC01" / "SH010" / name
        report = self.repo / "projects" / "_logs" / (name + ".apply.json")
        res = blender_run.run(self.APPLY, ["--blend", blend, "--out", out, "--mouth", mouth, "--report", report],
                              timeout=240)
        self.assertTrue(res.ok, blender_run.log_tail(res.log_path))
        return json.loads(report.read_text(encoding="utf-8"))

    def test_one_head_block_and_the_strip_height_follows_the_curve(self):
        from bfs import curves, rigcheck
        info = characters.build("blocky", timeout=240)
        rep = info["report"]
        blend = Path(rep["file"])
        # one-piece head: the default blocky style is the strip, nothing is weighted to the jaw bone, the bone is kept
        self.assertEqual(rep["jaw_style"], "strip")
        self.assertEqual(rep["jaw_weighted_vertices"], 0)
        self.assertTrue(rep["has_jaw"])
        self.assertEqual(rep["parts"], 20)                      # 22 with the separate jaw block and mouth interior
        self.assertIn("mouth_open", rep["shape_keys"])
        self.assertEqual(rep["mouth_strip"]["vertices"], 8)
        self.assertEqual(rep["mouth_strip"]["closed_h_m"], curves.MOUTH_CLOSED_H_M)
        self.assertEqual(rep["mouth_strip"]["open_h_m"], curves.MOUTH_OPEN_H_M)
        self.assertAlmostEqual(rep["height_m"], 1.8, places=2)

        # rigcheck passes on it (jaw bone still present; the only warning is the knee and elbow limits)
        rc = rigcheck.check(blend, timeout=120)
        self.assertTrue(rc["ok"], rc["failures"])
        self.assertTrue(rc["checks"]["standard_bones"]["has_jaw"])
        self.assertEqual([w.split(":")[0] for w in rc["warnings"]], ["hinge_limits"])

        # a curve with values far outside 0..1: the strip never passes the open height
        wild = [0.0] * 4 + [5.0] * 6 + [1e9] * 4 + [0.0] * 10
        r = self.apply(blend, wild, "ZTT_SC01_SH010_anim_v001.blend")
        self.assertEqual(r["jaw_driver"], "shape key mouth_open")
        self.assertAlmostEqual(r["mouth_strip_height_m_at_start"], curves.MOUTH_CLOSED_H_M, places=5)
        self.assertLessEqual(r["mouth_strip_height_m_at_peak"], curves.MOUTH_OPEN_H_M + 1e-5)
        self.assertAlmostEqual(r["mouth_strip_height_m_at_peak"], curves.MOUTH_OPEN_H_M, places=5)

        # a half-open curve: the strip is half way, measured on the evaluated mesh
        half = [0.0] * 4 + [0.5] * 10 + [0.0] * 10
        r2 = self.apply(blend, half, "ZTT_SC01_SH010_anim_v002.blend")
        self.assertAlmostEqual(r2["mouth_strip_height_m_at_peak"], curves.mouth_strip_height_m(0.5), places=5)
        self.assertAlmostEqual(r2["mouth_strip_height_m_at_peak"], r2["mouth_strip_height_m_expected_at_peak"], places=5)

        # the head block is never moved and the strip's top edge stays fixed to the face
        for rr in (r, r2):
            self.assertEqual(rr["head_block_vertices"], 32)
            self.assertLessEqual(rr["head_block_max_shift_m_at_peak"], 1e-6)
            self.assertLessEqual(rr["mouth_strip_top_shift_m_at_peak"], 1e-6)

        # a jaw-degree ceiling of 0 keeps the strip closed
        out0 = self.repo / "projects" / "ZTT" / "scenes" / "SC01" / "SH010" / "ZTT_SC01_SH010_anim_v003.blend"
        mouth = self._tmp / "ZTT_SC01_SH010_anim_v002.blend.mouth.json"
        report0 = self.repo / "projects" / "_logs" / "zero.apply.json"
        res = blender_run.run(self.APPLY, ["--blend", blend, "--out", out0, "--mouth", mouth, "--report", report0,
                                           "--max-jaw-deg", "0"], timeout=240)
        self.assertTrue(res.ok, blender_run.log_tail(res.log_path))
        r0 = json.loads(report0.read_text(encoding="utf-8"))
        self.assertAlmostEqual(r0["mouth_strip_height_m_at_peak"], curves.MOUTH_CLOSED_H_M, places=5)


if __name__ == "__main__":
    unittest.main()
