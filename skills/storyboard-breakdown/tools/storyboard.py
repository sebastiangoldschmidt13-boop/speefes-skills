"""Storyboard breakdown: pencil sketch on the left, the finished film on the right, both change on the same cut.

Commands: check plan.json | cuts film.mp4 | sheet plan.json out.png [--n 12] | render plan.json out.mp4 --ffmpeg PATH [--jobs 8]
Plan: size, fps, film (video file beside the plan, or "demo"), start and end in the film,
      cuts (seconds in the film; left out = found by themselves), sketches (one picture for each scene, or left out =
      made from the middle frame of each scene), labels [left, right], paper true or false, drift 0 to 1.
The film keeps its own sound: `render` copies it when the film has some.
Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, functools, json, math, os, subprocess, sys
import cv2
import numpy as np
from motionkit import *
import motionkit as mk

SMALL = (160, 284)


# ---------- the built-in demo film, drawn, so the skill can be tried and tested without any footage
DEMO = [('#101012', 'word'), ('#d9252a', 'card'), ('#f3a7bd', 'screen'), ('#1b57d8', 'pawn'), ('#e8a11c', 'broken'), ('#101012', 'cup')]


def _poly(im, p, c, line=None, w=3): q = [np.int32(np.array(p) * 16)]; cv2.fillPoly(im, q, tuple(map(float, rgb(c))), cv2.LINE_AA, 4); cv2.polylines(im, q, True, tuple(map(float, rgb(line))), w, cv2.LINE_AA, 4) if line else None


def _pawn(im, x, y, s, rot, part='all'):
    """A turned chess pawn: profile of a lathe, shaded round."""
    a = math.radians(rot); R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]); T = lambda p: (np.array(p) @ R.T) * s + [x, y]; lathe = lambda P: [(r, v) for v, r in P] + [(-r, v) for v, r in reversed(P)]; box = lambda v0, v1, r: lathe([(v0, r * .90), (v0 + .012, r), (v1 - .012, r), (v1, r * .90)])
    head = [(math.cos(v) * .19, math.sin(v) * .19 - .53) for v in np.linspace(0, 6.28, 48)]; body = lathe([(v, .095 + .02 * abs(u - .15) + .15 * u ** 2.6) for u in np.linspace(0, 1, 16) for v in [-.32 + .60 * u]])
    if part != 'top':
        lit(im, mask_of(im, [T(body)]), '#e9e2d2')
        if part == 'base': r = np.random.default_rng(4); q = [(-.10 + .025 * k, -.32 + r.uniform(-.045, .03)) for k in range(9)]; _poly(im, T(q + [(.10, -.25), (-.10, -.25)]), '#b9ad97')
        for v0, v1, r in ((.27, .315, .26), (.315, .39, .31), (.39, .47, .35)): lit(im, mask_of(im, [T(box(v0, v1, r))]), '#f4eee0')
    if part != 'base': lit(im, mask_of(im, [T(head)]), '#f7f2e6'); lit(im, mask_of(im, [T(box(-.365, -.325, .155))]), '#f4eee0'); lit(im, mask_of(im, [T(box(-.325, -.285, .20))]), '#e9e2d2')


def _hand(im, x, y, s, lean, bend, col='#7c1016'):
    """An open hand reaching up: sleeve, palm, four jointed fingers and a thumb, each a tapered capsule."""
    a = math.radians(lean); R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]); T = lambda p: np.array(p) @ R.T * s + [x, y]
    cap = lambda *q: T(capsule(*q))
    P = [cap((0, 1.6), (0, .30), .30, .22), T([(-.27, .34), (-.31, -.05), (-.24, -.22), (.24, -.22), (.30, .0), (.22, .36)])]
    for k, (fx, L) in enumerate(((-.23, .40), (-.08, .50), (.075, .47), (.22, .34))): w = (fx * 1.1) + bend * .25; m = (fx + L * .62 * math.sin(w), -.16 - L * .62 * math.cos(w)); w2 = w + bend * (.9 + .15 * k); P += [cap((fx, -.12), m, .085, .075), cap(m, (m[0] + L * .55 * math.sin(w2), m[1] - L * .55 * math.cos(w2)), .075, .058)]
    P += [cap((.22, .20), (.42, .0), .095, .08), cap((.42, .0), (.50 - bend * .1, -.20), .08, .06)]; [lit(im, mask_of(im, [q]), col, rim=.15) for q in P]


def demo(t, W, H, n=1.5):
    i = min(len(DEMO) - 1, int(t / n)); u = t - i * n; c, k = DEMO[i]; im = ground(W, H, mix(c, '#ffffff', .06), mix(c, '#000000', .30)); e = back(u / .3); s = W * (1 + .05 * u); f = lambda q, y, z, col: put(im, text(q, 'sans', fit(q, 'sans', int(z), W * .84), col), W / 2, y, 1, 0, seg(u, .25, .15))
    if k == 'word': put(im, text('begin', 'sans', fit('begin', 'sans', 400, W * .8), '#ffd338'), W / 2, H * .46, .6 + .4 * e + .03 * u)
    if k == 'card':
        for j, x in enumerate((.10, .90, .30, .72, .51)): _hand(im, W * x, H * (.93 - .05 * e + .035 * math.sin(j * 2 + u * 3) + .03 * (j % 2)), W * .20, (.5 - x) * 46 + 4 * math.sin(u * 2.4 + j), .12 + .10 * math.sin(u * 3 + j * 1.7))
        L = round_rect(s * .34, s * .48, s * .03, '#17161b', 1, '#ffffff', 3).copy(); put(im, L, W / 2, H * (.45 + .4 * (1 - e)), 1, 10 + 4 * math.sin(u * 2), 1, (0, 16 * math.sin(u * 2)), shadow=(8, 20, 18, .4)); q = np.array([(math.cos(a * .785) * (.10 if a % 2 == 0 else .025), math.sin(a * .785) * (.10 if a % 2 == 0 else .025)) for a in range(8)]) * s + [W / 2, H * (.45 + .4 * (1 - e))]; _poly(im, q, '#ffffff'); f('taste', H * .20, W * .12, '#ffffff')
    if k == 'screen':
        cx, cy = W / 2, H * .45; soft_shadow(im, cx, H * .705, s * .46, s * .045, .55); bx = lambda x, y, w, h, r: mask_of(im, [[(x + (w / 2 - r) * sx + r * math.cos(v), y + (h / 2 - r) * sy + r * math.sin(v)) for sx, sy, v0 in ((1, 1, 0), (-1, 1, 1.571), (-1, -1, 3.142), (1, -1, 4.712)) for v in np.linspace(v0, v0 + 1.571, 7)]]); fl = lambda m, c, k=1.: im.__setitem__(slice(None), im * (1 - m[..., None] * k) + rgb(c) * m[..., None] * k)
        fl(bx(cx + s * .03, cy + s * .02, s * .74, s * .60, s * .05), '#8d7c66'); fl(bx(cx, cy, s * .72, s * .58, s * .05), '#efe6d6'); fl(bx(cx, cy - s * .283, s * .66, s * .010, s * .004), '#fffaf0'); fl(bx(cx, cy - s * .025, s * .62, s * .44, s * .035), '#b7a88f'); fl(bx(cx, cy - s * .02, s * .58, s * .40, s * .03), '#122010')
        w = s * .44; p = clamp(u / 1.2); fl(bx(cx, cy + s * .03, w + 10, s * .062, 5), '#b9f24a'); fl(bx(cx, cy + s * .03, w + 4, s * .050, 4), '#122010'); n = 14; [fl(bx(cx - w / 2 + w * (q + .5) / n, cy + s * .03, w / n * .74, s * .036, 2), '#b9f24a') for q in range(int(n * p + .5))]; put(im, text(f'{int(p * 100)}%', 'mono', int(W * .10), '#b9f24a'), cx, cy - s * .075); put(im, text('loading' + '.' * (int(u * 6) % 4), 'mono', int(W * .040), '#7fae35'), cx, cy + s * .115)
        M = bx(cx, cy - s * .02, s * .58, s * .40, s * .03)[..., None]; im += cv2.GaussianBlur(im * M * (im[..., 1:2] > .5), (0, 0), W * .018) * M * .9; im *= 1 - .16 * M * (np.arange(im.shape[0]) % 4 < 2)[:, None, None]; yy, xx = np.mgrid[0:im.shape[0], 0:im.shape[1]].astype(np.float32); im += M * (.10 * np.clip(1 - np.abs((xx - cx) + (yy - cy) * .6 + s * .20) / (s * .07), 0, 1))[..., None]
        [fl(bx(cx + s * (-.30 + .028 * q), cy + s * .245, s * .012, s * .036, 2), '#a3937a') for q in range(8)]; fl(bx(cx + s * .24, cy + s * .245, s * .085, s * .034, s * .012), '#cdbfa6'); fl(bx(cx + s * .315, cy + s * .245, s * .022, s * .022, s * .010), '#5fd23c' if u % .4 < .25 else '#2f6a22'); fl(bx(cx, cy + s * .325, s * .24, s * .07, 6), '#c9bba2')
        ky = cy + s * .435; fl(bx(cx, ky + s * .012, s * .80, s * .15, s * .02), '#9c8b74'); fl(bx(cx, ky, s * .80, s * .14, s * .02), '#e4d8c4')
        for r in range(3):
            for q in range(13): hit = int(u * 9) % 39 == (r * 17 + q * 5) % 39; fl(bx(cx + s * (-.35 + .0583 * q), ky + s * (-.040 + .040 * r) + (3 if hit else 0), s * .046, s * .030, 3), '#fffaf0' if not hit else '#b9f24a')
    if k == 'pawn':
        f0, f = f, lambda v: ((.12 + .5 * (v / 6) ** 1.6), .60 + .42 * (v / 6) ** 1.6)
        [cv2.fillConvexPoly(im, np.int32([(W / 2 + (a + q[0]) * W * f(b + q[1])[0], H * f(b + q[1])[1]) for q in ((0, 0), (1, 0), (1, 1), (0, 1))]), tuple(map(float, rgb('#123f9e' if (a + b) % 2 else '#2f6cf0'))), cv2.LINE_AA) for a in range(-7, 7) for b in range(6)]; soft_shadow(im, W * .53, H * .715, s * .27 * e, s * .035, .75); _pawn(im, W * .50, H * .575, s * .58 * e, 0); f = f0; f('timing', H * .22, W * .13, '#ffffff')
    if k == 'broken': g = 30 * u * W / 540; soft_shadow(im, W * .5, H * .66, s * .42, s * .05, .35); r = np.random.default_rng(9); [_poly(im, [(W * .47 + math.cos(v) * d * (.3 + u * .5) * W + math.cos(w + h) * z, H * .47 + math.sin(v) * d * (.3 + u * .5) * W + u * u * 40 + math.sin(w + h) * z) for h in (0, 2.2, 4.1)], '#efe7d6' if z > 5 else '#c9bda6') for v, d, w, z in zip(r.uniform(0, 6.28, 26), r.uniform(.15, .8, 26), r.uniform(0, 6.28, 26) + u * 5, r.uniform(2, 11, 26) * W / 540)]; _pawn(im, W * .42 - g, H * .46 - g * .3, s * .55, -38 - 6 * u, 'top'); _pawn(im, W * .52 + g, H * .50 + g * .4, s * .55, -52 + 8 * u, 'base')
    if k == 'cup':
        px = int(W * .030); y0 = H * .40 - 5 * px + (1 - e) * H * .1; B = ["..########..", "############", "#.########.#", "#.########.#", "############", "..########..", "...######...", "....####....", ".....##.....", ".....##.....", "...######...", "...######..."]
        for r, l in enumerate(B): [cv2.rectangle(im, (int(W / 2 + (q - 6) * px), int(y0 + r * px)), (int(W / 2 + (q - 5) * px) - 1, int(y0 + (r + 1) * px) - 1), tuple(map(float, rgb('#ffe27a' if q in (3, 4) else '#f0b323' if q < 8 else '#b97a10'))), -1) for q, ch in enumerate(l) if ch == '#']
        f('keep playing', H * .68, W * .12, '#ffd338')
    return np.clip(drift(im, u, n, i, .07, .10, 2.), 0, 1)


# ---------- film access
def _path(P): return os.path.join(P.get('_dir', '.'), P['film'])


@functools.lru_cache(4)
def _info(path):
    c = cv2.VideoCapture(path)
    if not c.isOpened(): raise OSError(f'cannot open {path}')
    return c.get(cv2.CAP_PROP_FPS) or 30., int(c.get(cv2.CAP_PROP_FRAME_COUNT)), int(c.get(cv2.CAP_PROP_FRAME_WIDTH)), int(c.get(cv2.CAP_PROP_FRAME_HEIGHT))


_CAP = {}


def film_frame(P, t):
    """Film picture at t seconds after the start point, as float RGB."""
    if P['film'] == 'demo': return demo(t + P.get('start', 0), 540, 960)
    p = _path(P); fps, n, _, _ = _info(p); i = min(n - 1, max(0, int(round((t + P.get('start', 0)) * fps)))); c = _CAP.setdefault(p, [cv2.VideoCapture(p), -9, None])
    if i == c[1]: return c[2]
    if not c[1] < i <= c[1] + 12: c[0].set(cv2.CAP_PROP_POS_FRAMES, i); c[1] = i - 1
    while c[1] < i:
        ok, f = c[0].read(); c[1] += 1
        if not ok: break
        c[2] = f
    if c[2] is None: raise ValueError(f'no picture at {t:.2f} s')
    if c[2].dtype == np.uint8: c[2] = c[2][..., ::-1].astype(np.float32) / 255
    return c[2]


def find_cuts(P, thr=.30):
    """Scene starts: large change of the small picture that is also a local peak. Seconds from the start point."""
    if P['film'] == 'demo': return [i * 1.5 for i in range(len(DEMO))]
    p = _path(P); fps, n, _, _ = _info(p); a, b = P.get('start', 0), P.get('end') or n / fps; c = cv2.VideoCapture(p); c.set(cv2.CAP_PROP_POS_FRAMES, int(a * fps)); D, last = [], None
    for i in range(int((b - a) * fps)):
        ok, f = c.read()
        if not ok: break
        s = cv2.resize(f, (48, 48), interpolation=cv2.INTER_AREA).astype(np.float32) / 255; h = np.concatenate([np.histogram(s[..., q], 12, (0, 1))[0] for q in range(3)]) / 2304; D.append(0 if last is None else .5 * np.abs(s - last[0]).mean() * 3 + .5 * np.abs(h - last[1]).sum() / 3); last = (s, h)
    D = np.array(D); o = [0.]
    for i in range(1, len(D)):
        lo = np.median(D[max(0, i - 12):i + 13]) + 1e-3
        if D[i] > thr * .6 and D[i] > lo * 4 and D[i] == D[max(0, i - 6):i + 7].max() and i / fps - o[-1] > .3: o.append(round(i / fps, 3))
    return o


def length(P): return (P.get('end') or (len(DEMO) * 1.5 if P['film'] == 'demo' else _info(_path(P))[1] / _info(_path(P))[0])) - P.get('start', 0)


def pencil(im, seed=1):
    """Drawing from a picture. Lines come from colour edges, so a pale figure on a pale ground still shows; the plain ground turns to paper."""
    k = 900 / im.shape[0]; im = cv2.resize(np.clip(im, 0, 1).astype(np.float32), (int(im.shape[1] * k), 900), interpolation=cv2.INTER_AREA); h, w = im.shape[:2]; lab = cv2.cvtColor(cv2.bilateralFilter(im, 7, .08, 7), cv2.COLOR_RGB2LAB) / 100
    e = np.sqrt(((cv2.GaussianBlur(lab, (0, 0), .9) - cv2.GaussianBlur(lab, (0, 0), 2.0)) ** 2).sum(2)); line = np.clip((e - .008) * 24, 0, 1) ** .8; rim = np.concatenate([lab[:, :14].reshape(-1, 3), lab[:, -14:].reshape(-1, 3), lab[:14].reshape(-1, 3)]); far = np.sqrt((((cv2.GaussianBlur(lab, (0, 0), 3) - np.median(rim, 0)) * [.7, 1, 1]) ** 2).sum(2)); obj = np.clip((far - .16) * 6, 0, 1)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32); n = clouds(w, h, seed, 14); s1 = .5 + .5 * np.sin((x + y) * .80 + n * 7); s2 = .5 + .5 * np.sin((x - y) * .74 + n * 7); L = cv2.GaussianBlur(lab[..., 0], (0, 0), 4); shade = obj * (.40 * np.clip((.70 - L) * 2.2, 0, 1) * s1 + .34 * np.clip((.42 - L) * 2.6, 0, 1) * s2 + .16 * np.clip(.85 - L, 0, 1)); loose = .05 * s1 * np.clip((y / h - .55) * 2, 0, 1) * (1 - obj)
    r = np.random.default_rng(seed).random((h, w)).astype(np.float32); o = (1 - shade - loose) * (1 - line * (.80 + .20 * r)); o = o - .05 * (r - .5) * (o < .97); return np.repeat(np.clip(.05 + o * .94, 0, 1)[..., None], 3, 2).astype(np.float32)


@functools.lru_cache(4)
def _scenes(key):
    P = json.loads(key); C = P.get('cuts') or find_cuts(P); return [c for c in C if c < length(P)]


def scenes(P): return _scenes(json.dumps(P, sort_keys=True))


@functools.lru_cache(40)
def _sketch(key, i):
    P = json.loads(key); S = P.get('sketches') or []
    if i < len(S): return mk.picture(os.path.join(P.get('_dir', '.'), S[i]))[..., :3]
    C = scenes(P) + [length(P)]; return pencil(film_frame(P, C[i] + (C[i + 1] - C[i]) * P.get('sketch_at', .6)), i)


@functools.lru_cache(4)
def desk(W, H):
    """Very dark editing timeline behind everything."""
    im = canvas(W, H, '#0a0a0c'); r = np.random.default_rng(3); C = ['#3d5a80', '#7a4b8a', '#4f7d4a', '#8a6a3a', '#6a6a72']
    for y in range(0, H, 34):
        cv2.rectangle(im, (0, y), (W, y + 1), (.09, .09, .10), -1); x = W * .22
        while x < W: w = r.integers(30, 260); cv2.rectangle(im, (int(x), y + 5), (int(x + w), y + 29), tuple(map(float, rgb(C[r.integers(0, 5)]) * .30)), -1) if r.random() < .55 else None; x += w + r.integers(4, 60)
        cv2.rectangle(im, (20, y + 12), (int(20 + r.integers(60, W * .17)), y + 20), (.16, .16, .18), -1)
    return cv2.GaussianBlur(im, (0, 0), 2.2) * .62


@functools.lru_cache(8)
def pixel_text(s, h, c):
    """Label in square pixels: small type, hard edge, enlarged without smoothing."""
    L = text(s, 'mono', 13, '#ffffff', pad=.2, stroke=0); a = (L[..., 3] > .42).astype(np.float32); k = max(1, round(h / 13)); a = cv2.resize(a, None, fx=k, fy=k, interpolation=cv2.INTER_NEAREST)[..., None]; return np.concatenate([rgb(c) * a, a], 2).astype(np.float32)


def fill(im, w, h): k = max(w / im.shape[1], h / im.shape[0]); a = cv2.resize(im, (max(w, int(round(im.shape[1] * k))), max(h, int(round(im.shape[0] * k)))), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC); y, x = (a.shape[0] - h) // 2, (a.shape[1] - w) // 2; return a[y:y + h, x:x + w]


def draw(P, t, W, H):
    C = scenes(P); i = max(j for j, c in enumerate(C) if t >= c - 1e-6); u = t - C[i]; key = json.dumps(P, sort_keys=True); im = desk(W, H).copy(); tall = H >= W; d = P.get('drift', .5); F = film_frame(P, t); asp = F.shape[0] / F.shape[1]
    fw = W * .53 if tall else min(W * .40, H * .74 / asp); fh = fw * asp
    if tall and fh > H * .62: fh = H * .62; fw = fh / asp
    sw, sh = fw * .74, fh * .74; gap = W * .025; x0 = (W - fw - sw - gap) / 2; bot = H * .46 + fh / 2 if tall else H * .53 + fh / 2; kick = 1 + .05 * (1 - out3(u / .35)); L = np.ones((int(sh), int(sw), 4), np.float32); L[..., :3] = fill(_sketch(key, i), int(sw), int(sh)); V = np.ones((int(fh), int(fw), 4), np.float32); V[..., :3] = fill(F, int(fw), int(fh)); lay = im; sx, fx = x0 + sw / 2, x0 + sw + gap + fw / 2
    put(lay, L, sx, bot - sh / 2, kick if u < .35 else 1, 0, 1, shadow=(0, 16, 24, .6)); put(lay, round_rect(fw + 6, fh + 6, 1, '#f2f2f2'), fx, bot - fh / 2); put(lay, V, fx, bot - fh / 2); A = P.get('labels', ['Storyboard', 'Final video']); z = int(W * .052); put(lay, pixel_text(A[0], z, '#f4f4f4'), sx, bot - sh - z * 1.1); put(lay, pixel_text(A[1], z, '#f4f4f4'), fx, bot - fh - z * 1.2)
    k = t / max(length(P), 1); return np.clip(zoom(lay, 1.02 + .06 * d * (1 - out3(t / 1.2)) + .03 * d * math.sin(t * .9), .5 + .03 * d * math.sin(t * .6), .45 + .03 * d * math.cos(t * .5), .35 * d * math.sin(t * .7)), 0, 1)


def check(P):
    F = []; W, H = size_of(P)
    if W % 2 or H % 2: F.append(('FAIL', 'size', 'width and height must be even'))
    if not P.get('film'): return F + [('FAIL', 'film', 'name the finished film, or "demo"')]
    if P['film'] != 'demo' and not os.path.exists(_path(P)): return F + [('FAIL', 'film', f"no file {P['film']} beside the plan")]
    D = length(P)
    if D <= .5: return F + [('FAIL', 'film', 'end must be after start')]
    C = P.get('cuts')
    if C:
        if abs(C[0]) > .001: F.append(('FAIL', 'cuts', 'the first scene must start at 0'))
        if any(b <= a for a, b in zip(C, C[1:])): F.append(('FAIL', 'cuts', 'must go up'))
        if C[-1] >= D: F.append(('FAIL', 'cuts', f'the last cut is after the end ({D:.1f} s)'))
    if any(f[0] == 'FAIL' for f in F): return F
    C = scenes(P); S = P.get('sketches') or []
    for s in S:
        if not os.path.exists(os.path.join(P.get('_dir', '.'), s)): F.append(('FAIL', 'sketches', f'no file {s}'))
    if S and len(S) != len(C): F.append(('FAIL', 'sketches', f'{len(S)} sketches for {len(C)} scenes'))
    if len(C) < 3: F.append(('WARN', 'cuts', f'{len(C)} scene(s) only. The format lives from the sketch that changes on every cut: give cuts by hand'))
    if any(b - a < .5 for a, b in zip(C, C[1:] + [D])): F.append(('WARN', 'cuts', 'a scene under 0.5 s: nobody can compare sketch and picture that fast (house)'))
    if len(P.get('labels', ['a', 'b'])) != 2: F.append(('FAIL', 'labels', 'give two labels'))
    if D > 30: F.append(('WARN', 'length', f'{D:.0f} s. The measured reel is 12.8 s; show the best part'))
    return F


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='cmd', required=True); s.add_parser('check').add_argument('plan'); s.add_parser('cuts').add_argument('film'); c = s.add_parser('sheet'); c.add_argument('plan'); c.add_argument('out'); c.add_argument('--n', type=int, default=12); c.add_argument('--at'); c.add_argument('--cols', type=int, default=6); c.add_argument('--zoom', type=float, default=.24); c = s.add_parser('render'); c.add_argument('plan'); c.add_argument('out'); c.add_argument('--ffmpeg', default='ffmpeg'); c.add_argument('--jobs', type=int, default=8); a = p.parse_args(argv)
    try:
        if a.cmd == 'cuts': print(json.dumps(find_cuts({'film': os.path.basename(a.film), '_dir': os.path.dirname(os.path.abspath(a.film))} if a.film != 'demo' else {'film': 'demo'}))); return 0
        P = mk.load(a.plan); F = check(P); [print(' | '.join(f)) for f in F]; bad = sum(f[0] == 'FAIL' for f in F); print(f'{bad} FAIL, {len(F) - bad} WARN')
        if bad or a.cmd == 'check': return int(bool(bad))
        D = length(P); P['cuts'] = scenes(P); P['shots'] = [{'start': 0, 'end': D}]
        if a.cmd == 'sheet': mk.sheet(draw, P, a.out, [float(x) for x in a.at.split(',')] if a.at else [D * (i + .5) / a.n for i in range(a.n)], a.cols, a.zoom); return 0
        mk.render(draw, P, a.out, a.ffmpeg, a.jobs)
        if P['film'] != 'demo':
            q = a.out + '.sound.mp4'; r = subprocess.run([a.ffmpeg, '-y', '-v', 'error', '-i', a.out, '-ss', str(P.get('start', 0)), '-t', str(D), '-i', _path(P), '-map', '0:v', '-map', '1:a?', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', q])
            if r.returncode == 0: os.replace(q, a.out)
            else: print('WARN | sound | could not copy the sound of the film')
        return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as e: print('ERROR', type(e).__name__, e); return 2


if __name__ == '__main__': sys.exit(main())
