"""Synthwave lyric edit from a JSON plan: record player, sunset, neon drive, glowing silhouette, comic page. Always moving, a new picture on every phrase.

Commands: check plan.json | sheet plan.json out.png [--at 0,1,2 | --n 16] | render plan.json out.mp4 --ffmpeg PATH [--jobs 8]
Shot kinds: deck    record player in orange light (frames folder from synth_3d.py --view deck, or drawn), title typed in chrome, covers[] row
            sunset  close on a glowing sign, then the camera pulls back and finds two friends at a car
            drive   neon hotels slide past, palms wipe the picture, then only the neon outlines stay; text typed small
            phone   phone in a dark car with bokeh, text typed small
            glass   cocktail glass (frames from synth_3d.py --view glass, or drawn), words[] as chunky 3D letters, block tear at the end
            shape   silhouette filled with an orange to blue gradient on black
            ring    neon ring badge, props, words[] as 3D letters
            comic   gradient bar wipes to a halftone comic page, bubble
            clip    a clip of the owner's game (frames folder from game_look.py) in a look: grade, duo, poster, wire, panels (three clips), window; title, text, hud
            phone, ring and comic also take the game: screen = a frames folder (comic: a list of up to 5)
Plan: colors (five, light to dark: the game's palette, see game_look.py study), credits (needed as soon as a clip is shown),
      size, fps, bpm, stars (0 to 6, false for no star row), leak (0 to 1, coloured light that crosses the picture), focus (false turns the focus pulls off), figure (own cut-out picture for shape and ring; left out = a drawn one).
Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read. Write your own words, or lines you have the rights to.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, sys
import cv2
import numpy as np
from motionkit import *
import motionkit as mk

HOT = ['#ffd24a', '#ff8a1f', '#ff3f7a', '#b02cff', '#2747ff']


def grad(h, w, stops=HOT): return vertical(w, h, [(i / (len(stops) - 1), c) for i, c in enumerate(stops)])


def half(im, k, step=13, c='#2a0b1e', corners=True):
    """Halftone dots that grow toward the corners."""
    H, W = im.shape[:2]; y, x = np.mgrid[0:H, 0:W].astype(np.float32); u, v = (x + y) / 1.414, (x - y) / 1.414; d = np.hypot(u % step - step / 2, v % step - step / 2); r = np.clip(np.hypot(x / W - .5, y / H - .5) * 1.7 - .55, 0, 1) if corners else 1; m = np.clip(r * step * .62 * k - d + .5, 0, 1)[..., None]; return im * (1 - m * .7) + rgb(c) * m * .7


@functools.lru_cache(64)
def chrome(s, size, a=0.):
    """Title letters: sky to sun gradient with a dark horizon, light edge, dark outline."""
    T = text(s, 'black', size, '#ffffff', pad=.3, track=size * .03); m = T[..., 3]; h, w = m.shape; g = vertical(w, h, [(0, '#8fe9ff'), (.36, '#3a63d8'), (.50, '#1c1030'), (.52, '#ff5a3a'), (.70, '#ffb04a'), (1, '#fff0c8')]); sh = np.clip(m - np.roll(m, (max(1, size // 40), max(1, size // 40)), (0, 1)), 0, 1)[..., None]; out = cv2.dilate(m, np.ones((max(3, size // 14),) * 2)); L = np.zeros((h, w, 4), np.float32); L[..., 3] = np.maximum(m, out); L[..., :3] = rgb('#1a0710') * (out - np.minimum(m, out))[..., None] + g * m[..., None] + sh * .5; return np.clip(L, 0, 1)


@functools.lru_cache(64)
def chunky(s, size, face='#ff7a5c', side='#7a1f3a', depth=.26):
    """Solid 3D word: stacked slices, lit face with a soft gradient."""
    T = text(s, 'black', size, '#ffffff', pad=.2); h, w = T.shape[:2]; o = int(size * depth); L = np.zeros((h + o, w + o, 4), np.float32)
    for i in range(o, 0, -1): c = rgb(mix(side, '#1a0612', i / o)); v = L[i:i + h, i:i + w]; a = T[..., 3:]; v *= 1 - a; v += np.concatenate([c * a, a], 2)
    a = T[..., 3:]; g = vertical(w, h, [(0, mix(face, '#ffffff', .45)), (.5, face), (1, mix(face, '#5a1030', .35))]); e = np.clip(a - np.roll(a, (3, 3), (0, 1)), 0, 1); v = L[:h, :w]; v *= 1 - a; v += np.concatenate([np.clip(g * a + e * .5, 0, 1), a], 2); return L


UI = []  # captions and stars wait here: they are drawn last, sharp and still, while the camera moves under them


def typed(im, *a): UI.append((_typed, a)); return im
def stars(im, n, *a):
    if n is not False: UI.append((_stars, (n, *a)))                       # false: no star row, for games that have none
    return im


def _typed(im, s, t, W, y, size, rate=16):
    """Small caption; the newest letter is magenta."""
    n = int(clamp(t * rate / max(1, len(s))) * len(s)); size = min(size, fit(s, 'black', 200, W * .72)); w = text_w(s, 'black', size, 2); x = W / 2 - w / 2
    for i, c in enumerate(s[:n]): cw = text_w(c, 'black', size) + 2; new = i == n - 1 and n < len(s); c != ' ' and put(im, text(c, 'black', size, '#ff3fc0' if new else '#ffffff'), x + cw / 2, y, 1, 0, 1, shadow=(0, 3, 6, .6)); x += cw
    return im


def tear(im, k, seed):
    """Block tear: strips jump sideways and small bright blocks appear."""
    if k <= 0: return im
    H, W = im.shape[:2]; r = np.random.default_rng(seed); o = im.copy()
    for _ in range(int(26 * k)): y = r.integers(0, H - 60); h = r.integers(8, 60); x = r.integers(0, W // 2); w = r.integers(W // 6, W // 2); o[y:y + h, x:x + w] = np.roll(im[y:y + h], int(r.normal(0, W * .18 * k)), 1)[:, x:x + w]
    for _ in range(int(14 * k)): y, x = r.integers(0, H - 20), r.integers(0, W - 200); cv2.rectangle(o, (int(x), int(y)), (int(x + r.integers(40, 200)), int(y + 14)), tuple(map(float, rgb(['#1fd6e6', '#ff8a1f', '#2747ff', '#ff3f7a'][r.integers(0, 4)]))), -1)
    return o


def bloom(im, k=.5, streak=.5):
    """Bright parts spill light, with a wide flat streak like an anamorphic lens."""
    H, W = im.shape[:2]; q = cv2.resize(im, (W // 4, H // 4), interpolation=cv2.INTER_AREA); b = np.clip(q - .78, 0, .8); g = cv2.GaussianBlur(b, (0, 0), W * .012) * k * 1.6
    if streak: g += cv2.GaussianBlur(b, (0, 0), W * .07, sigmaY=W * .0012) * streak * 1.5 * rgb('#ffd9f0')
    return im + cv2.resize(g, (W, H))


@functools.lru_cache(8)
def _leak(w, h, c): y, x = np.mgrid[0:h, 0:w * 3].astype(np.float32); return np.exp(-((x / w - 1.5 + (y / h - .5) * .35) / .34) ** 2)[..., None] * (.55 + .45 * np.cos((y / h - .35) * 2.4))[..., None] * rgb(c)


def leak(im, u, i, k):
    """A soft wash of coloured light that crosses the picture once per shot."""
    H, W = im.shape[:2]; w, h = W // 12, H // 12; G = _leak(w, h, ('#ff5a7a', '#2fb8e0', '#ff9a3a', '#b04cff')[i % 4]); x = int((u if i % 2 else 1 - u) * w * 2); return 1 - (1 - np.clip(im, 0, 1.2)) * (1 - np.clip(cv2.resize(G[:, x:x + w], (W, H), interpolation=cv2.INTER_CUBIC) * k, 0, 1))


def soft(im, s):
    """Out of focus."""
    if s < 1: return im
    H, W = im.shape[:2]; q = cv2.GaussianBlur(cv2.resize(im, (W // 4, H // 4), interpolation=cv2.INTER_AREA), (0, 0), max(.3, s / 4)); return cv2.resize(q, (W, H), interpolation=cv2.INTER_LINEAR)


@functools.lru_cache(4)
def _frames(d): return tuple(sorted(f for f in os.listdir(d) if f.lower().endswith(('.png', '.jpg'))))


def shown(P, s, t, W, H):
    d = os.path.join(P.get('_dir', '.'), s['frames']); N = _frames(d); L = mk.picture(os.path.join(d, N[min(len(N) - 1, int(t / (s['end'] - s['start']) * len(N)))]))[..., :3]; k = max(W / L.shape[1], H / L.shape[0]); L = cv2.resize(L, (int(round(L.shape[1] * k)), int(round(L.shape[0] * k))), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC); y, x = (L.shape[0] - H) // 2, (L.shape[1] - W) // 2; return L[y:y + H, x:x + W]


@functools.lru_cache(4)
def disc(s): y, x = np.mgrid[0:s, 0:s].astype(np.float32) / s * 2 - 1; r = np.hypot(x, y); a = np.arctan2(y, x); v = .05 + .03 * np.sin(r * 240) + .22 * np.abs(np.cos(a - .6)) ** 16 * (r > .36); c = np.repeat(v[..., None], 3, 2) * rgb('#ffd9c4'); c[r < .34] = rgb('#e9d2b8'); c[(r < .24) & (r > .20)] = rgb('#d9512c'); c[r < .035] = .02; m = np.clip((1 - r) * s / 2.5, 0, 1)[..., None]; return np.concatenate([c * m, m], 2).astype(np.float32)


@functools.lru_cache(16)
def cover(i, s):
    c = [('#ff3f7a', '#ffd24a'), ('#1fb8c9', '#fff0c8'), ('#ff8a1f', '#2a0b4a'), ('#6a2cff', '#ff9ad0'), ('#ffd24a', '#c9202b')][i % 5]; L = np.ones((s, s, 4), np.float32); B = ground(s, s, c[0], mix(c[0], '#1a0612', .5))
    if i % 3 == 0: [cv2.rectangle(B, (0, int(s * (.52 + .09 * q))), (s, int(s * (.55 + .09 * q))), tuple(map(float, rgb(c[1]))), -1) for q in range(5)]; cv2.circle(B, (s // 2, int(s * .42)), int(s * .24), tuple(map(float, rgb(c[1]))), -1, cv2.LINE_AA)
    if i % 3 == 1: [cv2.line(B, (int(s * (.1 + .2 * q)), int(s * .95)), (int(s * (.3 + .2 * q)), int(s * .1)), tuple(map(float, rgb(c[1]))), max(3, s // 14), cv2.LINE_AA) for q in range(4)]
    if i % 3 == 2: cv2.fillPoly(B, [np.int32(np.array([(.5, .12), (.88, .84), (.12, .84)]) * s)], tuple(map(float, rgb(c[1]))), cv2.LINE_AA)
    L[..., :3] = B; return L


def k_deck(im, s, t, W, H, P):
    d = s['end'] - s['start']; u = min(W, H)
    if s.get('frames'): im[:] = shown(P, s, t, W, H)
    else:
        im[:] = ground(W, H, '#d8794e', '#1c0b0e', .55, .55, .9, 1.3); cy = H * .56; k = io3(t / d); rx = lerp(62, 12, k); q = u * .74
        for i in range(12, -1, -1): put(im, round_rect(q * 1.15, q, 40, mix('#c4583c', '#2a0d10', .75 if i else 0)), W / 2, cy + i * u * .011, 1, 0, 1, (rx, 8 * math.sin(t)), shadow=(0, 60, 50, .5) if i == 12 else None)
        put(im, round_rect(q * .92, q * .92, q * .46, '#3a1512'), W / 2 - q * .06, cy - 4, 1, 0, 1, (rx, 8 * math.sin(t))); f = io3(seg(t, .1, .7)); R = disc(int(q * .86)); put(im, R, W / 2 - q * .06, cy - 10 - (1 - f) * H * .22, 1 + .1 * (1 - f), t * 200, 1, (rx, 8 * math.sin(t)), shadow=(0, 20 + 80 * (1 - f), 24, .5)); L = strokes(W, H, [curve([(W / 2 + q * .48, cy - q * .34 * math.cos(math.radians(rx))), (W / 2 + q * .46, cy + q * .10), (W / 2 + q * .20, cy + q * .16)], 40)], '#f0d2b8', 14); over(im, L)
    im[:] = half(im, 1.0); A = int(s.get('covers', 0)); w = u * .13
    if A and t > d * .35: [put(im, cover(i, int(w)), W / 2 + (i - (A - 1) / 2) * w * 1.18 - (t - d * .6) * 40, H * .17, back(seg(t, d * .35 + i * .06, .25)) * (1.12 if i == A // 2 else 1), 0, 1, shadow=(0, 8, 12, .5)) for i in range(A)]
    if s.get('text'):
        q = s['text'].split('\n') if '\n' in s['text'] else [s['text']]; n = int(t * 14); z = min(int(u * .17), min(fit(l, 'black', 400, W * .84) for l in q))
        for i, l in enumerate(q): m = l[:max(0, n)]; n -= len(l); m.strip() and put(im, chrome(m, z), W / 2 - text_w(l, 'black', z) / 2 + text_w(m, 'black', z) / 2, H * .29 + i * z * 1.05, 1, -2)
    return im


def palm(im, x, y, h, t, c='#0b0612', blur=0, seed=0):
    H, W = im.shape[:2]; L = np.zeros((H, W, 4), np.float32); a = .10 * math.sin(t * 1.3 + seed); p = curve([(x, y), (x + h * .04, y - h * .5), (x + h * (.10 + a * .3), y - h)], 30); cc = (*map(float, rgb(c)), 1.)
    for i in range(29): cv2.line(L, tuple(np.int32(p[i])), tuple(np.int32(p[i + 1])), cc, max(2, int(h * (.045 - .020 * i / 29))), cv2.LINE_AA)
    for k in range(9):  # each frond: an arched spine with filled leaflets that hang from it and get shorter to the tip
        g = -math.pi * (-.06 + .14 * k) + .07 * math.sin(t * 2 + k + seed); l = h * (.44 + .10 * rnd(k, seed)); sx = math.cos(g); q = curve([p[-1], p[-1] + [sx * l * .52, math.sin(g) * l * .50 - l * .12], p[-1] + [sx * l * .98, math.sin(g) * l * .62 + l * .40]], 40)
        for i in range(4, 39, 3):
            v = q[i] - q[i - 1]; v = v / (np.linalg.norm(v) + 1e-6); w = l * .30 * math.sin(math.pi * min(1, (i / 39) ** .8 * .9 + .1)) + h * .012; e = q[min(i + 2, 39)]
            for sd in (-1, 1): m = np.array([-sd * v[1], sd * v[0]]); tip = q[i] + (v * .75 + m * (.62 if m[1] > 0 else .30)) * w + [0, w * .16]; cv2.fillPoly(L, [np.int32([q[i - 1] - v * h * .004, e, tip])], cc, cv2.LINE_AA)
        cv2.polylines(L, [np.int32(q)], False, cc, max(2, int(h * .012)), cv2.LINE_AA)
    return over(im, cv2.GaussianBlur(L, (0, 0), blur) if blur else L)


def car(s, body='#c9502a', night=False):
    """Low coupe from the side, own design."""
    w, h = int(s), int(s * .36); L = np.zeros((h, w, 4), np.float32); q = lambda p: np.int32(np.array(p) * [w, h] * 16); c = lambda a, k=1.: (*map(float, np.clip(rgb(a) * k, 0, 1)), 1.); b = curve([(.02, .62), (.05, .46), (.22, .40), (.33, .36), (.45, .10), (.68, .10), (.84, .37), (.97, .42), (.985, .70), (.95, .80), (.05, .80), (.02, .62)], 200); cv2.fillPoly(L, [q(b)], c(body), cv2.LINE_AA, 4); cv2.fillPoly(L, [q([(.02, .60), (.985, .58), (.985, .70), (.95, .80), (.05, .80), (.02, .70)])], c(body, .55), cv2.LINE_AA, 4); cv2.fillPoly(L, [q([(.36, .36), (.465, .15), (.56, .15), (.56, .37)])], c('#132236'), cv2.LINE_AA, 4); cv2.fillPoly(L, [q([(.58, .15), (.67, .15), (.79, .37), (.58, .37)])], c('#132236'), cv2.LINE_AA, 4); cv2.line(L, (int(.05 * w), int(.50 * h)), (int(.97 * w), int(.47 * h)), c('#ffc48a'), max(2, w // 160), cv2.LINE_AA)
    for x in (.21, .79): cv2.circle(L, (int(x * w), int(.78 * h)), int(.20 * h), c('#0a080c'), -1, cv2.LINE_AA); cv2.circle(L, (int(x * w), int(.78 * h)), int(.11 * h), c('#c9b8a8'), -1, cv2.LINE_AA); cv2.circle(L, (int(x * w), int(.78 * h)), int(.05 * h), c('#40302c'), -1, cv2.LINE_AA)
    cv2.ellipse(L, (int(.045 * w), int(.56 * h)), (int(.018 * w), int(.05 * h)), 0, 0, 360, c('#fff2c0'), -1, cv2.LINE_AA); cv2.rectangle(L, (int(.965 * w), int(.50 * h)), (int(.985 * w), int(.60 * h)), c('#ff2a3a'), -1)
    for x in (.21, .79): [cv2.line(L, (int(x * w), int(.78 * h)), (int(x * w + math.cos(a * 1.257) * .10 * h), int(.78 * h + math.sin(a * 1.257) * .10 * h)), c('#54423e'), max(2, w // 220), cv2.LINE_AA) for a in range(5)]
    cv2.fillPoly(L, [q([(.47, .17), (.51, .17), (.44, .35), (.39, .35)])], c('#3d6076'), cv2.LINE_AA, 4); y = np.mgrid[0:h, 0:w][0].astype(np.float32) / h; L[..., :3] *= np.interp(y, [.08, .40, .46, .58, .80], [1.1, 1.35, 1.1, .85, .55])[..., None]; return np.clip(L, 0, 1).astype(np.float32)


@functools.lru_cache(4)
def _sky(W, H): im = vertical(W, H, [(0, '#0d5a8c'), (.16, '#3a9fbc'), (.32, '#a566b4'), (.46, '#f0708a'), (.60, '#ffa24e'), (1, '#ffc877')]); n = clouds(W, H, 6, 2, 5); m = np.clip((n - .5) * 4, 0, 1)[..., None] * np.clip(1.2 - np.mgrid[0:H, 0:W][0] / H * 1.6, 0, 1)[..., None]; return (im * (1 - m * .42) + rgb('#e86aa8') * m * .42).astype(np.float32)


def skyline(im, y, W, H, c, seed, hmax, off=0.):
    x = -off % (W * .2) - W * .2; i = int(off // (W * .2))
    while x < W: w = W * (.07 + .07 * rnd(i, seed)); h = hmax * (.35 + .65 * rnd(i, seed + 3)); cv2.rectangle(im, (int(x), int(y - h)), (int(x + w), int(y)), tuple(map(float, rgb(c))), -1); [cv2.rectangle(im, (int(x + 8 + a * w / 4), int(y - h + 12 + b * 26)), (int(x + 16 + a * w / 4), int(y - h + 24 + b * 26)), tuple(map(float, rgb('#ffcf7a'))), -1) for a in range(3) for b in range(int(h / 30)) if rnd(i * 7 + a, b + seed) > .62]; x += w + 4; i += 1
    return im


@functools.lru_cache(4)
def people(s):
    """Two friends behind the car from the waist up, own drawing, lit from the sun side."""
    L = np.zeros((s, s, 4), np.float32); c = lambda a: (*map(float, rgb(a)), 1.); P = lambda x, k, pts, col: cv2.fillPoly(L, [np.int32((np.array(pts) * [k, 1] + [x, 0]) * s * 16)], c(col), cv2.LINE_AA, 4)
    half_ = [(.034, .26), (.040, .345), (.10, .375), (.150, .41), (.172, .50), (.178, .64), (.150, .74), (.128, .70), (.122, .58), (.112, .74), (.125, 1.02)]
    for x, k, skin, top, hair in ((.60, 1., '#5a2634', '#2a1a3c', 0), (.36, .84, '#6a2c38', '#5a2358', 1)):
        if hair: P(x, 1, curve([(-.085, .22), (-.075, .11), (0, .075), (.075, .11), (.088, .22), (.105, .34), (.120, .47), (.060, .50), (-.060, .50), (-.120, .46), (-.100, .34), (-.085, .22)], 90), '#1a0a20')
        P(x, k, half_ + [(-a, b) for a, b in half_[::-1]], top); P(x, 1, [(-.032, .24), (.032, .24), (.040, .35), (0, .40), (-.040, .35)], skin); cv2.ellipse(L, (int(x * s), int(.205 * s)), (int(.056 * s), int(.078 * s)), 0, 0, 360, c(skin), -1, cv2.LINE_AA)
        P(x, 1, curve([(-.062, .21), (-.066, .13), (0, .098), (.066, .13), (.062, .20), (.040, .155), (-.030, .150), (-.062, .21)], 60), '#1a0a20')
        if hair: P(x, 1, curve([(-.066, .15), (-.030, .14), (-.052, .24), (-.060, .40), (-.105, .44), (-.092, .28), (-.066, .15)], 50), '#1a0a20')
    P(.60, 1, curve([(-.12, .40), (-.24, .395), (-.37, .43), (-.38, .475), (-.25, .455), (-.12, .48), (-.12, .40)], 60), '#2a1a3c')  # his arm on her shoulders
    a = L[..., 3]; e = np.clip(a - np.roll(a, (int(s * .010), -int(s * .014)), (0, 1)), 0, 1); e = cv2.GaussianBlur(e, (0, 0), s * .003)[..., None] * a[..., None]; L[..., :3] += e * rgb('#ffae78') * .95; y = np.mgrid[0:s, 0:s][0][..., None].astype(np.float32) / s; L[..., :3] *= 1.15 - .55 * y; return np.clip(L, 0, 1)


def k_sunset(im, s, t, W, H, P):
    """Starts close on the glowing title with the friends out of focus, then the camera pulls back and finds them."""
    d = s['end'] - s['start']; u = min(W, H); e = io3(seg(t, d * .10, d * .52)); im[:] = _sky(W, H); hz = int(H * .63); g = np.exp(-(np.hypot(*np.meshgrid(np.arange(W) - W * .72, np.arange(H) - H * .50)) / (u * .42)) ** 2)[..., None].astype(np.float32); im += g * rgb('#ff9a5a') * .45; put(im, disc_flat(int(u * .30)), W * .72, H * .50); skyline(im, hz, W, H, '#4a2350', 2, H * .12, t * 14); skyline(im, hz, W, H, '#25122f', 9, H * .07, t * 40); im[hz:] = vertical(W, H - hz, [(0, '#3a1c33'), (.3, '#170b18'), (1, '#0b0610')]); [cv2.line(im, (0, int(hz + (H - hz) * q)), (W, int(hz + (H - hz) * q)), (.35, .16, .28), 2) for q in (.10, .22)]
    palm(im, W * .06 - t * 8, H * .64, H * .20, t, '#2a1432', seed=7); palm(im, W * .93 + t * 6, H * .645, H * .24, t, '#2a1432', seed=3)
    if s.get('text'): G = np.zeros((H, W, 3), np.float32); z = min(int(u * .20), fit(s['text'], 'black', 500, W * .56)); fl = clamp(.55 + t * 2.2); put(G, text(s['text'], 'black', z, '#ffe9b0'), W * .5, H * .285, 1, 0, fl); im *= 1 - np.clip(cv2.GaussianBlur(G, (0, 0), 40).max(2, keepdims=True) * .9, 0, .55); im += cv2.GaussianBlur(G, (0, 0), 30) * .9 * rgb('#ff7a3a') + cv2.GaussianBlur(G, (0, 0), 7) * .35 * rgb('#ff9a5a'); m = np.clip(G.max(2, keepdims=True), 0, 1); im[:] = im * (1 - m) + G
    im[:] = soft(zoom(im, 1.42 - .40 * e - .02 * t / d, .5, .27), u * .006 * io3(seg(t, d * .45, d * .3))); C = np.zeros_like(im); A = np.zeros_like(im); cx = W * .50 - t * 10; cyy = H * .715
    for T, c in ((C, None), (A, '#ffffff')):  # colour, then the same shapes in white as the mask
        q = lambda L: L if c is None else np.repeat(L[..., 3:], 4, 2)
        put(T, q(people(int(u * .66))), cx + u * .06, cyy - u * .30); put(T, q(car(u * .88, '#c94f2e')), cx, cyy); palm(T, W * -.13, H * .80, H * .40, t, c or '#0b0612', seed=1); palm(T, W * 1.02, H * .79, H * .40, t, c or '#0b0612', seed=4)
    k = 1.75 - .73 * e; b = u * .022 * (1 - io3(seg(t, d * .30, d * .30))); C = soft(zoom(C, k, .5, .30, border=cv2.BORDER_CONSTANT), b); A = np.clip(soft(zoom(A, k, .5, .30, border=cv2.BORDER_CONSTANT), b), 0, 1); im[:] = im * (1 - A) + C
    B = np.zeros((H, W, 3), np.float32); hx, hy = W * .5 + (cx - u * .40 - W * .5) * k, H * .30 + (cyy + u * .01 - H * .30) * k; cv2.fillPoly(B, [np.int32([(hx, hy), (hx - u * .8, hy + u * .16), (hx - u * .8, hy - u * .05)])], tuple(map(float, rgb('#ffe2a0')))); cv2.circle(B, (int(hx), int(hy)), int(u * .03), (1.6, 1.4, 1.), -1); im += cv2.GaussianBlur(B, (0, 0), 24) * .6; im[:] = bloom(half(im, .35, c='#3a1040'), .5, .35)
    return typed(im, s['line'], t - .4, W, H * .84, int(u * .058)) if s.get('line') else im


@functools.lru_cache(4)
def disc_flat(s): y, x = np.mgrid[0:s, 0:s].astype(np.float32) - s / 2; r = np.hypot(x, y); m = np.clip(s / 2 - r, 0, 1); m *= np.where((y > 0) & ((y / s * 14) % 1 < .32 * (y / s * 2)), 0, 1); c = vertical(s, s, [(0, '#fff2b0'), (1, '#ff5a8a')]); return np.concatenate([c * m[..., None], m[..., None]], 2).astype(np.float32)


def _stars(im, n, W, H, t, u):
    for i in range(6): p = np.array([(math.cos(a * .628 - 1.571) * (1 if a % 2 == 0 else .45), math.sin(a * .628 - 1.571) * (1 if a % 2 == 0 else .45)) for a in range(10)]) * u * .022 + [W * .87 - (5 - i) * u * .052, H * .11]; c = tuple(map(float, rgb('#1fe0d0'))); cv2.fillPoly(im, [np.int32(p * 16)], c, cv2.LINE_AA, 4) if i < n and (t > .3 + i * .05) else cv2.polylines(im, [np.int32(p * 16)], True, c, 2, cv2.LINE_AA, 4)
    return im


@functools.lru_cache(4)
def _strip(W, H):
    w = W * 3; im = vertical(w, H, [(0, '#2a1a6a'), (.35, '#a02a9a'), (.56, '#ff5a5a'), (1, '#0a0610')]); r = np.random.default_rng(6); x = 0; base = int(H * .60); G = np.zeros((H, w, 3), np.float32)
    while x < w:
        b = int(W * (.30 + .35 * r.random())); h = int(H * (.16 + .20 * r.random())); c = [('#ffb84a', '#fff0c0'), ('#ff4f9a', '#ffd0e6'), ('#28c6e0', '#d8fbff'), ('#ff7a2a', '#ffe0b0')][r.integers(0, 4)]; y0 = base - h; cv2.rectangle(im, (x, y0), (x + b, base), tuple(map(float, rgb(mix(c[0], '#3a1030', .55)))), -1); n = r.integers(3, 6)
        for i in range(n): y = y0 + int(h * (i + .3) / n); cv2.rectangle(G, (x + 14, y), (x + b - 14, y + 7), tuple(map(float, rgb(c[1]))), -1); [cv2.rectangle(im, (x + 24 + j * 58, y + 18), (x + 58 + j * 58, y + int(h / n * .7)), tuple(map(float, rgb('#ffd98a' if r.random() > .4 else '#40204a'))), -1) for j in range(max(1, (b - 40) // 58))]
        m = x + b // 2; cv2.rectangle(G, (m - 16, y0 - int(h * .3)), (m + 16, y0 + int(h * .5)), tuple(map(float, rgb(c[0]))), -1); x += b + int(W * .10 * r.random()) + 12
    im = im + cv2.GaussianBlur(G, (0, 0), 26) * 1.5 + cv2.GaussianBlur(G, (0, 0), 6) + G; road = im[base - (H - base) // 1:base][::-1] if H - base <= base else None; k = H - base; ref = cv2.GaussianBlur(np.clip(im[base - k:base][::-1], 0, 1.2), (0, 0), 14, sigmaY=30) * .26; im[base:] = ref + rgb('#07050b'); return im.astype(np.float32)


@functools.lru_cache(4)
def _wire(W, H):
    """The same street with the lights off: only the neon outlines are left."""
    S = np.clip(_strip(W, H), 0, 1); base = int(H * .60); g = (cv2.GaussianBlur(S, (0, 0), 2).max(2) * 255).astype(np.uint8); e = cv2.dilate(cv2.Canny(g, 40, 110), np.ones((3, 3))).astype(np.float32)[..., None] / 255; e[base:] = 0; w = S.shape[1]; c = np.stack([np.interp(np.arange(w) % W, [0, W * .33, W * .66, W], [v[k] for v in (rgb('#ff4fb0'), rgb('#4f7bff'), rgb('#ff5a6a'), rgb('#ff4fb0'))]) for k in range(3)], 1)[None].astype(np.float32); G = e * c; o = rgb('#0a0612') + G * .8 + cv2.GaussianBlur(G, (0, 0), 9) * .9; o[base:] += cv2.GaussianBlur(o[base - (H - base):base][::-1], (0, 0), 12, sigmaY=30) * .35; return o.astype(np.float32)


def k_drive(im, s, t, W, H, P):
    d = s['end'] - s['start']; u = min(W, H); S = _strip(W, H); o = int((W * .3 + t * W * .62) % (S.shape[1] - W)); dark = io3(seg(t, d * .60, .22)); im[:] = bloom(smear(np.clip(S[:, o:o + W], 0, 1.4), 10), .8, .8) * (1 - dark) + (_wire(W, H)[:, o:o + W] * dark if dark else 0); C = car(u * .56, '#a02a30'); C = np.concatenate([C[..., :3] * (1 - .6 * dark), C[..., 3:]], 2); put(im, C, W * .56 + 14 * math.sin(t * 2), H * .60, 1, 0, 1, shadow=(0, 10, 20, .8)); B = np.zeros((H, W, 3), np.float32); cv2.fillPoly(B, [np.int32([(W * .56 - u * .27, H * .605), (W * .56 - u * .9, H * .64), (W * .56 - u * .9, H * .585)])], (1., .85, .55)); im += cv2.GaussianBlur(B, (0, 0), 22) * .55
    for i in range(3): x = W * (1.5 - ((t * 1.15 + i * .62) % 1.9)); palm(im, x, H * .84, H * .62, t, '#050308', 7, i)
    stars(im, P.get('stars', 4), W, H, t, u); return typed(im, s['text'], t - .15, W, H * .78, int(u * .062))


@functools.lru_cache(4)
def bokeh(W, H, seed=1):
    G = np.zeros((H, W, 3), np.float32); r = np.random.default_rng(seed)
    for i in range(46): c = rgb(['#ff8a3a', '#18c4d8', '#ff4f8a', '#ffd08a', '#2f6fff'][r.integers(0, 5)]); q = int(min(W, H) * (.02 + .06 * r.random())); L = np.zeros((H, W), np.float32); p = (int(W * r.random()), int(H * (.10 + .50 * r.random()))); cv2.circle(L, p, q, .55, -1, cv2.LINE_AA); cv2.circle(L, p, q, 1., 3, cv2.LINE_AA); G += L[..., None] * c * (.20 + .45 * r.random())
    return cv2.GaussianBlur(G, (0, 0), 4)


def phone_picture(w, h, t=0):
    """The sunset on the phone."""
    q = zoom(_sky(w, h), 1.1 + .05 * math.sin(t)); hz = int(h * .66); skyline(q, hz, w, h, '#2a1236', 5, h * .16, t * 20); q[hz:] = vertical(w, h - hz, [(0, '#46203c'), (1, '#120914')]); palm(q, w * .22, hz + 20, h * .44, t, seed=2); put(q, disc_flat(int(w * .30)), w * .66, h * .44); return q


def k_phone(im, s, t, W, H, P):
    if s.get('frames'): im[:] = shown(P, s, t, W, H); u = min(W, H); stars(im, P.get('stars', 4), W, H, 9, u); return typed(im, s['text'], t - .15, W, H * .80, int(u * .062))
    u = min(W, H); im[:] = vertical(W, H, [(0, '#141a30'), (.5, '#2a1530'), (1, '#07050a')]) + np.roll(bokeh(W, H), int(-t * 90), 1) * .9; cv2.fillPoly(im, [np.int32(np.vstack([curve([(-20, H * .60), (W * .3, H * .55), (W * .8, H * .60), (W + 20, H * .56)], 60), [(W + 20, H), (-20, H)]]))], tuple(map(float, rgb('#0b080d'))), cv2.LINE_AA); w, h = int(u * .58), int(u * .98); L = round_rect(w, h, 60, '#0c0c10', 1, '#7a8aa0', 5).copy(); q = footage(P, s['screen'], t / (s['end'] - s['start']), w - 28, h - 28, .5, 1.05) if s.get('screen') else phone_picture(w - 28, h - 28, t); m = round_rect(w - 28, h - 28, 48)[..., 3:]; v = L[14:14 + h - 28, 14:14 + w - 28]; v[..., :3] = v[..., :3] * (1 - m) + q * m; put(im, L, W * .5, H * .40, 1 + .05 * t, -7 + 2 * math.sin(t * 1.6), 1, (6, -18 + 6 * math.sin(t)), shadow=(20, 40, 40, .6)); g = cv2.GaussianBlur(np.pad(q, ((0, 0), (0, 0), (0, 0))), (0, 0), 30); im += cv2.resize(g, (W, H))[..., :] * .10
    F = np.zeros((H, W, 4), np.float32)
    for i in range(4): cv2.line(F, (int(W * .86), int(H * (.44 + .045 * i))), (int(W * .73), int(H * (.425 + .045 * i))), (*map(float, rgb('#8a4a3a')), 1), int(u * .055), cv2.LINE_AA)
    cv2.fillPoly(F, [np.int32(curve([(W * .84, H * .42), (W * .95, H * .44), (W * 1.1, H * .80), (W * .80, H * .82), (W * .80, H * .60), (W * .84, H * .42)], 80))], (*map(float, rgb('#6a3230')), 1), cv2.LINE_AA); over(im, cv2.GaussianBlur(F, (0, 0), 3)); stars(im, P.get('stars', 4), W, H, 9, u); return typed(im, s['text'], t - .15, W, H * .72, int(u * .062))


def k_glass(im, s, t, W, H, P):
    d = s['end'] - s['start']; u = min(W, H); im[:] = shown(P, s, t, W, H) if s.get('frames') else ground(W, H, '#1d2a66', '#0a0614', .4, .4) + np.roll(bokeh(W, H, 5), int(-t * 40), 1) * .55
    if not s.get('frames'):
        x, y, r = W * .36, H * .34, u * .30; L = np.zeros((H, W, 4), np.float32); bowl = curve([(x - r, y - r * .5), (x - r * .85, y + r * .25), (x - r * .1, y + r * .72), (x + r * .1, y + r * .72), (x + r * .85, y + r * .25), (x + r, y - r * .5)], 90); cv2.fillPoly(L, [np.int32(np.vstack([bowl[14:-14]]))], (.55, .08, .16, .72), cv2.LINE_AA); L[..., :3] += (np.mgrid[0:H, 0:W][0] < y + r * .1)[..., None] * L[..., 3:] * rgb('#ff9a5a') * .35; cv2.polylines(L, [np.int32(bowl)], False, (.85, .92, 1, .95), 5, cv2.LINE_AA); cv2.ellipse(L, (int(x), int(y - r * .5)), (int(r), int(r * .20)), 0, 0, 360, (.8, .95, 1, .9), 4, cv2.LINE_AA); cv2.line(L, (int(x), int(y + r * .72)), (int(x), int(y + r * 2.0)), (.7, .85, 1, .8), 12, cv2.LINE_AA); cv2.ellipse(L, (int(x), int(y + r * 2.0)), (int(r * .55), int(r * .11)), 0, 0, 360, (.6, .8, 1, .8), 6, cv2.LINE_AA)
        for i in range(5): put(L[..., :3], round_rect(r * .30, r * .30, 10, '#9fe6ff', .55), x + r * (-.45 + .24 * i), y - r * (.02 + .12 * (i % 2)) + 6 * math.sin(t * 3 + i), 1, 20 * i + 10 * math.sin(t * 2 + i), .7)
        im[:] = im * (1 - L[..., 3:] * .75) + L[..., :3]; im += cv2.GaussianBlur(L[..., :3], (0, 0), 30) * .4
    ws = s['words']; n = len(ws)
    for i, w in enumerate(ws):
        a = .1 + i * min(.35, (d - .6) / n); e = seg(t, a, .3)
        if e <= 0: continue
        z = min(int(u * .19), fit(w, 'black', 400, W * .56)); put(im, chunky(w, z), W * .60 + W * .05 * math.sin(i * 2.2) + (1 - out3(e)) * W * .5, H * (.44 + .095 * i), .5 + .5 * back(e, 2), -16 + 6 * math.sin(t * 2 + i), 1, (8, -20 + 8 * math.sin(t * 1.6)), shadow=(12, 26, 24, .6))
    return tear(im, seg(t, d - .28, .25), int(t * 15))


@functools.lru_cache(4)
def bust(s):
    """Drawn side view with curls, own figure. Returns a mask."""
    m = np.zeros((s, s), np.uint8); q = lambda p: np.int32(np.array(p) * s * 16); cv2.fillPoly(m, [q(curve([(.40, .14), (.55, .12), (.64, .20), (.66, .28), (.705, .355), (.675, .375), (.685, .41), (.67, .425), (.675, .455), (.63, .50), (.565, .505), (.56, .58), (.66, .64), (.80, .72), (.90, 1.02), (.14, 1.02), (.18, .80), (.30, .66), (.37, .58), (.33, .40), (.33, .22), (.40, .14)], 260))], 255, cv2.LINE_AA, 4); [cv2.circle(m, (int(s * (.40 + .13 * math.cos(a) - .02)), int(s * (.27 + .19 * math.sin(a)))), int(s * (.050 + .018 * math.sin(a * 5))), 255, -1, cv2.LINE_AA) for a in np.linspace(1.2, 5.4, 20)]; n = int(s * .09) | 1; return cv2.morphologyEx(cv2.copyMakeBorder(m, n, n, n, n, cv2.BORDER_CONSTANT, value=0), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n)))[n:-n, n:-n].astype(np.float32) / 255 if s > 40 else m.astype(np.float32) / 255


def fig(P, s):
    if P.get('figure'): L = mk.picture(os.path.join(P.get('_dir', '.'), P['figure'])); k = s / max(L.shape[:2]); L = cv2.resize(L, None, fx=k, fy=k, interpolation=cv2.INTER_AREA); m = np.zeros((s, s), np.float32); h, w = L.shape[:2]; m[s - h:, (s - w) // 2:(s - w) // 2 + w] = L[..., 3]; return m
    return bust(s)


def k_shape(im, s, t, W, H, P):
    d = s['end'] - s['start']; u = min(W, H); k = out3(t / .7); im[:] = rgb('#060508'); z = int(u * .98); m = fig(P, z)[..., None]; g = zoom(grad(z, z), 1.15, .5, .5 + .2 * math.sin(t * 1.5)); L = np.concatenate([g * m, m], 2).astype(np.float32); y = np.mgrid[0:z, 0:z][0]; L[..., :3] *= (.86 + .14 * (y % 6 < 3))[..., None]; put(im, L, W / 2, H * .44, lerp(2.4, .82, k) - .05 * t, 0, 1); im += cv2.GaussianBlur(im, (0, 0), 34) * .45; cv2.rectangle(im, (int(W * .09), int(H * .07)), (int(W * .91), int(H * .93)), tuple(map(float, rgb('#ff6a2a'))), 3)
    if s.get('text'): typed(im, s['text'], t - .3, W, H * .72, int(u * .062))
    return tear(im, seg(.2 - t, 0, .2), int(t * 15))


@functools.lru_cache(8)
def prop(kind, s, c):
    L = np.zeros((s, s, 4), np.float32); k = lambda a, v=1.: (*map(float, np.clip(rgb(a) * v, 0, 1)), 1.); q = lambda *p: tuple(int(v * s) for v in p)
    if kind == 'tape':
        for i in range(8, -1, -1): cv2.rectangle(L, q(.08 + i * .006, .24 + i * .008), q(.90 + i * .006, .76 + i * .008), k(c, .45 if i else 1), -1, cv2.LINE_AA)
        cv2.rectangle(L, q(.15, .30), q(.83, .52), k('#fff0c8'), -1); cv2.rectangle(L, q(.26, .56), q(.72, .70), k('#1a0a1e'), -1); [cv2.circle(L, q(x, .63), int(s * .045), k('#fff0c8'), -1, cv2.LINE_AA) for x in (.36, .62)]; [cv2.line(L, q(.18, .36 + .05 * i), q(.80, .36 + .05 * i), k(c), 3) for i in range(3)]
    else:
        for i in range(7, -1, -1): o = i * .006; [cv2.ellipse(L, (int(s * (x + o)), int(s * (.5 + o))), (int(s * .19), int(s * .15)), 0, 0, 360, k(c, .45 if i else 1), -1, cv2.LINE_AA) for x in (.27, .73)]; cv2.line(L, q(.40 + o, .47 + o), q(.60 + o, .47 + o), k(c, .45 if i else 1), int(s * .045), cv2.LINE_AA)
        [cv2.ellipse(L, (int(s * x), int(s * .5)), (int(s * .15), int(s * .11)), 0, 0, 360, k('#1b1140'), -1, cv2.LINE_AA) for x in (.27, .73)]; [cv2.line(L, q(x - .07, .54), q(x + .03, .43), k('#7ae6ff'), 5, cv2.LINE_AA) for x in (.27, .73)]
    return L


def k_ring(im, s, t, W, H, P):
    d = s['end'] - s['start']; u = min(W, H); im[:] = ground(W, H, '#1c1446', '#05040c', .5, .42) + np.roll(bokeh(W, H, 9), int(t * 30), 1) * .22; cx, cy, r = W / 2, H * .37, int(u * .34); k = .55 + .45 * back(t / .4, 1.4); q = int(r * 2); 
    if s.get('screen'): B = treat(footage(P, s['screen'], t / d, q, q, .5, 1.1 + .1 * t / d, .6), 'poster')
    else: B = zoom(_sky(q, q), 1.15, .5, .5 + .1 * math.sin(t)); m = fig(P, q); B = B * (1 - m[..., None]) + rgb('#1a0a22') * m[..., None]; e = np.clip(m - np.roll(m, (6, -6), (0, 1)), 0, 1)[..., None]; B += e * rgb('#ff8a5a')
    a = round_rect(q, q, q // 2)[..., 3:]; put(im, np.concatenate([B * a, a], 2).astype(np.float32), cx, cy, k); G = np.zeros((H, W, 3), np.float32); cv2.circle(G, (int(cx), int(cy)), int(r * k), tuple(map(float, rgb('#ff8a2a'))), int(u * .016), cv2.LINE_AA); cv2.ellipse(G, (int(cx), int(cy)), (int(r * k * 1.07),) * 2, t * 120, 0, 110, tuple(map(float, rgb('#ff3fc0'))), int(u * .010), cv2.LINE_AA); im += cv2.GaussianBlur(G, (0, 0), 24) * 1.4 + G
    for i, (n, c, x, y) in enumerate((('tape', '#b02cff', .20, .20), ('shades', '#ff8a1f', .80, .56), ('shades', '#d02cff', .82, .19), ('tape', '#ff7a1f', .17, .56))): b = back(seg(t, .15 + i * .07, .35), 2); put(im, prop(n, int(u * .30), c), W * x, H * y, b, -24 + 48 * (i % 2) + 9 * math.sin(t * 2 + i), 1, (10, 24 * math.sin(t * 1.4 + i)), shadow=(10, 22, 20, .6))
    ws = s.get('words', [])
    for i, w in enumerate(ws): e = back(seg(t, .2 + i * .16, .3), 2); put(im, chunky(w, min(int(u * .17), fit(w, 'black', 400, W * .7)), '#ff9a2a', '#8a2a1a'), W * (.42 + .10 * (i % 2)), H * (.60 + .075 * i), e, -8, clamp(e * 2), (0, 12 * math.sin(t * 1.5)), shadow=(8, 18, 16, .6))
    return im


@functools.lru_cache(8)
def panel(i, w, h):
    B = _sky(w, h).copy() if i % 3 != 1 else vertical(w, h, [(0, '#1f4fa8'), (.6, '#2f8fd0'), (1, '#9fe0ea')]); hz = int(h * .70)
    if i == 3: B = vertical(w, h, [(0, '#ff8a3a'), (1, '#ff4f7a')]); put(B, disc(int(min(w, h) * 1.5)), w * .5, h * .55)
    elif i == 4: B = vertical(w, h, [(0, '#1f9fb0'), (1, '#2a4fb0')]); put(B, prop('shades', int(w * .8), '#ff8a1f'), w * .5, h * .52, 1, -10)
    elif i % 3 == 0: skyline(B, hz, w, h, '#3a1c4a', i, h * .3); B[hz:] = rgb('#241028'); palm(B, w * .2, hz + 10, h * .55, 1, seed=i)
    elif i % 3 == 1: put(B, car(w * .9, '#e8702a'), w * .5, h * .66); palm(B, w * .85, h * .75, h * .55, 1, seed=i)
    elif i % 3 == 2: m = bust(min(w, h)); o = np.zeros((h, w), np.float32); s = min(w, h); o[h - s:, (w - s) // 2:(w - s) // 2 + s] = m; B = B * (1 - o[..., None]) + rgb('#22336a') * o[..., None]; e = np.clip(o - np.roll(o, (8, -8), (0, 1)), 0, 1)[..., None]; B += e * rgb('#ffb08a')
    g = B.mean(2); step = 10; y, x = np.mgrid[0:h, 0:w].astype(np.float32); d = np.hypot((x + y) / 1.414 % step - step / 2, (x - y) / 1.414 % step - step / 2); m = np.clip((1 - g) * step * .55 - d + .5, 0, 1)[..., None]; B = np.round(B * 5) / 5 * (1 - m * .38) + rgb('#1a0a2a') * m * .38; L = np.ones((h, w, 4), np.float32); L[..., :3] = B; cv2.rectangle(L, (0, 0), (w - 1, h - 1), (1, 1, 1, 1), 14); cv2.rectangle(L, (12, 12), (w - 13, h - 13), (.05, .03, .08, 1), 4); return np.clip(L, 0, 1)


@functools.lru_cache(12)
def _shot(f): return mk.picture(f)[..., :3]


def footage(P, d, u, w, h, x=.5, z=1., y=.5):
    """One picture of a clip, cropped to w by h. u runs 0 to 1 over the clip, x and y say which part of the wide picture is kept, z goes closer."""
    d = os.path.join(P.get('_dir', '.'), d); N = _frames(d); L = _shot(os.path.join(d, N[int(clamp(u) * (len(N) - 1) + .5)])); k = max(w / L.shape[1], h / L.shape[0]) * z; cw, ch = w / k, h / k; a, b = (L.shape[1] - cw) * x, (L.shape[0] - ch) * y; return np.clip(cv2.warpAffine(L, np.float32([[k, 0, -a * k], [0, k, -b * k]]), (int(w), int(h)), flags=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), 0, 1)


@functools.lru_cache(8)
def _ramp(c):
    """256 colours from dark to light: cold colours in the shade, warm ones in the light, each step brighter than the last."""
    Q = cv2.cvtColor(np.float32([[rgb(q) for q in c[:4]]]), cv2.COLOR_RGB2LAB)[0]; w = Q[:, 2] * .9 + Q[:, 1] * .3; Q = Q[np.argsort(w)]; K = np.vstack([[9, 6, -14], Q, [96, 2, 9]]).astype(np.float32); K[1:5, 0] = (30, 46, 62, 79); K[1:5, 1:] *= np.clip(np.float32([44, 60, 70, 62]) / np.maximum(np.hypot(Q[:, 1], Q[:, 2]), 1), .8, 1.5)[:, None]; x = np.linspace(0, 5, 256); i = np.minimum(x.astype(int), 4); f = (x - i)[:, None]; return np.clip(cv2.cvtColor((K[i] * (1 - f) + K[i + 1] * f)[None].astype(np.float32), cv2.COLOR_LAB2RGB)[0], 0, 1)


def tone(L, k=1.6):
    """Grey values with local contrast, so a flat road still has something to print."""
    g = L @ np.float32([.3, .59, .11]); q = cv2.resize(g, None, fx=.125, fy=.125, interpolation=cv2.INTER_AREA); b = cv2.resize(cv2.GaussianBlur(q, (0, 0), 6), (g.shape[1], g.shape[0])); lo, hi = np.percentile(q, (2, 98)); return np.clip(((g - b) * k + b - lo) / max(hi - lo, .12), 0, 1)


def ink(g, w=1.4, lim=.055):
    """Drawn outlines of a picture, 0 to 1."""
    a = cv2.GaussianBlur(g, (0, 0), w); return np.clip((np.abs(a - cv2.GaussianBlur(a, (0, 0), w * 1.8)) - lim * .35) / lim, 0, 1)


def dots(g, step, ang=.7854):
    y, x = np.mgrid[0:g.shape[0], 0:g.shape[1]].astype(np.float32); c, s_ = math.cos(ang), math.sin(ang); d = np.hypot((x * c + y * s_) % step - step / 2, (x * s_ - y * c) % step - step / 2); return np.clip((1 - g) * step * .66 - d + .5, 0, 1)[..., None]


def treat(L, look, t=0.):
    """grade: richer colour with coloured light. duo: the whole picture through the palette, with dots. poster: flat areas and ink lines. wire: only glowing outlines."""
    c = tuple(HOT); g = tone(L); W = L.shape[1]
    if look == 'grade': m = g[..., None]; Q = np.clip((L - .5) * 1.12 + .5, 0, 1); Q = np.clip(Q.mean(2, keepdims=True) + (Q - Q.mean(2, keepdims=True)) * 1.35, 0, 1); return np.clip(Q * .86 + _ramp(c)[(g * 255).astype(np.uint8)] * .20 + rgb(c[-1]) * (1 - m) ** 2 * .16, 0, 1.1)
    if look == 'duo': return np.clip(_ramp(c)[(g * 255).astype(np.uint8)] * (1 - dots(g, max(6, W // 90)) * .30), 0, 1)
    if look == 'poster': q = cv2.bilateralFilter(L, 5, .12, 5); q = np.clip(q.mean(2, keepdims=True) + (q - q.mean(2, keepdims=True)) * 1.7, 0, 1); q = np.round(q * 5) / 5 * .72 + _ramp(c)[(np.round(g * 5) / 5 * 255).astype(np.uint8)] * .40; return np.clip(q * (1 - dots(g, max(8, W // 80)) * .22), 0, 1) * (1 - ink(g)[..., None] * .85)
    e = ink(g, 1.8, .045)[..., None]; v = np.linspace(1, 0, L.shape[0]) ** .7; q = _ramp(c)[(62 + 160 * v).astype(np.uint8)][:, None] * (1.9 - v[:, None, None]).astype(np.float32); o = q * e; return rgb('#04040c') + L * .10 + o + cv2.GaussianBlur(o, (0, 0), W * .010) * 1.3 + cv2.GaussianBlur(o, (0, 0), W * .03) * .8


def strip_panel(P, f, u, w, h, i):
    L = np.ones((h, w, 4), np.float32); L[..., :3] = treat(footage(P, f, u, w, h, (.5, .42, .58)[i % 3], 1.45 + .15 * u, .62), ('poster', 'duo')[i % 2]); cv2.rectangle(L, (0, 0), (w - 1, h - 1), (1, 1, 1, 1), 14); cv2.rectangle(L, (12, 12), (w - 13, h - 13), (.05, .03, .08, 1), 4); return L


def hud(im, kind, t, u, W, H, P):
    """Own game display in the film's colours: no game's artwork is copied."""
    m = min(W, H); c, d = HOT[0], HOT[2]; sh = (0, 3, 8, .7); L = np.zeros((H, W, 4), np.float32); k = lambda h, a=1.: (*map(float, rgb(h)), a); lab = lambda s, x, y, z=.034, h='#ffffff': put(im, text(s, 'black', int(m * z), h), x + text_w(s, 'black', int(m * z)) / 2, y, 1, 0, 1, shadow=sh)
    if kind == 'race':
        x, y, r = W * .80, H * .800, m * .115; v = .55 + .4 * out3(u * 1.4) + .02 * math.sin(t * 23); cv2.ellipse(L, (int(x), int(y)), (int(r),) * 2, 0, 140, 400, k('#0a0712', .62), int(m * .030), cv2.LINE_AA)
        for i in range(26): a = math.radians(140 + 10 * i); on = i / 25 < v; q = k(mix(c, d, i / 25), 1) if on else k('#ffffff', .22); cv2.line(L, *[(int(x + math.cos(a) * r * e), int(y + math.sin(a) * r * e)) for e in (.90, 1.10)], q, max(3, int(m * .011)), cv2.LINE_AA)
        over(im, L); n = str(int(40 + v * 190)); put(im, text(n, 'black', int(m * .080), '#ffffff'), x, y, 1, 0, 1, shadow=sh); put(im, text('KM/H', 'black', int(m * .026), c), x, y + m * .062, 1, 0, 1, shadow=sh); lab('LAP 2/3', W * .07, H * .135); lab(f'0:{41 + int(t):02}.{int(t * 100) % 100:02}', W * .07, H * .162, .028, c); put(im, chunky('1ST' if u > .45 else '2ND', int(m * .11), c, '#5a1a2a'), W * .83, H * .118, 1 + .35 * max(0, 1 - abs(u - .47) * 9) * (u > .45), -5, 1, shadow=(4, 8, 10, .6))
        Q = curve([(W * (.10 + .15 * a), H * (.765 + .075 * b)) for a, b in ((.1, .3), (.35, .02), (.8, .1), (.95, .5), (.6, .62), (.7, .95), (.25, .98), (.02, .7), (.1, .3))], 90); L[:] = 0; cv2.polylines(L, [np.int32(Q)], True, k('#0a0712', .7), int(m * .022), cv2.LINE_AA); cv2.polylines(L, [np.int32(Q)], True, k('#ffffff', .95), int(m * .009), cv2.LINE_AA); over(im, L); L[:] = 0
        for o, h in ((.0, d), (.05, c), (.13, '#ffffff')): cv2.circle(L, tuple(int(v) for v in Q[int((u * .25 + .4 - o) * len(Q)) % len(Q)]), int(m * (.015 if not o else .010)), k(h), -1, cv2.LINE_AA)
        over(im, L)
    elif kind == 'action':
        for i, (h, v) in enumerate(((d, .82 - .25 * (u > .5)), (c, .55))): x, y, w, e = W * .07, H * (.80 + .022 * i), W * .34, m * .020; cv2.rectangle(L, (int(x), int(y)), (int(x + w), int(y + e)), k('#0a0712', .7), -1); cv2.rectangle(L, (int(x), int(y)), (int(x + w * v), int(y + e)), k(h), -1)
        x, y, r = W * .84, H * .145, m * .085; cv2.circle(L, (int(x), int(y)), int(r), k('#0a0712', .6), -1, cv2.LINE_AA); a = t * 2.4; cv2.ellipse(L, (int(x), int(y)), (int(r),) * 2, math.degrees(a), -38, 0, k(c, .5), -1, cv2.LINE_AA); cv2.circle(L, (int(x), int(y)), int(r), k('#ffffff', .9), max(2, int(m * .006)), cv2.LINE_AA); [cv2.circle(L, (int(x + r * f * math.cos(b)), int(y + r * f * math.sin(b))), int(m * .010), k(d), -1, cv2.LINE_AA) for f, b in ((.5, 1.), (.72, 3.7), (.3, 5.))]; over(im, L); lab('12 / 90', W * .07, H * .782, .036)
    elif kind == 'quest':
        for i in range(5): x, y = W * (.09 + .055 * i), H * .135; q = m * .018; cv2.fillPoly(L, [np.int32(curve([(x, y + q), (x - q * 1.15, y - q * .1), (x - q * .6, y - q), (x, y - q * .45), (x + q * .6, y - q), (x + q * 1.15, y - q * .1), (x, y + q)], 40))], k(d if i < 4 else '#0a0712', 1 if i < 4 else .6), cv2.LINE_AA)
        over(im, L); w = W * .62; L = round_rect(w, m * .10, m * .02, '#0a0712', .66, c, 3); put(im, L, W * .5, H * .805, back(seg(u, .05, .2), 1.2)); put(im, text('NEW PLACE FOUND', 'black', int(m * .036), '#ffffff'), W * .5, H * .805, 1, 0, clamp(u * 6))
    return im


def k_clip(im, s, t, W, H, P):
    d = s['end'] - s['start']; u = clamp(t / d); r = u + .10 * math.sin(math.tau * u) if s.get('ramp', True) else u; look = s.get('look', 'grade'); m = min(W, H); x = s.get('x', .5); F = s['frames'] if isinstance(s['frames'], list) else [s['frames']]; hit = math.exp(-t * 9)
    if look == 'panels':                                                  # three strips of the game slide in, each in another look
        im[:] = rgb('#07050c'); n = len(F); g = int(m * .016); h = (H - g * (n + 1)) // n
        for i, f in enumerate(F): e = back(seg(t, i * .10, .32), 1.1); A = treat(footage(P, f, r, W - 2 * g, h, x, 1.62 + .10 * u, .62), ('grade', 'duo', 'poster')[i % 3], t); k = (1 - e) * W * (1 if i % 2 else -1); M = np.float32([[1, 0, g + k], [0, 1, g + i * (h + g)]]); B = cv2.warpAffine(np.dstack([A, np.ones(A.shape[:2], np.float32)]).astype(np.float32), M, (W, H)); im[:] = im * (1 - B[..., 3:]) + B[..., :3]
    elif look == 'window':                                                # the whole wide picture in a frame, over itself large and soft
        im[:] = soft(treat(footage(P, F[0], r, W, H, x), 'duo'), m * .03) * .62; w, h = int(W * .92), int(W * .92 * 9 / 16); A = treat(footage(P, F[0], r, w, h, .5, 1.02 + .05 * u), 'grade', t); L = np.ones((h + 16, w + 16, 4), np.float32); L[8:-8, 8:-8, :3] = A; put(im, L, W / 2, H * .43, .94 + .06 * out3(t / .4) + .02 * u, 0, 1, (3 * math.sin(t), 7 * math.cos(t * .9)), shadow=(0, 26, 34, .6))
    else: im[:] = treat(footage(P, F[0], r, W, H, x + s.get('pan', .06) * (u - .5), 1.04 + .09 * u + .10 * hit, s.get('y', .5)), look, t)
    if look in ('grade', 'window'): im[:] = bloom(im, .5, .6)
    if s.get('hud', 'none') != 'none': UI.append((hud, (s['hud'], t, u, W, H, P)))
    if s.get('title'):
        q = s['title'].split('\n') if '\n' in s['title'] else s['title'].split(); z = min(int(m * .20), min(fit(l, 'black', 400, W * .84) for l in q)); a = text_w
        for i, l in enumerate(q): e = back(seg(t, .10 + .12 * i, .30), 1.6); e > .02 and put(im, chrome(l, z), W / 2, H * .32 + (i - (len(q) - 1) / 2) * z * 1.02, e * (1 + .03 * u), -4, clamp(e * 2), shadow=(6, 16, 20, .7))
    if s.get('text'): typed(im, s['text'], t - .12, W, H * .70, int(m * .066))
    return tear(im, seg(.14 - t, 0, .14) * (s.get('enter') == 'tear'), int(t * 15))


def k_comic(im, s, t, W, H, P):
    d = s['end'] - s['start']; u = min(W, H); im[:] = rgb('#f3ead6'); A = [(0, .50, .28, .94, .30), (1, .28, .55, .50, .22), (2, .76, .56, .42, .24), (0, .30, .78, .54, .20), (1, .78, .81, .40, .22)]
    for i, (k, x, y, w, h) in enumerate(A): e = back(seg(t, .12 + i * .09, .3), 1); put(im, strip_panel(P, s['screen'][i % len(s['screen'])], t / d, int(W * w), int(H * h), i) if s.get('screen') else panel(i, int(W * w), int(H * h)), W * x, H * y + (1 - e) * 80, .9 + .1 * e, (1 - e) * 6 + .8 * math.sin(t + i), clamp(e * 2), shadow=(8, 14, 12, .4))
    z = io3(t / d); im[:] = zoom(im, 1.28 - .22 * z, .5, .28)
    if s.get('bubble'): q = s['bubble']; e = back(seg(t, .45, .3), 2); f = min(int(u * .075), fit(q, 'black', 200, W * .56)); w, h = text_w(q, 'black', f) + f * 1.6, f * 2.1; B = round_rect(w, h, h * .45, '#ffffff', 1, '#120a1c', 5).copy(); put(B[..., :3], text(q, 'black', f, '#120a1c'), w / 2, h / 2); e > .05 and put(im, B, W * .42, H * .17, e, -3, 1, shadow=(6, 12, 10, .4))
    b = io3(t / .45); x0, x1 = W * (-1.2 + 2.6 * b), W * (-.5 + 2.6 * b)
    if b < 1: M = np.zeros((H, W), np.uint8); cv2.fillPoly(M, [np.int32([(x0, H), (x0 + W * .3, 0), (x1 + W * .3, 0), (x1, H)])], 255, cv2.LINE_AA); m = M[..., None] / 255.; im[:] = im * (1 - m) + grad(H, W) * m
    return im


KINDS = {k[2:]: v for k, v in list(globals().items()) if k.startswith('k_')}
NEED = {'deck': [], 'sunset': [], 'drive': ['text'], 'phone': ['text'], 'glass': ['words'], 'shape': [], 'ring': [], 'comic': [], 'clip': ['frames']}; LOOKS = ('grade', 'duo', 'poster', 'wire', 'panels', 'window')
HEAT = list(HOT)


def shot(P, i, t, W, H): s = P['shots'][i]; return drift(KINDS[s['kind']](np.zeros((H, W, 3), np.float32), s, t - s['start'], W, H, P), t - s['start'], s['end'] - s['start'], i, P.get('drift', .16), .22, 4.)


def named(im, P, t, W, H):
    """Who made the clips, small, in the last 2.4 seconds. The full links go into the description."""
    C = P.get('credits'); e = P['shots'][-1]['end']; k = seg(t, e - 2.4, .3)
    if not C or k <= 0: return im
    m = min(W, H)
    for i, c in enumerate(sorted({' / '.join(x.strip() for x in c.split('|')[1:]) or c for c in C})[:3]): q = 'Gameplay: ' + c; L = text(q, 'sans', fit(q, 'sans', int(m * .026), W * .74), '#ffffff', pad=.5); put(im, round_rect(L.shape[1] + m * .02, m * .046, m * .012, '#08060f'), W / 2, H * .765 + i * m * .052, 1, 0, .62 * k); put(im, L, W / 2, H * .765 + i * m * .052, 1, 0, k)
    return im


def draw(P, t, W, H): return np.clip(named(film(P, t, W, H), P, t, W, H), 0, 1)


def film(P, t, W, H):
    S = P['shots']; i = max([j for j, s in enumerate(S) if t >= s['start'] - 1e-6] or [0]); s = S[i]; u = t - s['start']; UI.clear(); HOT[:] = P.get('colors') or HEAT; im = shot(P, i, t, W, H); ui = list(UI)
    d = s['end'] - s['start']; n = S[i + 1] if i + 1 < len(S) else None; m = min(W, H)
    if s['kind'] not in ('shape', 'comic'): im = leak(im, u / d, i, P.get('leak', .34))
    if P.get('focus', True):  # rack focus: into the picture after a cut, out of it before the next one
        if i and s['kind'] != 'comic' and s.get('enter') != 'push': im = soft(im, m * .030 * (1 - out3(u / .30)))
        if n and n['kind'] != 'comic' and n.get('enter') != 'push': im = soft(im, m * .026 * io3(1 - (d - u) / .16)) if d - u < .16 else im
    if s['kind'] == 'comic' and u < .45 and i:
        o = shot(P, i - 1, s['start'] - .01, W, H); b = io3(u / .45); x = np.mgrid[0:H, 0:W].astype(np.float32); e = W * (-.85 + 2.6 * b) + W * .3 * (1 - x[0] / H); m = (x[1] > e)[..., None]; bar = np.abs(x[1] - e) < W * .36; im = np.where(m & ~bar[..., None], o, im)
    if s.get('enter') == 'push' and u < .3 and i: k = io3(u / .3); o = zoom(shot(P, i - 1, s['start'] - .01, W, H), 1 + 2.2 * k, .5, .5); im = im * k + o * (1 - k)
    if P.get('bpm'): im = zoom(im, 1.002 + P.get('pulse', .05) * math.exp(-5.5 * ((t - P.get('beat0', 0)) * P['bpm'] / 60 % 1)), .5, .42)
    im = np.ascontiguousarray(im, np.float32)
    for g, a in ui: g(im, *a)
    return grain(np.clip(split_rgb(im, 2 * W / 1080), 0, 1.3), .024, int(t * 24))


def words_of(s): return len(' '.join([s.get('text', ''), s.get('line', ''), s.get('title', ''), s.get('bubble', '')]).split()) + len(s.get('words', []))


def check(P):
    F = base_check(P, list(KINDS), words_of); S = P.get('shots') or []; d = P.get('_dir', '.')
    if P.get('figure') and not os.path.exists(os.path.join(d, P['figure'])): F.append(('FAIL', 'figure', f"no file {P['figure']}"))
    if not 0 <= P.get('stars', 4) <= 6: F.append(('FAIL', 'stars', '0 to 6'))
    c = P.get('colors'); own = [f for s in S for q in (s.get('screen'), s.get('frames') if s.get('kind') == 'clip' else None) if q for f in (q if isinstance(q, list) else [q])]
    if c is not None and (len(c) != 5 or any(not isinstance(q, str) or len(q) != 7 or q[0] != '#' for q in c)): F.append(('FAIL', 'colors', 'five colours like #ff3f7a, light to dark'))
    if own and not P.get('credits'): F.append(('FAIL', 'credits', 'a clip is shown but nobody is named: source, author and licence of each clip. game_look.py writes this'))
    if P.get('share_alike'): F.append(('WARN', 'licence', 'a clip is share-alike: the finished film must be published under the same licence'))
    F += [('FAIL', 'clip', f'no pictures in {f}: run game_look.py plan') for f in sorted(set(own)) if not os.path.isdir(os.path.join(d, f)) or not _frames(os.path.join(d, f))]
    for i, s in enumerate(S):
        if s.get('kind') == 'clip' and s.get('look', 'grade') not in LOOKS: F.append(('FAIL', f'shot {i + 1}', 'look must be one of ' + ', '.join(LOOKS)))
        if s.get('hud', 'none') not in ('race', 'action', 'quest', 'none'): F.append(('FAIL', f'shot {i + 1}', 'hud must be race, action, quest or none'))
        n = f"shot {i + 1} ({s.get('kind')})"; F += [('FAIL', n, f'needs {q}') for q in NEED.get(s.get('kind'), []) if not s.get(q)]
        if s.get('frames') and s.get('kind') != 'clip' and (not os.path.isdir(os.path.join(d, s['frames'])) or not _frames(os.path.join(d, s['frames']))): F.append(('FAIL', n, f"no frames in {s['frames']}: run synth_3d.py first"))
        if len(s.get('words', [])) > 4: F.append(('FAIL', n, 'at most 4 words as 3D letters'))
        if s['end'] - s['start'] > 3.2: F.append(('WARN', n, f"{s['end'] - s['start']:.1f} s without a new picture. The measured reel changes every 1.1 s"))
        if i and s.get('kind') == S[i - 1].get('kind') and s.get('look') == S[i - 1].get('look'): F.append(('WARN', n, 'same scene twice in a row'))
    return F


if __name__ == '__main__':
    sys.exit(run_cli(__doc__, draw, check))
