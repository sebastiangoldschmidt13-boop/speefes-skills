"""Write lighter levels of detail of a model, one file per ratio.

blender -b --factory-startup --python-exit-code 1 -P lod.py -- --in model.glb --outdir lods --ratios 0.5,0.25,0.1
"""
import argparse
import json
import struct
import sys
from pathlib import Path

import bpy


def load(path):
    path = Path(path).resolve()
    ext = path.suffix.lower()
    if ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path))
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ops = {".glb": bpy.ops.import_scene.gltf, ".gltf": bpy.ops.import_scene.gltf,
               ".fbx": bpy.ops.import_scene.fbx, ".obj": bpy.ops.wm.obj_import}
        ops[ext](filepath=str(path))
    # the glTF importer puts bone display shapes in "glTF_not_exported": they are not part of the model
    return [o for o in bpy.context.scene.objects if o.type == "MESH" and o.data.polygons
            and not any(c.name == "glTF_not_exported" for c in o.users_collection)]


def triangles(meshes):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    total = 0
    for o in meshes:
        e = o.evaluated_get(depsgraph)
        mesh = e.to_mesh()
        mesh.calc_loop_triangles()
        total += len(mesh.loop_triangles)
        e.to_mesh_clear()
    return total


def glb_triangles(path):
    """Triangles as they are in the written file: the exporter can drop empty ones."""
    with open(path, "rb") as f:
        f.seek(12)
        size = struct.unpack("<I4s", f.read(8))[0]
        doc = json.loads(f.read(size))
    return sum(doc["accessors"][p["indices"]]["count"] // 3 for m in doc.get("meshes", []) for p in m["primitives"] if "indices" in p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--ratios", default="0.5,0.25,0.1")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    ratios = [float(r) for r in a.ratios.split(",")]
    if not all(0 < r < 1 for r in ratios):
        raise SystemExit("every ratio must be between 0 and 1")
    meshes = load(a.src)
    if not meshes:
        raise SystemExit("no mesh in the file")
    outdir = Path(a.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    paths = [outdir / f"{Path(a.src).stem}_lod{n}.glb" for n in range(1, len(ratios) + 1)]
    taken = [p for p in paths if p.exists()]
    if taken:
        raise SystemExit(f"refusing to overwrite {taken[0]}")
    base = triangles(meshes)
    mods = [o.modifiers.new("lod", "DECIMATE") for o in meshes]
    levels = []
    for n, ratio in enumerate(ratios, 1):
        for mod in mods:
            mod.ratio = ratio
        path = paths[n - 1]
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", export_apply=True)
        levels.append({"level": n, "ratio": ratio, "triangles": glb_triangles(path), "file": str(path)})
    print("RESULT", json.dumps({"triangles_before": base, "levels": levels}))


main()
