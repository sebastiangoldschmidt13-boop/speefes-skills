"""Place every body part of a character where a reference shows it, without going into the furniture. Called by
`python -m bfs.body fit`.

The character is posed exactly as the film's take builder poses it (same bone maths), the take camera projects each
joint, and a Levenberg-Marquardt search moves the body (turn, hips, spine, head, both hands, both feet) until the joints
sit on the reference's picture points, feet stay on the floor, the body stays out of the given boxes (a bed, a table)
the arms stay out of its own head and torso, knees and elbows bend no further than block limbs can, and no knee bends
backwards.
Only files are read; the report is new.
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
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import apply_clip  # noqa: E402
import take_build as tb  # noqa: E402
from bfs import body, models, saveguard, take  # noqa: E402

BLOCKS = ("head", "neck", "chest", "spine", "hips")
SINK_M = 0.025                # an arm may press this far into the head or torso (the scene check allows 4.5 cm)
SINK_STEP = 0.003             # ... and each further 3 mm weighs like a joint 2% off its picture point
MOST_BEND = {"knee": 115.0, "elbow": 135.0}     # degrees from straight; more and block limbs poke through each other
JOINTS = {"knee": ("thigh", "shin"), "elbow": ("upper_arm", "forearm")}
KEPT: list = []
PIECES: list = []             # (bone, upright rest box, faces, surface points) of every part of the body


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"take": None, "job": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not all(opts.values()):
        raise SystemExit("need --take, --job and --report")
    return opts


def pose(arm, values):
    """One pose from named values, in the take builder's order."""
    pb = arm.pose.bones
    keyed = ["root", "hips", *tb.BODY_BONES] + [f"{n}.{s}" for s in "LR" for n in
                                                 ("upper_arm", "forearm", "hand", "thigh", "shin", "foot")]
    for name in keyed:
        pb[name].rotation_quaternion = (1, 0, 0, 0)
        pb[name].location = (0, 0, 0)
    bpy.context.view_layer.update()
    apply_clip.cl.set_world_offset(pb["root"], Vector((0.0, 0.0, 0.0)))
    m3 = pb["root"].bone.matrix_local.to_3x3()
    spin = Matrix.Rotation(math.radians(values["turn"]), 3, "Z")
    pb["root"].rotation_quaternion = (m3.inverted() @ spin @ m3).to_quaternion()
    apply_clip.cl.set_world_offset(pb["hips"], Vector((0.0, 0.0, -values["hips_drop"])))
    for name in tb.BODY_BONES:
        rx, ry, rz = values["bends"].get(name, (0.0, 0.0, 0.0))
        m3 = pb[name].bone.matrix_local.to_3x3()
        rot = (Matrix.Rotation(math.radians(rz), 3, "Z") @ Matrix.Rotation(math.radians(ry), 3, "Y")
               @ Matrix.Rotation(math.radians(rx), 3, "X"))
        pb[name].rotation_quaternion = (m3.inverted() @ rot @ m3).to_quaternion()
    bpy.context.view_layer.update()
    for side, sign in tb.ARMS:
        tb.limb(arm, f"upper_arm.{side}", f"forearm.{side}", f"hand.{side}", Vector(values["hands"][side]),
                Vector(values["elbows"][side]), extra_end=pb[f"hand.{side}"].bone.length * 0.5)
    for side, sign in tb.ARMS:
        tb.limb(arm, f"thigh.{side}", f"shin.{side}", None, Vector(values["feet"][side]), Vector(values["knees"][side]))
        foot = pb[f"foot.{side}"]
        heading = Matrix.Rotation(math.radians(values["turn"]), 3, "Z")
        lean = Matrix.Rotation(math.radians(values["foot_pitch"][side]), 3, heading @ Vector((1.0, 0.0, 0.0)))
        tb.place_bone(foot, lean @ heading @ foot.bone.matrix_local.to_3x3())
    bpy.context.view_layer.update()


def joints(arm, face) -> dict:
    """Where each part is. "head" is the middle of the face plane, the same box the camera framing uses."""
    pb = arm.pose.bones
    at = lambda v: tuple(arm.matrix_world @ v)
    head = pb["head"]
    carry = head.matrix @ head.bone.matrix_local.inverted()
    out = {"head": at(carry @ face), "neck": at(head.head), "hip": at(pb["hips"].head)}
    for s in "LR":
        out[f"shoulder.{s}"] = at(pb[f"upper_arm.{s}"].head)
        out[f"elbow.{s}"] = at(pb[f"forearm.{s}"].head)
        out[f"hand.{s}"] = at((pb[f"hand.{s}"].head + pb[f"hand.{s}"].tail) / 2)
        out[f"knee.{s}"] = at(pb[f"shin.{s}"].head)
        out[f"foot.{s}"] = at((pb[f"foot.{s}"].head + pb[f"foot.{s}"].tail) / 2)
    return out


