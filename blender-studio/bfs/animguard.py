"""Animation guard: check an animated character for faults, and repair what can be repaired.

    python -m bfs.animguard check --blend <animated .blend> [--frames a:b] [--floor 0.0] [--out projects\\<...>.json]
    python -m bfs.animguard fix   --blend <animated .blend> --out <new .blend under projects\\> [--frames a:b] [--floor 0.0]
                                  [--report <json>]

Faults checked (any rig with bones we can name):
    inside          a body part sinks into another part (capsule overlap beyond what the rest pose already has)
    sunk            the lowest part of the body is under the floor
    hover           the body is held above the floor
    pop             a joint turns in one frame far more than its neighbours (spike in angular speed)
    jitter          a joint turns back and forth frame after frame
    slide           a planted foot moves along the floor
    knee_backwards  a knee bends the wrong way (against the rest bend, or against the rig's forward)
    knee_splayed    a knee is pushed out to the side
    elbow_backwards, elbow_splayed   the same for the elbows

Repairs (fix): smooth pops and jitter, push a part out of its neighbour by turning the part's parent, lift a sunk
body, hold a sliding planted foot by moving the root. Hover, knee and elbow faults have no automatic repair and are
listed as not repaired. A finding counts as repaired only when the re-check no longer shows it.

Blender side: bfs\\blender\\anim_guard.py (measure and repair). Everything here is pure Python and tested in
bfs\\tests\\test_animguard.py. Measurements are capsules (a bone's axis with a radius), so the check is an
approximation: it can over-report where a limb hugs a body closely and under-report inside a hollow part.
"""

import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path

from . import blender_run, paths, saveguard

SCHEMA = "bfs.animguard.v1"
SCRIPT = Path(__file__).resolve().parent / "blender" / "anim_guard.py"

INSIDE_M = 0.02        # a part deeper than this into another (beyond its rest-pose overlap) is inside
SELF_M = 0.045         # the same limit measured on the real mesh (as bfs.realcheck: thick block limbs brush)
SINK_M = 0.02          # the body's lowest point this far under the floor is sunk
HOVER_M = 0.03         # the body's lowest point this far above the floor is hovering
PLANT_M = 0.02         # a foot this close to the floor is planted
SLIDE_M = 0.01         # a planted foot moving more than this per frame (metres) is sliding
SLIDE_MIN_FRAMES = 3   # ... for at least this many frames in a row
SNAP_M = 0.05          # a planted foot that jumps this far (metres) in ONE frame is a snap (a teleport), not a slide
POP_DEG = 30.0         # a joint turning more than this in one frame ...
POP_RATIO = 4.0        # ... and more than this times its neighbours' turns is a pop
JITTER_DEG = 2.0       # a back-and-forth turn of at least this much per frame counts as jitter
JITTER_RUN = 4         # ... for this many reversals in a row
KNEE_BACK_M = 0.02     # a knee this far against its bend direction is backwards
SPLAY_FRAC = 0.15      # a knee or elbow pushed sideways by this share of the limb length is splayed
MIN_BEND_M = 0.01      # a rest bend smaller than this is "straight": the forward direction is used instead

STANDARD = ("root", "hips", "spine", "chest", "neck", "head",
            "upper_arm.L", "forearm.L", "hand.L", "upper_arm.R", "forearm.R", "hand.R",
            "thigh.L", "shin.L", "foot.L", "thigh.R", "shin.R", "foot.R")
LIMB_PARTS = ("upper_arm", "forearm", "hand", "thigh", "shin", "foot")

