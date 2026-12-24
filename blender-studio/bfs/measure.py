"""Measure before you place: where the body parts of every character really are, what the camera sees at a screen point.

    python -m bfs.measure parts --take <take.json> --frame 3         world box of each body part of each character
    python -m bfs.measure boxes --take <take.json> --frame 3 --prefix SET_fig_held
    python -m bfs.measure hits  --take <take.json> --frame 1 --points "0.12,0.75;0.5,0.3"
    (any command also takes --blend <scene.blend> instead of --take)

Use it before putting a hand at a neck, a splat on a chest or a foot on a floor: guessing heights cost many rebuilds on
the chokehold. "hits" gives the 3D place and the surface direction behind a screen point of the reference, so a mark can
be put where the reference shows it. Results are also written to projects\\_logs\\measure\\.
"""

import argparse
import json
import sys
import time
from pathlib import Path

from . import blender_run, paths, take as takes

SCRIPT = Path(__file__).resolve().parent / "blender" / "measure_scene.py"
MODES = ("parts", "boxes", "hits")


class MeasureError(ValueError):
    pass


def parse_points(text) -> list:
    """"0.1,0.2;0.5,0.5" -> [(0.1, 0.2), (0.5, 0.5)], each between 0 and 1."""
    out = []
    for item in text.split(";"):
        try:
            u, v = (float(x) for x in item.split(","))
        except ValueError:
            raise MeasureError(f"a point is u,v such as 0.4,0.6, not {item!r}") from None
        if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
            raise MeasureError(f"screen points are from 0 to 1: {item}")
        out.append((u, v))
    if not out:
        raise MeasureError("no points")
    return out


def table(result) -> str:
    mode, data = result["mode"], result["data"]
    lines = []
    if mode == "parts":
        for name, parts in data.items():
            lines.append(name)
            for part, (lo, hi) in parts.items():
                lines.append(f"  {part:<14} x {lo[0]:7.2f} {hi[0]:7.2f}   y {lo[1]:7.2f} {hi[1]:7.2f}   z {lo[2]:7.2f} {hi[2]:7.2f}")
    elif mode == "boxes":
        for name, (lo, hi) in data.items():
            lines.append(f"{name:<40} {lo} {hi}")
    else:
        for row in data:
            lines.append(f"{row['point']} -> {row['object']} at {row['at']} facing {row['normal']}")
    return "\n".join(lines)


def measure(blend: Path, mode, frame, points="", prefix="") -> dict:
    if mode not in MODES:
        raise MeasureError(f"mode is one of {', '.join(MODES)}")
    if mode == "hits":
        parse_points(points)
    if mode == "boxes" and not prefix:
        raise MeasureError("boxes needs --prefix")
    folder = paths.repo_root() / "projects" / "_logs" / "measure"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{blend.stem}_{mode}_{frame}_{time.strftime('%H%M%S')}.json"
    args = ["--mode", mode, "--frame", str(frame), "--out", str(out), "--points", points, "--prefix", prefix, str(blend)]
    result = blender_run.run(SCRIPT, args, timeout=900)
    if result.script_error or not out.is_file():
        raise MeasureError(f"Blender could not measure it; log {result.log_path}")
    return json.loads(out.read_text(encoding="utf-8"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bfs.measure")
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--take")
    parser.add_argument("--blend")
    parser.add_argument("--frame", type=int, default=1)
    parser.add_argument("--points", default="")
    parser.add_argument("--prefix", default="")
    args = parser.parse_args(argv)
    try:
        if bool(args.take) == bool(args.blend):
            raise MeasureError("give --take or --blend")
        blend = Path(args.blend) if args.blend else Path(takes.names(takes.load(args.take))["scene"])
        if not blend.is_file():
            raise MeasureError(f"no scene file {blend}: build the take first")
        print(table(measure(blend.resolve(), args.mode, args.frame, args.points, args.prefix)))
        return 0
    except (MeasureError, takes.TakeError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
