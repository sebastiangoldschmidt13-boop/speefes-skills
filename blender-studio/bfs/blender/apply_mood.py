"""Put a mood, or a shot's feelings over time, on a character, headless.

blender -b --factory-startup --python apply_mood.py -- --blend <character or anim .blend>
        (--plan <mood-plan.json> | --mood <id> | --stills <id,id,...>)
        [--base walk-cycle] [--behaviour plain] [--seconds 2] [--out <projects\\...blend>]
        [--render-dir <renders\\...>] [--frame 24] [--size 480x600] [--report <json>]

--plan / --mood   key the whole shot: body (a new action, as apply_clip makes it), blinking (eyelid bones from
                  add_face_parts.py, else the face rig's lids, else a blink shape key), eye movement and pupil size (look
                  and pupil bones, or the face rig's eyes), the mouth, the brow bones and the glowing eyes'
                  strength, whatever the character has. Saved with --out.
--stills          for each mood: key it, render one frame into --render-dir as <id>.png, and measure the pose. Nothing
                  is saved. This is how moods are compared.
--view head       frames the face for --stills (default body).
--express <x>     multiplies how strongly the behaviour shows feelings (a cartoon about 1.35, realism 0.75).
--hold <n>        animate on twos or threes: hold every pose n frames.
--mouth <mouth.json> [--mouth-at <s>]   a spoken line on top of the moods (also plan "speech")
--bone-map <id>   a rig with other bone names (data/proportions/bone-maps, e.g. mixamo); found by itself when the
                  head's name matches. The armature must not be rotated or scaled.
--hang <deg>      how far from straight down relaxed arms hang (default 8); the rig's own rest angle is taken out first.
                  --hang rest keeps the rig's rest arms (an A-pose stays an A-pose).

A blink or mouth shape key is used only where the face map (face_scan.py) says it acts on the real eyes or mouth; on a
painted face without a map it is left alone, because a misplaced one distorts the face.

Moods go on BEFORE jiggle and cloth or hair bakes: a new movement makes an old bake wrong, so a file that already holds
a bake is refused for --out. Parts the character cannot show are listed in the report as skipped.
Maths: bfs\\mood.py. Data: data\\moods, data\\behaviours.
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
from mathutils import Matrix, Vector  # noqa: E402

import apply_clip  # noqa: E402
import charlib as cl  # noqa: E402
from bfs import bonemap, clips, curves, face, facemap, lids, models, mood, mouthshape, paths, proportions, saveguard  # noqa: E402
from bfs import eyes as eye_rules  # noqa: E402

NAMES = {}          # our standard bone name -> this rig's name, for rigs that name bones their own way
MAP = {}            # the whole bone map in use (it may merge two of our bones into one of the rig's)


def own(name):
    """This rig's name for one of our standard bones."""
    return NAMES.get(name, name)


def choose_names(arm, wanted):
    """Fill NAMES from a bone map (data/proportions/bone-maps): the one asked for, or the one whose head the rig has."""
    NAMES.clear()
    MAP.clear()
    folder = REPO / "data" / "proportions" / "bone-maps"
    if wanted:
        path = folder / f"{wanted}.json"
        if not path.is_file():
            raise SystemExit(f"no bone map {wanted}; have {', '.join(p.stem for p in sorted(folder.glob('*.json')))}")
        MAP.update(proportions.load_bone_map(path))
        NAMES.update(MAP["map"])
        return wanted
    ident, found = bonemap.detect([b.name for b in arm.data.bones], folder)
    if found:
        MAP.update(found)
        NAMES.update(found["map"])
        return ident
    if ident == "standard" or "head" in arm.data.bones:
        return "standard"
    raise SystemExit("this rig does not use our bone names and no bone map fits: give --bone-map")


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "plan": None, "mood": None, "stills": None, "base": None, "behaviour": None,
            "seconds": "2", "out": None, "render-dir": None, "frame": "24", "size": "480x600", "report": None,
            "hang": str(mood.ARM_HANG_DEG), "bone-map": None, "view": "body", "express": "1.0", "hold": "1",
            "mouth": None, "mouth-at": "0"}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or sum(bool(opts[k]) for k in ("plan", "mood", "stills")) != 1:
        raise SystemExit("--blend and exactly one of --plan, --mood, --stills are required")
    if opts["view"] not in ("body", "head"):
        raise SystemExit("--view is body or head")
    if opts["stills"] and (not opts["render-dir"] or opts["out"]):
        raise SystemExit("--stills needs --render-dir and saves no .blend")
    return opts


