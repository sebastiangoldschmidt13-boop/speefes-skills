"""Animation craft: do strikes wind up and land, do holds stay alive, and tools that add what is missing.

    python -m bfs.motionstyle check --take <take.json> [--out projects\\<...>.json]
    python -m bfs.motionstyle strike --take <take.json> --hand R --from 0.3 --to 0.45 --out projects\\<...>.json
    python -m bfs.motionstyle cycle --kind run|talk --seconds 2.0 [--speed 1.0] [--out projects\\<...>.json]

"check" reads the take's hand, foot and body keys frame by frame. A strike (a hand faster than 3 m/s) needs a wind-up
(a short still moment or a pull the other way) and a landing (at least 2 near-still frames, the hit stop); more than
3 s with nothing moving reads as frozen. "strike" writes a NEW take with the pull back, the held wind-up, the hit stop,
a small overshoot and the settle around a strike you name. "cycle" gives key tracks for a run or a talking gesture.
The numbers come from studying a long animated film (projects\\STUDY\\gup_v001) and from common animation practice;
they are targets to judge by eye, not laws.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import saveguard, take as takes

STRIKE_SPEED = 3.0          # m/s: faster than this a hand is striking
STILL = 0.5                 # m/s: slower than this a hand holds
WIND_BACK = 0.6             # s before a strike in which the wind-up has to happen
WIND_FRAMES = 4             # near-still frames that count as a held wind-up
HIT_FRAMES = 2              # near-still frames that make a hit stop
FROZEN = 3.0                # s with nothing moving


class CraftError(ValueError):
    pass


def tracks(take) -> dict:
    """{channel: [value per frame]} of the hands (L, R) and the feet, and the body's numbers."""
    fps, count = take["fps"], takes.frame_count(take)
    times = [takes.time_of(take, f) for f in range(1, count + 1)]
    out = {}
    for part in ("hands", "feet"):
        for side, keys in take[part].items():
            if not any("at" in k for k in keys):
                continue
            curve = takes.curve_of(keys, "at")
            out[f"{part}.{side}"] = [curve(t) for t in times]
    for name, keys in take.get("body", {}).items():
        field = next((f for f in ("rot", "v", "at") if any(f in k for k in keys)), None)
        if field is None:
            continue
        curve = takes.curve_of(keys, field)
        out[f"body.{name}"] = [curve(t) for t in times]
    return out


def speeds(values, fps) -> list:
    """Speed per frame (first frame takes the second's)."""
    out = [math.dist(a, b) * fps for a, b in zip(values, values[1:])]
    return [out[0] if out else 0.0, *out]


def strikes(values, fps) -> list:
    """[(first frame, last frame)] (from 0) of runs faster than STRIKE_SPEED."""
    fast = [s >= STRIKE_SPEED for s in speeds(values, fps)]
    out, i = [], 0
    while i < len(fast):
        if fast[i]:
            j = i
            while j + 1 < len(fast) and fast[j + 1]:
                j += 1
            out.append((i, j))
            i = j + 1
        else:
            i += 1
    return out


def wound_up(values, fps, first, last) -> bool:
    """Before the strike: a few near-still frames, or a pull the other way."""
    speed = speeds(values, fps)
    start = max(0, first - int(WIND_BACK * fps))
    still = run = 0
    for i in range(start, first):
        run = run + 1 if speed[i] < STILL else 0
        still = max(still, run)
    if still >= WIND_FRAMES:
        return True
    way = [values[last][q] - values[max(0, first - 1)][q] for q in range(3)]
    size = math.sqrt(sum(w * w for w in way)) or 1.0
    along = [sum((values[i][q] - values[start][q]) * way[q] / size for q in range(3)) for i in range(start, first + 1)]
    return min(along, default=0.0) <= -0.05


def landed(values, fps, last, count) -> bool:
    speed = speeds(values, fps)
    after = speed[last + 1:last + 1 + HIT_FRAMES + 4]
    run = 0
    for s in after:
        run = run + 1 if s < STILL else 0
        if run >= HIT_FRAMES:
            return True
    return last + 1 + HIT_FRAMES > count                     # the take ends on the hit: nothing to hold


