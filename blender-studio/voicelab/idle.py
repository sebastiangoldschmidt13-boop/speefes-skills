"""Seeded idle micro-motion (bfs.idle.v1).

  breath          0..1, a slow sine near 0.25 Hz plus a little noise. 0.5 is rest.
  head_yaw_deg    smooth band-limited noise, peak 2.0 degrees (hard limit 2.5).
  head_pitch_deg  same, peak 1.5 degrees.
  blinks          frame numbers where a blink starts. A blink holds the eyes
                  closed for 2 frames at 24 fps (scale with fps), every 3 to 5 s.

Same seed, seconds and fps give the same file, byte for byte.
"""

import json
import os

import numpy as np

from . import IDLE_SCHEMA

BREATH_HZ = 0.25
BREATH_NOISE = 0.03
YAW_PEAK_DEG = 2.0
PITCH_PEAK_DEG = 1.5
HEAD_LIMIT_DEG = 2.5
HEAD_CUTOFF_HZ = 0.5
BLINK_MIN_S = 3.0
BLINK_MAX_S = 5.0
BLINK_FIRST_MIN_S = 1.0
BLINK_FIRST_MAX_S = 3.0
BLINK_CLOSED_FRAMES_AT_24 = 2


def blink_closed_frames(fps):
    return max(1, int(round(BLINK_CLOSED_FRAMES_AT_24 * fps / 24.0)))


def _band_limited(rng, n, fps, peak):
    if n < 4:
        return np.zeros(n)
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, d=1.0 / fps)
    spec *= 1.0 / (1.0 + (freqs / HEAD_CUTOFF_HZ) ** 4)   # smooth low-pass
    spec[0] = 0.0                                          # no drift offset
    x = np.fft.irfft(spec, n=n)
    m = float(np.max(np.abs(x)))
    if m < 1e-12:
        return np.zeros(n)
    return x / m * peak


def idle_curves(seconds, fps=24, seed=1):
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    if fps <= 0:
        raise ValueError("fps must be positive")
    n = max(1, int(round(seconds * fps)))
    rng = np.random.default_rng(int(seed))
    t = np.arange(n) / float(fps)

    phase = rng.uniform(0.0, 2.0 * np.pi)
    breath = 0.5 + 0.45 * np.sin(2.0 * np.pi * BREATH_HZ * t + phase)
    breath = breath + BREATH_NOISE * rng.standard_normal(n)
    breath = np.clip(breath, 0.0, 1.0)

    yaw = np.clip(_band_limited(rng, n, fps, YAW_PEAK_DEG), -HEAD_LIMIT_DEG, HEAD_LIMIT_DEG)
    pitch = np.clip(_band_limited(rng, n, fps, PITCH_PEAK_DEG), -HEAD_LIMIT_DEG, HEAD_LIMIT_DEG)

    blinks = []
    closed = blink_closed_frames(fps)
    when = rng.uniform(BLINK_FIRST_MIN_S, BLINK_FIRST_MAX_S)
    while True:
        frame = int(round(when * fps))
        if frame + closed > n:
            break
        blinks.append(frame)
        when += rng.uniform(BLINK_MIN_S, BLINK_MAX_S)

    return {
        "schema": IDLE_SCHEMA,
        "fps": int(fps),
        "frames": n,
        "breath": [round(float(v), 4) for v in breath],
        "head_yaw_deg": [round(float(v), 4) for v in yaw],
        "head_pitch_deg": [round(float(v), 4) for v in pitch],
        "blinks": blinks,
        "seed": int(seed),
    }


def write_curve(curve, out_path):
    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(curve, fh, indent=1)
        fh.write("\n")
    return out_path
