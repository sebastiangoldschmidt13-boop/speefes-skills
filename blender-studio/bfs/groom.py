"""Hair as layered curved strands with physics. Pure Python (tested); bfs\\blender\\groom_mesh.py makes the meshes.

    python -m bfs.groom styles                                          the styles and their strand counts
    python -m bfs.groom demo --character <avatar or blend> --out renders\\_checks\\<new>   a head-shake test film

A style is a list of strands in the head's own rest space (the blocky head: x and y within 0.253 of the middle, z from
1.35 to 1.828; the face looks toward -y). Each strand is a few points from its root to its tip, a width and a stiffness.
Physics is position-based: points keep their spacing, fall under gravity, are drawn back toward the groomed shape by
the strand's stiffness, and are pushed out of the head and the shoulders.

  settle    the shape a strand takes when the head is held at an angle (set figures)
  simulate  its shape on every frame of a moving head (the take's actor)

Not simulated: strands against each other, wind turbulence, clumping, wet hair.
"""

import argparse
import math
import random
import sys
from pathlib import Path

HALF, LOW, TOP = 0.253, 1.35, 1.828          # the blocky head at rest
CENTRE = (0.0, 0.0, (LOW + TOP) / 2)
BROW = 1.585                                 # nothing in front of the face hangs below this (the eyes stay clear)
STYLES = ("shag", "swept", "spiky", "bob", "ponytail", "curls", "short")
POINTS = 6
GRAVITY = 9.81


class GroomError(ValueError):
    pass


def add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def mul(a, k):
    return [a[0] * k, a[1] * k, a[2] * k]


