"""Face rig maths for the blocky base (CHR-001 v005 and later), pure Python so it is unit tested without Blender.

The face rig has four extra bones on the head, all rigid, all optional (built with `--face-rig`):

  eye_L, eye_R   one dark eye block each. The bone pivots EYE_PIVOT_DEPTH_M behind the face and points forward to the
                 face plane, so a small yaw or pitch slides the block along the face by about depth * sin(angle).
  lid_L, lid_R   one skin-coloured lid block each. It is built THIN (LID_THIN_H_M) just above the eye, so the eye is open
                 at rest for every consumer. The bone head is the top edge of the lid; scaling the bone along its length
                 grows the lid downward over the eye. The scale that fully covers the eye is stored on the armature as
                 `bfs_lid_closed_scale` (see lid_closed_scale).

Curve schemas (written by voicelab/gaze.py, read here and by bfs/blender/apply_face.py):

  gaze   {"schema":"bs.gaze.v1","fps":24,"frames":N,"yaw_deg":[per frame],"pitch_deg":[per frame],...}
  blink  {"schema":"bs.blink.v1","fps":24,"frames":N,"lid_scale":[0..1 per frame],...}
  face   {"schema":"bs.face.v1","fps":24,"frames":N,"gaze":<bs.gaze.v1>,"blink":<bs.blink.v1>,
          "mouth":<bfs.anim-curve.v1 or null>}

Sign conventions are those of bfs.curves: the character faces -Y, its left is +X;
  yaw   positive = the eyes look to the character's left (+X)
  pitch positive = the eyes look up
  lid_scale 0 = open (the lid at rest, thin), 1 = closed (the lid at full height over the eye)

Minimal movement is a SETTING: gaze_scale and mouth_scale shrink the motion, the caps (GAZE_YAW_MAX_DEG,
GAZE_PITCH_MAX_DEG) clamp it. Nothing here judges whether the movement looks right: that is the owner's eye.
"""

import math

from . import curves

GAZE_SCHEMA = "bs.gaze.v1"
BLINK_SCHEMA = "bs.blink.v1"
FACE_SCHEMA = "bs.face.v1"

EYE_BONES = ("eye_L", "eye_R")
LID_BONES = ("lid_L", "lid_R")
FACE_BONES = EYE_BONES + LID_BONES
FACE_PARENT = {b: "head" for b in FACE_BONES}

# Caps on what reaches the rig (degrees). The gaze generator uses the same numbers as its defaults.
GAZE_YAW_MAX_DEG = 4.0
GAZE_PITCH_MAX_DEG = 2.0

# ---- geometry shared with bfs/blender/build_character.py (metres; HOUSE CHOICES, to be judged by eye) -------------
EYE_PIVOT_DEPTH_M = 0.15      # eyeball pivot behind the face plane. 4 degrees of yaw slides the block 0.15 * sin 4 = 10.5 mm
EYE_PROUD_M = 0.005           # the eye block's front stands this far in front of the face plane
EYE_BACK_M = 0.003            # and its back sits this far inside the head (hidden)
LID_PROUD_M = 0.0075          # the lid's front: in front of the eye even when the eye is tilted at the gaze limits
LID_BACK_M = 0.003
LID_THIN_H_M = 0.005          # lid height at rest (scale 1.0)
LID_REST_GAP_M = 0.006        # at rest the lid's bottom edge is this far above the eye's top edge (pitch up 2 deg is 5.2 mm)
LID_OVER_BOTTOM_M = 0.008     # a closed lid reaches this far below the eye's bottom edge (pitch down 2 deg is 5.2 mm)
LID_SIDE_M = 0.016            # the lid is this much wider than the eye on each side (yaw 4 deg is 10.5 mm)
EYE_Z_UNITS = 28.4            # blocky: eye bottom, in 0.05625 m units from the soles. v003 had 29.4, which put the top
                              # of each eye over the hair box (hair starts at 30.0); 28.4 keeps the whole eye on the skin

# Minimum guarantee used when a rig has no stored scale: never let a missing custom property close the lid to nothing
DEFAULT_LID_CLOSED_SCALE = 19.0

# Timing defaults for the blink (seconds): about 0.1 s to close, about 0.15 s to open
BLINK_CLOSE_S = 0.10
BLINK_OPEN_S = 0.15


class FaceError(ValueError):
    pass


