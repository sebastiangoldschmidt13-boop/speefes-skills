"""Natural scatter: points that are never closer than a radius, with a density and an allowed-area rule.

Pure numpy, no Blender (tested in bfs\\tests\\test_scatter.py). Trees, logs, twigs and leaves are put where these points
are, so nothing overlaps and nothing sits in a regular pattern.

    poisson(rect, radius, seed, accept=None, radius_fn=None)      Bridson disc sampling, optional local spacing
    jitter_scale(n, seed, low, high)                              a size for each point
    yaw_angles(n, seed)                                           a random turn for each point
"""

import math

import numpy as np


def poisson(rect, radius, seed=0, accept=None, radius_fn=None, k=24, max_points=200000):
    """Points (N, 2) in rect = (x0, x1, y0, y1), each at least `radius` from all others.

    accept(x, y) -> bool tells where points may stand (called one point at a time).
    radius_fn(x, y) -> a multiplier (1 or more) for the spacing at that place: 2 gives half as dense a patch.
    Two points p, q are at least radius * max(m(p), m(q)) apart."""
    x0, x1, y0, y1 = rect
    rng = np.random.default_rng(seed)
    cell = radius / math.sqrt(2.0)
    nx, ny = int(math.ceil((x1 - x0) / cell)) + 1, int(math.ceil((y1 - y0) / cell)) + 1
    grid = {}
    mult = (lambda x, y: 1.0) if radius_fn is None else radius_fn
    points, ms = [], []
    top = 1.0

    def cell_of(x, y):
        return int((x - x0) / cell), int((y - y0) / cell)

    def ok(x, y, m):
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            return False
        if accept is not None and not accept(x, y):
            return False
        cx, cy = cell_of(x, y)
        reach = int(math.ceil(radius * max(m, top) * 1.0 / cell)) + 1
        for i in range(max(0, cx - reach), min(nx, cx + reach + 1)):
            for j in range(max(0, cy - reach), min(ny, cy + reach + 1)):
                for q in grid.get((i, j), ()):
                    qx, qy = points[q]
                    need = radius * max(m, ms[q])
                    if (qx - x) ** 2 + (qy - y) ** 2 < need * need:
                        return False
        return True

    def add(x, y, m):
        nonlocal top
        points.append((x, y))
        ms.append(m)
        top = max(top, m)
        grid.setdefault(cell_of(x, y), []).append(len(points) - 1)
        return len(points) - 1

    def seed_point(tries):
        for _ in range(tries):
            x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
            m = mult(x, y)
            if ok(x, y, m):
                return add(x, y, m)
        return None

    first = seed_point(200)
    if first is None:
        return np.zeros((0, 2))
    active = [first]
    while len(points) < max_points:
        while active and len(points) < max_points:
            i = active[int(rng.integers(len(active)))]
            px, py = points[i]
            base = radius * max(ms[i], 1.0)
            for _ in range(k):
                r = rng.uniform(base, 2 * base)
                a = rng.uniform(0, 2 * math.pi)
                x, y = px + r * math.cos(a), py + r * math.sin(a)
                m = mult(x, y)
                if ok(x, y, m):
                    active.append(add(x, y, m))
                    break
            else:
                active.remove(i)
        # where the spacing changes, a patch can be out of reach of every point: look for new starts across the area
        if len(points) >= max_points:
            break
        again = seed_point(1500)
        if again is None:
            break
        active = [again]
    return np.array(points, dtype=float).reshape(-1, 2)


def jitter_scale(n, seed, low=0.8, high=1.25):
    return np.random.default_rng(seed).uniform(low, high, n)


def yaw_angles(n, seed):
    """n turns in radians, 0 to 2 pi."""
    return np.random.default_rng(seed).uniform(0.0, 2 * math.pi, n)


def nearest_distance(points):
    """For each point, the distance to its nearest neighbour (brute force, for tests and checks)."""
    p = np.asarray(points, dtype=float)
    if len(p) < 2:
        return np.full(len(p), np.inf)
    d = np.hypot(p[:, None, 0] - p[None, :, 0], p[:, None, 1] - p[None, :, 1])
    np.fill_diagonal(d, np.inf)
    return d.min(axis=1)
