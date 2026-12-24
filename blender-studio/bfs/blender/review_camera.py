"""Camera bugs only the scene can show, frame by frame: is the head in focus, does something close to the camera fill the
picture, does the set cover the face, is the camera about to clip into something, are texture files missing. Called by
`python -m bfs.review film`. It only reads the scene and the build report; the report it writes is new.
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

from bfs import review, saveguard  # noqa: E402

GRID = (24, 14)                       # rays across the picture
NEAR_SEEN_M = 1.0                     # only things nearer than this (and half the way to the head) count as blockers


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"scene": None, "build": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not all(opts.values()):
        raise SystemExit("need --scene, --build and --report")
    return opts


def is_hero(ob) -> bool:
    if ob.name.startswith("SET_"):
        return False
    return any(m.type == "ARMATURE" for m in ob.modifiers) or bool(ob.parent and ob.parent.type == "ARMATURE")


def cast(scene, graph, origin, direction, reach=60.0):
    """The first thing that will be seen along a ray (objects hidden from the render are passed through)."""
    start = origin.copy()
    for _ in range(12):
        hit, where, _, _, ob, _ = scene.ray_cast(graph, start, direction, distance=reach)
        if not hit:
            return None, None
        if not ob.hide_render and ob.visible_camera:
            return where, ob
        start = where + direction * 1e-4
    return None, None


def nearest(graph, point, cache):
    """(distance, object name) of the surface closest to a point."""
    best = (99.0, "")
    for ob in graph.objects:
        if ob.type != "MESH" or ob.hide_render or not ob.visible_camera:
            continue
        moving = is_hero(ob.original) or ob.original.animation_data is not None
        tree = None if moving else cache.get(ob.name)
        if tree is None:
            mesh = ob.to_mesh()
            if not mesh.polygons:
                ob.to_mesh_clear()
                continue
            world = ob.matrix_world.copy()
            tree = BVHTree.FromPolygons([world @ v.co for v in mesh.vertices], [list(p.vertices) for p in mesh.polygons])
            ob.to_mesh_clear()
            cache[ob.name] = tree
        found = tree.find_nearest(point)
        if found[3] is not None and found[3] < best[0]:
            best = (found[3], ob.name)
    return best


def main():
    opts = parse_args()
    report_path = Path(opts["report"])
    saveguard.check_write_path(report_path)
    build = json.loads(Path(opts["build"]).read_text(encoding="utf-8"))
    bpy.ops.wm.open_mainfile(filepath=opts["scene"])
    scene = bpy.context.scene
    width = scene.render.resolution_x
    shape = scene.render.resolution_y / scene.render.resolution_x
    rows, cache = [], {}
    for frame, points in enumerate(build.get("face_points", []), 1):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera
        data = camera.data
        matrix = camera.matrix_world
        at = matrix.translation.copy()
        turn = matrix.to_quaternion()
        forward = turn @ Vector((0.0, 0.0, -1.0))
        face = [Vector(p) for p in points]
        middle = face[-1]
        # what is seen of the head: its nearest surface on the way to the middle of the face
        where, ob = cast(scene, graph, at, (middle - at).normalized())
        subject = where if where is not None and is_hero(ob.original) else middle
        depth = max(0.05, (subject - at).dot(forward))
        row = {"frame": frame, "face_m": round(depth, 4), "focus_m": round(data.dof.focus_distance, 4)}
        if data.dof.use_dof:
            row["focus_blur_px"] = round(review.blur_pixels(data.lens, data.dof.aperture_fstop, data.dof.focus_distance,
                                                            depth, width, data.sensor_width), 3)
        row["near_m"], row["near_of"] = nearest(graph, at, cache)
        row["near_m"] = round(row["near_m"], 4)
        wide = data.sensor_width / data.lens
        blocked, by = 0, {}
        for i in range(GRID[0]):
            for j in range(GRID[1]):
                x, y = (i + 0.5) / GRID[0] - 0.5, (j + 0.5) / GRID[1] - 0.5
                ray = (turn @ Vector((x * wide, y * wide * shape, -1.0))).normalized()
                where, ob = cast(scene, graph, at, ray)
                if where is None or is_hero(ob.original):
                    continue
                far = (where - at).dot(forward)
                if far < min(NEAR_SEEN_M, 0.5 * depth):
                    blocked += 1
                    by[ob.name] = by.get(ob.name, 0) + 1
        row["blocker_share"] = round(blocked / (GRID[0] * GRID[1]), 4)
        row["blocker_by"] = sorted(by, key=by.get, reverse=True)[:3]
        spots = face + [(p + middle) / 2 for p in face[:-1]]
        covered, names = 0, set()
        for spot in spots:
            reach = (spot - at).length
            where, ob = cast(scene, graph, at, (spot - at).normalized())
            if where is not None and not is_hero(ob.original) and (where - at).length < reach - 0.03:
                covered += 1
                names.add(ob.name)
        row["hidden_face"] = round(covered / len(spots), 4)
        row["hidden_by"] = sorted(names)[:3]
        rows.append(row)
    missing = []
    for image in bpy.data.images:
        if image.source == "FILE" and image.users and not image.packed_file and image.filepath:
            if not Path(bpy.path.abspath(image.filepath, library=image.library)).is_file():
                missing.append(image.name)
    result = {"scene": opts["scene"], "frames": rows, "missing_images": missing}
    saveguard.prepare_write(report_path).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("BFS_REVIEW_OK", json.dumps({"frames": len(rows), "missing": len(missing)}))


if __name__ == "__main__":
    main()