def baked_things():
    found = []
    for ob in bpy.data.objects:
        for m in ob.modifiers:
            if m.type == "CLOTH" and m.point_cache.is_baked:
                found.append(f"cloth on {ob.name}")
        for ps in getattr(ob, "particle_systems", []):
            if ps.point_cache.is_baked:
                found.append(f"hair on {ob.name}")
    return found


def shape_meshes(arm):
    """The character's own meshes with shape keys (a drawn mouth is keyed on its own)."""
    return [o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == arm and o.data.shape_keys
            and o.get("bfs_part") not in ("mouth", "lids")]


def drawn_mouths(arm):
    return [o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == arm
            and o.get("bfs_part") == "mouth"]


def key_mouth(arm, meshes, allowed, why, frames, track, done, skipped):
    """The drawn mouth first, then the character's own mouth_open shape, then a jaw bone."""
    mouths = drawn_mouths(arm)
    if mouths:
        for shape, values in mouthshape.key_values(track).items():
            key_shape(mouths, shape, frames, values)
        done.append("drawn mouth")
        return
    if "mouth_open" in allowed and key_shape(meshes, "mouth_open", frames, track["mouth"]):
        done.append("shape key mouth_open")
        return
    jaw = own("jaw")
    if jaw in arm.pose.bones and any(g.name == jaw for o in bpy.data.objects if o.type == "MESH"
                                     and o.find_armature() == arm for g in o.vertex_groups) \
            and arm.get("bfs_jaw_style") != "strip":
        for f, v in zip(frames, track["mouth"]):
            apply_clip.key_rot(arm.pose.bones[jaw], (v * curves.DEFAULT_MAX_JAW_DEG, 0.0, 0.0), f)
        done.append("jaw bone")
        return
    has = any("mouth_open" in m.data.shape_keys.key_blocks for m in meshes)
    skipped.append(f"mouth: {why if has else 'no drawn mouth (add_face_parts.py --parts mouth), shape key or jaw bone'}")


def painted(arm):
    """True when a mesh of the character takes its colour from an image: its face may be painted, not modelled."""
    return any(node.type == "TEX_IMAGE" for ob in bpy.data.objects if ob.type == "MESH" and ob.find_armature() == arm
               for slot in ob.material_slots if slot.material and slot.material.node_tree
               for node in slot.material.node_tree.nodes)


def usable_shapes(arm):
    """(shape key names that may be keyed, why the others may not)."""
    if "bfs_face_map" in arm:
        aligned = json.loads(arm["bfs_face_map"]).get("shape_keys_aligned") or {}
        return {n for n, ok in aligned.items() if ok}, "the face map says it does not act where the eyes or mouth are"
    if painted(arm):
        return set(), "painted face without a face map (run face_scan.py and add_face_parts.py)"
    return {"blink", "mouth_open"}, ""


def key_shape(meshes, shape, frames, values):
    blocks = [m.data.shape_keys.key_blocks[shape] for m in meshes if shape in m.data.shape_keys.key_blocks]
    for block in blocks:
        for f, v in zip(frames, values):
            block.value = v
            block.keyframe_insert("value", frame=f)
    return bool(blocks)


