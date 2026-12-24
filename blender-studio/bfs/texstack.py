"""Layered textures whose layers are placed by physical rules, baked to PBR maps. Pure numpy and Pillow, no Blender.

    python -m bfs.texstack RECIPE.json --out FOLDER [--size 1024] [--seed 1]      bake albedo, roughness, height, normal, ao
    python -m bfs.texstack --list                                                 the recipes in data/textures/stacks

Real surfaces are not one texture. Moss grows where water collects and the sun does not dry it; dust and leaf mould gather on
what faces up; the edges of a bark plate wear pale; mud darkens and shines where it is wet. A stack makes that explicit:

    layers     each has an albedo (a colour or a ramp driven by its own tone noise), a roughness range, its own height detail,
               and a MASK that says where it lives. The first layer is the base and lives everywhere.
    masks      built from rules on a macro height field and its derivatives:
                 concave / convex   (curvature: pits collect, ridges wear)
                 wet                (low places, water collects: blurred height minus height)
                 up                 (faces up: the vertical position on the tile stands for the angle to gravity, or the slope)
                 height lo..hi, slope lo..hi, noise (scale, lo, hi), all (everywhere), and products of these
    blending   height blend: each layer's score is its own height plus its mask, and the layer with the top score wins, with a soft
               transition of width `depth`. Moss sits in the bark's pits and stops at its ridges; leaves lie on top of soil
               and the soil shows between them. A plain alpha mix would blur every transition.
    maps       albedo, roughness, height, normal (OpenGL, +Y up), ao; all tile, so one bake covers any area.

Plus two small physics steps on the height field: `thermal_erosion` (steep material slides down until every slope is below the
talus angle, mass conserved: ridges of mud soften the way they do) and `wetness` (water collects in the low places).

The recipes in data/textures/stacks/ are house values fitted by eye to a winter forest photo, to be judged by looking.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

RECIPE_DIR = Path(__file__).resolve().parent.parent / "data" / "textures" / "stacks"
SCHEMA = "bs.texstack.v1"
MAPS = ("albedo", "roughness", "height", "normal", "ao")


class TexError(ValueError):
    pass


# ---------------------------------------------------------------- tileable fields

def _smooth(t):
    return t * t * (3.0 - 2.0 * t)


def value_noise(size, scale, seed, octaves=4, persistence=0.5, lacunarity=2) -> np.ndarray:
    """Tileable fractal value noise in 0..1, (size, size). scale = lattice cells across the tile for the first octave: an integer,
    or (rows, columns) for streaks (few rows and many columns make streaks that run along the rows' direction... that is, fine
    across and long down: 2 rows by 28 columns gives vertical grain, like bark)."""
    rng = np.random.default_rng(seed)
    fy, fx = (scale, scale) if np.isscalar(scale) else (int(scale[0]), int(scale[1]))
    fy, fx = max(1, int(fy)), max(1, int(fx))
    out = np.zeros((size, size))
    amp, total = 1.0, 0.0
    coords = np.arange(size) / size
    for _ in range(octaves):
        lat = rng.random((fy, fx))
        y, x = coords * fy, coords * fx
        iy0, ix0 = np.floor(y).astype(int), np.floor(x).astype(int)
        ty, tx = _smooth(y - iy0), _smooth(x - ix0)
        iy0, iy1, ix0, ix1 = iy0 % fy, (iy0 + 1) % fy, ix0 % fx, (ix0 + 1) % fx
        top = lat[iy0][:, ix0] * (1 - tx)[None, :] + lat[iy0][:, ix1] * tx[None, :]
        bot = lat[iy1][:, ix0] * (1 - tx)[None, :] + lat[iy1][:, ix1] * tx[None, :]
        out += amp * (top * (1 - ty)[:, None] + bot * ty[:, None])
        total += amp
        amp *= persistence
        fy, fx = int(fy * lacunarity), int(fx * lacunarity)
        if max(fy, fx) > size:
            break
    return out / total


def ridged(n):
    """1 along the ridges of a 0..1 noise (where it crosses 0.5) and falling away: thin cracks and fissures."""
    return 1.0 - np.abs(2.0 * n - 1.0)


def stamps(size, count, length, aspect, seed, kind="leaf"):
    """Scatter `count` leaves (or pebbles) as shapes on a tileable tile, painter's order, each with its own tone and a height that
    lets later ones lie over earlier ones. length = [min, max] as a share of the tile. Returns (tone 0..1 where covered, height 0..1,
    coverage 0..1). kind: leaf (pointed, midrib dent, curled edge), pebble (rounded), twig (long and thin)."""
    rng = np.random.default_rng(seed)
    tone = np.zeros((size, size))
    height = np.zeros((size, size))
    cover = np.zeros((size, size))
    for _ in range(int(count)):
        cx, cy = rng.random(2) * size
        L = size * float(np.exp(rng.uniform(math.log(length[0]), math.log(length[1]))))
        W = L * (aspect if kind != "twig" else 0.06) * rng.uniform(0.8, 1.25)
        ang = rng.uniform(0, math.pi)
        base = rng.random()
        t_val = rng.random()
        r = int(L * 0.75) + 2
        ys = (np.arange(-r, r + 1) + int(cy)) % size
        xs = (np.arange(-r, r + 1) + int(cx)) % size
        yy, xx = np.meshgrid(np.arange(-r, r + 1) - (cy - int(cy)), np.arange(-r, r + 1) - (cx - int(cx)), indexing="ij")
        u = (xx * math.cos(ang) + yy * math.sin(ang)) / (L * 0.5)
        v = (-xx * math.sin(ang) + yy * math.cos(ang)) / max(W * 0.5, 1e-6)
        if kind == "pebble":
            d = u * u + v * v * (1.0 / 1.0)
            inside = d < 1.0
            h = np.sqrt(np.clip(1.0 - d, 0, 1))
        elif kind == "twig":
            inside = (np.abs(u) < 1.0) & (np.abs(v) < 1.0 - 0.3 * np.abs(u))
            h = np.sqrt(np.clip(1.0 - v * v, 0, 1))
        else:                                                            # leaf: pointed ends, widest a third from the stalk
            prof = np.sqrt(np.clip(1.0 - u * u, 0, 1)) * (0.75 + 0.25 * (1 - u))
            inside = (np.abs(u) < 1.0) & (np.abs(v) < prof)
            h = np.clip(1.0 - np.abs(v) / np.maximum(prof, 1e-6), 0, 1) ** 0.5 * 0.5 + 0.5 - 0.18 * np.exp(-(v / 0.12) ** 2)
            h = h + 0.12 * np.sin(u * 3.0 + base * 6.0) * (np.abs(v) / np.maximum(prof, 1e-6))        # a little curl
        hh = base * 0.6 + 0.4 * np.clip(h, 0, 1.2)
        sl = np.ix_(ys, xs)
        win_h, win_c, win_t = height[sl], cover[sl], tone[sl]
        take = inside & (hh >= win_h)
        win_h = np.where(take, hh, win_h)
        win_c = np.where(take, 1.0, win_c)
        win_t = np.where(take, np.clip(t_val + 0.12 * (h - 0.8), 0, 1), win_t)
        height[sl], cover[sl], tone[sl] = win_h, win_c, win_t
    return tone, height, cover


def voronoi(size, cells, seed):
    """Tileable Voronoi: (distance to the nearest point, a random value 0..1 per cell), each (size, size). Distance is in cell units."""
    rng = np.random.default_rng(seed)
    pts = (np.stack(np.meshgrid(np.arange(cells), np.arange(cells), indexing="ij"), axis=-1) + rng.random((cells, cells, 2)))
    vals = rng.random((cells, cells))
    px = (np.arange(size) + 0.5) / size * cells
    gx, gy = np.meshgrid(px, px, indexing="xy")
    cy, cx = np.floor(gy).astype(int), np.floor(gx).astype(int)
    best = np.full((size, size), 1e9)
    val = np.zeros((size, size))
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            ny, nx = (cy + dy) % cells, (cx + dx) % cells
            p = pts[ny, nx]
            ox, oy = (cx + dx) - nx, (cy + dy) - ny                    # the wrap offset in cells
            d = np.hypot(p[..., 1] + ox - gx, p[..., 0] + oy - gy)
            better = d < best
            best = np.where(better, d, best)
            val = np.where(better, vals[ny, nx], val)
    return best, val


def blur(a, sigma):
    """Tileable Gaussian blur by FFT (sigma in pixels)."""
    if sigma <= 0:
        return a.copy()
    n = a.shape[0]
    f = np.fft.fftfreq(n)
    kx, ky = np.meshgrid(f, f, indexing="xy")
    g = np.exp(-2.0 * (np.pi ** 2) * (sigma ** 2) * (kx ** 2 + ky ** 2))
    return np.real(np.fft.ifft2(np.fft.fft2(a) * g))


def normalize01(a):
    lo, hi = float(a.min()), float(a.max())
    return (a - lo) / (hi - lo) if hi - lo > 1e-12 else np.zeros_like(a)


# ---------------------------------------------------------------- physics on a height field

def thermal_erosion(height, iterations=20, talus=0.02, rate=0.5):
    """Steep places slide: where a cell is higher than a neighbour by more than `talus` (height units per pixel), a share of the
    excess moves down. Mass is conserved (the sum of the height field does not change). Tileable (wraps)."""
    h = height.astype(float).copy()
    for _ in range(int(iterations)):
        moved = np.zeros_like(h)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb = np.roll(h, (dy, dx), axis=(0, 1))
            excess = np.maximum(h - nb - talus, 0.0)
            amount = rate * excess / 4.0
            moved -= amount
            moved += np.roll(amount, (-dy, -dx), axis=(0, 1))
        h += moved
    return h


def wetness(height, sigma=12.0, gain=6.0):
    """0..1: how much water collects. Low places (the blurred surface above the cell) fill; ridges stay dry."""
    pit = blur(height, sigma) - height
    return np.clip(0.35 + gain * pit / max(float(np.ptp(height)), 1e-9) * 0.5, 0.0, 1.0)


def curvature(height, sigma=2.0):
    """Positive on ridges and bumps (convex), negative in pits (concave), scaled to about -1..1."""
    h = blur(height, sigma)
    lap = (np.roll(h, 1, 0) + np.roll(h, -1, 0) + np.roll(h, 1, 1) + np.roll(h, -1, 1) - 4 * h)
    c = -lap
    s = float(np.percentile(np.abs(c), 98)) or 1.0
    return np.clip(c / s, -1.0, 1.0)


def normals(height, strength=2.0):
    """Tangent-space normal map (OpenGL: +Y up) from a height field in 0..1; unit length, (n, n, 3) in -1..1."""
    n = height.shape[0]
    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * 0.5 * n * strength / 64.0
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * 0.5 * n * strength / 64.0
    nrm = np.stack([-dx, dy, np.ones_like(height)], axis=-1)
    return nrm / np.linalg.norm(nrm, axis=-1, keepdims=True)


def ambient_occlusion(height, sigma=6.0, strength=1.5):
    """A cheap AO: cells below the blurred surface are darker, cells above are not."""
    d = blur(height, sigma) - height
    return np.clip(1.0 - strength * np.maximum(d, 0.0) / max(float(np.ptp(height)), 1e-9) * 2.0, 0.0, 1.0)


# ---------------------------------------------------------------- masks

def smoothstep(a, lo, hi):
    return _smooth(np.clip((a - lo) / max(hi - lo, 1e-9), 0.0, 1.0))


def context(size, seed, macro):
    """The fields masks are built from: the macro height (a dict of value_noise settings), its slope, curvature and wetness, and
    `v` (0 at the top of the tile, 1 at the bottom) and `u`. macro.wrap: true means the top row faces the sky; "u" means the tile is wrapped round a log along u (the sky is at u = 0.25: UVs from bfs.geomtex.cylinder_grid, angle 90 degrees is up)."""
    h = normalize01(value_noise(size, macro.get("scale", 3), seed + 11, macro.get("octaves", 5), macro.get("persistence", 0.55)))
    if macro.get("erosion"):
        h = normalize01(thermal_erosion(h, int(macro["erosion"]), float(macro.get("talus", 0.004))))
    n = normals(h, 3.0)
    slope = 1.0 - n[..., 2]
    v = np.repeat(np.linspace(0, 1, size)[:, None], size, axis=1)
    u = np.repeat(np.linspace(0, 1, size)[None, :], size, axis=0)
    wrap = macro.get("wrap", False)
    if wrap == "u":                                             # the tile is wrapped round a log: u goes round it, the sky is at u = 0.25
        up = np.cos((u - 0.25) * 2.0 * np.pi) * 0.5 + 0.5
    elif wrap:                                                  # the tile hangs down: the top row faces the sky
        up = np.cos(v * np.pi) * 0.5 + 0.5
    else:
        up = 1.0 - np.clip(slope * 4.0, 0, 1)
    return {"size": size, "height": h, "slope": normalize01(slope), "convex": np.clip(curvature(h, 2.0), 0, 1), "concave": np.clip(-curvature(h, 2.0), 0, 1),
            "wet": wetness(h, size / 80.0), "up": up, "v": v, "u": u, "seed": seed}


def mask_from(rule, ctx) -> np.ndarray:
    """A mask 0..1 from a rule: a string ("all", "concave", "convex", "wet", "up", "slope"), or a dict:
       {"rule": "concave", "gain": 2, "bias": 0, "lo": 0.3, "hi": 0.7}   gain and bias then a soft threshold when lo/hi are given
       {"rule": "noise", "scale": 6, "lo": 0.4, "hi": 0.6, "seed": 3}      scale may be [rows, columns] for streaks; "ridged": true for cracks
       {"rule": "height", "lo": 0.5, "hi": 0.8}
       {"mul": [rule, rule, ...]}   {"max": [...]}   {"invert": rule}"""
    size = ctx["size"]
    if isinstance(rule, str):
        rule = {"rule": rule}
    if "mul" in rule:
        out = np.ones((size, size))
        for r in rule["mul"]:
            out = out * mask_from(r, ctx)
        return out
    if "max" in rule:
        return np.maximum.reduce([mask_from(r, ctx) for r in rule["max"]])
    if "invert" in rule:
        return 1.0 - mask_from(rule["invert"], ctx)
    kind = rule.get("rule", "all")
    if kind == "all":
        m = np.ones((size, size))
    elif kind in ("concave", "convex", "wet", "up", "slope"):
        m = np.asarray(ctx[kind], dtype=float) * np.ones((size, size))
    elif kind == "height":
        m = ctx["height"]
    elif kind == "noise":
        sc = rule.get("scale", 6)
        m = value_noise(size, sc if np.isscalar(sc) else tuple(sc), int(rule.get("seed", 1)) + ctx["seed"], int(rule.get("octaves", 4)))
        if rule.get("ridged"):
            m = ridged(m)
    else:
        raise TexError(f"unknown mask rule: {kind}")
    m = m * float(rule.get("gain", 1.0)) + float(rule.get("bias", 0.0))
    if "lo" in rule or "hi" in rule:
        m = smoothstep(m, float(rule.get("lo", 0.0)), float(rule.get("hi", 1.0)))
    return np.clip(m, 0.0, 1.0)


# ---------------------------------------------------------------- recipes and the stack

def hex2lin(h):
    h = h.lstrip("#")
    c = np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def validate(recipe) -> dict:
    if not isinstance(recipe, dict) or recipe.get("schema") != SCHEMA:
        raise TexError(f"not a {SCHEMA} recipe")
    layers = recipe.get("layers")
    if not layers:
        raise TexError("a recipe needs layers")
    names = [l.get("name") for l in layers]
    if len(set(names)) != len(names) or not all(names):
        raise TexError("layer names must be present and unique")
    for l in layers:
        ramp = l.get("albedo")
        if not ramp or not all(len(s) == 2 and 0.0 <= s[0] <= 1.0 and s[1].startswith("#") and len(s[1]) == 7 for s in ramp):
            raise TexError(f"layer {l['name']}: albedo is a ramp of [position 0..1, '#rrggbb'] stops")
        r = l.get("roughness", [0.5, 0.9])
        if not (0.0 <= r[0] <= r[1] <= 1.0):
            raise TexError(f"layer {l['name']}: roughness must be [lo, hi] inside 0..1")
    return recipe


def load_recipe(name_or_path) -> dict:
    p = Path(name_or_path)
    if not p.exists():
        p = RECIPE_DIR / (str(name_or_path) if str(name_or_path).endswith(".json") else f"{name_or_path}.json")
    if not p.exists():
        known = ", ".join(sorted(f.stem for f in RECIPE_DIR.glob("*.json"))) if RECIPE_DIR.exists() else "none"
        raise TexError(f"no recipe {name_or_path}; known: {known}")
    return validate(json.loads(p.read_text(encoding="utf-8")))


def _ramp(tone, stops):
    pos = np.array([s[0] for s in stops])
    cols = np.stack([hex2lin(s[1]) for s in stops])
    return np.stack([np.interp(tone, pos, cols[:, c]) for c in range(3)], axis=-1)


def bake(recipe, size=512, seed=1) -> dict:
    """The stack as maps: {"albedo" (n,n,3 linear), "roughness" (n,n), "height" (n,n), "normal" (n,n,3), "ao" (n,n), "weights" (L,n,n)}."""
    validate(recipe)
    ctx = context(size, seed, recipe.get("macro", {}))
    layers = recipe["layers"]
    depth = float(recipe.get("blend_depth", 0.12))
    scores, hs, albedos, roughs = [], [], [], []
    for i, l in enumerate(layers):
        sc = lambda key, default: (tuple(l[key]) if isinstance(l.get(key), list) else int(l.get(key, default)))
        tone = value_noise(size, sc("tone_scale", 6), seed + 100 + i, 5)
        detail = value_noise(size, sc("detail_scale", 24), seed + 200 + i, 3)
        if l.get("ridged_detail"):
            detail = ridged(detail)
        hcell, cover = None, None
        if l.get("cells"):
            d, v = voronoi(size, int(l["cells"]), seed + 300 + i)
            tone = np.clip(0.55 * tone + 0.45 * v, 0, 1)                         # each cell its own tone: plates, pebbles
            hcell = 1.0 - smoothstep(d, 0.35, 0.6)                              # raised in the middle of each cell
        if l.get("stamps"):
            st = l["stamps"]
            st_tone, st_h, cover = stamps(size, st.get("count", 300), st.get("length", [0.03, 0.08]), st.get("aspect", 0.4), seed + 400 + i, st.get("kind", "leaf"))
            tone = np.where(cover > 0, st_tone, tone)
            hcell = st_h
        h = normalize01(detail) * 0.5 + (hcell * 0.5 if hcell is not None else normalize01(tone) * 0.5)
        h = h * float(l.get("height", 0.5)) + float(l.get("lift", 0.0))
        mask = np.ones((size, size)) if i == 0 else mask_from(l.get("mask", "all"), ctx)
        if cover is not None:
            mask = mask * cover                                                    # a stamped layer lives only where its shapes are
        scores.append(h + mask * float(l.get("strength", 1.0)) - (0.0 if i == 0 else 1.0 * (1.0 - mask)) * 1.0)
        hs.append(h)
        albedos.append(_ramp(tone, l["albedo"]))
        lo, hi = l.get("roughness", [0.5, 0.9])
        roughs.append(lo + (hi - lo) * normalize01(detail))
    scores = np.stack(scores)
    top = scores.max(axis=0)
    w = np.maximum(scores - (top - depth), 0.0)
    w /= np.maximum(w.sum(axis=0), 1e-9)
    albedo = sum(w[i][..., None] * albedos[i] for i in range(len(layers)))
    rough = sum(w[i] * roughs[i] for i in range(len(layers)))
    wet_dark = float(recipe.get("wet_darkening", 0.0))
    if wet_dark:                                                               # wet places are darker and glossier
        wt = ctx["wet"] * wet_dark
        albedo = albedo * (1.0 - 0.55 * wt)[..., None]
        rough = rough * (1.0 - 0.6 * wt)
    height = normalize01(sum(w[i] * hs[i] for i in range(len(layers))) + 0.35 * ctx["height"])
    return {"albedo": np.clip(albedo, 0, 1), "roughness": np.clip(rough, 0.04, 1.0), "height": height,
            "normal": normals(height, float(recipe.get("normal_strength", 2.5))), "ao": ambient_occlusion(height), "weights": w, "context": ctx}


def to_srgb(lin):
    return np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.maximum(lin, 0), 1 / 2.4) - 0.055)


def write_maps(maps, out_dir, prefix) -> dict:
    """Write the five maps as PNG (albedo sRGB; the others linear data). Every file must be new."""
    from PIL import Image
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for k in MAPS:
        p = out_dir / f"{prefix}_{k}.png"
        if p.exists():
            raise TexError(f"refused: {p} exists; use a new folder or prefix")
        files[k] = p
    u8 = lambda a: (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    Image.fromarray(u8(to_srgb(maps["albedo"]))).save(files["albedo"])
    Image.fromarray(u8(maps["roughness"])).save(files["roughness"])
    Image.fromarray(u8(maps["height"])).save(files["height"])
    Image.fromarray(u8(maps["normal"] * 0.5 + 0.5)).save(files["normal"])
    Image.fromarray(u8(maps["ao"])).save(files["ao"])
    return {k: str(v) for k, v in files.items()}


def list_recipes():
    return sorted(f.stem for f in RECIPE_DIR.glob("*.json")) if RECIPE_DIR.exists() else []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.texstack")
    ap.add_argument("recipe", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--prefix")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.list:
            print("\n".join(list_recipes()) or "no recipes")
            return 0
        if not args.recipe or not args.out:
            raise TexError("need a recipe and --out FOLDER (or --list)")
        recipe = load_recipe(args.recipe)
        maps = bake(recipe, args.size, args.seed)
        files = write_maps(maps, args.out, args.prefix or recipe.get("id", "stack"))
        print(json.dumps(files, indent=1))
        return 0
    except (TexError, OSError, ValueError, KeyError) as error:
        print(f"texstack: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
