"""The reference beside our frames, every frame: how a shot is judged against the video it follows.

    python -m bfs.sidebyside --reference <video> --segments <segments.json> --first 355 --last 383
           [--step 1] [--columns 3] [--width 320] --out renders\\_checks\\<new>.jpg

Each tile is the reference's frame N (left) and the rendered take frame that the segment list gives film frame N
(right), taken from the take's "final" frames, else its "check" frames. A frame that is not rendered is shown as a red
tile and listed: it is never filled in. Matching the picture is the person looking at the sheet; this tool only puts
the two side by side.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import deliver, paths, take as takes

SCHEMA = "bs.segments.v1"


class SideError(ValueError):
    pass


def fresh(out) -> Path:
    """A new file under renders; nothing is ever written over."""
    out = Path(out).resolve()
    if (paths.repo_root() / "renders").resolve() not in out.parents or out.exists():
        raise SideError(f"--out is a new file under the renders folder: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def place(segments, frame):
    """(segment, take frame) for a film frame, or (None, None) when no segment holds it."""
    for s in segments:
        if s.get("film_first", 0) <= frame <= s.get("film_last", -1):
            return s, s.get("take_first", 1) + frame - s["film_first"]
    return None, None


def wanted(first, last, step) -> list:
    if first < 1 or last < first or step < 1:
        raise SideError("frames: 1 <= first <= last, and step 1 or more")
    return list(range(first, last + 1, step))


def picture(segment, take_frame, resolve=None):
    """The rendered file for one take frame, or None."""
    resolve = resolve or (lambda s: takes.names(takes.load(s["take"]))["frames"])
    if not segment or not segment.get("take"):
        return None
    folders = resolve(segment)
    for preset in ("final", "check"):
        path = Path(folders(preset)) / f"frame_{take_frame:04d}.jpg"
        if path.is_file():
            return path
    return None


def reference_frames(video, frames, size):
    """{film frame: raw rgb bytes} read in one pass."""
    low, high = min(frames), max(frames)
    done = subprocess.run([str(deliver.FFMPEG), "-v", "error", "-i", str(video), "-vf",
                           f"fps=30,select='between(n\\,{low - 1}\\,{high - 1})',scale={size[0]}:{size[1]}", "-fps_mode", "passthrough",
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=900,
                          stdin=subprocess.DEVNULL)
    step = size[0] * size[1] * 3
    if done.returncode or len(done.stdout) < step:
        raise SideError(f"could not read the reference: {done.stderr.decode('utf-8', 'replace')[-300:]}")
    read = {low + i: done.stdout[i * step:(i + 1) * step] for i in range(len(done.stdout) // step)}
    return {f: read[f] for f in frames if f in read}


def sheet(reference, segments, frames, out, width=320, columns=3, resolve=None) -> dict:
    from PIL import Image, ImageDraw
    height = width * 9 // 16
    ref = reference_frames(reference, frames, (width, height))
    rows = (len(frames) + columns - 1) // columns
    page = Image.new("RGB", (columns * (2 * width + 8), rows * (height + 4)), "white")
    draw = ImageDraw.Draw(page)
    missing = []
    for i, f in enumerate(frames):
        x, y = (i % columns) * (2 * width + 8), (i // columns) * (height + 4)
        if f in ref:
            page.paste(Image.frombytes("RGB", (width, height), ref[f]), (x, y))
        segment, own = place(segments, f)
        path = picture(segment, own, resolve)
        if path:
            page.paste(Image.open(path).convert("RGB").resize((width, height)), (x + width, y))
        else:
            missing.append(f)
            draw.rectangle([x + width, y, x + 2 * width - 1, y + height - 1], fill=(120, 0, 0))
        draw.line([x + width, y, x + width, y + height], fill=(255, 0, 255), width=2)
        draw.rectangle([x, y, x + 34, y + 14], fill="black")
        draw.text((x + 3, y + 2), str(f), fill="yellow")
    out = fresh(out)
    page.save(out, quality=88)
    return {"out": str(out), "frames": len(frames), "missing": missing}


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="python -m bfs.sidebyside")
    parser.add_argument("--reference", required=True)
    parser.add_argument("--segments", required=True)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--last", type=int, required=True)
    parser.add_argument("--step", type=int, default=1)
    parser.add_argument("--columns", type=int, default=3)
    parser.add_argument("--width", type=int, default=320)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        data = json.loads(Path(args.segments).read_text(encoding="utf-8"))
        if data.get("schema") != SCHEMA:
            raise SideError(f"{args.segments}: schema must be {SCHEMA}")
        result = sheet(Path(args.reference), data["segments"], wanted(args.first, args.last, args.step),
                       Path(args.out).resolve(), args.width, args.columns)
    except (SideError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 1 if result["missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
