"""Blender side of bfs.pbrdb scan: read every material's Principled inputs. Reads the file only.

blender -b --factory-startup --python pbr_scan.py -- --blend <scene> --out <json>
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

from bfs import saveguard  # noqa: E402


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opts = {"blend": None, "out": None}
    for i in range(0, len(argv), 2):
        opts[argv[i].lstrip("-")] = argv[i + 1]
    if not opts["blend"] or not opts["out"]:
        raise SystemExit("need --blend and --out")
    return opts


def value(sock, default=None):
    """(value, linked): the socket's default value (a float or an rgb tuple) and whether something drives it."""
    if sock is None:
        return default, False
    v = sock.default_value
    try:
        v = tuple(v)[:3]
    except TypeError:
        v = float(v)
    return v, bool(sock.is_linked)


def main():
    opts = parse()
    out = Path(opts["out"])
    saveguard.check_write_path(out)
    bpy.ops.wm.open_mainfile(filepath=opts["blend"], load_ui=False)
    rows = []
    for mat in bpy.data.materials:
        if not mat.use_nodes or mat.users == 0:
            continue
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        inp = bsdf.inputs
        color, color_linked = value(inp.get("Base Color"))
        rough, rough_linked = value(inp.get("Roughness"))
        metal, metal_linked = value(inp.get("Metallic"))
        ior, _ = value(inp.get("IOR"))
        trans, _ = value(inp.get("Transmission Weight"))
        emit, emit_linked = value(inp.get("Emission Strength"))
        emit_color, _ = value(inp.get("Emission Color"))
        emission = float(emit) if emit and emit_color and max(emit_color) > 0 else 0.0
        rows.append({"name": mat.name, "base_color": None if color_linked else list(color), "textured": bool(color_linked),
                     "roughness": None if rough_linked else rough, "metallic": None if metal_linked else metal, "textured_metallic": bool(metal_linked),
                     "ior": ior, "transmission": trans, "emission": emission, "users": mat.users})
    saveguard.prepare_write(out).write_text(json.dumps({"schema": "bs.pbrscan.v1", "blend": opts["blend"], "materials": rows}), encoding="utf-8")
    print("BFS_PBR_SCAN_OK", len(rows))


main()
