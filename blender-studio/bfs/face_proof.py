"""Measure a face-rig proof clip (frames from bfs/blender/render_face_proof.py): `python -m bfs.face_proof <proof dir>`.

It reads <dir>/proof_meta.json, the frames <dir>/frame_NNNN.png and the apply_face report (per-frame geometry), and writes
<dir>/measure.json (never over an existing file). It measures; it does not judge whether the face looks good.

Numbers (thresholds fixed BEFORE the proof was looked at):

  region_diff          mean absolute luma difference to frame 1 over the two eye regions (luma 0..1, Rec. 709 weights on the
                       8-bit sRGB values, as stage/imgstats.py). A frame "differs" when this is above DIFF_THRESHOLD (0.01).
  frames_differ        count of frames (frame 1 itself excluded) above the threshold. Split into frames where a lid covers
                       part of an eye (blink frames) and the rest (gaze-only).
  noise_floor          the largest region_diff among frames whose face curves equal frame 1 (the geometry did not move):
                       it must be below the threshold, or the threshold means nothing.
  curve-derived set    frames where the geometry moved by at least MOVE_MIN_M (0.5 mm) or the lid by LID_MIN_M (1 mm) against
                       frame 1; compared with the pixel-derived set (symmetric difference is reported).
  lid_covers           a frame counts as "lid covers the eye" when, in BOTH eye regions, at most DARK_LEFT_FRAC (0.10) of
                       the eye pixels seen in frame 1 are still dark. Eye pixels are those below the midpoint between the
                       5th and 95th luma percentile of the frame 1 region (taken from frame 1 only). The geometric cover
                       fraction of the report (>= 0.99 of the eye height under the lid) is given beside it.
  gaze_shift           for frames with no lid over the eye, the shift of the dark-pixel centroid against frame 1 in pixels,
                       against the shift predicted from the geometry (eye_dx_m * px_per_m); largest absolute error.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722])
DIFF_THRESHOLD = 0.01
DARK_LEFT_FRAC = 0.10
MOVE_MIN_M = 0.0005
LID_MIN_M = 0.001


def load_luma(path) -> np.ndarray:
    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.float64) / 255.0
    return rgb @ LUMA_WEIGHTS


def crop(img: np.ndarray, box: dict) -> np.ndarray:
    return img[max(0, box["y0"]):box["y1"] + 1, max(0, box["x0"]):box["x1"] + 1]


def region_diff(a: np.ndarray, b: np.ndarray, boxes) -> float:
    """Mean absolute luma difference over all pixels of the given boxes (both images the same size)."""
    num, den = 0.0, 0
    for box in boxes:
        ca, cb = crop(a, box), crop(b, box)
        num += float(np.abs(ca - cb).sum())
        den += ca.size
    return num / den if den else 0.0


def dark_threshold(region: np.ndarray) -> float:
    lo, hi = np.percentile(region, [5, 95])
    return float((lo + hi) / 2.0)


def dark_count(region: np.ndarray, thr: float) -> int:
    return int((region < thr).sum())


def dark_centroid_x(region: np.ndarray, thr: float):
    """Darkness-weighted x centroid (pixels, in the region) of the pixels below thr; None when there are none."""
    w = np.clip(thr - region, 0.0, None)
    total = float(w.sum())
    if total <= 0:
        return None
    xs = np.arange(region.shape[1], dtype=np.float64)
    return float((w.sum(axis=0) * xs).sum() / total)


def analyse(proof_dir, report_path, meta_name="proof_meta.json") -> dict:
    proof_dir = Path(proof_dir)
    meta = json.loads((proof_dir / meta_name).read_text(encoding="utf-8"))
    report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    rows = {r["frame"]: r for r in report["per_frame"]}
    start, end = meta["frame_start"], meta["frame_end"]
    boxes = {s: meta["eye_regions_px"][s] for s in ("L", "R")}
    imgs = {f: load_luma(proof_dir / f"frame_{f:04d}.png") for f in range(start, end + 1)}
    first = imgs[start]
    thr = {s: dark_threshold(crop(first, boxes[s])) for s in boxes}
    d1 = {s: dark_count(crop(first, boxes[s]), thr[s]) for s in boxes}
    c1 = {s: dark_centroid_x(crop(first, boxes[s]), thr[s]) for s in boxes}
    r0 = rows[start]

    frames = []
    for f in range(start, end + 1):
        img = imgs[f]
        row = rows[f]
        diff = region_diff(first, img, boxes.values())
        dark = {s: dark_count(crop(img, boxes[s]), thr[s]) for s in boxes}
        left = {s: dark[s] / d1[s] if d1[s] else 0.0 for s in boxes}
        covered_px = all(left[s] <= DARK_LEFT_FRAC for s in boxes)
        cover_frac = {s: row[s]["lid_cover_frac"] for s in boxes}
        moved_geo = any(abs(row[s]["eye_dx_m"] - r0[s]["eye_dx_m"]) >= MOVE_MIN_M or
                        abs(row[s]["eye_dz_m"] - r0[s]["eye_dz_m"]) >= MOVE_MIN_M or
                        abs(row[s]["lid_bottom_z_m"] - r0[s]["lid_bottom_z_m"]) >= LID_MIN_M for s in boxes)
        lid_active = any(cover_frac[s] > 0.0 for s in boxes)
        shift = None
        if not lid_active:
            cs = {s: dark_centroid_x(crop(img, boxes[s]), thr[s]) for s in boxes}
            if all(cs[s] is not None and c1[s] is not None for s in boxes):
                measured = float(np.mean([cs[s] - c1[s] for s in boxes]))
                predicted = float(np.mean([row[s]["eye_dx_m"] - r0[s]["eye_dx_m"] for s in boxes])) * meta["px_per_m_at_face"]
                shift = {"measured_px": round(measured, 3), "predicted_px": round(predicted, 3)}
        frames.append({
            "frame": f, "region_diff": round(diff, 5), "differs": bool(f != start and diff > DIFF_THRESHOLD),
            "dark_left_frac": {s: round(left[s], 4) for s in boxes}, "lid_covers_px": bool(covered_px),
            "geo_cover_frac_min": round(min(cover_frac.values()), 4),
            "geo_cover_ge_099": bool(min(cover_frac.values()) >= 0.99),
            "geometry_moved": bool(f != start and moved_geo), "lid_active": bool(lid_active), "gaze_shift": shift,
        })

    others = [x for x in frames if x["frame"] != start]
    differ = [x["frame"] for x in others if x["differs"]]
    differ_blink = [x["frame"] for x in others if x["differs"] and x["lid_active"]]
    differ_gaze = [x["frame"] for x in others if x["differs"] and not x["lid_active"]]
    geo_set = [x["frame"] for x in others if x["geometry_moved"]]
    unmoved = [x for x in others if not x["geometry_moved"]]
    noise = max((x["region_diff"] for x in unmoved), default=0.0)
    covers_px = [x["frame"] for x in frames if x["lid_covers_px"]]
    covers_geo = [x["frame"] for x in frames if x["geo_cover_ge_099"]]
    errs = [abs(x["gaze_shift"]["measured_px"] - x["gaze_shift"]["predicted_px"]) for x in frames if x["gaze_shift"]]
    peak = max((abs(x["gaze_shift"]["predicted_px"]) for x in frames if x["gaze_shift"]), default=0.0)
    return {
        "schema": "bfs.face-proof-measure.v1",
        "proof_dir": str(proof_dir), "frames": len(frames), "size": meta["size"], "px_per_m_at_face": meta["px_per_m_at_face"],
        "thresholds": {"diff_threshold_mean_luma": DIFF_THRESHOLD, "dark_left_frac": DARK_LEFT_FRAC,
                       "geometry_move_min_m": MOVE_MIN_M, "lid_move_min_m": LID_MIN_M},
        "eye_regions_px": boxes, "dark_threshold_luma": {s: round(thr[s], 4) for s in thr},
        "frames_differ_from_frame_1": len(differ), "frames_differ_list": differ,
        "frames_differ_with_lid_active": len(differ_blink), "frames_differ_gaze_only": len(differ_gaze),
        "curve_derived_moved_frames": len(geo_set), "curve_derived_list": geo_set,
        "pixel_vs_curve_symmetric_difference": sorted(set(differ) ^ set(geo_set)),
        "noise_floor_region_diff_unmoved_frames": round(noise, 6),
        "frames_where_lid_covers_eye_px": len(covers_px), "lid_covers_list_px": covers_px,
        "frames_where_lid_covers_eye_geo_ge_099": len(covers_geo), "lid_covers_list_geo": covers_geo,
        "gaze_shift_frames_measured": len(errs), "gaze_shift_peak_predicted_px": round(peak, 3),
        "gaze_shift_max_abs_error_px": round(max(errs), 3) if errs else None,
        "per_frame": frames,
    }


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m bfs.face_proof", description="measure a face-rig proof clip")
    p.add_argument("proof_dir")
    p.add_argument("--report", required=True, help="the apply_face report JSON (per-frame geometry)")
    p.add_argument("--meta-name", default="proof_meta.json", help="metadata file in the proof dir (default proof_meta.json)")
    p.add_argument("--out", help="default: <proof_dir>/measure.json (never overwritten)")
    a = p.parse_args(argv)
    out = Path(a.out) if a.out else Path(a.proof_dir) / "measure.json"
    if out.exists():
        print(f"{out} already exists; give a new --out", file=sys.stderr)
        return 1
    result = analyse(a.proof_dir, a.report, a.meta_name)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("per_frame",)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
