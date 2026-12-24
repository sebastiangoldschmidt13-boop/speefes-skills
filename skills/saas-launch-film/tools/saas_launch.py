"""Software launch film from a JSON plan: noise on black, signals join, a prompt bar works, results fan out, promise, logo.

Commands: check plan.json | sheet plan.json out.png [--at 0,1,2 | --n 16] | render plan.json out.mp4 --ffmpeg PATH [--jobs 8]
Shot kinds: noise   lead (blue), words[] that swap, scraps[] of code flying apart
            branch  items[[icon, label, small]] : a light draws a line that splits to each item
            ring    text; dots become arcs, arcs a ring, the ring opens to a light page
            brand   text (product name) with construction lines
            prompt  title, text typed into a glass bar over a drawn landscape, chip
            fan     cards[[title, ground, ink]] thrown out of the send button, word
            code    lines[], bad (index of the wrong line), fix (its new text)
            grow    labels[]; a branch grows and joins them, blossoms
            promise lead, words[] that swap in the action colour, over sky and flowers
            logo    text, sub, image (optional PNG)
Every shot: start end, enter(cut|dots|whip|open). Plan: size, fps, bpm, action (colour), dark, light.
Icons: mail globe image code calendar chat file lock chart user bolt. Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, sys
import cv2
import numpy as np
from PIL import Image, ImageDraw
from motionkit import *
import motionkit as mk

ACT, CY = '#1038ff', '#6fe3ff'


def act(P): return P.get('action', ACT)


@functools.lru_cache(64)
def line_icon(name, s, c):
    k = 4; im = Image.new('RGBA', (s * k, s * k), tuple(int(v * 255) for v in rgb(c)) + (0,)); d = ImageDraw.Draw(im); u = s * k / 24; w = int(1.5 * u)
    L = lambda *p: d.line([(x * u, y * u) for x, y in p], fill=c, width=w, joint='curve'); B = lambda a, b, e, f, r=2: d.rounded_rectangle([a * u, b * u, e * u, f * u], r * u, outline=c, width=w); C = lambda x, y, r: d.ellipse([(x - r) * u, (y - r) * u, (x + r) * u, (y + r) * u], outline=c, width=w)
    if name == 'mail': B(2, 5, 22, 19); L((2, 6), (12, 13), (22, 6))
    elif name == 'globe': C(12, 12, 10); d.ellipse([7.5 * u, 2 * u, 16.5 * u, 22 * u], outline=c, width=w); L((2, 12), (22, 12)); L((3.5, 7), (20.5, 7)); L((3.5, 17), (20.5, 17))
    elif name == 'image': B(2, 4, 22, 20); C(8, 9, 1.8); L((3, 18), (9, 13), (13, 16), (17, 11), (21, 15))
    elif name == 'code': B(2, 4, 22, 20); L((2, 8), (22, 8)); L((9, 11), (6.5, 14), (9, 17)); L((15, 11), (17.5, 14), (15, 17))
    elif name == 'calendar': B(3, 5, 21, 21); L((3, 10), (21, 10)); L((8, 3), (8, 7)); L((16, 3), (16, 7))
    elif name == 'chat': B(2, 4, 22, 17, 4); L((8, 17), (8, 21), (12, 17))
    elif name == 'file': L((6, 2), (14, 2), (19, 7), (19, 22), (6, 22), (6, 2)); L((14, 2), (14, 7), (19, 7)); L((9, 13), (16, 13)); L((9, 17), (16, 17))
    elif name == 'lock': B(5, 11, 19, 21); d.arc([8 * u, 3 * u, 16 * u, 18 * u], 180, 360, fill=c, width=w)
    elif name == 'chart': L((3, 21), (21, 21)); L((6, 18), (6, 12)); L((12, 18), (12, 6)); L((18, 18), (18, 9))
    elif name == 'user': C(12, 8, 4.5); d.arc([3 * u, 14 * u, 21 * u, 30 * u], 180, 360, fill=c, width=w)
    elif name == 'mic': d.rounded_rectangle([9 * u, 3 * u, 15 * u, 14 * u], 3 * u, outline=c, width=w); d.arc([6 * u, 6 * u, 18 * u, 18 * u], 0, 180, fill=c, width=w); L((12, 18), (12, 21))
    elif name == 'plus': L((12, 5), (12, 19)); L((5, 12), (19, 12))
    elif name == 'up': w = int(2.4 * u); L((12, 20), (12, 5)); L((5.5, 11.5), (12, 4.6), (18.5, 11.5))
    elif name == 'tick': w = int(2.8 * u); L((4, 13), (10, 19), (21, 6))
    elif name == 'no': w = int(2.8 * u); L((5, 5), (19, 19)); L((19, 5), (5, 19))
    else: L((13, 2), (5, 14), (11, 14), (10, 22), (19, 9), (13, 9), (13, 2))
    return layer(im.resize((s, s), Image.LANCZOS))


@functools.lru_cache(8)
def disc(s, a, b):
    y, x = np.mgrid[0:s, 0:s].astype(np.float32) / s * 2 - 1; r = np.hypot(x, y); m = np.clip((1 - r) * s / 2.5, 0, 1)[..., None]; k = np.clip((y + 1) / 2, 0, 1)[..., None]
    return np.concatenate([(rgb(a) * (1 - k) + rgb(b) * k) * m, m], 2)


def dot_glow(im, x, y, r, c, a=1.):
    s = int(r * 2); q = np.linspace(-1, 1, 64); d = np.hypot(*np.meshgrid(q, q)); g = (np.clip(1 - d, 0, 1) ** 2.4).astype(np.float32)[..., None]
    return put(im, np.concatenate([rgb(c) * g, g], 2).astype(np.float32), x, y, s / 64, 0, a, add=True)


def words_in(im, s, x, y, size, color, t, step=.09, name='sans', drop=.35, align='center', hot=None, hotc=None):
    """Letters-by-word entrance: rises a little, from blur and half tone."""
    W = im.shape[1]; w = text_w(s, name, size); cx = x - w / 2 if align == 'center' else x; sp = text_w(' ', name, size)
    for i, q in enumerate(s.split()):
        k = out3(seg(t, i * step, .26)); ww = text_w(q, name, size); put(im, text(q, name, size, hotc if hot and q.strip('.,?!') == hot else color), cx + ww / 2, y + (1 - k) * size * drop, 1, 0, k, blur=(1 - k) * size * .12); cx += ww + sp
    return im


def letters_in(im, s, x, y, size, color, t, step=.035, name='sans', a=None):
    w = text_w(s, name, size); cx = x - w / 2
    for i, q in enumerate(s):
        k = back(seg(t, i * step, .28), 1.2); ww = font(name, size).getlength(q); e = clamp(k); c = mix(a, color, e) if a else rgb(color)
        put(im, text(q, name, size, tuple(np.round(c, 2))), cx + ww / 2, y + (1 - k) * size * .5, 1, (1 - e) * 24, e, blur=(1 - e) * 4); cx += ww
    return im


SCRAP = ['buffer.push(next)', 'await connect(signal)', 'const items = fetch()', 'if (tabs > 40) return', 'inbox.unread = 128', 'queue.length', '// later', 'retry(3)', 'open(draft_v9)', 'sync failed', 'todo: todo', 'let idea = null']


def k_noise(im, s, t, W, H, P):
    im[:] = ground(W, H, '#0a0b10', '#030305'); d = s['end'] - s['start']; ws = s['words']; st = d / len(ws); i = min(len(ws) - 1, int(t / st)); u = t - i * st; sz = int(W * .068); y = H * .42; g = .16 + .12 * out3(t / .4)
    for j, (x, h) in enumerate(((.5, 0), (.12, 1), (.88, 1))): k = out3(seg(t, j * .08, .5)); put(im, round_rect(2 if h else int(W * k) + 2, int(H * k) + 2 if h else 2, 1, '#ffffff'), W * x, y if not h else H / 2, 1, 0, g)
    n = min(1 + i * 9, 22) if i else 10; ex = i + u / st
    for j in range(n):
        a = rnd(j, 1) * 6.283; r = W * (.16 + .5 * rnd(j, 2)) * (.6 + .5 * out3(ex / 1.2) + ex * .08); x, yy = W / 2 + math.cos(a) * r, y + math.sin(a) * r * 1.25; z = .5 + rnd(j, 3)
        if i == 0: put(im, text('<>/·|•'[j % 6], 'mono', int(W * .04), '#ffffff' if j % 3 else act(P)), x, yy, out3(t / .4), math.degrees(a), .8)
        else: put(im, text((s.get('scraps') or SCRAP)[j % len(s.get('scraps') or SCRAP)], 'mono', int(W * .030 * (1 + z * .6)), '#c9d2ff' if j % 3 else act(P)), x, yy, 1, 6 * (rnd(j, 5) - .5), min(1, .5 + .5 * rnd(j, 4)), (0, 30 * (rnd(j, 6) - .5)), blur=abs(z - 1) * 5, ghosts=((1 - out3(u / .25)) * W * .1, 0, 4) if u < .22 else None)
    q = ws[i]; lead = s.get('lead', ''); wl = text_w(lead + ' ', 'sans', sz); w = wl + text_w(q, 'sans', sz); x0 = W / 2 - w / 2; last = i == len(ws) - 1 and len(ws) > 1
    if last: k = out5(u / .16); put(im, round_rect(int(w * 1.12), int(sz * 1.5), 4, '#ff1f5a'), W / 2 - (1 - k) * w * .5, y, 1, 0, 1, sx=max(.02, k), sy=1)
    put(im, text(lead, 'light', sz, '#ffffff' if last else act(P)), x0 + (wl - text_w(' ', 'sans', sz)) / 2, y); k = out3(u / .14); put(im, text(q, 'sans', sz, '#0a0a0c' if last else '#ffffff'), x0 + wl + (w - wl) / 2, y + (1 - k) * sz * .3, 1, 0, k, ghosts=((1 - k) * sz, 0, 4) if k < .9 else None)
    return im


def k_branch(im, s, t, W, H, P):
    im[:] = ground(W, H, '#0a0c14', '#030305', .5, .3); I = s['items']; n = len(I); d = s['end'] - s['start']; c = io3(seg(t, d * .62, d * .3)); z0 = lerp(1.55, 1., c); ox, oy = W * .5, H * .20; pts = []
    x = np.linspace(0, 1, 60); head = out3(seg(t, 0, .55)); a = strokes(W, H, [np.stack([W * .5 + np.sin(x * 14) * W * .05 * np.sin(x * math.pi), H * (-.02 + .22 * x)], 1)[:max(2, int(60 * head))]], '#e9ecff', 3); L = [a]
    for i in range(n):
        e = (W * (.26 + .48 * (i % 2)), H * (.345 + .30 * (i // 2) / max(1, (n - 1) // 2))); sx = 1 if i % 2 else -1; p = curve([(ox, oy), (ox + sx * W * .02, oy + (e[1] - oy) * .35), (ox + sx * W * .06, oy + (e[1] - oy) * .72), (e[0] - sx * W * .10, e[1] - H * .008), e], 90); k = io3(seg(t, .45 + i * .16, .75)); pts.append((e, p, k, sx)); L.append(strokes(W, H, [p[:max(2, int(90 * k))]], '#e9ecff', 3) if k > .01 else None)
    lay = np.zeros((H, W, 3), np.float32)
    for q in L:
        if q is not None: over(lay, q)
    out = seg(t, d - .35, .3)
    for i, (e, p, k, sx) in enumerate(pts):
        if 0 < k < 1: dot_glow(lay, *p[int(89 * k)], W * .05, act(P), 1.2)
        b = back(seg(t, .45 + i * .16 + .6, .3))
        if b > 0:
            ic, lab, sm = (list(I[i]) + ['', ''])[:3]; put(lay, line_icon(ic, int(W * .10), '#ffffff'), e[0], e[1] + H * .032, b, 0, 1 - out); put(lay, disc(16, '#ffffff', '#ffffff'), e[0], e[1], b * (1 + out * 1.5)); put(lay, text(lab, 'sans', int(W * .034), '#ffffff'), e[0], e[1] + H * .070, 1, 0, clamp(b) * (1 - out)); put(lay, text(sm, 'light', int(W * .026), '#8f97b8'), e[0], e[1] + H * .090, 1, 0, clamp(b) * (1 - out))
    dot_glow(lay, ox, oy, W * (.20 + .02 * math.sin(t * 9)), act(P), .9 * head); put(lay, disc(18, '#ffffff', '#9fb4ff'), ox, oy, head); f = seg(t, .3, d * .55); tx = lerp(.35, .66, .5 - .5 * math.cos(f * 6.283)) if c < 1 else .5; q = zoom(lay, z0, lerp(tx, .5, c), lerp(.22 + .34 * f, .42, c), 0, cv2.BORDER_CONSTANT); im += q; return im


def arcs(im, cx, cy, r, w, t, n, open_, cols, rot=0.):
    """Ring made of n pieces; open_ 0 = dots, 1 = closed."""
    H, W = im.shape[:2]; s = int(r * 2 + w * 2 + 4); y, x = np.mgrid[0:s, 0:s].astype(np.float32) - s / 2; R = np.hypot(x, y); A = (np.degrees(np.arctan2(y, x)) - rot) % 360; m = np.clip((w / 2 - np.abs(R - r)) + .5, 0, 1); k = (A / 360 * n) % 1
    if open_ < .99: seg_ = 2 * math.pi * r / n; m = np.clip(w / 2 - np.hypot(np.maximum(0, np.abs(k - .5) * seg_ - open_ * seg_ * .5), R - r) + .5, 0, 1)
    g = (.5 + .5 * np.sin(np.radians(A * 2) + (R - r) / w * 1.8 + t * 3))[..., None]; g = g * g * (3 - 2 * g); c = rgb(cols[0]) * (1 - g) + rgb(cols[1]) * g; return put(im, np.concatenate([c * m[..., None], m[..., None]], 2).astype(np.float32), cx, cy)


def light_page(W, H, t): return ground(W, H, '#ffffff', '#d5e6fb', .62 + .1 * math.sin(t * .7), .55, 1.2, 1.5)


def k_ring(im, s, t, W, H, P):
    d = s['end'] - s['start']; cx, cy = W / 2, H * .42; r = W * .30; o = io3(seg(t, .22, .45)); li = seg(t, .55, .3); grow = io3(seg(t, d - .75, .75)); im[:] = ground(W, H, '#0a0c14', '#030305')
    if li > 0: im[:] = im * (1 - li) + ground(W, H, '#f6f7f9', '#c3c6cc', .3 + .1 * t, .3) * li; put(im, disc(int(r * 2), '#07080c', '#07080c'), cx, cy, 1, 0, 1, shadow=(0, 40, 60, .4))
    f = disc(256, '#fbfcff', '#eef4ff')
    if grow > 0:
        for i in range(5, -1, -1):
            q = 1 + grow * (3.4 - i * .42) - (0 if i else 0); rr = r * max(1, q); ww = W * .05 * (1 + grow * 1.5)
            if i % 2 == 0: arcs(im, cx, cy, min(rr, W * 2.2), ww, t + i, 6, 1, (act(P), CY), t * 80)
            put(im, f, cx, cy, max(0, rr - ww * .5) * 2 / 256)
    else: arcs(im, cx, cy, r, W * .05, t, 6, o, ('#ffffff', '#ffffff') if li <= 0 else (act(P), CY), 40 * io3(t / .7) + t * 50)
    c = '#ffffff' if grow <= 0 else '#0b0d14'; sz = min(int(W * .075), fit(s['text'], 'sans', 200, r * 1.5)); return letters_in(im, s['text'], cx, cy, sz, c, t - .7, .03, a=CY)


def k_brand(im, s, t, W, H, P):
    im[:] = light_page(W, H, t); d = s['end'] - s['start']; q = s['text']; sz = min(int(W * .19), fit(q, 'sans', 400, W * .72)); w = text_w(q, 'sans', sz); y = H * .42; k = io3(seg(t, 0, .6)) * (1 - io3(seg(t, d - .4, .35))); L = []
    for x in (W / 2 - w / 2 - sz * .18, W / 2 + w / 2 + sz * .18): L.append([(x, y - H * .5 * k), (x, y + H * .5 * k)])
    for yy in (y - sz * .62, y + sz * .62, y - sz * .30, y + sz * .36): L.append([(W / 2 - W * .6 * k, yy), (W / 2 + W * .6 * k, yy)])
    a = np.linspace(-1.57, -1.57 + 6.2832 * k, 60)
    for x, yy, r in ((W / 2 - w / 2 + sz * .2, y, sz * .42), (W / 2 + w / 2 - sz * .2, y, sz * .42), (W / 2, y, w / 2 + sz * .5)): L.append(np.stack([x + r * np.cos(a), yy + r * np.sin(a)], 1))
    over(im, strokes(W, H, L, '#8fa6cf', 2), .55); return letters_in(im, q, W / 2, y, sz, '#0b0d14', t - .1, .05, a='#b8c4da')


@functools.lru_cache(4)
def scenery(W, H, kind):
    """Drawn landscape: sea, forest or meadow. Nothing here is a photo."""
    S = {'sea': [(0, '#86b8dc'), (.30, '#cfe2ee'), (.44, '#f5ead9'), (.47, '#a9cbd8'), (.62, '#6fa9bf'), (.74, '#d9cdb1'), (1, '#b99a72')], 'forest': [(0, '#dfe8e4'), (.35, '#a9bfb6'), (.6, '#466257'), (1, '#0d1c17')], 'meadow': [(0, '#2d6fc4'), (.45, '#86b6e6'), (.62, '#cfe3f3'), (.66, '#8fae6c'), (1, '#33501f')]}[kind]
    im = vertical(W, H, S); r = np.random.default_rng(5); c = clouds(W, H, 3, 3)
    if kind != 'forest': m = np.clip((c - .52) * 3.2, 0, 1)[..., None] * np.clip(1 - np.linspace(0, 1, H) / .46, 0, 1)[:, None, None]; im = im * (1 - m * .85) + m * .85
    x = np.linspace(0, W, 40)
    if kind == 'sea':
        for i, (b, a, col) in enumerate(((.465, .045, '#8fb3c4'), (.468, .026, '#6b98ad'))): y = H * (b - a * np.abs(np.sin(x / W * (4 + i * 3) + i))); cv2.fillPoly(im, [np.int32(np.vstack([np.stack([x, y], 1), [[W, H * .47], [0, H * .47]]]))], tuple(map(float, rgb(col))), cv2.LINE_AA)
        w = clouds(W, H, 9, 20); im += ((w - .5) * .16 * np.where((np.arange(H) > H * .47) & (np.arange(H) < H * .73), 1, .25)[:, None])[..., None]
    if kind == 'forest':
        for l in range(5):
            col = mix('#93aba2', '#0b1a15', l / 4); n = 16 + l * 3; tre = im.copy()
            for i in range(n):
                X = (i + r.random()) / n * W * 1.1 - W * .05; h = H * (.16 + .10 * l * .8 + .1 * r.random()); base = H * (.46 + .14 * l); w = h * .17
                for q in range(9): yy = base - h + h * q / 9; ww = w * (q + 1) / 9 * (1 + .25 * r.random()); cv2.fillPoly(tre, [np.int32([(X, yy - h * .05), (X + ww, yy + h * .14), (X - ww, yy + h * .14)])], tuple(map(float, col)), cv2.LINE_AA)
                cv2.rectangle(tre, (int(X - w), int(base)), (int(X + w), H), tuple(map(float, col)), -1)
            im = tre; f = np.clip(clouds(W, H, 20 + l, 3) * 1.5 - .55, 0, 1)[..., None] * (.55 - .1 * l); im = im * (1 - f) + rgb('#cfdcd7') * f
    if kind == 'meadow':
        for i in range(2600):
            X, z = r.random() * W, r.random() ** .7; y = H * (.66 + .34 * z); h = H * .05 * (.3 + z); q = r.random(); cv2.line(im, (int(X), int(y)), (int(X + (r.random() - .5) * h * .6), int(y - h)), tuple(map(float, mix('#6f9447', '#22380f', q))), max(1, int(3 * z)), cv2.LINE_AA)
            if i % 6 == 0: cv2.circle(im, (int(X), int(y - h)), max(2, int(9 * z * (.5 + q))), tuple(map(float, rgb('#fff6f4' if q < .6 else '#f4c9d4'))), -1, cv2.LINE_AA)
    return np.clip(im, 0, 1).astype(np.float32)


@functools.lru_cache(8)
def _behind(W, H, kind): return cv2.GaussianBlur(scenery(W, H, kind), (0, 0), 26)


def glass(im, x, y, w, h, r, kind, tone='#ffffff', a=.42, z=1.):
    """Frosted panel: shows the blurred scene behind it."""
    H, W = im.shape[:2]; L = round_rect(int(w), int(h), int(r)).copy(); x0, y0 = int(x - w / 2), int(y - h / 2); B = np.zeros((int(h), int(w), 3), np.float32) + rgb(tone); b = _behind(W, H, kind); xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + int(w)), min(H, y0 + int(h))
    if xb > xa and yb > ya: B[ya - y0:yb - y0, xa - x0:xb - x0] = b[ya:yb, xa:xb]
    L[..., :3] = (B * (1 - a) + rgb(tone) * a) * L[..., 3:]; put(im, L, x, y, 1, shadow=(0, h * .16, 44, .28)); return over_line(im, x, y, w, h, r)


def over_line(im, x, y, w, h, r):
    s = round_rect(int(w), int(h), int(r), '#ffffff', 0., '#ffffff', 2); return put(im, s, x, y, 1, 0, .5)


def button(im, x, y, s, P, rot=0., press=1.): put(im, disc(256, '#3f7bff', act(P)), x, y, s * press / 256, shadow=(0, s * .12, s * .2, .35)); return put(im, line_icon('up', 128, '#ffffff'), x, y, s * press * .52 / 128, rot)


def bar(im, s, t, W, H, P, y, n, w, press=1., rot=0.):
    h = W * .27; glass(im, W / 2, y, w, h, W * .07, s.get('scene', 'sea'), a=.5); q = s['text'][:n]; sz = int(W * .050); L = wrap2(q, sz, w * .84)
    for i, l in enumerate(L): put(im, text(l, 'light', sz, '#10233f'), W / 2 - w * .42 + text_w(l, 'light', sz) / 2, y - h * .24 + i * sz * 1.25)
    if n < len(s['text']) or int(t * 2.4) % 2 == 0: put(im, round_rect(3, int(sz * 1.05), 1, act(P)), W / 2 - w * .42 + text_w(L[-1], 'light', sz) + 7, y - h * .24 + (len(L) - 1) * sz * 1.25)
    put(im, line_icon('plus', 52, '#50617d'), W / 2 - w * .43 + 20, y + h * .25); c = s.get('chip', 'Fast'); put(im, text(c, 'light', int(W * .031), '#50617d'), W / 2 + w * .10, y + h * .25); put(im, line_icon('mic', 52, '#50617d'), W / 2 + w * .26, y + h * .25); return button(im, W / 2 + w * .40, y + h * .23, W * .105, P, rot, press)


def wrap2(s, sz, width):
    L, q = [], ''
    for w in s.split(' '):
        if q and text_w(q + ' ' + w, 'light', sz) > width: L.append(q); q = w
        else: q = q + (' ' if q else '') + w
    return L + [q]


def k_prompt(im, s, t, W, H, P):
    d = s['end'] - s['start']; sc = scenery(W, H, s.get('scene', 'sea')); lay = zoom(sc, 1.06 + t * .012); y = H * .43; T = s['title']; sz = min(int(W * .088), fit(T, 'sans', 300, W * .82)); words_in(lay, T, W / 2, y - W * .23, sz, '#10203a', t - .05, .07); k = back(seg(t, .1, .4), 1.); n = int(clamp((t - .5) / max(.3, d - 1.35)) * len(s['text']))
    lay2 = lay.copy(); bar(lay2, s, t, W, H, P, y + (1 - k) * 60, n, W * .86, 1 - .16 * math.sin(math.pi * seg(t, d - .62, .2))); lay = lay * (1 - clamp(k)) + lay2 * clamp(k); z = io3(seg(t, d - .55, .55)); im[:] = zoom(lay, 1 + z * 2.1, .5 + .344 * 1.45 * (z > 0) * 1., (y + W * .27 * .23) / H) if z else lay
    return im


INK = [('MAKE IT\nLOUD', '#f7b500', '#0c0c0c'), ('OPEN\nWATER', '#0b3aa8', '#e8f0ff'), ('HEAT', '#1b0b05', '#ff7a1a'), ('Quiet\nluxury', '#ddd6c9', '#1c1a17'), ('RUN\nRUN\nRUN', '#101010', '#e9e9e9'), ('soft\nserve', '#ff4d7a', '#fff3f5'), ('NIGHT\nBUS', '#0c1030', '#8df0ff'), ('SEED', '#1d4a2b', '#d9f2b0'), ('Paper\nmoon', '#5a2cc9', '#ffe28a'), ('GRIP', '#c81d11', '#111111')]


@functools.lru_cache(32)
def poster(i, w, h, tx, g, ink):
    """A small drawn poster, so the fan needs no pictures."""
    r = np.random.default_rng(i * 7 + 1); L = round_rect(w, h, int(w * .10), '#ffffff').copy(); B = np.zeros((h, w, 3), np.float32) + rgb(g); k = i % 5; c = rgb(ink); y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    if k == 0: a = np.arctan2(y - h * .62, x - w * .5); m = (np.sin(a * 14) > .2) & (np.hypot(x - w * .5, y - h * .62) < w * .48); B[m] = B[m] * .35 + rgb('#e2231a') * .65
    if k == 1: m = np.clip(clouds(w, h, i, 4) * 1.8 - .7, 0, 1)[..., None]; B = B * (1 - m) + (B * .4 + c * .6) * m
    if k == 2: d = np.hypot(x - w * .5, y - h * .66); m = np.clip(1 - np.abs(d - w * .27) / (w * .16), 0, 1)[..., None] ** 1.6; B += c * m * .9
    if k == 3: m = ((x // (w / 7) + y // (w / 7)) % 2 == 0) & (y > h * .55); B[m] = B[m] * .82
    if k == 4: m = (y + 14 * np.sin(x * .05)) % (h * .07) < h * .02; B[m & (y > h * .45)] = B[m & (y > h * .45)] * .5 + c * .3
    nm = ['cond', 'black', 'fat', 'serif', 'slab'][k]; T = text(tx, nm, fit(tx, nm, 400, w * .78), ink, align='left'); put(B, T, w * .5, h * .06 + T.shape[0] * .5); put(B, text('no. %02d' % (i + 1), 'light', int(w * .06), ink), w * .2, h * .93, 1, 0, .8); L[..., :3] = np.clip(B, 0, 1) * L[..., 3:]; return L


def k_fan(im, s, t, W, H, P):
    C = [tuple(c) for c in (s.get('cards') or INK)]; n = max(9, len(C)); d = s['end'] - s['start']; cx, cy = W * .5, H * .42; op = io3(seg(t, d - .85, .5)); im[:] = ground(W, H, '#ffffff', '#7cc7fb', .5, .42, .95, 1.3)
    for i in range(3): r = (t * .5 + i / 3) % 1; arcs(im, cx, cy, W * (.2 + .9 * r), W * .06, t, 6, 1, ('#ffffff', '#bfe6ff')) if t < d - .6 and r < .55 else None
    w, h = int(W * .34), int(W * .56); sp = out3(t / 1.0) * 230 + t * 26
    for i in range(n):
        k = back(seg(t, .02 + i * .035, .42), 1.1); a = i / n * 360 + sp - 140; q = math.radians(a - 90); r = (W * .43 + op * W * 1.1) * k; put(im, poster(i, w, h, *C[i % len(C)]), cx + math.cos(q) * r, cy + math.sin(q) * r, .35 + .65 * clamp(k), a, clamp(k * 3), blur=(1 - clamp(k)) * 9, shadow=(8, 22, 26, .3))
    if op < .98: button(im, cx, cy - op * H * .5, W * .15 * back(t / .2), P, sp)
    return words_in(im, s.get('word', ''), cx, cy, min(int(W * .16), fit(s.get('word', 'x'), 'sans', 300, W * .8)), '#0b0d14', t - d + .55, .08) if s.get('word') else im


def paint_code(L, x0, y0, lines, n, sz, W, bad, fixed, good, t, typing=False):
    f = font('mono', sz); cw = f.getlength('x'); KW = {'def', 'for', 'in', 'if', 'not', 'return', 'import', 'from', 'while', 'else', 'with', 'await', 'const', 'let'}; left = n
    for i, l in enumerate(lines):
        y = y0 + i * sz * 1.62; put(L, text(str(i + 1), 'mono', int(sz * .85), '#5b667c'), x0 - cw * 2.6, y)
        if i < good and l.strip() and not (typing and i == bad):
            wrong = i == bad and not fixed; c = '#e3162e' if wrong else '#12b63c'; g = np.zeros((int(sz * 1.5), int(W * .74), 4), np.float32); a = np.linspace(.75 if wrong else .5, .0, g.shape[1])[None, :, None]; g[..., 3:] = a; g[..., :3] = rgb(c) * a; put(L, g, x0 - cw + g.shape[1] / 2, y); put(L, line_icon('no' if wrong else 'tick', int(sz * 1.1), '#ff5468' if wrong else '#3dff72'), x0 + (len(l) + 2) * cw, y)
        q = l[:max(0, left)]; left -= len(l) + 1; x = x0; import re
        for tok in re.findall(r'\s+|\w+|[^\w\s]+|"[^"]*"', q):
            c = '#ff5bd1' if tok in KW else '#56d4ff' if q[q.find(tok) + len(tok):][:1] == '(' else '#ffd479' if tok.isdigit() or tok[:1] in '"\'' else '#e8edf7'
            if tok.strip(): put(L, text(tok, 'mono', sz, c, pad=.2), x + f.getlength(tok) / 2, y)
            x += f.getlength(tok)
    return L


def k_code(im, s, t, W, H, P):
    sc = s.get('scene', 'forest'); d = s['end'] - s['start']; L = list(s['lines']); bad = s.get('bad', -1); tt = min(1.4, d * .32); n = int(clamp(t / tt) * sum(len(l) + 1 for l in L)); t1 = tt + .15; st = .09; good = int(max(0, (t - t1) / st)); ta = t1 + (bad + 1) * st if bad >= 0 else 9e9; tf = ta + max(.6, d * .22); fixed = t > tf + .35
    if bad >= 0: good = min(good, bad + 1) if t < tf + .4 else bad + 1 + int((t - tf - .4) / st)
    red = seg(t, ta, .12) * (1 - seg(t, tf + .3, .3)); lay = zoom(scenery(W, H, sc), 1.05 + t * .01); g = lay.mean(2, keepdims=True); lay = lay * (1 - red) + (g * rgb('#ff2a2a') * 1.15) * red
    if bad >= 0 and t > tf: f = s.get('fix', L[bad]); k = clamp((t - tf) / .35); L[bad] = f[:int(k * len(f))]
    w, h = int(W * .90), int(max(W * .8, (len(L) + 3.4) * W * .034 * 1.62)); sz = int(W * .034); y = H * .42; B = lay.copy(); glass(B, W / 2, y, w, h, 26, sc, '#0a1018', .82); lay = B; top = y - h / 2
    for i, c in enumerate(('#ff5f57', '#febc2e', '#28c840')): put(lay, disc(22, c, c), W / 2 - w / 2 + 40 + i * 32, top + 36)
    put(lay, text(s.get('file', 'main.py'), 'light', int(W * .026), '#8c97ab'), W / 2, top + 36); paint_code(lay, W / 2 - w / 2 + W * .115, top + 36 + sz * 2.6, L, n if t < tt else 10 ** 6, sz, W, bad, fixed, good, t, tf < t <= tf + .35); z = io3(seg(t, ta - .25, .4)) * (1 - io3(seg(t, tf + .5, .5))); k = out3(seg(t, 0, .35)); im[:] = zoom(lay, 1 + .5 * z - .04 * (1 - k), .26, (top + 36 + sz * (2.6 + bad * 1.62)) / H) if z > .001 else lay; return im


def k_grow(im, s, t, W, H, P):
    im[:] = ground(W, H, '#fbf5e6', '#eadfc6', .5, .4, 1.2, 1.6) + (clouds(W, H, 7, 90) - .5)[..., None] * .03; B = s['labels']; n = len(B); d = s['end'] - s['start']; g = io3(seg(t, d * .22, d * .38)); r = np.random.default_rng(6); root = (W * .04, H * .66); m = [(W * .04, H * .66), (W * .30, H * .52), (W * .55, H * .41), (W * .93, H * .23)]; T = curve(m, 120); tips = []
    for i in range(n): u = .20 + .75 * i / n; q = T[int(u * 119)]; side = -1 if i % 2 else 1; e = q + np.array([W * (.12 + .13 * r.random()), side * H * (.055 + .10 * r.random())]); e = np.clip(e, [W * .13, H * .17], [W * .87, H * .63]); tips.append((u, q, e, side))
    def limb(p, k, w0, w1):
        N = max(2, int(len(p) * k)); q = p[:N]
        for a, c, o in ((0, '#3a241a', 0), (1, '#6b4632', -.22)):
            for j in range(N - 1): w = lerp(w0, w1, j / len(p)) * (1 if a == 0 else .5); y = o * w; cv2.line(im, (int(q[j][0]), int(q[j][1] + y)), (int(q[j + 1][0]), int(q[j + 1][1] + y)), tuple(map(float, rgb(c))), max(1, int(w)), cv2.LINE_AA)
    for u, q, e, side in tips:
        k = clamp((g - u * .75) / .25)
        if k > 0: limb(curve([q, (q + e) / 2 + [W * .02, -side * H * .012], e], 26), out3(k), W * .016, W * .004)
    for j in range(26):
        v = .10 + .88 * j / 26; k = clamp((g - v * .75) / .25)
        if k <= 0: continue
        if j % 2: q = T[int(v * 119)]
        else: u, a, e, side = tips[j // 2 % n]; q = a + (e - a) * (.35 + .4 * rnd(j, 5))
        h = -.62 + (1 if j % 4 < 2 else -1) * (.5 + .7 * rnd(j, 6)); l = W * (.05 + .07 * rnd(j, 7)); e = q + np.array([math.cos(h) * l, math.sin(h) * l]); limb(curve([q, (q + e) / 2 + [0, W * .008], e], 14), out3(k), W * .008, W * .002); b = back(seg(g, .55 + .4 * v, .2))
        if b > 0: [put(im, disc(16, '#fff4f5', '#f3a9ba'), e[0] + math.cos(a * 2.1) * 8, e[1] + math.sin(a * 2.1) * 8, b) for a in range(3)]; put(im, disc(40, '#9cc56a', '#56843a'), (q[0] + e[0]) / 2, (q[1] + e[1]) / 2 - 7, b * .8, -30 + 60 * rnd(j, 8), sx=1, sy=.42)
    if g > 0: limb(T, clamp(g * 1.25), W * .040, W * .007)
    for i, (u, q, e, side) in enumerate(tips):
        k = back(seg(t, i * .06, .35)); f = np.array([math.sin(t * .9 + i * 2), math.cos(t * .8 + i)]) * W * .03 * (1 - g); x, y = e + f; b = back(seg(t, d * .5 + i * .05, .4))
        if b > 0:
            for a in range(5): v = a * 1.257 + i; put(im, disc(26, '#fff1f3', '#f6b9c6'), x + math.cos(v) * 13, y + math.sin(v) * 13, b * .8)
            put(im, disc(16, '#ffd85a', '#f0a81c'), x, y, b)
            lf = q + (e - q) * .55; put(im, disc(48, '#8ab860', '#4f7d34'), lf[0], lf[1] - 10, b, -35, sx=1, sy=.42)
        else: put(im, disc(20, '#ffb12b', '#f08a10'), x, y, k)
        lab = text(B[i], 'sans', int(W * .036), '#33271e', stroke=6, stroke_color='#f8f0de'); put(im, lab, x, y - W * .050, clamp(k), 0, clamp(k))
    for i in range(14 if t > d * .5 else 0): a = (t - d * .5) * .25 + rnd(i, 1); put(im, disc(20, '#fbd2da', '#f4a9ba'), (rnd(i, 2) + a * .3) % 1 * W, (a % 1) * H, 1, a * 300, .8, sx=1, sy=.5)
    return words_in(im, s.get('text', ''), W / 2, H * .115, int(W * .06), '#33271e', t - .1) if s.get('text') else im


def k_promise(im, s, t, W, H, P):
    d = s['end'] - s['start']; im[:] = zoom(scenery(W, H, 'meadow'), 1.05 + .012 * t, .5, .8); ws = s['words']; st = (d - .3) / len(ws); i = min(len(ws) - 1, int(max(0, t - .3) / st)); u = t - .3 - i * st; sz = min(int(W * .11), fit(s['lead'], 'sans', 300, W * .8)); y = H * .34; words_in(im, s['lead'], W / 2, y, sz, '#ffffff', t); k = out3(u / .22); e = seg(u, st - .12, .12) if i < len(ws) - 1 else 0
    return put(im, text(ws[i], 'sans', min(int(sz * 1.25), fit(ws[i], 'sans', 300, W * .84)), act(P)), W / 2, y + sz * 1.35 + (1 - k) * sz * .5 - e * sz * .4, 1, 0, clamp(k) * (1 - e), blur=(1 - k + e) * 8)


def k_logo(im, s, t, W, H, P):
    im[:] = zoom(scenery(W, H, 'meadow'), 1.09 + .01 * t, .5, .8) if s.get('ground', 'meadow') == 'meadow' else ground(W, H, '#0a0c14', '#030305') if s['ground'] == 'dark' else light_page(W, H, t); c = '#0b0d14' if s.get('ground') == 'light' else '#ffffff'; k = back(t / .4, 1.2); y = H * .37
    if s.get('image'): put(im, mk.picture(os.path.join(P['_dir'], s['image']), int(W * .3)), W / 2, y - W * .06, k)
    else: arcs(im, W / 2, y - W * .10, W * .075, W * .030, t, 6, 1, (c, c) if c == '#ffffff' else (act(P), CY)); put(im, disc(40, c, c), W / 2, y - W * .10, k)
    words_in(im, s['text'], W / 2, y + W * .09, min(int(W * .13), fit(s['text'], 'sans', 300, W * .8)), c, t - .1); return words_in(im, s.get('sub', ''), W / 2, y + W * .20, int(W * .042), c, t - .35, .05, 'light')


KINDS = {k[2:]: v for k, v in list(globals().items()) if k.startswith('k_')}
NEED = {'noise': ['words'], 'branch': ['items'], 'ring': ['text'], 'brand': ['text'], 'prompt': ['title', 'text'], 'fan': [], 'code': ['lines'], 'grow': ['labels'], 'promise': ['lead', 'words'], 'logo': ['text']}


def shot(P, i, t, W, H): s = P['shots'][i]; return drift(KINDS[s['kind']](np.zeros((H, W, 3), np.float32), s, t - s['start'], W, H, P), t - s['start'], s['end'] - s['start'], i, P.get('drift', .03))


def draw(P, t, W, H):
    S = P['shots']; i = max([j for j, s in enumerate(S) if t >= s['start'] - 1e-6] or [0]); s = S[i]; u = t - s['start']; im = shot(P, i, t, W, H); e = s.get('enter', 'cut')
    if i and e in ('dots', 'open') and u < .5:
        o = shot(P, i - 1, s['start'] - .01, W, H); k = io3(u / .5)
        if e == 'dots':
            c = W // 36; y, x = np.mgrid[0:H, 0:W].astype(np.float32); q = k * 2.0 - (x / W * .45 + (1 - y / H) * .55); r = np.clip(cv2.resize(cv2.resize(q, (W // c, H // c), interpolation=cv2.INTER_AREA), (W, H), interpolation=cv2.INTER_NEAREST), 0, 1) * c * .75; m = np.clip(r - np.hypot((x % c) - c / 2, (y % c) - c / 2) + .5, 0, 1)[..., None]; edge = np.clip(1 - np.abs(q - .5) * 2.2, 0, 1)[..., None] * m * .8; im = o * (1 - m) + im * m; im = im * (1 - edge) + rgb(CY) * edge
        else: h = int(H * (.5 * (1 - k))); im[:h] = o[:h]; im[H - h:] = o[H - h:]
    if e == 'whip' and u < .18: im = smear(im, 0, (1 - out3(u / .18)) * H * .10)
    return grain(np.clip(im, 0, 1.2), .008, int(t * 24))


def words_of(s): return sum(len(str(s.get(k, '')).split()) for k in ('title', 'lead', 'word')) + len(s.get('words', [])) + (len(s['text'].split()) if s.get('text') and s['kind'] != 'prompt' else 0)


def check(P):
    F = base_check(P, list(KINDS), words_of); S = P.get('shots') or []
    for i, s in enumerate(S):
        n = f"shot {i + 1} ({s.get('kind')})"; F += [('FAIL', n, f'needs {q}') for q in NEED.get(s.get('kind'), []) if not s.get(q)]; d = s['end'] - s['start']
        if s.get('image') and not os.path.exists(os.path.join(P.get('_dir', '.'), s['image'])): F.append(('FAIL', n, f"no file {s['image']}"))
        if s.get('kind') == 'code' and any(len(l) > 40 for l in s.get('lines', [])): F.append(('FAIL', n, 'a code line is longer than 40 characters and leaves the window'))
        if s.get('kind') == 'code' and s.get('bad', -1) >= 0 and d < 3.2: F.append(('WARN', n, 'an error that is found and fixed needs about 3.2 s (house)'))
        if s.get('kind') == 'prompt' and s.get('text') and len(s['text']) / 28 > d - 1: F.append(('WARN', n, 'too much text to type and read in this time (house: 28 letters a second)'))
        if s.get('kind') == 'branch' and not 3 <= len(s.get('items', [])) <= 6: F.append(('FAIL', n, 'use 3 to 6 items'))
    k = [s.get('kind') for s in S]
    if S and k[-1] != 'logo': F.append(('WARN', 'ending', 'a launch film ends on the logo'))
    if S and not {'prompt', 'code', 'fan'} & set(k): F.append(('WARN', 'proof', 'the product is never seen working: add prompt, fan or code'))
    lead = next((i for i, q in enumerate(k) if q in ('brand', 'prompt', 'code')), None)
    if lead is not None and S[lead]['start'] > 10: F.append(('WARN', 'pace', f"the product first shows at {S[lead]['start']} s. The measured film shows the name at 9.8 s of 31"))
    return F


if __name__ == '__main__':
    sys.exit(run_cli(__doc__, draw, check))
