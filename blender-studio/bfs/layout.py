"""Build a set from a picture: every piece stands where it appears in the reference, seen by our camera.

    python -m bfs.layout build --take <take.json> --shot 3 --layout <layout.json> --out <projects\\...set.blend>

A layout (bs.screen-layout.v1) names pieces by their box in the reference picture (x0, y0, x1, y1 as shares, y down)
and how far from the camera they stand (metres along the floor). A piece on the floor can instead give "ground": four
picture points of its feet (near left, near right, far right, far left), which fix its place, size and rotation exactly
("top": the picture row of its top surface above the near-left foot). "near_depth" slants a piece (a side wall), "turn"
rotates it in degrees about the upright axis. "avatar" pieces are library characters (bfs.avatar) lying on a bed. The maths here (pure Python, tested) turns that into
places in the room for the camera of one take shot; bfs\\blender\\build_screen_set.py makes our own simple pieces
there, with lamps and a floor. What is copied is where things sit and their colour and light, never the reference's
objects, text or symbols.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import blender_run, saveguard, take as takes

SCHEMA = "bs.screen-layout.v1"
KINDS = ("window", "curtain", "panel", "balloons", "bed", "sleeper", "monitor", "stand", "device", "chair", "letter",
         "door", "card", "avatar", "sidewall", "plate", "ivpole")
SCRIPT = Path(__file__).resolve().parent / "blender" / "build_screen_set.py"
SENSOR, ASPECT = 36.0, 16 / 9


class LayoutError(ValueError):
    pass


def frame_of(cam) -> tuple:
    """(forward, right, up) of a camera {pos, look}."""
    forward = takes.unit(takes.sub(cam["look"], cam["pos"]))
    right = takes.cross(forward, (0.0, 0.0, 1.0))
    right = takes.unit(right) if takes.length(right) > 1e-6 else (1.0, 0.0, 0.0)
    return forward, right, takes.cross(right, forward)


def level(cam) -> tuple:
    """(away, across): the camera's forward and right laid flat on the floor."""
    forward, right, _ = frame_of(cam)
    away = takes.unit((forward[0], forward[1], 0.0))
    return away, takes.unit((right[0], right[1], 0.0))


def ray(cam, x, y) -> tuple:
    """The direction through the picture point (x, y), y down."""
    forward, right, up = frame_of(cam)
    s = cam["lens"] / SENSOR
    along = takes.add(forward, takes.add(takes.mul(right, (x - 0.5) / s), takes.mul(up, (0.5 - y) / (s * ASPECT))))
    return takes.unit(along)


def at_depth(cam, x, y, depth) -> tuple:
    """Where that ray meets the upright plane `depth` metres from the camera along the floor."""
    away, _ = level(cam)
    direction = ray(cam, x, y)
    toward = takes.dot(direction, away)
    if toward <= 0.05:
        raise LayoutError(f"the picture point {x}, {y} does not look into the room")
    return takes.add(cam["pos"], takes.mul(direction, depth / toward))


def on_floor(cam, x, y, height=0.0) -> tuple:
    direction = ray(cam, x, y)
    if direction[2] >= -1e-4:
        raise LayoutError(f"the picture point {x}, {y} is above the horizon: it never meets the floor")
    return takes.add(cam["pos"], takes.mul(direction, (height - cam["pos"][2]) / direction[2]))


def place(cam, box, depth) -> dict:
    """An upright piece filling `box` at `depth`: its four corners, middle, width, height, floor-level axes."""
    x0, y0, x1, y1 = box
    corners = [at_depth(cam, x, y, depth) for x, y in ((x0, y1), (x1, y1), (x1, y0), (x0, y0))]
    middle = at_depth(cam, (x0 + x1) / 2, (y0 + y1) / 2, depth)
    away, across = level(cam)
    width = takes.dot(takes.sub(at_depth(cam, x1, (y0 + y1) / 2, depth), at_depth(cam, x0, (y0 + y1) / 2, depth)), across)
    top, bottom = at_depth(cam, (x0 + x1) / 2, y0, depth)[2], at_depth(cam, (x0 + x1) / 2, y1, depth)[2]
    return {"corners": corners, "middle": middle, "width": width, "height": top - bottom, "top": top, "bottom": bottom,
            "away": away, "across": across}


def height_at(cam, foot, y) -> float:
    """How high above the floor point `foot` the picture row y (y down) lies."""
    low, high = 0.0, 8.0
    for _ in range(50):
        middle = (low + high) / 2
        seen = takes.project(cam, (foot[0], foot[1], middle))
        if seen is None or 1 - seen[1] < y:
            high = middle
        else:
            low = middle
    return round((low + high) / 2, 4)


def footprint(cam, ground) -> dict:
    """The floor rectangle behind four picture points (near left, near right, far right, far left): middle, width, depth
    ("wide"), the directions across and away, and the turn against the picture's own across, in degrees."""
    nl, nr, fr, fl = (on_floor(cam, x, y) for x, y in ground)
    along = takes.add(takes.sub(nr, nl), takes.sub(fr, fl))
    across = takes.unit((along[0], along[1], 0.0))
    away = (-across[1], across[0], 0.0)
    if takes.dot(away, takes.sub(takes.add(fl, fr), takes.add(nl, nr))) < 0:
        away = takes.mul(away, -1.0)
    middle = tuple(sum(p[i] for p in (nl, nr, fr, fl)) / 4 for i in range(3))
    width = (abs(takes.dot(takes.sub(nr, nl), across)) + abs(takes.dot(takes.sub(fr, fl), across))) / 2
    wide = (abs(takes.dot(takes.sub(fl, nl), away)) + abs(takes.dot(takes.sub(fr, nr), away))) / 2
    _, level_across = level(cam)
    turn = math.degrees(math.atan2(level_across[0] * across[1] - level_across[1] * across[0],
                                   level_across[0] * across[0] + level_across[1] * across[1]))
    return {"middle": middle, "width": width, "wide": wide, "across": across, "away": away, "turn": round(turn, 2),
            "feet": [nl, nr, fr, fl]}