# The rig's own name for each of our standard bones, first match wins. A rig with no entry for a part is reported
# as "not checked" for every check that needs it, never as passed.
ALIASES = {
    "root": ("root", "HumanoidRootPart"),
    "hips": ("hips", "LowerTorso", "DEF-spine", "mixamorig:Hips"),
    "spine": ("spine", "UpperTorso", "DEF-spine.002", "mixamorig:Spine"),
    "chest": ("chest", "DEF-spine.004", "mixamorig:Spine2"),
    "neck": ("neck", "DEF-spine.005", "mixamorig:Neck"),
    "head": ("head", "Head", "DEF-spine.006", "mixamorig:Head"),
    "upper_arm.L": ("upper_arm.L", "LeftUpperArm", "mixamorig:LeftArm"),
    "forearm.L": ("forearm.L", "LeftLowerArm", "mixamorig:LeftForeArm"),
    "hand.L": ("hand.L", "LeftHand", "mixamorig:LeftHand"),
    "upper_arm.R": ("upper_arm.R", "RightUpperArm", "mixamorig:RightArm"),
    "forearm.R": ("forearm.R", "RightLowerArm", "mixamorig:RightForeArm"),
    "hand.R": ("hand.R", "RightHand", "mixamorig:RightHand"),
    "thigh.L": ("thigh.L", "LeftUpperLeg", "mixamorig:LeftUpLeg"),
    "shin.L": ("shin.L", "LeftLowerLeg", "mixamorig:LeftLeg"),
    "foot.L": ("foot.L", "LeftFoot", "mixamorig:LeftFoot"),
    "thigh.R": ("thigh.R", "RightUpperLeg", "mixamorig:RightUpLeg"),
    "shin.R": ("shin.R", "RightLowerLeg", "mixamorig:RightLeg"),
    "foot.R": ("foot.R", "RightFoot", "mixamorig:RightFoot"),
}


class AnimGuardError(ValueError):
    pass


# ---------------------------------------------------------------- geometry (tuples of floats)

def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def _mul(a, s):
    return tuple(x * s for x in a)


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _len(a):
    return math.sqrt(_dot(a, a))


def _norm(a):
    n = _len(a)
    return None if n < 1e-12 else _mul(a, 1.0 / n)


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def segment_distance(p1, q1, p2, q2) -> float:
    """Closest distance between two segments (Ericson's method). A point is a segment with equal ends."""
    d1, d2 = _sub(q1, p1), _sub(q2, p2)
    r = _sub(p1, p2)
    a, e, f = _dot(d1, d1), _dot(d2, d2), _dot(d2, r)
    eps = 1e-12
    if a <= eps and e <= eps:
        s = t = 0.0
    elif a <= eps:
        s, t = 0.0, _clamp(f / e)
    else:
        c = _dot(d1, r)
        if e <= eps:
            t, s = 0.0, _clamp(-c / a)
        else:
            b = _dot(d1, d2)
            denom = a * e - b * b
            s = _clamp((b * f - c * e) / denom) if denom > eps else 0.0
            t = (b * s + f) / e
            if t < 0.0:
                t, s = 0.0, _clamp(-c / a)
            elif t > 1.0:
                t, s = 1.0, _clamp((b - c) / a)
    return _len(_sub(_add(p1, _mul(d1, s)), _add(p2, _mul(d2, t))))


def capsule_depth(one, two) -> float:
    """How far two capsules overlap, in metres (0 or less: they do not overlap). Each capsule is {"a", "b", "r"}."""
    return one["r"] + two["r"] - segment_distance(one["a"], one["b"], two["a"], two["b"])


def excess_depth(posed_one, posed_two, rest_one, rest_two) -> float:
    """Overlap beyond the rest pose: the pair may touch at rest (a joint, a hand on a hip) without being a fault."""
    return capsule_depth(posed_one, posed_two) - max(0.0, capsule_depth(rest_one, rest_two))


def quat_mul(a, b):
    """Hamilton product of (w, x, y, z) quaternions."""
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)


def quat_rotate(q, v):
    """Turn vector v by the unit quaternion q."""
    w, x, y, z = q
    p = (0.0, v[0], v[1], v[2])
    conj = (w, -x, -y, -z)
    r = quat_mul(quat_mul(q, p), conj)
    return (r[1], r[2], r[3])


def body_turn(frame, rest_body):
    """The turn of the body in this frame against the rest pose, as a quaternion (identity when not measured)."""
    now = frame.get("body")
    if not now or not rest_body:
        return (1.0, 0.0, 0.0, 0.0)
    w, x, y, z = rest_body
    inv = (w, -x, -y, -z)
    return quat_mul(tuple(now), inv)


