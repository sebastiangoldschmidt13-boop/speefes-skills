"""Material presets (bfs/materials.py): schema, ranges, and the data/materials files that ship with the repo."""

import unittest

import _env  # noqa: F401

from bfs import materials

DATA = _env.CODE_ROOT / "data" / "materials"


class Presets(unittest.TestCase):
    def test_every_shipped_preset_loads(self):
        files = sorted(DATA.glob("*.json"))
        self.assertGreaterEqual(len(files), 8)
        for path in files:
            preset = materials.load_preset(path)
            self.assertEqual(preset["id"], path.stem)

    def test_bad_values_are_refused(self):
        good = {"schema": "bs.material.v1", "id": "x", "roughness": 0.5, "metallic": 0.0, "ior": 1.45}
        materials.validate(dict(good))
        for key, bad in (("roughness", 1.5), ("metallic", -0.1), ("ior", 4.0), ("schema", "bs.other.v1")):
            broken = dict(good)
            broken[key] = bad
            with self.assertRaises(materials.MaterialError, msg=key):
                materials.validate(broken)

    def test_values_keep_only_the_principled_keys(self):
        preset = {"schema": "bs.material.v1", "id": "x", "roughness": 0.5, "metallic": 1.0, "purpose": "notes"}
        self.assertEqual(materials.values(preset), {"roughness": 0.5, "metallic": 1.0})


if __name__ == "__main__":
    unittest.main()
