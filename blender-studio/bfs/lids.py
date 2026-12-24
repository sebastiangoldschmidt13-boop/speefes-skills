"""Eyelids that cover exactly the eye that shows, in the face's own skin. Pure Python, tested.

A face whose eyes sit on flat fronts gets "mesh lids" (bfs\\blender\\lid_mesh.py): flat sheets just in front of every
layer an eye is painted on (a skin may paint part of an eye on its hat layer and part on the face behind it). On a
front layer the lid follows the exact shape of the eye painted there, so it never lies over hair. The upper lid comes down by its two corners, so it can slant for anger or sorrow; a thin dark line
rides on its lower edge and settles a little higher as the eye shuts; a lower lid rises for smiles; hair that lies over
part of an eye stays in front.

    python -m bfs.lids judge --report <lid_check report.json>

The checks are made on rendered pictures (bfs\\blender\\lid_check.py): boxes alone passed lids that were too big and
the wrong colour.
"""

import argparse
import json
import math
import sys
from pathlib import Path

SIDES = ("L", "R")
KEYS = ("in", "out", "low", "line")   # shape keys are <side>_<name>: L_in, L_out, L_low, L_line, R_in, ...
LOWER_REACH = 0.55                    # share of the eye's height a fully raised lower lid covers
LASH = (0.9, 1.0)                     # the dark line on the lid's edge: from and to, as shares of the lid's drop
LASH_SETTLE = 0.17                    # how far the line moves up (share of the eye's height) into the closed line
SETTLE_FROM = 0.75                    # it starts settling when both corners are this far down
LASH_INSET = 0.05                     # the line stops this share of the width short of both ends
MARGIN_M = 0.003                      # how far the lid reaches past the eye that shows, so no eye peeks past its
                                      # sides from an angle (over skin it is the same colour; over hair, hair covers it)
FRONT_MARGIN_M = 0.0004               # how far a front (hat) layer's lid reaches past its piece of eye: it follows the
                                      # eye's own shape, or it would hang over hair and over the face behind
HAIR_MARGIN_M = 0.0008                # the deepest layer's margin on a side or top where hair begins
DEPTHS = {"low": 1.45, "lid": 1.6, "line": 1.8}    # in front of the face, in GAPs: past the glint (1.3)
FLAT_M = 0.003                        # eyes are flat when what shows of them varies no more than this in depth
SAME = {"eye": 0.12, "skin": 0.10}    # colour differences (largest of r, g, b, 0..1) that count as the same
# open_pixels: pixels an open lid may change. outside_pixels: pixels a lid may change past the eye (plus size_m).
# eye_pixels: pixels still showing the eye when shut. tone: colour difference between shut lid and the skin below.
# visible: a pixel counts as changed above this colour difference.
LIMITS = {"open_pixels": 0, "outside_pixels": 0, "eye_pixels": 0, "tone": 0.03, "size_m": 0.0025,
          "short_m": 0.0015, "visible": 0.02, "peek_pixels": 8,
          # past the eye a change counts when it looks like skin (within "skin_like") or is bigger than "shade": a hair
          # piece that flattens a rounded hair edge is not the lid showing
          "skin_like": 0.15, "shade": 0.25}
# turned views of the head (yaw, pitch in degrees; a positive pitch looks up at it): eyes shut, no eye may show
ANGLES = (("left", 35.0, 0.0), ("right", -35.0, 0.0), ("below", 0.0, 25.0), ("above", 0.0, -25.0),
          ("low-left", 30.0, 20.0))
BONE_SIZE_M = 0.006                   # bone lids on a round face keep a small margin round the eye


class LidError(ValueError):
    pass


def limits_for(kind) -> dict:
    if kind not in ("mesh", "bone"):
        raise LidError(f"lids are mesh or bone, got {kind!r}")
    return dict(LIMITS, size_m=BONE_SIZE_M) if kind == "bone" else dict(LIMITS)


def clamp(value) -> float:
    return min(1.0, max(0.0, float(value)))


def corner_drops(blink, tilt_deg, width, height) -> tuple:
    """(inner, outer): how far down each upper corner of the lid is, 0 open to 1 shut. A positive tilt (anger) lowers
    the inner corner, a negative one (sorrow) the outer. The slant fades out as the lid shuts, so a shut eye is covered
    whole whatever the tilt."""
    if width <= 0 or height <= 0:
        raise LidError("the eye has no size")
    if blink != blink or tilt_deg != tilt_deg or not -60.0 <= tilt_deg <= 60.0:
        raise LidError(f"blink is 0 to 1 and tilt -60 to 60 degrees, got {blink!r} and {tilt_deg!r}")
    v = clamp(blink)
    slant = math.tan(math.radians(tilt_deg)) * width / height * (1.0 - v)
    return round(clamp(v + slant / 2.0), 5), round(clamp(v - slant / 2.0), 5)


