"""Gravity for things that lie on the ground: sticks, logs and branches come to rest on the surface and on each other. Pure numpy.

    hm = HeightMap.from_ground((x0, y0), (nx, ny), cell, ground_fn)      the surface things land on (ground, then what is already there)
    move = settle_body(points, radii, hm, max_tilt_deg=35)               where one rigid body comes to rest
    hm.deposit(moved_points, radii)                                      it is now part of the surface for the next body

A body is a set of points (a stick, with its twigs) that moves as one piece: it is turned about the horizontal axis across it by
an angle within a limit (the repose limit: a stick does not stand on end), then lowered until its lowest point touches the surface.
Of all the tilts the one with the LOWEST CENTRE OF MASS wins: that is the stable rest, the way a stick laid across a step comes to
lean on it instead of balancing flat on top. No point ends below the surface (clearance zero or more), and bodies dropped one after
another build a heap whose shape comes from the dropping, not from a formula: sticks rest on the highest sticks beneath them, gaps
stay under bridges, and the pile is thickest where most land.

The surface is a 2D height map, so a body cannot lie under another one (no caves) and rolling or sliding after the landing is not
modelled. For logs, branches and leaf litter that is the right level: they pile; they do not tumble.
"""

import math
from collections import namedtuple

import numpy as np

RigidMove = namedtuple("RigidMove", "centre axis angle dz tilt_deg energy contacts spread")


def apply_move(move: RigidMove, points) -> np.ndarray:
    """Apply a settle_body result to any points that belong to the same body (twigs, a mesh's vertices)."""
    p = np.asarray(points, float) - move.centre
    a = move.axis
    s = p[:, 0] * a[0] + p[:, 1] * a[1]                                   # along the tilt axis
    dz = p[:, 2]
    c, sn = math.cos(move.angle), math.sin(move.angle)
    s2 = c * s - sn * dz
    dz2 = sn * s + c * dz
    out = p.copy()
    out[:, 0] += (s2 - s) * a[0]
    out[:, 1] += (s2 - s) * a[1]
    out[:, 2] = dz2
    return out + move.centre + np.array([0.0, 0.0, move.dz])


class HeightMap:
    def __init__(self, x0, y0, cell, heights):
        self.x0, self.y0, self.cell = float(x0), float(y0), float(cell)
        self.h = np.asarray(heights, float).copy()
        self.ground = self.h.copy()

    @classmethod
    def from_ground(cls, origin, shape, cell, ground_fn):
        nx, ny = shape
        xs = origin[0] + np.arange(nx) * cell
        ys = origin[1] + np.arange(ny) * cell
        X, Y = np.meshgrid(xs, ys, indexing="xy")
        try:
            H = np.asarray(ground_fn(X, Y), float)
            if H.shape != X.shape:
                H = np.full(X.shape, float(H)) if H.ndim == 0 else np.vectorize(ground_fn)(X, Y)
        except (TypeError, ValueError):
            H = np.vectorize(ground_fn)(X, Y)
        return cls(origin[0], origin[1], cell, H)

    @property
    def shape(self):
        return self.h.shape[1], self.h.shape[0]

    def _index(self, x, y):
        fx = (np.asarray(x, float) - self.x0) / self.cell
        fy = (np.asarray(y, float) - self.y0) / self.cell
        return np.clip(fx, 0, self.h.shape[1] - 1.001), np.clip(fy, 0, self.h.shape[0] - 1.001)

    def sample(self, x, y, ground=False):
        """Bilinear height at (x, y); outside the map the nearest edge value."""
        H = self.ground if ground else self.h
        fx, fy = self._index(x, y)
        ix, iy = np.floor(fx).astype(int), np.floor(fy).astype(int)
        tx, ty = fx - ix, fy - iy
        return (H[iy, ix] * (1 - tx) * (1 - ty) + H[iy, ix + 1] * tx * (1 - ty) + H[iy + 1, ix] * (1 - tx) * ty + H[iy + 1, ix + 1] * tx * ty)

    def support(self, x, y, radius):
        """The highest surface within `radius` of each point (the body is not a point): the max of the centre and four neighbours."""
        r = np.asarray(radius, float)
        best = self.sample(x, y)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            best = np.maximum(best, self.sample(np.asarray(x) + dx * r, np.asarray(y) + dy * r))
        return best

    def deposit(self, points, radii, spacing=None):
        """Raise the surface to the top of a body: each point is a disc of its radius; the points are densified first so a long thin
        stick leaves a continuous ridge."""
        pts = np.asarray(points, float)
        rr = np.broadcast_to(np.asarray(radii, float), (len(pts),)).copy()
        step = spacing or self.cell * 0.6
        if len(pts) > 1:                                                   # densify along the order the points were given in
            seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
            keep = seg < 1.5                                                # a jump (from one twig to the next) is not a segment
            extra_p, extra_r = [], []
            for i in np.nonzero(keep & (seg > step))[0]:
                n = int(seg[i] / step)
                t = (np.arange(1, n) / n)[:, None]
                extra_p.append(pts[i] * (1 - t) + pts[i + 1] * t)
                extra_r.append(np.full(n - 1, (rr[i] + rr[i + 1]) / 2))
            if extra_p:
                pts = np.concatenate([pts] + extra_p)
                rr = np.concatenate([rr] + extra_r)
        top = pts[:, 2] + rr
        reach = np.maximum(1, np.ceil(rr / self.cell).astype(int))
        fx = np.round((pts[:, 0] - self.x0) / self.cell).astype(int)
        fy = np.round((pts[:, 1] - self.y0) / self.cell).astype(int)
        for x, y, t, k in zip(fx, fy, top, reach):
            y0, y1, x0, x1 = max(0, y - k), min(self.h.shape[0], y + k + 1), max(0, x - k), min(self.h.shape[1], x + k + 1)
            if y0 < y1 and x0 < x1:
                self.h[y0:y1, x0:x1] = np.maximum(self.h[y0:y1, x0:x1], t)


