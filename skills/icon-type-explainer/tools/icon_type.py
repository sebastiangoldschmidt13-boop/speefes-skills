"""Icon-and-type explainer from a JSON plan: pixel objects, one word at a time, light grey against near black.

Commands: check plan.json | sheet plan.json out.png [--at 0,1,2 | --n 16] | render plan.json out.mp4 --ffmpeg PATH [--jobs 8]
Shot kinds: word    words[] big, one after the other, spare letters circle round them
            line    text, icons[], mark (word that gets a red ring), film:true for a film strip
            say     text on black, icon (3D), small copies of it
            beat    text, icon, extra(wave|dots|row), star colour: one-word beat with burst and block cursor
            rebuild icon falls apart into cubes and becomes to, text
            ring    icons[] on a turning ring, text
            strip   icons[] on a timeline, cut in two by scissors, text, text2
            heat    text, image (cut-out PNG or video frame) shown as a heat picture; without image a drawn head
            spell   text, an icon rolls through the letter places and leaves the letters
            name    text, end card
Every shot: start end, ground(light|dark|red|blue), enter(cut|light|whip|flash). Icons: see ICONS. Plan: size, fps, bpm, accent.
Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, sys
import cv2
import numpy as np
from motionkit import *
import motionkit as mk

COL = {'k': '#1b1a22', 'w': '#f6f6f8', 'g': '#8c8d99', 'd': '#565766', 'l': '#c9cad3', 'r': '#f03a17', 'o': '#ff8a1e', 'y': '#ffc51f', 'b': '#1f57f5', 'c': '#33b4f2', 'n': '#2fbf7f', 'p': '#7b5cf0', 'v': '#4b3fb0', 't': '#f7dcc4'}
ICONS = {
 'heart': ".kkk..kkk.|krrrkkrrrk|kotrrrrrrk|korrrrrrrk|krrrrrrrrk|.krrrrrrk.|..krrrrk..|...krrk...|....kk....",
 'camera': "....kkkk......|.kkkllllkkkkk.|kddddddddddrrk|kggggkkkkggggk|kgggkcccckgggk|kggkcbbcckkggk|kggkcbbbckkggk|kgggkcccckgggk|kggggkkkkggggk|kddddddddddddk|.kkkkkkkkkkkk.",
 'phones': "...kkkkkk...|..kddddddk..|.kdkkkkkkdk.|kdk......kdk|kdk......kdk|krrk....krrk|krok....krok|krrk....krrk|krrk....krrk|.kk......kk.",
 'wheel': "...kkkkkk...|..krrooyyk..|.krrrooyyyk.|krrrrooyyyyk|kpprrooyynnk|kppppwwnnnnk|kppppwwnnnnk|kvvbbccnnnnk|kvvbbbccnnnk|.kvbbbcccnk.|..kbbbcccc..|...kkkkkk...",
 'reel': "...kkkkkk...|..kggggggk..|.kggkkkkggk.|kggkkggkkggk|kgkkggggkkgk|kgggggkggggk|kggggkgggggk|kgkkggggkkgk|kggkkggkkggk|.kggkkkkggk.|..kggggggk..|...kkkkkk...",
 'clap': "kkkkkkkkkkkk|kwkkwwkkwwkk|kkwwkkwwkkwk|kkkkkkkkkkkk|kvvvvvvvvvvk|kvccccccvvvk|kvvvvvvvvvvk|kvcccvvvvvvk|kvvvvvvvvvvk|kkkkkkkkkkkk",
 'coin': "...kkkkk...|..kyyyyyk..|.kywwyyyyk.|kywyykyyyok|kywyykyyyok|kyyyykyyyok|kyyyykyyyok|kyyyykyyook|.kyyyyyook.|..koooook..|...kkkkk...",
 'talk': ".kkkkkkkkkkkk.|kwwwwwwwwwwwwk|kwwwwwwwwwwwwk|kwwkkwkkwkkwwk|kwwkkwkkwkkwwk|kwwwwwwwwwwwwk|klllllllllllik|.kkkwwkkkkkkk.|...kwwk.......|...klk........|...kk.........".replace('i', 'l'),
 'screen': "kkkkkkkkkkkkkk|kddddddddddddk|kdbbbwbbbbbbdk|kdbbbwwbbbbbdk|kdbbbwwwbbbbdk|kdbbbwwwwbbbdk|kdbbbwwwbbbbdk|kdbbbwwbbbbbdk|kdbbbwbbbbbbdk|kddddddddddddk|kkkkkkddkkkkkk|....kkddkk....|...kddddddk...|...kkkkkkkk...",
 'disk': "kkkkkkkkkkk.|kbblllkkbbbk|kbblllkkbbbk|kbbllllllbbk|kbbbbbbbbbbk|kbwwwwwwwwbk|kbwggggggwbk|kbwwwwwwwwbk|kbwggggggwbk|kbwwwwwwwwbk|kkkkkkkkkkkk",
 'tape': "kkkkkkkkkkkkkk|kddddddddddddk|kdrrrrrrrrrrdk|kdwwwwwwwwwwdk|kdwkkwwwwkkwdk|kdwkgwkkwgkwdk|kdwkkwwwwkkwdk|kdrrrrrrrrrrdk|kddkkddddkkddk|kkkkkkkkkkkkkk",
 'keys': "kkkkkkkkkkkkkkkk|krrrrrrrrrrrrrrk|krtrtrtrtrtrtrrk|krrrrrrrrrrrrrrk|krrtrtrtrtrtrttk|krrrrrrrrrrrrrrk|krtrttttttttrtrk|krrrrrrrrrrrrrrk|kkkkkkkkkkkkkkkk",
 'note': "....kkkkkkk|....krrrrrk|....krkkkrk|....krk.krk|....krk.krk|....krk.krk|.kkkrkkkkrk|krrrrkrrrrk|krrrkkrrrk.|.kkk..kkk..",
 'bulb': "...kkkkk...|..kyyyyyk..|.kywwyyyyk.|.kywyyyyyk.|.kyyyyyyyk.|.kyyyyyyok.|..kyyyyok..|...kyyok...|...kgggk...|...kdddk...|....kkk....",
 'star': ".....kk.....|.....kk.....|....kyyk....|kkkkkyykkkkk|kyyyyyyyyyyk|.kyywyyyyyk.|..kyyyyyyk..|..kyyyyyyk..|.kyyykkyyyk.|.kyykk.kyyk.|.kkk....kkk.",
 'cut': "..kkk........kkk|..kwwk......kwwk|...kwwk....kwlk.|...kwwwk..kwwlk.|....kwwk..kwlk..|.....kwwkkwlk...|......kwwwlk....|......kkwkk.....|.....kwkkkwk....|...kkkk...kkkk..|.krrrrk...krrrrk|krrkkrrk.krrkkrr|krk..krk.krk..kr|krrkkrrk.krrkkrr|.krrrrk...krrrrk|..kkkk.....kkkk.",
 'hand': "...kk.....|..kwwk....|..kwwk....|..kwwkkk..|..kwwkwkkk|kkkwwkwkwk|kwkwwwwwwk|kwwwwwwwwk|.kwwwwwwwk|..kwwwwwk.|..kkkkkkk.",
 'pointer': "k.........|kk........|kwk.......|kwwk......|kwwwk.....|kwwwwk....|kwwwwwk...|kwwwwwwk..|kwwwkkkkk.|kwkwwk....|kk.kwwk...|....kk....",
}
LIGHT, DARK = ('#ecebee', '#a9a8ae'), ('#17161b', '#060608')
RED, BLUE = '#f03a17', '#1f57f5'


@functools.lru_cache(256)
def pixels(name):
    rows = ICONS[name].split('|'); w = max(map(len, rows)); a = np.zeros((len(rows), w, 4), np.float32)
    for y, r in enumerate(rows):
        for x, c in enumerate(r):
            if c in COL: a[y, x] = [*rgb(COL[c]), 1]
    return a


@functools.lru_cache(512)
def icon(name, px, depth=0, shade=1.):
    """Pixel icon enlarged to blocks of px, with a dark side pushed out to the right and down (depth in px)."""
    if os.path.exists(name): return mk.picture(name, px * 12)
    a = np.repeat(np.repeat(pixels(name), px, 0), px, 1); h, w = a.shape[:2]; o = np.zeros((h + depth + 4, w + depth + 4, 4), np.float32)
    for i in range(depth, 0, -1):
        m = a[..., 3:]; v = o[i:i + h, i:i + w]; v *= 1 - m; v += np.concatenate([rgb('#2b2a36' if i > depth * .55 else '#15141b') * m, m], 2)
    v = o[:h, :w]; v *= 1 - a[..., 3:]; v += a
    return o


@functools.lru_cache(64)
def burst(size, color):
    """Star with hollow sides, bright in the middle."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size * 2 - 1; r = np.hypot(x, y)
    e = (np.abs(x) ** .62 + np.abs(y) ** .62) ** (1 / .62)
    m = np.clip((1 - e) * size / 6, 0, 1)[..., None]; c = rgb(color) * (1.12 - .5 * np.clip(r, 0, 1)[..., None])
    return np.concatenate([np.clip(c, 0, 1) * m, m], 2)


