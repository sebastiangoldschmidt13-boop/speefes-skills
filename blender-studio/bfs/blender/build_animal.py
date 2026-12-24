"""Build the blocky quadruped headless, rig it to data\\rigs\\quadruped-blocky.json, key a four-beat walk, check the feet.

blender -b --factory-startup --python build_animal.py -- --out <library\\characters\\ANM-001_blocky-quad_v001.blend>
        [--report <file.json>] [--proof-dir <renders\\proof\\rigs\\...>] [--rig <template.json>] [--no-save]

What it does, in this order (it stops with a non-zero exit BEFORE saving if a gate fails):
  1. reads the template (bone names, parents, limits, gait) through bfs.rigs; the maths comes from bfs.rigmath
  2. builds the armature and the box mesh (0.9 m body, 0.6 m at the shoulder), skins every box 100 percent to one bone
  3. adds the template's limits as LIMIT_ROTATION constraints (local space) and checks each bone's local axis
  4. keys the walk: 48 frames at 24 fps, one key per frame (frames 1..48, frame 49 repeats frame 1), a CYCLES modifier
  5. foot-contact rule: on every stance frame the lowest point of each foot (evaluated mesh, constraints on) is
     within 0.01 m of z = 0. Counts and the worst deviation are written to the report
  6. saves through bfs.saveguard (library only, never over an existing file), then optional proof renders

The cycle is in place; the feet slide back under a body that does not travel.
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
from mathutils import Vector  # noqa: E402

import charlib as cl  # noqa: E402
import riglib as rl  # noqa: E402
from bfs import paths, rigmath as rm, rigs, saveguard  # noqa: E402

NAME_RE = re.compile(r"^ANM-(\d{3})_([a-z0-9-]+)_v(\d{3})\.blend$")
BODY = {"tan": (0.74, 0.52, 0.32, 1), "pair_a": (0.56, 0.37, 0.21, 1), "pair_b": (0.33, 0.21, 0.12, 1),
        "foot": (0.12, 0.09, 0.07, 1), "dark": (0.04, 0.03, 0.03, 1), "belly": (0.88, 0.76, 0.58, 1),
        "pink": (0.78, 0.45, 0.45, 1)}
PAIR_A = ("HL", "FR")            # one diagonal pair is lighter than the other so the pairs show in a render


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
        raise SystemExit("--out <ANM-nnn_slug_vnnn.blend> is required (or --no-save)")
    return opts


def leg_geometry():
    """{bone: (head, tail)} for the 12 leg bones, plus the leg joint positions for the mesh."""
    geo, joints = {}, {}
    for leg in rm.LEGS:
        x = rm.HIP_X if leg[1] == "L" else -rm.HIP_X
        rest = rm.rest_leg(leg)
        hip, knee, ankle, toe = rest["hip"], rest["knee"], rest["ankle"], rest["toe"]
        geo[f"hip.{leg}"] = ((x, hip[0], hip[1]), (x, knee[0], knee[1]))
        geo[f"knee.{leg}"] = ((x, knee[0], knee[1]), (x, ankle[0], ankle[1]))
        geo[f"foot.{leg}"] = ((x, ankle[0], ankle[1]), (x, toe[0], toe[1]))
        joints[leg] = (x, hip, knee, ankle)
    return geo, joints


def body_geometry():
    z = rm.BODY_Z0 + rm.BODY_H / 2.0            # 0.46
    return {
        "root": ((0, 0, 0), (0, -0.10, 0)),
        "hips": ((0, 0.45, z), (0, 0.15, z)),
        "spine": ((0, 0.15, z), (0, -0.15, z)),
        "chest": ((0, -0.15, z), (0, -0.45, z)),
        "neck": ((0, -0.40, 0.56), (0, -0.50, 0.70)),
        "head": ((0, -0.50, 0.70), (0, -0.72, 0.69)),
        "jaw": ((0, -0.56, 0.630), (0, -0.72, 0.620)),
        "tail.001": ((0, 0.45, 0.52), (0, 0.62, 0.52)),
        "tail.002": ((0, 0.62, 0.52), (0, 0.78, 0.46)),
    }


def build_mesh(rig, joints):
    names = rigs.bone_names(rig)
    b = cl.Builder(names)
    col = {n: b.material(n, c) for n, c in BODY.items()}
    z = rm.BODY_Z0 + rm.BODY_H / 2.0
    # body: three boxes along Y, each on its own bone
    b.box("hips", (0, 0.45, z), (0, 0.15, z), rm.BODY_W, rm.BODY_H, col["tan"])
    b.box("spine", (0, 0.15, z), (0, -0.15, z), rm.BODY_W, rm.BODY_H, col["tan"])
    b.box("chest", (0, -0.15, z), (0, -0.45, z), rm.BODY_W, rm.BODY_H, col["tan"])
    b.box("neck", (0, -0.40, 0.56), (0, -0.50, 0.70), 0.14, 0.14, col["tan"])
    b.box("head", (0, -0.50, 0.70), (0, -0.72, 0.69), 0.18, 0.14, col["tan"])
    # jaw: a thin slab under the front of the head, hinged at its back end
    b.box("jaw", (0, -0.56, 0.630 - 0.022), (0, -0.72, 0.620 - 0.022), 0.14, 0.04, col["pink"])
    for sx in (1, -1):
        b.box("head", (sx * 0.092, -0.66, 0.705), (sx * 0.092, -0.66, 0.745), 0.02, 0.045, col["dark"])      # eye
        b.box("head", (sx * 0.06, -0.56, 0.755), (sx * 0.06, -0.56, 0.830), 0.05, 0.04, col["pair_a"])      # ear
    b.box("head", (0, -0.727, 0.690), (0, -0.727, 0.725), 0.07, 0.03, col["dark"])                          # nose
    b.box("tail.001", (0, 0.45, 0.52), (0, 0.62, 0.52), 0.07, 0.07, col["pair_b"])
    b.box("tail.002", (0, 0.62, 0.52), (0, 0.78, 0.46), 0.06, 0.06, col["pair_b"])
    for leg in rm.LEGS:
        x, hip, knee, ankle = joints[leg]
        tint = col["pair_a"] if leg in PAIR_A else col["pair_b"]
        b.box(f"hip.{leg}", (x, hip[0], hip[1]), (x, knee[0], knee[1]), 0.09, 0.09, tint)
        b.box(f"knee.{leg}", (x, knee[0], knee[1]), (x, ankle[0], ankle[1]), 0.08, 0.08, tint)
        # the foot box hangs straight down from the ankle: its sole is the contact surface
        b.box(f"foot.{leg}", (x, ankle[0], ankle[1]), (x, ankle[0], ankle[1] - rm.FOOT_H), 0.10, 2 * rm.FOOT_HALF, col["foot"])
    return b


def key_walk(arm_obj, rig, name):
    """Key every limited bone on every frame 1..49 (49 repeats 1). Returns (action, per-bone range in degrees)."""
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = rm.FPS, 1.0
    scene.frame_start, scene.frame_end = 1, rm.FRAMES
    arm_obj.animation_data_create()
    pb = arm_obj.pose.bones
    lim = rig["limits"]
    ranges = {}

    def put(bone, deg):
        rl.set_euler(pb[bone], lim[bone]["axis"], deg)
        lo, hi = ranges.get(bone, (1e9, -1e9))
        ranges[bone] = (min(lo, deg), max(hi, deg))

    for f in range(1, rm.FRAMES + 2):
        pf = (f - 1) % rm.FRAMES
        for leg in rm.LEGS:
            p = rm.leg_pose(pf, leg)
            for j in rm.LEG_BONES:
                put(f"{j}.{leg}", p[j])
        d = rm.decor(pf)
        put("hips", d["hips_yaw"])
        put("spine", d["spine_yaw"])
        put("chest", d["chest_yaw"])
        put("neck", d["neck_pitch"])
        put("head", d["head_pitch"])
        put("tail.001", d["tail1_yaw"])
        put("tail.002", d["tail2_pitch"])
        for bone in rig["clip_defs"]["walk"]["bones_keyed"]:
            rl.key_euler(pb[bone], f)
    action = arm_obj.animation_data.action
    action.name = f"{name}_walk"
    action.use_fake_user = True
    cycles = 0
    for fc in cl.fcurves_of(action):
        try:
            fc.modifiers.new("CYCLES")
            cycles += 1
        except Exception:  # noqa: BLE001
            break
    scene.frame_set(1)
    return action, ranges, cycles


def measure_contact(mesh_obj, arm_obj):
    """Foot-contact rule on the evaluated mesh, every frame 1..48."""
    scene = bpy.context.scene
    groups = [f"foot.{leg}" for leg in rm.LEGS]
    result = {leg: {"stance_frames": 0, "passed": 0, "worst_abs_m": 0.0, "worst_frame": None, "swing_min_z_m": None,
                    "pure_python_max_diff_m": 0.0} for leg in rm.LEGS}
    per_frame = {}
    for f in range(1, rm.FRAMES + 1):
        scene.frame_set(f)
        pf = f - 1
        low = rl.eval_group_min_z(mesh_obj, groups)
        for leg in rm.LEGS:
            z = low[f"foot.{leg}"]
            r = result[leg]
            p = rm.leg_pose(pf, leg)
            pure = rm.foot_lowest_z(p["ankle"][1], math.radians(p["abs_pitch_deg"]))
            r["pure_python_max_diff_m"] = max(r["pure_python_max_diff_m"], abs(z - pure))
            if rm.is_stance(pf, leg):
                r["stance_frames"] += 1
                if abs(z) <= rm.CONTACT_TOLERANCE_M:
                    r["passed"] += 1
                if abs(z) >= r["worst_abs_m"]:
                    r["worst_abs_m"], r["worst_frame"] = abs(z), f
            else:
                r["swing_min_z_m"] = z if r["swing_min_z_m"] is None else min(r["swing_min_z_m"], z)
            per_frame.setdefault(leg, []).append(round(z, 5))
    scene.frame_set(1)
    return result, per_frame


def rest_feet(mesh_obj, arm_obj):
    arm_obj.data.pose_position = "REST"
    bpy.context.view_layer.update()
    low = rl.eval_group_min_z(mesh_obj, [f"foot.{leg}" for leg in rm.LEGS])
    deps = bpy.context.evaluated_depsgraph_get()
    ev = mesh_obj.evaluated_get(deps)
    me = ev.to_mesh()
    zs = [(ev.matrix_world @ v.co) for v in me.vertices]
    ev.to_mesh_clear()
    arm_obj.data.pose_position = "POSE"
    bpy.context.view_layer.update()
    return {k: round(v, 5) for k, v in low.items()}, zs


def limit_probe(arm_obj):
    """Ask a knee for 30 degrees past its upper limit: the evaluated pose must stop at the limit."""
    out = {}
    bpy.context.scene.frame_set(1)
    for bone, over in (("knee.FL", 100.0), ("knee.HL", -100.0)):
        pb = arm_obj.pose.bones[bone]
        lim = arm_obj.pose.bones[bone].constraints["bs_limit"]
        asked = over
        saved = tuple(pb.rotation_euler)
        if arm_obj.animation_data:
            arm_obj.animation_data.action = None
        pb.rotation_euler = (math.radians(asked), 0, 0)
        bpy.context.view_layer.update()
        got = math.degrees(rl.local_euler(arm_obj, bone).x)
        out[bone] = {"asked_deg": asked, "evaluated_deg": round(got, 3),
                     "limit_deg": [round(math.degrees(lim.min_x), 3), round(math.degrees(lim.max_x), 3)]}
        pb.rotation_euler = saved
    return out


def main():
    opts = parse_args()
    rig_path = Path(opts["rig"]) if opts["rig"] else rigs.rig_path("quadruped-blocky")
    rig = rigs.load(rig_path)
    out = Path(opts["out"]) if opts["out"] else None
    char_id, slug, version = "ANM-000", rig["id"], 0
    if out:
        m = NAME_RE.match(out.name)
        if not m:
            raise SystemExit(f"--out is not an ANM file name (ANM-nnn_slug_vnnn.blend): {out.name}")
        char_id, slug, version = f"ANM-{m.group(1)}", m.group(2), int(m.group(3))
        saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else (paths.logs_dir() / f"{out.stem if out else 'animal'}.report.json")
    saveguard.check_write_path(report_path)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    geo = {}
    legs_geo, joints = leg_geometry()
    geo.update(body_geometry())
    geo.update(legs_geo)

    coll = bpy.data.collections.new(char_id)
    scene.collection.children.link(coll)
    arm_obj = rl.make_armature(char_id, rig, geo, coll)
    builder = build_mesh(rig, joints)
    names = rigs.bone_names(rig)
    mesh_obj, tris = rl.make_mesh_object(char_id, builder, arm_obj, names, coll)
    arm_obj["bfs_rig"] = rig["id"]       # bfs rigcheck reads the template named here
    arm_obj["bfs_character"] = char_id
    added = rl.add_limits(arm_obj, rig)
    align = rl.axis_alignment(arm_obj, rig)

    gates = {}
    # template agreement: the armature in the file has exactly the template's bones and parents
    built = {b.name: (b.parent.name if b.parent else None) for b in arm_obj.data.bones}
    gates["bones_match_template"] = built == rigs.parents(rig)
    gates["limit_axes_positive"] = all(abs(v - 1.0) < 1e-4 for v in align.values())
    gates["limits_on_every_template_limit"] = set(added) == set(rig["limits"])

    action, ranges, cycles = key_walk(arm_obj, rig, char_id)
    inside = {b: (rng[0] >= rig["limits"][b]["min_deg"] - 1e-9 and rng[1] <= rig["limits"][b]["max_deg"] + 1e-9)
              for b, rng in ranges.items()}
    gates["keyed_inside_limits"] = all(inside.values())

    contact, per_frame = measure_contact(mesh_obj, arm_obj)
    gates["contact_all_stance_frames"] = all(r["passed"] == r["stance_frames"] for r in contact.values())
    gates["swing_never_below_ground"] = all(r["swing_min_z_m"] >= -1e-4 for r in contact.values())
    rest_low, _ = rest_feet(mesh_obj, arm_obj)
    gates["rest_feet_at_ground_0_01"] = all(abs(v) <= 0.01 for v in rest_low.values())

    # dimensions from the mesh
    zs = [v.co.z for v in mesh_obj.data.vertices]
    body_idx = {g.index for g in mesh_obj.vertex_groups if g.name in ("hips", "spine", "chest")}
    ys = [v.co.y for v in mesh_obj.data.vertices if v.groups and v.groups[0].group in body_idx]
    body_tops = [v.co.z for v in mesh_obj.data.vertices if v.groups and v.groups[0].group in body_idx]
    dims = {"body_length_m": round(max(ys) - min(ys), 4), "shoulder_height_m": round(max(body_tops), 4),
            "mesh_height_m": round(max(zs), 4), "mesh_min_z_m": round(min(zs), 5)}
    gates["body_about_0_9_long_0_6_tall"] = abs(dims["body_length_m"] - 0.9) < 0.005 and abs(dims["shoulder_height_m"] - 0.6) < 0.005

    failed = [k for k, v in gates.items() if not v]
    report = {
        "schema": "bfs.animal-build.v1", "id": char_id, "rig": rig["id"], "template": str(rig_path),
        "file": str(out) if out else None, "blender": bpy.app.version_string,
        "bones": names, "triangles": tris, "parts": builder.part_count, "dimensions": dims,
        "limit_axis_alignment": align, "keyed_ranges_deg": {k: [round(a, 3), round(b, 3)] for k, (a, b) in ranges.items()},
        "action": action.name, "frames": rm.FRAMES, "fps": rm.FPS, "cycles_modifiers": cycles,
        "footfall_frames_0_based": rm.PHASE_FRAMES,
        "contact": {leg: {**{k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items()}} for leg, r in contact.items()},
        "rest_foot_lowest_z_m": rest_low, "foot_lowest_z_per_frame_m": per_frame,
        "gates": gates, "failed_gates": failed,
    }
    if failed:
        Path(report_path).parent.mkdir(parents=True, exist_ok=True)
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("BFS_ANIMAL_FAILED", failed)
        sys.exit(2)

    if out and not opts["no_save"]:
        saved = saveguard.safe_save_as(out)
        report["file_bytes"] = saved.stat().st_size

    # after the save (the probe and the renders change the scene, not the file)
    report["limit_probe"] = limit_probe(arm_obj)
    stills = []
    if opts["proof_dir"]:
        proof = Path(opts["proof_dir"])
        scene.render.resolution_x, scene.render.resolution_y = 640, 360
        rl.add_stage((640, 360), floor_half=2.5)
        # restore the walk action for the renders
        arm_obj.animation_data.action = action
        rl.set_camera((1.55, -1.75, 0.95), (0.0, -0.02, 0.36), lens=45)
        scene.frame_set(22)
        engine = rl.render_png(proof / f"{char_id}_still_v001.png")
        stills.append(str(proof / f"{char_id}_still_v001.png"))
        rl.set_camera((3.2, 0.0, 0.85), (0.0, 0.0, 0.40), ortho_scale=1.9, name="side_cam")   # a little above, so the floor shows
        for f in range(1, rm.FRAMES + 1, 4):
            scene.frame_set(f)
            rl.render_png(proof / f"{char_id}_walk-strip_v001" / f"frame_{f:04d}.png")
            stills.append(str(proof / f"{char_id}_walk-strip_v001" / f"frame_{f:04d}.png"))
        report["render_engine"] = engine
    report["proof_files"] = stills
    rp = saveguard.prepare_write(report_path)
    rp.write_text(json.dumps(report, indent=2), encoding="utf-8")
    summary = {"id": char_id, "file": str(out) if out else None, "failed_gates": failed,
               "contact": {leg: f"{r['passed']}/{r['stance_frames']}" for leg, r in contact.items()},
               "worst_m": max(r["worst_abs_m"] for r in contact.values()), "dimensions": dims}
    print("BFS_ANIMAL_OK", json.dumps(summary))


main()
