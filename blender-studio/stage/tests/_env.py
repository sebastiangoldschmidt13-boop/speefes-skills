"""Test support: put the repo root on sys.path so `import stage` works, and hold shared fixtures.

The pure-Python tests never import bpy. Preset fixtures are written to a temp folder, so the tests do not
depend on (or touch) the real data\\ folder S3 owns.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Inline copies of the addendum's schema examples (cameras, lighting, composition), plus one style.
CAMERAS = {
    "schema": "bs.cameras.v1", "sensor_width_mm": 36.0, "aspect": [16, 9], "lenses_mm": [16, 24, 35, 50, 85, 135],
    "shot_sizes": {
        "EWS": {"subject_fill": 0.12, "framed_fraction": 1.0}, "WS": {"subject_fill": 0.30, "framed_fraction": 1.0},
        "MS": {"subject_fill": 0.55, "framed_fraction": 0.85}, "MCU": {"subject_fill": 0.80, "framed_fraction": 0.42},
        "CU": {"subject_fill": 1.00, "framed_fraction": 0.35}, "ECU": {"subject_fill": 1.50, "framed_fraction": 0.2},
    },
    "movements": {
        "static": {"frames": 0},
        "dolly-in": {"start_scale": 1.0, "end_scale": 0.8, "frames": 48, "ease": "in-out"},
    },
}
LIGHTING = {
    "schema": "bs.lighting.v1", "reference_key_w": 1000, "reference_distance_m": 3.0,
    "kelvin": {"tungsten": 3200, "warm-practical": 2700, "daylight": 5600, "overcast": 6500, "golden-hour": 3500},
    "rigs": {
        "cinematic-three-point": {
            "key": {"azimuth_deg": 40, "elevation_deg": 35, "distance_m": 3.0, "size_m": 1.2, "kelvin": "daylight", "relative": 1.0},
            "fill": {"azimuth_deg": -50, "elevation_deg": 10, "distance_m": 3.5, "size_m": 2.0, "kelvin": "daylight", "relative": 0.25},
            "rim": {"azimuth_deg": 150, "elevation_deg": 25, "distance_m": 3.0, "size_m": 0.6, "kelvin": "daylight", "relative": 0.6},
        }
    },
}
COMPOSITION = {"schema": "bs.composition.v1", "thirds_x": [0.333, 0.667], "headroom_frac": [0.08, 0.12],
               "eyeline_height_frac": 0.36, "rules": ["180-degree line", "lead room", "screen direction"]}
STYLE = {"schema": "bs.style.v1", "id": "test-style", "tier": "realistic", "lens_mm": 85, "shot_default": "MCU",
         "lighting_rig": "cinematic-three-point"}


def write_data_root(root: Path) -> Path:
    """Write the fixtures under root\\presets and root\\styles and return root."""
    (root / "presets").mkdir(parents=True, exist_ok=True)
    (root / "styles").mkdir(parents=True, exist_ok=True)
    (root / "presets" / "cameras.json").write_text(json.dumps(CAMERAS), encoding="utf-8")
    (root / "presets" / "lighting.json").write_text(json.dumps(LIGHTING), encoding="utf-8")
    (root / "presets" / "composition.json").write_text(json.dumps(COMPOSITION), encoding="utf-8")
    (root / "styles" / "test-style.json").write_text(json.dumps(STYLE), encoding="utf-8")
    return root


class TempCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="stage-test-")
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
