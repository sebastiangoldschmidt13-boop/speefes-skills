"""Looks (bfs/shading.py, data/shaders, bfs/blender/apply_shader.py).

The first classes are pure Python. The Blender classes build tiny .blend files in temp roots, run the real apply
script on them and read the result back (node graphs, modifiers, slots, and rendered pixels). They skip when
blender.exe is not installed. Nothing is written into the real repo folders or the vault."""

import json
import math
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import _env

from bfs import blender_run, paths, shading

DATA = _env.CODE_ROOT / "data" / "shaders"
SCRIPT = _env.CODE_ROOT / "bfs" / "blender" / "apply_shader.py"
BLENDER_OK = paths.blender_exe().is_file()


def preset(kind="toon", **changes):
    base = {
        "toon": {"bands": [{"from": 0.0, "level": 0.3}, {"from": 0.5, "level": 1.0}]},
        "flat": {"level": 1.0, "interpolation": "Closest"},
        "soft-skin": {"subsurface_weight": 1.0, "subsurface_radius": [1.0, 0.4, 0.2], "subsurface_scale_m": 0.02},
        "rim": {"colour": [0.0, 0.5, 1.0], "strength": 1.0, "power": 3.0},
        "glow": {"colour": None, "strength": 1.0},
        "outline": {"colour": [0.0, 0.0, 0.0], "thickness_frac": 0.005},
    }[kind]
    out = {"schema": shading.SCHEMA, "id": f"x-{kind}", "kind": kind, "basis": "house choice, to be judged by eye", **base}
    out.update(changes)
    return out


class Presets(unittest.TestCase):
    def test_every_shipped_preset_loads_and_is_marked_as_a_house_choice(self):
        files = sorted(DATA.glob("*.json"))
        self.assertGreaterEqual(len(files), 7)
        for path in files:
            p = shading.load_preset(path)
            self.assertEqual(p["id"], path.stem)
            self.assertEqual(p["basis"], "house choice, to be judged by eye", path.name)
        self.assertEqual(shading.preset_ids(), [p.stem for p in files])

    def test_the_asked_for_looks_are_all_shipped(self):
        loaded = [shading.get(i) for i in shading.preset_ids()]
        self.assertEqual({p["kind"] for p in loaded}, set(shading.KINDS))
        self.assertEqual(sorted(len(p["bands"]) for p in loaded if p["kind"] == "toon"), [2, 3])
        self.assertEqual(shading.get("flat-pixel")["interpolation"], "Closest")

    def test_each_kind_accepts_its_own_keys(self):
        for kind in shading.KINDS:
            shading.validate(preset(kind))

    def test_bad_values_are_refused(self):
        band = lambda a, b: {"from": a, "level": b}  # noqa: E731
        bad = [
            preset(schema="bs.other.v1"), preset(id="Bad Id"), preset(id="../x"), preset(kind_override=1),
            preset(bands=[band(0, 1.0)]),
            preset(bands=[band(0, .1), band(.2, .2), band(.4, .3), band(.6, .4)]),
            preset(bands=[band(.1, .2), band(.5, 1.0)]),
            preset(bands=[band(0, .2), band(0, 1.0)]),
            preset(bands=[band(0, 1.0), band(.5, .2)]),
            preset(bands=[band(0, .2), band(.5, 3.0)]),
            preset(bands=[band(0, .2), {"from": .5}]),
            preset("flat", interpolation="Nearest"), preset("flat", level=-1),
            preset("soft-skin", subsurface_weight=2), preset("soft-skin", subsurface_radius=[1, 1]),
            preset("rim", colour=[0, 0, 2]), preset("rim", power=0), preset("rim", strength=True),
            preset("glow", strength=-1), preset("glow", colour="red"),
            preset("outline", thickness_frac=0), preset("outline", colour=None),
        ]
        for p in bad:
            with self.assertRaises(shading.ShaderError, msg=p):
                shading.validate(p)
        for key in ("schema", "id", "kind", "basis", "bands"):
            broken = preset()
            del broken[key]
            with self.assertRaises(shading.ShaderError, msg=key):
                shading.validate(broken)
        with self.assertRaisesRegex(shading.ShaderError, "kind must be"):
            shading.validate({**preset("soft-skin"), "kind": "metal"})
        with self.assertRaises(shading.ShaderError):
            shading.validate([])

    def test_a_misspelt_key_is_refused_not_ignored(self):
        with self.assertRaisesRegex(shading.ShaderError, "strenght"):
            shading.validate(preset("rim", strenght=2.0))

    def test_ids_cannot_leave_the_folder_and_must_match_the_file(self):
        for bad in ("../materials/wet-skin", "a/b", "", "-x", "X"):
            with self.assertRaises(shading.ShaderError, msg=bad):
                shading.get(bad)
        with self.assertRaisesRegex(shading.ShaderError, "no shader preset"):
            shading.get("not-there")
        folder = Path(tempfile.mkdtemp(prefix="bfs-shade-"))
        try:
            (folder / "other-name.json").write_text(json.dumps(preset()), encoding="utf-8")
            (folder / "broken.json").write_text("{", encoding="utf-8")
            with self.assertRaisesRegex(shading.ShaderError, "does not match"):
                shading.get("other-name", folder)
            with self.assertRaisesRegex(shading.ShaderError, "not valid JSON"):
                shading.get("broken", folder)
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class Composition(unittest.TestCase):
    def test_one_base_and_layers_in_a_fixed_order(self):
        plan = shading.plan_look([preset("glow"), preset("toon"), preset("rim")])
        self.assertEqual(plan["base"]["kind"], "toon")
        self.assertEqual([p["kind"] for p in plan["layers"]], ["rim", "glow"])
        self.assertEqual(shading.plan_look([]), {"base": None, "layers": []})

    def test_what_cannot_be_combined(self):
        for chosen in ([preset("toon"), preset("flat")], [preset("flat"), preset("soft-skin")],
                       [preset("rim"), preset("rim", id="y")], [preset("outline")]):
            with self.assertRaises(shading.ShaderError):
                shading.plan_look(chosen)
        with self.assertRaisesRegex(shading.ShaderError, "--look"):
            shading.plan_outline(preset("toon"))
        self.assertEqual(shading.plan_outline(preset("outline"))["kind"], "outline")

    def test_parse_ids(self):
        self.assertEqual(shading.parse_ids("none"), [])
        self.assertEqual(shading.parse_ids("toon-3band, rim-light"), ["toon-3band", "rim-light"])
        for bad in ("", "a,,b", "none,a", "a,a"):
            with self.assertRaises(shading.ShaderError, msg=bad):
                shading.parse_ids(bad)


