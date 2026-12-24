"""The cut's finishing moves, laid on a joined film: fades, flashes, camera shake, impact frames, punch-ins, scan
lines. Frame count never changes, so sound cues stay where they are.

    python -m bfs.editfx apply --video renders\\<film>.mp4 --edit <edit.json> [--audio <wav>] --out renders\\<new>.mp4
    python -m bfs.editfx check --edit <edit.json> --frames 740

Edit files are bs.edit.v1: {"fps": 30, "effects": [ ... ]} with film frames counted from 1:
    fade_in    {"kind", "first", "last"}                  black to picture
    fade_out   {"kind", "first", "last"}                  picture to black; black stays after "last"
    flash      {"kind", "at", "frames", "strength", "colour"?}     bright, dying away
    shake      {"kind", "at", "frames", "px", "seed"?}    the picture knocked about, dying away, edges never show
    impact     {"kind", "at", "frames", "style": "ink" | "invert" | "white"}    one or two hard frames on a hit
    punch      {"kind", "at", "frames", "zoom"}           a quick push in that settles back
    scanlines  {"kind", "first", "last", "strength"}      old screen lines
The picture is read and written once through ffmpeg; the work in between is numpy.
"""

import argparse
import json
import math
import random
import subprocess
import sys
from pathlib import Path

import numpy as np

from . import deliver, paths

SCHEMA = "bs.edit.v1"
KINDS = {"fade_in": ("first", "last"), "fade_out": ("first", "last"), "flash": ("at", "frames", "strength"),
         "shake": ("at", "frames", "px"), "impact": ("at", "frames", "style"), "punch": ("at", "frames", "zoom"),
         "scanlines": ("first", "last", "strength")}


class EditError(ValueError):
    pass


def validate(edit, total=None) -> dict:
    if not isinstance(edit, dict) or edit.get("schema") != SCHEMA or not isinstance(edit.get("effects"), list):
        raise EditError(f"schema must be {SCHEMA} with a list of effects")
    for n, e in enumerate(edit["effects"], 1):
        kind = e.get("kind")
        if kind not in KINDS:
            raise EditError(f"effect {n}: kind is one of {', '.join(KINDS)}")
        missing = [k for k in KINDS[kind] if k not in e]
        if missing:
            raise EditError(f"effect {n} ({kind}): needs {', '.join(missing)}")
        start = e.get("first", e.get("at"))
        end = e.get("last", start + e.get("frames", 1) - 1) if isinstance(start, int) else None
        if not isinstance(start, int) or not isinstance(end, int) or start < 1 or end < start or (total and end > total):
            raise EditError(f"effect {n} ({kind}): frames {start}-{end} are not inside the film")
        if kind == "impact" and (e["style"] not in ("ink", "invert", "white") or e["frames"] > 3):
            raise EditError(f"effect {n} (impact): style is ink, invert or white and it lasts 1 to 3 frames")
        if kind == "punch" and not 1.0 < e["zoom"] <= 1.5:
            raise EditError(f"effect {n} (punch): zoom is above 1 and at most 1.5")
    return edit


def fade(effects, frame) -> float:
    """How much of the picture is there: 0 black, 1 whole."""
    level = 1.0
    for e in effects:
        if e["kind"] == "fade_in" and frame <= e["last"]:
            level *= max(0.0, (frame - e["first"]) / max(1, e["last"] - e["first"]))
        if e["kind"] == "fade_out" and frame >= e["first"]:
            level *= max(0.0, (e["last"] - frame) / max(1, e["last"] - e["first"]))
    return level


def share(e, frame):
    """1 on the first frame of a hit effect, falling to near 0 on its last; None outside it."""
    k = frame - e["at"]
    if k < 0 or k >= e["frames"]:
        return None
    return (1.0 - k / e["frames"]) ** 1.6


def offset(e, frame):
    """(dx, dy) pixels of a shake on a frame."""
    power = share(e, frame)
    if power is None:
        return 0, 0
    rng = random.Random(e.get("seed", 5) * 1009 + frame)
    angle = rng.uniform(0, 2 * math.pi)
    reach = e["px"] * power * rng.uniform(0.6, 1.0)
    return int(round(reach * math.cos(angle))), int(round(reach * math.sin(angle)))


def zoomed(picture, zoom, dx=0, dy=0):
    """Scale about the middle by `zoom` and slide by (dx, dy); the picture always covers the frame."""
    h, w = picture.shape[:2]
    zoom = max(zoom, 1.0 + 2.2 * max(abs(dx) / w, abs(dy) / h))
    ys = np.clip((np.arange(h) - h / 2) / zoom + h / 2 - dy, 0, h - 1)
    xs = np.clip((np.arange(w) - w / 2) / zoom + w / 2 - dx, 0, w - 1)
    y0, x0 = ys.astype(np.int32), xs.astype(np.int32)
    y1, x1 = np.minimum(y0 + 1, h - 1), np.minimum(x0 + 1, w - 1)
    fy, fx = (ys - y0)[:, None, None].astype(np.float32), (xs - x0)[None, :, None].astype(np.float32)
    p = picture.astype(np.float32)
    top = p[y0][:, x0] * (1 - fx) + p[y0][:, x1] * fx
    low = p[y1][:, x0] * (1 - fx) + p[y1][:, x1] * fx
    return np.clip(top * (1 - fy) + low * fy + 0.5, 0, 255).astype(np.uint8)


