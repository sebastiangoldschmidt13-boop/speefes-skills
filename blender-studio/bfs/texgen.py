"""Seeded, tileable procedural textures: base colour, roughness and a tangent-space normal map. Our own code only.

Needs numpy alone (it also runs inside Blender, which ships numpy but not Pillow; PNGs are written with zlib).

Conventions
* Arrays are (rows, columns[, 3]); row 0 is the TOP of the image. u runs right, v runs down in the arrays.
* Every pattern is periodic by construction: integer lattice frequencies, integer brick and thread counts.
* The height field is 0..1 and `relief_mm` says how deep that is. The normal map comes from the height in real units
  (millimetres of relief over metres per texel), so it keeps its slope when the size changes.
* Normal maps follow OpenGL (what Blender expects): red = right, green = UP the image, blue = out of the surface.
* Base colour is sRGB encoded. Roughness is linear data.

A preset (data/texturing/*.json, schema bs.texture.v1) names a generator, its params, a size and tiles per metre.
Every value in the shipped presets is a house choice, to be judged by eye.

python -m bfs.texgen --preset <id|all> --out <new folder under projects\\> [--size 512] [--tiled]
"""

import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

SCHEMA = "bs.texture.v1"
SIZES = (256, 512, 1024, 2048)
REQUIRED = ("schema", "id", "generator", "seed", "size", "tiles_per_metre", "relief_mm", "basis")
CODE_ROOT = Path(__file__).resolve().parent.parent
PIXEL_BLOCKS = ("stone", "cobble", "planks", "dirt", "grass", "brick", "sand", "ore")
WEAVES = ("plain", "twill")


class TextureError(ValueError):
    pass


# ---- periodic building blocks -------------------------------------------------------------------

def _coords(n):
    c = (np.arange(n, dtype=np.float32) + 0.5) / n
    return np.meshgrid(c, c)


