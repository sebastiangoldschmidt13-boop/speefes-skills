"""Cinematic camera moves, living light, focus and recipes. Pure Python, no bpy; shot.py resolves them into a plan.

Data in data\\cine:
  moves\\<id>.json    bs.camera-move.v1  keys over the shot (t 0..1): azimuth, elevation and roll added in degrees,
                                         distance and lens multiplied, height added as a share of the framed height;
                                         "keep_size" holds the subject's size while the camera travels (dolly zoom);
                                         "shake" adds hand-held noise
  lights\\<id>.json   bs.light-fx.v1     how a light changes over time: flicker, flash, pulse, fade or colour
  recipes\\<id>.json  bs.cine-recipe.v1  a named look: move, lighting rig, light effects, focus, motion blur, angle

In a shot:  "cine_move": "orbit-left" | {"id": ..., "amount": 0.5}
            "light_fx": ["campfire-flicker", {"id": "lightning", "at_s": 1.2, "light": "all"}]
            "focus": {"fstop": 2.0, "depth_m": 0.0, "rack": [{"t": 0, "depth_m": 1.5}, {"t": 1, "depth_m": 0}]}
            "motion_blur": true
            "cine": "hero-reveal"     (a recipe; anything the shot says itself wins)
depth_m is how far behind the front of the framed part the focus sits (negative: in front of it).
Every number is a house choice, to be judged by eye.
"""

import json
import math
import random
from pathlib import Path

MOVE_SCHEMA, FX_SCHEMA, RECIPE_SCHEMA = "bs.camera-move.v1", "bs.light-fx.v1", "bs.cine-recipe.v1"
MOVE_FIELDS = {"azimuth": (-360.0, 360.0, 0.0), "elevation": (-80.0, 80.0, 0.0), "roll": (-90.0, 90.0, 0.0),
               "distance": (0.2, 6.0, 1.0), "lens": (0.25, 4.0, 1.0), "height": (-2.0, 2.0, 0.0)}
FX_KINDS = ("flicker", "flash", "pulse", "fade-in", "fade-out", "colour")
RECIPE_KEYS = ("cine_move", "light_fx", "focus", "motion_blur", "rig", "angle", "world", "glow_halo")
EASES = ("linear", "in", "out", "in-out")


class CineError(ValueError):
    pass


