import json
import os
import unittest

import _env
from stage import presets as pre
from stage import shot as shotmod

QUALITY_FILE = _env.REPO_ROOT / "data" / "presets" / "render-quality.json"
BASIS = "house choice, to be judged by eye"


class QualityFile(unittest.TestCase):
    def setUp(self):
        if not QUALITY_FILE.is_file():
            self.skipTest("data\\presets\\render-quality.json not present")
        self.data = json.loads(QUALITY_FILE.read_text(encoding="utf-8"))
        self.ref = self.data["eevee_property_reference"]

    def test_three_presets_with_basis_and_default_preview(self):
        self.assertEqual(self.data["schema"], "bs.render-quality.v1")
        self.assertEqual(set(self.data["presets"]), {"draft", "preview", "final", "cinema"})
        self.assertEqual(self.data["default"], "preview")
        for name, spec in self.data["presets"].items():
            self.assertEqual(spec["basis"], BASIS, name)

    def test_samples_rise_and_preview_changes_nothing_else(self):
        p = self.data["presets"]
        self.assertLess(p["draft"]["samples"], p["preview"]["samples"])
        self.assertLess(p["preview"]["samples"], p["final"]["samples"])
        self.assertEqual(p["preview"]["samples"], 16)
        self.assertEqual((p["preview"]["eevee"], p["preview"]["ray_tracing_options"], p["preview"]["light"]), ({}, {}, {}))
        self.assertEqual(p["draft"]["eevee"], {})
        self.assertGreaterEqual(p["final"]["samples"], 128)

    def test_final_has_soft_shadows_ao_equivalent_and_no_bloom(self):
        final = self.data["presets"]["final"]
        e = final["eevee"]
        self.assertTrue(e["use_shadows"])
        self.assertEqual(e["shadow_ray_count"], 4)                       # the maximum Blender allows
        self.assertTrue(final["light"]["use_shadow_jitter"])
        self.assertTrue(e["use_fast_gi"] and e["use_raytracing"])        # Fast GI only works with ray tracing on
        self.assertEqual(e["fast_gi_method"], "AMBIENT_OCCLUSION_ONLY")  # AO without bounce light
        self.assertFalse(any("bloom" in k for k in list(e) + list(final["ray_tracing_options"]) + list(final["light"])))
        self.assertIn("bloom", final["intent"])

    def test_every_setting_uses_a_real_recorded_name_and_a_legal_value(self):
        groups = {"eevee": self.ref["scene.eevee"], "ray_tracing_options": self.ref["scene.eevee.ray_tracing_options"],
                  "light": self.ref["light (area)"]}
        for pname, spec in self.data["presets"].items():
            for group, table in groups.items():
                for key, value in spec[group].items():
                    self.assertIn(key, table, f"{pname}.{group}.{key} is not a recorded Blender property")
                    info = table[key]
                    if "allowed" in info:
                        self.assertIn(value, info["allowed"], f"{pname}.{key}")
                    if "min" in info and isinstance(value, (int, float)) and not isinstance(value, bool):
                        self.assertTrue(info["min"] <= value <= info["max"], f"{pname}.{key}={value}")

    def test_recorded_reference_says_the_legacy_names_are_gone(self):
        gone = self.ref["names_that_do_not_exist_in_this_version"]
        for name in ("use_bloom", "use_gtao", "use_soft_shadows"):
            self.assertIn(name, gone)
        self.assertEqual(self.data["engine"], "BLENDER_EEVEE")
        self.assertTrue(self.data["blender_version"].startswith("5.2"))
        all_names = set(self.ref["all_scene_eevee_property_names"])
        self.assertTrue({"taa_render_samples", "shadow_ray_count", "use_fast_gi", "fast_gi_method"} <= all_names)
        self.assertFalse(any("bloom" in n or "gtao" in n for n in all_names))


