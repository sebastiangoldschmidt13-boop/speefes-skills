"""Blender side of the animation guard. Called by `python -m bfs.animguard`, never run by hand.

    --mode measure --blend <file> --out <json> [--floor 0.0] [--frames a:b]
        Opens the file, finds the rig (the armature the skinned meshes use), names its bones (bfs.animguard.ALIASES
        and the rig's own names), and writes per frame: each named bone's axis (a, b), its local rotation, its lowest
        skinned point and the centre of that point; plus each bone's capsule radius at rest. Judging is in pure Python.

    --mode fix --blend <file> --measure <json> --plan <json> --out <new .blend> --log <json> [--floor 0.0] [--frames a:b]
        Applies the plan: smooths pops and jitter, turns a part's parent until a part is out of its neighbour, lifts a
        sunk body on the root, moves the root to hold a sliding foot. Writes a NEW file (never overwrites) and a log
        of what was applied and what was not. Repairs are keyed on the rig's own bones; constrained bones are never
        turned (their control must be turned instead, and that is reported).

Headless only; the child is started by blender_run with a timeout.
"""

import argparse
import json
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Quaternion, Vector  # noqa: E402

import scene_check as sc  # noqa: E402
from bfs import animguard as ag  # noqa: E402
from bfs import saveguard  # noqa: E402

SEARCH_DEG = 1.0        # one turn step while pushing a part out
MAX_TURN_DEG = 40.0     # the most a parent may be turned to push one part out
PUSH_STEPS = 40         # search iterations per frame
WINDOW = 2              # a push or slide is spread over this many frames either side
SINK_TOL = ag.SINK_M
RADIUS_Q = 0.5          # capsule radius: this quantile of the skin's distance from the bone's axis (the median)


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=("measure", "fix"))
    ap.add_argument("--blend", required=True)
    ap.add_argument("--out")
    ap.add_argument("--measure")
    ap.add_argument("--plan")
    ap.add_argument("--log")
    ap.add_argument("--floor", type=float, default=0.0)
    ap.add_argument("--frames")
    return ap.parse_args(argv)


def frame_range(args, scene):
    if args.frames:
        a, _, b = args.frames.partition(":")
        return int(a), int(b)
    return scene.frame_start, scene.frame_end


# ---------------------------------------------------------------- the rig

def bind():
    """The rig, its named bones, the skinned meshes and each vertex's main bone. Raises if no rig is skinned."""
    scene = bpy.context.scene
    skinned = {}
    for ob in scene.objects:
        if ob.type != "MESH":
            continue
        for md in ob.modifiers:
            if md.type == "ARMATURE" and md.object is not None and ob.vertex_groups:
                skinned.setdefault(md.object, []).append(ob)
    if not skinned:
        raise SystemExit("no skinned mesh in the file")
    arm = max(skinned, key=lambda a: sum(len(o.data.vertices) for o in skinned[a]))
    meshes = skinned[arm]
    names = [b.name for b in arm.data.bones]
    mapped, missing = ag.resolve_names(names)
    rig_to_std = {rig: std for std, rig in mapped.items()}
    parents = {}
    for std, rig in mapped.items():
        bone = arm.data.bones[rig].parent
        parent_std = None
        while bone is not None:
            if bone.name in rig_to_std:
                parent_std = rig_to_std[bone.name]
                break
            bone = bone.parent
        parents[std] = parent_std
    main_bone = {}                       # mesh -> [rig bone name or None per vertex]
    for ob in meshes:
        groups = {g.index: g.name for g in ob.vertex_groups if g.name in arm.data.bones}
        mains = []
        for v in ob.data.vertices:
            best = max(((g.weight, groups[g.group]) for g in v.groups if g.group in groups), default=None)
            mains.append(best[1] if best else None)
        main_bone[ob] = mains
    root_rig = next((b.name for b in arm.pose.bones if b.parent is None), None)
    return {"arm": arm, "meshes": meshes, "mapped": mapped, "missing": missing, "parents": parents,
            "rig_to_std": rig_to_std, "main": main_bone, "root": root_rig}


def world(arm, v):
    return tuple(arm.matrix_world @ Vector(v))


