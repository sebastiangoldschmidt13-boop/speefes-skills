"""Hits: bounce, knockback, recoil, dents, bending and breaking on impact, from mass, speed and real material values.

    python -m bfs.impact collide --a steel:2:6 --b wood:10:0            two things meet (material:kg:m/s along the line)
    python -m bfs.impact strike --striker steel:1.5:14 --target aluminium --bar 1.2 0.04 0.01 [--radius 0.01]
    python -m bfs.impact recoil --projectile 0.008 --speed 360 --weapon 1.1 --holder 75 [--hands 2]
    python -m bfs.impact curves --kind recoil|shake|flinch --size 0.04 --fps 30 --seconds 0.8 [--out projects\\<...>.json]
    python -m bfs.impact animate --blend <b> --object <name> --material steel --striker steel:1.5:14 --frame 24
           [--at 0.6] [--axis z] [--toward x] [--seconds 1.5] --out projects\\<...>.blend

Momentum is conserved and bounce follows the materials; how far something bends comes from the plastic moment of its
cross-section, how deep it dents from its hardness. These are first estimates for animation, with house values for
strength and bounce: no stress waves, no shape details, no rate effects.
"""

import argparse
import json
import math
import random
import sys
from pathlib import Path

from . import bend, matter, saveguard

# tensile (bending) strength in MPa of materials that break instead of yielding: from memory, rough
STRENGTH = {"glass": 50.0, "stone": 10.0, "concrete": 4.0, "ice": 1.5, "diamond": 2800.0, "wood": 90.0, "pine": 60.0,
            "balsa": 20.0, "bone": 130.0}
FLOOR_FRICTION = 0.7


class ImpactError(ValueError):
    pass


def hardness_pa(solid) -> float:
    """A dent's resisting pressure from Mohs hardness (a fitted rough scale: aluminium 0.3 GPa, steel 1.8 GPa,
    glass 7.5 GPa)."""
    return 40e6 * 3.2 ** (matter.value(solid, "mohs", "solids") - 1.0)


def yield_pa(solid) -> float:
    """Where bending stays: a third of the indentation pressure (Tabor) for ductile things, the breaking strength for
    brittle and fibrous ones."""
    if matter.how_breaks(solid) == "ductile":
        return hardness_pa(solid) / 3.0
    return STRENGTH[matter.ALIAS.get(solid, solid)] * 1e6


def restitution(a, b) -> float:
    return math.sqrt(matter.value(a, "bounce", "solids") * matter.value(b, "bounce", "solids"))


def collide(ma, va, mb, vb, e) -> dict:
    """Head-on along one line. mb None: b cannot move (a wall, the ground)."""
    if ma <= 0 or (mb is not None and mb <= 0) or not 0 <= e <= 1:
        raise ImpactError("masses are above 0 and bounce is 0 to 1")
    if mb is None:
        after_a, after_b = -e * va, 0.0
        lost = 0.5 * ma * va * va * (1 - e * e)
    else:
        total = ma + mb
        after_a = (ma * va + mb * vb - mb * e * (va - vb)) / total
        after_b = (ma * va + mb * vb + ma * e * (va - vb)) / total
        lost = 0.5 * (ma * mb / total) * (1 - e * e) * (va - vb) ** 2
    impulse = ma * abs(after_a - va)
    return {"after_a": round(after_a, 4), "after_b": round(after_b, 4), "impulse": round(impulse, 4),
            "energy_lost": round(lost, 4), "bounce": round(e, 3)}


def knockback(speed, friction=FLOOR_FRICTION) -> float:
    """How far something slides after getting a speed (m)."""
    return speed * speed / (2 * friction * matter.GRAVITY)


def dent_depth(energy, radius, solid) -> float:
    """How deep a round point of `radius` presses in when `energy` goes into the dent (ductile surfaces)."""
    if energy < 0 or radius <= 0:
        raise ImpactError("energy is 0 or more, the radius above 0")
    return math.sqrt(energy / (math.pi * radius * hardness_pa(solid)))


