"""Where each thing of a built take really is: the faces the set builder recorded on its pieces, the set characters'
heads and body lines, and the hero's head from the build report. Called by `python -m bfs.angles`. Read only.

A set object records: bfs_piece (the layout id), bfs_front (12 numbers: the front face's top-left, top-right,
bottom-right, bottom-left corners), bfs_back (the same of the back face), bfs_head (24: the head's corners),
bfs_axis (6: hips, head), bfs_face (6: the face's direction and a point on it).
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

from bfs import saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"scene": None, "frame": None, "build": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not all(opts.values()):
        raise SystemExit("need --scene, --frame, --build and --report")
    return opts


def triples(values):
    values = list(values)
    return [values[i:i + 3] for i in range(0, len(values), 3)]


def main():
    opts = parse_args()
    report_path = Path(opts["report"])
    saveguard.check_write_path(report_path)
    bpy.ops.wm.open_mainfile(filepath=opts["scene"])
    scene = bpy.context.scene
    frame = int(opts["frame"])
    scene.frame_set(frame)
    things = {}
    for ob in scene.objects:
        name = ob.get("bfs_piece")
        if not name:
            continue
        entry = things.setdefault(name, {})
        for key in ("front", "back", "head", "axis"):
            if f"bfs_{key}" in ob:
                entry[key] = triples(ob[f"bfs_{key}"])
        if "bfs_face" in ob:
            values = list(ob["bfs_face"])
            entry["normal"], entry["at"] = values[:3], values[3:6]
    build = json.loads(Path(opts["build"]).read_text(encoding="utf-8"))
    points = build.get("face_points", [])
    if points:
        corners = [Vector(p) for p in points[min(frame, len(points)) - 1][:4]]     # low-left, up-left, low-right, up-right
        normal = (corners[2] - corners[0]).cross(corners[1] - corners[0]).normalized()
        middle = sum(corners, Vector()) / 4
        things["hero"] = {"head": [list(c) for c in corners], "normal": list(normal), "at": list(middle)}
    result = {"scene": opts["scene"], "frame": frame, "things": things}
    saveguard.prepare_write(report_path).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("BFS_ANGLES_OK", json.dumps({"things": sorted(things)}))


if __name__ == "__main__":
    main()
