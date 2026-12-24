"""Key secondary motion (jiggle) on ANY armature: a damped spring on target bones that follows a driver bone, headless.

blender -b --factory-startup --python apply_jiggle.py -- --blend <shot-or-character.blend> --spec <spec.json>
        --out <PILOT_SC01_SH010_anim_v006.blend> [--report <report.json>]

The spec (schema bs.jiggle-spec.v1) names one driver bone and the targets to jiggle:

    {"schema": "bs.jiggle-spec.v1",
     "driver": {"bone": "head", "axis": "x"},
     "targets": [{"bone": "hair_tuft", "axis": "x", "preset": "hair-stiff-tuft", "gain": 1.0}]}

What it does, for every frame of the scene's range:
  1. reads the driver's motion from the file as it is keyed (the depsgraph, so constraints count), as the rotation
     about the ARMATURE axis named by `axis` (degrees; x = pitch, y = roll, z = yaw), relative to the rest pose;
  2. runs the spring (bfs/physics.py, the preset in data/jiggle) on that series;
  3. keys the target bone's rotation about the same armature axis to the spring's output (LINEAR keys, so the curve is
     exactly the spring's output at each frame).
The keys go into the file's own action (nothing is removed). A target bone must not already have rotation keys on the
same axis; the script refuses rather than add a second curve on top.

Nothing here knows about hair, capes or any character: any armature with the bones named in the spec works. Presets
are house choices, to be judged by eye. The result is saved through bfs.saveguard: projects only, never over a file,
never into library\\.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Matrix  # noqa: E402

import charlib as cl  # noqa: E402
from bfs import models, naming, paths, physics, saveguard, wind  # noqa: E402

AXES = {"x": cl.AXIS_X, "y": cl.AXIS_Y, "z": cl.AXIS_Z}
SPEC_SCHEMA = "bs.jiggle-spec.v1"
MIN_DRIVER_RANGE_DEG = 0.05      # a flatter driver gives a spring nothing to follow


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "spec": None, "out": None, "report": None}
    names = {"--blend": "blend", "--spec": "spec", "--out": "out", "--report": "report"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in names:
            raise SystemExit(f"unknown argument {a}")
        i += 1
        if i >= len(argv):
            raise SystemExit(f"{a} needs a value")
        opts[names[a]] = argv[i]
        i += 1
    if not opts["blend"] or not opts["spec"] or not opts["out"]:
        raise SystemExit("--blend, --spec and --out are required")
    return opts


def load_spec(path):
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    if spec.get("schema") != SPEC_SCHEMA:
        raise SystemExit(f"spec schema must be {SPEC_SCHEMA}")
    drv = spec.get("driver") or {}
    if not drv.get("wind") and (drv.get("axis") not in AXES or not drv.get("bone")):
        raise SystemExit("driver needs a bone and an axis of x, y or z, or a wind preset: {\"wind\": \"breeze\"}")
    targets = spec.get("targets") or []
    if not targets:
        raise SystemExit("the spec has no targets")
    for t in targets:
        if t.get("axis") not in AXES or not t.get("bone"):
            raise SystemExit(f"target {t} needs a bone and an axis of x, y or z")
        if drv.get("bone") and t["bone"] == drv["bone"]:
            raise SystemExit("a target cannot be the driver")
    return spec


def find_rig():
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("no armature in the file")
    return next((o for o in arms if o.get("bfs_character")), arms[0])


def arm_space_angles(arm, bone, frame_numbers):
    """Per frame, the bone's rotation relative to rest, as (x, y, z) Euler degrees about armature axes."""
    rest3 = arm.data.bones[bone].matrix_local.to_3x3()
    out = []
    for f in frame_numbers:
        bpy.context.scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        ev = arm.evaluated_get(dg)
        pose3 = ev.pose.bones[bone].matrix.to_3x3()
        delta = arm.matrix_world.to_3x3() @ pose3 @ rest3.inverted() @ arm.matrix_world.to_3x3().inverted()
        e = delta.to_euler("XYZ")
        out.append(tuple(math.degrees(c) for c in (e.x, e.y, e.z)))
    return out


def has_rotation_key(action, bone):
    """True if the bone already has rotation curves (the quaternion's four components are all keyed together)."""
    if action is None:
        return False
    path = f'pose.bones["{bone}"].rotation_quaternion'
    return any(fc.data_path == path for fc in cl.fcurves_of(action))


