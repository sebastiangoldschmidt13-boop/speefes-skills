"""Finer skin textures: the same Minecraft skin at 4x with fabric weave, folds, seams, hair strands, leather and soft
shading, keeping its colours, shapes and eyes. Pure numpy and Pillow-free; our own maths only.

    python -m bfs.skindetail <skin name or png> [--scale 4] [--strength 1.0] [--out library\\textures\\skins\\detailed]

The result is a new skin file <name>-hd<scale>.png (256x256 at scale 4) in the same layout, so it fits the same model
(python -m bfs.avatar make --skin <name>-hd4 ... or the version tool). Nothing is overwritten.
"""

import argparse
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

from . import paths, saveguard

# the faces of the standard 64x64 layout: part, layer, then (u, v, w, h) of top, bottom and the four sides
PARTS = {"head": ((0, 0), (32, 0), (8, 8, 8)), "body": ((16, 16), (16, 32), (8, 12, 4)),
         "arm.R": ((40, 16), (40, 32), (4, 12, 4)), "arm.L": ((32, 48), (48, 48), (4, 12, 4)),
         "leg.R": ((0, 16), (0, 32), (4, 12, 4)), "leg.L": ((16, 48), (0, 48), (4, 12, 4))}


class SkinError(ValueError):
    pass


def faces(slim=True) -> list:
    """[{part, layer, face, x, y, w, h}] in 64x64 pixels."""
    out = []
    for part, (base, over, (w, h, d)) in PARTS.items():
        if slim and part.startswith("arm"):
            w = 3
        for layer, (u, v) in (("base", base), ("over", over)):
            for face, x, y, fw, fh in (("top", u + d, v, w, d), ("bottom", u + d + w, v, w, d), ("right", u, v + d, d, h),
                                       ("front", u + d, v + d, w, h), ("left", u + d + w, v + d, d, h),
                                       ("back", u + d + w + d, v + d, w, h)):
                out.append({"part": part, "layer": layer, "face": face, "x": x, "y": y, "w": fw, "h": fh})
    return out


