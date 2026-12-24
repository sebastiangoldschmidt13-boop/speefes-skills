"""Measure a song for a beat edit: exact tempo, drop, and which eighth notes really carry a kick.

  song_map.py find "TITLE ARTIST"                 versions with length and id (slowed, sped up and other artists are different songs)
  song_map.py map SONG song.json                  SONG is a file, or preview:ID for the public 30 second preview (measured in memory, never stored)
  song_map.py align SONG song.json                where in this file the film has to start
--build 4 bars before the drop, --bars 14 after it, --bpm N or --drop SECOND when the tool guesses wrong
Exit code 0: done. 1: not found or too short. 2: a file or program is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, json, os, shutil, subprocess, sys, urllib.parse, urllib.request
import numpy as np
from scipy.signal import butter, find_peaks, sosfiltfilt
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'; SR = 22050; H = 55; DT = H / SR


def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0 (beat edit tool)'}), timeout=25) as r: return r.read()


def load(song, ff=FF):
    """Mono samples and a name. A preview is only measured: nothing of it is written to disk."""
    if song.startswith('preview:'):
        t = json.loads(get('https://api.deezer.com/track/' + str(int(song[8:]))))
        if not t.get('preview'): raise ValueError('no public preview for ' + song)
        src, data, name = 'pipe:0', get(t['preview']), f"{t['artist']['name']} - {t['title']}"
    else:
        if not os.path.exists(song): raise FileNotFoundError(song)
        src, data, name = song, None, os.path.splitext(os.path.basename(song))[0]
    r = subprocess.run([ff, '-v', 'error', '-i', src, '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'], input=data, capture_output=True)
    if r.returncode or len(r.stdout) < SR * 4: raise ValueError('cannot read sound from ' + song)
    return np.frombuffer(r.stdout, np.float32).astype(np.float64), name


def band(x, lo, hi, w=220):
    y = sosfiltfilt(butter(3, [lo, hi], 'band', fs=SR, output='sos'), x); e = np.sqrt(np.convolve(y ** 2, np.ones(w) / w, 'same')[::H] + 1e-12); return e / max(np.percentile(e, 97), 1e-9)


def rise(e, floor): o = np.maximum(np.diff(np.log(e + floor), prepend=np.log(e[0] + floor)), 0); return o / max(np.percentile(o, 99.7), 1e-9)


def tempo(O, lo=100., hi=200.):
    """Repeats after 1, 2, 4 and 8 beats, then a straight line through the strong onsets."""
    best = np.zeros(int((hi - lo) / .1)); B = lo + np.arange(len(best)) * .1
    for o in O:
        o = o - np.convolve(o, np.ones(200) / 200, 'same'); n = len(o); f = np.fft.rfft(o, 2 * n); a = np.fft.irfft(abs(f) ** 2)[:n]; a /= a[0]; L = np.arange(n)
        a = np.convolve(a, np.ones(5) / 5, 'same'); best += np.mean([np.interp(60 / B * m / DT, L, a) for m in (1, 2, 4, 8)], 0)
    b = float(B[best.argmax()])
    for tol in (.05, .035, .035):
        P = []
        for o in O: q, _ = find_peaks(o, height=.35, distance=int(.09 / DT)); P += [(k * DT, o[k]) for k in q]
        t, w = np.array(P).T; w = np.minimum(w, 1.5); e = 30 / b; ph = np.angle((w * np.exp(2j * np.pi * t / e)).sum()) / 2 / np.pi * e; k = np.round((t - ph) / e); ok = abs(t - ph - k * e) < tol
        if ok.sum() < 8: break
        e, ph = np.polyfit(k[ok], t[ok], 1, w=w[ok]); b = 30 / e
    return round(b) if abs(b - round(b)) < .2 else round(b, 2)


def grid(o, e):
    """Shift of the eighth-note grid that puts the most onsets on it."""
    t = np.arange(len(o)) * DT; w = np.minimum(o, 1.5) * (o > .25); return float(np.angle((w * np.exp(2j * np.pi * t / e)).sum()) / 2 / np.pi * e % e)


def measure(x, bpm=None, drop=None, build=4, bars=14):
    L, HI = band(x, 35, 120), band(x, 3000, 9000); ol, oh = rise(L, .05), rise(HI, .05); known = len(x) / SR; b = bpm or tempo([ol, oh]); e = 30 / b; ph = grid(ol, e); cs = np.r_[0, np.cumsum(np.minimum(L, 1.2))]; mean = lambda a, z: (cs[np.clip(int(z / DT), 0, len(L))] - cs[np.clip(int(a / DT), 0, len(L))]) / max(1, int((z - a) / DT))
    G = [ph + k * e for k in range(int((known - ph) / e))]
    if drop is None:
        S = [(mean(t, t + 16 * e) - mean(max(0, t - 16 * e), t), t) for t in G if t > 8 * e and t < known - 8 * e]
        if not S: raise ValueError('the piece is too short to find a drop')
        m = max(S)[0]; t0 = next(t for s, t in S if s >= .8 * m); near = [t for t in G if abs(t - t0) <= 4.1 * e]; drop = max(near, key=lambda t: mean(t, t + e) - 1.5 * mean(t - 2 * e, t - .02))
        if m < .15: print('WARN no clear drop: the bass hardly changes. Listen and set --drop')
    k = np.arange(-6, 7); c = [ol[min(len(ol) - 1, max(0, int(drop / DT) + j * 4))] for j in k]; at = drop + (k[int(np.argmax(c))] * 4 * DT if max(c) > .5 else 0)
    build = min(build, int((at + .02) / (8 * e))); bars = min(bars, int((known - at + .1) / (8 * e))); start = at - build * 8 * e; hits = []
    for n in range((build + bars) * 8):
        i = int((start + n * e) / DT); a, z = max(0, i - int(.045 / DT)), i + int(.06 / DT)
        if a >= len(L): break
        lo, hi, v = ol[a:z].max(initial=0), oh[a:z].max(initial=0), L[max(0, i):i + int(.11 / DT)].max(initial=0)
        if n < build * 8: s = .16 if hi > .5 and n % 2 == 0 else 0
        else: s = float(np.clip(v, 0, 1.2)) if lo > .3 and v > .45 else (.3 if hi > .8 and n % 2 == 0 else 0)
        if s: hits.append([n, round(s, 2)])
    lv = [round(mean(start + q * 8 * e, start + (q + 1) * 8 * e), 2) for q in range(build + bars)]
    return dict(bpm=b, eighth=e, drop=round(at, 3), build=build, bars=bars, seconds=round((build + bars) * 8 * e, 4), hits=hits, bass=lv)


def align(x, m):
    """Start of the film inside this sound: little bass before the drop, then onsets where the map has kicks."""
    L = band(x, 35, 120); O = np.convolve(np.minimum(rise(L, .05), 1.2), np.bartlett(17) / 4, 'same'); B = m['build'] * 8; N = (m['build'] + m['bars']) * 8; best = (-9, 0, 0)
    for bpm in [m['bpm'] + d for d in np.arange(-2, 2.01, .25)]:
        e = 30 / bpm; k = np.array([n for n, s in m['hits'] if n >= B and s > .45]) * e; s0 = np.arange(-.05, len(x) / SR - min(N, B + 32) * e, .005); I = lambda t: np.clip((t / DT).astype(int), 0, len(L) - 1)
        if not len(s0) or not len(k): continue
        a = O[I(s0[:, None] + k)].mean(1)
        c = np.r_[0, np.cumsum(np.minimum(L, 1.2))]; mean = lambda p, q: (c[I(q)] - c[I(p)]) / np.maximum(1, I(q) - I(p))
        if B: d = s0 + B * e; w = min(B, 16) * e; a += 1.5 * (mean(d, d + 16 * e) - mean(np.maximum(0, d - w), d - .02)) + .5 * (mean(d, d + 2 * e) - mean(np.maximum(0, d - 3 * e), d - .02))
        i = int(a.argmax()); best = max(best, (float(a[i]), float(s0[i]), float(bpm)))
    if best[0] < 0: raise ValueError('the song is shorter than the film')
    return dict(start=round(max(0, best[1]), 3), lead=round(max(0, -best[1]), 3), bpm=best[2], score=round(best[0], 2), fits=abs(best[2] - m['bpm']) < .3)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True); q = s.add_parser('find'); q.add_argument('text')
    for c in ('map', 'align'):
        q = s.add_parser(c); q.add_argument('song'); q.add_argument('json'); q.add_argument('--ffmpeg', default=FF)
        if c == 'map': q.add_argument('--bpm', type=float); q.add_argument('--drop', type=float); q.add_argument('--build', type=int, default=4); q.add_argument('--bars', type=int, default=14)
    a = p.parse_args(argv)
    try:
        if a.c == 'find':
            R = json.loads(get('https://api.deezer.com/search?limit=12&q=' + urllib.parse.quote(a.text))).get('data', [])
            for t in R: print(f"preview:{t['id']} | {t['artist']['name']} | {t['title']} | {t['duration'] // 60}:{t['duration'] % 60:02d}{'' if t.get('preview') else ' | no preview'}")
            return 0 if R else 1
        x, name = load(a.song, a.ffmpeg)
        if a.c == 'map':
            m = dict(song=name, source='30 s preview, measured in memory' if a.song.startswith('preview:') else 'file', **measure(x, a.bpm, a.drop, a.build, a.bars)); json.dump(m, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False); print(f"{name}: {m['bpm']} BPM, drop at {m['drop']} s, {m['build']} bars before and {m['bars']} after = {m['seconds']:.1f} s"); H_ = dict(m['hits'])
            for b in range(m['build'] + m['bars']): print(f"bar {b - m['build'] + (b >= m['build']):+d}  bass {m['bass'][b]:.2f}  " + ' '.join('X' if H_.get(b * 8 + k, 0) > .75 else 'x' if H_.get(b * 8 + k, 0) > .45 else '.' if H_.get(b * 8 + k) else '-' for k in range(8)))
        else: r = align(x, json.load(open(a.json, encoding='utf-8'))); print(json.dumps(r)); return 0 if r['fits'] else 1
        return 0
    except FileNotFoundError as e: print('no file or program:', e, file=sys.stderr); return 2
    except (OSError, ValueError, KeyError) as e: print('stopped:', e, file=sys.stderr); return 1


if __name__ == '__main__': sys.exit(main())
