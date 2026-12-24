"""Cut game clips to the real kicks of a song: plan, check, preview, film.

  beat_edit.py draft CLIPDIR song.json plan.json   first plan from clip_shots.py and song_map.py. Improve it by eye
  beat_edit.py check plan.json                     lengths, sources, speeds, repeats, names
  beat_edit.py make plan.json OUT                  check and OUT/sheet.jpg
  beat_edit.py make plan.json OUT --go             film, effects, flash check, OUT/final.mp4, share.mp4, description.txt
                    --song FILE                    lays the owner's song on the drop. Without it the film has effects only
                    --size 4k                      2160x3840: words, 3D and credits are drawn that large, smaller clips are enlarged (Lanczos, light sharpening)
                    --name NAME                    final_NAME.mp4 and so on beside an earlier version. Shots both share are rendered once
A plan with "track" (own_track.py --plan) gets that track under the picture and its title in the end credit.
OUT is a work folder outside the skills. Only shots that changed are rendered again. All fields: references/plan-format.md
Exit code 0: done. 1: a check failed. 2: a file or program is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import cv2
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); PACK = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, HERE); sys.dont_write_bytecode = True
import beat_3d as B3
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'; SIZES = {'4k': (2160, 3840)}; WAYS = ('cut', 'fade', 'flash', 'zoom', 'whipL', 'whipR', 'spin', 'glitch', 'blocks'); IN, OUT = .15, .075


class Plan:
    """The plan with everything the drawing needs. Times: q counts eighth notes from the first picture."""
    def __init__(s, path, files=True, size=None):
        s.path = os.path.abspath(path); s.d = os.path.dirname(s.path); s.P = P = json.load(open(path, encoding='utf-8')); g = P['song']; s.song = json.load(open(os.path.join(s.d, g), encoding='utf-8')) if isinstance(g, str) else g
        s.e = 30 / s.song['bpm']; s.B = s.song['build'] * 8; s.w, s.h = SIZES[size] if size else P.get('size', [1080, 1920]); s.big = max(1., min(s.w, s.h) / 1080); s.size = size; s.fps = P.get('fps', 60); s.S = []; q = 0
        for c in P['shots']: c = {'x': [.5, .5], 'zoom': [1, 1.08], 'in': 'cut', 'gamma': 1, **c}; c.update(clip='3d') if c.get('scene') else None; c['q'] = q; q += c['len']; s.S.append(c)
        s.end = q; s.sec = q * s.e; s.n = round(s.sec * s.fps); s.V = {}
        s.HT = np.array([h[0] * s.e for h in s.song['hits']] or [-9.]); s.HS = np.array([h[1] for h in s.song['hits']] or [0.])
        s.track = os.path.join(s.d, P['track']) if P.get('track') else None; j = os.path.splitext(s.track)[0] + '.json' if s.track else ''; s.own = json.load(open(j, encoding='utf-8')) if os.path.exists(j) else {}
        for k, f in P['clips'].items():
            f = os.path.join(s.d, f); s.V[k] = v = dict(file=f, there=os.path.exists(f), shots=[])
            if files and v['there']:
                c = cv2.VideoCapture(f); v.update(fps=c.get(5) or 30, w=int(c.get(3)), h=int(c.get(4)), sec=c.get(7) / (c.get(5) or 30)); c.release(); j = os.path.splitext(f)[0] + '.shots.json'
                if os.path.exists(j): J = json.load(open(j)); v['shots'] = J['shots']; v['sec'] = J['seconds']

    def pulse(s, t, tau): d = t - s.HT; return float((s.HS * np.exp(-np.clip(d, 0, 9) / tau) * (d >= -1e-6)).max(initial=0))

    def span(s, n): c = s.S[n]; k = s.fps * s.e; return range(math.ceil(c['q'] * k - 1e-6), min(s.n, math.ceil((c['q'] + c['len']) * k - 1e-6)))


def check(L, files=True):
    P = L.P; R = []; add = lambda k, w, m: R.append((k, w, m)); want = (L.song['build'] + L.song['bars']) * 8; seen = {}
    if not L.S: return [('FAIL', 'shots', 'the plan has no shots')]
    if L.end > want: add('FAIL', 'length', f'{L.end} eighths, the measured song has {want}')
    elif L.end < want: add('WARN', 'length', f'{L.end} of {want} eighths used: the film stops {(want - L.end) * L.e:.1f} s early')
    if L.B and L.B not in [c['q'] for c in L.S]: add('FAIL', 'drop', f'no shot starts on the drop (eighth {L.B}). The strongest picture belongs there')
    for n, c in enumerate(L.S):
        w = f"shot {n}"; k = c.get('clip')
        if c['in'] not in WAYS: add('FAIL', w, f"way in '{c['in']}' is not one of {', '.join(WAYS)}")
        if c['len'] < 1 or c['len'] != int(c['len']): add('FAIL', w, 'len must be whole eighths, at least 1'); continue
        for t, name in ((c.get('title'), 'title'), (c.get('scene'), 'scene')):
            if t is None: continue
            s = t.get('text', '').split('|'); m = B3.missing(''.join(s))
            if m: add('FAIL', w, f"the block font has no {' '.join(m)}")
            if name == 'title' and not s[0]: add('FAIL', w, 'title without text')
            if len(s) > 3 or max(map(len, s)) > 9: add('WARN', w, 'at most 3 words of up to 9 letters can be read in one shot')
            if name == 'title' and c['len'] * L.e < .35 * len(s): add('WARN', w, 'too short to read the words')
        if k == '3d':
            s = c['scene']; near = [L.S[i] for i in (n - 1, n + 1) if 0 <= i < len(L.S)]
            if s.get('type') not in B3.SCENES: add('FAIL', w, 'scene type must be ' + ', '.join(B3.SCENES))
            if any(o.get('scene') for o in near): add('FAIL', w, 'two 3D scenes in a row: put a game clip between them')
            if c['in'] != 'cut' or (n + 1 < len(L.S) and L.S[n + 1]['in'] != 'cut'): add('WARN', w, 'a 3D scene joins its neighbours by itself: use "in": "cut" here and on the next shot')
            if c['len'] * L.e < .9: add('WARN', w, 'under 0.9 s a 3D camera move cannot be read')
            for q in s.get('clips', []):
                if q.get('clip') not in L.V: add('FAIL', w, f"no clip called '{q.get('clip')}'")
                elif files and not L.V[q['clip']]['there']: add('FAIL', w, 'no file ' + L.V[q['clip']]['file'])
                elif q['from'] + c['len'] * L.e > L.V[q['clip']].get('sec', 1e9): add('FAIL', w, f"{q['clip']} ends before this scene does")
            for q in s.get('clips', []):
                for z in L.V.get(q.get('clip'), {}).get('shots', []):
                    if z.get('text') and q['from'] < z['text'][1] and q['from'] + c['len'] * L.e > z['text'][0]: add('WARN', w, f"{q['clip']} shows burned in letters from {z['text'][0]} s")
            if not s.get('clips'): add('FAIL', w, 'scene needs clips, two or three moments')
            if files and not B3.found(): add('FAIL', w, 'Blender is not installed (free, blender.org)')
            continue
        if k == 'black': continue
        if k not in L.V: add('FAIL', w, f"no clip called '{k}'"); continue
        v = L.V[k]; a, b = c['from'], c['to']; sp = (b - a) / (c['len'] * L.e)
        if b <= a: add('FAIL', w, 'to must be later than from'); continue
        if files and not v['there']: add('FAIL', w, 'no file ' + v['file']); continue
        if 'sec' in v and b > v['sec']: add('FAIL', w, f"the clip ends at {v['sec']:.1f} s")
        if sp > 4: add('WARN', w, f'plays {sp:.1f} times as fast: hard to read')
        if sp < .2 and v.get('fps', 60) < 50: add('WARN', w, f'only {sp:.2f} times speed: in-between pictures may smear')
        for z in v['shots']:
            if a < z['a'] - .02 and b > z['a'] + .02 and z['a'] > 0: add('WARN', w, f"crosses a cut of the clip at {z['a']} s, off the beat")
            if z.get('text') and a < z['text'][1] and b > z['text'][0] and max(c['zoom']) < 1.25: add('WARN', w, f"letters are burned in at the bottom from {z['text'][0]} to {z['text'][1]} s of the clip: choose another moment or zoom in")
        if min(c['x']) < 0 or max(c['x']) > 1: add('FAIL', w, 'x is a share of the width, 0 to 1')
        if min(c['zoom']) < 1: add('FAIL', w, 'zoom under 1 leaves empty edges')
        for m, (a2, b2) in seen.get(k, {}).items():
            if min(b, b2) - max(a, a2) > .5 * min(b - a, b2 - a2) and not (m == 0 and n == len(L.S) - 1): add('WARN', w, f'shows the same moment as shot {m}')
        seen.setdefault(k, {})[n] = (a, b)
    if L.track:
        if files and not os.path.exists(L.track): add('FAIL', 'track', 'no file ' + L.track)
        if not L.own.get('title'): add('FAIL', 'track', 'no title beside the track: make it with own_track.py')
        elif L.own.get('bpm') != L.song['bpm'] or abs(L.own.get('drop', 0) - L.B * L.e) > .01: add('FAIL', 'track', 'the track was made for another song map')
    f = sum(c['in'] == 'flash' for c in L.S)
    if f > 3: add('WARN', 'flash', f'{f} white flashes: keep them for the drop and the second section')
    x = [c['in'] for c in L.S if c['len'] > 1]
    if any(len(set(x[i:i + 4])) == 1 and x[i] != 'cut' for i in range(len(x) - 3)): add('WARN', 'ways in', 'four times the same way in: change it')
    used = ({c.get('clip') for c in L.S} | {q.get('clip') for c in L.S for q in (c.get('scene') or {}).get('clips', [])}) - {'black', '3d'}; Q = P.get('credits') or {}
    for k in sorted(u for u in used if u in L.V):
        if not (Q.get(k) or {}).get('author') or not (Q.get(k) or {}).get('licence'): add('FAIL', 'credits', f"clip '{k}' needs author and licence in credits")
    if not P.get('song_name'): add('WARN', 'song_name', 'name song and artist, it goes into the description')
    return R


def remap(L, n):
    """Source time for each moment of the shot: a burst after each hit, slow until the next. Covers exactly from..to."""
    c = L.S[n]; a, b = c['q'] * L.e, (c['q'] + c['len']) * L.e; t = np.linspace(a, b, 600); v = np.array([.42 + 2.6 * min(1.2, L.pulse(x, .075)) if x >= L.B * L.e - 1e-6 else .8 + 1.2 * L.pulse(x, .09) for x in t]); k = np.r_[0, np.cumsum((v[1:] + v[:-1]) / 2)]; return t, c['from'] + (c['to'] - c['from']) * k / k[-1]


class Src:
    """The needed part of one clip in memory, with in-between pictures from optical flow."""
    def __init__(s, L, n, ff=FF):
        c = L.S[n]; v = L.V[c['clip']]; s.f = f = v['fps']; i0 = max(0, int(c['from'] * f) - 1); m = int((c['to'] - c['from']) * f) + 5; s.i0 = i0; s.H = H = 1080 if L.big == 1 else int(min(max(1080, v['h']), 1080 * L.big)) // 2 * 2; s.k = H / v['h']; s.W = v['w'] * s.k; half = L.w / L.h * H / 2 / s.W + .12; l = max(0, (min(c['x']) - half) * s.W); r = min(s.W, (max(c['x']) + half) * s.W)
        s.w = int(min(r - l, s.W - 1)) // 2 * 2; s.l = int(l) // 2 * 2; s.w = min(s.w, int(s.W) // 2 * 2 - s.l); sc = '' if v['h'] == H else f"scale={int(round(s.W / 2)) * 2}:{H}:flags=lanczos,"
        r = subprocess.run([ff, '-v', 'error', '-ss', f'{(i0 + .25) / f:.5f}', '-i', v['file'], '-frames:v', str(m), '-vf', f'{sc}crop={s.w}:{H}:{s.l}:0', '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], capture_output=True); s.F = np.frombuffer(r.stdout, np.uint8)
        if s.F.size < s.w * H * 3: raise ValueError(f'shot {n}: no pictures at {c["from"]} s')
        if re.search(rb'invalid data|corrupt|error', r.stderr, re.I): raise ValueError(f'shot {n}: {os.path.basename(v["file"])} is damaged near {c["from"]} s, the picture would show green blocks. Fetch the clip again; if the file is right, the memory of this computer is not')
        s.F = s.F.reshape(-1, H, s.w, 3); s.c = {}; s.d = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM); s.y, s.x = np.mgrid[0:H, 0:s.w].astype(np.float32)

    def flow(s, i):
        if i not in s.c:
            g = [cv2.resize(cv2.cvtColor(s.F[j], cv2.COLOR_BGR2GRAY), None, fx=540 / s.H, fy=540 / s.H, interpolation=cv2.INTER_AREA) for j in (i, i + 1)]; up = lambda q: cv2.resize(q, (s.w, s.H)) * (s.H / 540); s.c[i] = None if abs(g[0].astype(int) - g[1]).mean() > 38 else (up(s.d.calc(g[0], g[1], None)), up(s.d.calc(g[1], g[0], None)))
            for o in [o for o in s.c if o < i - 2]: del s.c[o]
        return s.c[i]

    def at(s, t):
        p = min(max(t * s.f - s.i0, 0), max(0, len(s.F) - 1.001)); i = int(p); u = p - i
        if u < .06 or i + 1 >= len(s.F): return s.F[i]
        if u > .94: return s.F[i + 1]
        fl = s.flow(i)
        if fl is None: return s.F[i + (u > .5)]
        a, b = fl; m = lambda f, q, k: cv2.remap(f, s.x - q[..., 0] * k, s.y - q[..., 1] * k, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); return cv2.addWeighted(m(s.F[i], a, u), 1 - u, m(s.F[i + 1], b, 1 - u), u, 0)


def move(L, n, t):
    """Camera at time t: shift right and down (share of the picture), zoom, turn in degrees."""
    c = L.S[n]; a, b = c['q'] * L.e, (c['q'] + c['len']) * L.e; dx = dy = r = ya = pi = 0.; z = 1.; flat = c.get('clip') == '3d'; tilt = L.P.get('tilt', 1) * (not flat); k = c['in']; d = t - a; u = max(0, 1 - d / IN) ** 3
    if k == 'whipL': dx += .9 * u
    if k == 'whipR': dx -= .9 * u
    if k == 'zoom': z *= 1 + .55 * u
    if k == 'spin': r += 38 * u; z *= 1 + .35 * u
    if k == 'glitch': dx += .05 * u * np.sin(d * 190)
    if n + 1 < len(L.S):
        k = L.S[n + 1]['in']; u = max(0, 1 - (b - t) / min(OUT, (b - a) * .4)) ** 2
        if k == 'whipL': dx -= .45 * u
        if k == 'whipR': dx += .45 * u
        if k == 'zoom': z *= 1 + .35 * u
        if k == 'spin': r -= 22 * u; z *= 1 + .25 * u
    if flat: return dx, dy, z, r, 0., 0.                                         # the 3D camera has its own kicks
    v = (t - a) / (b - a); g = (-1) ** n; ya = g * 5 * (v - .5) * min(1, (b - a)); z *= 1 + .085 * L.pulse(t, .085); j = L.HT.searchsorted(t + 1e-6) - 1
    if j >= 0 and L.HS[j] > .4: h = t - L.HT[j]; s = L.HS[j] * np.exp(-h / .11); g = np.random.default_rng(j); f = g.uniform(17, 23); o = g.uniform(0, 6.28); dx += .016 * s * np.sin(h * f * 6.28 + o); dy += .013 * s * np.cos(h * f * 5.7 + o); r += .9 * s * np.sin(h * f * 4.4 + o); k = L.HS[j] * np.exp(-h / .15) * min(1, h / .025); ya += 8 * k * (-1) ** j; pi = 5 * k * (-1) ** (j // 2)
    return dx, dy, z, r, ya * tilt, pi * tilt


def warp(L, im, src, n, t, fine=None):
    fine = L.big > 1 if fine is None else fine; c = L.S[n]; a = c['q'] * L.e; u = min(1, max(0, (t - a) / (c['len'] * L.e))); u = u * u * (3 - 2 * u); cx = (c['x'][0] + (c['x'][1] - c['x'][0]) * u) * src.W; vis = L.w / L.h * src.H / 2; cx = min(max(cx, vis), src.W - vis) - src.l if src.W > 2 * vis else src.W / 2 - src.l; z = c['zoom'][0] + (c['zoom'][1] - c['zoom'][0]) * u; dx, dy, zz, r, ya, pi = move(L, n, t); k = max(L.h / src.H, L.w / src.W) * z * zz; how = cv2.INTER_LANCZOS4 if fine else cv2.INTER_CUBIC; mid = src.H * min(max(c.get('y', .5), .5 / z), 1 - .5 / z)
    m = cv2.getRotationMatrix2D((cx, mid), r, k); m[0, 2] += L.w / 2 - cx + dx * L.w; m[1, 2] += L.h / 2 - mid + dy * L.h
    if not ya and not pi: return cv2.warpAffine(im, m, (L.w, L.h), flags=how, borderMode=cv2.BORDER_REFLECT_101)
    f = 1.1 * L.h; s = 1 + .012 * abs(ya) + .016 * abs(pi); y, x = np.radians((ya, pi)); K = np.array([[f, 0, L.w / 2], [0, f, L.h / 2], [0, 0, 1.]]); R = np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]]) @ np.array([[1, 0, 0], [0, np.cos(x), -np.sin(x)], [0, np.sin(x), np.cos(x)]]); return cv2.warpPerspective(im, K @ np.diag([s, s, 1]) @ R @ np.linalg.inv(K) @ np.vstack([m, [0, 0, 1]]), (L.w, L.h), flags=how, borderMode=cv2.BORDER_REFLECT_101)      # the picture tips like a board in space


def grade(L, f, n, t):
    """More depth and colour, light that breathes with the kick, colour edges on hard hits, dark corners."""
    if 'vig' not in L.__dict__: Y, X = np.mgrid[0:L.h, 0:L.w].astype(np.float32); L.vig = (1 - .42 * np.clip(((X / L.w - .5) ** 2 * 1.7 + (Y / L.h - .5) ** 2 * 1.25) * 1.9 - .12, 0, 1))[..., None]
    g = L.S[n]['gamma']; o = np.empty(f.shape, np.float32)
    for y in range(0, L.h, 64):                                                  # in strips: the same sums, much faster on a large picture
        q = cv2.pow(f[y:y + 64].astype(np.float32) * np.float32(1 / 255), g); l = cv2.transform(q, np.full((1, 3), 1 / 3)); q = cv2.transform(q, np.eye(3) * 1.22 - .22 / 3); np.clip(q, 0, 1, q); q *= .68 + q * (.96 - .64 * q); l = 1 - l; q[..., 0] += .022 * l; q[..., 2] += .012 * l; o[y:y + 64] = q
    f = o; s = cv2.resize(f, (L.w // 8, L.h // 8), interpolation=cv2.INTER_AREA); s = cv2.GaussianBlur(np.maximum(s - .62, 0), (0, 0), 7 * L.big); p = L.pulse(t, .10); s = cv2.resize(s, (L.w, L.h)); k = int((3 + 9 * (p - .45)) * L.big) if p > .45 else 0
    for y in range(0, L.h, 64):
        q = f[y:y + 64]; q += s[y:y + 64] * (.55 + .6 * p)
        if k: b, r = q[:, -1:, 0].copy(), q[:, :1, 2].copy(); q[:, :-k, 0] = q[:, k:, 0].copy(); q[:, -k:, 0] = b; q[:, k:, 2] = q[:, :-k, 2].copy(); q[:, :k, 2] = r   # the edge is repeated: np.roll would bring in the opposite side
        q *= L.vig[y:y + 64]
    return f


def crisp(L, src, im):
    """Light sharpening for a clip that is enlarged a lot in a 4K film. It lifts edges that are there and adds no detail."""
    k = L.h / src.H
    if L.big == 1 or k < 1.9: return im
    return cv2.addWeighted(im, 1.45, cv2.GaussianBlur(im, (0, 0), .45 * k), -.45, 0)


def music(L): return 'Music: ' + L.own['title'] if L.own.get('title') else 'Song: ' + L.P['song_name'] if L.P.get('song_name') else ''


def names(L):
    Q = L.P.get('credits') or {}; A = []
    for k in Q: a = f"{Q[k]['author']}, {Q[k]['licence']}"; A += [a] if a not in A else []
    return (['Clips: ' + ' / '.join(A)] if A else []) + ([music(L)] if music(L) else [])


def line(im, s, y, w):
    """One line of small print with a dark edge, in a font that knows every letter."""
    from PIL import Image, ImageDraw, ImageFont
    p = next((f for f in ('C:/Windows/Fonts/segoeuib.ttf', 'C:/Windows/Fonts/arialbd.ttf', '/System/Library/Fonts/Supplemental/Arial Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf') if os.path.exists(f)), None); k = w * .030; F = lambda k: ImageFont.truetype(p, k) if p else ImageFont.load_default(k); k *= min(1, w * .92 / F(k).getlength(s)); q = Image.fromarray(im); d = ImageDraw.Draw(q); d.text((w / 2, y), s, (255, 255, 255), F(k), 'mm', stroke_width=max(1, round(k / 9)), stroke_fill=(0, 0, 0)); return np.array(q)


class Made:
    """Pictures Blender made for one shot: a scene, or the words over a clip."""
    def __init__(s, L, n, what, idx, ff, scale):
        import tempfile
        c = L.S[n]; R = L.span(n); s.R = R; s.L = L; a = c['q'] * L.e; Q = dict(c[what]); s.tmp = tempfile.TemporaryDirectory(prefix='beat3d-'); d = s.tmp.name; idx = list(R if idx is None else idx); t0 = R[0] / L.fps; P = []
        if what == 'scene':
            def still(m, i):                                                     # the neighbour exactly as it looks at the cut, so nobody sees the join
                if not 0 <= m < len(L.S) or L.S[m].get('clip') == 'black': return np.zeros((L.h, L.w, 3), np.uint8)
                v = Src(L, m, ff); t = max(i / L.fps, L.S[m]['q'] * L.e); im = crisp(L, v, warp(L, v.at(float(np.interp(t, *remap(L, m)))), v, m, t)); return np.uint8(np.clip(255 * (im / 255.) ** L.S[m]['gamma'] + .5, 0, 255))
            def lead(m):
                """The next picture already moves while the camera comes closer, and is at its first moment on the cut."""
                if not 0 <= m < len(L.S) or L.S[m].get('clip') == 'black': return lambda k: np.zeros((L.h, L.w, 3), np.uint8)
                g = L.S[m]; dt = len(R) / L.fps; sp = (g['to'] - g['from']) / (g['len'] * L.e); lo = max([z['a'] + .05 for z in L.V[g['clip']]['shots'] if z['a'] <= g['from'] + .02] or [0]); M = Plan.__new__(Plan); M.__dict__.update(L.__dict__); M.S = list(L.S); M.S[m] = {**g, 'from': max(min(lo, g['from']), g['from'] - dt * sp)}; v = Src(M, m, ff); t = (R[-1] + 1) / L.fps
                return lambda k: np.uint8(np.clip(255 * (crisp(L, v, warp(L, v.at(max(M.S[m]['from'], g['from'] - (dt - k / L.fps) * sp)), v, m, t)) / 255.) ** g['gamma'] + .5, 0, 255))

            need = {i - R[0] for i in idx}; put = lambda k, i, im: (os.makedirs(os.path.join(d, k), exist_ok=True), cv2.imencode('.jpg', im, [1, 95])[1].tofile(os.path.join(d, k, f'{i:05}.jpg')))
            def fill(k):                                                         # a preview needs few pictures, Blender wants the row without gaps
                f = os.path.join(d, k, f'{min(need):05}.jpg'); [os.link(f, g) for i in range(len(R)) if not os.path.exists(g := os.path.join(d, k, f'{i:05}.jpg'))]

            def play(q):
                """One moment of a clip, a picture for each frame of the scene."""
                M = Plan.__new__(Plan); M.__dict__.update(L.__dict__); M.S = [{'q': 0, 'len': c['len'], 'x': [.5, .5], 'zoom': [1, 1], 'in': 'cut', 'gamma': 1, **q, 'to': q['from'] + c['len'] * L.e * q.get('speed', 1)}]; M.P = {'tilt': 0}; M.HT = np.array([-9.]); M.HS = np.array([0.]); v = Src(M, 0, ff); G = M.S[0]
                return lambda k: np.uint8(255 * (crisp(M, v, warp(M, v.at(G['from'] + k / L.fps * q.get('speed', 1)), v, 0, k / L.fps)) / 255.) ** G['gamma'])
            A = still(n - 1, R[0] - 1); Z = lead(n + 1); C = [play(q) for q in Q['clips']]; kicks = s.kicks(c, a, t0)
            if Q['type'] == 'tunnel': put('p0', 0, A); [put(f'p{j + 1}', k, f(k)) for j, f in enumerate(C) for k in sorted(need)]; [fill(f'p{j + 1}') for j in range(len(C))]; [put(f'p{len(C) + 1}', k, Z(k)) for k in sorted(need)]; fill(f'p{len(C) + 1}'); P = [os.path.join(d, f'p{j}') for j in range(len(C) + 2)]
            else:                                                                # four sides; what is on a side changes while it faces away
                U = B3.turns(kicks, len(R) / L.fps); last = len(U); show = lambda k: None
                for j in range(4):
                    for k in sorted(need):
                        at_ = sum(k / L.fps > u + .10 for u in U); f = min((x for x in range(last + 1) if x % 4 == j), key=lambda x: (abs(x - at_), -x), default=None); put(f'p{j}', k, A if f == 0 else Z(k) if f == last else C[((f or j) - 1) % len(C)](k))
                    fill(f'p{j}')
                P = [os.path.join(d, f'p{j}') for j in range(4)]
        else: kicks = s.kicks(c, a, t0)
        s.o = B3.render(dict(seconds=len(R) / L.fps, fps=L.fps, size=[L.w, L.h], scale=scale, kicks=kicks, frames=[i - R[0] for i in idx], scene={'type': 'title', **Q}, pictures=P, textures=B3.textures(L.P.get('blocks', ['obsidian', 'crying_obsidian', 'amethyst_block']), d), seed=n + 1), os.path.join(d, 'o'))

    def kicks(s, c, a, t0): return [[max(0., float(h - t0)), float(k)] for h, k in zip(s.L.HT, s.L.HS) if a - 1e-6 <= h < a + c['len'] * s.L.e - 1e-6]      # counted from the note, not from the first picture, or the first kick gets lost

    def at(s, i, flag=1):
        p = os.path.join(s.o, f'{i - s.R[0]:05}.png'); im = cv2.imdecode(np.fromfile(p, np.uint8), flag)
        if s.L.big > 1: os.remove(p)                                             # each picture is used once, and large ones fill the disk
        return im if im.shape[1] == s.L.w else cv2.resize(im, (s.L.w, s.L.h), interpolation=cv2.INTER_CUBIC)


def frame(L, i, n, src, tm):
    c = L.S[n]; t = i / L.fps; a = c['q'] * L.e; d = t - a
    if c.get('clip') == 'black': return np.zeros((L.h, L.w, 3), np.uint8)
    if c['clip'] == '3d':
        im = src.at(i); dx, dy, z, r, *_ = move(L, n, t); m = cv2.getRotationMatrix2D((L.w / 2, L.h / 2), r, z); m[0, 2] += dx * L.w; m[1, 2] += dy * L.h; f = grade(L, im if (dx, dy, z, r) == (0, 0, 1, 0) else cv2.warpAffine(im, m, (L.w, L.h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101), n, t); return finish(L, f, i, n, t)
    st = lambda x: float(np.interp(x, *tm)); sh = .5 / L.fps; p, q = move(L, n, max(a, t - sh / 2)), move(L, n, t + sh / 2); mv = abs(q[0] - p[0]) * L.w + abs(q[2] - p[2]) * L.h * .47 + (abs(q[3] - p[3]) + abs(q[4] - p[4]) + abs(q[5] - p[5])) * L.h * .0073; N = int(np.clip(max(mv / 14 / L.big, (st(t + sh / 2) - st(t - sh / 2)) * src.f * 3), 1, 9)); acc = np.zeros((L.h, L.w, 3), np.float32)
    for j in range(N): x = max(a, t + sh * ((j + .5) / N - .5)) if N > 1 else t; acc = cv2.accumulate(warp(L, src.at(st(x)), src, n, x, L.big > 1 and N < 4), acc)             # a picture that is smeared anyway needs no fine filter
    im = acc * np.float32(1 / N); im = np.clip(crisp(L, src, im), 0, 255) if L.big > 1 and N < 4 else im
    return finish(L, grade(L, im, n, t), i, n, t, src)


def finish(L, f, i, n, t, src=None):
    """Block words, flash, tears and names on top of the graded picture."""
    c = L.S[n]; d = t - c['q'] * L.e; o = getattr(src, 'words', None)
    if o:
        w = o.at(i, -1).astype(np.float32) / 255; a = w[..., 3:]; s = cv2.resize(cv2.GaussianBlur(cv2.resize(a, (L.w // 8, L.h // 8), interpolation=cv2.INTER_AREA), (0, 0), 5 * L.big), (L.w, L.h))[..., None]; s = np.roll(s, L.h // 90, 0); g = cv2.resize(cv2.GaussianBlur(cv2.resize(w[..., :3] * a, (L.w // 8, L.h // 8), interpolation=cv2.INTER_AREA), (0, 0), 9 * L.big), (L.w, L.h)); f = f * (1 - .62 * np.minimum(1, s * 1.5)); f = (f + g * (.35 + .5 * L.pulse(t, .1))) * (1 - a) + w[..., :3] * a
    if c['in'] == 'flash': f = f + (1 - f) * min(1, 1.35 * max(0, 1 - d / .10) ** 1.5)
    if c['in'] == 'fade' and d < .12: f *= .55 + .45 * d / .12
    if c['in'] == 'glitch' and d < .13:
        g = np.random.default_rng(i)
        for _ in range(9): y = int(g.integers(0, L.h * .95)); h = int(g.integers(L.h // 96, L.h // 21)); f[y:y + h] = np.roll(f[y:y + h], int(g.integers(-150, 150) * L.w / 1080 * (1 - d / .13)), 1)
    im = np.ascontiguousarray(np.clip(f * 255 + .5, 0, 255).astype(np.uint8))
    if t > L.sec - 1.6 and d >= 0 and not (n == len(L.S) - 1 and c['len'] == 1):
        for j, s in enumerate(names(L)):
            im = line(im, s, L.h * (.73 + .026 * j), L.w)
    return im


def shot(L, n, idx=None, ff=FF, scale=100):
    c = L.S[n]; b = (c['q'] + c['len']) * L.e; more = n + 1 < len(L.S) and L.S[n + 1]['in'] == 'blocks' and L.S[n + 1].get('clip') != 'black'; src = tm = nx = None
    if c.get('clip') == '3d': src = Made(L, n, 'scene', idx, ff, scale)
    elif c.get('clip') != 'black':
        src, tm = Src(L, n, ff), remap(L, n)
        if c.get('title'): src.words = Made(L, n, 'title', idx, ff, scale)
    for i in (L.span(n) if idx is None else idx):
        f = frame(L, i, n, src, tm); u = 1 - (b - i / L.fps) / .12
        if more and u > 0:                                                       # square blocks of the next shot pop in, all in place on the hit
            if nx is None: nx = frame(L, L.span(n + 1)[0], n + 1, Src(L, n + 1, ff), remap(L, n + 1)); R = cv2.resize(np.random.default_rng(n).random((max(2, round(9 * L.h / L.w)), 9)).astype(np.float32), (L.w, L.h), interpolation=cv2.INTER_NEAREST)
            f = np.where((R < u)[..., None], nx, f)
        yield i, f


BIG = ['-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv', '-c:v', 'libx264', '-profile:v', 'high', '-preset', 'fast', '-crf', '15', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-threads', '4']


def part(a):
    cv2.setNumThreads(2); path, n, out, ff, size = a; L = Plan(path, size=size); p = subprocess.Popen([ff, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{L.w}x{L.h}', '-r', str(L.fps), '-i', '-', *(['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-pix_fmt', 'yuv420p', '-threads', '2'] if L.big == 1 else BIG), out + '.tmp.mp4'], stdin=subprocess.PIPE); k = 0
    for _, f in shot(L, n, ff=ff): p.stdin.write(f.tobytes()); k += 1
    p.stdin.close()
    if p.wait() or not k: raise ValueError(f'shot {n} was not written')
    os.replace(out + '.tmp.mp4', out); return k


def key(L, n):
    """Changes when this shot or its neighbour changes."""
    v = [L.S[n], L.S[n - 1] if n and L.S[n].get('scene') else 0, L.S[n + 1] if n + 1 < len(L.S) else 0, L.P.get('tilt', 1), L.P.get('blocks'), L.song['bpm'], L.song['hits'], L.w, L.h, L.fps, L.end, names(L) if (L.S[n]['q'] + L.S[n]['len']) * L.e > L.sec - 1.7 else 0]; f = L.V.get(L.S[n].get('clip')); return hashlib.sha1((json.dumps(v, sort_keys=True) + (f"{os.path.getsize(f['file'])}" if f else '') + open(__file__, encoding='utf-8').read() + (open(B3.__file__, encoding='utf-8').read() if L.S[n].get('scene') or L.S[n].get('title') else '')).encode()).hexdigest()[:12]


def render(L, out, jobs, ff=FF, tag=''):
    D = os.path.join(out, 'shots'); os.makedirs(D, exist_ok=True); F = [os.path.join(D, f'{n:02d}-{key(L, n)}.mp4') for n in range(len(L.S)) if len(L.span(n))]; new = [(L.path, n, f, ff, L.size) for n, f in enumerate(F) if not os.path.exists(f)]
    if new:
        with ProcessPoolExecutor(jobs) as X: list(X.map(part, sorted(new, key=lambda a: -L.S[a[1]]['len'])))
    for f in os.listdir(D):
        if not tag and f.endswith('.mp4') and os.path.join(D, f) not in F: os.remove(os.path.join(D, f))
    lst = os.path.join(D, f'list{tag}.txt'); open(lst, 'w').write(''.join(f"file '{os.path.basename(f)}'\n" for f in F)); p = os.path.join(out, f'picture{tag}.mp4'); subprocess.run([ff, '-v', 'error', '-y', '-f', 'concat', '-i', lst, '-c', 'copy', p], check=True); return p, len(new)


def sheet(L, out, ff=FF):
    w = 162 if L.h >= L.w else 256; h = round(w * L.h / L.w)
    def one(n): R = L.span(n); u = (.12, .55, .9) if L.S[n]['len'] > 5 else (.2, .75) if L.S[n]['len'] > 1 else (.4,); return [(n, i, cv2.resize(f, (w, h), interpolation=cv2.INTER_AREA)) for i, f in shot(L, n, [R[int(len(R) * x)] for x in (np.linspace(.04, .96, 7) if L.S[n].get('scene') else np.linspace(.15, .9, 4) if L.S[n].get('title') else u)], ff, 40)]
    with ThreadPoolExecutor(5) as X: T = [x for r in X.map(one, range(len(L.S))) for x in r]
    for n, i, f in T: cv2.rectangle(f, (0, 0), (74, 14), (0, 0, 200) if L.S[n]['q'] == L.B else (0, 0, 0), -1); cv2.putText(f, f'{n} {i / L.fps:.1f}s', (3, 11), 0, .38, (255, 255, 255), 1, cv2.LINE_AA)
    c = 14 if h > w else 8; O = [f for *_, f in T]; O += [np.zeros((h, w, 3), np.uint8)] * (-len(O) % c); im = np.vstack([np.hstack(O[i:i + c]) for i in range(0, len(O), c)]); k = min(1, 1500 / max(im.shape[:2])); im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA); f = os.path.join(out, 'sheet.jpg'); cv2.imencode('.jpg', im, [1, 86])[1].tofile(f); return f


def flashes(film, L, ff=FF):
    """Flash count of the pack's own check, and which shots lie in the worst second."""
    t = os.path.join(PACK, 'motion-colour', 'tools'); sys.path.insert(0, t)
    import motion_colour
    T, w = motion_colour.flash(film, ff); at = max(T, key=lambda a: sum(a <= x < a + 1 for x in T), default=0); return w, at, [n for n, c in enumerate(L.S) if c['q'] * L.e < at + 1 and (c['q'] + c['len']) * L.e > at]