def turned(spot, degrees) -> dict:
    """The spot with its across and away axes rotated about the upright axis."""
    a = math.radians(degrees)
    spin = lambda v: (v[0] * math.cos(a) - v[1] * math.sin(a), v[0] * math.sin(a) + v[1] * math.cos(a), v[2])
    return dict(spot, across=spin(spot["across"]), away=spin(spot["away"]))


def moved(spot, offset) -> dict:
    """A piece's place slid by (x, y, z) metres in the world."""
    shift = lambda p: tuple(p[i] + offset[i] for i in range(len(p)))
    out = dict(spot, middle=shift(spot["middle"]))
    if "corners" in spot:
        out["corners"] = [shift(p) for p in spot["corners"]]
    for key in ("top", "bottom"):
        if isinstance(spot.get(key), (int, float)):
            out[key] = spot[key] + offset[2]
    return out


def spot_of(cam, piece) -> dict:
    """The piece's place, with its own "move" (world metres) applied."""
    spot = placed_spot(cam, piece)
    return moved(spot, piece["move"]) if piece.get("move") else spot


def placed_spot(cam, piece) -> dict:
    """Where a piece goes: from its floor points, else from its box and depth (slanted when it has near_depth)."""
    if "ground" in piece:
        got = footprint(cam, piece["ground"])
        top = height_at(cam, got["feet"][0], piece["top"]) if "top" in piece else piece.get("height", 1.0)
        got.update(top=top, bottom=0.0, height=top, middle=(got["middle"][0], got["middle"][1], top / 2), corners=got["feet"])
        return turned(got, piece["turn"]) if piece.get("turn") else got
    spot = place(cam, piece["box"], piece["depth"])
    if "near_depth" in piece:
        x0, y0, x1, y1 = piece["box"]
        spot["corners"] = [at_depth(cam, x0, y1, piece["depth"]), at_depth(cam, x1, y1, piece["near_depth"]),
                           at_depth(cam, x1, y0, piece["near_depth"]), at_depth(cam, x0, y0, piece["depth"])]
    return turned(spot, piece["turn"]) if piece.get("turn") else spot


def validate(layout) -> dict:
    if not isinstance(layout, dict) or layout.get("schema") != SCHEMA:
        raise LayoutError(f"layout: schema must be {SCHEMA}")
    for key in ("pieces", "lamps", "wall", "floor", "world"):
        if key not in layout:
            raise LayoutError(f"the layout has no {key!r}")
    seen = set()
    for piece in layout["pieces"]:
        if piece.get("id") in seen or not piece.get("id"):
            raise LayoutError(f"every piece needs its own id: {piece.get('id')!r}")
        seen.add(piece["id"])
        if piece.get("kind") not in KINDS:
            raise LayoutError(f"{piece['id']}: kind is one of {', '.join(KINDS)}")
        if piece["kind"] == "avatar" and not piece.get("avatar"):
            raise LayoutError(f"{piece['id']}: an avatar piece names its avatar")
        if "ground" in piece:
            if len(piece["ground"]) != 4 or any(len(p) != 2 for p in piece["ground"]):
                raise LayoutError(f"{piece['id']}: ground is four picture points: near left, near right, far right, far left")
            continue
        box = piece.get("box")
        if not box or len(box) != 4 or box[2] <= box[0] or box[3] <= box[1]:
            raise LayoutError(f"{piece['id']}: box is x0, y0, x1, y1 with y down")
        if not 0.3 <= piece.get("depth", 0) <= 60:
            raise LayoutError(f"{piece['id']}: depth is 0.3 to 60 m")
    for lamp in layout["lamps"]:
        if not str(lamp.get("id", "")).startswith("SET_") or "power" not in lamp or "colour" not in lamp:
            raise LayoutError(f"a lamp needs an id starting SET_, a colour and a power: {lamp.get('id')!r}")
    return layout


def camera_of(spec, shot) -> dict:
    listed = takes.shots(spec)
    if not 1 <= shot <= len(listed):
        raise LayoutError(f"the take has shots 1 to {len(listed)}")
    frame = (listed[shot - 1]["first"] + listed[shot - 1]["last"]) // 2
    view = takes.camera_path(spec)[frame - 1]
    return {"pos": [round(v, 5) for v in view["pos"]], "look": [round(v, 5) for v in view["look"]],
            "lens": round(view["lens"], 3)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.layout")
    sub = ap.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    for flag in ("--take", "--layout", "--out"):
        b.add_argument(flag, required=True)
    b.add_argument("--shot", type=int, default=1)
    args = ap.parse_args(argv)
    try:
        spec = takes.load(args.take)
        layout = validate(json.loads(Path(args.layout).read_text(encoding="utf-8")))
        saveguard.check_write_path(args.out)
        cam = camera_of(spec, args.shot)
        result = blender_run.run(SCRIPT, ["--layout", Path(args.layout).resolve(), "--camera", json.dumps(cam),
                                          "--out", Path(args.out).resolve()], timeout=600)
        lines = [l for l in blender_run.log_tail(result.log_path, 60).splitlines() if l.startswith("BFS_LAYOUT_OK")]
        if not result.ok or not lines:
            raise LayoutError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
        print(lines[-1].split(" ", 1)[1])
        return 0
    except (LayoutError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, blender_run.BlenderNotFound) as exc:
        print(f"layout: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
