"""Build a hinged door headless, rig it to data\\rigs\\object-hinge.json, key an open and close, check the swing.

blender -b --factory-startup --python build_object.py -- --out <library\\props\\OBJ-001_door-hinge_v001.blend>
        [--report <file.json>] [--proof-dir <renders\\proof\\rigs\\...>] [--rig <template.json>] [--no-save]

The door: a 0.9 m by 2.0 m panel (45 mm thick) in a frame, the hinge line on the panel's left edge. One root bone
(the frame) and one hinge bone along the hinge line. The panel turns about the hinge bone's own Y axis, a LIMIT_ROTATION
of 0 to 110 degrees in local space, euler order YXZ (Y first, so 110 degrees is not on the middle axis of the Euler
order, where the decomposition would stop at 90). Positive opens the free edge toward +Y.

Clip open-close: frames 0 to 48 at 24 fps, closed at 0, 110 degrees at 24, closed at 48 (Bezier eased).

Gates run before the save; a failed gate exits non-zero without saving.
"""

import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bpy  # noqa: E402

import charlib as cl  # noqa: E402
import riglib as rl  # noqa: E402
from bfs import paths, rigmath as rm, rigs, saveguard  # noqa: E402

NAME_RE = re.compile(r"^OBJ-(\d{3})_([a-z0-9-]+)_v(\d{3})\.blend$")
COL = {"wood": (0.55, 0.36, 0.2, 1), "frame": (0.26, 0.19, 0.13, 1), "brass": (0.78, 0.6, 0.2, 1), "dark": (0.1, 0.09, 0.08, 1)}
HINGE_X = -0.45                  # the hinge line, on the panel's left edge
PANEL_Z0, PANEL_Z1 = 0.01, 2.01  # 10 mm above the floor
JAMB_IN = 0.48                   # inner face of the frame jambs (3 cm gap each side of the 0.9 m panel)
HEAD_Z = 2.05
FRAME_D = 0.12


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"out": None, "report": None, "proof_dir": None, "rig": None, "no_save": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--no-save":
            opts["no_save"] = True
        elif a in ("--out", "--report", "--proof-dir", "--rig"):
            i += 1
            opts[a[2:].replace("-", "_")] = argv[i]
        else:
            raise SystemExit(f"unknown argument {a}")
        i += 1
    if not opts["out"] and not opts["no_save"]:
        raise SystemExit("--out <OBJ-nnn_slug_vnnn.blend> is required (or --no-save)")
    return opts


def geometry():
    return {
        "root": ((0, 0, 0), (0, -0.10, 0)),
        "hinge": ((HINGE_X, 0, 0), (HINGE_X, 0, rm.DOOR_H)),
    }


def build_mesh(rig):
    b = cl.Builder(rigs.bone_names(rig))
    col = {n: b.material(n, c) for n, c in COL.items()}
    cx = HINGE_X + rm.DOOR_W / 2.0
    b.box("hinge", (cx, 0, PANEL_Z0), (cx, 0, PANEL_Z1), rm.DOOR_W, rm.DOOR_T, col["wood"])
    b.box("hinge", (HINGE_X + rm.DOOR_W - 0.12, 0, 0.95), (HINGE_X + rm.DOOR_W - 0.12, 0, 1.05), 0.05, rm.DOOR_T + 0.05, col["brass"])
    for zc in (0.25, 1.0, 1.75):
        b.box("hinge", (HINGE_X, 0, zc - 0.06), (HINGE_X, 0, zc + 0.06), 0.03, 0.06, col["dark"])
    jc = JAMB_IN + 0.04
    for sx in (-1, 1):
        b.box("root", (sx * jc, 0, 0), (sx * jc, 0, HEAD_Z), 0.08, FRAME_D, col["frame"])
    b.box("root", (0, 0, HEAD_Z), (0, 0, HEAD_Z + 0.08), 2 * (JAMB_IN + 0.08), FRAME_D, col["frame"])
    return b