def bar_response(energy, solid, length, width, thick) -> dict:
    """A bar of length x width x thickness (m), held at its ends or one end, taking `energy` J across its thickness."""
    if min(energy + 1, length, width, thick) <= 0:
        raise ImpactError("a bar has a length, width and thickness above 0")
    strength = yield_pa(solid)
    stiff = matter.value(solid, "young_gpa", "solids") * 1e9
    inertia = width * thick ** 3 / 12
    moment_yield = strength * width * thick ** 2 / 6
    elastic = moment_yield ** 2 * length / (2 * stiff * inertia)      # energy it can take and give back
    kind = matter.how_breaks(solid)
    elastic_angle = math.degrees(moment_yield * length / (2 * stiff * inertia))
    if energy <= elastic:
        share = math.sqrt(energy / elastic) if elastic else 0.0
        return {"result": "springs back", "pushed_deg": round(elastic_angle * share, 3), "kept_deg": 0.0,
                "elastic_j": round(elastic, 3)}
    plastic_moment = strength * width * thick ** 2 / 4
    extra = math.degrees((energy - elastic) / plastic_moment)
    pushed = elastic_angle + extra
    if kind == "brittle":
        return {"result": "shatters", "pushed_deg": round(min(pushed, 180), 3), "kept_deg": 0.0, "elastic_j": round(elastic, 3)}
    if kind == "fibrous" and pushed > elastic_angle * 1.6:
        return {"result": "splinters", "pushed_deg": round(min(pushed, 180), 3), "kept_deg": 0.0, "elastic_j": round(elastic, 3)}
    tear = matter.value(solid, "elongation_pct", "solids") / 100.0
    limit = math.degrees(2 * tear * length * 0.2 / thick)             # the hinge stretches about a fifth of the length
    if pushed > limit:
        return {"result": "tears", "pushed_deg": round(min(pushed, 180), 3), "kept_deg": round(min(limit, 180), 3),
                "elastic_j": round(elastic, 3)}
    return {"result": "stays bent", "pushed_deg": round(pushed, 3), "kept_deg": round(extra, 3), "elastic_j": round(elastic, 3)}


def strike(striker, mass, speed, target, length, width, thick, radius=0.01, target_mass=None) -> dict:
    """A striker hits the middle of a bar that cannot get out of the way (or has target_mass)."""
    e = restitution(striker, target)
    hit = collide(mass, speed, target_mass, 0.0, e)
    energy = hit["energy_lost"]
    harder = matter.scratches(striker, target)
    share_dent = 0.35 if matter.how_breaks(target) == "ductile" else 0.0
    bar = bar_response(energy * (1 - share_dent), target, length, width, thick)
    dent = dent_depth(energy * share_dent, radius, target) if share_dent else 0.0
    return {**hit, **bar, "dent_m": round(min(dent, thick * 0.8), 5), "marks": harder,
            "target_mass": round(matter.mass(target, length * width * thick), 4)}


def recoil(projectile, speed, weapon, holder=75.0, hands=2) -> dict:
    """What a shot or a throw gives back: the speed of the weapon, and how far it and the body move."""
    if min(projectile, speed, weapon, holder) <= 0 or hands not in (1, 2):
        raise ImpactError("masses and speed are above 0, hands is 1 or 2")
    momentum = projectile * speed
    arm = 2.2 if hands == 1 else 4.5                    # kg of arm(s) that go back with the weapon (house)
    back = momentum / (weapon + arm)
    stop = 0.07 if hands == 1 else 0.05                 # seconds the arm takes to stop it (house)
    travel = back * stop / 2
    climb = min(45.0, back * (14.0 if hands == 1 else 6.0))
    return {"momentum": round(momentum, 3), "weapon_speed": round(back, 3), "back_m": round(travel, 4),
            "climb_deg": round(climb, 2), "body_speed": round(momentum / holder, 4),
            "energy_j": round(0.5 * (weapon + arm) * back * back, 3)}


def curve(kind, size, fps, seconds, seed=3) -> list:
    """Values per frame after a hit at frame 0, from `size` (m or degrees):
    recoil: back fast, return slower; shake: a dying random-phase wobble [x, y, roll]; flinch: out, past rest, settle."""
    if size < 0 or fps <= 0 or seconds <= 0:
        raise ImpactError("size is 0 or more, fps and seconds above 0")
    frames = int(round(seconds * fps)) + 1
    rng = random.Random(seed)
    out = []
    phase = [rng.uniform(0, 6.28) for _ in range(3)]
    for f in range(frames):
        t = f / fps
        if kind == "recoil":
            peak = 0.05
            out.append(round(size * (t / peak) * math.exp(1 - t / peak), 6))
        elif kind == "shake":
            fade = math.exp(-t * 7.0)
            out.append([round(size * fade * math.sin(2 * math.pi * hz * t + ph) * (0 if f == 0 else 1), 6)
                        for hz, ph in zip((13.0, 17.0, 9.0), phase)])
        elif kind == "flinch":
            out.append(round(size * math.exp(-t * 5.5) * math.sin(2 * math.pi * 2.2 * t) / 0.55, 6))
        else:
            raise ImpactError("kind is recoil, shake or flinch")
    return out


