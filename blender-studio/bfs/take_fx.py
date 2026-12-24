"""The shapes of a take's effects, frame by frame. Pure Python, tested; bfs\\blender\\take_effects.py draws them.

Every effect is {"kind", "from_s", "for_s", ...}. Places are anchors (bfs.take.anchor): "sword:tip", "sword:mid",
"floor:x,y", "point:x,y,z", "set:<empty>". Lightning that would be drawn over the face is re-shaped, and a branch that
still would is left out.

  strike  lightning "from" an anchor "to" an anchor, new shape every frame ("arcs", "spread", "thick")
  crawl   small arcs that creep along the blade ("count", "reach", "thick")
  burst   arcs running out along the floor from "at" ("arcs", "reach", "thick")
  cracks  glowing cracks in the floor from "at" that stay and fade ("arcs", "reach")
  ring    a shock ring on the floor from "at" ("r0", "r1")
  flash   a light at "at" ("power", "colour")
  sparks  hot streaks from "at" ("count", "speed")
  debris  stone chunks thrown from "at" ("count", "speed", "size")
  dust    soft puffs spreading from "at" ("count", "speed", "size")
  embers  small glowing specks rising around "at" ("count", "radius", "rise")
  splash  drops of a "liquid" (blood, water, paint, slime) thrown from "at" ("direction", "speed", "spread", "count", "size")
  splat   a mark of a "liquid" that hits at "at" and stays ("radius", "normal")
  pool    a pool of a "liquid" spreading from "at" on the floor, then staying ("radius")
  drip    drops swelling and falling from "at" ("every", "hang", "size", "floor")
  pour    a stream from "at" ("direction", "speed", "thick", "floor", "radius" of the pool it makes)
  rain    drops over a patch around "at" ("radius", "height", "rate", "size", "floor")
  trickle a run down an upright face from "at" ("length", "normal", "thick")
"""

import math
import random

from . import liquid, take, vfx

WET = ("splash", "splat", "pool", "drip", "pour", "rain", "trickle", "bend")                      # liquids and blood: shapes from bfs.liquid
KINDS = ("strike", "crawl", "burst", "cracks", "ring", "flash", "sparks", "debris", "dust", "embers", *WET)
DEFAULT_COLOUR = {"strike": [0.1, 0.38, 1.0], "crawl": [0.12, 0.45, 1.0], "burst": [0.1, 0.4, 1.0],
                  "cracks": [0.12, 0.45, 1.0], "ring": [0.35, 0.6, 1.0], "flash": [0.6, 0.78, 1.0],
                  "sparks": [1.0, 0.45, 0.08], "debris": [0.09, 0.085, 0.08], "dust": [0.42, 0.38, 0.33],
                  "embers": [1.0, 0.4, 0.06], "splash": [0.3, 0.0025, 0.004], "splat": [0.3, 0.0025, 0.004],
                  "pool": [0.3, 0.0025, 0.004], "drip": [0.3, 0.0025, 0.004], "pour": [0.3, 0.0025, 0.004],
                  "rain": [0.55, 0.75, 0.85], "trickle": [0.3, 0.0025, 0.004], "bend": [0.55, 0.75, 0.85]}


class EffectError(ValueError):
    pass


def check(effects) -> list:
    out = []
    for n, e in enumerate(effects):
        kind = e.get("kind")
        if kind not in KINDS:
            raise EffectError(f"effect {n}: kind is one of {', '.join(KINDS)}")
        if not isinstance(e.get("from_s"), (int, float)) or e["from_s"] < 0:
            raise EffectError(f"effect {n}: from_s is a time of 0 or more")
        if not isinstance(e.get("for_s"), (int, float)) or e["for_s"] <= 0:
            raise EffectError(f"effect {n}: for_s is above 0")
        needs = {"strike": ("from", "to"), "crawl": ()}.get(kind, ("at",))
        missing = [k for k in needs if k not in e]
        if missing:
            raise EffectError(f"effect {n} ({kind}): needs {', '.join(missing)}")
        if kind in WET and e.get("liquid", "blood") not in liquid.LIQUIDS:
            raise EffectError(f"effect {n} ({kind}): liquid is one of {', '.join(liquid.LIQUIDS)}")
        if kind == "bend":
            places = e.get("points")
            if not (isinstance(places, list) and places and all(isinstance(p, list) and len(p) == 3 for p in places)):
                raise EffectError(f"effect {n} (bend): points is a list of [x, y, z] the stream passes through")
        item = dict(e, colour=e.get("colour", DEFAULT_COLOUR[kind]), seed=int(e.get("seed", n * 131 + 7)))
        out.append(item)
    return out