def process(picture, effects, frame):
    """One frame (h, w, 3 uint8) with every effect that touches it."""
    zoom, dx, dy = 1.0, 0, 0
    for e in effects:
        if e["kind"] == "punch":
            power = share(e, frame)
            if power is not None:
                zoom *= 1.0 + (e["zoom"] - 1.0) * power
        if e["kind"] == "shake":
            x, y = offset(e, frame)
            dx, dy = dx + x, dy + y
    if zoom > 1.0 or dx or dy:
        picture = zoomed(picture, zoom, dx, dy)
    out = picture.astype(np.float32)
    for e in effects:
        kind = e["kind"]
        if kind == "scanlines" and e["first"] <= frame <= e["last"]:
            lines = ((np.arange(out.shape[0]) + frame) % 4 < 2).astype(np.float32)[:, None, None]
            out *= 1.0 - e["strength"] * lines
        elif kind == "impact" and e["at"] <= frame < e["at"] + e["frames"]:
            light = out @ np.array([0.299, 0.587, 0.114], np.float32)
            if e["style"] == "invert":
                out = 255.0 - out
            elif e["style"] == "white":
                out = out * 0.25 + 255.0 * 0.75
            else:
                low, high = np.percentile(light[::4, ::4], (12, 96))     # split between the shadows and the lights
                cut = float(low + (high - low) * 0.55)
                hard = np.clip((light - cut) * 6.0 + 128.0, 0, 255)
                if (frame - e["at"]) % 2:
                    hard = 255.0 - hard
                out = np.repeat(hard[:, :, None], 3, axis=2)
        elif kind == "flash":
            power = share(e, frame)
            if power is not None:
                colour = np.array(e.get("colour", [255, 255, 255]), np.float32)
                out = out + (colour - out) * min(1.0, e["strength"] * power)
    out *= fade(effects, frame)
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def probe(video):
    done = subprocess.run([str(deliver.FFMPEG), "-hide_banner", "-i", str(video)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120, stdin=subprocess.DEVNULL)
    import re
    size = re.search(r"Video:.*?(\d{3,5})x(\d{3,5})", done.stderr)
    if not size:
        raise EditError(f"cannot read the size of {video}")
    return int(size.group(1)), int(size.group(2))


def apply(video, edit, out, audio=None, log=print) -> dict:
    validate(edit)
    out = Path(out).resolve()
    if (paths.repo_root() / "renders").resolve() not in out.parents or out.exists():
        raise EditError(f"--out is a new film under the renders folder: {out}")
    width, height = probe(video)
    fps = edit.get("fps", 30)
    colour = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    reader = subprocess.Popen([str(deliver.FFMPEG), "-v", "error", "-i", str(video), "-f", "rawvideo", "-pix_fmt", "rgb24",
                               "-vf", "scale=in_color_matrix=bt709", "-"], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
    write = [str(deliver.FFMPEG), "-v", "error", "-n", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
             "-r", str(fps), "-i", "-"]
    write += ["-i", str(audio)] if audio else ["-i", str(video)]
    write += ["-map", "0:v:0", "-map", "1:a:0?", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264",
              "-preset", "slow", "-crf", "15", "-pix_fmt", "yuv420p", *colour, "-c:a", "aac", "-b:a", "320k",
              "-movflags", "+faststart", "-shortest", str(out)]
    writer = subprocess.Popen(write, stdin=subprocess.PIPE)
    step, frame = width * height * 3, 0
    while True:
        raw = reader.stdout.read(step)
        if len(raw) < step:
            break
        frame += 1
        picture = np.frombuffer(raw, np.uint8).reshape(height, width, 3)
        writer.stdin.write(process(picture, edit["effects"], frame).tobytes())
    writer.stdin.close()
    if writer.wait(timeout=1800) or reader.wait(timeout=120) or not frame:
        raise EditError("ffmpeg failed while writing the film")
    return {"out": str(out), "frames": frame, "effects": len(edit["effects"])}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bfs.editfx")
    parser.add_argument("command", choices=("apply", "check"))
    parser.add_argument("--edit", required=True)
    parser.add_argument("--video")
    parser.add_argument("--audio")
    parser.add_argument("--frames", type=int)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        edit = json.loads(Path(args.edit).read_text(encoding="utf-8"))
        if args.command == "check":
            validate(edit, args.frames)
            print(json.dumps({"effects": len(edit["effects"]), "ok": True}))
            return 0
        if not args.video or not args.out:
            raise EditError("apply needs --video and --out")
        print(json.dumps(apply(Path(args.video).resolve(), edit, args.out,
                               Path(args.audio).resolve() if args.audio else None)))
        return 0
    except (EditError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
