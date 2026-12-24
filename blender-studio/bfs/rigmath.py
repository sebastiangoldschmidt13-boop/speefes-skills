"""Rig maths, pure Python so it is tested without Blender (bfs/tests/test_rigs.py) and used by the generators
(bfs/blender/build_animal.py, bfs/blender/build_object.py).

Everything here is a planar problem in the Y-Z plane. The animal faces -Y, its left side is +X, +Z is up (the same as
every other character in the library). An angle `phi` is the direction of a segment in the (y, z) plane:
direction = (cos phi, sin phi). A rotation about the armature +X axis by `a` turns a direction by +a, so a segment that
points forward and down (phi near -90 deg minus something) swings forward with a NEGATIVE rotation about +X, the same
sign as charlib.make_walk (forward is negative). All joint angles are RELATIVE TO THE REST POSE, which is the pose
the legs are modelled in (bent, because the hip-to-ankle distance is shorter than the two bones laid straight).

Quadruped gait (the owner's wording: a four-beat walk, legs in diagonal pairs)
  Footfalls are 12 frames apart in the order hind left, front right, hind right, front left. Each diagonal pair
  (HL with FR, HR with FL) lands on consecutive beats and the two pairs are half a cycle apart. This is a
  DIAGONAL-SEQUENCE walk, one of the two four-beat walks (the other, the lateral sequence of a horse, puts the front
  foot on the same side after the hind foot). The reading is stated in the template and the vault note.
  Each foot is on the ground for STANCE_FRAMES of the 48 and in the air for SWING_FRAMES. In the stance the ankle
  height is exactly ANKLE_Z, so the sole of the flat foot box is on the ground; in the swing the ankle lifts by LIFT_M
  along a sine arc and the foot pitches by PITCH_DEG.
  The cycle is in place: the body does not travel, the feet slide backward under it in the stance. A travelling shot
  moves the root bone or the camera.
"""

import math

FPS = 24
FRAMES = 48                      # one full cycle, frames 1..48 in Blender, frame 49 repeats frame 1

# ---- quadruped dimensions, metres (a box animal: 0.9 m long at the body, 0.6 m at the shoulder) ----------------
BODY_LEN = 0.9
BODY_W = 0.30
BODY_H = 0.28
BODY_Z0 = 0.32                    # bottom of the body
SHOULDER_Z = BODY_Z0 + BODY_H     # 0.60 = top of the back at the shoulder
HIP_Z = 0.42                      # height of the hip and shoulder joints
HIP_X = 0.11
HIP_Y = {"F": -0.32, "H": 0.32}   # front legs are at -Y (the animal faces -Y)
L1 = 0.24                         # hip bone (upper leg)
L2 = 0.18                         # knee bone (lower leg)
FOOT_H = 0.08                     # the foot box runs from the ankle straight down to the ground
FOOT_HALF = 0.07                  # half the foot length (Y)
ANKLE_Z = FOOT_H                  # ankle height when the foot is flat on the ground
TOE_DY = -0.07                    # the foot BONE runs from the ankle to this offset (forward) and down
TOE_Z = 0.03
KNEE_DIR = {"F": -1, "H": +1}     # front knee bends forward (-Y), hind knee backward (+Y), like a horse

LEGS = ("FL", "FR", "HL", "HR")   # front/hind, left/right
LEG_BONES = ("hip", "knee", "foot")

# ---- gait ---------------------------------------------------------------------------------------------------------
STANCE_FRAMES = 30
SWING_FRAMES = FRAMES - STANCE_FRAMES      # 18
BEAT = FRAMES // 4                         # 12 frames between footfalls
PHASE_FRAMES = {"HL": 0, "FR": BEAT, "HR": 2 * BEAT, "FL": 3 * BEAT}   # footfall frame of each leg (0 based)
STRIDE_HALF = 0.15                         # the ankle travels +-0.15 m about the hip in the stance (0.30 m)
LIFT_M = 0.07
PITCH_DEG = 12.0

CONTACT_TOLERANCE_M = 0.01                 # the brief: lowest point within 0.01 m of the ground in the stance


