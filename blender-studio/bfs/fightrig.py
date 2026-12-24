"""Rig maths for fight remakes on Roblox R15 and R6 block rigs: one rig-agnostic pose, two rigs.

Pure numpy (runs inside Blender and outside). Units are studs. Axes are Blender's: Z up, the character faces +Y,
+X is the character's right. `to_roblox()` converts a vector (Roblox: Y up, faces -Z).

Every joint's rest frame is world-aligned (identity rotation), the same convention as Roblox R15 Motor6D C0/C1, so a
joint's local rotation is directly a Roblox Motor6D.Transform rotation (after the axis change).

Pose = dict of semantic angles in degrees (see SEMANTIC). A missing key is 0. Named poses live in POSES.
R6 is solved from the R15 pose by limb direction (`solve_r6`), so one performance drives both rigs.
"""

import math

import numpy as np

R15_HRP_Z = 2.35   # HumanoidRootPart centre above the floor (HipHeight 1.35 + half of 2.0)
R6_HRP_Z = 3.0

# --- rig definitions (Roblox measurements from the installed Studio, converted to Blender axes) ---------------
# part: (parent part, joint name, pivot in rest world coords (HRP at origin), part centre, part size (x, y, z))
R15 = {
    "LowerTorso": ("HumanoidRootPart", "Root", (0.0, 0.0, -0.35), (0.0, 0.0, -0.15), (2.0, 1.0, 0.4)),
    "UpperTorso": ("LowerTorso", "Waist", (0.0, 0.0, 0.05), (0.0, 0.0, 0.85), (2.0, 1.0, 1.6)),
    "Head": ("UpperTorso", "Neck", (0.0, 0.0, 1.65), (0.0, 0.0, 2.15), (1.2, 1.2, 1.2)),
    "LeftUpperArm": ("UpperTorso", "LeftShoulder", (-1.0, 0.0, 1.413), (-1.5, 0.0, 1.019), (1.0, 1.0, 1.169)),
    "LeftLowerArm": ("LeftUpperArm", "LeftElbow", (-1.5, 0.0, 0.685), (-1.5, 0.0, 0.426), (1.0, 1.0, 1.052)),
    "LeftHand": ("LeftLowerArm", "LeftWrist", (-1.5, 0.0, -0.075), (-1.5, 0.0, -0.2), (1.0, 1.0, 0.3)),
    "RightUpperArm": ("UpperTorso", "RightShoulder", (1.0, 0.0, 1.413), (1.5, 0.0, 1.019), (1.0, 1.0, 1.169)),
    "RightLowerArm": ("RightUpperArm", "RightElbow", (1.5, 0.0, 0.685), (1.5, 0.0, 0.426), (1.0, 1.0, 1.052)),
    "RightHand": ("RightLowerArm", "RightWrist", (1.5, 0.0, -0.075), (1.5, 0.0, -0.2), (1.0, 1.0, 0.3)),
    "LeftUpperLeg": ("LowerTorso", "LeftHip", (-0.5, 0.0, -0.35), (-0.5, 0.0, -0.771), (1.0, 1.0, 1.217)),
    "LeftLowerLeg": ("LeftUpperLeg", "LeftKnee", (-0.5, 0.0, -1.172), (-0.5, 0.0, -1.551), (1.0, 1.0, 1.193)),
    "LeftFoot": ("LeftLowerLeg", "LeftAnkle", (-0.5, 0.0, -2.098), (-0.5, 0.0, -2.2), (1.0, 1.0, 0.3)),
    "RightUpperLeg": ("LowerTorso", "RightHip", (0.5, 0.0, -0.35), (0.5, 0.0, -0.771), (1.0, 1.0, 1.217)),
    "RightLowerLeg": ("RightUpperLeg", "RightKnee", (0.5, 0.0, -1.172), (0.5, 0.0, -1.551), (1.0, 1.0, 1.193)),
    "RightFoot": ("RightLowerLeg", "RightAnkle", (0.5, 0.0, -2.098), (0.5, 0.0, -2.2), (1.0, 1.0, 0.3)),
}
R15_ORDER = ["LowerTorso", "UpperTorso", "Head", "LeftUpperArm", "LeftLowerArm", "LeftHand", "RightUpperArm",
             "RightLowerArm", "RightHand", "LeftUpperLeg", "LeftLowerLeg", "LeftFoot", "RightUpperLeg",
             "RightLowerLeg", "RightFoot"]