def frozen(all_tracks, fps) -> list:
    """[(first, last)] stretches longer than FROZEN seconds in which no channel changes."""
    count = len(next(iter(all_tracks.values())))
    still = [True] * count
    for name, values in all_tracks.items():
        for i in range(1, count):
            a, b = values[i - 1], values[i]
            d = math.dist(a, b) if isinstance(a, (tuple, list)) else abs(a - b)
            limit = 0.0008 if name.startswith(("hands", "feet")) else 0.02
            if d > limit:
                still[i] = False
    out, i = [], 1
    while i < count:
        if still[i]:
            j = i
            while j + 1 < count and still[j + 1]:
                j += 1
            if (j - i + 1) / fps > FROZEN:
                out.append((i, j))
            i = j + 1
        else:
            i += 1
    return out


def check(take) -> dict:
    fps = take["fps"]
    all_tracks = tracks(take)
    count = takes.frame_count(take)
    faults, found = [], []
    for side in ("L", "R"):
        values = all_tracks.get(f"hands.{side}")
        if not values:
            continue
        for first, last in strikes(values, fps):
            hit = {"hand": side, "frames": [first + 1, last + 1], "peak_ms": round(max(speeds(values, fps)[first:last + 1]), 2),
                   "wind_up": wound_up(values, fps, first, last), "hit_stop": landed(values, fps, last, count)}
            found.append(hit)
            if first > int(0.15 * fps) and not hit["wind_up"]:
                faults.append(f"strike {side} frames {first + 1}-{last + 1}: no wind-up (no still moment or pull back before it)")
            if not hit["hit_stop"]:
                faults.append(f"strike {side} frames {first + 1}-{last + 1}: no hit stop (it does not hold where it lands)")
    for first, last in frozen(all_tracks, fps):
        faults.append(f"frozen: nothing moves on frames {first + 1}-{last + 1} ({(last - first + 1) / fps:.1f} s)")
    return {"strikes": found, "faults": faults}


def upgrade_strike(take, side, start, end) -> dict:
    """A copy of the take with the strike of hand `side` between `start` and `end` seconds wound up and landed."""
    if side not in take["hands"]:
        raise CraftError(f"no hand {side}")
    fps = take["fps"]
    if not 0 <= start < end <= take["seconds"] or end - start > 0.6:
        raise CraftError("--from and --to name a strike of at most 0.6 s inside the take")
    made = json.loads(json.dumps(take))
    keys = made["hands"][side]
    curve = takes.curve_of(keys, "at")
    a, b = curve(start), curve(end)
    way = [b[q] - a[q] for q in range(3)]
    size = math.sqrt(sum(w * w for w in way))
    if size < 0.2:
        raise CraftError("the hand barely moves between those times: that is not a strike")
    unit = [w / size for w in way]
    at = lambda base, k: [round(base[q] + unit[q] * k, 4) for q in range(3)]
    template = min(keys, key=lambda k: abs(k["t"] - start))
    key = lambda t, pos: dict(template, t=round(t, 4), at=pos)
    frame = 1.0 / fps
    pull, back = start - 0.3, min(0.18, size * 0.22)
    wanted = [(pull, at(a, -back)), (start - frame * 1, at(a, -back * 1.05)), (end, [round(v, 4) for v in b]),
              (end + frame * 3, at(b, 0.004)), (end + frame * 6, at(b, size * 0.07)), (end + frame * 13, [round(v, 4) for v in b])]
    wanted = [(t, p) for t, p in wanted if 0 < t < take["seconds"]]
    low, high = pull - frame * 2, end + frame * 15
    kept = [k for k in keys if k["t"] < low or k["t"] > high or k["t"] == 0.0]
    new = sorted(kept + [key(t, p) for t, p in wanted if all(abs(t - k["t"]) > 1e-3 for k in kept)], key=lambda k: k["t"])
    made["hands"][side] = new
    return made


