"""Dump the shader node facts that bfs.shaderlint checks, from a saved .blend.

python -m bfs blender run bfs/blender/node_dump.py -- --blend <scene.blend> --out <new dump.json>
python -m bfs.shaderlint --dump <dump.json>

Reads the scene only; the dump is a new file. Per material: each node's name and type, a colour ramp's stop positions, a Map
Range node's From Min and From Max, and a Mix node's factor value, blend type, and whether anything is linked to it.
"""
import json
import sys
from pathlib import Path

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = dict(zip([a.lstrip("-") for a in argv[::2]], argv[1::2]))
if "blend" not in opt or "out" not in opt:
    raise SystemExit("need --blend and --out")
out = Path(opt["out"])
if out.exists():
    raise SystemExit(f"refused: {out} exists")
bpy.ops.wm.open_mainfile(filepath=opt["blend"])


def socket_value(sock):
    v = getattr(sock, "default_value", None)
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


materials = {}
for mat in bpy.data.materials:
    if not mat.use_nodes or mat.node_tree is None:
        continue
    nodes = []
    for n in mat.node_tree.nodes:
        row = {"name": n.name, "type": n.type}
        if n.type == "VALTORGB":
            row["ramp"] = [round(e.position, 6) for e in n.color_ramp.elements]
        elif n.type == "MAP_RANGE":
            fmin, fmax = n.inputs["From Min"], n.inputs["From Max"]
            row.update(from_min=socket_value(fmin), from_max=socket_value(fmax), from_linked=bool(fmin.is_linked or fmax.is_linked))
        elif n.type == "MIX":
            fac = n.inputs["Factor"] if "Factor" in n.inputs else n.inputs[0]
            row.update(factor=socket_value(fac), factor_linked=bool(fac.is_linked), blend=getattr(n, "blend_type", "MIX"))
        nodes.append(row)
    materials[mat.name] = nodes
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({"blend": opt["blend"], "materials": materials}, indent=1), encoding="utf-8")
print("NODE_DUMP", len(materials), "materials")
