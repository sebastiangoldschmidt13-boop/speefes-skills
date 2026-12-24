"""Camera maths for Blender Studio. Pure Python: no bpy, no numpy, so it runs anywhere.

Conventions (every stage module uses these):

* Blender world: metres, Z up, 1 Blender unit = 1 m.
* A subject faces -Y (Blender's own character convention).
* Azimuth: 0 deg = in front of the subject (the -Y side). Positive azimuth swings toward +X,
  which is the screen-right of a camera standing at azimuth 0. 90 = the +X side, 180 = behind.
* Elevation: degrees above the horizon, positive up.
* A Blender camera (or area light) looks down its local -Z axis with local +Y up.

Distance rule (from CONTRACT-ADDENDUM-2026-11-29, "Preset schemas"):

    d = subject_height_m / (subject_fill * 2 * tan(vfov / 2))

where vfov = 2 * atan(sensor_height / (2 * focal_length)) and sensor_height = sensor_width * aspect_h / aspect_w.
Because 2 * tan(vfov / 2) = sensor_height / focal_length, the rule reduces to
d = subject_height_m * focal_length / (subject_fill * sensor_height). This is the thin-lens / pinhole
model with the subject in a plane square to the view axis. `subject_fill` is the subject height divided by
the frame height in that plane. `subject_height_m` is whatever vertical extent the caller wants to frame
(the whole figure for a wide shot, the head and chest for a close-up); the maths does not decide that.
"""

from __future__ import annotations

import math

EPS = 1e-9
DEFAULT_ASPECT = (16, 9)

# Inline copy of the movement schema example in the addendum. Real presets come from data\presets\cameras.json
# (written by S3); this table is only the fallback so the maths works without that file.
DEFAULT_MOVEMENTS = {
    "static": {"frames": 0},
    "dolly-in": {"start_scale": 1.0, "end_scale": 0.8, "frames": 48, "ease": "in-out"},
}


# ---------------------------------------------------------------------------------------------- field of view


def fov_deg(focal_mm: float, sensor_mm: float) -> float:
    """Angle of view in degrees across one sensor dimension: 2 * atan(sensor / (2 * focal))."""
    if focal_mm <= 0 or sensor_mm <= 0:
        raise ValueError("focal_mm and sensor_mm must be positive")
    return math.degrees(2.0 * math.atan(sensor_mm / (2.0 * focal_mm)))


def vfov_from_lens(focal_mm: float, sensor_mm: float) -> float:
    """Vertical angle of view in degrees. `sensor_mm` is the sensor HEIGHT.

    The same formula gives the horizontal angle when `sensor_mm` is the sensor width, see `hfov_from_lens`.
    """
    return fov_deg(focal_mm, sensor_mm)


def hfov_from_lens(focal_mm: float, sensor_width_mm: float) -> float:
    """Horizontal angle of view in degrees. 50 mm on a 36 mm sensor is about 39.6 degrees."""
    return fov_deg(focal_mm, sensor_width_mm)


def sensor_height_mm(sensor_width_mm: float, aspect=DEFAULT_ASPECT) -> float:
    """Sensor height implied by the width and the frame aspect (36 mm at 16:9 gives 20.25 mm)."""
    return sensor_width_mm * aspect[1] / aspect[0]


def frame_size_at(distance_m: float, focal_mm: float, sensor_width_mm: float, aspect=DEFAULT_ASPECT):
    """(width_m, height_m) of the frame in the plane square to the view axis at `distance_m`."""
    width = distance_m * sensor_width_mm / focal_mm
    return width, width * aspect[1] / aspect[0]


# ---------------------------------------------------------------------------------------------- distance


def distance_for_shot(subject_height_m: float, subject_fill: float, focal_mm: float, sensor_mm: float,
                      aspect=DEFAULT_ASPECT) -> float:
    """Camera-to-subject distance in metres for a given fill. `sensor_mm` is the sensor WIDTH (36 for full frame).

    Implements d = H / (fill * 2 * tan(vfov / 2)) with vfov from the sensor height at `aspect`.
    """
    if subject_height_m <= 0 or subject_fill <= 0:
        raise ValueError("subject_height_m and subject_fill must be positive")
    vfov = math.radians(vfov_from_lens(focal_mm, sensor_height_mm(sensor_mm, aspect)))
    return subject_height_m / (subject_fill * 2.0 * math.tan(vfov / 2.0))


def framed_region_for(subject_height_m: float, framed_fraction: float, base_z_m: float = 0.0) -> dict:
    """The part of a standing subject that a shot frames, measured from the top of the head down.

    `framed_fraction` (from cameras.json shot_sizes) is the share of the subject's height that the shot frames:
    1.0 is the whole figure, 0.42 is the top 42 percent. Returns {"height_m", "top_z_m", "bottom_z_m", "centre_z_m"}
    in world Z, with the subject's feet at `base_z_m`. The distance rule then uses `height_m` as the subject
    height, and the camera aims at `centre_z_m`.
    """
    if subject_height_m <= 0:
        raise ValueError("subject_height_m must be positive")
    if not (0.0 < framed_fraction <= 1.0):
        raise ValueError("framed_fraction must be in (0, 1]")
    height = subject_height_m * framed_fraction
    top = base_z_m + subject_height_m
    return {"height_m": height, "top_z_m": top, "bottom_z_m": top - height, "centre_z_m": top - height / 2.0}


