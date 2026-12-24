"""Light a model and render one full turn as an MP4.

blender -b --factory-startup --python-exit-code 1 -P turntable.py -- --in model.glb --out turn.mp4 --frames 72
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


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
    ap.add_argument("--frames", type=int, default=72)
    ap.add_argument("--size", type=int, default=720)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--samples", type=int, default=32)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    out = Path(a.out).resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    meshes = load(a.src)
    if not meshes:
        raise SystemExit("no mesh in the file")
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    mid = Vector([(min(p[i] for p in pts) + max(p[i] for p in pts)) / 2 for i in range(3)])
    radius = max((p - mid).length for p in pts)
    pivot = bpy.data.objects.new("pivot", None)
    pivot.location = mid
    scene.collection.objects.link(pivot)
    cam = bpy.data.objects.new("turn_cam", bpy.data.cameras.new("turn_cam"))
    cam.data.lens = 85
    scene.collection.objects.link(cam)
    cam.parent = pivot
    cam.location = Vector((0, -1, 0.35)).normalized() * radius * 5.2
    cam.rotation_euler = (-cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    for angle, height, power in ((-45, 1.2, 60), (60, 0.4, 25), (180, 1.0, 80)):
        light = bpy.data.lights.new("turn_light", "AREA")
        light.energy, light.size = power * radius * radius, radius * 2
        lo = bpy.data.objects.new("turn_light", light)
        scene.collection.objects.link(lo)
        lo.parent = pivot
        r = math.radians(angle)
        lo.location = Vector((math.sin(r), -math.cos(r), height)) * radius * 3
        lo.rotation_euler = (-lo.location).to_track_quat("-Z", "Y").to_euler()
    world = bpy.data.worlds.new("turn_world")
    world.use_nodes = True
    back = world.node_tree.nodes["Background"]
    back.inputs[0].default_value = (0.012, 0.016, 0.024, 1)
    scene.world = world
    scene.frame_start, scene.frame_end = 1, a.frames
    for frame in (1, a.frames + 1):
        pivot.rotation_euler.z = math.tau * (frame - 1) / a.frames
        pivot.keyframe_insert("rotation_euler", index=2, frame=frame)
    for layer in pivot.animation_data.action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for key in curve.keyframe_points:
                        key.interpolation = "LINEAR"
    scene.render.engine = "CYCLES"
    scene.cycles.samples = a.samples
    scene.cycles.use_denoising = True
    scene.render.resolution_x = scene.render.resolution_y = a.size
    scene.render.fps = a.fps
    scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.use_file_extension = False
    scene.render.filepath = str(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.render.render(animation=True)
    if not out.exists() or out.stat().st_size < 1000:
        raise SystemExit("no video was written")
    print("RESULT", json.dumps({"saved": str(out), "frames": a.frames, "seconds": round(a.frames / a.fps, 2)}))


main()
