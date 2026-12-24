"""Time, stone flights and drone camera of a montage film: one unbroken take from a cube to the finished thing and back into the cube. Pure numpy.

draft()     parts in, plan out          check()    list of (FAIL or WARN, place, text)
Clock       when is what                schedule() which stone flies when, from where
Camera      place, direction, bank and lens for every frame, closed to a loop
events()    everything the sound needs, as one dict
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math, re
import numpy as np
BEATS = dict(shiver=1, hop=2, slam=3, fold=4.5, flat=7, ripple=7, stones=9, last=22, hush=23, wave=24, sky=26, title=36, title_lock=43.5, rewind=47, cube=53, end=56)
PLACE = dict(BEATS, title=38, title_lock=45.5, rewind=49, cube=55, end=58)
KINDS = ('object', 'place'); HEX = re.compile(r'#[0-9a-fA-F]{6}$')
ACTORS = ('birds', 'drone', 'balloon', 'lanterns')
SUN = dict(start=(150, 38), end=(230, 10.5))                    # azimuth and height of the sun before and after the light wave
LOOK = dict(stone='#a9abb0', back='#4c4d4f', line='#101114', hot='#ff8a2a', copper='#b4603a', wave='#ffe2b0', letters='brass', fog=1., exposure=0., sun=1., bloom=1.)
METALS = dict(brass=('#eec27a', 1, .40), steel=('#b9bec6', 1, .30), copper=('#c06a42', 1, .30), plaster=('#ece6da', 0, .55), black=('#111216', 0, .25), glow=('#ffb060', 0, .4))


def ease(u): u = np.clip(u, 0, 1); return u * u * u * (u * (u * 6 - 15) + 10)
def box(parts): P = [p for p in parts if not p.get('stage')] or parts; lo = np.min([p['lo'] for p in P], 0); hi = np.max([p['hi'] for p in P], 0); return lo, hi, float(np.linalg.norm(hi - lo))


# ---------------------------------------------------------------- plan
OBJECT = [dict(beat=0, on='cube', az=0, el=20, r=1.), dict(beat=3.6, on='cube', az=9, el=13, r=.93), dict(beat=7.5, on='cube', az=30, el=36, r=1.9), dict(beat=10.5, az=62, el=9, r=1.02, z=.30), dict(beat=14.5, az=125, el=19, r=.80, z=.35), dict(beat=18.5, az=200, el=33, r=.98, z=.45), dict(beat=22, az=262, el=11, r=1.05), dict(beat=24.4, az=275, el=8, r=.98), dict(beat=27, az=318, el=6, r=.78, z=.42), dict(beat=29, az=372, el=9, r=.40, z=.5, roll=-9), dict(beat=31, az=412, el=24, r=.33, z=.7, roll=6), dict(beat=33.4, az=455, el=74, r=.80), dict(beat=35.6, az=520, el=20, r=.46, z=.6, roll=12), dict(beat=38.5, az=618, el=7, r=.92, z=.5), dict(beat=42, az=704, el=6, r=1.28, on='title'), dict(beat=46.6, az=716, el=8, r=1.36, on='title'), dict(beat=50, az=722, el=30, r=1.18, z=.25), dict(beat=53, on='cube', az=720, el=17, r=1.12)]


def heart(parts):
    """The box that holds the thing itself in a scene with ground, far houses and sky things."""
    P = [p for p in parts if not p.get('stage')] or parts; c = np.array([p['at'] for p in P]); w = np.array([p['diag'] for p in P]); m = np.median(c, 0); d = np.linalg.norm((c - m)[:, :2], axis=1); q = np.quantile(d, .80); L = [p for p, x in zip(P, d) if x <= 1.7 * q + 1e-6 and p['diag'] < 4.5 * q + 1e-6]
    if len(L) < .5 * len(P) or len(L) == len(P): return None
    lo, hi, _ = box(L); return [[round(float(x), 3) for x in lo], [round(float(x), 3) for x in hi]]


def mark(P, parts):
    """Parts outside the box P['core'] are backdrop: no stones, they come with the light wave."""
    C = P.get('core')
    if not C: return parts
    lo, hi = np.array(C[0]), np.array(C[1]); e = .02 * np.linalg.norm(hi - lo)
    for p in parts:
        if (np.array(p['lo']) < lo - e).any() or (np.array(p['hi']) > hi + e).any(): p['stage'] = p['back'] = True
    return parts


FLAT = {29: dict(el=5, r=.56, z=.38, az=356), 31: dict(el=12, r=.46, z=.5, az=404), 33.4: dict(el=42, r=.74), 35.6: dict(el=9, r=.5, z=.45, az=512), 10.5: dict(el=24, r=.84), 14.5: dict(r=.70, el=31), 18.5: dict(r=.78, el=40)}


def draft(parts, model='', seconds=28, bpm=120, title=None, stones=1600, kind='object', start='1 CUBE'):
    k = seconds * bpm / 60 / 56; az = 35; way = [dict(w) for w in OBJECT]
    if [p for p in parts if not p.get('stage')]:
        lo, hi, _ = box(parts); sx, sy, sz = hi - lo; az = 76 if sx > 1.25 * sy else -14 if sy > 1.25 * sx else 35            # the letters shot looks at the narrow end: fills an upright picture
        if sz < .62 * math.hypot(sx, sy): way = [dict(w, **FLAT.get(w['beat'], {})) for w in way]
    return dict(mode='montage', model=model, kind=kind, bpm=bpm, fps=60, size=[1080, 1920], seed=3, stones=stones, start=start, title=title, az=az, look=dict(LOOK), beats={a: round(b * k * 4) / 4 for a, b in BEATS.items()}, flight=[dict(w, beat=round(w['beat'] * k, 2)) for w in way], skip=[], actors=[dict(model='birds', count=11), dict(model='drone'), dict(model='balloon'), dict(model='lanterns', count=24)], moves=[], counts=[c for c in (500, 1000, 1500, 2000, 2500) if c < .9 * stones][:3])


def check(P, parts=None):
    R = []; add = lambda *a: R.append(a); B = {**BEATS, **P.get('beats', {})}
    if not P.get('model'): add('FAIL', 'model', 'say which file is built')
    if not 60 <= P.get('bpm', 0) <= 200: add('FAIL', 'bpm', 'between 60 and 200')
    if P.get('kind', 'object') not in KINDS: add('FAIL', 'kind', 'object (seen from outside) or place (the drone flies through it)')
    if not 60 <= P.get('stones', 0) <= 6000: add('FAIL', 'stones', '60 to 6000')
    for k, v in P.get('look', {}).items():
        if k in ('stone', 'back', 'line', 'hot', 'copper', 'wave') and not HEX.match(str(v)): add('FAIL', f'look.{k}', f'"{v}" is not a colour like #ff8a2a')
        if k == 'letters' and v not in METALS: add('FAIL', 'look.letters', 'use ' + ', '.join(METALS))
    o = ['shiver', 'hop', 'slam', 'fold', 'flat', 'stones', 'last', 'hush', 'wave', 'title', 'title_lock', 'rewind', 'cube', 'end']
    for a, b in zip(o, o[1:]):
        if B[a] >= B[b]: add('FAIL', 'beats', f'{a} ({B[a]}) must come before {b} ({B[b]})')
    for w in ('start', 'title'):
        for t in str(P.get(w) or '').split('|'):
            if len(t.replace('{stones}', '1,234')) > 12: add('WARN', w, f'"{t}" is long: 3D letters read best up to 12 a line')
        if str(P.get(w) or '').count('|') > 1: add('FAIL', w, 'two lines at most')
    F = P.get('flight') or []
    if len(F) < 4: add('FAIL', 'flight', 'at least four points')
    for i, w in enumerate(F):
        if 'at' not in w and not all(k in w for k in ('az', 'el', 'r')): add('FAIL', f'flight {i + 1}', 'needs at + look, or az + el + r')
        if i and w.get('beat', 0) <= F[i - 1].get('beat', 0): add('FAIL', f'flight {i + 1}', 'beats must rise')
    for i, w in enumerate(P.get('actors', [])):
        if w.get('model') not in ACTORS: add('FAIL', f'actor {i + 1}', 'model is one of ' + ', '.join(ACTORS))
    for i, w in enumerate(P.get('moves', [])):
        if not w.get('parts') or not ('sway' in w or ('turn' in w and 'pivot' in w)): add('FAIL', f'move {i + 1}', 'needs parts, and sway or pivot + turn'); continue
        if 'turn' in w:
            q = [x[0] for x in w['turn']]
            if sorted(set(q)) != q: add('FAIL', f'move {i + 1}', 'beats must rise')
            if w['turn'][0][1] % 360 or w['turn'][-1][1] % 360: add('FAIL', f'move {i + 1}', 'starts and ends at 0 or full turns, or the parts miss their place')
            if q[0] < B['last'] or q[-1] > B['rewind']: add('FAIL', f'move {i + 1}', 'turns only between last and rewind')
        if parts is not None and not any(__import__('fnmatch').fnmatch(p.get('name', ''), g) for p in parts for g in w['parts']): add('FAIL', f'move {i + 1}', 'no part has such a name')
    for i, c in enumerate(P.get('counts', [])):
        if not isinstance(c, int) or c < 10: add('FAIL', f'count {i + 1}', 'whole numbers from 10 up')
    if not 0 <= P.get('debris', 150) <= 400: add('FAIL', 'debris', '0 to 400: every piece is a real rigid body')
    n = B['end'] * 60 / max(1, P.get('bpm', 120))
    if n > 45: add('WARN', 'length', f'{n:.0f} s: loops under 35 s are seen to the end more often')
    if parts is not None and not [p for p in parts if not p.get('stage')]: add('FAIL', 'model', 'no visible part')
    return R


class Clock:
    """Film time and build time. The build clock runs with the film, stands still in the flight and runs back in the rewind."""
    def __init__(s, P):
        s.P = P; s.fps = P.get('fps', 60); s.beat = 60 / P['bpm']; s.b = {**BEATS, **P.get('beats', {})}; s.t = {k: v * s.beat for k, v in s.b.items()}; s.n = int(round(s.t['end'] * s.fps)); s.sec = s.n / s.fps; T = np.arange(s.n) / s.fps; t = s.t; s.T = T; s.closed = t['fold'] - .46
        u = np.clip((T - t['rewind']) / (t['cube'] - t['rewind']), 0, 1); top = t['last'] + .6; q = (u ** 1.7 * (2.7 - 1.7 * u ** .6)).clip(0, 1); q = u * u * (3 - 2 * u) * .55 + .45 * u ** 1.5; s.build = np.where(T < t['rewind'], np.minimum(T, top), top + (s.closed - .05 - top) * q)
        a = t['title_lock'] + .5; q2 = np.clip(u / .62, 0, 1); s.title = np.where(T < t['rewind'], np.minimum(T, a), a + (t['title'] - .6 - a) * q2 * q2 * (3 - 2 * q2))
        d = t['fold'] - .5 * s.beat; e = t['flat'] - .2 * s.beat; back = t['cube'] - .4 * s.beat; s.start = np.where(T < e + .1, 1 - np.clip((T - d) / (e - d), 0, 1), np.clip((T - back) / (1.6 * s.beat), 0, 1))
        s.hop = s._hop(T)
    def _hop(s, T):
        """Height, squash and tilt of the closed cube, in cube sizes."""
        t = s.t; z = np.zeros(len(T)); q = np.ones(len(T)); r = np.zeros(len(T)); a, b = t['hop'], t['slam']; u = (T - a) / (b - a); m = (u >= 0) & (u < 1); up = np.where(u < .55, np.sin(np.clip(u / .55, 0, 1) * np.pi / 2), 1 - np.clip((u - .55) / .45, 0, 1) ** 2.4); z[m] = 1.15 * up[m]; r[m] = np.pi / 2 * ease(u[m])
        w = (T - (a - .16)) / .16; m = (w >= 0) & (w < 1); q[m] = 1 - .22 * np.sin(np.pi / 2 * w[m]); m = (u >= 0) & (u < .3); q[m] = 1 + .14 * np.sin(np.pi * u[m] / .3); d = T - b; m = d >= 0; q[m] = 1 - .42 * np.exp(-d[m] / .13) * np.cos(d[m] * 34); d = T - t['shiver']; m = (d >= 0) & (d < .75 * s.beat * 1.2); r[m] += .055 * np.sin(d[m] * 70) * np.sin(np.pi * d[m] / (.9 * s.beat)); c = T - t['cube']; m = c >= 0; q[m] = 1 - .26 * np.exp(-c[m] / .12) * np.cos(c[m] * 34); return z, q, r
    def inverse(s, tb):
        """Film time at which the rewind passes a moment of the build."""
        m = s.T >= s.t['rewind']; return np.interp(-np.asarray(tb, float), -s.build[m], s.T[m])


# ---------------------------------------------------------------- stones
def grid(t, g): return np.round(np.asarray(t) / g) * g


def schedule(C, P, K, lo, hi, D, kind='model'):
    """C: at (n,3), diag (n), floor (n, bool). Adds t0, t1, src, mid, rot, w for every stone."""
    n = len(C['at']); R = np.random.default_rng([P.get('seed', 3), n, len(kind)]); at = np.asarray(C['at'], float); dg = np.asarray(C['diag'], float); mid = (lo + hi) / 2; b = K.beat; h = max(1e-9, hi[2] - lo[2]); w = np.minimum(1, (dg / D) ** .8 * 2.2); out = at - mid; out[:, 2] = 0; rad = np.linalg.norm(out, axis=1); dirs = out / np.maximum(rad, 1e-9)[:, None]; big = rad.max() + 1e-9; az = (np.arctan2(out[:, 1], out[:, 0]) / 2 / np.pi) % 1
    if kind == 'title': a0, a1 = K.t['title'], K.t['title_lock']; k = at @ np.asarray(C['along']); k = (k - k.min()) / max(1e-9, np.ptp(k)); key = .62 * k + .25 * (at[:, 2] - at[:, 2].min()) / max(1e-9, np.ptp(at[:, 2])) + .13 * R.random(n)
    else: a0, a1 = K.t['stones'], K.t['last'] - b; key = .74 * (at[:, 2] - lo[2]) / h + .12 * az + .08 * rad / big + .10 * R.random(n) - .10 * w
    fl = np.asarray(C.get('floor', np.zeros(n, bool))); o = np.argsort(np.argsort(np.where(fl, -9, key))); m = max(1, (~fl).sum()); q = (o - fl.sum() + .5) / m; t1 = a0 + (a1 - a0) * np.clip(q, 0, 1) ** (1 / 1.45); g = np.where(w > .42, b / 4, np.where(w > .18, b / 8, b / 16)); t1 = grid(t1, g); dur = R.uniform(.62, 1.05, n) + .35 * w
    if fl.any(): t1[fl] = K.t['ripple'] + .25 * b + (K.t['stones'] - K.t['ripple']) * (rad[fl] / big) ** .9; t1[fl] = grid(t1[fl], b / 16); dur[fl] = .34
    last = None
    if kind != 'title' and m > 3: c = np.where(~fl, at[:, 2] / h + .9 * np.minimum(w, .5), -9); last = int(np.argmax(c)); t1[last] = K.t['last']; dur[last] = 1.5; w[last] = 1
    if kind == 'title': late = np.argsort(t1)[-1]; t1[late] = K.t['title_lock']; w = np.minimum(1, w * 1.2)
    side = np.cross(dirs, [0, 0, 1.]); ground = lo[2] + .01 * D; src = at + dirs * R.uniform(.05, .26, n)[:, None] * D + side * R.uniform(-.14, .14, n)[:, None] * D; src[:, 2] = ground + R.uniform(0, .03, n) * D; md = at + dirs * R.uniform(.05, .15, n)[:, None] * D + side * R.uniform(-.05, .05, n)[:, None] * D; md[:, 2] = at[:, 2] + R.uniform(.05, .16, n) * D; rot = R.normal(size=(n, 3)); rot = rot / np.linalg.norm(rot, axis=1)[:, None] * R.uniform(.7, 2.6, n)[:, None] * (1 - .55 * w)[:, None]
    if fl.any(): s = np.asarray(C['tile']) if 'tile' in C else dg / 1.5; hinge = np.where(np.abs(dirs[:, :1]) > np.abs(dirs[:, 1:2]), np.sign(dirs[:, :1]) * [[1, 0, 0]], np.sign(dirs[:, 1:2]) * [[0, 1, 0]]); src[fl] = (at - hinge * np.asarray(s)[:, None])[fl]; md[fl] = (at - hinge * np.asarray(s)[:, None] * .5 + np.array([0, 0, 1.]) * np.asarray(s)[:, None] * .62)[fl]; rot[fl] = (np.cross(hinge, [0, 0, 1.]) * np.pi)[fl]
    if last is not None: src[last] = at[last] + np.array([0, 0, 1.]) * D * .55 + dirs[last] * D * .1; md[last] = at[last] + np.array([0, 0, 1.]) * D * .20; rot[last] = [0, 0, 2.4]
    if kind == 'title': f = np.asarray(C['front']); src = at + f * R.uniform(.02, .22, n)[:, None] * D + side * R.uniform(-.10, .10, n)[:, None] * D; src[:, 2] = ground; md = at + f * R.uniform(.02, .10, n)[:, None] * D; md[:, 2] = at[:, 2] + R.uniform(.03, .09, n) * D
    up = np.array([0, 0, 1.]); hop = (up * .34 + dirs * .30 + side * R.uniform(-.12, .12, n)[:, None]) * np.minimum(dg, .05 * D)[:, None] * R.uniform(.6, 1.1, n)[:, None]
    if fl.any(): hop[fl] = up * (np.asarray(C['tile']) if 'tile' in C else dg / 1.5)[fl][:, None] * .10
    if last is not None: hop[last] = up * .030 * D
    return dict(C, t0=np.maximum(t1 - dur, K.closed + .02), t1=t1, src=src, mid=md, rot=rot, w=w, last=last, hop=hop)


# ---------------------------------------------------------------- letters
def letter(T, a, o, h, way='rise', out='pop', sign=1., jump=None, lead=None):
    """One letter for every film second. It stands still between coming (a) and leaving (o): only its height, squash and turn change, never its place.
    way 'rise': springs out of the ground. 'drop': falls, lands at a, bounces once. out 'pop': ducks, hops up spinning, gone. 'home': ducks, leaps to the cube.
    jump: thrown up by a hit at this second. lead: it already stands from the start until o, and comes back at a (the loop)."""
    n = len(T); z = np.zeros(n); q = np.ones(n); s = np.ones(n); tilt = np.zeros(n); roll = np.zeros(n); spin = np.zeros(n); go = np.zeros(n); d = T - a; e = T - o; FALL, RISE, DUCK = .34, .17, .09
    if way == 'rise':
        u = np.clip(d / RISE, 0, 1); m = (d >= 0) & (d < RISE); q[m] = 1.30 * np.sin(np.pi / 2 * u[m]) + 1e-3; spin[m] = (1 - u[m]) ** 2 * 1.3 * sign; m = d >= RISE; q[m] = 1 + .30 * np.exp(-(d[m] - RISE) / .085) * np.cos((d[m] - RISE) * 31); show = d >= 0
    else:
        u = np.clip((d + FALL) / FALL, 0, 1); m = (d >= -FALL) & (d < 0); z[m] = 2.6 * h * (1 - u[m] ** 2); s[m] = np.clip(u[m] * 3.2, 1e-3, 1); q[m] = 1 + .22 * u[m]; tilt[m] = -.55 * (1 - u[m]); spin[m] = 1.5 * (1 - u[m]) * sign; m = d >= 0; q[m] = 1 - .40 * np.exp(-d[m] / .085) * np.cos(d[m] * 33); x = np.clip((d - .06) / .20, 0, 1); z += h * .13 * 4 * x * (1 - x); roll += .10 * sign * np.sin(np.pi * x) * (1 - x); show = d >= -FALL
    if lead is not None: show = show | (e < DUCK + .30); early = T < a; q[early] = 1; spin[early] = 0; z[early] = 0; s[early] = 1; tilt[early] = 0
    if jump is not None:
        x = np.clip((T - jump) / .30, 0, 1); z += h * .55 * 4 * x * (1 - x); roll += .42 * sign * np.sin(np.pi * x); tilt += -.25 * np.sin(np.pi * x); c = T - jump - .30; m = (c >= 0) & (e < 0); q[m] -= .30 * np.exp(-c[m] / .08) * np.cos(c[m] * 33)
    u = np.clip(e / DUCK, 0, 1); live = (T < a) if lead is not None else np.ones(n, bool); m = live & (e >= 0); q[m] = 1 - .32 * np.sin(np.pi / 2 * u[m])
    if out == 'pop':
        u = np.clip((e - DUCK) / .27, 0, 1); m = live & (e >= DUCK); z[m] = 1.25 * h * np.sin(np.pi / 2 * u[m]); q[m] = .68 + .72 * np.minimum(1, u[m] * 5) - .40 * np.maximum(0, u[m] - .2); s[m] = np.maximum(1e-3, 1 - u[m] ** 2.4); spin[m] = np.pi * 1.2 * u[m] ** 1.3 * sign; gone = live & (u >= 1)
    else:
        u = np.clip((e - DUCK) / .55, 0, 1); m = live & (e >= DUCK); go[m] = u[m] ** 2.1; z[m] = 1.5 * h * np.sin(np.pi * u[m] ** .9); q[m] = .68 + .62 * np.minimum(1, u[m] * 5) - .30 * np.maximum(0, u[m] - .2); s[m] = np.maximum(1e-3, 1 - .85 * u[m] ** 2.6); spin[m] = 2.8 * u[m] ** 1.4 * sign; tilt[m] = -.5 * np.sin(np.pi * u[m]); gone = live & (u >= 1)
    return dict(show=show & ~gone, z=z, wide=s / np.sqrt(np.maximum(q, .25)), tall=s * q, tilt=tilt, roll=roll, spin=spin, go=go)


def landings(K, n, a=None, b=None):
    """When the letters of the title land: one after the other on the beat grid, the last one on the title hit."""
    a, b = K.t['title'] if a is None else a, K.t['title_lock'] if b is None else b; g = K.beat / 4; t = b - (b - a) * (np.arange(n)[::-1] / max(1, n)) ** 1.15; t = grid(t, g); t[-1] = b
    for i in range(n - 2, -1, -1): t[i] = min(t[i], t[i + 1] - g / 2)
    return t


def hits(P, K, groups):
    """(film second, strength) of everything that makes the finished part shake like jelly."""
    t = K.t; H = [(t['flat'], .030), (t['last'], .060), (t['wave'], .028)] + ([(t['title_lock'], .034)] if P.get('title') else [])
    for nm, G in groups:
        I = np.where(G['w'] > .30)[0]; I = I[np.argsort(-G['w'][I])][:40]; H += [(float(G['t1'][i]), .008 + .010 * float(G['w'][i])) for i in I]
    return sorted(H)


def jelly(K, H, hz=5.6, fall=.13):
    """Squash for every frame: down first, then over, then still."""
    W = np.zeros(K.n)
    for t, a in H: d = K.T - t; m = d >= 0; W[m] += a * np.exp(-d[m] / fall) * np.sin(2 * np.pi * hz * d[m] + .35)
    return np.clip(W, -.05, .075)


def place(S, t):
    """Position of the stones at one moment of the build clock (the same sum as in the node group)."""
    u = np.clip((t - S['t0']) / np.maximum(1e-6, S['t1'] - S['t0']), 0, 1)[:, None]; w = .3 * u * u * (3 - 2 * u) + .7 * u ** 3; return (1 - w) ** 2 * S['src'] + 2 * w * (1 - w) * S['mid'] + w * w * np.asarray(S['at'])


# ---------------------------------------------------------------- camera
def basis(az, el):
    a, e = np.radians(az), np.radians(el); b = np.stack([np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)], -1); r = np.stack([np.cos(a), np.sin(a), np.zeros_like(a)], -1); return r, np.cross(b, r), b


def curve(t, X, T, end):
    """Smooth curve through points, closed: the last point leads into the first."""
    t = np.asarray(t, float); X = np.asarray(X, float); X = X[:, None] if X.ndim == 1 else X; tt = np.r_[t[-2:] - end, t, t[:2] + end]; Y = np.r_[X[-2:], X, X[:2]]; d = np.diff(Y, axis=0) / np.diff(tt)[:, None]; h = np.diff(tt)[:, None]; m = np.zeros_like(Y); m[1:-1] = (d[:-1] * h[1:] + d[1:] * h[:-1]) / (h[:-1] + h[1:]); flat = np.sign(d[:-1]) * np.sign(d[1:]) <= 0; lim = 2.2 * np.minimum(np.abs(d[:-1]), np.abs(d[1:])); m[1:-1] = np.where(flat, .35 * m[1:-1], np.clip(m[1:-1], -lim, lim)); i = np.clip(np.searchsorted(tt, T, 'right') - 1, 1, len(tt) - 3); H = h[i]; u = ((T - tt[i]) / H[:, 0])[:, None]; return (2 * u ** 3 - 3 * u * u + 1) * Y[i] + (u ** 3 - 2 * u * u + u) * H * m[i] + (3 * u * u - 2 * u ** 3) * Y[i + 1] + (u ** 3 - u * u) * H * m[i + 1]


def soft(X, s):
    """Gaussian blur over time on a closed loop."""
    n = len(X); k = np.minimum(np.arange(n), n - np.arange(n)); g = np.exp(-.5 * (k / s) ** 2); g /= g.sum(); Y = X.reshape(n, -1); return np.real(np.fft.ifft(np.fft.fft(Y, axis=0) * np.fft.fft(g)[:, None], axis=0)).reshape(X.shape)


class Camera:
    def __init__(s, P, K, lo, hi, D, cube):
        s.W, s.H = P.get('size', [1080, 1920]); s.lo, s.hi, s.D = lo, hi, D; mid = (lo + hi) / 2; half = (hi - lo) / 2; s.cube = cube; s.tall = hi[2] - lo[2] > .62 * np.linalg.norm((hi - lo)[:2]); lines = len(str(P.get('title') or '').split('|')); c0 = np.array([mid[0], mid[1], cube['z'] + cube['s'] * .5]); a0 = P.get('az', 35); end = K.sec; t, A, L, F, Ro = [], [], [], [], []; prev = None; s.title = None
        def need(az, el, lo_, hi_, fov, wide=.92, high=.62):
            r, u, b = basis(np.float64(az), np.float64(el)); X = np.array([[(lo_, hi_)[m[j]][j] for j in range(3)] for m in np.ndindex(2, 2, 2)]) - (lo_ + hi_) / 2; th = math.tan(math.radians(fov) / 2); tw = th * s.W / s.H; return float(np.max(X @ b + np.maximum(np.abs(X @ r) / (tw * wide), np.abs(X @ u) / (th * high))))
        def add(beat, pos, look, fov, roll): t.append(beat * K.beat); A.append(pos); L.append(look); F.append(fov); Ro.append(roll)
        for w in P['flight']:
            fov = w.get('fov', 50)
            if 'at' in w: q = lambda v: mid + np.array([v[0], v[1], 0]) * half + np.array([0, 0, (v[2] - .5) * 2 * half[2]]); add(w['beat'], q(w['at']), q(w.get('look', [0, 0, .5])), fov, w.get('roll', 0)); prev = None; continue
            def sph(az, el, r, on, z):
                if on == 'cube': e = cube['s'] * np.array([.5, .5, .5]); d = need(a0 + az, el, c0 - e, c0 + e, fov, .60, .46); look = c0 + np.array([0, 0, cube['s'] * .12])
                elif on == 'title' and P.get('title'):                          # room for the letters: under a tall thing, over a flat one
                    a, b = lo.copy(), hi.copy(); g = (hi[2] - lo[2]); w_ = np.linalg.norm(half[:2]) * 2; add_ = w_ * (.16 if s.tall else .24) * lines
                    if s.tall: a[2] -= add_
                    else: b[2] += add_ + .1 * g
                    d = need(a0 + az, el, a, b, fov, .92, .70); look = np.array([mid[0], mid[1], (a[2] + b[2]) / 2])
                else: d = need(a0 + az, el, lo, hi, fov); look = np.array([mid[0], mid[1], lo[2] + (hi[2] - lo[2]) * z])
                return look + basis(np.float64(a0 + az), np.float64(el))[2] * d * r, look
            now = (w['az'], w['el'], w['r'], w.get('on'), w.get('z', .5), w['beat'], w.get('roll', 0), fov)
            if prev is not None and prev[3] == now[3] or prev is not None and abs(now[0] - prev[0]) > 50:      # long arcs get points between, or the path would cut through the thing
                k = int(abs(now[0] - prev[0]) // 45)
                for j in range(1, k + 1): u = j / (k + 1); p0, l0 = sph(*[x + (y - x) * u for x, y in zip(prev[:3], now[:3])], prev[3], prev[4]); p1, l1 = sph(*[x + (y - x) * u for x, y in zip(prev[:3], now[:3])], now[3], now[4]); add(prev[5] + (now[5] - prev[5]) * u, p0 * (1 - u) + p1 * u, l0 * (1 - u) + l1 * u, prev[7] + (now[7] - prev[7]) * u, prev[6] + (now[6] - prev[6]) * u)
            p, l = sph(*now[:5]); add(w['beat'], p, l, fov, w.get('roll', 0)); prev = now
            if w.get('on') == 'title' and s.title is None: s.title = len(t) - 1
        T = K.T; f = K.fps; s.pos = soft(curve(t, A, T, end), .16 * f); s.look = soft(curve(t, L, T, end), .16 * f); s.fov = soft(curve(t, F, T, end), .2 * f)[:, 0]; roll = soft(curve(t, Ro, T, end), .25 * f)[:, 0]; ph = T / end * 2 * np.pi; s.pos += np.stack([np.sin(3 * ph + 1) + .6 * np.sin(7 * ph), np.sin(4 * ph + 2) + .6 * np.sin(6 * ph + 1), np.sin(5 * ph) + .5 * np.sin(8 * ph + 2)], 1) * .0016 * np.linalg.norm(s.pos - s.look, axis=1)[:, None]
        s.t, s.A, s.f, s.roll, s.bank = t, A, f, roll, P.get('bank', 5.); s.frame()
    def frame(s):
        """Directions, bank and speed from the path."""
        f, roll = s.f, s.roll
        v = (np.roll(s.pos, -1, 0) - np.roll(s.pos, 1, 0)) * f / 2; a = soft((np.roll(v, -1, 0) - np.roll(v, 1, 0)) * f / 2, .12 * f); b = s.pos - s.look; s.dist = np.linalg.norm(b, axis=1); b /= s.dist[:, None]; up = np.tile([0, 0, 1.], (len(s.pos), 1)); steep = np.abs(b[:, 2]) > .985; r = np.cross(up, b)
        if steep.any():                                                          # straight up or down: carry the last good side along
            for i in np.where(steep)[0]: r[i] = r[i - 1] - b[i] * (r[i - 1] @ b[i])
        r /= np.linalg.norm(r, axis=1)[:, None]; r = soft(r, .10 * f); r -= b * np.einsum('ij,ij->i', r, b)[:, None]; r /= np.linalg.norm(r, axis=1)[:, None]; u = np.cross(b, r); lat = np.einsum('ij,ij->i', a, r) / s.D; bank = np.clip(-lat * s.bank, -13, 13); g = np.radians(soft(bank, .3 * f) + roll); s.r = r * np.cos(g)[:, None] + u * np.sin(g)[:, None]; s.u = np.cross(b, s.r); s.b = b; s.v = np.linalg.norm(v, axis=1) / s.D; s.th = np.tan(np.radians(s.fov) / 2); s.tw = s.th * s.W / s.H; 
    def shake(s, i, amp, fps, hz=62, fall=.11): m = np.arange(len(s.pos) - i) / fps; s.pos[i:] += s.u[i:] * (s.dist[i] * amp * np.exp(-m / fall) * np.sin(m * hz))[:, None]
    def project(s, X, i): v = np.asarray(X, float) - s.pos[i]; z = np.maximum(-np.einsum('...j,...j->...', v, s.b[i]), 1e-6); return np.stack([np.einsum('...j,...j->...', v, s.r[i]) / (z * s.tw[i]), np.einsum('...j,...j->...', v, s.u[i]) / (z * s.th[i])], -1), z


# ---------------------------------------------------------------- sound list
def peaks(x, low, gap):
    I = [i for i in range(1, len(x) - 1) if x[i] >= x[i - 1] and x[i] > x[i + 1] and x[i] > low]; R = []
    for i in sorted(I, key=lambda i: -x[i]):
        if all(abs(i - j) > gap for j in R): R.append(i)
    return sorted(R)


def events(P, K, C, groups, near, inside, stuff):
    """groups: list of (name, stones). near: free distance round the camera in model sizes. inside: roof over the camera, per frame."""
    f = K.fps; t = K.t; b = K.beat; ev = []; add = lambda t, k, w=.5, **x: ev.append(dict(t=round(float(t), 4), k=k, w=round(float(w), 3), **{a: (round(float(v), 3) if isinstance(v, (float, np.floating)) else v) for a, v in x.items()})); add(t['shiver'], 'shiver', .4, d=.9 * b); add(t['hop'], 'hop', .5); add(t['slam'], 'slam', .9)
    H = np.linspace(t['fold'], t['flat'] - .5 * b, 5); [add(x, 'hinge', .5, n=i + 1) for i, x in enumerate(H)]; add(t['flat'], 'flat', .8); add(t['ripple'], 'ripple', .5, d=t['stones'] - t['ripple'], n=40); add(t['last'], 'last', 1.); add(t['hush'], 'select', .5); add(t['hush'] + .1, 'hush', .5, d=t['wave'] - t['hush'] - .1); add(t['wave'], 'wave', 1., d=3.5 * b); [add(t['wave'] + (3.5 + i) * b, 'lamp', .4 + .1 * i, n=i) for i in range(3)]; S = dict(t=[], w=[], pan=[], stuff=[], group=[])
    for name, G in groups:
        i = np.clip((G['t1'] * f).round().astype(int), 0, K.n - 1); p = np.array([C.project(a, j)[0][0] for a, j in zip(G['at'], i)]); S['t'] += np.round(G['t1'], 4).tolist(); S['w'] += np.round(G['w'], 3).tolist(); S['pan'] += np.round(np.clip(p, -1, 1), 2).tolist(); S['stuff'] += list(G.get('stuff', [stuff] * len(i))); S['group'] += [name] * len(i)
        if name == 'title': add(t['title_lock'], 'title_lock', .8)
    v = C.v / max(1e-9, np.percentile(C.v, 99.5)); sp = np.clip(v, 0, 1); nr = np.clip(1 - np.asarray(near) / .16, 0, 1)
    for i in peaks(soft(sp, .15 * f), .42, .9 * f): j = min(K.n - 1, i + 12); q = np.sign(C.r[i] @ (C.pos[(i + 1) % K.n] - C.pos[i - 1])) or 1.; add(i / f, 'whoosh', float(sp[i]), d=1.3 - .5 * float(sp[i]), pan=-.7 * q, pan1=.7 * q)
    for i in peaks(nr * sp, .25, .4 * f): add(i / f, 'pass', float(nr[i] * sp[i]), pan=0.)
    ins = np.asarray(inside, bool); [add(i / f, 'sky', .8) for i in range(1, K.n) if ins[i - 1] and not ins[i] and ins[max(0, i - 20):i].all() and not ins[i:i + 20].any() and t['wave'] < i / f < t['rewind']]; add(t['rewind'], 'rewind', 1., d=t['cube'] - t['rewind']); [add(K.inverse(x), 'hinge_back', .4, n=5 - i) for i, x in enumerate(H[::-1])]; add(t['cube'], 'cube', .9); add(K.sec, 'end', 0); ev.sort(key=lambda e: e['t']); o = np.argsort(S['t'], kind='stable'); bk = sorted((round(float(x), 4), w_, p_) for x, w_, p_, g_ in zip(K.inverse(S['t']), S['w'], S['pan'], S['group']) if g_ != 'title'); return dict(back=bk, fps=f, sec=K.sec, bpm=P['bpm'], beat=b, offset=0., seed=P.get('seed', 3), stuff=stuff, place=P.get('kind') == 'place', hop=round(b / 4, 4), ev=ev, stones={k: [v[i] for i in o] for k, v in S.items()}, speed=np.round(sp, 3).tolist(), near=np.round(nr, 3).tolist())
