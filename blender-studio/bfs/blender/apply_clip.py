"""Key a character copy from an animation clip JSON (bs.anim-clip.v1), headless. Optional proof renders.

blender -b --factory-startup --python apply_clip.py -- --blend <character.blend> --clip <clip.json>
        [--minimal 1.0] [--out <shot.blend>] [--start-frame 1]
        [--render-dir <renders\\...\\id_v001>] [--render-count 12] [--size 640x360] [--report <report.json>]

--minimal   amplitude multiplier, 0 to 1 (default 1). Every key of the clip is multiplied by clip.minimal_movement times
            this number (bfs.clips.effective_scale); 0 gives the rest pose.
--out       save the keyed copy. The name must be a shot file (IKF_SC01_SH010_anim_v001.blend) and the path goes through
            bfs.saveguard (projects only here: this script refuses library\\, never overwrites, never touches OneDrive,
            Desktop or Downloads). Without --out nothing is saved; the character file is only read.
--render-dir  render bfs.clips.proof_frames(last, count) stills (always including the first, middle and last frame)
            to <dir>\\frame_NNNN.png, NNNN = the clip frame, one fixed camera. The folder must be under renders\\ of the
            repo and must not already hold frames. Eevee, 640x360 unless --size says otherwise.

Mapping (maths in bfs.clips, pure Python): every pose bone named in the clip gets one quaternion key per frame in the
clip's rotation channels, built as Rz @ Ry @ Rx about ARMATURE axes (the same method charlib.make_walk uses, so the
bone roll does not matter), and a location key when the clip has loc_* channels (an armature-space offset). Bones the
character does not have are skipped and reported. A loop clip gets a CYCLES modifier on every curve, as the walk does.
The character file's own actions are left as they are (the walk keeps its fake user); the keys go in a new action.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import charlib as cl  # noqa: E402
from bfs import bonemap, clips, models, naming, paths, saveguard  # noqa: E402

AXES = {"x": cl.AXIS_X, "y": cl.AXIS_Y, "z": cl.AXIS_Z}


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "clip": None, "minimal": 1.0, "out": None, "start_frame": 1, "render_dir": None,
            "render_count": 12, "size": "640x360", "report": None}
    names = {"--blend": "blend", "--clip": "clip", "--minimal": "minimal", "--out": "out", "--start-frame": "start_frame",
             "--render-dir": "render_dir", "--render-count": "render_count", "--size": "size", "--report": "report"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in names:
            raise SystemExit(f"unknown argument {a}")
        i += 1
        if i >= len(argv):
            raise SystemExit(f"{a} needs a value")
        key = names[a]
        opts[key] = type(opts[key])(argv[i]) if isinstance(opts[key], (int, float)) else argv[i]
        i += 1
    if not opts["blend"] or not opts["clip"]:
        raise SystemExit("--blend and --clip are required")
    if not 0.0 <= opts["minimal"] <= 1.0:
        raise SystemExit("--minimal must be from 0 to 1")
    return opts


def find_rig():
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("no armature in the file")
    arm = next((o for o in arms if o.get("bfs_character")), arms[0])
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.parent == arm]
    return arm, (meshes[0] if meshes else None)


def key_rot(pbone, deg, frame):
    """Key one quaternion for (rx, ry, rz) degrees about armature axes, composed Rz @ Ry @ Rx."""
    m3 = cl.rest3(pbone)
    rot = (Matrix.Rotation(math.radians(deg[2]), 3, cl.AXIS_Z)
           @ Matrix.Rotation(math.radians(deg[1]), 3, cl.AXIS_Y)
           @ Matrix.Rotation(math.radians(deg[0]), 3, cl.AXIS_X))
    pbone.rotation_mode = "QUATERNION"
    pbone.rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
    pbone.keyframe_insert("rotation_quaternion", frame=frame)


def key_loc(pbone, vec, frame):
    cl.set_world_offset(pbone, Vector(vec))
    pbone.keyframe_insert("location", frame=frame)


def rest_arm_out(arm, name):
    """Degrees the resting upper arm `name` stands away from straight down, or None. A rig whose arm bone does not run
    along the arm (Roblox R15: the shoulder joint sits inside the torso's edge) says its own angle in
    `bfs_arm_rest_deg`."""
    bone = arm.data.bones.get(name)
    if bone is None:
        return None
    if "bfs_arm_rest_deg" in arm:
        return float(arm["bfs_arm_rest_deg"])
    d = bone.tail_local - bone.head_local
    return math.degrees(math.atan2(abs(d.x), -d.z))


def hang_arms(arm, plan, hang, data=None, start=1):
    """Key the arm chain again with the rig's resting arm angle changed to `hang` degrees from straight down.
    Upper arm: pose @ lower; forearm and hand: lower^-1 @ pose @ lower, so they bend as on an arm that rests there.
    `plan` is in the rig's own names, `data` its bone map. Returns {side: degrees lowered}."""
    changed = {}
    for side, sign in (("L", 1.0), ("R", -1.0)):
        rest = rest_arm_out(arm, bonemap.own(data, f"upper_arm.{side}"))
        if rest is None:
            continue
        lower = Matrix.Rotation(math.radians(sign * (rest - hang)), 3, cl.AXIS_Y)
        changed[side] = round(rest - hang, 2)
        for part in ("upper_arm", "forearm", "hand"):
            name = bonemap.own(data, f"{part}.{side}")
            if name not in arm.pose.bones:
                continue
            pb = arm.pose.bones[name]
            m3 = cl.rest3(pb)
            keys = plan.get(name, {}).get("rot") or ([(0, (0.0, 0.0, 0.0))] if part == "upper_arm" else [])
            for f, deg in keys:
                pose = (Matrix.Rotation(math.radians(deg[2]), 3, cl.AXIS_Z)
                        @ Matrix.Rotation(math.radians(deg[1]), 3, cl.AXIS_Y)
                        @ Matrix.Rotation(math.radians(deg[0]), 3, cl.AXIS_X))
                rot = pose @ lower if part == "upper_arm" else lower.inverted() @ pose @ lower
                pb.rotation_mode = "QUATERNION"
                pb.rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
                pb.keyframe_insert("rotation_quaternion", frame=start + f)
    return changed


def rig_plan(arm, plan):
    """(bone map id, bone map, the plan in this rig's names). Rigs with our names, or that no map fits, are left alone."""
    ident, data = bonemap.detect(b.name for b in arm.data.bones)
    return ident, data, bonemap.translate(plan, data)


def apply_plan(arm, plan, start, loop):
    """Write the keys. Returns {"keyed": {bone: [kinds]}, "skipped": [...], "key_count": n}.

    A rig with other bone names (a bone map fits it) gets the plan in its own names, and its arms are posed from the
    A-pose the clips are written for, whatever its own rest pose is."""
    _, data, plan = rig_plan(arm, plan)
    cl.reset_pose(arm)
    for bone, values in (data or {}).get("set", {}).items():          # such as switching a rig's limbs to FK
        if bone in arm.pose.bones:
            for key, value in values.items():
                arm.pose.bones[bone][key] = value
    arm.update_tag()
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = None
    pb = arm.pose.bones
    keyed, skipped, count = {}, [], 0
    for bone, entry in plan.items():
        if bone not in pb:
            skipped.append(bone)
            continue
        kinds = []
        for f, deg in entry.get("rot", []):
            key_rot(pb[bone], deg, start + f)
            count += 1
            if "rot" not in kinds:
                kinds.append("rot")
        for f, vec in entry.get("loc", []):
            key_loc(pb[bone], vec, start + f)
            count += 1
            if "loc" not in kinds:
                kinds.append("loc")
        keyed[bone] = kinds
    if data or "bfs_arm_rest_deg" in arm:      # clips are written for an A-pose: pose arms that rest another way
        hang_arms(arm, plan, cl.A_POSE_DEG, data, start)
    action = arm.animation_data.action
    cycles = 0
    if action is not None and loop:
        for fc in cl.fcurves_of(action):
            try:
                fc.modifiers.new("CYCLES")
                cycles += 1
            except Exception:  # noqa: BLE001
                break
    return {"keyed": keyed, "skipped": skipped, "key_count": count, "cycles_modifiers": cycles}, action


def evaluated_tails(arm, frame, bones):
    bpy.context.scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = arm.evaluated_get(dg)
    return {b: tuple(ev.pose.bones[b].tail) for b in bones if b in ev.pose.bones}


# ---- proof renders -----------------------------------------------------------------------------

def setup_render(scene, size, height):
    items = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    eevee = [i for i in items if "EEVEE" in i]
    if not eevee:
        raise SystemExit(f"no EEVEE engine in this Blender, engines are {items}")
    scene.render.engine = eevee[0]
    w, h = (int(v) for v in size.lower().split("x"))
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = w, h, 100
    scene.render.image_settings.file_format = "PNG"
    try:
        scene.eevee.taa_render_samples = 16
    except Exception:  # noqa: BLE001
        pass
    try:
        scene.view_settings.view_transform = "Standard"
    except Exception:  # noqa: BLE001
        pass

    cam_data = bpy.data.cameras.new("clip_cam")
    cam_data.lens = 50
    cam_data.sensor_width = 36
    cam = bpy.data.objects.new("clip_cam", cam_data)
    scene.collection.objects.link(cam)
    centre = Vector((0.0, 0.0, height * 0.5))
    vfov = 2 * math.atan((36.0 * 9 / 16 / 2) / cam_data.lens)
    dist = (height * 1.3) / (2 * math.tan(vfov / 2))
    # front and a little to the character's right (-X), so the right arm and both sides of the face are in view
    pos = centre + Vector((-0.45, -1.0, 0.1)).normalized() * dist
    cam.location = pos
    cam.rotation_euler = (centre - pos).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    sun_data = bpy.data.lights.new("clip_sun", "SUN")
    sun_data.energy = 2.6
    sun = bpy.data.objects.new("clip_sun", sun_data)
    sun.rotation_euler = (math.radians(50), math.radians(-10), math.radians(-30))
    scene.collection.objects.link(sun)

    floor_mesh = bpy.data.meshes.new("clip_floor")
    floor_mesh.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
    floor_mesh.update()
    floor = bpy.data.objects.new("clip_floor", floor_mesh)
    scene.collection.objects.link(floor)
    mat = bpy.data.materials.new("clip_floor_mat")
    if mat.node_tree is None:
        mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (0.55, 0.57, 0.6, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.9
    floor_mesh.materials.append(mat)

    world = bpy.data.worlds.new("clip_world")
    if world.node_tree is None:
        world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.78, 0.82, 0.88, 1.0)
    bg.inputs["Strength"].default_value = 0.9
    scene.world = world
    return eevee[0]


def check_render_dir(path):
    target = Path(path).resolve()
    root = (paths.repo_root() / "renders").resolve()
    if root not in target.parents:
        raise SystemExit(f"--render-dir must be inside {root}")
    if target.exists() and (any(target.glob("frame_*.png")) or (target / "render_report.json").exists()):
        raise SystemExit(f"{target} already holds frames or a report; use a new versioned folder (never overwrite)")
    return target


def render_frames(scene, start, frames, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for f in frames:
        scene.frame_set(start + f)
        target = out_dir / f"frame_{f:04d}.png"
        scene.render.filepath = str(target)
        bpy.ops.render.render(write_still=True)
        written.append(str(target))
    return written


def main():
    opts = parse_args()
    clip = clips.load_clip(opts["clip"])
    out = Path(opts["out"]) if opts["out"] else None
    if out is not None:
        info = naming.classify(out.name, "shot-file")
        if not info or not info["ok"]:
            raise SystemExit(f"--out must be a shot file name like IKF_SC01_SH010_anim_v001.blend, got {out.name}")
        library = (paths.library_dir()).resolve()
        if library in Path(out).resolve().parents:
            raise SystemExit("refused: clips are applied to a copy, never saved into library\\")
        saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)
    render_dir = check_render_dir(opts["render_dir"]) if opts["render_dir"] else None

    bpy.ops.wm.open_mainfile(filepath=models.resolve(str(opts["blend"]), "acting"))
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = int(clip["fps"]), 1.0
    start = int(opts["start_frame"])
    last = clips.frame_count(clip)
    plan = clips.bone_plan(clip, opts["minimal"])
    arm, mesh = find_rig()
    done, action = apply_plan(arm, plan, start, clip["loop"])
    if action is not None:
        action.name = f"{arm.get('bfs_character', 'rig')}_{clip['id']}"
    scene.frame_start, scene.frame_end = start, start + last

    mid = start + last // 2
    proof = {"scale_applied": clips.effective_scale(clip, opts["minimal"])}
    if mesh is not None:
        a = cl.eval_positions(mesh, start)
        b = cl.eval_positions(mesh, mid)
        proof["max_vertex_shift_start_to_mid_m"] = round(max((p - q).length for p, q in zip(a, b)), 5)
    t0, t1 = evaluated_tails(arm, start, done["keyed"]), evaluated_tails(arm, mid, done["keyed"])
    proof["bone_tail_shift_start_to_mid_m"] = {
        bone: [round(c1 - c0, 4) for c0, c1 in zip(t0[bone], t1[bone])] for bone in t0}
    scene.frame_set(start)

    report = {
        "schema": "bs.apply-clip.v1", "clip": clip["id"], "source_blend": str(opts["blend"]),
        "minimal": opts["minimal"], "clip_minimal_movement": clip["minimal_movement"],
        "start_frame": start, "end_frame": start + last, "fps": int(clip["fps"]), "loop": clip["loop"],
        "action": action.name if action is not None else None,
        "fcurves": len(cl.fcurves_of(action)) if action is not None else 0,
        **done, **proof,
    }
    if render_dir is not None:
        frames = clips.proof_frames(last, opts["render_count"])
        report["render_engine"] = setup_render(scene, opts["size"], mesh_height(mesh))
        report["render_frames"] = frames
        report["render_files"] = render_frames(scene, start, frames, render_dir)
        report["render_size"] = opts["size"]
        (render_dir / "render_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if out is not None:
        report["saved"] = str(saveguard.safe_save_as(out))
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_APPLY_CLIP_OK", json.dumps({k: report[k] for k in ("clip", "minimal", "key_count", "skipped", "action")}))


def mesh_height(mesh):
    if mesh is None:
        return 1.8
    zs = [v.co.z for v in mesh.data.vertices]
    return max(zs) - min(zs)


if __name__ == "__main__":        # apply_mood.py imports the keying and proof-render steps from here
    main()
