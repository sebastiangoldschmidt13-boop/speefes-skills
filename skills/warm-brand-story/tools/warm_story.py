"""Warm brand story from a JSON plan: problem, what is missing, what we do, why it matters, feeling, name. One text style, one orange dot.

Commands: check plan.json | sheet plan.json out.png [--at 0,1,2 | --n 16] | render plan.json out.mp4 --ffmpeg PATH [--jobs 8]
Shot kinds: paper   text on cream paper, faint pictures drift behind
            tunnel  text typed over a tunnel of twisted frames with floating devices
            room    frames folder made by warm_room.py (left out = a drawn room), text low in white
            glass   frames folder (warm_room.py --view side), or drawn glass panels that lift off a screen
            stack   text stays, cards stack above and below in depth
            bands   text stays, huge big words slide behind it in strips, then landscapes
            letter  the camera flies through one giant letter
            scatter words[] and small pictures, then text
            hills   text over misty hills, a desk in the field
            eyes    two eyes look round and one becomes an O of name; tagline
Plan: size, fps, bpm, dot (colour of the full stop), pictures[] (own pictures; left out = drawn landscapes).
Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, sys
import cv2
import numpy as np
from motionkit import *
import motionkit as mk

DOT = '#e8862a'; F = 'seguisb.ttf'; INK = '#16130f'


def say(im, s, x, y, size, c, t, P, st=.10, width=None, blur=12, caret=False, shadow=None):
    """The one text style: tight grotesque, words one after another, full stop in the accent colour."""
    W = im.shape[1]; size = min(size, int(size * (width or W * .88) / max(1, text_w(s, F, size, -size * .035)))); tr = -size * .035; dot = s.endswith('.'); q = s[:-1] if dot else s; tw = text_w(q, F, size, tr) + (size * .28 if dot else 0); X = x - tw / 2; n = 0
    for i, w in enumerate(q.split()):
        ww = text_w(w, F, size, tr); k = out3(seg(t, i * st, .22))
        if k > 0: put(im, text(w, F, size, c, track=tr), X + ww / 2, y + (1 - k) * size * .2, 1, 0, k, blur=(1 - k) * blur, shadow=shadow); n = X + ww
        X += ww + text_w(' ', F, size) * .86
    if dot: k = back(seg(t, len(q.split()) * st + .08, .25), 2); put(im, disc(int(size * .19), P.get('dot', DOT)), x + tw / 2 - size * .10, y + size * .27, k) if k > .05 else None
    if caret and n and (t * 2.4) % 1 < .6: put(im, round_rect(4, size * 1.05, 1, P.get('dot', DOT)), n + 8, y)
    return im


@functools.lru_cache(32)
def disc(s, c): s = max(4, s); y, x = np.mgrid[0:s, 0:s].astype(np.float32) + .5 - s / 2; m = np.clip(s / 2 - np.hypot(x, y), 0, 1)[..., None]; return np.concatenate([rgb(c) * m, m], 2).astype(np.float32)


@functools.lru_cache(48)
def land(i, w, h):
    """Drawn landscape number i."""
    SK = [('#e9b98a', '#c97a3c'), ('#3f7fc4', '#cfe3f2'), ('#97a7ad', '#dfe5e2'), ('#1c2b4a', '#d9764a'), ('#f0d9b8', '#e3a15e'), ('#7fb6d8', '#f4efe2')][i % 6]; G = ['#8f5a2c', '#3f7a34', '#5a6f6a', '#141a2c', '#b8874a', '#6f8f4a'][i % 6]; im = vertical(w, h, [(0, SK[0]), (.6, SK[1]), (1, SK[1])]); n = clouds(w, h, i, 5, 5); im = im * (1 - np.clip(n - .5, 0, 1)[..., None] * 1.2) + np.clip(n - .5, 0, 1)[..., None] * 1.2; x = np.arange(w) / w
    for k in range(4): r = h * (.52 + .11 * k - .10 * np.sin(x * (3 + i % 3) + i + k * 1.9) * (1 - k * .15) - .02 * np.sin(x * 17 + k)); m = (np.mgrid[0:h, 0:w][0] > r)[..., None]; c = rgb(mix(SK[1], G, .35 + .2 * k)); im = np.where(m, c * (1.05 - .25 * np.clip((np.mgrid[0:h, 0:w][0] - r) / (h * .4), 0, 1))[..., None], im)
    return np.dstack([np.clip(im + np.random.default_rng(i).normal(0, .012, (h, w, 1)), 0, 1), np.ones((h, w))]).astype(np.float32)


def pict(P, i, w, h, r=0):
    A = P.get('pictures') or []
    if A:
        L = mk.picture(os.path.join(P.get('_dir', '.'), A[i % len(A)])); k = max(w / L.shape[1], h / L.shape[0]); L = cv2.resize(L, (int(L.shape[1] * k) + 1, int(L.shape[0] * k) + 1), interpolation=cv2.INTER_AREA); y, x = (L.shape[0] - h) // 2, (L.shape[1] - w) // 2; L = L[y:y + h, x:x + w]
    else: L = land(i, w, h)
    return L * round_rect(w, h, r)[..., 3:] if r else L


@functools.lru_cache(4)
def paper(W, H, c='#e6e3d6'):
    im = ground(W, H, mix(c, '#ffffff', .25), mix(c, '#8a8470', .12), .5, .45, 1.2, 1.6) + (clouds(W, H, 11, 50)[..., None] - .5) * .035; r = np.random.default_rng(3); L = np.zeros((H, W), np.float32)
    for i in range(60): cv2.circle(L, (int(r.integers(0, W)), int(r.integers(0, H))), int(r.integers(1, 4)), .22, -1, cv2.LINE_AA)
    for i in range(9): p = curve([(W * r.random(), H * r.random()) for _ in range(3)], 60); cv2.polylines(L, [np.int32(p)], False, .06, 2, cv2.LINE_AA)
    return np.clip(im - cv2.GaussianBlur(L, (0, 0), 1)[..., None], 0, 1)


def k_paper(im, s, t, W, H, P):
    im[:] = paper(W, H)
    for i in range(9):
        z = .5 + .7 * rnd(i, 1); w = int(W * .26); h = int(w * .72); x = W * (.08 + .84 * rnd(i, 2)); y = H * (.08 + .82 * ((i + .5) / 9)); y += H * .07 * (1 if y > H * .42 else -1) * (abs(y - H * .42) < H * .09); k = seg(t, .15 + i * .12, .5); put(im, pict(P, i, w, h), x + (x - W / 2) * t * .05 * z, y + (y - H / 2) * t * .05 * z, z * (1 + .04 * t), 0, .34 * k, blur=5 * (1 - z / 1.2) + 1)
    return say(im, s['text'], W / 2, H * .42, int(W * .078), INK, t - .15, P, .22)


def k_tunnel(im, s, t, W, H, P):
    d = s['end'] - s['start']; N = 9; C = ['#7a3fb0', '#2f5fe0', '#ff8a5c', '#3b7bff', '#ffa27a', '#ff7a55', '#ffd3bd', '#fff1ea', '#ffffff']; im[:] = rgb('#8a48c0'); f = (t * .9) % 1; j = int(t * .9)
    def quad(z, a): c, n = math.cos(a), math.sin(a); r = 1 / max(z, .05); q = np.array([(-.62, -.95), (.62, -.95), (.62, .95), (-.62, .95)]) * W * r; return q @ np.array([[c, n], [-n, c]]) + [W / 2 + math.sin(t) * 20 * r, H * .44]
    for i in range(N):
        z0, z1 = .55 + (i - f) * .55, .55 + (i + 1 - f) * .55; z0 = max(z0, .3); a0, a1 = .07 * (i - f) * math.sin(1.3 + (i + j) * 2.1), .07 * (i + 1 - f) * math.sin(1.3 + (i + 1 + j) * 2.1); A, B = quad(z0, a0), quad(z1, a1); dep = clamp((i - f) / (N - 1)); c = mix(C[(i + j) % 2 * 1 + 1] if dep < .45 else '#ff8a5c', '#fff4ec', clamp(dep * 1.5 - .35))
        for e, sh in ((0, .62), (1, .84), (2, 1.0), (3, .74)): p = np.array([A[e], A[(e + 1) % 4], B[(e + 1) % 4], B[e]]); cv2.fillPoly(im, [np.int32(np.clip(p, -9e3, 9e3) * 16)], tuple(map(float, rgb(c) * (sh + (1 - sh) * dep))), cv2.LINE_AA, 4)
    B = quad(.55 + (N - f) * .55, 0); cv2.fillPoly(im, [np.int32(B * 16)], (1, 1, 1), cv2.LINE_AA, 4); im[:] = glow(im, .5, 30, .75)
    for i in range(6): a = i * 1.05 + .5; r = W * (.27 + .13 * rnd(i, 3)); w, h = [(110, 190), (190, 140), (240, 160), (90, 180), (150, 200), (200, 130)][i]; L = device(int(w * W / 1080 * 1.25), int(h * W / 1080 * 1.25), i, P); put(im, L, W / 2 + math.cos(a) * r, H * .44 + math.sin(a) * r * 1.25, .7 + .25 * t / d + .2 * rnd(i, 5), 30 * math.sin(t * .8 + i * 2), 1, (26 * math.sin(t + i), 34 * math.cos(t * .9 + i)), shadow=(20, 34, 26, .30))
    m = np.exp(-(((np.mgrid[0:H, 0:W][0] - H * .42) / (W * .10)) ** 2))[..., None].astype(np.float32); im[:] = im * (1 - .45 * m) + .45 * m; return say(im, s['text'], W / 2, H * .42, int(W * .074), INK, t - .1, P, .16, caret=True)


@functools.lru_cache(16)
def _dev(w, h, i): L = round_rect(w, h, 22, '#17171b', 1, '#c9c9d2', 4).copy(); return L


def device(w, h, i, P): L = _dev(w, h, i).copy(); a = pict(P, i + 2, w - 20, h - 20, 14); v = L[10:10 + a.shape[0], 10:10 + a.shape[1]]; v *= 1 - a[..., 3:]; v += a; return L


@functools.lru_cache(4)
def _frames(d): return tuple(sorted(f for f in os.listdir(d) if f.lower().endswith(('.png', '.jpg'))))


@functools.lru_cache(6)
def _photo(p, W, H): L = mk.picture(p)[..., :3]; k = max(W / L.shape[1], H / L.shape[0]); L = cv2.resize(L, (int(round(L.shape[1] * k)), int(round(L.shape[0] * k))), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC); y, x = (L.shape[0] - H) // 2, (L.shape[1] - W) // 2; return L[y:y + H, x:x + W]


def shown(P, s, t, W, H): d = os.path.join(P.get('_dir', '.'), s['frames']); N = _frames(d); return _photo(os.path.join(d, N[min(len(N) - 1, int(t / (s['end'] - s['start']) * len(N)))]), W, H)


@functools.lru_cache(2)
def drawn_room(W, H):
    im = vertical(W, H, [(0, '#c7ab96'), (.62, '#e3cdb8'), (.621, '#8a5a3c'), (1, '#6b4028')]); u = W; B = lambda x, y, w, h, c, r=4: put(im, round_rect(w * u, h * u, r, c), x * u, H * .42 + y * u, shadow=(10, 18, 20, .25)); sh = np.zeros((H, W), np.float32); cv2.fillPoly(sh, [np.int32([(0, H * .22), (W, H * .40), (W, H * .52), (0, H * .36)])], 1.); im += cv2.GaussianBlur(sh, (0, 0), 8)[..., None] * rgb('#ffe2b8') * .35
    for i in range(12): B(.12 + .76 * rnd(i, 1), -.42 + .26 * rnd(i, 2), .045, .045, ['#f0a23c', '#f6c86a', '#e8742e'][i % 3])
    put(im, disc(int(u * .13), '#f3ece2'), u * .5, H * .42 - u * .56, shadow=(6, 10, 10, .3)); B(.5, -.02, .36, .22, '#17191c', 10); put(im, pict({}, 1, int(u * .34), int(u * .20)), u * .5, H * .42 - u * .02); B(.5, .12, .04, .07, '#c9c9cc'); B(.5, .17, .94, .035, '#b5613a'); B(.10, .37, .04, .38, '#f4eee6'); B(.90, .37, .04, .38, '#f4eee6'); B(.60, .30, .34, .20, '#e07a26', 40); B(.60, .50, .02, .22, '#5a3018'); B(.60, .62, .24, .02, '#5a3018'); B(.5, .74, 1.0, .12, '#c4602c', 50); return np.clip(im, 0, 1)


def k_room(im, s, t, W, H, P):
    d = s['end'] - s['start']; im[:] = shown(P, s, t, W, H) if s.get('frames') else zoom(drawn_room(W, H), 1 + .30 * io3(t / d), .5, .40); im += (1 - out3(seg(t, 0, .45))) * 1.1; r = np.random.default_rng(4)
    for i in range(26): put(im, disc(int(4 + 6 * r.random()), '#fff3dc'), W * ((r.random() + .02 * t) % 1), H * ((r.random() - .015 * t) % 1), 1, 0, .55)
    return say(im, s['text'], W / 2, H * .62, int(W * .066), '#ffffff', t - .5, P, .16, shadow=(0, 4, 12, .5))


def k_glass(im, s, t, W, H, P):
    d = s['end'] - s['start']; k = io3(seg(t, .05, d * .8))
    if s.get('frames'): im[:] = shown(P, s, t, W, H)
    else:
        im[:] = zoom(drawn_room(W, H), 1.9, .5, .40); im[:] = cv2.GaussianBlur(im, (0, 0), 14)
        for i in range(5): g = np.zeros((int(W * .5), int(W * .7), 4), np.float32); c = ['#7fd6c6', '#4a8fe0', '#e6559a', '#8fe05a', '#f0c23c'][i]; g[...] = [*(rgb(c) * .5), .5]; g[:6] = g[-6:] = [.8, .9, .9, .9]; [cv2.rectangle(g, (30, 40 + j * 50), (int(W * (.2 + .4 * rnd(i, j))), 66 + j * 50), (*map(float, rgb(c) * .9), .9), -1) for j in range(6)]; put(im, g, W * (.42 + .07 * i * k), H * (.44 - .035 * i * k), 1.1, 0, 1, (6, -38 * k), shadow=(20, 40, 30, .2))
    im += (1 - out3(seg(t, 0, .2))) * .5; return say(im, s['text'], W / 2, H * .64, int(W * .066), '#ffffff', t - .1, P, shadow=(0, 4, 12, .5)) if s.get('text') else im


def k_stack(im, s, t, W, H, P):
    im[:] = ground(W, H, '#efeeea', '#cfcdc8'); cy = H * .42
    for sd in (-1, 1):
        for i in range(4, -1, -1):
            v = i - t * 1.5 + 1.2
            if v < -.8 or v > 4: continue
            k = 1 / (1 + .32 * max(v, -.8)); w, h = int(W * .74), int(W * .50); a = clamp((v + .8) * 2) * clamp((3.6 - v) * 1.5); put(im, pict(P, i + (3 if sd > 0 else 0), w, h, 36), W / 2, cy + sd * (W * .16 + W * .34 * k ** 1.5), k, 0, a, (0, 0), blur=max(0, -v) * 12 + max(0, v - 2) * 2, shadow=(0, 18, 24, .25))
    return say(im, s['text'], W / 2, cy, int(W * .088), INK, t, P, .10)


def k_bands(im, s, t, W, H, P):
    d = s['end'] - s['start']; im[:] = rgb('#f7f3ea'); q = s.get('big', s['text'].strip('.')); h = int(H * .16); nat = t > d * .58; z = int(h * 1.45); L = text((q + '  ') * 3, F, z, '#0c0b0a', track=-z * .04)
    for i in range(-3, 5):
        y = H * .42 + i * h * .92
        if i == 0: continue
        if nat: k = (i + 3) % 6; a = pict(P, k, W + 200, h); o = int(100 + 90 * math.sin(t * 2.4 + i)); a0 = int(y - h / 2); r0, r1 = max(0, a0), max(0, min(H, a0 + h)); im[r0:r1] = a[r0 - a0:r1 - a0, o:o + W, :3] if r1 > r0 else im[r0:r1]
        else: b = np.dstack([canvas(W, h, '#f7f3ea'), np.ones((h, W), np.float32)]); c = b[..., :3].copy(); put(c, L, W / 2 + (i * 210 + (900 if i % 2 else -900) * (t - d * .3)) % W - W / 2, h / 2 + h * .12 * i, 1, 0, 1, blur=max(0, abs(i) - 1) * 5); a0 = int(y - h / 2); r0, r1 = max(0, a0), max(0, min(H, a0 + h)); im[r0:r1] = c[r0 - a0:r1 - a0] if r1 > r0 else im[r0:r1]
    y0, y1 = int(H * .42 - h * .42), int(H * .42 + h * .42); im[y0:y1] = pict(P, 2, W, y1 - y0)[..., :3] * .7 if nat else rgb('#f7f3ea'); return say(im, s['text'], W / 2, H * .42, int(W * .080), '#ffffff' if nat else INK, t + 9 * nat, P, .06)


def k_letter(im, s, t, W, H, P):
    d = s['end'] - s['start']; k = clamp(t / d); im[:] = paper(W, H, '#eeece6'); q = s.get('letter', 'O'); z = int(W * 1.2); M = text(q, F, z, '#0a0908', pad=.1); sc = .9 * math.exp(3.0 * k ** 1.6); put(im, M, W / 2 + (1 - k) * W * .5 - W * .12 * sc * (0 if q in 'OQCD0' else 1), H * .42 + z * .02 * sc, min(sc, 14), 6 * (1 - k)); return smear(im, (1 - k) * 26 + 3)


def k_scatter(im, s, t, W, H, P):
    d = s['end'] - s['start']; im[:] = paper(W, H, '#eeece6'); ws = s['words']; n = len(ws); e = seg(t, d * .58, .22)
    for i in range(6): x, y = W * (.18 + .64 * rnd(i, 7)), H * (.27 + .30 * ((i * .37 + .1) % 1)); k = back(seg(t, i * .07, .25)); put(im, pict(P, i, int(W * .17), int(W * .17)), x, y, k, 0, 1 - e, blur=e * 14)
    for i, w in enumerate(ws): k = out3(seg(t, .1 + i * .13, .2)); put(im, text(w, F, int(W * .075), INK, track=-2), W * (.26 + .48 * ((i * .62) % 1)), H * (.30 + .24 * i / max(1, n - 1)), 1, 0, k * (1 - e), blur=(1 - k) * 10 + e * 14)
    return say(im, s['text'], W / 2, H * .42, int(W * .098), INK, t - d * .62, P) if t > d * .6 else im


@functools.lru_cache(2)
def _hills(W, H):
    im = vertical(W, H, [(0, '#7f98a0'), (.45, '#a9b6b6'), (.75, '#b9c4bf'), (1, '#6f7f70')]) + (clouds(W, H, 21, 2, 4)[..., None] - .5) * .10; y = np.mgrid[0:H, 0:W][0]; x = np.arange(W) / W
    for i in range(6): r = H * (.52 + .055 * i - .035 * np.sin(x * (2.2 + i * .7) + i * 2.1) - .006 * np.sin(x * 21 + i)); m = np.clip((y - r) / 5, 0, 1)[..., None]; im = im * (1 - m) + rgb(mix('#aebbb8', '#3d5a40', (i / 5) ** 1.8)) * (1 + .10 * (clouds(W, H, 30 + i, 40)[..., None] - .5)) * m
    r = np.random.default_rng(8); g = im.copy()
    for i in range(5200): a, b = W * r.random(), H * (.80 + .20 * r.random() ** .7); l = 8 + 40 * (b / H - .78) * 3; cv2.line(g, (int(a), int(b)), (int(a + r.normal(0, 5)), int(b - l)), tuple(map(float, rgb(mix('#2f4a33', '#7f9a6a', r.random())) * .9)), 2, cv2.LINE_AA)
    return np.clip(g, 0, 1).astype(np.float32)


def desk_in_field(im, x, y, u, t=0.):
    """A small desk out in the grass: lit boxes, a lamp that is on, a mug that steams, papers that lift in the wind."""
    K = u; G = lambda px, py, w, h, c, r=.006, li=(-.4, -.7): lit(im, mask_of(im, [round_pts(x + px * K, y + py * K, w * K, h * K, r * K)]), c, li, .12); soft_shadow(im, x, y + .175 * K, .33 * K, .020 * K, .55); wind = math.sin(t * 1.9)
    [G(a, .095, .020, .155, '#7a4526') for a in (-.225, .225)]; [G(a, .085, .014, .125, '#5c331c') for a in (-.180, .180)]; G(0, .034, .43, .030, '#8f5631'); G(.0, .008, .52, .024, '#c07a4a')                                     # legs, drawer rail, top
    G(-.04, -.008, .070, .010, '#c4ccd2'); G(-.04, -.032, .018, .045, '#aeb8c0'); G(-.04, -.112, .185, .122, '#20262b', .008); cv2.fillPoly(im, [np.int32(round_pts(x - .04 * K, y - .114 * K, .168 * K, .102 * K, .004 * K) * 16)], tuple(map(float, rgb('#dff0ee'))), cv2.LINE_AA, 4)
    for i in range(4): cv2.line(im, (int(x - .112 * K), int(y + (-.146 + .018 * i) * K)), (int(x + (-.112 + (.09, .12, .07, .05 + .02 * wind)[i]) * K), int(y + (-.146 + .018 * i) * K)), tuple(map(float, rgb('#6f9a92' if i else '#e2703a'))), max(1, int(.006 * K)), cv2.LINE_AA)
    G(-.205, -.006, .058, .008, '#3b4a45'); P = [(-.205, -.008), (-.225, -.090), (-.170, -.150)]; [lit(im, mask_of(im, [np.array(capsule(a, b, .0055, .0055)) * K + [x, y]]), '#3b4a45') for a, b in zip(P, P[1:])]; lit(im, mask_of(im, [np.array([(-.185, -.165), (-.150, -.150), (-.140, -.112), (-.200, -.135)]) * K + [x, y]]), '#e2703a')
    g = np.zeros(im.shape[:2], np.float32); cv2.fillPoly(g, [np.int32(np.array([(-.198, -.132), (-.142, -.112), (-.095, .0), (-.235, .0)]) * K + [x, y])], 1.); im += cv2.GaussianBlur(g, (0, 0), .018 * K)[..., None] * rgb('#ffcf87') * (.42 + .03 * math.sin(t * 7)); G(.125, -.022, .038, .042, '#f3eee2', .008); G(.150, -.022, .014, .022, '#d9d2c2', .006)
    s = np.zeros(im.shape[:2], np.float32); [cv2.polylines(s, [np.int32([(x + (.118 + .012 * k + .008 * math.sin(v * 9 + t * 4 + k)) * K, y - (.05 + .10 * v) * K) for v in np.linspace(0, 1, 14)])], False, .8, max(1, int(.005 * K)), cv2.LINE_AA) for k in range(2)]; s = cv2.GaussianBlur(s, (0, 0), .004 * K)[..., None] * .5; im[:] = im * (1 - s) + .96 * s
    for i in range(3): h = .012 * i + .010 * max(0, wind) * i; cv2.fillPoly(im, [np.int32((np.array([(.175 + .004 * i, -.006 - .003 * i), (.240, -.006 - .003 * i - h), (.236, -.011 - .003 * i - h), (.172 + .004 * i, -.010 - .003 * i)]) * K + [x, y]) * 16)], tuple(map(float, rgb(('#e9e4d6', '#f5f1e6', '#ffffff')[i]))), cv2.LINE_AA, 4)
    [lit(im, mask_of(im, [np.array(capsule(a, b, .006, .006)) * K + [x, y]]), '#c9b08a') for a, b in (((.045, .10), (.030, .185)), ((.155, .10), (.170, .185)), ((.060, .10), (.052, .170)), ((.140, .10), (.148, .170)))]; G(.10, .098, .135, .022, '#2f6a49', .010); G(.10, .035, .125, .085, '#3f8a5e', .016); r = np.random.default_rng(3)
    for i in range(170): a = x + (r.random() - .5) * .66 * K; b = y + (.178 + .030 * r.random()) * K; l = (.020 + .040 * r.random()) * K; cv2.line(im, (int(a), int(b)), (int(a + (r.normal(0, .008) + .008 * wind) * K), int(b - l)), tuple(map(float, rgb(mix('#2f4a33', '#86a070', r.random())) * .95)), 2, cv2.LINE_AA)
    return im


def round_pts(cx, cy, w, h, r): r = min(r, w / 2, h / 2); return np.array([(cx + (w / 2 - r) * a + r * math.cos(v), cy + (h / 2 - r) * b + r * math.sin(v)) for a, b, v0 in ((1, 1, 0), (-1, 1, 1.571), (-1, -1, 3.142), (1, -1, 4.712)) for v in np.linspace(v0, v0 + 1.571, 6)])


def k_hills(im, s, t, W, H, P):
    d = s['end'] - s['start']; im[:] = zoom(_hills(W, H), 1.10 - .05 * t / d, .5, .8); desk_in_field(im, W / 2 + 12 * math.sin(t * .5), H * (.80 + .02 * (1 - t / d)), W * (1.15 + .06 * t / d), t); f = np.roll(clouds(W, H, 22, 2, 4), int(t * 26), 1)[..., None]; y = (np.mgrid[0:H, 0:W][0] / H)[..., None]; k = np.clip(f * 1.5 - .45, 0, 1) * np.exp(-((y - .60) / .14) ** 2) * .6; im[:] = im * (1 - k) + rgb('#c3cdca') * k; A = s['text'].split(); h = (len(A) + 1) // 2; say(im, ' '.join(A[:h]), W / 2, H * .39, int(W * .088), '#ffffff', t - .15, P, .14); return say(im, ' '.join(A[h:]), W / 2, H * .39 + W * .10, int(W * .088), '#ffffff', t - .15 - h * .14, P, .14)


@functools.lru_cache(2)
def _meadow(W, H):
    im = vertical(W, H, [(0, '#0e4f94'), (.5, '#5b9ad2'), (.62, '#cfe0ea'), (1, '#cfe0ea')]); y, x = np.mgrid[0:H, 0:W].astype(np.float32); n = clouds(W, H, 40, 3, 6); m = np.clip((n - .50 + .16 * np.exp(-((y / H - .10) / .12) ** 2) + .16 * np.exp(-((y / H - .52) / .07) ** 2)) * 5, 0, 1)[..., None]; sh = cv2.GaussianBlur(np.roll(n, 24, 0), (0, 0), 12)[..., None]; im = im * (1 - m) + np.clip(1.16 - sh * .32, 0, 1) * m; hz = H * (.62 - .03 * np.sin(x[0] / W * 2.4 + .4)); g = np.clip((y - hz) / 3, 0, 1)[..., None]; im = im * (1 - g) + rgb('#5f9a3a') * (1.05 - .4 * np.clip((y - hz) / (H * .4), 0, 1))[..., None] * g; r = np.random.default_rng(5); im = im.astype(np.float32).copy()
    B = np.sort(H * (.625 + .40 * r.random(15000) ** .8))
    for b in B: k = (b / H - .60) / .4; a = W * r.random(); l = 6 + 60 * k; cv2.line(im, (int(a), int(b)), (int(a + r.normal(0, 3 + 9 * k)), int(b - l)), tuple(map(float, rgb(mix('#2f6a1e', '#a3cf5a', r.random())) * (.8 + .3 * r.random()))), 1 + int(2.5 * k), cv2.LINE_AA)
    for _ in range(240): b = H * (.63 + .33 * r.random()); k = (b / H - .6) / .4; cv2.circle(im, (int(W * r.random()), int(b - 40 * k)), int(2 + 7 * k), (.97, .97, .95), -1, cv2.LINE_AA)
    return np.clip(im, 0, 1)


def eye(im, x, y, r, lx, ly, lid, sq=1.):
    if r < 1: return im
    w, h = r * .80 * sq, r * (1 - .72 * lid); cv2.ellipse(im, ((float(x), float(y)), (2 * w, 2 * h), 0), (1, 1, 1), -1, cv2.LINE_AA)
    if lid < .85: p = r * .52; m = np.zeros(im.shape[:2], np.uint8); cv2.ellipse(m, ((float(x), float(y)), (2 * w, 2 * h), 0), 255, -1, cv2.LINE_AA); L = np.zeros_like(im); a = np.zeros(im.shape[:2], np.uint8); c = (int(x + lx * r * .30), int(y + ly * r * .40)); cv2.ellipse(a, (c, (int(p * 1.5), int(p * 1.9)), 0), 255, -1, cv2.LINE_AA); L[:] = rgb('#101216'); cv2.circle(L, (int(c[0] - p * .25), int(c[1] - p * .45)), int(p * .22), (1, 1, 1), -1, cv2.LINE_AA); k = (np.minimum(a, m) / 255.)[..., None]; im[:] = im * (1 - k) + L * k
    return im


def k_eyes(im, s, t, W, H, P):
    d = s['end'] - s['start']; a = min(2.0, d * .36); b = a + .55; o = io3(seg(t, a - .5, .5)); im[:] = zoom(_hills(W, H), 1.05) * (1 - o) + smear(zoom(_meadow(W, H), 1.12 - .06 * out3(seg(t, a - .5, 1.2)) + .004 * t, .5, .7), 0, (1 - o) * 40) * o if o < 1 else zoom(_meadow(W, H), 1.06 + .004 * t, .5, .7); G = [(0, 0, 0), (.35, -1, .2), (.8, 1, -.1), (1.25, .2, .9), (a, 0, -.6), (b, .1, .3), (99, .1, .3)]; i = max(j for j, g in enumerate(G) if t >= g[0]); k = out3(seg(t, G[i][0], .14)); q = G[max(0, i - 1)]; lx, ly = lerp(q[1], G[i][1], k), lerp(q[2], G[i][2], k); bl = [.62, a - .1, 3.3, 4.6]; lid = max(max(0, 1 - abs(t - z) / .09) for z in bl); N = s['name'].upper(); z = min(int(W * .19), fit(N, 'black', 500, W * .74)); y = H * .42; w = text_w(N, 'black', z); j = N.find('O'); r = z * .43; m = io3(seg(t, a, .55))
    x0 = W / 2 - w / 2; ex = W / 2 if j < 0 else x0 + text_w(N[:j], 'black', z) + text_w('O', 'black', z) / 2; pop = back(seg(t, .02, .3)); eye(im, lerp(W / 2 - r * .95, ex, m), y + r * .06, r * pop, lx, ly, lid)
    if m < 1: eye(im, lerp(W / 2 + r * .95, W / 2 + r * 1.6, m), y + r * .06, r * pop * (1 - m), lx, ly, lid)
    x = x0
    for i, c in enumerate(N): cw = text_w(c, 'black', z); k = back(seg(t, a + .25 + i * .06, .3), 1.4); put(im, text(c, 'black', z, '#ffffff'), x + cw / 2, y + (1 - k) * z * .6, 1, 0, clamp(k * 1.5)) if i != j and k > 0 else None; x += cw
    T = s.get('tagline', '')
    if T: q = ' '.join(T.upper()); put(im, text(q, F, int(W * .040), '#ffffff'), W / 2, y + z * .74, 1, 0, seg(t, b + .2, .3))
    return im


KINDS = {k[2:]: v for k, v in list(globals().items()) if k.startswith('k_')}
NEED = {'paper': ['text'], 'tunnel': ['text'], 'room': ['text'], 'glass': [], 'stack': ['text'], 'bands': ['text'], 'letter': ['letter'], 'scatter': ['words', 'text'], 'hills': ['text'], 'eyes': ['name']}


def draw(P, t, W, H):
    S = P['shots']; i = max([j for j, s in enumerate(S) if t >= s['start'] - 1e-6] or [0]); s = S[i]; u = t - s['start']; im = KINDS[s['kind']](np.zeros((H, W, 3), np.float32), s, u, W, H, P)
    return grain(np.clip(drift(im, u, s['end'] - s['start'], i, P.get('drift', .02), .02, .3) if s['kind'] not in ('letter',) else im, 0, 1.1), .010, int(t * 24))


def words_of(s): return len(' '.join([s.get('text', ''), s.get('name', ''), s.get('tagline', '')]).split()) + len(s.get('words', []))


def check(P):
    F_ = base_check(P, list(KINDS), words_of); S = P.get('shots') or []; dirs = P.get('_dir', '.')
    for q in P.get('pictures', []): F_ += [] if os.path.exists(os.path.join(dirs, q)) else [('FAIL', 'pictures', f'no file {q}')]
    for i, s in enumerate(S):
        n = f"shot {i + 1} ({s.get('kind')})"; F_ += [('FAIL', n, f'needs {q}') for q in NEED.get(s.get('kind'), []) if not s.get(q)]
        if s.get('frames') and (not os.path.isdir(os.path.join(dirs, s['frames'])) or not _frames(os.path.join(dirs, s['frames']))): F_.append(('FAIL', n, f"no frames in {s['frames']}: run warm_room.py first"))
        if len(str(s.get('text', '')).split()) > 7: F_.append(('WARN', n, 'over 7 words. This style says one short thing at a time'))
        if s.get('kind') == 'eyes' and 'O' not in s.get('name', '').upper(): F_.append(('WARN', n, 'no O in the name: the eye has no letter to become and stays above it'))
    if S and S[-1].get('kind') == 'eyes' and S[-1]['end'] - S[-1]['start'] < 3.5: F_.append(('WARN', 'end', 'the name needs about 3.5 s: look round, land, hold (the measured reel uses 5.6 s)'))
    if P.get('drift', 0) > .06: F_.append(('WARN', 'drift', 'this style moves softly: 0.02 to 0.04'))
    return F_


if __name__ == '__main__':
    sys.exit(run_cli(__doc__, draw, check))
