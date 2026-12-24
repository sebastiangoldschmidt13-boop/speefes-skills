"""Holding a weapon so it looks real: the sword is fixed in the fist, and the arm and wrist are solved to put it
where the sword path says. Pure Python, tested; bfs\\blender\\take_build.py poses what this finds.

A rig says where its fist closes (armature properties bfs_grip_point_R and bfs_grip_axis_R, in the hand bone's own
space; the axis points toward the blade). While the sword is held, its place in that space never changes. Four things
are free per frame: the elbow's swivel, the forearm's turn (pronation) and two wrist bends. They are chosen to reach
the grip, keep the blade near the path's aim, keep the wrist comfortable and not jump between frames. When no
comfortable pose gives the path's aim, the blade's aim gives way, and the report says on which frames and by how much.

    python -m bfs.grip judge --report <grip_check report.json>

Matrices are three rows; a bone's matrix turns its own space into the world.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import take

# degrees. bend: the wrist away from straight; turn: the forearm's twist; swivel: the elbow away from its keyed side
# a held handle leans this far outward, and toward the end of the arm, per unit forward (rigs in the studio's A-pose)
SLOPE, LEAN = 0.4325, 0.175
LIMITS = {"bend": 50.0, "turn": 100.0, "swivel": 150.0,
          "miss_m": 0.015, "aim_off": 40.0, "drift_m": 0.002, "drift_deg": 1.0, "pop_deg": 35.0, "clear_m": 0.015,
          # a joint may move fast when the blade does (a strike): a pop is a joint far faster than the blade
          "swing_share": 1.5, "swing_extra": 15.0}
WEIGHTS = {"aim": 4.0, "planted_aim": 14.0, "bend": 0.7, "turn": 0.12, "swivel": 0.25, "miss": 3.0, "steady": 2.2}
STEPS = (math.radians(24.0), math.radians(10.0), math.radians(4.0), math.radians(1.5), math.radians(0.5))
PLANTED_AIM_Z = -0.93                 # a blade pointing this far down with its tip in the floor stands planted


class GripError(ValueError):
    pass


# ---- small matrix maths ------------------------------------------------------------------------------

def apply(m, v):
    return tuple(m[r][0] * v[0] + m[r][1] * v[1] + m[r][2] * v[2] for r in range(3))


def times(a, b):
    return tuple(tuple(a[r][0] * b[0][c] + a[r][1] * b[1][c] + a[r][2] * b[2][c] for c in range(3)) for r in range(3))


def transposed(m):
    return tuple(tuple(m[c][r] for c in range(3)) for r in range(3))


def columns(x, y, z):
    return ((x[0], y[0], z[0]), (x[1], y[1], z[1]), (x[2], y[2], z[2]))


IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def about(axis, angle):
    """The turn by `angle` radians about `axis` (Rodrigues)."""
    x, y, z = take.unit(axis)
    c, s = math.cos(angle), math.sin(angle)
    k = 1.0 - c
    return ((c + x * x * k, x * y * k - z * s, x * z * k + y * s),
            (y * x * k + z * s, c + y * y * k, y * z * k - x * s),
            (z * x * k - y * s, z * y * k + x * s, c + z * z * k))


def swing(a, b):
    """The smallest turn that takes direction a onto direction b."""
    a, b = take.unit(a), take.unit(b)
    axis = take.cross(a, b)
    size = take.length(axis)
    if size < 1e-9:
        if take.dot(a, b) > 0:
            return IDENTITY
        axis = take.cross(a, (1.0, 0.0, 0.0))
        if take.length(axis) < 1e-6:
            axis = take.cross(a, (0.0, 1.0, 0.0))
        return about(axis, math.pi)
    return about(axis, math.atan2(size, take.dot(a, b)))


def angle_between(a, b) -> float:
    """Degrees between two directions."""
    return math.degrees(math.acos(max(-1.0, min(1.0, take.dot(take.unit(a), take.unit(b))))))


def turn_between(a, b) -> float:
    """Degrees of the turn from orientation a to orientation b."""
    m = times(b, transposed(a))
    return math.degrees(math.acos(max(-1.0, min(1.0, (m[0][0] + m[1][1] + m[2][2] - 1.0) / 2.0))))


# ---- the hand and the sword in it ----------------------------------------------------------------------

def sword_in_hand(axis):
    """The sword's orientation in the hand's space: its +Z (to the tip) along the grip axis, its crossguard (+X) in the
    plane of the knuckles, as far forward along the hand as the axis allows."""
    z = take.unit(axis)
    forward = (0.0, 1.0, 0.0)
    x = take.sub(forward, take.mul(z, take.dot(forward, z)))
    if take.length(x) < 1e-6:
        raise GripError("the grip axis runs straight along the hand")
    x = take.unit(x)
    return columns(x, take.cross(z, x), z)


def held_direction(side) -> tuple:
    """Where a held handle points in the resting character's space for a block hand "R" or "L": forward (-Y), leaning
    outward and toward the end of the A-posed arm."""
    outward, root2 = (-1.0 if side == "R" else 1.0), math.sqrt(2.0)
    return take.unit((outward * (SLOPE + LEAN) * root2, -1.0, (SLOPE - LEAN) * root2))


def planted(state, sword) -> bool:
    """Is the sword standing with its tip in the floor? state: {grip, aim}; sword: {grip_z, tip_z}."""
    tip = take.blade_point(state, sword["tip_z"], sword)
    return tip[2] <= 0.0 and state["aim"][2] <= PLANTED_AIM_Z


# ---- solving ----------------------------------------------------------------------------------------------

def pose(arm, frame, free, start=None):
    """The arm for one set of free angles. arm: {upper, lower, hand_grip, hand_axis, upper_len, lower_len,
    forearm_rest, hand_rest}; frame: {shoulder, grip, pole}; free: (swivel, turn, bend_x, bend_z) in radians."""
    swivel, turn, bend_x, bend_z = free
    shoulder, goal = frame["shoulder"], frame["grip"]
    rest_hand = arm["hand_rest"]
    rest_dir = take.unit(tuple(row[1] for row in arm["forearm_rest"]))
    bend = times(about(tuple(row[0] for row in rest_hand), bend_x), about(tuple(row[2] for row in rest_hand), bend_z))
    wrist = start or take.sub(goal, apply(rest_hand, arm["hand_grip"]))
    for _ in range(4):                       # the wrist depends on the hand, which depends on the forearm
        pole = apply(about(take.sub(wrist, shoulder), swivel), frame["pole"])
        elbow, end = take.two_bone(shoulder, wrist, arm["upper_len"], arm["lower_len"], pole)
        along = take.unit(take.sub(end, elbow))
        carry = times(about(along, turn), swing(rest_dir, along))
        hand = times(carry, times(bend, rest_hand))
        wrist = take.sub(goal, apply(hand, arm["hand_grip"]))
    held = take.add(end, apply(hand, arm["hand_grip"]))
    return {"elbow": elbow, "wrist": end, "forearm": times(carry, arm["forearm_rest"]), "hand": hand, "grip": held,
            "miss_m": take.length(take.sub(held, goal)), "aim": take.unit(apply(hand, arm["hand_axis"]))}


def cost(arm, frame, free, before, weights=WEIGHTS):
    got = pose(arm, frame, free, before.get("wrist") if before else None)
    swivel, turn, bend_x, bend_z = (math.degrees(v) for v in free)
    aim_weight = weights["planted_aim"] if frame.get("planted") else weights["aim"]
    total = aim_weight * (angle_between(got["aim"], frame["aim"]) / 30.0) ** 2
    total += weights["bend"] * ((bend_x ** 2 + bend_z ** 2) / 30.0 ** 2)
    total += weights["turn"] * (turn / 60.0) ** 2 + weights["swivel"] * (swivel / 60.0) ** 2
    total += weights["miss"] * (got["miss_m"] / 0.01) ** 2
    if before:
        steps = [math.degrees(a - b) for a, b in zip(free, before["free"])]
        total += weights["steady"] * sum((v / 12.0) ** 2 for v in steps)
    return total, got


def bounds(limits=LIMITS):
    swivel, turn, bend = (math.radians(limits[k]) for k in ("swivel", "turn", "bend"))
    return ((-swivel, swivel), (-turn, turn), (-bend / math.sqrt(2.0), bend / math.sqrt(2.0)),
            (-bend / math.sqrt(2.0), bend / math.sqrt(2.0)))


def solve_one(arm, frame, before=None, limits=LIMITS):
    """The best free angles for one frame: a search that narrows from where the frame before ended."""
    box = bounds(limits)
    starts = [before["free"]] if before else [
        (math.radians(s), math.radians(t), 0.0, 0.0) for s in (-80.0, 0.0, 80.0) for t in (-60.0, 0.0, 60.0)]
    best = None
    for start in starts:
        free = list(start)
        score, got = cost(arm, frame, free, before)
        for step in STEPS:
            moved = True
            rounds = 0
            while moved and rounds < 12:
                moved, rounds = False, rounds + 1
                for i in range(4):
                    for sign in (1.0, -1.0):
                        trial = list(free)
                        trial[i] = max(box[i][0], min(box[i][1], trial[i] + sign * step))
                        if trial[i] == free[i]:
                            continue
                        value, result = cost(arm, frame, trial, before)
                        if value < score - 1e-9:
                            free, score, got, moved = trial, value, result, True
                            break
        if best is None or score < best[0]:
            best = (score, free, got)
    score, free, got = best
    return dict(got, free=tuple(free), score=score)


def solve(arm, frames, limits=LIMITS):
    """Solve every frame of one hold, forwards from its first frame, then once backwards from the end so an early
    choice that later runs out of room is corrected. Returns the poses in order."""
    if not frames:
        return []
    forward, before = [], None
    for frame in frames:
        before = solve_one(arm, frame, before, limits)
        forward.append(before)
    back, before = [None] * len(frames), forward[-1]
    for i in range(len(frames) - 1, -1, -1):
        before = solve_one(arm, frames[i], before, limits)
        back[i] = before
    total = lambda path: sum(p["score"] for p in path)
    return back if total(back) < total(forward) else forward


def facts(arm, frames, poses) -> list:
    """Per frame what a viewer could see wrong: miss, wrist bend, forearm turn, how far the aim gave way."""
    out = []
    for frame, got in zip(frames, poses):
        _, turn, bend_x, bend_z = (math.degrees(v) for v in got["free"])
        out.append({"frame": frame.get("frame"), "miss_m": round(got["miss_m"], 4),
                    "bend": round(math.hypot(bend_x, bend_z), 1), "turn": round(turn, 1),
                    "aim_off": round(angle_between(got["aim"], frame["aim"]), 1)})
    return out


# ---- judging a built scene --------------------------------------------------------------------------------

def judge(report, limits=None) -> dict:
    """Faults in a grip_check report: {"held": [{frame, miss_m, bend, turn, drift_m, drift_deg, clear_m, near}],
    "aim_off": [{frame, deg}], "pops": [[bone, frame, deg]]}. A report with no held frames cannot pass."""
    n = limits or LIMITS
    held = report.get("held")
    if not held:
        raise GripError("the report holds no frame with the sword in hand")
    faults = []

    def listed(name, key, bad, text):
        rows = [h for h in held if h.get(key) is None or bad(h[key])]
        if rows:
            worst = rows[0] if any(r.get(key) is None for r in rows) else max(rows, key=lambda r: abs(r[key]))
            faults.append(f"{name}: {len(rows)} frames {text}, worst at frame {worst['frame']} ({worst.get(key)})")

    listed("grip", "miss_m", lambda v: v > n["miss_m"], "miss the grip")
    listed("wrist", "bend", lambda v: v > n["bend"] + 0.5, "bend the wrist too far")
    listed("forearm", "turn", lambda v: abs(v) > n["turn"] + 0.5, "twist the forearm too far")
    listed("slip", "drift_m", lambda v: v > n["drift_m"], "let the sword slide in the fist")
    listed("slip", "drift_deg", lambda v: v > n["drift_deg"], "let the sword turn in the fist")
    listed("clearance", "clear_m", lambda v: v < n["clear_m"], "put the blade into the body")
    off = [a for a in report.get("aim_off", []) if a["deg"] > n["aim_off"]]
    if off:
        worst = max(off, key=lambda a: a["deg"])
        faults.append(f"aim: {len(off)} frames turn the blade more than {n['aim_off']:.0f} degrees from its path, "
                      f"worst at frame {worst['frame']} ({worst['deg']}): change the sword or hand keys there")
    pops = [p for p in report.get("pops", []) if p[2] > max(n["pop_deg"], (p[3] if len(p) > 3 else 0.0)
                                                             * n["swing_share"] + n["swing_extra"])]
    if pops:
        faults.append(f"pops: {len(pops)} joint snaps on the sword arm, first {pops[0][0]} at frame {pops[0][1]}")
    return {"held_frames": len(held), "faults": faults, "ok": not faults}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.grip")
    sub = ap.add_subparsers(dest="command", required=True)
    j = sub.add_parser("judge")
    j.add_argument("--report", required=True)
    c = sub.add_parser("check", help="measure a built take's hold and picture the hand")
    c.add_argument("--take", required=True, help="the take file the scene was built from")
    c.add_argument("--name", required=True, help="a new folder name under renders/_checks")
    c.add_argument("--frames")
    args = ap.parse_args(argv)
    try:
        if args.command == "check":
            from . import blender_run, cinematic, paths, take as takes
            spec = json.loads(Path(args.take).read_text(encoding="utf-8"))
            places = takes.names(spec)
            folder = paths.repo_root() / "renders" / "_checks" / args.name
            if folder.exists():
                raise GripError(f"{folder} exists: give a new --name")
            script_args = ["--blend", str(places["scene"]), "--build", str(places["report"]), "--out", str(folder)]
            if args.frames:
                script_args += ["--frames", args.frames]
            result = blender_run.run(paths.repo_root() / "bfs" / "blender" / "grip_check.py", script_args,
                                     timeout=900)
            if not result.ok or not (folder / "report.json").is_file():
                raise GripError(blender_run.log_tail(result.log_path))
            report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
            pictures = [(name[5:-4].replace("_", " "), folder / name) for name in report["pictures"]]
            sheet = cinematic.sheet(pictures, folder / "sheet.png", columns=4, size=(360, 360))
            print(json.dumps({"sheet": str(sheet), **report["verdict"]}, indent=2))
            return 0 if report["verdict"]["ok"] else 1
        verdict = judge(json.loads(Path(args.report).read_text(encoding="utf-8")))
        print(json.dumps(verdict, indent=2))
        return 0 if verdict["ok"] else 1
    except (GripError, OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
