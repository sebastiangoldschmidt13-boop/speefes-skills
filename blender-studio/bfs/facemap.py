"""Face scan: where the eyes and mouth are on a character, from a front picture of its head.

Pure Python, tested without Blender. bfs\\blender\\face_scan.py makes the picture from the character's own surface and
materials (one colour per sample, seen straight from the front, see-through texels skipped) and writes the face map.

Picture: rows from the top of the head box to the bottom, each a list of samples from the character's right to its left
(a viewer facing it sees the character's left on the right). A sample is (r, g, b) in sRGB 0..1, or None for a miss.

Eyes are found as a mirrored pair of small patches that stand out from the skin; a white pair counts extra, and colour
next to it is taken in as the iris, so two differently coloured irises are fine. It is a heuristic: the face map says
how sure it is, an annotated picture is written for checking, and a hand file can replace any box.

Boxes are shares of the picture: [left, top, right, bottom], 0..1 from the picture's top left corner.
"""

import colorsys
import json
import math
import struct
import zlib
from pathlib import Path

SCHEMA = "bs.face-map.v1"
SAME = 0.055                 # two neighbouring samples closer than this are one patch
MIN_AREA, MAX_AREA = 0.0015, 0.05          # share of the picture one eye patch may cover
EYE_ROWS = (0.25, 0.95)      # eye centres lie in this part of the head, from the top


class FaceMapError(ValueError):
    pass


def distance(a, b) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def mean(colours):
    n = len(colours)
    return tuple(sum(c[i] for c in colours) / n for i in range(3))


def saturation(c) -> float:
    return colorsys.rgb_to_hsv(*c)[1]


def whiteness(c) -> float:
    """1 for white, 0 for anything coloured or dark."""
    _, s, v = colorsys.rgb_to_hsv(*c)
    return max(0.0, (v - 0.75) / 0.25) * max(0.0, 1.0 - s / 0.2)


def skin_like(c) -> bool:
    h, s, v = colorsys.rgb_to_hsv(*c)
    return 0.02 <= h <= 0.12 and 0.15 <= s <= 0.75 and v >= 0.2


def patches(picture):
    """Connected areas of nearly one colour: [{'cells', 'colour', 'box' (cells: c0, r0, c1, r1), 'cx', 'cy'}]."""
    rows, cols = len(picture), len(picture[0])
    label = [[None] * cols for _ in range(rows)]
    found = []
    for r in range(rows):
        for c in range(cols):
            if picture[r][c] is None or label[r][c] is not None:
                continue
            seed = picture[r][c]
            stack, cells = [(r, c)], []
            label[r][c] = len(found)
            while stack:
                y, x = stack.pop()
                cells.append((y, x))
                for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                    if 0 <= ny < rows and 0 <= nx < cols and label[ny][nx] is None and picture[ny][nx] is not None \
                            and distance(picture[ny][nx], seed) <= SAME:
                        label[ny][nx] = len(found)
                        stack.append((ny, nx))
            ys, xs = [p[0] for p in cells], [p[1] for p in cells]
            found.append({"cells": cells, "colour": mean([picture[y][x] for y, x in cells]),
                          "box": (min(xs), min(ys), max(xs) + 1, max(ys) + 1),
                          "cx": sum(xs) / len(xs) + 0.5, "cy": sum(ys) / len(ys) + 0.5})
    return found, label


def skin_colour(found, rows):
    """The colour of the largest skin-like patch in the lower 70 percent, else the commonest patch there."""
    low = [p for p in found if p["cy"] > rows * 0.3]
    if not low:
        low = found
    skin = [p for p in low if skin_like(p["colour"])]
    return max(skin or low, key=lambda p: len(p["cells"]))["colour"]


def border_share(patch_cells, picture, skin) -> float:
    """Share of the samples touching the area that are skin."""
    inside = set(patch_cells)
    rows, cols = len(picture), len(picture[0])
    around = set()
    for y, x in inside:
        for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
            if (ny, nx) not in inside and 0 <= ny < rows and 0 <= nx < cols and picture[ny][nx] is not None:
                around.add((ny, nx))
    if not around:
        return 0.0
    return sum(1 for y, x in around if distance(picture[y][x], skin) < 0.15) / len(around)


