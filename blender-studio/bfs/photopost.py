"""Photo finishing for stills: white balance, tone and colour matched to a reference by statistics, bloom, vignette, grain.

    python -m bfs.photopost grade --in <render.png> --reference <photo.jpg> --out <new .png>
           [--tone 1.0] [--colour 1.0] [--saturation 1.0] [--bloom 0.3] [--bloom-threshold 0.6] [--grain 0.012] [--vignette 0.15]
           [--sun x,y] [--sun-glow 0.6] [--sharpen 0.5]
    python -m bfs.photopost stats <picture>              the numbers the grade matches (luminance percentiles, tone colours)

Everything works in linear light. "tone" moves the render's luminance percentiles onto the reference's (a monotone curve:
no pixel of the reference is copied). "colour" matches the average colour of each tone band (shadows, mids, highlights) to
the reference's: a split-tone grade, again from statistics only. Bloom spreads the brightest parts as a soft glow (haze
and sun); --sun adds a wider glow centred on a pixel. Pure numpy and OpenCV (for the blurs); tests in
bfs\\tests\\test_photopost.py. The reference only supplies numbers; it is never blended into the picture.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from . import paths

PERCENTILES = (0.5, 2, 5, 10, 25, 50, 75, 90, 95, 99, 99.9)
BANDS = 8


class PostError(ValueError):
    pass


def to_linear(img8) -> np.ndarray:
    f = np.asarray(img8, dtype=np.float32) / 255.0
    return np.where(f <= 0.04045, f / 12.92, ((f + 0.055) / 1.055) ** 2.4).astype(np.float32)


def to_srgb8(lin) -> np.ndarray:
    lin = np.clip(np.asarray(lin, dtype=np.float32), 0.0, 1.0)
    s = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055)
    return np.clip(np.rint(s * 255.0), 0, 255).astype(np.uint8)


def luminance(lin) -> np.ndarray:
    return lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722


def white_balance(lin, gains) -> np.ndarray:
    return np.asarray(lin, dtype=np.float32) * np.asarray(gains, dtype=np.float32)[None, None, :]


def saturation(lin, factor) -> np.ndarray:
    y = luminance(lin)[..., None]
    return np.maximum(y + (lin - y) * float(factor), 0.0)


def stats(lin) -> dict:
    """Luminance percentiles and the average colour (as a ratio to the luminance) of each tone band."""
    y = luminance(lin)
    flat = lin.reshape(-1, 3)
    yf = y.reshape(-1)
    pct = {str(p): float(np.percentile(yf, p)) for p in PERCENTILES}
    edges = np.percentile(yf, np.linspace(0, 100, BANDS + 1))
    bands = []
    for i in range(BANDS):
        sel = (yf >= edges[i]) & (yf <= edges[i + 1]) if i == BANDS - 1 else (yf >= edges[i]) & (yf < edges[i + 1])
        if not sel.any():
            bands.append({"luminance": float(edges[i]), "ratio": [1.0, 1.0, 1.0]})
            continue
        mean = flat[sel].mean(axis=0)
        bands.append({"luminance": float(yf[sel].mean()), "ratio": [float(v) for v in mean / max(float(yf[sel].mean()), 1e-6)]})
    return {"percentiles": pct, "bands": bands}


def match_tone(lin, ref_stats, strength=1.0) -> np.ndarray:
    """Move the luminance percentiles of lin onto the reference's, with one monotone curve in log light, keeping each pixel's colour."""
    y = np.maximum(luminance(lin), 1e-6)
    src = np.array([np.percentile(y, p) for p in PERCENTILES])
    dst = np.array([ref_stats["percentiles"][str(p)] for p in PERCENTILES])
    src = np.maximum.accumulate(np.log(np.maximum(src, 1e-6)))
    dst = np.maximum.accumulate(np.log(np.maximum(dst, 1e-6)))
    src = src + np.arange(len(src)) * 1e-9                                      # strictly rising for interp
    mapped = np.exp(np.interp(np.log(y), src, dst, left=None, right=None))
    below, above = np.log(y) < src[0], np.log(y) > src[-1]
    mapped = np.where(below, np.exp(dst[0] + (np.log(y) - src[0])), mapped)       # outside the range: keep the slope
    mapped = np.where(above, np.exp(dst[-1] + (np.log(y) - src[-1])), mapped)
    gain = np.clip(mapped / y, 0.1, 10.0)
    gain = 1.0 + (gain - 1.0) * float(strength)
    return lin * gain[..., None]


def match_colour(lin, ref_stats, strength=1.0) -> np.ndarray:
    """Match the average colour of each tone band to the reference's: a split-tone grade made of numbers only."""
    mine = stats(lin)
    lum = np.array([b["luminance"] for b in mine["bands"]])
    ratio_mine = np.array([b["ratio"] for b in mine["bands"]])
    ratio_ref = np.array([b["ratio"] for b in ref_stats["bands"]])
    gains = ratio_ref / np.maximum(ratio_mine, 1e-6)
    gains = 1.0 + (np.clip(gains, 0.4, 2.5) - 1.0) * float(strength)
    y = np.maximum(luminance(lin), 1e-6)
    order = np.argsort(lum)
    out = np.empty_like(lin)
    for c in range(3):
        g = np.interp(np.log(y), np.log(np.maximum(lum[order], 1e-6)), gains[order, c])
        out[..., c] = lin[..., c] * g
    return out


