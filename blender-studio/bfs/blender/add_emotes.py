"""Cartoon and anime feeling marks on a character, headless.

blender -b --factory-startup --python add_emotes.py -- --blend <file> --out <projects\\...blend>
        (--marks sweat:0.5:2,anger:3:1 | --plan <mood plan.json>) [--report <json>]

Each mark is a flat, self-lit shape in front of the head that follows it, pops in, moves and leaves. Their size and
place come from the face map (or the head bone). They face the front: a camera well to the side sees them edge on.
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
from mathutils import Matrix, Vector  # noqa: E402

import apply_clip  # noqa: E402
from bfs import bonemap, emotes, models, paths, saveguard  # noqa: E402

FPS = 24
STAGE_WHITE = 10.0


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "out": None, "marks": None, "plan": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["out"] or bool(opts["marks"]) == bool(opts["plan"]):
        raise SystemExit("--blend, --out and one of --marks or --plan are required")
    return opts


def head_frame(arm):
    """(head bone name, centre, width, height, front y) at rest, in world space."""
    _, data = bonemap.detect(b.name for b in arm.data.bones)
    name = arm.get("bfs_head_bone") or bonemap.own(data, "head")
    if name not in arm.data.bones:
        raise SystemExit("the rig has no head bone")
    if "bfs_face_map" in arm:
        (x0, y0, z0), (x1, y1, z1) = json.loads(arm["bfs_face_map"])["head_box"]
        return name, Vector(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)), x1 - x0, z1 - z0, y0
    bone = arm.data.bones[name]
    size = bone.length
    centre = arm.matrix_world @ ((bone.head_local + bone.tail_local) / 2.0)
    return name, centre, size, size, centre.y - size / 2.0


def eye_anchors(arm, frame_info):
    """{"L"|"R": (x, bottom z)} of the eyes and the chin's z, or None without a face map."""
    if "bfs_face_map" not in arm:
        return None
    face_map = json.loads(arm["bfs_face_map"])
    eyes = face_map.get("eyes")
    if not eyes:
        return None
    (x0, _, z0), (x1, _, z1) = face_map["head_box"]
    out = {side: (x0 + (e["box"][0] + e["box"][2]) / 2 * (x1 - x0), z1 - e["box"][3] * (z1 - z0))
           for side, e in eyes.items()}
    out["chin"] = z0
    return out


def material(colour, alpha):
    name = f"BFS_mark_{colour}_{int(alpha * 100)}"
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    rgb = emotes.COLOURS[colour]
    linear = tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.remove(next(n for n in nodes if n.type == "BSDF_PRINCIPLED"))
    out = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*linear, 1.0)
    emit.inputs["Strength"].default_value = STAGE_WHITE          # the stage shows 10 as white (auto-key exposure)
    if alpha < 1.0:
        mix, clear = nodes.new("ShaderNodeMixShader"), nodes.new("ShaderNodeBsdfTransparent")
        mix.inputs["Fac"].default_value = alpha
        links.new(clear.outputs[0], mix.inputs[1])
        links.new(emit.outputs[0], mix.inputs[2])
        links.new(mix.outputs[0], out.inputs["Surface"])
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
    else:
        links.new(emit.outputs[0], out.inputs["Surface"])
    return mat


