"""Bare deciduous trees as a skeleton of tapering segments: trunk, limbs, branches, twigs. Our own code, seeded.

Pure numpy, no Blender (tested in bfs\\tests\\test_treegen.py). A tree is a dict of arrays, one row for each segment:

    start (N, 3), end (N, 3)     the two ends (z up, the foot at the origin), metres
    r0 (N,), r1 (N,)             radius at each end, metres (the tree tapers: r1 <= r0)
    order (N,)                   0 trunk, 1 limb, 2 branch, 3 twig, 4 fine twig
    parent (N,)                  index of the segment this one grows from (-1 for the first)

    grow(seed, height, lod)      the skeleton of one tree
    bounds(tree)                 (min xyz, max xyz)
    summary(tree)                counts per order, height, spread, the widest radius

The shape is a beech or ash in winter: one straight-ish trunk, a crown from about half height up, limbs that leave steeply
and bend towards the light, thinner branches off every limb. The pipe rule sets the thickness: children are thinner than
the limb they leave. lod 0 is full detail; 1 and 2 keep fewer orders and longer segments for trees far away in haze.
The numbers are our starting values, fitted by eye to one photo.
"""

import math

import numpy as np

ORDERS = {0: "trunk", 1: "limb", 2: "branch", 3: "twig", 4: "fine twig"}
MAX_SEGMENTS = 2400

LOD = {  # max order, segment length scale, child chance scale
    0: (4, 1.0, 1.0),
    1: (3, 1.6, 0.8),
    2: (2, 2.6, 0.7),
}


def _unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else np.array([0.0, 0.0, 1.0])


def _perp(d, rng):
    """A random unit vector at right angles to d."""
    a = rng.normal(size=3)
    a -= a.dot(d) * d
    return _unit(a)


def _rotate(d, axis, angle):
    """Rotate d about the unit vector `axis` by `angle` (Rodrigues)."""
    c, s = math.cos(angle), math.sin(angle)
    return d * c + np.cross(axis, d) * s + axis * axis.dot(d) * (1 - c)


