"""Measure a built scene: what is inside what, what floats, how each object is made, where it appears on screen and
which way faces point; and picture it from the top, a side and the front. Called by `python -m bfs.realcheck`.

Groups: "hero" (the film's rigged character), each set piece by its layout id (SET_<id>...), "floor" and "wall". Only
the file is read; pictures and the report are new files.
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
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

from bfs import saveguard  # noqa: E402

ROOM = ("floor", "wall", "skirting")
HANGING = ("_cable", "_line", "_string", "_knot")       # left out of an object's screen box
DOWN = Vector((0.0, 0.0, -1.0))
COLOURS = {"hero": (0.85, 0.15, 0.1, 1), "patient": (0.1, 0.75, 0.6, 1), "bed": (0.2, 0.35, 0.9, 1),
           "chair": (0.35, 0.25, 0.2, 1), "stand": (0.4, 0.4, 0.45, 1), "monitor": (0.15, 0.15, 0.18, 1)}


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"scene": None, "layout": None, "frames": None, "report": None, "views": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not all(opts[k] for k in ("scene", "frames", "report")):
        raise SystemExit("need --scene, --frames and --report")
    return opts


def group_of(ob, ids):
    if ob.name.startswith("SET_"):
        rest = ob.name[4:]
        for name in sorted(ids, key=len, reverse=True):
            if rest == name or rest.startswith(name + "_"):
                if rest.startswith(name + "_blanket"):
                    return name + ".cover"
                return name
        for part in ROOM:
            if rest.startswith(part):
                return "wall" if part == "skirting" else part
        return "set"
    if any(m.type == "ARMATURE" for m in ob.modifiers) or (ob.parent and ob.parent.type == "ARMATURE"):
        return "hero"
    return None


def solids(ids, only=None):
    """[{name, group, verts, tris, tree, closed, low, high}] of every mesh that will be seen, in world space (`only`:
    just these objects, by name)."""
    deps = bpy.context.evaluated_depsgraph_get()
    out = []
    for ob in bpy.context.scene.objects:
        if ob.type != "MESH" or ob.hide_render or (only is not None and ob.name not in only):
            continue
        group = group_of(ob, ids)
        if group is None:
            continue
        shaped = ob.evaluated_get(deps)
        mesh = shaped.to_mesh()
        all_verts = [shaped.matrix_world @ v.co for v in mesh.vertices]
        mesh.calc_loop_triangles()
        all_tris = [list(t.vertices) for t in mesh.loop_triangles]
        edges = {}
        for p in mesh.polygons:
            for key in p.edge_keys:
                edges[key] = edges.get(key, 0) + 1
        shaped.to_mesh_clear()
        if not all_verts or not all_tris:
            continue
        # every connected piece is judged on its own: boxes that touch would otherwise confuse the inside test
        parent = list(range(len(all_verts)))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for a, b in edges:
            parent[root(a)] = root(b)
        members = {}
        for i in range(len(all_verts)):
            members.setdefault(root(i), []).append(i)
        for key, listed in members.items():
            index = {v: n for n, v in enumerate(listed)}
            verts = [all_verts[v] for v in listed]
            tris = [[index[v] for v in t] for t in all_tris if t[0] in index]
            if not tris:
                continue
            bone = ""
            if group == "hero":
                weights = [(g.weight, ob.vertex_groups[g.group].name) for g in ob.data.vertices[listed[0]].groups
                           ] if listed[0] < len(ob.data.vertices) else []
                bone = max(weights)[1] if weights else ob.name
            out.append({"name": ob.name, "group": group, "object": ob, "verts": verts, "tris": tris, "bone": bone,
                        "key": (ob.name, listed[0]), "index": listed,
                        "tree": BVHTree.FromPolygons(verts, tris, epsilon=0.0),
                        "closed": all(n == 2 for (a, b), n in edges.items() if a in index),
                        "low": Vector(min(v[i] for v in verts) for i in range(3)),
                        "high": Vector(max(v[i] for v in verts) for i in range(3))})
    return out


def samples(solid, rng, most=700):
    """Points on the surface: corners, face middles, edge middles and some in between."""
    pts = list(solid["verts"])
    for tri in solid["tris"]:
        a, b, c = (solid["verts"][i] for i in tri)
        pts += [(a + b + c) / 3, (a + b) / 2, (b + c) / 2, (c + a) / 2]
        for _ in range(2):
            u, v = math.sqrt(rng.random()), rng.random()
            pts.append(a * (1 - u) + b * (u * (1 - v)) + c * (u * v))
    return pts if len(pts) <= most else rng.sample(pts, most)


def inside(point, solid) -> bool:
    """Odd number of crossings along two directions: inside a closed mesh."""
    votes = 0
    for direction in (Vector((0.5773, 0.5774, 0.5772)), Vector((-0.31, 0.86, 0.41)).normalized()):
        origin, crossings = point.copy(), 0
        for _ in range(40):
            hit = solid["tree"].ray_cast(origin, direction)
            if hit[0] is None:
                break
            crossings += 1
            origin = hit[0] + direction * 1e-5
        votes += crossings % 2
    return votes == 2


def near(a, b, margin=0.0) -> bool:
    return all(a["low"][i] <= b["high"][i] + margin and b["low"][i] <= a["high"][i] + margin for i in range(3))


def depth_of(points, solid):
    """How deep the deepest of these points sits inside a closed mesh."""
    worst = 0.0
    low, high = solid["low"], solid["high"]
    for p in points:
        if all(low[i] <= p[i] <= high[i] for i in range(3)):
            found = solid["tree"].find_nearest(p)
            if found[3] is not None and found[3] > worst and inside(p, solid):
                worst = found[3]
    return worst


def jointed(a, b) -> bool:
    """Two bones that meet at a joint: one is the other's parent."""
    for arm in (o for o in bpy.context.scene.objects if o.type == "ARMATURE"):
        one, two = arm.data.bones.get(a), arm.data.bones.get(b)
        if one and two:
            return one.parent == two or two.parent == one
    return False