def lid_closed_scale(eye_h_m: float) -> float:
    """Pose-bone scale (along the bone) that makes the thin rest lid cover the whole eye of height `eye_h_m`.

    Rest lid: top edge at eye_top + GAP + THIN, height THIN. Closed lid: same top edge, bottom edge at
    eye_bottom - OVER. So closed height = GAP + THIN + eye_h + OVER and scale = that / THIN."""
    if eye_h_m <= 0:
        raise FaceError("eye height must be positive")
    return (LID_REST_GAP_M + LID_THIN_H_M + eye_h_m + LID_OVER_BOTTOM_M) / LID_THIN_H_M


# ---- value maps -------------------------------------------------------------------------------------------------

def lid_bone_scale(lid_scale, closed_scale=DEFAULT_LID_CLOSED_SCALE) -> float:
    """Bone scale along the lid bone for a lid_scale value (0 open .. 1 closed). Linear, clamped, so a closing
    ramp in lid_scale is a straight line in the lid's edge position. NaN and non-numbers are refused."""
    if isinstance(lid_scale, bool) or not isinstance(lid_scale, (int, float)) or lid_scale != lid_scale:
        raise FaceError(f"lid_scale must be a number, got {lid_scale!r}")
    if closed_scale < 1.0:
        raise FaceError("closed_scale must be at least 1.0")
    return 1.0 + curves.clamp(float(lid_scale), 0.0, 1.0) * (closed_scale - 1.0)


def lid_scale_from_bone_scale(bone_scale, closed_scale=DEFAULT_LID_CLOSED_SCALE) -> float:
    """Inverse of lid_bone_scale."""
    if closed_scale <= 1.0:
        raise FaceError("closed_scale must be above 1.0")
    return curves.clamp((float(bone_scale) - 1.0) / (closed_scale - 1.0), 0.0, 1.0)


def clamp_gaze(yaw_deg, pitch_deg, yaw_max=GAZE_YAW_MAX_DEG, pitch_max=GAZE_PITCH_MAX_DEG, scale=1.0):
    """(yaw, pitch) in degrees after the minimal-movement scale and the caps."""
    for name, v in (("yaw", yaw_deg), ("pitch", pitch_deg)):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            raise FaceError(f"{name} must be a number, got {v!r}")
    if scale < 0 or yaw_max < 0 or pitch_max < 0:
        raise FaceError("scale and caps must be 0 or more")
    return (curves.clamp(yaw_deg * scale, -yaw_max, yaw_max), curves.clamp(pitch_deg * scale, -pitch_max, pitch_max))


def gaze_rotation(yaw_deg, pitch_deg, yaw_max=GAZE_YAW_MAX_DEG, pitch_max=GAZE_PITCH_MAX_DEG, scale=1.0):
    """Rotations to apply to an eye bone, as [(armature axis name, radians)] applied in this order.

    Yaw is about +Z (positive turns a -Y facing eye toward +X, the character's left). Pitch is about +X with the
    sign flipped (rotating -Y about +X by a positive angle looks DOWN, so up is negative)."""
    yaw, pitch = clamp_gaze(yaw_deg, pitch_deg, yaw_max, pitch_max, scale)
    return [("Z", math.radians(yaw)), ("X", -math.radians(pitch))]


def eye_shift_m(yaw_deg, pitch_deg, depth_m=EYE_PIVOT_DEPTH_M):
    """Where the front of the eye block moves on the face for a yaw and pitch (small-angle exact for a pivot
    `depth_m` behind it): (sideways m, up m). Sideways is positive toward +X. Used to check the rig, not to key it."""
    return (depth_m * math.sin(math.radians(yaw_deg)), depth_m * math.sin(math.radians(pitch_deg)))


# ---- validation -------------------------------------------------------------------------------------------------

def _frames_fps(data, schema, what):
    if not isinstance(data, dict):
        raise curves.CurveError(f"{what}: a curve must be a JSON object")
    if data.get("schema") != schema:
        raise curves.CurveError(f"{what}: schema must be {schema!r}, got {data.get('schema')!r}")
    fps, frames = data.get("fps"), data.get("frames")
    if not isinstance(fps, (int, float)) or isinstance(fps, bool) or fps <= 0:
        raise curves.CurveError(f"{what}: fps must be a positive number")
    if not isinstance(frames, int) or isinstance(frames, bool) or frames < 1:
        raise curves.CurveError(f"{what}: frames must be a positive whole number")
    return float(fps), frames


def validate_gaze(data) -> dict:
    fps, frames = _frames_fps(data, GAZE_SCHEMA, "gaze")
    return {"fps": fps, "frames": frames,
            "yaw_deg": curves._need_list(data, "yaw_deg", frames),
            "pitch_deg": curves._need_list(data, "pitch_deg", frames)}