def frames(effect, fps, total) -> range:
    first = 1 + int(round(effect["from_s"] * fps))
    last = first + max(1, int(round(effect["for_s"] * fps))) - 1
    return range(first, min(last, total) + 1)


def share(effect, frame, fps) -> float:
    """0 at the effect's first frame, 1 at its last."""
    first = 1 + int(round(effect["from_s"] * fps))
    count = max(1, int(round(effect["for_s"] * fps)))
    return min(1.0, max(0.0, (frame - first) / max(1, count - 1)))


def envelope(k, rise=0.08, fall=0.35) -> float:
    """Full strength in the middle, a quick start and a soft end, for k from 0 to 1."""
    if k < rise:
        return 0.35 + 0.65 * k / rise
    if k > 1.0 - fall:
        return max(0.0, (1.0 - k) / fall)
    return 1.0


def _clear_strands(build, cam, face, tries=10):
    """Strands from build(salt) with none drawn over the face: try other shapes, then drop the crossing ones."""
    best = None
    for salt in range(tries):
        strands = build(salt)
        crossing = [s for s in strands if cam and face and take.crosses_face(cam, s[0], face, 0.008)]
        if not crossing:
            return strands, 0
        if best is None or len(crossing) < len(best[1]):
            best = (strands, crossing)
    return [s for s in best[0] if s not in best[1]], len(best[1])


def strike(effect, frame, start, end, cam=None, face=None):
    """(strands, dropped): [(points, thickness)] from start to end, with forks."""
    def build(salt):
        item = {"seed": effect["seed"] + salt * 977, "spread": effect.get("spread", 0.2),
                "thick": effect.get("thick", 0.012), "arcs": effect.get("arcs", 5)}
        return vfx.arcs(item, tuple(start), tuple(end), frame)
    return _clear_strands(build, cam, face)


def crawl(effect, frame, state, sword, cam=None, face=None):
    """Short arcs from one point of the blade to another, bowed out beside it."""
    def build(salt):
        rng = random.Random(effect["seed"] * 10007 + frame * 13 + salt)
        out = []
        for _ in range(effect.get("count", 5)):
            a = rng.uniform(sword["base_z"], sword["tip_z"])
            b = min(sword["tip_z"], max(sword["base_z"], a + rng.uniform(-0.3, 0.3)))
            side = take.unit(tuple(rng.uniform(-1, 1) for _ in range(3)))
            reach = effect.get("reach", 0.09)
            p0, p1 = take.blade_point(state, a, sword), take.blade_point(state, b, sword)
            mid = take.add(take.mul(take.add(p0, p1), 0.5), take.mul(side, reach * rng.uniform(0.5, 1.6)))
            path = vfx.bolt(p0, mid, rng, reach * 0.35, 3) + vfx.bolt(mid, p1, rng, reach * 0.35, 3)[1:]
            out.append((path, effect.get("thick", 0.0035) * rng.uniform(0.6, 1.2)))
        return out
    return _clear_strands(build, cam, face)


def burst(effect, frame, origin, fps, cam=None, face=None):
    """Arcs that run out along the floor, further each frame, then thin away."""
    k = share(effect, frame, fps)

    def build(salt):
        rng = random.Random(effect["seed"] * 7907 + frame + salt * 101)
        base = random.Random(effect["seed"])
        out = []
        count = effect.get("arcs", 8)
        for i in range(count):
            angle = 2 * math.pi * (i + base.uniform(-0.3, 0.3)) / count
            far = effect.get("reach", 2.2) * base.uniform(0.55, 1.0) * min(1.0, 0.25 + 1.8 * k)
            tip = (origin[0] + math.cos(angle) * far, origin[1] + math.sin(angle) * far, 0.03)
            path = vfx.bolt((origin[0], origin[1], 0.08), tip, rng, 0.16, 4)
            path = [(x, y, max(0.015, z)) for x, y, z in path]
            out.append((path, effect.get("thick", 0.012) * envelope(k, 0.05, 0.6) * rng.uniform(0.6, 1.0)))
        return [s for s in out if s[1] > 0.0005]
    return _clear_strands(build, cam, face)


