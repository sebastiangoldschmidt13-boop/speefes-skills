"""Does the camera only ever see what was built to be seen? No empty void, no backs of walls, nothing in the lens.

    python -m bfs.framing check --take <take.json> [--step 3]

Rays go through a grid over every sampled frame of the built scene (bfs\\blender\\framing_check.py). A ray that hits
nothing sees the empty world; one that meets the back of a face sees a wall from outside or through; one that stops
very close means something is in the lens. Effects are looked through. The judging rules are here (pure Python,
tested).
"""

import argparse
import json
import sys
from pathlib import Path

from . import blender_run, paths, saveguard, take

# the largest share of one frame's rays; "back" allows thin cloth, banners and leaves
LIMITS = {"void": 0.003, "back": 0.04, "near": 0.002}
NEAR_M = 0.12
KINDS = ("void", "back", "near")


class FramingError(ValueError):
    pass


def judge(frames, limits=None) -> dict:
    """frames: [{frame, rays, void, back, near, culprits: {name: count}}]. Returns the worst of each kind, the bad
    frames as ranges, and the objects behind the faults."""
    limits = limits or LIMITS
    if not frames:
        raise FramingError("no frames were checked")
    worst, bad, culprits = {k: {"share": 0.0, "frame": 0} for k in KINDS}, {k: [] for k in KINDS}, {}
    for row in frames:
        if row["rays"] <= 0:
            raise FramingError(f"frame {row['frame']} has no rays")
        for kind in KINDS:
            share = row.get(kind, 0) / row["rays"]
            if share > worst[kind]["share"]:
                worst[kind] = {"share": round(share, 4), "frame": row["frame"]}
            if share > limits[kind]:
                bad[kind].append(row["frame"])
        for name, count in row.get("culprits", {}).items():
            culprits[name] = culprits.get(name, 0) + count
    faults = []
    text = {"void": "the camera sees empty space beyond the scene", "back": "the camera sees the back of surfaces",
            "near": "something is right in front of the lens"}
    for kind in KINDS:
        if bad[kind]:
            faults.append(f"{text[kind]} in frames {ranges(bad[kind], frames)} (worst {worst[kind]['share']:.1%} at "
                          f"frame {worst[kind]['frame']})")
    top = dict(sorted(culprits.items(), key=lambda kv: -kv[1])[:8])
    return {"checked": len(frames), "worst": worst, "faults": faults, "culprits": top, "ok": not faults}


def ranges(bad, frames) -> str:
    """Bad frame numbers as "3-12, 40": neighbours among the checked frames are one range."""
    order = [row["frame"] for row in frames]
    spots = [order.index(f) for f in bad]
    out, start = [], 0
    for i in range(1, len(spots) + 1):
        if i == len(spots) or spots[i] != spots[i - 1] + 1:
            first, last = bad[start], bad[i - 1]
            out.append(str(first) if first == last else f"{first}-{last}")
            start = i
    return ", ".join(out)


def sample_frames(spec, step=3) -> list:
    """Every `step`th frame, and the first and last frame of every camera shot."""
    if step < 1:
        raise FramingError("the step is 1 or more")
    count = take.frame_count(spec)
    wanted = set(range(1, count + 1, step)) | {count}
    for shot in take.shots(spec):
        wanted |= {shot["first"], shot["last"]}
    return sorted(wanted)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.framing")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--take", required=True)
    c.add_argument("--step", type=int, default=3)
    args = ap.parse_args(argv)
    try:
        spec = take.load(args.take)
        files = take.names(spec)
        if not files["scene"].is_file():
            raise FramingError("build the scene first")
        for n in range(1, 100):
            out = files["scene"].with_name(f"{spec['code']}_framing_v{int(spec['version']):03d}_{n:02d}.json")
            if not out.exists():
                break
        saveguard.check_write_path(out)
        frames = ",".join(str(f) for f in sample_frames(spec, args.step))
        result = blender_run.run(paths.repo_root() / "bfs" / "blender" / "framing_check.py",
                                 ["--scene", str(files["scene"]), "--frames", frames, "--report", str(out)],
                                 timeout=1800)
        if not result.ok:
            raise FramingError(blender_run.log_tail(result.log_path))
        report = judge(json.loads(Path(out).read_text(encoding="utf-8"))["frames"])
        print(json.dumps(dict(report, report=str(out)), indent=2))
        return 0 if report["ok"] else 1
    except (FramingError, take.TakeError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
