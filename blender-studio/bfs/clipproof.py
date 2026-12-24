"""Render proof stills of every clip on a base character and measure how much the picture changes.

    python -m bfs.clipproof [--blend library\\characters\\CHR-001_blocky-base_v004.blend] [--clips data\\animations]
                            [--out renders\\proof\\clips] [--version 1] [--only id,id] [--timeout 600]

For each clip it runs bfs\\blender\\apply_clip.py headless (never saves a .blend), which writes 12 stills at 640x360
into <out>\\<id>_vNNN\\ (frame 0, the middle frame, the last frame and nine more spread between), then measures, with
numpy and PIL, the mean absolute pixel difference between the first and the middle still, between the first and the
last, and the largest difference between the first and any of the 12 (the middle of an oscillating clip can sit near rest). It judges nothing: the numbers only say how much of the picture moved. Writes <out>\\proof-clips_vNNN.json.
A folder that already holds stills is never reused: the run stops for it (pass --version with the next number).
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

from . import clips, paths

DEFAULT_BLEND = "library/characters/CHR-001_blocky-base_v004.blend"
CHANGED_LEVEL = 8     # a pixel counts as changed when any channel differs by more than this (0..255)


def load(path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"), dtype=np.float64)


def diff_stats(a_path, b_path) -> dict:
    a, b = load(a_path), load(b_path)
    d = np.abs(a - b)
    return {
        "mean_abs_diff_0_255": round(float(d.mean()), 4),
        "changed_pixels_pct": round(float((d.max(axis=2) > CHANGED_LEVEL).mean() * 100.0), 3),
    }


def run_clip(blend, clip_path, out_dir, timeout, minimal=1.0, count=12) -> dict:
    exe = paths.blender_exe()
    script = Path(__file__).resolve().parent / "blender" / "apply_clip.py"
    cmd = [str(exe), "-b", "--factory-startup", "-noaudio", "--python", str(script), "--",
           "--blend", str(blend), "--clip", str(clip_path), "--minimal", str(minimal),
           "--render-dir", str(out_dir), "--render-count", str(count), "--size", "640x360"]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    return {"returncode": proc.returncode, "seconds": round(time.time() - t0, 1),
            "stdout_tail": proc.stdout[-600:], "stderr_tail": proc.stderr[-600:]}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    def opt(name, default):
        return argv[argv.index(name) + 1] if name in argv else default

    root = paths.repo_root()
    blend = root / opt("--blend", DEFAULT_BLEND)
    clips_dir = root / opt("--clips", "data/animations")
    out_root = root / opt("--out", "renders/proof/clips")
    version = int(opt("--version", "1"))
    only = set(opt("--only", "").split(",")) - {""}
    timeout = int(opt("--timeout", "600"))
    rows = []
    for path in sorted(clips_dir.glob("*.json")):
        clip = clips.load_clip(path)
        if only and clip["id"] not in only:
            continue
        out_dir = out_root / f"{clip['id']}_v{version:03d}"
        if out_dir.exists() and any(out_dir.glob("frame_*.png")):
            raise SystemExit(f"{out_dir} already holds stills; pass --version with the next number")
        res = run_clip(blend, path, out_dir, timeout)
        if res["returncode"] != 0:
            raise SystemExit(f"blender failed for {clip['id']}:\n{res['stdout_tail']}\n{res['stderr_tail']}")
        last = clips.frame_count(clip)
        mid = last // 2
        first = out_dir / "frame_0000.png"
        mid_png = out_dir / f"frame_{mid:04d}.png"
        end_png = out_dir / f"frame_{last:04d}.png"
        row = {"id": clip["id"], "loop": clip["loop"], "last_frame": last, "mid_frame": mid,
               "stills": len(list(out_dir.glob("frame_*.png"))), "folder": str(out_dir),
               "blender_seconds": res["seconds"],
               "start_vs_mid": diff_stats(first, mid_png), "start_vs_end": diff_stats(first, end_png)}
        per_still = {p.name: diff_stats(first, p)["mean_abs_diff_0_255"] for p in sorted(out_dir.glob("frame_*.png"))}
        row["largest_start_vs_any_still"] = {"still": max(per_still, key=per_still.get), "mean_abs_diff_0_255": max(per_still.values())}
        report = json.loads((out_dir / "render_report.json").read_text(encoding="utf-8"))
        row["max_vertex_shift_start_to_mid_m"] = report.get("max_vertex_shift_start_to_mid_m")
        row["skipped_bones"] = report.get("skipped")
        rows.append(row)
        print(f"{clip['id']:18} stills={row['stills']:2}  mean|d| start-mid={row['start_vs_mid']['mean_abs_diff_0_255']:8.4f}"
              f"  changed%={row['start_vs_mid']['changed_pixels_pct']:7.3f}  start-end={row['start_vs_end']['mean_abs_diff_0_255']:8.4f}  max-any={row['largest_start_vs_any_still']['mean_abs_diff_0_255']:8.4f}  vertex shift={row['max_vertex_shift_start_to_mid_m']} m")
    summary = out_root / f"proof-clips_v{version:03d}.json"
    if summary.exists():
        raise SystemExit(f"{summary} already exists (never overwritten)")
    summary.write_text(json.dumps({"schema": "bs.clip-proof.v1", "blend": str(blend), "size": "640x360",
                                   "changed_level": CHANGED_LEVEL, "clips": rows}, indent=2), encoding="utf-8")
    print("wrote", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
