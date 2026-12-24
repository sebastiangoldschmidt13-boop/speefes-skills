"""A human body from proportions: skeleton, pose and the shapes of its parts, as plain numbers a Blender script can build.

    python -m bfs.humanbody show --height 1.8 [--pose stand|walk|work] [--build 0.5]      joints and part sizes

World axes as bfs.sunfit: x to the person's left (+x is the figure's left when it faces -y... see FACING), y forward,
z up; origin on the ground between the feet. FACING: the figure looks along +y; turn it with the object's yaw.

The segment lengths are the classic fractions of body height (Drillis and Contini, as widely tabulated in biomechanics
texts): head 0.130, neck 0.052, trunk (shoulder line to hip joint) 0.288, upper arm 0.186, forearm 0.146, hand 0.108,
thigh 0.245, shank 0.246, foot height 0.039, shoulder width 0.259, hip width 0.191. They are from memory of those tables
and are NOT checked against the source in this repository; they give believable proportions, not a person.

    skeleton(height, pose)      joint positions
    parts(height, build, pose)  primitives: capsules for limbs, a lofted torso, an ellipsoid head, hands, feet
    summary(...)                the numbers worth reading

Pure numpy (tests: bfs\\tests\\test_humanbody.py). The Blender side is projects\\FRST\\scripts\\frst_human.py.
"""

import argparse
import math
import sys

import numpy as np

FRACTION = {"head": 0.130, "neck": 0.052, "trunk": 0.288, "upper_arm": 0.186, "forearm": 0.146, "hand": 0.108,
            "thigh": 0.245, "shank": 0.246, "foot_height": 0.039, "shoulder_width": 0.259, "hip_width": 0.191}
POSES = ("stand", "walk", "work")


class BodyError(ValueError):
    pass


def _rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def skeleton(height=1.75, pose="stand") -> dict:
    """Joint positions in metres for a person of this height. Keys: ankle_L/R, knee_L/R, hip_L/R, hip, spine, chest, neck_base,
    head_base, head_top, shoulder_L/R, elbow_L/R, wrist_L/R, hand_end_L/R, toe_L/R."""
    if pose not in POSES:
        raise BodyError(f"pose is one of {POSES}")
    H = float(height)
    f = {k: v * H for k, v in FRACTION.items()}
    ankle_z = f["foot_height"]
    leg = f["thigh"] + f["shank"]
    # legs: standing straight, a walking stride, or a working stance with one foot ahead and soft knees. The hips drop just enough
    # that both feet reach the ground (two-bone solution), so a stride lowers the body a little
    stride = {"stand": 0.0, "walk": 0.32, "work": 0.12}[pose]
    reach = leg * (1.0 if pose == "stand" else 0.985)
    ankles = {}
    for side, sx in (("L", 1.0), ("R", -1.0)):
        phase = sx if pose != "stand" else 0.0
        ankles[side] = np.array([sx * f["hip_width"] / 2 * 0.95, stride * phase * f["thigh"] * 1.4, ankle_z])
    max_off = max(math.hypot(a[0] - sx * f["hip_width"] / 2, a[1]) for (side, sx), a in zip((("L", 1.0), ("R", -1.0)), (ankles["L"], ankles["R"])))
    hip_z = ankle_z + math.sqrt(max(reach ** 2 - max_off ** 2, 1e-9))
    sh_z = hip_z + f["trunk"]
    j = {}
    for side, sx in (("L", 1.0), ("R", -1.0)):
        hip = np.array([sx * f["hip_width"] / 2, 0.0, hip_z])
        ankle = ankles[side]
        d = ankle - hip
        dist = float(np.linalg.norm(d))
        dh = d / dist
        a = (f["thigh"] ** 2 - f["shank"] ** 2 + dist ** 2) / (2 * dist)
        h = math.sqrt(max(f["thigh"] ** 2 - a ** 2, 0.0))
        fwd = np.array([0.0, 1.0, 0.0])
        n = fwd - dh * float(fwd @ dh)
        n = n / (np.linalg.norm(n) or 1.0)
        knee = hip + dh * a + n * h
        j[f"hip_{side}"], j[f"knee_{side}"], j[f"ankle_{side}"] = hip, knee, ankle
        j[f"toe_{side}"] = ankle + np.array([0.0, 0.14 * H / 1.75, -f["foot_height"] * 0.9])
    j["hip"] = np.array([0.0, 0.0, hip_z])
    lean = {"stand": 0.0, "walk": 0.04, "work": 0.22}[pose]                  # the trunk leans forward when working
    up = _rot_x(-lean) @ np.array([0.0, 0.0, 1.0])
    j["spine"] = j["hip"] + up * f["trunk"] * 0.5
    j["chest"] = j["hip"] + up * f["trunk"] * 0.78
    j["neck_base"] = j["hip"] + up * f["trunk"]
    head_up = _rot_x(-lean * 0.4) @ np.array([0.0, 0.0, 1.0])
    j["head_base"] = j["neck_base"] + head_up * f["neck"]
    j["head_top"] = j["head_base"] + head_up * f["head"]
    for side, sx in (("L", 1.0), ("R", -1.0)):
        sh = j["neck_base"] + np.array([sx * f["shoulder_width"] / 2, 0.0, -0.02 * H])
        swing = {"stand": 0.05, "walk": -0.5 * sx, "work": 0.9}[pose]          # walking: the left arm back when the left leg leads
        upper = _rot_x(swing * 0.5) @ np.array([sx * 0.07, 0.0, -1.0])          # positive swings the arm forward (+y)
        upper = upper / np.linalg.norm(upper)
        elbow = sh + upper * f["upper_arm"]
        bend = {"stand": 0.12, "walk": 0.3, "work": 0.9}[pose]
        lower = _rot_x(swing * 0.5 + bend) @ np.array([sx * 0.05, 0.0, -1.0])
        lower = lower / np.linalg.norm(lower)
        wrist = elbow + lower * f["forearm"]
        j[f"shoulder_{side}"], j[f"elbow_{side}"], j[f"wrist_{side}"] = sh, elbow, wrist
        j[f"hand_end_{side}"] = wrist + lower * f["hand"]
    return {k: np.asarray(v, dtype=float) for k, v in j.items()}


