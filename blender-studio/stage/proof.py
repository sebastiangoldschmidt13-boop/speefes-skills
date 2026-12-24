"""Render the stage proof shots and measure them: `python -m stage.proof` from the repo root.

Six shots into renders\\proof\\<shot-id>_v<NNN>\\ (a new version number every run, never an overwrite):
  cinematic-realistic MCU static (1 frame), noir-low-key MCU static (1 frame),
  a 3-frame dolly-in for each (start, middle, end of the move), and the two static shots again with
  exposure 0 (`-exp0`), kept as evidence that the preset key is far too bright in raw Blender units.
Then it measures every PNG with numpy (stage.imgstats) and writes renders\\proof\\proof-report_v<NNN>.json.

The measurements catch measurable faults only. Whether either frame looks good is the owner's call.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from stage import imgstats  # noqa: E402

BLENDER = Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
APPLY = REPO_ROOT / "stage" / "blender" / "stage_apply.py"
PROOF_DIR = REPO_ROOT / "renders" / "proof"
TIMEOUT_S = 300
STYLES = ("cinematic-realistic", "noir-low-key")


def shot_spec(style: str, movement: str, frames: int, exposure_ev="auto-key") -> dict:
    suffix = "" if exposure_ev == "auto-key" else f"-exp{exposure_ev:g}"
    return {
        "schema": "bs.shot.v1",
        "id": f"proof-{style}-mcu-{movement}{suffix}",
        "exposure_ev": exposure_ev,
        "style": style,
        "shot_size": "MCU",
        "movement": movement,
        "frames": frames,
        "resolution": [640, 360],
        "samples": 16,
        # The framed part comes from cameras.json framed_fraction (MCU 0.42 of the subject height, from the head top down),
        # not the whole body. Proofs before 2026-11-29 hard-coded a 0.7 m region here.
        "subject": {"height_m": 1.8},
        "write_masks": True,   # also write mask_NNNN.png so the head top can be measured from pixels
        "backdrop": {"distance_m": 4.0, "colour": [0.18, 0.18, 0.18]},
        "world": {"colour": [0.01, 0.01, 0.01], "strength": 1.0},
        "ground": {"colour": [0.12, 0.12, 0.12]},
    }


def next_version(parent: Path, base: str, suffix: str = "") -> int:
    pattern = re.compile(rf"^{re.escape(base)}_v(\d{{3}}){re.escape(suffix)}$")
    versions = [int(m.group(1)) for p in parent.iterdir() if (m := pattern.match(p.name))] if parent.exists() else []
    return max(versions, default=0) + 1


def render(spec: dict) -> Path:
    PROOF_DIR.mkdir(parents=True, exist_ok=True)
    (PROOF_DIR / "shots").mkdir(exist_ok=True)
    version = next_version(PROOF_DIR, spec["id"])
    out = PROOF_DIR / f"{spec['id']}_v{version:03d}"
    shot_path = PROOF_DIR / "shots" / f"{spec['id']}_v{version:03d}.json"
    shot_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    cmd = [str(BLENDER), "--factory-startup", "-b", "--python", str(APPLY), "--", "--shot", str(shot_path), "--out", str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S)
    if proc.returncode != 0 or "STAGE_APPLY_OK" not in proc.stdout:
        raise SystemExit(f"stage_apply failed for {spec['id']}:\n{proc.stdout[-2500:]}\n{proc.stderr[-1500:]}")
    return out


def measure(out: Path) -> dict:
    report = json.loads((out / "stage_report.json").read_text(encoding="utf-8"))
    frames = []
    for row in report["frames"]:
        img = imgstats.load_rgb(out / row["file"])
        s = imgstats.stats(img)
        s.update({"file": row["file"], "not_black": imgstats.not_black(s),
                  "measured_fill": row["measured_fill"], "expected_fill": row["expected_fill"],
                  "measured_headroom_frac": row["measured_headroom_frac"],
                  "mesh_top_headroom_frac": row.get("mesh_top_headroom_frac")})
        if row.get("mask_file"):
            sil = imgstats.silhouette_extent(imgstats.load_rgb(out / row["mask_file"]))
            s["mask_file"] = row["mask_file"]
            s["pixel_headroom_frac"] = sil["top_frac"]
            s["pixel_silhouette"] = sil
        frames.append((s, img))
    return {"out": str(out), "report": report, "frames": frames}


def main() -> int:
    results = {}
    for style in STYLES:
        results[(style, "static")] = measure(render(shot_spec(style, "static", 1)))
        results[(style, "dolly-in")] = measure(render(shot_spec(style, "dolly-in", 3)))
        # evidence for the exposure finding: the same static shot with no exposure compensation (raw Blender units)
        results[(style, "static-exp0")] = measure(render(shot_spec(style, "static", 1, exposure_ev=0)))

    cine = results[("cinematic-realistic", "static")]["frames"][0]
    noir = results[("noir-low-key", "static")]["frames"][0]
    looks = imgstats.differ(cine[0], noir[0], cine[1], noir[1])
    cine0 = results[("cinematic-realistic", "static-exp0")]["frames"][0]
    noir0 = results[("noir-low-key", "static-exp0")]["frames"][0]
    looks_raw = imgstats.differ(cine0[0], noir0[0], cine0[1], noir0[1])

    dolly = {}
    for style in STYLES:
        frames = results[(style, "dolly-in")]["frames"]
        diffs = [float(np.abs(imgstats.luma(frames[i][1]) - imgstats.luma(frames[i + 1][1])).mean()) for i in range(len(frames) - 1)]
        fills = [f[0]["measured_fill"] for f in frames]
        dolly[style] = {"fills": fills, "fill_increases": all(a < b for a, b in zip(fills, fills[1:])),
                        "mean_abs_diff_between_frames": diffs, "frames_differ": all(d > 0.005 for d in diffs)}

    summary = {
        "schema": "bs.stage-proof.v1",
        "thresholds": {
            "not_black": f"mean luma > {imgstats.NOT_BLACK_MEAN_MIN} and p99 > {imgstats.NOT_BLACK_P99_MIN}",
            "looks_differ": f"at least {imgstats.DIFFER_NEEDED} of 3: |d mean luma| >= {imgstats.DIFFER_MEAN_LUMA}, |d dark fraction| >= {imgstats.DIFFER_DARK_FRAC}, |d contrast p95-p5| >= {imgstats.DIFFER_CONTRAST}",
            "dolly_frames_differ": "mean abs luma difference between consecutive frames > 0.005",
        },
        "looks_comparison_static_mcu": looks,
        "looks_comparison_static_mcu_exposure_0": looks_raw,
        "dolly": dolly,
        "all_frames_not_black": all(f[0]["not_black"] for r in results.values() for f in r["frames"]),
        "shots": {},
    }
    for (style, movement), r in results.items():
        rep = r["report"]
        summary["shots"][f"{style}/{movement}"] = {
            "folder": r["out"], "render_engine": rep["render_engine"], "view_transform": rep["view_transform"],
            "exposure_ev_applied": rep["exposure"]["applied_ev"], "exposure_mode": rep["exposure"]["mode"],
            "lens_mm": rep["camera"]["lens_mm"], "camera_distance_m": rep["camera"]["distance_m"],
            "rig": rep["lighting"]["rig"], "key_to_fill_stops": rep["lighting"]["ratio"]["stops"],
            "sources": rep["sources"], "warnings": rep["warnings"],
            "frames": [{k: v for k, v in s.items()} for s, _ in r["frames"]],
        }
    version = next_version(PROOF_DIR, "proof-report", ".json")
    path = PROOF_DIR / f"proof-report_v{version:03d}.json"
    path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"report: {path}")
    for key, shot in summary["shots"].items():
        for f in shot["frames"]:
            print(f"{key:36s} {f['file']}  mean_luma={f['mean_luma']:.4f} p5={f['p5']:.3f} p95={f['p95']:.3f} "
                  f"dark={f['dark_frac']:.3f} clipped={f['clipped_frac']:.4f} warmth_r/b={f['warmth_r_over_b']:.2f} "
                  f"fill={f['measured_fill']:.4f}/{f['expected_fill']:.4f} not_black={f['not_black']}")
    print("looks differ (auto-key):", json.dumps(looks))
    print("looks differ (exposure 0):", json.dumps(looks_raw))
    print("dolly:", json.dumps(dolly))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
