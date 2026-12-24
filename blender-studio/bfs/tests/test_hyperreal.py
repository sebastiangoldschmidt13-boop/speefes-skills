"""The hyperreal gate judges facts: every known-bad case names its fault, the clean case clears, and nothing is claimed
that was not measured. No Blender here; the headless read is checked in the verification run, not in unit tests."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

from bfs import hyperreal as hr


def clean_facts():
    return {
        "schema": "bs.hyperreal.facts.v1",
        "blender_version": "5.2.2",
        "scene": {"unit_system": "METRIC", "scale_length": 1.0, "engine": "CYCLES"},
        "view": {"view_transform": "AgX", "look": "None", "exposure": 0.0, "gamma": 1.0},
        "light_paths": {"max_bounces": 12, "transmission_bounces": 12, "glossy_bounces": 4, "samples": 128},
        "camera": {"exists": True, "name": "Cam", "dof_enabled": True, "focus_object": "Hero",
                   "focus_distance": 3.0, "fstop": 2.8},
        "world": {"exists": True, "uses_nodes": True,
                  "environment_textures": [{"name": "Env", "image": "studio.exr", "size": [2048, 1024]}]},
        "lights": [],
        "compositor": {"use_nodes": True, "group": "Compositor",
                       "node_ids": ["NodeGroupOutput", "CompositorNodeGlare"], "tree_readable": True},
        "objects": {"meshes": 2, "without_material": [], "over_60m": []},
        "materials": [
            {"name": "Stone", "uses_nodes": True, "has_principled": True, "transmission": 0.0,
             "roughness": 0.7, "image_textures": [{"image": "stone.png", "size": [1024, 1024]}], "mapping_nodes": 1},
            {"name": "Glass", "uses_nodes": True, "has_principled": True, "transmission": 1.0,
             "roughness": 0.02, "image_textures": [], "mapping_nodes": 0},
        ],
        "unreadable": [],
    }


def faults_named(report, check):
    return [f for f in report["faults"] if f["check"] == check]


class CleanScene(unittest.TestCase):
    def test_clean_facts_clear_every_check(self):
        r = hr.judge(clean_facts())
        self.assertEqual(r["faults"], [])
        self.assertEqual(r["exit"], 0)

    def test_not_checked_always_names_the_owners_eye(self):
        r = hr.judge(clean_facts())
        self.assertTrue(any("owner's gate" in line for line in r["not_checked"]))
        self.assertEqual(r["not_checked"], hr.NOT_CHECKED)


class SceneLayer(unittest.TestCase):
    def test_imperial_units_are_a_fault(self):
        f = clean_facts(); f["scene"]["unit_system"] = "IMPERIAL"
        r = hr.judge(f)
        self.assertEqual(faults_named(r, "units")[0]["fix_skill"], "bfs-scene-check")

    def test_scale_not_one_is_a_fault(self):
        f = clean_facts(); f["scene"]["scale_length"] = 0.01
        r = hr.judge(f)
        self.assertEqual(len(faults_named(r, "unit scale")), 1)
        self.assertEqual(r["exit"], 1)

    def test_no_meshes_is_a_fault(self):
        f = clean_facts(); f["objects"]["meshes"] = 0
        self.assertTrue(faults_named(hr.judge(f), "objects"))


class MaterialLayer(unittest.TestCase):
    def test_object_without_material_is_named(self):
        f = clean_facts(); f["objects"]["without_material"] = ["Crate", "Lamp"]
        r = hr.judge(f)
        fault = faults_named(r, "no material")[0]
        self.assertIn("Crate", fault["detail"])
        self.assertEqual(fault["fix_skill"], "bfs-pbr-materials")

    def test_glass_with_few_bounces_is_a_note_not_a_fault(self):
        # demoted: the glass render check showed no visible change between 2 and 12 bounces
        f = clean_facts(); f["light_paths"]["transmission_bounces"] = 2
        r = hr.judge(f)
        self.assertEqual(faults_named(r, "glass light bounces"), [])
        self.assertTrue(any("Glass" in n and "unproven" in n for n in r["notes"]))

    def test_glass_not_judged_when_bounces_unreadable_says_so(self):
        f = clean_facts(); f["light_paths"]["transmission_bounces"] = None
        r = hr.judge(f)
        self.assertEqual(faults_named(r, "glass light bounces"), [])
        self.assertTrue(any("not judged" in n for n in r["notes"]))

    def test_material_without_nodes_is_a_fault(self):
        f = clean_facts(); f["materials"].append({"name": "Old", "uses_nodes": False})
        self.assertTrue(faults_named(hr.judge(f), "material without nodes"))


class LightAndCamera(unittest.TestCase):
    def test_no_hdri_and_no_lights_is_a_fault(self):
        f = clean_facts(); f["world"]["environment_textures"] = []; f["lights"] = []
        r = hr.judge(f)
        self.assertEqual(faults_named(r, "light")[0]["fix_skill"], "bfs-photo-light")

    def test_environment_with_no_image_is_a_fault(self):
        f = clean_facts(); f["world"]["environment_textures"] = [{"name": "Env", "image": None, "size": None}]
        self.assertTrue(faults_named(hr.judge(f), "environment image"))

    def test_depth_of_field_without_focus_is_a_fault(self):
        f = clean_facts(); f["camera"]["focus_object"] = None; f["camera"]["focus_distance"] = 0.0
        r = hr.judge(f)
        self.assertEqual(faults_named(r, "depth of field")[0]["fix_skill"], "bfs-stage-camera-light")

    def test_depth_of_field_on_default_distance_with_no_focus_object_is_a_fault(self):
        # Blender's default focus distance is 10 m: a real scene has a distance, so only the missing object shows it
        f = clean_facts(); f["camera"]["focus_object"] = None; f["camera"]["focus_distance"] = 10.0
        self.assertTrue(faults_named(hr.judge(f), "depth of field"))

    def test_no_camera_is_a_fault(self):
        f = clean_facts(); f["camera"] = {"exists": False}
        self.assertTrue(faults_named(hr.judge(f), "camera"))


class FinishLayer(unittest.TestCase):
    def test_standard_view_transform_is_a_fault(self):
        f = clean_facts(); f["view"]["view_transform"] = "Standard"
        self.assertEqual(faults_named(hr.judge(f), "view transform")[0]["fix_skill"], "bfs-edit-finish")

    def test_compositor_without_output_node_is_a_fault(self):
        f = clean_facts()
        f["compositor"]["node_ids"] = ["CompositorNodeGlare"]
        r = hr.judge(f)
        self.assertEqual(faults_named(r, "no output node")[0]["fix_skill"], "bfs-edit-finish")
        g = clean_facts()
        g["compositor"]["group"] = None  # no compositor at all: nothing to output, nothing wrong
        g["compositor"]["node_ids"] = []
        self.assertEqual(faults_named(hr.judge(g), "no output node"), [])

    def test_three_finish_effects_are_a_fault_one_is_only_a_note(self):
        f = clean_facts()
        f["compositor"]["node_ids"] = ["CompositorNodeGlare", "CompositorNodeLensdist", "CompositorNodeVignette"]
        self.assertTrue(faults_named(hr.judge(f), "stacked effects"))
        g = clean_facts()
        r = hr.judge(g)
        self.assertEqual(faults_named(r, "stacked effects"), [])
        self.assertTrue(any("finish effect" in n for n in r["notes"]))


class OfflineCli(unittest.TestCase):
    def test_judge_writes_a_new_report_and_exits_one_on_faults(self):
        # the save guard only writes under the repo's library and projects; _env gives this test its own temp repo
        from bfs import paths
        work = paths.repo_root() / "projects" / "hyperreal-test"
        work.mkdir(parents=True, exist_ok=True)
        facts_path = work / "facts.json"
        bad = clean_facts(); bad["view"]["view_transform"] = "Standard"
        facts_path.write_text(json.dumps(bad), encoding="utf-8")
        out = work / "report.json"
        if out.exists():
            out.unlink()
        code = hr.main(["judge", "--facts", str(facts_path), "--out", str(out)])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["exit"], 1)

    def test_missing_facts_is_exit_two(self):
        r = hr.judge({"schema": "x"})
        self.assertEqual(r["exit"], 2)


if __name__ == "__main__":
    unittest.main()
