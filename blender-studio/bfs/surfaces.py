"""What each part of a skin is made of, so skin, cloth, leather and hair do not look alike, and a scalp that blends into
the strands.

    python -m bfs.surfaces identify <look> [...]                   how much of each surface a look has, and its finish
    python -m bfs.surfaces seam --character <avatar> --out renders\\_checks\\<new>
                                          render the head, compare the visible scalp's colour with the hair's; prints
                                          the difference and the scalp gain that would close it

Surfaces: skin, cloth, leather, hair (the scalp under the strands) and eye. Every texel gets its surface from the same
painter that painted it. The material map (256 x 256, linear data) holds per texel R = roughness, G = skin, B = cloth,
A = leather; bfs\\blender\\cast_build.py turns it into subsurface for skin, weave and sheen for cloth, grain and gloss for
leather. The scalp is painted in streaks of the hair's own colour that end unevenly in the skin.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from . import cast, groom, paths, skindetail

CLASSES = ("skin", "cloth", "leather", "hair", "eye")
SENTINEL = {"skin": [220, 20, 20], "cloth": [20, 220, 20], "leather": [20, 20, 220], "hair": [220, 20, 220], "eye": [220, 220, 20]}
ROUGH = {"skin": 0.52, "cloth": 0.9, "leather": 0.36, "hair": 0.55, "eye": 0.08}
SEAM_LIMIT = 14.0                  # mean colour difference (0 to 441) between visible scalp and hair that still blends


class SurfaceError(ValueError):
    pass


def class_map(look, eyes=True) -> np.ndarray:
    """(64, 64) class numbers (-1 where nothing is painted), from a second painting of the look in marker colours."""
    marked = json.loads(json.dumps(look))
    marked["skin"] = SENTINEL["skin"]
    marked["hair"]["colour"] = SENTINEL["hair"]
    marked["eyes"]["iris"] = SENTINEL["eye"]
    marked["eyes"]["white"] = SENTINEL["eye"]
    for key in ("main", "second", "accent", "trousers"):
        marked["outfit"][key] = SENTINEL["cloth"]
    marked["outfit"]["boots"] = SENTINEL["leather"]
    if marked["outfit"].get("gloves"):
        marked["outfit"]["gloves"] = SENTINEL["leather"]
    painted = cast.paint(marked, eyes=eyes)
    rgb = painted[..., :3].astype(np.float64)
    share = rgb / np.maximum(1.0, rgb.sum(axis=2, keepdims=True))
    marks = np.array([np.array(SENTINEL[c], float) / sum(SENTINEL[c]) for c in CLASSES])
    nearest = np.argmin(((share[:, :, None, :] - marks[None, None, :, :]) ** 2).sum(axis=3), axis=2)
    return np.where(painted[..., 3] > 127, nearest, -1)


def coverage(classes) -> dict:
    painted = int((classes >= 0).sum()) or 1
    return {name: round(float((classes == i).sum()) / painted, 3) for i, name in enumerate(CLASSES)}


def material_map(look, scale=4) -> np.ndarray:
    """The RGBA data map at `scale` times 64: R roughness, G skin, B cloth, A leather."""
    from . import facegeo
    bare = class_map(look, eyes=False)
    classes = np.repeat(np.repeat(bare, scale, axis=0), scale, axis=1)
    if scale == 4:                                    # the eyes where this face's geometry paints them
        _, mask = facegeo.paint_eyes(np.zeros((256, 256, 4), np.uint8), look)
        classes[mask] = CLASSES.index("eye")
    out = np.zeros(classes.shape + (4,), np.float64)
    out[..., 0] = 0.7
    for i, name in enumerate(CLASSES):
        here = classes == i
        out[here, 0] = ROUGH[name]
    for channel, name in ((1, "skin"), (2, "cloth"), (3, "leather")):
        out[..., channel] = (classes == CLASSES.index(name)).astype(np.float64)
    return cover_head((out * 255 + 0.5).astype(np.uint8))


def cover_head(rgba) -> np.ndarray:
    """The head's outer layer as a copy of the skin under it. The base model closes the front of the forehead with a
    piece of that layer, flush with the face, over its hidden brow blocks: painted alike, it is invisible."""
    k = rgba.shape[0] // 64
    out = rgba.copy()
    out[0:16 * k, 32 * k:64 * k] = rgba[0:16 * k, 0:32 * k]
    return out


def paint_scalp(fine, look, gain=None, seed=9) -> np.ndarray:
    """The head's hair area repainted as streaks of the hair's colour that fade into the skin at uneven lengths."""
    if look["hair"]["style"] == "none":
        return cover_head(fine)
    settings = groom.shaping(look["hair"]["style"], look["hair"])
    k = fine.shape[0] // 64
    rng = np.random.default_rng(seed + sum(map(ord, look["name"])))
    out = fine.copy()
    tone = np.array(look["skin"], float)
    gain = np.array(gain or look["hair"].get("scalp_gain", [1.0, 1.0, 1.0]), float)
    base = np.clip(np.array(look["hair"]["colour"], float) * 0.82 * gain, 0, 255)
    extra = {"short": -1, "bob": 2, "ponytail": 1}.get(look["hair"]["style"], 0)
    # the forehead is skin on a real head too: only a soft, shallow shadow under the hairline there
    depth = {"top": 8.0, "front": 0.7, "back": 4.4 + extra, "left": 3.4 + extra, "right": 3.4 + extra}
    for face in skindetail.faces(True):
        if face["part"] != "head" or face["layer"] != "base" or face["face"] not in depth:
            continue
        x, y, w, h = (face[c] * k for c in ("x", "y", "w", "h"))
        deep = depth[face["face"]] * k
        wander = np.cumsum(rng.normal(0.0, 0.55, w))
        wander -= np.linspace(wander[0], wander[-1], w)                         # no drift from edge to edge
        if face["face"] == "front":                       # the hairline: where the hair begins, and its shape
            rows_of = np.array(groom.hairline_rows(settings, 32), float)
            line = np.interp((np.arange(w) + 0.5) / w, (np.arange(32) + 0.5) / 32, rows_of) * k / 4
            ends = np.clip(line + wander * 0.3 + rng.normal(0.0, k * 0.12, w), 0.0, h)
        else:
            ends = np.clip(deep + wander + rng.normal(0.0, k * 0.45, w), k * 0.35, h)
        streak = rng.choice([0.8, 0.9, 0.97, 1.05, 1.15], size=w)
        fade = max(2.0, k * 1.4)
        rows = np.arange(h)[:, None]
        alpha = np.clip((ends[None, :] - rows) / fade, 0.0, 1.0)
        if face["face"] == "top":
            rows_of = np.array(groom.hairline_rows(settings, 32), float)
            bare = np.maximum(0.0, -np.interp((np.arange(w) + 0.5) / w, (np.arange(32) + 0.5) / 32, rows_of)) * k / 4
            from_front = h - 1 - rows                           # the top face's last row meets the forehead
            alpha = np.clip((from_front - bare[None, :]) / max(1.0, k * 0.8) + (bare[None, :] <= 0), 0.0, 1.0)
        grain = rng.normal(1.0, 0.045, (h, w))
        lit = {"top": 1.0, "front": 1.05, "back": 0.84, "left": 0.9, "right": 0.9}[face["face"]]    # as the strands read there
        colour = base[None, None, :] * lit * (streak[None, :, None] * grain[..., None])
        if face["face"] == "front":                       # a shadow of hair on skin, never dark stripes
            colour = tone[None, None, :] * 0.5 + base[None, None, :] * 0.5 + (colour - base[None, None, :]) * 0.25
            alpha = alpha * 0.7
        under = np.where(rows[..., None] < deep + fade, tone[None, None, :] * 0.96, out[y:y + h, x:x + w, :3])
        if face["face"] == "front":                       # the forehead keeps its own skin under the hairline
            under = out[y:y + h, x:x + w, :3].astype(np.float64)
        patch = under * (1.0 - alpha[..., None]) + colour * alpha[..., None]
        out[y:y + h, x:x + w, :3] = np.clip(np.where((alpha > 0)[..., None], patch, out[y:y + h, x:x + w, :3]), 0, 255)
    return cover_head(out)


def seam_numbers(beauty, mask) -> dict:
    """Mean colours of the hair pixels and the visible scalp pixels (mask: red = hair, green = scalp) and the gain
    that would bring the scalp to the hair."""
    m = mask.astype(np.float64)
    hair = (m[..., 0] > 160) & (m[..., 1] < 90)
    scalp = (m[..., 1] > 160) & (m[..., 0] < 90)
    if hair.sum() < 200:
        raise SurfaceError("no hair found in the pictures")
    h = beauty[..., :3][hair].astype(np.float64).mean(axis=0)
    if scalp.sum() < 50:
        return {"hair": [round(float(v), 1) for v in h], "scalp": None, "difference": 0.0, "gain": [1.0, 1.0, 1.0],
                "scalp_pixels": int(scalp.sum()), "ok": True}
    s = beauty[..., :3][scalp].astype(np.float64).mean(axis=0)
    diff = float(np.sqrt(((h - s) ** 2).sum()))
    gain = np.clip(h / np.maximum(4.0, s), 0.6, 1.6)
    return {"hair": [round(float(v), 1) for v in h], "scalp": [round(float(v), 1) for v in s], "difference": round(diff, 1),
            "gain": [round(float(v), 3) for v in gain], "scalp_pixels": int(scalp.sum()), "ok": diff <= SEAM_LIMIT}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.surfaces")
    sub = ap.add_subparsers(dest="command", required=True)
    i = sub.add_parser("identify")
    i.add_argument("look", nargs="+")
    s = sub.add_parser("seam")
    s.add_argument("--character", required=True)
    s.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "identify":
            for name in args.look:
                look = cast.look_of(name)
                got = coverage(class_map(look))
                print(f"{look['name']:<10} " + "  ".join(f"{k} {v:.0%} (roughness {ROUGH[k]})" for k, v in got.items() if v))
            return 0
        from . import blender_run
        out = Path(args.out).resolve()
        if (paths.repo_root() / "renders").resolve() not in out.parents or out.exists():
            raise SurfaceError("--out is a new folder under renders\\")
        name = args.character
        mask_file = None
        record = cast.avatar.load()["avatars"].get(name, {})
        if record.get("scalp_mask"):
            mask_file = paths.repo_root() / record["scalp_mask"]
        if not mask_file or not mask_file.is_file():
            raise SurfaceError(f"{name} has no scalp mask: build it again with python -m bfs.cast make")
        script = Path(__file__).resolve().parent / "blender" / "groom_mesh.py"
        result = blender_run.run(script, ["--blend", cast.file_of(name), "--out", out, "--mode", "seam", "--mask", mask_file],
                                 timeout=1800)
        if not result.ok:
            raise SurfaceError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
        rows = [seam_numbers(cast.skindetail.read_png(out / f"view_{n}.png"), cast.skindetail.read_png(out / f"mask_{n}.png"))
                for n in range(3)]
        worst = max(rows, key=lambda r: r["difference"])
        report = {"character": name, "views": rows, "worst": worst, "ok": all(r["ok"] for r in rows)}
        (out / "seam.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(json.dumps(report, indent=1))
        return 0 if report["ok"] else 1
    except (SurfaceError, cast.CastError, skindetail.SkinError, OSError, ValueError, KeyError) as exc:
        print(f"surfaces: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
