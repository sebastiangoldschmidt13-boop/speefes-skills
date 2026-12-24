"""Mixed-media lyric film from a JSON plan: every line of the song gets its own material and its own small world.

Commands: check plan.json | sheet plan.json out.png [--at 0,1,2 | --n 16] | render plan.json out.mp4 --ffmpeg PATH [--jobs 8]
Shot kinds: eye     inked eye print on a card, hands and hearts, words typed on a strip
            torn    words[] printed on torn paper strips
            stamps  text as small cut-out letter tiles that fall and bounce
            blocks  words[] huge, two colours each, stepped copies and glitch edges
            chat    text in a message bubble, words run round a record; image (optional cover)
            lamp    text on a curve in red neon, felt puppet in a lamp circle
            shout   words[] on cards fly out of a paper head
            dust    words[] built from scratches between dust ribbons
            page    text on a calendar page that flips
            heart   words[] orbit a turning red heart on a wall with window light
            relief  words[] pressed into the wall, the camera visits each, then big closes round them
            trail   text; its last letter repeats along a long loop
            sign    text drawn as a neon sign, end
Every shot: start end, enter(cut|shrink|fade|flash). Plan: size, fps, bpm, key (the colour that ties it together).
Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read. Write your own words, or lines you have the rights to.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, sys
import cv2
import numpy as np
from motionkit import *
import motionkit as mk

KEY = '#c4161c'


def paper(W, H, c, seed=1, k=.09, dark=.45):
    im = ground(W, H, tuple(np.clip(rgb(c) * 1.12, 0, 1)), tuple(rgb(c) * (1 - dark)), .5, .45, 1.1, 1.8); f = _fibre(W, H, seed); return im * (1 + (f - .5)[..., None] * k * 3)


@functools.lru_cache(8)
def _fibre(W, H, seed):
    r = np.random.default_rng(seed); n = r.random((H, W)).astype(np.float32); a = cv2.GaussianBlur(n, (0, 0), 3, sigmaY=.6) + cv2.GaussianBlur(n, (0, 0), .6, sigmaY=3) + .35 * (clouds(W, H, seed, 6) - .5); return np.clip((a - a.mean()) / a.std() * .16 + .5, 0, 1)


def boil(t, fps=12): return int(t * fps)


def layer_of(mask, c): m = mask.astype(np.float32)[..., None]; return np.concatenate([rgb(c) * m, m], 2).astype(np.float32)


@functools.lru_cache(8)
def eye(w, h):
    """High-contrast eye, drawn: lids, lashes, iris spokes, brow, ink grain."""
    k = 2; W, H = w * k, h * k; m = np.zeros((H, W), np.float32) + 1; P = lambda a: np.int32(np.array(a) * [W, H]); r = np.random.default_rng(3)
    sh = clouds(W, H, 4, 3); y, x = np.mgrid[0:H, 0:W].astype(np.float32); x /= W; y /= H; tone = .86 - .7 * np.exp(-((x - .12) ** 2 / .012 + (y - .45) ** 2 / .06)) - .55 * np.exp(-((x - .5) ** 2 / .10 + (y - .335) ** 2 / .0035)) - .35 * np.exp(-((x - .55) ** 2 / .12 + (y - .74) ** 2 / .006)) + (sh - .5) * .5
    top = curve([(.13, .60), (.27, .43), (.48, .355), (.70, .42), (.90, .56)], 90); bot = curve([(.90, .56), (.72, .67), (.50, .70), (.30, .67), (.13, .60)], 90); q = np.zeros((H, W), np.uint8); cv2.fillPoly(q, [P(np.vstack([top, bot]))], 255); q = q > 0; tone[q] = 1.
    cx, cy, R = .52, .52, .165; d = np.hypot((x - cx) * W, (y - cy) * H) / W; a = np.arctan2(y - cy, (x - cx) * W / H); ir = (d < R) & q; tone[ir] = (.55 + .5 * np.sin(a * 46 + 3 * np.sin(a * 9)) * (d[ir].mean() * 0 + 1) - .9 * np.exp(-((d - R) / .018) ** 2))[ir]; tone[(d < R * .42) & q] = 0; tone[(np.hypot((x - .47) * W, (y - .455) * H) / W < .028) & q] = 1.2
    m = (tone + (r.random((H, W)) - .5) * .32 > .5).astype(np.uint8) * 255
    for i in range(44): j = 3 + i * 2; p = top[min(j, 89)]; l = .06 + .05 * r.random(); g = (p[0] - .5) * .9; cv2.polylines(m, [P(curve([p, (p[0] + g * l * .8, p[1] - l * .7), (p[0] + g * l * 2.1, p[1] - l * 1.25)], 14))], False, 0, max(2, W // 170), cv2.LINE_AA)
    cv2.polylines(m, [P(top)], False, 0, W // 42, cv2.LINE_AA); cv2.polylines(m, [P(bot)], False, 0, W // 130, cv2.LINE_AA)
    for i in range(170): u = i / 170; b = np.array([.14 + .74 * u, .27 - .11 * math.sin(u * 2.6)]); cv2.line(m, tuple(P(b)), tuple(P(b + [.05, -.045 + .05 * u + .02 * r.random()])), 0, max(2, W // 190), cv2.LINE_AA)
    g = cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255; return np.dstack([g * .96, g * .95, g * .93, np.ones_like(g)]).astype(np.float32)


@functools.lru_cache(8)
def heart_mask(s):
    y, x = np.mgrid[0:s, 0:s].astype(np.float32); x = (x / s - .5) * 2.5; y = (.55 - y / s) * 2.5; return np.clip(-((x * x + y * y - 1) ** 3 - x * x * y ** 3) * s * .25, 0, 1)


@functools.lru_cache(4)
def hand(s):
    """Reaching hand and arm, black and white print."""
    m = np.zeros((s, int(s * 2.4)), np.uint8); w = m.shape[1]; P = lambda a: np.int32(np.array(a, float) * [w, s])
    cv2.fillPoly(m, [P(curve([(-.05, .28), (.25, .30), (.46, .34), (.56, .40), (.60, .52), (.55, .62), (.42, .64), (.2, .68), (-.05, .76)], 80))], 255, cv2.LINE_AA)
    for a, b, c, t in (((.54, .42), (.72, .38), (.93, .47), .075), ((.55, .49), (.74, .50), (.90, .60), .072), ((.54, .55), (.70, .60), (.83, .70), .068), ((.51, .60), (.63, .68), (.73, .79), .06), ((.45, .38), (.55, .22), (.68, .19), .07)): cv2.polylines(m, [P(curve([a, b, c], 30))], False, 255, int(s * t * 1.5), cv2.LINE_AA)
    y, x = np.mgrid[0:s, 0:w].astype(np.float32); n = clouds(w, s, 8, 12); d = cv2.GaussianBlur(m, (0, 0), s * .05).astype(np.float32) / 255; g = ((d > .84) & (n > .5) | (n > .73)).astype(np.float32); a = m.astype(np.float32) / 255; return np.dstack([g * a * .93] * 3 + [a]).astype(np.float32)


def strip(im, s, n, x, y, size, rot=0., a=1.):
    f = text(s, 'type', size, '#f4f1ea', pad=.5).copy() if n >= len(s) else text(s[:max(n, 0)] + ' ' * (len(s) - max(n, 0)), 'type', size, '#f4f1ea', pad=.5).copy(); m = f[..., 3:]; f[..., :3] += rgb('#0b0a0a') * (1 - m); f[..., 3] = 1; return put(im, f, x, y, 1, rot, a, shadow=(8, 14, 16, .5))


def k_eye(im, s, t, W, H, P):
    im[:] = paper(W, H, s.get('color', '#8a3238'), 2); d = s['end'] - s['start']; k = back(seg(t, .05, .4), 1.1); fl = io3(seg(t, .45, .4)); w = int(W * .60); cx, cy = W / 2, H * .42; z = 1 + .035 * t; j = boil(t, 8)
    for i in range(12):
        a = i / 12 * 6.283 + .3; r = W * (.44 + .05 * (i % 3)); b = back(seg(t, .7 + i * .05, .3)); put(im, layer_of(heart_mask(120), '#0d0a0b'), cx + math.cos(a) * r, cy + math.sin(a) * r * 1.18, b * (.5 + .3 * rnd(i)) * z, 25 * math.sin(i * 3 + (j % 2) * .16), 1, (0, 40 * math.sin(i)), shadow=(6, 10, 8, .4))
    A = eye(w, w); B = np.ones((w, w, 4), np.float32); B[..., :3] *= rgb('#e9e4df'); yaw = 180 * (1 - fl); put(im, A if fl > .5 else B, cx, cy, k * z, -5 + 3 * math.sin(t), 1, (0, yaw if fl > .5 else 180 - yaw), shadow=(18, 34, 36, .55))
    for q, (x, y, r) in enumerate(((-.02, .84, -24), (1.0, .13, 158))): e = out3(seg(t, .15 + q * .15, .6)); put(im, hand(int(W * .26)), W * (x + (-.4 if q == 0 else .4) * (1 - e)) + 6 * (j % 2), H * y, 1, r + 2 * (j % 2), 1, shadow=(10, 18, 18, .5))
    q = s.get('text', ''); n = int(clamp((t - .8) / max(.4, d - 1.4)) * len(q)); sz = min(int(W * .066), fit(q, 'type', 200, W * .8)); return strip(im, q, n, cx, cy - w * z * .5 - sz * 1.5, sz, -5 + 3 * math.sin(t)) if t > .75 else im


@functools.lru_cache(32)
def torn(w, h, seed, c='#cfc7c0'):
    r = np.random.default_rng(seed); p = 26; W, H = w + 2 * p, h + 2 * p
    def edge(n, a): e = r.normal(0, 1, n); return cv2.GaussianBlur(e.reshape(1, -1).astype(np.float32), (0, 0), 2.2).ravel() * a + cv2.GaussianBlur(e[::-1].reshape(1, -1).astype(np.float32), (0, 0), 14).ravel() * a * 4
    def poly(g, a): x = np.linspace(p - g, W - p + g, 120); y = np.linspace(p - g, H - p + g, 50); return np.int32(np.vstack([np.stack([x, p - g + edge(120, a)], 1), np.stack([W - p + g + edge(50, a), y], 1), np.stack([x[::-1], H - p + g + edge(120, a)], 1), np.stack([p - g + edge(50, a), y[::-1]], 1)]) * 16)
    L = np.zeros((H, W, 4), np.float32); a = np.zeros((H, W), np.uint8); cv2.fillPoly(a, [poly(9, 4)], 255, cv2.LINE_AA, 4); b = np.zeros((H, W), np.uint8); cv2.fillPoly(b, [poly(0, 3)], 255, cv2.LINE_AA, 4); a = a[..., None] / 255.; b = b[..., None] / 255.; f = _fibre(W, H, seed)[..., None]
    L[..., :3] = (rgb('#f3efe9') * (1 - b) + rgb(c) * (.86 + .28 * f) * b) * a; L[..., 3:] = a; return L.astype(np.float32)


def k_torn(im, s, t, W, H, P):
    im[:] = paper(W, H, P.get('key', KEY), 3, .10, .72); ws = s['words']; n = len(ws); C = s.get('colors', ['#c9a0d6', '#f1ec7a', '#f0a37f', '#9fd3c7']); st = min(.42, (s['end'] - s['start'] - .4) / n); j = boil(t)
    for i, w in enumerate(ws):
        u = t - i * st
        if u < 0: continue
        sz = min(int(W * .27), fit(w, 'cond', 500, W * .72)); L = _torn_word(w, sz, C[i % len(C)], i + 5); k = out5(u / .22); x = W * (.46 if i % 2 == 0 else .55); y = H * (.42 + (i - (n - 1) / 2) * min(.165, .62 / n)); put(im, L, x + (1 - k) * W * (-.9 if i % 2 == 0 else .9), y, 1.02 + u * .02, (-9 if i % 2 == 0 else 7) + (1 - k) * 16 + .7 * (j % 2), 1, shadow=(14, 26, 24, .6), ghosts=((1 - k) * W * .14, 0, 4) if k < .93 else None)
    return im


@functools.lru_cache(32)
def _torn_word(w, sz, c, seed):
    T = text(w, 'cond', sz, c, pad=.05); L = torn(int(T.shape[1] * 1.12), int(sz * 1.12), seed).copy(); g = _fibre(L.shape[1], L.shape[0], seed + 9)[..., None]; B = L[..., :3].copy(); put(B, T, L.shape[1] / 2, L.shape[0] / 2); L[..., :3] = B * (.9 + .2 * g); return L


TILE = [('#f2c230', '#b3131b'), ('#e9e4da', '#1b1a1a'), ('#c61f2b', '#f7e9c8'), ('#f4a6b8', '#7a1030'), ('#2f9e8f', '#f6f0dc'), ('#f28a2e', '#ffffff'), ('#e8d9a8', '#30539c')]


@functools.lru_cache(64)
def tile(c, i, s):
    g, k = TILE[(i * 3 + ord(c)) % 7]; f = ['slab', 'cond', 'fat', 'black', 'serif'][(i * 2 + ord(c)) % 5]; r = np.random.default_rng(i + ord(c)); p = np.array([(.06, .05), (.95, .08), (.93, .94), (.05, .93)]) + r.normal(0, .03, (4, 2)); m = np.zeros((s, s), np.uint8); cv2.fillPoly(m, [np.int32(p * s * 16)], 255, cv2.LINE_AA, 4); L = layer_of(m / 255., g).copy(); B = L[..., :3].copy(); put(B, text(c, f, int(s * .74), k), s / 2, s / 2, 1, r.normal(0, 5)); L[..., :3] = B * L[..., 3:]; return L


@functools.lru_cache(8)
def _fall(n, W, H, s, seed, T):
    """Small falling-box simulation: gravity, floor, walls, pairwise push. 120 steps a second."""
    r = np.random.default_rng(seed); x = np.linspace(.18, .82, n) * W; y = np.full(n, -s * 1.) - np.arange(n) % 4 * s * .9; v = np.stack([r.normal(0, 90, n), r.normal(0, 60, n)], 1); a = r.normal(0, 30, n); w = r.normal(0, 200, n); fl = H * .60; O = []
    for q in range(int(T * 120) + 2):
        v[:, 1] += 3400 / 120; x += v[:, 0] / 120; y += v[:, 1] / 120; a += w / 120
        for i in range(n):
            if y[i] > fl - s * .45: y[i] = fl - s * .45; v[i, 1] *= -.42; v[i, 0] *= .9; w[i] = w[i] * .5 - (((a[i] + 45) % 90) - 45) * 2.2
            if x[i] < s * .6 or x[i] > W - s * .6: x[i] = min(max(x[i], s * .6), W - s * .6); v[i, 0] *= -.6
            for j in range(i):
                dx, dy = x[i] - x[j], y[i] - y[j]; d = math.hypot(dx, dy) + 1e-3
                if d < s * .96: e = (s * .96 - d) / d * .5; x[i] += dx * e; y[i] += dy * e; x[j] -= dx * e; y[j] -= dy * e; q1 = ((v[i] - v[j]) @ [dx, dy]) / d / d * .7; v[i] -= np.array([dx, dy]) * q1; v[j] += np.array([dx, dy]) * q1
        if q % 2 == 0: O.append(np.stack([x, np.minimum(y, fl - s * .4), a], 1).copy())
    return O


def star_paper(im, x, y, r, c, rot, n=5): p = np.array([(math.cos(i * math.pi / n) * (r if i % 2 == 0 else r * .30), math.sin(i * math.pi / n) * (r if i % 2 == 0 else r * .30)) for i in range(2 * n)]) + r; m = np.zeros((int(2 * r), int(2 * r)), np.uint8); cv2.fillPoly(m, [np.int32(p * 16)], 255, cv2.LINE_AA, 4); L = layer_of(m / 255., c); L[..., :3] *= (.88 + .2 * _fibre(m.shape[1], m.shape[0], 4))[..., None]; return put(im, L, x, y, 1, rot, shadow=(12, 24, 24, .6))


def k_stamps(im, s, t, W, H, P):
    im[:] = paper(W, H, P.get('key', KEY), 3, .10, .72); q = [c for c in s['text'] if c != ' ']; n = len(q); d = s['end'] - s['start']; sz = int(min(W * .16, W * .92 / n * 1.5)); S = _fall(n, W, H, sz, 3, d); f = S[min(len(S) - 1, int(t * 60))]; b = io3(seg(t, d * .52, .45)); sp = min(sz * .96, W * .88 / n)
    star_paper(im, W * .06, H * .22, W * .30, '#f3a9a4', t * 26); star_paper(im, W * .98, H * .66, W * .34, '#f6c1b8', 40 - t * 20)
    for i, c in enumerate(q): a = (i - (n - 1) / 2); tx, ty, ta = W / 2 + a * sp, H * .42 + a * a * sp * .035 - sp * .3, a * 3.4; x, y, r = f[i]; r = ((r + 180) % 360) - 180; put(im, tile(c, i, sz), lerp(x, tx, b), lerp(y, ty, b) - math.sin(b * math.pi) * H * .06, 1 + .12 * math.sin(b * math.pi), lerp(r, ta, b) + (boil(t, 8) + i) % 2 * 1.4, shadow=(8, 14, 12, .55))
    return im


def k_blocks(im, s, t, W, H, P):
    im[:] = paper(W, H, P.get('key', KEY), 3, .10, .72); ws = s['words']; n = len(ws); C = [('#2f7fd0', '#ffd92e'), ('#35c26a', '#ff8a2e'), ('#ff5fa2', '#3b2bd0'), ('#19c5c0', '#ffe9c9')]; st = min(.5, (s['end'] - s['start'] - .35) / n); j = boil(t)
    for i, w in enumerate(ws):
        u = t - i * st
        if u < 0: continue
        a, b = C[i % 4]; sz = min(int(W * .40), fit(w, 'slab', 700, W * .80)); k = out5(u / .2); L = _block(w, sz, a, b, j % 3); y = H * (.42 + (i - (n - 1) / 2) * min(.19, .66 / n)); x = W * (.45 if i % 2 == 0 else .55)
        put(im, L, x + (1 - k) * W * (.7 if i % 2 else -.7), y, .98 + .06 * k + u * .02, (-6 if i % 2 == 0 else 5) + 1.2 * ((j + i) % 2) + (1 - k) * 12, 1, (0, 14 * math.sin(t * 2 + i)), shadow=(16, 34, 26, .65))
    return im


@functools.lru_cache(48)
def _block(w, sz, a, b, j):
    T = text(w, 'slab', sz, '#ffffff', pad=.25); h, q = T.shape[:2]; o = int(sz * .13); L = np.zeros((h + o, q + o, 4), np.float32); r = np.random.default_rng(j + 7)
    for i in range(o, 0, -2):
        M = tint(T, b); sh = int(r.normal(0, sz * .012)); v = L[i:i + h, i:i + q]; m = np.roll(M, sh, 1); v *= 1 - m[..., 3:]; v += m
    F = tint(T, a).copy(); y = np.arange(h)[:, None, None]; F[..., :3] *= np.where((y // max(2, int(sz * .022))) % 2 == 0, 1., .84)
    for i in range(7): y0 = r.integers(0, h - 8); hh = r.integers(3, max(4, int(sz * .05))); F[y0:y0 + hh] = np.roll(F[y0:y0 + hh], int(r.normal(0, sz * .07)), 1)
    v = L[:h, :q]; v *= 1 - F[..., 3:]; v += F; return L


@functools.lru_cache(4)
def _doodles(W, H):
    m = np.zeros((H, W), np.uint8); r = np.random.default_rng(2); u = W / 9
    for a in range(10):
        for b in range(int(H / u) + 1):
            x, y = (a + .5 * (b % 2)) * u, b * u; k = r.integers(0, 6); q = u * .27; w = 2; pt = lambda *p: np.int32([(x + X * q, y + Y * q) for X, Y in p])
            if k == 0: cv2.circle(m, (int(x), int(y)), int(q), 255, w, cv2.LINE_AA); cv2.circle(m, (int(x - q * .35), int(y - q * .2)), 2, 255, -1); cv2.circle(m, (int(x + q * .35), int(y - q * .2)), 2, 255, -1); cv2.ellipse(m, (int(x), int(y)), (int(q * .55), int(q * .5)), 0, 20, 160, 255, w, cv2.LINE_AA)
            elif k == 1: cv2.polylines(m, [pt(*[(math.cos(i * .628 - 1.57) * (1.1 if i % 2 == 0 else .5), math.sin(i * .628 - 1.57) * (1.1 if i % 2 == 0 else .5)) for i in range(10)])], True, 255, w, cv2.LINE_AA)
            elif k == 2: cv2.rectangle(m, tuple(pt((-1, -.7))[0]), tuple(pt((1, .7))[0]), 255, w, cv2.LINE_AA); cv2.polylines(m, [pt((-1, -.7), (0, .15), (1, -.7))], False, 255, w, cv2.LINE_AA)
            elif k == 3: cv2.polylines(m, [pt((0, 1), (-1, 0), (-.6, -.8), (0, -.3), (.6, -.8), (1, 0))], True, 255, w, cv2.LINE_AA)
            elif k == 4: cv2.ellipse(m, (int(x), int(y)), (int(q), int(q * .5)), r.integers(0, 180), 0, 360, 255, w, cv2.LINE_AA)
            else: cv2.polylines(m, [pt((-1, .3), (-.4, -.5), (.2, .4), (.9, -.4))], False, 255, w, cv2.LINE_AA)
    return m.astype(np.float32)[..., None] / 255


@functools.lru_cache(4)
def record(s, lab):
    y, x = np.mgrid[0:s, 0:s].astype(np.float32) / s * 2 - 1; r = np.hypot(x, y); a = np.arctan2(y, x); v = .055 + .03 * np.sin(r * 260) + .16 * np.abs(np.cos(a - .8)) ** 14 * (r > .36); c = np.repeat(v[..., None], 3, 2); c[r < .34] = rgb(lab); c[r < .035] = .02; m = np.clip((1 - r) * s / 2.5, 0, 1)[..., None]; return np.concatenate([c * m, m], 2).astype(np.float32)


@functools.lru_cache(4)
def cover(s, path, key):
    if path: return mk.picture(path, s)
    L = np.ones((s, s, 4), np.float32); L[..., :3] = vertical(s, s, [(0, '#f0a27a'), (.55, '#c4495a'), (1, '#3a1430')]); B = L[..., :3].copy(); put(B, layer_of(np.clip((1 - np.hypot(*np.meshgrid(np.linspace(-1, 1, s), np.linspace(-1, 1, s)))) * s / 3, 0, 1), '#ffe3b0'), s * .5, s * .42, .5)
    for i in range(4): p = [(j / 20 * s, s * (.62 + .1 * i - .07 * math.sin(j * .5 + i * 2))) for j in range(21)] + [(s, s), (0, s)]; cv2.fillPoly(B, [np.int32(p)], tuple(map(float, mix('#7a2040', '#14060f', i / 3))), cv2.LINE_AA)
    L[..., :3] = B; return L


def ring_text(im, q, cx, cy, r, a0, name, size, c, k=1., alpha=1., inward=False):
    a = a0
    for i, ch in enumerate(q):
        w = font(name, size).getlength(ch); a += w / 2 / r
        if i < k * len(q): put(im, text(ch, name, size, c), cx + math.cos(a) * r, cy + math.sin(a) * r, 1, math.degrees(a) + 90, alpha)
        a += w / 2 / r + size * .05 / r
    return im


def k_chat(im, s, t, W, H, P):
    im[:] = ground(W, H, '#14262e', '#0c171d'); im += _doodles(W, H) * .045; q = s['text']; ws = q.split(); d = s['end'] - s['start']; sz = int(W * .064); L = []; l = ''
    for w in ws:
        if l and text_w(l + ' ' + w, 'light', sz) > W * .62: L.append(l); l = w
        else: l = (l + ' ' + w).strip()
    L.append(l); bw, bh = int(max(text_w(x, 'light', sz) for x in L) + W * .12), int(len(L) * sz * 1.3 + W * .13); k = back(seg(t, .05, .35), 1.2); by = H * .57; bx = W * .56; B = round_rect(bw, bh, int(W * .05), '#0b7a66').copy(); C = B[..., :3].copy(); i = 0; st = min(.24, d * .5 / len(ws))
    for r, x in enumerate(L):
        px = W * .055
        for w in x.split(): ww = text_w(w, 'light', sz); e = seg(t, .25 + i * st, .2); put(C, text(w, 'light', sz, '#f2fbf8'), px + ww / 2, W * .045 + sz * (.62 + 1.3 * r), 1, 0, e, blur=(1 - e) * 6); px += ww + text_w(' ', 'light', sz); i += 1
    put(C, text('08:00', 'light', int(sz * .5), '#a9d8cc'), bw - W * .10, bh - W * .045); B[..., :3] = C * B[..., 3:]; r = int(W * .56); o = out3(seg(t, .35, .8)); x, y = W * .36, H * .30; put(im, record(r, P.get('key', KEY)), x + o * W * .33, y, 1, t * 90, 1, (0, 16), shadow=(14, 26, 30, .5)); R = s.get('round', q); ring_text(im, R, x + o * W * .33, y, r * .36, t * .9 - 1.5, 'light', int(W * .045), '#ffffff', seg(t, .8, d - 1.1), seg(t, .7, .3))
    put(im, cover(r, os.path.join(P.get('_dir', ''), s['image']) if s.get('image') else None, P.get('key', KEY)), x - (1 - out5(t / .4)) * W, y, 1, -4, 1, (0, 14), shadow=(14, 26, 30, .5)); return put(im, B, bx, by, k * (1 + .015 * t), -5, 1, (6, -14), shadow=(12, 26, 28, .45))


@functools.lru_cache(4)
def puppet(w, h, who=0):
    """A felt shadow figure in profile: 0 short hair and collar, 1 a bun and a fringe. Both look to the left."""
    m = np.zeros((h, w), np.uint8); r = np.random.default_rng(5); face = [(.40, .045), (.30, .080), (.262, .128), (.258, .160), (.225, .196), (.215, .210), (.252, .220), (.245, .238), (.256, .248), (.248, .264), (.262, .282), (.300, .300), (.400, .298), (.420, .330), (.600, .330), (.610, .240), (.690, .170), (.670, .085), (.560, .035)]
    fill = lambda q, n=160: cv2.fillPoly(m, [np.int32(curve(q, n) * [w, h] * 16)], 255, cv2.LINE_AA, 4); fill(face + face[:1])
    if who: cv2.circle(m, (int(w * .72), int(h * .075)), int(w * .105), 255, -1, cv2.LINE_AA); fill([(.24, .135), (.27, .06), (.42, .012), (.60, .015), (.72, .10), (.74, .21), (.68, .30), (.62, .20), (.40, .10), (.24, .135)])
    else: fill([(.27, .115), (.245, .055), (.33, .040), (.36, -.002), (.46, .022), (.55, -.006), (.62, .035), (.72, .055), (.73, .14), (.68, .22), (.60, .20), (.45, .10), (.27, .115)])
    p = curve([(.42, .31), (.30, .355), (.14, .41), (.09, .60), (.05, .80), (.02, 1.02), (.98, 1.02), (.94, .72), (.88, .42), (.72, .355), (.60, .31)], 160) * [w, h]; cv2.fillPoly(m, [np.int32([(w * .36, h * .37), (w * .30, h * .30), (w * .47, h * .335)])], 255, cv2.LINE_AA) if not who else None; p += r.normal(0, w * .006, p.shape); cv2.fillPoly(m, [np.int32(p)], 255, cv2.LINE_AA); m = cv2.GaussianBlur(m, (0, 0), 1.6).astype(np.float32) / 255; rim = np.clip(m - np.roll(cv2.GaussianBlur(m, (0, 0), w * .02), int(w * .025), 1), 0, 1)[..., None]; f = np.clip(clouds(w, h, 6, 9) * .9 + (_fibre(w, h, 8) - .5) * .5, 0, 1)[..., None]; c = rgb('#0b1a26') * (1 - f) + rgb('#2b6f8e') * f + rim * rgb('#ffb46a') * .75; return np.concatenate([c * m[..., None], m[..., None]], 2).astype(np.float32)


def k_lamp(im, s, t, W, H, P):
    im[:] = paper(W, H, '#7a2412', 6, .10, .80); r = W * .27; x, y = W * .36, H * .30; k = out3(seg(t, 0, .35)); on = .92 + .08 * math.sin(t * 23) * (t < .5); Y, X = np.mgrid[0:H, 0:W].astype(np.float32); d = np.hypot((X - x) / 1., (Y - y) / 1.25) / (r * (3.2 - 2.2 * k)); m = np.clip((1 - d) * 22, 0, 1)[..., None]; im[:] = im * (1 - m) + rgb('#fff6e2') * m * on; im += (np.clip(1.9 - d, 0, 1)[..., None] ** 3 * .35 * rgb('#ffb46a')); pw, ph = int(W * .50), int(H * .50); sway = 7 * math.sin(t * 1.7)
    q = np.zeros((H, W, 3), np.float32); a = np.zeros((H, W, 3), np.float32); U = puppet(pw, ph)[:, ::-1]; V = puppet(pw, ph, 1); put(q, U, x + W * .03 - sway * 2, y + ph * .30, .62, sway * .6); O = U.copy(); O[..., :3] = O[..., 3:]; put(a, O, x + W * .03 - sway * 2, y + ph * .30, .62, sway * .6); mm = m * a; im[:] = im * (1 - mm) + q * m * .9; put(im, V, W * .66, H * .60, 1.04, -9 + sway, 1, shadow=(-22, 30, 30, .6)); p = curve([(W * .07, H * .515), (W * .28, H * .570), (W * .55, H * .575), (W * .94, H * .505)], 400); g = np.zeros((H, W, 3), np.float32); T = s['text']; sz = int(min(W * .105, W * .80 / max(1, text_w(T, 'geo', 100)) * 100)); D = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]; u = 0
    for i, c in enumerate(T): w = font('geo', sz).getlength(c); j = min(398, int(np.searchsorted(D, u + w / 2))); e = seg(t, .35 + i * .045, .2); tg = p[j + 1] - p[j]; put(g, text(c, 'geo', sz, '#ff8a70'), p[j][0], p[j][1], 1, math.degrees(math.atan2(tg[1], tg[0])), e); u += w * 1.03
    im += cv2.GaussianBlur(g, (0, 0), 26) * np.array([2.6, .7, .4], np.float32) + cv2.GaussianBlur(g, (0, 0), 7) * np.array([1.2, .35, .25], np.float32) + g; return im


def scrawl(n, s, seed, j):
    r = np.random.default_rng(seed + j); p = np.cumsum(r.normal(0, 1, (n, 2)), 0) * .25 + r.normal(0, .55, (n, 2)); return p / (np.abs(p).max() + 1e-6) * s


@functools.lru_cache(8)
def _face(w, h, j):
    P = curve([(.05, 1.02), (.10, .74), (.02, .50), (.10, .24), (.34, .08), (.62, .12), (.78, .30), (.80, .42), (.92, .55), (.82, .58), (.86, .64), (.79, .67), (.84, .72), (.76, .80), (.58, .82), (.54, 1.02)], 160) * [w, h]; m = np.zeros((h, w), np.uint8); cv2.fillPoly(m, [np.int32(P)], 255, cv2.LINE_AA); x = np.arange(w)[None] + np.arange(h)[:, None] * -.22; i = ((x / (w * .062)).astype(int)) % 5; C = np.array([rgb(c) for c in ('#f7c21f', '#fff3df', '#f3a08c', '#fbd65a', '#f8ead2')]); c = C[i] * (.9 + .2 * _fibre(w, h, 3))[..., None]; a = m[..., None] / 255.; L = np.concatenate([c * a, a], 2).astype(np.float32); cv2.polylines(L, [np.int32(P + np.random.default_rng(j).normal(0, 1.5, P.shape))], False, (.75, .06, .10, 1), 5, cv2.LINE_AA)
    for q in range(9): z = scrawl(70, w * .17, q, j) + [w * (.16 + .30 * rnd(q, 1)), h * (.17 + .28 * rnd(q, 2))]; cv2.polylines(L, [np.int32(curve(z, 300))], False, (.10, .06, .06, 1), 2, cv2.LINE_AA)
    return L


def k_shout(im, s, t, W, H, P):
    im[:] = paper(W, H, '#7c3038', 7, .12, .5); j = boil(t, 8); ws = s['words']; mx, my = W * .41, H * .515
    for i in range(6): p = curve([(W * rnd(i, a), H * rnd(i, a + 9)) for a in range(4)], 140); o = int((t * .35 + i * .2) % 1 * 90); q = strokes(W, H, [p[o:o + 60][a:a + 4] for a in range(0, 56, 5)], ['#6fd8cf', '#d05fe0', '#7fb0ff'][i % 3], 7); im += cv2.GaussianBlur(q[..., :3], (0, 0), 9) * .9; over(im, q, .6)
    a = -.86; b = .02; m = np.zeros((H, W), np.uint8); cv2.fillPoly(m, [np.int32([(mx, my), (mx + W * 1.6 * math.cos(a), my + W * 1.6 * math.sin(a)), (mx + W * 1.6 * math.cos(b), my + W * 1.6 * math.sin(b))])], 255); m = cv2.GaussianBlur(m, (0, 0), 14).astype(np.float32)[..., None] / 255 * out3(t / .3); im[:] = im * (1 - m * .72) + rgb('#f4a45a') * m * .72; fw, fh = int(W * .52), int(W * .62); talk = abs(math.sin(t * 9)); put(im, _face(fw, fh, j % 3), W * .18, H * .52 + 6 * talk, 1.0, 2 * talk - 3, 1, shadow=(14, 26, 26, .55)); n = len(ws); st = min(.3, (s['end'] - s['start'] - .4) / n)
    for i, w in enumerate(ws):
        u = t - .1 - i * st
        if u < 0: continue
        k = out3(u / .4); g = i // 2; tx = W * (.50 + .28 * (i % 2)) + W * .03 * math.sin(i * 5); ty = H * (.47 - .068 * g - .04 * (i % 2)); sz = int(W * .078); put(im, _card(w, sz, j % 3), lerp(mx, tx, k), lerp(my, ty, k), .3 + .7 * k + u * .02, -14 + 5 * math.sin(i * 4) + (1 - k) * 30 + ((j + i) % 2) * 1.2, 1, (0, 12 * math.sin(t * 2 + i)), shadow=(8, 16, 14, .5))
    return im


@functools.lru_cache(64)
def _card(w, sz, j):
    T = text(w, 'light', sz, '#d3141c', pad=.22, stroke=2, stroke_color='#d3141c'); h, q = T.shape[:2]; L = np.ones((h, q, 4), np.float32); L[..., :3] = rgb('#fff0a8') * (.9 + .2 * _fibre(q, h, 5))[..., None]; r = np.random.default_rng(j)
    for i in range(7): a, b = r.random(2), r.random(2); cv2.line(L, (int(a[0] * q), int(a[1] * h)), (int(b[0] * q), int(b[1] * h)), tuple(map(float, rgb('#f0a63a'))) + (1.,), 2, cv2.LINE_AA)
    B = L[..., :3].copy(); put(B, T, q / 2, h / 2); L[..., :3] = B; cv2.rectangle(L, (3, 3), (q - 4, h - 4), (.83, .08, .12, 1), 6); return L


@functools.lru_cache(4)
def _ribbon(W, H, k):
    r = np.random.default_rng(k); n = 14000; p = curve([[(.55, -.1), (.72, .2), (.60, .42), (.20, .55), (-.1, .60)], [(-.1, .12), (.2, .30), (.6, .40), (.9, .62), (1.1, .9)], [(.1, 1.1), (.4, .8), (.85, .7), (1.1, .4)]][k], 500) * [W, H]; i = r.integers(0, 500, n); q = p[i] + r.normal(0, W * .035, (n, 2)); return q, r.random(n)


def k_dust(im, s, t, W, H, P):
    im[:] = ground(W, H, '#1d0512', '#070106'); g = np.zeros((H, W), np.float32)
    for k in range(3):
        q, a = _ribbon(W, H, k); q = q + np.stack([np.sin(a * 40 + t * 2), np.cos(a * 31 + t * 2.3)], 1) * W * .008 + [t * 10, 0]; x, y = q[:, 0].astype(int), q[:, 1].astype(int); o = (x > 1) & (x < W - 2) & (y > 1) & (y < H - 2)
        np.maximum.at(g, (y[o], x[o]), .4 + .6 * a[o]); np.maximum.at(g, (y[o], x[o] + 1), .3 * a[o] + .2)
    im += (cv2.GaussianBlur(g, (0, 0), 12) * 4.2 + g * 1.7)[..., None] * rgb('#c21f86'); ws = s['words']; n = len(ws); st = min(.36, (s['end'] - s['start'] - .5) / n); T = np.zeros((H, W, 3), np.float32); j = boil(t); r = 0; X = W * .10; Y = H * .33
    for i, w in enumerate(ws):
        sz = int(W * (.150 if i % 3 != 1 else .118)); ww = text_w(w, 'sans', sz)
        if X + ww > W * .92: X = W * .12; Y += W * .19; r += 1
        u = t - i * st
        if u > 0: k = out3(u / .35); L = _scratch(w, sz, j % 4, round(1 - k, 1)); put(T, L, X + ww / 2, Y + W * .025 * math.sin(i * 3), 1, 7 * math.sin(i * 2.3), k)
        X += ww + W * .045
    im += cv2.GaussianBlur(T, (0, 0), 20) * np.array([.55, .7, .75], np.float32) + cv2.GaussianBlur(T, (0, 0), 5) * .5 + T; return im


@functools.lru_cache(128)
def _scratch(w, sz, j, out):
    T = text(w, 'sans', sz, '#f1f7f5'); h, q = T.shape[:2]; m = np.zeros((h, q), np.uint8); r = np.random.default_rng(j + 11); n = int(q * h / 95)
    for i in range(n): x, y = r.integers(0, q), r.integers(0, h); a = r.random() * 6.283; l = sz * .10; cv2.line(m, (x, y), (int(x + math.cos(a) * l), int(y + math.sin(a) * l)), 255, 1, cv2.LINE_AA)
    k = np.clip(m / 255. * 1.1 + .45 - out * .6, 0, 1)[..., None]; return (T * k).astype(np.float32)


@functools.lru_cache(4)
def _sunbars(W, H):
    y, x = np.mgrid[0:H, 0:W].astype(np.float32); u = (x * .80 + y * .60) / W; b = ((u * 2.05) % 1); m = np.clip((.30 - np.abs(b - .5)) * 30, 0, 1); n = clouds(W, H, 12, 5); m *= np.clip((n - .22) * 5, .25, 1); return cv2.GaussianBlur(m, (0, 0), 9)


def wall(W, H, t=0.): o = int(max(0, W * .1 - t * W * .008)); b = _sunbars(int(W * 1.1) + 1, H)[:, o:o + W, None]; f = _fibre(W, H, 13)[..., None]; return (rgb('#4c1219') * (1 - b) + rgb('#f0a0a4') * b) * (.80 + .40 * f)


def k_page(im, s, t, W, H, P):
    im[:] = wall(W, H, t); w, h = int(W * .60), int(W * .66); L = np.ones((h, w, 4), np.float32); L[..., :3] = rgb('#fbf8f4'); L[:int(h * .2), :, :3] = rgb('#d6123c'); B = L[..., :3].copy(); q = s['text']; put(B, text(q, 'sans', fit(q, 'sans', 500, w * .8), '#e01616'), w / 2, h * .60); put(B, text(s.get('small', ''), 'sans', int(h * .09), '#ffffff'), w / 2, h * .1) if s.get('small') else None; L[..., :3] = B; k = out3(t / .55); N = 4
    for i in range(N, -1, -1):
        u = seg(t, .08 + i * .12, .34)
        if i == N or u < 1: put(im, L if i == N else np.concatenate([np.ones((h, w, 3), np.float32) * .93, np.ones((h, w, 1), np.float32)], 2), W / 2 + u * W * .1 * (i < N), H * .41 + (1 - k) * H * .5 - (u * H * .10 if i < N else 0), 1 + .02 * t, 4 - 10 * (1 - k) + (u * 30 if i < N else 0), 1, (-88 * u if i < N else 0, 12 * math.sin(t * 1.6)), shadow=(24, 44, 34, .45))
    return im


def k_heart(im, s, t, W, H, P):
    im[:] = wall(W, H, t); ws = s['words']; d = s['end'] - s['start']; cx, cy = W / 2, H * .41; a = t * 1.9; c = math.cos(a); S = int(W * .66); M = heart_mask(S); y, x = np.mgrid[0:S, 0:S].astype(np.float32) / S; D = 13; k = back(t / .45, 1.3); beat = 1 + .035 * max(0, math.sin(t * 2 * math.pi * P.get('bpm', 120) / 60)) ** 4; put(im, layer_of(M, '#000000'), cx + W * .07, cy + W * .12, k * beat, 0, .34, blur=30, sx=max(.12, abs(c)))
    P0 = []
    for i, w in enumerate(ws * (1 if len(ws) > 5 else 2)): n = len(ws) * (1 if len(ws) > 5 else 2); q = i / n * 6.283 - t * 1.5; P0.append((math.cos(q), math.sin(q), w, i))
    def words(front):
        for z, xx, w, i in P0:
            if (z > 0) == front: e = seg(t, .3 + i * .1, .3); put(im, text(w, 'sans', int(W * .072), '#ffffff'), cx + xx * W * .43, cy + W * .03 * z, .72 + .28 * z, 0, e * (.45 + .55 * (z > 0)), (0, -math.degrees(math.asin(max(-1, min(1, xx)))) * .9), blur=2.5 * (z < 0))
    words(False); th = W * .10; sg = 1 if math.sin(a) > 0 else -1
    for i in range(D, -1, -1):
        o = (i / D - .5) * th * math.sin(a); f = i == 0
        if f: v = 1.05 - .5 * y + .22 * c * (x - .5); C = rgb(P.get('key', '#e01414'))[None, None] * np.clip(v, .4, 1.3)[..., None] + .35 * np.exp(-((x - .33) ** 2 + (y - .28) ** 2) / .006)[..., None]; L = np.concatenate([np.clip(C, 0, 1) * M[..., None], M[..., None]], 2).astype(np.float32)
        else: L = layer_of(M, tuple(rgb(P.get('key', '#e01414')) * .45))
        put(im, L, cx - o * (1 if c > 0 else -1), cy, k * beat, 0, 1, sx=max(.05, abs(c)))
    words(True); return im


def k_relief(im, s, t, W, H, P):
    ws = s['words']; B = s.get('big', ''); d = s['end'] - s['start']; n = len(ws); te = d - (1.1 if B else 0); st = te / n; g = [(W * (.32 + .36 * (i % 2)), H * (.30 + .24 * i / max(1, n - 1))) for i in range(n)]; i = min(n - 1, int(t / st)); u = io3(clamp((t - i * st) / st * 2.8)); p = np.array(g[i]) if i == 0 else np.array(g[i - 1]) * (1 - u) + np.array(g[i]) * u; o = io3(seg(t, te - .1, .65)); z = lerp(2.1, 1., o); C = np.array([W / 2, H * .42]); p = p * (1 - o) + C * o; lay = wall(W, H, t); F = ['serif', 'serifi']
    if B and o > 0:
        sz = min(int(W * .52), fit(B, 'serif', 700, W * .92)); put(lay, _press(B, 'fat', fit(B, 'fat', 700, W * .92), '#e2322f'), W / 2, H * .42, 1.25 - .25 * o, 0, clamp(o * 1.6), blur=(1 - o) * 14)
    for q, w in enumerate(ws):
        if t > q * st - .25: k = out3(seg(t, q * st - .2, .4)); sz = min(int(W * .115), fit(w, 'serif', 300, W * .36)); gx, gy = g[q]; gy = lerp(gy, H * .42 + (q - (n - 1) / 2) * W * .115, o); put(lay, _press(w, F[q % 2], sz, '#ffd9d6' if o > .5 else None), gx, gy, 1, 0, k)
    a = 6 * math.sin(t * 1.3) * (1 - o); M = np.array([[z, 0, W / 2 - z * p[0]], [0, z, H * .42 - z * p[1]]]); r = cv2.getRotationMatrix2D((W / 2, H * .42), a, 1.0); M = r[:, :2] @ M + np.array([[0, 0, r[0, 2]], [0, 0, r[1, 2]]]); im[:] = cv2.warpAffine(lay, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT); v = abs(math.sin(math.pi * clamp((t - i * st) / st * 2.8))) if 0 < i and o == 0 else 0; return im if v < .1 else smear_to(im, v * 16)


def smear_to(im, d): im[:] = smear(im, d, d * .7); return im


@functools.lru_cache(64)
def _press(w, name, sz, c):
    """Word that looks raised out of the wall: light edge up left, soft shadow down right."""
    T = text(w, name, sz, '#ffffff', pad=.5); a = T[..., 3]; f = max(2, sz * .02); s = cv2.GaussianBlur(np.roll(a, (int(f * 3), int(f * 3)), (0, 1)), (0, 0), f * 2.2); hi = np.clip(a - np.roll(a, (int(f), int(f)), (0, 1)), 0, 1); lo = np.clip(a - np.roll(a, (-int(f), -int(f)), (0, 1)), 0, 1); b = rgb(c) if c else rgb('#e6a6aa'); A = np.clip(a * (.96 if c else .86) + s * .8 * (1 - a), 0, 1); C = b * a[..., None] * (.96 if c else .86) + hi[..., None] * .55 - lo[..., None] * .40; return np.concatenate([np.clip(C, 0, A[..., None]), A[..., None]], 2).astype(np.float32)


def k_trail(im, s, t, W, H, P):
    im[:] = ground(W, H, '#fdfcfa', '#ddd8d4'); q = s['text']; d = s['end'] - s['start']; sz = int(W * .082); p = curve([(W * .20, H * .43), (W * .52, H * .43), (W * .84, H * .37), (W * .80, H * .25), (W * .50, H * .20), (W * .18, H * .26), (W * .14, H * .42), (W * .34, H * .52), (W * .66, H * .50), (W * .90, H * .56), (W * .74, H * .66), (W * .3, H * .64), (W * -.1, H * .70)], 1600); D = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]; run = q + q.rstrip('.!?')[-1] * 200; u = 0; hd = lerp(text_w(q, 'serifi', sz) * .6, D[-1], io3(clamp(t / (d - .4)))) ; z = 1.3 - .3 * io3(clamp(t / d * 1.2)); lay = im.copy(); j = 0
    for i, c in enumerate(run):
        w = font('serifi', sz).getlength(c)
        if u + w > hd or u + w > D[-1] - 2: break
        j = min(1598, int(np.searchsorted(D, u + w / 2))); g = p[j + 1] - p[j]; put(lay, _ink(c, sz), p[j][0], p[j][1], 1, math.degrees(math.atan2(g[1], g[0]))); u += w * .96
    im[:] = zoom(lay, z, .5, .42); return im


@functools.lru_cache(64)
def _ink(c, sz):
    T = text(c, 'serifi', sz, '#14100f', stroke=1, stroke_color='#14100f'); a = T[..., 3:]; s = cv2.GaussianBlur(np.roll(a[..., 0], (10, 8), (0, 1)), (0, 0), 6)[..., None] * .34; return np.concatenate([T[..., :3], np.clip(a + s * (1 - a), 0, 1)], 2)


def k_sign(im, s, t, W, H, P):
    im[:] = ground(W, H, '#12060f', '#030103'); c = rgb(s.get('color', '#ff2fa8')); g = np.zeros((H, W, 3), np.float32); cx, cy, r = W / 2, H * .37, W * .15; k = out3(seg(t, .05, .6)); a = np.linspace(-4.0, -4.0 + 6.283 * k * .86, 90); q = strokes(W, H, [np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], 1)], c, W * .016); over(g, q); fl = 1 if t > 1.15 else (int(t * 22) % 3 > 0) * .8 * (t > .6); T = s['text']
    sz = min(int(W * .16), fit(T, 'script', 400, W * .8)); put(g, text(T, 'script', sz, c), cx, H * .53, 1, 0, fl); put(g, text(T[0], 'script', int(r * 1.5), c), cx, cy, 1, 0, fl); im += cv2.GaussianBlur(g, (0, 0), 44) * 1.6 + cv2.GaussianBlur(g, (0, 0), 12) * .9 + g; w = cv2.erode(g.max(2), np.ones((5, 5))); im += w[..., None] * .55; return im


KINDS = {k[2:]: v for k, v in list(globals().items()) if k.startswith('k_')}
NEED = {'eye': ['text'], 'torn': ['words'], 'stamps': ['text'], 'blocks': ['words'], 'chat': ['text'], 'lamp': ['text'], 'shout': ['words'], 'dust': ['words'], 'page': ['text'], 'heart': ['words'], 'relief': ['words'], 'trail': ['text'], 'sign': ['text']}


def shot(P, i, t, W, H): s = P['shots'][i]; return drift(KINDS[s['kind']](np.zeros((H, W, 3), np.float32), s, t - s['start'], W, H, P), t - s['start'], s['end'] - s['start'], i, P.get('drift', .055), .14, 4.)


def draw(P, t, W, H):
    S = P['shots']; i = max([j for j, s in enumerate(S) if t >= s['start'] - 1e-6] or [0]); s = S[i]; u = t - s['start']; im = shot(P, i, t, W, H); e = s.get('enter', 'cut')
    if i and u < .5 and e in ('shrink', 'fade'):
        o = shot(P, i - 1, s['start'] - .01, W, H); k = io3(u / .5)
        if e == 'fade': k = clamp(u / .3); im = im * k + o * (1 - k)
        else: L = np.dstack([o, np.ones((H, W, 1), np.float32)]) * round_rect(W, H, int(W * .12 * k) + 1)[..., 3:]; put(im, L, W * (.5 + .02 * k), H * (.5 - .62 * k * k), 1 - .72 * k, -14 * k, 1, (0, 22 * k), shadow=(20, 40, 40, .5))
    if e == 'flash' and u < .12: k = 1 - u / .12; im = im * (1 - .7 * k) + rgb(P.get('key', KEY)) * .7 * k
    if P.get('bpm'): im = zoom(im, 1.002 + P.get('pulse', .035) * math.exp(-5.5 * ((t - P.get('beat0', 0)) * P['bpm'] / 60 % 1)), .5, .42)
    return grain(np.clip(im, 0, 1.3), .022, int(t * 12))


def words_of(s): return len(str(s.get('text', '')).split()) + len(s.get('words', []))


def check(P):
    F = base_check(P, list(KINDS), words_of); S = P.get('shots') or []; k = [s.get('kind') for s in S]
    for i, s in enumerate(S):
        n = f"shot {i + 1} ({s.get('kind')})"; F += [('FAIL', n, f'needs {q}') for q in NEED.get(s.get('kind'), []) if not s.get(q)]
        if s.get('image') and not os.path.exists(os.path.join(P.get('_dir', '.'), s['image'])): F.append(('FAIL', n, f"no file {s['image']}"))
        if s.get('kind') in ('torn', 'blocks') and len(s.get('words', [])) > 4: F.append(('FAIL', n, 'at most 4 words, or they get too small'))
        if s.get('kind') == 'stamps' and len(s.get('text', '').replace(' ', '')) > 14: F.append(('FAIL', n, 'at most 14 letters'))
        if i and s.get('kind') == S[i - 1].get('kind'): F.append(('WARN', n, 'same material twice in a row. A new line gets a new material'))
    if len(set(k)) < min(4, len(k)): F.append(('WARN', 'materials', 'use at least 4 different materials (the measured reel uses 11)'))
    return F


if __name__ == '__main__':
    sys.exit(run_cli(__doc__, draw, check))
