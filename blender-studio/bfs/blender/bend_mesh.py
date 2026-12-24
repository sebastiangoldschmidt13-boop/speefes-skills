"""The Blender side of bfs\\bend.py: bend, twist, dent and break a mesh; or show every material under one load.

    blender -b --python bend_mesh.py -- --mode apply|preview ... --out <new file>
The input file is only read; apply saves a NEW file through bfs.saveguard.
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

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

from bfs import bend, saveguard  # noqa: E402

AXES = {"x": 0, "y": 1, "z": 2}


def fine(mesh, longest):
    """Cut long edges until the mesh can curve."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    for _ in range(8):
        edges = [e for e in bm.edges if e.calc_length() > longest]
        if not edges or len(bm.verts) > 60000:
            break
        bmesh.ops.subdivide_edges(bm, edges=edges, cuts=1, use_grid_fill=True)
    bm.to_mesh(mesh)
    bm.free()


def lay_down(ob, floor, away, rng):
    """A loose broken piece tipped over and resting on the floor, `away` metres to the side."""
    import impact_mesh
    impact_mesh.centre_origin(ob)
    ob.rotation_euler = (rng.uniform(-0.25, 0.25), math.pi / 2 * rng.choice((-1, 1)) + rng.uniform(-0.3, 0.3),
                         rng.uniform(-0.8, 0.8))
    ob.location.x += away
    ob.location.y += rng.uniform(-0.12, 0.12)
    bpy.context.view_layer.update()
    low = min((ob.matrix_world @ v.co).z for v in ob.data.vertices)
    ob.location.z += floor - low


def broken_apart(ob, got, at, axis, floor, seed=3):
    """Break an object the way its material answers and leave the loose pieces on the floor."""
    import impact_mesh
    rng = random.Random(seed)
    pieces = impact_mesh.break_up(ob, AXES[axis], at, got["result"], rng)
    for n, piece in enumerate(pieces[1:], 1):
        lay_down(piece, floor, 0.07 * n * rng.choice((-1, 1)), rng)
    return pieces


def deform(mesh, name, angle, at, axis, toward, twist=0.0, dent=None, seed=1):
    """Bend (and twist, dent, break) a mesh in its own coordinates. Returns what happened."""
    along, aside = AXES[axis], AXES[toward]
    other = 3 - along - aside
    low = min(v.co[along] for v in mesh.vertices)
    high = max(v.co[along] for v in mesh.vertices)
    length = high - low
    if length < 1e-5:
        raise SystemExit("the object has no length on that axis")
    fine(mesh, length / 48)
    mid_aside = sum(v.co[aside] for v in mesh.vertices) / len(mesh.vertices)
    mid_other = sum(v.co[other] for v in mesh.vertices) / len(mesh.vertices)
    got = bend.answer(name, angle)
    rng = random.Random(seed)
    for v in mesh.vertices:
        t = v.co[along] - low
        a, o = v.co[aside] - mid_aside, v.co[other] - mid_other
        if twist:
            phi = math.radians(twist) * max(0.0, min(1.0, (t / length - at + got["zone"] / 2) / max(1e-6, got["zone"])))
            a, o = a * math.cos(phi) - o * math.sin(phi), a * math.sin(phi) + o * math.cos(phi)
        if dent:
            centre, radius, depth = Vector(dent[:3]), dent[3], dent[4]
            away = (v.co - centre).length
            push = bend.dent_push(away, radius, depth)
            if push:
                inward = Vector((0.0, 0.0, 0.0))
                inward[aside] = -1.0 if centre[aside] > mid_aside else 1.0
                a += inward[aside] * push
        # a broken piece bends part of its limit, then the caller breaks it into closed pieces
        use = got["kept"] if not got["broken"] else got["kept"] * 0.45
        t2, a2 = bend.bend_point(t, a, length, at, use, got["zone"])
        v.co[along], v.co[aside], v.co[other] = low + t2, mid_aside + a2, mid_other + o
    mesh.update()
    return got


def apply(opts):
    bpy.ops.wm.open_mainfile(filepath=opts["blend"])
    ob = bpy.data.objects.get(opts["object"])
    if ob is None or ob.type != "MESH":
        raise SystemExit(f"no mesh object {opts['object']}")
    ob.data = ob.data.copy()
    dent = [float(v) for v in opts["dent"].split(",")] if opts.get("dent") else None
    bpy.context.view_layer.update()
    floor = min((ob.matrix_world @ v.co).z for v in ob.data.vertices)
    got = deform(ob.data, opts["material"], float(opts["angle"]), float(opts["at"]), opts["axis"], opts["toward"],
                 float(opts["twist"]), dent)
    ob["bfs_bent"] = json.dumps({"material": opts["material"], "pushed": float(opts["angle"]), **got})
    ob["bfs_matter"] = opts["material"]
    if got["broken"]:
        got = dict(got, pieces=len(broken_apart(ob, got, float(opts["at"]), opts["axis"], floor)))
    saveguard.safe_save_as(opts["out"])
    return got


