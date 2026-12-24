"""Rig your own model with our standard skeleton, headless. The source file is only read.

blender -b --factory-startup --python rig_model.py -- --model <file.blend|.glb|.gltf|.fbx|.obj>
        --out <projects\\...\\rigged.blend> [--mode auto|parts|mesh] [--facing -y|+y|+x|-x] [--height <m>]
        [--id <CHR-900>] [--report <json>]

After this every studio tool takes it: apply_clip, animate, moods (face scan and face parts first for a face), hair,
looks and the stage. --facing is the way the model looks now (it is turned to -y). --height rescales it. How the
joints are placed is in bfs\\autorig.py; look at the result and check it moves right before using it much.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import charlib as cl  # noqa: E402
from bfs import autorig, paths, saveguard  # noqa: E402

TURN = {"-y": 0.0, "+x": -90.0, "+y": 180.0, "-x": 90.0}
IMPORTERS = {".glb": ("import_scene", "gltf"), ".gltf": ("import_scene", "gltf"), ".fbx": ("import_scene", "fbx"),
             ".obj": ("wm", "obj_import")}


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"model": None, "out": None, "mode": "auto", "facing": "-y", "height": None, "id": "CHR-900", "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["model"] or not opts["out"]:
        raise SystemExit("--model and --out are required")
    if opts["mode"] not in ("auto", "parts", "mesh") or opts["facing"] not in TURN:
        raise SystemExit("--mode is auto, parts or mesh; --facing is -y, +y, +x or -x")
    return opts


def load_model(path):
    path = Path(path)
    if not path.is_file():
        raise SystemExit(f"no model file {path}")
    if path.suffix.lower() == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    elif path.suffix.lower() in IMPORTERS:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        module, op = IMPORTERS[path.suffix.lower()]
        getattr(getattr(bpy.ops, module), op)(filepath=str(path))
    else:
        raise SystemExit("models are .blend, .glb, .gltf, .fbx or .obj")


def flatten(opts):
    """Every mesh free of parents and old rigs, its place baked into its points, turned to face -y and stood on z=0."""
    if any(o.type == "ARMATURE" for o in bpy.data.objects):
        raise SystemExit("this model has a rig already: use it with a bone map, or remove the armature in Blender first")
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and len(o.data.polygons)]
    if not meshes:
        raise SystemExit("no mesh in the file")
    worlds = {o: o.matrix_world.copy() for o in meshes}
    for ob in meshes:
        ob.data = ob.data.copy()
        ob.parent = None
        ob.animation_data_clear()
        for modifier in list(ob.modifiers):
            if modifier.type == "ARMATURE":
                ob.modifiers.remove(modifier)
        ob.vertex_groups.clear()
    turn = Matrix.Rotation(math.radians(TURN[opts["facing"]]), 4, "Z")
    for ob in meshes:
        m = turn @ worlds[ob]
        ob.data.transform(m)
        if m.determinant() < 0:
            ob.data.flip_normals()
        ob.matrix_world = Matrix.Identity(4)
    for ob in [o for o in bpy.context.scene.objects if o not in meshes]:
        bpy.data.objects.remove(ob, do_unlink=True)
    co = [v.co for o in meshes for v in o.data.vertices]
    low, high = min(c.z for c in co), max(c.z for c in co)
    k = float(opts["height"]) / (high - low) if opts["height"] else 1.0
    mid_x = (min(c.x for c in co) + max(c.x for c in co)) / 2.0
    mid_y = (min(c.y for c in co) + max(c.y for c in co)) / 2.0
    place = Matrix.Scale(k, 4) @ Matrix.Translation((-mid_x, -mid_y, -low))
    for ob in meshes:
        ob.data.transform(place)
    return meshes, k


def bounds_of(objs):
    co = [v.co for o in objs for v in o.data.vertices]
    return (tuple(min(c[i] for c in co) for i in range(3)), tuple(max(c[i] for c in co) for i in range(3)))


def cut(obj, heights):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    for z in heights:
        bmesh.ops.bisect_plane(bm, geom=list(bm.verts) + list(bm.edges) + list(bm.faces),
                               plane_co=Vector((0, 0, z)), plane_no=Vector((0, 0, 1)))
    bm.to_mesh(obj.data)
    bm.free()


def bind(obj, arm, weights):
    """weights: [(bone, from z, to z)] bands, top band first; a point on a cut goes to the upper bone."""
    groups = {}
    for v in obj.data.vertices:
        bone = next((b for b, low, high in weights if v.co.z >= low - 1e-5), weights[-1][0])
        groups.setdefault(bone, []).append(v.index)
    for bone, indices in groups.items():
        obj.vertex_groups.new(name=bone).add(indices, 1.0, "REPLACE")
    obj.parent = arm
    obj.modifiers.new("Armature", "ARMATURE").object = arm


def rig_parts(meshes, roles, make_arm):
    by_role = {}
    for ob in meshes:
        by_role.setdefault(roles[ob.name] or "torso", []).append(ob)
    bounds = {role: bounds_of(objs) for role, objs in by_role.items()}
    bones = autorig.joints_from_parts(bounds)
    arm = make_arm(bones)
    top = lambda n: bones[n][0][2]
    for role, objs in by_role.items():
        side = role.split(".")[-1]
        if role == "head":
            plan = [("head", -1e9, 1e9)]
        elif role == "torso":
            plan = [("chest", top("chest"), 0), ("spine", top("spine"), 0), ("hips", -1e9, 0)]
        elif role.startswith("arm"):
            plan = [(f"upper_arm.{side}", top(f"forearm.{side}"), 0), (f"forearm.{side}", top(f"hand.{side}"), 0),
                    (f"hand.{side}", -1e9, 0)]
        else:
            plan = [(f"thigh.{side}", top(f"shin.{side}"), 0), (f"shin.{side}", top(f"foot.{side}"), 0),
                    (f"foot.{side}", -1e9, 0)]
        for ob in objs:
            if len(plan) > 1:
                cut(ob, [low for _, low, _ in plan[:-1]])
                bend_at(ob, arm, plan)
            else:
                bind(ob, arm, plan)
    return arm, {r: [o.name for o in objs] for r, objs in by_role.items()}


def bend_at(obj, arm, plan):
    """Bind by face: each face goes to the band its middle is in, split along the cuts, so blocks bend like joints."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    lows = [low for _, low, _ in plan[:-1]]
    split = [e for e in bm.edges if any(abs(e.verts[0].co.z - z) < 1e-5 and abs(e.verts[1].co.z - z) < 1e-5 for z in lows)]
    bmesh.ops.split_edges(bm, edges=split)
    bm.verts.ensure_lookup_table()
    bm.verts.index_update()
    owner = {}
    for face in bm.faces:
        z = face.calc_center_median().z
        bone = next((b for b, low, _ in plan if z >= low - 1e-5), plan[-1][0])
        for v in face.verts:
            owner[v.index] = bone
    bm.to_mesh(obj.data)
    bm.free()
    groups = {}
    for index, bone in owner.items():
        groups.setdefault(bone, []).append(index)
    for bone, indices in groups.items():
        obj.vertex_groups.new(name=bone).add(indices, 1.0, "REPLACE")
    obj.parent = arm
    obj.modifiers.new("Armature", "ARMATURE").object = arm


