"""Physics and reality check for a built take: would the hero fall over, do set pieces float, are the sizes right, does
anything move too fast or accelerate too hard, does a planted foot slide.

    python -m bfs.reality check --take <built take.json> [--floor z] [--accept text ...] [--out projects\\<...>.json]

Exit 0: no faults. Exit 1: faults. Exit 2: could not run. Prints JSON {"faults", "notes", "not_checked"}.
Blender measures the built scene (bfs\\blender\\reality_facts.py); the judging here is pure Python and is tested without
Blender (bfs\\tests\\test_reality.py). A fault names its frame or object; --accept text turns a matching fault into a
note (use it for a fault you have looked at and decided is a false alarm, and say why in the note).
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import blender_run, paths, saveguard, take as takes

SCRIPT = Path(__file__).resolve().parent / "blender" / "reality_facts.py"
G = 9.81
LIMITS = {
    "balance_margin_m": 0.12,       # the centre of mass may lie this far outside the support area
    "balance_skip_speed": 1.0,      # m/s: faster than this, balance is not judged on that frame
    "contact_m": 0.03,              # a point this close to the floor is in contact (or planted)
    "planted_m": 0.02,              # a foot this close to the floor in two frames is planted
    "slide_m": 0.03,                # a planted foot may not slide more than this between frames
    "speed_mps": 25.0,
    "accel_g": 15.0,
    "touch_m": 0.015,               # two set pieces touch within this gap
    "hero_height_m": (1.2, 2.4),
    "max_width_m": 60.0,
    "cut_margin_frames": 2,
    "standing_hips_m": 0.6,         # hips below this: the hero is seated or lying, the bed or floor holds it (not judged)
}
# class word in a set piece's name -> (test, low, high, unit text)
CLASSES = {
    "chair": ("height", 0.5, 1.4), "table": ("height", 0.4, 1.3), "door": ("height", 1.7, 3.0),
    "bed": ("length", 1.4, None), "cup": ("height", None, 0.3),
}
EFFECT_WORDS = ("beam", "digit", "sign", "shard", "drop", "splash", "spark")
EXEMPT_SIZE = ("floor", "wall", "sky", "skirting", "lowerwall", "sidewall")
MAX_LISTED = 8


def hull(points) -> list:
    """Convex hull (counter-clockwise) of 2D points, monotone chain. Fewer than 3 distinct points: those points."""
    pts = sorted(set((round(x, 9), round(y, 9)) for x, y in points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def inside(p, poly) -> bool:
    if len(poly) < 3:
        return False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) < 0:
            return False
    return True


def distance_to_hull(p, poly) -> float:
    """0 inside the support area; otherwise the distance to its nearest edge (or to its one point)."""
    if not poly:
        return math.inf
    if len(poly) == 1:
        return math.dist(p, poly[0])
    if len(poly) == 2:
        return _segment_distance(p, poly[0], poly[1])
    if inside(p, poly):
        return 0.0
    return min(_segment_distance(p, a, b) for a, b in zip(poly, poly[1:] + poly[:1]))


def _segment_distance(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / length2))
    return math.dist(p, (ax + t * dx, ay + t * dy))


def cut_frames(cuts, margin=LIMITS["cut_margin_frames"]) -> set:
    out = set()
    for c in cuts:
        out.update(range(c - margin, c + margin + 1))
    return out


def balance_faults(frames, cuts=(), margin=LIMITS["balance_margin_m"], skip_speed=LIMITS["balance_skip_speed"]) -> dict:
    """frames: [{frame, com [x,y,z], contacts [[x,y]...], speed (hero's m/s at that frame) or None}].
    A frame is judged when the hero touches the floor and is not moving faster than skip_speed; a cut frame is skipped."""
    faults, notes, judged = [], [], 0
    skip = cut_frames(cuts)
    for row in frames:
        f = row["frame"]
        if f in skip:
            notes.append(f"frame {f}: a camera cut, balance not judged")
            continue
        if row.get("hips_z") is not None and row["hips_z"] < LIMITS["standing_hips_m"]:
            notes.append(f"frame {f}: the hips are {row['hips_z']:.2f} m up (not standing: seated or lying), "
                         "balance not judged")
            continue
        if not row.get("contacts"):
            notes.append(f"frame {f}: no point of the hero touches the floor (in the air), balance not judged")
            continue
        if row.get("speed") is not None and row["speed"] > skip_speed:
            notes.append(f"frame {f}: the hero moves at {row['speed']:.1f} m/s, balance not judged")
            continue
        judged += 1
        d = distance_to_hull(tuple(row["com"][:2]), hull([tuple(c[:2]) for c in row["contacts"]]))
        if d > margin:
            faults.append(f"frame {f}: the character would fall over (centre of mass {d * 100:.0f} cm outside its feet)")
    return {"faults": faults, "notes": notes, "judged": judged}


def track_faults(track, fps, cuts=(), name="point", limit_speed=LIMITS["speed_mps"],
                 limit_acc=LIMITS["accel_g"] * G) -> dict:
    """track: [{frame, p [x,y,z] or None}] per frame. Speed and acceleration by finite differences; frames around a cut
    are left out, and a missing point (None) breaks the chain."""
    faults, notes, skip = [], [], cut_frames(cuts)
    rows = sorted(track, key=lambda r: r["frame"])
    pts = {r["frame"]: r["p"] for r in rows if r.get("p") is not None}
    frames = sorted(pts)
    worst_v = (0.0, None)
    for f0, f1 in zip(frames, frames[1:]):
        if f1 != f0 + 1 or f0 in skip or f1 in skip:
            continue
        v = math.dist(pts[f0], pts[f1]) * fps
        if v > worst_v[0]:
            worst_v = (v, f1)
        if v > limit_speed:
            faults.append(f"frame {f1}: the {name} moves at {v:.0f} m/s (limit {limit_speed:.0f} m/s)")
    for f0, f1, f2 in zip(frames, frames[1:], frames[2:]):
        if not (f1 == f0 + 1 and f2 == f1 + 1) or any(f in skip for f in (f0, f1, f2)):
            continue
        acc = [(pts[f2][i] - 2 * pts[f1][i] + pts[f0][i]) * fps * fps for i in range(3)]
        mag = math.sqrt(sum(c * c for c in acc))
        if mag > limit_acc:
            faults.append(f"frame {f1}: the {name} accelerates at {mag / G:.1f} g (limit {limit_acc / G:.0f} g)")
    if not frames:
        notes.append(f"{name}: not tracked")
    return {"faults": faults, "notes": notes, "worst_speed": round(worst_v[0], 2)}


def planted_faults(track, floor, fps, name, cuts=()) -> dict:
    """A foot is planted when it is within planted_m of the floor in two frames in a row; it may not slide more than
    slide_m between those frames."""
    faults, skip = [], cut_frames(cuts)
    pts = {r["frame"]: r["p"] for r in track if r.get("p") is not None}
    planted_frames = 0
    for f0 in sorted(pts):
        f1 = f0 + 1
        if f1 not in pts or f0 in skip or f1 in skip:
            continue
        if abs(pts[f0][2] - floor) > LIMITS["planted_m"] or abs(pts[f1][2] - floor) > LIMITS["planted_m"]:
            continue
        planted_frames += 1
        slide = math.dist(pts[f0][:2], pts[f1][:2])
        if slide > LIMITS["slide_m"]:
            faults.append(f"frame {f1}: the {name} is planted and slides {slide * 100:.1f} cm (limit "
                          f"{LIMITS['slide_m'] * 100:.0f} cm)")
    return {"faults": faults, "planted_frames": planted_frames}


def is_effect(name) -> bool:
    low = name.lower()
    return any(w in low for w in EFFECT_WORDS)


def floating_faults(pieces, touches, floor, wall_names=()) -> dict:
    """pieces: [{name, min_z, floor_gap}] for every set mesh; touches: [[a, b, gap]] for pairs within touch_m;
    a piece is grounded when it touches the floor or a wall. A group of pieces with no grounded member floats.
    Effects and mounted things (EFFECT_WORDS) are noted, not judged."""
    parent = {p["name"]: p["name"] for p in pieces}

    def root(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for a, b, _ in touches:
        if a in parent and b in parent:
            parent[root(a)] = root(b)
    grounded_roots = set()
    for p in pieces:
        if p["floor_gap"] <= LIMITS["touch_m"] or p["name"] in wall_names:
            grounded_roots.add(root(p["name"]))
    groups = {}
    for p in pieces:
        groups.setdefault(root(p["name"]), []).append(p)
    notes, floating = [], []
    for r, members in groups.items():
        if r in grounded_roots:
            continue
        for p in members:
            if is_effect(p["name"]):
                notes.append(f"{p['name']}: an effect or mounted piece, floating allowed")
                continue
            floating.append((p["name"], p.get("gap", p["floor_gap"])))
    faults = []
    if floating:
        listed = sorted(floating, key=lambda x: -x[1])
        text = ", ".join(f"{n} ({g * 100:.1f} cm)" for n, g in listed[:MAX_LISTED])
        more = f" and {len(listed) - MAX_LISTED} more" if len(listed) > MAX_LISTED else ""
        faults.append(f"{len(floating)} set pieces float (nothing under or beside them): {text}{more}")
    return {"faults": faults, "notes": notes}


def scale_faults(hero_height, objects) -> dict:
    """hero_height in metres; objects: [{name, height, length, width}] for set pieces grouped by class word."""
    faults, notes = [], []
    lo, hi = LIMITS["hero_height_m"]
    if hero_height is None:
        notes.append("hero height: not measured")
    elif not lo <= hero_height <= hi:
        faults.append(f"the hero is {hero_height:.2f} m tall (expected {lo}-{hi} m)")
    groups = {}
    for o in objects:
        low = o["name"].lower()
        if any(w in low for w in EXEMPT_SIZE):
            if o.get("width", 0) > LIMITS["max_width_m"] and not any(w in low for w in ("floor", "wall", "sky")):
                faults.append(f"{o['name']} is {o['width']:.0f} m wide (limit {LIMITS['max_width_m']:.0f} m)")
            continue
        if o.get("width", 0) > LIMITS["max_width_m"]:
            faults.append(f"{o['name']} is {o['width']:.0f} m wide (limit {LIMITS['max_width_m']:.0f} m)")
        for word in CLASSES:
            if word in low:
                groups.setdefault(word, []).append(o)
                break
    for word, members in sorted(groups.items()):
        test, low_v, high_v = CLASSES[word]
        if test == "height":
            value = max(m["height"] for m in members)
            name = max(members, key=lambda m: m["height"])["name"]
        else:
            value = max(m["length"] for m in members)
            name = max(members, key=lambda m: m["length"])["name"]
        if low_v is not None and value < low_v:
            faults.append(f"{word} {name}: {test} {value:.2f} m (expected at least {low_v} m)")
        if high_v is not None and value > high_v:
            faults.append(f"{word} {name}: {test} {value:.2f} m (expected {low_v}-{high_v} m)")
    return {"faults": faults, "notes": notes}


def judge(facts, floor=None, accept=()) -> dict:
    """Every fault in one place. facts: the Blender side's report (see reality_facts.py)."""
    floor = facts["floor_z"] if floor is None else floor
    fps = facts["fps"]
    cuts = facts.get("cuts", [])
    faults, notes, not_checked = [], [], []

    bal = balance_faults(facts["hero"]["frames"], cuts)
    faults += bal["faults"]
    notes += bal["notes"]
    notes.append(f"balance judged on {bal['judged']} frames")

    for key in ("hips", "head", "hand.L", "hand.R", "foot.L", "foot.R", "held"):
        track = facts["hero"]["tracks"].get(key) if key != "held" else facts.get("held", {}).get("track")
        if not track:
            continue
        res = track_faults(track, fps, cuts, name=key)
        faults += res["faults"]
        notes += res["notes"]
        notes.append(f"{key}: fastest {res['worst_speed']:.1f} m/s")

    for side in ("L", "R"):
        track = facts["hero"]["tracks"].get(f"foot.{side}")
        if track:
            res = planted_faults(track, floor, fps, f"{side} foot", cuts)
            faults += res["faults"]
            notes.append(f"{side} foot planted on {res['planted_frames']} frame pairs")

    flo = floating_faults(facts["set"]["pieces"], facts["set"]["touches"], floor,
                          wall_names=tuple(facts["set"].get("wall_names", [])))
    faults += flo["faults"]
    notes += flo["notes"]

    scl = scale_faults(facts["hero"].get("height_m"), facts["set"]["objects"])
    faults += scl["faults"]
    notes += scl["notes"]

    not_checked += [
        "cloth, hair and liquids: their motion is not measured",
        "balance of set figures (only the hero is judged)",
        "forces between characters (pushes, falls onto each other)",
        "the centre of mass is the area-weighted centre of the body mesh, not a per-segment mass model",
        "bones the rig lacks (a rig without a hand or foot bone is not judged there)",
    ]

    kept, accepted = [], []
    for text in faults:
        hit = next((a for a in accept if a and a.lower() in text.lower()), None)
        if hit is None:
            kept.append(text)
        else:
            accepted.append(f"accepted ({hit!r}): {text}")
    return {"faults": kept, "notes": notes + accepted, "not_checked": not_checked}


def run_facts(take_path, out_path=None, timeout=900) -> dict:
    spec = takes.load(take_path)
    scene = takes.names(spec)["scene"]
    if not scene.is_file():
        raise RuntimeError(f"build the take first: no scene at {scene}")
    report = Path(out_path) if out_path else _default_report(spec)
    saveguard.check_write_path(report)
    result = blender_run.run(SCRIPT, ["--scene", scene.resolve(), "--report", report.resolve(),
                                      "--cuts", ",".join(str(c) for c in takes.cuts(spec))], timeout=timeout)
    if not result.ok or not report.is_file():
        raise RuntimeError(f"Blender could not read the scene; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    facts = json.loads(report.read_text(encoding="utf-8"))
    facts["fps"] = spec["fps"]
    facts["cuts"] = takes.cuts(spec)
    facts["report"] = str(report)
    return facts


def _default_report(spec) -> Path:
    base = paths.repo_root() / "projects" / spec["code"] / "check"
    n = 1
    while (base / f"reality_v{int(spec['version']):03d}_{n:02d}_facts.json").exists():
        n += 1
    return base / f"reality_v{int(spec['version']):03d}_{n:02d}_facts.json"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.reality")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="check a built take for physical faults")
    c.add_argument("--take", required=True)
    c.add_argument("--floor", type=float)
    c.add_argument("--accept", nargs="*", default=[])
    c.add_argument("--out")
    args = ap.parse_args(argv)
    try:
        facts = run_facts(args.take, args.out)
        verdict = judge(facts, floor=args.floor, accept=args.accept)
        print(json.dumps(verdict, indent=2))
        return 1 if verdict["faults"] else 0
    except (RuntimeError, OSError, ValueError, KeyError, saveguard.SaveGuardError, takes.TakeError) as exc:
        print(json.dumps({"faults": [], "notes": [], "not_checked": [], "error": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
