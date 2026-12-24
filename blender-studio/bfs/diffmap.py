"""Where a render still differs from its reference, as a picture and a list of tiles.

    python -m bfs.diffmap REFERENCE RENDER --out sheet.png [--json tiles.json] [--grid 6,10] [--top 8]

Both pictures are cut into a grid of tiles. For each tile the tool measures, render against reference:

    light     the log ratio of mean luminance (red tint: the render is too bright there, blue: too dark)
    detail    the log ratio of edge density (green outline: too little fine detail, magenta: too much)
    colour    the distance between the mean colours, and whether the render is warmer or cooler

The sheet is three panels side by side: the reference, the render, and the render with the worst tiles outlined and numbered.
The JSON lists every tile with its numbers; the printed list is the worst tiles with a plain sentence for each, so a person (or
the next step of a tuning loop) knows which part of the scene to look at. Statistics only: look at the sheet before trusting it.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

from . import matchscore as ms


class DiffError(ValueError):
    pass


def tile_stats(ref, ours, cols=6, rows=10):
    """A list of dicts, one per tile (row-major), with light, detail and colour differences."""
    if ref.shape != ours.shape:
        raise DiffError("the pictures must have the same size (load them with the same size=)")
    h, w, _ = ref.shape
    lr, lo = ms.luminance(ref), ms.luminance(ours)
    er, eo = ms.edge_map(lr), ms.edge_map(lo)
    out = []
    for r in range(rows):
        for c in range(cols):
            y0, y1 = r * h // rows, (r + 1) * h // rows
            x0, x1 = c * w // cols, (c + 1) * w // cols
            a, b = lr[y0:y1, x0:x1], lo[y0:y1, x0:x1]
            ea, eb = er[y0:min(y1, h - 1), x0:min(x1, w - 1)], eo[y0:min(y1, h - 1), x0:min(x1, w - 1)]
            ca, cb = ref[y0:y1, x0:x1].reshape(-1, 3).mean(0), ours[y0:y1, x0:x1].reshape(-1, 3).mean(0)
            light = math.log((float(b.mean()) + 0.004) / (float(a.mean()) + 0.004))
            detail = math.log((float(eb.mean()) + 0.003) / (float(ea.mean()) + 0.003))
            colour = float(np.linalg.norm(cb - ca))
            warm = float((cb[0] - cb[2]) - (ca[0] - ca[2]))
            out.append({"row": r, "col": c, "light": round(light, 4), "detail": round(detail, 4), "colour": round(colour, 4), "warm": round(warm, 4),
                        "score": round(abs(light) + 0.8 * abs(detail) + 3.0 * colour, 4)})
    return out


def sentence(t, rows=10, cols=6):
    where_v = ("top", "upper", "upper middle", "middle", "middle", "lower middle", "lower", "lower", "bottom", "bottom")[min(9, int(t["row"] * 10 / rows))]
    where_h = "left" if t["col"] < cols / 3 else "right" if t["col"] >= 2 * cols / 3 else "centre"
    parts = []
    if abs(t["light"]) > 0.25:
        parts.append(("too bright" if t["light"] > 0 else "too dark") + f" (x{math.exp(t['light']):.2f})")
    if abs(t["detail"]) > 0.35:
        parts.append("too much fine detail" if t["detail"] > 0 else "too little fine detail" + f" (x{math.exp(t['detail']):.2f})")
    if t["colour"] > 0.06:
        parts.append(("too warm" if t["warm"] > 0 else "too cool") + f" (colour off by {t['colour']:.2f})")
    return f"tile r{t['row']} c{t['col']} ({where_v} {where_h}): " + (", ".join(parts) if parts else "small differences")


def sheet(ref, ours, tiles, cols=6, rows=10, top=8) -> np.ndarray:
    """The three-panel picture as float RGB: reference | render | render with tinted tiles and the worst outlined."""
    h, w, _ = ref.shape
    heat = ours.copy()
    for t in tiles:
        y0, y1 = t["row"] * h // rows, (t["row"] + 1) * h // rows
        x0, x1 = t["col"] * w // cols, (t["col"] + 1) * w // cols
        amt = min(0.55, abs(t["light"]) * 0.7)
        tint = np.array([1.0, 0.15, 0.1]) if t["light"] > 0 else np.array([0.1, 0.3, 1.0])
        heat[y0:y1, x0:x1] = heat[y0:y1, x0:x1] * (1 - amt) + tint * amt
    worst = sorted(tiles, key=lambda t: -t["score"])[:top]
    for rank, t in enumerate(worst, 1):
        y0, y1 = t["row"] * h // rows, (t["row"] + 1) * h // rows
        x0, x1 = t["col"] * w // cols, (t["col"] + 1) * w // cols
        colour = np.array([0.1, 1.0, 0.2]) if t["detail"] < 0 else np.array([1.0, 0.1, 0.9])
        for k in range(2):
            heat[y0 + k:y1 - k, x0 + k] = colour
            heat[y0 + k:y1 - k, x1 - 1 - k] = colour
            heat[y0 + k, x0:x1] = colour
            heat[y1 - 1 - k, x0:x1] = colour
    gap = np.ones((h, 6, 3), dtype=np.float32) * 0.1
    img = np.concatenate([ref, gap, ours, gap, heat], axis=1)
    try:                                                                   # numbers on the worst tiles (Pillow only)
        from PIL import Image, ImageDraw
        pil = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
        d = ImageDraw.Draw(pil)
        off = 2 * (w + 6)
        for rank, t in enumerate(worst, 1):
            d.text((off + t["col"] * w // cols + 4, t["row"] * h // rows + 3), str(rank), fill=(255, 255, 255))
        img = np.asarray(pil, dtype=np.float32) / 255.0
    except ImportError:
        pass
    return img


def run(reference, render, out, grid=(6, 10), top=8, size=(450, 800), json_path=None) -> dict:
    out = Path(out)
    if out.exists():
        raise DiffError(f"refused: {out} exists; give a new file name")
    if json_path and Path(json_path).exists():
        raise DiffError(f"refused: {json_path} exists; give a new file name")
    ref, ours = ms.load_rgb(reference, size), ms.load_rgb(render, size)
    cols, rows = grid
    tiles = tile_stats(ref, ours, cols, rows)
    from PIL import Image
    Image.fromarray((np.clip(sheet(ref, ours, tiles, cols, rows, top), 0, 1) * 255).astype(np.uint8)).save(out)
    worst = sorted(tiles, key=lambda t: -t["score"])[:top]
    result = {"sheet": str(out), "grid": [cols, rows], "mean_tile_score": round(float(np.mean([t["score"] for t in tiles])), 4),
              "worst": [dict(t, text=sentence(t, rows, cols)) for t in worst], "tiles": tiles}
    if json_path:
        Path(json_path).write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.diffmap")
    ap.add_argument("reference")
    ap.add_argument("render")
    ap.add_argument("--out", required=True)
    ap.add_argument("--json")
    ap.add_argument("--grid", default="6,10")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--size", default="450,800")
    args = ap.parse_args(argv)
    try:
        grid = tuple(int(v) for v in args.grid.split(","))
        size = tuple(int(v) for v in args.size.split(","))
        for p in (args.reference, args.render):
            if not Path(p).exists():
                raise DiffError(f"no such picture: {p}")
        res = run(args.reference, args.render, args.out, grid, args.top, size, args.json)
        print(f"sheet: {res['sheet']}   mean tile score {res['mean_tile_score']:.3f}")
        for i, t in enumerate(res["worst"], 1):
            print(f"  {i}. {t['text']}")
        return 0
    except (DiffError, ValueError, OSError) as error:
        print(f"diffmap: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
