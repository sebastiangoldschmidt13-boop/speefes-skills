"""Is the scene real? Nothing inside anything, nothing floating, every object a made model with texture, thickness and
soft edges, faces turned the right way; pictured from the top, a side and the front.

    python -m bfs.realcheck scene --take <take.json> [--layout <layout.json>] [--views renders\\_checks\\<new>]
           [--out projects\\<...>.json]

The Blender side is bfs\\blender\\scene_check.py; the judging here is pure Python and tested.
"""

import argparse
import json
import sys
from pathlib import Path

from . import blender_run, paths, saveguard, take as takes

INSIDE_M = 0.02            # deeper than this is "inside"; resting contact stays under it
FLOAT_M = 0.03             # a gap under a resting thing wider than this is floating
SELF_M = 0.045             # the character's own boxes that never meet may sink this deep (thick limbs brush)
UNTEXTURED_SHARE = 0.5     # a piece with more plain-coloured objects than this reads untextured
SCRIPT = Path(__file__).resolve().parent / "blender" / "scene_check.py"
FLAT_OK = ("window", "panel", "letter", "card", "sidewall")


class RealError(ValueError):
    pass


def shown(name) -> str:
    return "the character" if name == "hero" else name


def physics(report) -> list:
    """Faults of position: one thing inside another, or floating."""
    faults = []
    for p in sorted(report["pairs"], key=lambda p: -p["depth_m"]):
        if p["depth_m"] > INSIDE_M:
            faults.append(f"{shown(p['a'])} is {p['depth_m'] * 100:.0f} cm inside {shown(p['b'])} at frame {p['frame']} "
                          f"({p['objects'][0]} in {p['objects'][1]})")
    for p in sorted(report.get("self", []), key=lambda p: -p["depth_m"]):
        if p["depth_m"] > SELF_M:
            faults.append(f"the character's {p['parts'][0]} is {p['depth_m'] * 100:.0f} cm inside its {p['parts'][1]} "
                          f"at frame {p['frame']}")
    for s in report["support"]:
        if s["gap_m"] > FLOAT_M:
            what = f"the {s['on']}" if s.get("on") else "anything under it"
            gap = "nothing under it" if s["gap_m"] > 50 else f"{s['gap_m'] * 100:.0f} cm above {what}"
            faults.append(f"{shown(s['group'])} floats: {gap} (frame {s['frame']})")
    return faults


def making(report) -> list:
    """Faults of how objects are made: flat stand-ins, pieces without texture, razor edges."""
    faults = []
    for o in report["objects"]:
        if o["group"] == "hero":
            continue
        if o["flat"] and o["kind"] not in FLAT_OK:
            faults.append(f"{o['group']}: {len(o['flat'])} flat objects with no thickness ({', '.join(o['flat'][:3])})")
        if o["objects"] and len(o["untextured"]) / o["objects"] > UNTEXTURED_SHARE:
            faults.append(f"{o['group']}: {len(o['untextured'])} of {o['objects']} objects are one plain colour (no texture)")
    return faults


def scores(report) -> dict:
    """0 to 100 for position and for making."""
    resting = max(1, len(report["support"]))
    floating = sum(1 for s in report["support"] if s["gap_m"] > FLOAT_M)
    inside = [p for p in report["pairs"] if p["depth_m"] > INSIDE_M]
    position = (100.0 * (1 - floating / resting) - sum(min(30.0, 100 * p["depth_m"]) for p in inside)
                - sum(min(15.0, 50 * p["depth_m"]) for p in report.get("self", []) if p["depth_m"] > SELF_M))
    total = sum(o["objects"] for o in report["objects"] if o["group"] != "hero") or 1
    textured = total - sum(len(o["untextured"]) for o in report["objects"] if o["group"] != "hero")
    thick = total - sum(len(o["flat"]) for o in report["objects"] if o["group"] != "hero" and o["kind"] not in FLAT_OK)
    soft = total - sum(len(o["hard_edged"]) for o in report["objects"] if o["group"] != "hero")
    return {"position": round(max(0.0, position), 1),
            "making": round(100.0 * (0.5 * textured + 0.3 * thick + 0.2 * soft) / total, 1)}


def check_frames(spec, most_apart=12) -> list:
    """The first, middle and last frame of every shot, and no gap wider than `most_apart`: a head that turns can sink
    into a hand between two shot middles."""
    frames = set()
    for s in takes.shots(spec):
        first, last = s["first"], s["last"]
        steps = max(2, -(-(last - first) // most_apart))
        frames |= {first + round((last - first) * i / steps) for i in range(steps + 1)}
    return sorted(frames)


def run(spec, layout=None, views=None, out=None, frames=None) -> dict:
    scene = takes.names(spec)["scene"]
    if not scene.is_file():
        raise RealError("build the take first")
    frames = frames or check_frames(spec)
    if out is None:
        base = paths.repo_root() / "projects" / spec["code"] / "check"
        n = 1
        while (base / f"scene_v{spec['version']:03d}_{n:02d}.json").exists():
            n += 1
        out = base / f"scene_v{spec['version']:03d}_{n:02d}.json"
    out = Path(out).resolve()
    saveguard.check_write_path(out)
    passed = ["--scene", scene, "--frames", ",".join(str(f) for f in frames), "--report", out]
    if layout:
        passed += ["--layout", Path(layout).resolve()]
    if views:
        passed += ["--views", Path(views).resolve()]
    result = blender_run.run(SCRIPT, passed, timeout=1800)
    if not result.ok or not out.is_file():
        raise RealError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    report = json.loads(out.read_text(encoding="utf-8"))
    report["faults"] = {"position": physics(report), "making": making(report)}
    report["scores"] = scores(report)
    report["file"] = str(out)
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.realcheck")
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scene")
    s.add_argument("--take", required=True)
    s.add_argument("--layout")
    s.add_argument("--views")
    s.add_argument("--out")
    s.add_argument("--frames")
    args = ap.parse_args(argv)
    try:
        frames = [int(v) for v in args.frames.split(",")] if args.frames else None
        report = run(takes.load(args.take), args.layout, args.views, args.out, frames)
        print(json.dumps({"scores": report["scores"], "faults": report["faults"], "facing_deg": report["facing"],
                          "views": report["views"], "report": report["file"]}, indent=1))
        return 1 if report["faults"]["position"] or report["faults"]["making"] else 0
    except (RealError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, blender_run.BlenderNotFound) as exc:
        print(f"realcheck: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
