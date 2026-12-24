"""Make the Blender scene of a take (bfs\\take.py), headless: set, character, sword, acting, camera, light, effects.

blender -b --factory-startup --python take_build.py -- --take <take.json> --out <projects\\...blend> [--report <json>]

The sword follows its own smooth path; the arms are solved to reach it, so the fist stays on the grip, and the feet
stay where the take puts them while the hips move. The scene is saved ready to render (take_render.py). The report
says what was checked: hand on grip, blade clear of the head and above the floor, camera smooth and not blocked.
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
from mathutils import Matrix, Quaternion, Vector  # noqa: E402

import apply_clip  # noqa: E402
import apply_mood  # noqa: E402
import take_effects  # noqa: E402
from bfs import clips, expressions, eyes, grip, models, mood, saveguard, take, transitions  # noqa: E402

ARMS = (("R", -1.0), ("L", 1.0))
BODY_BONES = ("spine", "chest", "neck", "head")


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"take": None, "out": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["take"] or not opts["out"]:
        raise SystemExit("--take and --out are required")
    return opts


def asset(value, kind="acting") -> Path:
    path = Path(models.resolve(str(value), kind))
    path = path if path.is_absolute() else REPO / path
    if not path.is_file():
        raise SystemExit(f"no file {value}")
    return path


def append(path, drop=("CAMERA",)):
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    kept = [o for o in dst.objects if o is not None and o.type not in drop]
    for ob in kept:
        bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    return kept


# ---- the body -------------------------------------------------------------------------------------

def turn_of(rotation, direction):
    """`rotation` (a bone's 3x3 in the armature) swung so the bone points along `direction`, twisting no more than
    needed."""
    swing = (rotation @ Vector((0.0, 1.0, 0.0))).rotation_difference(direction.normalized()).to_matrix()
    return swing @ rotation


def place_bone(pb, rotation):
    pb.matrix = Matrix.Translation(pb.head.copy()) @ rotation.to_4x4()
    bpy.context.view_layer.update()


def delta(pb):
    """How far a posed bone has turned from its rest."""
    return pb.matrix.to_3x3() @ pb.bone.matrix_local.to_3x3().inverted()


def limb(arm, upper, lower, end, target, pole, extra_end=0.0):
    """Aim two bones so the end of the second (plus `extra_end` along it) reaches `target`. Returns the miss in m."""
    pb = arm.pose.bones
    a, b = pb[upper], pb[lower]
    a.rotation_quaternion = b.rotation_quaternion = (1, 0, 0, 0)
    bpy.context.view_layer.update()
    root = a.head.copy()
    len_a, len_b = a.bone.length, b.bone.length + extra_end
    middle, tip = take.two_bone(tuple(root), tuple(target), len_a, len_b, tuple(pole))
    middle, tip = Vector(middle), Vector(tip)
    rest = a.bone.matrix_local.to_3x3()
    place_bone(a, turn_of(delta(a.parent) @ rest, middle - root))
    rest_b = b.bone.matrix_local.to_3x3()
    place_bone(b, turn_of(delta(a) @ rest_b, tip - middle))
    if end:
        e = pb[end]
        e.rotation_quaternion = (1, 0, 0, 0)
        bpy.context.view_layer.update()
    return (tip - Vector(target)).length


def channel(body, name, default):
    keys = body.get(name)
    if not keys:
        return lambda t: default
    field = "v" if "v" in keys[0] else ("rot" if "rot" in keys[0] else "at")
    return take.curve_of(keys, field)


def fist_of(arm, spec):
    """(side, solver arm) for the hand that grabs the sword, on a rig that says where its fist closes; else None."""
    for side, _ in ARMS:
        keys = spec["hands"].get(side, [])
        if not any(k.get("grab", 0.0) > 0 for k in keys):
            continue
        if f"bfs_grip_point_{side}" not in arm or f"bfs_grip_axis_{side}" not in arm:
            return None
        bones = arm.data.bones
        upper, lower, hand = (bones[f"{n}.{side}"] for n in ("upper_arm", "forearm", "hand"))
        if (hand.head_local - lower.tail_local).length > 0.002:
            raise SystemExit(f"the hand.{side} bone does not start where the forearm ends")
        rows = lambda m: tuple(tuple(row) for row in m)
        return side, {"hand_grip": tuple(arm[f"bfs_grip_point_{side}"]),
                      "hand_axis": tuple(arm[f"bfs_grip_axis_{side}"]),
                      "upper_len": upper.length, "lower_len": lower.length,
                      "forearm_rest": rows(lower.matrix_local.to_3x3()), "hand_rest": rows(hand.matrix_local.to_3x3())}
    return None


def take_hold(arm, side, fist, wanted, poses, states, keyed) -> dict:
    """Solve the held frames, put the arm there (eased in by the grab weight) and give the sword its place in the
    fist. Returns what the solver could not do comfortably."""
    solved = grip.solve(fist, wanted)
    pb = arm.pose.bones
    upper, lower, hand = (f"{n}.{side}" for n in ("upper_arm", "forearm", "hand"))
    in_hand = Matrix(grip.sword_in_hand(fist["hand_axis"]))
    held = []
    for frame, got in zip(wanted, solved):
        f, weight = frame["frame"], frame["weight"]
        for name in keyed:
            pb[name].rotation_quaternion, pb[name].location = poses[f - 1][name]
        bpy.context.view_layer.update()
        free = {name: pb[name].rotation_quaternion.copy() for name in (upper, lower, hand)}
        a = pb[upper]
        rest = a.bone.matrix_local.to_3x3()
        place_bone(a, turn_of(delta(a.parent) @ rest, Vector(got["elbow"]) - a.head))
        place_bone(pb[lower], Matrix(got["forearm"]))
        place_bone(pb[hand], Matrix(got["hand"]))
        for name in (upper, lower, hand):
            q = pb[name].rotation_quaternion.copy()
            if weight < 0.999:
                q = free[name].slerp(q, weight)
            poses[f - 1][name] = (q, poses[f - 1][name][1])
        if weight >= 0.999:
            held.append((frame, got))
    if not held:
        raise SystemExit("the hand never closes on the sword (grab never reaches 1)")
    turn = lambda got: [list(row) for row in (Matrix(got["hand"]) @ in_hand)]
    first = held[0]
    by_frame = {frame["frame"]: got for frame, got in held}
    for f, state in enumerate(states, 1):
        if f in by_frame:
            got = by_frame[f]
        elif f < first[0]["frame"]:
            got = first[1]                           # before the hand arrives the sword stands as it will be taken
        else:
            raise SystemExit(f"frame {f}: the hand lets go of the sword after taking it; a take holds it to the end")
        state["grip"], state["aim"] = tuple(got["grip"]), tuple(got["aim"])
        state["turn"] = turn(got)
    frames, got = [h[0] for h in held], [h[1] for h in held]
    facts = grip.facts(fist, frames, got)
    return {"hand": side, "held_frames": [frames[0]["frame"], frames[-1]["frame"]],
            "worst_miss_m": max(r["miss_m"] for r in facts), "worst_bend": max(r["bend"] for r in facts),
            "worst_turn": max(abs(r["turn"]) for r in facts), "worst_aim_off": max(r["aim_off"] for r in facts),
            "aim_off": [{"frame": r["frame"], "deg": r["aim_off"]} for r in facts if r["aim_off"] > 10.0],
            "frames": facts, "arm": fist, "wanted": wanted}       # what the solver saw, so a take can be tried without Blender


def animate_body(arm, spec, states, face_map) -> tuple:
    """Pose every frame, then key it all. Returns (per-frame facts, report)."""
    fps, total = spec["fps"], take.frame_count(spec)
    body = spec.get("body", {})
    root_at, turn = channel(body, "root", (0.0, 0.0, 0.0)), channel(body, "turn", 0.0)
    drop = channel(body, "hips_drop", 0.0)
    bends = {name: channel(body, name, (0.0, 0.0, 0.0)) for name in BODY_BONES}
    hands, feet = {}, {}
    for side, sign in ARMS:
        keys = spec["hands"][side]
        hands[side] = (take.curve_of(keys, "at"), take.curve_of(keys, "grab", 0.0),
                       take.curve_of(keys, "pole", [0.85 * sign, 0.45, -0.3]))
        keys = spec["feet"][side]
        feet[side] = (take.curve_of(keys, "at"), take.curve_of(keys, "yaw", 0.0),
                      take.curve_of(keys, "pole") if any("pole" in k for k in keys) else None,     # the knee's way
                      take.curve_of(keys, "pitch", 0.0))                                 # the foot tipped, degrees
    arm.animation_data_create()
    arm.animation_data.action = None
    pb = arm.pose.bones
    for bone in pb:
        bone.rotation_mode = "QUATERNION"
        bone.rotation_quaternion = (1, 0, 0, 0)
        bone.location = (0, 0, 0)
    keyed = ["root", "hips", *BODY_BONES]
    for side, _ in ARMS:
        keyed += [f"{n}.{side}" for n in ("upper_arm", "forearm", "hand", "thigh", "shin", "foot")]
    (x0, y0, z0), (x1, y1, z1) = face_map["head_box"]
    face_rest = [Vector((x, y0, z)) for x in (x0, x1) for z in (z0, z0 + (z1 - z0) * 0.72)]
    face_rest.append(Vector(((x0 + x1) / 2, y0, z0 + (z1 - z0) * 0.42)))
    eyes_rest = Vector(((x0 + x1) / 2, y0, z0 + (z1 - z0) * 0.25))
    poses, facts = [], []
    miss_hand, miss_foot, clear = [0.0, 0], [0.0, 0], [9.9, 0]
    fist, wanted = fist_of(arm, spec), []
    for f in range(1, total + 1):
        t = take.time_of(spec, f)
        for name in keyed:
            pb[name].rotation_quaternion = (1, 0, 0, 0)
        apply_clip.cl.set_world_offset(pb["root"], Vector(root_at(t)))
        m3 = pb["root"].bone.matrix_local.to_3x3()
        spin = Matrix.Rotation(math.radians(turn(t)), 3, "Z")
        pb["root"].rotation_quaternion = (m3.inverted() @ spin @ m3).to_quaternion()
        apply_clip.cl.set_world_offset(pb["hips"], Vector((0.0, 0.0, -drop(t))))
        for name in BODY_BONES:
            rx, ry, rz = bends[name](t)
            m3 = pb[name].bone.matrix_local.to_3x3()
            rot = (Matrix.Rotation(math.radians(rz), 3, "Z") @ Matrix.Rotation(math.radians(ry), 3, "Y")
                   @ Matrix.Rotation(math.radians(rx), 3, "X"))
            pb[name].rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
        bpy.context.view_layer.update()
        for side, sign in ARMS:
            at, grab, pole = hands[side]
            weight = max(0.0, min(1.0, grab(t)))
            solver = fist is not None and fist[0] == side and weight > 0.0
            goal = Vector(at(t)) if solver else Vector(at(t)).lerp(Vector(states[f - 1]["grip"]), weight)
            missed = limb(arm, f"upper_arm.{side}", f"forearm.{side}", f"hand.{side}", goal, Vector(pole(t)),
                          extra_end=pb[f"hand.{side}"].bone.length * 0.5)
            if solver:                                # solved after this pass, on the same body pose
                wanted.append({"frame": f, "weight": weight, "shoulder": tuple(pb[f"upper_arm.{side}"].head),
                               "grip": tuple(states[f - 1]["grip"]), "aim": tuple(states[f - 1]["aim"]),
                               "pole": tuple(pole(t)), "planted": grip.planted(states[f - 1], spec["_sword"])})
            elif weight > 0.99 and missed > miss_hand[0]:
                miss_hand = [missed, f]
        for side, sign in ARMS:
            at, yaw, knee, tip = feet[side]
            goal = Vector(at(t))
            ahead = Matrix.Rotation(math.radians(turn(t)), 3, "Z") @ Vector((0.25 * sign, -1.0, 0.0))     # unsaid: forward
            missed = limb(arm, f"thigh.{side}", f"shin.{side}", None, goal, Vector(knee(t)) if knee else ahead)
            if missed > miss_foot[0]:
                miss_foot = [missed, f]
            foot = pb[f"foot.{side}"]
            heading = Matrix.Rotation(math.radians(turn(t) + yaw(t)), 3, "Z")
            lean = Matrix.Rotation(math.radians(tip(t)), 3, heading @ Vector((1.0, 0.0, 0.0)))
            place_bone(foot, lean @ heading @ foot.bone.matrix_local.to_3x3())
        head = pb["head"]
        carry = head.matrix @ head.bone.matrix_local.inverted()
        facts.append({"face": [tuple(carry @ p) for p in face_rest], "eyes": tuple(carry @ eyes_rest),
                      "head_back": carry.inverted()})
        poses.append({name: (pb[name].rotation_quaternion.copy(), pb[name].location.copy()) for name in keyed})
    held = None
    if wanted:
        held = take_hold(arm, fist[0], fist[1], wanted, poses, states, keyed)
        miss_hand = [held["worst_miss_m"], max(held["frames"], key=lambda r: r["miss_m"])["frame"]]
    sword = spec["_sword"]
    for f, (state, fact) in enumerate(zip(states, facts), 1):       # the blade against the head, where it ended up
        back = fact.pop("head_back")
        for i in range(13):
            along = sword["tip_z"] * i / 12.0                       # pommel to tip
            p = back @ Vector(take.blade_point(state, along, sword))
            out = Vector((max(x0 - p.x, 0, p.x - x1), max(y0 - p.y, 0, p.y - y1), max(z0 - p.z, 0, p.z - z1)))
            d = out.length if out.length > 0 else -min(p.x - x0, x1 - p.x, p.y - y0, y1 - p.y, p.z - z0, z1 - p.z)
            if d < clear[0]:
                clear = [d, f]
    previous, jumps = {}, []
    for f, pose in enumerate(poses, 1):
        for name in keyed:
            q, loc = pose[name]
            if name in previous and q.dot(previous[name]) < 0:
                q.negate()
            if name in previous:                         # a joint that snaps round between two frames reads as a pop
                turned = math.degrees(2.0 * math.acos(max(-1.0, min(1.0, abs(q.dot(previous[name]))))))
                if turned > 35.0 * 30.0 / fps:
                    jumps.append([name, f, round(turned, 1)])
            previous[name] = q
            pb[name].rotation_quaternion = q
            pb[name].keyframe_insert("rotation_quaternion", frame=f)
            if name in ("root", "hips"):
                pb[name].location = loc
                pb[name].keyframe_insert("location", frame=f)
    return facts, {"hand_off_grip_m": [round(miss_hand[0], 3), miss_hand[1]],
                   "foot_off_place_m": [round(miss_foot[0], 3), miss_foot[1]],
                   "blade_to_head_m": [round(clear[0], 3), clear[1]], "joint_jumps": jumps[:60],
                   "grip": held}


def animate_face(arm, spec):
    plan = dict(spec.get("mood") or {"ranges": []}, schema="bs.mood-plan.v1", seconds=float(spec["seconds"]))
    plan.setdefault("behaviour", "hero")
    moods = mood.load_moods()
    behaviour = mood.load_behaviour(plan["behaviour"], moods)
    if spec.get("blinks"):               # the take times its own blinks: no random ones on top
        moods = {key: dict(m, face=dict(m["face"], blinks_per_min=0.0)) for key, m in moods.items()}
    base = clips.load_clip(REPO / "data" / "animations" / "idle-breathe.json")
    built = mood.build(plan, base, moods, behaviour, "take-face")
    track = take.resample_track(built["face"], spec["fps"], take.frame_count(spec))
    track = expressions.apply(track, spec.get("expressions", []), spec["fps"])
    track = eyes.apply_blinks(track, spec.get("blinks", []), spec["fps"])
    apply_mood.NAMES.clear()
    done, skipped = apply_mood.key_face(arm, track)
    return {"face_shown": done, "face_skipped": skipped, "blinking": eyes.blink_report(track["blink"], spec["fps"])}


# ---- sword, camera, light ------------------------------------------------------------------------

def hold_cut(items, frame, before):
    """At a cut, keep the old values until just before the middle of the two frames and jump there, so motion blur
    never smears one shot into the next. `items` are (owner, data path); `before` their values on the frame before.
    The two keys are 0.1 of a frame apart: Blender merges keys closer than 0.01."""
    now = [getattr(owner, path) for owner, path in items]
    now = [v.copy() if hasattr(v, "copy") else v for v in now]
    for at, values in ((frame - 0.6, before), (frame - 0.5, now)):
        for (owner, path), value in zip(items, values):
            setattr(owner, path, value)
            owner.keyframe_insert(path, frame=at)
    for (owner, path), value in zip(items, now):
        setattr(owner, path, value)


def straight_keys(*datablocks):
    """Linear between keys: every frame is keyed, so nothing may swing in between them."""
    for block in datablocks:
        if block.animation_data and block.animation_data.action:
            for curve in apply_clip.cl.fcurves_of(block.animation_data.action):
                for point in curve.keyframe_points:
                    point.interpolation = "LINEAR"


def key_sword(ob, spec, states, cam):
    """Place the blade on its path, its broad side turned to the camera."""
    sword = spec["_sword"]
    ob.rotation_mode = "QUATERNION"
    previous, last_y = None, Vector((0.0, -1.0, 0.0))
    new_shot = set(take.cuts(spec))
    items = [(ob, "location"), (ob, "rotation_quaternion")]
    for f, state in enumerate(states, 1):
        before = [ob.location.copy(), ob.rotation_quaternion.copy()]
        if "turn" in state:                  # held in a fist: the sword goes exactly where the hand has it
            turn = Matrix(state["turn"])
            q = turn.to_quaternion()
            if previous and q.dot(previous) < 0:
                q.negate()
            previous = q
            ob.rotation_quaternion = q
            ob.location = Vector(state["grip"]) - turn @ Vector((0.0, 0.0, sword["grip_z"]))
            if f in new_shot:
                hold_cut(items, f, before)
            ob.keyframe_insert("rotation_quaternion", frame=f)
            ob.keyframe_insert("location", frame=f)
            continue
        z = Vector(state["aim"])
        toward = Vector(cam[f - 1]["pos"]) - Vector(state["grip"])
        y = toward - z * toward.dot(z)
        if y.length < 0.15:
            y = last_y - z * last_y.dot(z)
        y.normalize()
        if y.dot(last_y) < 0:
            y.negate()
        if f > 1 and f not in new_shot:                  # a new shot turns the blade to its own camera at once
            eased = last_y.lerp(y, 0.35)
            y = (eased - z * eased.dot(z)).normalized()
        last_y = y.copy()
        x = y.cross(z).normalized()
        turn = Matrix((x, y, z)).transposed() @ Matrix.Rotation(math.radians(state["roll"]), 3, "Z")
        q = turn.to_quaternion()
        if previous and q.dot(previous) < 0:
            q.negate()
        previous = q
        ob.rotation_quaternion = q
        ob.location = Vector(state["grip"]) - turn @ Vector((0.0, 0.0, sword["grip_z"]))
        if f in new_shot:
            hold_cut(items, f, before)
        ob.keyframe_insert("rotation_quaternion", frame=f)
        ob.keyframe_insert("location", frame=f)
    straight_keys(ob)


def key_camera(spec, cam, facts, states):
    data = bpy.data.cameras.new("TakeCamera")
    data.sensor_width, data.sensor_fit = 36.0, "HORIZONTAL"
    data.clip_start, data.clip_end = 0.05, 300.0
    ob = bpy.data.objects.new("TakeCamera", data)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.scene.camera = ob
    data.dof.use_dof = True
    listed = take.shots(spec)
    new_shot = set(take.cuts(spec))
    ob.rotation_mode = "QUATERNION"
    previous = None
    items = [(ob, "location"), (ob, "rotation_quaternion"), (data, "lens"), (data.dof, "aperture_fstop"),
             (data.dof, "focus_distance")]
    for f, view in enumerate(cam, 1):
        before = [v.copy() if hasattr(v, "copy") else v for v in (getattr(o, p) for o, p in items)]
        focus_keys = [k for k in listed[view["shot"]]["keys"] if "focus" in k]
        pos, look = Vector(view["pos"]), Vector(view["look"])
        q = (look - pos).to_track_quat("-Z", "Y") @ Quaternion((0.0, 0.0, 1.0), math.radians(view["roll"]))
        if previous and q.dot(previous) < 0:
            q.negate()
        previous = q
        ob.location, ob.rotation_quaternion = pos, q
        data.lens, data.dof.aperture_fstop = view["lens"], view["fstop"]
        point = look
        if focus_keys:
            t = take.time_of(spec, f)
            now = [k for k in focus_keys if k["t"] <= t] or focus_keys[:1]
            after = [k for k in focus_keys if k["t"] > t]
            def where(key):
                if key["focus"] == "eyes":
                    return Vector(facts[f - 1]["eyes"])
                if key["focus"] == "look":
                    return look
                return Vector(take.anchor(key["focus"], f, states, spec["_sword"]))
            point = where(now[-1])
            if after and after[0]["t"] > now[-1]["t"]:
                k = (t - now[-1]["t"]) / (after[0]["t"] - now[-1]["t"])
                k = max(0.0, min(1.0, k))
                point = point.lerp(where(after[0]), k * k * (3 - 2 * k))
        data.dof.focus_distance = max(0.1, (point - pos).length)
        if f in new_shot:
            hold_cut(items, f, before)
        for item, path in items:
            item.keyframe_insert(path, frame=f)
    straight_keys(ob, data)
    if any(view["flash"] for view in cam):
        settings = bpy.context.scene.view_settings
        for f, view in enumerate(cam, 1):
            settings.exposure = spec.get("exposure", 0.0) + view["flash"]
            settings.keyframe_insert("exposure", frame=f)


def key_lights(spec, set_objects):
    total = take.frame_count(spec)
    times = [take.time_of(spec, f) for f in range(1, total + 1)]
    for item in spec.get("lights", []):
        light = bpy.data.lights.new(f"TAKE_{item['name']}", item.get("type", "AREA"))
        if light.type == "AREA":
            light.shape, light.size = "SQUARE", item.get("size", 1.0)
        else:
            light.shadow_soft_size = item.get("size", 0.25)
        ob = bpy.data.objects.new(light.name, light)
        bpy.context.scene.collection.objects.link(ob)
        keys = item["keys"]
        pos, look = take.curve_of(keys, "pos"), take.curve_of(keys, "look", [0.0, 0.0, 1.0])
        colour, power = take.curve_of(keys, "colour", [1.0, 1.0, 1.0]), take.curve_of(keys, "power")
        for f, t in enumerate(times, 1):
            ob.location = pos(t)
            ob.rotation_euler = (Vector(look(t)) - Vector(pos(t))).to_track_quat("-Z", "Y").to_euler()
            light.color, light.energy = colour(t), max(0.0, power(t))
            ob.keyframe_insert("location", frame=f)
            ob.keyframe_insert("rotation_euler", frame=f)
            light.keyframe_insert("color", frame=f)
            light.keyframe_insert("energy", frame=f)
    found = {}
    for prefix, keys in spec.get("set_lights", {}).items():
        lamps = [o for o in set_objects if o.type == "LIGHT" and o.name.startswith(prefix)]
        found[prefix] = len(lamps)
        scale = take.curve_of(keys, "scale", 1.0)
        tint = take.curve_of(keys, "colour") if any("colour" in k for k in keys) else None
        for ob in lamps:
            base = ob.data.energy
            for f, t in enumerate(times, 1):
                ob.data.energy = base * max(0.0, scale(t))
                ob.data.keyframe_insert("energy", frame=f)
                if tint:
                    ob.data.color = tint(t)
                    ob.data.keyframe_insert("color", frame=f)
    for name, keys in spec.get("materials", {}).items():
        mats = [m for m in bpy.data.materials if m.name.split(".")[0] == name and m.node_tree]
        found[name] = len(mats)
        strength = take.curve_of(keys, "strength")
        tint = take.curve_of(keys, "colour") if any("colour" in k for k in keys) else None
        for mat in mats:
            for node in mat.node_tree.nodes:
                if node.type == "EMISSION":
                    sockets = (node.inputs["Strength"], node.inputs["Color"])
                elif node.type == "BSDF_PRINCIPLED":
                    sockets = (node.inputs["Emission Strength"], node.inputs["Emission Color"])
                else:
                    continue
                for f, t in enumerate(times, 1):
                    sockets[0].default_value = max(0.0, strength(t))
                    sockets[0].keyframe_insert("default_value", frame=f)
                    if tint and not sockets[1].is_linked:
                        sockets[1].default_value = (*tint(t), 1.0)
                        sockets[1].keyframe_insert("default_value", frame=f)
    world = bpy.data.worlds.new("TakeWorld")
    world.use_nodes = True
    bpy.context.scene.world = world
    background = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    keys = spec.get("world") or [{"t": 0.0, "colour": [0.004, 0.006, 0.012], "strength": 1.0}]
    colour, strength = take.curve_of(keys, "colour"), take.curve_of(keys, "strength", 1.0)
    for f, t in enumerate(times, 1):
        background.inputs["Color"].default_value = (*colour(t), 1.0)
        background.inputs["Strength"].default_value = strength(t)
        background.inputs["Color"].keyframe_insert("default_value", frame=f)
        background.inputs["Strength"].keyframe_insert("default_value", frame=f)
    return found


def blocked_views(spec, cam, set_names) -> list:
    """Frames where a piece of the set stands between the camera and what it looks at."""
    scene = bpy.context.scene
    out = []
    for f in range(1, take.frame_count(spec) + 1, 4):
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        pos, look = Vector(cam[f - 1]["pos"]), Vector(cam[f - 1]["look"])
        ray = look - pos
        hit, where, _, _, ob, _ = scene.ray_cast(graph, pos, ray.normalized(), distance=ray.length * 0.8)
        if hit and ob.name in set_names:
            out.append([f, ob.name, round((where - pos).length, 2)])
    return out


def main():
    opts = parse_args()
    spec = take.load(opts["take"])
    out = Path(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    saveguard.check_write_path(out)
    if opts["report"]:
        saveguard.check_write_path(opts["report"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = int(spec["fps"])
    total = take.frame_count(spec)
    scene.frame_start, scene.frame_end = 1, total

    character = append(asset(spec["assets"]["character"]), drop=("CAMERA", "LIGHT"))
    arm = next(o for o in character if o.type == "ARMATURE")
    face_map = json.loads(asset(spec["assets"]["face_map"], "face_map").read_text(encoding="utf-8"))
    blade = next(o for o in append(asset(spec["assets"]["sword"]), drop=("CAMERA", "LIGHT"))
                 if o.type == "MESH" and "bfs_grip" in o)
    tip = float(blade["bfs_tip"][2]) if "bfs_tip" in blade else max(v.co.z for v in blade.data.vertices)
    grip_z = float(blade["bfs_grip"][2])
    base_z = float(blade["bfs_blade_base"][2]) if "bfs_blade_base" in blade else grip_z + 0.18
    spec["_sword"] = {"grip_z": grip_z, "tip_z": tip, "base_z": base_z}

    cam = take.camera_path(spec)
    states = take.sword_path(spec)
    facts, body_report = animate_body(arm, spec, states, face_map)
    face_report = animate_face(arm, spec)
    key_sword(blade, spec, states, cam)
    partners = []
    for extra in spec.get("partners", []):              # other characters acting in the same take
        other = append(asset(extra["character"]), drop=("CAMERA", "LIGHT"))
        second = next(o for o in other if o.type == "ARMATURE")
        second_map = json.loads(asset(extra["face_map"], "face_map").read_text(encoding="utf-8"))
        own = take.partner_spec(spec, extra)
        _, second_body = animate_body(second, own, states, second_map)
        partners.append({"name": extra.get("name", second.name), "armature": second.name,
                         **second_body, **animate_face(second, own)})

    set_objects = append(asset(spec["assets"]["set"]), drop=("CAMERA",))
    empties = {o.name: tuple(o.matrix_world.translation) for o in set_objects if o.type == "EMPTY"}
    key_camera(spec, cam, facts, states)
    lamps = key_lights(spec, set_objects)
    set_names = {o.name for o in set_objects if o.type == "MESH"}
    effects = take_effects.draw(spec.get("vfx", []), {
        "total": total, "fps": spec["fps"], "camera": cam, "sword_states": states, "sword": spec["_sword"],
        "empties": empties, "face": [f["face"] for f in facts]})
    for ob in scene.collection.all_objects:             # lamps light the scene; they are not things to be seen
        if ob.type == "LIGHT":
            ob.visible_camera = False
    blocked = blocked_views(spec, cam, set_names)
    covered = []
    for f, (view, fact, state) in enumerate(zip(cam, facts, states), 1):
        along = (spec["_sword"]["tip_z"] * i / 24.0 for i in range(25))
        points = [take.blade_point(state, a, spec["_sword"]) for a in along]
        if take.crosses_face(view, points, fact["face"]):
            covered.append(f)

    scene.frame_set(1)
    scene["bfs_take"] = json.dumps({"code": spec["code"], "version": spec["version"],
                                    "exposure": spec.get("exposure", 0.0), "resolution": spec["resolution"],
                                    "shutter": spec.get("shutter", 0.4)})
    scene.render.resolution_x, scene.render.resolution_y = spec["resolution"]
    lowest = min(min(take.blade_point(s, spec["_sword"]["tip_z"], spec["_sword"])[2] for s in states), 9.0)
    speed = [0.0] + [take.length(take.sub(b_["grip"], a_["grip"])) * spec["fps"]
                     + 0.5 * take.length(take.sub(b_["aim"], a_["aim"])) * spec["fps"]
                     for a_, b_ in zip(states, states[1:])]
    switches = transitions.check(cam, take.shots(spec), [x["eyes"] for x in facts], speed, spec["fps"])
    report = {"schema": "bs.take-report.v1", "frames": total, "fps": spec["fps"], "cuts": switches,
              "camera": take.smoothness(cam, spec["fps"]), **body_report, "lowest_blade_tip_m": round(lowest, 3),
              **face_report, "partners": partners, "set_lights": lamps, "set_anchors": sorted(empties), "blocked_views": blocked[:40],
              "effects": effects["effects"], "bolts_dropped_for_face": effects["dropped_for_face"],
              "sword_over_face_frames": covered,
              "face_points": [[[round(v, 4) for v in p] for p in f["face"]] for f in facts],
              "triangles_objects": len(scene.collection.all_objects)}
    report["saved"] = str(saveguard.safe_save_as(out))
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_TAKE_BUILD_OK", json.dumps({"saved": report["saved"]}))


if __name__ == "__main__":
    main()