def grow(seed=0, height=22.0, lod=0, trunk_radius=None, crown_start=0.42, max_segments=MAX_SEGMENTS, crook=0.0, lean_deg=0.0, lean_dir=0.0, kinks=0, thick=1.0):
    """The skeleton of one tree. height: metres from foot to top; lod 0, 1 or 2 (see the module doc).

    Character (all off by default, so a tree grown without them is exactly as before):
        crook     0..1  how crooked the trunk is: wider sway, slow bends in two directions, rougher heading
        lean_deg        the whole trunk leans this many degrees towards lean_dir (radians from +x), and straightens a little as it rises
        kinks           that many sudden bends (5 to 12 degrees, more with crook) at random heights in the lower four fifths
        thick           multiplies the radius of limbs and branches (a bare tree's limbs look thin when 1.0 is too light for the picture)
    Real trunks in a forest are not plumb: they lean to the light, bend where a neighbour once crowded them and kink where a limb died."""
    rng = np.random.default_rng(seed)
    max_order, seg_scale, chance = LOD[lod]
    r_trunk = trunk_radius if trunk_radius is not None else 0.0115 * height * rng.uniform(0.85, 1.2)
    seg = {"s": [], "e": [], "r0": [], "r1": [], "o": [], "p": []}
    todo = []                                    # branches still to grow: (start, direction, length, radius, order, parent)

    def add(a, b, ra, rb, order, parent):
        if len(seg["s"]) >= max_segments:
            return -1
        seg["s"].append(a)
        seg["e"].append(b)
        seg["r0"].append(ra)
        seg["r1"].append(rb)
        seg["o"].append(order)
        seg["p"].append(parent)
        return len(seg["s"]) - 1

    # ---- trunk: a leader that sways a little and tapers to a thin top
    z0 = crown_start * height
    pos = np.zeros(3)
    d = _unit(np.array([rng.normal(0, 0.07), rng.normal(0, 0.07), 1.0]))          # the foot is rarely plumb
    step = 1.3 * seg_scale
    n = max(4, int(height / step))
    sway = np.array([rng.normal(0, 0.011), rng.normal(0, 0.011), 0.0])
    turn = rng.uniform(-0.35, 0.35)
    if crook > 0 or lean_deg or kinks:                                       # the character draws come from their own stream: the main one is untouched
        r2 = np.random.default_rng(seed + 9001)
        ph = r2.uniform(0, 2 * math.pi, 2)
        fr = r2.uniform(0.8, 2.2, 2)
        kink_at = sorted(int(v) for v in r2.integers(1, max(2, int(0.8 * max(4, int(height / (1.3 * seg_scale))))), size=int(kinks))) if kinks else []
        kink_axes = [_perp(np.array([0.0, 0.0, 1.0]), r2) for _ in kink_at]
        kink_ang = [math.radians(r2.uniform(5, 12) * (1 + crook)) * r2.choice([-1, 1]) for _ in kink_at]
        sway = sway * (1.0 + 5.0 * crook)
        if lean_deg:
            lt = math.radians(lean_deg)
            d = _unit(d + np.array([math.sin(lt) * math.cos(lean_dir), math.sin(lt) * math.sin(lean_dir), 0.0]) * 1.0 + np.array([0, 0, math.cos(lt) - 1.0]))                                                # the sway slowly changes direction: a curved trunk
    fork_at = rng.uniform(0.5, 0.68) if rng.random() < 0.55 else None            # many beeches split into two leaders
    last = -1
    nodes = []
    for i in range(n):
        t0, t1 = i / n, (i + 1) / n
        flare = 1.0 + 0.35 * max(0.0, 1.0 - t0 * 12.0)                               # the foot widens at the ground
        ra = r_trunk * (1 - 0.75 * t0 ** 1.1) * flare
        rb = r_trunk * (1 - 0.75 * t1 ** 1.1) * (1.0 + 0.35 * max(0.0, 1.0 - t1 * 12.0))
        sway = _rotate(sway, np.array([0.0, 0.0, 1.0]), turn * 0.25)
        d = _unit(d + sway + rng.normal(0, 0.02, 3))
        if crook > 0 or lean_deg or kinks:
            bend = crook * 0.05 * np.array([math.sin(2 * math.pi * fr[0] * t0 + ph[0]), math.sin(2 * math.pi * fr[1] * t0 + ph[1]), 0.0])
            d = _unit(d + bend + (r2.normal(0, 0.02 * 4 * crook, 3) if crook else 0.0))
            if lean_deg:
                d = _unit(d + np.array([0.0, 0.0, 0.004]))                    # slowly straightens towards the light
            for ki, (kk, ax, an) in enumerate(zip(kink_at, kink_axes, kink_ang)):
                if i == kk:
                    d = _unit(_rotate(d, ax, an))
        nxt = pos + d * (height / n)
        last = add(pos.copy(), nxt, ra, max(rb, 0.012), 0, last)
        nodes.append((nxt.copy(), d.copy(), rb, last, t1))
        if fork_at is not None and t0 < fork_at <= t1 and max_order >= 1:               # the second leader
            side = _perp(d, rng)
            lead = _unit(d + side * math.tan(math.radians(rng.uniform(16, 30))))
            todo.append((nxt.copy(), lead, height * rng.uniform(0.32, 0.5), max(rb * 0.8, 0.03), 1, last))
        pos = nxt
    # ---- limbs off the crown part of the trunk (the golden angle spreads them round)
    az = rng.uniform(0, 2 * math.pi)
    spacing = 0.55 / max(0.6, chance)
    z = z0
    while z < height * 0.97 and len(seg["s"]) < max_segments:
        k = min(len(nodes) - 1, int(z / height * n))
        p, dtrunk, rt, parent, _ = nodes[k]
        u = (z - z0) / max(height - z0, 1e-6)                       # 0 at the lowest limb, 1 at the top
        az += 2.399963 + rng.normal(0, 0.25)
        out = np.array([math.cos(az), math.sin(az), 0.0])
        angle = math.radians(rng.uniform(32, 58) * (1.0 - 0.45 * u) + 8)        # leave steeper higher up
        dirv = _unit(out * math.sin(angle) + np.array([0, 0, math.cos(angle)]))
        length = height * 0.43 * (1 - u) ** 0.55 * rng.uniform(0.7, 1.2) + 0.9
        todo.append((p, dirv, length, max(rt * rng.uniform(0.30, 0.42), 0.02) * thick, 1, parent))
        z += spacing * rng.uniform(0.7, 1.4) * (0.7 + 0.6 * u)
    # a few low side shoots on the clear trunk
    # ---- limbs and everything off them, grown breadth first so the segment cap thins the finest twigs first
    queue = sorted(todo, key=lambda t: t[4])
    qi = 0
    while qi < len(queue) and len(seg["s"]) < max_segments:
        start, dirv, length, radius, order, parent = queue[qi]
        qi += 1
        step = max(0.18, (0.55 if order <= 1 else 0.38 if order == 2 else 0.28) * seg_scale)
        n = max(2, int(length / step))
        pos, d, last = start.copy(), dirv.copy(), parent
        droop = 0.05 if order <= 1 else 0.10
        light = 0.10 if order <= 1 else 0.06
        for i in range(n):
            t0, t1 = i / n, (i + 1) / n
            ra = radius * (1 - 0.86 * t0)
            rb = radius * (1 - 0.86 * t1)
            d = _unit(d + rng.normal(0, 0.10 + 0.05 * order, 3) + np.array([0, 0, light * (1 - t0) - droop * t0]))
            nxt = pos + d * (length / n)
            last = add(pos.copy(), nxt, max(ra, 0.0035), max(rb, 0.0025), order, last)
            if last < 0:
                break
            if order < max_order and 0.18 < t1 < 0.97 and radius > 0.006:
                if rng.random() < (0.68 if order <= 2 else 0.52) * chance:
                    axis = _unit(d)
                    c = _rotate(_perp(axis, rng), axis, rng.uniform(0, 2 * math.pi))
                    ang = math.radians(rng.uniform(28, 62))
                    cd = _unit(axis * math.cos(ang) + c * math.sin(ang))
                    queue.append((nxt.copy(), cd, length * rng.uniform(0.28, 0.5) * (1 - t1 * 0.5) + 0.12,
                                  max(radius * rng.uniform(0.35, 0.6) * (thick if order < 2 else 1.0), 0.0035), order + 1, last))
            pos = nxt
    tree = {"start": np.array(seg["s"], dtype=float).reshape(-1, 3), "end": np.array(seg["e"], dtype=float).reshape(-1, 3),
            "r0": np.array(seg["r0"], dtype=float), "r1": np.array(seg["r1"], dtype=float),
            "order": np.array(seg["o"], dtype=int), "parent": np.array(seg["p"], dtype=int)}
    return tree