def box_of(cells):
    ys, xs = [p[0] for p in cells], [p[1] for p in cells]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def grow_eye(core, found, label, picture, skin):
    """(eye cells, iris cells): the core patch plus the white of the eye and strongly coloured patches that touch it
    (the iris, possibly in two shades). The iris is whatever in the eye is not white."""
    taken = {label[core["cells"][0][0]][core["cells"][0][1]]}
    cells = list(core["cells"])
    iris = [] if whiteness(core["colour"]) >= 0.5 else list(core["cells"])
    limit = len(core["cells"]) * 6
    changed = True
    while changed:
        changed = False
        inside = set(cells)
        for y, x in list(inside):
            for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if not (0 <= ny < len(picture) and 0 <= nx < len(picture[0])) or (ny, nx) in inside:
                    continue
                i = label[ny][nx]
                if i is None or i in taken:
                    continue
                p = found[i]
                white = whiteness(p["colour"]) >= 0.5
                coloured = saturation(p["colour"]) >= 0.5 and distance(p["colour"], skin) > 0.25
                if (white or coloured) and len(cells) + len(p["cells"]) <= limit:
                    taken.add(i)
                    cells += p["cells"]
                    iris += [] if white else p["cells"]
                    changed = True
    return cells, iris


def share_box(box, cols, rows):
    return [round(box[0] / cols, 4), round(box[1] / rows, 4), round(box[2] / cols, 4), round(box[3] / rows, 4)]


def scan(picture) -> dict:
    """{'eyes': {'L': .., 'R': ..} or None, 'mouth': .. or None, 'skin', 'sure': 'good'|'low'|'none', 'score'}."""
    if not picture or not picture[0] or any(len(r) != len(picture[0]) for r in picture):
        raise FaceMapError("the picture must be rows of equal length")
    rows, cols = len(picture), len(picture[0])
    found, label = patches(picture)
    if not found:
        raise FaceMapError("the picture is empty: nothing was hit")
    skin = skin_colour(found, rows)
    total = rows * cols
    middle = cols / 2.0
    small = [p for p in found
             if MIN_AREA * total <= len(p["cells"]) <= MAX_AREA * total and distance(p["colour"], skin) > 0.18
             and EYE_ROWS[0] * rows <= p["cy"] <= EYE_ROWS[1] * rows
             and (p["box"][2] - p["box"][0]) <= 0.35 * cols]
    best = None
    for a in small:
        if a["cx"] >= middle:
            continue
        for b in small:
            if b["cx"] <= middle:
                continue
            if abs((a["cx"] + b["cx"]) / 2.0 - middle) > 0.08 * cols or abs(a["cy"] - b["cy"]) > 0.06 * rows:
                continue
            ratio = len(a["cells"]) / len(b["cells"])
            if not 0.5 <= ratio <= 2.0:
                continue
            alike = distance(a["colour"], b["colour"]) <= 0.25
            if not alike and not (saturation(a["colour"]) >= 0.5 and saturation(b["colour"]) >= 0.5):
                continue
            in_skin = (border_share(a["cells"], picture, skin) + border_share(b["cells"], picture, skin)) / 2.0
            contrast = (distance(a["colour"], skin) + distance(b["colour"], skin)) / 2.0
            white = (whiteness(a["colour"]) + whiteness(b["colour"])) / 2.0
            height = (a["cy"] + b["cy"]) / 2.0 / rows
            where = math.exp(-((height - 0.65) / 0.25) ** 2)
            apart = (b["cx"] - a["cx"]) / cols
            spread = 1.0 if 0.18 <= apart <= 0.75 else 0.3
            score = contrast * (1.0 + 1.5 * white) * (0.15 + in_skin) * (0.3 + where) * spread
            if best is None or score > best[0]:
                best = (score, a, b, in_skin)
    if best is None:
        return {"eyes": None, "mouth": None, "skin": [round(v, 4) for v in skin], "sure": "none", "score": 0.0}
    score, right, left, in_skin = best          # the patch on the picture's left is the character's right eye
    eyes = {}
    for side, core in (("L", left), ("R", right)):
        cells, iris = grow_eye(core, found, label, picture, skin)
        iris_cells = iris or core["cells"]
        white = [c for c in cells if whiteness(picture[c[0]][c[1]]) >= 0.5]
        eyes[side] = {"box": share_box(box_of(cells), cols, rows),
                      "iris_box": share_box(box_of(iris_cells), cols, rows),
                      "iris_colour": [round(v, 4) for v in mean([picture[y][x] for y, x in iris_cells])],
                      "sclera_colour": [round(v, 4) for v in mean([picture[y][x] for y, x in white])] if white else None}
    sure = "good" if score >= 0.25 and in_skin >= 0.15 else "low"
    return {"eyes": eyes, "mouth": find_mouth(picture, eyes, found, skin), "skin": [round(v, 4) for v in skin],
            "sure": sure, "score": round(score, 4)}


