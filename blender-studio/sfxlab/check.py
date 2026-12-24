"""Metrics for one sound file. Measures, judges nothing: the owner's ear decides."""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

import numpy as np

from . import common

SILENCE_DBFS = -60.0
SILENCE_WINDOW_S = 0.010
CLIP_LEVEL = 0.9995


def _db(x: float):
    return None if x <= 0 else round(20.0 * float(np.log10(x)), 2)


def integrated_loudness(path) -> dict:
    """Integrated loudness from ffmpeg's ebur128 filter. Needs 0.4 s or more to be meaningful."""
    try:
        r = common.run_ffmpeg(["-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"], timeout=120)
    except common.SfxError as e:
        return {"lufs": None, "error": str(e)}
    text = r.stderr.decode("utf-8", "replace")
    summary = text[text.rfind("Summary:"):] if "Summary:" in text else ""
    m = re.search(r"\bI:\s*(-?\d+(?:\.\d+)?)\s*LUFS", summary)
    tp = re.search(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", summary)
    return {
        "lufs": float(m.group(1)) if m else None,
        "true_peak_dbfs": float(tp.group(1)) if tp else None,
    }


def analyse(path, with_loudness: bool = True) -> dict:
    path = Path(path)
    if not path.exists():
        raise common.SfxError(f"{path} not found")
    try:
        data, sr = common.read_wav(path)
        source = "wav"
    except Exception:  # not a plain PCM WAV: let ffmpeg decode it to one
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "d.wav"
            r = common.run_ffmpeg(["-i", str(path), "-c:a", "pcm_s16le", str(tmp)])
            if r.returncode != 0 or not tmp.exists():
                raise common.SfxError("cannot decode " + str(path))
            data, sr = common.read_wav(tmp)
        source = "ffmpeg-decoded"
    n, ch = data.shape
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    rms = float(np.sqrt(np.mean(data ** 2))) if data.size else 0.0
    win = max(1, int(sr * SILENCE_WINDOW_S))
    mono = data.mean(axis=1) if ch > 1 else data[:, 0]
    nwin = n // win
    if nwin:
        w = mono[: nwin * win].reshape(nwin, win)
        wrms = np.sqrt(np.mean(w ** 2, axis=1))
        silent = float(np.mean(wrms < 10 ** (SILENCE_DBFS / 20.0)))
    else:
        silent = 1.0 if peak == 0 else 0.0
    out = {
        "file": str(path),
        "decoded_by": source,
        "duration_s": round(n / sr, 4) if sr else 0.0,
        "sample_rate": sr,
        "channels": ch,
        "peak_dbfs": _db(peak),
        "rms_dbfs": _db(rms),
        "clipped_samples": int(np.sum(np.abs(data) >= CLIP_LEVEL)),
        "dc_offset": round(float(np.max(np.abs(data.mean(axis=0)))), 6) if data.size else 0.0,
        "silence_fraction": round(silent, 4),
        "silence_rule": f"share of {int(SILENCE_WINDOW_S * 1000)} ms windows with RMS below {SILENCE_DBFS:.0f} dBFS",
    }
    if with_loudness:
        out["loudness"] = integrated_loudness(path)
    out["note"] = ("Metrics only. A clean result means no fault was found, not that it sounds good. "
                   "Claude cannot hear; the owner's ear decides.")
    return out