class Numbers(unittest.TestCase):
    def test_light_reference(self):
        self.assertAlmostEqual(shading.light_reference(), 10.0, places=9)
        self.assertEqual(shading.light_reference(0.0), 1.0)
        self.assertEqual(shading.light_reference(-2.0), 4.0)
        for bad in (99.0, float("nan"), "1"):
            with self.assertRaises(shading.ShaderError):
                shading.light_reference(bad)

    def test_the_default_exposure_is_the_stage_renderers_auto_key(self):
        try:
            from stage import lights, presets
            data = presets.load_lighting(_env.CODE_ROOT / "data")["data"]
        except Exception as exc:  # the stage package is not this module's to keep importable
            self.skipTest(f"stage package not readable: {exc}")
        ev = lights.auto_key_exposure_ev(float(data["reference_key_w"]), float(data["reference_distance_m"]))
        self.assertAlmostEqual(shading.DEFAULT_EXPOSURE_EV, ev, places=6)

    def test_ramp_stops_and_outline_thickness(self):
        self.assertEqual(shading.ramp_stops(preset()), [(0.0, 0.3), (0.5, 1.0)])
        line = preset("outline")
        self.assertAlmostEqual(shading.outline_thickness(line, 2.0), 0.01)
        self.assertEqual(shading.outline_thickness(line, 2.0, 0.5), 0.5)
        for size, override in ((0.0, None), (-1.0, None), (2.0, 0.0), (2.0, -0.1)):
            with self.assertRaises(shading.ShaderError):
                shading.outline_thickness(line, size, override)


# ---- Blender -----------------------------------------------------------------------------------

