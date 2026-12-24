"""Unwrap and pack meshes that have no UVs, then report coverage and texel density.

Meshes that already have UVs are left as they are, because their textures are painted on those UVs.
--replace unwraps them too.

blender -b --factory-startup --python-exit-code 1 -P uv_unwrap.py -- --in model.glb --out unwrapped.blend
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bmesh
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


def poly_area(points):
    return abs(sum(a.x * b.y - b.x * a.y for a, b in zip(points, points[1:] + points[:1]))) / 2


def measure(obj, texture):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.transform(obj.matrix_world)
    layer = bm.loops.layers.uv.active
    flat = sum(f.calc_area() for f in bm.faces)
    used, outside = 0.0, 0
    for f in bm.faces:
        uv = [loop[layer].uv for loop in f.loops]
        used += poly_area(uv)
        outside += any(p.x < -1e-4 or p.x > 1.0001 or p.y < -1e-4 or p.y > 1.0001 for p in uv)
    bm.free()
    density = math.sqrt(used / flat) * texture if flat else 0.0
    return {"object": obj.name, "uv_coverage": round(used, 3), "faces_outside_0_1": outside,
            "texels_per_unit": round(density, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--angle", type=float, default=66.0)
    ap.add_argument("--margin", type=float, default=0.02)
    ap.add_argument("--texture", type=int, default=1024)
    ap.add_argument("--replace", action="store_true", help="also unwrap meshes that have UVs; their textures will no longer fit")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    out = Path(a.out).resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    meshes = load(a.src)
    if not meshes:
        raise SystemExit("no mesh in the file")
    report = []
    for obj in meshes:
        if obj.data.uv_layers and not a.replace:
            report.append(dict(measure(obj, a.texture), kept_existing_uvs=True))
            continue
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        if not obj.data.uv_layers:
            obj.data.uv_layers.new(name="UVMap")
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(a.angle), island_margin=a.margin)
        bpy.ops.uv.select_all(action="SELECT")
        bpy.ops.uv.pack_islands(margin=a.margin, rotate=True)
        bpy.ops.object.mode_set(mode="OBJECT")
        report.append(measure(obj, a.texture))
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out))
    print("RESULT", json.dumps({"saved": str(out), "texture": a.texture, "objects": report}))


main()