def key_door(arm_obj, name):
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = rm.FPS, 1.0
    scene.frame_start, scene.frame_end = 0, rm.DOOR_FRAMES
    arm_obj.animation_data_create()
    pb = arm_obj.pose.bones["hinge"]
    for frame, deg in rm.door_key_angles():
        rl.set_euler(pb, "y", deg)
        rl.key_euler(pb, frame)
    action = arm_obj.animation_data.action
    action.name = f"{name}_open-close"
    action.use_fake_user = True
    scene.frame_set(0)
    return action


def free_edge_angle(mesh_obj, free_pts_rest):
    """Opening angle in degrees from the evaluated mesh: the centroid of the panel's free-edge vertices, seen from the
    hinge line, in the horizontal plane. 0 = closed, positive = toward +Y. Measured from geometry, not from the key."""
    pts = rl.eval_group_points(mesh_obj, "hinge")
    pts = [pts[i] for i in free_pts_rest]
    cx = sum(p.x for p in pts) / len(pts)
    cy = sum(p.y for p in pts) / len(pts)
    return math.degrees(math.atan2(cy, cx - HINGE_X))


def main():
    opts = parse_args()
    rig_path = Path(opts["rig"]) if opts["rig"] else rigs.rig_path("object-hinge")
    rig = rigs.load(rig_path)
    out = Path(opts["out"]) if opts["out"] else None
    obj_id = "OBJ-000"
    if out:
        m = NAME_RE.match(out.name)
        if not m:
            raise SystemExit(f"--out is not an OBJ file name (OBJ-nnn_slug_vnnn.blend): {out.name}")
        obj_id = f"OBJ-{m.group(1)}"
        saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else (paths.logs_dir() / f"{out.stem if out else 'object'}.report.json")
    saveguard.check_write_path(report_path)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    coll = bpy.data.collections.new(obj_id)
    scene.collection.children.link(coll)
    names = rigs.bone_names(rig)
    arm_obj = rl.make_armature(obj_id, rig, geometry(), coll)
    builder = build_mesh(rig)
    mesh_obj, tris = rl.make_mesh_object(obj_id, builder, arm_obj, names, coll)
    arm_obj["bfs_rig"] = rig["id"]       # bfs rigcheck reads the template named here
    arm_obj["bfs_character"] = obj_id
    added = rl.add_limits(arm_obj, rig)
    align = rl.axis_alignment(arm_obj, rig)

    # free-edge vertices of the panel at rest: the hinge-group vertices at the largest x
    rest_pts = rl.eval_group_points(mesh_obj, "hinge")
    xmax = max(p.x for p in rest_pts)
    free_idx = [i for i, p in enumerate(rest_pts) if abs(p.x - xmax) < 1e-6]   # the panel's free edge (the handle ends well short of it)
    gates = {
        "bones_match_template": {b.name: (b.parent.name if b.parent else None) for b in arm_obj.data.bones} == rigs.parents(rig),
        "limit_on_every_template_limit": set(added) == set(rig["limits"]),
        "limit_axis_lines_up": all(abs(v - 1.0) < 1e-4 for v in align.values()),
    }

    action = key_door(arm_obj, obj_id)
    angles = {}
    for f in (0, 12, 24, 36, 48):
        scene.frame_set(f)
        angles[f] = {"measured_edge_deg": round(free_edge_angle(mesh_obj, free_idx), 4),
                     "bone_local_deg": round(math.degrees(rl.local_euler(arm_obj, "hinge", "YXZ").y), 4)}
    sweep = []
    clearance = {"panel_below_floor_frames": 0, "panel_into_jamb_frames": 0, "min_panel_z_m": 9.0, "min_gap_to_jamb_m": 9.0}
    for f in range(0, rm.DOOR_FRAMES + 1):
        scene.frame_set(f)
        sweep.append(free_edge_angle(mesh_obj, free_idx))
        panel = rl.eval_group_points(mesh_obj, "hinge")
        # the panel's own box is the first 8 vertices built; the handle and hinge barrels come after it
        pz = min(p.z for p in panel[:8])
        clearance["min_panel_z_m"] = min(clearance["min_panel_z_m"], pz)
        if pz < PANEL_Z0 - 1e-4:
            clearance["panel_below_floor_frames"] += 1
        # the jamb is |x| from JAMB_IN to JAMB_IN + 0.08, |y| < FRAME_D / 2, below the head
        for p in panel[:8]:
            if abs(p.y) < FRAME_D / 2 and p.z < HEAD_Z and abs(p.x) <= JAMB_IN + 0.08:
                clearance["min_gap_to_jamb_m"] = min(clearance["min_gap_to_jamb_m"], JAMB_IN - abs(p.x))
        if any(abs(p.y) < FRAME_D / 2 and p.z < HEAD_Z and JAMB_IN < abs(p.x) <= JAMB_IN + 0.08 for p in panel[:8]):
            clearance["panel_into_jamb_frames"] += 1
    scene.frame_set(0)

    gates["closed_at_frame_0"] = abs(angles[0]["measured_edge_deg"]) < 0.01 and abs(angles[0]["bone_local_deg"]) < 0.01
    gates["closed_at_frame_48"] = abs(angles[48]["measured_edge_deg"]) < 0.01 and abs(angles[48]["bone_local_deg"]) < 0.01
    gates["open_110_at_frame_24"] = abs(angles[24]["measured_edge_deg"] - 110.0) < 0.05
    gates["never_beyond_110_or_below_0"] = max(sweep) <= 110.0 + 1e-3 and min(sweep) >= -1e-3
    gates["panel_clears_floor_and_jamb"] = clearance["panel_below_floor_frames"] == 0 and clearance["panel_into_jamb_frames"] == 0
    dims = {"panel_w_m": rm.DOOR_W, "panel_h_m": round(PANEL_Z1 - PANEL_Z0, 4), "panel_t_m": rm.DOOR_T,
            "frame_outer_w_m": 2 * (JAMB_IN + 0.08), "frame_h_m": HEAD_Z + 0.08}

    failed = [k for k, v in gates.items() if not v]
    report = {
        "schema": "bfs.object-build.v1", "id": obj_id, "rig": rig["id"], "template": str(rig_path),
        "file": str(out) if out else None, "blender": bpy.app.version_string, "bones": names, "triangles": tris,
        "parts": builder.part_count, "dimensions": dims, "limit_axis_alignment": align,
        "action": action.name, "frames": [0, rm.DOOR_FRAMES], "fps": rm.FPS,
        "angles_by_frame_deg": {str(k): v for k, v in angles.items()},
        "sweep_min_max_deg": [round(min(sweep), 4), round(max(sweep), 4)],
        "clearance": {k: (round(v, 5) if isinstance(v, float) else v) for k, v in clearance.items()},
        "gates": gates, "failed_gates": failed,
    }
    if failed:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("BFS_OBJECT_FAILED", failed)
        sys.exit(2)

    if out and not opts["no_save"]:
        saved = saveguard.safe_save_as(out)
        report["file_bytes"] = saved.stat().st_size

    # after the save: ask for more than the limit and see what the evaluated pose does
    probe = {}
    arm_obj.animation_data.action = None
    pb = arm_obj.pose.bones["hinge"]
    for asked in (130.0, -20.0):
        rl.set_euler(pb, "y", asked)
        bpy.context.view_layer.update()
        probe[str(asked)] = {"edge_deg": round(free_edge_angle(mesh_obj, free_idx), 3),
                             "bone_local_deg": round(math.degrees(rl.local_euler(arm_obj, "hinge", "YXZ").y), 3)}
    report["limit_probe"] = probe
    rl.set_euler(pb, "y", 0.0)
    arm_obj.animation_data.action = action

    proofs = []
    if opts["proof_dir"]:
        proof = Path(opts["proof_dir"])
        rl.add_stage((640, 360), floor_half=2.5)
        rl.set_camera((2.3, -3.1, 1.55), (0.0, 0.1, 0.95), lens=32)
        scene.frame_set(18)
        report["render_engine"] = rl.render_png(proof / f"{obj_id}_still_v001.png")
        proofs.append(str(proof / f"{obj_id}_still_v001.png"))
    report["proof_files"] = proofs
    saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_OBJECT_OK", json.dumps({"id": obj_id, "file": str(out) if out else None, "failed_gates": failed,
                                       "angles": {k: v["measured_edge_deg"] for k, v in angles.items()},
                                       "probe": probe, "clearance": report["clearance"]}))


main()