def rotation_delta(q1, q2):
    """Rotation vector (radians) that turns quaternion q1 into q2, both (w, x, y, z)."""
    w1, x1, y1, z1 = q1
    w2, x2, y2, z2 = q2
    # relative = conj(q1) * q2
    w = w1 * w2 + x1 * x2 + y1 * y2 + z1 * z2
    x = w1 * x2 - x1 * w2 - y1 * z2 + z1 * y2
    y = w1 * y2 + x1 * z2 - y1 * w2 - z1 * x2
    z = w1 * z2 - x1 * y2 + y1 * x2 - z1 * w2
    if w < 0:
        w, x, y, z = -w, -x, -y, -z
    v = math.sqrt(x * x + y * y + z * z)
    if v < 1e-12:
        return (0.0, 0.0, 0.0)
    angle = 2.0 * math.atan2(v, w)
    return (x / v * angle, y / v * angle, z / v * angle)


def turn_deg(q1, q2) -> float:
    return math.degrees(_len(rotation_delta(q1, q2)))


def bend_offset(hip, knee, ankle):
    """Where the knee (or elbow) sits off the straight line from hip to ankle, and that line's length."""
    line = _sub(ankle, hip)
    length = _len(line)
    if length < 1e-9:
        return (0.0, 0.0, 0.0), 0.0
    mid = _mul(_add(hip, ankle), 0.5)
    off = _sub(knee, mid)
    unit = _mul(line, 1.0 / length)
    return _sub(off, _mul(unit, _dot(off, unit))), length


# ---------------------------------------------------------------- names

def resolve_names(names):
    """({standard name: the rig's bone name}, [standard names the rig does not have])."""
    have = list(names)
    mapped, missing = {}, []
    for std in STANDARD:
        found = next((alias for alias in ALIASES[std] if alias in have), None)
        if found is None:
            missing.append(std)
        else:
            mapped[std] = found
    return mapped, missing


def limb_of(std) -> bool:
    return std.split(".")[0] in LIMB_PARTS


# ---------------------------------------------------------------- judge

def _runs(values):
    """Group sorted frame numbers into runs of consecutive frames: [[12, 13, 14], [20]]."""
    out = []
    for f in sorted(values):
        if out and f == out[-1][-1] + 1:
            out[-1].append(f)
        else:
            out.append([f])
    return out


def _span(frames):
    """'frame 5', 'frames 2-6', or 'frames 2-6, 44' for frames with gaps."""
    runs = _runs(frames)
    if not runs:
        return ""
    parts = [str(r[0]) if len(r) == 1 else f"{r[0]}-{r[-1]}" for r in runs]
    word = "frame" if len(frames) == 1 else "frames"
    return f"{word} " + ", ".join(parts)


def _finding(kind, bones, frames, value, unit, text):
    frames = sorted(set(frames))
    return {"kind": kind, "bones": list(bones), "frames": frames, "value": round(value, 4), "unit": unit,
            "text": text}


