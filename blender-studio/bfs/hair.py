"""Hair on any character: where it is, and how hanging locks of it move.

Pure Python, tested without Blender. Blender sides: bfs\\blender\\hair_scan.py (finds the hair from names and from the
head's own colours seen from five sides) and bfs\\blender\\hair_physics.py (grows locks where the hair is and keys
their swing). Presets: data\\hair\\<id>.json (bs.hair.v1).

The swing is a damped spring per segment, not a strand simulation:
  gravity    how far a lock stays hanging straight down while the head tips (1) or turns with the head (0)
  freq_hz    how fast it swings back; zeta how quickly it settles (below 0.3 it bounces)
  inertia    degrees of lag per m/s^2 of head movement
  wind       degrees of push at full wind strength
  limit_deg  the furthest a segment bends away from the head; it never bends into the head
  hold       frames each pose is held (2 = animated "on twos", the cartoon way)
Every number is a house choice, to be judged by eye.
"""

import json
import math
import random
from pathlib import Path

SCHEMA = "bs.hair.v1"
MAP_SCHEMA = "bs.hair-map.v1"
HAIR_WORDS = ("hair", "fringe", "bangs", "ponytail", "pigtail", "braid", "tuft", "mane", "curl", "strand", "locks")
NOT_HAIR = ("chair", "hairless", "mohair")
VIEWS = ("front", "back", "left", "right", "top")
SIDES = ("back", "left", "right", "front")
# for each side: which turn swings a lock ("x" nods, "y" tips sideways) and the sign that moves its tip AWAY from the head
SWING = {"back": ("x", 1.0), "front": ("x", -1.0), "left": ("y", -1.0), "right": ("y", 1.0)}
INTO_HEAD_DEG = 3.0          # how far a lock may press toward the head
RANGES = {"freq_hz": (0.3, 8.0), "zeta": (0.02, 2.0), "gravity": (0.0, 1.0), "inertia": (0.0, 20.0),
          "wind": (0.0, 60.0), "limit_deg": (1.0, 90.0), "hold": (1, 4), "length": (0.05, 2.5), "segments": (1, 6)}
WINDS = {"none": 0.0, "calm": 0.12, "breeze": 0.4, "gusty": 0.75, "storm": 1.0}


class HairError(ValueError):
    pass


def validate(p) -> dict:
    if not isinstance(p, dict) or p.get("schema") != SCHEMA:
        raise HairError(f"schema must be {SCHEMA}")
    for key in ("id", "title", "basis"):
        if not p.get(key):
            raise HairError(f"{p.get('id', '?')}: missing {key}")
    for key, (low, high) in RANGES.items():
        value = p.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise HairError(f"{p['id']}: {key} must be a number from {low:g} to {high:g}, got {value!r}")
    for key in ("hold", "segments"):
        if p[key] != int(p[key]):
            raise HairError(f"{p['id']}: {key} must be a whole number")
    return p


def load_preset(pid, folder=None) -> dict:
    path = Path(folder or Path(__file__).resolve().parents[1] / "data" / "hair") / f"{pid}.json"
    if not path.is_file():
        raise HairError(f"no hair preset {pid} in data\\hair")
    return validate(json.loads(path.read_text(encoding="utf-8")))


def is_hair_name(name) -> bool:
    low = str(name).lower()
    return any(w in low for w in HAIR_WORDS) and not any(w in low for w in NOT_HAIR)


# ---- finding painted hair ------------------------------------------------------------------------------------------

def _distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def clusters(views, merge=0.14) -> list:
    """Colour groups over all views: [{'colour', 'count': {view: samples}}], largest first."""
    found = []
    for view, grid in views.items():
        for row in grid:
            for c in row:
                if c is None:
                    continue
                for g in found:
                    if _distance(c, g["colour"]) <= merge:
                        g["count"][view] = g["count"].get(view, 0) + 1
                        break
                else:
                    found.append({"colour": tuple(c), "count": {view: 1}})
    return sorted(found, key=lambda g: -sum(g["count"].values()))


def skin_contact(views, skin, families) -> list:
    """For each colour family, its share of all places where skin meets a non-skin colour on the front and sides."""
    touching = [0] * len(families)
    total = 0
    for view in ("front", "left", "right", "back"):
        grid = views.get(view)
        if not grid:
            continue
        for y, row in enumerate(grid):
            for x, c in enumerate(row):
                if c is None or _distance(c, skin) > 0.2:
                    continue
                for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                    if not (0 <= ny < len(grid) and 0 <= nx < len(row)) or grid[ny][nx] is None:
                        continue
                    other = grid[ny][nx]
                    if _distance(other, skin) <= 0.2:
                        continue
                    total += 1
                    for i, f in enumerate(families):
                        if any(_distance(other, m) <= 0.14 for m in f["members"]):
                            touching[i] += 1
                            break
    return [t / total if total else 0.0 for t in touching]