def key_eyes(arm, frames, track, done, skipped):
    """Where the eyes look and how big the pupils are: look and pupil bones (add_face_parts) or the face rig's eyes."""
    looks = [b for b in ("look.L", "look.R") if b in arm.pose.bones]
    rig_eyes = [b for b in face.EYE_BONES if b in arm.pose.bones]
    gaze = arm["bfs_gaze"] if "bfs_gaze" in arm else None
    if gaze and "pupil.L" in arm.pose.bones:                     # the pupil looks about inside a still iris
        for name in ("pupil.L", "pupil.R"):
            pb = arm.pose.bones[name]
            for f, x, y in zip(frames, track["look_x"], track["look_y"]):
                apply_clip.key_loc(pb, (x * gaze[0], 0.0, y * gaze[1]), f)
        done.append("moving pupils")
    elif looks:
        left, right, up = arm["bfs_look_range"]
        for name in looks:
            pb = arm.pose.bones[name]
            for f, x, y in zip(frames, track["look_x"], track["look_y"]):
                apply_clip.key_loc(pb, (x * (right if x >= 0 else left), 0.0, y * up), f)    # +X is the character's left
        done.append("moving eyes")
    elif rig_eyes:
        for name in rig_eyes:
            pb = arm.pose.bones[name]
            m3 = cl.rest3(pb)
            for f, x, y in zip(frames, track["look_x"], track["look_y"]):
                (_, yaw), (_, pitch) = face.gaze_rotation(x * face.GAZE_YAW_MAX_DEG, y * face.GAZE_PITCH_MAX_DEG)
                rot = Matrix.Rotation(pitch, 3, cl.AXIS_X) @ Matrix.Rotation(yaw, 3, cl.AXIS_Z)
                pb.rotation_mode = "QUATERNION"
                pb.rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
                pb.keyframe_insert("rotation_quaternion", frame=f)
        done.append("face rig eyes")
    else:
        skipped.append("eye movement: no look bones (add_face_parts.py --parts pupils) or face-rig eyes")
    pupils = [b for b in ("pupil.L", "pupil.R") if b in arm.pose.bones]
    bounds = eye_rules.scale_range(arm["bfs_pupil_ratio"]) if "bfs_pupil_ratio" in arm else None
    for name in pupils:
        pb = arm.pose.bones[name]
        axes = pb.bone.matrix_local.to_3x3()
        for f, size in zip(frames, track["pupil"]):
            if bounds:                                                # never a huge pupil, never a dot
                size = max(bounds[0], min(bounds[1], size))
            size = min(size, arm.get("bfs_pupil_max", size))          # a pupil never outgrows its iris
            # the bone points forward: scale the two of its axes that lie in the face plane
            pb.scale = tuple(1.0 if abs(axes.col[i].y) > 0.7 else size for i in range(3))
            pb.keyframe_insert("scale", frame=f)
    if pupils:
        done.append("pupils")
    else:
        skipped.append("pupil size: no pupil bones")


def mesh_lids(arm):
    """The mesh lids (lid_mesh.py) as (object, {side: measured eye}), or (None, None)."""
    ob = next((o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == arm
               and o.get("bfs_part") == "lids"), None)
    return (ob, json.loads(arm["bfs_lid_mesh"])) if ob and "bfs_lid_mesh" in arm else (None, None)


def key_mesh_lids(ob, eyes, track, frames):
    keys = ob.data.shape_keys
    if keys.animation_data:
        keys.animation_data.action = None
    none = [0.0] * len(frames)
    for side, eye in eyes.items():
        pick = lambda key: track.get(f"{key}_{side}", track.get(key)) or none
        values = [lids.key_values(v, tilt, low, eye["width"], eye["height"])
                  for v, tilt, low in zip(pick("blink"), pick("lid_tilt"), pick("lower_lid"))]
        for part in lids.KEYS:
            key_shape([ob], f"{side}_{part}", frames, [row[part] for row in values])