def judge(m, inside_m=INSIDE_M, sink_m=SINK_M, hover_m=HOVER_M, pop_deg=POP_DEG, jitter_deg=JITTER_DEG,
          slide_m=SLIDE_M) -> dict:
    """Findings and not-checked notes for one measurement (the dict bfs\\blender\\anim_guard.py writes)."""
    if m.get("schema") != SCHEMA:
        raise AnimGuardError(f"measurement schema must be {SCHEMA}")
    floor = float(m.get("floor", 0.0))
    frames = sorted(m["frames_data"], key=lambda fr: fr["frame"])
    rest = m["rest"]
    capsules = [b for b in rest if rest[b].get("r") is not None]
    findings, not_checked = [], []

    for std in m.get("missing", []):
        not_checked.append(f"{std}: the rig has no bone for it, so every check that needs it is not checked")
    if not frames:
        raise AnimGuardError("the measurement has no frames")

    # inside, on the real mesh, for parts that are separate closed pieces
    solid = set(m.get("solid_bones", []))
    deep = {}
    for fr in frames:
        for hit in fr.get("overlaps", []):
            if hit["d"] > SELF_M:
                deep.setdefault((hit["a"], hit["b"]), []).append((fr["frame"], hit["d"]))
    for (a, b), seen in sorted(deep.items()):
        offender, other = (a, b) if limb_of(a) or not limb_of(b) else (b, a)
        f, depth = max(seen, key=lambda item: item[1])
        where = [item[0] for item in seen]
        findings.append(_finding("inside", [offender, other], where, depth, "m",
                                 f"{offender} is {depth * 100:.0f} cm inside {other} at {_span(where)} "
                                 f"(worst frame {f}, measured on the mesh)"))
    if solid and set(capsules) - solid:
        not_checked.append("inside on the mesh for " + ", ".join(sorted(set(capsules) - solid)) +
                           ": not separate closed parts, so judged as capsules (approximate)")

    # inside, for the rest: capsule pairs that overlap more than they did at rest
    for i, a in enumerate(capsules):
        for b in capsules[i + 1:]:
            if a in solid and b in solid:
                continue
            base = max(0.0, capsule_depth(rest[a], rest[b]))
            hits, worst = [], None
            for fr in frames:
                pa, pb = fr["bones"].get(a), fr["bones"].get(b)
                if not pa or not pb or pa.get("a") is None or pb.get("a") is None:
                    continue
                cap_a = {"a": pa["a"], "b": pa["b"], "r": rest[a]["r"]}
                cap_b = {"a": pb["a"], "b": pb["b"], "r": rest[b]["r"]}
                excess = capsule_depth(cap_a, cap_b) - base
                if excess > inside_m:
                    hits.append(fr["frame"])
                    if worst is None or excess > worst[0]:
                        worst = (excess, fr["frame"])
            if hits:
                # the offender is the limb; two limbs (a hand in the other hand) name the child as offender
                offender, other = (a, b) if limb_of(a) or not limb_of(b) else (b, a)
                cm = worst[0] * 100
                findings.append(_finding(
                    "inside", [offender, other], hits, worst[0], "m",
                    f"{offender} is about {cm:.0f} cm inside {other} at {_span(hits)} (worst frame {worst[1]}, "
                    f"capsules: approximate)"))

    # sunk and hover: the lowest point of the body against the floor
    sunk = [(fr["frame"], floor - fr["body_low"], fr.get("lowest")) for fr in frames if fr["body_low"] < floor - sink_m]
    if sunk:
        f, depth, who = max(sunk, key=lambda t: t[1])
        findings.append(_finding("sunk", [who] if who else [], [s[0] for s in sunk], depth, "m",
                                 f"the body ({who}) is {depth * 100:.0f} cm under the floor at {_span([s[0] for s in sunk])}"
                                 f" (worst frame {f})"))
    high = [(fr["frame"], fr["body_low"] - floor, fr.get("lowest")) for fr in frames if fr["body_low"] > floor + hover_m]
    if high:
        f, height, who = max(high, key=lambda t: t[1])
        findings.append(_finding("hover", [who] if who else [], [h[0] for h in high], height, "m",
                                 f"the body hovers {height * 100:.0f} cm above the floor at {_span([h[0] for h in high])}"
                                 f" (worst frame {f}); a jump is the only intended case"))

    # pop and jitter per joint
    for std in sorted(rest):
        series = [(fr["frame"], fr["bones"].get(std)) for fr in frames]
        series = [(f, p) for f, p in series if p and p.get("rot") is not None]
        if len(series) < 3:
            continue
        pops, jitter = [], []
        deltas = []
        for (f0, p0), (f1, p1) in zip(series, series[1:]):
            if f1 != f0 + 1:
                deltas.append((f1, None, None))
                continue
            d = rotation_delta(p0["rot"], p1["rot"])
            deltas.append((f1, math.degrees(_len(d)), d))
        for k in range(1, len(deltas) - 1):
            f, speed, _ = deltas[k]
            if speed is None or deltas[k - 1][1] is None or deltas[k + 1][1] is None:
                continue
            around = max(deltas[k - 1][1], deltas[k + 1][1], 1.0)
            if speed > pop_deg and speed > POP_RATIO * around:
                pops.append((f, speed))
        turn_of = {}
        for k in range(len(deltas) - 1):
            (_, s1, d1), (f2, s2, d2) = deltas[k], deltas[k + 1]
            if s1 is None or s2 is None or s1 < jitter_deg or s2 < jitter_deg:
                continue
            if _dot(d1, d2) < 0:
                jitter.append(f2)
                turn_of[f2] = max(s1, s2)
        for run in _runs(jitter):
            if len(run) >= JITTER_RUN:
                findings.append(_finding("jitter", [std], run, max(turn_of[f] for f in run), "deg",
                                         f"{std} jitters (turns back and forth up to "
                                         f"{max(turn_of[f] for f in run):.1f} degrees a frame) at {_span(run)}"))
        for f, speed in pops:
            findings.append(_finding("pop", [std], [f], speed, "deg",
                                     f"{std} pops: it turns {speed:.0f} degrees in frame {f} "
                                     f"(neighbours turn far less)"))

    # slide: a planted foot moving along the floor
    for foot in ("foot.L", "foot.R"):
        if foot not in rest:
            not_checked.append(f"slide of {foot}: the rig has no such bone")
            continue
        seq = []
        for fr in frames:
            p = fr["bones"].get(foot)
            if p and p.get("c") is not None and p.get("low") is not None:
                seq.append((fr["frame"], p))
        step_at, snaps = {}, []
        for (f0, p0), (f1, p1) in zip(seq, seq[1:]):
            if f1 != f0 + 1:
                continue
            planted = p0["low"] - floor <= PLANT_M and p1["low"] - floor <= PLANT_M
            step = math.dist(p0["c"][:2], p1["c"][:2])
            if planted and step > SNAP_M:
                snaps.append((f1, step))
            if planted and step > slide_m:
                step_at[f1] = step
        for f1, step in snaps:
            findings.append(_finding("snap", [foot], [f1], step, "m",
                                     f"{foot} jumps {step * 100:.0f} cm in one frame while planted, at frame {f1}"))
        for run in _runs(list(step_at)):
            if len(run) + 1 >= SLIDE_MIN_FRAMES:
                total = sum(step_at[f] for f in run)
                findings.append(_finding("slide", [foot], run, total, "m",
                                         f"{foot} moves {total * 100:.0f} cm along the floor while planted (path "
                                         f"length, not net distance) at {_span(run)}"))

    # knees and elbows: bend side against the rest bend (or the rig's forward), and sideways splay
    forward = tuple(m.get("forward") or (0.0, -1.0, 0.0))
    for side in ("L", "R"):
        for kind, top, low, end, is_knee in (
            ("knee", f"thigh.{side}", f"shin.{side}", f"shin.{side}", True),
            ("elbow", f"upper_arm.{side}", f"forearm.{side}", f"forearm.{side}", False),
        ):
            if top not in rest or low not in rest:
                not_checked.append(f"{kind} {side}: the rig has no {top} or {low} bone")
                continue
            rest_top, rest_low = rest[top], rest[low]
            hip, knee, ankle = rest_top["a"], rest_top["b"], rest_low["b"]
            rest_off, rest_len = bend_offset(hip, knee, ankle)
            axis = _norm(_sub(ankle, hip))
            if axis is None:
                not_checked.append(f"{kind} {side}: the limb has no length in the rest pose")
                continue
            if _len(rest_off) >= MIN_BEND_M:
                bend = _norm(rest_off)              # the rig's own bend side
            elif is_knee:
                # a straight rest leg: the knee bends forward (the rig's facing, from the eyes)
                bend = _norm(_sub(forward, _mul(axis, _dot(forward, axis))))
            else:
                bend = None
            if bend is None:
                not_checked.append(f"{kind} {side}: the rest pose has no bend side to judge against")
                continue
            lateral = _norm(_cross(axis, bend))
            if not is_knee:
                not_checked.append(f"elbow {side} sideways: the elbow's bend plane is not judged (only backwards is)")
            back, splay, back_worst = [], [], 0.0
            length = max(rest_len, 1e-6)
            for fr in frames:
                pt, pl = fr["bones"].get(top), fr["bones"].get(low)
                if not pt or not pl or pt.get("a") is None or pl.get("b") is None:
                    continue
                # the bend side and the sideways direction turn with the body in this frame
                turn = body_turn(fr, m.get("rest_body"))
                here_bend = _norm(quat_rotate(turn, bend))
                if here_bend is None:
                    continue
                off, _ = bend_offset(pt["a"], pt["b"], pl["b"])
                if _dot(off, here_bend) < -KNEE_BACK_M:
                    back.append(fr["frame"])
                    back_worst = max(back_worst, -_dot(off, here_bend))
                if is_knee and lateral is not None:
                    side_off = abs(_dot(off, quat_rotate(turn, lateral)))
                    if side_off > SPLAY_FRAC * length:
                        splay.append((fr["frame"], side_off))
            name = f"{kind}"
            if back:
                findings.append(_finding(f"{name}_backwards", [top, low], back, back_worst, "m",
                                         f"the {kind} {side} bends the wrong way: {back_worst * 100:.0f} cm to the "
                                         f"wrong side of the hip-ankle line, at {_span(back)}"))
            if splay:
                worst = max(splay, key=lambda t: t[1])
                findings.append(_finding(f"{name}_splayed", [top, low], [s[0] for s in splay], worst[1], "m",
                                         f"the {kind} {side} is pushed {worst[1] * 100:.0f} cm sideways at "
                                         f"{_span([s[0] for s in splay])}"))

    findings.sort(key=lambda f: (f["kind"], f["bones"], f["frames"][0] if f["frames"] else 0))
    counts = {}
    for f in findings:
        counts[f["kind"]] = counts.get(f["kind"], 0) + 1
    return {"schema": SCHEMA + ".report", "rig": m.get("rig", {}), "floor": floor, "frames": m.get("frames"),
            "findings": findings, "counts": counts, "not_checked": not_checked}


