"""Tests that run a real headless Blender. Skipped when Blender is missing or STAGE_SKIP_BLENDER=1.

Every render goes to a temp folder with a 160x90 frame and one sample; every Blender call has a timeout.
"""

import hashlib
import json
import os
import re
import subprocess
import unittest
from pathlib import Path

import _env

BLENDER = Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
APPLY = _env.REPO_ROOT / "stage" / "blender" / "stage_apply.py"
TIMEOUT_S = 240


def run_blender(script, extra_args, timeout=TIMEOUT_S):
    cmd = [str(BLENDER), "--factory-startup", "-b", "--python", str(script), "--"] + [str(a) for a in extra_args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def blends_under(folder: Path):
    return sorted(str(p) for p in folder.rglob("*.blend*")) if folder.exists() else []


@unittest.skipUnless(BLENDER.is_file() and not os.environ.get("STAGE_SKIP_BLENDER"), "Blender 5.2 not available")
class StageApply(_env.TempCase):
    def setUp(self):
        super().setUp()
        self.data = _env.write_data_root(self.tmp / "data")

    def shot_file(self, **overrides):
        shot = {
            "schema": "bs.shot.v1", "id": "t", "style": "test-style", "shot_size": "MCU", "resolution": [160, 90], "samples": 1,
            "subject": {"height_m": 1.8, "framed_region": {"height_m": 0.7, "top_z_m": 1.8}},
        }
        shot.update(overrides)
        path = self.tmp / "shot.json"
        path.write_text(json.dumps(shot), encoding="utf-8")
        return path

    def apply(self, shot_path, out, check=True):
        proc = run_blender(APPLY, ["--shot", shot_path, "--out", out, "--data-root", self.data])
        if check:
            self.assertEqual(proc.returncode, 0, proc.stdout[-3000:] + proc.stderr[-2000:])
            self.assertIn("STAGE_APPLY_OK", proc.stdout)
        return proc

    def test_static_frame_matches_the_maths(self):
        out = self.tmp / "out"
        self.apply(self.shot_file(), out)
        png = out / "frame_0001.png"
        self.assertTrue(png.is_file())
        self.assertGreater(png.stat().st_size, 200)
        from PIL import Image
        with Image.open(png) as im:
            self.assertEqual(im.size, (160, 90))
            self.assertEqual(im.mode, "RGB")
        rep = json.loads((out / "stage_report.json").read_text(encoding="utf-8"))
        self.assertIn("EEVEE", rep["render_engine"])
        self.assertEqual(rep["saved_blend"], False)
        self.assertEqual(rep["blend_filepath_after_run"], "")
        # camera rotation and light rotation in Blender match the pure-Python look-at matrices
        for name, err in rep["look_at_matrix_max_error"].items():
            self.assertLess(err, 1e-5, name)
        fr = rep["frames"][0]
        # Blender's own projection of the framed region: fill 0.80 and 10 % headroom, subject centred
        self.assertAlmostEqual(fr["measured_fill"], 0.80, delta=0.005)
        self.assertAlmostEqual(fr["expected_fill"], 0.80, delta=1e-9)
        self.assertAlmostEqual(fr["measured_headroom_frac"], 0.10, delta=0.005)
        self.assertAlmostEqual(fr["measured_subject_x_frac"], 0.5, delta=0.005)
        # what Blender holds equals what the plan says
        applied = rep["applied_in_blender"]
        self.assertAlmostEqual(applied["camera"]["lens_mm"], 85.0, places=4)
        self.assertAlmostEqual(applied["camera"]["sensor_width_mm"], 36.0, places=4)
        self.assertEqual(applied["camera"]["sensor_fit"], "HORIZONTAL")
        planned = {l["name"]: l for l in rep["lighting"]["lights"]}
        got = {l["name"].replace("Stage_", ""): l for l in applied["lights"]}
        self.assertEqual(set(planned), set(got))
        for name, light in planned.items():
            self.assertAlmostEqual(got[name]["energy_w"], light["energy_w"], places=3)
            self.assertEqual(got[name]["type"], "AREA")
            for a, b in zip(got[name]["colour"], light["colour"]):
                self.assertAlmostEqual(a, b, places=5)
        self.assertAlmostEqual(rep["exposure"]["applied_ev"], rep["exposure"]["ev"], places=5)   # auto-key, -3.32 EV
        self.assertAlmostEqual(rep["exposure"]["applied_ev"], -3.3219281, places=4)
        self.assertNotIn("Cube", applied["objects"])  # the factory scene was cleared
        self.assertEqual([o for o in applied["objects"] if o in ("Camera", "Light")], [])

    def test_dolly_in_three_frames(self):
        out = self.tmp / "dolly"
        self.apply(self.shot_file(movement="dolly-in", frames=3), out)
        rep = json.loads((out / "stage_report.json").read_text(encoding="utf-8"))
        self.assertEqual([f["file"] for f in rep["frames"]], ["frame_0001.png", "frame_0002.png", "frame_0003.png"])
        fills = [f["measured_fill"] for f in rep["frames"]]
        self.assertLess(fills[0], fills[1])
        self.assertLess(fills[1], fills[2])
        self.assertAlmostEqual(fills[0], 0.80, delta=0.005)
        self.assertAlmostEqual(fills[2], 1.00, delta=0.005)  # distance scaled to 0.8, so fill is 0.8 / 0.8
        for f in rep["frames"]:
            self.assertAlmostEqual(f["measured_fill"], f["expected_fill"], delta=0.005)
            self.assertTrue((out / f["file"]).is_file())

    def test_refuses_out_under_library_and_projects(self):
        for name in ("library", "projects"):
            target = _env.REPO_ROOT / name / "_stage_test_must_not_exist"
            proc = self.apply(self.shot_file(), target, check=False)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("STAGE_APPLY_REFUSED", proc.stdout)
            self.assertFalse(target.exists())

    def test_never_overwrites(self):
        out = self.tmp / "once"
        self.apply(self.shot_file(), out)
        digest = hashlib.sha256((out / "frame_0001.png").read_bytes()).hexdigest()
        proc = self.apply(self.shot_file(), out, check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("never overwrite", proc.stdout)
        self.assertEqual(hashlib.sha256((out / "frame_0001.png").read_bytes()).hexdigest(), digest)

    def test_no_blend_is_saved_into_library_or_projects(self):
        before = (blends_under(_env.REPO_ROOT / "library"), blends_under(_env.REPO_ROOT / "projects"))
        self.apply(self.shot_file(), self.tmp / "nosave")
        after = (blends_under(_env.REPO_ROOT / "library"), blends_under(_env.REPO_ROOT / "projects"))
        self.assertEqual(before, after)
        self.assertEqual(blends_under(self.tmp / "nosave"), [])
        source = APPLY.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"save_as_mainfile|save_mainfile|wm\.save|\.save\(", source))

    def test_character_blend_subject(self):
        fixture = self.tmp / "fixture_char.blend"
        builder = self.tmp / "build_fixture.py"
        # a 2 m tall box, placed away from the origin and off the ground, so the grounding code has work to do
        builder.write_text(
            "import bpy\n"
            "for o in list(bpy.data.objects):\n    bpy.data.objects.remove(o, do_unlink=True)\n"
            "me = bpy.data.meshes.new('m')\n"
            "me.from_pydata([(x, y, z) for x in (-0.3, 0.3) for y in (-0.2, 0.2) for z in (0.0, 2.0)], [], [])\n"
            "ob = bpy.data.objects.new('FixtureBody', me)\n"
            "ob.location = (5.0, 5.0, 3.0)\n"
            "bpy.context.scene.collection.objects.link(ob)\n"
            "bpy.ops.wm.save_as_mainfile(filepath=r'" + str(fixture) + "')\n",
            encoding="utf-8",
        )
        proc = run_blender(builder, [])
        self.assertEqual(proc.returncode, 0, proc.stdout[-1500:] + proc.stderr[-1500:])
        self.assertTrue(fixture.is_file())
        digest = hashlib.sha256(fixture.read_bytes()).hexdigest()
        out = self.tmp / "char"
        self.apply(self.shot_file(subject={"blend": str(fixture), "height_m": 2.0,
                                         "framed_region": {"height_m": 0.8, "top_z_m": 2.0}}), out)
        rep = json.loads((out / "stage_report.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["subject"]["kind"], "character-blend")
        self.assertAlmostEqual(rep["subject"]["height_m"], 2.0, delta=0.01)
        self.assertAlmostEqual(rep["subject"]["bounds_min"][2], 0.0, delta=0.01)       # stood on the ground
        self.assertAlmostEqual(rep["subject"]["bounds_min"][0] + rep["subject"]["bounds_max"][0], 0.0, delta=0.01)  # centred
        self.assertAlmostEqual(rep["frames"][0]["measured_fill"], 0.80, delta=0.005)
        self.assertEqual(hashlib.sha256(fixture.read_bytes()).hexdigest(), digest)     # the source file is untouched
        self.assertEqual(rep["warnings"], [])

    def test_deep_subject_head_top_lands_at_the_headroom_in_the_pixels(self):
        """A 1.0 m deep, 2.0 m tall box framed MCU: its front edge is 0.5 m nearer than the aim axis. The silhouette top
        measured in a mask render must sit at (1 - fill) / 2 of the frame height, not where the aim-plane distance puts it."""
        fixture = self.tmp / "deep_box.blend"
        builder = self.tmp / "build_deep.py"
        builder.write_text(
            "import bpy\n"
            "for o in list(bpy.data.objects):\n    bpy.data.objects.remove(o, do_unlink=True)\n"
            "me = bpy.data.meshes.new('m')\n"
            "me.from_pydata([(x, y, z) for x in (-0.3, 0.3) for y in (-0.5, 0.5) for z in (0.0, 2.0)],"
            " [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])\n"
            "ob = bpy.data.objects.new('DeepBox', me)\n"
            "bpy.context.scene.collection.objects.link(ob)\n"
            "bpy.ops.wm.save_as_mainfile(filepath=r'" + str(fixture) + "')\n",
            encoding="utf-8",
        )
        proc = run_blender(builder, [])
        self.assertEqual(proc.returncode, 0, proc.stdout[-1500:] + proc.stderr[-1500:])
        out = self.tmp / "deep"
        shot = self.shot_file(subject={"blend": str(fixture)}, write_masks=True, resolution=[320, 180])
        self.apply(shot, out)
        rep = json.loads((out / "stage_report.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(rep["subject"]["front_depth_m"], 0.5, delta=0.01)       # measured from the mesh
        self.assertAlmostEqual(rep["subject"]["height_m"], 2.0, delta=0.01)            # height came from the mesh, not 1.8
        cams = _env.CAMERAS["shot_sizes"]["MCU"]
        self.assertAlmostEqual(rep["subject"]["framed_region"]["height_m"], 2.0 * cams["framed_fraction"], delta=0.01)
        headroom = (1 - cams["subject_fill"]) / 2                                       # framed part centred in the frame
        fr = rep["frames"][0]
        self.assertAlmostEqual(fr["measured_headroom_frac"], headroom, delta=0.005)     # the front-plane projection
        self.assertAlmostEqual(fr["mesh_top_headroom_frac"], headroom, delta=0.005)     # the real mesh, to vertex precision
        from stage import imgstats
        sil = imgstats.silhouette_extent(imgstats.load_rgb(out / fr["mask_file"]))
        self.assertAlmostEqual(sil["top_frac"], headroom, delta=2.0 / 180)                  # the pixels, within two rows

    def test_missing_character_file_is_refused(self):
        proc = self.apply(self.shot_file(subject={"blend": str(self.tmp / "nope.blend"), "height_m": 1.8}), self.tmp / "bad", check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("STAGE_APPLY_REFUSED", proc.stdout)


@unittest.skipUnless(BLENDER.is_file() and not os.environ.get("STAGE_SKIP_BLENDER"), "Blender 5.2 not available")
class LightProbe(unittest.TestCase):
    """The power rule and the exposure rule, checked against Blender's own renders of a white card (stage.probe)."""

    @classmethod
    def setUpClass(cls):
        from stage import lights as lit
        from stage import probe
        cls.lit = lit
        auto_ev = lit.auto_key_exposure_ev(1000, 3.0)
        cases = [{"energy_w": 50.0 * (d / 3.0) ** 2, "distance_m": d, "size_m": 1.2} for d in (3.0, 4.5, 6.0)]            # 0-2
        cases += [{"energy_w": 50.0, "distance_m": 3.0, "size_m": 1.2, "albedo": 0.18}]                                      # 3
        cases += [{"energy_w": 1000.0, "distance_m": 3.0, "size_m": 1.2, "albedo": 0.18, "exposure_ev": auto_ev}]             # 4
        cases += [{"energy_w": 50.0, "distance_m": 3.0, "size_m": 1.2, "albedo": 1.0, "azimuth_deg": 60}]                     # 5
        cls.rows = probe.run_probe(cases)
        cls.value = [row["linear_centre"][1] for row in cls.rows]

    def test_power_rule_gives_equal_brightness_at_three_distances(self):
        # energy = 50 W * (d / 3)^2 at d = 3, 4.5, 6 m: the card should look the same to within a few percent
        base = self.value[0]
        self.assertAlmostEqual(base, 0.5, delta=0.02)
        for v in self.value[1:3]:
            self.assertAlmostEqual(v / base, 1.0, delta=0.05)

    def test_albedo_is_linear(self):
        self.assertAlmostEqual(self.value[3] / self.value[0], 0.18, delta=0.01)

    def test_lambert_cosine(self):
        self.assertAlmostEqual(self.value[5] / self.value[0], 0.5, delta=0.04)   # 60 degrees off the normal

    def test_auto_key_exposure_puts_grey_card_at_18_percent(self):
        # the preset's 1000 W key at 3 m, exposed with auto-key: an 18 % card should read about 0.18
        self.assertAlmostEqual(self.value[4], 0.18, delta=0.018)

    def test_without_exposure_the_preset_key_is_far_too_bright(self):
        self.assertAlmostEqual(self.lit.key_white_card_linear(1000, 3.0), 10.0)   # a white card would read 10x full scale


if __name__ == "__main__":
    unittest.main()