def meeting_at_rest(ids):
    """Pairs of the character's own boxes that touch in the rest pose: they are joined, so overlap between them is
    their joint."""
    arms = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    for arm in arms:
        arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    mine = [s for s in solids(ids) if s["group"] == "hero"]
    found = {(a["key"], b["key"]) for i, a in enumerate(mine) for b in mine[i + 1:] if near(a, b, 0.012)}
    for arm in arms:
        arm.data.pose_position = "POSE"
    bpy.context.view_layer.update()
    return found


def main():
    opts = parse_args()
    report_path = Path(opts["report"])
    saveguard.check_write_path(report_path)
    layout = json.loads(Path(opts["layout"]).read_text(encoding="utf-8")) if opts["layout"] else {"pieces": []}
    pieces = {p["id"]: p for p in layout["pieces"]}
    bpy.ops.wm.open_mainfile(filepath=opts["scene"])
    scene = bpy.context.scene
    frames = [int(v) for v in opts["frames"].split(",")]
    rng = random.Random(5)
    mounted = {n for n, p in pieces.items() if p["kind"] in ("window", "curtain", "panel", "device", "plate", "sidewall",
                                                              "door", "balloons", "letter", "card") or p.get("mounted")}
    rests = {n: p.get("on") for n, p in pieces.items() if p["kind"] in ("bed", "chair", "stand", "monitor", "avatar")}
    rests["hero"] = None
    allowed = lambda a, b: (a.split(".")[0] == b.split(".")[0] or (a in mounted | set(ROOM) and b in mounted | set(ROOM))
                            or (a.endswith(".cover") and (b == a[:-6] or b == (pieces.get(a[:-6], {}).get("on"))))
                            or (b.endswith(".cover") and (a == b[:-6] or a == (pieces.get(b[:-6], {}).get("on")))))
    pairs, support, boxes, own = {}, {}, {}, {}
    scene.frame_set(frames[0])
    joined = meeting_at_rest(pieces)
    for frame in frames:
        scene.frame_set(frame)
        everything = solids(pieces)
        groups = {}
        for s in everything:
            groups.setdefault(s["group"], []).append(s)
        cache = {id(s): samples(s, rng, 260) for s in everything if s["group"] not in ROOM}
        mine = [s for s in groups.get("hero", []) if s["object"].get("bfs_part") != "bridges"]
        for i, a in enumerate(mine):
            for b in mine[i + 1:]:
                if (a["key"], b["key"]) in joined or a["bone"] == b["bone"] or jointed(a["bone"], b["bone"]) or not near(a, b):
                    continue
                depth = max(depth_of(cache[id(a)], b) if b["closed"] else 0.0, depth_of(cache[id(b)], a) if a["closed"] else 0.0)
                key = tuple(sorted((a["bone"], b["bone"])))
                if depth > own.get(key, {}).get("depth_m", 0.01):
                    own[key] = {"parts": list(key), "depth_m": round(depth, 4), "frame": frame}
        names = sorted(groups)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if allowed(a, b):
                    continue
                for first in groups[a]:
                    for second in groups[b]:
                        if not near(first, second):
                            continue
                        for one, other, ga, gb in ((first, second, a, b), (second, first, b, a)):
                            if not other["closed"] or id(one) not in cache:
                                continue
                            depth = depth_of(cache[id(one)], other)
                            key = tuple(sorted((a, b)))
                            if depth > pairs.get(key, {}).get("depth_m", 0.004):
                                pairs[key] = {"a": ga, "b": gb, "depth_m": round(depth, 4), "frame": frame,
                                              "objects": [one["name"], other["name"]]}
        for name, on in rests.items():
            if name not in groups:
                continue
            others = [s for s in everything if s["group"].split(".")[0] != name and (on is None or s["group"] == on)]
            gap = 99.0
            for part in groups[name]:
                for p in cache.get(id(part), []):
                    for s in others:
                        if p.x < s["low"].x or p.x > s["high"].x or p.y < s["low"].y or p.y > s["high"].y:
                            continue
                        hit = s["tree"].ray_cast(p + Vector((0, 0, 0.012)), DOWN, 3.0)
                        if hit[0] is not None:
                            gap = min(gap, max(0.0, hit[3] - 0.012))
                    if on is None:
                        gap = min(gap, max(0.0, p.z))
            if gap > support.get(name, {}).get("gap_m", -1.0):
                support[name] = {"group": name, "on": on, "gap_m": round(gap, 4), "frame": frame}
        camera = scene.camera
        seen = {}
        for name, parts in groups.items():
            main_parts = [s for s in parts if not any(w in s["name"] for w in HANGING)] or parts
            flat = [world_to_camera_view(scene, camera, v) for s in main_parts for v in s["verts"]]
            flat = [p for p in flat if p.z > 0.05]
            if not flat:
                continue
            box = [min(p.x for p in flat), 1 - max(p.y for p in flat), max(p.x for p in flat), 1 - min(p.y for p in flat)]
            if box[2] < 0 or box[0] > 1 or box[3] < 0 or box[1] > 1:
                continue
            seen[name] = [round(max(-0.25, min(1.25, v)), 4) for v in box]
        boxes[str(frame)] = seen
    middle = frames[len(frames) // 2]
    scene.frame_set(middle)
    everything = solids(pieces)
    facts, counted = {}, set()
    for s in everything:
        if s["group"] in ("floor", "wall") or s["name"] in counted:
            continue
        counted.add(s["name"])
        ob = s["object"]
        size = s["high"] - s["low"]
        textured = any(n.type in ("TEX_IMAGE", "TEX_NOISE", "TEX_VORONOI", "TEX_BRICK", "TEX_WAVE")
                       for slot in ob.material_slots if slot.material and slot.material.use_nodes
                       for n in slot.material.node_tree.nodes)
        whole = [o for o in everything if o["name"] == s["name"]]
        size = Vector(max(o["high"][i] for o in whole) - min(o["low"][i] for o in whole) for i in range(3))
        flat = all(not o["closed"] for o in whole) and min(size) < 0.004 or sum(len(o["tris"]) for o in whole) <= 2
        edge = any(m.type == "BEVEL" for m in ob.modifiers) or len(s["tris"]) > 12
        entry = facts.setdefault(s["group"], {"group": s["group"], "kind": pieces.get(s["group"], {}).get("kind", s["group"]),
                                              "objects": 0, "triangles": 0, "flat": [], "untextured": [], "hard_edged": []})
        entry["objects"] += 1
        entry["triangles"] += sum(len(o["tris"]) for o in everything if o["name"] == s["name"])
        for key, bad in (("flat", flat), ("untextured", not textured), ("hard_edged", not edge)):
            if bad:
                entry[key].append(ob.name)
    facing = {}
    camera_at = scene.camera.matrix_world.translation
    for ob in scene.objects:
        if "bfs_face" in ob:
            normal = Vector(ob["bfs_face"][:3])
            at = Vector(ob["bfs_face"][3:])
            facing[group_of(ob, pieces) or ob.name] = round(math.degrees(normal.angle(camera_at - at)), 1)
    views = []
    if opts["views"]:
        views = picture(Path(opts["views"]), everything, pairs, support)
    result = {"scene": opts["scene"], "frames": frames, "pairs": list(pairs.values()), "support": list(support.values()),
              "self": list(own.values()),
              "boxes": boxes, "objects": list(facts.values()), "facing": facing, "views": views}
    saveguard.prepare_write(report_path).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("BFS_CHECK_OK", json.dumps({"report": str(report_path), "pairs": len(pairs), "views": len(views)}))


def picture(folder, everything, pairs, support):
    """Top, side and front pictures, every group its own colour, anything inside something or floating in magenta."""
    if (REPO / "renders").resolve() not in folder.resolve().parents:
        raise SystemExit("--views is a new folder under renders\\")
    folder.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    bad = {p["a"] for p in pairs.values() if p["depth_m"] > 0.02} | {s["group"] for s in support.values() if s["gap_m"] > 0.03}
    rng = random.Random(2)
    palette = {}
    for s in everything:
        group = s["group"]
        if group not in palette:
            palette[group] = COLOURS.get(group, (rng.uniform(0.35, 0.8), rng.uniform(0.35, 0.8), rng.uniform(0.35, 0.8), 1))
        s["object"].color = (1.0, 0.0, 0.9, 1) if group in bad else (0.32, 0.32, 0.34, 1) if group == "floor" else palette[group]
    for ob in scene.objects:
        if ob.type == "MESH" and not any(s["object"] == ob for s in everything):
            ob.hide_render = True
        if ob.type == "MESH" and ob.name.startswith(("SET_wall", "SET_skirting", "SET_sidewall")):
            ob.hide_render = True
    things = [s for s in everything if s["group"] not in ("floor", "wall", "set", "sidewall")]
    low = Vector(min(s["low"][i] for s in things) for i in range(3))
    high = Vector(max(s["high"][i] for s in things) for i in range(3))
    middle, span = (low + high) / 2, high - low
    keep = scene.camera
    away = (middle - keep.matrix_world.translation)
    away.z = 0
    away.normalize()
    across = away.cross(Vector((0, 0, 1))).normalized()
    cam_data = bpy.data.cameras.new("check")
    cam_data.type = "ORTHO"
    cam = bpy.data.objects.new("check", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.animation_data_clear()
    scene.render.engine = "BLENDER_WORKBENCH"
    shading = scene.display.shading
    shading.light, shading.color_type, shading.show_cavity = "STUDIO", "OBJECT", True
    shading.show_object_outline = True
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 640, 480, 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.use_nodes = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.0
    made = []
    for name, direction, up in (("top", Vector((0, 0, 1)), away), ("side", across, Vector((0, 0, 1))),
                                ("front", -away, Vector((0, 0, 1)))):
        cam.location = middle + direction * 20.0
        forward = -direction
        right = forward.cross(up).normalized()
        up2 = right.cross(forward).normalized()
        from mathutils import Matrix
        cam.rotation_euler = Matrix((right, up2, -forward)).transposed().to_euler()
        wide = max(abs(span.dot(right)), abs(span.x) if name == "top" else 0.0)
        tall = abs(span.dot(up2))
        cam_data.ortho_scale = max(wide, tall * 640 / 480, 2.0) * 1.2
        path = folder / f"{name}.png"
        if path.exists():
            raise SystemExit(f"{path} exists")
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        made.append(str(path))
    return made


if __name__ == "__main__":
    main()
