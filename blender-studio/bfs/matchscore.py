"""How close a render is to a reference picture, as one score and a ranked list of what to fix.

    python -m bfs.matchscore REFERENCE RENDER [--regions regions.json] [--json out.json] [--size 450,800]

Pure Python (numpy and Pillow). Both pictures are brought to the same size first. The checks:

    band_luma_N        mean linear luminance of each tenth of the picture from the top (where the picture is too dark or bright)
    edge_band_N        edge density of each tenth (fine detail: twigs, leaves, grain; a smooth render has less)
    pct_P              luminance percentiles (the tone curve: crushed shadows, blown highlights)
    contrast_band_N    luminance spread of each tenth over its mean: depth (haze) lowers it with distance
    ground_dapple      spread of the lower 40 percent over its mean: the sun-and-shade patching of the ground
    ground_glint       the share of bright specks in the lower 40 percent: wet gloss, frost, sunlit patches
    mean_colour        the average colour, as a cast (warm or cool) in sRGB
    sat_global         how saturated the picture is
    shadow_cast, highlight_cast   blue minus red in the dark fifth and the bright fifth (cool shadows, warm light)
    region:NAME        mean colour and brightness of named boxes (u0, v0, u1, v1 as fractions), from --regions

Each check has a reference value, our value, a penalty (0 is a match; the penalty grows with the log ratio or the colour
distance, capped) and a `fix` hint that says which part of a scene usually moves it. The score is 100 minus the weighted
mean penalty, so it falls as the render drifts from the reference. It is a measure of statistics, not of looks: two pictures
can match every number and still look different, so always look at them side by side (`bfs.diffmap` shows where).
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

BANDS = 10
PERCENTILES = (5, 25, 50, 75, 95)
HINTS = {
    "band_up": "sky strength, haze density or exposure (the top of the picture)",
    "band_mid": "haze density, tree trunk colour, far ground",
    "band_low": "ground colour gain, wet gloss, specular, sun on the ground",
    "edge_up": "tree density, branch segments, twig order (detail against the sky)",
    "edge_mid": "tree density in the haze, undergrowth, brush",
    "edge_low": "leaves, twigs and stones on the ground; ground bump",
    "pct": "exposure and the tone grade; sun strength for the top percentiles",
    "colour": "sky and haze colour, ground palette, grade colour gain",
    "sat": "palette saturation, grade colour amount",
    "region": "the material or object in that box",
    "depth": "haze density and colour, far trees' brightness (distant things lose contrast and drift towards the sky colour)",
    "dapple": "tree and branch shadows on the ground: branch thickness and number, where the sun gaps are, soft sun size",
    "glint": "wet patches, specular, frost glints, sunlit mud; bright specks on leaves",
}


class MatchError(ValueError):
    pass


def load_rgb(path, size=None) -> np.ndarray:
    """A picture as float RGB in 0..1, resized to size=(w, h) when given."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    if size is not None and im.size != tuple(size):
        im = im.resize(tuple(size), Image.LANCZOS)
    return np.asarray(im, dtype=np.float32) / 255.0


def srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def luminance(rgb):
    lin = srgb_to_linear(rgb)
    return lin[..., 0] * 0.2126 + lin[..., 1] * 0.7152 + lin[..., 2] * 0.0722


def saturation(rgb):
    mx, mn = rgb.max(axis=-1), rgb.min(axis=-1)
    return np.where(mx > 1e-6, (mx - mn) / np.maximum(mx, 1e-6), 0.0)


def edge_map(luma):
    gx = np.abs(np.diff(luma, axis=1))[:-1]
    gy = np.abs(np.diff(luma, axis=0))[:, :-1]
    return np.hypot(gx, gy)


