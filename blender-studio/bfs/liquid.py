"""Liquids and blood as real shapes, without a fluid simulation: drops flying on ballistic paths, splats with a little
thickness, spreading pools, in a stylised look.

    python -m bfs.liquid list                                             the liquids and what each can do
    python -m bfs.liquid preview --liquid blood --out renders\\_checks\\<new>.png     a test picture of all three

In a take, "vfx" entries (bfs.take_fx) of these kinds draw it:
    splash  {"kind": "splash", "from_s", "for_s", "at", "liquid", "direction": [x,y,z], "speed", "spread", "count",
             "size"}   drops thrown from "at"; they stretch along their flight and lie flat where they meet the floor
    splat   {"kind": "splat", "from_s", "for_s", "at", "liquid", "radius", "normal": [x,y,z]}   a mark that hits and stays
            ("grow": false for a mark that is already there on its first frame)
    pool    {"kind": "pool", "from_s", "for_s", "at", "liquid", "radius"}   a pool that spreads, then stays
    drip    {"kind": "drip", "from_s", "for_s", "at", "liquid", "every", "hang", "size", "floor"}   drops swell,
             let go and fall one after another, leaving marks
    pour    {"kind": "pour", "from_s", "for_s", "at", "liquid", "direction", "speed", "thick", "floor", "radius"}
             a stream from "at" with splashes and a growing pool where it lands
    rain    {"kind": "rain", "from_s", "for_s", "at", "liquid", "radius", "height", "rate", "size", "floor"}
    trickle {"kind": "trickle", "from_s", "for_s", "at", "liquid", "length", "normal", "thick"}   a run down a wall
    bend    {"kind": "bend", "from_s", "for_s", "at", "liquid", "points": [[x,y,z], ...], "speed", "thick"}
             a stream that flows from "at" along a bent path, thinning as it goes, flinging drops off sharp turns
In a set-builder script the same shapes stand still: bfs\\blender\\liquid_mesh.py (splat, pool, frozen).

In a set-builder script also: liquid_mesh.glass(name, at, radius, [("water", 0.3), ("oil", 0.1)]) fills a round
glass with layers in their real order. Densities and viscosities live in data/matter/matter.json (bfs.matter).

Shapes are pure Python (this file, tested). Nothing here is a physical fluid: no merging, no surface tension, no
wetting of moving surfaces, no mixing.
"""

import argparse
import math
import random
import sys
from pathlib import Path

GRAVITY = 9.81
# colour is linear RGB; speed and size are the defaults of a splash
LIQUIDS = {
    "blood": {"colour": [0.30, 0.0025, 0.004], "rough": 0.1, "clear": 0.0, "speed": 3.0, "size": 0.024, "drag": 0.985},
    "water": {"colour": [0.55, 0.75, 0.85], "rough": 0.03, "clear": 0.92, "speed": 3.4, "size": 0.026, "drag": 0.988},
    "paint": {"colour": [0.02, 0.18, 0.55], "rough": 0.22, "clear": 0.0, "speed": 2.6, "size": 0.032, "drag": 0.975},
    "slime": {"colour": [0.12, 0.45, 0.02], "rough": 0.08, "clear": 0.35, "speed": 1.9, "size": 0.04, "drag": 0.95},
    "milk": {"colour": [0.80, 0.78, 0.72], "rough": 0.12, "clear": 0.0, "speed": 3.2, "size": 0.026, "drag": 0.986},
    "oil": {"colour": [0.55, 0.38, 0.03], "rough": 0.04, "clear": 0.8, "speed": 2.75, "size": 0.025, "drag": 0.98},
    "honey": {"colour": [0.50, 0.20, 0.005], "rough": 0.05, "clear": 0.55, "speed": 2.05, "size": 0.034, "drag": 0.96},
    "mercury": {"colour": [0.62, 0.64, 0.66], "rough": 0.03, "clear": 0.0, "speed": 3.3, "size": 0.019, "drag": 0.987,
                "metal": 1.0},
    "lava": {"colour": [0.9, 0.12, 0.004], "rough": 0.7, "clear": 0.0, "speed": 1.3, "size": 0.05, "drag": 0.93,
             "glow": 3.0},
}


class LiquidError(ValueError):
    pass


def liquid(name) -> dict:
    if name not in LIQUIDS:
        raise LiquidError(f"no liquid {name!r}; have {', '.join(LIQUIDS)}")
    return LIQUIDS[name]


