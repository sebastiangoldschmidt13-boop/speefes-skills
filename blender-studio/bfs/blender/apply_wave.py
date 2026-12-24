"""A travelling wave along a bone chain of ANY rig (a tail, a flag, a rope), headless.

blender -b --factory-startup --python apply_wave.py -- --blend <file> --wave <data/waves id>
        (--bones a,b,c | --prefix tail) [--suffix L] --out <shot.blend> [--frames 1,48] [--report <json>]

The bones are ordered from the root of the chain to its tip: as listed with --bones, or every bone named
<prefix>.<nn>[.<suffix>] sorted by number. Each is keyed on every frame (LINEAR) about the preset's armature axis by
bfs/wind.py's travelling wave. A bone that already has rotation keys is refused. Saved through bfs.saveguard under
projects only, never over a file.
"""

import json
import math
import re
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
from bfs import naming, paths, saveguard, wind  # noqa: E402

AXES = {"x": cl.AXIS_X, "y": cl.AXIS_Y, "z": cl.AXIS_Z}


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "wave": None, "bones": None, "prefix": None, "suffix": None, "out": None, "frames": None,
            "report": None}
    names = {"--" + k: k for k in opts}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in names or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {a}")
        opts[names[a]] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["wave"] or not opts["out"] or not (opts["bones"] or opts["prefix"]):
        raise SystemExit("--blend, --wave, --out and --bones or --prefix are required")
    return opts


def chain_bones(arm, opts):
    if opts["bones"]:
        names = [n for n in opts["bones"].split(",") if n]
    else:
        suffix = re.escape(opts["suffix"]) if opts["suffix"] else None
        rx = re.compile(rf"^{re.escape(opts['prefix'])}\.(\d+)" + (rf"\.{suffix}$" if suffix else "$"))
        found = [(int(m.group(1)), b.name) for b in arm.data.bones for m in [rx.match(b.name)] if m]
        names = [n for _, n in sorted(found)]
    missing = [n for n in names if n not in arm.data.bones]
    if missing or not names:
        raise SystemExit(f"chain bones not found: {missing or 'none matched the prefix'}")
    return names


def main():
    opts = parse_args()
    path = REPO / "data" / "waves" / f"{opts['wave']}.json"
    if not path.is_file():
        raise SystemExit(f"no wave preset {opts['wave']} in data\\waves")
    preset = wind.load(path, wind.WAVE_SCHEMA)
    out = Path(opts["out"])
    info = naming.classify(out.name, "shot-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out must be a shot file name like PILOT_SC01_SH010_anim_v008.blend, got {out.name}")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: waves are keyed on a copy, never saved into library\\")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)

    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    scene = bpy.context.scene
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("no armature in the file")
    arm = next((o for o in arms if o.get("bfs_character")), arms[0])
    names = chain_bones(arm, opts)
    a, b = (int(x) for x in opts["frames"].split(",")) if opts["frames"] else (scene.frame_start, scene.frame_end)
    frames = list(range(a, b + 1))
    fps = scene.render.fps / scene.render.fps_base
    if arm.animation_data is None:
        arm.animation_data_create()
    action = arm.animation_data.action
    if action is not None:
        keyed = {fc.data_path for fc in cl.fcurves_of(action)}
        clash = [n for n in names if f'pose.bones["{n}"].rotation_quaternion' in keyed]
        if clash:
            raise SystemExit(f"these bones already have rotation keys: {', '.join(clash)}")
    series = wind.wave_series(preset, len(names), len(frames), fps)
    axis = AXES[preset["axis"]]
    for name, values in zip(names, series):
        pb = arm.pose.bones[name]
        m3 = cl.rest3(pb)
        for f, deg in zip(frames, values):
            scene.frame_set(f)
            rot = Matrix.Rotation(math.radians(deg), 3, axis)
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
            pb.keyframe_insert("rotation_quaternion", frame=f)
    for fc in cl.fcurves_of(arm.animation_data.action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    scene.frame_start, scene.frame_end = a, b
    tip_travel = 0.0
    first = None
    for f in frames:
        scene.frame_set(f)
        tip = arm.matrix_world @ arm.pose.bones[names[-1]].tail
        first = first or tip.copy()
        tip_travel = max(tip_travel, (tip - first).length)
    scene.frame_set(a)
    saved = saveguard.safe_save_as(out)
    report = {"schema": "bfs.apply-wave.v1", "wave": preset["id"], "bones": names, "frames": [a, b],
              "peak_deg_per_bone": [round(max(abs(v) for v in s), 3) for s in series],
              "tip_travel_m": round(tip_travel, 4), "saved": str(saved)}
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_APPLY_WAVE_OK", json.dumps(report))


main()