def settle_body(points, radii, hm: HeightMap, max_tilt_deg=35.0, tilt_steps=11) -> RigidMove:
    """Where one rigid body comes to rest on the height map: the tilt about the horizontal axis across it (within the limit) that gives
    the lowest centre of mass with no point below the surface. points (N, 3) in the pose the body was built in (any height: only its
    shape and where it is horizontally matter), radii (N,) or a number."""
    p = np.asarray(points, float)
    r = np.broadcast_to(np.asarray(radii, float), (len(p),))
    c = p.mean(axis=0)
    xy = p[:, :2] - c[:2]
    if len(p) > 1 and float(np.ptp(xy[:, 0]) + np.ptp(xy[:, 1])) > 1e-9:
        w, v = np.linalg.eigh(np.cov(xy.T) + np.eye(2) * 1e-12)
        a = v[:, int(np.argmax(w))]                                         # the long horizontal axis of the body
    else:
        a = np.array([1.0, 0.0])
    a = a / np.linalg.norm(a)
    def attempt(ang):
        move = RigidMove(c, a, ang, 0.0, math.degrees(ang), 0.0, 0, 0.0)
        q = apply_move(move, p)
        sup = hm.support(q[:, 0], q[:, 1], r)
        lift = float(np.max(sup + r - q[:, 2]))
        z = q[:, 2] + lift
        touching = (z - r - sup) < max(0.002, 0.25 * float(r.mean()))
        s_along = (q[:, 0] - c[0]) * a[0] + (q[:, 1] - c[1]) * a[1]
        spread = float(np.ptp(s_along[touching])) if touching.any() else 0.0           # how far apart its supports are: the stability base
        return RigidMove(c, a, ang, lift, math.degrees(ang), float(z.mean()), int(touching.sum()), spread)

    best = None
    for k in range(int(tilt_steps)):
        cand = attempt(math.radians(-max_tilt_deg + 2.0 * max_tilt_deg * k / max(tilt_steps - 1, 1)))
        if best is None or cand.energy < best.energy - 1e-12:
            best = cand
    # A body balanced on one support (a stick across another stick) has the same centre height tipped either way until an end touches
    # down: that is where it comes to rest, so tip it while the centre does not rise much, and keep the pose with the widest base of support.
    finalists = [best]
    for direction in (1.0, -1.0):
        ang = best.angle
        step = math.radians(0.5)
        last = best
        while abs(ang + direction * step) <= math.radians(max_tilt_deg) + 1e-12:
            nxt = attempt(ang + direction * step)
            if nxt.energy > best.energy + 0.4 * float(r.mean()):             # it may roll up a little over the support
                break
            ang, last = ang + direction * step, nxt
        finalists.append(last)
    return max(finalists, key=lambda m: (round(m.spread / 0.05), -abs(m.tilt_deg)))        # the widest base; the flatter pose on a tie


def drop_bodies(bodies, hm: HeightMap, max_tilt_deg=35.0, accept=None):
    """Drop bodies one after another: [(points, radii), ...] -> list of (moved points, move) in the same order; a body for which
    accept(points_moved) is False is skipped (None). Each placed body is deposited on the map before the next lands."""
    out = []
    for pts, rad in bodies:
        move = settle_body(pts, rad, hm, max_tilt_deg)
        moved = apply_move(move, pts)
        if accept is not None and not accept(moved):
            out.append(None)
            continue
        hm.deposit(moved, rad)
        out.append((moved, move))
    return out
