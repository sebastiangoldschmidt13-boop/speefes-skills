"""Pixel-reveal promo from a JSON plan: square blocks build every picture, then everything snaps and holds still.

Commands: check plan.json | sheet plan.json out.png [--at 0,1,2 | --n 16] | render plan.json out.mp4 --ffmpeg PATH [--jobs 8]
Shot kinds: dots    picture as a fine dot grid that builds in blocks, text typed, text2 inside a selection box
            band    text on a colour band with block edges, apps[] as 3D cubes
            flow    labels[] on a dark card, lines meet in a light, text
            logo    brand on the marker colour, blocks eat the old page
            mark    brand inside a marker box, then text out of a blur
            panels  picture as five dot-grid panels that spread, text over them
            count   number (e.g. +2) and text, rolling, with a split screen
            globe   dotted globe with arcs, text and key in a marker box
            cards   cards[] (name | value) pile up inside corner handles, text and key
            hold    warm picture with light beams, left and right words, long hold
Plan: size, fps, bpm, colors {ink, marker, band, page}. picture = peak, tower, wave, or an image file beside the plan.
Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, sys
import cv2
import numpy as np
from motionkit import *
import motionkit as mk

COL = {'ink': '#23434b', 'marker': '#d4ff70', 'band': '#f7a008', 'page': '#fdfdfb'}
PICS = ('peak', 'tower', 'wave')


def col(P, k): return P.get('colors', {}).get(k, COL[k])
def U(W, H): return min(W, H) / 1080


@functools.lru_cache(12)
def pic(name, w, h):
    """Grey picture 0 to 1, drawn, or loaded from a file."""
    if name not in PICS:
        a = mk.picture(name, w); g = a[..., :3].mean(2); k = max(w / g.shape[1], h / g.shape[0]); g = cv2.resize(g, (int(g.shape[1] * k) + 1, int(g.shape[0] * k) + 1)); y, x = (g.shape[0] - h) // 2, (g.shape[1] - w) // 2; return g[y:y + h, x:x + w]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32); a = h / w; u = x / w - .5; v = (y / h - .5) * a; g = .10 + .25 * np.clip(.5 - v, 0, 1) + .10 * clouds(w, h, 5, 4)
    if name == 'peak':
        g += .75 * (np.hypot(u - .16, v + .22) < .10)
        for i, (b, k, f) in enumerate(((.02, .20, 2.1), (.14, .13, 3.4), (.24, .10, 5.2))): r = b - k * np.abs(np.sin(u * f * 3.1 + i * 1.7)) - .02 * np.sin(u * 40 + i); s = v > r; g[s] = (.95 - .20 * i - 1.0 * np.clip(v - r, 0, .55))[s] + .10 * (np.sin((u + v) * 60 + i) > 0)[s]
    if name == 'tower':
        b = np.abs(np.arctan2(v + .20, u) + .28); g += .5 * np.exp(-(b / .10) ** 2) * (u > 0) + .4 * np.exp(-((np.abs(np.arctan2(v + .20, -u) - .22)) / .08) ** 2) * (u < 0); t = np.abs(u) < .045 + .05 * np.clip(v + .2, 0, 1); g[t & (v > -.17)] = .85; g[t & (v > -.17) & (np.floor((v + .17) * 9) % 2 == 1)] = .30; g[(np.abs(u) < .065) & (v > -.24) & (v < -.17)] = 1; s = v > .28 + .03 * np.sin(u * 9); g[s] = .18 + .3 * (np.sin(v[s] * 90 + 3 * np.sin(u[s] * 14)) > .4)
    if name == 'wave':
        for i in range(7): r = -.12 + i * .085 - .07 * np.sin(u * (5 + i) + i * 1.3); s = v > r; g[s] = (.85 - .09 * i - 3.2 * np.clip(v - r, 0, .2))[s]
    return np.clip(g, 0, 1).astype(np.float32)


@functools.lru_cache(12)
def _cells(cw, ch, seed): return np.random.default_rng(seed).random((ch, cw)).astype(np.float32)


def dotgrid(name, w, h, k, c, seed=3, step=6, t=0.):
    """Dot-grid picture; k 0 to 1 builds it from scattered blocks."""
    cw, ch = w // step + 1, h // step + 1; g = cv2.resize(pic(name, w, h), (cw, ch), interpolation=cv2.INTER_AREA); n = _cells(cw, ch, seed); q = np.clip((g - .22) * 1.55, 0, 1); on = (q > n * .82 + .03).astype(np.float32) * (.55 + .75 * q); b = 9; bw, bh = cw // b + 1, ch // b + 1; r = _cells(bw, bh, seed + 1) * .8 + .2 * _cells(bw, bh, seed + 2); on *= cv2.resize((r < k * 1.02).astype(np.float32), (bw * b, bh * b), interpolation=cv2.INTER_NEAREST)[:ch, :cw]
    if 0 < k < 1: on = np.maximum(on, .8 * cv2.resize(((r >= k) & (r < k + .05)).astype(np.float32), (bw * b, bh * b), interpolation=cv2.INTER_NEAREST)[:ch, :cw] * (n > .5))
    m = np.zeros((step, step), np.float32); m[:max(1, step - 2), :max(1, step - 2)] = 1; return (np.kron(on, m)[:h, :w, None] * rgb(c)).astype(np.float32)


def blocks(W, H, k, ang=0., cell=72, seed=5):
    """0/1 mask whose edge is made of squares; k 0 to 1 fills the picture along the angle."""
    cw, ch = W // cell + 1, H // cell + 1; y, x = np.mgrid[0:ch, 0:cw].astype(np.float32); d = math.cos(ang) * (x / cw - .5) + math.sin(ang) * (y / ch - .5); L = abs(math.cos(ang)) + abs(math.sin(ang)); d = d / L + .5; m = (k * 1.36 - d - .33 * _cells(cw, ch, seed) > 0).astype(np.float32); return cv2.resize(m, (cw * cell, ch * cell), interpolation=cv2.INTER_NEAREST)[:H, :W, None]


def words(im, s, x, y, name, size, c, t, st=.07, d=.22, anchor=.5, blur=14, rise=.35):
    """Line of words that come out of a blur one after another. Returns the width."""
    w = text_w(s, name, size); q = x - w * anchor; sp = text_w(' ', name, size)
    for i, a in enumerate(s.split()): ww = text_w(a, name, size); k = out3(seg(t, i * st, d)); put(im, text(a, name, size, c), q + ww / 2, y + (1 - k) * size * rise, 1, 0, k, blur=(1 - k) * blur) if k > 0 else None; q += ww + sp
    return w


def handles(im, x, y, w, h, c, k=1., s=12, seed=0, W=1080, H=1920):
    for i, (a, b) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))): px, py = W * (.1 + .8 * rnd(i, seed + 2)), y + (rnd(i, seed + 5) - .5) * H * .5; put(im, round_rect(s, s, 1, c), lerp(px, x + a * w / 2, k), lerp(py, y + b * h / 2, k))
    return im


@functools.lru_cache(32)
def _rough(w, h, c, seed):
    m = np.zeros((h + 16, w + 24, 4), np.float32); r = np.random.default_rng(seed); n = 5
    for i in range(n): a, b = int(8 + r.integers(-7, 5)), int(w + 16 + r.integers(-6, 8)); y0 = 8 + h * i // n; m[y0:8 + h * (i + 1) // n, max(0, a):b] = [*rgb(c), 1]
    return m


def marked(im, s, x, y, name, size, c, bg, k=1., anchor=.5):
    """Word in a rough marker box that wipes open."""
    w = text_w(s, name, size); cx = x + w * (.5 - anchor); L = _rough(int(w + size * .30), int(size * 1.22), bg, len(s)).copy(); L[:, int(L.shape[1] * clamp(k)):] = 0; put(im, L, cx, y); put(im, text(s, name, size, c), cx, y, 1, 0, seg(k, .3, .4)); return w


def mark_icon(s, c):
    """Placeholder brand mark: two linked corner shapes."""
    L = np.zeros((s, s, 4), np.float32); m = np.zeros((s, s), np.uint8); p = lambda q: np.int32(np.array(q) * s); cv2.fillPoly(m, [p([(.12, .12), (.72, .12), (.88, .30), (.88, .50), (.66, .50), (.66, .34), (.34, .34), (.34, .62), (.12, .40)])], 255, cv2.LINE_AA); cv2.fillPoly(m, [p([(.88, .88), (.28, .88), (.12, .70), (.12, .52), (.34, .52), (.34, .66), (.66, .66), (.66, .58), (.88, .62)])], 255, cv2.LINE_AA); a = m[..., None] / 255.; L[..., :3] = rgb(c) * a; L[..., 3:] = a; return L.astype(np.float32)


def k_dots(im, s, t, W, H, P):
    u = U(W, H); d = s['end'] - s['start']; c = s.get('color', col(P, 'band')); im[:] = dotgrid(_file(P, s), W, H, out3(seg(t, 0, d * .42)), c, step=max(4, int(6 * u))) * .95; q = s['text']; a = d * .52; z = int(74 * u); y = H * .42; g = np.exp(-((np.mgrid[0:H, 0:W][0] - y) / (H * .06)) ** 2)[..., None].astype(np.float32); im *= 1 - .75 * g
    if t < a or not s.get('text2'):
        z = min(z, fit(q, 'sans', 200, W * .86)); n = int(clamp(t / min(.7, a * .7)) * len(q)); w = text_w(q, 'sans', z); f = q[:n]; put(im, text(f, 'sans', z, '#ffffff'), W / 2 - w / 2 + text_w(f, 'sans', z) / 2, y) if f.strip() else None; handles(im, W / 2, y, w + 90 * u, z * 2.4, c, .55 * seg(t, .15, .5), int(13 * u), 1, W, H)
    else:
        k = out5((t - a) / .28); q = s['text2']; w = text_w(q, 'sans', z) + 110 * u; h = z * 2.7; put(im, round_rect(w, h, 2, c, .30), W / 2, y, 1, 0, 1, sx=max(.02, k)); handles(im, W / 2, y, w, h, c, .55 + .45 * k, int(16 * u), 1, W, H); words(im, q, W / 2, y, 'sans', z, '#ffffff', t - a, .04, .15)
    return im


def _file(P, s): q = s.get('picture', 'peak'); return q if q in PICS else os.path.join(P.get('_dir', '.'), q)


def cube(im, ch, x, y, s, yaw, pitch, c, shade):
    """App tile with real thickness: slices from back to front."""
    for i in range(9, -1, -1): o = i * s * .022; put(im, round_rect(s, s, s * .22, mix(c, '#000000', .45 if i else 0)), x + o * math.sin(math.radians(yaw)) * 1.2, y - o * math.sin(math.radians(pitch)) + o * .2, 1, 0, 1, (pitch, yaw), shadow=(0, 26, 26, shade) if i == 9 else None)
    return put(im, text(ch, 'sans', int(s * .5), '#ffffff'), x, y, 1, 0, 1, (pitch, yaw))


def k_band(im, s, t, W, H, P):
    u = U(W, H); d = s['end'] - s['start']; im[:] = rgb('#050403'); c = col(P, 'band'); h = H * (.30 if H > W else .52); y0 = int(H * .42 - h / 2); k = out3(seg(t, 0, .3)); m = blocks(W, int(h), k, 0 if s.get('from', 'left') == 'left' else math.pi, int(48 * u)); im[y0:y0 + int(h)] = im[y0:y0 + int(h)] * (1 - m) + rgb(c) * m; q = s['text']; z = min(int(84 * u), fit(q, 'sans', 200, W * (.66 if len(s.get('apps', [])) else .84))); A = s.get('apps', [])
    for i, a in enumerate(A): side = -1 if i % 2 == 0 else 1; e = out3(seg(t, .12 + i * .06, .5)); cube(im, a, W / 2 + side * (W * (.70 if i < 2 else .9) - e * W * (.31 if i < 2 else .3)), H * .42 + (h * .27 * (-1 if i % 4 < 2 else 1) if H > W else 0), 150 * u, side * (28 - 26 * t / d), -12 + 14 * math.sin(t * 2 + i), mix(c, '#7a3c00', .55), .4)
    words(im, q, W / 2, H * .42, 'sans', z, '#140b02', t - .15, .05); e = seg(t, d - .2, .2)
    if e: m = blocks(W, H, e, math.pi / 2, int(72 * u), 9); im[:] = im * (1 - m) + rgb(col(P, 'page')) * m
    return im


def k_flow(im, s, t, W, H, P):
    u = U(W, H); im[:] = rgb(col(P, 'page')); L = s['labels']; n = len(L); w, h = (W * .90, W * 1.0) if H > W else (W * .66, H * .72); cx, cy = W / 2, H * .42; k = back(seg(t, 0, .35), 1); put(im, round_rect(w, h, 34 * u, col(P, 'ink')), cx, cy, .9 + .1 * k, 0, clamp(k), shadow=(0, 26 * u, 40, .25)); tall = H > W; hub = (cx + w * .02, cy + (h * .18 if tall else 0)); q = []
    for i, l in enumerate(L):
        e = out3(seg(t, .12 + i * .05, .3)); x, y = (cx - w * .30 + (i % 2) * w * .42 if tall else cx - w * .34, cy - h * .36 + (i // 2 if tall else i) * h * (.15 if tall else .72 / max(1, n - 1)) + (h * .06 * (i % 2) if tall else 0)); z = int(30 * u); bw = 210 * u; put(im, round_rect(bw, 58 * u, 9 * u, '#f6faf7'), x - (1 - e) * 60 * u, y, 1, 0, e); put(im, text(l, 'light', z, '#1c3238'), x - (1 - e) * 60 * u, y, 1, 0, e); a = (x, y + 29 * u) if tall else (x + bw / 2, y); p = curve([a, ((a[0] + hub[0]) / 2, (a[1] * .7 + hub[1] * .3)) if tall else ((a[0] * .5 + hub[0] * .5), a[1]), hub] if tall else [a, (lerp(a[0], hub[0], .45), a[1]), (lerp(a[0], hub[0], .75), lerp(a[1], hub[1], .75)), hub], 60); g = int(60 * out3(seg(t, .4 + i * .04, .4))); q += [p[:g]] if g > 1 else []
    if q: G = strokes(W, H, q, col(P, 'marker'), max(2, 3 * u)); over(im, G, .75); r = seg(t, .7, .3); g = np.exp(-(np.hypot(*np.meshgrid(np.arange(W) - hub[0], np.arange(H) - hub[1])) / (70 * u)) ** 2)[..., None].astype(np.float32); im += g * rgb(col(P, 'marker')) * .7 * r
    z = min(int(54 * u), fit(s['text'], 'light', 200, w * (.84 if tall else .36))); words(im, s['text'], cx if tall else hub[0] + w * .24, hub[1] + (h * .17 if tall else 0), 'light', z, '#e6f3ea', t - .7, .06); return im


def brand(im, P, s, x, y, z, c, t=9., gap=.28):
    b = s.get('brand', P.get('brand', 'Brand')); w = text_w(b, 'sans', z); I = int(z * 1.05); tot = w + I + z * gap; k = out5(seg(t, .18, .3)); ix = lerp(x, x - tot / 2 + I / 2, k); put(im, mark_icon(I, c), ix, y, back(seg(t, 0, .22), 1.4)); L = text(b, 'sans', z, c); put(im, L, x + tot / 2 - w / 2 - (1 - k) * z * .6, y, 1, 0, k, blur=(1 - k) * 12); return tot


def k_logo(im, s, t, W, H, P): u = U(W, H); im[:] = rgb(s.get('from_color', col(P, 'page'))); m = blocks(W, H, out3(seg(t, 0, .4)), -.7, int(90 * u)); im[:] = im * (1 - m) + rgb(col(P, 'marker')) * m; brand(im, P, s, W / 2, H * .42, int(118 * u), '#0a0f08', t - .3); return im


def k_mark(im, s, t, W, H, P):
    u = U(W, H); im[:] = rgb(col(P, 'page')); b = s.get('brand', P.get('brand', 'Brand')); q = s['text']; z = int(88 * u); tall = H > W; f = text_w(b, 'sans', z) + z * 1.33; w2 = text_w(q, 'light', z); y = H * .42; k = io3(seg(t, .30, .35)); x = W / 2 if tall else lerp(W / 2, W / 2 - (w2 + z * .5) / 2, k); yy = y - (z * .85 * k if tall else 0); e = out3(seg(t, .04, .25)); L = _rough(int(f + z * .5), int(z * 1.5), col(P, 'marker'), 4).copy(); L[:, int(L.shape[1] * e):] = 0; put(im, L, x, yy); brand(im, P, s, x, yy, z, '#0a0f08'); z2 = min(z, fit(q, 'light', 200, W * .86)); words(im, q, W / 2 if tall else x + f / 2 + z * .55, y + z * .95 if tall else y, 'light', z2, '#23282a', t - .5, .08, anchor=.5 if tall else 0); return im


def k_panels(im, s, t, W, H, P):
    u = U(W, H); d = s['end'] - s['start']; im[:] = 0; c = s.get('color', col(P, 'band')); N = 5; tall = H > W; w = int(W * (.36 if tall else .245)); h = int(H * (.34 if tall else .62)); k = io3(seg(t, .45, .5)); out = io3(seg(t, d - .35, .35)); D = dotgrid(_file(P, s), w, h, out3(t / .4), c, step=max(4, int(6 * u))); L = np.dstack([D, np.ones((h, w), np.float32)]); y = H * .42
    for i in (0, 4, 1, 3, 2): o = i - 2; q = 1 - .13 * abs(o); put(im, L, W / 2 + o * w * (1.02 + .5 * out) * k * (.93 if abs(o) == 2 else 1), y, (1.5 - .5 * k) * q, 0, 1 if o == 0 else k, (0, -o * 9 * k))
    q = s['text']; z = min(int(80 * u), fit(q, 'sans', 200, W * .84)); b = q.split(); g = np.exp(-((np.mgrid[0:H, 0:W][0] - y) / (z * 1.6)) ** 2)[..., None].astype(np.float32); im *= 1 - .6 * g
    if out == 0: words(im, q, W / 2, y, 'sans', z, '#ffffff', t - .5, .05)
    else: h1 = ' '.join(b[:len(b) // 2 or 1]); h2 = ' '.join(b[len(b) // 2 or 1:]); w1, w2, tw = text_w(h1, 'sans', z), text_w(h2, 'sans', z), text_w(q, 'sans', z); put(im, text(h1, 'sans', z, '#ffffff'), W / 2 - tw / 2 + w1 / 2 - out * W * .5, y); put(im, text(h2, 'sans', z, '#ffffff'), W / 2 + tw / 2 - w2 / 2 + out * W * .5, y) if h2 else None
    return im


def k_count(im, s, t, W, H, P):
    u = U(W, H); d = s['end'] - s['start']; im[:] = dotgrid('wave', W, H, .6, col(P, 'band'), 8, max(4, int(6 * u))) * .10; b = s['text'].split(); num = s.get('number', '+2'); z = int(100 * u); k = io3(seg(t, d * .45, .35)); tall = H > W
    if k > 0:
        if tall: h0 = int(H * (1 - .5 * k)); im[h0:] = rgb(col(P, 'band')); ins = (W * .5, h0 + H * .22, W * .8, H * .30)
        else: x0 = int(W * (1 - .5 * k)); im[:, x0:] = rgb(col(P, 'band')); ins = (x0 + W * .25, H * .5, W * .5, H * .62)
        put(im, round_rect(ins[2], ins[3], 3, col(P, 'ink')), ins[0], ins[1]); q = seg(t, d * .45 + .25, .5); [put(im, round_rect(ins[2] * .42, ins[3] * .20, 12 * u, mix(col(P, 'ink'), '#04100f', .55), 1, '#6fa79a', 2), ins[0], ins[1] - ins[3] * .17 + i * ins[3] * .15, .86 + .07 * i, 0, back(clamp(q * 3 - i))) for i in range(3)]; handles(im, ins[0], ins[1], ins[2] * .52, ins[3] * .66, col(P, 'marker'), 1, int(12 * u))
    y = H * (.42 - (.14 * k if tall else 0)); x = W * (.5 - (0 if tall else .25 * k)); A = [num] + b; sp = z * .3; tot = sum(text_w(a, 'sans', z) for a in A) + sp * len(b); f = min(1, W * (.9 if tall else 1 - .55 * k) / tot); z = int(z * f); sp *= f; tot *= f; q = x - tot / 2
    for i, a in enumerate(A): w = text_w(a, 'sans', z); e = out5(seg(t, i * .09, .35)); put(im, text(a, 'sans', z, col(P, 'band') if i == 0 else '#ffffff'), q + w / 2, y + (1 - e) * H * .32 * (-1 if i % 2 else 1), 1, 0, 1, ghosts=(0, (1 - e) * 60 * (-1 if i % 2 else 1), 4) if .02 < e < .97 else None); q += w + sp
    return im


@functools.lru_cache(4)
def _land(n):
    r = np.random.default_rng(4); z = 1 - 2 * (np.arange(n) + .5) / n; a = np.arange(n) * 2.399963; q = np.sqrt(1 - z * z); p = np.stack([q * np.cos(a), z, q * np.sin(a)], 1).astype(np.float32); f = sum(np.sin(p @ v * k + b) / k ** .7 for v, k, b in [(r.normal(0, 1, 3), 1.6 * 1.5 ** i, r.random() * 6) for i in range(6)]); return p, f > .25


def k_globe(im, s, t, W, H, P):
    u = U(W, H); im[:] = ground(W, H, mix(col(P, 'ink'), '#000000', .55), '#010606', .5, .72, 1.0); R = min(W * .62, H * .62); cx, cy = W / 2, H * .5 + R * (.62 if H > W else .75) + (1 - out3(t / .6)) * H * .10; p, l = _land(26000); a = .35 * t + .6; c, n = math.cos(a), math.sin(a); X = p[:, 0] * c + p[:, 2] * n; Z = -p[:, 0] * n + p[:, 2] * c; Y = p[:, 1]; yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); r = np.hypot(xx - cx, yy - cy) / R; im[:] = im * (r > 1)[..., None] + (r <= 1)[..., None] * (rgb('#06191b') + (np.clip(r, 0, 1) ** 6)[..., None] * rgb(col(P, 'ink')) * .9); im += (np.exp(-np.clip(r - 1, 0, 1) * 16) * (r > 1))[..., None] * rgb('#3f8c86') * .35; f = Z > .02; g = np.zeros((H, W, 3), np.float32)
    for m, cc, w in ((f & ~l, '#1b4a4a', 1), (f & l, '#8fe07a', 2)):
        x, y = (cx + X[m] * R).astype(int), (cy - Y[m] * R).astype(int); o = (x > 1) & (x < W - 3) & (y > 1) & (y < H - 3); b = (.35 + .65 * Z[m][o])[:, None] * rgb(cc)
        for dx in range(w + 1):
            for dy in range(w + 1): g[y[o] + dy, x[o] + dx] = b
    im[:] = np.maximum(im, g); Q = []; pt = [(-.45, .62), (.10, .80), (.42, .55), (-.12, .45), (.62, .30), (-.62, .28)]
    for i in range(len(pt) - 1): A, B = np.array(pt[i]), np.array(pt[i + 1]); M = (A + B) / 2; M = M * (1.18 / max(.5, np.linalg.norm(M)) if np.linalg.norm(M) > .6 else 1.35); q = curve([A, M, B], 50); k = seg(t, .25 + i * .1, .5); Q += [np.stack([cx + q[:int(50 * k), 0] * R, cy - q[:int(50 * k), 1] * R], 1)] if k > .05 else []
    if Q: L = strokes(W, H, Q, col(P, 'marker'), 3 * u); im += cv2.GaussianBlur(L[..., :3], (0, 0), 8 * u) * .8; over(im, L)
    for x, y in pt: put(im, glow_dot(int(56 * u), col(P, 'marker')), cx + x * R, cy - y * R, 1, 0, seg(t, .2, .3), add=True)
    return lead(im, s, W / 2, H * .22, t, u, W, P)


@functools.lru_cache(8)
def glow_dot(s, c): y, x = np.mgrid[0:s, 0:s].astype(np.float32) / s * 2 - 1; g = np.clip(np.exp(-(x * x + y * y) * 9) * .7 + np.exp(-(x * x + y * y) * 90), 0, 1)[..., None]; return np.concatenate([rgb(c) * g, g], 2).astype(np.float32)


def lead(im, s, x, y, t, u, W, P, c='#e6f3ea'):
    """Light line, then the key word in a marker box."""
    z = int(66 * u); q, k = s['text'], s.get('key', ''); w1, w2 = text_w(q, 'light', z), text_w(k, 'sans', z) if k else 0; tot = w1 + (w2 + z * .5 if k else 0)
    if tot > W * .88: words(im, q, x, y - z * .72, 'light', z, c, t - .1); marked(im, k, x, y + z * .72, 'sans', z, '#0d1a10', col(P, 'marker'), out3(seg(t, .35, .3))) if k else None
    else: words(im, q, x - tot / 2, y, 'light', z, c, t - .1, anchor=0); marked(im, k, x - tot / 2 + w1 + z * .5, y, 'sans', z, '#0d1a10', col(P, 'marker'), out3(seg(t, .35, .3)), 0) if k else None
    return im


def k_cards(im, s, t, W, H, P):
    u = U(W, H); d = s['end'] - s['start']; ink = col(P, 'ink'); im[:] = ground(W, H, mix(ink, '#ffffff', .04), mix(ink, '#000000', .12)); C = s['cards']; n = len(C); tall = H > W; cx, cy = (W / 2, H * .47) if tall else (W * .56, H * .5); w = 660 * u; h = 150 * u; bw, bh = w * 1.16, h * (1.9 + .8 * n); put(im, round_rect(bw, bh, 4, '#ffffff', .05), cx, cy); handles(im, cx, cy, bw, bh, col(P, 'marker'), out5(t / .3), int(16 * u), 3, W, H); y0 = cy - bh / 2 + h * .75
    for i, q in enumerate(C):
        a = .2 + i * min(.45, (d - 1.2) / n); e = out5(seg(t, a, .32)); below = sum(out5(seg(t, .2 + j * min(.45, (d - 1.2) / n), .32)) for j in range(i + 1, n))
        if e <= 0: continue
        nm, _, v = q.partition('|'); hh = h * (1.75 if i == n - 1 else 1); y = y0 + i * h * .72 + (hh - h) / 2; k = 1 - .045 * below; L = _pay(int(w), int(hh), nm.strip(), v.strip(), i == n - 1, ink, col(P, 'marker')); put(im, L, cx, y + (1 - e) * H * .30, k, 0, clamp(e * 2), shadow=(0, 16 * u, 24, .35), ghosts=(0, (1 - e) * 40, 3) if e < .95 else None)
    for i in range(7): f = (t * (.55 + .4 * rnd(i)) + rnd(i, 2)) % 1; put(im, _leaf(int(90 * u), col(P, 'marker')), W * (1.15 - 1.3 * f), H * (.08 + .84 * rnd(i, 3)) + 60 * u * math.sin(f * 6 + i), .5 + .7 * rnd(i, 4), 200 * f + i * 50, .5, blur=3 + 7 * (rnd(i, 4) > .6))
    return lead(im, s, W / 2 if tall else W * .20, cy - bh / 2 - 120 * u if tall else H * .5, t, u, W * (1 if tall else .3), P)


@functools.lru_cache(8)
def _leaf(s, c): L = np.zeros((s, s, 4), np.float32); a = curve([(.1, .9), (.2, .4), (.9, .1)], 20); b = curve([(.9, .1), (.8, .65), (.1, .9)], 20); m = np.zeros((s, s), np.uint8); cv2.fillPoly(m, [np.int32(np.vstack([a, b]) * s)], 255, cv2.LINE_AA); m = m[..., None] / 255.; L[..., :3] = rgb(mix(c, '#2d6a4a', .45)) * m; L[..., 3:] = m; return L.astype(np.float32)


@functools.lru_cache(32)
def _pay(w, h, nm, v, top, ink, mk_):
    L = round_rect(w, h, 24, mix(ink, '#020b0b', .62), 1, mk_ if top else '#3d6a68', 3 if top else 2).copy(); B = L[..., :3].copy(); y = 75 * w / 660; z = int(w * .048); put(B, round_rect(z * 2.2, z * 1.7, 8, mix(ink, '#ffffff', .12)), w * .09, y); ini = ''.join(a[0] for a in nm.split()[:2]).upper(); put(B, text(ini, 'sans', int(z * .85), '#ffffff'), w * .09, y); put(B, text(nm, 'light', z, '#eaf4f0'), w * .17 + text_w(nm, 'light', z) / 2, y); put(B, text(v, 'light', z, '#eaf4f0'), w * .93 - text_w(v, 'light', z) / 2, y)
    if top: [put(B, round_rect(w * a, 9, 4, '#5f8a86'), w * .07 + w * a / 2, h - b * h) for a, b in ((.42, .34), (.26, .20))]
    L[..., :3] = B * (L[..., 3:] > .5) + L[..., :3] * (L[..., 3:] <= .5); return L


@functools.lru_cache(2)
def _beams(W, H, name):
    if name not in PICS and name != 'figure': g = mk.picture(name); k = max(W / g.shape[1], H / g.shape[0]); g = cv2.resize(g[..., :3], (int(g.shape[1] * k) + 1, int(g.shape[0] * k) + 1), interpolation=cv2.INTER_AREA); y, x = (g.shape[0] - H) // 2, (g.shape[1] - W) // 2; return g[y:y + H, x:x + W]
    y, x = np.mgrid[0:H, 0:W].astype(np.float32); u = min(W, H); a = np.arctan2(y + H * .12, x - W * .22); b = np.zeros_like(a)
    for c, w, k in ((1.02, .05, .9), (1.17, .03, .6), (.86, .06, .8), (1.32, .04, .5), (.70, .03, .5)): b += k * np.exp(-((a - c) / w) ** 2)
    f = np.exp(-np.hypot(x - W * .22, y + H * .12) / (H * .75)); im = (rgb('#1a0b05') + (b * f)[..., None] * rgb('#d9702c') * 1.35 + (f ** 2)[..., None] * rgb('#8a3c14') * .8 + (clouds(W, H, 3, 3)[..., None] - .4) * .06); m = np.zeros((H, W), np.uint8); q = lambda p: np.int32([(W * .5 + X * u, H * .42 + Y * u) for X, Y in p])
    cv2.fillPoly(m, [q(curve([(-.12, .10), (-.17, -.02), (-.15, -.16), (-.05, -.25), (.07, -.24), (.14, -.15), (.15, -.05), (.18, .02), (.15, .05), (.14, .11), (.06, .14), (.07, .24), (.20, .31), (.36, .40), (.44, .95), (-.48, .95), (-.40, .42), (-.22, .32), (-.10, .24), (-.12, .10)], 260))], 255, cv2.LINE_AA); M = cv2.GaussianBlur(m, (0, 0), 2).astype(np.float32) / 255; e = np.clip(M - np.roll(M, (int(u * .012), int(u * .016)), (0, 1)), 0, 1); e = cv2.GaussianBlur(e, (0, 0), 3); body = rgb('#120704') + (cv2.GaussianBlur(e, (0, 0), 24) * 1.6)[..., None] * rgb('#a04a1c'); im = im * (1 - M[..., None]) + body * M[..., None] + e[..., None] * rgb('#ffb066') * 1.2; return np.clip(im, 0, 1).astype(np.float32)


def k_hold(im, s, t, W, H, P):
    u = U(W, H); q = s.get('picture', 'figure'); B = _beams(W, H, q if q == 'figure' or q in PICS else os.path.join(P.get('_dir', '.'), q)); im[:] = zoom(B, 1.10 - .08 * out3(t / 1.2), .5, .42) * seg(t, 0, .25); z = int(66 * u); k = out5(seg(t, .5, .5)); a, b = s['left'], s['right']; o = W * .5 * (1 - k); y = H * (.40 if H <= W else .66)
    for q, x, d in ((a, W * .22, -1), (b, W * .78, 1)): put(im, text(q, 'sans', min(z, fit(q, 'sans', 200, W * .38)), '#ffffff'), x + d * o, y, 1, 0, 1)
    r = np.random.default_rng(1)
    for i in range(40): put(im, glow_dot(int(14 * u), '#ffc48a'), W * ((r.random() + t * .01 * (1 + i % 3)) % 1), H * ((r.random() - t * .012 * (1 + i % 4)) % 1), .4 + r.random(), 0, .5, add=True)
    return im


KINDS = {k[2:]: v for k, v in list(globals().items()) if k.startswith('k_')}
NEED = {'dots': ['text'], 'band': ['text'], 'flow': ['labels', 'text'], 'logo': [], 'mark': ['text'], 'panels': ['text'], 'count': ['text'], 'globe': ['text'], 'cards': ['cards', 'text'], 'hold': ['left', 'right']}


def draw(P, t, W, H): S = P['shots']; i = max([j for j, s in enumerate(S) if t >= s['start'] - 1e-6] or [0]); s = S[i]; return grain(np.clip(drift(KINDS[s['kind']](np.zeros((H, W, 3), np.float32), s, t - s['start'], W, H, P), t - s['start'], s['end'] - s['start'], i, P.get('drift', .02), .03, .25), 0, 1.2), .008, int(t * 24))
def words_of(s): return sum(len(str(s.get(k, '')).split()) for k in ('text', 'text2', 'key', 'left', 'right'))


def check(P):
    F = base_check(P, list(KINDS), words_of); S = P.get('shots') or []
    for i, s in enumerate(S):
        n = f"shot {i + 1} ({s.get('kind')})"; F += [('FAIL', n, f'needs {q}') for q in NEED.get(s.get('kind'), []) if not s.get(q)]; q = s.get('picture')
        if q and q not in PICS + ('figure',) and not os.path.exists(os.path.join(P.get('_dir', '.'), q)): F.append(('FAIL', n, f'no picture {q}: use {", ".join(PICS)} or a file beside the plan'))
        if s.get('kind') == 'cards' and len(s.get('cards', [])) > 4: F.append(('FAIL', n, 'at most 4 cards'))
        if s.get('kind') == 'flow' and not 2 <= len(s.get('labels', [])) <= 6: F.append(('FAIL', n, '2 to 6 labels'))
    if S and S[-1].get('kind') == 'hold' and S[-1]['end'] - S[-1]['start'] < 2: F.append(('WARN', 'end', 'the last hold should be 2 s or longer (the measured reel holds 8 s)'))
    return F


if __name__ == '__main__':
    sys.exit(run_cli(__doc__, draw, check))
