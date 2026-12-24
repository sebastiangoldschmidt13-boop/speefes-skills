"""Grow fur on any model, or measure its textures. Called by `python -m bfs.fur` (see there).

Fur: strands are laid on the rest-pose surface by area, coloured from the picture under their root, and made into one
curves object per rigid part (the bone that holds the root), parented to that bone so it follows the animation. Face
parts (anything with a bfs_part property) and hidden objects are left bare. The source is only read.
"""

import json
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

from bfs import fur, saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "out": None, "preset": None, "scale": "1", "strands": "60000", "seed": "1", "comb": "0,0,-1",
            "objects": None, "picture": None, "report": None, "textures": None, "bare": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    return opts


def meshes(names=None):
    if names:
        found = [bpy.data.objects.get(n) for n in names.split(",")]
        if any(o is None or o.type != "MESH" for o in found):
            raise SystemExit(f"no mesh object among {names}; have {', '.join(o.name for o in bpy.data.objects if o.type == 'MESH')}")
        return found
    return [o for o in bpy.context.scene.objects if o.type == "MESH" and not o.hide_render and "bfs_part" not in o]


def base_image(material):
    """The picture feeding the base colour, and that colour's flat value."""
    if material is None or not material.use_nodes:
        return None, tuple(material.diffuse_color[:3]) if material else (0.5, 0.5, 0.5)
    shader = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if shader is None:
        node = next((n for n in material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
        return node, tuple(material.diffuse_color[:3])
    socket = shader.inputs["Base Color"]
    todo, seen = [link.from_node for link in socket.links], set()
    while todo:
        node = todo.pop(0)
        if node.name in seen:
            continue
        seen.add(node.name)
        if node.type == "TEX_IMAGE" and node.image:
            return node, tuple(socket.default_value[:3])
        todo += [link.from_node for s in node.inputs for link in s.links]
    return None, tuple(socket.default_value[:3])


PIXELS = {}


def pixels_of(image):
    if image.name not in PIXELS:
        w, h = image.size
        data = np.empty(w * h * image.channels, dtype=np.float32)
        image.pixels.foreach_get(data)
        PIXELS[image.name] = data.reshape(h, w, image.channels)
    return PIXELS[image.name]


def linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def colour_at(node, flat, uv):
    if node is None or uv is None or not node.image.size[0]:
        return flat
    data = pixels_of(node.image)
    h, w = data.shape[:2]
    x, y = int((uv[0] % 1.0) * w) % w, int((uv[1] % 1.0) * h) % h
    rgb = [float(v) for v in data[y, x, :3]] if data.shape[2] >= 3 else [float(data[y, x, 0])] * 3
    return tuple(rgb) if node.image.is_float else tuple(linear(v) for v in rgb)


def render_uv(mesh):
    return next((layer for layer in mesh.uv_layers if layer.active_render), mesh.uv_layers.active)


def armature_of(ob):
    for mod in ob.modifiers:
        if mod.type == "ARMATURE" and mod.object:
            return mod.object
    return ob.parent if ob.parent and ob.parent.type == "ARMATURE" else None


def bone_of(ob, arm, vertex):
    if arm is None:
        return ob.parent_bone if ob.parent_type == "BONE" else None
    best, weight = None, 0.0
    for g in ob.data.vertices[vertex].groups:
        name = ob.vertex_groups[g.group].name
        if name in arm.data.bones and g.weight > weight:
            best, weight = name, g.weight
    return best


def roots_of(ob, preset, budget_triangles, counts, rng, groups):
    """Scatter this object's strands: groups[(object, bone)] = [roots, normals, colours]."""
    mesh = ob.data
    world = ob.matrix_world
    turn = world.to_3x3().inverted_safe().transposed()
    uv = render_uv(mesh)
    arm = armature_of(ob)
    looks = [base_image(slot.material) for slot in ob.material_slots] or [(None, (0.5, 0.5, 0.5))]
    for tri, count in zip(budget_triangles, counts):
        if not count:
            continue
        corners = [world @ mesh.vertices[v].co for v in tri.vertices]
        normal = (turn @ tri.normal).normalized()
        node, flat = looks[min(tri.material_index, len(looks) - 1)]
        bone = bone_of(ob, arm, tri.vertices[0])
        into = groups.setdefault((ob.name, bone), [[], [], []])
        for _ in range(count):
            a, b = math.sqrt(rng.random()), rng.random()
            weights = (1 - a, a * (1 - b), a * b)
            root = sum((c * w for c, w in zip(corners, weights)), Vector())
            at = None
            if uv is not None:
                at = [sum(uv.data[loop].uv[i] * w for loop, w in zip(tri.loops, weights)) for i in range(2)]
            into[0].append(tuple(root))
            into[1].append(tuple(normal))
            into[2].append(colour_at(node, flat, at))


def fur_material(name, preset):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    colour = tree.nodes.new("ShaderNodeAttribute")
    colour.attribute_name = "fur_colour"
    info = tree.nodes.new("ShaderNodeHairInfo")
    amount = tree.nodes.new("ShaderNodeMath")
    amount.operation = "MULTIPLY"
    amount.inputs[1].default_value = preset["tip_light"]
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type, mix.blend_type = "RGBA", "SCREEN"
    in_a = [s for s in mix.inputs if s.name == "A" and s.type == "RGBA"][0]
    in_b = [s for s in mix.inputs if s.name == "B" and s.type == "RGBA"][0]
    tree.links.new(info.outputs["Intercept"], amount.inputs[0])
    tree.links.new(amount.outputs[0], mix.inputs[0])
    tree.links.new(colour.outputs["Color"], in_a)
    tree.links.new(colour.outputs["Color"], in_b)
    tree.links.new([s for s in mix.outputs if s.type == "RGBA"][0], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = preset["roughness"]
    return material


def make_curves(name, strands, colours, preset, material):
    data = bpy.data.hair_curves.new(name)
    data.add_curves([fur.POINTS] * len(strands))
    flat = np.array([c for s in strands for p in s for c in p], dtype=np.float32)
    data.attributes["position"].data.foreach_set("vector", flat)
    radius = data.attributes.get("radius") or data.attributes.new("radius", "FLOAT", "POINT")
    radius.data.foreach_set("value", np.array(fur.radii(preset) * len(strands), dtype=np.float32))
    colour = data.attributes.new("fur_colour", "FLOAT_COLOR", "CURVE")
    colour.data.foreach_set("color", np.array([v for c in colours for v in (*c[:3], 1.0)], dtype=np.float32))
    data.materials.append(material)
    return bpy.data.objects.new(name, data)


def look_at(ob, target):
    ob.rotation_euler = (Vector(target) - ob.location).to_track_quat("-Z", "Y").to_euler()


def picture(objects, path, label):
    """A quick lit still of the objects, from a temporary camera and two lamps (the saved file has neither)."""
    scene = bpy.context.scene
    corners = [o.matrix_world @ Vector(c) for o in objects for c in o.bound_box]
    low = Vector(min(c[i] for c in corners) for i in range(3))
    high = Vector(max(c[i] for c in corners) for i in range(3))
    middle, size = (low + high) / 2, max(high - low)
    made = []
    camera = bpy.data.cameras.new("fur_check")
    camera.lens = 70
    cam = bpy.data.objects.new("fur_check", camera)
    cam.location = middle + Vector((0.9, -1.0, 0.45)).normalized() * size * 2.7
    look_at(cam, middle)
    made.append(cam)
    for name, offset, power, colour in (("key", (-0.8, -1.0, 1.1), 38.0, (1.0, 0.94, 0.86)),
                                        ("rim", (0.7, 1.0, 0.9), 55.0, (0.6, 0.75, 1.0))):
        lamp = bpy.data.lights.new("fur_" + name, "AREA")
        lamp.size, lamp.energy, lamp.color = size * 0.8, power * size * size, colour
        ob = bpy.data.objects.new("fur_" + name, lamp)
        ob.location = middle + Vector(offset).normalized() * size * 2.0
        look_at(ob, middle)
        made.append(ob)
    for ob in made:
        scene.collection.objects.link(ob)
    world = bpy.data.worlds.new("fur_check")
    world.use_nodes = True
    back = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    back.inputs["Color"].default_value = (0.05, 0.055, 0.065, 1.0)
    keep = (scene.camera, scene.world, scene.render.engine, scene.render.filepath)
    scene.camera, scene.world = cam, world
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "HIP"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        if any(d.type == kind for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == kind
            scene.cycles.device = "GPU"
            break
    scene.cycles.samples, scene.cycles.use_denoising = 64, True
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 640, 480, 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 92
    out = path.with_name(f"{path.stem}_{label}.jpg")
    if out.exists():
        raise SystemExit(f"{out} exists")
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    for ob in made:
        bpy.data.objects.remove(ob)
    scene.camera, scene.world, scene.render.engine, scene.render.filepath = keep
    return str(out)


def textures():
    surfaces = []
    for ob in meshes():
        mesh = ob.data
        mesh.calc_loop_triangles()
        uv = render_uv(mesh)
        for index, slot in enumerate(ob.material_slots):
            node, _ = base_image(slot.material)
            if node is None:
                surfaces.append({"object": ob.name, "material": slot.material.name if slot.material else "?", "image": None})
                continue
            image = node.image
            missing = image.source == "FILE" and not image.packed_file and not Path(bpy.path.abspath(image.filepath)).is_file()
            texels, area, stretches = 0.0, 0.0, []
            w, h = image.size
            mapping = any(l.from_node.type == "MAPPING" for l in node.inputs["Vector"].links)
            tiles = 1.0
            if mapping:
                scale = node.inputs["Vector"].links[0].from_node.inputs["Scale"].default_value
                tiles = (abs(scale[0]) + abs(scale[1])) / 2 or 1.0
            if uv is not None and w:
                for tri in mesh.loop_triangles:
                    if tri.material_index != index:
                        continue
                    p = [ob.matrix_world @ mesh.vertices[v].co for v in tri.vertices]
                    t = [Vector((uv.data[l].uv[0] * w * tiles, uv.data[l].uv[1] * h * tiles)) for l in tri.loops]
                    e1, e2 = p[1] - p[0], p[2] - p[0]
                    surface = e1.cross(e2).length / 2
                    if surface < 1e-8:
                        continue
                    d1, d2 = t[1] - t[0], t[2] - t[0]
                    pixels = abs(d1.x * d2.y - d1.y * d2.x) / 2
                    texels += pixels
                    area += surface
                    x = e1.normalized()
                    y = e2 - x * e2.dot(x)
                    if y.length < 1e-8 or pixels < 1e-9:
                        continue
                    y = y.normalized()
                    flat = np.array([[e1.dot(x), e2.dot(x)], [e1.dot(y), e2.dot(y)]])
                    jacobian = np.array([[d1.x, d2.x], [d1.y, d2.y]]) @ np.linalg.inv(flat)
                    values = np.linalg.svd(jacobian, compute_uv=False)
                    stretches.append((float(values[0] / max(values[1], 1e-9)), surface))
            stretch = None
            if stretches:
                stretches.sort()
                half, total = 0.0, sum(s for _, s in stretches)
                for value, surface in stretches:
                    half += surface
                    if half >= total * 0.9:
                        stretch = round(value, 2)
                        break
            surfaces.append({"object": ob.name, "material": slot.material.name, "image": image.name,
                             "size": [w, h], "missing": missing, "pixel_art": node.interpolation == "Closest" or max(w, h) <= 128,
                             "texels_per_m": round(math.sqrt(texels / area), 1) if area else None, "stretch": stretch})
    return {"surfaces": surfaces, "faults": fur.judge_textures(surfaces)}


def follow(arms, targets, coats, seed) -> float:
    """Bend every bone a little and measure how far the strand roots are from the bent surface: the distance in mm
    that 95 of 100 sampled roots stay within. Run on the open file after it is saved."""
    rng = random.Random(seed)
    for arm in arms:
        arm.data.pose_position = "POSE"
        if arm.animation_data:
            arm.animation_data_clear()
        for pb in arm.pose.bones:
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = [rng.uniform(-0.3, 0.3) for _ in range(3)]
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    trees = []
    for ob in targets:
        shaped = ob.evaluated_get(deps)
        mesh = shaped.to_mesh()
        trees.append(BVHTree.FromPolygons([shaped.matrix_world @ v.co for v in mesh.vertices],
                                          [list(p.vertices) for p in mesh.polygons]))
        shaped.to_mesh_clear()
    misses = []
    for coat in coats:
        positions = coat.data.attributes["position"].data
        strands = len(positions) // fur.POINTS
        for i in rng.sample(range(strands), min(strands, 200)):
            root = coat.matrix_world @ Vector(positions[i * fur.POINTS].vector)
            misses.append(min(t.find_nearest(root)[3] for t in trees))
    misses.sort()
    return round(misses[int(0.95 * (len(misses) - 1))] * 1000, 2) if misses else 0.0


def finish(result, opts):
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("BFS_FUR_OK", json.dumps(result))


def main():
    opts = parse_args()
    bpy.ops.wm.open_mainfile(filepath=opts["blend"])
    if opts["textures"]:
        finish(textures(), opts)
        return
    out = Path(opts["out"])
    saveguard.check_write_path(out)
    preset = fur.scaled(fur.load()[opts["preset"]], float(opts["scale"]))
    seed = int(opts["seed"])
    comb = tuple(float(v) for v in opts["comb"].split(","))
    targets = meshes(opts["objects"])
    if not targets:
        raise SystemExit("no mesh to grow fur on")
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    for arm in arms:
        arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    shot = None
    if opts["picture"]:
        shot = Path(opts["picture"])
        if (REPO / "renders").resolve() not in shot.resolve().parents:
            raise SystemExit("--picture is a new picture under renders\\")
        shot.parent.mkdir(parents=True, exist_ok=True)
    words = tuple(w for w in opts["bare"].lower().split(",") if w) if opts["bare"] else fur.BARE_WORDS
    left_bare = set()
    pieces = []
    for ob in targets:
        ob.data.calc_loop_triangles()
        for tri in ob.data.loop_triangles:
            slot = ob.material_slots[tri.material_index] if tri.material_index < len(ob.material_slots) else None
            if slot and slot.material and fur.bare(slot.material.name, words):
                left_bare.add(slot.material.name)
                continue
            p = [ob.matrix_world @ ob.data.vertices[v].co for v in tri.vertices]
            pieces.append((ob, tri, (p[1] - p[0]).cross(p[2] - p[0]).length / 2))
    counts, kept = fur.share_out([a for _, _, a in pieces], preset["per_m2"], int(opts["strands"]))
    rng, groups = random.Random(seed), {}
    for ob in targets:
        mine = [(tri, n) for (o, tri, _), n in zip(pieces, counts) if o == ob]
        roots_of(ob, preset, [t for t, _ in mine], [n for _, n in mine], rng, groups)
    material = fur_material(f"bfs_fur_{opts['preset']}", preset)
    made, total = [], 0
    for index, ((name, bone), (roots, normals, colours)) in enumerate(sorted(groups.items(), key=lambda g: (g[0][0], str(g[0][1])))):
        strands = fur.grow(roots, normals, preset, comb, seed + index)
        coat = make_curves(f"fur_{name}_{bone or 'surface'}", strands, colours, preset, material)
        source = bpy.data.objects[name]
        coat["bfs_part"] = "fur"
        coat["bfs_fur"] = opts["preset"]
        source.users_collection[0].objects.link(coat)
        arm = armature_of(source)
        if bone and arm is not None:
            coat.parent, coat.parent_type, coat.parent_bone = arm, "BONE", bone
        else:
            coat.parent = source
        bpy.context.view_layer.update()
        coat.matrix_world = Matrix.Identity(4)                  # the strands are stored in world space at rest
        made.append(coat)
        total += len(strands)
    bpy.context.view_layer.update()
    pictures = []
    if shot:                                                    # the same camera and lamps, without and with the coat
        for label, hidden in (("bare", True), ("fur", False)):
            for coat in made:
                coat.hide_render = hidden
            pictures.append(picture(targets, shot, label))
    for arm in arms:
        arm.data.pose_position = "POSE"
    for image in bpy.data.images:
        if image.source == "FILE" and not image.packed_file and Path(bpy.path.abspath(image.filepath)).is_file():
            image.pack()
    result = {"preset": opts["preset"], "strands": total, "kept_share": kept, "coats": len(made),
              "covered": [o.name for o in targets], "left_bare": sorted(left_bare), "pictures": pictures,
              "furred_materials": sorted({o.material_slots[t.material_index].material.name for o, t, _ in pieces if t.material_index < len(o.material_slots) and o.material_slots[t.material_index].material}),
              "saved": str(saveguard.safe_save_as(out))}
    if arms:
        result["follow_miss_mm"] = follow(arms, targets, made, seed)
        result["faults"] = [] if result["follow_miss_mm"] <= 6.0 else [
            f"bent, the strand roots sit up to {result['follow_miss_mm']} mm off the surface (a smoothly skinned mesh: "
            "this tool follows rigid parts)"]
    finish(result, opts)


if __name__ == "__main__":
    main()