# R6, identity-rotation joints (our own Motor6Ds in the export; pivots as the classic C0/C1 put them)
R6 = {
    "Torso": ("HumanoidRootPart", "RootJoint", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (2.0, 1.0, 2.0)),
    "Head": ("Torso", "Neck", (0.0, 0.0, 1.0), (0.0, 0.0, 1.5), (1.2, 1.2, 1.2)),
    "Left Arm": ("Torso", "Left Shoulder", (-1.0, 0.0, 0.5), (-1.5, 0.0, 0.0), (1.0, 1.0, 2.0)),
    "Right Arm": ("Torso", "Right Shoulder", (1.0, 0.0, 0.5), (1.5, 0.0, 0.0), (1.0, 1.0, 2.0)),
    "Left Leg": ("Torso", "Left Hip", (-0.5, 0.0, -1.0), (-0.5, 0.0, -2.0), (1.0, 1.0, 2.0)),
    "Right Leg": ("Torso", "Right Hip", (0.5, 0.0, -1.0), (0.5, 0.0, -2.0), (1.0, 1.0, 2.0)),
}
R6_ORDER = ["Torso", "Head", "Left Arm", "Right Arm", "Left Leg", "Right Leg"]

RIGS = {"r15": (R15, R15_ORDER, R15_HRP_Z), "r6": (R6, R6_ORDER, R6_HRP_Z)}


# --- rotation helpers --------------------------------------------------------------------------------------------
def rx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], float)


def ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float)


def rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], float)


D = math.radians