def _blur(img, sigma):
    import cv2
    k = int(max(3, round(sigma * 6))) | 1
    return cv2.GaussianBlur(np.ascontiguousarray(img, dtype=np.float32), (k, k), sigma, borderType=cv2.BORDER_REFLECT)


def bloom(lin, threshold=0.6, strength=0.3, radii=(4.0, 14.0, 40.0), tint=(1.0, 0.97, 0.9)) -> np.ndarray:
    """Soft glow from everything brighter than the threshold (in linear light), at three scales."""
    y = luminance(lin)
    bright = np.maximum(lin - threshold, 0.0) * (y > threshold)[..., None]
    glow = sum(_blur(bright, r) for r in radii) / len(radii)
    return lin + float(strength) * glow * np.asarray(tint, dtype=np.float32)[None, None, :] * 3.0


def sun_glow(lin, pixel, strength=0.5, radius=0.18, tint=(1.0, 0.95, 0.85), core=0.0) -> np.ndarray:
    """A wide soft glow round the sun (radius as a share of the picture height), falling off smoothly; core > 0 adds a small
    bright disc at the centre (its radius is 1.2 percent of the picture height)."""
    h, w = lin.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot(xx - pixel[0], yy - pixel[1]) / (radius * h)
    glow = np.exp(-d * d * 3.0) * float(strength) + np.exp(-d * 9.0) * float(strength) * 0.5
    if core:
        dc = np.hypot(xx - pixel[0], yy - pixel[1]) / (0.012 * h)
        glow = glow + float(core) * np.exp(-dc * dc * 2.0) * 3.0
    return lin + glow[..., None] * np.asarray(tint, dtype=np.float32)[None, None, :]


def sharpen(lin, amount=0.5, sigma=1.1) -> np.ndarray:
    """Unsharp mask on the luminance (in linear light): thin twigs and edges get crisper; flat areas do not change."""
    y = luminance(lin)
    delta = (y - _blur(y, sigma)) * float(amount)
    return np.maximum(lin + delta[..., None], 0.0)


def clarity(lin, amount=0.4, sigma=9.0) -> np.ndarray:
    """Local contrast (the 'clarity' of phone cameras): the luminance minus its wide blur, added back. Dark twigs against a bright
    sky and leaf edges on the ground get more bite while the overall brightness stays. Run on a picture graded to the tone first."""
    y = luminance(lin)
    delta = (y - _blur(y, sigma)) * float(amount)
    gain = 1.0 + delta / np.maximum(y, 0.02)
    return np.maximum(lin * np.clip(gain, 0.4, 2.2)[..., None], 0.0)


def vignette(lin, strength=0.15) -> np.ndarray:
    h, w = lin.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2)) / math_sqrt2
    return lin * (1.0 - float(strength) * np.clip(d, 0, 1.2) ** 2)[..., None]


math_sqrt2 = 2 ** 0.5


def grain(lin, amount=0.012, seed=0) -> np.ndarray:
    """Film-like noise, stronger in the mid tones and weak in deep shadow and highlight (amount in linear light)."""
    rng = np.random.default_rng(seed)
    n = rng.normal(0.0, 1.0, lin.shape[:2]).astype(np.float32)
    n = _blur(n, 0.6)
    y = luminance(lin)
    weight = np.sqrt(np.clip(y, 0, 1)) * (1 - np.clip(y, 0, 1)) * 2.0 + 0.05
    return np.maximum(lin + (n * float(amount) * weight)[..., None], 0.0)