def draft(d, song, out):
    """First plan: long pictures before the drop, cuts on the kicks after it, the wildest moment on the drop."""
    import glob
    m = json.load(open(song, encoding='utf-8')); J = {os.path.splitext(os.path.basename(f))[0][:-6]: json.load(open(f)) for f in sorted(glob.glob(os.path.join(glob.escape(d), '*.shots.json')))}
    if not J: raise FileNotFoundError('no .shots.json in ' + d + ': run clip_shots.py first')
    book = os.path.join(d, 'clips.json'); book = {os.path.splitext(b['file'])[0]: b for b in json.load(open(book, encoding='utf-8'))} if os.path.exists(book) else {}; e = m['eighth']; B = m['build'] * 8; H = dict(m['hits']); lens = []
    if B: lens = [8] * ((B - 8) // 8); lens = (lens[:1] + [4, 4] * len(lens[1:])) + [6, 2] if B >= 16 else [B - 2, 2]
    for b in range(m['bars']):
        h = [k for k in range(8) if k == 0 or H.get(B + b * 8 + k, 0) > .5]; h = [k for i, k in enumerate(h) if k == 0 or len(h) > 5 or k > 1]; lens += [z - a for a, z in zip(h, h[1:] + [8])]
    C = [dict(z, k=k, lo=z['a'] + .06, hi=z['b'] - .06) for k, v in J.items() for z in v['shots'] if z['b'] - z['a'] > .3 and .06 < z['light'] < .85 and not z.get('text') and z['move'] > .4]
    if not C: raise ValueError('no usable moments: all shots are too dark, too short or have letters')
    q = 0; S = []; last = .5; ways = ['zoom', 'whipL', 'spin', 'whipR', 'zoom', 'blocks', 'whipL', 'glitch']; w = 0
    for i, n in enumerate(lens):
        if B and q == B - 2: S.append(dict(len=n, clip='black')); q += n; continue
        need = n * e * (.8 if q < B else 1.1); A = [c for c in C if c['hi'] - c['lo'] > min(need, .3)] or [dict(z, k=k, lo=z['a'] + .06, hi=z['b'] - .06) for k, v in J.items() for z in v['shots'] if z['b'] - z['a'] > .5]; score = lambda c: (min(c['move'], 14) * (-.6 if q < B else 1) + 9 * abs(c['light'] - last) + 3 * min(1, (c['hi'] - c['lo']) / need) + (12 * c['light'] if q == B else 0)); c = max(A, key=score); t = min(need, c['hi'] - c['lo']); way = 'fade' if not i else 'flash' if q == B and B else 'cut' if n == 1 else ways[w % len(ways)]; w += n > 1
        S.append({'len': n, 'clip': c['k'], 'from': round(c['lo'], 2), 'to': round(c['lo'] + t, 2), 'x': [c['x'], c['x']], 'zoom': [1, 1.1], 'in': way, 'gamma': round(float(np.clip(.55 + c['light'] * 1.2, .6, 1)), 2)}); c['lo'] += t + .15; last = c['light']; q += n
    base = os.path.dirname(os.path.abspath(out)); rel = lambda f: os.path.relpath(f, base).replace('\\', '/'); ext = {k: next(x for x in ('.webm', '.mp4', '.mov', '.mkv') if os.path.exists(os.path.join(d, k + x))) for k in J}
    P = dict(song=rel(song), song_name=m.get('song', ''), size=[1080, 1920], fps=60, clips={k: rel(os.path.join(d, k + ext[k])) for k in J}, credits={k: dict(author=book.get(k, {}).get('author', ''), licence=book.get(k, {}).get('licence', ''), link=book.get(k, {}).get('page', '')) for k in J}, shots=S, fx=[])
    t = json.dumps({k: v for k, v in P.items() if k not in ('shots', 'fx')}, indent=1, ensure_ascii=False)[:-2]; open(out, 'w', encoding='utf-8').write(t + ',\n "shots": [\n  ' + ',\n  '.join(json.dumps(s) for s in S) + '\n ],\n "fx": []\n}\n'); return len(S), sum(c['len'] for c in S) * e


def report(R): [print(f'{k} | {w} | {m}') for k, w, m in R[:12]]; print(f"check  {sum(r[0] == 'FAIL' for r in R)} FAIL, {sum(r[0] == 'WARN' for r in R)} WARN"); return any(r[0] == 'FAIL' for r in R)


def make(a):
    import edit_sound as E
    L = Plan(a.plan, size=a.size); out = os.path.abspath(a.out); tag = '_' + a.name if a.name else ''; a.jobs = a.jobs or (6 if L.big == 1 else 3)
    if L.track and a.song: raise ValueError('the plan has its own track: leave out --song')
    if os.path.normcase(os.path.realpath(out)).startswith(os.path.normcase(os.path.realpath(PACK)) + os.sep): print('OUT lies inside the skills folder. Name a work folder somewhere else', file=sys.stderr); return 2
    if a.song and not os.path.exists(a.song): raise FileNotFoundError(a.song)
    if report(check(L)): return 1
    os.makedirs(out, exist_ok=True)
    if not a.go: print('sheet ', sheet(L, out, a.ffmpeg), '| red label: the drop'); print('next   look at it, fix the plan, then the same command with --go'); return 0
    t = time.time(); pic, new = render(L, out, a.jobs, a.ffmpeg, tag); print(f'render {new} of {len(L.S)} shots, {time.time() - t:.0f} s'); w, at, S = flashes(pic, L, a.ffmpeg); code = int(w > 3); print(f'flash  worst second {w:g} at {at:.1f} s, limit 3' + (f'. TOO MANY: calm shots {S}: shorter from..to, no flash, gamma nearer to its neighbour' if code else ''))
    f = os.path.join(out, f'fx{tag}.wav'); print('sound ', E.effects(L, f)); final = os.path.join(out, f'final{tag}.mp4'); print('sound ', E.mux(L, pic, f, final, a.song, a.ffmpeg, L.track))
    if L.big > 1: H_ = sorted({min(v['h'], v['w'] * 9 // 16) for v in L.V.values() if v['there']}); print(f'size   {L.w}x{L.h}. Words, 3D and credits are drawn at this size. Clips are {H_[0]} to {H_[-1]} lines high' + (', enlarged with Lanczos and light sharpening: not native 4K' if H_[0] < 2160 else ''))
    Q = L.P.get('credits') or {}; T = [music(L), '', 'Clips, cut, cropped and recoloured:'] + [f"- {v['author']}, {v['licence']} {v.get('link', '')}".rstrip() for k, v in Q.items() if any(c.get('clip') == k for c in L.S)] + ([''] + L.P['notes'] if L.P.get('notes') else []); tx = os.path.join(out, f'description{tag}.txt'); open(tx, 'w', encoding='utf-8').write('\n'.join(T) + '\n'); print('text  ', tx, 'must go into the description'); mb = os.path.getsize(final) / 1e6; print(f'final  {final} ({mb:.1f} MB)')
    if mb > a.mb and L.big == 1: k = int(a.mb * 8000 / L.sec * .9) - 192; s = os.path.join(out, f'share{tag}.mp4'); subprocess.run([a.ffmpeg, '-v', 'error', '-y', '-i', final, '-c:v', 'libx264', '-preset', 'medium', '-b:v', f'{k}k', '-maxrate', f'{int(k * 1.6)}k', '-bufsize', f'{k * 2}k', '-pix_fmt', 'yuv420p', '-c:a', 'copy', '-movflags', '+faststart', s], check=True); print(f'share  {s} ({os.path.getsize(s) / 1e6:.1f} MB)')
    if not a.song and not L.track: print(f"song   not in the film. In the app: move the song until the drop falls on {L.B * L.e:.2f} s")
    return code


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True); q = s.add_parser('draft'); q.add_argument('dir'); q.add_argument('song'); q.add_argument('plan'); q = s.add_parser('check'); q.add_argument('plan'); q.add_argument('--no-files', action='store_true'); q = s.add_parser('make'); q.add_argument('plan'); q.add_argument('out'); q.add_argument('--go', action='store_true'); q.add_argument('--song'); q.add_argument('--jobs', type=int); q.add_argument('--size', choices=sorted(SIZES)); q.add_argument('--name', default=''); q.add_argument('--mb', type=float, default=28); q.add_argument('--ffmpeg', default=FF); a = p.parse_args(argv)
    try:
        if a.c == 'draft': n, d = draft(a.dir, a.song, a.plan); print(f'{n} shots, {d:.1f} s in {a.plan}. A start, not an edit: choose the drop, the order and every x by eye'); return 0
        if a.c == 'check': return int(report(check(Plan(a.plan, not a.no_files), not a.no_files)))
        return make(a)
    except FileNotFoundError as e: print('missing:', e, file=sys.stderr); return 2
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as e: print('stopped:', type(e).__name__, e, file=sys.stderr); return 1


if __name__ == '__main__': sys.exit(main())