def mat_to_quat(m):
    """(w, x, y, z)."""
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = [0.25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = [(m[2, 1] - m[1, 2]) / s, 0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s]
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = [(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s]
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = [(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s]
    q = np.array(q)
    q /= np.linalg.norm(q)
    if q[0] < 0:
        q = -q
    return q


def quat_to_mat(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


P_R2B = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)   # Roblox vector -> Blender vector
P_B2R = P_R2B.T


def to_roblox(v):
    return P_B2R @ np.asarray(v, float)


def rot_to_roblox(m):
    return P_B2R @ m @ P_R2B


def align(a, b):
    """Smallest rotation taking unit vector a to unit vector b."""
    a = a / (np.linalg.norm(a) + 1e-12)
    b = b / (np.linalg.norm(b) + 1e-12)
    v = np.cross(a, b)
    c = float(a @ b)
    if c < -0.999999:
        axis = np.cross(a, [1, 0, 0])
        if np.linalg.norm(axis) < 1e-6:
            axis = np.cross(a, [0, 1, 0])
        axis /= np.linalg.norm(axis)
        return 2 * np.outer(axis, axis) - np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


# --- semantic pose -> R15 local joint rotations --------------------------------------------------------------------
SEMANTIC = {
    "hips": "[bend fwd, lean right, turn left] at Root",
    "chest": "[bend fwd, lean right, turn left] at Waist",
    "head": "[nod down, tilt right, turn left] at Neck",
    "ra/la": "[raise fwd, raise out, swing fwd, elbow bend, twist] at the shoulder and elbow",
    "rh/lh": "[bend fwd, bend out] at the wrist",
    "rl/ll": "[raise fwd, raise out, turn out, knee bend] at the hip and knee",
    "rf/lf": "[toe down] at the ankle",
}


def _trunk(v):
    b, s, t = (list(v) + [0, 0, 0])[:3]
    return rz(D(t)) @ ry(D(s)) @ rx(D(-b))


def _arm(v, side):
    f, o, sw, el, tw = (list(v) + [0, 0, 0, 0, 0])[:5]
    so = -1 if side == "R" else 1
    ss = 1 if side == "R" else -1
    upper = rz(D(sw * ss)) @ ry(D(o * so)) @ rx(D(f)) @ rz(D(tw * ss))
    lower = rx(D(el))
    return upper, lower


def _leg(v, side):
    f, o, tw, kn = (list(v) + [0, 0, 0, 0])[:4]
    so = -1 if side == "R" else 1
    ss = 1 if side == "R" else -1
    upper = ry(D(o * so)) @ rx(D(f)) @ rz(D(-tw * ss))
    lower = rx(D(-kn))
    return upper, lower


def local_rotations(pose):
    """Semantic pose -> {R15 part: 3x3 local rotation}."""
    g = lambda k, n: (list(pose.get(k, [])) + [0] * n)[:n]
    L = {p: np.eye(3) for p in R15_ORDER}
    L["LowerTorso"] = _trunk(g("hips", 3))
    L["UpperTorso"] = _trunk(g("chest", 3))
    h = g("head", 3)
    L["Head"] = rz(D(h[2])) @ ry(D(h[1])) @ rx(D(-h[0]))
    for side, pre in (("R", "Right"), ("L", "Left")):
        k = side.lower()
        u, lo = _arm(g(k + "a", 5), side)
        L[pre + "UpperArm"], L[pre + "LowerArm"] = u, lo
        hb = g(k + "h", 2)
        L[pre + "Hand"] = ry(D(hb[1] * (-1 if side == "R" else 1))) @ rx(D(hb[0]))
        u, lo = _leg(g(k + "l", 4), side)
        L[pre + "UpperLeg"], L[pre + "LowerLeg"] = u, lo
        L[pre + "Foot"] = rx(D(-g(k + "f", 1)[0]))
    return L


def fk(rig, local, root_pos, root_rot):
    """World transforms. Returns {part: (R world 3x3, pivot world pos, centre world pos)} plus 'HumanoidRootPart'."""
    parts, order, _ = RIGS[rig]
    out = {"HumanoidRootPart": (root_rot, np.asarray(root_pos, float), np.asarray(root_pos, float))}
    for p in order:
        parent, _, pivot, centre, _ = parts[p]
        Rp, pp, _ = out[parent]
        ppiv = np.zeros(3) if parent == "HumanoidRootPart" else np.array(parts[parent][2])
        wpiv = pp + Rp @ (np.array(pivot) - ppiv)
        Rw = Rp @ local[p]
        wc = wpiv + Rw @ (np.array(centre) - np.array(pivot))
        out[p] = (Rw, wpiv, wc)
    return out


def corners(rig, world):
    parts, order, _ = RIGS[rig]
    pts = []
    for p in order:
        R, _, c = world[p]
        sx, sy, sz = parts[p][4]
        for dx in (-0.5, 0.5):
            for dy in (-0.5, 0.5):
                for dz in (-0.5, 0.5):
                    pts.append(c + R @ np.array([dx * sx, dy * sy, dz * sz]))
    return np.array(pts)


def solve_r6(local15, root_rot):
    """R15 local rotations -> R6 local rotations, by limb direction (shoulder->wrist, hip->ankle) and trunk."""
    w15 = fk("r15", local15, np.zeros(3), root_rot)
    torso_w = w15["UpperTorso"][0]                       # R6 torso follows the chest
    L = {"Torso": root_rot.T @ torso_w}
    L["Head"] = torso_w.T @ w15["Head"][0]
    for pre, r6n, a, b in (("Left", "Left Arm", "LeftShoulder", "LeftWrist"), ("Right", "Right Arm", "RightShoulder", "RightWrist"),
                           ("Left", "Left Leg", "LeftHip", "LeftAnkle"), ("Right", "Right Leg", "RightHip", "RightAnkle")):
        up, lo, en = (pre + "UpperArm", pre + "LowerArm", pre + "Hand") if "Arm" in r6n else (pre + "UpperLeg", pre + "LowerLeg", pre + "Foot")
        d = w15[en][1] - w15[up][1]                     # limb vector in world
        d_local = torso_w.T @ d
        Ralign = align(np.array([0, 0, -1.0]), d_local)
        # keep the twist of the upper segment: project its forward axis
        up_local = torso_w.T @ w15[up][0]
        fwd_t = up_local @ np.array([0, 1.0, 0])
        fwd_a = Ralign @ np.array([0, 1.0, 0])
        axis = d_local / (np.linalg.norm(d_local) + 1e-9)
        ft = fwd_t - axis * (fwd_t @ axis)
        fa = fwd_a - axis * (fwd_a @ axis)
        if np.linalg.norm(ft) > 1e-6 and np.linalg.norm(fa) > 1e-6:
            ft /= np.linalg.norm(ft)
            fa /= np.linalg.norm(fa)
            ang = math.atan2(float(np.cross(fa, ft) @ axis), float(fa @ ft))
            c, s = math.cos(ang), math.sin(ang)
            k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
            Rtw = np.eye(3) + s * k + (1 - c) * (k @ k)
            Ralign = Rtw @ Ralign
        L[r6n] = Ralign
    return L


# --- named poses (semantic) ---------------------------------------------------------------------------------------
POSES = {
    "stand": {"ra": [0, 8, 0, 8], "la": [0, 8, 0, 8]},
    "relaxed": {"ra": [5, 10, 0, 15], "la": [5, 10, 0, 15], "head": [5]},
    "guard": {"hips": [10, 0, 25], "chest": [5, 0, 10], "head": [-5, 0, -30], "ra": [55, 20, 30, 110], "la": [70, 25, 35, 100],
              "rl": [20, 12, 15, 35], "ll": [-15, 10, 10, 20]},
    "guard_low": {"hips": [20, 0, 30], "chest": [10, 0, 10], "head": [-15, 0, -35], "ra": [40, 25, 20, 90], "la": [60, 30, 35, 80],
                  "rl": [40, 20, 20, 70], "ll": [-20, 15, 10, 45]},
    "crouch_land": {"hips": [35, 0, 10], "chest": [20], "head": [-30], "ra": [-20, 30, 0, 30], "la": [40, 25, 30, 20],
                    "rl": [100, 20, 15, 130], "ll": [-10, 10, 10, 120], "lf": [30]},
    "kneel_hand_down": {"hips": [30, 0, 15], "chest": [15], "head": [-25, 0, -10], "ra": [30, 25, 0, 10], "la": [40, 10, 20, 70],
                        "rl": [95, 15, 10, 110], "ll": [0, 15, 10, 125], "lf": [40]},
    "throw_windup": {"hips": [5, 0, -40], "chest": [-10, 0, -30], "head": [0, 0, 45], "ra": [-30, 70, -60, 80, 30], "la": [60, 30, 40, 40],
                     "rl": [-20, 10, 10, 20], "ll": [30, 10, 20, 40]},
    "throw_release": {"hips": [15, 0, 35], "chest": [25, 0, 30], "head": [-10, 0, -20], "ra": [100, 20, 30, 10], "la": [-20, 35, -20, 50],
                      "rl": [-35, 10, 10, 15], "ll": [45, 10, 15, 60]},
    "arm_raise_hand": {"chest": [-5, -5], "head": [-15, 0, 10], "ra": [170, 5, 0, 20], "la": [20, 15, 30, 80]},
    "palm_strike_r": {"hips": [10, 0, 40], "chest": [10, 0, 30], "head": [-5, 0, -40], "ra": [90, 0, 0, 5], "la": [40, 30, -30, 100],
                      "rl": [-20, 10, 10, 15], "ll": [35, 10, 20, 50]},
    "punch_r": {"hips": [10, 0, 45], "chest": [10, 0, 30], "head": [-5, 0, -45], "ra": [88, 0, 0, 0], "la": [60, 30, 40, 120],
                "rl": [-25, 10, 10, 15], "ll": [40, 10, 20, 50]},
    "punch_l": {"hips": [10, 0, -45], "chest": [10, 0, -30], "head": [-5, 0, 45], "la": [88, 0, 0, 0], "ra": [60, 30, 40, 120],
                "ll": [-25, 10, 10, 15], "rl": [40, 10, 20, 50]},
    "uppercut_r": {"hips": [-5, 0, 40], "chest": [-15, 0, 30], "head": [-25, 0, -30], "ra": [150, 10, 0, 60], "la": [50, 30, 40, 110],
                   "rl": [-10, 10, 10, 10], "ll": [30, 10, 20, 40]},
    "kick_high_r": {"hips": [-20, -10, 40], "chest": [-15, -10, 20], "head": [10, 0, -40], "ra": [-30, 60, -30, 40], "la": [40, 50, 30, 60],
                    "rl": [120, 15, 30, 5], "ll": [-5, 10, 20, 15], "rf": [20]},
    "kick_side_l": {"hips": [-10, 25, -60], "chest": [-10, 20, -20], "head": [5, -20, 60], "ra": [40, 50, 30, 90], "la": [-20, 50, -30, 40],
                    "ll": [85, 60, 40, 5], "rl": [-5, 15, 10, 25]},
    "front_kick_r": {"hips": [-15, 0, 20], "chest": [-5], "head": [5, 0, -15], "ra": [30, 45, 0, 80], "la": [40, 40, 20, 90],
                     "rl": [95, 5, 10, 10], "ll": [-10, 5, 10, 20]},
    "flying_kick": {"hips": [-30, 0, 15], "chest": [-10], "head": [15], "ra": [30, 60, -20, 50], "la": [60, 50, 20, 80],
                    "rl": [90, 0, 0, 0], "ll": [20, 10, 0, 120], "rf": [30]},
    "hit_react": {"hips": [-15, 0, -10], "chest": [-30, 10, -20], "head": [-35, 15, 10], "ra": [40, 60, -40, 40], "la": [30, 70, -30, 30],
                  "rl": [20, 10, 10, 30], "ll": [-20, 10, 10, 20]},
    "hit_gut": {"hips": [30], "chest": [35, 0, 10], "head": [20, 0, 10], "ra": [40, 20, 20, 70], "la": [50, 15, 30, 80],
                "rl": [30, 10, 10, 50], "ll": [10, 10, 10, 40]},
    "knockback_air": {"hips": [-30], "chest": [-30], "head": [-40], "ra": [80, 70, -40, 30], "la": [90, 60, -40, 40],
                      "rl": [60, 15, 10, 60], "ll": [30, 20, 10, 90]},
    "tumble": {"hips": [60], "chest": [40], "head": [40], "ra": [120, 40, 0, 60], "la": [130, 40, 0, 70],
               "rl": [110, 15, 10, 120], "ll": [90, 20, 10, 100]},
    "lying_back": {"hips": [0], "chest": [-10], "head": [-20, 0, 30], "ra": [20, 60, 0, 30], "la": [10, 50, 0, 40],
                   "rl": [15, 15, 10, 30], "ll": [5, 10, 10, 10]},
    "lying_side": {"hips": [40, 20], "chest": [20], "head": [10], "ra": [60, 30, 0, 70], "la": [30, 20, 0, 40],
                   "rl": [70, 10, 10, 90], "ll": [40, 10, 10, 60]},
    "get_up": {"hips": [50, 0, 10], "chest": [30], "head": [-30], "ra": [60, 20, 0, 20], "la": [50, 30, 0, 30],
               "rl": [90, 15, 10, 120], "ll": [30, 15, 10, 100]},
    "hands_knees": {"hips": [70], "chest": [20], "head": [-40], "ra": [70, 15, 0, 10], "la": [70, 15, 0, 10],
                    "rl": [90, 10, 0, 90], "ll": [90, 10, 0, 90]},
    "run": {"hips": [15, 0, 10], "chest": [15, 0, 10], "head": [-15], "ra": [-40, 15, 0, 80], "la": [60, 15, 0, 90],
            "rl": [60, 5, 0, 80], "ll": [-35, 5, 0, 50]},
    "run_b": {"hips": [15, 0, -10], "chest": [15, 0, -10], "head": [-15], "la": [-40, 15, 0, 80], "ra": [60, 15, 0, 90],
              "ll": [60, 5, 0, 80], "rl": [-35, 5, 0, 50]},
    "dash": {"hips": [35, 0, 10], "chest": [25], "head": [-35], "ra": [-60, 20, 0, 40], "la": [-50, 25, 0, 40],
             "rl": [70, 5, 0, 90], "ll": [-40, 5, 0, 60]},
    "jump_tuck": {"hips": [20], "chest": [10], "head": [-10], "ra": [60, 40, 0, 90], "la": [60, 40, 0, 90],
                  "rl": [110, 10, 0, 130], "ll": [100, 10, 0, 130]},
    "backflip": {"hips": [-40], "chest": [-30], "head": [-50], "ra": [170, 20, 0, 20], "la": [170, 20, 0, 20],
                 "rl": [90, 10, 0, 110], "ll": [100, 10, 0, 120]},
    "block_cross": {"hips": [10], "chest": [10], "head": [10], "ra": [90, 0, -40, 120], "la": [90, 0, -40, 115],
                    "rl": [20, 15, 10, 40], "ll": [-10, 15, 10, 30]},
    "reach_r": {"hips": [10, 0, 30], "chest": [20, 0, 20], "head": [-20, 0, -30], "ra": [95, 5, 10, 15], "la": [20, 40, 0, 60],
                "rl": [20, 15, 10, 40], "ll": [-10, 15, 10, 30]},
    "grab_both": {"hips": [15], "chest": [20], "head": [-15], "ra": [85, 10, 10, 30], "la": [85, 10, 10, 30],
                  "rl": [20, 15, 10, 40], "ll": [-10, 15, 10, 30]},
    "taunt_open": {"chest": [-10], "head": [-15, 10], "ra": [30, 50, 0, 60], "la": [30, 50, 0, 60]},
    "power_hand": {"hips": [5, 0, 20], "chest": [0, 0, 15], "head": [5, 0, -20], "ra": [75, 10, 25, 70], "la": [30, 30, 20, 90],
                   "rl": [10, 12, 10, 20], "ll": [-10, 10, 10, 15]},
    "cast_forward": {"hips": [10, 0, 30], "chest": [15, 0, 20], "head": [-10, 0, -30], "ra": [92, 0, 5, 0], "la": [92, 5, -5, 0],
                     "rl": [-15, 10, 10, 15], "ll": [35, 10, 20, 50]},
    "kneel_cast": {"hips": [20], "chest": [10], "head": [-10], "ra": [70, 30, 20, 60], "la": [70, 30, 20, 60],
                   "rl": [90, 25, 15, 120], "ll": [0, 25, 15, 125], "lf": [30]},
    "slash_r": {"hips": [10, 0, 50], "chest": [10, 0, 40], "head": [-5, 0, -50], "ra": [80, 40, 60, 20], "la": [30, 40, -20, 80],
                "rl": [-25, 15, 10, 25], "ll": [40, 15, 20, 55]},
    "brace_impact": {"hips": [20], "chest": [25, 0, 0], "head": [-20], "ra": [100, 20, -20, 60], "la": [100, 20, -20, 60],
                     "rl": [40, 20, 10, 70], "ll": [-20, 20, 10, 40]},
    "fall_forward": {"hips": [30], "chest": [30], "head": [-50], "ra": [100, 30, 0, 30], "la": [100, 30, 0, 30],
                     "rl": [10, 10, 0, 20], "ll": [-10, 10, 0, 10]},
    "dead": {"hips": [0], "chest": [0], "head": [0, 20, 40], "ra": [10, 70, 0, 10], "la": [5, 30, 0, 20],
             "rl": [5, 15, 15, 10], "ll": [0, 10, 10, 5]},
}


def mirror(pose):
    """Left-right mirror of a semantic pose."""
    m = {}
    for k, v in pose.items():
        if k in ("hips", "chest", "head"):
            v = list(v) + [0, 0, 0]
            m[k] = [v[0], -v[1], -v[2]]
        elif k[0] in "rl" and len(k) == 2:
            m[("l" if k[0] == "r" else "r") + k[1]] = list(v)
        else:
            m[k] = v
    return m


def resolve(pose):
    """Name, 'name~' (mirrored), dict, or [name, overrides]."""
    if isinstance(pose, str):
        if pose.endswith("~"):
            return mirror(POSES[pose[:-1]])
        return dict(POSES[pose])
    if isinstance(pose, (list, tuple)):
        base = resolve(pose[0])
        base.update(pose[1])
        return base
    return dict(pose)


def blend(p0, p1, u):
    keys = set(p0) | set(p1)
    out = {}
    for k in keys:
        a, b = list(p0.get(k, [])), list(p1.get(k, []))
        n = max(len(a), len(b))
        a, b = a + [0] * (n - len(a)), b + [0] * (n - len(b))
        out[k] = [x + (y - x) * u for x, y in zip(a, b)]
    return out