def preview(angle, out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    looks = {"steel": ((0.45, 0.48, 0.52), 1.0, 0.25), "iron": ((0.22, 0.21, 0.2), 1.0, 0.45), "aluminium": ((0.7, 0.72, 0.75), 1.0, 0.35),
             "copper": ((0.72, 0.3, 0.15), 1.0, 0.3), "gold": ((0.85, 0.6, 0.18), 1.0, 0.22), "plastic": ((0.8, 0.12, 0.1), 0.0, 0.35),
             "wood": ((0.24, 0.12, 0.05), 0.0, 0.7), "glass": ((0.8, 0.92, 0.95), 0.0, 0.03), "stone": ((0.28, 0.28, 0.27), 0.0, 0.85)}
    answers = {}
    for n, (name, (colour, metal, rough)) in enumerate(looks.items()):
        bpy.ops.mesh.primitive_cube_add(size=1.0)
        ob = bpy.context.active_object
        ob.name = name
        ob.scale = (0.09, 0.09, 1.2)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        shader = next(x for x in mat.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
        shader.inputs["Base Color"].default_value = (*colour, 1.0)
        shader.inputs["Metallic"].default_value = metal
        shader.inputs["Roughness"].default_value = rough
        if name == "glass":
            shader.inputs["Transmission Weight"].default_value = 0.9
        ob.data.materials.append(mat)
        got = deform(ob.data, name, angle, 0.5, "z", "x", seed=n + 3)
        answers[name] = got["result"]
        ob.location = ((n - 4) * 0.55, 0.0, 0.62)
        if got["broken"]:
            bpy.context.view_layer.update()
            broken_apart(ob, got, 0.5, "z", 0.02, seed=n + 3)
        bpy.ops.object.text_add(location=((n - 4) * 0.55 - 0.05, -0.55, 0.13), rotation=(math.pi / 2, 0, 0))
        label = bpy.context.active_object
        label.data.body = f"{name}\n{answers[name]}"
        label.data.size, label.data.align_x = 0.085, "CENTER"
        white = bpy.data.materials.new(f"{name}_text")
        white.use_nodes = True
        s = next(x for x in white.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
        s.inputs["Emission Color"].default_value = (1, 1, 1, 1)
        s.inputs["Emission Strength"].default_value = 1.0
        label.data.materials.append(white)
    for name, at, power in (("key", (-3, -4, 4), 320), ("rim", (3, 2, 3), 260)):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size = power, 2.0
        lamp = bpy.data.objects.new(name, data)
        scene.collection.objects.link(lamp)
        lamp.location = at
        lamp.rotation_euler = (Vector((0, 0, 0.5)) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    data = bpy.data.cameras.new("cam")
    data.type, data.ortho_scale = "ORTHO", 5.6
    cam = bpy.data.objects.new("cam", data)
    scene.collection.objects.link(cam)
    cam.location, cam.rotation_euler = (0.1, -6.0, 1.35), (math.radians(82.5), 0, 0)
    scene.camera = cam
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    tree = world.node_tree                       # a soft studio gradient, so metals have something to mirror
    coords = tree.nodes.new("ShaderNodeTexCoord")
    split_up = tree.nodes.new("ShaderNodeSeparateXYZ")
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.0, 0.75
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (0.05, 0.055, 0.065, 1), (0.75, 0.78, 0.85, 1)
    tree.links.new(coords.outputs["Generated"], split_up.inputs[0])
    tree.links.new(split_up.outputs["Z"], ramp.inputs["Fac"])
    tree.links.new(ramp.outputs["Color"], tree.nodes["Background"].inputs[0])
    bpy.ops.mesh.primitive_plane_add(size=14.0, location=(0, 0, 0.0))
    floor = bpy.context.active_object
    dull = bpy.data.materials.new("floor")
    dull.use_nodes = True
    s = next(x for x in dull.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    s.inputs["Base Color"].default_value = (0.1, 0.11, 0.13, 1)
    s.inputs["Roughness"].default_value = 0.8
    floor.data.materials.append(dull)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1800, 800
    out.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    return answers


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    opts = dict(zip((a.lstrip("-") for a in argv[0::2]), argv[1::2]))
    if opts["mode"] == "preview":
        target = Path(opts["out"]).resolve()
        if (REPO / "renders").resolve() not in target.parents or target.exists():
            raise SystemExit("--out is a new picture under renders")
        found = preview(float(opts["angle"]), target)
    else:
        found = apply(opts)
    print("BFS_BEND_OK", json.dumps(found))
