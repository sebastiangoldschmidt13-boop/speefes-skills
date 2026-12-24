"""Procedural textures (bfs/texgen.py), the data/texturing presets, and apply_texture.py in headless Blender.

The Blender test skips cleanly when blender.exe is not installed. It runs with temp roots."""

import io
import json
import unittest
from pathlib import Path

import numpy as np

import _env  # noqa: F401

from bfs import blender_run, paths, texgen

DATA = _env.CODE_ROOT / "data" / "texturing"
BLENDER_OK = paths.blender_exe().is_file()
APPLY = _env.CODE_ROOT / "bfs" / "blender" / "apply_texture.py"
SEAM_LIMIT = 1.15   # wrap step against the biggest step inside the image
_CACHE = {}


def made(path, size=256):
    if (path, size) not in _CACHE:
        _CACHE[(path, size)] = texgen.generate(texgen.load_preset(path), size=size)
    return _CACHE[(path, size)]


def presets():
    return sorted(DATA.glob("*.json"))


class Presets(unittest.TestCase):
    def test_every_shipped_preset_loads_and_covers_every_generator(self):
        loaded = [texgen.load_preset(p) for p in presets()]
        self.assertEqual([p["id"] for p in loaded], [p.stem for p in presets()])
        self.assertEqual({p["generator"] for p in loaded}, set(texgen.GENERATORS))
        self.assertEqual({p["params"]["block"] for p in loaded if p["generator"] == "pixel"}, set(texgen.PIXEL_BLOCKS))
        for p in loaded:
            self.assertEqual(p["basis"], "house choice, to be judged by eye")

    def test_bad_presets_are_refused(self):
        good = texgen.load_preset(DATA / "brick-red.json")
        for key, bad in (("schema", "bs.other.v1"), ("generator", "plasma"), ("size", 300), ("size", 4096),
                         ("seed", -1), ("tiles_per_metre", 0), ("relief_mm", -1), ("metallic", 2),
                         ("params", {"nope": 1}), ("params", {"rows": 7}), ("params", {"colour_a": [2, 0, 0]}),
                         ("params", {"bricks_x": 2.5})):
            broken = dict(good)
            broken[key] = bad
            with self.assertRaises(texgen.TextureError, msg=f"{key}={bad}"):
                texgen.validate(broken)
        missing = dict(good)
        del missing["basis"]
        with self.assertRaises(texgen.TextureError):
            texgen.validate(missing)
        cloth = texgen.load_preset(DATA / "fabric-linen.json")
        with self.assertRaises(texgen.TextureError):
            texgen.validate({**cloth, "params": {"threads": 30}})