@functools.lru_cache(64)
def scribble(w, h, color, k, seed=0):
    """Hand-drawn ring, k = how much is drawn."""
    t = np.linspace(0, 1.12 * max(k, .02), 60); a = -2.2 + t * 2 * math.pi * 1.35; r = np.random.default_rng(seed).normal(0, .012, 60).cumsum() * .5
    p = np.stack([w * .5 + w * .46 * np.cos(a) * (1 + r), h * .5 + h * .42 * np.sin(a) * (1 - r + t * .12)], 1); return strokes(int(w), int(h), [p], color, max(3, h * .045))


def bg(W, H, g, t):
    a, b = {'light': LIGHT, 'dark': DARK, 'red': ('#f5411b', '#b8260a'), 'blue': ('#2a63ff', '#0e2f9e')}.get(g, LIGHT)
    return ground(W, H, a, b, .5 + .04 * math.sin(t * .8), .46, 1.15, 2.)


def whips(im, W, H, t, color, cx, cy, n=5, r0=.16, seed=0, d=.38):
    """Thin strokes thrown out of a hit."""
    k = clamp(t / d)
    if k >= 1: return im
    L = []
    for i in range(n):
        a = i / n * 6.283 + rnd(i, seed) * .9; r = W * (r0 + .34 * out3(k)); l = W * .13 * math.sin(math.pi * clamp(k * 1.1 + .05)); c = .5 * (rnd(i, seed + 3) - .5)
        L.append(curve([(cx + math.cos(a + c * j) * (r + l * j), cy + math.sin(a + c * j) * (r + l * j)) for j in (0, .5, 1)], 16))
    return over(im, strokes(W, H, L, color, max(2, W * .0045), True))