def layered(parts, radius) -> list:
    """Liquids poured into one round glass (inner radius in m): [{"liquids", "from", "to", "colour", "clear",
    "density"}] from the bottom up. Mixing and order come from bfs.matter; a mixed layer's colour is blended by
    amount."""
    from . import matter
    if radius <= 0:
        raise LiquidError("a glass has a radius above 0")
    names = {n: matter.ALIAS.get(n, n) for n, _ in parts}
    back = {v: k for k, v in names.items()}
    for name, _ in parts:
        liquid(name)
    out, low = [], 0.0
    for group in matter.layers([(names[n], v) for n, v in parts]):
        inside = [(back[g], sum(v for n, v in parts if names[n] == g)) for g in group["liquids"]]
        total = sum(v for _, v in inside)
        mix = lambda key: sum(LIQUIDS[n][key] * v for n, v in inside) / total
        colour = [sum(LIQUIDS[n]["colour"][i] * v for n, v in inside) / total for i in range(3)]
        high = low + group["litres"] / 1000.0 / (math.pi * radius ** 2)
        out.append({"liquids": [n for n, _ in inside], "from": round(low, 5), "to": round(high, 5),
                    "colour": [round(c, 4) for c in colour], "clear": round(mix("clear"), 3),
                    "rough": round(mix("rough"), 3), "density": group["density"]})
        low = high
    return out


def through(points, steps=18) -> list:
    """A smooth run (Catmull-Rom) through the given places, `steps` pieces between each two."""
    if len(points) < 2:
        raise LiquidError("a bent stream needs at least two places")
    out = []
    for i in range(len(points) - 1):
        p0 = points[max(0, i - 1)]
        p1, p2 = points[i], points[i + 1]
        p3 = points[min(len(points) - 1, i + 2)]
        for s in range(steps):
            u = s / steps
            out.append(tuple(0.5 * (2 * p1[q] + (p2[q] - p0[q]) * u + (2 * p0[q] - 5 * p1[q] + 4 * p2[q] - p3[q]) * u * u
                                    + (3 * p1[q] - p0[q] - 3 * p2[q] + p3[q]) * u ** 3) for q in range(3)))
    out.append(tuple(points[-1]))
    return out