def add_mark(arm, frame_info, mark, from_s, for_s, number, meshes, anchors=None):
    bone, centre, width, height, front = frame_info
    made = []
    for part, shape in enumerate(emotes.shapes(mark)):
        name = f"BFS_mark_{mark}_{number}_{part}"
        verts, faces = [], []
        for poly in shape["polys"]:
            start = len(verts)
            verts += [(x * width, 0.0, z * height) for x, z in poly]
            faces.append(tuple(range(start, start + len(poly))))
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        mesh.materials.append(material(shape["colour"], shape["alpha"]))
        ob = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(ob)
        x, z = centre.x + shape["at"][0] * width, centre.z + shape["at"][1] * height
        fall = 1.0
        if anchors and mark in ("blush", "tear"):
            side = "L" if shape["at"][0] > 0 else "R"
            eye_x, eye_low = anchors[side]
            room = max(0.02 * height, eye_low - anchors["chin"])
            if mark == "blush":
                x = eye_x + (0.07 if side == "L" else -0.07) * width
                z = eye_low - min(0.16 * height, 0.5 * room)
            else:
                x, z = eye_x, eye_low - 0.02 * height
                fall = min(1.0, room / (0.42 * height))
        y = front - 0.08 * height - 0.002 * part
        if mark in ("blush", "tear", "gloom"):               # these lie on the face itself
            y = min([front] + [hit for hit in (surface(meshes, x, z),) if hit is not None]) - 0.025 * height - 0.001 * part
        ob.parent = arm
        ob.parent_type = "BONE"
        ob.parent_bone = bone
        bpy.context.view_layer.update()
        ob.matrix_world = Matrix.Translation((x, y, z))
        bpy.context.view_layer.update()
        back = (arm.matrix_world @ arm.data.bones[bone].matrix_local).to_3x3().inverted()
        times = emotes.timing(mark, from_s, for_s, FPS)
        for frame in range(times["first"], times["last"] + 1):
            dx, dz, scale = emotes.motion(shape["motion"], (frame - times["first"]) / FPS, shape["delay_s"])
            if frame <= times["peak"]:
                scale *= 1.2 * (frame - times["first"]) / max(1, times["peak"] - times["first"])
            elif frame < times["settle"]:
                scale *= 1.2 - 0.2 * (frame - times["peak"]) / (times["settle"] - times["peak"])
            elif frame > times["fade"]:
                scale *= max(0.0, (times["last"] - frame) / max(1, times["last"] - times["fade"]))
            ob.delta_location = back @ Vector((dx * width, 0.0, dz * height * fall))
            ob.delta_scale = (scale, scale, scale)
            ob.keyframe_insert("delta_location", frame=frame)
            ob.keyframe_insert("delta_scale", frame=frame)
        for frame, shown in ((1, times["first"] <= 1), (times["first"], True), (times["last"] + 1, False)):
            ob.hide_render = ob.hide_viewport = not shown
            ob.keyframe_insert("hide_render", frame=frame)
            ob.keyframe_insert("hide_viewport", frame=frame)
        made.append(name)
    return made


def surface(meshes, x, z):
    best = None
    for ob in meshes:
        inv = ob.matrix_world.inverted()
        hit, location, _, _ = ob.ray_cast(inv @ Vector((x, -5.0, z)), (inv.to_3x3() @ Vector((0, 1, 0))).normalized())
        if hit:
            y = (ob.matrix_world @ location).y
            best = y if best is None else min(best, y)
    return best


def main():
    opts = parse_args()
    out = Path(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: marks go on a project copy, never into library\\")
    saveguard.check_write_path(out)
    if opts["report"]:
        saveguard.check_write_path(opts["report"])
    if opts["marks"]:
        marks = [emotes.parse_add(t.strip()) for t in opts["marks"].split(",") if t.strip()]
    else:
        marks = emotes.from_plan(json.loads(Path(opts["plan"]).read_text(encoding="utf-8")))
    if not marks:
        raise SystemExit("nothing to add: no mood in the plan has a mark")
    bpy.ops.wm.open_mainfile(filepath=models.resolve(str(opts["blend"]), "acting"))
    arm, _ = apply_clip.find_rig()
    arm.data.pose_position = "REST"
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()
    info = head_frame(arm)
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == arm
              and not o.name.startswith("BFS_")]
    anchors = eye_anchors(arm, info)
    added = []
    for number, (mark, from_s, for_s) in enumerate(marks, 1):
        added.append({"mark": mark, "from_s": from_s, "for_s": for_s,
                      "objects": add_mark(arm, info, mark, from_s, for_s, number, meshes, anchors)})
    arm.data.pose_position = "POSE"
    scene = bpy.context.scene
    scene.frame_end = max([scene.frame_end] + [1 + int(round((m[1] + m[2]) * FPS)) for m in marks])
    report = {"schema": "bfs.emotes.v1", "blend": str(opts["blend"]), "marks": added,
              "saved": str(saveguard.safe_save_as(out))}
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_EMOTES_OK", json.dumps({"saved": report["saved"], "marks": [m["mark"] for m in added]}))


if __name__ == "__main__":
    main()
