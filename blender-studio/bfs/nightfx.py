"""Night GFX finish for a graded still: anamorphic light streaks, a night colour grade and a radial zoom blur.

    python -m bfs.nightfx finish --in <graded.png> --out renders\\<project>\\<name>.png
        [--streak 0.9] [--thresh 0.86] [--tint 0.78 0.5 1.0]
        [--zoom 0.022] [--centre 0.37 0.60] [--r0 0.2] [--r1 0.95] [--protect x0 y0 x1 y1 ...]
        [--small 1920 1080]

Learned on SPRA (the owner's wide banner, 2026-12-07). Run it after `python -m bfs.photopost grade` (and any cinematic
pass). Streaks: the brightest pixels (luminance over --thresh, mask squared) are box-blurred along rows three times at
two widths and added back, tinted. Night grade: shadows pushed toward blue-violet, highlights a touch warm, colour x1.1.
Zoom blur: an average of 14 copies scaled about the centre (up to 1 + zoom), mixed in by a smoothstep from radius r0 to
r1 (radius 1 = 0.6 of the frame), so the subject stays sharp and the edges streak outward. --protect keeps boxes
(fractions of the frame) sharp: text on signs at the frame edge smears under the zoom, so protect it.

Measured limits from SPRA: streak 0.45 / thresh 0.82 was too faint; 1.1 / 0.72 made a blob over the headlight; 0.9 /
0.86 was kept. Zoom 0.035 smeared the shop sign; 0.022 with r0/r1 0.2/0.95 was kept.

Writes only new files (never over one). With --small W H it also writes <out>_WxH.png and .jpg (Lanczos, JPEG q95).
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def hblur(a, r):
    """Box blur along rows, radius r pixels (cumulative sum), run three times for a soft falloff."""
    for _ in range(3):
        c = np.cumsum(np.pad(a, ((0, 0), (r + 1, r), (0, 0)), mode="edge"), axis=1)
        a = (c[:, 2 * r + 1:] - c[:, :-2 * r - 1]) / (2 * r + 1)
    return a


def streaks(a, streak=0.9, thresh=0.86, tint=(0.78, 0.5, 1.0)):
    """a: float RGB in 0..1. Adds horizontal streaks from pixels brighter than thresh."""
    lum = a @ LUMA
    hot = (np.clip((lum - thresh) / (1 - thresh), 0, 1) ** 2)[..., None] * a
    w = a.shape[1]
    s1 = hblur(hot, max(2, w // 60))
    s2 = hblur(hot, max(4, w // 14))
    return a + (s1 * 0.6 + s2 * 0.9) * np.asarray(tint, dtype=np.float32) * streak


def night_grade(a, sat=1.1, lum=None):
    """lum: the luminance to grade by; finish() passes the one from before the streaks (as the SPRA banner did)."""
    lum = a @ LUMA if lum is None else lum
    sh = (1 - lum)[..., None] ** 2
    hi = lum[..., None] ** 2
    a = a + sh * np.array([0.004, -0.002, 0.022], dtype=np.float32) + hi * np.array([0.02, 0.008, -0.01], dtype=np.float32)
    g = (a @ LUMA)[..., None]
    return g + (a - g) * sat


def zoom_mask(w, h, cx, cy, r0=0.2, r1=0.95, protect=()):
    """0 = keep sharp, 1 = full zoom blur. protect: (x0, y0, x1, y1) boxes in frame fractions forced to 0."""
    px, py = cx * w, cy * h
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.hypot((xx - px) / w, (yy - py) / h) / 0.6
    t = np.clip((r - r0) / (r1 - r0), 0, 1)
    m = t * t * (3 - 2 * t)
    for x0, y0, x1, y1 in protect:
        m[int(y0 * h):int(np.ceil(y1 * h)), int(x0 * w):int(np.ceil(x1 * w))] = 0.0
    return m


def zoom_blur(im, cx, cy, amount, n=14, r0=0.2, r1=0.95, protect=()):
    w, h = im.size
    px, py = cx * w, cy * h
    base = np.asarray(im, dtype=np.float32)
    acc = base.copy()
    for k in range(1, n + 1):
        s = 1.0 + amount * k / n
        big = im.resize((round(w * s), round(h * s)), Image.BICUBIC)
        left, top = round(px * s - px), round(py * s - py)
        acc += np.asarray(big.crop((left, top, left + w, top + h)), dtype=np.float32)
    m = zoom_mask(w, h, cx, cy, r0, r1, protect)[..., None]
    out = base * (1 - m) + (acc / (n + 1)) * m
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def finish(im, streak=0.9, thresh=0.86, tint=(0.78, 0.5, 1.0), zoom=0.022, centre=(0.37, 0.60), r0=0.2, r1=0.95,
           protect=()):
    a = np.asarray(im.convert("RGB"), dtype=np.float32) / 255.0
    a = night_grade(streaks(a, streak, thresh, tint), lum=a @ LUMA)
    graded = Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))
    if zoom <= 0:
        return graded
    return zoom_blur(graded, centre[0], centre[1], zoom, r0=r0, r1=r1, protect=protect)


def fresh(p):
    p = Path(p)
    if p.exists():
        raise SystemExit(f"refused: {p} exists, pick a new name")
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bfs.nightfx")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("finish")
    f.add_argument("--in", dest="src", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--streak", type=float, default=0.9)
    f.add_argument("--thresh", type=float, default=0.86)
    f.add_argument("--tint", type=float, nargs=3, default=[0.78, 0.5, 1.0])
    f.add_argument("--zoom", type=float, default=0.022)
    f.add_argument("--centre", type=float, nargs=2, default=[0.37, 0.60])
    f.add_argument("--r0", type=float, default=0.2)
    f.add_argument("--r1", type=float, default=0.95)
    f.add_argument("--protect", type=float, nargs="+", default=[], help="boxes x0 y0 x1 y1 ... in frame fractions")
    f.add_argument("--small", type=int, nargs=2, metavar=("W", "H"))
    a = ap.parse_args(argv)
    if len(a.protect) % 4:
        ap.error("--protect takes groups of four numbers")
    out = fresh(a.out)
    extra = []
    if a.small:
        stem = out.with_name(f"{out.stem}_{a.small[0]}x{a.small[1]}")
        extra = [fresh(stem.with_suffix(".png")), fresh(stem.with_suffix(".jpg"))]
    boxes = [tuple(a.protect[i:i + 4]) for i in range(0, len(a.protect), 4)]
    im = finish(Image.open(a.src), a.streak, a.thresh, tuple(a.tint), a.zoom, tuple(a.centre), a.r0, a.r1, boxes)
    im.save(out)
    print(out, im.size)
    if extra:
        sm = im.resize(tuple(a.small), Image.LANCZOS)
        sm.save(extra[0])
        sm.save(extra[1], quality=95, subsampling=0)
        for p in extra:
            print(p, sm.size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
