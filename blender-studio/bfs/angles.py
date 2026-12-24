"""Are things turned and placed as the reference shows them? Furniture, screens and both characters: turn, place, size.

    python -m bfs.angles check --take <take.json> --job <angles job.json> [--out projects\\<...>.json]

A job (bs.angles-job.v1) names a film time and what the reference shows there, in picture shares (x right, y down):

    "things": {"monitor": {"front": [[x,y] x4: top-left, top-right, bottom-right, bottom-left],
                           "side": [[x,y] x2: back top-right, back bottom-right],      (optional)
                           "turn_guess": -45},     (optional: how the face is turned as you read it, where the picture
                                                   leaves it open: 0 square on, positive toward the picture's right)
               "patient": {"head": [x0,y0,x1,y1], "facing_deg": 35, "axis": [[hips x,y], [head x,y]]},
               "hero":    {"facing_deg": 145}}

The built scene says where each thing really is (bfs\\blender\\angle_facts.py reads what the set builder recorded, so
the check sees what was built, not what the layout meant). For a thing with a front face the tool also solves the turn,
move and size that would put it on the reference's corners, seen through the take's own camera. facing_deg is how far a
face is turned from looking at the camera (0 at us, 180 away, positive toward the picture's right).
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

from . import blender_run, saveguard, take as takes

SCHEMA = "bs.angles-job.v1"
SCRIPT = Path(__file__).resolve().parent / "blender" / "angle_facts.py"
LIMITS = {"turn_deg": 8.0, "place": 0.015, "size": 0.08, "roll_deg": 4.0, "facing_deg": 15.0, "axis_deg": 8.0}
ASPECT = 16 / 9


class AngleError(ValueError):
    pass


def check_job(job) -> dict:
    if job.get("schema") != SCHEMA or not job.get("things"):
        raise AngleError(f"an angles job is {SCHEMA} with things")
    for name, entry in job["things"].items():
        if not any(k in entry for k in ("front", "head", "facing_deg", "axis")):
            raise AngleError(f"{name}: give front, head, axis or facing_deg")
        for key, count in (("front", 4), ("side", 2), ("axis", 2)):
            if key in entry and (len(entry[key]) != count or any(len(p) != 2 for p in entry[key])):
                raise AngleError(f"{name}: {key} is {count} picture points")
        if "head" in entry and len(entry["head"]) != 4:
            raise AngleError(f"{name}: head is x0,y0,x1,y1")
    return job


def seen(cam, point):
    """A world point as picture shares, y down, or None behind the camera."""
    got = takes.project(cam, tuple(point))
    return None if got is None else (got[0], 1.0 - got[1])


def length_of(a, b) -> float:
    """Distance in the picture, in shares of its width."""
    return math.hypot(a[0] - b[0], (a[1] - b[1]) / ASPECT)


def angle_of(a, b) -> float:
    """Degrees of the line a to b against the picture's level (positive: it climbs to the right)."""
    return math.degrees(math.atan2(-(b[1] - a[1]) / ASPECT, b[0] - a[0]))


def wrap(degrees) -> float:
    return (degrees + 180.0) % 360.0 - 180.0


def quad_numbers(points) -> dict:
    """Centre, size, lean and which side looks nearer of a four-cornered face seen in the picture."""
    tl, tr, br, bl = points
    centre = (sum(p[0] for p in points) / 4, sum(p[1] for p in points) / 4)
    wide = (length_of(tl, tr) + length_of(bl, br)) / 2
    high = (length_of(tl, bl) + length_of(tr, br)) / 2
    return {"centre": centre, "wide": wide, "high": high, "roll": (angle_of(tl, tr) + angle_of(bl, br)) / 2,
            "left_over_right": length_of(tl, bl) / max(1e-6, length_of(tr, br))}


def moved_face(front, back, cam, change):
    """The face (and its back) after turning `turn` degrees about its own middle, sliding along the picture's across and
    up, and scaling about its middle: change = (turn, right, up, scale[, wide, deep]); wide and deep stretch the thing
    along its own face and from front to back."""
    turn, right, up, scale = change[:4]
    wide, deep = (list(change[4:6]) + [1.0, 1.0])[:2]
    solid = [tuple(p) for p in list(front) + list(back)]
    centre = tuple(sum(p[i] for p in solid) / len(solid) for i in range(3))
    along = takes.unit((front[1][0] - front[0][0], front[1][1] - front[0][1], 0.0))
    into = (-along[1], along[0], 0.0)
    forward = takes.unit(takes.sub(cam["look"], cam["pos"]))
    across = takes.unit((forward[1], -forward[0], 0.0))
    a = math.radians(turn)
    out = []
    for p in solid:
        rel = takes.sub(p, centre)
        x, y = takes.dot(rel, along) * wide, takes.dot(rel, into) * deep
        flat = (along[0] * x + into[0] * y, along[1] * x + into[1] * y)
        spun = (flat[0] * math.cos(a) - flat[1] * math.sin(a), flat[0] * math.sin(a) + flat[1] * math.cos(a), rel[2])
        out.append(tuple(centre[i] + spun[i] * scale + across[i] * right + (up if i == 2 else 0.0) for i in range(3)))
    return out[:len(front)], out[len(front):]


