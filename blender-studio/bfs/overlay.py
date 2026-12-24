"""2D screen effects laid over rendered frames: speed lines, focus lines, flashes, letterbox bars. Needs numpy and
ffmpeg; the frames are only read.

    python -m bfs.overlay apply --frames renders\\<shot>_render_v001 --out renders\\<shot>_fx_v001
           --effect focus-lines:12:36 --effect flash:36:40 [--seed 3]

An effect is name:first_frame:last_frame (clip frames, 1 based). focus-lines (white) and ink-lines (black) point at
the middle (a shock, a punch);
speed-lines run sideways (a dash); flash goes white and fades; letterbox adds cinema bars; mono turns black
and white.
"""

import argparse
import math
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import numpy as np

from . import paths

EFFECTS = ("focus-lines", "ink-lines", "speed-lines", "flash", "letterbox", "mono")
VARIANTS = 3                       # lines jitter by cycling this many drawings


class OverlayError(ValueError):
    pass


def png_bytes(rgba) -> bytes:
    """An RGBA uint8 array (height, width, 4) as a PNG file."""
    h, w, c = rgba.shape
    if c != 4 or rgba.dtype != np.uint8:
        raise OverlayError("an overlay is RGBA, 8 bit")
    raw = b"".join(b"\x00" + rgba[y].tobytes() for y in range(h))
    chunk = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def draw(effect, width, height, seed=1) -> np.ndarray:
    """One drawing of an effect, RGBA."""
    if effect not in EFFECTS:
        raise OverlayError(f"no effect {effect!r}; have {', '.join(EFFECTS)}")
    rng = np.random.default_rng(seed)
    img = np.zeros((height, width, 4), np.uint8)
    if effect == "flash":
        img[..., :] = 255
        return img
    if effect == "letterbox":
        bar = max(0, int(round((height - width / 2.39) / 2.0)))
        img[:bar, :, 3] = img[height - bar:, :, 3] = 255
        return img
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    if effect in ("focus-lines", "ink-lines"):                   # white on dark scenes, black on light ones
        dx, dy = (xs - width / 2) / (width / 2), (ys - height / 2) / (height / 2)
        angle, far = np.arctan2(dy, dx), np.hypot(dx, dy)
        wedges = 220
        index = ((angle + math.pi) / (2 * math.pi) * wedges).astype(np.int32) % wedges
        part = ((angle + math.pi) / (2 * math.pi) * wedges) % 1.0
        start = rng.uniform(0.62, 1.15, wedges).astype(np.float32)[index]        # where each line begins
        thick = (rng.uniform(0.15, 0.85, wedges) * (rng.random(wedges) < 0.6)).astype(np.float32)[index]
        grow = np.clip((far - start) / 0.45, 0.0, 1.0)
        alpha = ((np.abs(part - 0.5) < thick * grow / 2) & (far > start)).astype(np.float32) * np.clip(grow * 1.6, 0, 1)
        img[..., :3] = 255 if effect == "focus-lines" else 0
        img[..., 3] = (alpha * 235).astype(np.uint8)
        return img
    rows = np.zeros(height, np.float32)
    starts = np.zeros(height, np.float32)
    ends = np.zeros(height, np.float32)
    y = 0
    while y < height:
        gap, thick = int(rng.integers(4, 26)), int(rng.integers(1, 4))
        y += gap
        if y >= height:
            break
        strength = float(rng.uniform(0.45, 1.0))
        edge = abs(y - height / 2) / (height / 2)                              # clearer in the middle band
        a = float(rng.uniform(-0.2, 0.7))
        rows[y:y + thick] = strength * (0.25 + 0.75 * edge)
        starts[y:y + thick], ends[y:y + thick] = a * width, (a + float(rng.uniform(0.25, 0.8))) * width
        y += thick
    along = np.clip((xs - starts[:, None]) / np.maximum(ends - starts, 1)[:, None], 0.0, 1.0)
    inside = (xs >= starts[:, None]) & (xs <= ends[:, None])
    alpha = rows[:, None] * inside * np.sin(np.pi * along)
    img[..., :3] = 255
    img[..., 3] = (np.clip(alpha, 0, 1) * 220).astype(np.uint8)
    return img


