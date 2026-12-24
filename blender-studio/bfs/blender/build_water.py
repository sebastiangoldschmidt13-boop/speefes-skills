"""Build a moving water surface (Blender's Ocean modifier) as a scenery .blend, headless.

blender -b --factory-startup --python build_water.py -- --preset <data/water id> --out <projects\\...water.blend>
        [--frames 48] [--fps 24] [--level 0.0] [--report <json>]

One object, "water", with the Ocean modifier generating the surface; its time is keyed linearly over the frames so the
waves move. A dark water material (data colour, low roughness). Reflection shows only the stage's world colour. Saved
through bfs.saveguard under projects only, never over a file. Use it as stage "scenery".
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

from bfs import paths, saveguard, wind  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"preset": None, "out": None, "frames": "48", "fps": "24", "level": "0.0", "report": None}
    names = {"--" + k: k for k in opts}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in names or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {a}")
        opts[names[a]] = argv[i + 1]
        i += 2
    if not opts["preset"] or not opts["out"]:
        raise SystemExit("--preset and --out are required")
    return opts


def main():
    opts = parse_args()
    path = REPO / "data" / "water" / f"{opts['preset']}.json"
    if not path.is_file():
        raise SystemExit(f"no water preset {opts['preset']} in data\\water")
    p = wind.load(path, wind.WATER_SCHEMA)
    out = Path(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: water is built under projects, not into library\\")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)
    frames, fps, level = int(opts["frames"]), float(opts["fps"]), float(opts["level"])

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = int(fps)
    scene.frame_start, scene.frame_end = 1, frames
    mesh = bpy.data.meshes.new("water")
    obj = bpy.data.objects.new("water", mesh)
    scene.collection.objects.link(obj)
    obj.location = (0.0, 0.0, level)
    mod = obj.modifiers.new("Ocean", "OCEAN")
    mod.geometry_mode = "GENERATE"
    mod.resolution = int(p["resolution"])
    mod.spatial_size = int(p["size_m"])
    mod.wave_scale = p["wave_scale"]
    mod.choppiness = p["choppiness"]
    mod.wind_velocity = p["wind_velocity"]
    for f in (1, frames):
        mod.time = p["time_rate"] * (f - 1) / fps
        mod.keyframe_insert("time", frame=f)
    action = obj.animation_data.action
    from charlib import fcurves_of  # the helper works on any action

    for fc in fcurves_of(action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    mat = bpy.data.materials.new("water")
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*p["colour"], 1.0)
    bsdf.inputs["Roughness"].default_value = 0.08
    bsdf.inputs["IOR"].default_value = 1.33
    mesh.materials.append(mat)

    def extent(frame):
        scene.frame_set(frame)
        ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        me = ev.to_mesh()
        pts = [ev.matrix_world @ v.co for v in me.vertices]
        ev.to_mesh_clear()
        return pts

    first, mid = extent(1), extent(max(1, frames // 2))
    xs = [v.x for v in first]
    ys = [v.y for v in first]
    zs = [v.z for v in first]
    moved = max(abs(a.z - b.z) for a, b in zip(first, mid))
    scene.frame_set(1)
    saved = saveguard.safe_save_as(out)
    report = {"schema": "bfs.water.v1", "preset": p["id"], "vertices": len(first),
              "x_range_m": [round(min(xs), 2), round(max(xs), 2)], "y_range_m": [round(min(ys), 2), round(max(ys), 2)],
              "z_range_m": [round(min(zs), 3), round(max(zs), 3)], "surface_moved_m_by_mid": round(moved, 3),
              "saved": str(saved)}
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_WATER_OK", json.dumps(report))


main()