def flung(path, speed, radius_factor=1.0) -> list:
    """Where a stream moving at `speed` bends so sharply that drops leave it (the push outward beats gravity):
    [(index, point, outward-and-onward direction)], strongest first, at least a tenth of the path apart."""
    found = []
    for i in range(2, len(path) - 2):
        a, b, c = path[i - 2], path[i], path[i + 2]
        u = [b[q] - a[q] for q in range(3)]
        v = [c[q] - b[q] for q in range(3)]
        lu, lv = math.sqrt(sum(x * x for x in u)), math.sqrt(sum(x * x for x in v))
        if lu < 1e-9 or lv < 1e-9:
            continue
        turn = math.acos(max(-1.0, min(1.0, sum(u[q] * v[q] for q in range(3)) / (lu * lv))))
        curve = turn / ((lu + lv) / 2)                            # radians per metre
        pull = speed * speed * curve
        if pull > GRAVITY * radius_factor:
            outward = [u[q] / lu - v[q] / lv for q in range(3)]
            onward = [outward[q] * 1.0 + u[q] / lu for q in range(3)]
            found.append((pull, i, b, onward))
    found.sort(reverse=True)
    out = []
    gap = max(3, len(path) // 10)
    for pull, i, point, way in found:
        if all(abs(i - j) >= gap for j, _, _ in out) and math.sqrt(sum(w * w for w in way)) > 1e-6:
            out.append((i, point, unit(way)))
    return out


def path_length(path) -> float:
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def unit(v):
    n = math.sqrt(sum(x * x for x in v))
    if n < 1e-9:
        raise LiquidError("a direction of no length")
    return [x / n for x in v]


def drops(seed, origin, direction, speed, spread_deg, count, size) -> list:
    """Starting places, velocities and radii of thrown drops, inside a cone around `direction`."""
    if count < 1 or speed <= 0 or size <= 0 or not 0 <= spread_deg <= 180:
        raise LiquidError("count, speed and size are above 0; spread is 0 to 180 degrees")
    rng = random.Random(seed)
    d = unit(direction)
    other = [1.0, 0.0, 0.0] if abs(d[0]) < 0.9 else [0.0, 1.0, 0.0]
    a = unit([d[1] * other[2] - d[2] * other[1], d[2] * other[0] - d[0] * other[2], d[0] * other[1] - d[1] * other[0]])
    b = [d[1] * a[2] - d[2] * a[1], d[2] * a[0] - d[0] * a[2], d[0] * a[1] - d[1] * a[0]]
    out = []
    for i in range(count):
        tilt = math.radians(spread_deg) * math.sqrt(rng.random())
        turn = rng.uniform(0.0, 2 * math.pi)
        aim = [d[k] * math.cos(tilt) + (a[k] * math.cos(turn) + b[k] * math.sin(turn)) * math.sin(tilt) for k in range(3)]
        big = rng.random() ** 2.2                                  # many fine drops, a few big ones
        fast = speed * rng.uniform(0.35, 1.15) * (1.0 - 0.35 * big)
        out.append({"pos": [origin[k] + aim[k] * rng.uniform(0.0, 0.05) for k in range(3)],
                    "vel": [x * fast for x in aim], "radius": size * (0.3 + 0.9 * big),
                    "late": rng.uniform(0.0, 0.07)})
    return out


def flight(drop, frames, fps, floor=0.0, drag=0.985) -> dict:
    """{frame: (position, direction of flight, stretch, radius, flat)} for a drop; once it meets the floor it lies
    flat there as a small mark."""
    pos, vel, r = list(drop["pos"]), list(drop["vel"]), drop["radius"]
    dt, track, landed = 1.0 / fps, {}, False
    first = frames[0]
    for f in frames:
        if (f - first) * dt < drop["late"]:
            continue
        if not landed:
            speed = math.sqrt(sum(v * v for v in vel))
            aim = [v / speed for v in vel] if speed > 1e-6 else [0.0, 0.0, -1.0]
            track[f] = (tuple(pos), tuple(aim), 1.0 + min(3.5, speed * 0.55), r, False)
            vel = [vel[0] * drag, vel[1] * drag, vel[2] * drag - GRAVITY * dt]
            pos = [pos[i] + vel[i] * dt for i in range(3)]
            if pos[2] <= floor + r * 0.2:
                landed, pos[2] = True, floor + 0.0025
        else:
            track[f] = (tuple(pos), (0.0, 0.0, 1.0), 1.0, r * 1.9, True)
    return track


def outline(seed, radius, points=40, ragged=0.35, spikes=7) -> list:
    """The edge of a mark as (x, y) points around its middle: wavy, with a few thrown-out spikes."""
    if radius <= 0 or points < 8:
        raise LiquidError("a mark needs a radius and at least 8 points")
    rng = random.Random(seed)
    phase = [rng.uniform(0, 6.28) for _ in range(3)]
    long = set(rng.sample(range(points), min(spikes, points)))
    out = []
    for i in range(points):
        a = 2 * math.pi * i / points
        wave = (0.5 * math.sin(3 * a + phase[0]) + 0.32 * math.sin(5 * a + phase[1]) + 0.18 * math.sin(9 * a + phase[2]))
        r = radius * (1.0 + ragged * 0.6 * wave)
        near = min((min(abs(i - s), points - abs(i - s)) for s in long), default=points)
        reach = max(0.0, 1.0 - near / max(1.0, points / 24.0)) ** 2          # a spike swells and falls over a few points
        r *= 1.0 + reach * (0.35 + 0.55 * ((seed * 97 + i - near) % 11) / 10.0) * min(1.0, ragged * 2.2)
        out.append((r * math.cos(a), r * math.sin(a)))
    return out


def satellites(seed, radius, count=14) -> list:
    """Small separate dots thrown around a splat: (x, y, radius)."""
    rng = random.Random(seed * 31 + 1)
    out = []
    for _ in range(count):
        a, far = rng.uniform(0, 2 * math.pi), radius * rng.uniform(1.35, 2.5)
        out.append((far * math.cos(a), far * math.sin(a), radius * rng.uniform(0.035, 0.14)))
    return out


def spread(k) -> float:
    """How far a pool has spread (0.08 to 1) at share k of its time: quick at first, then slowing."""
    k = min(1.0, max(0.0, k))
    return 0.08 + 0.92 * (1.0 - (1.0 - k) ** 2.4)


# ---- dropping: drips, pouring, rain and trickles -------------------------------------------------------------------

def drip(seed, origin, span, fps, every=0.35, hang=0.22, size=0.022, floor=0.0, drag=0.995) -> list:
    """Drops that swell at a point, stretch, let go and fall: [{frame: (position, aim, stretch, radius, flat)}].
    A drop hangs `hang` seconds while it grows, then falls and lies as a small mark where it meets the floor."""
    if every <= 0 or hang < 0 or size <= 0:
        raise LiquidError("a drip needs every and size above 0 and hang 0 or more")
    rng = random.Random(seed)
    frames = list(span)
    out = []
    born = frames[0]
    while born <= frames[-1]:
        r = size * rng.uniform(0.82, 1.18)
        track = {}
        held = max(1, int(round(hang * fps)))
        for f in range(born, min(born + held, frames[-1] + 1)):
            k = (f - born + 1) / held
            grow = r * (0.35 + 0.65 * k)
            sag = grow * (0.4 + 1.1 * k * k)
            track[f] = ((origin[0], origin[1], origin[2] - sag), (0.0, 0.0, -1.0), 1.0 + 0.9 * k * k, grow, False)
        start = born + held
        if start <= frames[-1]:
            drop = {"pos": [origin[0], origin[1], origin[2] - r * 1.5], "vel": [0.0, 0.0, -0.35], "radius": r, "late": 0.0}
            track.update(flight(drop, list(range(start, frames[-1] + 1)), fps, floor, drag))
        out.append(track)
        born += max(1, int(round(every * fps * rng.uniform(0.85, 1.15))))
    return out


def arc(origin, velocity, floor=0.0, step=1.0 / 90, longest=3.0) -> list:
    """The path of a poured stream: [(time, position)] from the spout until it meets the floor."""
    if origin[2] <= floor:
        raise LiquidError("pour from above the floor")
    out, t = [], 0.0
    while t <= longest:
        z = origin[2] + velocity[2] * t - 0.5 * GRAVITY * t * t
        out.append((t, (origin[0] + velocity[0] * t, origin[1] + velocity[1] * t, max(floor, z))))
        if z <= floor:
            break
        t += step
    return out


def rain(seed, centre, radius, height, span, fps, per_second=120, size=0.008, floor=0.0) -> list:
    """Drops falling over a round patch: one track per drop, born at random times and places."""
    if radius <= 0 or height <= floor or per_second <= 0:
        raise LiquidError("rain needs a radius, a height above the floor and a rate")
    rng = random.Random(seed)
    frames = list(span)
    out = []
    for _ in range(max(1, int(round(per_second * len(frames) / fps)))):
        a, far = rng.uniform(0, 2 * math.pi), radius * math.sqrt(rng.random())
        born = frames[0] + rng.randrange(len(frames))
        drop = {"pos": [centre[0] + far * math.cos(a), centre[1] + far * math.sin(a), height * rng.uniform(0.75, 1.0)],
                "vel": [0.0, 0.0, -rng.uniform(3.5, 5.0)], "radius": size * rng.uniform(0.7, 1.2), "late": 0.0}
        out.append(flight(drop, list(range(born, frames[-1] + 1)), fps, floor, 0.998))
    return out


def trickle(seed, start, length, normal=(0.0, -1.0, 0.0), wiggle=0.025, points=28) -> list:
    """A thin path running down an upright face from `start`: points hugging the face, wandering a little."""
    if length <= 0 or points < 3:
        raise LiquidError("a trickle needs a length and at least 3 points")
    rng = random.Random(seed)
    n = unit(normal)
    side = unit([-n[1], n[0], 0.0]) if abs(n[2]) < 0.99 else [1.0, 0.0, 0.0]
    drift, out = 0.0, []
    for i in range(points):
        k = i / (points - 1)
        if i:
            drift = max(-3 * wiggle, min(3 * wiggle, drift + rng.uniform(-wiggle, wiggle)))
        out.append(tuple(start[j] + side[j] * drift + n[j] * 0.003 - (length * k if j == 2 else 0.0) for j in range(3)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.liquid")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    p = sub.add_parser("preview")
    p.add_argument("--liquid", default="blood", choices=tuple(LIQUIDS))
    p.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if args.command == "list":
        for name, spec in LIQUIDS.items():
            print(f"{name:<7} splash splat pool drip pour rain trickle   speed {spec['speed']}  drop size {spec['size']}")
        return 0
    from . import blender_run, paths
    out = Path(args.out).resolve()
    if (paths.repo_root() / "renders").resolve() not in out.parents or out.exists():
        print("liquid: --out is a new picture under renders\\", file=sys.stderr)
        return 2
    script = Path(__file__).resolve().parent / "blender" / "liquid_mesh.py"
    result = blender_run.run(script, ["--liquid", args.liquid, "--out", out], timeout=900)
    if not result.ok or not out.is_file():
        print(f"liquid: Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}", file=sys.stderr)
        return 2
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
