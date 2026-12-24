"""Proportions: offsets from the main joint, presets, bone maps and the guide layout (pure Python)."""

import ast
import unittest

import _env  # noqa: F401

from bfs import proportions as pr

DATA = _env.CODE_ROOT / "data" / "proportions"


def blocky_table():
    """The blocky numbers as build_character.py writes them (read from the source, not retyped)."""
    tree = ast.parse((_env.CODE_ROOT / "bfs" / "blender" / "build_character.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "BOXY" for t in node.targets):
            for key, value in zip(node.value.keys, node.value.values):
                if ast.literal_eval(key) == "blocky":
                    wanted = ("hips_z", "arm_x", "leg_x", "arm_segs", "leg_segs", "head_h", "neck_h")
                    return {kw.arg: ast.literal_eval(kw.value) for kw in value.keywords if kw.arg in wanted}
    raise AssertionError("BOXY['blocky'] not found")


class Presets(unittest.TestCase):
    def test_every_preset_and_map_loads(self):
        presets = sorted(DATA.glob("*.json"))
        self.assertGreaterEqual(len(presets), 4)
        for path in presets:
            self.assertEqual(pr.load_preset(path)["id"], path.stem)
        maps = sorted((DATA / "bone-maps").glob("*.json"))
        self.assertGreaterEqual(len(maps), 3)
        for path in maps:
            self.assertEqual(pr.load_bone_map(path)["id"], path.stem)

    def test_blocky_preset_matches_the_builders_table(self):
        t = blocky_table()
        total = 32.0                                         # blocky height in units
        p = pr.load_preset(DATA / "minecraft-blocky.json")
        self.assertAlmostEqual(p["hip_height"], t["hips_z"] / total, places=4)
        self.assertAlmostEqual(p["segments"]["upper_arm"], t["arm_segs"][0] / total, places=4)
        self.assertAlmostEqual(p["segments"]["forearm"], t["arm_segs"][1] / total, places=4)
        self.assertAlmostEqual(p["segments"]["hand"], t["arm_segs"][2] / total, places=4)
        self.assertAlmostEqual(p["segments"]["thigh"], t["leg_segs"][0] / total, places=4)
        self.assertAlmostEqual(p["segments"]["shin"], t["leg_segs"][1] / total, places=4)
        self.assertAlmostEqual(p["trunk_joints"]["upper_arm.L"][0], t["arm_x"] / total, places=4)
        self.assertAlmostEqual(p["trunk_joints"]["thigh.L"][0], t["leg_x"] / total, places=4)

    def test_the_human_segments_add_up_to_the_height(self):
        p = pr.load_preset(DATA / "human-adult.json")
        s, t = p["segments"], p["trunk_joints"]
        self.assertAlmostEqual(p["hip_height"] - s["thigh"] - s["shin"], 0.039, places=4)     # ankle height 0.039H
        self.assertAlmostEqual(p["hip_height"] + t["upper_arm.L"][2], 0.818, places=4)        # shoulder height 0.818H
        self.assertAlmostEqual(p["hip_height"] + t["head_top"][2], 1.0, places=4)             # top of the head

    def test_bad_presets_are_refused(self):
        good = pr.load_preset(DATA / "human-adult.json")
        for change in ({"hip_height": 0.9}, {"schema": "bs.other.v1"}, {"segments": dict(good["segments"], thigh=0.5)}):
            broken = dict(good, **change)
            with self.assertRaises(pr.ProportionError, msg=str(change)):
                pr.validate(broken)


class Layout(unittest.TestCase):
    def setUp(self):
        self.preset = pr.load_preset(DATA / "human-adult.json")

    def measure(self, height, angle=45.0):
        bones = pr.layout(self.preset, height, arm_angle_deg=angle)
        return pr.measure({b: bones[b] for b in pr.REQUIRED_BONES}, height)

    def test_a_guide_measures_back_to_its_preset(self):
        rows = pr.compare(self.measure(1.75), self.preset)
        self.assertLess(max(abs(r["diff"]) for r in rows), 1e-4)
        self.assertTrue(all(r["within"] for r in rows))

    def test_ratios_do_not_change_with_height_or_arm_angle(self):
        a, b = self.measure(1.0), self.measure(2.4, angle=0.0)
        self.assertEqual(a["segments"], b["segments"])
        for bone in ("upper_arm.L", "thigh.L", "head", "head_top"):
            for x, y in zip(a["offsets"][bone]["frac"], b["offsets"][bone]["frac"]):
                self.assertAlmostEqual(x, y, places=4)

    def test_left_and_right_are_mirrored(self):
        m = self.measure(1.8)
        self.assertLess(m["asymmetry_frac"], 1e-5)
        self.assertAlmostEqual(m["offsets"]["hand.L"]["offset_m"][0], -m["offsets"]["hand.R"]["offset_m"][0], places=4)

    def test_a_changed_rig_is_reported_not_hidden(self):
        bones = pr.layout(self.preset, 1.8)
        bones["forearm.L"]["head"] = [bones["forearm.L"]["head"][0] + 0.2] + bones["forearm.L"]["head"][1:]
        m = pr.measure({b: bones[b] for b in pr.REQUIRED_BONES}, 1.8)
        outside = [r["item"] for r in pr.compare(m, self.preset) if not r["within"]]
        self.assertIn("segment.upper_arm", outside)
        self.assertGreater(m["asymmetry_frac"], 0.0)

    def test_distance_table_is_in_cm_from_the_main_joint(self):
        rows = {r["joint"]: r for r in pr.distance_table(self.preset, 2.0)}
        self.assertAlmostEqual(rows["thigh.L"]["left_cm"], 12.5, places=1)       # 0.0625 x 200 cm
        self.assertAlmostEqual(rows["foot.L"]["up_cm"], -98.2, places=1)         # (0.039 - 0.530) x 200 cm


class BoneMaps(unittest.TestCase):
    def test_mixamo_ends_come_from_the_end_bones(self):
        mm = pr.load_bone_map(DATA / "bone-maps" / "mixamo.json")
        bones = {name: {"head": [0, 0, 0], "tail": [0, 0, 1]} for name in mm["map"].values()}
        bones["mixamorig:LeftToeBase"] = {"head": [0.1, -0.2, 0.0], "tail": [0, 0, 0]}
        mapped, missing = pr.apply_map(bones, mm)
        self.assertEqual(missing, [])
        self.assertEqual(mapped["foot.L"]["tail"], [0.1, -0.2, 0.0])

    def test_r15_has_no_clavicle_or_neck_and_still_measures(self):
        r15 = pr.load_bone_map(DATA / "bone-maps" / "roblox-r15.json")
        layout = pr.layout(pr.load_preset(DATA / "r15-approx.json"), 1.4)
        bones = {own: layout[std] for std, own in r15["map"].items()}
        mapped, missing = pr.apply_map(bones, r15)
        self.assertEqual(missing, [])
        self.assertNotIn("neck", mapped)
        m = pr.measure(mapped, 1.4)
        self.assertNotIn("neck", m["offsets"])
        self.assertTrue(pr.compare(m, pr.load_preset(DATA / "r15-approx.json")))

    def test_a_missing_core_bone_is_reported(self):
        std = pr.load_bone_map(DATA / "bone-maps" / "standard.json")
        mapped, missing = pr.apply_map({"hips": {"head": [0, 0, 1], "tail": [0, 0, 2]}}, std)
        self.assertIn("thigh.L", missing)
        with self.assertRaises(pr.ProportionError):
            pr.measure(mapped, 1.8)


if __name__ == "__main__":
    unittest.main()