def cracks(effect, origin) -> list:
    """[(points, thickness)] lying on the floor: fixed shapes that glow and fade."""
    rng = random.Random(effect["seed"])
    out = []
    count = effect.get("arcs", 9)
    for i in range(count):
        angle = 2 * math.pi * (i + rng.uniform(-0.35, 0.35)) / count
        far = effect.get("reach", 1.5) * rng.uniform(0.4, 1.0)
        tip = (origin[0] + math.cos(angle) * far, origin[1] + math.sin(angle) * far, 0.012)
        path = [(x, y, 0.012) for x, y, _ in vfx.bolt((origin[0], origin[1], 0.012), tip, rng, 0.14, 4)]
        out.append((path, 0.011 * rng.uniform(0.6, 1.1)))
        fork = path[len(path) // 2]
        end = (fork[0] + math.cos(angle + 0.9) * far * 0.35, fork[1] + math.sin(angle + 0.9) * far * 0.35, 0.012)
        out.append(([(x, y, 0.012) for x, y, _ in vfx.bolt(fork, end, rng, 0.08, 3)], 0.005))
    return out


def ring(effect, frame, fps) -> tuple:
    """(radius, strength 0..1) of the shock ring: fast at first, fading as it grows."""
    k = share(effect, frame, fps)
    r0, r1 = effect.get("r0", 0.15), effect.get("r1", 3.0)
    return r0 + (r1 - r0) * (1 - (1 - k) ** 2.2), (1.0 - k) ** 1.4


def flash_power(effect, frame, fps) -> float:
    k = share(effect, frame, fps)
    flicker = 0.4 if 0.3 < k < 0.42 else 1.0
    return effect.get("power", 400.0) * (1.0 - k) ** 1.6 * flicker


def thrown(effect, origin, fps, total) -> list:
    """[{frame: (position, spin radians (x, y, z), size)}] for debris chunks or dust puffs."""
    rng = random.Random(effect["seed"])
    dust = effect["kind"] == "dust"
    span = frames(effect, fps, total)
    count = effect.get("count", 26 if dust else 40)
    speed = effect.get("speed", 1.4 if dust else 3.2)
    out = []
    for _ in range(count):
        angle = rng.uniform(0, 2 * math.pi)
        rise = rng.uniform(0.02, 0.3) if dust else rng.uniform(0.25, 1.0)
        flat = math.sqrt(max(0.0, 1.0 - rise * rise))
        v = speed * rng.uniform(0.3, 1.0)
        velocity = [v * flat * math.cos(angle), v * flat * math.sin(angle), v * rise]
        size = effect.get("size", 0.28 if dust else 0.05) * rng.uniform(0.45, 1.25)
        spin = [rng.uniform(-9, 9) for _ in range(3)]
        pos = [origin[0] + rng.uniform(-0.08, 0.08), origin[1] + rng.uniform(-0.08, 0.08),
               max(size * 0.4, origin[2])]
        turn = [rng.uniform(0, 6.28) for _ in range(3)]
        track, dt = {}, 1.0 / fps
        for f in span:
            k = share(effect, f, fps)
            now = size * (0.4 + 1.8 * k) if dust else size
            track[f] = (tuple(pos), tuple(turn), now)
            drag = 0.9 if dust else 0.985
            fall = vfx.GRAVITY * dt * (0.02 if dust else 1.0)
            velocity = [velocity[0] * drag, velocity[1] * drag, velocity[2] * drag - fall]
            pos = [pos[i] + velocity[i] * dt for i in range(3)]
            floor = now * (0.15 if dust else 0.45)
            if pos[2] < floor:
                pos[2] = floor
                velocity = [velocity[0] * 0.55, velocity[1] * 0.55, -velocity[2] * (0.0 if dust else 0.32)]
                spin = [s * 0.5 for s in spin]
            turn = [turn[i] + spin[i] * dt for i in range(3)]
        out.append(track)
    return out


def embers(effect, origin, fps, total) -> list:
    """[{frame: (position, size)}]: specks that rise, drift and wink, born at different times."""
    rng = random.Random(effect["seed"])
    span = frames(effect, fps, total)
    out = []
    for _ in range(effect.get("count", 120)):
        born = span.start + int(rng.uniform(0, max(1, len(span) * 0.65)))
        angle, far = rng.uniform(0, 2 * math.pi), math.sqrt(rng.random()) * effect.get("radius", 2.2)
        x, y, z = origin[0] + math.cos(angle) * far, origin[1] + math.sin(angle) * far, rng.uniform(0.02, 0.35)
        rise = effect.get("rise", 0.45) * rng.uniform(0.4, 1.4)
        phase, size = rng.uniform(0, 6.28), rng.uniform(0.005, 0.014)
        track = {}
        for f in range(born, span.stop):
            age = (f - born) / fps
            drift = 0.12 * math.sin(age * 2.1 + phase)
            wink = 0.65 + 0.35 * math.sin(age * 11.0 + phase * 3)
            grow = min(1.0, age * 4.0) * min(1.0, (span.stop - f) / fps)
            track[f] = ((x + drift, y + 0.07 * math.cos(age * 1.7 + phase), z + rise * age), size * wink * grow)
        out.append(track)
    return out
