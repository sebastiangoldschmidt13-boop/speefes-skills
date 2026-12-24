"""Render one still per effect and measure it. Run: python -m bfs.efx_proof --version 1 [--ids a,b] [--scratch <dir>]

For each data\\efx\\<id>.json this runs headless Blender (bfs\\blender\\efx.py) to write
renders\\proof\\efx\\<id>_v<NNN>.png at 640x360 and a reference render of the same scene with the effect hidden
(kept in a scratch folder, not in the proof folder). Then it measures:

* mean luma of the still: Rec. 709 weights on the 8-bit sRGB PNG (via stage.imgstats, imported only);
* non-background pixels: pixels whose largest channel difference from the reference render is above THRESHOLD
  (0.02 on a 0..1 scale, fixed before any still was looked at). Shadows would count; the effect objects cast none.

The table is written to renders\\proof\\efx\\efx-measure_v<NNN>.json. Existing files are never overwritten.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bfs import efx  # noqa: E402
from stage import imgstats  # noqa: E402

BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
SCRIPT = REPO_ROOT / "bfs" / "blender" / "efx.py"
PROOF_DIR = REPO_ROOT / "renders" / "proof" / "efx"
THRESHOLD = 0.02
TIMEOUT_S = 300


def measure(still: Path, ref: Path) -> dict:
    a = imgstats.load_rgb(still)
    b = imgstats.load_rgb(ref)
    diff = np.abs(a - b).max(axis=2)
    changed = diff > THRESHOLD
    st = imgstats.stats(a)
    return {
        "mean_luma": round(st["mean_luma"], 4),
        "ref_mean_luma": round(float(imgstats.luma(b).mean()), 4),
        "p99_luma": round(st["p99"], 4),
        "non_background_px": int(changed.sum()),
        "non_background_frac": round(float(changed.mean()), 4),
        "max_channel_diff": round(float(diff.max()), 4),
        "pixels": int(diff.size),
    }


def run_one(effect_json: Path, version: int, scratch: Path) -> dict:
    d = efx.load_effect(effect_json)
    problems = efx.validate(d)
    if problems:
        raise SystemExit(f"{effect_json.name}: {problems}")
    still = PROOF_DIR / f"{d['id']}_v{version:03d}.png"
    ref = scratch / f"{d['id']}_ref.png"
    report = scratch / f"{d['id']}_build.json"
    cmd = [BLENDER, "--factory-startup", "-b", "--python", str(SCRIPT), "--", "--effect", str(effect_json),
           "--still", str(still), "--ref-still", str(ref), "--report", str(report)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S)
    if proc.returncode != 0 or "EFX_OK" not in proc.stdout:
        raise SystemExit(f"{d['id']}: blender failed\n{proc.stdout[-1500:]}\n{proc.stderr[-800:]}")
    build = json.loads(report.read_text(encoding="utf-8"))
    row = {"id": d["id"], "kind": d["kind"], "still": str(still), "still_frame": build["still_frame"],
           "still_time_s": round(build["still_time_effective_s"], 4)}
    row.update(measure(still, ref))
    stats = build.get("still_stats")
    if stats:
        row["alive_at_still"] = stats["alive"]
        row["birth_speed_mps"] = [round(build["birth_stats"]["speed_min"], 2), round(build["birth_stats"]["speed_max"], 2)]
        row["asked_speed_mps"] = d["particles"]["velocity_mps"]
    return row


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", type=int, default=1)
    ap.add_argument("--ids", default="")
    ap.add_argument("--scratch", default="")
    a = ap.parse_args(argv)
    files = efx.list_effect_files()
    if a.ids:
        wanted = set(a.ids.split(","))
        files = [f for f in files if f.stem in wanted]
    out_json = PROOF_DIR / f"efx-measure_v{a.version:03d}.json"
    if out_json.exists():
        raise SystemExit(f"{out_json} exists; use the next --version (never overwrite)")
    PROOF_DIR.mkdir(parents=True, exist_ok=True)
    scratch = Path(a.scratch) if a.scratch else Path(tempfile.mkdtemp(prefix="bfs-efx-"))
    scratch.mkdir(parents=True, exist_ok=True)
    rows = [run_one(f, a.version, scratch) for f in files]
    out_json.write_text(json.dumps({"schema": "bs.efx-measure.v1", "threshold": THRESHOLD, "rows": rows}, indent=2),
                        encoding="utf-8")
    for r in rows:
        print(f"{r['id']:22} luma {r['mean_luma']:.4f} (ref {r['ref_mean_luma']:.4f})  non-bg {r['non_background_px']:6d} px "
              f"({r['non_background_frac'] * 100:.2f}%)  frame {r['still_frame']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
