"""Drop a sheet of cloth over an object, simulate it and keep the settled shape as a mesh.

blender -b --factory-startup --python-exit-code 1 -P drape.py -- --out draped.blend --frames 60
Without --in it drapes over a sphere, to try the settings.
"""
import argparse
import json
import sys
from pathlib import Path

import bpy


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src")
    ap.add_argument("--over", help="name of the object to drape over")
    ap.add_argument("--out", required=True)
    ap.add_argument("--cuts", type=int, default=60)
    ap.add_argument("--frames", type=int, default=60)
    ap.add_argument("--stiffness", type=float, default=15.0, help="about 5 is silk, 40 is canvas")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    out = Path(a.out).resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    if a.src:
        bpy.ops.wm.open_mainfile(filepath=str(Path(a.src).resolve()))
        target = bpy.data.objects.get(a.over or "")
        if not target or target.type != "MESH":
            raise SystemExit("--over must name a mesh object in the file")
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0)
        target = bpy.context.object
        target.name = "Target"
    corners = [target.matrix_world @ __import__("mathutils").Vector(c) for c in target.bound_box]
    top = max(c.z for c in corners)
    centre = [(min(c[i] for c in corners) + max(c[i] for c in corners)) / 2 for i in range(2)]
    width = max(max(c[i] for c in corners) - min(c[i] for c in corners) for i in range(2))
    target.modifiers.new("collide", "COLLISION")
    target.collision.thickness_outer = width * 0.01
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=a.cuts, y_subdivisions=a.cuts, size=width * 1.6,
                                    location=(centre[0], centre[1], top + width * 0.05))
    cloth = bpy.context.object
    cloth.name = "Cloth"
    mod = cloth.modifiers.new("cloth", "CLOTH")
    s = mod.settings
    s.quality = 8
    s.tension_stiffness = s.compression_stiffness = a.stiffness
    s.bending_stiffness = a.stiffness / 30
    mod.collision_settings.distance_min = width * 0.008
    mod.collision_settings.use_self_collision = True
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, a.frames
    mod.point_cache.frame_start, mod.point_cache.frame_end = 1, a.frames
    for frame in range(1, a.frames + 1):
        scene.frame_set(frame)
    bpy.context.view_layer.objects.active = cloth
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.shade_smooth()
    zs = [(cloth.matrix_world @ v.co).z for v in cloth.data.vertices]
    if max(zs) - min(zs) < width * 0.05:
        raise SystemExit("the cloth did not move: raise --frames")
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out))
    print("RESULT", json.dumps({"saved": str(out), "vertices": len(zs), "fell": round(top + width * 0.05 - min(zs), 3)}))


main()
