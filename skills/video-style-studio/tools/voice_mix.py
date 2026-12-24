"""The voice in front: clears up a spoken track, lays game sound, effects and music under it, and measures the result.

  python voice_mix.py VOICE.wav BED.wav OUT.wav       mix two tracks of the same start
  python voice_mix.py --film FILM.mp4 VOICE.wav       measure how far the voice stands above the rest of a finished film

What happens to the voice: rumble out, tone moved towards the average spectrum of speech with extra weight on 2 to 5 kHz (there the words are understood),
sharp s sounds held back, every sentence at the same level, quiet syllables lifted. What happens to the bed: down while somebody speaks, back up between
the lines, and a dip where consonants live. Hits stay hits, but never cover a word."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math, os, shutil, subprocess, sys
import numpy as np
from scipy import signal as S

SR = 48000; LOUD, PEAK = -13., -1.2          # the finished film
OVER = 13.                                    # LU the voice stands above the bed while it speaks
CURVE = {63: 38.6, 80: 43.5, 100: 54.4, 125: 57.7, 160: 56.8, 200: 60.2, 250: 60.3, 315: 59., 400: 62.1, 500: 62.1, 630: 60.5, 800: 56.8, 1000: 53.7, 1250: 53., 1600: 52., 2000: 48.7, 2500: 48.1, 3150: 46.8, 4000: 45.6, 5000: 44.5, 6300: 44.3, 8000: 43.7, 10000: 43.4}  # long-term average speech, Byrne et al. 1994
MORE = {1600: 1., 2000: 2.5, 2500: 3.5, 3150: 4., 4000: 3.5, 5000: 2., 200: -1., 250: -2., 315: -2., 400: -1.5}
db = lambda v: 10 ** (np.asarray(v) / 20)


def two(x): x = np.asarray(x, float); return np.stack([x, x]) if x.ndim == 1 else x


def loudness(x, gate=True):
    """LUFS after ITU-R BS.1770, 48 kHz."""
    x = two(x); y = S.lfilter([1.53512485958697, -2.69169618940638, 1.19839281085285], [1, -1.69065929318241, .73248077421585], x); y = S.lfilter([1, -2, 1], [1, -1.99004745483398, .99007225036621], y); n, h = int(.4 * SR), int(.1 * SR)
    if y.shape[1] < n: y = np.pad(y, ((0, 0), (0, n - y.shape[1])))
    c = np.concatenate([[0], np.cumsum((y ** 2).sum(0))]); i = np.arange(0, y.shape[1] - n + 1, h); p = (c[i + n] - c[i]) / n + 1e-12; L = -.691 + 10 * np.log10(p)
    if not gate: return L
    q = p[L > -70]
    if not len(q): return -70.
    r = -.691 + 10 * np.log10(q.mean()) - 10; q = q[-.691 + 10 * np.log10(q) > r]; return float(-.691 + 10 * np.log10(q.mean()))


def true_peak(x): return 20 * math.log10(max(np.abs(S.resample_poly(two(x), 4, 1, axis=-1)).max(), 1e-9))


def env(x, up, down):
    """Level of x in dB every 5 ms, quick up, slow down (seconds)."""
    n = SR // 200; m = np.sqrt((x[:len(x) // n * n].reshape(-1, n) ** 2).mean(1)) + 1e-7; m = 20 * np.log10(m); a, b = 1 - math.exp(-.005 / up), 1 - math.exp(-.005 / down); o = np.empty_like(m); c = m[0] if len(m) else -120.
    for i, v in enumerate(m): c += (v - c) * (a if v > c else b); o[i] = c
    return o


def spread(g, n):
    """A gain every 5 ms, stretched to n samples."""
    return np.interp(np.arange(n), (np.arange(len(g)) + .5) * SR / 200, g)


def talking(v, hold=.12):
    """True every 5 ms while somebody speaks."""
    e = env(v, .003, .03); on = e > np.percentile(e, 95) - 26; k = int(hold * 200); return np.convolve(on, np.ones(2 * k + 1), 'same') > 0


def tone(v):
    """The gain per band that moves this voice to the curve of clear speech, never more than -6 or +9 dB."""
    f, p = S.welch(v, SR, nperseg=8192); C = np.array(list(CURVE)); L = np.array([10 * math.log10(p[(f >= c / 1.122) & (f < c * 1.122)].sum() + 1e-14) for c in C]); T = np.array([CURVE[c] + MORE.get(c, 0) for c in C]); mid = (C >= 160) & (C <= 4000); g = T - L; g -= np.average(g[mid], weights=10 ** (np.minimum(L[mid], L.max() - 6) / 20)); g = np.convolve(np.pad(g, 1, 'edge'), [.25, .5, .25], 'valid')
    dead = L < L.max() - 46; g[dead] = np.minimum(g[dead], 2.); g[C < 100] = np.minimum(g[C < 100], 0); return C, np.clip(g, -6, 9)


def clear(v):
    """One spoken track, mono, 48 kHz, any level -> clear, even, about -16 LUFS."""
    v = np.asarray(v, float); v = v.mean(0) if v.ndim == 2 else v; v = S.sosfiltfilt(S.butter(2, 75, 'hp', fs=SR, output='sos'), v); C, g = tone(v[np.repeat(talking(v), SR // 200)[:len(v)].nonzero()[0]] if len(v) > SR else v)
    fq = np.r_[0, C, SR / 2]; h = S.firwin2(2049, fq / (SR / 2), db(np.r_[g[0], g, g[-1]])); v = S.fftconvolve(v, h, 'same')
    hi = S.sosfiltfilt(S.butter(4, 5200, 'hp', fs=SR, output='sos'), v); lo = v - hi; e = env(hi, .001, .04); m = env(v, .01, .15); over = np.maximum(0, e - (m - 7)); v = lo + hi * db(-spread(np.minimum(over * .8, 9), len(v)))          # s sounds
    on = talking(v, .1); d = np.diff(np.r_[0, on.astype(int), 0]); A, B = np.where(d == 1)[0], np.where(d == -1)[0]; J = []
    for a, b in zip(A, B):
        if J and a - J[-1][1] < 10: J[-1][1] = b
        else: J.append([a, b])
    G = np.zeros(len(on)); base = loudness(v)
    for a, b in J: G[a:b] = np.clip(base - loudness(v[a * SR // 200:b * SR // 200]), -5, 6)                                                             # every phrase the same level
    for a, b in zip(J, J[1:]): G[a[1]:b[0]] = np.linspace(G[a[1] - 1], G[b[0]], max(0, b[0] - a[1]))
    G = np.convolve(np.pad(G, 6, 'edge'), np.ones(13) / 13, 'valid') if len(G) > 13 else G; v = v * db(spread(G, len(v)))
    for thr, ratio, up, down in ((-10, 2.2, .012, .16), (-4, 3., .003, .07)):                                                                          # thresholds against its own level
        v = v * db(-16 - loudness(v)); e = env(v, up, down); v = v * db(-spread(np.maximum(0, e - (-16 + 3 + thr * .5)) * (1 - 1 / ratio), len(v)))
    return v * db(-16 - loudness(v))


def limit(x, top):
    n = SR // 1000; p = np.abs(S.resample_poly(x, 2, 1, axis=-1)).max(0); p = p[:len(p) // 2 * 2].reshape(-1, 2).max(1)[:x.shape[1]]; g = np.minimum(1, db(top) / np.maximum(p, 1e-9)); k = 2 * n; from_ = np.lib.stride_tricks.sliding_window_view(np.pad(g, (k, k), constant_values=1), 2 * k + 1).min(1); w = np.hanning(2 * k + 3)[1:-1]; g = np.convolve(np.pad(from_, k, 'edge'), w / w.sum(), 'valid')
    r = np.empty(len(g) // 48 + 1); c = 1.; q = np.minimum.reduceat(g, np.arange(0, len(g), 48))
    for i, v in enumerate(q): c = v if v < c else c + (v - c) * .02; r[i] = c
    return x * np.minimum(g, np.interp(np.arange(len(g)), np.arange(len(q)) * 48, r[:len(q)]))


def under(v, bed, over=OVER):
    """The bed made ready for a voice: its loud hits held, down while somebody speaks, less where consonants live."""
    n = bed.shape[1]; on = talking(v).astype(float); a, b = 1 - math.exp(-.005 / .025), 1 - math.exp(-.005 / .22); c = 0.; q = np.empty_like(on)
    for i, x in enumerate(np.r_[on[8:], np.zeros(min(8, len(on)))]): c += (x - c) * (a if x > c else b); q[i] = c                                       # 40 ms early, so the first sound is free
    k = spread(q, n); band = S.sosfiltfilt(S.butter(2, (1700, 5200), 'bp', fs=SR, output='sos'), bed); bed = bed - band * .45 * k
    L = loudness(bed, False); T = np.interp((np.arange(len(L)) * .1 + .2) * 200, np.arange(len(q)), q); W = 10 ** (L[(T > .6) & (L > -60)] / 10); have = 10 * math.log10(W.mean()) if len(W) else -70.; need = have - (loudness(v) - over); up = float(np.clip(3. - need, 0., 7.)) if len(W) else 0.; need = float(np.clip(need + up, 3., 26.))   # a quiet game is lifted, a loud one goes down
    return bed * db(up - need * k), need - up


def mix(v, bed, loud=LOUD, peak=PEAK, over=OVER):
    """(stereo film sound, numbers). v is raw speech, bed is everything else."""
    v = np.asarray(v, float); v = v.mean(0) if v.ndim == 2 else v; bed = two(bed); n = max(len(v), bed.shape[1]); v = np.pad(v, (0, n - len(v))); bed = np.pad(bed, ((0, 0), (0, n - bed.shape[1]))); c = clear(v); c = np.pad(c, (0, n - len(c)))[:n]; bed, need = under(c, bed, over); hit = limit(bed, -5.); x = two(c) + hit
    for _ in range(4): x = limit(x * db(loud - loudness(x)), peak - .2)
    x = x * db(min(0, peak - true_peak(x))); return x, {**numbers(c, hit), 'ducked': round(need, 1), 'LUFS': round(loudness(x), 1), 'peak': round(true_peak(x), 1)}


def numbers(v, bed):
    """How clear it is: voice over the rest while somebody speaks, share of 2 to 5 kHz, how even the lines are."""
    on = talking(v); a, b = loudness(v, False), loudness(bed, False); m = min(len(a), len(b)); t = on[np.minimum((np.arange(m) * 20 + 40), len(on) - 1)] & (a[:m] > loudness(v) - 14); f, p = S.welch(v, SR, nperseg=8192); s = lambda lo, hi: p[(f >= lo) & (f < hi)].sum()
    return {'over': round(float(10 * np.log10((10 ** (a[:m][t] / 10)).mean() / max((10 ** (b[:m][t] / 10)).mean(), 1e-9))), 1), 'worst': round(float(np.percentile((a[:m] - b[:m])[t], 5)), 1), 'clear': round(float(10 * np.log10(s(2000, 5000) / s(80, 1000))), 1), 'even': round(float(np.percentile(a[:m][t], 90) - np.percentile(a[:m][t], 10)), 1)}


FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'


def read(f, ff=FF):
    q = subprocess.run([ff, '-v', 'error', '-i', f, '-vn', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-'], capture_output=True); return np.frombuffer(q.stdout, '<f4').reshape(-1, 2).T.astype(float)


def write(f, x):
    import wave
    with wave.open(f, 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(two(x), -1, 1).T * 32767).round().astype('<i2').tobytes())


if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == '--film': f, v = read(a[1]), read(a[2]).mean(0); f = f[:, :len(v)]; v = v[:f.shape[1]]; k = float((f.mean(0) @ v) / max(v @ v, 1e-9)); print(numbers(v * k, f - v * k), 'LUFS', round(loudness(f), 1))
    elif len(a) == 3: x, r = mix(read(a[0]).mean(0), read(a[1])); write(a[2], x); print(r)
    else: print(__doc__)