# ---------------------------------------------------------------- repair plan and re-check

REPAIRABLE = {"pop": "smooth", "jitter": "smooth", "inside": "push", "sunk": "lift", "slide": "slide"}


def plan_from(report, m) -> dict:
    """The repairs the Blender side should try, from a judged report. Pure: nothing is changed here."""
    plan = {"smooth": [], "push": [], "lift": [], "slide": [], "not_repaired": []}
    rest = m.get("rest", {})
    parents = m.get("parents", {})
    floor = float(m.get("floor", 0.0))
    by_frame = {fr["frame"]: fr["bones"] for fr in m.get("frames_data", [])}
    slides = [f for f in report["findings"] if f["kind"] == "slide"]

    def other_foot_moves_with(foot, frames):
        """A root hold moves both feet. True when the other foot is planted over these frames and does not slide
        over them too (then the hold would slide it)."""
        other = "foot.R" if foot == "foot.L" else "foot.L"
        planted = any((by_frame.get(f, {}).get(other) or {}).get("low") is not None
                      and by_frame[f][other]["low"] - floor <= PLANT_M for f in frames)
        sliding = any(other in s["bones"] and set(s["frames"]) & set(frames) for s in slides)
        return planted and not sliding

    for f in report["findings"]:
        kind = f["kind"]
        if kind in ("pop", "jitter"):
            plan["smooth"].append({"bone": f["bones"][0], "frames": f["frames"], "kind": kind})
        elif kind == "inside":
            a, b = f["bones"]
            offender = next((x for x in (a, b) if limb_of(x)), None)
            if offender is None or (limb_of(a) and limb_of(b)):
                plan["not_repaired"].append(_skip(f, "both parts are limbs: pick which one moves in the scene"))
                continue
            joint = parents.get(offender)
            if not joint or joint == "root" or joint not in rest:
                plan["not_repaired"].append(_skip(f, "the part's parent is the root or missing, so there is nothing to turn"))
                continue
            other = b if offender == a else a
            plan["push"].append({"limb": offender, "block": other, "turn": joint, "frames": f["frames"]})
        elif kind == "sunk":
            plan["lift"].append({"frames": f["frames"]})
        elif kind == "slide":
            if other_foot_moves_with(f["bones"][0], f["frames"]):
                plan["not_repaired"].append(_skip(f, "the other foot is planted here: holding the root would slide it "
                                                     "(needs the feet re-planted)"))
            else:
                plan["slide"].append({"foot": f["bones"][0], "frames": f["frames"]})
        else:
            plan["not_repaired"].append(_skip(f, _no_repair_reason(kind)))
    return plan