def headroom_when_centred(subject_fill: float) -> float:
    """Gap above a framed part that fills `subject_fill` of the frame height and is centred in it, as a frame fraction."""
    return (1.0 - subject_fill) / 2.0


def target_distance(plane_distance_m: float, front_depth_m: float = 0.0, elevation_deg: float = 0.0) -> float:
    """Camera-to-aim-point distance when the distance rule is applied to the subject's FRONT plane.

    The distance rule assumes the subject lies in one plane square to the view axis. A deep subject (a blocky head
    0.54 m deep) is not: its front face is nearer the camera than the aim point, so it is magnified by
    d_target / (d_target - front_depth). `front_depth_m` is how far the nearest part of the framed region lies in front of the aim
    point (toward the camera, horizontal). Applying the rule at that plane keeps the top edge where the maths says.
    The offset is projected on the view axis, so it is exact at elevation 0 and a close approximation above it.
    """
    if plane_distance_m <= 0:
        raise ValueError("plane_distance_m must be positive")
    return plane_distance_m + front_depth_m * math.cos(math.radians(elevation_deg))


def fill_at_distance(subject_height_m: float, distance_m: float, focal_mm: float, sensor_mm: float,
                     aspect=DEFAULT_ASPECT) -> float:
    """Inverse of `distance_for_shot`: the fill a subject of that height has at that distance."""
    _, frame_h = frame_size_at(distance_m, focal_mm, sensor_mm, aspect)
    return subject_height_m / frame_h


# ---------------------------------------------------------------------------------------------- vectors


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a):
    length = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    if length < EPS:
        raise ValueError("zero-length vector")
    return (a[0] / length, a[1] / length, a[2] / length)


def look_at_matrix(location, target, up=(0.0, 0.0, 1.0)):
    """3x3 rotation (row tuples) of an object at `location` whose local -Z points at `target`, local +Y up.

    Columns are the object's local X, Y, Z axes in world space, the layout Blender uses for `matrix_world`.
    """
    forward = _norm(_sub(target, location))
    z_axis = (-forward[0], -forward[1], -forward[2])
    x_axis = _cross(up, z_axis)
    if math.sqrt(sum(c * c for c in x_axis)) < 1e-6:  # looking straight along `up`: pick another up
        x_axis = _cross((0.0, 1.0, 0.0), z_axis)
    x_axis = _norm(x_axis)
    y_axis = _cross(z_axis, x_axis)
    return (
        (x_axis[0], y_axis[0], z_axis[0]),
        (x_axis[1], y_axis[1], z_axis[1]),
        (x_axis[2], y_axis[2], z_axis[2]),
    )


def matrix_to_euler_xyz_deg(m):
    """Blender 'XYZ' Euler (matrix = Rz * Ry * Rx) in degrees from a 3x3 rotation matrix (row tuples)."""
    sy = -m[2][0]
    sy = max(-1.0, min(1.0, sy))
    b = math.asin(sy)
    if abs(math.cos(b)) > 1e-6:
        a = math.atan2(m[2][1], m[2][2])
        c = math.atan2(m[1][0], m[0][0])
    else:  # gimbal lock: fold the roll into one axis
        a = math.atan2(-m[1][2], m[1][1])
        c = 0.0
    return (math.degrees(a), math.degrees(b), math.degrees(c))


def mat_vec(m, v):
    return tuple(m[i][0] * v[0] + m[i][1] * v[1] + m[i][2] * v[2] for i in range(3))


def euler_xyz_deg_to_matrix(euler_deg):
    """Inverse of `matrix_to_euler_xyz_deg`; used by the tests and by the Blender-side consistency check."""
    a, b, c = (math.radians(e) for e in euler_deg)
    ca, sa, cb, sb, cc, sc = math.cos(a), math.sin(a), math.cos(b), math.sin(b), math.cos(c), math.sin(c)
    return (
        (cc * cb, cc * sb * sa - sc * ca, cc * sb * ca + sc * sa),
        (sc * cb, sc * sb * sa + cc * ca, sc * sb * ca - cc * sa),
        (-sb, cb * sa, cb * ca),
    )


def orbit_position(azimuth_deg: float, elevation_deg: float, distance_m: float, target=(0.0, 0.0, 0.0)):
    """World position on a sphere of radius `distance_m` around `target`, using the azimuth convention above."""
    az, el = math.radians(azimuth_deg), math.radians(elevation_deg)
    return (
        target[0] + distance_m * math.sin(az) * math.cos(el),
        target[1] - distance_m * math.cos(az) * math.cos(el),
        target[2] + distance_m * math.sin(el),
    )


def mat_mul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))


def rot_z(deg: float):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


