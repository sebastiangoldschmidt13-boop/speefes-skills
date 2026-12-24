"""Light maths for Blender Studio. Pure Python: no bpy, no numpy.

Power rule (CONTRACT-ADDENDUM-2026-11-29, "Preset schemas"):

    energy_w = reference_key_w * relative * (distance_m / reference_distance_m) ** 2

`relative` is the intended intensity at the subject relative to the key. The distance term cancels the
inverse-square fall-off, so a light placed twice as far away gets four times the watts and the subject still
receives `relative` times the key's illumination. Assumptions behind that: every light is the same Blender
type (area lights by default), each one is aimed at the target, and the target is much farther away than the
light is wide. A big soft source close to the subject departs from the point-source law; the rule is a
starting exposure, not a photometric measurement.

Positions use the azimuth/elevation convention of `camera.py` (azimuth 0 = in front of the subject on the -Y
side, positive toward +X, elevation up) around a target point. Rotation is a look-at at the target.
"""

from __future__ import annotations

import math

from . import camera as _camera

KELVIN_MIN = 1667.0
KELVIN_MAX = 25000.0

# sRGB (D65) primaries, XYZ -> linear RGB. IEC 61966-2-1.
_XYZ_TO_LINEAR_SRGB = (
    (3.2406, -1.5372, -0.4986),
    (-0.9689, 1.8758, 0.0415),
    (0.0557, -0.2040, 1.0570),
)


def kelvin_to_xy(kelvin: float):
    """CIE 1931 xy chromaticity of a black body at `kelvin`, clamped to 1667..25000 K.

    Method: the cubic-spline approximation of the Planckian locus by Kim, Kim, Lee, Sung and Kim,
    "Design of Advanced Color Temperature Control System for HDTV Applications", Journal of the Korean
    Physical Society 41(6), 2002, as reproduced on the Wikipedia page "Planckian locus" (section
    "Approximation"). Its error against the exact locus is a few ten-thousandths in xy.
    """
    t = max(KELVIN_MIN, min(KELVIN_MAX, float(kelvin)))
    if t <= 4000.0:
        x = -0.2661239e9 / t ** 3 - 0.2343589e6 / t ** 2 + 0.8776956e3 / t + 0.179910
    else:
        x = -3.0258469e9 / t ** 3 + 2.1070379e6 / t ** 2 + 0.2226347e3 / t + 0.240390
    if t <= 2222.0:
        y = -1.1063814 * x ** 3 - 1.34811020 * x ** 2 + 2.18555832 * x - 0.20219683
    elif t <= 4000.0:
        y = -0.9549476 * x ** 3 - 1.37418593 * x ** 2 + 2.09137015 * x - 0.16748867
    else:
        y = 3.0817580 * x ** 3 - 5.87338670 * x ** 2 + 3.75112997 * x - 0.37001483
    return x, y


def kelvin_to_rgb(k: float):
    """Colour of a light of colour temperature `k` as LINEAR sRGB (Rec. 709 primaries), scaled so the largest channel is 1.

    Method: black-body chromaticity from the Kim et al. 2002 Planckian-locus spline (see `kelvin_to_xy`),
    converted to XYZ with Y = 1, then to linear sRGB with the IEC 61966-2-1 matrix. Negative channels
    (very saturated low temperatures) are clipped to 0, then the triple is divided by its maximum, so
    brightness lives only in the watts. The result is scene-linear, which is what Blender's light colour
    expects: do NOT apply an sRGB curve to it. White balance is implied: a (1, 1, 1) light renders as D65
    (about 6500 K), so 5600 K comes out slightly warm and 3200 K clearly orange, as a real lamp does when
    the camera is balanced for daylight. Valid 1667..25000 K; values outside are clamped.
    """
    x, y = kelvin_to_xy(k)
    big_y = 1.0
    big_x = x * big_y / y
    big_z = (1.0 - x - y) * big_y / y
    rgb = [m[0] * big_x + m[1] * big_y + m[2] * big_z for m in _XYZ_TO_LINEAR_SRGB]
    rgb = [max(0.0, c) for c in rgb]
    peak = max(rgb)
    return tuple(c / peak for c in rgb)


# Measured with stage\blender\light_probe.py in Blender 5.2.2 (Eevee, Standard view transform, exposure 0):
# a white card (albedo 1.0) square to ONE square area light of 1.2 m, 3 m away, 50 W, renders at 0.500 scene-linear,
# so 0.0100 per watt at 3 m. Other source sizes at 3 m moved it by -8 % (2.0 m) to +5 % (0.4 m), about 0.1 EV.
WHITE_CARD_PER_WATT_AT_3M = 0.0100
WHITE_CARD_REFERENCE_DISTANCE_M = 3.0


def key_white_card_linear(reference_key_w: float, reference_distance_m: float) -> float:
    """Scene-linear value of a white card square to the key at exposure 0, from the measured constant and inverse square."""
    return WHITE_CARD_PER_WATT_AT_3M * reference_key_w * (WHITE_CARD_REFERENCE_DISTANCE_M / reference_distance_m) ** 2


