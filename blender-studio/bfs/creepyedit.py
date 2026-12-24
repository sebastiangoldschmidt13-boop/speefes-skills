"""Creepy finish for rendered walk frames: cold desaturated grade that darkens over time, heavy grain and chroma noise,
VHS-like colour bleed, a vignette that pulses like a heartbeat late on, light jitter in step with the walk's flicker,
and hits (shake, glitch bands, colour split, a dark frame) on the walk's events. No text is ever drawn.

    python -m bfs.creepyedit apply --frames <folder of walk_####.jpg> --walk <walk.json> --out <new folder>
                                   [--strength 1.0] [--quality 92]
    python -m bfs.creepyedit still --image <png> --out <new png> [--strength 1.0] [--t 0]

Events come from the walk (bfs.povwalk): sounds.door.slam = big hit (shake, glitch, flash), the end of the last phone
ring = one dark frame, light keys with flicker = brightness jitter, sounds.end_silence = fade to black. Every amount
is a house value. Frames are only read; the output folder must be new. Tests: bfs\\tests\\test_creepyedit.py.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, shift as nd_shift


class EditError(ValueError):
    pass


def events_from_walk(walk) -> dict:
    snd = walk.get("sounds", {})
    ev = {"slam": None, "cut": None, "end": float(snd.get("end_silence", walk["seconds"] + 1)), "flicker": []}
    if "door" in snd and "slam" in snd["door"]:
        ev["slam"] = float(snd["door"]["slam"])
    if "phone" in snd and snd["phone"].get("rings"):
        ev["cut"] = float(snd["phone"]["rings"][-1][1])
    for L in walk.get("lights", []):
        keys = L.get("keys", [])
        dips = [k for k in keys if 0 < k[1] < 0.95]
        if dips:
            ev["flicker"].append((dips[0][0], dips[-1][0]))
    ev["seconds"] = float(walk["seconds"])
    return ev


def grade(img, t, ev, strength=1.0, seed=0):
    """img float RGB 0..1 (display). Returns the finished frame."""
    h, w, _ = img.shape
    rng = np.random.default_rng(seed)
    T = ev.get("seconds", 15.0)
    dread = min(1.0, max(0.0, t / T)) ** 1.4 * strength          # creeps up through the clip
    y = img @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    # cold, sickly grade: desaturate, push shadows green-cyan, cool the highlights slightly
    sat = 0.62 - 0.22 * dread
    out = y[..., None] + (img - y[..., None]) * sat
    shadow = np.clip(1 - y * 1.6, 0, 1)[..., None]
    out = out + shadow * np.array([-0.018, 0.012, 0.010]) * (1 + dread)
    out = out * np.array([0.97, 1.0, 1.02])
    # darker as it goes, with a little crush in the toe
    expo = 1.0 - 0.28 * dread
    out = np.clip(out * expo, 0, 1)
    out = np.clip((out - 0.02 * strength) / (1 - 0.02 * strength), 0, 1) ** (1.0 + 0.12 * strength)
    # flicker jitter
    for a, b in ev.get("flicker", []):
        if a <= t <= b:
            out = out * (1 - 0.06 * strength * rng.random())
    # VHS-like colour bleed: red one way, blue the other, then a soft horizontal smear
    sh = max(1, round(w / 540))
    out[..., 0] = np.roll(out[..., 0], sh, axis=1)
    out[..., 2] = np.roll(out[..., 2], -sh, axis=1)
    out = 0.75 * out + 0.25 * gaussian_filter(out, (0, 1.6, 0))
    # vignette, pulsing like a heartbeat in the last third
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 * 1.0 + ((yy - h / 2) / (h / 2)) ** 2 * 0.75)
    beat = 0.0
    if t > T * 0.66:
        ph = (t * 1.25) % 1.0
        beat = (math.exp(-((ph - 0.05) / 0.05) ** 2) + 0.6 * math.exp(-((ph - 0.25) / 0.05) ** 2)) * 0.12 * strength
    vig = 1 - (0.42 + 0.2 * dread + beat) * np.clip(r - 0.25, 0, 1) ** 1.4
    out = out * vig[..., None]
    # hits
    slam = ev.get("slam")
    if slam is not None and slam - 0.01 <= t <= slam + 0.4:
        k = t - slam
        amp = 0.03 * w * math.exp(-max(k, 0) * 9) * strength
        dx, dy = rng.uniform(-1, 1) * amp, rng.uniform(-1, 1) * amp
        out = np.stack([nd_shift(out[..., c], (dy, dx), order=1, mode="nearest") for c in range(3)], -1)
        if k < 0.13:                                   # glitch bands and a colour split for three frames
            split = int(0.012 * w)
            out[..., 0] = np.roll(out[..., 0], split, axis=1)
            out[..., 2] = np.roll(out[..., 2], -split, axis=1)
            for _ in range(7):
                y0 = rng.integers(0, h - 20)
                hh = int(rng.integers(8, max(9, h // 25)))
                out[y0:y0 + hh] = np.roll(out[y0:y0 + hh], int(rng.integers(-w // 6, w // 6)), axis=1)
            if k < 0.045:
                out = np.clip(out * 1.9 + 0.08, 0, 1)
    cut = ev.get("cut")
    if cut is not None and cut <= t < cut + 1 / 24:
        out = out * 0.35
    # grain: luma grain, clumped, plus chroma noise
    g = gaussian_filter(rng.normal(0, 1, (h, w)).astype(np.float32), 0.7)
    g /= g.std() + 1e-6
    gc = gaussian_filter(rng.normal(0, 1, (h, w, 3)).astype(np.float32), (1.5, 1.5, 0))
    gc /= gc.std() + 1e-6
    yo = out.mean(-1, keepdims=True)
    out = out + (g[..., None] * (0.022 + 0.012 * dread) + gc * 0.008) * strength * (0.4 + 0.6 * np.sqrt(np.clip(yo, 0, 1)))
    # fade to black for the end silence
    end = ev.get("end")
    if end is not None and t >= end:
        out = out * max(0.0, 1 - (t - end) / 0.25)
    return np.clip(out, 0, 1)


def fresh_dir(p) -> Path:
    p = Path(p)
    if p.exists() and any(p.iterdir()):
        raise EditError(f"{p} is not empty: pick a new folder")
    p.mkdir(parents=True, exist_ok=True)
    return p


def apply(frames_dir, walk, out_dir, strength=1.0, quality=92, deliver_png=False) -> dict:
    files = sorted(Path(frames_dir).glob("walk_*.jpg")) + sorted(Path(frames_dir).glob("walk_*.png"))
    if not files:
        raise EditError(f"no walk_####.jpg frames in {frames_dir}")
    out = fresh_dir(out_dir)
    ev = events_from_walk(walk)
    fps = walk["fps"]
    for f in files:
        num = int(f.stem.split("_")[-1])
        t = (num - 1) / fps
        img = np.asarray(Image.open(f).convert("RGB")).astype(np.float32) / 255.0
        res = grade(img, t, ev, strength, seed=num)
        im = Image.fromarray((res * 255 + 0.5).astype(np.uint8))
        if deliver_png:      # the naming python -m bfs.deliver encode reads: frame_0001.png onwards
            im.save(out / f"frame_{num:04d}.png", compress_level=1)
        else:
            im.save(out / f"walk_{num:04d}.jpg", quality=quality, subsampling=0)
    return {"frames": len(files), "out": str(out), "events": ev}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.creepyedit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("apply")
    a1.add_argument("--frames", required=True)
    a1.add_argument("--walk", required=True)
    a1.add_argument("--out", required=True)
    a1.add_argument("--strength", type=float, default=1.0)
    a1.add_argument("--quality", type=int, default=92)
    a1.add_argument("--deliver-png", action="store_true", help="write frame_####.png for bfs.deliver encode")
    a2 = sub.add_parser("still")
    a2.add_argument("--image", required=True)
    a2.add_argument("--out", required=True)
    a2.add_argument("--strength", type=float, default=1.0)
    a2.add_argument("--t", type=float, default=0.0)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "apply":
            walk = json.loads(Path(a.walk).read_text(encoding="utf-8"))
            print(json.dumps(apply(a.frames, walk, a.out, a.strength, a.quality, a.deliver_png), indent=2))
            return 0
        outp = Path(a.out)
        if outp.exists():
            raise EditError(f"{outp} exists: never overwritten")
        img = np.asarray(Image.open(a.image).convert("RGB")).astype(np.float32) / 255.0
        ev = {"seconds": 15.0, "flicker": [], "slam": None, "cut": None, "end": None}
        res = grade(img, a.t, ev, a.strength)
        outp.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray((res * 255 + 0.5).astype(np.uint8)).save(outp)
        print("still", outp)
        return 0
    except (EditError, OSError, json.JSONDecodeError) as e:
        print(f"creepyedit: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
