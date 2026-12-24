"""How far every joint sits from the main joint, for any rig. Pure Python, tested without Blender.

Frames: metres, Blender axes as in CONTRACT.md (the character faces -Y, its left side is +X, +Z is up). The main joint
is the head of the `hips` bone. Every offset and length is also given as a fraction of the character's height H, so one
preset fits any size.

A preset (data/proportions/*.json, schema bs.proportions.v1) holds only what does not depend on the pose:
  hip_height    height of the main joint above the floor
  trunk_joints  joint offsets from the main joint: spine, chest, neck, head, head_top and the left shoulder, upper arm
                (the shoulder joint) and thigh (the hip joint). The right side mirrors the left (x negated).
  segments      lengths: upper_arm, forearm, hand, thigh, shin, foot (head of one joint to the next)
All as fractions of H. Limb directions are not part of a preset; `layout` puts the arms in an A-pose and the legs
straight to build a guide skeleton.
"""

import json
import math
from pathlib import Path

SCHEMA = "bs.proportions.v1"
MAP_SCHEMA = "bs.bonemap.v1"
MAIN = "hips"
TRUNK = ("spine", "chest", "neck", "head", "head_top", "shoulder.L", "upper_arm.L", "thigh.L")
SEGMENTS = ("upper_arm", "forearm", "hand", "thigh", "shin", "foot")
OPTIONAL_BONES = ("spine", "chest", "neck", "shoulder.L", "shoulder.R")   # some rigs (Roblox R15) have none
# standard bones a measurement needs: (segment, from bone, to bone/end)
SEGMENT_ENDS = {
    "upper_arm": ("upper_arm", "head", "forearm", "head"),
    "forearm": ("forearm", "head", "hand", "head"),
    "hand": ("hand", "head", "hand", "tail"),
    "thigh": ("thigh", "head", "shin", "head"),
    "shin": ("shin", "head", "foot", "head"),
    "foot": ("foot", "head", "foot", "tail"),
}
REQUIRED_BONES = ("hips", "spine", "chest", "neck", "head",
                  "shoulder.L", "upper_arm.L", "forearm.L", "hand.L", "thigh.L", "shin.L", "foot.L",
                  "shoulder.R", "upper_arm.R", "forearm.R", "hand.R", "thigh.R", "shin.R", "foot.R")


class ProportionError(ValueError):
    pass


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def _mul(a, k):
    return tuple(x * k for x in a)


def _len(a):
    return math.sqrt(sum(x * x for x in a))


def validate(preset) -> dict:
    if not isinstance(preset, dict) or preset.get("schema") != SCHEMA:
        raise ProportionError(f"schema must be {SCHEMA}")
    for key in ("id", "hip_height", "trunk_joints", "segments", "tolerance", "basis"):
        if key not in preset:
            raise ProportionError(f"{preset.get('id', '?')}: missing {key}")
    if not 0.2 <= preset["hip_height"] <= 0.8:
        raise ProportionError(f"{preset['id']}: hip_height must be 0.2 to 0.8 of the height")
    for name in TRUNK:
        v = preset["trunk_joints"].get(name)
        if not (isinstance(v, list) and len(v) == 3):
            raise ProportionError(f"{preset['id']}: trunk_joints.{name} must be [x, y, z]")
    for name in SEGMENTS:
        v = preset["segments"].get(name)
        if not isinstance(v, (int, float)) or not 0.01 <= v <= 0.6:
            raise ProportionError(f"{preset['id']}: segments.{name} must be 0.01 to 0.6 of the height")
    ankle = preset["hip_height"] - preset["segments"]["thigh"] - preset["segments"]["shin"]
    if ankle < -1e-6:
        raise ProportionError(f"{preset['id']}: the legs are longer than the hip height (ankle below the floor)")
    return preset


def load_preset(path) -> dict:
    return validate(json.loads(Path(path).read_text(encoding="utf-8")))


