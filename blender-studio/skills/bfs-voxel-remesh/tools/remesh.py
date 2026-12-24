"""Turn overlapping parts into one closed surface, ready for sculpting or 3D printing.

blender -b --factory-startup --python-exit-code 1 -P remesh.py -- --in model.glb --out solid.blend --voxel 0.02
"""
import argparse
import json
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--voxel", type=float, help="voxel size; default is 1/150 of the longest side")
    ap.add_argument("--smooth", type=int, default=3)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    out = Path(a.out).resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    meshes = load(a.src)
    if not meshes:
        raise SystemExit("no mesh in the file")
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.make_single_user(object=True, obdata=True)
    bpy.ops.object.convert(target="MESH")
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    obj.data.remesh_voxel_size = a.voxel or max(obj.dimensions) / 150
    bpy.ops.object.voxel_remesh()
    if a.smooth:
        mod = obj.modifiers.new("smooth", "SMOOTH")
        mod.iterations = a.smooth
        bpy.ops.object.modifier_apply(modifier=mod.name)
    while obj.data.uv_layers:  # the old UVs no longer fit the new surface
        obj.data.uv_layers.remove(obj.data.uv_layers[0])
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    open_edges = sum(1 for e in bm.edges if not e.is_manifold)
    faces = len(bm.faces)
    bm.free()
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out))
    print("RESULT", json.dumps({"saved": str(out), "voxel": round(obj.data.remesh_voxel_size, 5),
                                "faces": faces, "non_manifold_edges": open_edges}))


main()
