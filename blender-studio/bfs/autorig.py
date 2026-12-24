"""Put our skeleton into your own model: where the joints go, from named parts or from the shape. Pure Python.

Parts mode, for block models whose pieces are separate objects (Head, Body, RightArm, LeftLeg and so on): every piece
is bound to its bones, and arms and legs are cut at elbow, wrist, knee and ankle so they bend.
Mesh mode, for one humanoid mesh standing with arms out or down: joints from body proportions and the arm tips; the
skin is then weighted by Blender. Both are fits to look at, not measurements.
Axes: metres, Z up, the character faces -Y, its left is +X.
"""

import re

LIMB_CUTS = (5 / 12, 10 / 12)          # elbow and wrist (knee and ankle) as shares of the limb from its top
TORSO_CUTS = (1 / 3, 2 / 3)            # hips | spine | chest, from the bottom


class RigFitError(ValueError):
    pass


def part_role(name):
    """The role of a part from its name, or None: head, torso, arm.L, arm.R, leg.L, leg.R."""
    n = re.sub(r"[^a-z0-9]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(name)).lower()).strip()
    words = n.split()
    joined = "".join(words)
    side = None
    if "left" in joined or "l" in words:
        side = "L"
    elif "right" in joined or "r" in words:
        side = "R"
    for role, keys in (("arm", ("arm", "sleeve", "hand")), ("leg", ("leg", "pant", "foot", "boot", "shoe"))):
        if any(k in joined for k in keys) and "armor" not in joined:
            return f"{role}.{side}" if side else None
    if any(k in joined for k in ("head", "hat", "hair", "helmet", "mask", "face")):
        return "head"
    if any(k in joined for k in ("body", "torso", "chest", "jacket", "spine", "waist")):
        return "torso"
    return None


def _mid(a, b):
    return (a + b) / 2.0


def joints_from_parts(bounds) -> dict:
    """{bone: (head, tail)} from {role: ((x0, y0, z0), (x1, y1, z1))}. Needs head and torso; missing limbs get short
    bones at the torso so every tool finds the standard set."""
    if "head" not in bounds or "torso" not in bounds:
        raise RigFitError("parts mode needs a head and a torso (body) part")
    (hx0, hy0, hz0), (hx1, hy1, hz1) = bounds["head"]
    (tx0, ty0, tz0), (tx1, ty1, tz1) = bounds["torso"]
    cx, cy = _mid(tx0, tx1), _mid(ty0, ty1)
    height = tz1 - tz0
    if height <= 0 or hz1 <= hz0:
        raise RigFitError("the head or torso has no height")
    spine_z, chest_z = tz0 + height * TORSO_CUTS[0], tz0 + height * TORSO_CUTS[1]
    neck_top = max(tz1 + 0.02 * height, hz0 + 0.08 * (hz1 - hz0))
    bones = {
        "root": ((cx, cy, 0.0), (cx, cy - 0.35 * height, 0.0)),
        "hips": ((cx, cy, tz0), (cx, cy, spine_z)),
        "spine": ((cx, cy, spine_z), (cx, cy, chest_z)),
        "chest": ((cx, cy, chest_z), (cx, cy, tz1)),
        "neck": ((cx, cy, tz1), (cx, cy, neck_top)),
        "head": ((cx, cy, neck_top), (cx, cy, hz1)),
        "jaw": ((cx, cy, neck_top + 0.1 * (hz1 - neck_top)), (cx, hy0, neck_top + 0.1 * (hz1 - neck_top))),
    }
    for side, sign in (("L", 1.0), ("R", -1.0)):
        arm = bounds.get(f"arm.{side}")
        if arm:
            (ax0, ay0, az0), (ax1, ay1, az1) = arm
            x, y, top, bottom = _mid(ax0, ax1), _mid(ay0, ay1), az1, az0
            pivot_z = top - min(0.17 * (top - bottom), (ax1 - ax0) * 0.5)
        else:
            x = (tx1 if sign > 0 else tx0) + sign * 0.15 * height
            y, bottom, pivot_z, top = cy, tz0, tz1 - 0.15 * height, tz1
        length = pivot_z - bottom
        elbow, wrist = top - (top - bottom) * LIMB_CUTS[0], top - (top - bottom) * LIMB_CUTS[1]
        elbow = min(elbow, pivot_z - 0.05 * length)
        bones[f"shoulder.{side}"] = ((cx + sign * (tx1 - tx0) / 4.0, y, pivot_z), (x, y, pivot_z))
        bones[f"upper_arm.{side}"] = ((x, y, pivot_z), (x, y, elbow))
        bones[f"forearm.{side}"] = ((x, y, elbow), (x, y, wrist))
        bones[f"hand.{side}"] = ((x, y, wrist), (x, y, bottom))
        leg = bounds.get(f"leg.{side}")
        if leg:
            (lx0, ly0, lz0), (lx1, ly1, lz1) = leg
            x, y, top, bottom = _mid(lx0, lx1), _mid(ly0, ly1), lz1, lz0
        else:
            x, y, top, bottom = cx + sign * (tx1 - tx0) / 4.0, cy, tz0, 0.0
        knee, ankle = top - (top - bottom) * LIMB_CUTS[0], top - (top - bottom) * LIMB_CUTS[1]
        bones[f"thigh.{side}"] = ((x, y, top), (x, y, knee))
        bones[f"shin.{side}"] = ((x, y, knee), (x, y, ankle))
        bones[f"foot.{side}"] = ((x, y, ankle), (x, y - (top - bottom) / 3.0, bottom + (ankle - bottom) * 0.3))
    return bones


def joints_from_shape(low, high, tips, centre=(0.0, 0.0)) -> dict:
    """{bone: (head, tail)} for one humanoid mesh from its lowest and highest z and the two arm tips
    {"L": (x, y, z), "R": ...}."""
    height = high - low
    if height <= 0:
        raise RigFitError("the mesh has no height")
    cx, cy = centre
    z = lambda share: low + share * height
    bones = {
        "root": ((cx, cy, low), (cx, cy - 0.2 * height, low)),
        "hips": ((cx, cy, z(0.52)), (cx, cy, z(0.59))),
        "spine": ((cx, cy, z(0.59)), (cx, cy, z(0.69))),
        "chest": ((cx, cy, z(0.69)), (cx, cy, z(0.82))),
        "neck": ((cx, cy, z(0.82)), (cx, cy, z(0.865))),
        "head": ((cx, cy, z(0.865)), (cx, cy, z(1.0))),
        "jaw": ((cx, cy, z(0.88)), (cx, cy - 0.05 * height, z(0.875))),
    }
    for side, sign in (("L", 1.0), ("R", -1.0)):
        shoulder = (cx + sign * 0.105 * height, cy, z(0.8))
        tip = tips[side]
        if sign * (tip[0] - cx) <= 0:
            raise RigFitError(f"no {side} arm found on its side of the body: check which way the model faces")
        along = lambda share: tuple(a + (b - a) * share for a, b in zip(shoulder, tip))
        bones[f"shoulder.{side}"] = ((cx + sign * 0.02 * height, cy, z(0.8)), shoulder)
        bones[f"upper_arm.{side}"] = (shoulder, along(0.44))
        bones[f"forearm.{side}"] = (along(0.44), along(0.79))
        bones[f"hand.{side}"] = (along(0.79), tip)
        x = cx + sign * 0.055 * height
        bones[f"thigh.{side}"] = ((x, cy, z(0.52)), (x, cy - 0.008 * height, z(0.28)))
        bones[f"shin.{side}"] = ((x, cy - 0.008 * height, z(0.28)), (x, cy + 0.01 * height, z(0.05)))
        bones[f"foot.{side}"] = ((x, cy + 0.01 * height, z(0.05)), (x, cy - 0.08 * height, z(0.012)))
    return bones
