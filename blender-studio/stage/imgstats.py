"""Measure rendered frames with numpy. These numbers catch measurable faults (black frame, clipped frame,
two looks that are not actually different). They do not judge whether a frame looks good: that is the owner's eye.

Luma here is display-referred: Rec. 709 weights (0.2126, 0.7152, 0.0722) applied to the 8-bit sRGB-encoded PNG
values scaled to 0..1. It is not scene-linear light.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722])

# Thresholds fixed BEFORE the proof renders were looked at (see Stage\Lighting-Rules.md).
NOT_BLACK_MEAN_MIN = 0.02
NOT_BLACK_P99_MIN = 0.15
DIFFER_MEAN_LUMA = 0.03
DIFFER_DARK_FRAC = 0.05
DIFFER_CONTRAST = 0.05
DIFFER_NEEDED = 2  # of the three metrics above
DARK_LEVEL = 0.05
CLIP_LEVEL = 0.98


def load_rgb(path) -> np.ndarray:
    """PNG as float array (H, W, 3) in 0..1."""
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"), dtype=np.float64) / 255.0


def luma(img: np.ndarray) -> np.ndarray:
    return img @ LUMA_WEIGHTS


def stats(img: np.ndarray) -> dict:
    y = luma(img)
    p5, p50, p95, p99 = (float(v) for v in np.percentile(y, [5, 50, 95, 99]))
    mean_rgb = img.reshape(-1, 3).mean(axis=0)
    return {
        "width": int(img.shape[1]), "height": int(img.shape[0]),
        "mean_luma": float(y.mean()), "p5": p5, "p50": p50, "p95": p95, "p99": p99, "max": float(y.max()),
        "contrast_p95_p5": p95 - p5, "std": float(y.std()),
        "dark_frac": float((y < DARK_LEVEL).mean()), "clipped_frac": float((y > CLIP_LEVEL).mean()),
        "mean_rgb": [float(c) for c in mean_rgb],
        "warmth_r_over_b": float(mean_rgb[0] / max(mean_rgb[2], 1e-6)),
    }


MASK_LEVEL = 0.5


def silhouette_extent(mask_img: np.ndarray, level: float = MASK_LEVEL) -> dict:
    """Where the subject sits in a white-on-black mask frame (stage_apply `write_masks`), as fractions of the frame.

    A pixel is subject when its luma is above `level`. `top_frac` is the first subject row divided by the frame
    height: the head top's distance from the top edge as a fraction of the frame height (one row is 1/height of a
    frame, 0.0028 at 360 rows). Returns None values when no pixel passes.
    """
    h, w = mask_img.shape[:2]
    inside = luma(mask_img) > level
    rows = np.flatnonzero(inside.any(axis=1))
    cols = np.flatnonzero(inside.any(axis=0))
    if rows.size == 0:
        return {"top_frac": None, "bottom_frac": None, "left_frac": None, "right_frac": None, "coverage": 0.0,
                "top_row": None, "height_px": h}
    return {"top_frac": float(rows[0] / h), "bottom_frac": float((rows[-1] + 1) / h),
            "left_frac": float(cols[0] / w), "right_frac": float((cols[-1] + 1) / w),
            "coverage": float(inside.mean()), "top_row": int(rows[0]), "height_px": int(h)}


def not_black(s: dict) -> bool:
    return s["mean_luma"] > NOT_BLACK_MEAN_MIN and s["p99"] > NOT_BLACK_P99_MIN


def differ(a: dict, b: dict, img_a: np.ndarray | None = None, img_b: np.ndarray | None = None) -> dict:
    """Do two looks differ measurably? Passes when at least DIFFER_NEEDED of three metrics move by their threshold."""
    d_mean = abs(a["mean_luma"] - b["mean_luma"])
    d_dark = abs(a["dark_frac"] - b["dark_frac"])
    d_con = abs(a["contrast_p95_p5"] - b["contrast_p95_p5"])
    passed = [d_mean >= DIFFER_MEAN_LUMA, d_dark >= DIFFER_DARK_FRAC, d_con >= DIFFER_CONTRAST]
    out = {
        "delta_mean_luma": d_mean, "delta_dark_frac": d_dark, "delta_contrast": d_con,
        "metrics_passed": int(sum(passed)), "metrics_needed": DIFFER_NEEDED,
        "differ": sum(passed) >= DIFFER_NEEDED,
    }
    if img_a is not None and img_b is not None and img_a.shape == img_b.shape:
        out["mean_abs_pixel_diff"] = float(np.abs(luma(img_a) - luma(img_b)).mean())
    return out