def load_bone_map(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != MAP_SCHEMA or not isinstance(data.get("map"), dict):
        raise ProportionError(f"{path}: schema must be {MAP_SCHEMA} with a map")
    return data


def apply_map(bones, bone_map):
    """{standard name: bone data} from the rig's own names. Returns (mapped, missing core names).

    A map may name `tail_from` bones: the head of that bone is the end of ours (a Mixamo hand ends at the middle finger's
    first joint, a foot at the toe base). Optional bones (spine, chest, neck, shoulders) may be absent."""
    mapped, missing = {}, []
    for standard in REQUIRED_BONES:
        own = bone_map["map"].get(standard)
        if own is None or own not in bones:
            if standard not in OPTIONAL_BONES:
                missing.append(standard)
            continue
        data = dict(bones[own])
        end = bone_map.get("tail_from", {}).get(standard)
        if end and end in bones:
            data["tail"] = list(bones[end]["head"])
        mapped[standard] = data
    return mapped, missing


def measure(joints, height_m, floor_z=0.0) -> dict:
    """Offsets from the main joint and segment lengths, from {bone: {"head": [..], "tail": [..]}} in metres."""
    missing = [b for b in REQUIRED_BONES if b not in joints and b not in OPTIONAL_BONES]
    if missing:
        raise ProportionError(f"missing bones: {', '.join(missing)}")
    if height_m <= 0:
        raise ProportionError("height must be above 0")
    main = tuple(joints[MAIN]["head"])
    offsets = {}
    for bone in REQUIRED_BONES:
        if bone not in joints:
            continue
        off = _sub(joints[bone]["head"], main)
        offsets[bone] = {"offset_m": [round(c, 5) for c in off], "frac": [round(c / height_m, 5) for c in off],
                         "distance_m": round(_len(off), 5), "distance_frac": round(_len(off) / height_m, 5)}
    top = _sub(joints["head"]["tail"], main)
    offsets["head_top"] = {"offset_m": [round(c, 5) for c in top], "frac": [round(c / height_m, 5) for c in top],
                           "distance_m": round(_len(top), 5), "distance_frac": round(_len(top) / height_m, 5)}
    segments, sym = {}, 0.0
    for seg, (a, ae, b, be) in SEGMENT_ENDS.items():
        values = []
        for side in ("L", "R"):
            values.append(_len(_sub(joints[f"{b}.{side}"][be], joints[f"{a}.{side}"][ae])))
        sym = max(sym, abs(values[0] - values[1]) / height_m)
        segments[seg] = round(values[0] / height_m, 5)
    for bone in ("shoulder", "upper_arm", "thigh"):
        if f"{bone}.L" not in joints or f"{bone}.R" not in joints:
            continue
        left = _sub(joints[f"{bone}.L"]["head"], main)
        right = _sub(joints[f"{bone}.R"]["head"], main)
        mirrored = (-right[0], right[1], right[2])
        sym = max(sym, _len(_sub(left, mirrored)) / height_m)
    widths = {name: round(abs(joints[f"{name}.L"]["head"][0] - joints[f"{name}.R"]["head"][0]) / height_m, 5)
              for name in ("upper_arm", "thigh")}
    return {"height_m": round(height_m, 5), "main_joint": MAIN,
            "hip_height": round((main[2] - floor_z) / height_m, 5), "offsets": offsets, "segments": segments,
            "joint_widths": widths, "asymmetry_frac": round(sym, 5)}


def preset_from_measure(measured, preset_id, basis, tolerance=0.02, archetype="humanoid") -> dict:
    """A preset that describes a measured rig."""
    absent = [name for name in TRUNK if name not in measured["offsets"]]
    if absent:
        raise ProportionError(f"a preset needs every trunk joint; this rig has none of: {', '.join(absent)}")
    trunk = {}
    for name in TRUNK:
        trunk[name] = [round(c, 5) for c in measured["offsets"][name]["frac"]]
    return validate({"schema": SCHEMA, "id": preset_id, "archetype": archetype,
                     "reference_height_m": measured["height_m"], "hip_height": measured["hip_height"],
                     "trunk_joints": trunk, "segments": dict(measured["segments"]), "tolerance": tolerance,
                     "basis": basis})


def compare(measured, preset) -> list:
    """One row per checked item: preset value, measured value, difference (fraction of height) and whether it is
    inside the tolerance. This reports; it never fails a model by itself."""
    tol = float(preset["tolerance"])
    rows = [{"item": "hip_height", "preset": preset["hip_height"], "measured": measured["hip_height"]}]
    for name in TRUNK:
        if name not in measured["offsets"]:
            continue                                   # an optional bone this rig does not have
        want = preset["trunk_joints"][name]
        got = measured["offsets"][name]["frac"]
        for axis, label in enumerate("xyz"):
            rows.append({"item": f"{name}.{label}", "preset": want[axis], "measured": got[axis]})
    for seg in SEGMENTS:
        rows.append({"item": f"segment.{seg}", "preset": preset["segments"][seg], "measured": measured["segments"][seg]})
    for r in rows:
        r["diff"] = round(r["measured"] - r["preset"], 5)
        r["within"] = abs(r["diff"]) <= tol + 1e-9
    return rows


def layout(preset, height_m, arm_angle_deg=45.0) -> dict:
    """A guide skeleton for a height: {bone: {"head": [..], "tail": [..], "parent": name or None}}.

    Arms in an A-pose (arm_angle_deg away from straight down), legs straight, feet forward and a little down."""
    validate(preset)
    if height_m <= 0:
        raise ProportionError("height must be above 0")
    h = float(height_m)
    hips = (0.0, 0.0, preset["hip_height"] * h)
    at = lambda name: _add(hips, _mul(preset["trunk_joints"][name], h))
    seg = {k: v * h for k, v in preset["segments"].items()}
    bones = {}

    def put(name, head, tail, parent):
        bones[name] = {"head": [round(c, 6) for c in head], "tail": [round(c, 6) for c in tail], "parent": parent}

    put("root", (0.0, 0.0, 0.0), (0.0, -0.1 * h, 0.0), None)
    put("hips", hips, at("spine"), "root")
    put("spine", at("spine"), at("chest"), "hips")
    put("chest", at("chest"), at("neck"), "spine")
    put("neck", at("neck"), at("head"), "chest")
    put("head", at("head"), at("head_top"), "neck")
    angle = math.radians(arm_angle_deg)
    for side, sx in (("L", 1.0), ("R", -1.0)):
        mirror = lambda p: (p[0] * sx, p[1], p[2])
        clav, joint, hip = mirror(at("shoulder.L")), mirror(at("upper_arm.L")), mirror(at("thigh.L"))
        put(f"shoulder.{side}", clav, joint, "chest")
        direction = (sx * math.sin(angle), 0.0, -math.cos(angle))
        elbow = _add(joint, _mul(direction, seg["upper_arm"]))
        wrist = _add(elbow, _mul(direction, seg["forearm"]))
        tip = _add(wrist, _mul(direction, seg["hand"]))
        put(f"upper_arm.{side}", joint, elbow, f"shoulder.{side}")
        put(f"forearm.{side}", elbow, wrist, f"upper_arm.{side}")
        put(f"hand.{side}", wrist, tip, f"forearm.{side}")
        knee = _add(hip, (0.0, 0.0, -seg["thigh"]))
        ankle = _add(knee, (0.0, 0.0, -seg["shin"]))
        toe_dir = (0.0, -0.94, -0.34)
        toe = _add(ankle, _mul(_mul(toe_dir, 1.0 / _len(toe_dir)), seg["foot"]))
        put(f"thigh.{side}", hip, knee, "hips")
        put(f"shin.{side}", knee, ankle, f"thigh.{side}")
        put(f"foot.{side}", ankle, toe, f"shin.{side}")
    return bones


def distance_table(preset, height_m) -> list:
    """Rows for a person: each joint's offset from the main joint at this height, left side, in cm."""
    bones = layout(preset, height_m)
    main = bones["hips"]["head"]
    rows = []
    for name in ("spine", "chest", "neck", "head", "shoulder.L", "upper_arm.L", "forearm.L", "hand.L",
                 "thigh.L", "shin.L", "foot.L"):
        off = _sub(bones[name]["head"], main)
        rows.append({"joint": name, "left_cm": round(off[0] * 100, 1), "back_cm": round(off[1] * 100, 1),
                     "up_cm": round(off[2] * 100, 1), "distance_cm": round(_len(off) * 100, 1)})
    return rows