def confetti(im, W, H, t, n=26, front=False, cy=.5):
    cs = [RED, BLUE, '#2fbf7f', '#7b5cf0', '#ffc51f', '#1b1a22']
    for i in range(n):
        z = .4 + rnd(i, 1) * 1.6
        if (z > 1.3) != front: continue
        x = (rnd(i, 2) * 1.2 - .1) * W + math.sin(t * .9 + i) * 14 * z + t * 22 * z; y = (rnd(i, 3) * 1.1 - .05) * H + math.cos(t * .7 + i * 2) * 16 * z - t * 16 * z
        s = int(max(8, W * .016 * z)); put(im, round_rect(s, s, 1, cs[i % 6]), x % (W * 1.1), y % (H * 1.05), 1, i * 47 + t * 50 * (1 if i % 2 else -1), 1, (30 * math.sin(t + i), 40 * math.cos(t * 1.2 + i)), blur=abs(z - 1) * 3.2)
    return im


def typed(im, s, n, x, y, size, color, t, cursor=True, align='left', block=False):
    q = s[:n]; w = text_w(q, 'geo', size); full = text_w(s, 'geo', size); x0 = x if align == 'left' else x - full / 2
    if q: put(im, text(q, 'geo', size, color), x0 + w / 2, y)
    if cursor:
        if block and n < len(s): put(im, round_rect(int(size * .62), int(size * .86), 2, color), x0 + w + size * .42, y)
        elif int(t * 2.6) % 2 == 0: put(im, round_rect(max(3, int(size * .07)), int(size * .95), 1, color), x0 + w + size * .3, y)
    return im


def wrap(s, name, size, width):
    L, q = [], ''
    for w in s.split():
        if q and text_w(q + ' ' + w, name, size) > width: L.append(q); q = w
        else: q = (q + ' ' + w).strip()
    return L + [q]


def phrase(im, s, W, y, size, color, t, step, mark=None, accent=RED, width=.8, x=None, ring=True):
    """Words appear one after another; the newest one is still pale. mark gets the accent and a drawn ring."""
    H = im.shape[0]; L = wrap(s, 'geo', size, W * width); i = 0; sp = text_w(' ', 'geo', size)
    for r, q in enumerate(L):
        tw = text_w(q, 'geo', size); cx = (W - tw) / 2 if x is None else x; yy = y + (r - (len(L) - 1) / 2) * size * 1.3
        for w in q.split():
            k = seg(t, i * step, .16); ww = text_w(w, 'geo', size); hot = mark and w.strip('.,?!').lower() == mark.lower()
            if k > 0:
                put(im, text(w, 'geo', size, accent if hot and not ring else color), cx + ww / 2, yy + (1 - out3(k)) * size * .22, alpha=.35 + .65 * k, blur=(1 - k) * 5)
                if hot and ring: put(im, scribble(int(ww * 1.45 + size * .6), int(size * 1.9), accent, round(seg(t, i * step + .12, .3), 2)), cx + ww / 2, yy)
                if hot and not ring:
                    kk = out3(seg(t, i * step + .15, .25)); over_line = curve([(cx, yy + size * .72), (cx + ww * .5 * kk, yy + size * .86), (cx + ww * kk, yy + size * .7)], 20)
                    over(im, strokes(W, H, [over_line], accent, size * .09, True))
            cx += ww + sp; i += 1
    return im