FIXTURE = r'''
import sys
from pathlib import Path
import bpy

folder = Path(sys.argv[sys.argv.index("--") + 1])
folder.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

COLOURS = [(r, g, b) for r in (40, 200) for g in (60, 220) for b in (30, 120, 180, 250)]


def texture():
    img = bpy.data.images.new("pix", 4, 4, alpha=True)
    flat = []
    for i, (r, g, b) in enumerate(COLOURS):
        flat += [r / 255, g / 255, b / 255, 0.0 if i == 5 else 1.0]
    img.pixels = flat
    img.pack()
    return img


def textured(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = texture()
    tex.interpolation = "Linear"
    cut = nt.nodes.new("ShaderNodeMath")
    cut.operation = "GREATER_THAN"
    cut.inputs[1].default_value = 0.5
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Alpha"], cut.inputs[0])
    nt.links.new(cut.outputs["Value"], bsdf.inputs["Alpha"])
    bsdf.inputs["Roughness"].default_value = 0.77
    return mat


def plain(name, colour):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
    return mat


bpy.ops.mesh.primitive_cube_add(size=1.0)
box = bpy.context.object
box.name = "box"
box.data.materials.append(textured("skin"))
twin = bpy.data.objects.new("twin", box.data)
twin.location = (3.0, 0.0, 0.0)
bpy.context.scene.collection.objects.link(twin)
bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 3.0, 0.0))
card = bpy.context.object
card.name = "card"
card.data.materials.append(plain("cloth", (0.5, 0.1, 0.1)))
bpy.ops.mesh.primitive_cube_add(size=0.5, location=(-3.0, 0.0, 0.0))
bpy.context.object.name = "bare"
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "FIX_SC01_SH010_anim_v001.blend"))


# ---- scenes for the pixel checks
def new_scene(size, exposure, sun=None):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    items = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    scene.render.engine = next(i for i in items if "EEVEE" in i)
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.film_transparent = True
    scene.render.dither_intensity = 0.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = exposure
    scene.eevee.taa_render_samples = 16
    cam = bpy.data.cameras.new("cam")
    cam.type = "ORTHO"
    cam.ortho_scale = 2.0
    cam_ob = bpy.data.objects.new("cam", cam)
    cam_ob.location = (0.0, -5.0, 0.0)
    cam_ob.rotation_euler = (1.5707963267948966, 0.0, 0.0)
    scene.collection.objects.link(cam_ob)
    scene.camera = cam_ob
    if sun is not None:
        light = bpy.data.lights.new("sun", "SUN")
        light.energy = 3.141592653589793
        ob = bpy.data.objects.new("sun", light)
        ob.rotation_euler = sun
        scene.collection.objects.link(ob)
    return scene


scene = new_scene(64, -3.321928094887362)
mesh = bpy.data.meshes.new("panel")
mesh.from_pydata([(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)], [], [(0, 1, 2, 3)])
uv = mesh.uv_layers.new(name="UVMap")
for loop, co in zip(uv.data, [(0, 0), (1, 0), (1, 1), (0, 1)]):
    loop.uv = co
mesh.materials.append(textured("panelmat"))
scene.collection.objects.link(bpy.data.objects.new("panel", mesh))
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "FIX_SC01_SH010_panel_v001.blend"))

for task, sun in (("sun", (0.9, 0.0, -0.7)), ("dark", None)):
    scene = new_scene(128, 0.0, sun)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=0.7)
    ball = bpy.context.object
    ball.name = "ball"
    for poly in ball.data.polygons:
        poly.use_smooth = True
    ball.data.materials.append(plain("ballmat", (0.8, 0.8, 0.8)))
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / f"FIX_SC01_SH010_{task}_v001.blend"))
print("FIXTURE_OK")
'''