def find_painted(views, skin) -> dict:
    """Which colour on the head is hair. views: {name: grid of (r, g, b) or None}, rows from the top of each picture.

    Hair is the non-skin colour that frames the face (it borders the skin) and covers the back and sides; a hat can
    cover more of a head than the hair does, but it rarely touches the face. A different colour that rules the top is
    reported as headwear. 'sure' is 'good' only when the hair colour clearly leads."""
    totals = {v: sum(1 for row in g for c in row if c is not None) or 1 for v, g in views.items()}
    groups = clusters(views)
    weights = {"back": 1.0, "left": 0.7, "right": 0.7, "top": 0.5, "front": 0.4}
    share = lambda g, v: g["count"].get(v, 0) / totals.get(v, 1)
    candidates = [g for g in groups if _distance(g["colour"], skin) > 0.2]
    if not candidates:
        return {"colour": None, "sure": "none", "coverage": {}, "headwear": None}
    # near shades of one hair colour count together
    families = []
    for g in candidates:
        for f in families:
            if _distance(g["colour"], f["colour"]) <= 0.2:
                for v, n in g["count"].items():
                    f["count"][v] = f["count"].get(v, 0) + n
                f["members"].append(g["colour"])
                break
        else:
            families.append({"colour": g["colour"], "count": dict(g["count"]), "members": [g["colour"]]})
    contact = skin_contact(views, skin, families)
    score = lambda f: (sum(w * share(f, v) for v, w in weights.items() if v in views)
                       + 3.0 * contact[families.index(f)])
    ranked = sorted(families, key=score, reverse=True)
    best = ranked[0]
    if score(best) < 0.25:
        return {"colour": None, "sure": "none", "coverage": {}, "headwear": None}
    lead = score(best) / (score(ranked[1]) + 1e-9) if len(ranked) > 1 else 9.0
    tops = [f for f in ranked[1:] if share(f, "top") > 0.5]
    return {"colour": [round(v, 4) for v in best["colour"]],
            "shades": [[round(v, 4) for v in c] for c in best["members"]],
            "coverage": {v: round(share(best, v), 3) for v in views},
            "headwear": [round(v, 4) for v in tops[0]["colour"]] if tops else None,
            "sure": "good" if lead >= 1.4 else "low"}


def columns(grid, shades, tolerance=0.14) -> list:
    """For each column of a side picture: (first row, last row) of hair, or None."""
    hair = lambda c: c is not None and any(_distance(c, s) <= tolerance for s in shades)
    out = []
    for x in range(len(grid[0])):
        rows = [y for y in range(len(grid)) if hair(grid[y][x])]
        out.append((rows[0], rows[-1]) if rows else None)
    return out


def lock_places(grid, shades, count) -> list:
    """Where locks hang from on one side: [(column share 0..1, bottom row share 0..1)] spread over the hairy columns."""
    cols = columns(grid, shades)
    width, height = len(cols), len(grid)
    hairy = [i for i, c in enumerate(cols) if c is not None]
    if len(hairy) < max(2, width // 10):
        return []
    places = []
    for k in range(count):
        i = hairy[int((k + 0.5) / count * len(hairy))]
        near = [cols[j][1] for j in range(max(0, i - 2), min(width, i + 3)) if cols[j] is not None]
        low = sorted(near)[len(near) // 2]
        places.append(((i + 0.5) / width, (low + 1) / height))
    return places


# ---- movement ------------------------------------------------------------------------------------------------------

def wind_series(strength, frames, fps, seed) -> list:
    """Gusting wind 0..1 per frame (the same seed gives the same wind)."""
    level = WINDS[strength] if isinstance(strength, str) else float(strength)
    rng = random.Random(int(seed))
    waves = [(rng.uniform(0.25, 0.6), rng.uniform(0, 6.3), 0.6), (rng.uniform(0.9, 1.7), rng.uniform(0, 6.3), 0.4)]
    return [max(0.0, level * (0.7 + sum(a * 0.5 * math.sin(2 * math.pi * hz * f / fps + ph) for hz, ph, a in waves)))
            for f in range(frames)]


def simulate(head, side, preset, fps=24, wind=None, substeps=8) -> list:
    """Bend of each segment per frame, in degrees about the side's swing axis, relative to the segment above it.

    head: per frame {"pitch": deg (nod, positive down), "roll": deg (tip, about +Y), "pos": (x, y, z) metres}.
    Returns [[segment 1, segment 2, ...] per frame]."""
    if side not in SWING:
        raise HairError(f"no side {side!r}")
    axis, away = SWING[side]
    n, segments = len(head), int(preset["segments"])
    omega, zeta = 2 * math.pi * preset["freq_hz"], preset["zeta"]
    wind = wind or [0.0] * n
    tilt = [h["pitch"] if axis == "x" else h["roll"] for h in head]
    across = 1 if axis == "x" else 0                       # head movement along y swings x-locks, along x the sides
    pos = [h["pos"][across] for h in head]
    speed = [0.0] + [(pos[i] - pos[i - 1]) * fps for i in range(1, n)]
    accel = [0.0] + [(speed[i] - speed[i - 1]) * fps for i in range(1, n)]
    angle, rate = [0.0] * segments, [0.0] * segments
    out = []
    dt = 1.0 / fps / substeps
    for f in range(n):
        for _ in range(substeps):
            above = 0.0
            for k in range(segments):
                weight = (k + 1) / segments                   # the tip moves more than the root
                # where this segment wants to be: hanging (the head's tilt taken back out), lagging, blown away
                hang = -tilt[f] * preset["gravity"] if k == 0 else 0.0
                lag = preset["inertia"] * accel[f] * weight * (1.0 if axis == "x" else -1.0)
                push = away * preset["wind"] * wind[f] * weight
                want = hang + lag + push
                rate[k] += (-omega * omega * (angle[k] - want) - 2 * zeta * omega * rate[k]) * dt
                angle[k] += rate[k] * dt
                outward = angle[k] * away                     # never into the head, never past the limit
                low = -INTO_HEAD_DEG - max(0.0, above)
                if k == 0 and side != "front":
                    # behind and beside the head a lock hangs below it, over the neck: it may swing in as far as
                    # straight down (a bowed head), though never further than its limit
                    low = max(-preset["limit_deg"], min(low, hang * away - INTO_HEAD_DEG))
                bounded = max(low, min(preset["limit_deg"], outward))
                if bounded != outward:
                    angle[k], rate[k] = bounded * away, 0.0
                above += angle[k] * away
        out.append([round(a, 4) for a in angle])
    hold = int(preset["hold"])
    return [out[(i // hold) * hold] for i in range(n)]
