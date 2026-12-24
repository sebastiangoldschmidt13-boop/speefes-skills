"""A forest valley as a height field: a bank on each side, a flat working track on the floor, ruts and tread marks.

Pure numpy, no Blender (tested in bfs\\tests\\test_terrainfield.py). Axes as in the photoreal scenes: x to the right, y
forward up the valley, z up; metres. The Blender side (projects\\FRST\\scripts, later bfs\\blender\\) builds a mesh from
`grid()` and `height()`.

    height(x, y, params)            ground height at points (arrays of any shape)
    grid(x0, x1, y0, y1, step)      (xs, ys, zs) of a rectangle, for a mesh
    track_center(y)                 where the track runs
    tread_imprint(x, y, tracks)     extra depth of a machine's chevron track marks, to add on the near ground

Everything is a function of a seed, so the same numbers give the same valley. The numbers in PARAMS are our starting
values fitted by eye to one photo; change them in a copy, do not edit them in place.
"""

import functools
import math

import numpy as np

PARAMS = {
    "seed": 11,
    "slope_long": 0.055,        # the floor climbs this much per metre up the valley
    "floor_half_width": 7.0,    # at y = 0
    "floor_narrowing": 0.045,   # per metre up the valley
    "floor_min": 3.0,
    "bank_left": 0.62,          # rise per metre across the bank (0.62 is about 32 degrees)
    "bank_right": 0.75,
    "bank_curve": 1.12,         # >1: the bank gets steeper as it climbs
    "bank_max": 55.0,           # the valley sides stop rising at this height above the floor
    "bend_amp": 3.0,            # the valley wanders this far to either side
    "bend_len": 55.0,
    "noise_amp": 1.1,
    "track_half_width": 2.3,
    "track_blend": 2.2,
    "track_offset": 1.0,        # the track runs this far to the right of the valley line at y = 0
    "track_drift": 0.05,        # and drifts right by this much per metre
    "rut_gauge": 1.8,           # distance between the two ruts of a machine
    "rut_depth": 0.07,
}

_LATTICE = 256


@functools.lru_cache(maxsize=64)
def _lattice(seed):
    return np.random.default_rng(seed).random((_LATTICE, _LATTICE)).astype(np.float64)


def _smooth(t):
    return t * t * (3.0 - 2.0 * t)


def value_noise(x, y, seed=0):
    """Smooth noise in 0..1 at points x, y (arrays): bilinear on a random lattice, smoothstep weights."""
    lat = _lattice(seed)
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = _smooth(x - x0), _smooth(y - y0)
    i0, j0 = x0.astype(int) % _LATTICE, y0.astype(int) % _LATTICE
    i1, j1 = (i0 + 1) % _LATTICE, (j0 + 1) % _LATTICE
    top = lat[j0, i0] * (1 - fx) + lat[j0, i1] * fx
    bottom = lat[j1, i0] * (1 - fx) + lat[j1, i1] * fx
    return top * (1 - fy) + bottom * fy


def fbm(x, y, seed=0, octaves=5, base=0.05, gain=0.5):
    """Fractal noise, centred on zero (about -0.5..0.5 times the sum of the octave weights)."""
    total, amp, freq = np.zeros(np.broadcast(x, y).shape), 1.0, base
    for o in range(octaves):
        total = total + amp * (value_noise(np.asarray(x) * freq, np.asarray(y) * freq, seed + 17 * o) - 0.5)
        amp *= gain
        freq *= 2.0
    return total


def valley_center(y, p=PARAMS):
    y = np.asarray(y, dtype=np.float64)
    return p["bend_amp"] * np.sin(y / p["bend_len"] * 2 * math.pi / 3.0) - 0.4 * p["bend_amp"]


def track_center(y, p=PARAMS):
    y = np.asarray(y, dtype=np.float64)
    return valley_center(y, p) + p["track_offset"] + p["track_drift"] * y


def floor_height(y, p=PARAMS):
    return p["slope_long"] * np.asarray(y, dtype=np.float64)


def floor_half_width(y, p=PARAMS):
    return np.maximum(p["floor_half_width"] - p["floor_narrowing"] * np.asarray(y, dtype=np.float64), p["floor_min"])


def valley_height(x, y, p=PARAMS):
    """The valley without the track: floor, two banks and noise."""
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    d = x - valley_center(y, p)
    w = floor_half_width(y, p)
    out = np.maximum(np.abs(d) - w, 0.0)
    rate = np.where(d < 0, p["bank_left"], p["bank_right"])
    bank = np.minimum(rate * out ** p["bank_curve"], p["bank_max"])
    n = fbm(x, y, p["seed"], octaves=5, base=0.07) * p["noise_amp"] * (0.25 + np.minimum(out / 6.0, 1.0))
    return floor_height(y, p) + bank + n


