"""Bending, denting, twisting and breaking hard things the way their material would.

    python -m bfs.bend materials                                   how each material answers a load
    python -m bfs.bend apply --blend <b> --object <name> --material steel --angle 50 [--at 0.5] [--axis z]
           [--toward x] [--twist deg] [--dent x,y,z,radius,depth] --out projects\\<...>.blend
    python -m bfs.bend preview --angle 45 --out renders\\_checks\\<new>.png     the same load on every material

A rod pushed to an angle springs back a little (elastic), keeps the rest (plastic), creases over a short or long zone,
and past its limit breaks: metal tears, wood splinters, glass and stone shatter. "settle(t)" gives the ringing as it is
let go. These are art values with the right order between materials, not an engineering calculation: no stress, no
fatigue, no temperature.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import blender_run, paths, saveguard

# yield: degrees it takes back fully; limit: degrees before it breaks; zone: crease length as a share of the piece;
# spring: degrees given back after bending past yield; ring: swings a second; damping: share lost a second
MATERIALS = {
    "steel": {"yield": 6.0, "limit": 95.0, "zone": 0.28, "spring": 6.0, "ring": 11.0, "damping": 5.0, "breaks": "tears"},
    "iron": {"yield": 3.0, "limit": 55.0, "zone": 0.2, "spring": 3.0, "ring": 9.0, "damping": 7.0, "breaks": "tears"},
    "aluminium": {"yield": 3.0, "limit": 70.0, "zone": 0.16, "spring": 3.0, "ring": 7.0, "damping": 8.0, "breaks": "tears"},
    "copper": {"yield": 1.5, "limit": 120.0, "zone": 0.2, "spring": 1.5, "ring": 5.0, "damping": 11.0, "breaks": "tears"},
    "gold": {"yield": 0.5, "limit": 140.0, "zone": 0.24, "spring": 0.4, "ring": 3.0, "damping": 16.0, "breaks": "tears"},
    "plastic": {"yield": 18.0, "limit": 80.0, "zone": 0.45, "spring": 12.0, "ring": 6.0, "damping": 4.0, "breaks": "snaps"},
    "wood": {"yield": 8.0, "limit": 22.0, "zone": 0.55, "spring": 4.0, "ring": 8.0, "damping": 9.0, "breaks": "splinters"},
    "glass": {"yield": 2.0, "limit": 3.0, "zone": 0.9, "spring": 2.0, "ring": 16.0, "damping": 3.0, "breaks": "shatters"},
    "stone": {"yield": 0.4, "limit": 0.8, "zone": 0.9, "spring": 0.4, "ring": 12.0, "damping": 12.0, "breaks": "shatters"},
}


class BendError(ValueError):
    pass


def material(name) -> dict:
    if name not in MATERIALS:
        raise BendError(f"no material {name!r}; have {', '.join(MATERIALS)}")
    return MATERIALS[name]


def answer(name, pushed) -> dict:
    """What a piece of `name` does when pushed to `pushed` degrees and let go."""
    m = material(name)
    angle = abs(float(pushed))
    sign = 1.0 if pushed >= 0 else -1.0
    if angle > m["limit"]:
        return {"result": m["breaks"], "kept": sign * m["limit"], "zone": m["zone"], "broken": True}
    if angle <= m["yield"]:
        return {"result": "springs back", "kept": 0.0, "zone": m["zone"], "broken": False}
    back = min(m["spring"], angle - m["yield"] * 0.5)
    return {"result": "stays bent", "kept": sign * round(angle - back, 3), "zone": m["zone"], "broken": False}


def settle(name, pushed, t) -> float:
    """The angle `t` seconds after letting go: swinging around what it keeps, dying out."""
    m = material(name)
    got = answer(name, pushed)
    if got["broken"]:
        return got["kept"]
    return got["kept"] + (pushed - got["kept"]) * math.exp(-m["damping"] * t) * math.cos(2 * math.pi * m["ring"] * t)


def bend_point(t, off, length, at, angle_deg, zone):
    """A point of a piece bent in the plane (along, aside): `t` along its length, `off` aside from the middle line.
    The piece bends by angle_deg over a crease `zone` (share of length) centred at share `at`. Returns (along, aside)."""
    wide = max(1e-6, zone * length)
    start = at * length - wide / 2
    theta = math.radians(angle_deg)
    if abs(theta) < 1e-6 or t <= start:
        return t, off
    radius = wide / theta
    s = min(t - start, wide)
    phi = s / radius
    along = start + radius * math.sin(phi)
    aside = radius * (1.0 - math.cos(phi))
    along -= off * math.sin(phi)
    aside += off * math.cos(phi)
    rest = t - start - wide
    if rest > 0:
        along += rest * math.cos(theta)
        aside += rest * math.sin(theta)
    return along, aside


def dent_push(distance, radius, depth) -> float:
    """How far a surface point `distance` from a blow's centre is pressed in (a raised lip just outside)."""
    if radius <= 0 or depth <= 0:
        raise BendError("a dent needs a radius and a depth above 0")
    k = distance / radius
    if k < 1.0:
        return depth * (1.0 - k * k) ** 2
    if k < 1.35:
        return -0.12 * depth * math.sin(math.pi * (k - 1.0) / 0.35)
    return 0.0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.bend")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("materials")
    a = sub.add_parser("apply")
    a.add_argument("--blend", required=True)
    a.add_argument("--object", required=True)
    a.add_argument("--material", required=True)
    a.add_argument("--angle", type=float, default=0.0)
    a.add_argument("--at", type=float, default=0.5)
    a.add_argument("--axis", default="z", choices=("x", "y", "z"))
    a.add_argument("--toward", default="x", choices=("x", "y", "z"))
    a.add_argument("--twist", type=float, default=0.0)
    a.add_argument("--dent", help="x,y,z,radius,depth in the object's own metres")
    a.add_argument("--out", required=True)
    p = sub.add_parser("preview")
    p.add_argument("--angle", type=float, default=45.0)
    p.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "materials":
            for name, m in MATERIALS.items():
                print(f"{name:<10} back up to {m['yield']:>5} deg, {m['breaks']} past {m['limit']:>5} deg, crease {m['zone']:.0%} of its length")
            return 0
        script = Path(__file__).resolve().parent / "blender" / "bend_mesh.py"
        if args.command == "preview":
            out = Path(args.out).resolve()
            if (paths.repo_root() / "renders").resolve() not in out.parents or out.exists():
                raise BendError("--out is a new picture under renders\\")
            result = blender_run.run(script, ["--mode", "preview", "--angle", args.angle, "--out", out], timeout=900)
        else:
            if args.axis == args.toward:
                raise BendError("--toward is another axis than --axis")
            if not 0.0 <= args.at <= 1.0:
                raise BendError("--at is a share of the length, 0 to 1")
            material(args.material)
            out = saveguard.check_write_path(args.out)
            if Path(out).exists():
                raise BendError(f"{out} exists")
            extra = ["--dent", args.dent] if args.dent else []
            result = blender_run.run(script, ["--mode", "apply", "--blend", Path(args.blend).resolve(), "--object", args.object,
                                              "--material", args.material, "--angle", args.angle, "--at", args.at,
                                              "--axis", args.axis, "--toward", args.toward, "--twist", args.twist,
                                              "--out", out, *extra], timeout=900)
        if not result.ok or not Path(out).is_file():
            raise BendError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
        line = [l for l in blender_run.log_tail(result.log_path, 60).splitlines() if l.startswith("BFS_BEND_OK")]
        print(line[-1].split(" ", 1)[1] if line else json.dumps({"out": str(out)}))
        return 0
    except (BendError, saveguard.SaveGuardError, OSError, ValueError, blender_run.BlenderNotFound) as exc:
        print(f"bend: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
