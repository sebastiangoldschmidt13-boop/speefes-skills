"""Pose a character in every expression, picture each face close up and check the eyes, headless. Reads only.

blender -b --factory-startup --python expression_sheet.py -- --blend <character or main:..> --map <face map or main:..>
        --out <renders\\_checks\\new folder>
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

import apply_mood  # noqa: E402
import charlib as cl  # noqa: E402
import eye_check  # noqa: E402
from bfs import expressions  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "map": None, "out": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not all(opts.values()):
        raise SystemExit("--blend, --map and --out are required")
    return opts


def brow_boxes() -> dict:
    """{side: [x0, z0, x1, z1]} of the brows as posed."""
    graph = bpy.context.evaluated_depsgraph_get()
    out = {}
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.name.startswith("BFS_brows"):
            continue
        names = {g.index: g.name for g in ob.vertex_groups}
        shown = ob.evaluated_get(graph)
        mesh = shown.to_mesh()
        for vertex in ob.data.vertices:
            group = names.get(max(vertex.groups, key=lambda g: g.weight).group, "")
            point = shown.matrix_world @ mesh.vertices[vertex.index].co
            box = out.setdefault(group[-1], [9.0, 9.0, -9.0, -9.0])
            box[0], box[1] = min(box[0], point.x), min(box[1], point.z)
            box[2], box[3] = max(box[2], point.x), max(box[3], point.z)
        shown.to_mesh_clear()
    return out


def lower_boxes(arm) -> dict:
    graph = bpy.context.evaluated_depsgraph_get()
    out = {}
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.name.startswith("BFS_lids"):
            continue
        names = {g.index: g.name for g in ob.vertex_groups}
        shown = ob.evaluated_get(graph)
        mesh = shown.to_mesh()
        for vertex in ob.data.vertices:
            group = names.get(max(vertex.groups, key=lambda g: g.weight).group, "")
            if not group.startswith("lowerlid."):
                continue
            point = shown.matrix_world @ mesh.vertices[vertex.index].co
            entry = out.setdefault(group[-1], {"box": [9.0, 9.0, -9.0, -9.0], "y": 9.0})
            box = entry["box"]
            box[0], box[1] = min(box[0], point.x), min(box[1], point.z)
            box[2], box[3] = max(box[2], point.x), max(box[3], point.z)
            entry["y"] = min(entry["y"], point.y)
        shown.to_mesh_clear()
    return out


def main():
    opts = parse_args()
    out = Path(opts["out"])
    out = out if out.is_absolute() else REPO / out
    if (REPO / "renders").resolve() not in out.resolve().parents or out.exists():
        raise SystemExit("--out is a new folder under renders\\")
    face_map = json.loads(eye_check.path_of(opts["map"], "face_map").read_text(encoding="utf-8"))
    bpy.ops.wm.open_mainfile(filepath=str(eye_check.path_of(opts["blend"], "acting")))
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    cl.reset_pose(arm)
    known = expressions.load_all()
    ids, track = expressions.sheet_track(known)
    done, skipped = apply_mood.key_face(arm, track)
    out.mkdir(parents=True)
    faults = []
    for frame, ident in enumerate(ids, 1):
        bpy.context.scene.frame_set(frame)
        bpy.context.view_layer.update()
        parts = eye_check.posed_boxes(arm, face_map)
        brows, lower = brow_boxes(), lower_boxes(arm)
        for side, eye in parts.items():
            if side in brows:
                eye["brow"] = brows[side]
            if side in lower and "lower" not in eye:             # bone lids (mesh lids come with posed_boxes)
                eye["lower"], eye["depth"]["lower"] = lower[side]["box"], lower[side]["y"]
        faults += expressions.judge_pose(known[ident], parts)
        eye_check.render(face_map, out / f"{ident}.png")
    (out / "report.json").write_text(json.dumps({"ids": ids, "faults": faults, "shown": done, "skipped": skipped},
                                                indent=2), encoding="utf-8")
    print("BFS_EXPRESSIONS", json.dumps({"count": len(ids), "faults": faults, "shown": done, "skipped": skipped}))


if __name__ == "__main__":
    main()