def sapling(seed=0, height=6.0):
    """A thin young tree: a slim stem with a few short limbs (many of these stand between the big trees)."""
    return grow(seed, height=height, lod=0, trunk_radius=0.0125 * height, crown_start=0.45, max_segments=420)


def trunk_stats(tree) -> dict:
    """How straight the trunk is: sinuosity (path length / straight distance, 1.0 is a ruler), the largest sideways distance from the straight
    line between its ends (metres), the lean of that line from vertical (degrees), the number of kinks (successive segments turning more
    than 4 degrees) and the sharpest turn. The trunk is the order-0 chain."""
    idx = np.nonzero(tree["order"] == 0)[0]
    a, b = tree["start"][idx], tree["end"][idx]
    pts = np.concatenate([a[:1], b])
    chord = pts[-1] - pts[0]
    clen = float(np.linalg.norm(chord))
    path = float(np.linalg.norm(b - a, axis=1).sum())
    u = chord / max(clen, 1e-12)
    rel = pts - pts[0]
    dev = np.linalg.norm(rel - np.outer(rel @ u, u), axis=1)
    dirs = (b - a) / np.maximum(np.linalg.norm(b - a, axis=1, keepdims=True), 1e-12)
    turns = np.degrees(np.arccos(np.clip((dirs[:-1] * dirs[1:]).sum(axis=1), -1, 1))) if len(dirs) > 1 else np.zeros(1)
    return {"sinuosity": path / max(clen, 1e-12), "max_deviation_m": float(dev.max()), "lean_deg": float(np.degrees(np.arccos(np.clip(u[2], -1, 1)))),
            "kinks": int((turns > 4.0).sum()), "sharpest_turn_deg": float(turns.max())}


def bounds(tree):
    pts = np.concatenate([tree["start"], tree["end"]], axis=0)
    return pts.min(axis=0), pts.max(axis=0)


def summary(tree) -> dict:
    lo, hi = bounds(tree)
    counts = {ORDERS[o]: int((tree["order"] == o).sum()) for o in sorted(set(tree["order"].tolist()))}
    return {"segments": int(len(tree["start"])), "by_order": counts, "height": float(hi[2]), "spread": float(max(hi[0] - lo[0], hi[1] - lo[1])),
            "widest_radius": float(tree["r0"].max())}


def merge(trees, offsets=None):
    """One skeleton from several (each shifted by its offset): for pile of branches."""
    out = {k: [] for k in ("start", "end", "r0", "r1", "order", "parent")}
    base = 0
    for i, t in enumerate(trees):
        off = np.zeros(3) if offsets is None else np.asarray(offsets[i], dtype=float)
        out["start"].append(t["start"] + off)
        out["end"].append(t["end"] + off)
        out["r0"].append(t["r0"])
        out["r1"].append(t["r1"])
        out["order"].append(t["order"])
        out["parent"].append(np.where(t["parent"] >= 0, t["parent"] + base, -1))
        base += len(t["start"])
    return {k: np.concatenate(v) for k, v in out.items()}


def branch_pile(seed, count, length=(1.5, 5.0), radius=(0.012, 0.035)):
    """Skeletons of cut branches (a limb with its twigs), each lying along +x from the origin, ready to be placed.
    Returns a list of trees; the caller rotates and drops them."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(count):
        L = rng.uniform(*length)
        r = rng.uniform(*radius)
        t = grow(seed * 1000 + i, height=L, lod=1, trunk_radius=r, crown_start=0.0, max_segments=120)
        # a grown tree stands along +z; lay it along +x
        for key in ("start", "end"):
            a = t[key]
            t[key] = np.stack([a[:, 2], a[:, 1], -a[:, 0]], axis=1)
        out.append(t)
    return out
