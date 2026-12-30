"""Key a face-rig character from a bs.face.v1 bundle (gaze + blink + mouth), headless.

blender -b --factory-startup --python apply_face.py -- --blend <character.blend> --face <face.json>
        --out <PILOT_SC01_SH010_anim_v005.blend> [--start-frame 1] [--gaze-scale 1.0] [--mouth-scale 1.0]
        [--clip <clip.json>[@start_frame]]... [--clip-minimal 1.0] [--report <report.json>]

--clip        a bs.anim-clip.v1 body clip (data\animations\\), keyed into the SAME action as the face, so the face and the
              body play together. Repeat it for more clips. "@n" starts the clip n frames after --start-frame. Keys past
              the end of the shot are not written. Same maths as apply_clip.py (bfs.clips.bone_plan). apply_clip.py cannot
              be run on this file afterwards: it replaces the action.
--clip-minimal  amplitude for every --clip, 0 to 1 (default 1.0, the clip's own movement).

The character must have the face rig (build_character.py --face-rig): bones eye_L, eye_R, lid_L, lid_R. All the maths is
in bfs/face.py (pure Python, unit tested); this script only turns the planned keys into Blender keyframes.

What gets keyed (every key LINEAR, so the curves are exactly what the JSON says, with no overshoot):
  gaze   -> eye_L and eye_R rotation (yaw about Z, pitch about X, bfs.face.gaze_rotation). Scaled by --gaze-scale and
            capped at +-4 / +-2 degrees (bfs.face.GAZE_YAW_MAX_DEG, GAZE_PITCH_MAX_DEG).
  blink  -> lid_L and lid_R scale along the bone: lid_scale 0 = the thin rest lid (eye open), 1 = the lid covers the eye
            (bfs.face.lid_bone_scale, closed scale read from the armature property bfs_lid_closed_scale).
  mouth  -> the `mouth_open` shape key (value = jaw_open * --mouth-scale, 0..1); if the mesh has no such key, the
            `jaw` bone with the same 8 degree ceiling as apply_curves.
  clips  -> the bones named in each --clip (rotation as one quaternion, Rz @ Ry @ Rx about armature axes, like apply_clip).
The keys land on the same scene frames: curve frame 0 is --start-frame, other fps are resampled by ratio.

The character's walk action is not kept as the active action; the new action is named <id>_face. The result is saved
to --out through bfs.saveguard: under the repo's `projects\\` only (never `library\\`), never over an existing file.
Measured facts about the result (how far the eyes really move, how much of the eye the lid covers, how far the eye
block stands in front of the face) are in the report, taken from the evaluated mesh frame by frame.
"""

import json
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import charlib as cl  # noqa: E402
from bfs import clips, curves, face, models, naming, paths, saveguard  # noqa: E402