def rest_entries(ctx):
    """Rest axis and capsule radius per mapped bone (radius: 90th percentile of skin distance from the axis)."""
    arm = ctx["arm"]
    inv = arm.matrix_world.inverted()
    by_bone = {}
    for ob in ctx["meshes"]:
        for i, name in enumerate(ctx["main"][ob]):
            if name in ctx["rig_to_std"]:
                p = inv @ (ob.matrix_world @ ob.data.vertices[i].co)
                by_bone.setdefault(name, []).append(tuple(p))
    out = {}
    for std, rig in ctx["mapped"].items():
        bone = arm.data.bones[rig]
        a_loc, b_loc = bone.head_local.copy(), bone.tail_local.copy()
        axis = b_loc - a_loc
        length2 = axis.length_squared
        radial, beyond = [], []
        for p in by_bone.get(rig, []):
            pv = Vector(p)
            t = (pv - a_loc).dot(axis) / length2 if length2 > 1e-12 else 0.0
            d = (pv - (a_loc + axis * t)).length           # distance from the bone's axis (not from its ends)
            (radial if 0.0 <= t <= 1.0 else beyond).append(d)
        dists = sorted(radial) if radial else sorted(beyond)   # skin beyond the bone's ends does not widen it
        radius = dists[int(RADIUS_Q * (len(dists) - 1))] if dists else None
        out[std] = {"a": list(world(arm, a_loc)), "b": list(world(arm, b_loc)),
                    "r": round(radius, 5) if radius is not None else None}
    return out


def forward_dir(ctx, rest):
    """The way the character faces in the rest pose: from the head centre to the eyes (horizontal). Falls back to -Y.
    It must be read at rest: the judge turns it with the body in every frame."""
    arm = ctx["arm"]
    shown = arm.data.pose_position
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    try:
        return _forward_now(rest)
    finally:
        arm.data.pose_position = shown
        bpy.context.view_layer.update()


def _forward_now(rest):
    eyes = bpy.data.objects.get("BFS_eyes")
    head = rest.get("head")
    if eyes is None or head is None:
        return [0.0, -1.0, 0.0]
    deps = bpy.context.evaluated_depsgraph_get()
    shaped = eyes.evaluated_get(deps)
    me = shaped.to_mesh()
    pts = [shaped.matrix_world @ v.co for v in me.vertices]
    shaped.to_mesh_clear()
    if not pts:
        return [0.0, -1.0, 0.0]
    centre = sum(pts, Vector((0, 0, 0))) / len(pts)
    mid = [(head["a"][i] + head["b"][i]) / 2 for i in range(3)]
    d = Vector((centre.x - mid[0], centre.y - mid[1], 0.0))
    if d.length < 1e-6:
        return [0.0, -1.0, 0.0]
    d.normalize()
    return [round(d.x, 5), round(d.y, 5), 0.0]


def local_rot(pb):
    """The bone's own channel rotation (used to write repairs; constrained bones have none of their own)."""
    if pb.rotation_mode == "QUATERNION":
        q = pb.rotation_quaternion
    else:
        q = pb.rotation_euler.to_quaternion()
    return tuple(q)


def posed_rot(pb):
    """The bone's real rotation relative to its parent in the posed matrices. Drivers and constraints are included,
    so a constrained bone's motion is measured too."""
    m = pb.matrix if pb.parent is None else (pb.parent.matrix.inverted() @ pb.matrix)
    return tuple(m.to_quaternion())


def sample(ctx):
    """The posed rig in the scene's current frame."""
    arm = ctx["arm"]
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    bones, per_bone = {}, {}
    for std, rig in ctx["mapped"].items():
        pb = arm.pose.bones[rig]
        bones[std] = {"a": list(world(arm, pb.head)), "b": list(world(arm, pb.tail)),
                      "rot": [round(v, 6) for v in posed_rot(pb)], "low": None, "c": None}
    root_pb = arm.pose.bones[ctx["root"]] if ctx["root"] else None
    root_q = [round(v, 6) for v in root_pb.matrix.to_quaternion()] if root_pb is not None else None
    body_candidates = None
    for ob in ctx["meshes"]:
        shaped = ob.evaluated_get(deps)
        me = shaped.to_mesh()
        if len(me.vertices) != len(ob.data.vertices):
            shaped.to_mesh_clear()
            continue
        mats = shaped.matrix_world
        for i, v in enumerate(me.vertices):
            name = ctx["main"][ob][i]
            if name is None:
                continue
            p = mats @ v.co
            # the body's lowest point counts every skinned vertex, named bone or not (a rig's unnamed legs included)
            if body_candidates is None or p.z < body_candidates[0]:
                body_candidates = (p.z, name)
            if name in ctx["rig_to_std"]:
                per_bone.setdefault(name, []).append((p.x, p.y, p.z))
        shaped.to_mesh_clear()
    lowest, body_low = None, None
    for name, pts in per_bone.items():
        std = ctx["rig_to_std"][name]
        low = min(p[2] for p in pts)
        bones[std]["low"] = round(low, 5)
        bones[std]["c"] = [round(sum(p[0] for p in pts) / len(pts), 5), round(sum(p[1] for p in pts) / len(pts), 5)]
    if body_candidates is not None:
        body_low = body_candidates[0]
        lowest = ctx["rig_to_std"].get(body_candidates[1], body_candidates[1])
    return {"bones": bones, "body_low": round(body_low, 5) if body_low is not None else None, "lowest": lowest,
            "body": root_q}