def find_mouth(picture, eyes, found=None, skin=None):
    """A centred patch below the eyes that sits in the skin and is wider than tall, or None. A patch that runs across
    nearly the whole head is a collar or the body under the chin, not a mouth."""
    rows, cols = len(picture), len(picture[0])
    if found is None:
        found = patches(picture)[0]
        skin = skin_colour(found, rows)
    total = rows * cols
    bottom = max(eyes["L"]["box"][3], eyes["R"]["box"][3]) * rows
    mouths = [p for p in found
              if p["box"][1] >= bottom + 0.02 * rows and abs(p["cx"] - cols / 2.0) <= 0.1 * cols
              and 0.0008 * total <= len(p["cells"]) <= 0.08 * total and distance(p["colour"], skin) > 0.09
              and (p["box"][2] - p["box"][0]) >= (p["box"][3] - p["box"][1])
              and (p["box"][2] - p["box"][0]) <= 0.8 * cols
              and border_share(p["cells"], picture, skin) >= 0.6]
    if not mouths:
        return None
    pick = max(mouths, key=lambda p: distance(p["colour"], skin) * len(p["cells"]))
    return {"box": share_box(pick["box"], cols, rows), "colour": [round(v, 4) for v in pick["colour"]]}


def find_head(names):
    """The head bone among a rig's bone names ("head", "Head", "mixamorig:Head", "Bip01_Head" ...), or None."""
    names = list(names)
    if "head" in names:
        return "head"
    plain = lambda n: n.lower().replace("-", "_")
    for test in (lambda n: plain(n) == "head",
                 lambda n: any(plain(n).endswith(sep + "head") for sep in (":", "_", ".", " "))):
        found = [n for n in names if test(n)]
        if found:
            return min(found, key=len)
    return None


PUPIL_SHAPES = ("square", "round", "oval", "slit", "diamond", "star", "heart", "none")
EYE_SHAPES = ("square", "round", "oval")


def outline(shape, points=28) -> list:
    """An eye, iris or pupil shape as (x, z) corners inside a 1 x 1 square centred on 0, going round once."""
    if shape == "square":
        return [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
    if shape in ("round", "oval"):                     # the same curve: the size given to it makes it round or oval
        return [(0.5 * math.cos(2 * math.pi * i / points), 0.5 * math.sin(2 * math.pi * i / points))
                for i in range(points)]
    if shape == "diamond":
        return [(0.0, -0.5), (0.5, 0.0), (0.0, 0.5), (-0.5, 0.0)]
    if shape == "slit":                                # pointed at top and bottom, like a cat's
        half = points // 2
        side = [-0.5 + i / half for i in range(half + 1)]
        right = [(0.5 * (1.0 - (2 * z) ** 2), z) for z in side]
        return right + [(-x, z) for x, z in reversed(right[1:-1])]
    if shape == "star":
        return [(r * math.sin(a), r * math.cos(a)) for i in range(10)
                for r, a in [(0.5 if i % 2 == 0 else 0.22, math.pi * i / 5)]]
    if shape == "heart":
        raw = []
        for i in range(points):
            t = 2 * math.pi * i / points
            raw.append((16 * math.sin(t) ** 3, 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)))
        zs = [z for _, z in raw]
        middle, size = (max(zs) + min(zs)) / 2.0, max(32.0, max(zs) - min(zs))
        return [(x / size, (z - middle) / size) for x, z in raw]
    raise FaceMapError(f"no shape {shape!r}")