def parse_effect(text):
    parts = str(text).split(":")
    if len(parts) != 3 or parts[0] not in EFFECTS or not parts[1].isdigit() or not parts[2].isdigit():
        raise OverlayError(f"an effect is name:first:last with a name of {', '.join(EFFECTS)}, not {text!r}")
    first, last = int(parts[1]), int(parts[2])
    if first < 1 or last < first:
        raise OverlayError(f"{text!r}: frames count from 1 and last is not before first")
    return parts[0], first, last


def frame_size(path):
    head = Path(path).read_bytes()[:24]
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise OverlayError(f"{path} is not a PNG frame")
    return struct.unpack(">II", head[16:24])


def command(ffmpeg, frames, effects, drawings, out) -> list:
    """The ffmpeg command: each effect's drawings are laid over the frames of its time."""
    args = [str(ffmpeg), "-v", "error", "-framerate", "24", "-start_number", "1", "-i", str(frames / "frame_%04d.png")]
    for files in drawings:
        for f in files:
            args += ["-i", str(f)]
    chain, last_label, input_index = [], "0:v", 1
    for (name, first, end), files in zip(effects, drawings):
        if name == "mono":
            label = f"m{len(chain)}"
            chain.append(f"[{last_label}]hue=s=0:enable='between(n,{first - 1},{end - 1})'[{label}]")
            last_label = label
        for k in range(len(files)):
            when = f"between(n,{first - 1},{end - 1})"
            if len(files) > 1:
                when += f"*eq(mod(floor(n/2),{len(files)}),{k})"
            source = f"{input_index}:v"
            if name == "flash":                                    # strongest at the start, gone at the end
                span = max(1, end - first + 1) / 24.0
                chain.append(f"[{input_index}:v]format=rgba,loop=loop=-1:size=1,setpts=N/(24*TB),"
                             f"fade=t=out:st={(first - 1) / 24.0:.4f}:d={span:.4f}:alpha=1[fx{input_index}]")
                source = f"fx{input_index}"
            label = f"v{input_index}"
            chain.append(f"[{last_label}][{source}]overlay=enable='{when}':shortest={1 if name == 'flash' else 0}[{label}]")
            last_label, input_index = label, input_index + 1
    return args + ["-filter_complex", ";".join(chain), "-map", f"[{last_label}]", "-start_number", "1",
                   str(out / "frame_%04d.png")]


def apply(frames, out, effects, seed=1, ffmpeg=None) -> dict:
    frames, out = Path(frames), Path(out)
    root = (paths.repo_root() / "renders").resolve()
    if root not in out.resolve().parents:
        raise OverlayError("--out must be a new folder under renders\\")
    if out.exists() and any(out.iterdir()):
        raise OverlayError(f"{out} already has files; use a new folder")
    first_frame = frames / "frame_0001.png"
    if not first_frame.is_file():
        raise OverlayError(f"no frame_0001.png in {frames}")
    width, height = frame_size(first_frame)
    work = out / "_drawings"
    work.mkdir(parents=True, exist_ok=True)
    drawings = []
    for n, (name, first, last) in enumerate(effects):
        files = []
        if name == "mono":                                     # a filter, not a drawing
            drawings.append(files)
            continue
        for k in range(VARIANTS if name.endswith("lines") else 1):
            path = work / f"{n:02d}_{name}_{k}.png"
            path.write_bytes(png_bytes(draw(name, width, height, seed * 100 + n * 10 + k)))
            files.append(path)
        drawings.append(files)
    from . import deliver
    exe = ffmpeg or deliver.FFMPEG
    done = subprocess.run(command(exe, frames, effects, drawings, out), capture_output=True, text=True, timeout=1800)
    if done.returncode:
        raise OverlayError(f"ffmpeg failed: {done.stderr[-1500:]}")
    count = len(list(out.glob("frame_*.png")))
    return {"out": str(out), "frames": count, "effects": [list(e) for e in effects]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.overlay")
    sub = ap.add_subparsers(dest="command", required=True)
    a = sub.add_parser("apply", help="lay effects over a folder of frames")
    a.add_argument("--frames", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--effect", action="append", required=True)
    a.add_argument("--seed", type=int, default=1)
    args = ap.parse_args(argv)
    try:
        print(apply(args.frames, args.out, [parse_effect(e) for e in args.effect], args.seed))
        return 0
    except (OverlayError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
