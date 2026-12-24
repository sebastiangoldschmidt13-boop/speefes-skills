"""Matte-type tutorial from a JSON plan: a person talks, the lesson happens BEHIND the head, key words are heavy sans plus serif italic that cuts a gap.

Commands: check plan.json | sheet plan.json out.png [--at 0,1,2 | --n 16] | render plan.json out.mp4 --ffmpeg PATH [--jobs 8]
Shot kinds: hook   top and italic on coloured paper, camera flies into the letters, a marker loop, then more[] small pairs
            talk   the person, captions[] = [seconds in the shot, "words"], big and italic (large pair on the chest), behind = one of
                   none | fan (pictures[] or posters open like a fan) | app (letter tile pops) | canvas (stage: sans, serif, overlap, matte)
                   | panel (title, rows[] "name | value", pick = row that is clicked, loop true) | timeline (clips[])
Plan: size, fps, bpm, presenter (folder of PNG frames with alpha: 00001.png ...; left out = a drawn person for tests), presenter_fps, colors {paper, desk, shirt, canvas}.
Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, sys
import cv2
import numpy as np
from motionkit import *
import motionkit as mk

COL = {'paper': '#8f1420', 'desk': '#0f2f70', 'shirt': '#7a0f16', 'canvas': '#0a2f6c'}; BEHIND = ('none', 'fan', 'app', 'canvas', 'panel', 'timeline'); STAGES = ('sans', 'serif', 'overlap', 'matte')


def col(P, k): return P.get('colors', {}).get(k, COL[k])


def pair(im, top, ital, x, y, size, k1=1., k2=1., c='#ffffff', gap=.055, matte=True, spread=0.):
    """Heavy sans word with a serif italic word over its lower edge. The italic cuts its own outline out of the sans word."""
    A = text(top, 'black', size, c, track=-size * .045, pad=.5); h, w = A.shape[:2]; z2 = min(size * 1.22, fit(ital, 'serifi', 900, max(w * .80, size * 2.0))) if ital else 0; pad = int(size * 1.1); L = np.zeros((h + pad, max(w, int(size * 3)) + 40, 4), np.float32); cx = L.shape[1] / 2; ty = h / 2; put4(L, A, cx, ty); iy = ty + size * (.62 + spread)
    if ital and k2 > 0:
        B = np.zeros_like(L); put4(B, text(ital, 'serifi', int(z2), c, track=-z2 * .02, pad=.5), cx + size * .10, iy)
        if matte: g = max(1, int(size * gap)); m = cv2.GaussianBlur(cv2.dilate(B[..., 3], cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * g + 1, 2 * g + 1))), (0, 0), 1.); L *= 1 - np.clip(m, 0, 1)[..., None] * k2
        put(im, L, x, y + pad / 2, 1, 0, k1, blur=(1 - k1) * 12); return put(im, B, x, y + pad / 2 + (1 - k2) * size * .4, 1, 0, k2, blur=(1 - k2) * 10)
    return put(im, L, x, y + pad / 2, .9 + .1 * k1, 0, k1, blur=(1 - k1) * 12)


def put4(L, S, x, y):
    h, w = S.shape[:2]; x0, y0 = int(x - w / 2), int(y - h / 2); a, b = max(0, x0), max(0, y0); c, d = min(L.shape[1], x0 + w), min(L.shape[0], y0 + h)
    if c > a and d > b: s = S[b - y0:d - y0, a - x0:c - x0]; v = L[b:d, a:c]; v *= 1 - s[..., 3:]; v += s
    return L


def loop_stroke(im, x, y, r, c, k, w, seed=0):
    p = curve([(x - r * .75, y + r * .95), (x - r * .1, y + r * .5), (x + r * .85, y - r * .2), (x + r * .3, y - r), (x - r * .75, y - r * .55), (x - r * .7, y + r * .3), (x + r * .15, y + r * .9), (x + r * .6, y + r * .95)], 120); n = max(2, int(120 * k)); return over(im, strokes(im.shape[1], im.shape[0], [p[:n]], c, w)) if k > .01 else im


@functools.lru_cache(2)
def _paper(W, H, c):
    im = ground(W, H, mix(c, '#ffffff', .05), mix(c, '#000000', .25)); im = im + (clouds(W, H, 5, 40)[..., None] - .5) * .07 + _n(W, H) * .03; r = np.random.default_rng(2); L = np.zeros((H, W), np.float32); x = W * .62
    for y in range(0, H, 2): x += r.normal(0, .5); L[y:y + 2, int(x):int(x) + 2] = .45 * (r.random() > .3)
    for y in range(int(H * .15), int(H * .152)): L[y, int(W * .3):] = .35
    for _ in range(140): a, b = r.integers(0, W), r.integers(0, H); cv2.circle(L, (int(a), int(b)), int(r.integers(1, 3)), .5, -1)
    return im + cv2.GaussianBlur(L, (0, 0), .8)[..., None] * .5


@functools.lru_cache(2)
def _n(W, H): return np.random.default_rng(9).normal(0, 1, (H, W, 1)).astype(np.float32)


def k_hook(im, s, t, W, H, P):
    d = s['end'] - s['start']; M = s.get('more', []); a = d * .34; z = io3(seg(t, a, .35)); lay = _paper(W, H, col(P, 'paper')).copy(); sz = min(int(W * .19), fit(s['top'], 'black', 500, W * .70)); j = 1 + .012 * math.sin(t * 9); pair(lay, s['top'], s['italic'], W * .5, H * .40, int(sz), out3(seg(t, 0, .16)), out3(seg(t, .18, .2)), '#f3eee2'); cx, cy = W * .5 + sz * .9, H * .44; k = 1 + 2.4 * z; Mx = np.float32([[k * j, 0, W * lerp(.5, .40, z) - k * j * lerp(W * .5, cx, z)], [0, k * j, H * lerp(.42, .40, z) - k * j * lerp(H * .42, cy, z)]]); im[:] = cv2.warpAffine(lay, Mx, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    if 0 < z < 1: im[:] = smear(im, 0, abs(math.sin(z * math.pi)) * 30)
    loop_stroke(im, W * .52, H * .42, W * .26, '#2317c9', io3(seg(t, a + .25, .5)), W * .022)
    for i, m in enumerate(M[:2]): a1, a2 = (m + [''])[:2]; e = seg(t, a + .45 + i * .35, .2); pair(im, a1, a2, W * .68, H * (.70 + .10 * i), int(W * .075), out3(e), out3(seg(t, a + .6 + i * .35, .2)), '#f3eee2') if e else None
    return im


# ---------- the person
@functools.lru_cache(2)
def room(W, H, desk):
    im = ground(W, H, '#1a0d10', '#060406', .5, .35); g = np.zeros((H, W, 3), np.float32)
    for sx in (0, 1):
        for a in range(4):
            for b in range(5): x = int(W * (.02 + .085 * a)) if sx == 0 else int(W * (.98 - .085 * (a + 1))); y = int(H * (.36 + .055 * b)); cv2.rectangle(g, (x, y), (x + int(W * .072), y + int(H * .047)), tuple(map(float, rgb('#e0561a') * (.75 - .10 * a))), -1)
    im += cv2.GaussianBlur(g, (0, 0), 9) * .36 + cv2.GaussianBlur(g, (0, 0), 60) * .42; return np.clip(im, 0, 1)


def body(W, H, t, P):
    """Drawn person for tests: head, glasses, curls, sweater, one hand that talks, microphone. Returns a layer with alpha."""
    L = np.zeros((H, W, 4), np.float32); u = W; j = math.sin(t * 2.1) * .006 + math.sin(t * 5.3) * .003; nod = math.sin(t * 3.7) * .005; cx, cy = u * (.5 + j), H * .47 + u * nod; q = lambda p, ox=0, oy=0: np.int32(np.array([(cx + (X + ox) * u, cy + (Y + oy) * u) for X, Y in p]) * 16); S = rgb(col(P, 'shirt')); C = lambda c, k=1.: tuple(map(float, np.clip((rgb(c) if isinstance(c, str) else c) * k, 0, 1))) + (1.,); F = lambda p, c, k=1.: cv2.fillPoly(L, [q(p)], C(c, k), cv2.LINE_AA, 4)
    F(curve([(-.11, .24), (-.20, .33), (-.40, .42), (-.52, .62), (-.60, 1.3), (.60, 1.3), (.52, .62), (.40, .42), (.20, .33), (.11, .24)], 200), S); F(curve([(-.02, .36), (-.16, .33), (-.36, .43), (-.30, .75), (-.12, 1.1), (-.04, .8), (-.02, .36)], 80), S, .84); F([(-.085, .10), (.085, .10), (.10, .33), (.0, .37), (-.10, .33)], '#b27a58', .78); F(curve([(-.12, .27), (-.02, .40), (-.10, .45), (-.19, .33), (-.12, .27)], 40), S, 1.22); F(curve([(.12, .27), (.02, .40), (.10, .45), (.19, .33), (.12, .27)], 40), S, 1.10)
    for s in (-1, 1): F(curve([(s * .165, -.03), (s * .20, -.05), (s * .195, .05), (s * .165, .06)], 30), '#b27a58', .85)
    face = curve([(-.165, -.12), (-.17, .03), (-.13, .15), (-.05, .215), (.05, .215), (.13, .15), (.17, .03), (.165, -.12), (.09, -.21), (-.09, -.21), (-.165, -.12)], 160); F(face, '#c98e68'); m = np.zeros((H, W), np.uint8); cv2.fillPoly(m, [q(face)], 255, cv2.LINE_AA, 4); y, x = np.mgrid[0:H, 0:W].astype(np.float32); sh = np.clip(((x - cx) / u + .05) * 3.2, 0, 1) * .42 + np.clip(((y - cy) / u - .08) * 3, 0, 1) * .25; L[..., :3] *= (1 - sh * (m / 255.))[..., None]
    for i in range(26): a = math.pi * (1.02 + .96 * i / 25); r = .175 + .018 * math.sin(i * 2.4); cv2.circle(L, tuple(np.int32((cx + math.cos(a) * r * u, cy + (-.10 + math.sin(a) * .15) * u))), int(u * (.046 + .010 * rnd(i))), C('#1d1412', 1 + .5 * rnd(i, 3)), -1, cv2.LINE_AA)
    F(curve([(-.15, -.13), (-.06, -.19), (.06, -.19), (.15, -.13), (.10, -.24), (-.10, -.24), (-.15, -.13)], 60), '#1d1412'); blink = (t % 3.1) < .12
    for s in (-1, 1): ex, ey = cx + s * .070 * u, cy - .015 * u; cv2.ellipse(L, (int(ex), int(ey)), (int(u * .024), int(u * (.003 if blink else .013))), 0, 0, 360, C('#efe6dc', .85), -1, cv2.LINE_AA); None if blink else cv2.circle(L, (int(ex), int(ey)), int(u * .0115), C('#2a1a12'), -1, cv2.LINE_AA); cv2.ellipse(L, (int(ex), int(ey)), (int(u * .056), int(u * .046)), 0, 0, 360, C('#17120f'), max(3, int(u * .008)), cv2.LINE_AA); cv2.line(L, tuple(np.int32((ex - u * .035, ey - u * (.062 + nod)))), tuple(np.int32((ex + u * .035, ey - u * (.066 + nod)))), C('#1d1412'), int(u * .013), cv2.LINE_AA)
    cv2.line(L, tuple(np.int32((cx - u * .016, cy - u * .02))), tuple(np.int32((cx + u * .016, cy - u * .02))), C('#17120f'), max(3, int(u * .008)), cv2.LINE_AA); cv2.polylines(L, [q(curve([(.0, .0), (.022, .055), (-.004, .066)], 20))], False, C('#8d5a3e'), max(2, int(u * .006)), cv2.LINE_AA, 4); o = .008 + .020 * abs(math.sin(t * 8.5) * math.sin(t * 3.1)); cv2.ellipse(L, (int(cx), int(cy + .115 * u)), (int(u * .046), int(u * o)), 0, 0, 360, C('#5a2019'), -1, cv2.LINE_AA); cv2.ellipse(L, (int(cx), int(cy + .128 * u)), (int(u * .040), int(u * .009)), 0, 0, 360, C('#b86a58'), -1, cv2.LINE_AA)
    return L


def arm(im, W, H, t, P):
    u = W; a = .5 + .5 * math.sin(t * 2.6); hx, hy = W * (.70 + .05 * math.sin(t * 1.9)), H * (.80 - .05 * a); L = np.zeros((H, W, 4), np.float32); 
    lean = math.radians(-14 + 10 * math.sin(t * 2.2)); R = np.array([[math.cos(lean), -math.sin(lean)], [math.sin(lean), math.cos(lean)]]); T = lambda p: np.array(p) @ R.T * u * .20 + [hx, hy]; b = .30 + .22 * math.sin(t * 3); parts = [capsule((.10, .62), (.02, .20), .17, .16)]                     # wrist, palm, then four jointed fingers and a thumb
    parts += [[(-.25, .26), (-.28, -.05), (-.22, -.20), (.21, -.20), (.27, .02), (.20, .28)]]
    for i, (fx, l) in enumerate(((.20, .34), (.07, .46), (-.07, .47), (-.20, .38))): w = fx * 1.2 - b * .2 * (3 - i) / 3; m = (fx + l * .6 * math.sin(w), -.15 - l * .6 * math.cos(w)); v = w - b * (.5 + .35 * (3 - i)); parts += [capsule((fx, -.12), m, .078, .070), capsule(m, (m[0] + l * .52 * math.sin(v), m[1] - l * .52 * math.cos(v)), .070, .054)]
    parts += [capsule((-.20, .14), (-.37, -.02), .088, .074), capsule((-.37, -.02), (-.41 + b * .15, -.20), .074, .055)]; C = np.zeros((H, W, 3), np.float32); A = np.zeros((H, W), np.float32)
    for q in parts: m = mask_of(C, [T(q)]); lit(C, m, '#cf9570', (-.25, -.6), .06); A = np.maximum(A, m)
    B = C.copy(); lit(B, A, '#cf9570', (-.35, -.6), .05); C = cv2.GaussianBlur(C, (0, 0), u * .004) * .42 + B * .58; k = A[..., None]                     # one skin: the joints only show through
    im[:] = im * (1 - k) + C * np.array([.93, .84, .78], np.float32) * k; e = T((.12, .52)); w = np.zeros((H, W), np.float32); cv2.polylines(w, [np.int32(curve([(W * 1.06, H * 1.0), (W * .97, H * .935), tuple(e + (e - np.array([hx, hy])) * .35), tuple(e)], 50))], False, 1., int(u * .115), cv2.LINE_AA)
    soft = cv2.GaussianBlur(w, (0, 0), u * .012)[..., None]; im[:] = im * (1 - .35 * soft); sh = np.zeros_like(im); lit(sh, w, col(P, 'shirt'), (-.4, -.6), .08); im[:] = im * (1 - w[..., None]) + sh * .85 * w[..., None]; cu = mask_of(im, [T(capsule((-.10, .47), (.30, .54), .055, .055))]); lit(im, cu, mix(col(P, 'shirt'), '#000000', .25), (-.4, -.6), .05); return im


def person(P, t, W, H):
    d = P.get('presenter')
    if not d: return body(W, H, t, P), True
    d = os.path.join(P.get('_dir', '.'), d); N = _frames(d); L = mk.picture(os.path.join(d, N[int(t * P.get('presenter_fps', P.get('fps', 30))) % len(N)])); k = W / L.shape[1]; L = cv2.resize(L, (W, int(L.shape[0] * k)), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR); O = np.zeros((H, W, 4), np.float32); h = min(H, L.shape[0]); O[H - h:] = L[-h:]; return O, False


@functools.lru_cache(4)
def _frames(d): return tuple(sorted(f for f in os.listdir(d) if f.lower().endswith('.png')))


# ---------- what happens behind the head
@functools.lru_cache(32)
def poster(i, s):
    C = [('#c8202b', '#f4e9d2'), ('#143f9a', '#ffd23a'), ('#f0c21c', '#15130f'), ('#f1efe9', '#c8202b'), ('#12100f', '#6fe08a'), ('#7a2ec2', '#ffd0ea'), ('#e8702a', '#1b1440')][i % 7]; h = int(s * 1.3); L = np.ones((h, s, 4), np.float32); B = ground(s, h, C[0], mix(C[0], '#000000', .25)); w = ['MAKE', 'less', 'NOISE', 'raw', 'SLOW', 'type', 'NOW'][i % 7]
    if i % 3 == 0: cv2.circle(B, (s // 2, int(h * .58)), int(s * .30), tuple(map(float, rgb(C[1]))), -1, cv2.LINE_AA)
    if i % 3 == 1: [cv2.line(B, (0, int(h * (.5 + .07 * q))), (s, int(h * (.36 + .07 * q))), tuple(map(float, rgb(C[1]))), max(2, s // 40), cv2.LINE_AA) for q in range(6)]
    put(B, text(w, ['black', 'serifi'][i % 2], fit(w, ['black', 'serifi'][i % 2], 300, s * .8), C[1]), s / 2, h * .22); L[..., :3] = B; return L


def cursor(im, x, y, s, click=0.):
    p = np.array([(0, 0), (0, .82), (.19, .64), (.32, .95), (.45, .89), (.32, .59), (.58, .59)]) * s * (1 - .15 * click) + [x, y]; cv2.fillPoly(im, [np.int32(p * 16)], (.05, .05, .06), cv2.LINE_AA, 4); cv2.polylines(im, [np.int32(p * 16)], True, (1, 1, 1), max(2, int(s * .06)), cv2.LINE_AA, 4)
    if click > 0: cv2.circle(im, (int(x), int(y)), int(s * (.3 + .9 * (1 - click))), (1, 1, 1), 2, cv2.LINE_AA)
    return im


def b_none(im, s, t, d, W, H, P): return im


def b_fan(im, s, t, d, W, H, P):
    A = s.get('pictures') or list(range(9)); n = len(A)
    for i, a in enumerate(A): k = back(seg(t, .1 + i * .05, .4), 1.1); g = math.radians(lerp(-90, -172 + 164 * i / max(1, n - 1), k) + 3 * math.sin(t * .8)); r = W * .40; L = poster(a, int(W * .19)) if isinstance(a, int) else mk.picture(os.path.join(P.get('_dir', '.'), a), int(W * .19)); put(im, L, W * .5 + math.cos(g) * r, H * .455 + math.sin(g) * r, .5 + .5 * k, math.degrees(g) + 90, clamp(k * 2), shadow=(0, 12, 16, .5))
    return im


def b_app(im, s, t, d, W, H, P):
    k = back(seg(t, .05, .4), 1.6); yaw = 50 * (1 - k) + 16 * math.sin(t * 1.7); q = W * .22; x, y = W * .5, H * .235 + (1 - k) * H * .2
    for i in range(10, -1, -1): put(im, round_rect(q, q, q * .23, mix(s.get('app_color', '#3b2ad6'), '#000000', .5 if i else 0)), x + i * q * .012 * math.sin(math.radians(yaw)) * 2, y + i * .6, k, 6 * math.sin(t), 1, (8, yaw), shadow=(0, 24, 30, .6) if i == 10 else None)
    return put(im, text(s.get('app', 'Ed'), 'sans', int(q * .48), '#dcd6ff'), x, y, k, 6 * math.sin(t), 1, (8, yaw))


def b_canvas(im, s, t, d, W, H, P):
    c = col(P, 'canvas'); h = int(H * .60); g = ground(W, h, mix(c, '#ffffff', .05), mix(c, '#000000', .30)) + _n(W, H)[:h] * .012; m = np.clip((h - np.arange(h)) / (h * .22), 0, 1)[:, None, None]; im[:h] = im[:h] * (1 - m) + g * m; [cv2.line(im, (x, 0), (x, 8 if i % 5 else 18), (.7, .75, .9), 1) for i, x in enumerate(range(0, W, 22))]; st = STAGES.index(s.get('stage', 'matte')); a, b = s.get('top', 'TEXT'), s.get('italic', 'layer'); sz = min(int(W * .19), fit(a, 'black', 500, W * .66)); y = H * .155; k = back(seg(t, .08, .3), 1.2); mv = io3(seg(t, .35, .5)) if st == 2 else 1; sp = lerp(.75, 0, mv) if st == 2 else (.75 if st == 1 else 0); k2 = 0 if st == 0 else out3(seg(t, .3, .25)) if st == 1 else 1
    f = io3(seg(t, .45, .3)) if st == 3 else 0; pair(im, a, b if st else '', W * .5, y, sz, clamp(k), k2, '#ffffff', matte=st == 3, gap=.055 * f + .001, spread=sp); w = text_w(a, 'black', sz) * .92 + 40; bx = (W * .5 - w / 2, y - sz * .62, W * .5 + w / 2, y + sz * .62)
    if st in (1, 2): cy = y + sz * (.62 + sp) + sz * .10; bx = (W * .5 - w * .42, cy - sz * .62, W * .5 + w * .50, cy + sz * .78)
    if st < 3: cv2.rectangle(im, tuple(np.int32(bx[:2])), tuple(np.int32(bx[2:])), tuple(map(float, rgb('#7fb0ff'))), 2, cv2.LINE_AA); [cv2.rectangle(im, (int(x) - 6, int(q) - 6), (int(x) + 6, int(q) + 6), (1, 1, 1), -1) for x in (bx[0], (bx[0] + bx[2]) / 2, bx[2]) for q in (bx[1], bx[3])]; cursor(im, lerp(W * .85, (bx[0] + bx[2]) / 2 + 60, out3(seg(t, .1, .35))), lerp(H * .35, (bx[1] + bx[3]) / 2 + 20, out3(seg(t, .1, .35))), W * .055, clamp(1 - seg(t, .45, .25)) if t > .45 else 0)
    return im


def b_panel(im, s, t, d, W, H, P):
    R = s.get('rows', []); n = len(R); pick = s.get('pick', 0); w, h = int(W * 1.0), int(H * .56); L = np.zeros((h, w, 3), np.float32) + rgb('#121215'); z = int(W * .034); put(L, text(s.get('title', 'Panel'), 'ui', z, '#f0f0f4'), w * .12 + text_w(s.get('title', 'Panel'), 'ui', z) / 2, z * 1.5); cv2.line(L, (int(w * .12), int(z * 2.5)), (int(w * .12 + text_w(s.get('title', 'Panel'), 'ui', z)), int(z * 2.5)), tuple(map(float, rgb('#4b8dff'))), 4); cv2.line(L, (0, int(z * 2.55)), (w, int(z * 2.55)), (.2, .2, .22), 1); st = min(h * .13, (h * .68) / max(1, n)); y = lambda i: z * 4.2 + i * st; ck = .5
    for i, r in enumerate(R):
        a, _, v = r.partition('|'); a, v = a.strip(), v.strip(); on = i == pick and t > ck
        if i == pick: cv2.rectangle(L, (int(w * .06), int(y(i) - st * .42)), (int(w * .94), int(y(i) + st * .42)), tuple(map(float, rgb('#26407a' if on else '#1d1d22'))), -1)
        put(L, text(a, 'ui', z, '#e4e4ea'), w * .12 + text_w(a, 'ui', z) / 2, y(i))
        if v in ('on', 'off'): q = on if v == 'off' and i == pick else v == 'on'; x = w * .80; cv2.rectangle(L, (int(x - 20), int(y(i) - 20)), (int(x + 20), int(y(i) + 20)), tuple(map(float, rgb('#4b8dff' if q else '#5a5a64'))), -1 if q else 3); q and cv2.polylines(L, [np.int32([(x - 10, y(i)), (x - 2, y(i) + 10), (x + 12, y(i) - 10)])], False, (1, 1, 1), 5, cv2.LINE_AA)
        elif v: put(L, round_rect(text_w(v, 'ui', z) + 40, z * 1.7, 8, '#2a2a31'), w * .80, y(i)); put(L, text(v, 'ui', z, '#7fb0ff'), w * .80, y(i))
    if s.get('loop'): loop_stroke(L, w * .80, y(pick), z * 2.0, '#e6e01e', io3(seg(t, ck + .25, .45)), z * .28)
    e = out3(seg(t, .05, .4)); cursor(L, lerp(w * .55, w * .80, e), lerp(h * .85, y(pick) + 6, e), W * .055, clamp(1 - seg(t, ck, .25)) if t > ck else 0); k = 1.0 + .18 * io3(seg(t, .15, .6)); M = np.float32([[k, 0, w * .62 - k * w * .62], [0, k, h * .40 - k * lerp(h * .40, y(pick), .55)]]); L = cv2.warpAffine(L, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=tuple(map(float, rgb('#121215')))); m = np.clip((h - np.arange(h)) / (h * .20), 0, 1)[:, None, None]; im[:h] = im[:h] * (1 - m) + L[:, :W] * m; return im


def b_timeline(im, s, t, d, W, H, P):
    C = s.get('clips', ['text', 'text']); h = int(H * .56); L = np.zeros((h, W, 3), np.float32) + rgb('#131316'); z = int(W * .028); x0 = W * .30; st = h * .088; y = lambda i: h * .30 + i * st
    for i in range(14): x = i * W * .09; cv2.line(L, (int(x), int(h * .14)), (int(x), int(h * (.155 if i % 3 else .17))), (.6, .6, .65), 2); put(L, text(f'00:0{i // 3}:{i % 3 * 10:02d}', 'ui', int(z * .8), '#8a8a94'), x, h * .11) if i % 3 == 0 else None
    [cv2.line(L, (0, int(y(i) - st / 2)), (W, int(y(i) - st / 2)), (.19, .19, .21), 1) for i in range(-1, 7)]; cv2.rectangle(L, (int(x0), int(h * .155)), (int(W * .72), int(h * .163)), tuple(map(float, rgb('#e6c81e'))), -1); n = len(C)
    for i, c in enumerate(C + ['picture']): e = out3(seg(t, .1 + i * .12, .3)); last = i == n; k = io3(seg(t, .55, .35)) if i == 0 and n > 1 else 1; q = lerp(y(i) - st * 1.2, y(i), k) if i == 0 else y(i); wd = W * (.38 if not last else .26) * e; cv2.rectangle(L, (int(x0 - (W * .06 if last else 0)), int(q - st * .42)), (int(x0 - (W * .06 if last else 0) + wd), int(q + st * .42)), tuple(map(float, rgb('#2f8fd8' if last else '#d3222e'))), -1); put(L, text(c, 'ui', z, '#ffffff'), x0 + W * .05 - (W * .06 if last else 0), q, 1, 0, e)
    px = x0 + W * (.02 + .10 * t / max(d, .1)); cv2.line(L, (int(px), int(h * .15)), (int(px), h), tuple(map(float, rgb('#4b8dff'))), 3); cursor(L, x0 + W * .22, y(0) + (1 - io3(seg(t, .55, .35))) * -st * 1.2 + 8, W * .05, 0); m = np.clip((h - np.arange(h)) / (h * .20), 0, 1)[:, None, None]; im[:h] = im[:h] * (1 - m) + zoom(L, 1.05 + .04 * t, .55, .4) * m; return im


def k_talk(im, s, t, W, H, P):
    d = s['end'] - s['start']; T = s['start'] + t; im[:] = room(W, H, col(P, 'desk')); b = s.get('behind', 'none'); globals()['b_' + b](im, s, t, d, W, H, P); e = seg(t, 0, .2)
    if b not in ('none', 'fan', 'app') and e < 1: im[:] = sum(zoom(im, 1 + q * .09 * (1 - out3(e)), .5, .3) for q in range(4)) / 4
    L, drawn = person(P, T, W, H); im *= 1 - np.clip(cv2.GaussianBlur(L[..., 3], (0, 0), 26) * .55, 0, 1)[..., None]
    if drawn: L[..., :3] *= .84; a = .9 * math.sin(T * 1.3); L = cv2.warpAffine(L, cv2.getRotationMatrix2D((W * .5, H * 1.05), a, 1 + .025 * math.sin(T * .8)), (W, H), flags=cv2.INTER_LINEAR); y0 = int(H * .90); im[y0:] = vertical(W, H - y0, [(0, mix(col(P, 'desk'), '#000000', .25)), (1, col(P, 'desk'))])
    over(im, L)
    if drawn: D = np.zeros((H, W, 4), np.float32); y0 = int(H * .915); D[y0:, :, :3] = vertical(W, H - y0, [(0, mix(col(P, 'desk'), '#000000', .35)), (1, col(P, 'desk'))]); D[y0:, :, 3] = 1; over(im, D); arm(im, W, H, T, P); M = strokes(W, H, [curve([(-W * .05, H * .60), (W * .16, H * .655), (W * .33, H * .635)], 40)], '#0c0c0e', W * .028); over(im, M); put(im, round_rect(W * .17, W * .085, W * .035, '#151517', 1, '#2d2d31', 3), W * .37, H * .632, 1, -14, shadow=(0, 10, 14, .5))
    y = np.mgrid[0:H, 0:W][0].astype(np.float32) / H; im *= (1 - .30 * np.exp(-((y - .70) / .10) ** 2))[..., None]
    if s.get('big'): a = s.get('big_at', .1); sz = min(int(W * .165), fit(s['big'], 'black', 500, W * .80)); pair(im, s['big'], s.get('italic_big', ''), W * .5, H * .635, sz, out3(seg(t, a, .18)), out3(seg(t, a + .3, .22)))
    C = s.get('captions', []); i = max([j for j, c in enumerate(C) if t >= c[0]] or [-1])
    if i >= 0:
        u = t - C[i][0]; q = C[i][1]; w = q.split(); z = min(int(W * .056), fit(q, 'sans', 200, W * .80)); x = W / 2 - text_w(q, 'sans', z) / 2; Y = H * (.745 if s.get('big') else .69)
        for j, a in enumerate(w): ww = text_w(a, 'sans', z); k = out3(seg(u, j * .09, .14)); put(im, text(a, 'sans', z, '#ffffff'), x + ww / 2, Y + (1 - k) * 12, 1, 0, k, blur=(1 - k) * 6, shadow=(0, 3, 6, .5)) if k else None; x += ww + text_w(' ', 'sans', z)
    return im


KINDS = {'hook': k_hook, 'talk': k_talk}


def draw(P, t, W, H):
    S = P['shots']; i = max([j for j, s in enumerate(S) if t >= s['start'] - 1e-6] or [0]); s = S[i]; u = t - s['start']; im = KINDS[s['kind']](np.zeros((H, W, 3), np.float32), s, u, W, H, P); z = 1 + .05 * (1 - out3(u / .4)) + .03 * (.5 + .5 * math.sin(t * .9)); return grain(np.clip(zoom(im, z, .5, .45) if s['kind'] == 'talk' else im, 0, 1.2), .014, int(t * 24))


def words_of(s): return len(' '.join([s.get('top', '') if s.get('kind') == 'hook' else '', s.get('italic', '') if s.get('kind') == 'hook' else '', s.get('big', ''), s.get('italic_big', '')] + [c[1] for c in s.get('captions', [])]).split())


def check(P):
    F = base_check(P, list(KINDS), words_of); S = P.get('shots') or []; d = P.get('presenter')
    if d and (not os.path.isdir(os.path.join(P.get('_dir', '.'), d)) or not _frames(os.path.join(P.get('_dir', '.'), d))): F.append(('FAIL', 'presenter', f'no PNG frames in {d}'))
    for i, s in enumerate(S):
        n = f"shot {i + 1} ({s.get('kind')})"; D = s['end'] - s['start']
        if s.get('kind') == 'hook': F += [('FAIL', n, f'needs {q}') for q in ('top', 'italic') if not s.get(q)]
        if s.get('kind') != 'talk': continue
        if s.get('behind', 'none') not in BEHIND: F.append(('FAIL', n, 'behind must be one of ' + ', '.join(BEHIND)))
        if s.get('stage', 'matte') not in STAGES: F.append(('FAIL', n, 'stage must be one of ' + ', '.join(STAGES)))
        if s.get('behind') == 'panel' and not 1 <= len(s.get('rows', [])) <= 7: F.append(('FAIL', n, 'a panel needs 1 to 7 rows'))
        if s.get('behind') == 'panel' and s.get('pick', 0) >= len(s.get('rows', [])): F.append(('FAIL', n, 'pick points past the last row'))
        for q in s.get('pictures', []): F += [('FAIL', n, f'no file {q}')] if isinstance(q, str) and not os.path.exists(os.path.join(P.get('_dir', '.'), q)) else []
        C = s.get('captions', [])
        if any(b[0] <= a[0] for a, b in zip(C, C[1:])): F.append(('FAIL', n, 'caption times must go up'))
        for c, e in zip(C, [c[0] for c in C[1:]] + [D]):
            k = len(c[1].split())
            if c[0] >= D: F.append(('FAIL', n, f'caption "{c[1]}" starts after the shot ends'))
            elif k > 4: F.append(('WARN', n, f'caption "{c[1]}" has {k} words. The measured reel shows 1 to 3 at a time'))
    if S and S[0].get('kind') != 'hook': F.append(('WARN', 'shot 1', 'open with the finished effect (hook), then explain it'))
    if any(s.get('kind') == 'talk' for s in S) and not any(s.get('behind') == 'canvas' and s.get('stage', 'matte') == 'matte' for s in S): F.append(('WARN', 'plan', 'show the finished effect once more at the end (canvas, stage matte)'))
    return F


if __name__ == '__main__':
    sys.exit(run_cli(__doc__, draw, check))
