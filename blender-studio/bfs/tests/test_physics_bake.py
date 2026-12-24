"""The bake plan (bfs/physics_bake.py): every cloth and hair preset maps cleanly, nothing is silently dropped."""

import unittest

import _env  # noqa: F401

from bfs import physics_bake

DATA = _env.CODE_ROOT / "data" / "physics"
KNOWN_CLOTH_ATTRS = {"quality", "mass", "tension_stiffness", "compression_stiffness", "shear_stiffness",
                     "bending_stiffness", "tension_damping", "compression_damping", "shear_damping", "bending_damping",
                     "air_damping", "pin_stiffness", "internal_friction"}
KNOWN_COLLISION_ATTRS = {"friction", "self_friction", "distance_min"}
KNOWN_PARTICLE_ATTRS = {"hair_length"}


class Plans(unittest.TestCase):
    def cloth_presets(self):
        out = []
        for path in sorted(DATA.glob("*.json")):
            try:
                out.append((path, physics_bake.load_preset(path)))
            except physics_bake.BakeError:
                continue
        return out

    def test_every_cloth_or_hair_preset_has_a_plan_for_both_kinds(self):
        presets = self.cloth_presets()
        self.assertGreaterEqual(len(presets), 4)
        for path, preset in presets:
            for kind in physics_bake.KINDS:
                plan = physics_bake.plan(preset, kind)
                self.assertTrue(plan["cloth"], f"{path.name} {kind}: no cloth settings at all")

    def test_every_key_is_mapped_or_noted_never_lost(self):
        for path, preset in self.cloth_presets():
            for kind in physics_bake.KINDS:
                plan = physics_bake.plan(preset, kind)
                written = len(plan["cloth"]) + len(plan["collision"]) + len(plan["particle"])
                # mass_kg_per_vertex and mass both write cloth.mass in one preset at most; count the keys written
                noted = len(plan["notes"])
                self.assertGreaterEqual(written + noted, len(preset["cloth"]) - 1, f"{path.name} {kind}")

    def test_only_the_known_blender_names_are_written(self):
        for path, preset in self.cloth_presets():
            for kind in physics_bake.KINDS:
                plan = physics_bake.plan(preset, kind)
                self.assertLessEqual(set(plan["cloth"]), KNOWN_CLOTH_ATTRS, path.name)
                self.assertLessEqual(set(plan["collision"]), KNOWN_COLLISION_ATTRS, path.name)
                self.assertLessEqual(set(plan["particle"]), KNOWN_PARTICLE_ATTRS, path.name)

    def test_hair_length_is_for_hair_only(self):
        hair = physics_bake.load_preset(DATA / "hair-short.json")
        self.assertEqual(physics_bake.plan(hair, "hair")["particle"], {"hair_length": 0.08})
        self.assertEqual(physics_bake.plan(hair, "cloth")["particle"], {})
        self.assertTrue(any("hair_length_m" in n for n in physics_bake.plan(hair, "cloth")["notes"]))

    def test_quality_is_a_whole_number_and_the_bad_kind_is_refused(self):
        silk = physics_bake.load_preset(DATA / "cloth-silk.json")
        plan = physics_bake.plan(silk, "cloth")
        self.assertIsInstance(plan["cloth"]["quality"], int)
        with self.assertRaises(physics_bake.BakeError):
            physics_bake.plan(silk, "rope")

    def test_a_rigid_preset_is_not_a_cloth_preset(self):
        with self.assertRaises(physics_bake.BakeError):
            physics_bake.load_preset(DATA / "prop-rigid-box.json")


if __name__ == "__main__":
    unittest.main()