def k_word(im, s, t, W, H, P):
    ws = s['words']; d = s['end'] - s['start']; i = min(len(ws) - 1, int(t / d * len(ws))); u = t - i * d / len(ws); w = ws[i]; dark = s.get('ground', 'light') != 'light'
    c = '#f6f6f8' if dark else '#1b1a20'; sz = min(int(W * .27), fit(w, 'geo', 400, W * .82)); k = out5(u / .2)
    put(im, text(w, 'geo', sz, c), W / 2, H * .47, 1.14 - .14 * k + u * .035, 0, .45 + .55 * k, ghosts=((1 - k) * W * .12, 0, 4) if k < .9 else None)
    rest = [ch for q in ws for ch in q]
    for j, ch in enumerate(rest[:9]):
        a = j * .72 + t * 1.15; r = W * (.37 + .09 * math.sin(j * 2.1)); put(im, text(ch, 'geo', int(W * .046), c), W / 2 + math.cos(a) * r, H * .47 + math.sin(a) * r * .95, 1, math.degrees(a) * .5, .85, blur=1.2 * (j % 3), ghosts=(-math.sin(a) * W * .035, math.cos(a) * W * .035, 3) if j % 2 else None)
    return im


def film(im, W, H, t, names, y):
    cs = ['#fde9c9', '#e6defb', '#d7eedd', '#fbd9d2', '#cfe3fb']; n = 9
    for i in range(n):
        q = (i + t * .55) % n; z = .28 + (q / (n - 1)) ** 1.7 * 1.05; x = W * (-.12 + 1.28 * (q / (n - 1)) ** 1.35); yy = y + H * (.05 * math.sin(q * .75 + .6) - .05 * q / n)
        w = int(W * .36); h = int(w * .92); F = _frame_cell(w, h, cs[int(i) % 5], names[int(i) % len(names)])
        put(im, F, x, yy, z, -5 - 7 * math.cos(q * .75), 1, (4, 26 - 5 * q), blur=max(0, q - 7) * 5, shadow=(0, H * .045, 26, .22))
    return im


