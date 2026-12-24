"""Every body part of a character, positioned from a reference picture.

    python -m bfs.body fit --take <take.json> --job <pose job.json> --out <new take.json> [--report <json>]

A job (bs.body-job.v1; "only" limits the fit to some values, such as one arm) names the film time, picture points for any of head, neck, hip, shoulder, elbow, hand, knee and
foot (".L"/".R", shares of the picture, y down, with an optional weight), the starting pose and boxes the body must stay
out of (a bed: centre, size and turn). The Blender side (bfs\\blender\\pose_fit.py) searches the turn, hips, spine, head,
hands, elbows' direction and feet until every part sits on its point, keeps feet on the floor and stays out of the
boxes; the result is written into a new take and reported part by part. Pure helpers here are tested.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import blender_run, saveguard, take as takes

SCHEMA = "bs.body-job.v1"
PARTS = ("head", "neck", "hip", *(f"{p}.{s}" for p in ("shoulder", "elbow", "hand", "knee", "foot") for s in "LR"))
SCRIPT = Path(__file__).resolve().parent / "blender" / "pose_fit.py"


class BodyError(ValueError):
    pass


def check_job(job) -> dict:
    if job.get("schema") != SCHEMA:
        raise BodyError(f"job: schema must be {SCHEMA}")
    if not job.get("points"):
        raise BodyError("the job has no picture points")
    for name, entry in job["points"].items():
        if name not in PARTS:
            raise BodyError(f"no body part {name!r}; parts are {', '.join(PARTS)}")
        at = entry.get("at")
        if not at or len(at) != 2 or not all(-0.3 <= v <= 1.3 for v in at):
            raise BodyError(f"{name}: at is x, y as shares of the picture")
    start = job.get("start", {})
    for key in ("turn", "hips_drop", "bends", "hands", "feet", "elbows"):
        if key not in start:
            raise BodyError(f"the starting pose has no {key!r}")
    for box in job.get("keep_out", []):
        if len(box.get("centre", [])) != 3 or len(box.get("size", [])) != 3:
            raise BodyError("a keep-out box needs centre and size (x, y, z) and may have turn in degrees")
    names = parameters(start)[0]
    for prefix in job.get("only", []):
        if not any(n == prefix or n.startswith(prefix + ".") for n in names):
            raise BodyError(f"only: no pose value starts with {prefix!r} (such as hands.R, elbows.L or foot_pitch.L)")
    return job


def free_of(job, names) -> list:
    """Which of the pose values the fit may move: all, or those the job names under "only"."""
    only = job.get("only")
    return [i for i, n in enumerate(names) if not only or any(n == p or n.startswith(p + ".") for p in only)]


def complete(start) -> dict:
    """The starting pose with the leg values a job may leave out: knees forward, feet flat."""
    out = json.loads(json.dumps(start))
    out.setdefault("knees", {"L": [0.25, -1.0, 0.0], "R": [-0.25, -1.0, 0.0]})
    out.setdefault("foot_pitch", {"L": 0.0, "R": 0.0})
    return out


def parameters(start) -> tuple:
    """(names, starting values, finite-difference steps, how far each may drift before it costs)."""
    start = complete(start)
    rows = [("turn", start["turn"], 0.5, 25.0), ("hips_drop", start["hips_drop"], 0.004, 0.08),
            ("spine.x", start["bends"].get("spine", (0, 0, 0))[0], 0.5, 12.0),
            ("spine.y", start["bends"].get("spine", (0, 0, 0))[1], 0.5, 8.0),
            ("head.x", start["bends"].get("head", (0, 0, 0))[0], 0.5, 12.0),
            ("head.z", start["bends"].get("head", (0, 0, 0))[2], 0.5, 22.0)]
    for side in "LR":
        rows += [(f"hands.{side}.{i}", start["hands"][side][i], 0.005, 0.25) for i in range(3)]
        rows += [(f"elbows.{side}.{i}", start["elbows"][side][i], 0.03, 0.8) for i in range(3)]
        rows += [(f"feet.{side}.{i}", start["feet"][side][i], 0.005, 0.3) for i in range(3)]
        rows += [(f"knees.{side}.{i}", start["knees"][side][i], 0.03, 0.9) for i in range(3)]
        rows += [(f"foot_pitch.{side}", start["foot_pitch"][side], 1.0, 40.0)]
    names, values, steps, priors = zip(*rows)
    return list(names), [float(v) for v in values], list(steps), [float(p) for p in priors]


def values_of(start, names, x) -> dict:
    """The pose behind a parameter vector."""
    out = complete(start)
    out["bends"] = {k: list(v) for k, v in out["bends"].items()}
    for name, value in zip(names, x):
        value = float(value)
        parts = name.split(".")
        if parts[0] in ("turn", "hips_drop"):
            out[parts[0]] = value
        elif parts[0] == "foot_pitch":
            out[parts[0]][parts[1]] = value
        elif parts[0] in ("spine", "head"):
            bend = out["bends"].setdefault(parts[0], [0.0, 0.0, 0.0])
            bend["xyz".index(parts[1])] = value
        else:
            out[parts[0]][parts[1]][int(parts[2])] = value
    spine = out["bends"].get("spine", [0.0, 0.0, 0.0])
    out["bends"]["chest"] = [0.45 * v for v in spine]
    return out


def depth_in(point, box) -> float:
    """How deep a point is inside an upright box turned `turn` degrees (0 outside)."""
    a = math.radians(box.get("turn", 0.0))
    dx, dy, dz = (point[i] - box["centre"][i] for i in range(3))
    local = (dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a), dz)
    inside = [box["size"][i] / 2 - abs(local[i]) for i in range(3)]
    return max(0.0, min(inside))


def into_take(spec, job, values) -> dict:
    """The take with this pose held over the whole film (heads keep their own small movement, added on top)."""
    out = json.loads(json.dumps(spec))
    out.pop("_sword", None)
    end = out["seconds"]
    still = lambda **v: [dict(v, t=0.0), dict(v, t=end)]
    r = lambda seq: [round(float(v), 4) for v in seq]
    out["body"] = {"turn": still(v=round(values["turn"], 3)), "hips_drop": still(v=round(values["hips_drop"], 4)),
                   "spine": still(rot=r(values["bends"]["spine"])), "chest": still(rot=r(values["bends"]["chest"]))}
    head = values["bends"].get("head", [0.0, 0.0, 0.0])
    moves = job.get("head_moves", [{"t": 0.0, "add": [0, 0, 0]}, {"t": end, "add": [0, 0, 0]}])
    out["body"]["head"] = [{"t": m["t"], "rot": r([head[i] + m["add"][i] for i in range(3)])} for m in moves]
    out["hands"] = {s: still(at=r(values["hands"][s]), grab=0, pole=r(values["elbows"][s])) for s in "LR"}
    values = complete(values)
    out["feet"] = {s: still(at=r(values["feet"][s]), pole=r(values["knees"][s]), pitch=round(float(values["foot_pitch"][s]), 3))
                   for s in "LR"}
    return out


def report_lines(report) -> list:
    lines = []
    for row in report["parts"]:
        if row["off"] is not None:
            lines.append(f"{row['part']:<12} off {row['off'] * 100:5.1f}% of the picture  at {row['picture']} wanted {row['wanted']}")
    for hit in report["inside"]:
        lines.append(f"{hit['bone']} is {hit['depth_m'] * 100:.0f} cm inside {hit['box']}")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.body")
    sub = ap.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fit")
    f.add_argument("--take", required=True)
    f.add_argument("--job", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--report")
    args = ap.parse_args(argv)
    try:
        spec = takes.load(args.take)
        job = check_job(json.loads(Path(args.job).read_text(encoding="utf-8")))
        out = saveguard.check_write_path(args.out)
        report = Path(args.report) if args.report else out.with_name(out.stem + "_body.json")
        saveguard.check_write_path(report)
        result = blender_run.run(SCRIPT, ["--take", Path(args.take).resolve(), "--job", Path(args.job).resolve(),
                                          "--report", report.resolve()], timeout=1800)
        if not result.ok or not report.is_file():
            raise BodyError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
        found = json.loads(report.read_text(encoding="utf-8"))
        changed = into_take(spec, job, found["values"])
        digits = out.stem.rsplit("_v", 1)
        if len(digits) == 2 and digits[1].isdigit():
            changed["version"] = int(digits[1])
        saveguard.prepare_write(out).write_text(json.dumps(changed, indent=1), encoding="utf-8")
        worst = max((row["off"] for row in found["parts"] if row["off"] is not None), default=0.0)
        mean = sum(row["off"] for row in found["parts"] if row["off"] is not None) / max(1, len(job["points"]))
        print("\n".join(report_lines(found)))
        print(json.dumps({"take": str(out), "report": str(report), "mean_off": round(mean, 4), "worst_off": round(worst, 4),
                          "inside": len(found["inside"]), "seat_height_m": found["seat_height_m"]}))
        return 0 if not found["inside"] and mean <= 0.03 else 1
    except (BodyError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, KeyError,
            blender_run.BlenderNotFound) as exc:
        print(f"body: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