AXES = {"X": cl.AXIS_X, "Y": cl.AXIS_Y, "Z": cl.AXIS_Z}
COVER_FRAC = 0.99      # a lid "covers the eye" at a frame when at least this share of the eye's height is under it


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "face": None, "out": None, "start_frame": 1, "gaze_scale": 1.0, "mouth_scale": 1.0, "report": None,
            "clips": [], "clip_minimal": 1.0}
    names = {"--blend": "blend", "--face": "face", "--out": "out", "--start-frame": "start_frame",
             "--gaze-scale": "gaze_scale", "--mouth-scale": "mouth_scale", "--report": "report",
             "--clip-minimal": "clip_minimal"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--clip":                      # repeatable: <clip.json> or <clip.json>@<start frame>
            if i + 1 >= len(argv):
                raise SystemExit("--clip needs a value")
            opts["clips"].append(argv[i + 1])
            i += 2
            continue
        if a not in names:
            raise SystemExit(f"unknown argument {a}")
        i += 1
        key = names[a]
        opts[key] = type(opts[key])(argv[i]) if isinstance(opts[key], (int, float)) else argv[i]
        i += 1
    if not opts["blend"] or not opts["face"] or not opts["out"]:
        raise SystemExit("--blend, --face and --out are required")
    if opts["gaze_scale"] < 0 or opts["mouth_scale"] < 0:
        raise SystemExit("--gaze-scale and --mouth-scale must be 0 or more")
    if not 0.0 <= opts["clip_minimal"] <= 1.0:
        raise SystemExit("--clip-minimal must be from 0 to 1")
    return opts


def refuse_library(out: Path):
    lib = os.path.normcase(str((paths.repo_root() / "library").resolve()))
    target = os.path.normcase(str(out.resolve()))
    if target == lib or target.startswith(lib + os.sep):
        raise SystemExit(f"refused: apply_face never writes into {lib}; use a projects\\ path")


def vertex_group_of(mesh):
    """{vertex index: name of the group with the largest weight}."""
    names = {i: g.name for i, g in enumerate(mesh.vertex_groups)}
    return {v.index: names[max(v.groups, key=lambda g: g.weight).group] for v in mesh.data.vertices if v.groups}


def find_rig():
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("no armature in the file")
    arm = next((o for o in arms if o.get("bfs_character")), arms[0])
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.parent == arm]
    return arm, (meshes[0] if meshes else None)


def rot_pose(pbone, axes_angles, frame):
    """Key a pose bone with the product of rotations about armature axes: [(axis name, radians), ...]."""
    m3 = cl.rest3(pbone)
    rot = Matrix.Identity(3)
    for axis, ang in axes_angles:
        rot = rot @ Matrix.Rotation(ang, 3, AXES[axis])
    pbone.rotation_mode = "QUATERNION"
    pbone.rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
    pbone.keyframe_insert("rotation_quaternion", frame=frame)


def key_clip_rot(pbone, deg, frame):
    """One quaternion for (rx, ry, rz) degrees about armature axes, composed Rz @ Ry @ Rx (as apply_clip.py)."""
    m3 = cl.rest3(pbone)
    rot = (Matrix.Rotation(math.radians(deg[2]), 3, cl.AXIS_Z)
           @ Matrix.Rotation(math.radians(deg[1]), 3, cl.AXIS_Y)
           @ Matrix.Rotation(math.radians(deg[0]), 3, cl.AXIS_X))
    pbone.rotation_mode = "QUATERNION"
    pbone.rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
    pbone.keyframe_insert("rotation_quaternion", frame=frame)


def key_clips(arm, specs, minimal, start, shot_end):
    """Key each body clip into this armature's action. A key after shot_end is not written: the shot length decides."""
    pb = arm.pose.bones
    report = []
    for spec in specs:
        path, offset = spec, 0
        if "@" in spec:
            path, _, at = spec.rpartition("@")
            offset = int(at)
        clip = clips.load_clip(path)
        plan = clips.bone_plan(clip, minimal)
        keyed, skipped, count, dropped = {}, [], 0, 0
        for bone, entry in plan.items():
            if bone not in pb:
                skipped.append(bone)
                continue
            kinds = []
            for f, deg in entry.get("rot", []):
                frame = start + offset + f
                if frame > shot_end:
                    dropped += 1
                    continue
                key_clip_rot(pb[bone], deg, frame)
                count += 1
                if "rot" not in kinds:
                    kinds.append("rot")
            for f, vec in entry.get("loc", []):
                frame = start + offset + f
                if frame > shot_end:
                    dropped += 1
                    continue
                cl.set_world_offset(pb[bone], Vector(vec))
                pb[bone].keyframe_insert("location", frame=frame)
                count += 1
                if "loc" not in kinds:
                    kinds.append("loc")
            if kinds:
                keyed[bone] = kinds
        report.append({"clip": clip["id"], "file": str(path), "start_frame": start + offset, "minimal": minimal,
                       "clip_minimal_movement": clip["minimal_movement"],
                       "effective_scale": clips.effective_scale(clip, minimal), "keyed": keyed,
                       "skipped_bones": skipped, "key_count": count, "keys_past_shot_end": dropped})
    return report