# ---------------------------------------------------------------- the real mesh (block rigs and other separate parts)

OWN_BONE_SHARE = 0.9    # a connected piece belongs to a bone when this share of its corners follows that bone
SEEN_M = 0.005          # shallower overlaps are not written down


def _posed_pieces(names):
    return [s for s in sc.solids({}, only=names) if s["closed"]]


def mesh_setup(ctx):
    """What the real mesh can judge: closed pieces that each follow one bone, and the pairs already touching at rest.
    A smooth body is one piece over many bones; it gives no pieces here and stays with the capsule test."""
    arm = ctx["arm"]
    names = {o.name for o in bpy.context.scene.objects if o.type == "MESH" and o.get("bfs_part") != "bridges"
             and (o.parent == arm or any(m.type == "ARMATURE" and m.object == arm for m in o.modifiers))}
    shown = arm.data.pose_position
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    mains = {o.name: bones for o, bones in ctx["main"].items()}
    pieces = _posed_pieces(names)
    own = {}
    for s in pieces:
        listed = mains.get(s["name"])
        held = [listed[i] for i in s["index"] if i < len(listed)] if listed else []
        if held and held.count(s["bone"]) >= OWN_BONE_SHARE * len(held):
            own[s["key"]] = s["bone"]
    mine = [s for s in pieces if s["key"] in own]
    joined = {(a["key"], b["key"]) for i, a in enumerate(mine) for b in mine[i + 1:] if sc.near(a, b, 0.012)}
    arm.data.pose_position = shown
    bpy.context.view_layer.update()
    return {"names": names, "own": own, "joined": joined,
            "bones": sorted({ctx["rig_to_std"].get(b, b) for b in own.values()})}


def mesh_overlaps(ctx, setup, wanted=None):
    """{(part, part): metres} that pieces of unjointed bones sink into each other in the current pose."""
    bpy.context.view_layer.update()
    label = lambda s: ctx["rig_to_std"].get(setup["own"][s["key"]], setup["own"][s["key"]])
    mine = [s for s in _posed_pieces(setup["names"]) if s["key"] in setup["own"]]
    if wanted:
        mine = [s for s in mine if label(s) in wanted]
    rng = random.Random(5)
    cache, found = {}, {}
    for i, a in enumerate(mine):
        for b in mine[i + 1:]:
            one, two = setup["own"][a["key"]], setup["own"][b["key"]]
            if one == two or (a["key"], b["key"]) in setup["joined"] or not sc.near(a, b) or sc.jointed(one, two):
                continue
            for s in (a, b):
                if s["key"] not in cache:
                    cache[s["key"]] = sc.samples(s, rng, 260)
            depth = max(sc.depth_of(cache[a["key"]], b), sc.depth_of(cache[b["key"]], a))
            key = tuple(sorted((label(a), label(b))))
            if depth > found.get(key, SEEN_M):
                found[key] = depth
    return found


# ---------------------------------------------------------------- measure