def key_face(arm, track):
    """Key blink, mouth, brows and eye glow on whatever the character has. Returns (done, skipped)."""
    done, skipped = [], []
    frames = range(1, track["frames"] + 1)
    meshes = shape_meshes(arm)
    for mesh in meshes + drawn_mouths(arm):
        if mesh.data.shape_keys.animation_data:
            mesh.data.shape_keys.animation_data.action = None
        for block in mesh.data.shape_keys.key_blocks[1:]:
            block.value = 0.0
    allowed, why = usable_shapes(arm)

    side_of = lambda key, name: track.get(f"{key}_{name[-1]}", track.get(key))      # a side's own track wins
    eyelids = [b for b in ("eyelid.L", "eyelid.R") if b in arm.pose.bones]
    rig_lids = [b for b in face.LID_BONES if b in arm.pose.bones]
    sheet, measured = mesh_lids(arm)
    if sheet:
        key_mesh_lids(sheet, measured, track, frames)
        done.append("mesh lids")
    elif eyelids:
        closed, forward = arm["bfs_eyelid_scale"], arm["bfs_eyelid_forward"]
        for name in eyelids:
            pb = arm.pose.bones[name]
            for f, v in zip(frames, side_of("blink", name)):
                pb.scale = (1.0, face.lid_bone_scale(v, closed), 1.0)
                pb.keyframe_insert("scale", frame=f)
                apply_clip.key_loc(pb, (0.0, -forward if v > 0.02 else 0.0, 0.0), f)    # out of the face while it shows
            tilt = side_of("lid_tilt", name)
            if tilt:                                  # positive: the inner end comes down (anger); negative: sorrow
                sign = -1.0 if name.endswith(".L") else 1.0
                for f, v in zip(frames, tilt):
                    apply_clip.key_rot(pb, (0.0, sign * v, 0.0), f)
        done.append("eyelid bones")
        for name in ("lowerlid.L", "lowerlid.R"):
            raised = side_of("lower_lid", name)
            if name not in arm.pose.bones or raised is None:
                continue
            pb = arm.pose.bones[name]
            for f, v in zip(frames, raised):
                pb.scale = (1.0, face.lid_bone_scale(v, arm["bfs_lowerlid_scale"]), 1.0)
                pb.keyframe_insert("scale", frame=f)
                out_by = arm.get("bfs_lowerlid_forward", forward)
                apply_clip.key_loc(pb, (0.0, -out_by if v > 0.02 else 0.0, 0.0), f)
            done.append(f"lower lid {name[-1]}")
    elif rig_lids:
        closed = arm.get("bfs_lid_closed_scale", face.DEFAULT_LID_CLOSED_SCALE)
        for name in rig_lids:
            pb = arm.pose.bones[name]
            for f, v in zip(frames, track["blink"]):
                pb.scale = (1.0, face.lid_bone_scale(v, closed), 1.0)
                pb.keyframe_insert("scale", frame=f)
        done.append("face rig lids")
    elif "blink" in allowed and key_shape(meshes, "blink", frames, track["blink"]):
        done.append("shape key blink")
    else:
        has = any("blink" in m.data.shape_keys.key_blocks for m in meshes)
        skipped.append(f"blink and half-closed eyes: {why if has else 'no lid bones or blink shape key'}")

    key_mouth(arm, meshes, allowed, why, frames, track, done, skipped)

    glow = [m for m in bpy.data.materials if m.name.startswith("BFS_glow_") and m.node_tree]
    for mat in glow:
        socket = next(n for n in mat.node_tree.nodes if n.type == "EMISSION").inputs["Strength"]
        if "bfs_glow_base" not in mat:
            mat["bfs_glow_base"] = socket.default_value
        for f, v in zip(frames, track["glow"]):
            socket.default_value = mat["bfs_glow_base"] * v
            socket.keyframe_insert("default_value", frame=f)
    if glow:
        done.append("glowing eyes")

    key_eyes(arm, frames, track, done, skipped)

    brows = [b for b in ("brow.L", "brow.R") if b in arm.pose.bones]
    if brows:
        unit = arm.data.bones[own("head")].length
        for name in brows:
            pb = arm.pose.bones[name]
            side = 1.0 if name.endswith(".L") else -1.0        # about +Y: positive lifts the left brow's inner end
            for f, raised, tilt in zip(frames, side_of("brow_raise", name), side_of("brow_inner_up_deg", name)):
                apply_clip.key_rot(pb, (0.0, side * tilt, 0.0), f)
                apply_clip.key_loc(pb, (0.0, 0.0, raised * unit), f)
        done.append("brow bones")
    else:
        skipped.append("eyebrows: no brow.L and brow.R bones (add_face_parts.py makes them)")
    return done, skipped


def apply_built(arm, built, hang):
    clip = built["clip"]
    data = dict(MAP) or None
    plan = bonemap.translate(clips.bone_plan(clip), data)
    body, action = apply_clip.apply_plan(arm, plan, 1, False)
    if action is not None:
        action.name = f"{arm.get('bfs_character', 'rig')}_{clip['id']}"
    built["report"]["arms_lowered_deg"] = {} if hang is None else apply_clip.hang_arms(arm, plan, hang, data)
    done, skipped = key_face(arm, built["face"])
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, built["face"]["frames"]
    scene.render.fps = mood.FPS
    skipped += [f"bone {b}" for b in body["skipped"]]
    return done, skipped


