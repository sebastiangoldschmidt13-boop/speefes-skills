"""Read the preset files S3 writes, with an inline fallback that is clearly marked unverified.

Every loader returns {"data": <dict>, "source": "file:<path>" | "fallback-inline (unverified)"} so a render
report can say where each number came from. This module only READS data\\; it never creates anything there.
The inline copies are the examples printed in CONTRACT-ADDENDUM-2026-11-29; the noir fallback rig is this
module's own stand-in, not S3's preset.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FALLBACK = "fallback-inline (unverified)"

_CAMERAS = {
    "schema": "bs.cameras.v1",
    "sensor_width_mm": 36.0,
    "aspect": [16, 9],
    "lenses_mm": [16, 24, 35, 50, 85, 135],
    "shot_sizes": {
        "EWS": {"subject_fill": 0.12, "framed_fraction": 1.0}, "WS": {"subject_fill": 0.30, "framed_fraction": 1.0},
        "MS": {"subject_fill": 0.55, "framed_fraction": 0.85}, "MCU": {"subject_fill": 0.80, "framed_fraction": 0.42},
        "CU": {"subject_fill": 1.00, "framed_fraction": 0.35}, "ECU": {"subject_fill": 1.50, "framed_fraction": 0.2},
        # framed_fraction is not in the addendum's example; these are the house values from data\presets\cameras.json
    },
    "movements": {
        "static": {"frames": 0},
        "dolly-in": {"start_scale": 1.0, "end_scale": 0.8, "frames": 48, "ease": "in-out"},
    },
}

_LIGHTING = {
    "schema": "bs.lighting.v1",
    "reference_key_w": 1000,
    "reference_distance_m": 3.0,
    "kelvin": {"tungsten": 3200, "warm-practical": 2700, "daylight": 5600, "overcast": 6500, "golden-hour": 3500},
    "rigs": {
        "cinematic-three-point": {
            "key": {"azimuth_deg": 40, "elevation_deg": 35, "distance_m": 3.0, "size_m": 1.2, "kelvin": "daylight", "relative": 1.0},
            "fill": {"azimuth_deg": -50, "elevation_deg": 10, "distance_m": 3.5, "size_m": 2.0, "kelvin": "daylight", "relative": 0.25},
            "rim": {"azimuth_deg": 150, "elevation_deg": 25, "distance_m": 3.0, "size_m": 0.6, "kelvin": "daylight", "relative": 0.6},
        },
        # Stand-in only (this module's own invention, used if S3's lighting.json has no noir rig): a hard key from the
        # side, a very weak fill (about 4 stops down) and a thin rim.
        "noir-low-key": {
            "key": {"azimuth_deg": 70, "elevation_deg": 20, "distance_m": 3.0, "size_m": 0.5, "kelvin": "tungsten", "relative": 1.0},
            "fill": {"azimuth_deg": -60, "elevation_deg": 5, "distance_m": 3.5, "size_m": 2.0, "kelvin": "tungsten", "relative": 0.06},
            "rim": {"azimuth_deg": 160, "elevation_deg": 25, "distance_m": 3.0, "size_m": 0.4, "kelvin": "daylight", "relative": 0.4},
        },
    },
}

_COMPOSITION = {
    "schema": "bs.composition.v1",
    "thirds_x": [0.333, 0.667],
    "headroom_frac": [0.08, 0.12],
    "eyeline_height_frac": 0.36,
    "rules": ["180-degree line", "lead room", "screen direction"],
}

_STYLES = {
    "cinematic-realistic": {"schema": "bs.style.v1", "id": "cinematic-realistic", "tier": "realistic", "lens_mm": 85,
                            "shot_default": "MCU", "lighting_rig": "cinematic-three-point"},
    "noir-low-key": {"schema": "bs.style.v1", "id": "noir-low-key", "tier": "realistic", "lens_mm": 85,
                     "shot_default": "MCU", "lighting_rig": "noir-low-key"},
}


def _load(relative: str, fallback: dict, data_root: Path | None):
    root = Path(data_root) if data_root else REPO_ROOT / "data"
    path = root / relative
    if path.is_file():
        return {"data": json.loads(path.read_text(encoding="utf-8")), "source": f"file:{path}"}
    return {"data": json.loads(json.dumps(fallback)), "source": FALLBACK}


def load_cameras(data_root=None):
    return _load("presets/cameras.json", _CAMERAS, data_root)


def load_lighting(data_root=None):
    return _load("presets/lighting.json", _LIGHTING, data_root)


def load_composition(data_root=None):
    return _load("presets/composition.json", _COMPOSITION, data_root)


_ANGLES = {
    "schema": "bs.angles.v1",
    "angles": {
        "eye-level": {"azimuth_deg": 0, "elevation_deg": 0, "roll_deg": 0},
        "low-angle": {"azimuth_deg": 0, "elevation_deg": -15, "roll_deg": 0},
        "high-angle": {"azimuth_deg": 0, "elevation_deg": 25, "roll_deg": 0},
        "three-quarter": {"azimuth_deg": 35, "elevation_deg": 0, "roll_deg": 0},
        "dutch-small": {"azimuth_deg": 0, "elevation_deg": 0, "roll_deg": 2},
    },
    "default": "eye-level",
}


def load_angles(data_root=None):
    return _load("presets/angles.json", _ANGLES, data_root)


def load_motion_styles(data_root=None):
    from . import motion

    return _load("presets/motion-styles.json", {"schema": "bs.motion-styles.v1", "styles": motion.DEFAULT_STYLES}, data_root)


_RENDER_QUALITY = {
    "schema": "bs.render-quality.v1",
    "default": "preview",
    "presets": {
        "draft": {"samples": 4, "eevee": {}, "ray_tracing_options": {}, "light": {}},
        "preview": {"samples": 16, "eevee": {}, "ray_tracing_options": {}, "light": {}},
        "final": {
            "samples": 256,
            "eevee": {"use_shadows": True, "shadow_ray_count": 4, "shadow_step_count": 16, "use_raytracing": True,
                      "ray_tracing_method": "SCREEN", "use_fast_gi": True, "fast_gi_method": "AMBIENT_OCCLUSION_ONLY",
                      "fast_gi_ray_count": 4, "fast_gi_step_count": 16, "fast_gi_distance": 1.0},
            "ray_tracing_options": {"resolution_scale": "1", "use_denoise": True},
            "light": {"use_shadow_jitter": True},
        },
    },
}


def load_render_quality(data_root=None):
    return _load("presets/render-quality.json", _RENDER_QUALITY, data_root)


def load_style(style_id: str, data_root=None):
    root = Path(data_root) if data_root else REPO_ROOT / "data"
    path = root / "styles" / f"{style_id}.json"
    if path.is_file():
        return {"data": json.loads(path.read_text(encoding="utf-8")), "source": f"file:{path}"}
    if style_id in _STYLES:
        return {"data": dict(_STYLES[style_id]), "source": FALLBACK}
    raise FileNotFoundError(f"no style '{style_id}' in {root / 'styles'} and no inline fallback")


def rig_with_fallback(lighting: dict, rig_id: str):
    """(lighting dict that contains `rig_id`, source note). If the file lacks the rig, the inline stand-in is merged in."""
    if rig_id in lighting.get("rigs", {}):
        return lighting, None
    if rig_id in _LIGHTING["rigs"]:
        merged = json.loads(json.dumps(lighting))
        merged.setdefault("rigs", {})[rig_id] = _LIGHTING["rigs"][rig_id]
        return merged, f"rig '{rig_id}' missing from lighting.json, used {FALLBACK} stand-in"
    raise KeyError(f"rig '{rig_id}' is not in lighting.json and has no inline fallback")