def auto_key_exposure_ev(reference_key_w: float, reference_distance_m: float) -> float:
    """Exposure compensation (stops, to set on the scene's view settings) that puts a white card square to the key at
    1.0, so an 18 % grey card reads 0.18. This is exposing for the key, a baseline; skin is often placed about a
    stop above grey and that offset is the lighting designer's choice (`exposure_offset_ev` in the shot).
    For the preset's 1000 W at 3 m it is -3.32 EV: at exposure 0 the preset key is 10x too bright for Blender's units.
    """
    return -math.log2(key_white_card_linear(reference_key_w, reference_distance_m))


def resolve_kelvin(value, kelvin_table: dict) -> float:
    """A rig entry's `kelvin` is a name from the preset table or a number."""
    if isinstance(value, (int, float)):
        return float(value)
    if value in kelvin_table:
        return float(kelvin_table[value])
    raise KeyError(f"unknown kelvin '{value}', have {sorted(kelvin_table)}")


def energy_for(reference_key_w: float, relative: float, distance_m: float, reference_distance_m: float) -> float:
    """The power rule in one line."""
    if reference_distance_m <= 0 or distance_m <= 0:
        raise ValueError("distances must be positive")
    return reference_key_w * relative * (distance_m / reference_distance_m) ** 2


def rig_from_preset(rig_id: str, reference_key_w: float, reference_distance_m: float, lighting: dict | None = None,
                    target=(0.0, 0.0, 0.0)) -> list:
    """Build a list of light dicts for a rig.

    `lighting` is a bs.lighting.v1 dict (S3's data\\presets\\lighting.json); when None it is loaded through
    `stage.presets`. Each dict has: name, type, location, rotation_euler_deg, matrix, energy_w, colour (linear
    RGB), size_m, kelvin, kelvin_name, relative, distance_m, azimuth_deg, elevation_deg. A rig entry may
    add "type" (default "AREA"), "spot_angle_deg" and "colour" (linear RGB, replaces the kelvin colour).
    """
    if lighting is None:
        from . import presets as _presets

        lighting = _presets.load_lighting()["data"]
    rigs = lighting.get("rigs", {})
    if rig_id not in rigs:
        raise KeyError(f"unknown rig '{rig_id}', have {sorted(rigs)}")
    kelvin_table = lighting.get("kelvin", {})
    lights = []
    for name, spec in rigs[rig_id].items():
        if not isinstance(spec, dict) or "distance_m" not in spec:
            continue  # non-light keys (notes, labels) are skipped
        distance = float(spec["distance_m"])
        az = float(spec.get("azimuth_deg", 0.0))
        el = float(spec.get("elevation_deg", 0.0))
        location = _camera.orbit_position(az, el, distance, target)
        matrix = _camera.look_at_matrix(location, target)
        kelvin_name = spec.get("kelvin", "daylight")
        kelvin = resolve_kelvin(kelvin_name, kelvin_table)
        light = {
            "name": name,
            "type": spec.get("type", "AREA"),
            "location": location,
            "rotation_euler_deg": _camera.matrix_to_euler_xyz_deg(matrix),
            "matrix": matrix,
            "energy_w": energy_for(reference_key_w, float(spec.get("relative", 1.0)), distance, reference_distance_m),
            "colour": tuple(float(c) for c in spec["colour"]) if "colour" in spec else kelvin_to_rgb(kelvin),
            "size_m": float(spec.get("size_m", 1.0)),
            "kelvin": kelvin,
            "kelvin_name": kelvin_name if isinstance(kelvin_name, str) else None,
            "relative": float(spec.get("relative", 1.0)),
            "distance_m": distance,
            "azimuth_deg": az,
            "elevation_deg": el,
        }
        if "spot_angle_deg" in spec:
            light["spot_angle_deg"] = float(spec["spot_angle_deg"])
        lights.append(light)
    if not lights:
        raise ValueError(f"rig '{rig_id}' has no lights")
    return lights


def illuminance_proxy(light: dict) -> float:
    """Relative illuminance this light gives its target: watts over distance squared (same units for every light)."""
    return light["energy_w"] / (light["distance_m"] ** 2)


def lighting_ratio(lights: list) -> dict:
    """Key-to-fill ratio from the lights' illumination at the target (not from raw watts).

    Returns {"key_to_fill": ratio or None, "stops": log2(ratio) or None, "key_to_rim": ..., "fill_to_key_percent": ...}.
    Lights are looked up by name 'key', 'fill', 'rim'; a missing one gives None.
    """
    by_name = {light["name"]: light for light in lights}

    def ratio(a, b):
        if a in by_name and b in by_name:
            return illuminance_proxy(by_name[a]) / illuminance_proxy(by_name[b])
        return None

    k2f = ratio("key", "fill")
    k2r = ratio("key", "rim")
    return {
        "key_to_fill": k2f,
        "stops": math.log2(k2f) if k2f else None,
        "fill_to_key_percent": 100.0 / k2f if k2f else None,
        "key_to_rim": k2r,
    }