def _num(v, low, high, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
        raise CineError(f"{what} must be a number from {low:g} to {high:g}, got {v!r}")
    return float(v)


def folder(data_root, kind) -> Path:
    base = Path(data_root) if data_root else Path(__file__).resolve().parents[1] / "data"
    return base / "cine" / kind


def _load(data_root, kind, cid, schema, check):
    path = folder(data_root, kind) / f"{cid}.json"
    if not path.is_file():
        have = ", ".join(p.stem for p in sorted(folder(data_root, kind).glob("*.json")))
        raise CineError(f"no cine {kind[:-1]} {cid!r}; have {have or 'none'}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != schema or data.get("id") != cid:
        raise CineError(f"{path.name}: schema must be {schema} and id the file name")
    return check(data)


def check_move(m) -> dict:
    keys = m.get("keys")
    if not isinstance(keys, list) or len(keys) < 2:
        raise CineError(f"{m.get('id')}: a move needs at least two keys")
    last = -1.0
    for k in keys:
        t = _num(k.get("t"), 0.0, 1.0, f"{m['id']}: key t")
        if t <= last:
            raise CineError(f"{m['id']}: key times must rise")
        last = t
        for name, value in k.items():
            if name != "t":
                if name not in MOVE_FIELDS:
                    raise CineError(f"{m['id']}: unknown key field {name}")
                _num(value, *MOVE_FIELDS[name][:2], f"{m['id']}: {name}")
    if keys[0]["t"] != 0.0 or keys[-1]["t"] != 1.0:
        raise CineError(f"{m['id']}: keys must start at t 0 and end at t 1")
    if m.get("ease", "in-out") not in EASES:
        raise CineError(f"{m['id']}: ease is one of {', '.join(EASES)}")
    shake = m.get("shake")
    if shake is not None:
        _num(shake.get("deg", 0.0), 0.0, 8.0, f"{m['id']}: shake.deg")
        _num(shake.get("hz", 2.0), 0.1, 12.0, f"{m['id']}: shake.hz")
    return m


def check_fx(fx) -> dict:
    if fx.get("kind") not in FX_KINDS:
        raise CineError(f"{fx.get('id')}: kind is one of {', '.join(FX_KINDS)}")
    _num(fx.get("amount", 1.0), 0.0, 50.0, f"{fx['id']}: amount")
    _num(fx.get("hz", 1.0), 0.05, 30.0, f"{fx['id']}: hz")
    _num(fx.get("length_s", 1.0), 0.03, 60.0, f"{fx['id']}: length_s")
    colour = fx.get("colour")
    if colour is not None and not (isinstance(colour, list) and len(colour) == 3 and all(0 <= c <= 1 for c in colour)):
        raise CineError(f"{fx['id']}: colour is r, g, b from 0 to 1")
    if fx["kind"] == "colour" and colour is None:
        raise CineError(f"{fx['id']}: a colour effect needs a colour")
    return fx


def check_recipe(r) -> dict:
    unknown = set(r.get("shot", {})) - set(RECIPE_KEYS)
    if not r.get("shot") or unknown:
        raise CineError(f"{r.get('id')}: a recipe sets {', '.join(RECIPE_KEYS)}" + (f", not {', '.join(unknown)}" if unknown else ""))
    return r


def load_move(cid, data_root=None):
    return _load(data_root, "moves", cid, MOVE_SCHEMA, check_move)


def load_fx(cid, data_root=None):
    return _load(data_root, "lights", cid, FX_SCHEMA, check_fx)


def load_recipe(cid, data_root=None):
    return _load(data_root, "recipes", cid, RECIPE_SCHEMA, check_recipe)


def with_recipe(shot, data_root=None) -> dict:
    """The shot with its recipe's settings filled in; the shot's own settings win."""
    if not shot.get("cine"):
        return shot
    recipe = load_recipe(shot["cine"], data_root)
    out = dict(recipe["shot"])
    out.update(shot)
    return out


def ease(t, kind):
    if kind == "linear":
        return t
    if kind == "in":
        return t * t
    if kind == "out":
        return 1 - (1 - t) * (1 - t)
    return t * t * (3 - 2 * t)


def move_at(move, t, amount=1.0) -> dict:
    """The move's values at time t (0..1): offsets and multipliers, scaled by amount."""
    keys = move["keys"]
    i = max(j for j, k in enumerate(keys) if k["t"] <= t + 1e-9)
    j = min(i + 1, len(keys) - 1)
    a, b = keys[i], keys[j]
    local = 0.0 if i == j else ease((t - a["t"]) / (b["t"] - a["t"]), move.get("ease", "in-out"))
    out = {}
    for name, (_, _, default) in MOVE_FIELDS.items():
        value = a.get(name, default) + (b.get(name, default) - a.get(name, default)) * local
        out[name] = default + (value - default) * amount
    if move.get("keep_size"):
        out["lens"] = out["distance"]          # the lens grows with the distance, so the subject keeps its size
    return out


def shake_at(move, seconds, seed=1):
    """(azimuth, elevation, roll) degrees of hand-held noise at a time, smooth and repeatable."""
    shake = move.get("shake")
    if not shake:
        return 0.0, 0.0, 0.0
    rng = random.Random(int(seed))
    out = []
    for share in (1.0, 0.7, 0.35):
        total = 0.0
        for scale, weight in ((1.0, 0.65), (2.3, 0.35)):
            total += weight * math.sin(2 * math.pi * shake.get("hz", 2.0) * scale * rng.uniform(0.85, 1.15) * seconds
                                       + rng.uniform(0, 6.283))
        out.append(shake.get("deg", 0.0) * share * total)
    return tuple(out)


def fx_series(effects, light_names, frames, fps, seed=1) -> dict:
    """{light name: {"energy": [multiplier per frame], "colour": [(r, g, b) or None per frame]}} for the lights that
    change. effects: [(effect data, shot entry)]; an entry may give light ("key", "all" ...), at_s and amount."""
    out = {}
    for number, (fx, entry) in enumerate(effects):
        target = entry.get("light", fx.get("light", "key"))
        names = list(light_names) if target == "all" else [target]
        missing = [n for n in names if n not in light_names]
        if missing:
            raise CineError(f"light effect {fx['id']}: the rig has no light {missing[0]!r}; it has {', '.join(light_names)}")
        amount = float(entry.get("amount", fx.get("amount", 1.0)))
        hz = fx.get("hz", 1.0)
        at, length = float(entry.get("at_s", fx.get("at_s", 0.0))), float(entry.get("length_s", fx.get("length_s", 1.0)))
        for index, name in enumerate(names):
            rng = random.Random(int(seed) * 977 + number * 31 + index)
            track = out.setdefault(name, {"energy": [1.0] * frames, "colour": [None] * frames})
            phases = [rng.uniform(0, 6.283) for _ in range(3)]
            for f in range(frames):
                t = f / fps
                since = t - at
                if fx["kind"] == "flicker":
                    noise = (0.55 * math.sin(2 * math.pi * hz * t + phases[0]) + 0.3 * math.sin(2 * math.pi * hz * 2.7 * t + phases[1])
                             + 0.15 * math.sin(2 * math.pi * hz * 5.9 * t + phases[2]))
                    track["energy"][f] *= max(0.0, 1.0 + amount * noise)
                elif fx["kind"] == "pulse":
                    track["energy"][f] *= max(0.0, 1.0 + amount * math.sin(2 * math.pi * hz * t))
                elif fx["kind"] == "flash":                 # two quick strokes, the second weaker
                    peak = 0.0
                    for delay, strength in ((0.0, 1.0), (length * 0.45, 0.6)):
                        x = since - delay
                        if 0.0 <= x < length * 0.4:
                            peak = max(peak, strength * (1.0 - x / (length * 0.4)))
                    track["energy"][f] *= 1.0 + amount * peak
                    if peak > 0 and fx.get("colour"):
                        track["colour"][f] = tuple(fx["colour"])
                elif fx["kind"] in ("fade-in", "fade-out"):
                    share = max(0.0, min(1.0, since / length))
                    share = ease(share, "in-out")
                    track["energy"][f] *= share if fx["kind"] == "fade-in" else 1.0 - share
                else:                                       # colour
                    share = ease(max(0.0, min(1.0, since / length)), "in-out")
                    if share > 0:
                        track["colour"][f] = tuple([*fx["colour"], ])
                        track.setdefault("share", [0.0] * frames)[f] = share
    return out


def focus_track(focus, frames, front_distance_at) -> dict:
    """Focus distance per frame. front_distance_at(f) is the camera's distance to the front of the framed part."""
    fstop = _num(focus.get("fstop", 2.8), 0.1, 32.0, "focus.fstop")
    rack = focus.get("rack")
    if rack:
        keys = sorted(rack, key=lambda k: k["t"])
        for k in keys:
            _num(k.get("t"), 0.0, 1.0, "focus.rack t")
            _num(k.get("depth_m"), -20.0, 200.0, "focus.rack depth_m")
    out = []
    for f in range(frames):
        t = f / (frames - 1) if frames > 1 else 0.0
        if rack:
            before = [k for k in keys if k["t"] <= t] or [keys[0]]
            after = [k for k in keys if k["t"] >= t] or [keys[-1]]
            a, b = before[-1], after[0]
            local = 0.0 if b["t"] == a["t"] else ease((t - a["t"]) / (b["t"] - a["t"]), "in-out")
            depth = a["depth_m"] + (b["depth_m"] - a["depth_m"]) * local
        else:
            depth = _num(focus.get("depth_m", 0.0), -20.0, 200.0, "focus.depth_m")
        out.append(max(0.05, front_distance_at(f) + depth))
    return {"fstop": fstop, "distance_m": [round(v, 4) for v in out]}