def make_linear(action):
    n = 0
    if action is None:
        return n
    for fc in cl.fcurves_of(action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
            n += 1
    return n


def zrange(pos, idx):
    zs = [pos[i].z for i in idx]
    return min(zs), max(zs)


def head_local_positions(arm, mesh, frame, bone="head"):
    """Mesh vertices in the head bone's own frame at this frame (world, then the inverse of the head's world matrix).
    The head and the eyes are rigid in that frame, so a nod moves nothing in it; only the gaze and the lids do."""
    bpy.context.scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    ev_arm = arm.evaluated_get(dg)
    inv = (ev_arm.matrix_world @ ev_arm.pose.bones[bone].matrix).inverted()
    ev = mesh.evaluated_get(dg)
    me = ev.to_mesh()
    pts = [inv @ (ev.matrix_world @ v.co) for v in me.vertices]
    ev.to_mesh_clear()
    return pts


def measure(mesh, arm, start, end, plan_info):
    """Per-frame facts from the evaluated mesh. Eye and lid vertices are found through their vertex groups."""
    owner = vertex_group_of(mesh)
    groups = {n: [i for i, g in owner.items() if g == n] for n in face.FACE_BONES}
    y_face = float(arm.get("bfs_face_plane_y_m", -0.225))
    # rest evaluation: the armature in REST position for one evaluation, then back to POSE
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    rest = cl.eval_positions(mesh, start)
    arm.data.pose_position = "POSE"
    bpy.context.view_layer.update()
    # The face the eyes sit on is the front of the head. The head and the eyes move as one rigid part (the eyes are
    # children of the head), so the margin is measured against the head's own front-most point in each frame. A fixed
    # plane would make a nod look like the eye sinking into or leaving the face.
    head_ids = [i for i, g in owner.items() if g == "head"]
    # "forward" for the head: the world -Y direction, expressed in the head bone's own axes at rest. Forward in the
    # head's frame does not change when the head moves, so dot(local, fwd) is the same whatever the nod is.
    rest_rot = arm.matrix_world.to_3x3() @ arm.data.bones["head"].matrix_local.to_3x3()
    fwd = rest_rot.transposed() @ Vector((0.0, -1.0, 0.0))
    rest_cx = {s: sum(rest[i].x for i in groups[f"eye_{s}"]) / len(groups[f"eye_{s}"]) for s in ("L", "R")}
    rest_cz = {s: sum(rest[i].z for i in groups[f"eye_{s}"]) / len(groups[f"eye_{s}"]) for s in ("L", "R")}
    rows = []
    for f in range(start, end + 1):
        pos = cl.eval_positions(mesh, f)
        local = head_local_positions(arm, mesh, f)
        row = {"frame": f}
        for s in ("L", "R"):
            eg = groups[f"eye_{s}"]
            lg = groups[f"lid_{s}"]
            ex = [pos[i].x for i in eg]
            ez = [pos[i].z for i in eg]
            eb, et = min(ez), max(ez)
            lb, lt = zrange(pos, lg)
            overlap = max(0.0, min(et, lt) - max(eb, lb))
            lx0, lx1 = min(pos[i].x for i in lg), max(pos[i].x for i in lg)
            ly_front = min(pos[i].y for i in lg)
            ey_front = min(pos[i].y for i in eg)
            row[s] = {
                "eye_dx_m": round(sum(ex) / len(ex) - rest_cx[s], 6),
                "eye_dz_m": round(sum(ez) / len(ez) - rest_cz[s], 6),
                "eye_proud_of_face_m": round(max(local[i].dot(fwd) for i in eg)
                                             - max(local[i].dot(fwd) for i in head_ids), 6),
                "lid_bottom_z_m": round(lb, 6), "lid_top_z_m": round(lt, 6),
                "eye_bottom_z_m": round(eb, 6), "eye_top_z_m": round(et, 6),
                "lid_cover_frac": round(overlap / (et - eb), 4),
                "lid_spans_eye_x": bool(lx0 <= min(ex) and lx1 >= max(ex)),
                "lid_in_front_of_eye_m": round(ey_front - ly_front, 6),
            }
        rows.append(row)
    cover = [r["frame"] for r in rows if min(r["L"]["lid_cover_frac"], r["R"]["lid_cover_frac"]) >= COVER_FRAC]
    summary = {
        "frames_measured": len(rows),
        "eye_dx_m_range": [min(r[s]["eye_dx_m"] for r in rows for s in "LR"), max(r[s]["eye_dx_m"] for r in rows for s in "LR")],
        "eye_dz_m_range": [min(r[s]["eye_dz_m"] for r in rows for s in "LR"), max(r[s]["eye_dz_m"] for r in rows for s in "LR")],
        "eye_proud_of_face_min_m": min(r[s]["eye_proud_of_face_m"] for r in rows for s in "LR"),
        "eye_proud_of_face_max_m": max(r[s]["eye_proud_of_face_m"] for r in rows for s in "LR"),
        "head_vertices": len(head_ids),
        "head_front_forward_m": round(max(head_local_positions(arm, mesh, start)[i].dot(fwd) for i in head_ids), 6),
        "lid_in_front_of_eye_min_m": min(r[s]["lid_in_front_of_eye_m"] for r in rows for s in "LR"),
        "lid_in_front_of_eye_min_m_when_closed": min(
            (r[s]["lid_in_front_of_eye_m"] for r in rows for s in "LR" if r[s]["lid_cover_frac"] >= COVER_FRAC),
            default=None),
        "lid_spans_eye_x_all_frames": all(r[s]["lid_spans_eye_x"] for r in rows for s in "LR"),
        "lid_cover_frac_min": min(min(r["L"]["lid_cover_frac"], r["R"]["lid_cover_frac"]) for r in rows),
        "lid_cover_frac_max": max(max(r["L"]["lid_cover_frac"], r["R"]["lid_cover_frac"]) for r in rows),
        "frames_lid_covers_eye": cover,
        "cover_threshold_frac": COVER_FRAC,
    }
    if plan_info.get("eye"):
        peak = max(plan_info["eye"], key=lambda k: abs(k[1]))
        summary["predicted_max_eye_dx_m"] = round(abs(face.eye_shift_m(peak[1], 0.0)[0]), 6)
        peakp = max(plan_info["eye"], key=lambda k: abs(k[2]))
        summary["predicted_max_eye_dz_m"] = round(abs(face.eye_shift_m(0.0, peakp[2])[1]), 6)
    return rows, summary


def main():
    opts = parse_args()
    opts["blend"] = models.resolve(str(opts["blend"]), "acting")
    out = Path(opts["out"])
    info = naming.classify(out.name, "shot-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out must be a shot file name like FACE_SC01_SH010_face_v001.blend, got {out.name}")
    refuse_library(out)
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)

    face_json = curves.load_json(opts["face"])

    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    scene = bpy.context.scene
    scene_fps = scene.render.fps / scene.render.fps_base
    start = int(opts["start_frame"])
    arm, mesh = find_rig()
    pb = arm.pose.bones
    closed_scale = float(arm.get("bfs_lid_closed_scale", face.DEFAULT_LID_CLOSED_SCALE))
    plan = face.plan(face_json, scene_fps=scene_fps, start_frame=start, gaze_scale=opts["gaze_scale"],
                     mouth_scale=opts["mouth_scale"], closed_scale=closed_scale)

    missing = [b for b in face.FACE_BONES if b not in pb]
    if (plan["eye"] or plan["lid"]) and missing:
        raise SystemExit(f"the character has no face rig (missing bones {missing}); build it with --face-rig")

    cl.reset_pose(arm)
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = None
    done = {"eye_keys": 0, "lid_keys": 0, "mouth_keys": 0, "mouth_driver": None, "skipped": []}

    for f, yaw, pitch in plan["eye"]:
        for bn in face.EYE_BONES:
            rot_pose(pb[bn], face.gaze_rotation(yaw, pitch), f)
    done["eye_keys"] = len(plan["eye"])

    for f, s in plan["lid"]:
        for bn in face.LID_BONES:
            pb[bn].scale = (1.0, s, 1.0)
            pb[bn].keyframe_insert("scale", frame=f)
    done["lid_keys"] = len(plan["lid"])

    keys = mesh.data.shape_keys.key_blocks if mesh and mesh.data.shape_keys else None
    mouth_key = keys.get("mouth_open") if keys else None
    if plan["mouth"]:
        if mouth_key is not None:
            done["mouth_driver"] = "shape key mouth_open"
            for f, v in plan["mouth"]:
                mouth_key.value = v
                mouth_key.keyframe_insert("value", frame=f)
        elif "jaw" in pb:
            done["mouth_driver"] = "jaw bone"
            for f, v in plan["mouth"]:
                m3 = cl.rest3(pb["jaw"])
                pb["jaw"].rotation_mode = "QUATERNION"
                pb["jaw"].rotation_quaternion = (m3.inverted() @ Matrix.Rotation(
                    math.radians(v * curves.DEFAULT_MAX_JAW_DEG), 3, cl.AXIS_X) @ m3).to_quaternion()
                pb["jaw"].keyframe_insert("rotation_quaternion", frame=f)
        else:
            done["skipped"].append("no mouth_open shape key and no jaw bone")
        done["mouth_keys"] = len(plan["mouth"])

    shot_end = max(plan["end_frame"], start + 1)
    clip_report = key_clips(arm, opts["clips"], opts["clip_minimal"], start, shot_end) if opts["clips"] else []

    action = arm.animation_data.action if arm.animation_data else None
    if action is not None:
        action.name = f"{arm.get('bfs_character', 'rig')}_face"
    key_data = mesh.data.shape_keys if mesh is not None else None
    key_action = key_data.animation_data.action if key_data is not None and key_data.animation_data else None
    if key_action is not None:
        key_action.name = f"{arm.get('bfs_character', 'rig')}_face_shapekeys"
    linear_keys = make_linear(action) + make_linear(key_action)
    if mouth_key is not None:
        mouth_key.value = 0.0

    scene.frame_start = start
    scene.frame_end = max(plan["end_frame"], start + 1)
    scene.frame_set(start)

    rows, summary = ([], {})
    if mesh is not None and (plan["eye"] or plan["lid"]) and not missing:
        rows, summary = measure(mesh, arm, scene.frame_start, scene.frame_end, plan)
        scene.frame_set(start)

    saved = saveguard.safe_save_as(out)
    report = {
        "schema": "bfs.apply-face.v1",
        "source_blend": str(opts["blend"]), "face_json": str(opts["face"]), "saved": str(saved),
        "scene_fps": scene_fps, "start_frame": start, "end_frame": scene.frame_end,
        "gaze_scale": opts["gaze_scale"], "mouth_scale": opts["mouth_scale"],
        "lid_closed_scale": closed_scale,
        "action": action.name if action is not None else None,
        "fcurves": len(cl.fcurves_of(action)) if action is not None else 0,
        "shape_key_action": key_action.name if key_action is not None else None,
        "linear_keyframes": linear_keys,
        "eye_key_frames": [k[0] for k in plan["eye"]],
        "lid_key_frames": [k[0] for k in plan["lid"]],
        "clip_minimal": opts["clip_minimal"], "clips": clip_report,
        **done, "measured": summary, "per_frame": rows,
    }
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=1), encoding="utf-8")
    brief = {k: v for k, v in report.items() if k != "per_frame"}
    print("BFS_APPLY_FACE_OK", json.dumps(brief))


main()