def parts(height=1.75, build=0.5, pose="stand") -> dict:
    """The shapes of the body. build runs from 0 (slight) to 1 (heavy). Returns
    {"capsules": [(name, a, b, r_a, r_b)], "torso_rings": [(z, centre_y, half_width, half_depth)], "ellipsoids": [(name, centre, radii)],
     "skeleton": joints}. Radii are in metres."""
    if not 0.0 <= build <= 1.0:
        raise BodyError("build is between 0 and 1")
    H = float(height)
    j = skeleton(H, pose)
    k = 0.85 + 0.3 * build
    caps = []
    for side in ("L", "R"):
        caps.append((f"thigh_{side}", j[f"hip_{side}"], j[f"knee_{side}"], 0.075 * H / 1.75 * k, 0.055 * H / 1.75 * k))
        caps.append((f"shank_{side}", j[f"knee_{side}"], j[f"ankle_{side}"], 0.052 * H / 1.75 * k, 0.036 * H / 1.75 * k))
        caps.append((f"upper_arm_{side}", j[f"shoulder_{side}"], j[f"elbow_{side}"], 0.045 * H / 1.75 * k, 0.036 * H / 1.75 * k))
        caps.append((f"forearm_{side}", j[f"elbow_{side}"], j[f"wrist_{side}"], 0.036 * H / 1.75 * k, 0.028 * H / 1.75 * k))
        caps.append((f"hand_{side}", j[f"wrist_{side}"], j[f"hand_end_{side}"], 0.032 * H / 1.75, 0.026 * H / 1.75))
    caps.append(("neck", j["neck_base"], j["head_base"], 0.055 * H / 1.75 * k, 0.05 * H / 1.75 * k))
    # torso: rings from the hip joint up to the shoulder line (half widths from shoulder and hip widths)
    sw, hw = FRACTION["shoulder_width"] * H, FRACTION["hip_width"] * H
    rings = []
    hip_z, top_z = j["hip"][2], j["neck_base"][2]
    for t, w, d in ((0.0, hw * 0.52, 0.10), (0.25, hw * 0.50 + 0.01 * k, 0.105), (0.5, sw * 0.40 + 0.02 * k, 0.11 + 0.02 * build), (0.78, sw * 0.50, 0.115),
                    (0.95, sw * 0.46, 0.095), (1.0, sw * 0.28, 0.07)):
        p = j["hip"] + (j["neck_base"] - j["hip"]) * t
        rings.append((float(p[2]), float(p[1]), float(w), float(d * H / 1.75)))
    head_centre = (j["head_base"] + j["head_top"]) / 2
    ells = [("head", head_centre, (0.076 * H / 1.75, 0.095 * H / 1.75, 0.115 * H / 1.75))]
    for side in ("L", "R"):
        ells.append((f"foot_{side}", (j[f"ankle_{side}"] + j[f"toe_{side}"]) / 2 + np.array([0, 0.03 * H / 1.75, 0]), (0.05 * H / 1.75, 0.13 * H / 1.75, 0.045 * H / 1.75)))
    return {"capsules": caps, "torso_rings": rings, "ellipsoids": ells, "skeleton": j, "height": H}


def total_height(body) -> float:
    """The highest point of the shapes (the top of the head)."""
    top = 0.0
    for name, c, r in body["ellipsoids"]:
        top = max(top, float(c[2] + r[2]))
    return top


def summary(height=1.75, build=0.5, pose="stand") -> str:
    b = parts(height, build, pose)
    j = b["skeleton"]
    lines = [f"height {height} m, pose {pose}, build {build}: head top at {total_height(b):.3f} m, feet at {min(j['ankle_L'][2], j['ankle_R'][2]):.3f} m"]
    for k in ("hip", "chest", "neck_base", "shoulder_L", "elbow_L", "wrist_L", "knee_L", "ankle_L"):
        lines.append(f"  {k:<11} {tuple(round(float(v), 3) for v in j[k])}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.humanbody")
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("show")
    s.add_argument("--height", type=float, default=1.75)
    s.add_argument("--pose", default="stand")
    s.add_argument("--build", type=float, default=0.5)
    args = ap.parse_args(argv)
    try:
        print(summary(args.height, args.build, args.pose))
        return 0
    except BodyError as error:
        print(f"humanbody: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