FACTS = r'''
import json
import sys
from pathlib import Path
import bpy

args = sys.argv[sys.argv.index("--") + 1:]
out, files = Path(args[0]), args[1:]


def value(v):
    if isinstance(v, (bool, str)) or v is None:
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 5)
    try:
        return [value(x) for x in v]
    except TypeError:
        return str(type(v).__name__)


result = {}
for path in files:
    bpy.ops.wm.open_mainfile(filepath=path)
    mats = {}
    for m in bpy.data.materials:
        if m.users == 0:
            continue
        nodes = {}
        for n in m.node_tree.nodes:
            d = {"idname": n.bl_idname, "props": {k: value(n[k]) for k in sorted(n.keys())},
                 "inputs": {s.identifier: value(s.default_value) for s in n.inputs
                            if not s.is_linked and hasattr(s, "default_value")}}
            if n.type == "TEX_IMAGE":
                d["interpolation"] = n.interpolation
                d["image"] = n.image.name
            if n.type == "VALTORGB":
                d["ramp"] = [n.color_ramp.interpolation] + [[value(e.position), value(e.color)] for e in n.color_ramp.elements]
            nodes[n.name] = d
        mats[m.name] = {
            "nodes": nodes,
            "links": sorted(f"{l.from_node.name}.{l.from_socket.identifier}>{l.to_node.name}.{l.to_socket.identifier}"
                            for l in m.node_tree.links),
            "props": sorted(m.keys()), "culling": m.use_backface_culling, "culling_shadow": m.use_backface_culling_shadow,
        }
    objects = {}
    dg = bpy.context.evaluated_depsgraph_get()
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        centre = sum((v.co for v in o.data.vertices), o.data.vertices[0].co * 0) / len(o.data.vertices)
        base = len(o.data.materials) // 2
        hull = [p for p in me.polygons if o.modifiers and p.material_index >= base]
        solid = [p for p in me.polygons if not (o.modifiers and p.material_index >= base)]
        objects[o.name] = {
            "modifiers": [[m.name, m.type, value(m.thickness), value(m.offset), m.use_flip_normals, m.use_rim,
                           m.material_offset] for m in o.modifiers],
            "slots": [s.material.name if s.material else None for s in o.material_slots],
            "face_materials": [p.material_index for p in o.data.polygons],
            "evaluated": [len(solid), len(hull)],
            "outward": [sum(1 for p in solid if p.normal.dot(p.center - centre) > 0),
                        sum(1 for p in hull if p.normal.dot(p.center - centre) < 0)],
            "evaluated_materials": sorted(set(p.material_index for p in me.polygons)),
        }
        ev.to_mesh_clear()
    result[Path(path).name] = {"materials": mats, "objects": objects,
                               "material_count": len([m for m in bpy.data.materials if m.users])}
out.write_text(json.dumps(result), encoding="utf-8")
print("FACTS_OK")
'''

RENDER = r'''
import sys
from pathlib import Path
import bpy

args = sys.argv[sys.argv.index("--") + 1:]
folder, files = Path(args[0]), args[1:]
for path in files:
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    png = folder / (Path(path).stem + ".png")
    scene.render.filepath = str(png)
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(str(png))
    png.with_suffix(".rgba").write_bytes(bytes(int(round(v * 255)) for v in img.pixels))
print("RENDER_OK")
'''


class BlenderCase(unittest.TestCase):
    """One temp repo and vault for the whole class; Blender runs once per class in setUpClass."""

    @classmethod
    def start_roots(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="bfs-shade-"))
        (cls.tmp / "repo").mkdir()
        (cls.tmp / "vault").mkdir()
        cls._saved = {k: os.environ.get(k) for k in ("BFS_REPO_ROOT", "BFS_VAULT_ROOT")}
        os.environ["BFS_REPO_ROOT"] = str(cls.tmp / "repo")
        os.environ["BFS_VAULT_ROOT"] = str(cls.tmp / "vault")
        assert str(paths.repo_root()) != paths.DEFAULT_REPO_ROOT
        cls.shots = cls.tmp / "repo" / "projects" / "FIX"
        cls.script("fixture.py", FIXTURE, [cls.shots])

    @classmethod
    def stop_roots(cls):
        for k, v in cls._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def script(cls, name, text, args):
        path = cls.tmp / name
        path.write_text(text, encoding="utf-8")
        res = blender_run.run(path, args, timeout=240)
        if not res.ok:
            raise AssertionError(f"{name} failed:\n{blender_run.log_tail(res.log_path, 40)}")
        return res

    @classmethod
    def blend(cls, task, version):
        return cls.shots / f"FIX_SC01_SH010_{task}_v{version:03d}.blend"

    @classmethod
    def apply(cls, source, target, *args):
        res = blender_run.run(SCRIPT, ["--blend", source, "--out", target, *args], timeout=120)
        if not (res.ok and target.is_file()):
            raise AssertionError(f"apply_shader {args} failed:\n{blender_run.log_tail(res.log_path, 40)}")
        return json.loads(target.with_name(target.stem + "_shading.json").read_text(encoding="utf-8"))


@unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
class RealGraphs(BlenderCase):
    ALL = ("--look", "toon-3band,rim-light", "--outline", "outline-black")

    @classmethod
    def setUpClass(cls):
        cls.start_roots()
        try:
            v = lambda n: cls.blend("anim", n)  # noqa: E731
            plan = [
                (1, 2, cls.ALL),                                            # first run
                (2, 3, cls.ALL),                                            # the same again, on its own output
                (3, 4, ("--look", "flat-pixel")),                           # switch the look, outline untouched
                (1, 5, ("--look", "flat-pixel", "--outline", "outline-black")),   # the same state, applied directly
                (4, 6, ("--look", "none", "--outline", "none")),            # take everything off
                (1, 7, ("--look", "soft-skin,emissive-glow")),
                (2, 8, ("--outline", "outline-black")),                     # outline again, look untouched
                (1, 9, ("--look", "toon-2band", "--objects", "card")),
                (1, 10, ("--outline", "outline-black", "--material", "skin", "--thickness", "0.05")),
            ]
            cls.reports = {out: cls.apply(v(src), v(out), *args) for src, out, args in plan}
            facts = cls.tmp / "facts.json"
            cls.script("facts.py", FACTS, [facts, *[v(n) for n in range(1, 11)]])
            data = json.loads(facts.read_text(encoding="utf-8"))
            cls.facts = {n: data[v(n).name] for n in range(1, 11)}
        except BaseException:
            cls.stop_roots()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.stop_roots()

    def surface(self, n, material):
        mat = self.facts[n]["materials"][material]
        out = next(name for name, d in mat["nodes"].items() if d["idname"] == "ShaderNodeOutputMaterial")
        return next(l.split(">")[0] for l in mat["links"] if l.endswith(f">{out}.Surface"))

    def test_the_original_nodes_stay_and_the_texture_feeds_the_new_look(self):
        before, after = self.facts[1]["materials"]["skin"], self.facts[2]["materials"]["skin"]
        self.assertTrue(set(before["nodes"]) <= set(after["nodes"]))
        tex = next(n for n, d in before["nodes"].items() if d["idname"] == "ShaderNodeTexImage")
        self.assertIn(f"{tex}.Color>bfs_toon_colour.A_Color", after["links"])
        self.assertTrue(any(l.startswith("Math.Value>bfs_cutout_mix") for l in after["links"]), after["links"])
        self.assertEqual(self.surface(2, "skin"), "bfs_rim_add.Shader")
        self.assertEqual(after["nodes"]["Principled BSDF"]["props"], {"bfs_orig_surface": "BSDF"})

    def test_a_plain_colour_stays_the_colour(self):
        node = self.facts[2]["materials"]["cloth"]["nodes"]["bfs_toon_colour"]
        self.assertEqual(node["inputs"]["A_Color"], [0.5, 0.1, 0.1, 1.0])
        self.assertEqual(self.reports[2]["materials"]["cloth"]["colour_from"], "colour 0.500, 0.100, 0.100")
        self.assertEqual(self.reports[2]["materials"]["skin"]["colour_from"], "image pix")

    def test_the_band_ramp_is_the_presets(self):
        ramp = self.facts[2]["materials"]["skin"]["nodes"]["bfs_toon_bands"]["ramp"]
        want = shading.ramp_stops(shading.get("toon-3band"))
        self.assertEqual(ramp[0], "CONSTANT")
        self.assertEqual(len(ramp) - 1, len(want))
        for (position, colour), (at, level) in zip(ramp[1:], want):
            self.assertAlmostEqual(position, at, places=4)
            self.assertAlmostEqual(colour[0], level, places=4)

    def test_running_twice_does_not_stack(self):
        self.assertEqual(self.facts[3], self.facts[2])
        self.assertEqual(self.reports[3]["added_nodes_per_material"], self.reports[2]["added_nodes_per_material"])
        self.assertGreater(self.reports[3]["looks_removed"]["skin"]["removed"], 0)
        self.assertEqual(self.reports[3]["outline_modifiers_removed"], 4)

    def test_outline_alone_replaces_only_the_outline(self):
        self.assertEqual(self.facts[8], self.facts[2])

    def test_switching_the_look_equals_applying_it_directly(self):
        self.assertEqual(self.facts[4], self.facts[5])
        self.assertNotIn("bfs_toon_bands", self.facts[4]["materials"]["skin"]["nodes"])

    def test_flat_sets_nearest_sampling_and_remembers_the_old_one(self):
        nodes = self.facts[4]["materials"]["skin"]["nodes"]
        tex = next(d for d in nodes.values() if d["idname"] == "ShaderNodeTexImage")
        self.assertEqual(tex["interpolation"], "Closest")
        self.assertEqual(tex["props"], {"bfs_prev_interpolation": "Linear"})
        self.assertEqual(self.surface(4, "skin"), "bfs_cutout_mix.Shader")

    def test_none_puts_the_file_back_as_it_was(self):
        self.assertEqual(self.facts[6], self.facts[1])

    def test_the_outline_is_an_inverted_hull_with_one_line_slot_per_slot(self):
        objects = self.facts[2]["objects"]
        for name, faces in (("box", 6), ("twin", 6), ("card", 1), ("bare", 6)):
            ob = objects[name]
            self.assertEqual(len(ob["modifiers"]), 1, name)
            mod_name, mod_type, thickness, offset, flip, rim, material_offset = ob["modifiers"][0]
            self.assertEqual((mod_name, mod_type, offset, flip, rim, material_offset),
                             ("bfs_outline", "SOLIDIFY", 1.0, True, False, 1), name)
            self.assertGreater(thickness, 0.0)
            self.assertEqual(len(ob["slots"]), 2, name)
            self.assertEqual(ob["evaluated"], [faces, faces], name)
            self.assertEqual(ob["face_materials"], self.facts[1]["objects"][name]["face_materials"])
        self.assertEqual(objects["box"]["outward"], [6, 6])       # surface points out, hull points in
        self.assertEqual(objects["bare"]["outward"], [6, 6])
        for name, mat in self.facts[2]["materials"].items():
            if name.startswith("bfs_outline"):
                self.assertTrue(mat["culling"] and mat["culling_shadow"], name)
        self.assertFalse(self.facts[2]["materials"]["skin"]["culling"])

    def test_a_cut_out_material_gets_a_cut_out_line(self):
        line = self.facts[2]["objects"]["box"]["slots"][1]
        self.assertEqual(line, "bfs_outline_outline-black_skin")
        mat = self.facts[2]["materials"][line]
        self.assertTrue(any(l.startswith("Math.Value>bfs_outline_mix") for l in mat["links"]), mat["links"])
        self.assertEqual(self.facts[2]["objects"]["card"]["slots"][1], "bfs_outline_outline-black")

    def test_open_meshes_are_warned_about(self):
        report = self.reports[2]
        self.assertEqual(report["outline_objects"]["card"]["open_edges"], 4)
        self.assertEqual(report["outline_objects"]["box"]["open_edges"], 0)
        self.assertTrue(any(w.startswith("card:") and "open edges" in w for w in report["warnings"]))

    def test_soft_skin_copies_the_principled_and_glow_sits_on_top(self):
        mat = self.facts[7]["materials"]["skin"]
        node = mat["nodes"]["bfs_skin_bsdf"]
        want = shading.get("soft-skin")
        self.assertAlmostEqual(node["inputs"]["Subsurface Weight"], want["subsurface_weight"], places=4)
        self.assertAlmostEqual(node["inputs"]["Subsurface Scale"], want["subsurface_scale_m"], places=4)
        self.assertAlmostEqual(node["inputs"]["Roughness"], want["roughness"], places=4)
        self.assertNotIn("Base Color", node["inputs"])            # linked, not a number
        self.assertNotIn("Alpha", node["inputs"])
        self.assertIn("Math.Value>bfs_skin_bsdf.Alpha", mat["links"])
        self.assertEqual(self.surface(7, "skin"), "bfs_glow_add.Shader")
        self.assertIn("Math.Value>bfs_glow_alpha.Value_001", mat["links"])
        self.assertAlmostEqual(mat["nodes"]["Principled BSDF"]["inputs"]["Roughness"], 0.77, places=4)

    def test_choosing_objects_leaves_the_others_alone(self):
        self.assertEqual(sorted(self.reports[9]["materials"]), ["cloth"])
        self.assertEqual(self.facts[9]["materials"]["skin"], self.facts[1]["materials"]["skin"])
        self.assertEqual(self.facts[9]["objects"], self.facts[1]["objects"])

    def test_material_filter_and_explicit_thickness_for_the_outline(self):
        objects = self.facts[10]["objects"]
        self.assertEqual(objects["box"]["slots"][1], "bfs_outline_outline-black_skin")
        self.assertEqual(objects["card"]["slots"][1], "bfs_outline_outline-black_none")
        self.assertAlmostEqual(objects["box"]["modifiers"][0][2], 0.05, places=4)
        self.assertEqual(self.reports[10]["outline_thickness_m"], 0.05)

    def test_refusals_write_nothing(self):
        source, fresh = self.blend("anim", 1), self.blend("anim", 99)
        library = self.tmp / "repo" / "library" / "FIX_SC01_SH010_anim_v001.blend"
        existing = self.blend("anim", 2)
        stamp = existing.stat().st_mtime_ns
        cases = [
            (existing, ["--look", "flat-pixel"], "already exists"),
            (self.shots / "not-a-shot-name.blend", ["--look", "flat-pixel"], "shot file name"),
            (library, ["--look", "flat-pixel"], "library"),
            (self.tmp / "FIX_SC01_SH010_anim_v001.blend", ["--look", "flat-pixel"], "outside"),
            (fresh, [], "--look, --outline or both"),
            (fresh, ["--look", "outline-black"], "--outline"),
            (fresh, ["--look", "no-such-look"], "no shader preset"),
            (fresh, ["--look", "flat-pixel", "--objects", "ghost"], "ghost"),
            (fresh, ["--look", "flat-pixel", "--material", "ghost"], "ghost"),
            (fresh, ["--look", "flat-pixel", "--thickness", "0.1"], "--thickness"),
        ]
        for target, args, words in cases:
            res = blender_run.run(SCRIPT, ["--blend", source, "--out", target, *args], timeout=120)
            log = Path(res.log_path).read_text(encoding="utf-8", errors="replace")
            self.assertFalse(res.ok, f"{args} {target.name}\n{log}")
            self.assertIn(words, log, args)
            self.assertNotIn("BFS_APPLY_SHADER_OK", log)
            if target != existing:
                self.assertFalse(target.exists(), target)
        self.assertEqual(existing.stat().st_mtime_ns, stamp)