def measure(arm, frame):
    """Facts from the posed rig at one frame (character faces -Y)."""
    bpy.context.scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    pose = arm.evaluated_get(dg).pose.bones
    world = lambda p: arm.matrix_world @ p

    def pitch(name):
        d = (world(pose[name].tail) - world(pose[name].head)).normalized()
        return round(math.degrees(math.atan2(-d.y, d.z)), 2)

    out = {}
    for name in ("head", "chest"):
        if own(name) in pose:
            out[f"{name}_forward_deg"] = pitch(own(name))
    if own("hand.L") in pose and own("hand.R") in pose:
        left, right = world(pose[own("hand.L")].tail), world(pose[own("hand.R")].tail)
        out["hands_apart_m"] = round((left - right).length, 4)
        out["hands_forward_m"] = round(-(left.y + right.y) / 2.0, 4)
        out["hands_height_m"] = round((left.z + right.z) / 2.0, 4)
    for side in ("L", "R"):
        name = f"brow.{side}"
        if name in pose:
            # how the brow moved on the head (the head's own turn and tilt taken out)
            head = pose[own("head")].matrix @ pose[own("head")].bone.matrix_local.inverted()
            m = head.inverted() @ pose[name].matrix @ pose[name].bone.matrix_local.inverted()
            centre = pose[name].bone.head_local
            inward = Vector((-0.05 if side == "L" else 0.05, 0.0, 0.0))
            out[f"brow_{side}_inner_above_centre_m"] = round((m @ (centre + inward)).z - (m @ centre).z, 5)
            out[f"brow_{side}_raise_m"] = round((m @ centre).z - centre.z, 5)
        if f"look.{side}" in pose:
            look = pose[f"look.{side}"]
            moved = look.bone.matrix_local.to_3x3() @ look.location
            out[f"look_{side}_moved_m"] = [round(moved.x, 5), round(moved.z, 5)]
        if f"pupil.{side}" in pose:
            pupil = pose[f"pupil.{side}"]
            moved = pupil.bone.matrix_local.to_3x3() @ pupil.location
            out[f"pupil_{side}_moved_m"] = [round(moved.x, 5), round(moved.z, 5)]
            out[f"pupil_{side}_scale"] = [round(v, 3) for v in pupil.scale]
        lid = f"eyelid.{side}"
        if lid in pose:
            out[f"eyelid_{side}_scale"] = round(pose[lid].scale[1], 3)
    sheet, measured = mesh_lids(arm)
    if sheet:
        for block in sheet.data.shape_keys.key_blocks[1:]:
            out[f"lid_{block.name}"] = round(block.value, 4)
    for mesh in shape_meshes(arm) + drawn_mouths(arm):
        for shape in ("blink",) + mouthshape.KEYS:
            block = mesh.data.shape_keys.key_blocks.get(shape)
            if block:
                out[shape] = round(block.value, 4)
    return out


def still_camera(scene, arm, view):
    cam = scene.camera
    if view == "head":                       # straight at the face, to read eyes and brows
        bone = arm.data.bones[own("head")]
        centre = arm.matrix_world @ ((bone.head_local + bone.tail_local) / 2.0)
        cam.data.type, cam.data.ortho_scale = "ORTHO", bone.length * 1.9
        cam.location = centre + Vector((0.0, -3.0, 0.0))
        cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)
        return
    cam.data.lens, cam.data.sensor_width, cam.data.sensor_fit = 50, 36, "AUTO"
    centre = Vector((0.0, 0.0, 0.98))
    direction = Vector((-0.42, -1.0, 0.08)).normalized()
    pos = centre + direction * 3.05
    cam.location = pos
    cam.rotation_euler = (centre - pos).to_track_quat("-Z", "Y").to_euler()


def read_speech(plan):
    """[(at_s, mouth curve)] for the plan's spoken lines; a path is taken from the repo when it is not absolute."""
    out = []
    for line in plan.get("speech", []):
        path = Path(line["curve"])
        path = path if path.is_absolute() else REPO / path
        if not path.is_file():
            raise SystemExit(f"no mouth curve {line['curve']}: make it with `python -m voicelab mouth`")
        out.append((float(line["at_s"]), curves.validate_mouth(json.loads(path.read_text(encoding="utf-8")))))
    return out