def _smooth(lo, hi, x):
    t = np.clip((x - lo) / (hi - lo), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _mix(a, b, t):
    a = np.asarray(a, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    return a + (b - a) * np.clip(t, 0.0, 1.0)[..., None]


def _rgb(c):
    return np.asarray(c, dtype=np.float32)


class _Field:
    """One texture being made: size, coordinates and a numbered stream of seeded random generators."""

    def __init__(self, n, seed):
        self.n = n
        self.seed = int(seed)
        self.calls = 0
        self.u, self.v = _coords(n)

    def rng(self, *extra):
        self.calls += 1
        return np.random.default_rng([self.seed, self.calls, *extra])

    def perlin(self, fx, fy, u=None, v=None, rng=None):
        """Gradient noise with an integer lattice (fx by fy cells per tile): periodic. About -1..1."""
        u = self.u if u is None else u
        v = self.v if v is None else v
        rng = self.rng() if rng is None else rng
        fx, fy = max(1, int(fx)), max(1, int(fy))
        ang = rng.random((fy, fx)).astype(np.float32) * np.float32(2 * np.pi)
        gx, gy = np.cos(ang), np.sin(ang)
        x, y = u * fx, v * fy
        x0, y0 = np.floor(x), np.floor(y)
        tx, ty = x - x0, y - y0
        i0 = x0.astype(np.int64) % fx
        j0 = y0.astype(np.int64) % fy
        i1, j1 = (i0 + 1) % fx, (j0 + 1) % fy
        n00 = gx[j0, i0] * tx + gy[j0, i0] * ty
        n10 = gx[j0, i1] * (tx - 1) + gy[j0, i1] * ty
        n01 = gx[j1, i0] * tx + gy[j1, i0] * (ty - 1)
        n11 = gx[j1, i1] * (tx - 1) + gy[j1, i1] * (ty - 1)
        sx = tx * tx * tx * (tx * (tx * 6 - 15) + 10)
        sy = ty * ty * ty * (ty * (ty * 6 - 15) + 10)
        a = n00 + (n10 - n00) * sx
        b = n01 + (n11 - n01) * sx
        return (a + (b - a) * sy) * np.float32(1.41421356)

    def fbm(self, fx, fy, octaves=4, gain=0.5, u=None, v=None):
        """Sum of octaves; octaves finer than two texels per cell are left out. About -1..1."""
        base = self.rng()
        key = int(base.integers(1 << 31))
        total = np.zeros((self.n, self.n), dtype=np.float32)
        weight, amp = 0.0, 1.0
        for o in range(octaves):
            ox, oy = fx << o, fy << o
            if o and max(ox, oy) > self.n // 2:
                break
            total += amp * self.perlin(ox, oy, u, v, np.random.default_rng([key, o]))
            weight += amp
            amp *= gain
        return total / np.float32(weight)

    def worley(self, cells, u=None, v=None):
        """Periodic cell noise: (distance to nearest point, to second nearest, random 0..1 id of the nearest)."""
        u = self.u if u is None else u
        v = self.v if v is None else v
        c = max(2, int(cells))
        rng = self.rng()
        px = rng.random((c, c)).astype(np.float32)
        py = rng.random((c, c)).astype(np.float32)
        ids = rng.random((c, c)).astype(np.float32)
        x, y = u * c, v * c
        ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
        f1 = np.full(x.shape, 9.0, dtype=np.float32)
        f2 = f1.copy()
        cid = np.zeros(x.shape, dtype=np.float32)
        for dj in (-1, 0, 1):
            for di in (-1, 0, 1):
                cx, cy = ix + di, iy + dj
                wx, wy = cx % c, cy % c
                d = np.hypot(cx.astype(np.float32) + px[wy, wx] - x, cy.astype(np.float32) + py[wy, wx] - y)
                near = d < f1
                f2 = np.where(near, f1, np.minimum(f2, d))
                f1 = np.where(near, d, f1)
                cid = np.where(near, ids[wy, wx], cid)
        return f1, f2, cid


def _wrap_delta(a, b):
    """Shortest signed distance from b to a on a circle of length 1."""
    return (a - b + 0.5) % 1.0 - 0.5


# ---- generators: each returns (base sRGB 0..1, height 0..1, roughness 0..1) ----------------------

def _wood(f, p):
    u, v = f.u, f.v
    planks = int(p["planks"])
    k = np.floor(u * planks).astype(np.int64) % planks
    r = f.rng()
    phase = r.random(planks).astype(np.float32) * (7.0 if planks > 1 else 0.0)
    shade = (r.random(planks).astype(np.float32) - 0.5) * (0.18 if planks > 1 else 0.0)
    x = u * int(p["rings"]) + p["warp"] * (1.6 * f.fbm(3, 1, 4) + 0.25 * f.fbm(12, 3, 3)) + phase[k]
    knot = np.zeros_like(u)
    kr = f.rng()
    for _ in range(int(p["knots"])):
        ku, kv = kr.random(), kr.random()
        d2 = (_wrap_delta(u, ku) / 0.032) ** 2 + (_wrap_delta(v, kv) / 0.075) ** 2
        x = x + 2.4 * np.exp(-d2)
        knot += np.exp(-d2 * 5.0)
    rings = int(p["rings"])
    x = x + 0.55 * f.perlin(5, 1) + 0.3 * f.perlin(13, 1)          # uneven ring spacing
    t = x % 1.0
    strength = f.rng().random(rings).astype(np.float32)[np.floor(x).astype(np.int64) % rings]
    late = _smooth(0.5, 0.9, t) * (1.0 - _smooth(0.9, 1.0, t)) * (0.45 + 0.55 * strength)
    pores = f.fbm(min(96, f.n // 4), 4, 3)
    ticks = np.clip((f.perlin(min(190, f.n // 3), 12) - 0.30) * 1.8, 0, 1)     # short dark vessel marks
    blotch = f.fbm(2, 2, 4)
    dark = late * 0.72 + (np.clip(pores, 0, 1) * 0.7 + ticks * 0.45) * p["pore_strength"] + knot
    base = _mix(p["colour_light"], p["colour_dark"], dark)
    base = base * (1.0 + 0.10 * blotch + shade[k] + 0.06 * pores)[..., None]
    height = 0.7 - 0.12 * late + 0.2 * pores - 0.22 * ticks - 0.1 * knot
    if planks > 1:
        e = (u * planks) % 1.0
        edge = np.minimum(e, 1.0 - e) / planks
        groove = 1.0 - _smooth(0.001, 0.0045, edge)
        base = base * (1.0 - 0.6 * groove)[..., None]
        height = height * (1.0 - groove)
    rough = p["roughness"] + 0.10 * pores - 0.07 * late
    return base, height, rough


def _stone(f, p):
    wu, wv = f.u + 0.06 * f.fbm(4, 4, 5), f.v + 0.06 * f.fbm(4, 4, 5)
    blot = f.fbm(3, 3, 6)
    fine = f.fbm(32, 32, 4)
    f1, f2, _ = f.worley(p["crack_cells"], wu, wv)
    crack = (1.0 - _smooth(0.0, 0.045, f2 - f1)) * _smooth(-0.15, 0.35, f.fbm(4, 4, 3))
    _, _, gid = f.worley(min(int(p["grains"]), f.n // 4))
    base = _mix(p["colour_a"], p["colour_b"], blot * 0.9 + 0.5)
    base = _mix(base, _rgb(p["speckle"]), (gid > 0.84) * 0.35)
    base = base * (1.0 - 0.18 * (gid < 0.14) + 0.10 * fine - 0.45 * p["cracks"] * crack)[..., None]
    height = 0.6 + 0.35 * blot + 0.12 * fine + 0.05 * gid - 0.45 * p["cracks"] * crack
    rough = p["roughness"] + 0.08 * fine - 0.1 * (gid > 0.84)
    return base, height, rough


def _brick(f, p):
    bx, rows = int(p["bricks_x"]), int(p["rows"])
    u, v = f.u, f.v
    row = np.floor(v * rows).astype(np.int64) % rows
    x = u * bx + 0.5 * (row % 2)
    col = np.floor(x).astype(np.int64) % bx
    fx, fy = x % 1.0, (v * rows) % 1.0
    edge = np.minimum(np.minimum(fx, 1 - fx) / bx, np.minimum(fy, 1 - fy) / rows) + 0.0022 * f.fbm(40, 40, 3)
    half = p["mortar"] / 2.0
    brick = _smooth(half - 1.0 / f.n, half + 1.0 / f.n, edge)
    bevel = _smooth(half, half + 0.009, edge)
    r = f.rng()
    pick = r.random((rows, bx)).astype(np.float32)[row, col]
    tone = (r.random((rows, bx)).astype(np.float32)[row, col] - 0.5)
    mott = f.fbm(16, 16, 5)
    grit = f.fbm(min(128, f.n // 4), min(128, f.n // 4), 2)
    face = _mix(p["colour_a"], p["colour_b"], pick) * (1.0 + 0.16 * tone + 0.20 * mott + 0.10 * grit)[..., None]
    mortar = _rgb(p["colour_mortar"]) * (1.0 + 0.14 * grit + 0.06 * mott)[..., None]
    base = _mix(mortar, face, brick)
    height = brick * (0.55 + 0.3 * bevel + 0.12 * mott + 0.05 * grit) + (1 - brick) * (0.18 + 0.12 * grit)
    rough = p["roughness"] + 0.06 * grit + 0.08 * (1 - brick)
    return base, height, rough


def _brushed_metal(f, p):
    lines = min(int(p["lines"]), f.n // 2)
    s = 0.62 * f.perlin(3, lines) + 0.38 * f.perlin(9, max(1, lines // 2))
    big = f.fbm(2, 2, 4)
    base = _rgb(p["colour"]) * (1.0 + 0.12 * s + 0.045 * big)[..., None]
    height = 0.5 + 0.5 * s
    rough = p["roughness"] + p["roughness_variation"] * (0.8 * s + 0.5 * big)
    return base, height, rough


def _fabric(f, p):
    threads = int(p["threads"])
    x = f.u * threads + 0.10 * f.perlin(8, 8)
    y = f.v * threads + 0.10 * f.perlin(8, 8)
    i = np.floor(x).astype(np.int64) % threads
    j = np.floor(y).astype(np.int64) % threads
    across_warp = np.sqrt(np.clip(np.sin(np.pi * (x % 1.0)), 0, 1))
    across_weft = np.sqrt(np.clip(np.sin(np.pi * (y % 1.0)), 0, 1))
    xi, yj = np.floor(x), np.floor(y)
    if p["weave"] == "plain":
        lift_warp = 0.5 + 0.5 * np.cos(np.pi * (y - 0.5 - xi))
        lift_weft = 0.5 + 0.5 * np.cos(np.pi * (x - 1.5 - yj))
    else:  # 2/2 twill
        lift_warp = 0.5 + 0.5 * np.clip(1.41421356 * np.cos(np.pi / 2 * (y - 1.0 - xi)), -1, 1)
        lift_weft = 0.5 + 0.5 * np.clip(1.41421356 * np.cos(np.pi / 2 * (x - 2.0 - yj)), -1, 1)
    hw = across_warp * (0.4 + 0.6 * lift_warp)
    hf = across_weft * (0.4 + 0.6 * lift_weft)
    top = hw >= hf
    h = np.maximum(hw, hf)
    r = f.rng()
    tint_w = 0.6 * (r.random(threads).astype(np.float32)[i] - 0.5)
    tint_f = 0.6 * (r.random(threads).astype(np.float32)[j] - 0.5)
    fibre = f.fbm(min(threads * 3, f.n // 2), min(threads * 3, f.n // 2), 2)
    slub = f.fbm(4, 4, 4)
    base = np.where(top[..., None], _rgb(p["colour_warp"]) * (1 + 0.22 * tint_w)[..., None],
                    _rgb(p["colour_weft"]) * (1 + 0.22 * tint_f)[..., None])
    base = base * (0.66 + 0.40 * h + p["fibre"] * 0.18 * fibre + 0.07 * slub)[..., None]
    height = 0.85 * h + 0.15 * p["fibre"] * fibre
    rough = p["roughness"] + 0.08 * fibre
    return base, height, rough


def _leather(f, p):
    wu, wv = f.u + 0.018 * f.fbm(6, 6, 4), f.v + 0.018 * f.fbm(6, 6, 4)
    cells = min(int(p["cells"]), f.n // 8)
    f1, f2, cid = f.worley(cells, wu, wv)
    pebble = _smooth(0.0, 0.34, f2 - f1)
    dome = 1.0 - 0.45 * np.clip(f1, 0, 1) ** 2
    g1, g2, _ = f.worley(min(cells * 3, f.n // 4), wu, wv)
    fine = _smooth(0.0, 0.3, g2 - g1)
    big = f.fbm(3, 3, 5)
    base = _rgb(p["colour"]) * (0.80 + 0.22 * pebble + 0.06 * fine + p["variation"] * 0.35 * big
                                + 0.08 * (cid - 0.5))[..., None]
    height = 0.62 * pebble * dome + 0.2 * fine + 0.12 * (big * 0.5 + 0.5)
    rough = p["roughness"] + 0.18 * (1 - pebble) + 0.06 * big
    return base, height, rough


def _skin(f, p):
    pores = min(int(p["pores"]), f.n // 4)
    wu, wv = f.u + 0.008 * f.fbm(12, 12, 3), f.v + 0.008 * f.fbm(12, 12, 3)
    f1, _, cid = f.worley(pores, wu, wv)
    dip = (1.0 - _smooth(0.08, 0.42, f1)) * (cid > 0.3)
    g1, g2, _ = f.worley(max(4, pores // 3), wu, wv)
    wrinkle = 1.0 - _smooth(0.0, 0.14, g2 - g1)
    red = f.fbm(5, 5, 5)
    yellow = f.fbm(4, 4, 4)
    micro = f.fbm(min(64, f.n // 4), min(64, f.n // 4), 3)
    m = p["mottling"]
    base = _mix(p["colour"], p["colour_red"], np.clip(red * 1.6, 0, 1) * m)
    base = _mix(base, _rgb(p["colour_yellow"]), np.clip(yellow * 1.6, 0, 1) * m)
    base = base * (1.0 - 0.07 * dip - 0.025 * wrinkle + 0.045 * micro)[..., None]
    if p["freckles"] > 0:
        d1, _, fid = f.worley(min(36, f.n // 8), wu, wv)
        spot = (fid > 1.0 - 0.3 * p["freckles"]) * (1.0 - _smooth(0.1, 0.3, d1))
        base = _mix(base, base * _rgb((0.72, 0.55, 0.45)), spot * 0.8)
    height = 0.68 - 0.38 * dip - 0.22 * wrinkle + 0.16 * micro
    rough = p["roughness"] + 0.12 * dip + 0.08 * micro + 0.06 * red
    return base, height, rough


def _concrete(f, p):
    large = f.fbm(3, 3, 6, 0.6)
    fine = f.fbm(48, 48, 4)
    f1, _, cid = f.worley(min(int(p["pit_cells"]), f.n // 8))
    pit = (cid > 1.0 - 0.4 * p["pits"]) * (1.0 - _smooth(0.03, 0.04 + 0.15 * cid, f1))
    base = _rgb(p["colour"]) * (1.0 + 0.30 * p["blotch"] * large + 0.09 * fine - 0.16 * pit)[..., None]
    height = 0.75 + 0.10 * large + 0.10 * fine - 0.6 * pit
    rough = p["roughness"] + 0.07 * fine - 0.08 * large
    return base, height, rough


def _sand(f, p):
    ripples = int(p["ripples"])
    warp = f.fbm(3, 3, 4)
    wave = 0.5 + 0.5 * np.sin(2 * np.pi * (f.v * ripples + f.u + 0.9 * warp))
    wave = wave ** 1.5 * (0.7 + 0.3 * f.fbm(5, 5, 3))
    _, _, gid = f.worley(min(int(p["grains"]), f.n // 3))
    big = f.fbm(4, 4, 4)
    s = p["ripple_strength"]
    base = _rgb(p["colour"]) * (1.0 + 0.22 * (gid - 0.5) + 0.18 * s * (wave - 0.5) + 0.07 * big)[..., None]
    base = base * (1.0 - 0.3 * (gid < 0.06))[..., None]
    height = 0.82 * s * wave + 0.18 * gid
    rough = p["roughness"] + 0.08 * (gid - 0.5)
    return base, height, rough


def _marble(f, p):
    turb = f.fbm(2, 2, 6, 0.48)
    turb2 = f.fbm(4, 4, 5, 0.5)
    cloud = f.fbm(2, 2, 6)
    t = f.u * int(p["veins_x"]) + f.v * int(p["veins_y"]) + p["turbulence"] * 2.0 * turb
    vein = (1.0 - np.abs(np.sin(np.pi * t))) ** p["sharpness"]
    t2 = f.u * 3 - f.v * 4 + p["turbulence"] * 3.0 * turb2
    thin = (1.0 - np.abs(np.sin(np.pi * t2))) ** (p["sharpness"] * 2.0)
    thin = thin * _smooth(-0.1, 0.4, f.fbm(3, 3, 3))
    base = _rgb(p["colour"]) * (1.0 + 0.09 * cloud)[..., None]
    base = _mix(base, _rgb(p["colour_vein"]), vein * (0.65 + 0.6 * cloud) + 0.55 * thin)
    height = 0.5 - 0.1 * vein + 0.05 * cloud
    rough = p["roughness"] + 0.06 * vein + 0.03 * cloud
    return base, height, rough


def _pixel(f, p):
    """Blocky art: made at `pixels` x `pixels` (f.n is that small size here) from a short palette."""
    n, kind = f.n, p["block"]
    r = f.rng()
    speck = r.random((n, n)).astype(np.float32)

    def levels(value, palette):
        pal = np.asarray(palette, dtype=np.float32)
        idx = np.clip((value * len(pal)).astype(np.int64), 0, len(pal) - 1)
        return pal[idx], idx.astype(np.float32) / max(1, len(pal) - 1)

    grey = [(0.40, 0.40, 0.42), (0.47, 0.47, 0.48), (0.53, 0.53, 0.53), (0.60, 0.59, 0.58)]
    if kind in ("stone", "ore"):
        value = 0.5 + 0.55 * f.perlin(max(2, n // 4), max(2, n // 2)) + 0.35 * (speck - 0.5)
        base, height = levels(np.clip(value, 0, 0.999), grey)
        if kind == "ore":
            mask = np.zeros((n, n), dtype=bool)
            grid, step = max(2, n // 8), n // max(2, n // 8)
            for k in range(grid * grid):       # one cluster per square of a coarse grid, so they do not pile up
                cy = (k // grid) * step + int(r.integers(max(1, step - 2)))
                cx = (k % grid) * step + int(r.integers(max(1, step - 2)))
                for dy, dx in ((0, 0), (0, 1), (1, 0), (1, 1)):
                    if (dy, dx) == (0, 0) or r.random() < 0.6:
                        mask[(cy + dy) % n, (cx + dx) % n] = True
            gem = _rgb(p["colour_ore"]) * (0.75 + 0.45 * speck)[..., None]
            base = np.where(mask[..., None], gem, base)
            height = np.where(mask, 1.0, height * 0.7)
    elif kind in ("dirt", "grass", "sand"):
        palette = {
            "dirt": [(0.33, 0.22, 0.14), (0.42, 0.29, 0.18), (0.50, 0.35, 0.22), (0.57, 0.42, 0.28)],
            "grass": [(0.22, 0.42, 0.14), (0.28, 0.50, 0.17), (0.34, 0.58, 0.20), (0.43, 0.66, 0.26)],
            "sand": [(0.76, 0.67, 0.45), (0.82, 0.74, 0.52), (0.86, 0.79, 0.58), (0.91, 0.85, 0.66)],
        }[kind]
        value = 0.5 + 0.35 * f.perlin(max(2, n // 4), max(2, n // 4)) + 0.7 * (speck - 0.5)
        base, height = levels(np.clip(value, 0, 0.999), palette)
    elif kind == "cobble":
        f1, _, cid = f.worley(max(3, n // 5))
        value = np.clip(0.25 + 0.6 * cid + 0.25 * (speck - 0.5) + 0.3 * (0.5 - f1), 0, 0.999)
        base, height = levels(value, grey)
        gap = (cid != np.roll(cid, -1, 1)) | (cid != np.roll(cid, -1, 0))     # a one pixel line between stones
        base = np.where(gap[..., None], _rgb((0.24, 0.24, 0.25)), base)
        height = np.where(gap, 0.0, 0.4 + 0.6 * height)
    elif kind == "planks":
        wood = [(0.50, 0.35, 0.18), (0.58, 0.42, 0.23), (0.65, 0.49, 0.28), (0.72, 0.56, 0.33)]
        value = 0.5 + 0.6 * f.perlin(3, max(2, n // 2)) + 0.25 * (speck - 0.5)
        base, height = levels(np.clip(value, 0, 0.999), wood)
        step = n // 4
        yy, xx = np.mgrid[0:n, 0:n]
        gap = (yy % step) == step - 1
        joints = r.integers(n, size=4)
        gap |= (xx == joints[(yy // step) % 4])
        base = np.where(gap[..., None], _rgb((0.30, 0.20, 0.10)), base)
        height = np.where(gap, 0.0, 0.5 + 0.5 * height)
    else:  # brick
        step = n // 4
        yy, xx = np.mgrid[0:n, 0:n]
        row = yy // step
        shifted = (xx + (row % 2) * (n // 4)) % n
        col = shifted // (n // 2)
        gap = ((yy % step) == step - 1) | ((shifted % (n // 2)) == n // 2 - 1)
        tone = r.random((4, 2)).astype(np.float32)[row, col]
        value = np.clip(0.2 + 0.6 * tone + 0.45 * (speck - 0.5), 0, 0.999)
        base, height = levels(value, [(0.50, 0.21, 0.16), (0.58, 0.26, 0.19), (0.65, 0.31, 0.22), (0.72, 0.38, 0.27)])
        base = np.where(gap[..., None], _rgb((0.70, 0.67, 0.62)), base)
        height = np.where(gap, 0.0, 0.6 + 0.4 * height)
    rough = np.full((n, n), p["roughness"], dtype=np.float32)
    if kind == "ore":
        rough = np.where(height >= 1.0, 0.35, rough)
    return base, height.astype(np.float32), rough


GENERATORS = {
    "wood": (_wood, {"colour_light": [0.66, 0.46, 0.27], "colour_dark": [0.36, 0.21, 0.11], "rings": 22, "warp": 0.65,
                     "knots": 1, "planks": 1, "pore_strength": 0.45, "roughness": 0.52}),
    "stone": (_stone, {"colour_a": [0.58, 0.56, 0.53], "colour_b": [0.36, 0.35, 0.35], "speckle": [0.75, 0.73, 0.69],
                       "grains": 90, "crack_cells": 5, "cracks": 0.7, "roughness": 0.78}),
    "brick": (_brick, {"colour_a": [0.62, 0.27, 0.18], "colour_b": [0.42, 0.17, 0.12],
                       "colour_mortar": [0.70, 0.67, 0.62], "bricks_x": 4, "rows": 12, "mortar": 0.010,
                       "roughness": 0.84}),
    "brushed_metal": (_brushed_metal, {"colour": [0.66, 0.67, 0.69], "lines": 220, "roughness": 0.34,
                                       "roughness_variation": 0.12}),
    "fabric": (_fabric, {"colour_warp": [0.72, 0.67, 0.56], "colour_weft": [0.66, 0.61, 0.50], "threads": 64,
                         "weave": "plain", "fibre": 0.6, "roughness": 0.86}),
    "leather": (_leather, {"colour": [0.36, 0.19, 0.10], "cells": 40, "variation": 0.5, "roughness": 0.48}),
    "skin": (_skin, {"colour": [0.78, 0.58, 0.47], "colour_red": [0.74, 0.43, 0.38],
                     "colour_yellow": [0.82, 0.64, 0.44], "mottling": 0.45, "pores": 90, "freckles": 0.0,
                     "roughness": 0.48}),
    "concrete": (_concrete, {"colour": [0.60, 0.59, 0.57], "blotch": 0.6, "pits": 0.5, "pit_cells": 44,
                             "roughness": 0.84}),
    "sand": (_sand, {"colour": [0.80, 0.68, 0.48], "ripples": 7, "ripple_strength": 0.7, "grains": 300,
                     "roughness": 0.9}),
    "marble": (_marble, {"colour": [0.90, 0.89, 0.86], "colour_vein": [0.34, 0.36, 0.40], "veins_x": 2,
                         "veins_y": 1, "turbulence": 0.8, "sharpness": 12.0, "roughness": 0.14}),
    "pixel": (_pixel, {"block": "stone", "pixels": 16, "colour_ore": [0.20, 0.82, 0.86], "roughness": 0.9}),
}

# whole-number params and their allowed range
INT_PARAMS = {"rings": (1, 64), "knots": (0, 8), "planks": (1, 32), "grains": (4, 512), "crack_cells": (2, 32),
              "bricks_x": (1, 32), "rows": (2, 64), "lines": (4, 1024), "threads": (4, 256), "cells": (4, 256),
              "pores": (8, 512), "pit_cells": (4, 256), "ripples": (1, 64), "veins_x": (0, 12), "veins_y": (0, 12),
              "pixels": (8, 64)}


# ---- presets --------------------------------------------------------------------------------------

def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and np.isfinite(value)


def validate(preset) -> dict:
    if not isinstance(preset, dict):
        raise TextureError("a texture preset must be a JSON object")
    name = preset.get("id", "?")
    for key in REQUIRED:
        if key not in preset:
            raise TextureError(f"{name}: missing {key}")
    if preset["schema"] != SCHEMA:
        raise TextureError(f"{name}: schema must be {SCHEMA}")
    gen = preset["generator"]
    if gen not in GENERATORS:
        raise TextureError(f"{name}: unknown generator {gen!r}, have {sorted(GENERATORS)}")
    if preset["size"] not in SIZES:
        raise TextureError(f"{name}: size must be one of {SIZES}")
    if not isinstance(preset["seed"], int) or preset["seed"] < 0:
        raise TextureError(f"{name}: seed must be a whole number from 0")
    if not _number(preset["tiles_per_metre"]) or not 0.01 <= preset["tiles_per_metre"] <= 100:
        raise TextureError(f"{name}: tiles_per_metre must be 0.01 to 100")
    if not _number(preset["relief_mm"]) or not 0 <= preset["relief_mm"] <= 100:
        raise TextureError(f"{name}: relief_mm must be 0 to 100")
    if not _number(preset.get("metallic", 0.0)) or not 0 <= preset.get("metallic", 0.0) <= 1:
        raise TextureError(f"{name}: metallic must be 0 to 1")
    defaults = GENERATORS[gen][1]
    params = preset.get("params", {})
    if not isinstance(params, dict):
        raise TextureError(f"{name}: params must be an object")
    for key, value in params.items():
        if key not in defaults:
            raise TextureError(f"{name}: generator {gen} has no param {key!r}, have {sorted(defaults)}")
        if key.startswith("colour") or key == "speckle":
            if not (isinstance(value, list) and len(value) == 3 and all(_number(c) and 0 <= c <= 1 for c in value)):
                raise TextureError(f"{name}: {key} must be three sRGB numbers 0 to 1")
        elif key == "weave":
            if value not in WEAVES:
                raise TextureError(f"{name}: weave must be one of {WEAVES}")
        elif key == "block":
            if value not in PIXEL_BLOCKS:
                raise TextureError(f"{name}: block must be one of {PIXEL_BLOCKS}")
        elif key in INT_PARAMS:
            lo, hi = INT_PARAMS[key]
            if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
                raise TextureError(f"{name}: {key} must be a whole number {lo} to {hi}")
        else:
            hi = 64.0 if key == "sharpness" else 4.0
            if not _number(value) or not 0 <= value <= hi:
                raise TextureError(f"{name}: {key} must be 0 to {hi:g}")
    merged = {**defaults, **params}
    if gen == "brick" and merged["rows"] % 2:
        raise TextureError(f"{name}: rows must be even or the bond does not tile")
    if gen == "fabric" and merged["threads"] % 4:
        raise TextureError(f"{name}: threads must be a multiple of 4 or the weave does not tile")
    if gen == "pixel":
        if merged["pixels"] not in (8, 16, 32, 64):
            raise TextureError(f"{name}: pixels must be 8, 16, 32 or 64")
    return preset


def load_preset(path) -> dict:
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))


def preset_dir(repo_root=None) -> Path:
    if repo_root is not None:
        folder = Path(repo_root) / "data" / "texturing"
        if folder.is_dir():
            return folder
    return CODE_ROOT / "data" / "texturing"


# ---- making maps ----------------------------------------------------------------------------------

def normal_from_height(height_m, texel_m):
    """Unit tangent-space normals (OpenGL) of a periodic height field in metres, rows running top to bottom."""
    dx = (np.roll(height_m, -1, 1) - np.roll(height_m, 1, 1)) / (2.0 * texel_m)
    dy_up = (np.roll(height_m, 1, 0) - np.roll(height_m, -1, 0)) / (2.0 * texel_m)
    n = np.stack([-dx, -dy_up, np.ones_like(dx)], axis=-1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def _u8(a):
    return np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8)


def generate(preset, size=None, seed=None) -> dict:
    """Make the maps of a preset. Returns uint8 'base' and 'normal' (H,W,3), uint8 'roughness' (H,W), the float
    'height' (0..1) and 'normal_float', and the numbers used."""
    preset = dict(validate(preset))
    if size is not None:
        preset["size"] = size
    if seed is not None:
        preset["seed"] = seed
    validate(preset)
    func, defaults = GENERATORS[preset["generator"]]
    params = {**defaults, **preset.get("params", {})}
    size = preset["size"]
    made = params["pixels"] if preset["generator"] == "pixel" else size
    base, height, rough = func(_Field(made, preset["seed"]), params)
    base = np.clip(base, 0, 1).astype(np.float32)
    height = np.clip(height, 0, 1).astype(np.float32)
    rough = np.clip(rough, 0.02, 1).astype(np.float32)
    tile_m = 1.0 / preset["tiles_per_metre"]
    normal = normal_from_height(height * np.float32(preset["relief_mm"] / 1000.0), tile_m / made)
    if made != size:        # blocky art: grow each pixel into a square, no smoothing
        k = size // made
        base, height, rough, normal = (np.repeat(np.repeat(a, k, 0), k, 1) for a in (base, height, rough, normal))
    return {"base": _u8(base), "roughness": _u8(rough), "normal": _u8(normal * 0.5 + 0.5),
            "height": height, "normal_float": normal,
            "info": {"id": preset["id"], "generator": preset["generator"], "seed": preset["seed"], "size": size,
                     "tiles_per_metre": preset["tiles_per_metre"], "relief_mm": preset["relief_mm"],
                     "metallic": preset.get("metallic", 0.0), "params": params,
                     "pixel_art": preset["generator"] == "pixel"}}


def srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 0) ** (1 / 2.4) - 0.055)


def recolour(base_u8, target_linear):
    """Keep the texture's light and dark detail, but move its mean to a given linear colour (a material's own colour)."""
    lin = srgb_to_linear(base_u8.astype(np.float32) / 255.0)
    mean = np.maximum(lin.reshape(-1, 3).mean(axis=0), 1e-4)
    out = np.clip(lin * (np.asarray(target_linear[:3], dtype=np.float32) / mean), 0, 1)
    return _u8(linear_to_srgb(out))


def seam_ratio(a, axis):
    """How big the step across the wrap edge is, against the biggest step between neighbours inside the image.
    About 1 or less means the tile repeats with no visible seam."""
    a = np.moveaxis(np.asarray(a, dtype=np.float64), axis, 0)
    inner = np.abs(np.diff(a, axis=0)).reshape(a.shape[0] - 1, -1).mean(axis=1)
    wrap = np.abs(a[0] - a[-1]).mean()
    return float(wrap / max(inner.max(), 1e-9)) if wrap > 1e-9 else 0.0


# ---- PNG ------------------------------------------------------------------------------------------

def png_bytes(arr) -> bytes:
    """8-bit grey (H,W) or RGB (H,W,3) PNG, standard library only."""
    arr = np.ascontiguousarray(arr)
    if arr.dtype != np.uint8 or arr.ndim not in (2, 3) or (arr.ndim == 3 and arr.shape[2] != 3):
        raise TextureError("png_bytes needs uint8 (H,W) or (H,W,3)")
    h, w = arr.shape[:2]
    rows = arr.reshape(h, -1)
    up = rows.copy()
    up[1:] = rows[1:] - rows[:-1]       # PNG filter 2 (difference from the row above), wraps modulo 256
    raw = np.concatenate([np.full((h, 1), 2, dtype=np.uint8), up], axis=1).tobytes()

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    head = struct.pack(">IIBBBBB", w, h, 8, 0 if arr.ndim == 2 else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def main(argv=None):
    from . import saveguard

    ap = argparse.ArgumentParser(prog="python -m bfs.texgen", description="write the maps of texture presets")
    ap.add_argument("--preset", required=True, help="a preset id in data/texturing, or all")
    ap.add_argument("--out", required=True, help="a folder under projects\\ (files are never overwritten)")
    ap.add_argument("--size", type=int, choices=SIZES)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--tiled", action="store_true", help="also write 2x2 repeats, to look for seams")
    args = ap.parse_args(argv)
    folder = preset_dir()
    paths_ = sorted(folder.glob("*.json")) if args.preset == "all" else [folder / f"{args.preset}.json"]
    for path in paths_:
        if not path.is_file():
            raise SystemExit(f"no texture preset {path.stem} in {folder}")
        maps = generate(load_preset(path), args.size, args.seed)
        for kind in ("base", "roughness", "normal"):
            images = [(f"{path.stem}_{kind}.png", maps[kind])]
            if args.tiled:
                reps = (2, 2) if maps[kind].ndim == 2 else (2, 2, 1)
                images.append((f"{path.stem}_{kind}_tiled.png", np.tile(maps[kind], reps)))
            for name, arr in images:
                saveguard.prepare_write(Path(args.out).resolve() / name).write_bytes(png_bytes(arr))
        print(path.stem, maps["info"]["size"],
              "seam", [round(max(seam_ratio(maps[k], 0), seam_ratio(maps[k], 1)), 3)
                       for k in ("base", "roughness", "normal")])
    return 0


if __name__ == "__main__":
    sys.exit(main())
