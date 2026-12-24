"""Cinematic effects, the numbers: lightning arcs, spark bursts, dust and light flashes. Pure Python, tested.

An effects file (bs.vfx.v1):
  {"schema": "bs.vfx.v1", "fps": 24, "effects": [
     {"kind": "lightning", "at": "hand.R", "to": [0.6, -0.4, 0.1], "from_s": 0.2, "for_s": 0.8, "arcs": 5},
     {"kind": "sparks", "at": [0.2, -0.3, 0.9], "from_s": 0.5, "count": 90, "speed": 3.5},
     {"kind": "dust", "at": [0, 0, 0.02], "from_s": 0.5, "count": 40},
     {"kind": "flash", "at": [0, -0.5, 1.0], "from_s": 0.5, "for_s": 0.25, "colour": [0.6, 0.8, 1.0], "power": 400}]}
`at` is a place in metres or a bone of the character (our names; mapped rigs are translated). Arcs jump to a new
shape every frame; sparks and dust fly and fall under gravity. Every random choice comes from the seed.
"""

import math
import random

SCHEMA = "bs.vfx.v1"
KINDS = ("lightning", "sparks", "dust", "flash")
GRAVITY = 9.81


class VfxError(ValueError):
    pass


def _num(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise VfxError(f"{what} must be a number from {lo:g} to {hi:g}, got {v!r}")
    return float(v)


def _place(v, what):
    if isinstance(v, str) and v:
        return v
    if isinstance(v, list) and len(v) == 3:
        return [_num(c, -100, 100, what) for c in v]
    raise VfxError(f"{what} is a bone name or [x, y, z] in metres")


def validate(data) -> dict:
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise VfxError(f"schema must be {SCHEMA}")
    effects = data.get("effects")
    if not isinstance(effects, list) or not effects:
        raise VfxError("give at least one effect")
    fps = _num(data.get("fps", 24), 1, 120, "fps")
    out = []
    for n, e in enumerate(effects):
        kind = e.get("kind")
        if kind not in KINDS:
            raise VfxError(f"effect {n}: kind is one of {', '.join(KINDS)}")
        item = {"kind": kind, "at": _place(e.get("at"), f"effect {n}: at"),
                "from_s": _num(e.get("from_s", 0.0), 0, 600, f"effect {n}: from_s"),
                "colour": [_num(c, 0, 1, f"effect {n}: colour") for c in e.get(
                    "colour", {"lightning": [0.35, 0.75, 1.0], "sparks": [1.0, 0.45, 0.08], "dust": [0.45, 0.4, 0.33],
                               "flash": [0.75, 0.85, 1.0]}[kind])],
                "seed": int(e.get("seed", n * 17 + 3))}
        if len(item["colour"]) != 3:
            raise VfxError(f"effect {n}: colour is [r, g, b]")
        if kind == "lightning":
            item["to"] = _place(e.get("to", [0.0, 0.0, 0.0]), f"effect {n}: to")
            item["for_s"] = _num(e.get("for_s", 0.6), 0.04, 60, f"effect {n}: for_s")
            item["arcs"] = int(_num(e.get("arcs", 4), 1, 24, f"effect {n}: arcs"))
            item["spread"] = _num(e.get("spread", 0.18), 0.0, 3.0, f"effect {n}: spread")
            item["thick"] = _num(e.get("thick", 0.008), 0.001, 0.1, f"effect {n}: thick")
        elif kind in ("sparks", "dust"):
            item["count"] = int(_num(e.get("count", 60 if kind == "sparks" else 30), 1, 600, f"effect {n}: count"))
            item["speed"] = _num(e.get("speed", 3.0 if kind == "sparks" else 0.9), 0.05, 30, f"effect {n}: speed")
            item["for_s"] = _num(e.get("for_s", 0.7 if kind == "sparks" else 1.2), 0.05, 30, f"effect {n}: for_s")
        else:
            item["for_s"] = _num(e.get("for_s", 0.2), 0.04, 30, f"effect {n}: for_s")
            item["power"] = _num(e.get("power", 300), 1, 100000, f"effect {n}: power")
        out.append(item)
    return {"schema": SCHEMA, "fps": fps, "effects": out}


def frames_of(item, fps):
    first = 1 + int(round(item["from_s"] * fps))
    return first, first + max(1, int(round(item["for_s"] * fps))) - 1


def bolt(start, end, rng, spread, detail=5):
    """A jagged path from start to end by halving it `detail` times and pushing each new middle aside."""
    path = [tuple(start), tuple(end)]
    push = spread
    for _ in range(detail):
        finer = [path[0]]
        for a, b in zip(path, path[1:]):
            mid = tuple((a[i] + b[i]) / 2.0 + rng.uniform(-push, push) for i in range(3))
            finer += [mid, b]
        path, push = finer, push * 0.55
    return path


def arcs(item, start, end, frame):
    """The arcs of one frame: [(points, thickness)]; the first runs start to end, the others fork off it."""
    rng = random.Random(item["seed"] * 10007 + frame)
    main = bolt(start, end, rng, item["spread"])
    out = [(main, item["thick"])]
    for _ in range(item["arcs"] - 1):
        i = rng.randrange(1, len(main) - 1)
        reach = math.dist(start, end) * rng.uniform(0.18, 0.55)
        direction = [rng.uniform(-1, 1) for _ in range(3)]
        size = math.sqrt(sum(d * d for d in direction)) or 1.0
        tip = tuple(main[i][k] + direction[k] / size * reach for k in range(3))
        out.append((bolt(main[i], tip, rng, item["spread"] * 0.6, 4), item["thick"] * rng.uniform(0.3, 0.6)))
    return out


def particles(item, origin, fps):
    """[{frame: (position, direction, size)}] for a burst: flung out, slowed a little, pulled down."""
    rng = random.Random(item["seed"])
    first, last = frames_of(item, fps)
    spark = item["kind"] == "sparks"
    out = []
    for _ in range(item["count"]):
        angle, rise = rng.uniform(0, 2 * math.pi), rng.uniform(-0.15, 1.0)
        flat = math.sqrt(max(0.0, 1.0 - rise * rise))
        v = item["speed"] * rng.uniform(0.25, 1.0)
        velocity = [v * flat * math.cos(angle), v * flat * math.sin(angle), v * rise]
        life = int((last - first + 1) * rng.uniform(0.45, 1.0))
        track, pos = {}, [origin[i] + rng.uniform(-0.03, 0.03) for i in range(3)]
        for k in range(max(1, life)):
            speed = math.sqrt(sum(c * c for c in velocity)) or 1e-6
            fade = 1.0 - k / max(1, life)
            size = (0.35 + 0.65 * fade) if spark else (0.4 + 1.6 * k / max(1, life)) * fade ** 0.5
            track[first + k] = (tuple(pos), tuple(c / speed for c in velocity), size)
            dt = 1.0 / fps
            drag = 0.97 if spark else 0.86
            velocity = [velocity[0] * drag, velocity[1] * drag,
                        velocity[2] * drag - GRAVITY * dt * (1.0 if spark else 0.04)]
            pos = [pos[i] + velocity[i] * dt for i in range(3)]
            if pos[2] < 0.01:
                pos[2], velocity[2] = 0.01, -velocity[2] * (0.35 if spark else 0.0)
        out.append(track)
    return out


def flash_energy(item, frame, fps):
    """The flash light's watts at a frame: full at once, gone by the end, with one flicker."""
    first, last = frames_of(item, fps)
    if not first <= frame <= last:
        return 0.0
    k = (frame - first) / max(1, last - first)
    flicker = 0.35 if 0.35 < k < 0.5 else 1.0
    return item["power"] * (1.0 - k) ** 1.5 * flicker
