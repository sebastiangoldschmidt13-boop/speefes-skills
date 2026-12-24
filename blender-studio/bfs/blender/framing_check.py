"""Cast rays through chosen frames of a built scene and count what the camera sees. Reads only the scene.

blender -b --factory-startup --python framing_check.py -- --scene <scene.blend> --frames 1,4,7 --report <json>

Counts per frame: rays that see nothing (void), rays that meet the back of a face (back), and rays stopped very close
to the camera (near). Effects (BFS_vfx_*) and objects named SET_fog or marked bfs_see_through are looked through. The
judging is bfs\\framing.py.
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

from bfs import framing, saveguard  # noqa: E402

COLUMNS, ROWS = 64, 36


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"scene": None, "frames": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not all(opts.values()):
        raise SystemExit("--scene, --frames and --report are required")
    return opts


def see_through(ob) -> bool:
    return ob.name.startswith(("BFS_vfx", "SET_fog")) or bool(ob.get("bfs_see_through"))


def look(scene, graph, origin, direction):
    """(kind, object name) for one ray: "void", "back", "near" or None when the view is fine."""
    travelled, start = 0.0, origin
    for _ in range(24):
        hit, where, normal, _, ob, _ = scene.ray_cast(graph, start, direction)
        if not hit:
            return "void", "the world"
        travelled += (where - start).length
        if see_through(ob):
            start = where + direction * 0.002
            continue
        if travelled < framing.NEAR_M:
            return "near", ob.name
        if normal.dot(direction) > 0.08:
            return "back", ob.name
        return None, ob.name
    return None, "effects"


def main():
    opts = parse_args()
    report = Path(opts["report"])
    saveguard.check_write_path(report)
    bpy.ops.wm.open_mainfile(filepath=str(Path(opts["scene"]).resolve()))
    scene = bpy.context.scene
    aspect = scene.render.resolution_x / scene.render.resolution_y
    out = []
    for frame in (int(v) for v in opts["frames"].split(",")):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        cam = scene.camera
        matrix = cam.matrix_world
        turn = matrix.to_3x3()
        origin = matrix.translation.copy()
        half = cam.data.sensor_width / 2.0 / cam.data.lens
        row = {"frame": frame, "rays": COLUMNS * ROWS, "void": 0, "back": 0, "near": 0, "culprits": {}}
        for j in range(ROWS):
            y = (0.5 - (j + 0.5) / ROWS) * 2.0 * half / aspect
            for i in range(COLUMNS):
                x = ((i + 0.5) / COLUMNS - 0.5) * 2.0 * half
                kind, name = look(scene, graph, origin, (turn @ Vector((x, y, -1.0))).normalized())
                if kind:
                    row[kind] += 1
                    key = f"{kind}: {name}"
                    row["culprits"][key] = row["culprits"].get(key, 0) + 1
        out.append(row)
    saveguard.prepare_write(report).write_text(json.dumps({"schema": "bfs.framing.v1", "frames": out}), encoding="utf-8")
    print("BFS_FRAMING_OK", len(out))


if __name__ == "__main__":
    main()