def grade(img8, reference8=None, tone=1.0, colour=1.0, sat=1.0, bloom_strength=0.0, bloom_threshold=0.6, grain_amount=0.0,
          vignette_strength=0.0, sun=None, sun_strength=0.0, seed=0, sharpen_amount=0.0, scale=1.0, sun_core=0.0, clarity_amount=0.0, micro_amount=0.0) -> np.ndarray:
    """The whole finish on an 8-bit RGB picture. Returns 8-bit RGB. With no reference only the generic steps run."""
    lin = to_linear(img8)
    if reference8 is not None:
        ref = stats(to_linear(reference8))
        if tone:
            lin = match_tone(lin, ref, tone)
        if colour:
            lin = match_colour(lin, ref, colour)
    if clarity_amount:
        lin = clarity(lin, clarity_amount, 9.0 * scale)
    if sharpen_amount:
        lin = sharpen(lin, sharpen_amount, 1.1 * scale)
    if micro_amount:
        lin = sharpen(lin, micro_amount, 0.6 * scale)          # a second, finer pass: one-pixel twigs
    if sat != 1.0:
        lin = saturation(lin, sat)
    if bloom_strength:
        lin = bloom(lin, bloom_threshold, bloom_strength, radii=tuple(r * scale for r in (4.0, 14.0, 40.0)))
    if sun is not None and (sun_strength or sun_core):
        lin = sun_glow(lin, sun, sun_strength, core=sun_core)
    if vignette_strength:
        lin = vignette(lin, vignette_strength)
    if grain_amount:
        lin = grain(lin, grain_amount, seed)
    return to_srgb8(lin)


def fresh(out) -> Path:
    out = Path(out).resolve()
    allowed = [(paths.repo_root() / name).resolve() for name in ("renders", "projects")]
    if not any(a in out.parents for a in allowed) or out.exists():
        raise PostError(f"--out is a new file under renders or projects: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def main(argv=None) -> int:
    from PIL import Image
    ap = argparse.ArgumentParser(prog="python -m bfs.photopost")
    sub = ap.add_subparsers(dest="command", required=True)
    g = sub.add_parser("grade")
    g.add_argument("--in", dest="src", required=True)
    g.add_argument("--reference")
    g.add_argument("--out", required=True)
    g.add_argument("--tone", type=float, default=1.0)
    g.add_argument("--colour", type=float, default=1.0)
    g.add_argument("--saturation", type=float, default=1.0)
    g.add_argument("--bloom", type=float, default=0.0)
    g.add_argument("--bloom-threshold", type=float, default=0.6)
    g.add_argument("--grain", type=float, default=0.0)
    g.add_argument("--sharpen", type=float, default=0.0)
    g.add_argument("--clarity", type=float, default=0.0, help="local contrast, 0.3 to 0.8 (wide unsharp on the luminance)")
    g.add_argument("--micro", type=float, default=0.0, help="a finer sharpen pass for one-pixel detail")
    g.add_argument("--scale", type=float, default=1.0, help="picture size against 900 pixels wide: scales the blur radii")
    g.add_argument("--vignette", type=float, default=0.0)
    g.add_argument("--sun", help="x,y pixel of the sun")
    g.add_argument("--sun-glow", type=float, default=0.0)
    g.add_argument("--sun-core", type=float, default=0.0, help="a small bright disc at the sun pixel")
    s = sub.add_parser("stats")
    s.add_argument("picture")
    args = ap.parse_args(argv)
    try:
        if args.command == "stats":
            print(json.dumps(stats(to_linear(np.asarray(Image.open(args.picture).convert("RGB")))), indent=1))
            return 0
        out = fresh(args.out)
        img = np.asarray(Image.open(args.src).convert("RGB"))
        ref = None
        if args.reference:
            ref_img = Image.open(args.reference).convert("RGB")
            ref = np.asarray(ref_img)
        sun = tuple(float(v) for v in args.sun.split(",")) if args.sun else None
        done = grade(img, ref, args.tone, args.colour, args.saturation, args.bloom, args.bloom_threshold, args.grain, args.vignette, sun, args.sun_glow, sharpen_amount=args.sharpen, scale=args.scale, sun_core=args.sun_core, clarity_amount=args.clarity, micro_amount=args.micro)
        Image.fromarray(done).save(out)
        print(json.dumps({"out": str(out)}))
        return 0
    except (PostError, OSError, ValueError) as error:
        print(f"photopost: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