def key_axis_rotation(pbone, axis_name, degrees, frame):
    """One key for a rotation of `degrees` about an armature axis (the same convention as apply_clip.py)."""
    m3 = cl.rest3(pbone)
    rot = Matrix.Rotation(math.radians(degrees), 3, AXES[axis_name])
    pbone.rotation_mode = "QUATERNION"
    pbone.rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
    pbone.keyframe_insert("rotation_quaternion", frame=frame)


def main():
    opts = parse_args()
    opts["blend"] = models.resolve(str(opts["blend"]), "acting")
    spec = load_spec(opts["spec"])
    out = Path(opts["out"])
    info = naming.classify(out.name, "shot-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out must be a shot file name like PILOT_SC01_SH010_anim_v006.blend, got {out.name}")
    lib = paths.library_dir().resolve()
    if lib in out.resolve().parents:
        raise SystemExit("refused: jiggle is keyed on a copy, never saved into library\\")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)

    presets = []
    for t in spec["targets"]:
        pid = t.get("preset", "hair-soft")
        path = paths.repo_root() / "data" / "jiggle" / f"{pid}.json"
        if not path.is_file():
            raise SystemExit(f"no jiggle preset {pid} in data\\jiggle")
        presets.append(physics.load_preset(path))

    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    arm = find_rig()
    if arm.animation_data is None:
        arm.animation_data_create()
    frames = list(range(scene.frame_start, scene.frame_end + 1))
    drv = spec["driver"]

    # 1. the driver: a wind preset's sway, or a bone as it is keyed now (read before any target is keyed, so the
    # targets cannot feed back into it)
    if drv.get("wind"):
        wind_path = paths.repo_root() / "data" / "wind" / f"{drv['wind']}.json"
        if not wind_path.is_file():
            raise SystemExit(f"no wind preset {drv['wind']} in data\\wind")
        driver_name = f"wind {drv['wind']}"
        driver_series = wind.sway_series(wind.load(wind_path, wind.WIND_SCHEMA), len(frames), fps,
                                         seed=int(drv.get("seed", 1)))
    else:
        driver_name = f"{drv['bone']} about {drv['axis']}"
        axis_i = "xyz".index(drv["axis"])
        driver_series = [a[axis_i] for a in arm_space_angles(arm, drv["bone"], frames)]
    if max(driver_series) - min(driver_series) < MIN_DRIVER_RANGE_DEG:
        raise SystemExit(f"driver {driver_name} does not change (range "
                         f"{max(driver_series) - min(driver_series):.4f} deg): a spring only reacts to change. "
                         "Pick a driver that moves. Nothing was saved.")

    # 2 and 3. spring each target and key it
    action = arm.animation_data.action
    done = []
    for t, preset in zip(spec["targets"], presets):
        tb = t["bone"]
        if tb not in arm.pose.bones:
            raise SystemExit(f"target bone {tb} is not in the armature")
        if has_rotation_key(action, tb):
            raise SystemExit(f"target {tb} already has rotation keys; refusing to add a second curve on top")
        gain = float(t.get("gain", preset["gain"]))
        response = physics.follow(driver_series, fps, preset["freq_hz"], preset["zeta"], gain=gain,
                                  limit_deg=preset["limit_deg"])
        for f, deg in zip(frames, response):
            scene.frame_set(f)
            key_axis_rotation(arm.pose.bones[tb], t["axis"], deg, f)
        peak_deg, peak_i = physics.peak(response)
        done.append({"bone": tb, "axis": t["axis"], "preset": preset["id"], "gain": gain,
                     "freq_hz": preset["freq_hz"], "zeta": preset["zeta"], "limit_deg": preset["limit_deg"],
                     "keys": len(frames), "peak_deg": round(peak_deg, 3), "peak_frame": frames[peak_i],
                     "clamped_frames": sum(1 for v in response if abs(abs(v) - float(preset["limit_deg"])) < 1e-6)})

    # make the new keys LINEAR, so each curve is the spring's own output
    if arm.animation_data.action is not None:
        for fc in cl.fcurves_of(arm.animation_data.action):
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"

    scene.frame_set(frames[0])
    saved = saveguard.safe_save_as(out)
    report = {
        "schema": "bfs.apply-jiggle.v1", "source_blend": str(opts["blend"]), "spec": spec,
        "saved": str(saved), "fps": fps, "frames": [frames[0], frames[-1]],
        "driver_deg_min": round(min(driver_series), 3), "driver_deg_max": round(max(driver_series), 3),
        "targets": done,
    }
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_APPLY_JIGGLE_OK", json.dumps({"saved": report["saved"], "targets": done}))


main()
