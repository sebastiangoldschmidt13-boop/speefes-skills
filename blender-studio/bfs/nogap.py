"""No gaps: nothing missing in a film (black, frozen or missing frames, silence, short sound, missing shots) and no
holes at a blocky character's bent joints.

    python -m bfs.nogap film <video> [--target <match target.json>] [--out <projects\\...json>]
    python -m bfs.nogap frames --take <take.json> --preset preview            every frame rendered and readable
    python -m bfs.nogap joints --take <take.json> [--step 3] [--see renders\\_checks\\<new>]
                                                    openings at the joints of the built scene, and what shows through
    python -m bfs.nogap bridge --blend <character.blend> --out <library\\characters\\...blend>   close them

film allows black, stillness and quiet where the reference itself has them (with --target). The Blender side of joints
and bridge is bfs\\blender\\joint_gaps.py.
"""

import argparse
import json
import sys
from pathlib import Path

from . import blender_run, saveguard, take as takes

# the boxes of a blocky body that meet end to end: (parent, child)
JOINTS = (("hips", "spine"), ("spine", "chest"),
          *((f"{a}.{s}", f"{b}.{s}") for s in ("L", "R")
            for a, b in (("upper_arm", "forearm"), ("forearm", "hand"), ("thigh", "shin"), ("shin", "foot"))))
TOUCH_M = 0.02              # corners this close at rest belong to one joint
OPEN_M = 0.012              # a wider opening is seen in a close shot
SEE_LIMIT = 0.03            # share of a joint's outline that may show backdrop
LEAST_PIXELS = 40           # a smaller measured wedge says nothing
BLACK = 0.02                # mean brightness of a frame that shows nothing
STILL = 0.0006              # mean change between frames of a frozen picture
STILL_S = 0.5
QUIET_DB = -55.0
QUIET_S = 0.5
SCRIPT = Path(__file__).resolve().parent / "blender" / "joint_gaps.py"


class GapError(ValueError):
    pass


def runs(flags, least=1) -> list:
    """[(first, last)] of the stretches of True at least `least` long."""
    out, start = [], None
    for i, flag in enumerate(list(flags) + [False]):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            if i - start >= least:
                out.append((start, i - 1))
            start = None
    return out


def overlaps(a, b, spans, slack=0.1) -> bool:
    """Does [a, b] lie inside one of the allowed spans (seconds)?"""
    return any(a >= lo - slack and b <= hi + slack for lo, hi in spans)


def judge_film(facts, allowed=None) -> list:
    """facts: {fps, bright: [per frame], change: [per frame], loud: [per 0.25 s], seconds, sound_seconds} -> faults."""
    allowed = allowed or {}
    fps, faults = facts["fps"], []
    dark = [b < BLACK for b in facts["bright"]]
    for a, b in runs(dark):
        start, end = a / fps, (b + 1) / fps
        if not overlaps(start, end, allowed.get("black", [])):
            faults.append(f"black picture {start:.2f} to {end:.2f} s ({b - a + 1} frames)")
    still = [c < STILL and not d for c, d in zip(facts["change"], dark)]
    for a, b in runs(still, max(2, int(round(STILL_S * fps)))):
        start, end = a / fps, (b + 1) / fps
        if not overlaps(start, end, allowed.get("still", [])):
            faults.append(f"frozen picture {start:.2f} to {end:.2f} s")
    if not facts["loud"]:
        faults.append("the film has no sound")
    else:
        for a, b in runs([v < QUIET_DB for v in facts["loud"]], max(1, int(round(QUIET_S / 0.25)))):
            start, end = a * 0.25, (b + 1) * 0.25
            if not overlaps(start, end, allowed.get("quiet", []), 0.3):
                faults.append(f"silence {start:.2f} to {end:.2f} s")
        short = facts["seconds"] - facts["sound_seconds"]
        if short > 0.3:
            faults.append(f"the sound ends {short:.2f} s before the picture")
    wanted = allowed.get("seconds")
    if wanted and abs(facts["seconds"] - wanted) > 0.1:
        faults.append(f"the film is {facts['seconds']:.2f} s, it should be {wanted:.2f} s")
    return faults


def film_facts(path) -> dict:
    import cv2                       # not in Blender's Python, so only here
    import numpy as np

    from . import match
    fps, frames = match.decode(path, (160, 90))
    greys = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0 for f in frames]
    loud = match.loudness_line(path)
    return {"fps": fps, "seconds": round(len(frames) / fps, 3), "bright": [float(g.mean()) for g in greys],
            "change": [1.0] + [float(np.abs(b - a).mean()) for a, b in zip(greys, greys[1:])], "loud": loud,
            "sound_seconds": len(loud) * 0.25}


def allowed_from(target) -> dict:
    """Where the reference itself is black, still or quiet, and how long it is."""
    black = [(s["start_s"], s["end_s"]) for s in target["shots"]
             if s.get("frames") and all(f["mean"] < BLACK + 0.02 for f in s["frames"])]
    still = [(s["start_s"], s["end_s"]) for s in target["shots"] if s.get("motion", {}).get("energy", 1) < 0.01]
    line = target.get("sound", {}).get("line", [])
    quiet = [(a * 0.25, (b + 1) * 0.25) for a, b in runs([v < QUIET_DB + 8 for v in line])]
    return {"black": black, "still": still + black, "quiet": quiet + black, "seconds": target["seconds"]}


