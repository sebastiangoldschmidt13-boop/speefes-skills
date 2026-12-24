"""Render frames of a built take scene to JPEG, headless. It only reads the scene file.

blender -b --factory-startup --python take_render.py -- --scene <scene.blend> --out <renders\\...> --preset
        preview|final [--frames 1,2,3]

"final" is Cycles on the graphics card with denoising; "preview" is Eevee, small and fast. Frames already there are
skipped, so a stopped render goes on where it ended. It stops before the disk would drop under 3 GB free.
"""

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
import groom_mesh  # noqa: E402

from bfs import paths, take  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"scene": None, "out": None, "preset": None, "frames": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["scene"] or not opts["out"] or opts["preset"] not in take.PRESETS:
        raise SystemExit("--scene, --out and --preset preview|check|final are required")
    return opts


def use_cycles(scene, samples) -> str:
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    device = "none"
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        found = [d for d in prefs.devices if d.type == kind]
        if found:
            for d in prefs.devices:
                d.use = d.type == kind
            device = f"{kind}: {found[0].name}"
            break
    if device == "none":
        raise SystemExit("no graphics card found for Cycles; render the preview preset instead")
    cycles = scene.cycles
    cycles.device = "GPU"
    cycles.samples = samples
    cycles.use_adaptive_sampling = True
    cycles.adaptive_threshold = 0.015
    cycles.use_denoising = True
    for name, value in (("denoiser", "OPENIMAGEDENOISE"), ("denoising_use_gpu", True), ("max_bounces", 6),
                        ("diffuse_bounces", 3), ("glossy_bounces", 4), ("transparent_max_bounces", 24),
                        ("sample_clamp_indirect", 6.0), ("caustics_reflective", False),
                        ("caustics_refractive", False)):
        if hasattr(cycles, name):
            setattr(cycles, name, value)
    return device


def use_eevee(scene, samples) -> str:
    engines = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    scene.render.engine = next(e for e in engines if "EEVEE" in e)
    scene.eevee.taa_render_samples = samples
    for name, value in (("use_raytracing", True), ("use_shadows", True)):
        if hasattr(scene.eevee, name):
            setattr(scene.eevee, name, value)
    return "eevee"


def main():
    opts = parse_args()
    preset = take.PRESETS[opts["preset"]]
    out = Path(opts["out"]).resolve()
    if (paths.repo_root() / "renders").resolve() not in out.parents:
        raise SystemExit("--out is a folder under renders\\")
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(Path(opts["scene"]).resolve()))
    scene = bpy.context.scene
    info = json.loads(scene["bfs_take"])
    device = use_cycles(scene, preset["samples"]) if preset["engine"] == "cycles" else use_eevee(scene,
                                                                                                  preset["samples"])
    width, height = info["resolution"]
    scale = preset["scale"]
    scene.render.resolution_x, scene.render.resolution_y = (int(round(width * scale / 2)) * 2,
                                                            int(round(height * scale / 2)) * 2)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.quality = preset["quality"]
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = float(info.get("shutter", 0.4))
    scene.render.use_persistent_data = True
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = float(info.get("exposure", 0.0))
    wanted = [int(v) for v in opts["frames"].split(",")] if opts["frames"] else list(range(1, scene.frame_end + 1))
    times = []
    for number, frame in enumerate(wanted):
        path = out / f"frame_{frame:04d}.jpg"
        if path.exists():
            continue
        if number % 20 == 0 and take.free_gb(out) < take.FREE_FLOOR_GB + 0.05:
            raise SystemExit(f"stopped: only {take.free_gb(out):.2f} GB free")
        started = time.time()
        scene.frame_set(frame)
        groom_mesh.apply_frame(scene, frame)          # simulated real hair has no keyframes of its own
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        times.append(time.time() - started)
        print(f"BFS_FRAME {frame} {times[-1]:.2f}s", flush=True)
    average = sum(times[1:]) / max(1, len(times) - 1) if len(times) > 1 else (times[0] if times else 0.0)
    print("BFS_TAKE_RENDER_OK", json.dumps({"frames": len(times), "device": device, "seconds_a_frame":
                                            round(average, 2), "total_s": round(sum(times), 1)}))


if __name__ == "__main__":
    main()