class RigMathError(ValueError):
    pass


def smoothstep(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3.0 - 2.0 * u)


# ---- two-bone IK in the Y-Z plane -----------------------------------------------------------------------------

def ik2(hip, target, l1=L1, l2=L2, knee_dir=+1):
    """Planar two-bone IK. hip and target are (y, z). Returns (phi1, phi2, knee, reached): the direction of each
    segment in radians, the knee position, and False when the target had to be pulled inside the reachable ring.
    knee_dir -1: the knee ends up forward (-Y) of the hip-to-ankle line, +1: backward (+Y)."""
    dy, dz = target[0] - hip[0], target[1] - hip[1]
    d = math.hypot(dy, dz)
    reached = True
    lo, hi = abs(l1 - l2) + 1e-9, l1 + l2 - 1e-9
    if d > hi:
        d, reached = hi, False
    elif d < lo:
        d, reached = lo, False
    psi = math.atan2(dz, dy)
    cos_a = (l1 * l1 + d * d - l2 * l2) / (2.0 * l1 * d)
    alpha = math.acos(max(-1.0, min(1.0, cos_a)))
    # target below the hip: psi is about -90 deg. psi - alpha tilts the upper bone toward -Y (forward).
    phi1 = psi - alpha if knee_dir < 0 else psi + alpha
    knee = (hip[0] + l1 * math.cos(phi1), hip[1] + l1 * math.sin(phi1))
    ankle = (hip[0] + d * math.cos(psi), hip[1] + d * math.sin(psi))
    phi2 = math.atan2(ankle[1] - knee[1], ankle[0] - knee[0])
    return phi1, phi2, knee, reached


def leg_hip(leg):
    """(y, z) of the hip joint of a leg like 'FL'."""
    return (HIP_Y[leg[0]], HIP_Z)


def rest_leg(leg):
    """The modelled rest pose of a leg: segment angles, joint positions (y, z) of hip, knee, ankle, toe."""
    hip = leg_hip(leg)
    target = (hip[0], ANKLE_Z)
    phi1, phi2, knee, reached = ik2(hip, target, knee_dir=KNEE_DIR[leg[0]])
    if not reached:
        raise RigMathError("rest pose of " + leg + " is out of reach")
    toe = (target[0] + TOE_DY, TOE_Z)
    phi3 = math.atan2(toe[1] - target[1], toe[0] - target[0])
    return {"phi1": phi1, "phi2": phi2, "phi3": phi3, "hip": hip, "knee": knee, "ankle": target, "toe": toe}


# ---- the walk schedule -----------------------------------------------------------------------------------------

def leg_time(frame, leg):
    """Frames since this leg's footfall, 0 <= t < FRAMES. `frame` is 0 based (Blender frame - 1)."""
    return (frame - PHASE_FRAMES[leg]) % FRAMES


def is_stance(frame, leg):
    return leg_time(frame, leg) < STANCE_FRAMES


def stance_frames(leg):
    return [f for f in range(FRAMES) if is_stance(f, leg)]


def foot_target(frame, leg):
    """(dy, z, pitch_rad): where the ankle should be, as an offset in Y from the hip and an absolute height, and the
    absolute pitch of the foot about +X (positive points the toes down)."""
    t = leg_time(frame, leg)
    if t < STANCE_FRAMES:
        u = t / STANCE_FRAMES
        return (-STRIDE_HALF + 2.0 * STRIDE_HALF * u, ANKLE_Z, 0.0)
    u = (t - STANCE_FRAMES) / SWING_FRAMES
    dy = STRIDE_HALF - 2.0 * STRIDE_HALF * smoothstep(u)
    z = ANKLE_Z + LIFT_M * math.sin(math.pi * u)
    pitch = math.radians(PITCH_DEG) * math.sin(2.0 * math.pi * u)
    return (dy, z, pitch)


