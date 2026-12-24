"""The shape of a drawn mouth: where it sits on a face and its outline for each shape key. Pure Python, tested.

A mouth is a row of columns across the face, each with a top and a bottom edge. The shape keys add up:
  mouth_open  the lips part, more in the middle (a square mouth parts evenly, as on block characters)
  mouth_round narrower and a little open, for "oo" and "oh"
  smile       the corners go up and the middle goes down
  frown       the opposite
Positions are in the face's own plane: x across (the character's left is +x), z up, in metres.
"""

import math

KEYS = ("mouth_open", "mouth_round", "smile", "frown")
SHAPES = ("soft", "square")
COLUMNS = 13


class MouthError(ValueError):
    pass


def _world(box, head_box):
    """(centre x, centre z, width, height) of a share box [u0, v0, u1, v1] (v downwards) on the head's front."""
    (x0, _, z0), (x1, _, z1) = head_box
    u0, v0, u1, v1 = box
    return (x0 + (u0 + u1) / 2.0 * (x1 - x0), z1 - (v0 + v1) / 2.0 * (z1 - z0),
            (u1 - u0) * (x1 - x0), (v1 - v0) * (z1 - z0))


def layout(face_map, width=None, height=None) -> dict:
    """Where the mouth goes. A painted mouth the scan found is used as it is (and must be covered); otherwise the mouth
    sits between the eyes and the chin. `width` and `height` are shares of the head: width of the mouth, and how far up
    from the chin its line sits."""
    if not face_map.get("eyes"):
        raise MouthError("a mouth is placed from the eyes: this face map has none")
    head = face_map["head_box"]
    (x0, _, z0), (x1, _, z1) = head
    head_w, head_h = x1 - x0, z1 - z0
    eyes = {side: _world(face_map["eyes"][side]["box"], head) for side in ("L", "R")}
    spread = abs(eyes["L"][0] - eyes["R"][0])
    eye_bottom = min(e[1] - e[3] / 2.0 for e in eyes.values())
    room = eye_bottom - z0
    if room <= 0.04 * head_h:
        raise MouthError("there is no room between the eyes and the chin for a mouth")
    painted = face_map.get("mouth")
    if painted and height is None:
        x, z, painted_w, painted_h = _world(painted["box"], head)
        wide = max(painted_w, 0.12 * head_w) if width is None else width * head_w
        cover = (painted_w * 1.12, painted_h * 1.15)
    else:
        x = (eyes["L"][0] + eyes["R"][0]) / 2.0
        # a face with little room under the eyes (low painted eyes) puts the line a little higher in it
        z = z0 + (height * head_h if height is not None else (0.45 if room >= 0.2 * head_h else 0.58) * room)
        wide = min(max(0.7 * spread, 0.18 * head_w), 0.5 * head_w) if width is None else width * head_w
        cover = None
    if not z0 < z < eye_bottom:
        raise MouthError("the mouth line must be between the chin and the eyes")
    closed = 0.02 * head_h
    margin = 0.008 * head_h
    down = min(0.13 * head_h, max(0.0, (z - z0) - closed / 2.0 - margin))      # never past the chin
    up = min(0.03 * head_h, max(0.0, (eye_bottom - z) - closed / 2.0 - margin))   # never into the eyes
    smile = min(0.2 * wide, 0.6 * (eye_bottom - z), 0.9 * (z - z0))
    return {"x": x, "z": z, "width": wide, "closed": closed, "open_down": down, "open_up": up, "smile": smile,
            "cover": cover}


def columns(plan, key=None, shape="soft", count=COLUMNS) -> list:
    """[(x, z top, z bottom)] across the mouth for the resting shape (key None) or for one shape key at 1."""
    if key is not None and key not in KEYS:
        raise MouthError(f"no mouth shape {key!r}; have {', '.join(KEYS)}")
    if shape not in SHAPES:
        raise MouthError(f"a mouth is {' or '.join(SHAPES)}, not {shape!r}")
    out = []
    for i in range(count):
        u = -1.0 + 2.0 * i / (count - 1)
        lens = 1.0 if shape == "square" else math.sqrt(max(0.0, 1.0 - u * u))
        taper = 1.0 if shape == "square" else 0.55 + 0.45 * (1.0 - u * u)
        x = plan["x"] + u * plan["width"] / 2.0
        top = plan["z"] + plan["closed"] / 2.0 * taper
        bottom = plan["z"] - plan["closed"] / 2.0 * taper
        if key == "mouth_open":
            top += plan["open_up"] * lens
            bottom -= plan["open_down"] * lens
        elif key == "mouth_round":
            x = plan["x"] + u * plan["width"] / 2.0 * 0.55
            top += plan["open_up"] * 0.5 * lens
            bottom -= plan["open_down"] * 0.3 * lens
        elif key in ("smile", "frown"):
            curve = plan["smile"] * (u * u - 0.35) * (1.0 if key == "smile" else -1.0)
            if shape == "square":                     # block faces step the corners instead of bending
                curve = plan["smile"] * (0.65 if abs(u) > 0.6 else -0.1) * (1.0 if key == "smile" else -1.0)
            top += curve
            bottom += curve
        lean = (x - plan["x"]) * plan.get("tilt", 0.0)         # a mouth that sits a little higher on one side
        out.append((x, top + lean, bottom + lean))
    return out


def key_values(track) -> dict:
    """{shape key: [value per frame]} from a face track (mouth, round, smile)."""
    frames = len(track["mouth"])
    rnd = track.get("round") or [0.0] * frames
    smile = track.get("smile") or [0.0] * frames
    clip = lambda v: round(max(0.0, min(1.0, v)), 4)
    return {"mouth_open": [clip(v) for v in track["mouth"]], "mouth_round": [clip(v) for v in rnd],
            "smile": [clip(v) for v in smile], "frown": [clip(-v) for v in smile]}
