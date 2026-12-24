"""Thrown things that really leave the hand: held up to the release, then their own flight under gravity, then a hit
that sticks and rings. Pure Python, tested.

    python -m bfs.throw fly   --take <take.json> --release 23 --velocity 1.5,1,-10 [--spin 0] --out <new take.json>
    python -m bfs.throw fly   --take <take.json> --release 12 --target x,y,z --arrive 16 --length 0.9 --out <new>
    python -m bfs.throw stick --take <take.json> --impact 4 --length 0.9 [--amp 9 --hz 11 --decay 0.18] --out <new>
    python -m bfs.throw check --take <take.json> --hand R --release 23 [--held 0.08]

"--release" and "--impact" are take frames. "fly" rewrites the sword keys from the release frame on, one per frame:
the grip follows p0 + v t + g t^2 / 2 and the blade points where it goes (or spins). With "--target" the velocity is
the one whose blade tip reaches the target on frame "--arrive"; from there it stays. "stick" keeps the tip where it
was at the impact and lets the blade swing about it, dying away. "check" measures the hand to grip distance on every
frame: held means at most "--held" metres before the release, and thrown means the gap keeps growing after it.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import saveguard, take as takes

GRAVITY = 9.81


class ThrowError(ValueError):
    pass


def add(a, b):
    return [x + y for x, y in zip(a, b)]


def mul(a, k):
    return [x * k for x in a]


def sub(a, b):
    return [x - y for x, y in zip(a, b)]


def norm(a):
    return math.sqrt(sum(x * x for x in a))


def unit(a):
    size = norm(a)
    if size < 1e-9:
        raise ThrowError("a direction of length 0")
    return mul(a, 1.0 / size)


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def turn(v, axis, degrees):
    """v turned about a unit axis."""
    a = math.radians(degrees)
    along = sum(x * y for x, y in zip(v, axis))
    return add(add(mul(v, math.cos(a)), mul(cross(axis, v), math.sin(a))), mul(axis, along * (1 - math.cos(a))))


def position(p0, velocity, t, gravity=GRAVITY):
    return [p0[0] + velocity[0] * t, p0[1] + velocity[1] * t, p0[2] + velocity[2] * t - 0.5 * gravity * t * t]


def velocity_to(p0, p1, seconds, gravity=GRAVITY):
    """The release velocity that reaches p1 after `seconds`."""
    if seconds <= 0:
        raise ThrowError("the target must be reached after the release")
    return [(p1[0] - p0[0]) / seconds, (p1[1] - p0[1]) / seconds,
            (p1[2] - p0[2] + 0.5 * gravity * seconds * seconds) / seconds]


def speed_at(velocity, t, gravity=GRAVITY):
    return [velocity[0], velocity[1], velocity[2] - gravity * t]


def states(take) -> list:
    return takes.sword_path(take)


def keys_from(take, rows) -> dict:
    """The take with one sword key per frame."""
    out = dict(take)
    out["sword"] = [{"t": round(takes.time_of(take, i + 1), 5), "grip": [round(v, 5) for v in r["grip"]],
                     "aim": [round(v, 5) for v in r["aim"]], "roll": r.get("roll", 0.0)} for i, r in enumerate(rows)]
    return out


def fly(take, release, velocity=None, target=None, arrive=None, length=0.9, spin=0.0, gravity=GRAVITY) -> dict:
    count, fps = takes.frame_count(take), take["fps"]
    if not 1 <= release < count:
        raise ThrowError(f"release is a take frame from 1 to {count - 1}")
    rows = [dict(s) for s in states(take)]
    p0, aim0 = list(rows[release - 1]["grip"]), unit(rows[release - 1]["aim"])
    hit = None
    if target is not None:
        if arrive is None or not release < arrive <= count:
            raise ThrowError("--target needs --arrive, a frame after the release")
        flight = (arrive - release) / fps
        aim = unit(velocity_to(p0, target, flight, gravity))
        for _ in range(4):                       # the tip, not the grip, reaches the target
            end = sub(target, mul(aim, length))
            velocity = velocity_to(p0, end, flight, gravity)
            aim = unit(speed_at(velocity, flight, gravity))
        hit = arrive
    elif velocity is None:
        raise ThrowError("give --velocity, or --target with --arrive")
    for f in range(release + 1, count + 1):
        t = (min(f, hit) - release) / fps if hit else (f - release) / fps
        grip = position(p0, velocity, t, gravity)
        aim = unit(speed_at(velocity, t, gravity))
        if spin:
            side = cross(aim, [0.0, 0.0, 1.0])
            if norm(side) > 1e-6:
                aim = turn(aim0, unit(side), spin * t)
        rows[f - 1].update(grip=grip, aim=aim)
    return keys_from(take, rows)


def ring(t, amp, hz, decay):
    """Degrees of swing t seconds after a hit."""
    return amp * math.exp(-t / decay) * math.sin(2.0 * math.pi * hz * t)


def stick(take, impact, length, amp=9.0, hz=11.0, decay=0.18) -> dict:
    count, fps = takes.frame_count(take), take["fps"]
    if not 1 <= impact <= count:
        raise ThrowError(f"impact is a take frame from 1 to {count}")
    rows = [dict(s) for s in states(take)]
    aim = unit(rows[impact - 1]["aim"])
    tip = add(rows[impact - 1]["grip"], mul(aim, length))
    side = cross(aim, [0.0, 0.0, 1.0])
    side = unit(side) if norm(side) > 1e-6 else [1.0, 0.0, 0.0]
    for f in range(impact, count + 1):
        swung = unit(turn(aim, side, ring((f - impact) / fps, amp, hz, decay)))
        rows[f - 1].update(grip=sub(tip, mul(swung, length)), aim=swung)
    return keys_from(take, rows)


def gaps(take, hand) -> list:
    """Distance from the hand's target to the grip on every frame, metres."""
    curve = takes.curve_of(take["hands"][hand], "at")
    return [norm(sub(curve(takes.time_of(take, f)), s["grip"])) for f, s in enumerate(states(take), 1)]


