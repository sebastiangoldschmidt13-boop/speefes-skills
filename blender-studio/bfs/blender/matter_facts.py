"""The facts bfs\\matter.py judges: for every mesh its material tag, volume, open edges, height span and, when set,
the liquid it sits in, the hands holding it and its bending record. Reads only.

    blender -b --python matter_facts.py -- --blend <file> --report <new json>
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bmesh  # noqa: E402
import bpy  # noqa: E402

from bfs import saveguard  # noqa: E402


def facts(ob, graph) -> dict:
    made = ob.evaluated_get(graph)
    mesh = made.to_mesh()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.transform(ob.matrix_world)
    volume = abs(bm.calc_volume(signed=True))
    open_edges = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    zs = [v.co.z for v in bm.verts] or [0.0]
    bm.free()
    made.to_mesh_clear()
    out = {"name": ob.name, "matter": ob.get("bfs_matter"), "volume": round(volume, 6), "open_edges": open_edges,
           "z": [round(min(zs), 4), round(max(zs), 4)]}
    for key, tag in (("in_liquid", "bfs_in_liquid"), ("held", "bfs_held")):
        if ob.get(tag) is not None:
            out[key] = ob[tag]
    if ob.get("bfs_bent"):
        out["bent"] = json.loads(ob["bfs_bent"])
    return out


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    opts = dict(zip((a.lstrip("-") for a in argv[0::2]), argv[1::2]))
    bpy.ops.wm.open_mainfile(filepath=opts["blend"])
    graph = bpy.context.evaluated_depsgraph_get()
    rows = [facts(o, graph) for o in bpy.context.scene.objects if o.type == "MESH" and not o.hide_render]
    saveguard.prepare_write(opts["report"]).write_text(json.dumps({"objects": rows}), encoding="utf-8")
    print("BFS_MATTER_OK", len(rows))


if __name__ == "__main__":
    main()