def line_settle(inner, outer) -> float:
    """The value of a side's "line" key: 0 while the eye is open (the line rides on the lid's edge), 1 when shut."""
    k = clamp((min(inner, outer) - SETTLE_FROM) / (1.0 - SETTLE_FROM))
    return round(k * k * (3.0 - 2.0 * k), 5)


def key_values(blink, tilt_deg, lower, width, height) -> dict:
    """{"in", "out", "low", "line"}: the shape key values of one eye."""
    inner, outer = corner_drops(blink, tilt_deg, width, height)
    return {"in": inner, "out": outer, "low": clamp(lower), "line": line_settle(inner, outer)}


def colour_gap(a, b) -> float:
    return max(abs(x - y) for x, y in zip(a, b))


def classify(colour, eye_colours, skin, same=None) -> str:
    """What a painted spot of a face is: "eye", "skin", "other" (hair and the rest) or "none" (nothing there)."""
    same = same or SAME
    if colour is None:
        return "none"
    if any(colour_gap(colour, c) <= same["eye"] for c in eye_colours):
        return "eye"
    return "skin" if colour_gap(colour, skin) <= same["skin"] else "other"


def inside(point, box, grow=0.0) -> bool:
    """Is (x, z) in [x0, z0, x1, z1] grown by a share of its size on every side?"""
    gx, gz = (box[2] - box[0]) * grow, (box[3] - box[1]) * grow
    return box[0] - gx <= point[0] <= box[2] + gx and box[1] - gz <= point[1] <= box[3] + gz


def depth_groups(values, near=FLAT_M) -> list:
    """Depths sorted into layers: [[values of one layer]], front (smallest y) first. A new layer starts at a step
    bigger than `near`."""
    out = []
    for v in sorted(values):
        if out and v - out[-1][-1] <= near:
            out[-1].append(v)
        else:
            out.append([v])
    return out


def columns(rects, near=0.0015) -> list:
    """Boxes [x0, z0, x1, z1] of one eye's cells as columns [(x0, x1, low, high)]: neighbouring columns that reach the
    same heights (within `near`) are joined, so a lid built from them follows the eye's own shape."""
    cuts = sorted({round(v, 5) for r in rects for v in (r[0], r[2])})
    out = []
    for a, b in zip(cuts, cuts[1:]):
        here = [r for r in rects if r[0] <= (a + b) / 2.0 <= r[2]]
        if not here or b - a < 2e-5:
            continue
        low, high = min(r[1] for r in here), max(r[3] for r in here)
        last = out[-1] if out else None
        if last and abs(last[1] - a) < 1e-4 and abs(last[2] - low) <= near and abs(last[3] - high) <= near:
            out[-1] = (last[0], b, min(low, last[2]), max(high, last[3]))
        else:
            out.append((a, b, low, high))
    return out


def spare_spans(span, taken) -> list:
    """The parts of the interval span (a, b) that none of the intervals in `taken` cover."""
    parts = [tuple(span)] if span[1] - span[0] > 1e-4 else []
    for low, high in taken:
        parts = [piece for a, b in parts for piece in ((a, min(b, low)), (max(a, high), b))
                 if piece[1] - piece[0] > 1e-4]
    return parts


def visible_box(cells, eye_box, iris_box=None) -> list:
    """The box of the eye that shows: the "eye" cells in and just around the map's eye box, and the iris (drawn in front
    of everything). cells: [(x0, z0, x1, z1, kind)]."""
    found = [list(c[:4]) for c in cells
             if c[4] == "eye" and inside(((c[0] + c[2]) / 2.0, (c[1] + c[3]) / 2.0), eye_box, 0.1)]
    if iris_box:
        found.append(list(iris_box))
    if not found:
        raise LidError("nothing that looks like an eye shows where the face map says the eye is")
    return [min(b[0] for b in found), min(b[1] for b in found), max(b[2] for b in found), max(b[3] for b in found)]


def snap_iris(iris_box, eye_box, reach=0.004) -> list:
    """The iris stretched to the painted eye's top and bottom where those are only a few millimetres past it (the face
    map is a coarse scan: without this a sliver of the painted eye shows beyond the built iris)."""
    out = list(iris_box)
    if 0.0 < out[1] - eye_box[1] <= reach:
        out[1] = eye_box[1]
    if 0.0 < eye_box[3] - out[3] <= reach:
        out[3] = eye_box[3]
    return out


def grown(box, margin) -> list:
    return [box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin]


def clip(box, to) -> list:
    """The overlap of two boxes, or None."""
    out = [max(box[0], to[0]), max(box[1], to[1]), min(box[2], to[2]), min(box[3], to[3])]
    return out if out[2] - out[0] > 5e-5 and out[3] - out[1] > 5e-5 else None