def judge(distances, release, held=0.08) -> list:
    """Faults in a throw, from the hand to grip distance per frame."""
    faults = []
    loose = [f for f, d in enumerate(distances[:release], 1) if d > held]
    if loose:
        faults.append(f"not held: {max(distances[f - 1] for f in loose):.3f} m from the hand on frames {loose[:8]}")
    after = distances[release:]
    if not after:
        faults.append("nothing after the release frame")
    else:
        if after[min(1, len(after) - 1)] <= held * 2:
            faults.append(f"it does not leave the hand: still {after[min(1, len(after) - 1)]:.3f} m away two frames after the release")
        if len(after) > 2 and after[2] <= after[0]:
            faults.append("the gap does not grow after the release")
    return faults


def _vector(text):
    parts = [float(v) for v in text.split(",")]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("x,y,z")
    return parts


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bfs.throw")
    parser.add_argument("command", choices=("fly", "stick", "check"))
    parser.add_argument("--take", required=True)
    parser.add_argument("--out")
    parser.add_argument("--release", type=int)
    parser.add_argument("--impact", type=int)
    parser.add_argument("--velocity", type=_vector)
    parser.add_argument("--target", type=_vector)
    parser.add_argument("--arrive", type=int)
    parser.add_argument("--length", type=float, default=0.9)
    parser.add_argument("--spin", type=float, default=0.0)
    parser.add_argument("--amp", type=float, default=9.0)
    parser.add_argument("--hz", type=float, default=11.0)
    parser.add_argument("--decay", type=float, default=0.18)
    parser.add_argument("--hand", choices=("L", "R"), default="R")
    parser.add_argument("--held", type=float, default=0.08)
    args = parser.parse_args(argv)
    try:
        take = takes.load(args.take)
        if args.command == "check":
            if args.release is None:
                raise ThrowError("check needs --release")
            found = gaps(take, args.hand)
            faults = judge(found, args.release, args.held)
            print(json.dumps({"hand": args.hand, "release": args.release, "gap_m": [round(v, 3) for v in found],
                              "faults": faults}))
            return 1 if faults else 0
        if not args.out:
            raise ThrowError("--out is the new take file")
        if args.command == "fly":
            if args.release is None:
                raise ThrowError("fly needs --release")
            made = fly(take, args.release, args.velocity, args.target, args.arrive, args.length, args.spin)
        else:
            if args.impact is None:
                raise ThrowError("stick needs --impact")
            made = stick(take, args.impact, args.length, args.amp, args.hz, args.decay)
        out = Path(args.out).resolve()
        name = Path(args.out).stem.rsplit("_v", 1)
        if len(name) == 2 and name[1].isdigit():
            made["version"] = int(name[1])
        takes.validate(made)
        saveguard.prepare_write(out).write_text(json.dumps(made, indent=1), encoding="utf-8")
        print(json.dumps({"out": str(out), "version": made["version"]}))
        return 0
    except (ThrowError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
