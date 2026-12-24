"""Key a character from the voice lab's JSON curves, headless.

blender -b --factory-startup --python apply_curves.py -- --blend <character.blend> --out <shot.blend>
        [--mouth <mouth.json>] [--idle <idle.json>] [--start-frame 1] [--jaw-max-deg 22]
        [--max-jaw-deg 8] [--breath-deg 1.0] [--report <report.json>]

--jaw-max-deg  the angle that jaw_open = 1.0 asks for (default 22).
--max-jaw-deg  a hard ceiling on every jaw angle (default 8, bfs.curves.DEFAULT_MAX_JAW_DEG). No curve and no
               --jaw-max-deg can open the jaw past it. The scale is lowered to the ceiling, so the shape of the
               mouth curve is kept. Why 8: on the blocky head 21 degrees pulled the lower head block 0.15 m
               away from the skull (PILOT_SC01_SH010_anim_v001, frame 8); 8 degrees opens it 0.03 m.

What gets keyed (all maths is in bfs.curves, pure Python, unit tested):
  mouth jaw_open  -> a `mouth_open` shape key if the mesh has one, else the `jaw` bone.
                     The blocky base (CHR-001 v003 and later) has the key: it lowers the bottom edge of a mouth strip on
                     the front face of its one-piece head; value 1.0 = bfs.curves.MOUTH_OPEN_H_M, the top edge and the
                     head never move, and the `jaw` bone is not keyed. The jaw-degree ceiling below still scales the curve
                     (value = jaw_open), so only a ceiling of 0 keeps the strip closed.
  idle yaw, pitch -> the `head` bone (yaw positive = left, pitch positive = up)
  idle breath     -> a small `chest` rotation
  idle blinks     -> a shape key whose name contains `blink`, when the mesh has one
The walk action of the library file is kept (fake user); the keys go in a new action named `talk`.
The result is saved to --out through bfs.saveguard (projects or library only, never over a file).
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bpy  # noqa: E402
from mathutils import Matrix  # noqa: E402

import charlib as cl  # noqa: E402
from bfs import curves, naming, saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "out": None, "mouth": None, "idle": None, "start_frame": 1,
            "jaw_max_deg": 22.0, "max_jaw_deg": float(curves.DEFAULT_MAX_JAW_DEG), "breath_deg": 1.0, "report": None}
    names = {"--blend": "blend", "--out": "out", "--mouth": "mouth", "--idle": "idle",
             "--start-frame": "start_frame", "--jaw-max-deg": "jaw_max_deg", "--max-jaw-deg": "max_jaw_deg",
             "--breath-deg": "breath_deg", "--report": "report"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in names:
            raise SystemExit(f"unknown argument {a}")
        i += 1
        key = names[a]
        opts[key] = type(opts[key])(argv[i]) if isinstance(opts[key], (int, float)) else argv[i]
        i += 1
    if not opts["blend"] or not opts["out"]:
        raise SystemExit("--blend and --out are required")
    if not opts["mouth"] and not opts["idle"]:
        raise SystemExit("give --mouth, --idle or both")
    if opts["max_jaw_deg"] < 0:
        raise SystemExit("--max-jaw-deg must be 0 or more")
    return opts


def vertex_group_of(mesh):
    """{vertex index: name of the group with the largest weight}."""
    names = {i: g.name for i, g in enumerate(mesh.vertex_groups)}
    return {v.index: names[max(v.groups, key=lambda g: g.weight).group] for v in mesh.data.vertices if v.groups}


def jaw_gap_m(mesh, owner, frame):
    """Vertical distance at `frame`, in metres, from the lowest vertex on the `head` bone to the highest vertex in
    the front half of the `jaw` bone. Only the CHANGE between two frames means anything (the head group may
    include a mouth interior that hangs below the skull): growth = jaw_gap_m(peak) - jaw_gap_m(start) is how far
    the front-top edge of the jaw has dropped away from the head. None when there is no head or no jaw group."""
    head = [i for i, n in owner.items() if n == "head"]
    jaw = [i for i, n in owner.items() if n == "jaw"]
    if not head or not jaw:
        return None
    pos = cl.eval_positions(mesh, frame)
    mid_y = (min(pos[i].y for i in jaw) + max(pos[i].y for i in jaw)) / 2.0
    front = [i for i in jaw if pos[i].y < mid_y]
    return min(pos[i].z for i in head) - max(pos[i].z for i in front)


def sample(keys, frame):
    """Linear value of a [(frame, value)] list at `frame` (held outside the range)."""
    if not keys:
        return 0.0
    if frame <= keys[0][0]:
        return keys[0][1]
    for (f0, v0), (f1, v1) in zip(keys, keys[1:]):
        if f0 <= frame <= f1:
            return v0 if f1 == f0 else v0 + (v1 - v0) * (frame - f0) / (f1 - f0)
    return keys[-1][1]


def rot_key(pbone, axes_angles, frame):
    """Key a pose bone with the product of rotations about armature axes: [(axis, radians), ...]."""
    m3 = cl.rest3(pbone)
    rot = Matrix.Identity(3)
    for axis, ang in axes_angles:
        rot = rot @ Matrix.Rotation(ang, 3, axis)
    pbone.rotation_mode = "QUATERNION"
    pbone.rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
    pbone.keyframe_insert("rotation_quaternion", frame=frame)


def find_rig():
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("no armature in the file")
    arm = next((o for o in arms if o.get("bfs_character")), arms[0])
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.parent == arm]
    return arm, (meshes[0] if meshes else None)


def main():
    opts = parse_args()
    out = Path(opts["out"])
    info = naming.classify(out.name, "shot-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out must be a shot file name like IKF_SC01_SH010_anim_v001.blend, got {out.name}")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)

    mouth = curves.load_json(opts["mouth"]) if opts["mouth"] else None
    idle = curves.load_json(opts["idle"]) if opts["idle"] else None

    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    scene = bpy.context.scene
    scene_fps = scene.render.fps / scene.render.fps_base
    start = int(opts["start_frame"])
    max_jaw = opts["max_jaw_deg"]
    jaw_scale = curves.effective_jaw_max(opts["jaw_max_deg"], max_jaw)   # degrees that jaw_open = 1.0 maps to
    plan = curves.plan(mouth, idle, scene_fps=scene_fps, start_frame=start,
                       jaw_max_deg=opts["jaw_max_deg"], breath_deg=opts["breath_deg"], max_jaw_deg=max_jaw)

    arm, mesh = find_rig()
    cl.reset_pose(arm)
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = None
    pb = arm.pose.bones
    rad = math.radians
    done = {"jaw_keys": 0, "head_keys": 0, "breath_keys": 0, "blink_keys": 0,
            "jaw_driver": None, "blink_driver": None, "skipped": []}

    # keying with the first bone key creates the new action
    keys = mesh.data.shape_keys.key_blocks if mesh and mesh.data.shape_keys else None
    mouth_key = keys.get("mouth_open") if keys else None
    if plan["jaw"]:
        if mouth_key is not None:
            done["jaw_driver"] = "shape key mouth_open"
            for f, deg in plan["jaw"]:
                mouth_key.value = deg / jaw_scale if jaw_scale > 0 else 0.0   # 1.0 = the ceiling
                mouth_key.keyframe_insert("value", frame=f)
        elif "jaw" in pb:
            done["jaw_driver"] = "jaw bone"
            for f, deg in plan["jaw"]:
                rot_key(pb["jaw"], [(cl.AXIS_X, rad(min(deg, max_jaw)))], f)   # plan already caps; belt and braces
        else:
            done["skipped"].append("no jaw bone and no mouth_open shape key")
        done["jaw_keys"] = len(plan["jaw"])

    head_frames = sorted({f for f, _ in plan["head_yaw"]} | {f for f, _ in plan["head_pitch"]})
    if head_frames and "head" in pb:
        for f in head_frames:
            yaw = rad(sample(plan["head_yaw"], f))
            pitch = rad(sample(plan["head_pitch"], f))
            rot_key(pb["head"], [(cl.AXIS_Z, yaw), (cl.AXIS_X, -pitch)], f)
        done["head_keys"] = len(head_frames)

    if plan["breath"] and "chest" in pb:
        for f, deg in plan["breath"]:
            rot_key(pb["chest"], [(cl.AXIS_X, -rad(deg))], f)
        done["breath_keys"] = len(plan["breath"])

    blink_key = None
    if keys:
        blink_key = next((k for k in keys if "blink" in k.name.lower()), None)
    if plan["blink"]:
        if blink_key is not None:
            done["blink_driver"] = f"shape key {blink_key.name}"
            for f, v in plan["blink"]:
                blink_key.value = v
                blink_key.keyframe_insert("value", frame=f)
            done["blink_keys"] = len(plan["blink"])
        else:
            done["skipped"].append("idle has blinks but the mesh has no blink shape key")

    if arm.animation_data and arm.animation_data.action:
        arm.animation_data.action.name = f"{arm.get('bfs_character', 'rig')}_talk"
    key_data = mesh.data.shape_keys if mesh is not None else None
    key_action = key_data.animation_data.action if key_data is not None and key_data.animation_data else None
    if key_action is not None:      # shape key values (mouth_open, blink) are keyed on the Key datablock, not the armature
        key_action.name = f"{arm.get('bfs_character', 'rig')}_talk_shapekeys"
    for k in (mouth_key, blink_key):   # leave the shape key sliders closed at the last key
        if k is not None:
            k.value = 0.0
    scene.frame_start = start
    scene.frame_end = max(plan["end_frame"], start + 1)
    scene.frame_set(start)

    proof = {}
    if plan["jaw"]:
        peak = max(plan["jaw"], key=lambda kv: kv[1])
        scene.frame_set(peak[0])
        proof["jaw_peak_frame"] = peak[0]
        proof["jaw_peak_key_deg"] = round(peak[1], 2)
        proof["max_jaw_deg"] = max_jaw
        proof["jaw_scale_deg_effective"] = round(jaw_scale, 3)
        if mouth_key is not None:
            value_at_peak = mouth_key.value
            proof["mouth_open_value_at_peak"] = round(value_at_peak, 3)
            if mesh is not None and mesh.get("bfs_mouth_strip_verts"):
                # mouth strip (blocky base): measured on the evaluated mesh, so it is what a render would show
                strip_idx = set(mesh["bfs_mouth_strip_verts"])
                pos0 = cl.eval_positions(mesh, start)
                pos1 = cl.eval_positions(mesh, peak[0])
                m0, m1 = cl.strip_measure(mesh, pos0), cl.strip_measure(mesh, pos1)
                proof["mouth_strip_height_m_at_start"] = round(m0["height"], 5)
                proof["mouth_strip_height_m_at_peak"] = round(m1["height"], 5)
                proof["mouth_strip_height_m_expected_at_peak"] = round(curves.mouth_strip_height_m(value_at_peak), 5)
                proof["mouth_strip_top_shift_m_at_peak"] = round(abs(m1["top_z"] - m0["top_z"]), 6)
                if plan["head_yaw"] or plan["head_pitch"] or plan["breath"]:
                    proof["head_block_max_shift_m_at_peak"] = None      # head or chest keys are on: the head moves on purpose
                else:
                    owner = vertex_group_of(mesh)
                    head_verts = [i for i, n in owner.items() if n == "head" and i not in strip_idx]
                    proof["head_block_vertices"] = len(head_verts)
                    proof["head_block_max_shift_m_at_peak"] = round(
                        max(((pos1[i] - pos0[i]).length for i in head_verts), default=0.0), 7)
        elif "jaw" in pb:
            proof["jaw_bone_angle_deg_at_peak"] = round(math.degrees(pb["jaw"].rotation_quaternion.angle), 2)
            if mesh is not None:
                owner = vertex_group_of(mesh)
                g_peak = jaw_gap_m(mesh, owner, peak[0])
                g_start = jaw_gap_m(mesh, owner, start)
                if g_peak is not None and g_start is not None:
                    proof["jaw_gap_growth_m_at_peak"] = round(g_peak - g_start, 4)
        scene.frame_set(start)
    if plan["blink"] and blink_key is not None:
        f_closed = max(plan["blink"], key=lambda kv: kv[1])[0]
        scene.frame_set(f_closed)
        proof["blink_closed_frame"] = f_closed
        proof["blink_value_at_closed_frame"] = round(blink_key.value, 3)
        scene.frame_set(start)
    if mesh is not None and (plan["jaw"] or plan["head_yaw"]):
        mid = (start + scene.frame_end) // 2
        a = cl.eval_positions(mesh, start)
        b = cl.eval_positions(mesh, mid)
        proof["max_vertex_shift_start_to_mid_m"] = round(max((p - q).length for p, q in zip(a, b)), 4)
        scene.frame_set(start)

    saved = saveguard.safe_save_as(out)
    report = {
        "schema": "bfs.apply-curves.v1",
        "source_blend": str(opts["blend"]), "saved": str(saved), "scene_fps": scene_fps,
        "start_frame": start, "end_frame": scene.frame_end,
        "jaw_max_deg_requested": opts["jaw_max_deg"], "max_jaw_deg_ceiling": max_jaw,
        "action": arm.animation_data.action.name if arm.animation_data and arm.animation_data.action else None,
        "fcurves": len(cl.fcurves_of(arm.animation_data.action)) if arm.animation_data and arm.animation_data.action else 0,
        "shape_key_action": key_action.name if key_action is not None else None,
        "shape_key_fcurves": len(cl.fcurves_of(key_action)) if key_action is not None else 0,
        **done, **proof,
    }
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_APPLY_CURVES_OK", json.dumps(report))


main()