def analyse(rgb, regions=None) -> dict:
    """The numbers of one picture: bands, edge density, percentiles, colour, saturation, casts, regions."""
    h, w, _ = rgb.shape
    luma = luminance(rgb)
    edge = edge_map(luma)
    out = {"size": [w, h],
           "bands": [float(luma[i * h // BANDS:(i + 1) * h // BANDS].mean()) for i in range(BANDS)],
           "edge": [float(edge[i * (h - 1) // BANDS:(i + 1) * (h - 1) // BANDS].mean()) for i in range(BANDS)],
           "percentiles": {str(p): float(np.percentile(luma, p)) for p in PERCENTILES},
           "mean_srgb": [float(v) for v in rgb.reshape(-1, 3).mean(0)],
           "saturation": float(saturation(rgb).mean())}
    lo, hi = luma <= np.percentile(luma, 20), luma >= np.percentile(luma, 80)       # >= and <=: a flat picture still has a dark and a bright fifth
    out["shadow_cast"] = float((rgb[lo][:, 2] - rgb[lo][:, 0]).mean()) if lo.any() else 0.0
    out["highlight_cast"] = float((rgb[hi][:, 2] - rgb[hi][:, 0]).mean()) if hi.any() else 0.0
    mean_b = np.array(out["bands"])
    out["contrast"] = [float(luma[i * h // BANDS:(i + 1) * h // BANDS].std() / (m + 0.01)) for i, m in enumerate(mean_b)]          # depth: haze lowers it far away
    low = luma[int(0.6 * h):]
    out["ground_dapple"] = float(low.std() / (low.mean() + 0.01))                                          # sun and shade patches on the ground
    out["ground_glint"] = float((low > 0.35).mean())                                                         # share of bright specks: wet gloss, frost, sun patches
    reg = {}
    for name, (u0, v0, u1, v1) in (regions or {}).items():
        box = rgb[int(v0 * h):max(int(v0 * h) + 1, int(v1 * h)), int(u0 * w):max(int(u0 * w) + 1, int(u1 * w))].reshape(-1, 3)
        reg[name] = {"srgb": [float(v) for v in box.mean(0)], "luma": float(luminance(box).mean())}
    out["regions"] = reg
    return out


def _ratio_penalty(ref, ours, floor=0.004, full=1.0):
    """0 when equal; 1 when one is e times the other (log ratio); capped at 2."""
    r = math.log((ours + floor) / (ref + floor))
    return min(2.0, abs(r) / full), r


def _hint_for_band(i):
    return HINTS["band_up"] if i < 3 else HINTS["band_mid"] if i < 6 else HINTS["band_low"]


def _hint_for_edge(i):
    return HINTS["edge_up"] if i < 3 else HINTS["edge_mid"] if i < 6 else HINTS["edge_low"]


def compare(ref: dict, ours: dict) -> dict:
    """Checks, ranked by penalty, and the score. ref and ours come from analyse()."""
    checks = []

    def add(name, a, b, penalty, signed, hint, weight=1.0, fmt="{:.4f}"):
        words = "too bright" if signed > 0 else "too dark"
        checks.append({"name": name, "reference": a, "render": b, "penalty": round(float(penalty), 4), "signed": round(float(signed), 4), "weight": weight,
                       "hint": hint, "reference_text": fmt.format(a) if isinstance(a, float) else a, "render_text": fmt.format(b) if isinstance(b, float) else b,
                       "direction": words})

    for i in range(BANDS):
        p, s = _ratio_penalty(ref["bands"][i], ours["bands"][i])
        add(f"band_luma_{i}", ref["bands"][i], ours["bands"][i], p, s, _hint_for_band(i), 1.0)
    for i in range(BANDS):
        p, s = _ratio_penalty(ref["edge"][i], ours["edge"][i], floor=0.003)
        c = {"name": f"edge_band_{i}", "reference": ref["edge"][i], "render": ours["edge"][i], "penalty": round(float(p), 4), "signed": round(float(s), 4),
             "weight": 0.8, "hint": _hint_for_edge(i), "direction": "too much detail" if s > 0 else "too little detail"}
        c["reference_text"], c["render_text"] = f"{ref['edge'][i]:.4f}", f"{ours['edge'][i]:.4f}"
        checks.append(c)
    for k in ref["percentiles"]:
        p, s = _ratio_penalty(ref["percentiles"][k], ours["percentiles"][k], floor=0.01)
        add(f"pct_{k}", ref["percentiles"][k], ours["percentiles"][k], p, s, HINTS["pct"], 0.7)
    for i in range(BANDS):
        p, sg = _ratio_penalty(ref["contrast"][i], ours["contrast"][i], floor=0.05)
        checks.append({"name": f"contrast_band_{i}", "reference": ref["contrast"][i], "render": ours["contrast"][i], "penalty": round(float(p), 4), "signed": round(float(sg), 4),
                       "weight": 0.5, "hint": HINTS["depth"], "direction": "too contrasty" if sg > 0 else "too flat (haze or fog too even)",
                       "reference_text": f"{ref['contrast'][i]:.3f}", "render_text": f"{ours['contrast'][i]:.3f}"})
    for key, hint, weight, floor in (("ground_dapple", HINTS["dapple"], 1.0, 0.05), ("ground_glint", HINTS["glint"], 0.8, 0.01)):
        p, sg = _ratio_penalty(ref[key], ours[key], floor=floor)
        checks.append({"name": key, "reference": ref[key], "render": ours[key], "penalty": round(float(p), 4), "signed": round(float(sg), 4), "weight": weight, "hint": hint,
                       "direction": ("too much" if sg > 0 else "too little") + (" light and shade patching" if key == "ground_dapple" else " bright specks"),
                       "reference_text": f"{ref[key]:.3f}", "render_text": f"{ours[key]:.3f}"})
    d = np.array(ours["mean_srgb"]) - np.array(ref["mean_srgb"])
    dist = float(np.linalg.norm(d))
    warm = float(d[0] - d[2])
    checks.append({"name": "mean_colour", "reference": ref["mean_srgb"], "render": ours["mean_srgb"], "penalty": round(min(2.0, dist / 0.08), 4), "signed": round(warm, 4),
                   "weight": 1.0, "hint": HINTS["colour"], "direction": "too warm" if warm > 0 else "too cool",
                   "reference_text": "%.3f %.3f %.3f" % tuple(ref["mean_srgb"]), "render_text": "%.3f %.3f %.3f" % tuple(ours["mean_srgb"])})
    sp = min(2.0, abs(ours["saturation"] - ref["saturation"]) / 0.08)
    checks.append({"name": "sat_global", "reference": ref["saturation"], "render": ours["saturation"], "penalty": round(sp, 4),
                   "signed": round(ours["saturation"] - ref["saturation"], 4), "weight": 0.8, "hint": HINTS["sat"],
                   "direction": "too saturated" if ours["saturation"] > ref["saturation"] else "too grey",
                   "reference_text": f"{ref['saturation']:.3f}", "render_text": f"{ours['saturation']:.3f}"})
    for key in ("shadow_cast", "highlight_cast"):
        dd = ours[key] - ref[key]
        checks.append({"name": key, "reference": ref[key], "render": ours[key], "penalty": round(min(2.0, abs(dd) / 0.05), 4), "signed": round(dd, 4), "weight": 0.5,
                       "hint": HINTS["colour"], "direction": "too cool" if dd > 0 else "too warm", "reference_text": f"{ref[key]:.3f}", "render_text": f"{ours[key]:.3f}"})
    for name, r in (ref.get("regions") or {}).items():
        o = (ours.get("regions") or {}).get(name)
        if o is None:
            continue
        p, s = _ratio_penalty(r["luma"], o["luma"], floor=0.01)
        dist = float(np.linalg.norm(np.array(o["srgb"]) - np.array(r["srgb"])))
        pen = min(2.0, 0.5 * p + 0.5 * min(2.0, dist / 0.1))
        checks.append({"name": f"region:{name}", "reference": r["srgb"], "render": o["srgb"], "penalty": round(pen, 4), "signed": round(s, 4), "weight": 1.2,
                       "hint": HINTS["region"] + f" ({name})", "direction": "too bright" if s > 0 else "too dark",
                       "reference_text": "#%02x%02x%02x" % tuple(int(v * 255) for v in r["srgb"]), "render_text": "#%02x%02x%02x" % tuple(int(v * 255) for v in o["srgb"])})
    total_w = sum(c["weight"] for c in checks)
    mean_pen = sum(c["penalty"] * c["weight"] for c in checks) / max(total_w, 1e-9)
    score = max(0.0, 100.0 * (1.0 - mean_pen / 1.0))
    ranked = sorted(checks, key=lambda c: -c["penalty"] * c["weight"])
    return {"score": round(score, 2), "mean_penalty": round(mean_pen, 4), "checks": ranked}


def score_files(reference, render, regions=None, size=(450, 800)) -> dict:
    ref = analyse(load_rgb(reference, size), regions)
    ours = analyse(load_rgb(render, size), regions)
    out = compare(ref, ours)
    out["reference_file"], out["render_file"], out["size"] = str(reference), str(render), list(size)
    return out


def report(result, top=12) -> str:
    lines = [f"match score {result['score']:.1f} / 100   (mean penalty {result['mean_penalty']:.3f}; 0 penalty = same numbers)", "worst checks:"]
    for c in result["checks"][:top]:
        if c["penalty"] < 0.05:
            break
        lines.append(f"  {c['name']:<22} ref {c['reference_text']:<18} render {c['render_text']:<18} {c['direction']:<16} -> {c['hint']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.matchscore")
    ap.add_argument("reference")
    ap.add_argument("render")
    ap.add_argument("--regions", help="JSON {name: [u0, v0, u1, v1]} boxes as fractions of the picture")
    ap.add_argument("--json", help="write the full result here (a new file)")
    ap.add_argument("--size", default="450,800")
    ap.add_argument("--top", type=int, default=12)
    args = ap.parse_args(argv)
    try:
        regions = json.loads(Path(args.regions).read_text(encoding="utf-8")) if args.regions else None
        size = tuple(int(v) for v in args.size.split(","))
        for p in (args.reference, args.render):
            if not Path(p).exists():
                raise MatchError(f"no such picture: {p}")
        result = score_files(args.reference, args.render, regions, size)
        if args.json:
            out = Path(args.json)
            if out.exists():
                raise MatchError(f"refused: {out} exists; give a new file name")
            out.write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(report(result, args.top))
        return 0
    except (MatchError, ValueError, OSError) as error:
        print(f"matchscore: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