def cycle(kind, seconds, speed=1.0, fps=30) -> dict:
    """Key tracks (hands, feet, body) for a run (lean, opposed arms) or a talking gesture (hands beat, head quiet)."""
    if seconds <= 0 or not 0.3 <= speed <= 2.0:
        raise CraftError("seconds is above 0, speed 0.3 to 2")
    out = {"hands": {"L": [], "R": []}, "feet": {"L": [], "R": []}, "body": {"spine": [], "head": [], "hips_drop": []}}
    if kind == "run":
        period = 0.9 / (0.6 + 0.4 * speed)
        lean = 8.0 + 8.0 * (speed - 0.3) / 1.7
        step = period / 4
        n = int(seconds / step) + 1
        for i in range(n + 1):
            t = min(seconds, i * step)
            phase = math.pi / 2 * i
            for side, sign, offset in (("L", 1, 0.0), ("R", -1, math.pi)):
                swing = math.sin(phase + offset)
                reach = 0.2 + 0.12 * speed
                out["feet"][side].append({"t": round(t, 4), "at": [0.14 * sign, round(-reach * swing, 4),
                                                                    round(0.14 * speed * max(0.0, math.cos(phase + offset)), 4)]})
                out["hands"][side].append({"t": round(t, 4), "at": [0.46 * sign, round(reach * 1.2 * swing, 4),
                                                                     round(1.0 - 0.1 * abs(swing), 4)], "pole": [0.4 * sign, 1.0, -0.2]})
            out["body"]["spine"].append({"t": round(t, 4), "rot": [round(lean, 2), 0, round(5 * math.sin(phase), 2)]})
            out["body"]["head"].append({"t": round(t, 4), "rot": [round(-lean * 0.6, 2), 0, 0]})
            out["body"]["hips_drop"].append({"t": round(t, 4), "v": round(0.05 + 0.03 * abs(math.sin(phase)), 4)})
            if t >= seconds:
                break
    elif kind == "talk":
        beat = 0.5 / (0.6 + 0.4 * speed)
        n = int(seconds / beat) + 1
        for i in range(n + 1):
            t = min(seconds, i * beat)
            for side, sign in (("L", 1), ("R", -1)):
                up = (i % 2 == 0) == (side == "R")
                out["hands"][side].append({"t": round(t, 4), "at": [0.4 * sign, -0.32 if up else -0.12, 1.08 if up else 0.82],
                                           "pole": [0.9 * sign, 0.4, -0.3]})
                out["feet"][side].append({"t": round(t, 4), "at": [0.14 * sign, 0.0, 0.0]})
            out["body"]["spine"].append({"t": round(t, 4), "rot": [2, 0, 0]})
            out["body"]["head"].append({"t": round(t, 4), "rot": [round(2.0 * math.sin(i * 1.7), 2), 0, round(1.5 * math.sin(i), 2)]})
            out["body"]["hips_drop"].append({"t": round(t, 4), "v": 0.02})
            if t >= seconds:
                break
    else:
        raise CraftError("kind is run or talk")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.motionstyle")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--take", required=True)
    c.add_argument("--out")
    s = sub.add_parser("strike")
    s.add_argument("--take", required=True)
    s.add_argument("--hand", required=True, choices=("L", "R"))
    s.add_argument("--from", dest="start", type=float, required=True)
    s.add_argument("--to", dest="end", type=float, required=True)
    s.add_argument("--out", required=True)
    y = sub.add_parser("cycle")
    y.add_argument("--kind", required=True)
    y.add_argument("--seconds", type=float, required=True)
    y.add_argument("--speed", type=float, default=1.0)
    y.add_argument("--out")
    args = ap.parse_args(argv)
    try:
        if args.command == "check":
            report = check(takes.load(args.take))
            if args.out:
                saveguard.prepare_write(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
            print(json.dumps(report, indent=1))
            return 1 if report["faults"] else 0
        if args.command == "strike":
            made = upgrade_strike(takes.load(args.take), args.hand, args.start, args.end)
            out = Path(saveguard.check_write_path(args.out))
            if out.exists():
                raise CraftError(f"{out} exists: raise the version")
            takes.validate(made)
            saveguard.prepare_write(out).write_text(json.dumps(made, indent=1), encoding="utf-8")
            print(json.dumps({"wrote": str(out), **check(made)}, indent=1))
            return 0
        got = cycle(args.kind, args.seconds, args.speed)
        if args.out:
            saveguard.prepare_write(args.out).write_text(json.dumps(got), encoding="utf-8")
        print(json.dumps(got)[:600])
        return 0
    except (CraftError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, KeyError) as exc:
        print(f"motionstyle: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