def reaction(energy_j, fps=30) -> dict:
    """How a hit of this energy reads on screen: held frames and camera shake (house values for animation)."""
    if energy_j < 0:
        raise ImpactError("energy is 0 or more")
    strength = min(1.0, math.sqrt(energy_j / 400.0))
    return {"hold_frames": int(round(4 * strength * fps / 30)), "shake_m": round(0.06 * strength, 4),
            "shake_s": round(0.15 + 0.45 * strength, 3), "strength": round(strength, 3)}


def thing(text) -> tuple:
    parts = text.split(":")
    if len(parts) != 3:
        raise ImpactError(f"material:kg:speed, not {text!r}")
    return parts[0], float(parts[1]), float(parts[2])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.impact")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("collide")
    c.add_argument("--a", required=True)
    c.add_argument("--b", required=True)
    s = sub.add_parser("strike")
    s.add_argument("--striker", required=True)
    s.add_argument("--target", required=True)
    s.add_argument("--bar", nargs=3, type=float, required=True)
    s.add_argument("--radius", type=float, default=0.01)
    r = sub.add_parser("recoil")
    for flag, need in (("--projectile", True), ("--speed", True), ("--weapon", True), ("--holder", False)):
        r.add_argument(flag, type=float, required=need, default=None if need else 75.0)
    r.add_argument("--hands", type=int, default=2)
    k = sub.add_parser("curves")
    k.add_argument("--kind", required=True)
    k.add_argument("--size", type=float, required=True)
    k.add_argument("--fps", type=float, default=30)
    k.add_argument("--seconds", type=float, default=0.8)
    k.add_argument("--out")
    a = sub.add_parser("animate")
    for flag in ("--blend", "--object", "--material", "--striker", "--out"):
        a.add_argument(flag, required=True)
    a.add_argument("--frame", type=int, required=True)
    a.add_argument("--at", type=float, default=0.5)
    a.add_argument("--axis", default="z", choices=("x", "y", "z"))
    a.add_argument("--toward", default="x", choices=("x", "y", "z"))
    a.add_argument("--seconds", type=float, default=1.5)
    a.add_argument("--floor", type=float, default=0.0)
    args = ap.parse_args(argv)
    try:
        if args.command == "collide":
            (ma_name, ma, va), (mb_name, mb, vb) = thing(args.a), thing(args.b)
            print(json.dumps(collide(ma, va, mb, vb, restitution(ma_name, mb_name))))
        elif args.command == "strike":
            name, mass, speed = thing(args.striker)
            print(json.dumps(strike(name, mass, speed, args.target, *args.bar, radius=args.radius)))
        elif args.command == "recoil":
            got = recoil(args.projectile, args.speed, args.weapon, args.holder, args.hands)
            print(json.dumps({**got, "on_screen": reaction(got["energy_j"])}))
        elif args.command == "curves":
            got = {"kind": args.kind, "fps": args.fps, "values": curve(args.kind, args.size, args.fps, args.seconds)}
            if args.out:
                saveguard.prepare_write(args.out).write_text(json.dumps(got), encoding="utf-8")
            print(json.dumps(got))
        else:
            from . import blender_run
            if args.axis == args.toward:
                raise ImpactError("--toward is another axis than --axis")
            if not 0.0 < args.at < 1.0:
                raise ImpactError("--at is a share of the length, between 0 and 1")
            name, mass, speed = thing(args.striker)
            matter.row(args.material, "solids")
            if args.material not in bend.MATERIALS:
                raise ImpactError(f"bending shapes exist for {', '.join(bend.MATERIALS)}")
            out = saveguard.check_write_path(args.out)
            if Path(out).exists():
                raise ImpactError(f"{out} exists")
            script = Path(__file__).resolve().parent / "blender" / "impact_mesh.py"
            extra = ["--blend", Path(args.blend).resolve(), "--object", args.object, "--material", args.material,
                     "--striker", args.striker, "--frame", args.frame, "--at", args.at, "--axis", args.axis,
                     "--toward", args.toward, "--seconds", args.seconds, "--floor", args.floor, "--out", out]
            result = blender_run.run(script, extra, timeout=1200)
            if not result.ok or not Path(out).is_file():
                raise ImpactError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
            line = [x for x in blender_run.log_tail(result.log_path, 60).splitlines() if x.startswith("BFS_IMPACT_OK")]
            print(line[-1].split(" ", 1)[1] if line else out)
        return 0
    except (ImpactError, matter.MatterError, bend.BendError, saveguard.SaveGuardError, OSError, ValueError, KeyError) as exc:
        print(f"impact: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