def validate_blink(data) -> dict:
    fps, frames = _frames_fps(data, BLINK_SCHEMA, "blink")
    lid = curves._need_list(data, "lid_scale", frames)
    if any(v < 0.0 or v > 1.0 for v in lid):
        raise curves.CurveError("blink: lid_scale values must be 0..1")
    return {"fps": fps, "frames": frames, "lid_scale": lid}


def validate_face(data) -> dict:
    """A bs.face.v1 bundle: any of gaze, blink, mouth may be null, at least one must be present."""
    fps, frames = _frames_fps(data, FACE_SCHEMA, "face")
    out = {"fps": fps, "frames": frames, "gaze": None, "blink": None, "mouth": None}
    if data.get("gaze") is not None:
        out["gaze"] = validate_gaze(data["gaze"])
    if data.get("blink") is not None:
        out["blink"] = validate_blink(data["blink"])
    if data.get("mouth") is not None:
        out["mouth"] = curves.validate_mouth(data["mouth"])
    if out["gaze"] is None and out["blink"] is None and out["mouth"] is None:
        raise curves.CurveError("face: give at least one of gaze, blink, mouth")
    return out


# ---- key planning -----------------------------------------------------------------------------------------------

def sample(keys, frame):
    """Linear value of [(frame, value)] at `frame`, held outside the range (the same maths as Blender's LINEAR keys)."""
    if not keys:
        return 0.0
    if frame <= keys[0][0]:
        return keys[0][1]
    for (f0, v0), (f1, v1) in zip(keys, keys[1:]):
        if f0 <= frame <= f1:
            return v0 if f1 == f0 else v0 + (v1 - v0) * (frame - f0) / (f1 - f0)
    return keys[-1][1]


def plan(face, scene_fps=24.0, start_frame=1, gaze_scale=1.0, mouth_scale=1.0,
         yaw_max=GAZE_YAW_MAX_DEG, pitch_max=GAZE_PITCH_MAX_DEG, closed_scale=DEFAULT_LID_CLOSED_SCALE,
         eps_gaze_deg=0.02, eps_lid=0.01, eps_mouth=0.01):
    """Everything apply_face keys, as plain data. `face` is a bs.face.v1 bundle (validated here).

    Returns {'eye': [(frame, yaw_deg, pitch_deg)],      the same keys go on eye_L and eye_R (already scaled and capped)
             'lid': [(frame, bone_scale_along_bone)],   the same keys go on lid_L and lid_R
             'mouth': [(frame, mouth_open 0..1)],
             'end_frame': int}
    All keys are meant to be interpolated LINEARLY, so the thinning tolerances (eps_*) are the largest error."""
    f = validate_face(face)
    if mouth_scale < 0:
        raise FaceError("mouth_scale must be 0 or more")
    result = {"eye": [], "lid": [], "mouth": [], "end_frame": start_frame}

    if f["gaze"] is not None:
        g = f["gaze"]
        pairs = [clamp_gaze(y, p, yaw_max, pitch_max, gaze_scale) for y, p in zip(g["yaw_deg"], g["pitch_deg"])]
        yaw = [a for a, _ in pairs]
        pitch = [b for _, b in pairs]
        ky = curves.keys_from_values(yaw, g["fps"], scene_fps, start_frame, eps_gaze_deg)
        kp = curves.keys_from_values(pitch, g["fps"], scene_fps, start_frame, eps_gaze_deg)
        frames = sorted({k for k, _ in ky} | {k for k, _ in kp})
        result["eye"] = [(fr, sample(ky, fr), sample(kp, fr)) for fr in frames]

    if f["blink"] is not None:
        b = f["blink"]
        keys = curves.keys_from_values(b["lid_scale"], b["fps"], scene_fps, start_frame, eps_lid)
        result["lid"] = [(fr, lid_bone_scale(v, closed_scale)) for fr, v in keys]

    if f["mouth"] is not None:
        m = f["mouth"]
        values = [curves.clamp(curves.clamp(v, 0.0, 1.0) * mouth_scale, 0.0, 1.0) for v in m["jaw_open"]]
        result["mouth"] = curves.keys_from_values(values, m["fps"], scene_fps, start_frame, eps_mouth)

    ends = [k[-1][0] for k in (result["eye"], result["lid"], result["mouth"]) if k]
    result["end_frame"] = max(ends) if ends else start_frame
    return result