def measure(args):
    ctx = bind()
    scene = bpy.context.scene
    a, b = frame_range(args, scene)
    rest = rest_entries(ctx)
    setup = mesh_setup(ctx)
    frames, last = [], (None, [])
    for f in range(a, b + 1):
        scene.frame_set(f)
        row = {"frame": f, **sample(ctx)}
        pose = tuple(round(v, 4) for bone in ctx["arm"].pose.bones for line in bone.matrix for v in line)
        if pose != last[0]:                                  # a held pose is measured once
            last = (pose, [{"a": x, "b": y, "d": round(d, 5)} for (x, y), d in mesh_overlaps(ctx, setup).items()])
        row["overlaps"] = last[1]
        frames.append(row)
    out = {"schema": ag.SCHEMA, "blend": args.blend, "armature": ctx["arm"].name, "frames": [a, b],
           "solid_bones": setup["bones"],
           "fps": scene.render.fps, "floor": args.floor, "root": ctx["root"], "rig": ctx["mapped"],
           "missing": ctx["missing"], "parents": ctx["parents"], "forward": forward_dir(ctx, rest),
           "constrained": [std for std, rig in ctx["mapped"].items() if ctx["arm"].pose.bones[rig].constraints],
           "rest": rest, "frames_data": frames,
           "rest_body": ([round(v, 6) for v in ctx["arm"].data.bones[ctx["root"]].matrix_local.to_quaternion()]
                         if ctx["root"] else None)}
    saveguard.prepare_write(args.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("BFS_ANIMGUARD_OK", json.dumps({"bones": len(ctx["mapped"]), "frames": len(frames),
                                          "missing": ctx["missing"]}))


# ---------------------------------------------------------------- repair helpers

def _set_rot(pb, q):
    if pb.rotation_mode == "QUATERNION":
        pb.rotation_quaternion = q
    else:
        pb.rotation_euler = q.to_euler(pb.rotation_mode)


def _key_rot(pb, f):
    path = "rotation_quaternion" if pb.rotation_mode == "QUATERNION" else "rotation_euler"
    pb.keyframe_insert(path, index=-1, frame=f)


def _key_loc(pb, f):
    pb.keyframe_insert("location", index=-1, frame=f)


SMOOTH_HALF = 2         # a smoothed frame is the mean of this many frames either side (five in all)


def window_mean(track, f, half=SMOOTH_HALF):
    """Mean rotation of the frames around f (sign-aligned quaternions, then normalised). A flip-flop between two
    values loses most of its swing this way; a single pop is spread over the frames either side."""
    ref = Quaternion(track[f][0])
    sx = [0.0, 0.0, 0.0, 0.0]
    for k in range(f - half, f + half + 1):
        if k not in track:
            continue
        q = Quaternion(track[k][0])
        if q.dot(ref) < 0:
            q = -q
        for i, v in enumerate((q.w, q.x, q.y, q.z)):
            sx[i] += v
    mean = Quaternion(sx)
    if mean.magnitude < 1e-9:
        return ref
    mean.normalize()
    return mean


def _capsules(ctx, rest, arm):
    """Live capsule for each rest-capsule bone, in the current pose."""
    out = {}
    for std, rig in ctx["mapped"].items():
        if rest.get(std, {}).get("r") is None:
            continue
        pb = arm.pose.bones[rig]
        out[std] = {"a": world(arm, pb.head), "b": world(arm, pb.tail), "r": rest[std]["r"]}
    return out


def _excess_now(ctx, rest, limb, block, setup=None):
    if setup and limb in setup["bones"] and block in setup["bones"]:
        depth = mesh_overlaps(ctx, setup, {limb, block}).get(tuple(sorted((limb, block))), 0.0)
        return depth - (ag.SELF_M - ag.INSIDE_M)                 # at the limit exactly when the mesh is at SELF_M
    return _excess_capsules(ctx, rest, limb, block)


def _excess_capsules(ctx, rest, limb, block):
    caps = _capsules(ctx, rest, ctx["arm"])
    if limb not in caps or block not in caps:
        return None
    return ag.excess_depth(caps[limb], caps[block], {"a": rest[limb]["a"], "b": rest[limb]["b"], "r": rest[limb]["r"]},
                           {"a": rest[block]["a"], "b": rest[block]["b"], "r": rest[block]["r"]})


def repair(args):
    m = json.loads(Path(args.measure).read_text(encoding="utf-8"))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    bpy.ops.wm.open_mainfile(filepath=args.blend)
    ctx = bind()
    arm, scene = ctx["arm"], bpy.context.scene
    a, b = frame_range(args, scene)
    rest, mapped = m["rest"], ctx["mapped"]
    floor = args.floor
    setup = mesh_setup(ctx)
    applied = {"smooth": 0, "push": 0, "lift": 0, "slide": 0}
    not_repaired = []
    base = {}                                   # rig bone name -> {frame: (local rotation, location)} as baked
    lift_at = {}                                # frame -> metres the root was lifted
    root_rig = ctx["root"]
    root_pb = arm.pose.bones[root_rig] if root_rig else None

    def set_root(f, dx=0.0, dy=0.0):
        """The root at frame f: its baked location, plus this frame's lift and an optional move in world metres.
        A pose location is in the bone's own rest frame, so the world move is turned into that frame first."""
        world_move = Vector((dx, dy, lift_at.get(f, 0.0)))
        arm_move = arm.matrix_world.to_3x3().inverted() @ world_move
        local_move = root_pb.bone.matrix_local.to_3x3().inverted() @ arm_move
        loc = base[root_rig][f][1]
        root_pb.location = Vector(loc) + local_move
        bpy.context.view_layer.update()

    def pb_of(std):
        rig = mapped.get(std)
        if rig is None:
            return None
        pb = arm.pose.bones[rig]
        if pb.constraints:
            return None
        return pb

    # bake the rig bones the plan touches at every frame, so each edit below changes one frame only
    touched = {item["bone"] for item in plan["smooth"]} | {item["turn"] for item in plan["push"]}
    for std in sorted(touched):
        if std not in mapped:
            not_repaired.append({"kind": "repair", "bones": [std], "frames": [a, b],
                                 "reason": "the rig has no such bone"})
            continue
        pb = pb_of(std)
        if pb is None:
            not_repaired.append({"kind": "repair", "bones": [std], "frames": [a, b],
                                 "reason": "the bone is constrained (drive its control instead)"})
            continue
        for f in range(a, b + 1):
            scene.frame_set(f)
            bpy.context.view_layer.update()
            base.setdefault(pb.name, {})[f] = (local_rot(pb), tuple(pb.location))
            _key_rot(pb, f)
            _key_loc(pb, f)

    # the root's location, baked, for the lift and the slide hold (only when either is planned)
    if (plan["lift"] or plan["slide"]) and root_pb is not None and not root_pb.constraints:
        for f in range(a, b + 1):
            scene.frame_set(f)
            bpy.context.view_layer.update()
            base.setdefault(root_rig, {})[f] = (local_rot(root_pb), tuple(root_pb.location))
            _key_loc(root_pb, f)
    elif plan["lift"] or plan["slide"]:
        not_repaired.append({"kind": "sunk/slide", "bones": [], "frames": [a, b],
                             "reason": "the root is missing or constrained"})

    # smooth pops and jitter: a frame becomes the middle of its neighbours (read from the baked values, never the pose)
    for item in plan["smooth"]:
        pb = pb_of(item["bone"])
        if pb is None:
            not_repaired.append({"kind": item["kind"], "bones": [item["bone"]], "frames": item["frames"],
                                 "reason": "the bone is constrained or missing: smooth its control instead"})
            continue
        original = dict(base[pb.name])          # every frame of the run averages the original values around it
        for f in item["frames"]:
            if f not in original:
                continue
            scene.frame_set(f)
            _set_rot(pb, window_mean(original, f))
            _key_rot(pb, f)
            applied["smooth"] += 1

    # push a part out of its neighbour by turning its parent, the least that clears it
    for item in plan["push"]:
        turn = pb_of(item["turn"])
        if turn is None:
            not_repaired.append({"kind": "inside", "bones": [item["limb"], item["block"]], "frames": item["frames"],
                                 "reason": "the part's parent is constrained: turn its control, not this bone"})
            continue
        for f in item["frames"]:
            if f < a or f > b:
                continue
            scene.frame_set(f)
            cur = _excess_now(ctx, rest, item["limb"], item["block"], setup)
            if cur is None or cur <= ag.INSIDE_M:
                continue
            start = Quaternion(local_rot(turn))
            turned = 0.0
            for _ in range(PUSH_STEPS):
                best = None
                anchor = Quaternion(local_rot(turn))
                for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
                    for sign in (1.0, -1.0):
                        step = Quaternion(Vector(axis), math.radians(SEARCH_DEG * sign))
                        _set_rot(turn, anchor @ step)
                        bpy.context.view_layer.update()
                        val = _excess_now(ctx, rest, item["limb"], item["block"], setup)
                        if val is not None and (best is None or val < best[0]):
                            best = (val, anchor @ step)
                _set_rot(turn, anchor)
                if best is None or best[0] >= cur - 1e-5 or turned + SEARCH_DEG > MAX_TURN_DEG:
                    break
                _set_rot(turn, best[1])
                bpy.context.view_layer.update()
                cur, turned = best[0], turned + SEARCH_DEG
                if cur <= ag.INSIDE_M:
                    break
            if cur > ag.INSIDE_M:
                not_repaired.append({"kind": "inside", "bones": [item["limb"], item["block"]], "frames": [f],
                                     "reason": f"turning {item['turn']} up to {MAX_TURN_DEG:.0f} degrees did not clear it"})
                _set_rot(turn, start)
                continue
            delta = Quaternion(local_rot(turn)) @ start.inverted()
            _key_rot(turn, f)
            applied["push"] += 1
            for k in range(-WINDOW, WINDOW + 1):
                if k == 0 or f + k < a or f + k > b:
                    continue
                scene.frame_set(f + k)
                q = Quaternion(local_rot(turn))
                weight = 1.0 - abs(k) / (WINDOW + 1)
                _set_rot(turn, Quaternion().slerp(delta, weight) @ q)
                _key_rot(turn, f + k)
            _set_rot(turn, Quaternion(local_rot(turn)))

    # lift a sunk body on the root
    root_pb = arm.pose.bones[ctx["root"]] if ctx["root"] else None
    if plan["lift"] and (root_pb is None or root_pb.constraints):
        not_repaired.append({"kind": "sunk", "bones": [], "frames": [], "reason": "the root is missing or constrained"})
    elif plan["lift"]:
        for item in plan["lift"]:
            for f in item["frames"]:
                if f < a or f > b:
                    continue
                scene.frame_set(f)
                low = sample(ctx)["body_low"]
                if low is None or low >= floor - SINK_TOL:
                    continue
                lift_at[f] = floor - low
                set_root(f)
                _key_loc(root_pb, f)
                applied["lift"] += 1

    # hold a sliding planted foot by moving the root: the foot's centre is held at its place at the run's start.
    # Every frame sets the root explicitly from the baked values, so corrections never add up from frame to frame.
    if plan["slide"] and (root_pb is None or root_pb.constraints):
        not_repaired.append({"kind": "slide", "bones": [], "frames": [], "reason": "the root is missing or constrained"})
    elif plan["slide"]:
        for item in plan["slide"]:
            std = item["foot"]
            rig = mapped.get(std)
            frames = [f for f in item["frames"] if a <= f <= b]
            if rig is None or not frames:
                continue
            scene.frame_set(frames[0])
            set_root(frames[0])
            ref = sample(ctx)["bones"][std]["c"]
            if ref is None:
                continue
            last = (0.0, 0.0)
            for f in frames:
                scene.frame_set(f)
                set_root(f)
                now = sample(ctx)["bones"][std]["c"]
                if now is None:
                    continue
                last = (ref[0] - now[0], ref[1] - now[1])
                set_root(f, last[0], last[1])
                _key_loc(root_pb, f)
                applied["slide"] += 1
            # the correction stays in force after the run, so the root does not snap back on the next frame
            for f in range(frames[-1] + 1, b + 1):
                scene.frame_set(f)
                set_root(f, last[0], last[1])
                _key_loc(root_pb, f)
                applied["carry"] = applied.get("carry", 0) + 1

    saveguard.check_write_path(args.out)
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(target), check_existing=False)
    saveguard.prepare_write(args.log).write_text(json.dumps({"applied": applied, "not_repaired": not_repaired,
                                                             "out": str(target)}, indent=1), encoding="utf-8")
    print("BFS_ANIMGUARD_FIX_OK", json.dumps({"applied": applied, "not_repaired": len(not_repaired)}))


def main():
    args = parse_args()
    if args.mode == "measure":
        if not args.out:
            raise SystemExit("measure needs --out")
        bpy.ops.wm.open_mainfile(filepath=args.blend)
        measure(args)
    else:
        if not (args.measure and args.plan and args.out and args.log):
            raise SystemExit("fix needs --measure, --plan, --out and --log")
        repair(args)


if __name__ == "__main__":
    main()
