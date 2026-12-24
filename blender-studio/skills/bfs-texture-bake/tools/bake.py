"""Bake colour, roughness, normal and ambient occlusion maps from the materials of a model that has UVs.

blender -b --factory-startup --python-exit-code 1 -P bake.py -- --in model.blend --outdir maps
"""
import argparse
import json
import sys
from pathlib import Path

import bpy

MAPS = {"color": ("DIFFUSE", "sRGB"), "roughness": ("ROUGHNESS", "Non-Color"),
        "normal": ("NORMAL", "Non-Color"), "ao": ("AO", "Non-Color")}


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
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--maps", default="color,roughness,normal,ao")
    ap.add_argument("--samples", type=int, default=16)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    wanted = [m.strip() for m in a.maps.split(",") if m.strip()]
    bad = [m for m in wanted if m not in MAPS]
    if bad:
        raise SystemExit(f"unknown maps {bad}; choose from {list(MAPS)}")
    meshes = load(a.src)
    ready = [o for o in meshes if o.data.uv_layers and any(s.material for s in o.material_slots)]
    if not ready:
        raise SystemExit("needs at least one mesh with UVs and a material (run bfs-uv-unwrap first)")
    outdir = Path(a.outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    taken = [p for o in ready for m in wanted if (p := outdir / f"{bpy.path.clean_name(o.name)}_{m}.png").exists()]
    if taken:
        raise SystemExit(f"refusing to overwrite {taken[0]}")
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = a.samples
    bake = scene.render.bake
    bake.use_pass_direct = bake.use_pass_indirect = False
    bake.use_pass_color = True
    bake.margin = max(4, a.size // 128)
    files = []
    for obj in ready:
        bpy.ops.object.select_all(action="DESELECT")
        obj.hide_render = False
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        materials = [s.material for s in obj.material_slots if s.material]
        for m in materials:
            m.use_nodes = True
        for name in wanted:
            kind, space = MAPS[name]
            image = bpy.data.images.new(f"{obj.name}_{name}", a.size, a.size, alpha=False)
            image.colorspace_settings.name = space
            nodes = []
            for m in materials:
                node = m.node_tree.nodes.new("ShaderNodeTexImage")
                node.image = image
                m.node_tree.nodes.active = node
                nodes.append((m, node))
            bpy.ops.object.bake(type=kind)
            path = outdir / f"{bpy.path.clean_name(obj.name)}_{name}.png"
            image.filepath_raw = str(path)
            image.file_format = "PNG"
            image.save()
            for m, node in nodes:
                m.node_tree.nodes.remove(node)
            px = image.pixels[:]
            flat = max(px[0::4]) - min(px[0::4]) < 1e-3 and max(px[1::4]) - min(px[1::4]) < 1e-3
            files.append({"object": obj.name, "map": name, "file": str(path), "single_colour": flat})
    print("RESULT", json.dumps({"size": a.size, "maps": files}))


main()
