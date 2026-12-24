"""Things held in hands: any object made holdable, kept in a hand through a take, and checked that it is really held.

    python -m bfs.hold ready  --blend <prop> --grip x,y,z --up x,y,z --out library\\props\\<new>.blend [--tip metres]
    python -m bfs.hold follow --take <built take> --hand R --prop <holdable prop> --out <new take> [--aim x,y,z|hand]
    python -m bfs.hold check  --take <built take> --hand R [--out projects\\<...>.json]

A holdable prop has its grip point recorded (bfs_grip) with +Z running from the grip toward its tip, the way the take
builder's held thing (the take's "sword" asset) is laid. "follow" reads where the hand is on every frame of the built
take and writes a new take whose held thing is the prop, its grip in the palm; with --aim hand it turns with the hand,
else it points along the given direction with its broad side to the camera. "check" says per frame whether the grip sits
in the palm, the thing touches the hand, and nothing of it is inside the head or body.
Figures in a set hold things through bfs\\blender\\figures.py (holding={"R": prop}).
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import blender_run, paths, saveguard, take as takes

SCRIPT = Path(__file__).resolve().parent / "blender" / "hold_object.py"
LIMITS = {"in_palm_m": 0.035, "touch_m": 0.015, "inside_m": 0.025}
EVERY = 2                    # frames between the keys written for a followed hand


class HoldError(ValueError):
    pass


def vector(text) -> tuple:
    try:
        values = tuple(float(v) for v in text.split(","))
    except ValueError:
        raise HoldError(f"three numbers x,y,z, not {text!r}") from None
    if len(values) != 3:
        raise HoldError(f"three numbers x,y,z, not {text!r}")
    return values


def held_keys(rows, fps, aim=None, every=EVERY) -> list:
    """The take's keys for the held thing from the hand's measured places: [{t, grip, aim}], thinned, ends kept."""
    if not rows:
        raise HoldError("no hand places measured")
    keys = []
    for i, row in enumerate(rows):
        if i % every and i != len(rows) - 1:
            continue
        direction = list(aim) if aim else row["axis"]
        size = math.sqrt(sum(v * v for v in direction))
        if size < 1e-6:
            raise HoldError("the aim has no direction")
        keys.append({"t": round((row["frame"] - 1) / fps, 4), "grip": [round(v, 4) for v in row["palm"]],
                     "aim": [round(v / size, 5) for v in direction]})
    if len(keys) == 1:
        keys.append(dict(keys[0], t=round(keys[0]["t"] + 1.0 / fps, 4)))
    return keys


def follow_take(spec, prop, rows, hand, aim=None) -> dict:
    out = json.loads(json.dumps({k: v for k, v in spec.items() if k != "_sword"}))
    out["assets"] = dict(out["assets"], sword=prop)
    out["sword"] = held_keys(rows, out["fps"], aim)
    out["hands"][hand] = [dict(k, grab=0) for k in out["hands"][hand]]      # the hand leads; the thing follows it
    return out


def judge(rows) -> dict:
    """Faults from the per-frame measures {frame, palm_m, touch_m, inside: {part: metres}}."""
    faults = []
    for key, limit, words in (("palm_m", LIMITS["in_palm_m"], "the grip is {worst:.0f} cm out of the palm"),
                              ("touch_m", LIMITS["touch_m"], "the thing floats {worst:.0f} cm off the hand")):
        bad = [r for r in rows if r.get(key) is not None and r[key] > limit]
        if bad:
            worst = max(r[key] for r in bad) * 100
            faults.append(f"{words.format(worst=worst)} at frames {bad[0]['frame']}-{bad[-1]['frame']} ({len(bad)} frames)")
    deepest = {}
    for r in rows:
        for part, depth in r.get("inside", {}).items():
            if depth > LIMITS["inside_m"] and depth > deepest.get(part, (0, 0))[0]:
                deepest[part] = (depth, r["frame"])
    faults += [f"the thing is {d * 100:.0f} cm inside the {part} (frame {f})" for part, (d, f) in sorted(deepest.items())]
    checked = [r for r in rows if r.get("palm_m") is not None]
    return {"frames": len(rows), "faults": faults, "ok": bool(checked) and not faults}


def blender(mode, args, report) -> dict:
    result = blender_run.run(SCRIPT, ["--mode", mode, *args, "--report", report], timeout=1800)
    if not result.ok or not Path(report).is_file():
        raise HoldError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    return json.loads(Path(report).read_text(encoding="utf-8"))


def new_report(spec, word) -> Path:
    base = paths.repo_root() / "projects" / spec["code"] / "check"
    n = 1
    while (base / f"hold_{word}_v{spec['version']:03d}_{n:02d}.json").exists():
        n += 1
    return saveguard.check_write_path(base / f"hold_{word}_v{spec['version']:03d}_{n:02d}.json")


def measure(spec, hand, word) -> dict:
    scene = takes.names(spec)["scene"]
    if not scene.is_file():
        raise HoldError("build the take first")
    return blender(word, ["--scene", scene, "--hand", hand], new_report(spec, word))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.hold")
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("ready")
    r.add_argument("--blend", required=True)
    r.add_argument("--grip", required=True)
    r.add_argument("--up", required=True, help="the direction from the grip toward the tip, in the prop as it is")
    r.add_argument("--tip", type=float, help="metres from grip to tip (measured when left out)")
    r.add_argument("--out", required=True)
    f = sub.add_parser("follow")
    f.add_argument("--take", required=True)
    f.add_argument("--hand", required=True, choices=("L", "R"))
    f.add_argument("--prop", required=True)
    f.add_argument("--aim", default="hand")
    f.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("--take", required=True)
    c.add_argument("--hand", required=True, choices=("L", "R"))
    c.add_argument("--out")
    args = ap.parse_args(argv)
    try:
        if args.command == "ready":
            out = saveguard.check_write_path(args.out)
            extra = ["--tip", str(args.tip)] if args.tip else []
            report = saveguard.check_write_path(out.with_name(out.stem + "_hold.json"))
            found = blender("ready", ["--blend", Path(args.blend).resolve(), "--grip", ",".join(map(str, vector(args.grip))),
                                      "--up", ",".join(map(str, vector(args.up))), "--out", out, *extra], report)
            print(json.dumps(found))
            return 0
        spec = takes.load(args.take)
        if args.command == "follow":
            out = saveguard.check_write_path(args.out)
            rows = measure(spec, args.hand, "hand")["frames"]
            prop = Path(args.prop)
            prop = prop.resolve().relative_to(paths.repo_root()).as_posix() if prop.is_absolute() else args.prop.replace("\\", "/")
            aim = None if args.aim == "hand" else vector(args.aim)
            changed = follow_take(spec, prop, rows, args.hand, aim)
            digits = out.stem.rsplit("_v", 1)
            if len(digits) == 2 and digits[1].isdigit():
                changed["version"] = int(digits[1])
            saveguard.prepare_write(out).write_text(json.dumps(changed, indent=1), encoding="utf-8")
            print(json.dumps({"take": str(out), "prop": prop, "keys": len(changed["sword"])}))
            return 0
        judged = judge(measure(spec, args.hand, "check")["frames"])
        if args.out:
            saveguard.prepare_write(args.out).write_text(json.dumps(judged, indent=1), encoding="utf-8")
        print(json.dumps(judged, indent=1))
        return 0 if judged["ok"] else 1
    except (HoldError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, KeyError,
            blender_run.BlenderNotFound) as exc:
        print(f"hold: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