def _no_repair_reason(kind):
    if kind == "hover":
        return "a hovering body needs a decision (lower the root or fix the pose); no automatic repair"
    if kind.startswith("knee") or kind.startswith("elbow"):
        return "a wrong bend needs the limb re-posed (IK or a new key); no automatic repair"
    return "no automatic repair for this fault"


def _skip(finding, reason):
    text = finding.get("text") or f"{finding['kind']} on {', '.join(finding['bones'])}"
    return {"kind": finding["kind"], "bones": finding["bones"], "frames": finding["frames"], "text": text,
            "reason": reason}


BODY_KINDS = ("sunk", "hover")          # whole-body faults: the lowest part may change, the frames are what count


def _same(one, two, slack=2):
    """Two findings are the same fault: same kind, the same part (a body fault needs no same part), and frames
    within `slack` of each other."""
    if one["kind"] != two["kind"]:
        return False
    if one["kind"] not in BODY_KINDS and not (set(one["bones"]) & set(two["bones"])):
        return False
    return any(abs(a - b) <= slack for a in one["frames"] for b in two["frames"])


def compare(before: dict, after: dict) -> dict:
    """Which findings the re-check still shows. A before-finding counts as repaired only when no after-finding is the
    same fault (see _same). Findings that appear only after the fix are reported as introduced."""
    still, repaired = [], []
    for b in before["findings"]:
        (still if any(_same(a, b) for a in after["findings"]) else repaired).append(b)
    introduced = [a for a in after["findings"] if not any(_same(a, b) for b in before["findings"])]
    return {"repaired": repaired, "still": still, "introduced": introduced,
            "before": before["counts"], "after": after["counts"]}


