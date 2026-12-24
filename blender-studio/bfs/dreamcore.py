"""Dreamcore / liminal look check for a rendered still: twelve measured traits, each with a house range and a fix.

    python -m bfs.dreamcore check --image <render.png> [--profile dusk|day] [--out <new report.json>]
    python -m bfs.dreamcore compare --a <old.png> --b <new.png> [--profile dusk|day]

Where the traits come from: the 2026-12-06 research for project DRMC (vault note
06-Projects/Blender-Studio/Frameworks/Dreamcore-Look.md). The sources describe the look in words: soft, hazy, nostalgic
light, one glowing element, lifted blacks, muted colour with one or two saturated accents, quiet symmetric framing, light
grain, no horror cues. Every number below is a HOUSE VALUE we chose to turn those words into checks. None of them is a
sourced threshold. Tune them against renders the owner approves, in RANGES below only.

"dusk" (default) is for a scene lit at dusk by warm lamps against cool blue. "day" is the "eternal 3 p.m." version:
brighter, and warm/cool split not required.

Exit 0: every check passes. Exit 1: one or more checks fail (each names its fix). Exit 2: the picture could not be read.
Pure numpy + scipy; the picture is only read. Tests: bfs\\tests\\test_dreamcore.py.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, gaussian_filter, uniform_filter

WORK_W = 640          # pictures are measured at this width (grain is measured at full size)

# check -> (low, high) per profile. None = no bound. HOUSE VALUES, see the module text.
RANGES = {
    "dusk": {
        "luma_mean": (0.34, 0.60),
        "black_lift": (0.06, None),
        "glow_fraction": (0.002, 0.05),
        "glow_halo": (0.10, None),
        "sat_median": (0.10, 0.36),
        "sat_accent": (None, 0.05),
        "split_tone": (0.025, None),
        "symmetry": (0.55, None),
        "centre_balance": (None, 0.05),
        "vignette": (0.50, 0.92),
        "grain": (0.003, 0.030),
        "horror_red": (None, 0.010),
    },
    "day": {
        "luma_mean": (0.45, 0.68),
        "black_lift": (0.08, None),
        "glow_fraction": (0.005, 0.08),
        "glow_halo": (0.10, None),
        "sat_median": (0.10, 0.36),
        "sat_accent": (None, 0.05),
        "split_tone": (None, None),
        "symmetry": (0.55, None),
        "centre_balance": (None, 0.05),
        "vignette": (0.60, 0.95),
        "grain": (0.003, 0.030),
        "horror_red": (None, 0.010),
    },
}

WHY = {
    "luma_mean": "dreamcore light is soft and airy; a muddy frame reads as horror, a blown one as overexposed",
    "black_lift": "no true blacks: shadows stay lifted and hazy",
    "glow_fraction": "one element should glow (a door of sky, a lamp): some white, but not a blown frame",
    "glow_halo": "the glowing element bleeds a soft halo into the haze around it",
    "sat_median": "colour is muted and faded overall",
    "sat_accent": "saturated colour only on one or two accents (a balloon, the water)",
    "split_tone": "warm lamp light against cool shadow (the brief's amber vs twilight blue)",
    "symmetry": "quiet, centred, near-symmetric framing (a single vanishing point)",
    "centre_balance": "the weight of the light sits on the centre line",
    "vignette": "a gentle vignette: corners darker than the centre, but not a tunnel",
    "grain": "gentle film grain: present, but not noise",
    "horror_red": "no large dark-red areas (a horror cue)",
}

FIX = {
    "luma_mean": "raise or lower exposure / lamp power; check the haze density",
    "black_lift": "lift blacks in the grade (offset) or add fill light / haze",
    "glow_fraction": "make one element brighter (door light, sky strength) so it clips a little; or lower if the frame is blown",
    "glow_halo": "raise Glare (fog glow) mix or haze density near the bright element",
    "sat_median": "lower saturation in the grade (HueSat) or desaturate wall and floor colours",
    "sat_accent": "keep strong colour to the accents; desaturate large surfaces",
    "split_tone": "warmer lamps / highlight gain, cooler fill / shadow offset",
    "symmetry": "centre the camera on the hall axis and balance props left and right",
    "centre_balance": "centre the camera (x = 0) or move the brightest element to the centre line",
    "vignette": "adjust the vignette ellipse strength in the compositor",
    "grain": "adjust the grain overlay strength",
    "horror_red": "lighten or desaturate dark red surfaces",
}

NOT_CHECKED = [
    "camera tilt (horizon level within 2 degrees): read the camera rotation in the .blend",
    "whether it feels nostalgic rather than eerie: the owner's eye",
    "people, text or logos in frame: the build script must not make any",
    "hyperreal materials and imperfections: run python -m bfs.hyperreal check on the .blend",
]


class DreamError(ValueError):
    pass


def load(path) -> np.ndarray:
    try:
        img = Image.open(path).convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise DreamError(f"cannot read {path}: {e}") from e
    return np.asarray(img).astype(np.float32) / 255.0


def _resize(img, width=WORK_W) -> np.ndarray:
    h, w, _ = img.shape
    if w <= width:
        return img
    im = Image.fromarray((img * 255 + 0.5).astype(np.uint8)).resize((width, max(1, round(h * width / w))), Image.LANCZOS)
    return np.asarray(im).astype(np.float32) / 255.0


def luma(rgb) -> np.ndarray:
    return rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32)


def hsv_sv(rgb):
    mx = rgb.max(-1)
    mn = rgb.min(-1)
    s = np.where(mx > 1e-6, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    return s, mx


def measure(img) -> dict:
    """All twelve values for a float RGB picture in 0..1 (display-encoded, as saved)."""
    full = img
    img = _resize(img)
    h, w, _ = img.shape
    y = luma(img)
    s, v = hsv_sv(img)
    m = {}
    m["luma_mean"] = float(y.mean())
    m["black_lift"] = float(np.percentile(y, 5))
    glow = y >= 0.96
    m["glow_fraction"] = float(glow.mean())
    if glow.sum() >= 20:  # a halo needs a real glowing element, not a few hot pixels
        ring = binary_dilation(glow, iterations=max(3, w // 40)) & ~binary_dilation(glow, iterations=2)
        m["glow_halo"] = float(y[ring].mean() - np.median(y)) if ring.any() else 0.0
    else:
        m["glow_halo"] = 0.0
    m["sat_median"] = float(np.median(s))
    m["sat_accent"] = float(((s > 0.6) & (v > 0.25)).mean())
    r_b = img[..., 0] - img[..., 2]
    hi = y >= np.percentile(y, 90)
    mid = (y >= np.percentile(y, 20)) & (y <= np.percentile(y, 50))
    m["split_tone"] = float(r_b[hi].mean() - r_b[mid].mean()) if hi.any() and mid.any() else 0.0
    small = gaussian_filter(y, 2.0)
    a = small - small.mean()
    b = a[:, ::-1]
    m["symmetry"] = float((a * b).sum() / max(np.sqrt((a * a).sum() * (b * b).sum()), 1e-9))
    xs = np.arange(w, dtype=np.float32)
    m["centre_balance"] = float(abs((y.sum(0) * xs).sum() / max(y.sum(), 1e-9) - (w - 1) / 2) / w)
    ch, cw = max(1, int(h * 0.12)), max(1, int(w * 0.12))
    corners = np.concatenate([y[:ch, :cw].ravel(), y[:ch, -cw:].ravel(), y[-ch:, :cw].ravel(), y[-ch:, -cw:].ravel()])
    centre = y[int(h * 0.35):int(h * 0.65), int(w * 0.35):int(w * 0.65)]
    m["vignette"] = float(corners.mean() / max(centre.mean(), 1e-6))
    m["grain"] = grain_level(full)
    m["horror_red"] = float(((img[..., 0] > 1.6 * img[..., 1]) & (img[..., 0] > 1.6 * img[..., 2]) & (v < 0.45)
                             & (v > 0.05)).mean())
    return m


def grain_level(img) -> float:
    """Std of the fine detail in flat parts of the picture (a 512 px crop from the middle, full resolution)."""
    h, w, _ = img.shape
    c = min(512, h, w)
    y0, x0 = (h - c) // 2, (w - c) // 2
    y = luma(img[y0:y0 + c, x0:x0 + c])
    hp = y - gaussian_filter(y, 1.5)
    smooth = gaussian_filter(y, 4.0)
    gy, gx = np.gradient(smooth)
    grad = np.hypot(gx, gy)
    flat = grad <= np.percentile(grad, 40)
    local = np.sqrt(np.maximum(uniform_filter(hp * hp, 9), 0))
    return float(np.median(local[flat])) if flat.any() else float(local.mean())


def judge(values: dict, profile="dusk") -> dict:
    if profile not in RANGES:
        raise DreamError(f"profile must be one of {', '.join(RANGES)}")
    checks = []
    for key, (lo, hi) in RANGES[profile].items():
        val = values[key]
        ok = (lo is None or val >= lo) and (hi is None or val <= hi)
        side = "" if ok else ("too low" if lo is not None and val < lo else "too high")
        checks.append({"check": key, "value": round(val, 4), "range": [lo, hi], "pass": ok, "side": side,
                       "why": WHY[key], "fix": "" if ok else FIX[key]})
    fails = [c for c in checks if not c["pass"]]
    return {"profile": profile, "house_values": True, "checks": checks, "fails": len(fails),
            "not_checked": NOT_CHECKED, "exit": 1 if fails else 0}


def check_file(path, profile="dusk") -> dict:
    rep = judge(measure(load(path)), profile)
    rep["image"] = str(path)
    return rep


def fresh(out) -> Path:
    p = Path(out)
    if p.exists():
        raise DreamError(f"{p} exists: reports are never overwritten, pick a new name")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _table(rep) -> str:
    lines = [f"{'check':16} {'value':>8}  {'range':16} result"]
    for c in rep["checks"]:
        lo, hi = c["range"]
        rng = f"{'' if lo is None else lo}..{'' if hi is None else hi}"
        lines.append(f"{c['check']:16} {c['value']:8.4f}  {rng:16} {'ok' if c['pass'] else 'FAIL ' + c['side'] + ': ' + c['fix']}")
    lines.append(f"{rep['fails']} fail(s), profile {rep['profile']} (house values, not sourced thresholds)")
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m bfs.dreamcore", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--image", required=True)
    c.add_argument("--profile", default="dusk", choices=sorted(RANGES))
    c.add_argument("--out")
    c.add_argument("--json", action="store_true")
    d = sub.add_parser("compare")
    d.add_argument("--a", required=True)
    d.add_argument("--b", required=True)
    d.add_argument("--profile", default="dusk", choices=sorted(RANGES))
    a = p.parse_args(argv)
    try:
        if a.cmd == "check":
            rep = check_file(a.image, a.profile)
            if a.out:
                fresh(a.out).write_text(json.dumps(rep, indent=2), encoding="utf-8")
            print(json.dumps(rep, indent=2) if a.json else _table(rep))
            return rep["exit"]
        ra, rb = check_file(a.a, a.profile), check_file(a.b, a.profile)
        print(f"{'check':16} {'a':>8} {'b':>8}  change")
        for x, y in zip(ra["checks"], rb["checks"]):
            mark = "fixed" if (not x["pass"] and y["pass"]) else "broke" if (x["pass"] and not y["pass"]) else ""
            print(f"{x['check']:16} {x['value']:8.4f} {y['value']:8.4f}  {mark}")
        print(f"fails: a {ra['fails']}, b {rb['fails']}")
        return rb["exit"]
    except DreamError as e:
        print(f"dreamcore: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
