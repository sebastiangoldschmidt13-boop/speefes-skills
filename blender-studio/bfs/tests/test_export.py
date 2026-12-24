"""bfs.export: the budget check, the scale maths, the target validator and the GLB read-back are pure Python and tested
with made-up numbers. The six real target files are validated. One test runs real headless Blender and exports the real
library character into a temp folder (the temp roots keep it out of the real exports folder)."""

import copy
import json
import struct
import unittest
from pathlib import Path

import _env  # noqa: F401

from _env import TempRootsCase
from bfs import export, paths

BLENDER_OK = paths.blender_exe().is_file()
BASE = paths.CODE_ROOT / "library" / "characters" / "CHR-001_blocky-base_v004.blend"


def good_target():
    return {
        "schema": "bs.target.v1", "id": "roblox", "name": "t", "kind": "character",
        "file_format": {"primary": {"value": "glb", "status": "house", "basis": "x"},
                        "optional": {"value": [], "status": "house", "basis": "x"}},
        "scale": {"metres_per_unit": {"value": 0.28, "status": "verified", "source": "s"},
                  "up_axis": {"value": "Y", "status": "house", "basis": "b"}},
        "triangle_budget_per_mesh": {"value": 20000, "status": "verified", "source": "s"},
        "texture_max_px": {"value": 4096, "status": "unverified", "basis": "b"},
        "max_bone_influences": {"value": 4, "status": "verified", "source": "s"},
        "height_range_target_units": {"value": [4.0, 10.0], "status": "verified", "source": "s"},
    }


def make_glb(path, tris_per_prim=(2, 1), pos_min=(0, 0, 0), pos_max=(1, 2, 3)):
    accessors, prims = [], []
    for i, tris in enumerate(tris_per_prim):
        accessors.append({"componentType": 5126, "count": 4, "type": "VEC3", "min": list(pos_min), "max": list(pos_max)})
        accessors.append({"componentType": 5123, "count": tris * 3, "type": "SCALAR"})
        prims.append({"attributes": {"POSITION": 2 * i}, "indices": 2 * i + 1, "mode": 4})
    doc = {"asset": {"version": "2.0", "generator": "test"}, "accessors": accessors,
           "meshes": [{"name": "m", "primitives": prims}], "nodes": [{"name": "n", "scale": [2, 2, 2]}]}
    js = json.dumps(doc).encode("utf-8")
    js += b" " * (-len(js) % 4)
    data = b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js)) + struct.pack("<II", len(js), 0x4E4F534A) + js
    Path(path).write_bytes(data)


class ScaleMaths(unittest.TestCase):
    def test_stud_factor(self):
        self.assertAlmostEqual(export.scale_factor(0.28), 1 / 0.28)
        self.assertAlmostEqual(export.scale_factor(1.0), 1.0)

    def test_metres_to_studs_and_back(self):
        self.assertAlmostEqual(export.metres_to_units(1.4, 0.28), 5.0)        # an R15 body is about 5 studs
        self.assertAlmostEqual(export.metres_to_units(1.828125, 0.28), 6.529018, places=5)
        self.assertAlmostEqual(export.units_to_metres(5.0, 0.28), 1.4)
        for m in (0.01, 0.5, 1.8, 12.3):
            self.assertAlmostEqual(export.units_to_metres(export.metres_to_units(m, 0.28), 0.28), m)

    def test_bad_scale_refused(self):
        for bad in (0, -1, None, "1", True):
            with self.assertRaises(export.ExportError):
                export.scale_factor(bad)

    def test_bbox_size(self):
        self.assertEqual(export.bbox_size([0, -1, 2], [1, 1, 5]), [1.0, 2.0, 3.0])

    def test_round_trip_check(self):
        before = [0.5, 0.2, 1.8]
        after = [x / 0.28 for x in before]
        self.assertEqual(export.check_scale_round_trip(before, after, 0.28)["status"], "pass")
        wrong = [after[0], after[1], after[2] * 1.01]
        self.assertEqual(export.check_scale_round_trip(before, wrong, 0.28)["status"], "fail")

    def test_film_step(self):
        self.assertEqual(export.film_frame_step(1, 48, 12), 4)
        self.assertEqual(export.film_frame_step(1, 48, 100), 1)
        self.assertEqual(export.film_frame_step(1, 49, 12), 5)
        with self.assertRaises(export.ExportError):
            export.film_frame_step(10, 1, 12)


