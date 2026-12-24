"""Facts of a built take scene for bfs.reality. Called by `python -m bfs.reality` (never run by hand).

    blender -b --python reality_facts.py -- --scene <built scene.blend> --report <json> --cuts 1,2

Read only. Per frame it measures the hero (centre of mass as the area-weighted centre of the body mesh, contact
points near the floor, and the places of hips, head, hands, feet and the held thing), and once it measures every set
piece (bounding box, height, width, the floor gap, and every pair of pieces that lie within 0.5 m with their gap).
Judging is in bfs\\reality.py.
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
from mathutils.bvhtree import BVHTree  # noqa: E402

TOUCH_M = 0.015
NEAR_M = 0.5
CONTACT_M = 0.03
MAX_SAMPLE = 200
WALL_PREFIXES = ("SET_wall", "SET_skirting", "SET_lowerwall", "SET_sidewall")


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"scene": None, "report": None, "cuts": ""}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["scene"] or not opts["report"]:
        raise SystemExit("--scene and --report are needed")
    return opts


def world_mesh(ob, deps):
    """(world verts, triangles as vertex index triples, world triangle areas and centres) of an evaluated mesh."""
    ev = ob.evaluated_get(deps)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    verts = [ev.matrix_world @ v.co for v in me.vertices]
    tris = [tuple(t.vertices) for t in me.loop_triangles]
    ev.to_mesh_clear()
    return verts, tris


def area_centroid(verts, tris):
    total, acc = 0.0, Vector((0.0, 0.0, 0.0))
    for a, b, c in tris:
        pa, pb, pc = verts[a], verts[b], verts[c]
        area = (pb - pa).cross(pc - pa).length * 0.5
        total += area
        acc += (pa + pb + pc) / 3.0 * area
    return acc / total if total > 0 else None


def bone_point(arm, name, which):
    pb = arm.pose.bones.get(name)
    if pb is None:
        return None
    local = pb.head if which == "head" else pb.tail
    return arm.matrix_world @ local


def hero_of(scene):
    arm = next((o for o in scene.objects if o.type == "ARMATURE" and not o.name.startswith("SET_")), None)
    body = []
    if arm is not None:
        body = [o for o in scene.objects if o.type == "MESH" and not o.name.startswith("SET_") and not o.hide_render
                and o.get("bfs_part") in (None, "bridges")
                and any(m.type == "ARMATURE" and m.object == arm for m in o.modifiers)]
    return arm, body


def floor_height(scene):
    zs = [max((o.matrix_world @ v.co).z for v in o.data.vertices) for o in scene.objects
          if o.type == "MESH" and o.name.startswith("SET_floor") and o.data.vertices]
    return max(zs) if zs else 0.0


def held_of(scene):
    held = next((o for o in scene.objects if o.type == "MESH" and "bfs_grip" in o and not o.hide_render), None)
    if held is None:
        held = next((o for o in scene.objects if o.type == "MESH" and o.name.startswith("OBJ_") and not o.hide_render),
                    None)
    return held


def measure_frames(scene, arm, body, floor, fps):
    frames, tracks = [], {k: [] for k in ("hips", "head", "hand.L", "hand.R", "foot.L", "foot.R")}
    held = held_of(scene)
    held_track = []
    prev_hips = None
    for f in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        deps = bpy.context.evaluated_depsgraph_get()
        com, tris_all, verts_all = None, [], []
        for ob in body:
            verts, tris = world_mesh(ob, deps)
            base = len(verts_all)
            verts_all += verts
            tris_all += [(a + base, b + base, c + base) for a, b, c in tris]
        com = area_centroid(verts_all, tris_all) if tris_all else None
        points = {"hips": bone_point(arm, "hips", "head") if arm else None,
                  "head": bone_point(arm, "head", "head") if arm else None,
                  "hand.L": bone_point(arm, "hand.L", "head") if arm else None,
                  "hand.R": bone_point(arm, "hand.R", "head") if arm else None,
                  "foot.L": bone_point(arm, "foot.L", "head") if arm else None,
                  "foot.R": bone_point(arm, "foot.R", "head") if arm else None}
        for key, p in points.items():
            tracks[key].append({"frame": f, "p": list(p) if p is not None else None})
        contact_pts = []
        for name in ("foot.L", "foot.R", "shin.L", "shin.R", "hand.L", "hand.R"):
            for which in ("head", "tail") if name.startswith("foot") else ("head",):
                p = bone_point(arm, name, which) if arm else None
                if p is not None and p.z - floor <= CONTACT_M:
                    contact_pts.append([round(p.x, 4), round(p.y, 4)])
        hips = points["hips"]
        speed = None
        if prev_hips is not None and hips is not None:
            speed = (Vector((hips.x, hips.y, 0)) - Vector((prev_hips.x, prev_hips.y, 0))).length * fps
        prev_hips = hips
        frames.append({"frame": f, "com": list(com) if com is not None else None,
                       "contacts": contact_pts, "speed": speed,
                       "hips_z": round(hips.z, 4) if hips is not None else None})
        if held is not None:
            ws = [held.matrix_world @ v.co for v in held.data.vertices]
            if ws:
                centre = (Vector([min(p[i] for p in ws) for i in range(3)]) + Vector([max(p[i] for p in ws) for i in range(3)])) / 2
                held_track.append({"frame": f, "p": list(centre)})
    return frames, tracks, held.name if held is not None else None, held_track


def set_pieces(scene, floor):
    deps = bpy.context.evaluated_depsgraph_get()
    pieces = []
    for ob in scene.objects:
        if ob.type != "MESH" or ob.hide_render or not ob.name.startswith("SET_") or not ob.data.vertices:
            continue
        verts, tris = world_mesh(ob, deps)
        if not verts:
            continue
        lo = Vector((min(v.x for v in verts), min(v.y for v in verts), min(v.z for v in verts)))
        hi = Vector((max(v.x for v in verts), max(v.y for v in verts), max(v.z for v in verts)))
        horiz = max(hi.x - lo.x, hi.y - lo.y)
        pieces.append({"name": ob.name, "lo": lo, "hi": hi, "verts": verts, "tris": tris, "tree": None,
                       "height": hi.z - lo.z, "width": horiz, "length": horiz,
                       "floor_gap": lo.z - floor})
    for p in pieces:
        if len(p["tris"]) > 0:
            p["tree"] = BVHTree.FromPolygons(p["verts"], p["tris"])
    touches, nearest = [], {p["name"]: p["floor_gap"] for p in pieces}
    for i, a in enumerate(pieces):
        for b in pieces[i + 1:]:
            if any(b["lo"][k] - a["hi"][k] > NEAR_M or a["lo"][k] - b["hi"][k] > NEAR_M for k in range(3)):
                continue
            gap = pair_gap(a, b)
            if gap is None:
                continue
            nearest[a["name"]] = min(nearest[a["name"]], gap)
            nearest[b["name"]] = min(nearest[b["name"]], gap)
            if gap <= TOUCH_M:
                touches.append([a["name"], b["name"], round(gap, 4)])
    out = [{"name": p["name"], "min_z": round(p["lo"].z, 4), "floor_gap": round(p["floor_gap"], 4),
            "gap": round(min(nearest[p["name"]], p["floor_gap"]), 4)} for p in pieces]
    objects = [{"name": p["name"], "height": round(p["height"], 4), "width": round(p["width"], 4),
                "length": round(p["length"], 4)} for p in pieces]
    walls = [p["name"] for p in pieces if p["name"].startswith(WALL_PREFIXES)]
    return out, touches, objects, walls


def pair_gap(a, b):
    """The smallest distance between two pieces, from sampled vertices of each to the other's surface."""
    if a["tree"] is None or b["tree"] is None:
        return None
    best = None
    for src, dst in ((a, b), (b, a)):
        step = max(1, len(src["verts"]) // MAX_SAMPLE)
        for v in src["verts"][::step]:
            hit = dst["tree"].find_nearest(v)
            if hit[0] is not None and (best is None or hit[3] < best):
                best = hit[3]
    return best


def main():
    opts = parse_args()
    bpy.ops.wm.open_mainfile(filepath=opts["scene"])
    scene = bpy.context.scene
    fps = scene.render.fps / (scene.render.fps_base or 1.0)
    floor = floor_height(scene)
    arm, body = hero_of(scene)
    frames, tracks, held_name, held_track = measure_frames(scene, arm, body, floor, fps)
    height = None
    if body:
        scene.frame_set(scene.frame_start)
        bpy.context.view_layer.update()
        deps = bpy.context.evaluated_depsgraph_get()
        zs = []
        for ob in body:
            zs += [v.z for v in world_mesh(ob, deps)[0]]
        height = round(max(zs) - min(zs), 4) if zs else None
    pieces, touches, objects, walls = set_pieces(scene, floor)
    out = {"floor_z": round(floor, 4), "frames_measured": len(frames), "cuts_given": opts["cuts"],
           "hero": {"name": arm.name if arm else None, "height_m": height,
                    "frames": frames, "tracks": tracks},
           "held": {"name": held_name, "track": held_track},
           "set": {"pieces": pieces, "touches": touches, "objects": objects, "wall_names": walls}}
    Path(opts["report"]).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("REALITY_FACTS_OK", len(frames), len(pieces))


if __name__ == "__main__":
    main()