def face_angle(cam, front) -> float:
    """How far an upright face is turned from looking at the camera (degrees, positive toward the picture's right)."""
    along = takes.unit((front[1][0] - front[0][0], front[1][1] - front[0][1], 0.0))
    middle = tuple(sum(p[i] for p in front) / len(front) for i in range(3))
    return facing_deg(cam, (along[1], -along[0], 0.0), middle)


def solve_face(cam, front, back, wanted_front, wanted_side=None, turn_guess=None) -> dict:
    """The turn (degrees, anticlockwise seen from above), the move (metres: right, up) and the size that put the built
    face on the reference's corners. With a seen side the width and depth are solved too; without one the turn rests on
    the face's shape alone and is less sure."""
    from scipy.optimize import least_squares
    shape = bool(wanted_side and back)
    now = face_angle(cam, front)

    def residuals(change):
        now_front, now_back = moved_face(front, back, cam, change)
        out = []
        for p, want in zip(now_front, wanted_front):
            got = seen(cam, p)
            if got is None:
                return [9.0] * (len(wanted_front) * 2 + (len(wanted_side or []) * 2 if shape else 0) + 5)
            out += [got[0] - want[0], (got[1] - want[1]) / ASPECT]
        for p, want in zip([now_back[1], now_back[2]] if wanted_side else [], wanted_side or []):
            got = seen(cam, p)
            out += [got[0] - want[0], (got[1] - want[1]) / ASPECT]
        lean = change[0] / 9000.0 if turn_guess is None else (now + change[0] - turn_guess) / 600.0
        out += [lean, (change[3] - 1.0) / 60.0, change[1] / 600.0,                     # as little change as will do
                (change[4] - 1.0) / 60.0, (change[5] - 1.0) / 90.0]
        return out

    best = None
    starts = (-30.0, 0.0, 30.0) if turn_guess is None else (max(-70.0, min(70.0, turn_guess - now)),)
    for start in starts:                                          # a flat face can look right two ways
        room = 0.6 if shape else 1e-6
        found = least_squares(residuals, [start, 0.0, 0.0, 1.0, 1.0, 1.0], diff_step=1e-4,
                              bounds=([-75.0, -1.5, -1.0, 0.5, 1 - room, 1 - room], [75.0, 1.5, 1.0, 1.8, 1 + room, 1 + room]))
        if best is None or found.cost < best.cost:
            best = found
    turn, right, up, scale, wide, deep = (float(v) for v in best.x)
    left = np.array(residuals(best.x)[:-5]).reshape(-1, 2)
    forward = takes.unit(takes.sub(cam["look"], cam["pos"]))
    across = takes.unit((forward[1], -forward[0], 0.0))
    return {"turn_deg": round(turn, 1), "right_m": round(right, 3), "up_m": round(up, 3), "scale": round(scale, 3),
            "wide": round(wide, 3), "deep": round(deep, 3),
            "move_world": [round(across[0] * right, 3), round(across[1] * right, 3), round(up, 3)],
            "left_off": round(float(np.sqrt((left ** 2).sum(axis=1)).mean()), 4)}