def part_points(ob, arm):
    """The body's own corners per bone, posed: what must stay out of the furniture."""
    deps = bpy.context.evaluated_depsgraph_get()
    shaped = ob.evaluated_get(deps)
    mesh = shaped.to_mesh()
    points = [shaped.matrix_world @ v.co for v in mesh.vertices]
    shaped.to_mesh_clear()
    held = {}
    for v in ob.data.vertices:
        best = max(((g.weight, ob.vertex_groups[g.group].name) for g in v.groups
                    if ob.vertex_groups[g.group].name in arm.data.bones), default=None)
        if best:
            held.setdefault(best[1], []).append(v.index)
    return {bone: [points[i] for i in indices] for bone, indices in held.items()}


def bend_angles(arm) -> dict:
    """{"knee.L": degrees from straight, ...} of the posed arm."""
    out = {}
    for joint, (upper, lower) in JOINTS.items():
        for side in "LR":
            a, b = (arm.pose.bones[f"{name}.{side}"] for name in (upper, lower))
            out[f"{joint}.{side}"] = math.degrees((a.tail - a.head).angle(b.tail - b.head, 0.0))
    return out


def knees_behind(arm) -> dict:
    """{side: metres the knee sits behind the line from hip to ankle, as the body faces} (0 when it bends forward)."""
    hips = arm.pose.bones["hips"]
    forward = (hips.matrix @ hips.bone.matrix_local.inverted()).to_3x3() @ Vector((0.0, -1.0, 0.0))
    forward.z = 0.0
    forward.normalize()
    out = {}
    for side in "LR":
        thigh, shin = arm.pose.bones[f"thigh.{side}"], arm.pose.bones[f"shin.{side}"]
        line = (shin.tail - thigh.head).normalized()
        off = shin.head - thigh.head - line * (shin.head - thigh.head).dot(line)
        out[side] = max(0.0, -off.dot(forward))
    return out


def face_points(corners, n=9):
    """Points spread over a triangle or a four-cornered face, edges and corners included."""
    share = np.linspace(0.0, 1.0, n)
    u, v = (g.ravel()[:, None] for g in np.meshgrid(share, share))
    c = [np.array(q) for q in corners]
    if len(c) == 4:
        return (c[0] * (1 - u) + c[1] * u) * (1 - v) + (c[3] * (1 - u) + c[2] * u) * v
    keep = (u + v <= 1.0 + 1e-9).ravel()
    return (c[0] + (c[1] - c[0]) * u + (c[2] - c[0]) * v)[keep]


