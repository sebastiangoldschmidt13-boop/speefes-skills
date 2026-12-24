"""Render one final-quality 1280x720 MCU frame of a library character: `python -m stage.proof_quality [CHR file stem]`.

Writes renders\\proof\\quality-final_v<NNN>\\ (new version each run, never an overwrite) and
renders\\proof\\quality-final_v<NNN>.json with render time and luma numbers. Default character: CHR-001 v003
(v005 once it exists, per the orchestrator's brief).
"""

from __future__ import annotations

import json
import sys
import time

from stage import proof

CHARACTERS = proof.REPO_ROOT / "library" / "characters"


def pick_default() -> str:
    for stem in ("CHR-001_blocky-base_v005", "CHR-001_blocky-base_v003"):
        if (CHARACTERS / f"{stem}.blend").is_file():
            return stem
    raise SystemExit("neither CHR-001 v005 nor v003 exists")


def main(argv) -> int:
    stem = argv[1] if len(argv) > 1 else pick_default()
    version = proof.next_version(proof.PROOF_DIR, "quality-final")
    shot_id = "quality-final"
    spec = proof.shot_spec("cinematic-realistic", "static", 1)
    spec.update({"id": shot_id, "quality": "final", "resolution": [1280, 720]})
    spec.pop("samples", None)   # the quality preset decides the sample count
    spec["subject"]["blend"] = str(CHARACTERS / f"{stem}.blend")
    out = proof.PROOF_DIR / f"{shot_id}_v{version:03d}"
    (proof.PROOF_DIR / "shots").mkdir(parents=True, exist_ok=True)
    shot_path = proof.PROOF_DIR / "shots" / f"{shot_id}_v{version:03d}.json"
    shot_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    import subprocess
    t0 = time.time()
    cmd = [str(proof.BLENDER), "--factory-startup", "-b", "--python", str(proof.APPLY), "--", "--shot", str(shot_path), "--out", str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1500)
    wall = time.time() - t0
    if proc.returncode != 0 or "STAGE_APPLY_OK" not in proc.stdout:
        raise SystemExit(proc.stdout[-2500:] + proc.stderr[-1500:])
    m = proof.measure(out)
    stats, _ = m["frames"][0]
    rep = m["report"]
    row = rep["frames"][0]
    result = {
        "character": stem, "folder": str(out), "frame": str(out / stats["file"]), "resolution": rep["resolution"],
        "quality": rep["quality"], "render_seconds_frame": row["render_seconds"], "blender_total_seconds": rep["total_seconds"],
        "wall_seconds_with_startup": round(wall, 2), "settings_applied": rep["settings_applied"],
        "settings_skipped": rep["settings_skipped"], "warnings": rep["warnings"],
        "measured_fill": row["measured_fill"], "stats": stats,
    }
    path = proof.PROOF_DIR / f"{shot_id}_v{version:03d}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("settings_applied",)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
