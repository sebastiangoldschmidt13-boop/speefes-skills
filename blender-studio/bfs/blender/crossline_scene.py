"""Blender side of bfs.crossline: the line where two meshes cross, as the take camera sees it. Reads the scene only.

blender -b --factory-startup --python crossline_scene.py -- --blend <scene> --pairs <json [{frame, oa, ob}]> --out <json>

For each frame and pair of objects: the evaluated meshes in world space, Blender's BVH to find triangles that meet, the
crossing segment of each pair (bfs.crossline.tri_tri_segment), the segment in the camera's picture, the part inside the
picture, and a ray from the camera to the middle of the segment: nothing in front (other than the pair's own surface
within 2 cm) means that piece of line is seen. Never run by hand.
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
import numpy as np  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

from bfs import crossline as cl, saveguard  # noqa: E402

MAX_LINES_DRAWN = 400       # per pair and frame, for the picture


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opts = {"blend": None, "pairs": None, "out": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not all(opts.values()):
        raise SystemExit("need --blend, --pairs and --out")
    return opts


def world_triangles(ob, deps):
    """((N, 3, 3) world-space triangles, BVH) of the evaluated mesh of an object."""
    ev = ob.evaluated_get(deps)
    mesh = ev.to_mesh()
    try:
        mesh.calc_loop_triangles()
        verts = np.array([tuple(ev.matrix_world @ v.co) for v in mesh.vertices], dtype=float)
        tris = np.array([t.vertices[:] for t in mesh.loop_triangles], dtype=int)
    finally:
        ev.to_mesh_clear()
    if not len(tris):
        return np.zeros((0, 3, 3)), None
    return verts[tris], BVHTree.FromPolygons([tuple(v) for v in verts], [tuple(t) for t in tris])


def examine(scene, deps, size, name_a, name_b):
    a, b = bpy.data.objects.get(name_a), bpy.data.objects.get(name_b)
    if a is None or b is None or a.type != "MESH" or b.type != "MESH":
        return None, "object not found or not a mesh"
    tris_a, tree_a = world_triangles(a, deps)
    tris_b, tree_b = world_triangles(b, deps)
    if tree_a is None or tree_b is None:
        return None, "no triangles"
    pairs = tree_a.overlap(tree_b)
    segments, truncated = cl.crossing_segments(tris_a, tris_b, pairs)
    camera = scene.camera
    row = {"oa": name_a, "ob": name_b, "triangle_pairs": len(pairs), "segments": int(len(segments)),
           "length_m": float(np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1).sum()) if len(segments) else 0.0,
           "framed_px": 0.0, "visible_px": 0.0, "sampled": False, "truncated": bool(truncated), "lines": []}
    if camera is None or not len(segments):
        return row, None
    eye = camera.matrix_world.translation
    stride = max(1, int(np.ceil(len(segments) / cl.STRIDE_LIMIT)))
    row["sampled"] = stride > 1
    framed = visible = 0.0
    shown, hidden = [], []                              # lines for the picture: the seen ones are kept first
    for k, seg in enumerate(segments):
        uv = [world_to_camera_view(scene, camera, Vector(p)) for p in seg]
        if uv[0].z <= 0 or uv[1].z <= 0:
            continue                                    # behind the camera
        clipped = cl.clip_to_frame((uv[0].x, uv[0].y), (uv[1].x, uv[1].y))
        if clipped is None:
            continue
        px = cl.screen_length_px(clipped[0], clipped[1], size)
        framed += px
        if k % stride:
            continue
        middle = Vector((seg[0] + seg[1]) / 2)
        way = middle - eye
        dist = way.length
        seen = True
        if dist > 0.01:
            hit, loc, _, _, hit_ob, _ = scene.ray_cast(deps, eye, way.normalized(), distance=max(dist - 0.002, 0.001))
            if hit and not (hit_ob is not None and hit_ob.name in (name_a, name_b) and (loc - middle).length <= cl.NEAR_M):
                seen = False
        if seen:
            visible += px * stride
        line = [[round(clipped[0][0], 4), round(clipped[0][1], 4)], [round(clipped[1][0], 4), round(clipped[1][1], 4)], bool(seen)]
        (shown if seen else hidden).append(line)
    row["lines"] = shown[:MAX_LINES_DRAWN] + hidden[:MAX_LINES_DRAWN]
    row["framed_px"] = round(framed, 2)
    row["visible_px"] = round(min(visible, framed), 2)
    return row, None


def main():
    opts = parse_args()
    out = Path(opts["out"])
    saveguard.check_write_path(out)
    wanted = json.loads(Path(opts["pairs"]).read_text(encoding="utf-8"))
    bpy.ops.wm.open_mainfile(filepath=opts["blend"], load_ui=False)
    scene = bpy.context.scene
    size = (scene.render.resolution_x * scene.render.resolution_percentage / 100.0,
            scene.render.resolution_y * scene.render.resolution_percentage / 100.0)
    rows, notes = [], []
    for frame in sorted({w["frame"] for w in wanted}):
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        for w in [w for w in wanted if w["frame"] == frame]:
            row, why = examine(scene, deps, size, w["oa"], w["ob"])
            if row is None:
                notes.append(f"frame {frame}: {w['oa']} / {w['ob']}: {why}")
                continue
            row["frame"] = frame
            rows.append(row)
    if scene.camera is None:
        notes.append("the scene has no camera: nothing is in view")
    saveguard.prepare_write(out).write_text(json.dumps({"schema": cl.SCHEMA, "size": list(size), "rows": rows, "notes": notes}),
                                            encoding="utf-8")
    print("BFS_CROSSLINE_OK", json.dumps({"out": str(out), "rows": len(rows)}))


if __name__ == "__main__":
    main()
