"""Fit our camera, facing and limbs to what a reference picture shows.

    python -m bfs.fit camera --report <build report> --time 1.52 --head x0,y0,x1,y1 --ground "x,y x,y x,y x,y"
           [--size 2.05,0.9] [--start 150,12,40]
    python -m bfs.fit facing --take <take> --report <report> [--target <match target>]
    python -m bfs.fit limbs --take <take> --report <report> --shot 3 "foot.L=0.43,0.95@floor" "hand.R=0.57,0.48@0.75" [--out <new take>]

camera finds the angle (yaw, pitch) and lens that draw our head in the reference's head box AND a floor rectangle of a
real size (a bed: near left, near right, far right, far left feet) on the reference's floor points. Pitch and the yaw against
that rectangle are fixed by the picture; the lens only loosely (30 to 40 mm can draw nearly the same points) and the
absolute yaw stays near --start (turning both together draws the same picture), so give the start you believe. facing says which
way the character faces and looks in each shot, and which way it moves on screen, against the target's "facing" /
"looks" notes. limbs turns picture points into hand and foot targets (feet on the floor, hands at a height in metres).
Boxes and points are shares of the picture, y down. Pure Python (scipy for the camera search).
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import layout, match, saveguard, take as takes

DIRECTIONS = ("toward", "away", "left", "right", "up", "down", "still")


class FitError(ValueError):
    pass


def seen_at(cam, point):
    """Picture point (y down) of a world point, or None behind the camera."""
    p = takes.project(cam, point)
    return None if p is None else (p[0], 1.0 - p[1])


def rectangle(cx, cy, turn, length, width) -> list:
    """Floor corners near left, near right, far right, far left of a rectangle turned `turn` radians."""
    across = (math.cos(turn), math.sin(turn), 0.0)
    away = (-math.sin(turn), math.cos(turn), 0.0)
    at = lambda a, b: (cx + across[0] * a + away[0] * b, cy + across[1] * a + away[1] * b, 0.0)
    return [at(-length / 2, -width / 2), at(length / 2, -width / 2), at(length / 2, width / 2), at(-length / 2, width / 2)]


def camera(points, head, ground, size=(2.05, 0.9), start=(150.0, 12.0, 40.0), behind=0.25) -> dict:
    """The camera (view angle and lens) under which our head fills `head` and a floor rectangle of about `size` metres
    lies on the four `ground` picture points, behind the character by at least `behind` metres."""
    from scipy.optimize import least_squares
    middle = tuple(sum(p[i] for p in points[:4]) / 4 for i in range(3))
    first = match.solve(points, head, start[:2], start[2])
    foot = layout.footprint(first, ground)
    cx, cy = foot["middle"][0], foot["middle"][1]
    turn = math.atan2(foot["across"][1], foot["across"][0])
    if -math.sin(turn) * foot["away"][0] + math.cos(turn) * foot["away"][1] < 0:
        turn += math.pi

    def residuals(p):
        yaw, pitch, lens, x, y, angle, length, width = p
        out = []
        try:
            cam = match.solve(points, head, (yaw, pitch), lens)
        except (match.MatchError, ValueError, ZeroDivisionError):
            return [50.0] * 15
        corners = rectangle(x, y, angle, length, width)
        for corner, want in zip(corners, ground):
            got = seen_at(cam, corner)
            out += [50.0, 50.0] if got is None else [(got[0] - want[0]) / 0.012, (got[1] - want[1]) / 0.012]
        away, _ = layout.level(cam)
        reach = lambda q: takes.dot(takes.sub(q, cam["pos"]), away)
        hero = reach(middle)
        near = min(reach(corners[0]), reach(corners[1]))
        out += [(yaw - start[0]) / 30.0, (pitch - start[1]) / 9.0, (lens - start[2]) / 14.0,
                (length - size[0]) / 0.18, (width - size[1]) / 0.1, max(0.0, hero + behind - near) / 0.05,
                (cam["pos"][2] - 1.8) / 1.2]
        return out

    first_guess = [start[0], start[1], start[2], cx, cy, turn, size[0], size[1]]
    low = [start[0] - 70, -5.0, 18.0, -12, -12, turn - 1.2, size[0] * 0.7, size[1] * 0.7]
    high = [start[0] + 70, 45.0, 90.0, 12, 12, turn + 1.2, size[0] * 1.3, size[1] * 1.3]
    found = least_squares(residuals, first_guess, bounds=(low, high), x_scale=[10, 5, 5, 0.3, 0.3, 0.2, 0.1, 0.05],
                          diff_step=2e-3, max_nfev=400)          # match.solve rounds, so the steps must be real
    yaw, pitch, lens, x, y, angle, length, width = found.x
    cam = match.solve(points, head, (yaw, pitch), lens)
    corners = rectangle(x, y, angle, length, width)
    errors = [math.dist(seen_at(cam, c), w) for c, w in zip(corners, ground)]
    return {"view": [round(float(yaw), 2), round(float(pitch), 2)], "lens": round(float(lens), 2), "pos": cam["pos"],
            "look": cam["look"], "hero_distance_m": cam["distance_m"],
            "rectangle": {"middle": [round(float(x), 3), round(float(y), 3)], "turn_deg": round(math.degrees(angle), 2),
                          "length_m": round(float(length), 3), "width_m": round(float(width), 3)},
            "point_error": [round(e, 4) for e in errors], "worst_error": round(max(errors), 4)}


# ---- facing and direction --------------------------------------------------------------------------------

def forward_of(points) -> tuple:
    """Which way the face looks, from its four corners (left-low, left-high, right-low, right-high of the rest face)."""
    return takes.unit(takes.cross(takes.sub(points[2], points[0]), takes.sub(points[1], points[0])))


def facing_of(cam, points) -> dict:
    """turn_deg: 0 faces the camera, 180 away, positive toward the picture's right. looks: the way the face points on
    screen; toward or away when it points mostly along the view."""
    head = tuple(sum(p[i] for p in points[:4]) / 4 for i in range(3))
    forward = forward_of(points)
    flat = takes.unit((forward[0], forward[1], 0.0))
    to_camera = takes.unit((cam["pos"][0] - head[0], cam["pos"][1] - head[1], 0.0))
    angle = math.degrees(math.atan2(to_camera[0] * flat[1] - to_camera[1] * flat[0], takes.dot(to_camera, flat)))
    _, right, up = layout.frame_of(cam)
    sideways, upward = takes.dot(forward, right), takes.dot(forward, up)
    if max(abs(sideways), abs(upward)) < 0.42:
        looks = "toward" if abs(angle) < 90 else "away"
    elif abs(sideways) >= abs(upward):
        looks = "right" if sideways > 0 else "left"
    else:
        looks = "up" if upward > 0 else "down"
    side = "front" if abs(angle) < 50 else "back" if abs(angle) > 130 else "profile"
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, forward[2]))))
    return {"turn_deg": round(angle, 1), "looks": looks, "side": side, "pitch_deg": round(pitch, 1)}


def screen_move(first, last, least=0.025) -> str:
    """Which way a head moves on screen between two picture points."""
    dx, dy = last[0] - first[0], last[1] - first[1]
    if math.hypot(dx, dy) < least:
        return "still"
    if abs(dx) >= abs(dy):
        return "right" if dx > 0 else "left"
    return "down" if dy > 0 else "up"


def turn_between(a, b) -> float:
    return (b - a + 180.0) % 360.0 - 180.0


def facing_report(spec, report, target=None) -> dict:
    """Which way the face turns and how it moves on screen. With a reference's target, each of its shots is judged over
    its own seconds of our film (our camera may run on where the reference only changes light); without, per take shot."""
    path = takes.camera_path(spec)
    count = min(len(path), len(report["face_points"]))
    spans = []
    if target:
        for s in target["shots"]:
            first = int(round(s["start_s"] * spec["fps"]))
            if first < count:
                last = max(first, min(count, int(round(s["end_s"] * spec["fps"]))) - 1)
                spans.append((s["no"], first, last, s))
    else:
        spans = [(n, s["first"] - 1, min(s["last"], count) - 1, {}) for n, s in enumerate(takes.shots(spec), 1)]
    shots, faults = [], []
    for number, first, last, note in spans:
        middle = (first + last) // 2
        got = facing_of(path[middle], report["face_points"][middle])
        ends = []
        for frame in (first, last):
            box = match.head_box(path[frame], report["face_points"][frame])
            ends.append(None if box is None else match.centre_of(box))
        got["moves"] = screen_move(*ends) if all(ends) else "off screen"
        row = {"shot": number, **got}
        if "turn" in note and abs(turn_between(got["turn_deg"], note["turn"])) > 20:
            faults.append(f"shot {number}: turn the character {turn_between(got['turn_deg'], note['turn']):+.0f} degrees "
                          f"(faces {got['turn_deg']:.0f}, wanted {note['turn']})")
        for key in ("looks", "moves"):
            if key in note and note[key] != got[key]:
                faults.append(f"shot {number}: {key} {got[key]}, the reference {note[key]}")
        shots.append(row)
    return {"shots": shots, "faults": faults}


# ---- limbs from picture points ---------------------------------------------------------------------------

def parse_point(text) -> tuple:
    """"foot.L=0.43,0.95@floor" or "hand.R=0.57,0.48@0.75" -> (limb, side, (x, y), height)."""
    try:
        name, rest = text.split("=")
        limb, side = name.split(".")
        spot, height = rest.split("@")
        x, y = (float(v) for v in spot.split(","))
        level = 0.112 if height == "floor" else float(height)
    except ValueError:
        raise FitError(f"a point is limb.side=x,y@floor or @height in metres, not {text!r}") from None
    if limb not in ("hand", "foot") or side not in ("L", "R"):
        raise FitError(f"limbs are hand.L, hand.R, foot.L and foot.R, not {name!r}")
    return limb, side, (x, y), level


def limb_target(cam, point, height) -> tuple:
    return tuple(round(v, 4) for v in layout.on_floor(cam, point[0], point[1], height))


def limbs(spec, shot_number, points) -> dict:
    """The take with those hands and feet put where the picture shows them, through the shot."""
    listed = takes.shots(spec)
    if not 1 <= shot_number <= len(listed):
        raise FitError(f"the take has shots 1 to {len(listed)}")
    shot = listed[shot_number - 1]
    frame = (shot["first"] + shot["last"]) // 2
    cam = takes.camera_path(spec)[frame - 1]
    start, end = (shot["first"] - 1) / spec["fps"], shot["last"] / spec["fps"]
    out = json.loads(json.dumps(spec))
    out.pop("_sword", None)
    done = {}
    for limb, side, at, height in points:
        goal = limb_target(cam, at, height)
        key = "hands" if limb == "hand" else "feet"
        old = out[key].get(side, [])
        keep = [k for k in old if k["t"] < start - 1e-3 or k["t"] > end + 1e-3]
        extra = {"grab": 0} if limb == "hand" else {}
        out[key][side] = sorted(keep + [dict(extra, t=round(start, 4), at=list(goal)),
                                        dict(extra, t=round(end, 4), at=list(goal))], key=lambda k: k["t"])
        done[f"{limb}.{side}"] = list(goal)
    return {"take": out, "targets": done}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.fit")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("camera")
    c.add_argument("--report", required=True)
    c.add_argument("--time", type=float, required=True)
    c.add_argument("--head", required=True)
    c.add_argument("--ground", required=True)
    c.add_argument("--size", default="2.05,0.9")
    c.add_argument("--start", default="150,12,40")
    f = sub.add_parser("facing")
    f.add_argument("--take", required=True)
    f.add_argument("--report", required=True)
    f.add_argument("--target")
    limb = sub.add_parser("limbs")
    limb.add_argument("--take", required=True)
    limb.add_argument("--shot", type=int, required=True)
    limb.add_argument("--out")
    limb.add_argument("points", nargs="+")
    args = ap.parse_args(argv)
    try:
        read = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
        if args.command == "camera":
            report = read(args.report)
            frame = int(round(args.time * report["fps"]))
            ground = [[float(v) for v in pair.split(",")] for pair in args.ground.split()]
            if len(ground) != 4:
                raise FitError("--ground is four points: near left, near right, far right, far left")
            result = camera(report["face_points"][frame], match.box_of(args.head), ground,
                            tuple(float(v) for v in args.size.split(",")), tuple(float(v) for v in args.start.split(",")))
            print(json.dumps(result, indent=1))
            return 0 if result["worst_error"] < 0.04 else 1
        spec = takes.load(args.take)
        if args.command == "facing":
            result = facing_report(spec, read(args.report), match.load_target(args.target) if args.target else None)
            print(json.dumps(result, indent=1))
            return 1 if result["faults"] else 0
        result = limbs(spec, args.shot, [parse_point(p) for p in args.points])
        if args.out:
            out = saveguard.prepare_write(args.out)
            digits = out.stem.rsplit("_v", 1)
            if len(digits) == 2 and digits[1].isdigit():
                result["take"]["version"] = int(digits[1])
            out.write_text(json.dumps(result["take"], indent=1), encoding="utf-8")
        print(json.dumps(result["targets"], indent=1))
        return 0
    except (FitError, layout.LayoutError, match.MatchError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError,
            KeyError) as exc:
        print(f"fit: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