class BudgetCheck(unittest.TestCase):
    def test_pass_warn_fail_edges(self):
        self.assertEqual(export.check_budget({"a": 100}, 20000)["status"], "pass")
        self.assertEqual(export.check_budget({"a": 17999}, 20000)["status"], "pass")
        self.assertEqual(export.check_budget({"a": 18000}, 20000)["status"], "warn")     # 90 percent
        self.assertEqual(export.check_budget({"a": 20000}, 20000)["status"], "warn")     # equal to a cap is allowed
        self.assertEqual(export.check_budget({"a": 20001}, 20000)["status"], "fail")

    def test_worst_mesh_decides(self):
        r = export.check_budget({"body": 500, "hat": 25000, "shoe": 10}, 20000)
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["worst_mesh"], "hat")
        self.assertEqual(r["meshes_over_budget"], ["hat"])

    def test_null_budget_is_a_skip_not_a_pass(self):
        self.assertEqual(export.check_budget({"a": 10 ** 7}, None)["status"], "skip")

    def test_no_meshes_fails(self):
        self.assertEqual(export.check_budget({}, 20000)["status"], "fail")

    def test_texture_limit(self):
        self.assertEqual(export.check_texture_limit([(64, 64)], 4096)["status"], "pass")
        self.assertEqual(export.check_texture_limit([(4096, 4096)], 4096)["status"], "pass")
        self.assertEqual(export.check_texture_limit([(64, 8192)], 4096)["status"], "fail")
        self.assertEqual(export.check_texture_limit([], 4096)["status"], "pass")
        self.assertEqual(export.check_texture_limit([(64, 64)], None)["status"], "skip")

    def test_height_range_warns_never_fails(self):
        self.assertEqual(export.check_height_range(6.5, [4.0, 10.0], 5.0)["status"], "pass")
        self.assertEqual(export.check_height_range(3.9, [4.0, 10.0])["status"], "warn")
        self.assertEqual(export.check_height_range(10.1, [4.0, 10.0])["status"], "warn")
        self.assertEqual(export.check_height_range(2.0, None)["status"], "skip")

    def test_worst_status(self):
        self.assertEqual(export.worst_status(["pass", "skip", "warn"]), "warn")
        self.assertEqual(export.worst_status(["pass", "fail", "warn"]), "fail")
        self.assertEqual(export.worst_status(["skip", "skip"]), "pass")


class BuildChecks(unittest.TestCase):
    def facts(self, tris=444, size_m=(0.5, 0.2, 1.8), f=1 / 0.28):
        before = {"size": list(size_m), "triangles_by_mesh": {"m": tris}, "triangles_total": tris}
        after_size = [x * f for x in size_m]
        after = {"size": after_size, "triangles_by_mesh": {"m": tris}, "triangles_total": tris, "min": [0, 0, 0], "max": after_size}
        return {"scale_factor": f, "before_rest": before, "after_rest": after, "before_mid_walk": before, "after_mid_walk": after,
                "images": [{"name": "i", "width": 64, "height": 64}], "max_bone_influences": 1, "object_transforms_identity": True,
                "actions": []}

    def test_all_pass(self):
        checks = export.build_checks(good_target(), self.facts())
        self.assertEqual(export.worst_status(c["status"] for c in checks.values()), "pass")
        self.assertEqual(checks["height"]["status"], "pass")

    def test_over_budget_fails(self):
        checks = export.build_checks(good_target(), self.facts(tris=30000))
        self.assertEqual(checks["triangles_per_mesh"]["status"], "fail")

    def test_scale_not_applied_fails_round_trip(self):
        checks = export.build_checks(good_target(), self.facts(f=1.0))      # data left in metres for a stud target
        self.assertEqual(checks["scale_round_trip"]["status"], "fail")

    def test_too_many_influences_fails(self):
        f = self.facts()
        f["max_bone_influences"] = 5
        self.assertEqual(export.build_checks(good_target(), f)["bone_influences"]["status"], "fail")


class TargetFiles(unittest.TestCase):
    def test_six_real_target_files_validate(self):
        self.assertEqual(len(export.ALL_TARGETS), 6)
        for tid in export.ALL_TARGETS:
            path = export.targets_dir() / f"{tid}.json"
            self.assertTrue(path.is_file(), path)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(export.validate_target(data), [], tid)
            self.assertEqual(data["id"], tid)

    def test_roblox_numbers(self):
        t = export.load_target("roblox")
        self.assertEqual(export.field_value(t, "scale", "metres_per_unit"), 0.28)
        self.assertEqual(export.field_value(t, "triangle_budget_per_mesh"), 20000)
        self.assertEqual(export.field_value(t, "texture_max_px"), 4096)

    def test_validator_catches_missing_source(self):
        bad = good_target()
        del bad["triangle_budget_per_mesh"]["source"]
        self.assertTrue(any("non-empty source" in p for p in export.validate_target(bad)))
        bad = good_target()
        bad["texture_max_px"]["basis"] = ""
        self.assertTrue(any("non-empty basis" in p for p in export.validate_target(bad)))

    def test_validator_catches_bad_values(self):
        for mutate, text in (
            (lambda d: d.update(schema="x"), "schema"),
            (lambda d: d["scale"]["metres_per_unit"].update(value=-1), "positive"),
            (lambda d: d["triangle_budget_per_mesh"].update(value=0), "positive integer"),
            (lambda d: d["height_range_target_units"].update(value=[5, 4]), "min, max"),
            (lambda d: d["texture_max_px"].update(status="maybe"), "status"),
            (lambda d: d.update(id="nope"), "id"),
        ):
            bad = copy.deepcopy(good_target())
            mutate(bad)
            problems = export.validate_target(bad)
            self.assertTrue(any(text in p for p in problems), (text, problems))

    def test_not_applicable_must_be_null(self):
        bad = good_target()
        bad["texture_max_px"] = {"value": 5, "status": "not-applicable", "basis": "b"}
        self.assertTrue(export.validate_target(bad))

    def test_unverified_numbers_listed(self):
        names = [u["field"] for u in export.unverified_numbers(export.load_target("unity"))]
        self.assertIn("triangle_budget_per_mesh", names)
        self.assertNotIn("scale.metres_per_unit", names)      # verified from the Unity manual

    def test_youtube_refused_for_a_character(self):
        with self.assertRaises(export.ExportError) as cm:
            export.export_character(__file__, "youtube")
        self.assertIn("not a character export", str(cm.exception))

    def test_unknown_target_refused(self):
        with self.assertRaises(export.ExportError):
            export.load_target("blender-cloud")