def read_png(path) -> np.ndarray:
    import cv2
    data = np.fromfile(str(path), np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if image is None:
        raise SkinError(f"cannot read {path}")
    if image.ndim != 3 or image.shape[2] != 4:
        raise SkinError("a skin is a PNG with an alpha channel")
    return cv2.cvtColor(image, cv2.COLOR_BGRA2RGBA)


def write_png(path, rgba):
    """A PNG written with zlib alone (rows from the top)."""
    h, w = rgba.shape[:2]
    raw = b"".join(b"\x00" + rgba[y].tobytes() for y in range(h))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def smooth_noise(shape, cell, rng) -> np.ndarray:
    """Soft noise from -1 to 1, one value every `cell` pixels, blended between."""
    h, w = shape
    gh, gw = h // cell + 2, w // cell + 2
    grid = rng.uniform(-1, 1, (gh, gw))
    ys, xs = np.arange(h) / cell, np.arange(w) / cell
    y0, x0 = ys.astype(int), xs.astype(int)
    fy, fx = (ys - y0)[:, None], (xs - x0)[None, :]
    top = grid[y0][:, x0] * (1 - fx) + grid[y0][:, x0 + 1] * fx
    low = grid[y0 + 1][:, x0] * (1 - fx) + grid[y0 + 1][:, x0 + 1] * fx
    return top * (1 - fy) + low * fy


def kind_of(face, texels, skin_tone) -> str:
    """What a face (or a texel block of it) is made of: "skin", "hair", "cloth" or "leather"."""
    part = face["part"]
    close = np.abs(texels - skin_tone).max(axis=-1) < 0.17
    if part == "head":
        return "head"                                     # split texel by texel into skin and hair
    if part.startswith("leg") and face["face"] in ("front", "back", "right", "left"):
        return "leg"                                      # shoes at the bottom, cloth above
    if part.startswith("leg") and face["face"] == "bottom":
        return "leather"
    if close.mean() > 0.6:
        return "skin"
    return "cloth"


def skin_tone_of(skin) -> np.ndarray:
    """The skin colour: the middle of the lower face."""
    return np.median(skin[13:15, 9:15, :3].reshape(-1, 3).astype(np.float64) / 255, axis=0)


def shade(face, k, rng, tone, base, strength) -> np.ndarray:
    """One face at scale k: base is (h*k, w*k, 3) from nearest upscaling; returns the same shape, detailed."""
    h, w = face["h"] * k, face["w"] * k
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    gain = np.ones((h, w))
    tint = np.zeros((h, w, 3))
    kind = kind_of(face, base, tone)
    eyes = np.zeros((h, w), bool)
    if face["part"] == "head" and face["face"] == "front":
        band = np.zeros((h, w), bool)
        band[3 * k:7 * k, k:7 * k] = True                          # eyes, brows and mouth stay crisp
        eyes = band & (np.abs(base - tone).max(axis=-1) > 0.13)
    skinny = np.abs(base - tone).max(axis=-1) < 0.17
    cloth = ~skinny if kind in ("cloth", "leg") else np.zeros((h, w), bool)
    hair = (~skinny) & (kind == "head")
    leather = np.zeros((h, w), bool)
    if kind == "leg":
        leather = yy >= h - 2 * k
        cloth &= ~leather
    if kind == "leather":
        leather[:] = True
        cloth[:] = False
    flesh = skinny & ~eyes
    # fabric: crossing threads, soft folds, a stitched seam near the side edges
    weave = (np.sin(xx * np.pi / 1.0) * 0.5 + np.sin(yy * np.pi / 1.0) * 0.5) * 0.03
    threads = ((xx.astype(int) + yy.astype(int)) % 2) * 0.05 - 0.025
    folds = smooth_noise((h, w), max(2, 2 * k), rng) * 0.09 + np.sin((yy + xx * 0.6) / (k * 1.35)) * 0.035
    gain[cloth] += (weave + threads + folds)[cloth] * strength
    if face["face"] in ("front", "back") and face["part"] != "head":
        seam = ((xx == 1) | (xx == w - 2)) & cloth
        gain[seam] -= 0.16 * strength
        stitch = seam & ((yy.astype(int) % 3) == 0)
        gain[stitch] += 0.28 * strength
    if face["part"] == "body" and face["face"] == "front":
        hem = (yy >= h - 3) & cloth
        gain[hem] -= 0.12 * strength
    # hair: strands running down, with a few lit ones
    strands = np.repeat(rng.uniform(-1, 1, (1, w)), h, axis=0) * 0.13
    clumps = smooth_noise((h, w), max(2, k), rng) * 0.07
    lit = np.repeat((rng.uniform(0, 1, (1, w)) > 0.82).astype(float), h, axis=0) * (smooth_noise((h, w), 2 * k, rng) > 0) * 0.16
    gain[hair] += (strands + clumps + lit)[hair] * strength
    # skin: very light variation and warmth
    fine = smooth_noise((h, w), 2, rng) * 0.022 + smooth_noise((h, w), 2 * k, rng) * 0.025
    gain[flesh] += fine[flesh] * strength
    tint[..., 0][flesh] += (np.clip(smooth_noise((h, w), 3 * k, rng), 0, 1) * 0.018)[flesh] * strength
    # leather: grain, a shine band and a dark sole line
    grain = rng.uniform(-1, 1, (h, w)) * 0.07
    gain[leather] += grain[leather] * strength
    gain[leather & (yy == h - k - 1)] += 0.14 * strength
    gain[leather & (yy >= h - 2)] -= 0.22 * strength
    # shading: darker toward the edges of a face and toward the bottom of the standing parts
    edge = np.minimum.reduce([xx, yy, w - 1 - xx, h - 1 - yy])
    ambient = np.clip(1.0 - edge / (1.2 * k), 0, 1) * 0.09
    gain -= np.where(eyes, 0.0, ambient) * strength
    if face["face"] in ("front", "back", "right", "left") and face["part"] != "head":
        gain -= np.where(eyes, 0.0, (yy / max(1, h - 1)) * 0.07) * strength
    gain[eyes] = 1.0
    tint[eyes] = 0.0
    return np.clip(base * gain[..., None] + tint, 0.0, 1.0)


def detail(skin, scale=4, strength=1.0, seed=11) -> np.ndarray:
    """A 64x64 RGBA skin (bytes, rows from the top) at `scale` times the size with finer texture. Alpha is only
    enlarged, never changed."""
    if skin.shape != (64, 64, 4):
        raise SkinError(f"a skin is 64x64 RGBA, this one is {skin.shape}")
    if scale not in (2, 4, 8):
        raise SkinError("--scale is 2, 4 or 8")
    big = np.repeat(np.repeat(skin, scale, axis=0), scale, axis=1).astype(np.float64) / 255
    slim = skin[20:32, 54:56, 3].max() < 128
    tone = skin_tone_of(skin)
    rng = np.random.default_rng(seed)
    for face in faces(slim):
        x, y, w, h = (face[c] * scale for c in ("x", "y", "w", "h"))
        patch = big[y:y + h, x:x + w]
        if patch[..., 3].max() <= 0:
            continue
        patch[..., :3] = shade(face, scale, rng, tone, patch[..., :3], strength)
    return (big * 255 + 0.5).astype(np.uint8)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.skindetail")
    ap.add_argument("skin")
    ap.add_argument("--scale", type=int, default=4)
    ap.add_argument("--strength", type=float, default=1.0)
    ap.add_argument("--out", help="folder under library\\ (default library\\textures\\skins\\detailed)")
    args = ap.parse_args(argv)
    try:
        from . import avatar
        source = Path(args.skin) if Path(args.skin).is_file() else avatar.skins().get(args.skin)
        if source is None:
            raise SkinError(f"no skin {args.skin!r}; see python -m bfs.avatar skins")
        folder = Path(args.out) if args.out else paths.repo_root() / "library" / "textures" / "skins" / "detailed"
        out = saveguard.prepare_write(folder / f"{source.stem}-hd{args.scale}.png")
        write_png(out, detail(read_png(source), args.scale, args.strength))
        print(out)
        return 0
    except (SkinError, saveguard.SaveGuardError, OSError, ValueError) as exc:
        print(f"skindetail: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