def rig_mesh(meshes, make_arm):
    if len(meshes) > 1:
        bpy.ops.object.select_all(action="DESELECT")
        for ob in meshes:
            ob.select_set(True)
        main = max(meshes, key=lambda o: len(o.data.vertices))
        bpy.context.view_layer.objects.active = main
        bpy.ops.object.join()
        meshes = [main]
    body = meshes[0]
    (x0, y0, z0), (x1, y1, z1) = bounds_of(meshes)
    height = z1 - z0
    tips = {}
    for side, sign in (("L", 1.0), ("R", -1.0)):
        reach = [v.co for v in body.data.vertices if z0 + 0.35 * height <= v.co.z <= z0 + 0.95 * height]
        far = max(reach, key=lambda c: sign * c.x - 0.3 * c.z)
        tips[side] = tuple(far)
    arm = make_arm(autorig.joints_from_shape(z0, z1, tips))
    bpy.ops.object.select_all(action="DESELECT")
    body.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    names = [b.name for b in arm.data.bones if b.name not in ("root", "jaw")]
    for name in names:
        if name not in body.vertex_groups:
            body.vertex_groups.new(name=name)
    loose = [v for v in body.data.vertices if sum(g.weight for g in v.groups) < 1e-4]
    for v in loose:
        def far(n):
            b = arm.data.bones[n]
            a, d = b.head_local, b.tail_local - b.head_local
            t = max(0.0, min(1.0, (v.co - a).dot(d) / max(d.length_squared, 1e-9)))
            return (v.co - (a + d * t)).length
        body.vertex_groups[min(names, key=far)].add([v.index], 1.0, "REPLACE")
    return arm, {"mesh": [body.name], "vertices_without_automatic_weights": len(loose)}


def main():
    opts = parse_args()
    out = Path(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: rig into projects\\ first; promote it with python -m bfs.models promote")
    saveguard.check_write_path(out)
    if opts["report"]:
        saveguard.check_write_path(opts["report"])
    load_model(opts["model"])
    meshes, scale = flatten(opts)
    roles = {o.name: autorig.part_role(o.name) for o in meshes}
    named = {r for r in roles.values() if r}
    mode = opts["mode"]
    if mode == "auto":
        mode = "parts" if {"head", "torso"} <= named and len(named) >= 4 else "mesh"

    def make_arm(bones):
        arm = cl.make_armature(opts["id"], bones, 0.0, bpy.context.scene.collection, cl.BONE_ORDER, cl.PARENT)
        return arm

    arm, bound = (rig_parts(meshes, roles, make_arm) if mode == "parts" else rig_mesh(meshes, make_arm))
    arm["bfs_character"] = opts["id"]
    arm["bfs_kind"] = "own-model"
    arm["bfs_slug"] = "own-model"
    arm["bfs_licence"] = "the owner's model; our skeleton added"
    upper = arm.data.bones["upper_arm.L"]
    d = upper.tail_local - upper.head_local
    rest = math.degrees(math.atan2(abs(d.x), -d.z))
    if abs(rest - cl.A_POSE_DEG) > 8.0:
        arm["bfs_arm_rest_deg"] = round(rest, 2)       # clips are written for an A-pose: they are turned to this rest
    report = {"schema": "bfs.rig-model.v1", "model": str(opts["model"]), "mode": mode, "scale": round(scale, 6),
              "facing_was": opts["facing"], "arm_rest_deg": round(rest, 2), "bound": bound,
              "unrecognised_parts": sorted(n for n, r in roles.items() if r is None) if mode == "parts" else [],
              "note": "joints are fitted from names and shape: check a walk and a wave before relying on it"}
    report["saved"] = str(saveguard.safe_save_as(out))
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_RIG_MODEL_OK", json.dumps({"mode": mode, "saved": report["saved"], "unrecognised": report["unrecognised_parts"]}))


if __name__ == "__main__":
    main()
