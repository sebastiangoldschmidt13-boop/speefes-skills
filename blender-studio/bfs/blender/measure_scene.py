"""Measure a built scene: -- --mode parts|hits|boxes --frame N --out <json> [--points "u,v;u,v"] [--prefix SET_fig_] <blend>

parts  world box of each body part (dominant vertex group) of every skinned or shape-keyed mesh
hits   what the scene camera sees at screen points (u, v from 0 at the left/top to 1), with the surface normal
boxes  world box of every mesh whose name starts with --prefix
"""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def opts():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = {"mode": "parts", "frame": "1", "out": "", "points": "", "prefix": "", "blend": ""}
    i = 0
    while i < len(argv):
        if argv[i].startswith("--") and argv[i][2:] in out:
            out[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            out["blend"] = argv[i]
            i += 1
    return out


def box_of(points):
    lo = [min(p[i] for p in points) for i in range(3)]
    hi = [max(p[i] for p in points) for i in range(3)]
    return [round(v, 4) for v in lo], [round(v, 4) for v in hi]


def parts(scene, dg):
    out = {}
    for ob in scene.collection.all_objects:
        if ob.type != "MESH" or not ob.vertex_groups:
            continue
        ev = ob.evaluated_get(dg)
        mesh = ev.to_mesh()
        names = {g.index: g.name for g in ob.vertex_groups}
        found = {}
        for v in ob.data.vertices:
            if not v.groups or v.index >= len(mesh.vertices):
                continue
            best = max(v.groups, key=lambda g: g.weight)
            found.setdefault(names[best.group], []).append(ev.matrix_world @ mesh.vertices[v.index].co)
        ev.to_mesh_clear()
        if found:
            out[ob.name] = {part: box_of(pts) for part, pts in sorted(found.items())}
    return out


def boxes(scene, dg, prefix):
    out = {}
    for ob in scene.collection.all_objects:
        if ob.type == "MESH" and ob.name.startswith(prefix):
            ev = ob.evaluated_get(dg)
            mesh = ev.to_mesh()
            pts = [ev.matrix_world @ v.co for v in mesh.vertices]
            ev.to_mesh_clear()
            if pts:
                out[ob.name] = box_of(pts)
    return out


def hits(scene, dg, text):
    camera = scene.camera
    if camera is None:
        raise SystemExit("the scene has no camera")
    top_right, bottom_right, bottom_left, top_left = [camera.matrix_world @ c for c in camera.data.view_frame(scene=scene)]
    origin = camera.matrix_world.translation
    out = []
    for item in text.split(";"):
        u, v = (float(x) for x in item.split(","))
        through = top_left.lerp(top_right, u).lerp(bottom_left.lerp(bottom_right, u), v)
        hit, at, normal, _, ob, _ = scene.ray_cast(dg, origin, (through - origin).normalized())
        out.append({"point": [u, v], "object": ob.name if hit else None,
                    "at": [round(c, 4) for c in at], "normal": [round(c, 4) for c in normal]})
    return out


def main():
    o = opts()
    bpy.ops.wm.open_mainfile(filepath=o["blend"])
    scene = bpy.context.scene
    scene.frame_set(int(o["frame"]))
    dg = bpy.context.evaluated_depsgraph_get()
    if o["mode"] == "parts":
        data = parts(scene, dg)
    elif o["mode"] == "boxes":
        data = boxes(scene, dg, o["prefix"])
    elif o["mode"] == "hits":
        data = hits(scene, dg, o["points"])
    else:
        raise SystemExit(f"mode is parts, hits or boxes, not {o['mode']}")
    Path(o["out"]).write_text(json.dumps({"mode": o["mode"], "frame": int(o["frame"]), "data": data}, indent=1), encoding="utf-8")
    print("BFS_MEASURE_OK", o["out"])


main()