class Maps(unittest.TestCase):
    def test_same_seed_same_pixels_other_seed_other_pixels(self):
        for path in presets():
            a = made(path)
            b = texgen.generate(texgen.load_preset(path), size=256)
            c = texgen.generate(texgen.load_preset(path), size=256, seed=999)
            for kind in ("base", "roughness", "normal"):
                np.testing.assert_array_equal(a[kind], b[kind], err_msg=f"{path.stem} {kind}")
            self.assertFalse(np.array_equal(a["base"], c["base"]), path.stem)

    def test_every_preset_tiles_both_ways(self):
        for path in presets():
            maps = made(path)
            for kind in ("base", "roughness", "normal", "height"):
                for axis in (0, 1):
                    ratio = texgen.seam_ratio(maps[kind], axis)
                    self.assertLessEqual(ratio, SEAM_LIMIT, f"{path.stem} {kind} axis {axis}: {ratio:.2f}")

    def test_the_seam_measure_catches_a_seam(self):
        ramp = np.tile(np.linspace(0, 1, 256), (256, 1))
        self.assertGreater(texgen.seam_ratio(ramp, 1), 50)
        self.assertGreater(texgen.seam_ratio(ramp.T, 0), 50)
        field = texgen._Field(256, 3)
        good = field.perlin(4, 4)
        bad = field.perlin(4, 4, u=field.u * 1.13)     # not a whole number of cells: must not wrap
        self.assertLessEqual(texgen.seam_ratio(good, 1), SEAM_LIMIT)
        self.assertGreater(texgen.seam_ratio(bad, 1), SEAM_LIMIT)

    def test_ranges_shapes_and_variation(self):
        for path in presets():
            maps = made(path)
            self.assertEqual(maps["base"].shape, (256, 256, 3))
            self.assertEqual(maps["normal"].shape, (256, 256, 3))
            self.assertEqual(maps["roughness"].shape, (256, 256))
            self.assertTrue(np.isfinite(maps["height"]).all(), path.stem)
            self.assertGreaterEqual(float(maps["height"].min()), 0.0)
            self.assertLessEqual(float(maps["height"].max()), 1.0)
            self.assertGreaterEqual(int(maps["roughness"].min()), 5)
            self.assertGreater(float(maps["base"].std()), 1.0, path.stem)
            self.assertGreater(float(maps["height"].std()), 0.01, path.stem)

    def test_normals_are_unit_length_and_point_out(self):
        for path in presets():
            maps = made(path)
            np.testing.assert_allclose(np.linalg.norm(maps["normal_float"], axis=-1), 1.0, atol=1e-4)
            decoded = maps["normal"].astype(np.float64) / 255.0 * 2.0 - 1.0
            np.testing.assert_allclose(np.linalg.norm(decoded, axis=-1), 1.0, atol=0.012, err_msg=path.stem)
            self.assertGreater(float(maps["normal_float"][..., 2].min()), 0.0)

    def test_normal_map_is_opengl(self):
        n = 64
        wave = 0.001 * np.sin(2 * np.pi * (np.arange(n) + 0.5) / n)
        right = texgen.normal_from_height(np.tile(wave, (n, 1)), 0.001)          # rises towards +u at column 0
        self.assertLess(right[0, 0, 0], 0.0)
        self.assertAlmostEqual(float(right[0, 0, 1]), 0.0)
        up = texgen.normal_from_height(np.tile(wave[::-1][:, None], (1, n)), 0.001)   # rises UP the image at the bottom row
        self.assertLess(up[n - 1, 0, 1], 0.0)
        self.assertAlmostEqual(float(up[n - 1, 0, 0]), 0.0)

    def test_slope_does_not_depend_on_the_size(self):
        small, big = made(DATA / "sand-rippled.json", 256), made(DATA / "concrete-cast.json", 512)
        self.assertEqual(small["info"]["size"], 256)
        self.assertEqual(big["info"]["size"], 512)
        for n in (64, 256):
            h = 0.002 * np.sin(2 * np.pi * (np.arange(n) + 0.5) / n)
            slope = texgen.normal_from_height(np.tile(h, (n, 1)), 0.5 / n)[..., 0].min()
            self.assertAlmostEqual(float(slope), -0.0251, delta=0.0008)

    def test_pixel_blocks_are_crisp_squares(self):
        for path in DATA.glob("pixel-*.json"):
            maps = made(path)
            k = 256 // maps["info"]["params"]["pixels"]
            for kind in ("base", "roughness", "normal"):
                a = maps[kind]
                np.testing.assert_array_equal(a, np.repeat(np.repeat(a[::k, ::k], k, 0), k, 1), err_msg=path.stem)

    def test_every_size_works(self):
        for size in texgen.SIZES:
            maps = texgen.generate(texgen.load_preset(DATA / "pixel-ore.json"), size=size)
            self.assertEqual(maps["base"].shape, (size, size, 3))
        self.assertEqual(texgen.generate(texgen.load_preset(DATA / "skin-warm.json"), size=2048)["base"].shape,
                         (2048, 2048, 3))

    def test_recolour_moves_the_mean_to_the_target(self):
        base = made(DATA / "fabric-linen.json")["base"]
        target = (0.1, 0.35, 0.2)
        out = texgen.recolour(base, target)
        mean = texgen.srgb_to_linear(out.astype(np.float64) / 255.0).reshape(-1, 3).mean(axis=0)
        np.testing.assert_allclose(mean, target, rtol=0.06)

    def test_png_round_trip(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")
        maps = made(DATA / "wood-oak.json")
        for kind in ("base", "roughness", "normal"):
            back = np.asarray(Image.open(io.BytesIO(texgen.png_bytes(maps[kind]))))
            np.testing.assert_array_equal(back, maps[kind])


FIXTURE = '''
import bpy, sys
out = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
def cube(name, mat, uvs):
    bpy.ops.mesh.primitive_cube_add(size=2.0)
    ob = bpy.context.object
    ob.name = name
    for layer in list(ob.data.uv_layers):
        ob.data.uv_layers.remove(layer)
    if uvs:
        layer = ob.data.uv_layers.new(name="skin")
        for i, d in enumerate(layer.uv):
            d.vector = (0.01 * i, 0.5 + 0.003 * i * i)
    ob.data.materials.append(mat)
    return ob
bare = bpy.data.materials.new("bare"); bare.use_nodes = True
skin = bpy.data.materials.new("painted"); skin.use_nodes = True
img = bpy.data.images.new("hand_painted", 8, 8); img.pack()
tex = skin.node_tree.nodes.new("ShaderNodeTexImage"); tex.image = img
bsdf = next(n for n in skin.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
skin.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
cube("Crate", bare, False)
cube("Hero", skin, True)
cube("Bystander", bare, False)
bpy.ops.wm.save_as_mainfile(filepath=out)
'''

INSPECT = '''
import bpy, json, sys
src, out = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.open_mainfile(filepath=src)
facts = {"images": sorted((i.name, i.packed_file is not None, i.colorspace_settings.name, i.size[0])
                          for i in bpy.data.images if i.type == "IMAGE"), "objects": {}, "materials": {}}
for o in bpy.data.objects:
    facts["objects"][o.name] = {"uv": {l.name: [[round(c, 5) for c in d.vector] for d in l.uv] for l in o.data.uv_layers},
        "render": [l.name for l in o.data.uv_layers if l.active_render], "mats": [s.material.name for s in o.material_slots]}
for m in bpy.data.materials:
    if m.node_tree is None:
        continue
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    links = {k: (p.inputs[k].links[0].from_node.name if p.inputs[k].is_linked else None)
             for k in ("Base Color", "Roughness", "Normal")}
    facts["materials"][m.name] = {"nodes": len(m.node_tree.nodes), "links": links}
open(out, "w").write(json.dumps(facts))
'''


@unittest.skipUnless(BLENDER_OK, "blender.exe is not installed")
class ApplyInBlender(_env.TempRootsCase):
    def _run(self, script, args):
        result = blender_run.run(script, args, timeout=240)
        self.assertTrue(result.ok, blender_run.log_tail(result.log_path))
        return result

    def _facts(self, blend):
        script, out = self._tmp / "inspect.py", self._tmp / f"{blend.stem}.json"
        script.write_text(INSPECT, encoding="utf-8")
        self._run(script, [blend, out])
        return json.loads(out.read_text(encoding="utf-8"))

    def test_apply_twice_keeps_skin_and_replaces_own_nodes(self):
        work = self.repo / "projects" / "T1"
        work.mkdir(parents=True)
        source, first, second = work / "source.blend", work / "T1_SC01_SH010_tex_v001.blend", work / "T1_SC01_SH010_tex_v002.blend"
        fixture = self._tmp / "fixture.py"
        fixture.write_text(FIXTURE, encoding="utf-8")
        self._run(fixture, [source])
        before = self._facts(source)
        args = ["--preset", "wood-oak", "--objects", "Crate,Hero", "--size", "256"]
        self._run(APPLY, ["--blend", source, "--out", first, "--report", work / "r1.json", *args])
        one = self._facts(first)
        self._run(APPLY, ["--blend", first, "--out", second, "--report", work / "r2.json", *args])
        two = self._facts(second)
        report = json.loads((work / "r2.json").read_text(encoding="utf-8"))

        # the skin's UVs and its painted base colour are untouched; the bare cube got box UVs in metres
        self.assertEqual(two["objects"]["Hero"]["uv"], before["objects"]["Hero"]["uv"])
        self.assertEqual(two["objects"]["Hero"]["render"], ["skin"])
        self.assertEqual(list(two["objects"]["Crate"]["uv"]), ["BFS_tex"])
        flat = [c for uv in two["objects"]["Crate"]["uv"]["BFS_tex"] for c in uv]
        self.assertEqual((min(flat), max(flat)), (-1.0, 1.0))
        self.assertNotIn("BFS_TEX", two["materials"]["painted"]["links"]["Base Color"])
        self.assertTrue(two["materials"]["painted"]["links"]["Roughness"].startswith("BFS_TEX_"))
        # the material shared with an object that was not chosen was copied; that object keeps the plain one
        self.assertEqual(two["objects"]["Bystander"]["mats"], ["bare"])
        copy = two["objects"]["Crate"]["mats"][0]
        self.assertNotEqual(copy, "bare")
        self.assertEqual(two["materials"]["bare"]["links"], {"Base Color": None, "Roughness": None, "Normal": None})
        self.assertTrue(all(v and v.startswith("BFS_TEX_") for v in two["materials"][copy]["links"].values()))
        # second run: same nodes, same images, nothing piled up
        self.assertEqual({k: v["nodes"] for k, v in two["materials"].items()},
                         {k: v["nodes"] for k, v in one["materials"].items()})
        self.assertEqual(two["images"], one["images"])
        self.assertGreater(report["materials"][copy]["own_nodes_removed"], 0)
        self.assertAlmostEqual(report["materials"][copy]["mapping_scale"], 1.0, places=3)
        ours = [i for i in two["images"] if i[0].startswith("BFS_TEX_")]
        self.assertEqual(len(ours), 3)
        for name, packed, space, width in ours:
            self.assertTrue(packed, name)
            self.assertEqual(width, 256)
            self.assertEqual(space, "sRGB" if name.endswith("_base") else "Non-Color", name)

        # a remap of the skinned object adds a layer and leaves the old one and the render choice alone
        third = work / "T1_SC01_SH010_tex_v003.blend"
        self._run(APPLY, ["--blend", second, "--out", third, "--preset", "leather-brown", "--objects", "Hero",
                          "--uv", "box", "--size", "256", "--replace-base"])
        three = self._facts(third)
        self.assertEqual(three["objects"]["Hero"]["uv"]["skin"], before["objects"]["Hero"]["uv"]["skin"])
        self.assertEqual(three["objects"]["Hero"]["render"], ["skin"])
        self.assertIn("BFS_tex", three["objects"]["Hero"]["uv"])
        self.assertTrue(three["materials"]["painted"]["links"]["Base Color"].startswith("BFS_TEX_"))

    def test_refuses_the_library(self):
        target = self.repo / "library" / "characters" / "T1_SC01_SH010_tex_v001.blend"
        result = blender_run.run(APPLY, ["--blend", "nothing.blend", "--out", target, "--preset", "wood-oak"], timeout=120)
        self.assertFalse(result.ok)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