def main():
    opts = parse_args()
    moods = mood.load_moods()
    plan = json.loads(Path(opts["plan"]).read_text(encoding="utf-8")) if opts["plan"] else None
    behaviour = mood.load_behaviour(opts["behaviour"] or (plan or {}).get("behaviour") or "plain", moods)
    strength = float(opts["express"])
    if not 0.2 <= strength <= 2.0:
        raise SystemExit("--express is 0.2 to 2 (how strongly feelings show)")
    behaviour = dict(behaviour, expressiveness=max(0.2, min(1.5, behaviour["expressiveness"] * strength)))
    on_twos = int(opts["hold"])
    if not 1 <= on_twos <= 4:
        raise SystemExit("--hold is 1 to 4 frames")
    base_id = opts["base"] or (plan or {}).get("base") or "walk-cycle"
    if base_id.endswith(".json"):                       # a compiled clip (animate.py --clip-out)
        base_path = Path(base_id) if Path(base_id).is_absolute() else REPO / base_id
    else:
        base_path = REPO / "data" / "animations" / f"{base_id}.json"
    if not base_path.is_file():
        raise SystemExit(f"no base clip {base_id}: a name from data\\animations or a clip file")
    base_clip = clips.load_clip(base_path)
    if base_clip.get("arm_hang_deg") is not None:         # a compiled animation already rests its arms
        opts["hang"] = "rest"
    seconds = float(opts["seconds"])
    hang = None if opts["hang"] == "rest" else float(opts["hang"])
    if hang is not None and not 0.0 <= hang <= 60.0:
        raise SystemExit("--hang is 0 to 60 degrees, or rest")
    out = Path(opts["out"]) if opts["out"] else None
    if out:
        if paths.library_dir().resolve() in out.resolve().parents:
            raise SystemExit("refused: a mood goes on a project copy, never into library\\")
        if out.suffix.lower() != ".blend":
            raise SystemExit("--out must be a .blend")
        saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)
    render_dir = Path(apply_clip.check_render_dir(opts["render-dir"])) if opts["render-dir"] else None

    bpy.ops.wm.open_mainfile(filepath=models.resolve(str(opts["blend"]), "acting"))
    arm, mesh = apply_clip.find_rig()
    bone_names = choose_names(arm, opts["bone-map"])
    if any(abs(a - b) > 1e-4 for a, b in zip(arm.matrix_world.to_quaternion(), (1.0, 0.0, 0.0, 0.0))) \
            or any(abs(v - 1.0) > 1e-4 for v in arm.matrix_world.to_scale()):
        raise SystemExit("the armature is rotated or scaled (usual after an import): apply its transforms first "
                         "(Object > Apply > All Transforms), then run this again")
    bakes = baked_things()
    if out and bakes:
        raise SystemExit(f"refused: {', '.join(bakes)} was baked for the old movement. Put the mood on the file from "
                         "before the bake, then bake again.")
    report = {"schema": "bfs.mood-apply.v1", "blend": str(opts["blend"]), "base": base_id, "bone_names": bone_names,
              "behaviour": behaviour["id"], "baked_in_source": bakes}

    if opts["stills"]:
        ids = [m.strip() for m in opts["stills"].split(",") if m.strip()]
        apply_clip.setup_render(bpy.context.scene, opts["size"], 1.83)
        still_camera(bpy.context.scene, arm, opts["view"])
        render_dir.mkdir(parents=True, exist_ok=True)
        report["stills"] = {}
        for mid in ids:
            built = mood.hold(mood.build(mood.single(mid, seconds, behaviour["id"]), base_clip, moods, behaviour,
                                         f"mood-{mid}"), on_twos)
            done, skipped = apply_built(arm, built, hang)
            report["arms_lowered_deg"] = built["report"]["arms_lowered_deg"]
            # a frame near the asked one where the eyes are not in a blink
            asked = min(int(opts["frame"]), built["face"]["frames"])
            rest = min(built["face"]["blink"])
            frame = min(range(1, built["face"]["frames"] + 1),
                        key=lambda f: (built["face"]["blink"][f - 1] > rest + 0.01, abs(f - asked)))
            facts = measure(arm, frame)
            path = render_dir / f"{mid}.png"
            if path.exists():
                raise SystemExit(f"{path} exists, use a new folder")
            bpy.context.scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            report["stills"][mid] = {"frame": frame, "facts": facts, "tempo": built["report"]["tempo"]}
            report["shown"], report["skipped"] = done, skipped
    else:
        if opts["mood"]:
            plan = mood.single(opts["mood"], seconds, behaviour["id"])
        if opts["mouth"]:
            plan = dict(plan, speech=plan.get("speech", []) + [{"at_s": float(opts["mouth-at"]),
                                                                "curve": opts["mouth"]}])
        mood.validate_plan(plan, moods, behaviour)
        built = mood.hold(mood.build(plan, base_clip, moods, behaviour, "mood-shot", read_speech(plan)), on_twos)
        done, skipped = apply_built(arm, built, hang)
        report.update(built["report"])
        report["shown"], report["skipped"] = done, skipped
        report["facts_by_frame"] = {f: measure(arm, f) for f in sorted(
            {1, built["face"]["frames"], *range(1, built["face"]["frames"] + 1, 12)})}
        if out:
            report["saved"] = str(saveguard.safe_save_as(out))
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_APPLY_MOOD_OK", json.dumps({"shown": report.get("shown"), "skipped": report.get("skipped"),
                                           "saved": report.get("saved")}))


if __name__ == "__main__":
    main()