def check_box(box, what):
    if not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in box)
            and box[0] < box[2] and box[1] < box[3]):
        raise FaceMapError(f"{what}: a box is [left, top, right, bottom] shares of the head picture, got {box!r}")


def validate(m) -> dict:
    """A face map file: schema, head box, eyes (or none), mouth (or none), skin colour."""
    if not isinstance(m, dict) or m.get("schema") != SCHEMA:
        raise FaceMapError(f"schema must be {SCHEMA}")
    box = m.get("head_box")
    if not (isinstance(box, list) and len(box) == 2 and all(len(p) == 3 for p in box)
            and all(box[0][i] < box[1][i] for i in range(3))):
        raise FaceMapError("head_box must be [[min x, y, z], [max x, y, z]] in metres")
    if m.get("eyes") is not None:
        for side in ("L", "R"):
            eye = m["eyes"].get(side)
            if not eye:
                raise FaceMapError("eyes need both L and R")
            check_box(eye.get("box"), f"eye {side}")
            check_box(eye.get("iris_box"), f"eye {side} iris")
    if m.get("mouth") is not None:
        check_box(m["mouth"].get("box"), "mouth")
    if len(m.get("skin", [])) != 3:
        raise FaceMapError("skin must be an r, g, b colour")
    return m


def load(path) -> dict:
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))


def apply_hand(result, hand) -> dict:
    """Replace what a hand file gives: eyes, mouth (null removes it), skin."""
    out = dict(result)
    for key in ("eyes", "mouth", "skin"):
        if key in hand:
            out[key] = hand[key]
    unknown = set(hand) - {"eyes", "mouth", "skin", "note"}
    if unknown:
        raise FaceMapError(f"a hand file takes eyes, mouth and skin, not {', '.join(sorted(unknown))}")
    out["sure"] = "hand"
    return out


def to_world(box, head_box) -> dict:
    """A picture box as metres: centre x and z, width, height (the picture spans the head box)."""
    (x0, _, z0), (x1, _, z1) = head_box
    w, h = x1 - x0, z1 - z0
    left, top, right, bottom = box
    return {"x": x0 + (left + right) / 2.0 * w, "z": z1 - (top + bottom) / 2.0 * h,
            "width": (right - left) * w, "height": (bottom - top) * h}


def marked_png(picture, result, scale=6) -> bytes:
    """The scanned picture, enlarged, with the eyes (green), irises (white) and mouth (blue) outlined."""
    rows, cols = len(picture), len(picture[0])
    width, height = cols * scale, rows * scale
    pixels = [[(40, 40, 40) if picture[y // scale][x // scale] is None else
               tuple(int(round(v * 255)) for v in picture[y // scale][x // scale]) for x in range(width)]
              for y in range(height)]

    def outline(box, colour):
        x0, y0 = int(box[0] * width), int(box[1] * height)
        x1, y1 = min(width - 1, int(box[2] * width)), min(height - 1, int(box[3] * height))
        for t in range(2):
            for x in range(x0, x1 + 1):
                pixels[min(height - 1, y0 + t)][x] = colour
                pixels[max(0, y1 - t)][x] = colour
            for y in range(y0, y1 + 1):
                pixels[y][min(width - 1, x0 + t)] = colour
                pixels[y][max(0, x1 - t)] = colour

    for eye in (result.get("eyes") or {}).values():
        outline(eye["box"], (0, 255, 0))
        outline(eye["iris_box"], (0, 255, 255))
    if result.get("mouth"):
        outline(result["mouth"]["box"], (0, 90, 255))
    raw = b"".join(b"\0" + bytes(v for px in row for v in px) for row in pixels)
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
