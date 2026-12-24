"""Cinematic effects on an animation: lightning, sparks, dust and flashes of light, headless.

blender -b --factory-startup --python add_vfx.py -- --blend <file> --effects <vfx.json> --out <projects\\...blend>
        [--report <json>]

The numbers are bfs\\vfx.py. A place given as a bone name (hand.R, head ...) follows that bone frame by frame. Arcs and
particles are self-lit shapes that appear on their frames; each lightning arc and flash also adds a real light, so it
lights the set. The stage's glow halo gives them their bloom (shot "glow_halo": true).
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import apply_clip  # noqa: E402
from bfs import bonemap, models, paths, saveguard, vfx  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "effects": None, "out": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["effects"] or not opts["out"]:
        raise SystemExit("--blend, --effects and --out are required")
    return opts


def emission(name, colour, strength):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.remove(next(n for n in nodes if n.type == "BSDF_PRINCIPLED"))
    out = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*colour, 1.0)
    emit.inputs["Strength"].default_value = strength
    links.new(emit.outputs[0], out.inputs["Surface"])
    return mat


def visible_only(ob, frames, total):
    shown = set(frames)
    last = None
    for f in range(1, total + 1):
        state = f in shown
        if state != last:
            ob.hide_render = ob.hide_viewport = not state
            ob.keyframe_insert("hide_render", frame=f)
            ob.keyframe_insert("hide_viewport", frame=f)
            last = state


def link(ob):
    bpy.context.scene.collection.objects.link(ob)
    return ob


def curve_object(name, strands, mat):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth = 1.0
    data.bevel_resolution = 1
    data.use_fill_caps = True
    for points, thick in strands:
        spline = data.splines.new("POLY")
        spline.points.add(len(points) - 1)
        for i, p in enumerate(points):
            spline.points[i].co = (*p, 1.0)
            end = min(i, len(points) - 1 - i) / max(1, (len(points) - 1) / 4)
            spline.points[i].radius = thick * min(1.0, 0.25 + end)
    data.materials.append(mat)
    return link(bpy.data.objects.new(name, data))


def locator(arm, data):
    """place(value, frame) -> world point; a bone name follows the bone."""
    def place(value, frame):
        if isinstance(value, list):
            return Vector(value)
        if arm is None:
            raise SystemExit(f"{value!r} is a bone name but the file has no rig")
        name = bonemap.own(data, value)
        if name not in arm.pose.bones:
            raise SystemExit(f"the rig has no bone {value!r}")
        bpy.context.scene.frame_set(frame)
        bone = arm.pose.bones[name]
        return arm.matrix_world @ ((bone.head + bone.tail) / 2.0)
    return place


def add_light(name, colour, energies, total, at_per_frame):
    light = bpy.data.lights.new(name, "POINT")
    light.color = colour
    light.shadow_soft_size = 0.25
    ob = link(bpy.data.objects.new(name, light))
    for f in range(1, total + 1):
        light.energy = energies.get(f, 0.0)
        light.keyframe_insert("energy", frame=f)
        if f in at_per_frame:
            ob.location = at_per_frame[f]
            ob.keyframe_insert("location", frame=f)
    return ob


def build(item, n, place, total, fps):
    kind, colour = item["kind"], tuple(item["colour"])
    first, last = vfx.frames_of(item, fps)
    last = min(last, total)
    made = []
    if kind == "lightning":
        mat = emission(f"BFS_vfx_bolt_{n}", colour, 18.0)            # strong enough to bloom, weak enough to stay blue
        core = emission(f"BFS_vfx_core_{n}", (0.75, 0.9, 1.0), 32.0)
        energies, places = {}, {}
        for f in range(first, last + 1):
            start, end = place(item["at"], f), place(item["to"], f)
            strands = vfx.arcs(item, tuple(start), tuple(end), f)
            for part, (mat_used, scale) in enumerate(((mat, 1.0), (core, 0.4))):
                ob = curve_object(f"BFS_vfx_bolt_{n}_{f}_{part}", [(p, t * scale) for p, t in strands], mat_used)
                visible_only(ob, [f], total)
                made.append(ob.name)
            energies[f] = 90.0 * (0.4 + (f * 7919 % 13) / 13.0)
            places[f] = (start + end) / 2.0
        add_light(f"BFS_vfx_boltlight_{n}", colour, energies, total, places)
    elif kind in ("sparks", "dust"):
        origin = place(item["at"], first)
        spark = kind == "sparks"
        mat = emission(f"BFS_vfx_{kind}_{n}", colour, 25.0 if spark else 3.0)
        for p, track in enumerate(vfx.particles(item, tuple(origin), fps)):
            mesh = bpy.data.meshes.new(f"BFS_vfx_{kind}_{n}_{p}")
            r = 0.0035 if spark else 0.018
            long = 0.07 if spark else r
            verts = [(r, 0, 0), (0, r, 0), (-r, 0, 0), (0, -r, 0), (0, 0, long / 2), (0, 0, -long / 2)]
            faces = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (1, 0, 5), (2, 1, 5), (3, 2, 5), (0, 3, 5)]
            mesh.from_pydata(verts, [], faces)
            mesh.materials.append(mat)
            ob = link(bpy.data.objects.new(mesh.name, mesh))
            ob.rotation_mode = "QUATERNION"
            for f, (pos, direction, size) in track.items():
                if f > total:
                    break
                ob.location = pos
                ob.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(Vector(direction))
                ob.scale = (size, size, size)
                for path in ("location", "rotation_quaternion", "scale"):
                    ob.keyframe_insert(path, frame=f)
            visible_only(ob, [f for f in track if f <= total], total)
            made.append(ob.name)
        if spark:
            energies = {f: 60.0 * max(0.0, 1.0 - (f - first) / max(1, last - first)) for f in range(first, last + 1)}
            add_light(f"BFS_vfx_sparklight_{n}", colour, energies, total, {first: origin})
    else:
        energies = {f: vfx.flash_energy(item, f, fps) for f in range(1, total + 1)}
        add_light(f"BFS_vfx_flash_{n}", colour, energies, total, {first: place(item["at"], first)})
        made.append(f"BFS_vfx_flash_{n}")
    return made


def main():
    opts = parse_args()
    data = vfx.validate(json.loads(Path(opts["effects"]).read_text(encoding="utf-8")))
    out = Path(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: effects go on a project copy, never into library\\")
    saveguard.check_write_path(out)
    if opts["report"]:
        saveguard.check_write_path(opts["report"])
    bpy.ops.wm.open_mainfile(filepath=models.resolve(str(opts["blend"])))
    scene = bpy.context.scene
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    bone_map = bonemap.detect(b.name for b in arm.data.bones)[1] if arm else None
    fps = data["fps"]
    total = max([scene.frame_end] + [vfx.frames_of(e, fps)[1] for e in data["effects"]])
    scene.frame_end = total
    place = locator(arm, bone_map)
    made = [{"kind": e["kind"], "objects": len(build(e, n, place, total, fps))} for n, e in enumerate(data["effects"])]
    scene.frame_set(1)
    report = {"schema": "bfs.add-vfx.v1", "effects": made, "frames": total, "saved": str(saveguard.safe_save_as(out))}
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_VFX_OK", json.dumps(report))


if __name__ == "__main__":
    main()
