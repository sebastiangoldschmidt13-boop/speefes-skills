"""More feeling for a spoken line: its own melody is made larger until it moves as much as the real speaker does. Pitch-synchronous overlap-add, so the
sound of the voice and the length stay. Loud syllables get a little louder, soft ones a little softer."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import numpy as np


def melody(x, sr):
    """Pitch every 10 ms in Hz, 0 where there is none, octave slips and single odd frames taken out."""
    import librosa
    y = librosa.resample(np.asarray(x, np.float32), orig_sr=sr, target_sr=16000); f, v, _ = librosa.pyin(y, fmin=55, fmax=300, sr=16000, frame_length=1024, hop_length=160); f = np.where(v, np.nan_to_num(f), 0.); on = f > 0
    if on.sum() < 12: return np.zeros(len(f)), 0.
    m = float(np.exp(np.median(np.log(f[on])))); s = np.zeros(len(f)); s[on] = 12 * np.log2(f[on] / m); s = np.where(s > 8.5, s - 12, np.where(s < -8.5, s + 12, s)); f = np.where(on, m * 2 ** (s / 12), 0); i = 0
    while i < len(f):                                                  # runs under 40 ms are noise
        j = i
        while j < len(f) and (f[j] > 0) == (f[i] > 0): j += 1
        if f[i] > 0 and j - i < 4: f[i:j] = 0
        elif f[i] > 0: a = f[i:j]; p = np.pad(a, 2, 'edge'); f[i:j] = np.median(np.lib.stride_tricks.sliding_window_view(p, 5), 1)
        i = j
    return f, m


def move(f, m):
    s = 12 * np.log2(f[f > 0] / m) if (f > 0).any() else np.zeros(1); return float(s.std())


def marks(x, sr, f):
    """One mark per period in voiced parts (on the strongest peak), every 5 ms elsewhere: (sample, period, voiced)."""
    M = []; t = 0; n = len(x); hop = sr // 100; last = False
    while t < n:
        q = f[min(len(f) - 1, t // hop)] if len(f) else 0
        if q <= 0: M.append((t, sr // 200, False)); t += sr // 200; last = False; continue
        p = sr / q
        if not last: a, b = t, min(n, int(t + p)); c = a + int(np.argmax(np.abs(x[a:b]))) if b > a else a; sign = 1. if x[min(c, n - 1)] >= 0 else -1.; last = True
        else: a, b = max(0, int(M[-1][0] + .8 * p)), min(n, int(M[-1][0] + 1.2 * p) + 1); c = a + int(np.argmax(x[a:b] * sign)) if b > a else n
        if M and c <= M[-1][0]: c = M[-1][0] + int(p)
        if c >= n: break
        M.append((c, int(p), True)); t = c + int(p * .8)
    return M


def lift(x, sr, want=2.5, most=2.2, up=0.):
    """x with its melody stretched to a movement of `want` semitones (never more than `most` times), `up` semitones higher on the peaks."""
    x = np.asarray(x, float); f, m = melody(x, sr)
    if not m: return x, 1.
    k = float(np.clip(want / max(move(f, m), .3), 1., most)); hop = sr // 100; on = f > 0; s = np.zeros(len(f)); s[on] = 12 * np.log2(f[on] / m); g = np.clip((k - 1) * s, -4., 5.5) + up * np.clip(s / 3, 0, 1); idx = np.arange(len(f))
    if on.any(): g = np.interp(idx, idx[on], g[on])
    w = np.hanning(9); w /= w.sum(); g = np.convolve(np.pad(g, 4, 'edge'), w, 'valid'); M = marks(x, sr, f); y = np.zeros(len(x) + sr); W = np.zeros(len(x) + sr); P = np.array([a for a, _, _ in M]); t = float(M[0][0])
    while t < len(x):
        i = int(np.clip(np.searchsorted(P, t), 0, len(P) - 1)); i = i - 1 if i and abs(P[i - 1] - t) < abs(P[i] - t) else i; c, p, v = M[i]; r = 2 ** (g[min(len(g) - 1, int(t) // hop)] / 12) if v else 1.; h = p; a, b = max(0, c - h), min(len(x), c + h + 1); win = np.hanning(2 * h + 3)[1:-1][a - c + h:b - c + h]; o = int(round(t)) + a - c
        if o >= 0: y[o:o + b - a] += x[a:b] * win; W[o:o + b - a] += win
        t += p / r
    y = (y / np.maximum(W, .35))[:len(x)]; e = np.sqrt(np.convolve(y ** 2, np.ones(hop * 4) / (hop * 4), 'same')) + 1e-6; ref = np.percentile(e, 80); d = np.clip(20 * np.log10(e / ref), -24, 6); q = np.where(d > -18, d * .18, 0.); q = np.convolve(q, np.ones(hop * 3) / (hop * 3), 'same'); y = y * 10 ** (np.clip(q, -3, 2) / 20)
    return y * (np.abs(x).max() / max(np.abs(y).max(), 1e-9)), k