def judge_frames(spec, folder) -> dict:
    count = takes.frame_count(spec)
    missing, broken = [], []
    for n in range(1, count + 1):
        file = Path(folder) / f"frame_{n:04d}.jpg"
        if not file.is_file():
            missing.append(n)
        elif file.stat().st_size < 1000:
            broken.append(n)
    faults = []
    for name, listed in (("missing", missing), ("empty", broken)):
        if listed:
            spans = runs([n in set(listed) for n in range(1, count + 1)])
            text = ", ".join(f"{a + 1}" if a == b else f"{a + 1}-{b + 1}" for a, b in spans[:8])
            faults.append(f"{len(listed)} frames {name}: {text}")
    return {"frames": count, "missing": len(missing), "broken": len(broken), "faults": faults}


def hull(points) -> list:
    """The outline round a set of flat points (monotone chain)."""
    pts = sorted(set((float(x), float(y)) for x, y in points))
    if len(pts) < 3:
        return pts
    turn = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    halves = []
    for run in (pts, pts[::-1]):
        half = []
        for p in run:
            while len(half) >= 2 and turn(half[-2], half[-1], p) <= 0:
                half.pop()
            half.append(p)
        halves += half[:-1]
    return halves


def share_inside(outlines, mask):
    """The share of True pixels of `mask` (rows, columns) inside any of the outlines, a pixel and a half in from
    their edges; None when there is nothing inside to measure."""
    import numpy as np
    rows, columns = mask.shape
    ys, xs = np.mgrid[0:rows, 0:columns]
    inside = np.zeros(mask.shape, bool)
    for outline in outlines:
        if len(outline) < 3:
            continue
        one = np.ones(mask.shape, bool)
        for i, (x0, y0) in enumerate(outline):
            x1, y1 = outline[(i + 1) % len(outline)]
            length = max(1e-9, ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5)
            one &= ((x1 - x0) * (ys - y0) - (y1 - y0) * (xs - x0)) / length >= 1.5
        inside |= one
    count = int(inside.sum())
    return round(float((mask & inside).sum()) / count, 4) if count >= LEAST_PIXELS else None


def judge_joints(report) -> list:
    """A fault for every opening joint that shows backdrop, or that no picture has proven closed."""
    faults = []
    for r in report["joints"]:
        if r["opening_m"] <= OPEN_M:
            continue
        name = f"{r['joint'][0]} to {r['joint'][1]}"
        seen = r.get("see_through")
        opens = f"opens {r['opening_m'] * 100:.1f} cm at frame {r['frame']}"
        if seen is None:
            faults.append(f"{name} {opens}: " + ("bridged, but not checked by a picture (--see)" if r["bridged"]
                                                  else "no bridge"))
        elif seen > SEE_LIMIT:
            faults.append(f"{name}: {seen:.0%} of the joint is see-through at frame {r['frame']}"
                          + (" even with its bridge" if r["bridged"] else ""))
    return faults


def blender(passed) -> dict:
    result = blender_run.run(SCRIPT, passed, timeout=1800)
    lines = [l for l in blender_run.log_tail(result.log_path, 200).splitlines() if l.startswith("BFS_NOGAP_OK")]
    if not result.ok or not lines:
        raise GapError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    return json.loads(lines[-1].split(" ", 1)[1])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.nogap")
    sub = ap.add_subparsers(dest="command", required=True)
    f = sub.add_parser("film")
    f.add_argument("video")
    f.add_argument("--target")
    f.add_argument("--out")
    r = sub.add_parser("frames")
    r.add_argument("--take", required=True)
    r.add_argument("--preset", required=True, choices=tuple(takes.PRESETS))
    j = sub.add_parser("joints")
    j.add_argument("--take", required=True)
    j.add_argument("--step", type=int, default=3)
    j.add_argument("--see", help="a new folder under renders\\: picture each open joint and count what shows through")
    b = sub.add_parser("bridge")
    b.add_argument("--blend", required=True)
    b.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "film":
            from . import match
            facts = film_facts(args.video)
            allowed = allowed_from(match.load_target(args.target)) if args.target else {}
            result = {"video": args.video, "seconds": facts["seconds"], "faults": judge_film(facts, allowed)}
            if args.out:
                saveguard.prepare_write(args.out).write_text(json.dumps(result, indent=1), encoding="utf-8")
        elif args.command == "frames":
            spec = takes.load(args.take)
            result = judge_frames(spec, takes.names(spec)["frames"](args.preset))
        elif args.command == "joints":
            scene = takes.names(takes.load(args.take))["scene"]
            if not scene.is_file():
                raise GapError("build the take first")
            passed = ["--blend", scene, "--step", args.step]
            if args.see:
                passed += ["--see", Path(args.see).resolve()]
            result = blender(passed)
            result["faults"] = judge_joints(result)
        else:
            saveguard.check_write_path(args.out)
            result = blender(["--blend", Path(args.blend).resolve(), "--bridge", "yes", "--out", Path(args.out).resolve()])
        print(json.dumps(result, indent=1))
        if result.get("faults"):
            return 1
        return 0
    except (takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, blender_run.BlenderNotFound) as exc:
        print(f"nogap: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
