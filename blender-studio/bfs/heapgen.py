"""A heap of cut branches as numbers: crooked sticks with side twigs, stacked into a mound. Pure numpy, no Blender.

    heap_segments(centre, half_axes, yaw_deg, height, count, seed, ground_fn, ...)  -> dict of segment arrays

Returns {"start" (N,3), "end" (N,3), "r0" (N,), "r1" (N,), "sides" (N,)}: tapered tubes that a mesh builder turns into
geometry (projects\\FRST\\scripts\\frst_detail2.brush_heap does it for Blender). The shape follows what a brush pile is:

    - the heap is an ellipse on the ground (centre, half axes a and b, turned by yaw) whose height falls from `height`
      in the middle to zero at the rim, as (1 - r^2) ** 0.55;
    - each stick is placed at a random depth inside the heap, mostly in the lower and middle part, thinner and fewer near
      the rim; it is a crooked stem (every segment turns a little from the last) with side twigs on alternate sides and
      twiglets on the twigs, all thicker where they leave the stem;
    - sticks were thrown off the track side by side, so their headings cluster round `along_deg` with a wide spread;
    - nothing goes below the ground (ground_fn(x, y) gives its height).

The numbers are fitted by eye to one photo of a cut-brush pile (about 1.2 m high, 8 m wide).
"""

import math

import numpy as np


def crooked(rng, start, direction, length, segs, wobble, flat=0.85):
    """Points of a crooked stick: the heading takes a small random turn at every segment; flat < 1 flattens the vertical part."""
    pts = [np.asarray(start, float)]
    d = np.asarray(direction, float)
    d = d / np.linalg.norm(d)
    step = length / segs
    for _ in range(segs):
        d = d + rng.normal(0, wobble, 3)
        d[2] *= flat
        d /= np.linalg.norm(d)
        pts.append(pts[-1] + d * step * rng.uniform(0.8, 1.2))
    return np.array(pts)


def heap_height(x, y, centre, half_axes, yaw_deg, height):
    """The height of the heap's surface above the ground at (x, y): zero outside the ellipse."""
    cyaw, syaw = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    u = ((x - centre[0]) * cyaw + (y - centre[1]) * syaw) / half_axes[0]
    v = (-(x - centre[0]) * syaw + (y - centre[1]) * cyaw) / half_axes[1]
    q = np.clip(1.0 - (u * u + v * v), 0.0, 1.0)
    return height * q ** 0.55