def camera_placement(azimuth_deg: float, elevation_deg: float, distance_m: float, target=(0.0, 0.0, 0.0),
                     roll_deg: float = 0.0) -> dict:
    """Camera location plus a look-at rotation aimed at `target`, optionally rolled about the view axis.

    `roll_deg` is a rotation about the camera's own Z axis (the view axis). Positive roll raises the camera's
    right edge, so the world horizon appears to tilt clockwise in the frame. The view direction does not change.
    Returns {"location", "target", "forward", "matrix" (3x3 rows), "rotation_euler_deg" (Blender XYZ), "roll_deg"}.
    """
    if distance_m <= 0:
        raise ValueError("distance_m must be positive")
    location = orbit_position(azimuth_deg, elevation_deg, distance_m, target)
    matrix = look_at_matrix(location, target)
    if roll_deg:
        matrix = mat_mul(matrix, rot_z(roll_deg))
    return {
        "location": location,
        "target": tuple(target),
        "forward": _norm(_sub(target, location)),
        "matrix": matrix,
        "rotation_euler_deg": matrix_to_euler_xyz_deg(matrix),
        "roll_deg": float(roll_deg),
    }


def angle_from_preset(angle_id: str, angles: dict) -> dict:
    """{"azimuth_deg", "elevation_deg", "roll_deg"} for an id in a bs.angles.v1 dict (data\\presets\\angles.json)."""
    table = angles.get("angles", {})
    if angle_id not in table:
        raise KeyError(f"unknown angle '{angle_id}', have {sorted(table)}")
    spec = table[angle_id]
    return {
        "azimuth_deg": float(spec.get("azimuth_deg", 0.0)),
        "elevation_deg": float(spec.get("elevation_deg", 0.0)),
        "roll_deg": float(spec.get("roll_deg", 0.0)),
    }


# ---------------------------------------------------------------------------------------------- composition


def thirds_offset(distance_m: float, focal_mm: float, sensor_mm: float, aspect=DEFAULT_ASPECT,
                  position_frac: float = 1.0 / 3.0, axis: str = "x") -> float:
    """How far to shift the camera AIM POINT so the subject lands on a thirds line.

    `position_frac` is where the subject should sit: measured from the LEFT edge for axis "x", from the TOP
    edge for axis "y" (0.333 = left third, 0.667 = right third; 0.333 from the top = upper third).
    The result is metres along the camera's right axis ("x", positive = aim moves right, so the subject
    moves left in frame) or along the camera's up axis ("y", positive = aim moves up). `sensor_mm` is the
    sensor width. The shift is measured in the plane square to the view axis at `distance_m`.
    """
    width, height = frame_size_at(distance_m, focal_mm, sensor_mm, aspect)
    if axis == "x":
        return (0.5 - position_frac) * width
    if axis == "y":
        return -(0.5 - position_frac) * height
    raise ValueError("axis must be 'x' or 'y'")


def aim_for_headroom(top_z_m: float, frame_height_m: float, headroom_frac: float) -> float:
    """World Z to aim at so the top of the subject sits `headroom_frac` of the frame height below the frame top.

    Valid for a level camera (elevation 0). With a tilted camera the frame plane tilts too; the report of the
    real projected position is the check, not this number.
    """
    return top_z_m + headroom_frac * frame_height_m - frame_height_m / 2.0


def ease(t: float, kind: str = "in-out") -> float:
    """Easing curve on 0..1. 'in-out' is smoothstep, 3t^2 - 2t^3."""
    t = max(0.0, min(1.0, t))
    if kind == "linear":
        return t
    if kind == "in":
        return t * t
    if kind == "out":
        return 1.0 - (1.0 - t) * (1.0 - t)
    if kind == "in-out":
        return t * t * (3.0 - 2.0 * t)
    raise ValueError(f"unknown ease '{kind}'")


def movement_keys(movement_id: str, frames: int, movements: dict | None = None, first_frame: int = 1) -> list:
    """Per-frame distance scale for a camera movement.

    Returns a list of {"frame", "t", "scale"} for `frames` rendered frames. The whole movement is spread over
    those frames (so a 3-frame proof still shows the full move). `scale` multiplies the camera-to-target
    distance: the camera slides along its own view axis, the aim point does not move. Movements with no
    start_scale/end_scale (static, or a kind this module does not know) give scale 1.0 on every frame.
    Only dolly-style scale is implemented; pan, tilt and orbit fields in a preset are ignored, and
    `unsupported_fields` in the shot report lists them.
    """
    table = movements if movements is not None else DEFAULT_MOVEMENTS
    if movement_id not in table:
        raise KeyError(f"unknown movement '{movement_id}', have {sorted(table)}")
    if frames < 1:
        raise ValueError("frames must be at least 1")
    spec = table[movement_id]
    start = float(spec.get("start_scale", 1.0))
    end = float(spec.get("end_scale", 1.0))
    kind = spec.get("ease", "linear")
    keys = []
    for i in range(frames):
        t = 0.0 if frames == 1 else i / (frames - 1)
        keys.append({"frame": first_frame + i, "t": t, "scale": start + (end - start) * ease(t, kind)})
    return keys