def check_thing(name, want, built, cam) -> tuple:
    """(row of numbers, list of faults) for one thing."""
    row, faults = {}, []
    if "front" in want:
        if not built.get("front"):
            return {"not_checked": "the set did not record this thing's front"}, [f"{name}: not checked (no recorded front)"]
        ours = [seen(cam, p) for p in built["front"]]
        if any(p is None for p in ours):
            return {"not_checked": "behind the camera"}, [f"{name}: it is behind the camera"]
        a, b = quad_numbers(ours), quad_numbers(want["front"])
        off = length_of(a["centre"], b["centre"])
        size = math.sqrt((a["wide"] * a["high"]) / max(1e-9, b["wide"] * b["high"]))
        row = {"centre_off": round(off, 4), "size_ratio": round(size, 3), "roll_off_deg": round(a["roll"] - b["roll"], 1),
               "seen": [[round(v, 4) for v in p] for p in ours]}
        fix = solve_face(cam, built["front"], built.get("back") or [], want["front"],
                         want.get("side") if built.get("back") else None, want.get("turn_guess"))
        row["fix"] = fix
        if abs(fix["turn_deg"]) > LIMITS["turn_deg"]:
            faults.append(f"{name}: turn it {fix['turn_deg']:+.0f} degrees (seen from above, anticlockwise)")
        if off > LIMITS["place"]:
            faults.append(f"{name}: {off * 100:.1f}% of the picture away: move {fix['right_m'] * 100:+.0f} cm right, "
                          f"{fix['up_m'] * 100:+.0f} cm up")
        if abs(size - 1) > LIMITS["size"]:
            faults.append(f"{name}: {abs(size - 1) * 100:.0f}% too {'big' if size > 1 else 'small'}")
        if abs(row["roll_off_deg"]) > LIMITS["roll_deg"]:
            faults.append(f"{name}: its level edges lean {row['roll_off_deg']:+.0f} degrees against the reference")
    if "head" in want:
        corners = [seen(cam, p) for p in built.get("head", [])]
        if not corners or any(p is None for p in corners):
            faults.append(f"{name}: head not checked (nothing recorded)")
        else:
            box = [min(p[0] for p in corners), min(p[1] for p in corners), max(p[0] for p in corners),
                   max(p[1] for p in corners)]
            centre = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            theirs = want["head"]
            their_centre = ((theirs[0] + theirs[2]) / 2, (theirs[1] + theirs[3]) / 2)
            off = length_of(centre, their_centre)
            size = (box[3] - box[1]) / max(1e-6, theirs[3] - theirs[1])
            row.update(head=[round(v, 4) for v in box], head_off=round(off, 4), head_size_ratio=round(size, 3))
            if off > LIMITS["place"]:
                faults.append(f"{name}: the head is {off * 100:.1f}% of the picture away: move it "
                              f"{(their_centre[0] - centre[0]) * 100:+.1f}% right, {(their_centre[1] - centre[1]) * 100:+.1f}% down")
            if abs(size - 1) > 2 * LIMITS["size"]:
                faults.append(f"{name}: the head is {abs(size - 1) * 100:.0f}% too {'big' if size > 1 else 'small'}")
    if "axis" in want:
        ends = [seen(cam, p) for p in built.get("axis", [])]
        if len(ends) != 2 or any(p is None for p in ends):
            faults.append(f"{name}: lie of the body not checked (nothing recorded)")
        else:
            off = wrap(angle_of(*ends) - angle_of(*want["axis"]))
            row["axis_off_deg"] = round(off, 1)
            if abs(off) > LIMITS["axis_deg"]:
                faults.append(f"{name}: the body lies {off:+.0f} degrees off the reference's line")
    if "facing_deg" in want:
        if built.get("normal") is None:
            faults.append(f"{name}: facing not checked (nothing recorded)")
        else:
            ours = facing_deg(cam, built["normal"], built["at"])
            off = wrap(ours - want["facing_deg"])
            row.update(facing_deg=round(ours, 1), facing_off_deg=round(off, 1))
            if abs(off) > LIMITS["facing_deg"]:
                faults.append(f"{name}: the face is turned {ours:.0f} degrees, the reference {want['facing_deg']:.0f}: "
                              f"turn it {-off:+.0f} degrees")
    return row, faults


def facing_deg(cam, normal, at) -> float:
    """How far a face looks away from the camera on the level: 0 at us, 180 away, positive toward the picture's right."""
    to_us = takes.unit((cam["pos"][0] - at[0], cam["pos"][1] - at[1], 0.0))
    face = takes.unit((normal[0], normal[1], 0.0))
    right = (-to_us[1], to_us[0], 0.0)                              # the picture's right, seen from the camera
    return math.degrees(math.atan2(takes.dot(face, right), takes.dot(face, to_us)))


def judge(job, facts, cam) -> dict:
    things, faults = {}, []
    for name, want in job["things"].items():
        row, found = check_thing(name, want, facts.get(name, {}), cam)
        things[name] = row
        faults += found
    good = len(things) - len({f.split(":")[0] for f in faults})
    return {"things": things, "faults": faults, "score": round(100.0 * good / max(1, len(things)), 1)}


def run(spec, job, out=None) -> dict:
    scene = takes.names(spec)["scene"]
    if not scene.is_file():
        raise AngleError("build the take first")
    from . import paths
    base = paths.repo_root() / "projects" / spec["code"] / "check"
    n = 1
    while (base / f"angle_facts_v{spec['version']:03d}_{n:02d}.json").exists():
        n += 1
    raw = saveguard.check_write_path(base / f"angle_facts_v{spec['version']:03d}_{n:02d}.json")
    frame = 1 + int(round(job["time"] * spec["fps"]))
    frame = max(1, min(takes.frame_count(spec), frame))
    report = takes.names(spec)["report"]
    result = blender_run.run(SCRIPT, ["--scene", scene, "--frame", str(frame), "--build", report, "--report", raw], timeout=900)
    if not result.ok or not raw.is_file():
        raise AngleError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    facts = json.loads(raw.read_text(encoding="utf-8"))
    judged = judge(job, facts["things"], takes.camera_path(spec)[frame - 1])
    judged.update(frame=frame, facts=str(raw))
    if out:
        saveguard.prepare_write(out).write_text(json.dumps(judged, indent=1), encoding="utf-8")
    return judged


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.angles")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--take", required=True)
    c.add_argument("--job", required=True)
    c.add_argument("--out")
    args = ap.parse_args(argv)
    try:
        job = check_job(json.loads(Path(args.job).read_text(encoding="utf-8")))
        judged = run(takes.load(args.take), job, args.out)
        print(json.dumps(judged, indent=1))
        return 1 if judged["faults"] else 0
    except (AngleError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, KeyError,
            blender_run.BlenderNotFound) as exc:
        print(f"angles: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