def summary(report: dict) -> str:
    if not report["findings"]:
        return "clean: no faults found"
    return f"{len(report['findings'])} faults: " + ", ".join(f"{k} {v}" for k, v in sorted(report["counts"].items()))


# ---------------------------------------------------------------- Blender runs

def _frames_arg(text):
    if not text:
        return None
    a, _, b = text.partition(":")
    if not (a.lstrip("-").isdigit() and b.isdigit()) or int(b) < int(a):
        raise AnimGuardError("--frames must be a:b with a <= b")
    return int(a), int(b)


def _measure(blend, frames, floor, out_path):
    args = ["--mode", "measure", "--blend", str(blend), "--out", str(out_path), "--floor", str(floor)]
    if frames:
        args += ["--frames", f"{frames[0]}:{frames[1]}"]
    result = blender_run.run(SCRIPT, args, timeout=900)
    if not result.ok or not Path(out_path).is_file():
        raise AnimGuardError(f"Blender measure failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    return json.loads(Path(out_path).read_text(encoding="utf-8"))


def _work_path(name):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = paths.projects_dir() / "_animguard" / f"{name}_{stamp}.json"
    saveguard.prepare_write(path)
    return path


def check_blend(blend, frames=None, floor=0.0, out=None) -> dict:
    measured = _measure(blend, frames, floor, _work_path("measure"))
    report = judge(measured)
    report["blend"] = str(blend)
    if out:
        saveguard.prepare_write(out).write_text(json.dumps(report, indent=1), encoding="utf-8")
        report["file"] = str(out)
    return report


def fix_blend(blend, out, frames=None, floor=0.0, report_path=None) -> dict:
    out = Path(out)
    saveguard.check_write_path(out)
    before_m_path = _work_path("before")
    before_m = _measure(blend, frames, floor, before_m_path)
    before = judge(before_m)
    plan = plan_from(before, before_m)
    plan_path = _work_path("plan")
    plan_path.write_text(json.dumps(plan, indent=1), encoding="utf-8")
    log_path = _work_path("repairlog")
    args = ["--mode", "fix", "--blend", str(blend), "--measure", str(before_m_path), "--plan", str(plan_path),
            "--out", str(out), "--floor", str(floor), "--log", str(log_path)]
    if frames:
        args += ["--frames", f"{frames[0]}:{frames[1]}"]
    result = blender_run.run(SCRIPT, args, timeout=1800)
    if not result.ok or not out.is_file():
        raise AnimGuardError(f"Blender fix failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    done = json.loads(log_path.read_text(encoding="utf-8"))
    after_m = _measure(out, frames, floor, _work_path("after"))
    after = judge(after_m)
    verdict = compare(before, after)
    blender_side = [r for r in done.get("not_repaired", [])]
    still = [_brief(f, reason=_reason_for(f, plan)) for f in verdict["still"] if f["kind"] in REPAIRABLE]
    # a planner skip is listed while the re-check still shows its fault; a skip the re-check no longer shows was
    # cleared by another repair and is listed as repaired, not as not repaired
    skipped = [r for r in plan["not_repaired"] + blender_side
               if r.get("kind") == "repair" or any(_same(a, r) for a in after["findings"])]
    report = {"blend": str(blend), "out": str(out), "before": before["counts"], "after": after["counts"],
              "repaired": [_brief(f) for f in verdict["repaired"]],
              "not_repaired": _group(still + skipped),
              "introduced": [_brief(f) for f in verdict["introduced"]],
              "applied": done.get("applied", {}), "after_clean": not after["findings"]}
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=1), encoding="utf-8")
        report["file"] = str(report_path)
    return report


