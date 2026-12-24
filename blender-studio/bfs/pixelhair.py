"""Blocky hair in the skin's own pixel style: which head pixels are hair, how thick each stands off, and how big the
forehead is. Pure Python (tested); bfs\\blender\\cast_build.py builds the raised pixels.

A cast look with "style": "blocky" wears this instead of the strand hair: the hair is painted pixel by pixel on the
64 x 64 skin (textured in four shades) and every hair pixel also stands a little off the head as a small box carrying
its own pixel's colour, so the hair has depth and catches light. "forehead" (small, medium, large) sets how far the
fringe comes down and how low the eyes sit; small is the studio's own main character's proportion.
"""

import random

HALF, TOP = 0.253, 1.828
PX = 2 * HALF / 8                       # one skin pixel on the head, in metres
CUTS = ("fringe", "side", "short", "long", "spiky")
# rows of the 8-row face the fringe covers, and where the eyes start on the 32-row face grid
FOREHEADS = {"small": {"fringe": 4, "eye_top": 20}, "medium": {"fringe": 3, "eye_top": 17},
             "large": {"fringe": 2, "eye_top": 15}}
FACES = ("top", "front", "back", "left", "right")


class PixelHairError(ValueError):
    pass


def forehead(size) -> dict:
    if size not in FOREHEADS:
        raise PixelHairError(f"forehead is {', '.join(FOREHEADS)}, not {size!r}")
    return FOREHEADS[size]


def depths(cut, size="medium", seed=1) -> dict:
    """{face: [rows covered, per column]} for front, back, left and right; the top is covered whole."""
    if cut not in CUTS:
        raise PixelHairError(f"cut is {', '.join(CUTS)}, not {cut!r}")
    rows = forehead(size)["fringe"]
    rng = random.Random(seed)
    if cut == "fringe":
        front = [rows + o for o in (0, 0, 0, -1, -1, 0, 0, 0)]
        side, back = [4, 4, 5, 5, 6, 6, 7, 7], [7] * 8
    elif cut == "side":
        front = [rows + o for o in (0, 0, 0, -1, -1, -2, -2, -2)]
        side, back = [3, 4, 4, 5, 5, 5, 6, 6], [6] * 8
    elif cut == "short":
        front = [rows - 1] * 8
        side, back = [2, 2, 2, 3, 3, 4, 4, 4], [4] * 8
    elif cut == "long":
        front = [rows + o for o in (0, -1, -1, -1, -1, -1, -1, 0)]
        side, back = [5, 7, 8, 8, 8, 8, 8, 8], [8] * 8
    else:
        front = [rows - 1 + (i % 2) - 1 for i in range(8)]
        side, back = [3, 3, 4, 4, 4, 5, 5, 5], [5] * 8
    ragged = lambda values: [max(0, min(8, v + (1 if rng.random() < 0.22 else 0))) for v in values]
    front = [max(0, min(rows, v)) for v in front]                      # never lower than the forehead allows
    back = ragged(back)
    side = ragged(side)
    # side faces: column 0 is the front edge on the character's left, the back edge on the right
    return {"front": front, "back": back, "left": side, "right": list(reversed(side))}


def mask(cut, size="medium", seed=1) -> dict:
    """{face: set of (column, row)} that are hair, rows from the top of each face."""
    d = depths(cut, size, seed)
    out = {"top": {(u, v) for u in range(8) for v in range(8)}}
    for face, columns in d.items():
        out[face] = {(u, v) for u, rows in enumerate(columns) for v in range(rows)}
    return out


def place(face, u, v) -> tuple:
    """The middle of a head pixel and the way it faces, in the head's rest space."""
    x = -HALF + (u + 0.5) * PX
    z = TOP - (v + 0.5) * PX
    if face == "front":
        return (x, -HALF, z), (0.0, -1.0, 0.0)
    if face == "back":
        return (-x, HALF, z), (0.0, 1.0, 0.0)
    if face == "left":
        return (HALF, x, z), (1.0, 0.0, 0.0)
    if face == "right":
        return (-HALF, -x, z), (-1.0, 0.0, 0.0)
    return (x, HALF - (v + 0.5) * PX, TOP), (0.0, 0.0, 1.0)


# heights of the head a tight accessory goes round: the hair there lies flat under it
PRESSED = {"headband": (1.722, 1.768)}


def boxes(cut, size="medium", seed=1, gear=()) -> list:
    """[{"face", "u", "v", "centre", "size"}] of every raised hair pixel: thin on the head, thicker at the fringe's
    edge, with tufts on top and spikes for the spiky cut."""
    rng = random.Random(seed * 13 + 5)
    covered = mask(cut, size, seed)
    out = []
    for face in FACES:
        for u, v in sorted(covered[face]):
            thick = PX * rng.uniform(0.17, 0.23)                       # a thin layer, like the skin's outer one
            if face != "top" and (u, v + 1) not in covered[face]:
                thick = PX * rng.uniform(0.28, 0.34)                    # the locks' ends stand out a little
            if face == "top" and cut == "spiky" and rng.random() < 0.45:
                thick = PX * rng.uniform(0.7, 1.2)
            centre, way = place(face, u, v)
            covered_by_gear = False
            for item in gear:
                low, high = PRESSED.get(item, (0.0, 0.0))
                if face != "top" and min(high, centre[2] + PX / 2) - max(low, centre[2] - PX / 2) > 0.01:
                    covered_by_gear = True                        # painted hair only, under the band
            if covered_by_gear:
                continue
            wide = [PX * 1.001] * 3
            axis = max(range(3), key=lambda i: abs(way[i]))
            wide[axis] = thick
            middle = [centre[i] + way[i] * (thick / 2 - 0.002) for i in range(3)]
            out.append({"face": face, "u": u, "v": v, "centre": [round(c, 5) for c in middle],
                        "size": [round(s, 5) for s in wide]})
    return out


def visible_forehead(cut, size) -> float:
    """Bare forehead in cm between the fringe (its middle four columns) and the eyes."""
    front = depths(cut, size)["front"][2:6]
    low = sum(front) / len(front) * PX
    eyes = forehead(size)["eye_top"] / 32 * 8 * PX
    return round((eyes - low) * 100, 1)