def heap_segments(centre, half_axes, yaw_deg, height, count, seed, ground_fn, len_range=(0.9, 4.2), along_deg=None,
                  sides_main=5, sides_twig=3, twig_chance=0.8, spread=0.8, settle=True, cell=0.06, max_tilt_deg=35.0):
    """The tubes of a brush heap. `count` is the number of main sticks (each brings its twigs).
    settle=True drops each stick (with its twigs, as one rigid piece) onto the heap so far with bfs.settle: it comes to rest on the
    highest sticks beneath it with its lowest-energy tilt, nothing floats and nothing sinks into another stick, and a stick is only
    dropped where the heap has not yet reached its target height. settle=False places sticks at random depths inside the heap."""
    if count < 0 or height <= 0 or min(half_axes) <= 0 or len_range[0] <= 0 or len_range[0] > len_range[1]:
        raise ValueError("a heap needs count >= 0, positive height and half axes, and 0 < len_range[0] <= len_range[1]")
    rng = np.random.default_rng(seed)
    cx, cy = centre
    a, b = half_axes
    cyaw, syaw = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    S, E, R0, R1, SIDES = [], [], [], [], []
    cur = {"S": [], "E": [], "R0": [], "R1": [], "SIDES": []}                 # the stick being built (it settles as one piece)

    def add(pts, r_start, r_end, sides):
        n = len(pts) - 1
        rr = np.linspace(r_start, r_end, n + 1)
        cur["S"].append(pts[:-1]); cur["E"].append(pts[1:]); cur["R0"].append(rr[:-1]); cur["R1"].append(rr[1:]); cur["SIDES"].append(np.full(n, sides))

    hm = None
    if settle:
        from . import settle as st
        reach = max(a, b) + len_range[1]
        n = int(2 * reach / cell)
        hm = st.HeightMap.from_ground((cx - reach, cy - reach), (n, n), cell, ground_fn)

    def flush():
        """Settle the stick in `cur` (when asked) and move it into the heap's arrays."""
        if not cur["S"]:
            return
        s_, e_ = np.concatenate(cur["S"]), np.concatenate(cur["E"])
        r0_, r1_ = np.concatenate(cur["R0"]), np.concatenate(cur["R1"])
        if settle:
            n_stem = len(cur["S"][0])                                          # the stem is the first part added; twigs are soft and
            pts = np.concatenate([s_[:n_stem], e_[:n_stem]])                   # bend or snap on contact, so only the stem rests on things
            rad = np.concatenate([r0_[:n_stem], r1_[:n_stem]])
            move = st.settle_body(pts, rad, hm, max_tilt_deg)
            s_, e_ = st.apply_move(move, s_), st.apply_move(move, e_)
            hm.deposit(np.concatenate([s_[:n_stem], e_[:n_stem]]), rad)
            for arr in (s_, e_):                                               # a twig tip that hangs below the ground lies on it instead
                arr[:, 2] = np.maximum(arr[:, 2], hm.sample(arr[:, 0], arr[:, 1], ground=True) + 0.003)
        S.append(s_); E.append(e_); R0.append(r0_); R1.append(r1_); SIDES.append(np.concatenate(cur["SIDES"]))
        for k in cur:
            cur[k] = []

    placed = 0
    guard = 0
    while placed < count and guard < count * 200 + 1000:
        guard += 1
        u, v = rng.uniform(-1, 1, 2)
        if u * u + v * v > 1.0:
            continue
        x = cx + u * a * cyaw - v * b * syaw
        y = cy + u * a * syaw + v * b * cyaw
        h = float(heap_height(x, y, centre, half_axes, yaw_deg, height))
        if rng.random() > 0.25 + 0.75 * h / height:                       # fewer at the thin rim
            continue
        if settle:
            if float(hm.sample(x, y)) - float(hm.sample(x, y, ground=True)) >= h:        # the heap has reached its target here
                continue
            z = float(ground_fn(x, y))
        else:
            z = float(ground_fn(x, y)) + h * rng.uniform(0.15, 1.0) ** 0.5
        length = float(np.exp(rng.uniform(math.log(len_range[0]), math.log(len_range[1]))))
        r0 = float(np.clip((0.004 + 0.0075 * length * rng.uniform(0.7, 1.3)) * (1.0 if len_range[1] > 2 else 0.6), 0.004, 0.045))
        heading = (math.radians(along_deg) + rng.normal(0, spread)) if along_deg is not None else rng.uniform(0, 2 * math.pi)
        pitch = rng.normal(0.0, 0.08) if settle else rng.normal(0.12, 0.5)          # settled sticks are built lying; gravity gives the tilt
        d = np.array([math.cos(heading) * math.cos(pitch), math.sin(heading) * math.cos(pitch), math.sin(pitch)])
        start = np.array([x, y, z]) - d * length * 0.5
        segs = max(4, int(length / 0.22))
        stem = crooked(rng, start, d, length, segs, 0.16, flat=0.35 if settle else 0.85)
        stem[:, 2] = np.maximum(stem[:, 2], np.array([float(ground_fn(px, py)) for px, py in stem[:, :2]]) + r0)
        add(stem, r0, r0 * 0.25, sides_main if r0 > 0.012 else sides_twig)
        for k in range(1, segs):                                           # side twigs from the stem's nodes, on alternate sides
            if rng.random() > 1.0 - twig_chance * 0.25:
                continue
            tdir = stem[k] - stem[k - 1]
            tdir /= np.linalg.norm(tdir)
            side = np.cross(tdir, [0, 0, 1.0])
            side /= np.linalg.norm(side) + 1e-9
            sgn = 1 if k % 2 else -1
            ang = math.radians(rng.uniform(25, 60))
            td = tdir * math.cos(ang) + sgn * side * math.sin(ang) + np.array([0, 0, rng.normal(0.05, 0.25)])
            tl = length * rng.uniform(0.12, 0.35) * (1.0 - k / segs * 0.6)
            rt = r0 * (1 - k / segs) * 0.5 + 0.002
            twig = crooked(rng, stem[k], td, tl, max(2, int(tl / 0.12)), 0.25, flat=1.0)
            add(twig, rt, 0.0018, sides_twig)
            for j in range(1, len(twig) - 1):                              # twiglets on the twig
                if rng.random() > 0.5:
                    continue
                d2 = twig[j] - twig[j - 1]
                d2 /= np.linalg.norm(d2) + 1e-9
                s2 = np.cross(d2, [0, 0, 1.0])
                s2 /= np.linalg.norm(s2) + 1e-9
                d2 = d2 * 0.7 + s2 * rng.choice([-0.7, 0.7]) + np.array([0, 0, rng.normal(0.1, 0.3)])
                add(crooked(rng, twig[j], d2, tl * rng.uniform(0.2, 0.45), 2, 0.3, flat=1.0), 0.0022, 0.0012, sides_twig)
        flush()
        placed += 1
    if not S:
        z = np.zeros((0, 3))
        return {"start": z, "end": z.copy(), "r0": np.zeros(0), "r1": np.zeros(0), "sides": np.zeros(0, dtype=int), "sticks": 0}
    return {"start": np.concatenate(S), "end": np.concatenate(E), "r0": np.concatenate(R0), "r1": np.concatenate(R1),
            "sides": np.concatenate(SIDES).astype(int), "sticks": placed}


def summary(seg) -> dict:
    """Counts and extent of a heap: segments, sticks, the highest point and the footprint."""
    if not len(seg["start"]):
        return {"segments": 0, "sticks": 0}
    pts = np.concatenate([seg["start"], seg["end"]])
    return {"segments": int(len(seg["start"])), "sticks": int(seg["sticks"]), "top_z": float(pts[:, 2].max()),
            "x_range": [float(pts[:, 0].min()), float(pts[:, 0].max())], "y_range": [float(pts[:, 1].min()), float(pts[:, 1].max())]}
