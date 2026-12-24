"""Render one MCU frame of each real library character with cinematic-realistic: `python -m stage.proof_characters`.

Writes renders\\proof\\proof-cinematic-realistic-mcu-static-<chr-id>_v<NNN>\\ and proof-characters_v<NNN>.json.
Reuses stage.proof for rendering and versioning. Numbers only; no verdict on the look.
"""

from __future__ import annotations

import json
import sys

from stage import imgstats
from stage import proof

CHARACTERS = ("CHR-001_blocky-base_v001", "CHR-003_stylized-base_v001")


def main() -> int:
    rows = {}
    for name in CHARACTERS:
        spec = proof.shot_spec("cinematic-realistic", "static", 1)
        spec["id"] = f"proof-cinematic-realistic-mcu-static-{name[:7].lower()}"
        spec["subject"]["blend"] = str(proof.REPO_ROOT / "library" / "characters" / f"{name}.blend")
        spec["subject"].pop("height_m", None)   # a real character: frame its measured height, not an assumed 1.8 m
        out = proof.render(spec)
        m = proof.measure(out)
        s, _ = m["frames"][0]
        rep = m["report"]
        rows[name] = {"folder": str(out), "frame": str(out / s["file"]), "subject_height_m": rep["subject"]["height_m"],
                      "warnings": rep["warnings"], "stats": {k: v for k, v in s.items()}}
        print(f"{name}: {out / s['file']}  mean_luma={s['mean_luma']:.4f} p5={s['p5']:.3f} p95={s['p95']:.3f} "
              f"dark={s['dark_frac']:.3f} clipped={s['clipped_frac']:.4f} fill={s['measured_fill']:.4f} not_black={s['not_black']}")
        print(f"    headroom: plane={s['measured_headroom_frac']:.4f} mesh={s['mesh_top_headroom_frac']:.4f} "
              f"pixels={s['pixel_headroom_frac']:.4f} (band 0.08-0.14)  front_depth_m={rep['subject']['front_depth_m']:.4f}")
    version = proof.next_version(proof.PROOF_DIR, "proof-characters", ".json")
    path = proof.PROOF_DIR / f"proof-characters_v{version:03d}.json"
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print("report:", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