def length(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def unit(a):
    n = length(a)
    return [0.0, 0.0, -1.0] if n < 1e-9 else mul(a, 1.0 / n)


def outside_head(p, margin):
    """The point, moved to the nearest face of the head grown by `margin` if it lies inside it."""
    lo = [-HALF - margin, -HALF - margin, LOW - margin]
    hi = [HALF + margin, HALF + margin, TOP + margin]
    if not all(lo[i] < p[i] < hi[i] for i in range(3)):
        return list(p)
    gaps = [(p[0] - lo[0], 0, lo[0]), (hi[0] - p[0], 0, hi[0]), (p[1] - lo[1], 1, lo[1]), (hi[1] - p[1], 1, hi[1]),
            (hi[2] - p[2], 2, hi[2])]                                    # never pushed out through the neck
    _, axis, value = min(gaps)
    out = list(p)
    out[axis] = value
    return out


def grow(root, flow, long, droop, margin, curl=0.0, lift=0.012, face=False, rng=None, wave=0.0, flare=0.04):
    """A strand's rest points: leaving the root along `flow`, bending down by `droop`, its tip curling toward the head
    by `curl`, kept `margin` outside the head and (unless flare is None) no further than `flare` past that, so it
    lies on the head and falls over its edge instead of sticking out."""
    flow = unit(flow)
    outward = unit(sub(root, CENTRE))
    step = long / (POINTS - 1)
    points, here, aim = [list(root)], list(root), unit(add(flow, mul(outward, lift * 8)))
    side = unit([-flow[1], flow[0], 0.0]) if abs(flow[2]) < 0.99 else [1.0, 0.0, 0.0]
    phase = rng.uniform(0.0, 6.28) if rng else 0.0
    for i in range(1, POINTS):
        k = i / (POINTS - 1)
        aim = unit(add(add(aim, mul(flow, 0.25)), [0.0, 0.0, -droop * (0.25 + k)]))
        here = add(here, mul(aim, step))
        if curl:
            here = add(here, mul(unit(sub(CENTRE, here)), curl * step * k * k))
        if wave:
            here = add(here, mul(side, wave * step * math.sin(k * 7.0 + phase)))
        if flare is not None:
            limit = HALF + margin + flare * k
            over = [a for a in (0, 1) if abs(here[a]) > limit]
            if over:                                        # past the edge: turn downward and stay close
                aim = unit(add(aim, [0.0, 0.0, -1.6]))
                here = add(points[-1], mul(aim, step))
                for a in (0, 1):
                    here[a] = max(-limit, min(limit, here[a]))
            if here[2] > TOP + margin + flare:
                here[2] = TOP + margin + flare
        here = outside_head(here, margin * (1.0 - 0.35 * k))
        if face and here[1] < -HALF and abs(here[0]) < 0.2 and here[2] < BROW:
            here[2] = BROW + 0.006 * (i % 2)
        points.append(list(here))
    return points


def strand(root, flow, long, width, shade, stiff, margin, **kw):
    region = kw.pop("region", "top")
    return {"points": grow(root, flow, long, kw.pop("droop", 0.35), margin, **kw), "width": width, "shade": shade,
            "stiff": stiff, "margin": margin, "region": region}


# ------------------------------------------------------------------ shaping: hair type, amount, length, parting

# how each hair type bends: wave = how far a hair swings (m), turns = how often, kink = small irregular bends,
# shrink = how much shorter coiled hair sits than it is long
TYPES = {
    "1a": {"wave": 0.0006, "turns": 3.0, "kink": 0.2, "shrink": 1.0, "what": "straight, sleek and fine"},
    "1b": {"wave": 0.0016, "turns": 4.5, "kink": 0.6, "shrink": 1.0, "what": "straight with a little body"},
    "1c": {"wave": 0.0024, "turns": 5.5, "kink": 1.0, "shrink": 1.0, "what": "straight, thick, slight bends"},
    "2a": {"wave": 0.0044, "turns": 3.2, "kink": 0.8, "shrink": 0.97, "what": "loose waves"},
    "2b": {"wave": 0.0062, "turns": 4.2, "kink": 0.9, "shrink": 0.95, "what": "clear waves"},
    "2c": {"wave": 0.0078, "turns": 5.0, "kink": 1.1, "shrink": 0.93, "what": "strong waves"},
    "3a": {"wave": 0.0092, "turns": 6.2, "kink": 1.0, "shrink": 0.9, "what": "wide curls"},
    "3b": {"wave": 0.0096, "turns": 7.2, "kink": 1.2, "shrink": 0.87, "what": "springy ringlets"},
    "3c": {"wave": 0.0086, "turns": 8.0, "kink": 1.4, "shrink": 0.83, "what": "tight curls"},
    "4a": {"wave": 0.0076, "turns": 8.0, "kink": 1.7, "shrink": 0.78, "what": "soft coils"},
    "4b": {"wave": 0.0068, "turns": 8.0, "kink": 2.2, "shrink": 0.72, "what": "zigzag coils"},
    "4c": {"wave": 0.0062, "turns": 8.0, "kink": 2.7, "shrink": 0.66, "what": "very tight coils"},
}
DENSITY = {"thin": 0.62, "medium": 1.0, "thick": 1.35}             # times the style's hair count
THICKNESS = {"fine": 0.78, "medium": 1.0, "coarse": 1.3}           # times the hair's width
PARTINGS = {"none": None, "left": 0.1, "middle": 0.0, "right": -0.1}     # +x is the character's left
REGIONS = ("fringe", "top", "sides", "back", "tail")
# where the hair begins on the forehead, in rows of the 32-row face from the top (below 0: it begins back on the crown)
HAIRLINES = {"low": 5.0, "medium": 3.0, "high": 1.0, "receding": -3.0}
LINE_SHAPES = ("straight", "round", "peak", "temples")
# what is put in the hair: clump = how much tips stick together, loose = frizz and flyaways kept, lift = fluff kept,
# hold = times the stiffness in physics, gloss = strand roughness (low shines), tone = times the colour
PRODUCTS = {
    "none": {"clump": 0.0, "loose": 1.0, "lift": 1.0, "hold": 1.0, "gloss": 0.28, "tone": 1.0, "what": "washed and loose"},
    "gel": {"clump": 0.3, "loose": 0.08, "lift": 0.3, "hold": 3.0, "gloss": 0.1, "tone": 0.9, "what": "stiff, shiny, in locks"},
    "wax": {"clump": 0.16, "loose": 0.45, "lift": 0.85, "hold": 2.0, "gloss": 0.42, "tone": 0.97, "what": "matte, shaped, separated"},
    "spray": {"clump": 0.04, "loose": 0.55, "lift": 1.0, "hold": 2.4, "gloss": 0.24, "tone": 1.0, "what": "keeps its shape and volume"},
    "wet": {"clump": 0.42, "loose": 0.04, "lift": 0.15, "hold": 1.4, "gloss": 0.07, "tone": 0.68, "what": "dark, flat, in thick strands"},
}
DEFAULT_TYPE = {"shag": "2a", "curls": "3b"}
KNOBS = ("type", "density", "thickness", "length", "parting", "sweep", "volume", "hairline", "line_shape", "product")


def shaping(style_name, hair=None) -> dict:
    """The full shaping settings of a hair: defaults filled in, wrong values refused. `hair` may hold more keys."""
    hair = hair or {}
    out = {"type": hair.get("type", DEFAULT_TYPE.get(style_name, "1c")), "density": hair.get("density", "medium"),
           "thickness": hair.get("thickness", "medium"), "length": dict(hair.get("length", {})),
           "parting": hair.get("parting", "none"), "sweep": float(hair.get("sweep", 0.0)),
           "volume": float(hair.get("volume", 0.0)), "hairline": hair.get("hairline", "medium"),
           "line_shape": hair.get("line_shape", "straight"), "product": hair.get("product", "none")}
    for key, allowed in (("type", TYPES), ("density", DENSITY), ("thickness", THICKNESS), ("parting", PARTINGS),
                         ("hairline", HAIRLINES), ("line_shape", LINE_SHAPES), ("product", PRODUCTS)):
        if out[key] not in allowed:
            raise GroomError(f"hair.{key} is one of {', '.join(allowed)}, not {out[key]!r}")
    for region, factor in out["length"].items():
        if region not in REGIONS or not 0.4 <= float(factor) <= 1.6:
            raise GroomError(f"hair.length takes {', '.join(REGIONS)}, each 0.4 to 1.6: {region} {factor}")
    if not -1.0 <= out["sweep"] <= 1.0 or not -0.5 <= out["volume"] <= 1.0:
        raise GroomError("hair.sweep is -1 to 1 and hair.volume -0.5 to 1")
    return out


def hairline_rows(settings, columns=32) -> list:
    """For each column of the face, the row (from the top of the 32-row face) where the hair ends; below 0 it is back
    on the crown by that many rows."""
    base = HAIRLINES[settings["hairline"]]
    shape = settings["line_shape"]
    out = []
    for u in range(columns):
        x = (u + 0.5) / columns * 2 - 1                  # -1 one temple, 0 the middle, 1 the other
        if shape == "round":
            extra = 2.0 * x * x - 0.5
        elif shape == "peak":
            extra = 2.4 * max(0.0, 1.0 - abs(x) / 0.28) - 0.3
        elif shape == "temples":
            extra = -3.0 * max(0.0, 1.0 - abs(abs(x) - 0.72) / 0.28)
        else:
            extra = 0.0
        out.append(base + extra)
    return out


def arc_length(points) -> float:
    return sum(length(sub(b, a)) for a, b in zip(points, points[1:]))


def cut(points, factor, margin, face):
    """A guide made `factor` times as long: shortened along its own curve, or carried on past its tip, drooping."""
    if abs(factor - 1.0) < 1e-6:
        return [list(p) for p in points]
    n = len(points)
    total = arc_length(points)
    aim = unit(sub(points[-1], points[-2]))
    out = []
    for i in range(n):
        s = i / (n - 1) * factor
        if s <= 1.0:
            p = spline(points, s)
        else:
            more = (s - 1.0) * total
            p = add(points[-1], add(mul(aim, more), [0.0, 0.0, -1.4 * more * more / max(total, 1e-6)]))
        p = outside_head(p, margin * 0.6) if i else list(points[0])
        if face and p[1] < -HALF and abs(p[0]) < 0.2 and p[2] < BROW:
            p[2] = BROW + 0.006 * (i % 2)
        out.append(p)
    return out


def shape_guides(guides, settings) -> list:
    """The guide locks after cutting, parting, sweeping and lifting them."""
    shrink = TYPES[settings["type"]]["shrink"]
    part = PARTINGS[settings["parting"]]
    out = []
    for g in guides:
        region = g.get("region", "top")
        face = region == "fringe"
        factor = float(settings["length"].get(region, 1.0)) * shrink
        points = cut(g["points"], factor, g["margin"], face)
        n = len(points)
        side = 0
        if part is not None and region in ("fringe", "top"):
            side = 1 if points[0][0] >= part else -1
        moved = []
        for i, p in enumerate(points):
            k = i / (n - 1)
            p = list(p)
            if side:
                if i == 0:
                    p[0] = part + side * max(abs(p[0] - part), 0.014)
                p[0] += side * 0.075 * k ** 1.3
            if region == "fringe":
                p[0] += settings["sweep"] * 0.1 * k ** 1.4
            swell = math.sin(math.pi * min(1.0, 0.1 + 0.9 * k))
            if region == "top":
                p[2] += settings["volume"] * 0.035 * swell
            elif region == "back":
                p[1] += settings["volume"] * 0.025 * swell
            elif region == "sides":
                p[0] += (1 if p[0] >= 0 else -1) * settings["volume"] * 0.022 * swell
            if i:
                p = outside_head(p, g["margin"] * 0.5)
                if face and p[1] < -HALF and abs(p[0]) < 0.2 and p[2] < BROW:
                    p[2] = BROW + 0.006 * (i % 2)
            moved.append(p)
        out.append(dict(g, points=moved, stiff=min(0.8, g["stiff"] * PRODUCTS[settings["product"]]["hold"])))
    return out


def style(name, seed=3) -> list:
    """The strands of a hair style."""
    if name not in STYLES:
        raise GroomError(f"no style {name!r}; have {', '.join(STYLES)}")
    rng = random.Random(seed)
    j = lambda a: rng.uniform(-a, a)
    out = []
    top, front, back = TOP + 0.008, -HALF - 0.008, HALF + 0.008
    crown = (0.0, 0.06, top)

    def ring(count, radius, z, margin, long, width, flow_of, stiff, shades=(1, 2), **kw):
        for i in range(count):
            a = 2 * math.pi * (i + 0.5) / count + j(0.12)
            x, y = radius * math.cos(a) + j(0.015), 0.04 + radius * math.sin(a) + j(0.015)
            root = [max(-HALF + 0.015, min(HALF - 0.015, x)), max(-HALF + 0.015, min(HALF - 0.015, y)), z]
            flow = flow_of(root, a)
            out.append(strand(root, flow, long * rng.uniform(0.85, 1.15), width * rng.uniform(0.85, 1.15),
                              rng.choice(shades), stiff, margin, face=True, rng=rng, region="top", **kw))

    radial = lambda root, a: [root[0] - crown[0] + j(0.03), root[1] - crown[1] + j(0.03), 0.06]

    def sides(per, z, long, width, margin, droop, curl, stiff, shades, wave=0.0, start=-0.12):
        for side in (-1, 1):
            for i in range(per):
                y = start + i * (HALF - 0.02 - start) / max(1, per - 1) + j(0.012)
                root = [side * (HALF - 0.01), y, z + j(0.012)]
                out.append(strand(root, [side * (0.28 + j(0.08)), 0.12 + j(0.1), -0.8], long * rng.uniform(0.85, 1.12),
                                  width * rng.uniform(0.85, 1.15), rng.choice(shades), stiff, margin, droop=droop,
                                  curl=curl, rng=rng, wave=wave, region="sides"))

    def rear(per, z, long, width, margin, droop, curl, stiff, shades, wave=0.0):
        for i in range(per):
            x = -HALF + 0.03 + i * (2 * HALF - 0.06) / max(1, per - 1) + j(0.012)
            out.append(strand([x, HALF - 0.01, z + j(0.012)], [x * 0.5 + j(0.1), 0.3, -0.8], long * rng.uniform(0.86, 1.12),
                              width * rng.uniform(0.85, 1.15), rng.choice(shades), stiff, margin, droop=droop, curl=curl,
                              rng=rng, wave=wave, region="back"))

    def fringe(count, long, width, margin, sweep, stiff, shades, droop=0.5):
        for i in range(count):
            x = -0.215 + i * 0.43 / max(1, count - 1) + j(0.012)
            root = [x, -0.12 + j(0.02), top]
            out.append(strand(root, [x * 0.35 + sweep + j(0.08), -1.0, 0.05], long * rng.uniform(0.85, 1.12),
                              width * rng.uniform(0.85, 1.12), rng.choice(shades), stiff, margin, droop=droop, curl=0.12,
                              face=True, rng=rng, lift=0.025, region="fringe"))

    if name == "shag":
        rear(13, 1.71, 0.33, 0.09, 0.018, 0.5, 0.22, 0.10, (0, 1))
        rear(9, 1.62, 0.2, 0.085, 0.014, 0.6, 0.2, 0.12, (0, 1))
        sides(9, 1.73, 0.33, 0.085, 0.02, 0.5, 0.2, 0.10, (0, 1))
        sides(5, 1.62, 0.17, 0.07, 0.014, 0.6, 0.2, 0.12, (0, 1), start=0.0)
        ring(15, 0.19, top, 0.03, 0.34, 0.095, radial, 0.14, (1, 2), droop=0.42, curl=0.14)
        ring(11, 0.11, top + 0.004, 0.045, 0.29, 0.1, radial, 0.18, (2, 2, 3), droop=0.36, curl=0.1)
        ring(6, 0.045, top + 0.008, 0.058, 0.22, 0.095, radial, 0.22, (2, 3), droop=0.3)
        fringe(9, 0.31, 0.072, 0.036, 0.14, 0.17, (1, 2, 3))
        for side in (-1, 1):
            for k in range(2):
                out.append(strand([side * (0.2 + 0.03 * k), -0.2 + 0.03 * k, top], [side * 0.6, -0.55, -0.35],
                                  0.40 - 0.07 * k, 0.07, 2, 0.11, 0.032, droop=0.7, curl=0.15, rng=rng, region="fringe"))
    elif name == "swept":
        rear(10, 1.72, 0.24, 0.085, 0.018, 0.5, 0.2, 0.16, (0, 1))
        sides(6, 1.74, 0.20, 0.08, 0.02, 0.45, 0.18, 0.18, (0, 1))
        for row in range(5):
            for i in range(5):
                root = [-0.22 + i * 0.07 + j(0.012), -0.2 + row * 0.095 + j(0.012), top + 0.006 * (4 - i)]
                out.append(strand(root, [0.95, 0.12 + j(0.12), 0.16 - 0.04 * i], rng.uniform(0.2, 0.3), 0.092,
                                  rng.choice((1, 2, 2, 3)), 0.24, 0.03 + 0.006 * (i % 3), droop=0.3, curl=0.1,
                                  face=True, rng=rng, lift=0.05))
        fringe(6, 0.30, 0.07, 0.042, 0.95, 0.2, (2, 3), droop=0.35)
    elif name == "spiky":
        rear(10, 1.72, 0.2, 0.082, 0.018, 0.25, 0.1, 0.3, (0, 1))
        sides(6, 1.75, 0.16, 0.075, 0.02, 0.25, 0.1, 0.32, (0, 1))
        ring(14, 0.19, top, 0.026, 0.17, 0.09, lambda r, a: [r[0] * 2.2, (r[1] - 0.04) * 1.6 + 0.35, 0.65], 0.45, (1, 2), droop=0.02, flare=None)
        ring(11, 0.11, top + 0.004, 0.036, 0.2, 0.092, lambda r, a: [r[0] * 2.0 + j(0.3), 0.35 + j(0.25), 1.0], 0.55, (2, 3), droop=0.0, flare=None)
        ring(5, 0.05, top + 0.006, 0.045, 0.22, 0.09, lambda r, a: [r[0] + j(0.4), 0.45 + j(0.2), 1.0], 0.55, (2, 3), droop=0.0, flare=None)
        fringe(7, 0.2, 0.068, 0.038, 0.05, 0.3, (1, 2, 3), droop=0.45)
    elif name == "bob":
        rear(13, 1.80, 0.42, 0.075, 0.024, 0.75, 0.2, 0.16, (1, 2))
        sides(9, 1.81, 0.42, 0.07, 0.026, 0.75, 0.18, 0.16, (1, 2), start=-0.17)
        ring(16, 0.17, top + 0.004, 0.036, 0.38, 0.082, radial, 0.22, (2, 2, 3), droop=0.55, curl=0.2)
        ring(8, 0.07, top + 0.008, 0.048, 0.3, 0.085, radial, 0.26, (2, 3), droop=0.45, curl=0.12)
        fringe(11, 0.24, 0.056, 0.04, 0.0, 0.3, (1, 2, 3), droop=0.65)
    elif name == "ponytail":
        tie = [0.0, HALF + 0.075, 1.74]
        for i in range(34):
            a = i / 34 * 2 * math.pi
            root = [max(-HALF + 0.015, min(HALF - 0.015, 0.235 * math.cos(a) + j(0.015))), -0.19 + 0.2 * (1 + math.sin(a)) * 0.9, top if i % 3 else 1.76]
            toward = sub(tie, root)
            out.append(strand(root, [toward[0], toward[1], toward[2] * 0.4], length(toward) * 1.02, 0.085, rng.choice((1, 2, 2)),
                              0.55, 0.022 + 0.006 * (i % 3), droop=0.02, rng=rng, lift=0.02, flare=None))
        fringe(6, 0.23, 0.066, 0.038, 0.5, 0.22, (2, 3), droop=0.45)
        for side in (-1, 1):
            out.append(strand([side * 0.225, -0.215, top], [side * 0.35, -0.45, -0.6], 0.42, 0.055, 2, 0.07, 0.03, droop=0.9, curl=0.1, rng=rng, wave=0.12, region="fringe"))
        for i in range(20):
            root = add(tie, [j(0.045), j(0.025), j(0.035)])
            out.append(strand(root, [j(0.3), 0.75 + j(0.15), -0.15 + j(0.2)], rng.uniform(0.34, 0.5), 0.07, rng.choice((0, 1, 2, 3)),
                              0.05, 0.02, droop=0.75, curl=0.08, rng=rng, wave=0.08, flare=None, region="tail"))
    elif name == "curls":
        for count, radius, z, margin in ((16, 0.2, top, 0.03), (12, 0.12, top + 0.004, 0.045), (6, 0.05, top + 0.008, 0.055)):
            ring(count, radius, z, margin, 0.26, 0.052, radial, 0.3, (0, 1, 2, 3), droop=0.3, curl=0.35, wave=0.75)
        sides(9, 1.76, 0.28, 0.05, 0.028, 0.45, 0.3, 0.22, (0, 1, 2), wave=0.8, start=-0.16)
        sides(7, 1.65, 0.2, 0.048, 0.045, 0.45, 0.35, 0.22, (1, 2, 3), wave=0.8)
        rear(12, 1.75, 0.3, 0.052, 0.028, 0.45, 0.3, 0.22, (0, 1, 2), wave=0.8)
        rear(10, 1.62, 0.22, 0.048, 0.046, 0.45, 0.35, 0.22, (1, 2, 3), wave=0.8)
        fringe(9, 0.17, 0.05, 0.045, 0.2, 0.35, (1, 2, 3), droop=0.5)
    elif name == "short":
        rear(11, 1.72, 0.13, 0.075, 0.016, 0.45, 0.2, 0.5, (0, 1))
        sides(7, 1.76, 0.12, 0.072, 0.018, 0.45, 0.2, 0.5, (0, 1))
        for row in range(6):
            for i in range(6):
                root = [-0.215 + i * 0.086 + j(0.012), -0.19 + row * 0.082 + j(0.012), top]
                out.append(strand(root, [j(0.3) + 0.15, -0.85, 0.35], rng.uniform(0.09, 0.14), 0.075, rng.choice((1, 2, 3)),
                                  0.55, 0.022 + 0.006 * ((row + i) % 2), droop=0.2, face=True, rng=rng, lift=0.04))
        fringe(7, 0.15, 0.065, 0.032, 0.25, 0.45, (2, 3), droop=0.35)
    return out


# ------------------------------------------------------------------ voxel hair: layered cubes in the skin's pixel style

CELL = 2 * HALF / 16                          # a hair voxel: half a skin pixel
# rows count upward from the chin: the head's top is row 15, the brows end near row 7
FRINGE_FLOOR = 10                             # nothing in front of the face hangs below this row (eyes and brows clear)


def centre_of(cell):
    i, j, k = cell
    return [-HALF + (i + 0.5) * CELL, -HALF + (j + 0.5) * CELL, LOW + (k + 0.5) * CELL]


def in_head(cell):
    i, j, k = cell
    return 0 <= i < 16 and 0 <= j < 16 and 0 <= k < 15


def voxel_plan(name, seed=3):
    """{cell: (column, layer)} for a style: a cap over the crown, then columns for the fringe, sides and back, each
    ending in a stepped lock. Columns swing as one lock; the cap (column None) is fixed to the head."""
    if name not in STYLES:
        raise GroomError(f"no style {name!r}; have {', '.join(STYLES)}")
    rng = random.Random(seed)
    cells = {}

    def put(cell, column=None, layer=0):
        if not in_head(cell) and (cell not in cells or layer > cells[cell][1]):
            cells[cell] = (column, layer)

    def wave(i, period, deep, phase=0):
        """A stepped lock pattern: 0 at a lock's point, `deep` between points."""
        x = (i + phase) % period
        return int(round(deep * abs(x - (period - 1) / 2) / max(1, (period - 1) / 2)))

    phase = rng.randrange(5)
    short = name == "short"
    top_extra = {"shag": 1, "swept": 2, "spiky": 1, "bob": 1, "ponytail": 0, "curls": 2, "short": 0}[name]
    # the cap: one layer everywhere, a rounder second (and third) layer inside the edges
    for i in range(-1, 17):
        for j in range(-1, 17):
            corner = (i in (-1, 16)) + (j in (-1, 16))
            if corner == 2:
                continue
            put((i, j, 15))
            edge = min(i + 1, 16 - i, j + 1, 16 - j)
            if top_extra and edge >= 1:
                if name == "swept":
                    if i + j * 0.3 < 13 and rng.random() < 0.97:
                        put((i, j, 16), layer=1)
                        if 2 <= i <= 8 and 1 <= j <= 11:
                            put((i, j, 17), layer=2)
                elif edge >= 1 + (rng.random() < 0.35):
                    put((i, j, 16), layer=1)
                    if top_extra > 1 and edge >= 3 and rng.random() < 0.65:
                        put((i, j, 17), layer=2)
    # fringe, over the forehead
    for i in range(-1, 17):
        edge_col = i in (-1, 16)
        if name == "shag":
            low = 10 + wave(i, 4, 2, phase) + rng.randrange(0, 2)
        elif name == "swept":
            low = max(FRINGE_FLOOR, 9 + (i + 1) // 3 + (1 if i % 3 == 0 else 0))
        elif name == "spiky":
            low = 11 + wave(i, 3, 2, phase)
        elif name == "bob":
            low = 10 + (i % 5 == phase % 5)
        elif name == "ponytail":
            low = 11 + (0 if i < 7 else 1) + wave(i, 5, 2, phase)
        elif name == "curls":
            low = 11 + rng.randrange(0, 3)
        else:
            low = 13 + wave(i, 3, 1, phase)
        if edge_col:
            low = max(FRINGE_FLOOR - 4, low - 5)                      # the lock beside the face reaches lower
        for k in range(max(low, FRINGE_FLOOR - 4 if edge_col else FRINGE_FLOOR), 16):
            put((i, -1, k), ("f", i), 0)
        if name in ("shag", "swept", "bob", "curls") and not edge_col:
            for k in range(max(low + 2, 13), 17):
                if rng.random() < (0.8 if k < 16 else 0.5):
                    put((i, -2, k), ("f", i), 1)
    # the sides
    for side, i0, i1 in ((-1, -1, -2), (1, 16, 17)):
        for j in range(0, 17):
            back = j / 16.0                                          # 0 at the face, 1 at the back
            if name == "shag":
                low = int(round(9 - 5 * back)) + wave(j, 4, 2, phase + (side > 0) * 2)
            elif name == "swept":
                low = int(round(11 - 4 * back)) + wave(j, 4, 2, phase) + (2 if side > 0 else 0)
            elif name == "spiky":
                low = int(round(12 - 3 * back)) + wave(j, 3, 2, phase)
            elif name == "bob":
                low = 2 + (j < 3) + (j % 6 == 0)
            elif name == "ponytail":
                low = int(round(11 - 3 * back))
            elif name == "curls":
                low = int(round(8 - 5 * back)) + rng.randrange(0, 3)
            else:
                low = int(round(13 - 3 * back)) + (j % 3 == 0)
            if j < 2 and name not in ("bob", "shag", "curls"):
                low = max(low, 12)
            for k in range(low, 16):
                put((i0, j, k), ("s", side, j), 0)
            if not short and name != "ponytail" and j >= 2:
                for k in range(low + 4 + wave(j, 5, 3, phase), 16):
                    put((i1, j, k), ("s", side, j), 1)
    # the back
    for i in range(-1, 17):
        if name == "shag":
            low = 2 + wave(i, 4, 3, phase + 1)
        elif name == "swept":
            low = 6 + wave(i, 4, 2, phase)
        elif name == "spiky":
            low = 8 + wave(i, 3, 3, phase)
        elif name == "bob":
            low = 1 + (i in (-1, 16)) + (i % 7 == 3)
        elif name == "ponytail":
            low = 8
        elif name == "curls":
            low = 2 + rng.randrange(0, 3)
        else:
            low = 8 + wave(i, 3, 2, phase)
        for k in range(low, 16):
            put((i, 16, k), ("b", i), 0)
        if not short and name != "ponytail":
            for k in range(low + 5 + wave(i, 5, 3, phase), 16):
                put((i, 17, k), ("b", i), 1)
    # the extras that make each style
    if name == "shag":
        for n in range(26):                                          # loose tufts standing off the crown
            i, j = rng.randrange(1, 15), rng.randrange(1, 15)
            put((i, j, 17), None, 2)
            if rng.random() < 0.4:
                put((i, j + 1, 17), None, 2)
    if name == "spiky":
        for i in range(2, 16, 4):                                   # a few clear spikes, none over a quarter head
            for j in range(1, 17, 4):
                tall = rng.randrange(2, 4)
                for n in range(tall):
                    k, back = 16 + n, j + n // 2
                    put((i, back, k), ("t", i, j), 2)
                    if n < tall - 2:
                        put((i + 1, back, k), ("t", i, j), 2)
                        put((i, back + 1, k), ("t", i, j), 2)
    if name == "curls":
        for cell in list(cells):
            if rng.random() < 0.2:
                i, j, k = cell
                away = [(-1 if i <= -1 else 1 if i >= 16 else 0), (-1 if j <= -1 else 1 if j >= 16 else 0), 1 if k >= 15 else 0]
                if any(away) and not (j <= -1 and k < 12):
                    put((i + away[0], j + away[1], k + away[2]), cells[cell][0], 2)
    if name == "ponytail":
        for k in range(1, 15):
            wide = 3 if k > 9 else (2 if k > 4 else 1)
            out = 17 + (k < 11) + (k < 6)
            for i in range(8 - wide, 8 + wide):
                for d in range(2 if k > 5 else 1):
                    put((i + (k % 4 == 0), out + d, k), ("p", i), d)
        for i in range(5, 11):
            for j in (17, 18):
                put((i, j, 13), None, 3)                             # the tie
    return cells


def voxel_columns(cells):
    """The swinging locks: [{points (6, root to tip), stiff, margin, width}] and, per cell, (lock number or -1, how far
    down the lock it sits)."""
    groups = {}
    for cell, (column, _) in cells.items():
        if column is not None:
            groups.setdefault(column, []).append(cell)
    columns, place = [], {}
    for column, members in sorted(groups.items(), key=lambda kv: str(kv[0])):
        rows = sorted({c[2] for c in members}, reverse=True)
        if len(rows) < 3:
            continue
        mids = []
        for k in rows:
            here = [centre_of(c) for c in members if c[2] == k]
            mids.append([sum(p[a] for p in here) / len(here) for a in range(3)])
        if column[0] == "t":
            mids.reverse()                                           # a spike's root is at its foot
            rows.reverse()
        points = []
        for n in range(POINTS):
            x = n / (POINTS - 1) * (len(mids) - 1)
            a = min(len(mids) - 2, int(x))
            points.append([mids[a][q] + (mids[a + 1][q] - mids[a][q]) * (x - a) for q in range(3)])
        number = len(columns)
        stiff = {"f": 0.3, "s": 0.16, "b": 0.14, "t": 0.5, "p": 0.07}[column[0]]
        columns.append({"points": points, "stiff": stiff, "margin": CELL * 0.4, "width": CELL})
        for c in members:
            place[c] = (number, rows.index(c[2]) / max(1, len(rows) - 1))
    return columns, {c: place.get(c, (-1, 0.0)) for c in cells}


def voxel_shades(cells, seed=3):
    """A shade 0 (deep) to 3 (shine) per cell: streaks down each column, darker underneath and at the tips, a band of
    light across the crown."""
    rng = random.Random(seed * 7 + 1)
    streak = {}
    lows = {}
    for cell, (column, _) in cells.items():
        if column is not None:
            lows[column] = min(lows.get(column, 99), cell[2])
    out = {}
    for cell, (column, layer) in sorted(cells.items(), key=lambda kv: str(kv[0])):
        key = column if column is not None else ("cap", cell[0] // 2, cell[1] // 3)
        if key not in streak:
            streak[key] = rng.choice((1, 1, 2, 2, 2, 3))
        shade = streak[key]
        if layer == 0 and column is not None:
            shade -= 1
        if column is not None and cell[2] <= lows[column] + 0:
            shade -= 1
        if cell[2] in (14, 15) and column is not None and rng.random() < 0.5:
            shade += 1
        if rng.random() < 0.12:
            shade += rng.choice((-1, 1))
        out[cell] = max(0, min(3, shade))
    return out


# ------------------------------------------------------------------ real hair: many fine hairs around each guide lock

HAIR_POINTS = 10
PER_LOCK = {"shag": 150, "swept": 170, "spiky": 150, "bob": 170, "ponytail": 150, "curls": 90, "short": 110}
SCALP_HAIRS = 3200


def spline(points, t):
    """A smooth place on a run of points (Catmull-Rom), t from 0 (root) to 1 (tip)."""
    spans = len(points) - 1
    x = min(spans - 1e-9, max(0.0, t) * spans)
    i = int(x)
    u = x - i
    p0 = points[i - 1] if i else [2 * points[0][q] - points[1][q] for q in range(3)]
    p1, p2 = points[i], points[i + 1]
    p3 = points[i + 2] if i + 2 <= spans else [2 * points[-1][q] - points[-2][q] for q in range(3)]
    return [0.5 * (2 * p1[q] + (p2[q] - p0[q]) * u + (2 * p0[q] - 5 * p1[q] + 4 * p2[q] - p3[q]) * u * u
                   + (3 * p1[q] - p0[q] - 3 * p2[q] + p3[q]) * u ** 3) for q in range(3)]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def scalp_point(rng, line=None):
    """A random root on the scalp: the crown, the back and the upper sides, behind the hairline (`line`: the hairline
    rows of hairline_rows)."""
    where = rng.random()
    if where < 0.5:
        x = rng.uniform(-HALF, HALF)
        back = 0.012
        if line:
            row = line[min(len(line) - 1, int((x + HALF) / (2 * HALF) * len(line)))]
            back += max(0.0, -row) * 2 * HALF / 32
        return [x, rng.uniform(-HALF + back, HALF), TOP + 0.002], [0.0, 0.0, 1.0]
    if where < 0.76:
        return [rng.uniform(-HALF, HALF), HALF + 0.002, rng.uniform(1.50, TOP)], [0.0, 1.0, 0.0]
    side = rng.choice((-1.0, 1.0))
    y = rng.uniform(-0.12, HALF)
    return [side * (HALF + 0.002), y, rng.uniform(1.66 - max(0.0, y) * 0.55, TOP)], [side, 0.0, 0.0]


def points_of(settings) -> int:
    """Curly and coiled hair needs more points along each hair to show its turns."""
    return 16 if settings["type"][0] in "34" else HAIR_POINTS


def hairs(name, seed=3, density=1.0, fluff=0.6, hair=None):
    """Every hair of a style (fluff 0 sleek to 1 very fluffy: volume, looser clumps, frizz, flyaway wisps): [{"points" (HAIR_POINTS, root to tip, head rest space), "lock" (guide number, -1 for the
    short hair on the scalp), "at" (how far along the guide each point sits)}], and the guide locks."""
    if not 0.0 <= fluff <= 1.0:
        raise GroomError("fluff is 0 to 1")
    settings = shaping(name, hair)
    kind = TYPES[settings["type"]]
    product = PRODUCTS[settings["product"]]
    fluff *= product["lift"]
    line = hairline_rows(settings)
    guides = shape_guides(style(name, seed), settings)
    rng = random.Random(seed * 17 + 5)
    density *= (1.0 + 0.28 * fluff) * DENSITY[settings["density"]]
    count = points_of(settings)
    out = []
    for number, g in enumerate(guides):
        path = g["points"]
        wide = g["width"]
        for _ in range(max(1, int(PER_LOCK[name] * density))):
            across, deep = rng.gauss(0.0, 0.36 + 0.1 * fluff), rng.gauss(0.0, 0.17 + 0.16 * fluff)
            across, deep = max(-1.0, min(1.0, across)), max(-0.45, min(0.75, deep))
            long = 1.0 - abs(rng.gauss(0.0, 0.11)) + (0.08 if rng.random() < 0.04 else 0.0)
            clump = rng.uniform(0.62, 0.96) - 0.42 * fluff * rng.random()      # how tightly the tip joins the lock
            clump = min(0.985, clump + product["clump"])
            phase, amp = rng.uniform(0, 6.28), kind["wave"] * rng.uniform(0.55, 1.35)
            turns = kind["turns"] * rng.uniform(0.82, 1.18)
            curly = settings["type"][0] in "34"
            stray = rng.random() < (0.02 + 0.09 * fluff) * product["loose"]
            puff = fluff * rng.uniform(0.3, 1.0)                    # this hair's own lift off the head
            kink, kink_at = fluff * product["loose"] * kind["kink"] * rng.uniform(0.002, 0.0075), rng.uniform(0, 6.28)
            points, at = [], []
            for i in range(count):
                k = i / (count - 1)
                t = min(1.0, k * long)
                here = spline(path, t)
                along = unit(sub(spline(path, min(1.0, t + 0.05)), spline(path, max(0.0, t - 0.05))))
                out_dir = sub(here, CENTRE)
                out_dir = unit(sub(out_dir, mul(along, out_dir[0] * along[0] + out_dir[1] * along[1] + out_dir[2] * along[2])))
                flat = unit(cross(along, out_dir))
                spread = (1.0 - clump * k ** 1.5) * wide * (1.0 + (0.9 * k if stray else 0.0))
                here = add(here, add(mul(flat, across * spread), mul(out_dir, deep * spread)))
                wobble = amp * k
                here = add(here, add(mul(flat, wobble * math.sin(turns * k * 3.0 + phase)),
                                     mul(out_dir, wobble * math.cos(turns * k * 3.0 + phase) * (1.0 if curly else 0.35))))
                swell = puff * 0.026 * math.sin(math.pi * min(1.0, 0.12 + 0.76 * k)) + (0.03 * k * k if stray else 0.0) * fluff
                here = add(here, mul(out_dir, swell))
                here = add(here, add(mul(flat, kink * k * math.sin(29.0 * k + kink_at)),
                                     mul(out_dir, kink * k * math.sin(41.0 * k + kink_at * 1.7))))
                here = outside_head(here, 0.0045 + 0.004 * (deep + 0.45) + 0.008 * puff * k)
                if here[1] < -HALF and abs(here[0]) < 0.2 and here[2] < BROW - 0.004:
                    here[2] = BROW - 0.004 + 0.012 * rng.random()
                points.append(here)
                at.append(t)
            out.append({"points": points, "lock": number, "at": at})
    short = name == "short"
    for _ in range(int(SCALP_HAIRS * density * (1.6 if short else 1.0))):
        root, normal = scalp_point(rng, line)
        if abs(normal[2]) > 0.5:
            flow = [root[0] * 1.4 + rng.uniform(-0.2, 0.2), (root[1] - 0.05) * 1.4 + (-0.7 if short else 0.15), 0.12]
        else:
            flow = [rng.uniform(-0.15, 0.15), 0.18, -1.0]
        flow = unit(flow)
        long = rng.uniform(0.035, 0.075) if short else rng.uniform(0.06, 0.13)
        here, points = list(root), [list(root)]
        for i in range(1, count):
            k = i / (count - 1)
            aim = unit(add(add(flow, mul(normal, 0.35 * (1.0 - k))), [rng.uniform(-0.08, 0.08), 0.0, -0.9 * k]))
            here = outside_head(add(here, mul(aim, long / (count - 1))), 0.003 + 0.004 * k)
            points.append(list(here))
        out.append({"points": points, "lock": -1, "at": [0.0] * count})
    return out, guides


def moved_hairs(rest_points, owners, ats, guides_rest, guides_now):
    """Every hair point shifted as its lock moved: new [x, y, z] per point (head rest space)."""
    shifts = {}
    out = []
    for n, p in enumerate(rest_points):
        lock = owners[n]
        if lock < 0:
            out.append(p)
            continue
        t = round(ats[n], 3)
        key = (lock, t)
        if key not in shifts:
            now, rest = spline(guides_now[lock], t), spline(guides_rest[lock], t)
            shifts[key] = (now[0] - rest[0], now[1] - rest[1], now[2] - rest[2])
        d = shifts[key]
        out.append([p[0] + d[0], p[1] + d[1], p[2] + d[2]])
    return out


# ------------------------------------------------------------------ physics

def apply(m, p):
    """m = (rotation rows 3x3, translation) from head rest space to the world."""
    r, t = m
    return [r[i][0] * p[0] + r[i][1] * p[1] + r[i][2] * p[2] + t[i] for i in range(3)]


def invert(m):
    r, t = m
    rt = [[r[j][i] for j in range(3)] for i in range(3)]
    return rt, [-(rt[i][0] * t[0] + rt[i][1] * t[1] + rt[i][2] * t[2]) for i in range(3)]


def shoulders(p, margin=0.02):
    """Push a world point above the torso (a block 0.5 wide, 0.26 deep, up to z 1.35)."""
    if abs(p[0]) < 0.25 + margin and abs(p[1]) < 0.127 + margin and LOW - 0.3 < p[2] < LOW + margin:
        gaps = [(LOW + margin - p[2], 2, LOW + margin), (0.127 + margin - p[1], 1, 0.127 + margin),
                (p[1] + 0.127 + margin, 1, -0.127 - margin)]
        _, axis, value = min(gaps)
        out = list(p)
        out[axis] = value
        return out
    return p


def step(points, previous, rest_world, lengths, stiff, margin, head, dt, damping, gravity):
    """One position-based step. The root is held on the head; returns the new points."""
    new = [list(rest_world[0])]
    for i in range(1, len(points)):
        move = mul(sub(points[i], previous[i]), damping)
        p = add(add(points[i], move), [0.0, 0.0, -GRAVITY * gravity * dt * dt])
        pull = stiff * (1.0 - 0.55 * i / len(points))                     # stiffer near the root
        p = add(p, mul(sub(rest_world[i], p), pull))
        new.append(p)
    back = invert(head)
    for _ in range(3):
        for i in range(1, len(new)):
            gap = sub(new[i], new[i - 1])
            d = length(gap)
            if d > 1e-9:
                new[i] = add(new[i - 1], mul(gap, lengths[i - 1] / d))
            local = outside_head(apply(back, new[i]), margin * 0.6)
            new[i] = shoulders(apply(head, local))
    return new


def simulate(item, heads, fps, substeps=4, damping=0.86, gravity=0.55, warm=30) -> list:
    """The strand's points in the world for every head pose in `heads` ((rotation, translation) per frame)."""
    if not heads:
        raise GroomError("no head poses")
    rest = item["points"]
    lengths = [length(sub(b, a)) for a, b in zip(rest, rest[1:])]
    first = [apply(heads[0], p) for p in rest]
    points, previous = [list(p) for p in first], [list(p) for p in first]
    dt = 1.0 / (fps * substeps)
    stiff = min(0.9, item["stiff"] * 4.0 / substeps)
    out = []
    for n, head in enumerate([heads[0]] * warm + list(heads)):
        before = heads[0] if n <= warm else heads[n - warm - 1]
        for s in range(1, substeps + 1):
            k = s / substeps
            mid = ([[before[0][i][j] + (head[0][i][j] - before[0][i][j]) * k for j in range(3)] for i in range(3)],
                   [before[1][i] + (head[1][i] - before[1][i]) * k for i in range(3)])
            target = [apply(mid, p) for p in rest]
            new = step(points, previous, target, lengths, stiff, item["margin"], mid, dt, damping, gravity)
            previous, points = points, new
        if n >= warm:
            out.append([list(p) for p in points])
    return out


def settle(item, head, steps=60) -> list:
    """The strand's resting shape in the world for a head held at one pose."""
    return simulate(item, [head] * 1, 30, substeps=2, damping=0.6, gravity=0.8, warm=steps)[0]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.groom")
    sub_ = ap.add_subparsers(dest="command", required=True)
    sub_.add_parser("styles")
    d = sub_.add_parser("demo")
    d.add_argument("--character", required=True)
    d.add_argument("--out", required=True, help="a new folder under renders\\")
    d.add_argument("--frames", type=int, default=60)
    pt = sub_.add_parser("portrait")
    pt.add_argument("--character", required=True)
    pt.add_argument("--out", required=True, help="a new folder under renders\\")
    args = ap.parse_args(argv)
    if args.command == "styles":
        for name in STYLES:
            made, guides = hairs(name)
            print(f"{name:<10} {len(made)} hairs in {len(guides)} locks")
        return 0
    from . import blender_run, cast, paths
    out = Path(args.out).resolve()
    if (paths.repo_root() / "renders").resolve() not in out.parents or out.exists():
        print("groom: --out is a new folder under renders\\", file=sys.stderr)
        return 2
    script = Path(__file__).resolve().parent / "blender" / "groom_mesh.py"
    extra = ["--mode", "portrait"] if args.command == "portrait" else ["--frames", args.frames]
    result = blender_run.run(script, ["--blend", cast.file_of(args.character), "--out", out, *extra], timeout=3600)
    if not result.ok or not any(out.glob("*.png")):
        print(f"groom: Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}", file=sys.stderr)
        return 2
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