@unittest.skipUnless(BLENDER_OK, "blender.exe not installed")
class RealPixels(BlenderCase):
    """Small Eevee renders: what each look actually puts on screen."""

    @classmethod
    def setUpClass(cls):
        cls.start_roots()
        try:
            panel, sun, dark = (cls.blend(t, 1) for t in ("panel", "sun", "dark"))
            zero = ("--exposure-ev", "0")
            plan = {
                "flat": (panel, "panel", 2, ("--look", "flat-pixel")),
                "toon2": (sun, "sun", 2, ("--look", "toon-2band", *zero)),
                "toon3": (sun, "sun", 3, ("--look", "toon-3band", *zero)),
                "toonline": (sun, "sun", 4, ("--look", "toon-2band", "--outline", "outline-black",
                                             "--thickness", "0.1", *zero)),
                "rim": (dark, "dark", 2, ("--look", "rim-light", *zero)),
                "glow": (dark, "dark", 3, ("--look", "emissive-glow", *zero)),
                "line": (dark, "dark", 4, ("--look", "flat-pixel", "--outline", "outline-black",
                                           "--thickness", "0.1", *zero)),
            }
            files = {"panel_before": panel, "dark_before": dark}
            for name, (source, task, version, args) in plan.items():
                files[name] = cls.blend(task, version)
                cls.apply(source, files[name], *args)
            shots = cls.tmp / "shots"
            shots.mkdir()
            cls.script("render.py", RENDER, [shots, *files.values()])
            cls.pixels = {name: (shots / (path.stem + ".rgba")).read_bytes() for name, path in files.items()}
        except BaseException:
            cls.stop_roots()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.stop_roots()

    def at(self, name, x, y):
        data = self.pixels[name]
        size = int(round(math.sqrt(len(data) / 4)))
        i = (y * size + x) * 4
        return tuple(data[i:i + 4])

    @staticmethod
    def srgb(linear):
        return 255.0 * (12.92 * linear if linear <= 0.0031308 else 1.055 * linear ** (1 / 2.4) - 0.055)

    def ball(self, name, radius_px):
        """Grey values of the pixels well inside the ball (centre 64, 64)."""
        values = []
        for y in range(128):
            for x in range(128):
                if (x + 0.5 - 64) ** 2 + (y + 0.5 - 64) ** 2 <= radius_px ** 2:
                    values.append(self.at(name, x, y)[0])
        return values

    def test_flat_shows_the_painted_pixels_without_any_light(self):
        colours = [(r, g, b) for r in (40, 200) for g in (60, 220) for b in (30, 120, 180, 250)]
        for i, want in enumerate(colours):
            column, row = i % 4, i // 4
            x, y = column * 16 + 8, row * 16 + 8
            got = self.at("flat", x, y)
            self.assertEqual(self.at("panel_before", x, y)[:3], (0, 0, 0), "the lit original is black with no light")
            if i == 5:
                self.assertEqual(got[3], 0, "the clear texel stays clear")
                continue
            self.assertEqual(got[3], 255)
            for channel in range(3):
                self.assertLessEqual(abs(got[channel] - want[channel]), 3, f"texel {i}: {got} wanted {want}")
            for edge in (column * 16 + 1, column * 16 + 14):          # nearest sampling: one colour up to the edge
                self.assertLessEqual(max(abs(a - b) for a, b in zip(self.at("flat", edge, y)[:3], want)), 3, i)

    def check_bands(self, name, preset_id):
        levels = [level for _, level in shading.ramp_stops(shading.get(preset_id))]
        want = [self.srgb(0.8 * level) for level in levels]
        values = self.ball(name, 40)
        counts = [sum(1 for v in values if abs(v - w) <= 3) for w in want]
        share = sum(counts) / len(values)
        self.assertGreater(share, 0.9, f"{name}: only {share:.2f} of the ball sits on the {len(want)} bands {counts}")
        for count in counts:
            self.assertGreater(count / len(values), 0.03, f"{name}: a band is missing {counts}")

    def test_two_bands_on_screen(self):
        self.check_bands("toon2", "toon-2band")

    def test_three_bands_on_screen(self):
        self.check_bands("toon3", "toon-3band")

    def test_the_hull_does_not_shade_the_model_inside_it(self):
        lit = self.srgb(0.8)
        plain = sum(1 for v in self.ball("toon2", 40) if abs(v - lit) <= 3)
        lined = sum(1 for v in self.ball("toonline", 40) if abs(v - lit) <= 3)
        self.assertGreater(plain, 500)
        self.assertLess(abs(plain - lined) / plain, 0.05, (plain, lined))

    def test_rim_lights_the_edge_and_not_the_middle(self):
        self.assertEqual(self.at("dark_before", 64, 64)[:3], (0, 0, 0))
        middle, edge = self.at("rim", 64, 64), self.at("rim", 64 + 43, 64)
        self.assertLess(max(middle[:3]), 5, middle)
        self.assertGreater(edge[2], 80, edge)
        self.assertGreater(edge[2], edge[0], "the rim has the preset's blue colour")

    def test_glow_gives_off_the_base_colour(self):
        strength = shading.get("emissive-glow")["strength"]
        got = self.at("glow", 64, 64)
        self.assertLessEqual(abs(got[0] - self.srgb(0.8 * strength)), 3, got)

    def test_the_line_is_around_the_ball_and_not_over_it(self):
        # radius 0.7 m on a 2 m wide, 128 px frame = 44.8 px; the 0.1 m line adds 6.4 px
        middle, ring, outside = self.at("line", 64, 64), self.at("line", 64 + 48, 64), self.at("line", 64 + 56, 64)
        self.assertLessEqual(abs(middle[0] - self.srgb(0.8)), 3, middle)
        self.assertEqual(ring[3], 255, ring)
        self.assertLess(max(ring[:3]), 5, ring)
        self.assertEqual(outside[3], 0, outside)


if __name__ == "__main__":
    unittest.main()