class GlbReadBack(TempRootsCase):
    def test_counts_and_bounds(self):
        p = self.repo / "t.glb"
        make_glb(p)
        g = export.read_glb(p)
        self.assertEqual(g["triangles_total"], 3)
        self.assertEqual(g["primitives_total"], 2)
        self.assertEqual(g["max_primitive_triangles"], 2)
        self.assertEqual(g["bbox_size"], [1, 2, 3])
        self.assertEqual(len(g["node_scales_not_one"]), 1)

    def test_not_a_glb(self):
        p = self.repo / "t.glb"
        p.write_bytes(b"nope" * 10)
        with self.assertRaises(export.ExportError):
            export.read_glb(p)


class Guard(TempRootsCase):
    def test_inside_exports_ok_and_run_numbers_climb(self):
        root = self.repo / "exports"
        tdir = export.check_export_dir(root / "roblox", root)
        run1 = export.next_run_dir(tdir, "CHR-001_blocky-base_v004")
        self.assertTrue(run1.name.endswith("_x001"))
        run1.mkdir(parents=True)
        run2 = export.next_run_dir(tdir, "CHR-001_blocky-base_v004")
        self.assertTrue(run2.name.endswith("_x002"))
        self.assertTrue(run1.exists())          # nothing was reused or removed

    def test_outside_exports_refused(self):
        root = self.repo / "exports"
        for bad in (self.repo / "library", self.repo / "exports-evil", self.repo):
            with self.assertRaises(export.ExportError, msg=str(bad)):
                export.check_export_dir(bad, root)

    def test_onedrive_and_desktop_refused(self):
        for name in ("OneDrive", "Desktop", "Downloads"):
            root = self.repo / name / "exports"
            with self.assertRaises(export.ExportError, msg=name):
                export.check_export_dir(root / "unity", root)

    def test_exports_folder_must_be_named_exports(self):
        with self.assertRaises(export.ExportError):
            export.check_export_dir(self.repo / "other" / "unity", self.repo / "other")

    def test_report_never_overwritten(self):
        run = self.repo / "exports" / "unity" / "x_x001"
        run.mkdir(parents=True)
        export.write_report(run, {"a": 1})
        with self.assertRaises(export.ExportError):
            export.write_report(run, {"a": 2})


@unittest.skipUnless(BLENDER_OK and BASE.is_file(), "needs Blender 5.2 and the library character")
class RealExport(TempRootsCase):
    def test_roblox_export_of_the_blocky_base(self):
        before = BASE.stat().st_mtime_ns
        rep = export.export_character(BASE, "roblox", fbx=False)
        self.assertEqual(BASE.stat().st_mtime_ns, before)          # the library file is never touched
        self.assertEqual(rep["target"], "roblox")
        self.assertEqual(rep["triangles"]["total"], 444)
        self.assertAlmostEqual(rep["height_target_units"], rep["height_m"] / 0.28, places=4)
        self.assertEqual(rep["glb_read_back"]["triangles_total"], 444)
        self.assertNotEqual(rep["overall"], "fail", rep["checks"])
        self.assertFalse(rep["uploaded"])
        run = Path(rep["run_dir"])
        self.assertTrue(str(run).startswith(str(self.repo / "exports")))
        self.assertTrue((run / "export_report.json").is_file())
        # a second run takes the next number and leaves the first alone
        rep2 = export.export_character(BASE, "roblox", fbx=False)
        self.assertNotEqual(rep["run_dir"], rep2["run_dir"])
        self.assertTrue((run / "export_report.json").is_file())


if __name__ == "__main__":
    unittest.main()