class QualityInShot(_env.TempCase):
    def setUp(self):
        super().setUp()
        self.root = _env.write_data_root(self.tmp / "data")
        data = json.loads(QUALITY_FILE.read_text(encoding="utf-8")) if QUALITY_FILE.is_file() else pre._RENDER_QUALITY
        (self.root / "presets" / "render-quality.json").write_text(json.dumps(data), encoding="utf-8")

    def plan(self, **kw):
        return shotmod.resolve_shot({"style": "test-style", **kw}, self.root)

    def test_default_is_preview_with_16_samples_and_no_extra_settings(self):
        p = self.plan()
        self.assertEqual(p["quality"], {"id": "preview", "samples": 16, "eevee": {}, "ray_tracing_options": {}, "light": {}})
        self.assertEqual(p["samples"], 16)

    def test_draft_and_final(self):
        self.assertEqual(self.plan(quality="draft")["samples"], 4)
        final = self.plan(quality="final")
        self.assertEqual(final["samples"], 256)
        self.assertTrue(final["quality"]["eevee"]["use_fast_gi"])
        self.assertTrue(final["quality"]["light"]["use_shadow_jitter"])

    def test_explicit_samples_win_over_the_preset(self):
        p = self.plan(quality="final", samples=8)
        self.assertEqual((p["samples"], p["quality"]["samples"]), (8, 8))
        self.assertTrue(p["quality"]["eevee"]["use_raytracing"])   # the rest of the preset still applies

    def test_unknown_quality(self):
        with self.assertRaises(KeyError):
            self.plan(quality="ultra")

    def test_missing_file_falls_back_to_inline_copy_and_says_so(self):
        (self.root / "presets" / "render-quality.json").unlink()
        p = self.plan(quality="final")
        self.assertEqual(p["sources"]["render_quality"], pre.FALLBACK)
        self.assertEqual(p["samples"], 256)
        self.assertEqual(self.plan()["samples"], 16)

    def test_plan_is_independent_of_the_preset_dict(self):
        a = self.plan(quality="final")
        a["quality"]["eevee"]["use_fast_gi"] = False
        self.assertTrue(self.plan(quality="final")["quality"]["eevee"]["use_fast_gi"])


try:
    from test_blender import APPLY, BLENDER, run_blender
except Exception:  # pragma: no cover
    BLENDER = None


@unittest.skipUnless(BLENDER is not None and BLENDER.is_file() and not os.environ.get("STAGE_SKIP_BLENDER"), "Blender 5.2 not available")
class QualityInBlender(_env.TempCase):
    def setUp(self):
        super().setUp()
        self.data = _env.write_data_root(self.tmp / "data")
        if QUALITY_FILE.is_file():
            (self.data / "presets" / "render-quality.json").write_text(QUALITY_FILE.read_text(encoding="utf-8"), encoding="utf-8")

    def render(self, name, **kw):
        shot = {"schema": "bs.shot.v1", "id": "t", "style": "test-style", "shot_size": "MCU", "resolution": [160, 90], **kw}
        path = self.tmp / f"{name}.json"
        path.write_text(json.dumps(shot), encoding="utf-8")
        out = self.tmp / name
        proc = run_blender(APPLY, ["--shot", path, "--out", out, "--data-root", self.data])
        self.assertEqual(proc.returncode, 0, proc.stdout[-2500:] + proc.stderr[-1500:])
        return out, json.loads((out / "stage_report.json").read_text(encoding="utf-8"))

    def test_final_settings_are_all_accepted_by_blender_and_read_back(self):
        out, rep = self.render("final", quality="final", samples=2)   # 2 samples only to keep the test fast
        self.assertEqual(rep["quality"], {"id": "final", "samples": 2})
        self.assertEqual(rep["settings_skipped"], {}, rep["settings_skipped"])
        a = rep["settings_applied"]
        self.assertEqual(a["eevee.taa_render_samples"], 2)
        self.assertEqual(a["eevee.shadow_ray_count"], 4)
        self.assertEqual(a["eevee.shadow_step_count"], 16)
        self.assertIs(a["eevee.use_raytracing"], True)
        self.assertIs(a["eevee.use_fast_gi"], True)
        self.assertEqual(a["eevee.fast_gi_method"], "AMBIENT_OCCLUSION_ONLY")
        self.assertEqual(a["eevee.ray_tracing_options.resolution_scale"], "1")
        self.assertEqual(sum(1 for k, v in a.items() if k.startswith("light.") and k.endswith("use_shadow_jitter") and v is True), 3)

    def test_preview_sets_only_the_sample_count_and_equals_the_default(self):
        out_default, rep_default = self.render("default", samples=4)
        out_preview, rep_preview = self.render("preview", quality="preview", samples=4)
        self.assertEqual(rep_default["settings_applied"], {"eevee.taa_render_samples": 4})
        self.assertEqual(rep_preview["settings_applied"], {"eevee.taa_render_samples": 4})
        from stage import imgstats
        a, b = (imgstats.load_rgb(p / "frame_0001.png") for p in (out_default, out_preview))
        self.assertEqual(float(abs(a - b).max()), 0.0)   # identical pixels (the PNG file bytes differ by metadata)

    def test_final_changes_the_image_but_not_the_exposure_much(self):
        from stage import imgstats
        out_p, _ = self.render("p", samples=8)
        out_f, _ = self.render("f", quality="final", samples=8)
        sp, sf = imgstats.stats(imgstats.load_rgb(out_p / "frame_0001.png")), imgstats.stats(imgstats.load_rgb(out_f / "frame_0001.png"))
        self.assertGreater(float(abs(imgstats.load_rgb(out_p / "frame_0001.png") - imgstats.load_rgb(out_f / "frame_0001.png")).max()), 0.0)
        self.assertAlmostEqual(sf["mean_luma"], sp["mean_luma"], delta=0.06)   # AO-only: no bounce light, exposure holds


if __name__ == "__main__":
    unittest.main()