def track_mask(x, y, p=PARAMS):
    """1 on the track, 0 off it, a soft edge between."""
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    off = np.abs(x - track_center(y, p))
    t = np.clip((p["track_half_width"] + p["track_blend"] - off) / p["track_blend"], 0.0, 1.0)
    return _smooth(t)


def rut_depth(x, y, p=PARAMS):
    """How deep the two ruts of a machine's wheel line cut into the track (metres, 0 or more)."""
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    c = track_center(y, p)
    out = np.zeros(np.broadcast(x, y).shape)
    for side in (-0.5, 0.5):
        d = x - (c + side * p["rut_gauge"])
        out = out + p["rut_depth"] * np.exp(-(d / 0.28) ** 2) * (0.6 + 0.8 * value_noise(y * 0.35, np.full_like(y, side * 9.0), p["seed"] + 3))
    return out


def height(x, y, p=PARAMS):
    """The ground: the valley, flattened to a track where the mask is 1, with ruts and a little fine noise."""
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    m = track_mask(x, y, p)
    track_z = floor_height(y, p) + 0.05 * fbm(x, y, p["seed"] + 5, octaves=3, base=0.4)
    z = valley_height(x, y, p) * (1 - m) + track_z * m
    return z - rut_depth(x, y, p) * m


def grid(x0, x1, y0, y1, step, p=PARAMS):
    """(xs, ys, zs): 2D arrays of a rectangle with `step` metres between points; zs is height()."""
    xs = np.arange(x0, x1 + 1e-9, step)
    ys = np.arange(y0, y1 + 1e-9, step)
    gx, gy = np.meshgrid(xs, ys)
    return gx, gy, height(gx, gy, p)


def tread_imprint(x, y, tracks, pad=0.09, width=0.42, depth=0.022):
    """Chevron tread marks of a machine, as extra depth (metres, 0 or more), for points x, y.

    tracks: list of ((x0, y0), (x1, y1)) centre lines of each track (the machine drove along them).
    The imprint is a trough across the width of the track with a V-shaped ridge every `pad` metres along it."""
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    out = np.zeros(np.broadcast(x, y).shape)
    for (ax, ay), (bx, by) in tracks:
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        ux, uy = dx / length, dy / length
        s = (x - ax) * ux + (y - ay) * uy           # along the track
        v = -(x - ax) * uy + (y - ay) * ux          # across it
        inside = (s >= 0) & (s <= length) & (np.abs(v) <= width / 2)
        phase = ((s + 1.6 * np.abs(v)) / pad) % 1.0      # a V: the ridge line leans back towards the edges
        ridge = np.where(phase < 0.5, 1.0, 0.0)
        edge = np.clip((width / 2 - np.abs(v)) / 0.03, 0.0, 1.0)
        ends = np.clip(np.minimum(s, length - s) / 0.15, 0.0, 1.0)
        out = np.maximum(out, np.where(inside, depth * (0.55 + 0.45 * (1 - ridge)) * edge * ends, 0.0))
    return out


def ray_hit(origin, direction, p=PARAMS, t_max=300.0, step=0.5):
    """Where a ray first goes below the ground, as a point (3,), or None. Used to put things on the ground at a picture pixel."""
    o = np.asarray(origin, dtype=np.float64)
    d = np.asarray(direction, dtype=np.float64)
    d = d / np.linalg.norm(d)
    ts = np.arange(step, t_max, step)
    pts = o[None, :] + ts[:, None] * d[None, :]
    below = np.nonzero(pts[:, 2] - height(pts[:, 0], pts[:, 1], p) <= 0.0)[0]
    if not len(below):
        return None
    i = int(below[0])
    lo, hi = (float(ts[i - 1]) if i > 0 else 0.0), float(ts[i])
    for _ in range(48):
        mid = 0.5 * (lo + hi)
        q = o + mid * d
        if q[2] - float(height(q[0], q[1], p)) > 0.0:
            lo = mid
        else:
            hi = mid
    return o + hi * d


def slope_degrees(x, y, p=PARAMS, h=0.25):
    """Steepness of the ground in degrees at points x, y."""
    dzdx = (height(x + h, y, p) - height(x - h, y, p)) / (2 * h)
    dzdy = (height(x, y + h, p) - height(x, y - h, p)) / (2 * h)
    return np.degrees(np.arctan(np.hypot(dzdx, dzdy)))