def leg_pose(frame, leg):
    """Joint rotations of one leg at a 0 based frame, in degrees, relative to the rest pose, as the three LOCAL
    rotations about the bone X axis: {'hip': r1, 'knee': r2, 'foot': r3}. Also the ankle position (y, z) and whether
    the IK reached."""
    rest = rest_leg(leg)
    dy, z, pitch = foot_target(frame, leg)
    hip = rest["hip"]
    phi1, phi2, knee, reached = ik2(hip, (hip[0] + dy, z), knee_dir=KNEE_DIR[leg[0]])
    th1 = phi1 - rest["phi1"]
    th2_abs = phi2 - rest["phi2"]
    th3_abs = pitch
    return {
        "hip": math.degrees(th1),
        "knee": math.degrees(th2_abs - th1),
        "foot": math.degrees(th3_abs - th2_abs),
        "abs_pitch_deg": math.degrees(th3_abs),
        "ankle": (hip[0] + dy, z),
        "reached": reached,
    }


def foot_lowest_z(ankle_z, abs_pitch_rad):
    """Lowest point of the foot box (half length FOOT_HALF, height FOOT_H, top at the ankle) when it is pitched by
    abs_pitch_rad about the ankle. The foot box is rigid on the foot bone."""
    s, c = math.sin(abs_pitch_rad), math.cos(abs_pitch_rad)
    corners = [(y, -zz) for y in (-FOOT_HALF, FOOT_HALF) for zz in (0.0, FOOT_H)]
    return ankle_z + min(y * s + z * c for y, z in corners)


def contact_report(tolerance=CONTACT_TOLERANCE_M):
    """Pure-Python version of the foot-contact rule over the whole cycle.
    {leg: {'stance': n, 'passed': n, 'worst_m': x, 'swing_min_z': z}}"""
    out = {}
    for leg in LEGS:
        stance = stance_frames(leg)
        worst = 0.0
        passed = 0
        swing_min = None
        for f in range(FRAMES):
            p = leg_pose(f, leg)
            low = foot_lowest_z(p["ankle"][1], math.radians(p["abs_pitch_deg"]))
            if f in stance:
                worst = max(worst, abs(low))
                if abs(low) <= tolerance:
                    passed += 1
            else:
                swing_min = low if swing_min is None else min(swing_min, low)
        out[leg] = {"stance": len(stance), "passed": passed, "worst_m": worst, "swing_min_z": swing_min}
    return out


def joint_ranges():
    """{'hip': (lo, hi), 'knee': (lo, hi), 'foot': (lo, hi)} in degrees over the whole cycle, every leg."""
    rng = {}
    for leg in LEGS:
        for f in range(FRAMES):
            p = leg_pose(f, leg)
            for j in LEG_BONES:
                lo, hi = rng.get((leg[0], j), (1e9, -1e9))
                rng[(leg[0], j)] = (min(lo, p[j]), max(hi, p[j]))
    return rng


# ---- decoration motion (no contact meaning) ----------------------------------------------------------------------

def decor(frame):
    """Small motions of the spine, neck, head and tail in degrees at a 0 based frame. These never touch a foot:
    spine yaw is about the vertical axis, so it cannot change a foot height to first order."""
    phi = 2.0 * math.pi * frame / FRAMES
    return {
        "hips_yaw": 2.5 * math.sin(phi),
        "spine_yaw": -1.5 * math.sin(phi),
        "chest_yaw": -2.5 * math.sin(phi),
        "neck_pitch": 3.0 * math.sin(2.0 * phi),
        "head_pitch": -2.0 * math.sin(2.0 * phi + 0.6),
        "tail1_yaw": 22.0 * math.sin(phi + 1.0),
        "tail2_pitch": 8.0 * math.sin(2.0 * phi + 0.4),
    }


# ---- the hinged door ----------------------------------------------------------------------------------------------

DOOR_W = 0.9
DOOR_H = 2.0
DOOR_T = 0.045
DOOR_HINGE_MIN_DEG = 0.0
DOOR_HINGE_MAX_DEG = 110.0
DOOR_FRAMES = 48
DOOR_KEYS = ((0, 0.0), (24, 110.0), (48, 0.0))   # closed, fully open, closed again (Bezier eased in Blender)


def door_key_angles():
    return [(f, a) for f, a in DOOR_KEYS]
