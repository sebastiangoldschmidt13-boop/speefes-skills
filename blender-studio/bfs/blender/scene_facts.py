"""Collect the facts a quality check needs from any .blend, headless and read only (the file is never saved).

blender -b --factory-startup --python scene_facts.py -- --blend <file> --report <json> [--body <mesh>] [--samples 5]

Facts: objects and their scales, the armature, the body mesh, the height and floor at sampled frames, how much of each
other mesh sits inside the body (a part buried like that will not show), image textures that are missing, and whether
the animation moves anything. "Inside the body" is a heuristic: a point counts as inside when at least four of six rays
along the axes leave through a surface (their hit faces point away from the point).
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

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

from bfs import saveguard  # noqa: E402

AXES6 = [Vector((1, 0, 0)), Vector((-1, 0, 0)), Vector((0, 1, 0)), Vector((0, -1, 0)), Vector((0, 0, 1)),
         Vector((0, 0, -1))]
EXITS_NEEDED = 4
MAX_POINTS = 600


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "report": None, "body": None, "samples": 5}
    names = {"--blend": "blend", "--report": "report", "--body": "body", "--samples": "samples"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in names or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {a}")
        opts[names[a]] = int(argv[i + 1]) if a == "--samples" else argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["report"]:
        raise SystemExit("--blend and --report are required")
    return opts


def world_mesh(ob, dg):
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    pts = [ev.matrix_world @ v.co for v in me.vertices]
    polys = [list(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    return pts, polys


def inside(tree, p):
    exits = 0
    for d in AXES6:
        hit, normal, _, _ = tree.ray_cast(p, d)
        if hit is not None and normal.dot(d) > 0:
            exits += 1
    return exits >= EXITS_NEEDED


def sample_frames(start, end, n):
    if end <= start or n <= 1:
        return [start]
    return sorted({int(round(start + (end - start) * i / (n - 1))) for i in range(n)})


def textures():
    out = []
    for mat in bpy.data.materials:
        if mat.node_tree is None or mat.users == 0:
            continue
        for node in mat.node_tree.nodes:
            if node.type != "TEX_IMAGE":
                continue
            img = node.image
            if img is None:
                out.append({"material": mat.name, "image": None, "ok": False, "why": "image node with no image"})
                continue
            has_data = img.size[0] > 0 and img.size[1] > 0
            if not has_data:
                try:
                    img.reload()
                    has_data = img.size[0] > 0
                except RuntimeError:
                    has_data = False
            path = bpy.path.abspath(img.filepath) if img.filepath else ""
            ok = has_data or img.packed_file is not None
            out.append({"material": mat.name, "image": img.name, "ok": bool(ok),
                        "packed": img.packed_file is not None, "file_exists": bool(path) and Path(path).is_file(),
                        "why": None if ok else "no pixels and not packed"})
    return out


def main():
    opts = parse_args()
    report_path = saveguard.check_write_path(Path(opts["report"]))
    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    scene = bpy.context.scene
    meshes = [o for o in scene.objects if o.type == "MESH"]
    arms = [o for o in scene.objects if o.type == "ARMATURE"]
    arm = next((o for o in arms if o.get("bfs_character")), arms[0] if arms else None)
    body = bpy.data.objects.get(opts["body"]) if opts["body"] else None
    if body is None and meshes:
        # BFS_ objects are added parts (eyes, hair, brows): round eyes can have more corners than a blocky body
        owned = [o for o in meshes if arm is not None and o.parent == arm and o.parent_type != "BONE"
                 and not o.name.startswith("BFS_")]
        body = max(owned or meshes, key=lambda o: len(o.data.vertices))
    frames = sample_frames(scene.frame_start, scene.frame_end, opts["samples"])

    per_frame, hidden = [], {}
    bone_first, moved = None, 0.0
    for f in frames:
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        low, high = math.inf, -math.inf
        cache = {}
        for o in meshes:
            pts, polys = world_mesh(o, dg)
            cache[o.name] = (pts, polys)
            if pts:
                low = min(low, min(p.z for p in pts))
                high = max(high, max(p.z for p in pts))
        row = {"frame": f, "min_z_m": None if low is math.inf else round(low, 5),
               "max_z_m": None if high == -math.inf else round(high, 5)}
        if body is not None and body.name in cache:
            bpts, bpolys = cache[body.name]
            row["body_min_z_m"] = round(min(p.z for p in bpts), 5)
            row["body_height_m"] = round(max(p.z for p in bpts) - min(p.z for p in bpts), 5)
            tree = BVHTree.FromPolygons(bpts, bpolys)
            for o in meshes:
                # eyelids rest inside the face on purpose and come out when they blink (add_face_parts.py)
                if o == body or not cache[o.name][0] or o.get("bfs_hidden_at_rest") or o.name == "BFS_lids":
                    continue
                pts = cache[o.name][0]
                step = max(1, len(pts) // MAX_POINTS)
                sample = pts[::step]
                frac = sum(1 for p in sample if inside(tree, p)) / len(sample)
                hidden.setdefault(o.name, []).append({"frame": f, "inside_fraction": round(frac, 4)})
        per_frame.append(row)
        if arm is not None:
            heads = [arm.matrix_world @ pb.head for pb in arm.pose.bones]
            tails = [arm.matrix_world @ pb.tail for pb in arm.pose.bones]
            now = heads + tails
            if bone_first is None:
                bone_first = now
            else:
                moved = max(moved, max((a - b).length for a, b in zip(now, bone_first)))

    facts = {
        "schema": "bs.scene-facts.v1", "source_blend": str(opts["blend"]),
        "frame_range": [scene.frame_start, scene.frame_end], "sampled_frames": frames,
        "objects": [{"name": o.name, "type": o.type, "parent": o.parent.name if o.parent else None,
                     "scale": [round(c, 5) for c in o.scale]} for o in scene.objects],
        "armature": None if arm is None else {"name": arm.name, "bones": [b.name for b in arm.data.bones],
                                               "has_action": bool(arm.animation_data and arm.animation_data.action)},
        "body": None if body is None else body.name,
        "per_frame": per_frame, "hidden": hidden, "textures": textures(),
        "largest_bone_move_m": round(moved, 5),
    }
    saveguard.prepare_write(report_path).write_text(json.dumps(facts, indent=1), encoding="utf-8")
    print("BFS_SCENE_FACTS_OK", json.dumps({"frames": len(frames), "meshes": len(meshes)}))


main()
