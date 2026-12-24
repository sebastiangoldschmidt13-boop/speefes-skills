"""Blender side of bfs.hold. Modes:
  ready  lay a prop with its grip at the origin and +Z toward its tip, record bfs_grip / bfs_tip, save a new file
  hand   per frame of a built take: the hero's palm (world) and the hand's grip axis
  check  per frame: grip to palm, held thing to hand surface, and how deep the thing sits in the head or body
Read only except the new files it is told to write.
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
from mathutils.bvhtree import BVHTree  # noqa: E402

import scene_check as sc  # noqa: E402
from bfs import saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {k: None for k in ("mode", "blend", "scene", "grip", "up", "tip", "out", "hand", "report")}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    return opts


def vec(text):
    return Vector([float(v) for v in text.split(",")])


def ready(opts):
    saveguard.check_write_path(Path(opts["out"]))
    bpy.ops.wm.open_mainfile(filepath=opts["blend"])
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and not o.hide_render]
    if not meshes:
        raise SystemExit("no mesh in the prop")
    bpy.ops.object.select_all(action="DESELECT")
    for ob in meshes:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.data.transform(ob.matrix_world)
    ob.matrix_world = Matrix.Identity(4)
    grip, up = vec(opts["grip"]), vec(opts["up"]).normalized()
    lay = up.rotation_difference(Vector((0.0, 0.0, 1.0))).to_matrix().to_4x4() @ Matrix.Translation(-grip)
    ob.data.transform(lay)
    top = float(opts["tip"]) if opts["tip"] else max(v.co.z for v in ob.data.vertices)
    ob["bfs_grip"] = [0.0, 0.0, 0.0]
    ob["bfs_tip"] = [0.0, 0.0, top]
    ob["bfs_blade_base"] = [0.0, 0.0, min(0.18, top * 0.5)]
    saveguard.safe_save_as(opts["out"])
    return {"saved": opts["out"], "tip_m": round(top, 4)}


def hero_parts():
    arm = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE" and not o.name.startswith("SET_"))
    names = {o.name for o in bpy.context.scene.objects if o.type == "MESH" and o.get("bfs_part") != "bridges"
             and (o.parent == arm or any(m.type == "ARMATURE" and m.object == arm for m in o.modifiers))}
    return arm, names


def palm_of(arm, side):
    """(palm point, grip axis) in the world: the rig's own fist if it records one, else the middle of the hand."""
    hand = arm.pose.bones[f"hand.{side}"]
    point, axis = arm.get(f"bfs_grip_point_{side}"), arm.get(f"bfs_grip_axis_{side}")
    frame = arm.matrix_world @ hand.matrix
    if point is not None and axis is not None:
        return frame @ Vector(point), (frame.to_3x3() @ Vector(axis)).normalized()
    return arm.matrix_world @ ((hand.head + hand.tail) / 2), (frame.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()


def hand_places(opts):
    bpy.ops.wm.open_mainfile(filepath=opts["scene"])
    scene = bpy.context.scene
    arm, _ = hero_parts()
    rows = []
    for f in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(f)
        palm, axis = palm_of(arm, opts["hand"])
        rows.append({"frame": f, "palm": list(palm), "axis": list(axis)})
    return {"frames": rows}


def check(opts):
    bpy.ops.wm.open_mainfile(filepath=opts["scene"])
    scene = bpy.context.scene
    arm, names = hero_parts()
    held = next((o for o in scene.objects if o.type == "MESH" and "bfs_grip" in o), None)
    if held is None:
        raise SystemExit("the scene has no held thing (an object with bfs_grip)")
    rows = []
    for f in range(scene.frame_start, scene.frame_end + 1, 3):
        scene.frame_set(f)
        deps = bpy.context.evaluated_depsgraph_get()
        palm, _ = palm_of(arm, opts["hand"])
        grip = held.matrix_world @ Vector(held["bfs_grip"])
        shaped = held.evaluated_get(deps)
        mesh = shaped.to_mesh()
        mesh.calc_loop_triangles()
        verts = [shaped.matrix_world @ v.co for v in mesh.vertices]
        points = verts + [(verts[t.vertices[0]] + verts[t.vertices[1]] + verts[t.vertices[2]]) / 3 for t in mesh.loop_triangles]
        tree = BVHTree.FromPolygons(verts, [list(t.vertices) for t in mesh.loop_triangles])
        shaped.to_mesh_clear()
        pieces = sc.solids({}, only=names)
        hand = [s for s in pieces if s["bone"] == f"hand.{opts['hand']}"]
        near = [tree.find_nearest(v)[3] for s in hand for v in s["verts"]]
        near += [s["tree"].find_nearest(p)[3] for s in hand for p in points[:600]]
        near += [0.0 for s in hand if s["closed"] and any(sc.inside(p, s) for p in points[:600:3])]   # passes through it
        inside = {}
        for s in pieces:
            if not s["closed"] or s["bone"].split(".")[0] in ("hand", "forearm"):
                continue
            depth = sc.depth_of(points[:600], s)
            if depth > inside.get(s["bone"], 0.005):
                inside[s["bone"]] = round(depth, 4)
        rows.append({"frame": f, "palm_m": round((grip - palm).length, 4),
                     "touch_m": round(min(near), 4) if near else None, "inside": inside})
    return {"frames": rows}


def main():
    opts = parse_args()
    saveguard.check_write_path(Path(opts["report"]))
    result = {"ready": ready, "hand": hand_places, "check": check}[opts["mode"]](opts)
    saveguard.prepare_write(opts["report"]).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("BFS_HOLD_OK", opts["mode"])


if __name__ == "__main__":
    main()
