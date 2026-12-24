"""Run the Blender light probe and read back scene-linear card brightness. System Python side of stage\\blender\\light_probe.py.

`python -m stage.probe` prints the calibration table used in Stage\\Lighting-Rules.md.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
BLENDER = Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
PROBE = REPO_ROOT / "stage" / "blender" / "light_probe.py"


def srgb_to_linear(v: np.ndarray) -> np.ndarray:
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def run_probe(cases: list, timeout: int = 240) -> list:
    """Each result: the case plus `linear_centre` = mean scene-linear RGB of the 5x5 centre patch (Standard view, exposure 0)."""
    work = Path(tempfile.mkdtemp(prefix="stage-probe-"))
    try:
        cases_path, out_path = work / "cases.json", work / "result.json"
        cases_path.write_text(json.dumps(cases), encoding="utf-8")
        cmd = [str(BLENDER), "--factory-startup", "-b", "--python", str(PROBE), "--",
               "--cases", str(cases_path), "--out", str(out_path), "--work", str(work)]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0 or "LIGHT_PROBE_OK" not in proc.stdout:
            raise RuntimeError(proc.stdout[-2000:] + proc.stderr[-1000:])
        results = json.loads(out_path.read_text(encoding="utf-8"))
        for row in results:
            with Image.open(work / row["file"]) as im:
                arr = np.asarray(im.convert("RGB"), dtype=np.float64) / 255.0
            h, w = arr.shape[:2]
            centre = arr[h // 2 - 2:h // 2 + 3, w // 2 - 2:w // 2 + 3].reshape(-1, 3).mean(axis=0)
            row["linear_centre"] = [float(c) for c in srgb_to_linear(centre)]
        return results
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    cases = [{"energy_w": 50.0 * (d / 3.0) ** 2, "distance_m": d, "size_m": 1.2, "albedo": 1.0} for d in (3.0, 4.5, 6.0)]
    cases += [{"energy_w": 50.0, "distance_m": 3.0, "size_m": s, "albedo": 1.0} for s in (0.4, 2.0)]
    cases += [{"energy_w": 50.0, "distance_m": 3.0, "size_m": 1.2, "albedo": 0.18},
              {"energy_w": 100.0, "distance_m": 3.0, "size_m": 1.2, "albedo": 1.0},
              {"energy_w": 50.0, "distance_m": 3.0, "size_m": 1.2, "albedo": 1.0, "azimuth_deg": 60}]
    for row in run_probe(cases):
        c = row["case"]
        print(f"P={c['energy_w']:7.2f} W d={c['distance_m']:.1f} m size={c.get('size_m')} albedo={c.get('albedo')} "
              f"az={c.get('azimuth_deg', 0)} -> linear centre {row['linear_centre'][1]:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