def covered_share(area, left, right, top, steps=64) -> float:
    """The share of the box `area` under a lid whose upper edge is flat at `top` and whose lower edge runs straight from
    left (x, z) to right (x, z)."""
    width, height = area[2] - area[0], area[3] - area[1]
    if width <= 0 or height <= 0:
        raise LidError("the area has no size")
    if right[0] <= left[0]:
        raise LidError("the lid's edge runs from left to right")
    total = 0.0
    for i in range(steps):
        x = area[0] + width * (i + 0.5) / steps
        if not left[0] <= x <= right[0]:
            continue
        edge = left[1] + (right[1] - left[1]) * (x - left[0]) / (right[0] - left[0])
        total += max(0.0, min(area[3], top) - max(area[1], edge))
    return min(1.0, total / steps / height)


def judge(report, limits=None) -> dict:
    """The faults in a lid_check report:
    {"states": [{name, blink, tilt, lower, changed, outside, eye_left, covered, tone}], "size": {side: {over_m,
    short_m}}, "angles": [{name, open_changed, peek}]}. Anything not measured is a fault, so a check that found nothing
    cannot pass."""
    n = limits or limits_for(report.get("type", "mesh"))
    states, size = report.get("states"), report.get("size")
    if not states or not size or sorted(size) != list(SIDES):
        raise LidError("the report has no states or not both eyes")
    faults = []
    for side, got in sorted(size.items()):
        if got["over_m"] > n["size_m"]:
            faults.append(f"eye {side}: the lid reaches {got['over_m'] * 1000:.1f} mm past the eye")
        if got["short_m"] > n["short_m"]:
            faults.append(f"eye {side}: the lid stops {got['short_m'] * 1000:.1f} mm short of the eye")
    opened = shut = 0
    for state in states:
        name = state["name"]
        if state.get("outside") is None or state.get("changed") is None:
            faults.append(f"{name}: not measured")
            continue
        if state["outside"] > n["outside_pixels"]:
            faults.append(f"{name}: the lid paints {state['outside']} pixels outside the eye")
        if state["blink"] <= 0.001 and not state.get("lower") and not state.get("tilt"):
            opened += 1
            if state["changed"] > n["open_pixels"]:
                faults.append(f"{name}: open, the lid still shows in {state['changed']} pixels")
        if state["blink"] >= 0.999:
            shut += 1
            if state.get("eye_left") is None or state["eye_left"] > n["eye_pixels"]:
                faults.append(f"{name}: shut, {state.get('eye_left')} pixels of the eye still show")
            if state.get("tone") is None or state["tone"] > n["tone"]:
                faults.append(f"{name}: the shut lid's colour is {state.get('tone')} off the skin (limit {n['tone']})")
        elif state["blink"] > 0.2 and state["changed"] <= n["open_pixels"]:
            faults.append(f"{name}: the lid should show and does not")
    if not opened or not shut:
        faults.append("the check needs an open state and a shut state")
    angles = report.get("angles") or []
    if len(angles) < len(ANGLES):
        faults.append("the turned views were not all measured")
    for view in angles:
        if view["open_changed"] > n["open_pixels"]:
            faults.append(f"seen from {view['name']}: open, the lid still shows in {view['open_changed']} pixels")
        if view["peek"] > n["peek_pixels"]:
            faults.append(f"seen from {view['name']}: shut, {view['peek']} pixels of the eye peek past the lid")
    return {"states": len(states), "faults": faults, "ok": not faults}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.lids")
    sub = ap.add_subparsers(dest="command", required=True)
    j = sub.add_parser("judge")
    j.add_argument("--report", required=True)
    c = sub.add_parser("check", help="render every lid pose and judge the pictures")
    c.add_argument("--character", default="main:minecraft")
    c.add_argument("--map", default="main:minecraft")
    c.add_argument("--name", required=True, help="a new folder name under renders\\_checks")
    args = ap.parse_args(argv)
    try:
        if args.command == "check":
            from . import blender_run, cinematic, paths
            folder = paths.repo_root() / "renders" / "_checks" / args.name
            if folder.exists():
                raise LidError(f"{folder} exists: give a new --name")
            result = blender_run.run(paths.repo_root() / "bfs" / "blender" / "lid_check.py",
                                     ["--blend", args.character, "--map", args.map, "--out", str(folder)],
                                     timeout=900)
            if not result.ok or not (folder / "report.json").is_file():
                raise LidError(blender_run.log_tail(result.log_path))
            report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
            pictures = [(s["name"], folder / f"{s['name']}.png") for s in report["states"]]
            pictures += [(f"from {a['name']}, shut", folder / f"turned_{a['name']}_shut.png")
                         for a in report.get("angles", [])]
            sheet = cinematic.sheet([("no lids", folder / "bare.png")] + pictures, folder / "sheet.png",
                                    columns=4, size=(480, 300))
            print(json.dumps({"sheet": str(sheet), **report["verdict"]}, indent=2))
            return 0 if report["verdict"]["ok"] else 1
        verdict = judge(json.loads(Path(args.report).read_text(encoding="utf-8")))
        print(json.dumps(verdict, indent=2))
        return 0 if verdict["ok"] else 1
    except (LidError, OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