def _group(items):
    """One entry per (kind, parts, reason), with the frames of every entry merged."""
    groups = {}
    for it in items:
        key = (it["kind"], tuple(it.get("bones", [])), it.get("reason"))
        g = groups.setdefault(key, {"kind": it["kind"], "bones": list(it.get("bones", [])), "frames": set(),
                                    "reason": it.get("reason"), "text": it.get("text"), "n": 0})
        g["frames"].update(it.get("frames", []))
        g["n"] += 1
    out = []
    for g in groups.values():
        g["frames"] = sorted(g["frames"])
        if g["n"] > 1 or not g["text"]:
            where = ", ".join(g["bones"]) or "the body"
            g["text"] = f"{g['kind']} on {where}" + (f" ({_span(g['frames'])})" if g["frames"] else "")
        del g["n"]
        out.append(g)
    return out


def _brief(f, reason=None):
    d = {"kind": f["kind"], "bones": f["bones"], "frames": f["frames"], "text": f["text"]}
    if reason:
        d["reason"] = reason
    return d


def _reason_for(f, plan):
    if f["kind"] in REPAIRABLE:
        return "repair applied but the re-check still shows it"
    return _no_repair_reason(f["kind"])


def _print_report(report):
    print(summary(report))
    for f in report["findings"]:
        print(f"  [{f['kind']}] {f['text']}")
    for n in report.get("not_checked", []):
        print(f"  not checked: {n}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.animguard")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--blend", required=True)
    c.add_argument("--frames")
    c.add_argument("--floor", type=float, default=0.0)
    c.add_argument("--out")
    f = sub.add_parser("fix")
    f.add_argument("--blend", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--frames")
    f.add_argument("--floor", type=float, default=0.0)
    f.add_argument("--report")
    args = ap.parse_args(argv)
    try:
        frames = _frames_arg(args.frames)
        if args.command == "check":
            report = check_blend(Path(args.blend).resolve(), frames, args.floor,
                                 Path(args.out).resolve() if args.out else None)
            _print_report(report)
            return 1 if report["findings"] else 0
        report = fix_blend(Path(args.blend).resolve(), Path(args.out).resolve(), frames, args.floor,
                           Path(args.report).resolve() if args.report else None)
        print(json.dumps({k: report[k] for k in ("before", "after", "repaired", "not_repaired", "introduced",
                                                  "after_clean")}, indent=1))
        return 0 if report["after_clean"] else 1
    except (AnimGuardError, saveguard.SaveGuardError, blender_run.BlenderNotFound, OSError, ValueError) as exc:
        print(f"animguard: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