def rest_pieces(ob, arm) -> list:
    """[(bone, around, faces, points)] of every connected piece (box) of the body that follows one bone: its upright box
    in the rest pose (to see which boxes touch there), its faces as outward planes and points over its surface, all in
    armature space at rest. A part is convex, so a point is inside it when it is behind every face."""
    parent = list(range(len(ob.data.vertices)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for edge in ob.data.edges:
        first, second = (root(v) for v in edge.vertices)
        parent[first] = second
    members, sides = {}, {}
    for v in ob.data.vertices:
        members.setdefault(root(v.index), []).append(v)
    for face in ob.data.polygons:
        sides.setdefault(root(face.vertices[0]), []).append(list(face.vertices))
    into = arm.matrix_world.inverted() @ ob.matrix_world
    at = [into @ v.co for v in ob.data.vertices]
    out = []
    for key, listed in members.items():
        bones = [max(((g.weight, ob.vertex_groups[g.group].name) for g in v.groups
                      if ob.vertex_groups[g.group].name in arm.data.bones), default=(0, ""))[1] for v in listed]
        bone = max(set(bones), key=bones.count)
        if not bone or bones.count(bone) < 0.9 * len(bones) or key not in sides:
            continue
        pts = [at[v.index] for v in listed]
        middle = sum(pts, Vector()) / len(pts)
        planes, surface = [], []
        for face in sides[key]:
            corners = [at[i] for i in face]
            normal = (corners[1] - corners[0]).cross(corners[2] - corners[0])
            if normal.length < 1e-10:
                continue
            normal.normalize()
            if normal.dot(corners[0] - middle) < 0:                       # outward, whatever the winding
                normal.negate()
            planes.append((*normal, normal.dot(corners[0])))
            if len(corners) in (3, 4):
                surface.append(face_points(corners))
        if not planes or not surface:
            continue
        around = (tuple(min(q[i] for q in pts) for i in range(3)), tuple(max(q[i] for q in pts) for i in range(3)))
        points = np.concatenate(surface)
        out.append((bone, around, np.array(planes), np.c_[points, np.ones(len(points))]))
    return out


def apart_at_rest(arm, pieces) -> list:
    """The (arm box, head or torso box) pairs to keep apart, as the scene check judges them: not boxes of a parent and
    child bone, and not boxes that already touch in the rest pose."""
    limbs = {f"{n}.{s}" for s in "LR" for n in ("upper_arm", "forearm", "hand")}
    pairs = []
    for i, (limb, (lo, hi), _, _) in enumerate(pieces):
        for j, (block, (blo, bhi), _, _) in enumerate(pieces):
            if limb not in limbs or block not in BLOCKS:
                continue
            one, two = arm.data.bones[limb], arm.data.bones[block]
            touching = all(lo[k] <= bhi[k] + 0.012 and blo[k] <= hi[k] + 0.012 for k in range(3))
            if one.parent != two and two.parent != one and not touching:
                pairs.append((i, j))
    return pairs


def sunk_into(points, move, planes) -> float:
    """How deep the deepest of one part's surface points, moved into the other's rest space, sits behind all its faces."""
    there = (points @ np.array(move).T)[:, :3]
    behind = planes[:, 3] - there @ planes[:, :3].T                        # > 0 behind a face
    return float(max(0.0, behind.min(axis=1).max()))


def self_depths(arm, only=None) -> list:
    """Two residuals per kept-apart pair: how far the arm part sinks into the other, and the other into the arm part,
    beyond what the check allows. Both are measured over the whole surface: a corner can poke in where a few sample
    points never look."""
    out = []
    carried = {}

    def carry(name):
        if name not in carried:                               # how the bone moves its parts from where they rest
            carried[name] = arm.pose.bones[name].matrix @ arm.pose.bones[name].bone.matrix_local.inverted()
        return carried[name]

    for i, j in KEPT:
        limb, _, limb_faces, limb_points = PIECES[i]
        block, _, block_faces, block_points = PIECES[j]
        if only and block != only:
            continue
        one, two = carry(limb), carry(block)
        for deepest in (sunk_into(limb_points, two.inverted() @ one, block_faces),
                        sunk_into(block_points, one.inverted() @ two, limb_faces)):
            out.append(max(0.0, deepest - SINK_M) / SINK_STEP)
    return out


def main():
    opts = parse_args()
    report_path = Path(opts["report"])
    saveguard.check_write_path(report_path)
    spec = take.load(opts["take"])
    job = json.loads(Path(opts["job"]).read_text(encoding="utf-8"))
    body.check_job(job)
    character = spec["assets"]["character"]
    path = Path(models.resolve(character, "acting")) if character.startswith(models.PREFIX) else REPO / character
    bpy.ops.wm.open_mainfile(filepath=str(path))
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    bodies = [o for o in bpy.data.objects if o.type == "MESH" and "bfs_part" not in o and "hips" in o.vertex_groups
              and any(m.type == "ARMATURE" for m in o.modifiers)]
    if not bodies:
        raise SystemExit("no body mesh skinned to the hips")
    skin = max(bodies, key=lambda o: len(o.data.vertices))
    arm.animation_data_clear()
    arm.data.pose_position = "POSE"
    face_map = spec["assets"]["face_map"]
    face_path = Path(models.resolve(face_map, "face_map")) if face_map.startswith(models.PREFIX) else REPO / face_map
    (x0, y0, z0), (x1, y1, z1) = json.loads(face_path.read_text(encoding="utf-8"))["head_box"]
    face = Vector(((x0 + x1) / 2, y0, z0 + (z1 - z0) * 0.36))               # as take_build measures the face
    frame = int(round(job["time"] * spec["fps"]))
    cam = take.camera_path(spec)[max(0, min(frame, take.frame_count(spec) - 1))]
    start = body.complete(job["start"])
    names, values0, steps, priors = body.parameters(start)
    wanted = job["points"]
    boxes = job.get("keep_out", [])
    turned = [list(a) for a in sorted({tuple(m["add"]) for m in job.get("head_moves", []) if any(m["add"])})]
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    PIECES[:] = rest_pieces(skin, arm)
    KEPT[:] = apart_at_rest(arm, PIECES)
    arm.data.pose_position = "POSE"
    bpy.context.view_layer.update()

    free = body.free_of(job, names)
    base = np.array(values0, float)

    def whole(x):
        full = base.copy()
        full[free] = x
        return full

    def residuals(x):
        values = body.values_of(start, names, whole(x))
        pose(arm, values)
        where = joints(arm, face)
        out = []
        for name, entry in wanted.items():
            seen = take.project(cam, where[name])
            weight = entry.get("weight", 1.0)
            if seen is None:
                out += [30.0, 30.0]
                continue
            out += [(seen[0] - entry["at"][0]) / 0.018 * weight, (1 - seen[1] - entry["at"][1]) / 0.018 * weight]
        parts = part_points(skin, arm)
        out += self_depths(arm)
        for joint, angle in bend_angles(arm).items():
            out.append(max(0.0, angle - MOST_BEND[joint.split(".")[0]]) / 3.0)
        for behind in knees_behind(arm).values():                  # a knee never bends backwards
            out.append(max(0.0, behind - 0.005) / 0.008)
        for add in turned:                                          # the head also clears the arms where it turns
            head = [values["bends"].get("head", (0.0, 0.0, 0.0))[i] + add[i] for i in range(3)]
            pose(arm, dict(values, bends=dict(values["bends"], head=head)))
            out += self_depths(arm, only="head")
        if turned:
            pose(arm, values)
        for box in boxes:
            for bone, points in parts.items():
                deepest = max((body.depth_in(p, box) for p in points), default=0.0)
                out.append(max(0.0, deepest - 0.004) / 0.006)
        legs = [p.z for bone, points in parts.items() if bone.split(".")[0] in ("thigh", "shin", "foot") for p in points]
        out.append(max(0.0, 0.002 - min(legs)) / 0.004)                  # nothing under the floor
        for side in "LR":                                                  # each leg rests on it: foot or knee
            lowest = min(p.z for bone in (f"shin.{side}", f"foot.{side}") for p in parts.get(bone, []))
            out.append(max(0.0, lowest - 0.008) / 0.01)
        out += list((np.array(x) - base[free]) / np.array(priors)[free])
        return np.array(out, float)

    x = base[free].copy()
    steps = [steps[i] for i in free]
    r = residuals(x)
    damping = 1.0
    for step in range(60):
        jac = np.empty((len(r), len(x)))
        for i, h in enumerate(steps):
            moved = x.copy()
            moved[i] += h
            jac[:, i] = (residuals(moved) - r) / h
        while True:
            lhs = jac.T @ jac + damping * np.diag(np.maximum(np.diag(jac.T @ jac), 1e-6))
            delta = np.linalg.solve(lhs, -jac.T @ r)
            trial = residuals(x + delta)
            if trial @ trial < r @ r:
                x, r, damping = x + delta, trial, max(1e-3, damping / 3)
                break
            damping *= 5
            if damping > 1e7:
                break
        if damping > 1e7 or np.abs(delta).max() < 1e-4:
            break
    values = body.values_of(start, names, whole(x))
    pose(arm, values)
    where = joints(arm, face)
    parts = part_points(skin, arm)
    bends = {joint: round(angle, 1) for joint, angle in bend_angles(arm).items()}
    pose(arm, start)
    before = {joint: round(angle, 1) for joint, angle in bend_angles(arm).items()}
    pose(arm, values)
    rows = []
    for name, point in where.items():
        seen = take.project(cam, point)
        at = None if seen is None else [round(seen[0], 4), round(1 - seen[1], 4)]
        entry = wanted.get(name)
        rows.append({"part": name, "world": [round(v, 4) for v in point], "picture": at,
                     "wanted": entry["at"] if entry else None,
                     "off": round(math.dist(at, entry["at"]), 4) if entry and at else None})
    inside = [{"box": b.get("name", "box"), "bone": bone, "depth_m": round(max(body.depth_in(p, b) for p in pts), 4)}
              for b in boxes for bone, pts in parts.items() if pts and max(body.depth_in(p, b) for p in pts) > 0.015]
    under = [p.z for p in parts.get("hips", [])]
    result = {"values": values, "parts": rows, "inside": inside, "steps": step + 1, "kept_apart": [[PIECES[i][0], PIECES[j][0]] for i, j in KEPT], "bend_deg": bends, "start_bend_deg": before,
              "knee_behind_cm": {side: round(v * 100, 1) for side, v in knees_behind(arm).items()},
              "self_over_cm": [round(v * SINK_STEP * 100, 2) for v in self_depths(arm)],
              "seat_height_m": round(min(under), 4)}
    saveguard.prepare_write(report_path).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("BFS_BODY_OK", json.dumps({"steps": step + 1, "inside": len(inside)}))


if __name__ == "__main__":
    main()