@functools.lru_cache(32)
def _frame_cell(w, h, c, name):
    L = round_rect(w, h, 8, '#1b1a22').copy(); m = int(h * .15); L[m:h - m, 5:w - 5] = [*rgb(c), 1]
    for i in range(6):
        x = int(w * (i + .5) / 6); a = int(m * .28)
        for y in (m // 2, h - m // 2): L[y - a:y + a, x - a:x + a] = [.95, .95, .96, 1]
    I = icon(name, max(2, int(h * .5 / 12)), 4); s = np.zeros((h, w, 3), np.float32); put(s, I, w / 2, h / 2); a = np.zeros((h, w, 3), np.float32); J = I.copy(); J[..., :3] = J[..., 3:]; put(a, J, w / 2, h / 2)
    L[..., :3] = L[..., :3] * (1 - a) + s; return L


def k_line(im, s, t, W, H, P):
    dark = s.get('ground', 'light') != 'light'; c = '#f6f6f8' if dark else '#1b1a20'; I = s.get('icons', ['camera', 'phones', 'coin', 'heart']); confetti(im, W, H, t, 26)
    if s.get('film'): film(im, W, H, t, I, H * .40)
    else:
        for i, n in enumerate(I[:6]):
            k = back(seg(t, .12 + i * .09, .4)); a = i / max(1, len(I[:6])) * 6.283 - 1.2; x = W * (.5 + .36 * math.cos(a)); y = H * (.43 + .21 * math.sin(a))
            put(im, icon(n, int(W * .014), int(W * .016)), x, y + math.sin(t * 1.7 + i) * 14, k * (.95 + .3 * rnd(i)), 8 * math.sin(t * 1.1 + i), 1, (12 * math.sin(t + i), 24 * math.cos(t * .9 + i)), shadow=(10, 34, 22, .28))
    phrase(im, s['text'], W, H * (.58 if s.get('film') else .43), int(W * .074), c, t, s.get('step', .17), s.get('mark'), P.get('accent', RED), .74)
    for i, (n, x, y) in enumerate(((I[-1], .02, .13), (I[0], .97, .80))):
        put(im, icon(n, int(W * .034), int(W * .04)), W * x + t * 26 * (1 if i else -1), H * y + math.sin(t + i) * 20, 1.1, -24 + i * 42 + t * 6, 1, (10, 26 - 50 * i), blur=9)
    return confetti(im, W, H, t, 26, True)


def k_say(im, s, t, W, H, P):
    c = '#f6f6f8' if s.get('ground', 'dark') != 'light' else '#1b1a20'; n = s.get('icon', 'talk'); k = back(seg(t, 0, .42)); y = H * .39
    put(im, icon(n, int(W * .036), int(W * .035)), W * .53, y + 10 * math.sin(t * 2), k, -4 + 5 * math.sin(t * 1.4), 1, (8 * math.sin(t * 1.2), -26 + 16 * t), shadow=(0, 60, 40, .5))
    for i, (dx, dy) in enumerate(((-.34, -.15), (.35, -.17), (-.33, .13), (.36, .12), (0, -.24))):
        kk = back(seg(t, .28 + i * .11, .32)); out = seg(t, s['end'] - s['start'] - .45 + i * .05, .16); put(im, icon(n, int(W * .011), int(W * .01)), W * (.5 + dx), y + H * dy + 8 * math.sin(t * 2 + i), kk, 12 * (-1) ** i, 1 - out, (0, 20 * (-1) ** i))
        if 0 < out < 1: whips(im, W, H, out * .3, '#ffffff', W * (.5 + dx), y + H * dy, 6, .04, i, .3)
    return phrase(im, s['text'], W, H * .585, int(W * .078), c, t, s.get('step', .2), s.get('mark'), P.get('accent', RED), .84, ring=False)


def k_beat(im, s, t, W, H, P):
    c = '#f6f6f8' if s.get('ground', 'dark') != 'light' else '#1b1a20'; n = s['icon']; cx, cy = W * .5, H * .36; col = s.get('star', P.get('accent', RED)); k = back(seg(t, 0, .26), 2.4)
    for i in range(22): put(im, round_rect(4, 4, 1, c), rnd(i, 5) * W + t * 12, (rnd(i, 6) * .8 + .08) * H - t * 26, 1, 0, .7 * rnd(i, 7))
    put(im, burst(int(W * .98), col), cx, cy - H * .012, k * (1 + .03 * math.sin(t * 7)), 33 + 24 * (1 - k) + t * 7, blur=(1 - clamp(k)) * 8)
    put(im, icon(n, int(W * .031), int(W * .028)), cx + W * .015, cy + H * .02, k * (1 + t * .03), -9 + 10 * out3(t / .5), 1, (6 * math.sin(t * 2), 24 - 22 * t), shadow=(10, 40, 30, .5), ghosts=((1 - k) * W * .3, 0, 4) if t < .12 else None)
    whips(im, W, H, t, c, cx, cy, 7, .22, int(s['start'] * 7), .42); q = s['text']; sz = min(int(W * .105), fit(q, 'geo', 300, W * .66)); L = (W - text_w(q, 'geo', sz)) / 2
    typed(im, q, int(clamp((t - .05) / (.035 * len(q))) * len(q)), L, H * .555, sz, c, t, True, 'left', True); e = s.get('extra', 'dots'); y = H * .61
    for i in range(24 if e == 'wave' else 6):
        kk = out3(seg(t, .16 + i * (.012 if e == 'wave' else .05), .2))
        if e == 'wave': h = int(6 + W * .05 * abs(math.sin(i * .9 + t * 9)) * math.sin(math.pi * (i + .5) / 24)); put(im, round_rect(5, max(4, h), 2, col), W * .5 + (i - 11.5) * 15, y, kk)
        elif e == 'row': put(im, icon(n, int(W * .0042), 2), W * .5 + (i - 2.5) * W * .068, y, kk)
        else: put(im, round_rect(18, 18, 9, [RED, '#ff8a1e', '#ffc51f', '#2fbf7f', '#33b4f2', '#7b5cf0'][i]), W * .5 + (i - 2.5) * W * .058, y + 9 * math.sin(t * 6 + i), kk)
    return im


@functools.lru_cache(16)
def _cells(name):
    a = pixels(name); y, x = np.nonzero(a[..., 3] > 0); return np.stack([x - a.shape[1] / 2, y - a.shape[0] / 2], 1), a[y, x, :3]


def k_rebuild(im, s, t, W, H, P):
    d = s['end'] - s['start']; A, ca = _cells(s['icon']); B, cb = _cells(s['to']); u = W * .036; cx, cy = W * .5, H * .37; f = 3; n = max(len(A), len(B)) * f * f; k = io3(seg(t, 0, .85)); r = np.random.default_rng(4)
    ia = np.arange(n) // (f * f) % len(A); ib = r.permutation(n) // (f * f) % len(B); sub = np.stack([np.arange(n) % (f * f) % f, np.arange(n) % (f * f) // f], 1) / f - .33
    if k < 1:
        v = r.normal(0, 1, (n, 2)); v /= np.linalg.norm(v, axis=1)[:, None] + 1e-6; R = r.random((n, 1)) ** .5 * W * .30; Q = v * R
        p = (A[ia] + sub) * u * (1 - k) + (B[ib] + sub) * u * k; m = math.sin(math.pi * k) ** .8; p = p * (1 - m) + Q * m; c = np.where((r.random(n) < k)[:, None], cb[ib], ca[ia]); z = np.maximum(3, u / f * (1 - .45 * m * r.random(n))); o = np.argsort(r.random(n))
        for i in o:
            x, y, q = int(cx + p[i, 0]), int(cy + p[i, 1]), int(z[i] + .99)
            if 0 <= x < W - q and 0 <= y < H - q: im[y:y + q, x:x + q] = c[i]
    else:
        q = t - .85; put(im, icon(s['to'], int(u), int(W * .035)), cx, cy, 1 + .05 * math.sin(clamp(q / .25) * math.pi), 0, 1, (4, 24 * math.sin(q * 1.3)), shadow=(0, 60, 40, .35))
        for i, n2 in enumerate(s.get('out', [])): kk = seg(q, .1 + i * .13, .5); put(im, icon(n2, int(W * .012), 8), cx + W * .5 * out3(kk) * (-1) ** i, cy + H * (.08 * math.sin(i * 2) - .1 * kk), .5 + .7 * kk, 200 * kk, 1 if 0 < kk < 1 else 0, ghosts=(W * .05 * (1 - kk), 0, 4))
    return phrase(im, s['text'], W, H * .60, int(W * .085), '#1b1a20' if s.get('ground', 'light') == 'light' else '#f6f6f8', t - .3, .2, s.get('mark'), P.get('accent', RED), .8, ring=False)


def k_ring(im, s, t, W, H, P):
    I = s['icons']; n = len(I); d = s['end'] - s['start']; up = io3(seg(t, d * .45, .5)); c = '#1b1a20' if s.get('ground', 'light') == 'light' else '#f6f6f8'; o = []
    for i in range(n):
        a = i / n * 6.283 + t * 1.5 + .6 * io3(t / d); z = math.sin(a); o.append((z * (1 - up), i, W * (.5 + .37 * math.cos(a)), H * .40 + z * lerp(H * .055, W * .37, up), lerp(.78 + .34 * z, .92, up)))
    for z, i, x, y, q in sorted(o): put(im, icon(I[i], int(W * .0155), int(W * .013)), x, y, q * back(seg(t, i * .03, .3)), 7 * math.sin(i + t), 1, (0, 16 * math.cos(i + t)), blur=max(0, -z) * 2.2, shadow=(6, 34 * (1 - up) + 12, 20, .26))
    return phrase(im, s['text'], W, H * lerp(.60, .40, out5(clamp(up * 1.6 - .6))), int(W * .07), c, t - .15, .16, s.get('mark'), P.get('accent', RED), lerp(.8, .46, up), ring=False)


@functools.lru_cache(8)
def _timeline(w, h, names, part):
    L = round_rect(w, h, 18, '#6f62f2').copy(); m = int(h * .46); r = np.random.default_rng(2); n = len(names); cw = (w - 24) / n
    B = np.zeros((h, w, 3), np.float32); B[:] = L[..., :3]
    for i, q in enumerate(names):
        c = ['#fde9c9', '#e6defb', '#d7eedd', '#fbd9d2'][i % 4]; put(B, round_rect(int(cw - 10), m - 18, 10, c), 12 + cw * (i + .5), 12 + (m - 18) / 2); put(B, icon(q, max(2, int(m * .5 / 12)), 3), 12 + cw * (i + .5), 12 + (m - 18) / 2)
    for x in range(18, w - 18, 7): a = int((h - m) * .36 * (.25 + .75 * abs(math.sin(x * .021)) * r.random() ** .5)); y = m + (h - m) // 2; B[y - a:y + a, x:x + 3] = .97
    L[..., :3] = B * L[..., 3:]; c = w // 2; return L[:, :c] if part == 0 else L[:, c:] if part == 1 else L


def k_strip(im, s, t, W, H, P):
    c = '#1b1a20' if s.get('ground', 'light') == 'light' else '#f6f6f8'; w, h = int(W * .86), int(H * .115); d = s['end'] - s['start']; hit = d * .52; y = H * .41; a = -5; I = tuple(s['icons'])
    if t < hit:
        k = out3(seg(t, 0, .5)); put(im, _timeline(w, h, I, 2), W / 2 - (1 - k) * W * 1.2, y, 1 + t * .02, a, 1, (0, -8), shadow=(10, 44, 30, .3), ghosts=((1 - k) * W * .25, 0, 5) if k < .93 else None)
    else:
        q = out5((t - hit) / .45); f = t - hit
        for p in (0, 1): g = -1 if p == 0 else 1; put(im, _timeline(w, h, I, p), W / 2 + g * (w * .25 + W * .028 * q), y + (W * .055 + f * 12) * q, 1, a + g * 11 * q, 1, (0, -8 * g), shadow=(10, 44, 30, .3))
    k = seg(t, hit - .32, .3)
    if k > 0: put(im, icon('cut', int(W * .0185), int(W * .02)), W * .5 + (1 - out3(k)) * W * .7, y - H * .005, 1 - .06 * math.sin(clamp((t - hit) / .15) * math.pi), 90 + 26 - 20 * out3(k), 1, (0, 10), shadow=(12, 40, 26, .32), sx=1 - .32 * math.sin(math.pi * clamp((t - hit + .12) / .24)))
    whips(im, W, H, t - hit, c, W / 2, y, 7, .2, 3) if t > hit else None
    phrase(im, s['text'], W, H * .275, int(W * .078), c, t - .1, .16, None, RED, .8)
    return phrase(im, s.get('text2', ''), W, H * .55, int(W * .085), c, t - hit, .14, s.get('mark'), P.get('accent', RED), .8, ring=False) if s.get('text2') else im


@functools.lru_cache(4)
def _head(w, h):
    """Drawn head and shoulders in profile, brightness = warmth."""
    p = np.array([(.30, 1.0), (.29, .84), (.36, .73), (.44, .67), (.45, .58), (.37, .50), (.34, .36), (.40, .20), (.55, .12), (.70, .17), (.77, .30), (.765, .37), (.81, .445), (.785, .47), (.79, .50), (.775, .52), (.785, .55), (.76, .585), (.68, .60), (.64, .62), (.65, .69), (.78, .76), (.88, .86), (.90, 1.0)]) * [w, h]
    m = np.zeros((h, w), np.uint8); cv2.fillPoly(m, [np.int32(curve(p, 300))], 255, cv2.LINE_AA); y, x = np.mgrid[0:h, 0:w].astype(np.float32); x /= w; y /= h
    v = .42 + .5 * np.exp(-((x - .7) ** 2 / .012 + (y - .47) ** 2 / .012)) + .35 * np.exp(-((x - .60) ** 2 / .02 + (y - .64) ** 2 / .006)) - .16 * np.exp(-((x - .5) ** 2 / .03 + (y - .24) ** 2 / .018)) + .24 * (clouds(w, h, 3, 5) - .5)
    return v, cv2.GaussianBlur(m, (0, 0), 2).astype(np.float32) / 255


HEAT = [(0, '#12041f'), (.22, '#5a0f4c'), (.42, '#b71a35'), (.6, '#ee4a14'), (.78, '#fb9a14'), (1, '#fff08a')]


def heat(v):
    a = [h[0] for h in HEAT]; c = np.array([rgb(h[1]) for h in HEAT]); return np.stack([np.interp(v, a, c[:, i]) for i in range(3)], -1).astype(np.float32)


def k_heat(im, s, t, W, H, P):
    w, h = int(W * .98), int(H * .52)
    if s.get('image'):
        L = mk.picture(os.path.join(P['_dir'], s['image']), w); m = L[..., 3]; g = (L[..., :3] @ np.array([.3, .59, .11], np.float32)) / np.maximum(m, .02); v = (g - np.percentile(g[m > .5], 3)) / max(.05, np.ptp(np.percentile(g[m > .5], (3, 97)))) * .8 + .15; h = L.shape[0]
    else: v, m = _head(w, h)
    q = v + .10 * np.sin(v * 9 + t * 2.2) + lerp(-.3, .04, out3(t / .7)); C = heat(np.clip(q, 0, 1)); L = np.concatenate([C * m[..., None], m[..., None]], 2); L = np.round(L * 14) / 14 * .35 + L * .65
    put(im, L.astype(np.float32), W * .56, H - h * .5 + 4, 1.04 + t * .02, 2 * math.sin(t * .8), out3(t / .25)); T = [('#ffb01f', .15), ('#ff4a1a', .3), ('#ffffff', .45)]
    for i, (c, a) in enumerate(T):
        k = seg(t, a, .55)
        if 0 < k < 1: p = curve([(W * (.12 + .1 * i), H * (.40 - .05 * i)), (W * (.4 + .1 * i), H * (.31 + .03 * i)), (W * (.82 - .1 * i), H * (.42 - .02 * i))], 60); j = int(k * 44); S = strokes(W, H, [p[j:j + 18]], c, W * .009, True); im += cv2.GaussianBlur(S[..., :3], (0, 0), 22) * 2.2; over(im, S)
    return phrase(im, s['text'], W, H * .24, int(W * .085), '#f6f6f8', t - .1, .2, s.get('mark'), P.get('accent', RED), .84, ring=False)


def k_spell(im, s, t, W, H, P):
    q = s['text']; n = len(q); d = s['end'] - s['start']; st = d * .72 / n; I = s.get('icons', ['heart', 'camera', 'clap', 'reel']); sp = min(W * .8 / n, W * .2); x = lambda i: W / 2 + (i - (n - 1) / 2) * sp; j = min(n, int(t / st)); u = (t - j * st) / st; c = '#1b1a20' if s.get('ground', 'dark') == 'light' else '#f6f6f8'; sz = int(sp * .56)
    for i in range(min(j + (u > .55), n)): put(im, text(q[i], 'geo', sz, c), x(i), H * .45, back(clamp((t - (i + .5) * st) / .15) if i >= j - 1 else 1))
    if j < n: k = io3(clamp(u / .8)); xx = lerp(x(j - 1) if j else -sp, x(j), k); put(im, icon(I[j % len(I)], int(sp * .06), 10), xx, H * .45 - abs(math.sin(k * math.pi)) * H * .04, 1, -200 * (1 - k), 1 - seg(u, .82, .18), ghosts=(sp * .5 * math.sin(math.pi * k), 0, 5) if .1 < k < .9 else None, shadow=(6, 24, 18, .3))
    return im


def k_name(im, s, t, W, H, P):
    c = '#1b1a20' if s.get('ground', 'light') == 'light' else '#f6f6f8'; q = s['text']; sz = min(int(W * .16), fit(q, 'geo', 300, W * .76)); k = out5(t / .35)
    for i, y in enumerate((-.085, .085)): e = out3(seg(t, .05 + i * .06, .4)); put(im, round_rect(int(W * 1.02), 3, 1, P.get('accent', RED)), W / 2 - (1 - e) * W * (1 if i else -1), H * (.45 + y), 1, 0, 1 - seg(t, .7, .3))
    put(im, text(q, 'geo', sz, c), W / 2, H * .45, 1.2 - .2 * k, 0, k, ghosts=(0, (1 - k) * H * .08, 5) if k < .93 else None)
    if s.get('icon'): put(im, icon(s['icon'], int(W * .010), 8), min(W * .9, W / 2 + text_w(q, 'geo', sz) / 2 + W * .05), H * .45 - sz * .72, back(seg(t, .4, .3)), 12)
    return put(im, text(s.get('sub', ''), 'light', int(W * .04), c), W / 2, H * .525, 1, 0, .7 * seg(t, .5, .3)) if s.get('sub') else im


KINDS = {k[2:]: v for k, v in list(globals().items()) if k.startswith('k_')}
G0 = {'say': 'dark', 'beat': 'dark', 'heat': 'dark', 'spell': 'dark'}


def shot(P, i, t, W, H):
    s = P['shots'][i]; u = t - s['start']; g = s.get('ground', G0.get(s['kind'], 'light')); im = bg(W, H, g, t)
    return drift(KINDS[s['kind']](im, dict(s, ground=g), u, W, H, P), u, s['end'] - s['start'], i, P.get('drift', .03))


def draw(P, t, W, H):
    S = P['shots']; i = max([j for j, s in enumerate(S) if t >= s['start'] - 1e-6] or [0]); s = S[i]; u = t - s['start']; im = shot(P, i, t, W, H); e = s.get('enter', 'cut'); left = s['end'] - t; nx = S[i + 1].get('enter', 'cut') if i + 1 < len(S) else None
    if e == 'light' and u < .42 and i:
        o = shot(P, i - 1, s['start'] - .01, W, H); r = io3(u / .42); D = mk._radial(W, H, -.25 + 0 * r, .4, 1.); m = np.clip((r * 3.1 - D) / .5, 0, 1)[..., None]; im = o * (1 - m) + im * m
    if e == 'whip' and u < .2: im = smear(im, (1 - out3(u / .2)) * W * .22)
    if nx == 'whip' and left < .12: im = smear(im, (1 - left / .12) * W * .22)
    if e == 'flash' and u < .13: im = mix_to(im, P.get('accent', RED), (1 - u / .13) * .85)
    return grain(im, .012, int(t * 24))


def mix_to(im, c, k): return im * (1 - k) + rgb(c) * k


def words_of(s): return sum(len(str(s.get(k, '')).split()) for k in ('text', 'text2')) + len(s.get('words', []))


def check(P):
    F = base_check(P, list(KINDS), words_of); S = P.get('shots') or []
    for i, s in enumerate(S):
        n = f"shot {i + 1} ({s.get('kind')})"
        for q in [s.get('icon'), s.get('to'), *s.get('icons', []), *s.get('out', [])]:
            if q and q not in ICONS and not os.path.exists(os.path.join(P.get('_dir', '.'), q)): F.append(('FAIL', n, f'no icon or file called {q}'))
        need = {'word': ['words'], 'line': ['text'], 'say': ['text'], 'beat': ['text', 'icon'], 'rebuild': ['icon', 'to', 'text'], 'ring': ['icons', 'text'], 'strip': ['icons', 'text'], 'heat': ['text'], 'spell': ['text'], 'name': ['text']}.get(s.get('kind'), [])
        F += [('FAIL', n, f'needs {q}') for q in need if not s.get(q)]
    g = [s.get('ground', G0.get(s.get('kind'), 'light')) for s in S]; dark = sum(x == 'dark' for x in g)
    if len(S) > 3 and not 0 < dark < len(S): F.append(('WARN', 'grounds', 'the style swaps between light and dark ground. Use both'))
    if S and S[0].get('kind') not in ('word', 'line'): F.append(('WARN', 'shot 1', 'the measured reels open with a question on light grey (kind word or line)'))
    if sum(s.get('enter') == 'flash' for s in S) > 3: F.append(('WARN', 'flash', 'more than 3 colour flashes in one film'))
    return F


if __name__ == '__main__':
    sys.exit(run_cli(__doc__, draw, check))
