"""WAV to a mouth curve (bfs.anim-curve.v1).

Method, all plain numpy:
  1. Mix to mono, cut into one analysis window per animation frame (Hann window,
     two frames long, centred on the frame).
  2. RMS of each window, in dB.
  3. Threshold relative to the loud end of the file (top = 95th percentile of the
     frames above an absolute floor), then map threshold..top to 0..1.
  4. Attack and release smoothing (fast open, slower close), then a small gate
     so frames under GATE are exactly 0.
  5. `round`: low spectral centroid in frames that have energy. Rounded vowels
     (oo, oh) keep their energy low in the spectrum; open vowels (aa) and
     fricatives sit higher.

This is an amplitude envelope. It is not phoneme-accurate lip-sync.
"""

import json
import os

import numpy as np

from . import MOUTH_SCHEMA

ABS_FLOOR_DB = -60.0      # below this a frame is treated as silence
RANGE_DB = 24.0           # dynamic range mapped to 0..1 below the loud end
ATTACK = 0.75             # smoothing weight on a rising frame (higher = faster open)
RELEASE = 0.45            # smoothing weight on a falling frame (higher = faster close)
GATE = 0.08               # values under this become exactly 0
OPEN_THRESHOLD = 0.1      # a frame counts as "open" above this
CENTROID_ROUND_HZ = 600.0   # at or below: fully round
CENTROID_FLAT_HZ = 1800.0   # at or above: not round


def read_wav_mono(path):
    """Return (samples float64 in -1..1, sample_rate). Needs a PCM or float WAV."""
    import soundfile as sf
    data, rate = sf.read(path, dtype="float64", always_2d=True)
    return data.mean(axis=1), int(rate)


def _frame_windows(x, rate, fps):
    """Return (n_frames, window matrix) with one 2-frame Hann window per frame."""
    hop = rate / float(fps)
    n_frames = max(1, int(np.ceil(len(x) / hop)))
    win_len = max(8, int(round(2 * hop)))
    window = np.hanning(win_len)
    pad = win_len // 2
    xp = np.concatenate([np.zeros(pad), x, np.zeros(win_len)])
    mat = np.zeros((n_frames, win_len))
    for i in range(n_frames):
        start = int(round(i * hop))  # window starts `pad` early because of the padding
        seg = xp[start:start + win_len]
        mat[i, :len(seg)] = seg * window[:len(seg)]
    return n_frames, mat, window


def analyse(x, rate, fps=24):
    """Return (jaw_open, round) as lists of floats, one per frame."""
    n_frames, mat, window = _frame_windows(x, rate, fps)
    norm = max(float(np.sqrt(np.mean(window ** 2))), 1e-9)
    rms = np.sqrt(np.mean(mat ** 2, axis=1)) / norm
    db = 20.0 * np.log10(rms + 1e-12)

    live = db > ABS_FLOOR_DB
    if not live.any():
        return [0.0] * n_frames, [0.0] * n_frames
    top = float(np.percentile(db[live], 95))
    lo = top - RANGE_DB
    env = np.clip((db - lo) / (top - lo), 0.0, 1.0)
    env[~live] = 0.0

    sm = np.zeros(n_frames)
    prev = 0.0
    for i in range(n_frames):
        a = ATTACK if env[i] > prev else RELEASE
        prev = prev + a * (env[i] - prev)
        sm[i] = prev
    sm[sm < GATE] = 0.0
    jaw = np.clip(sm, 0.0, 1.0)

    # round: spectral centroid per frame, only where there is energy
    nfft = 1
    while nfft < mat.shape[1] * 2:
        nfft *= 2
    spec = np.abs(np.fft.rfft(mat, n=nfft, axis=1))
    freqs = np.fft.rfftfreq(nfft, d=1.0 / rate)
    total = spec.sum(axis=1)
    centroid = np.where(total > 1e-12, (spec * freqs).sum(axis=1) / np.maximum(total, 1e-12), 0.0)
    lowness = np.clip((CENTROID_FLAT_HZ - centroid) / (CENTROID_FLAT_HZ - CENTROID_ROUND_HZ), 0.0, 1.0)
    rnd = np.where(jaw > OPEN_THRESHOLD, lowness, 0.0)
    # light smoothing so the lips do not flicker; stays 0 where the mouth is shut
    sr = np.zeros(n_frames)
    prev = 0.0
    for i in range(n_frames):
        prev = prev + 0.6 * (rnd[i] - prev)
        sr[i] = prev
    sr[jaw <= OPEN_THRESHOLD] = 0.0
    sr[sr < GATE] = 0.0
    return [round(float(v), 4) for v in jaw], [round(float(v), 4) for v in np.clip(sr, 0, 1)]


def mouth_curve(wav_path, fps=24, backend="sapi"):
    x, rate = read_wav_mono(wav_path)
    jaw, rnd = analyse(x, rate, fps)
    return {
        "schema": MOUTH_SCHEMA,
        "fps": int(fps),
        "frames": len(jaw),
        "duration_s": round(len(x) / float(rate), 4),
        "jaw_open": jaw,
        "round": rnd,
        "source": os.path.basename(wav_path),
        "backend": backend,
    }


def write_curve(curve, out_path):
    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(curve, fh, indent=1)
        fh.write("\n")
    return out_path


def open_frame_count(curve, threshold=OPEN_THRESHOLD):
    return sum(1 for v in curve["jaw_open"] if v > threshold)
