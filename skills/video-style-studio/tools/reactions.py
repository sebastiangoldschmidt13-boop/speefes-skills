"""Own reaction loops and the owner's own GIFs for voice_cut.py. Every figure and every move is drawn here: no memes, no clips, no characters of others.

kind "reaction": a blocky player (cap, headset), a block cat (cat_) or a small robot (bot_), all own design, that acts in a loop.    find(word or feeling) -> name or None
kind "gif": an animated picture file (GIF, APNG, WebP) of the owner's own, cut out or as a card, with the file's own frame times.
frames(name, size, color, flip) -> RGBA frames, cached    draw, area, sounds, check are called by overlay.py. V is voice_cut.
python reactions.py OUT.png    every loop as a strip of 8 frames.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import contextlib, functools, math, os, sys
import numpy as np, cv2
from PIL import Image, ImageDraw
import overlay as O, stickers as S
from stickers import INK, PAPER, BLUE, CYAN, GREEN, RED, GOLD, ORANGE, PURPLE, PINK, STEEL, SLATE, NAVY, light, shade, curve, grow, move

KINDS = ('reaction', 'gif')
RATE = 15                                  # drawings a second: every drawing stays for two frames, like a hand-made loop
UNIT = 3.3                                 # pixels of one drawing unit at size 1: the head is 72 units wide
EDGE = 36                                  # room for the shadow
SKIN = (246, 190, 146); HAIR = (92, 56, 44); WATER = (120, 206, 255); TONGUE = (240, 104, 116)
wave = lambda t, n=1, a=0.: math.sin(2 * math.pi * (n * t + a))           # n whole turns in one loop: the end meets the start
hump = lambda t: math.sin(math.pi * O.clamp(t))                            # 0, 1, 0


# ---------- the pen of the loops: one scale for all frames, parts can be moved, turned and squeezed
class Toon(S.Pen):
    LINE, RIM = 2.5, 3.
    def __init__(s, box, k, flip):
        x0, y0, x1, y1 = box; super().__init__(math.ceil((max(x1 - x0, y1 - y0) + 16) * k), k, ((x0 + x1) / 2, (y0 + y1) / 2)); s.M = np.diag((-1. if flip else 1., 1., 1.)); s.M[0, 2] = 2 * s.mid[0] if flip else 0; s.flipped = flip

    @contextlib.contextmanager
    def by(s, x=0, y=0, deg=0, at=(50, 50), sx=1., sy=None):
        """Everything inside is squeezed and turned round `at`, then moved."""
        old = s.M; a = math.radians(deg); c, d = math.cos(a), math.sin(a); sy = sx if sy is None else sy; A = np.array([[c * sx, -d * sy, 0], [d * sx, c * sy, 0], [0, 0, 1.]]); A[:2, 2] = np.add(at, (x, y)) - A[:2, :2] @ np.array(at, float); s.M = old @ A
        try: yield s
        finally: s.M = old
    def readable(s, x):
        """Signs that must not be mirrored, round the line x."""
        return s.by(at=(x, 0), sx=-1. if s.flipped else 1., sy=1.)

    def px(s, P): P = np.asarray(P, float); return (P @ s.M[:2, :2].T + s.M[:2, 2] - s.mid) * s.k + s.n / 2
    def ln(s, P, w, square=False): return super().ln(P, w * math.sqrt(abs(np.linalg.det(s.M[:2, :2]))), square)

    def put(s, m, col, edge=1., lit=1., dark=1., clip=None):
        if clip is not None: m = m & clip
        y, x = np.nonzero(m.any(1))[0], np.nonzero(m.any(0))[0]
        if not len(y): return
        e = s.LINE * s.k * edge; r = math.ceil(e) + 2; b = np.s_[max(0, y[0] - r):y[-1] + r + 1, max(0, x[0] - r):x[-1] + r + 1]; m = m[b]; big = grow(m, e) if e else m; small = min(y[-1] - y[0], x[-1] - x[0]) / s.k
        s.body[b] |= m; s.solid[b] |= big; q = s.rgb[b]; q[big] = INK; q[m] = col; d = min(4., small * .15) * s.k * dark; h = min(1.7, small * .06) * s.k * lit      # small parts get small shadows
        if d >= 1: q[cv2.morphologyEx((m & ~move(m, -d)).astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(1, round(d * .5)),) * 2)) > 0] = shade(col)
        if h >= 1: i = move(m, h * .7) & m; q[i & ~move(i, h)] = light(col)

    def done(s):
        """RGBA at a third of the drawing size, with the white rim."""
        full = grow(s.solid, s.RIM * s.k); a = np.dstack([s.rgb, full.astype(np.uint8) * 255]); a[full & ~s.solid, :3] = 255; return np.array(Image.fromarray(a).reduce(3))


# ---------- the player
def shirt(p, c, y=0.):
    p.put(p.rr(13, 82 + y, 87, 140, 11), c, clip=p.rr(-60, -60, 160, 110 + max(0, y))); p.flat(p.rr(44, 96 + y, 56, 108 + y, 2), PAPER)


def skull(p, bottom=82): p.put(p.rr(14, 14, 86, bottom, 11), SKIN)
def cap(p, y=0., deg=0.):
    with p.by(0, y, deg, (50, 24)): p.put(p.rr(11, -7, 89, 60, 11), ORANGE, clip=p.rr(-60, -60, 160, 25)); p.put(p.rr(1, 19, 68, 30, 4), ORANGE, .9, 1, .8); p.flat(p.rr(44, 0, 56, 12, 2), PAPER)
def phones(p): p.put(p.rr(79, 37, 97, 64, 5), CYAN, dark=.8)


def eye(p, x, y, kind='open', dx=0., dy=0., lid=0.):
    """open, wide, happy, shut, tight. dx dy -1 to 1: where it looks. lid 0 to 1: how far the lid is down."""
    if kind == 'happy': p.flat(p.ln([(x - 9, y + 5), (x, y - 5), (x + 9, y + 5)], 5), INK); return
    if kind == 'shut': p.flat(p.cv(((x - 9, y), (x, y + 5), (x + 9, y)), 4.6), INK); return
    if kind == 'tight': s = 1 if x < 48 else -1; p.flat(p.ln([(x - 8 * s, y - 7), (x + 7 * s, y), (x - 8 * s, y + 7)], 5), INK); return
    w, h = (12, 14) if kind == 'wide' else (10, 11.5); a, b = (3.4, 4) if kind == 'wide' else (5.6, 7); p.flat(p.rr(x - w - 1.8, y - h - 1.8, x + w + 1.8, y + h + 1.8, 5), INK); white = p.rr(x - w, y - h, x + w, y + h, 4); p.flat(white, (255, 255, 255))
    u, v = x + dx * (w - a), y + dy * (h - b); p.flat(p.rr(u - a, v - b, u + a, v + b, 2.4) & white, INK); p.flat(p.rr(u - a + 1.4, v - b + 1.6, u - a + 4.2, v - b + 4.8, .8) & white, (255, 255, 255))
    if lid > 0: d = y - h - 2 + lid * (2 * h + 2); p.flat(p.rr(x - w - 1.8, y - h - 2, x + w + 1.8, d, 3), shade(SKIN)); p.flat(p.ln([(x - w - .5, d), (x + w + .5, d)], 3), INK)


def eyes(p, kind='open', dx=0., dy=0., lid=0., y=51, right=None): eye(p, 33, y, kind, dx, dy, lid); eye(p, 64, y, right or kind, dx, dy, lid)
def brows(p, slope=0., y=35., left=0., right=0.):
    """slope > 0: worried, < 0: angry. left, right: one brow higher."""
    for x, s, d in ((33, 1, left), (64, -1, right)): p.flat(p.ln([(x - 9, y - d + slope * s), (x + 9, y - d - slope * s)], 4.8), HAIR)


def mouth(p, kind, k=1., x=48, y=70):
    """k: how wide open, 0 to 1."""
    if kind == 'laugh':
        h = 5 + 13 * k; m = p.poly(curve([(x - 18, y - 6), (x, y - 5), (x + 18, y - 6), (x + 14, y - 6 + h * .75), (x, y - 6 + h), (x - 14, y - 6 + h * .75)])); p.flat(p.flatgrow(m), INK); p.flat(p.el(x, y - 4 + h, 11, h * .5) & m, TONGUE); p.flat(p.rr(x - 20, y - 12, x + 20, y - 2.5) & m, PAPER)
    elif kind == 'grin': m = p.poly(curve([(x - 17, y - 6), (x, y - 4), (x + 17, y - 6), (x + 12, y + 4), (x, y + 7), (x - 12, y + 4)])); p.flat(p.flatgrow(m, 2), INK); p.flat(m, PAPER)
    elif kind == 'teeth': p.flat(p.rr(x - 18, y - 7, x + 18, y + 7, 4), INK); p.flat(p.rr(x - 15.5, y - 4.6, x + 15.5, y + 4.6, 2.5), PAPER); p.flat(p.ln([(x - 15, y), (x + 15, y)], 1.6), INK); [p.flat(p.ln([(x + i, y - 4), (x + i, y + 4)], 1.6), INK) for i in (-7.5, 0, 7.5)]
    elif kind == 'o': p.flat(p.el(x, y, 5 + 4 * k, 5 + 6 * k), INK); p.flat(p.el(x, y + 5 * k, 3 + 2 * k, 1 + 3 * k), TONGUE)
    elif kind == 'howl':
        h = 8 + 9 * k; m = p.poly(curve([(x - 9, y - 7), (x, y - 9), (x + 9, y - 7), (x + 17, y - 7 + h), (x, y - 9 + h), (x - 17, y - 7 + h)])); p.flat(p.flatgrow(m), INK); p.flat(p.el(x, y - 7 + h, 9, h * .4) & m, TONGUE)
    elif kind == 'smile': p.flat(p.cv(((x - 12, y - 3), (x, y + 4), (x + 12, y - 3)), 4.6), INK)
    elif kind == 'sad': p.flat(p.cv(((x - 11, y + 4), (x, y - 3), (x + 11, y + 4)), 4.6), INK)
    elif kind == 'flat': p.flat(p.ln([(x - 11, y + 2 * k - 2), (x + 11, y - 2 * k + 2)], 4.6), INK)
Toon.flatgrow = lambda s, m, r=1.: grow(m, r * s.k)


def arm(p, P, c, hand=True):
    """A sleeve through the points, a square hand at its end."""
    p.put(p.ln(P, 17), c)
    if hand: (a, b), (x, y) = P[-2:]; q = math.degrees(math.atan2(y - b, x - a)) + 90; fist(p, x, y, q)
def fist(p, x, y, deg=0., r=9.5):
    with p.by(deg=deg, at=(x, y)): p.put(p.rr(x - r, y - r, x + r, y + r, 4.5), SKIN, dark=.8)


def drop(p, x, y, r, deg=0.):
    """A drop of water, its tip up."""
    if r > .8:
        with p.by(deg=deg, at=(x, y)): p.put(p.poly(curve([(x, y - r * 1.9), (x + r * .55, y - r * .6), (x + r, y + r * .3), (x, y + r), (x - r, y + r * .3), (x - r * .55, y - r * .6)])), WATER, .75)
def scrap(p, x, y, r, col, spin):
    """A piece of paper that turns in the air."""
    if r > .8:
        with p.by(deg=spin * 360, at=(x, y), sx=1., sy=.35 + .65 * abs(math.cos(2 * math.pi * spin))): p.put(p.rr(x - r, y - r * .7, x + r, y + r * .7, .8), col, .7, 0, 0)
def star(p, x, y, r, col=GOLD, deg=0.):
    if r > 1: p.put(p.poly([(x + math.cos(math.radians(deg + 45 * i - 90)) * r * (1 if i % 2 == 0 else .38), y + math.sin(math.radians(deg + 45 * i - 90)) * r * (1 if i % 2 == 0 else .38)) for i in range(8)]), col, .8, 0, 0)
def flame(p, x, y, w, h, t, a=0.):
    """A flame on the point x y, w wide, h high. Its tips lick up and down."""
    def lick(k, col, edge):
        f = lambda i, n: 1 + .16 * wave(t, n, a + i * .31); W, H = w * k, h * k
        m = p.blob([(x - W * .5, y - H * .16), (x - W * .46, y - H * .50 * f(0, 2)), (x - W * .24, y - H * .36), (x - W * .06 + 2 * wave(t, 1, a), y - H * f(1, 1)), (x + W * .20, y - H * .46), (x + W * .40, y - H * .66 * f(2, 2)), (x + W * .5, y - H * .2), (x + W * .3, y), (x - W * .3, y)]); p.put(m, col, 1., .5, .6) if edge else p.flat(m, col)
    lick(1, RED, True); lick(.76, ORANGE, False); lick(.48, GOLD, False)


# ---------- the loops. p = pen, t = 0 to 1 through the loop, c = colour of the shirt
LOOPS = {}
def loop(sec, box=(-20, -18, 116, 114), beat=.0):
    """beat: when in the loop its sound comes."""
    def add(f): LOOPS[f.__name__] = (f, sec, box, beat); return f
    return add


@loop(.8, (-26, -20, 122, 114))
def laugh(p, t, c):
    b = abs(wave(t, 1)); shirt(p, c, 3 - 3 * b)
    with p.by(0, -5 * b, -9 + 4 * wave(t, 2), (50, 84)):
        skull(p); eyes(p, 'happy', y=49); brows(p, 3, 34); mouth(p, 'laugh', .75 + .25 * wave(t, 2, .25), y=66); cap(p, -3 * b); phones(p)
    for i, s in ((0, -1), (1, 1), (2, -1), (3, 1)): k = (t + i / 4) % 1; drop(p, 50 + s * (38 + 30 * k), 48 - 40 * k * (1 - k) + 26 * k * k, 6 * hump(k) ** .6, s * (60 - 50 * k))
    arm(p, [(84, 98), (76, 108), (54, 101 - 3 * b)], c)


@loop(.8, (-40, -14, 138, 114))
def cry(p, t, c):
    b = wave(t, 2); shirt(p, c)
    with p.by(0, 1.5 * b, 0): skull(p); mouth(p, 'howl', .7 + .3 * b, y=71); cap(p); phones(p); eyes(p, 'tight', y=50); brows(p, 6, 35)
    for s in (-1, 1):
        X = lambda v: 48.5 + s * v; P = curve([(X(27), 53), (X(38), 27 + b), (X(52), 24 - b), (X(63), 48), (X(67), 100)], False, 16); m = p.ln(P[8:], 11)
        for i in range(30): v = i / 3; j = int(v); q = P[j] + (P[j + 1] - P[j]) * (v - j); m |= p.el(*q, 2.5 + .3 * v)
        p.put(m, WATER, .9, 0, 0)
        for i in range(5): a = ((i + t * 2) % 5) / 5; j = 6 + int(a * (len(P) - 15)); p.flat(p.ln(P[j:j + 7], 4), PAPER)
        p.put(p.el(X(66), 104, 17 + 2 * b, 6), WATER, .9, .6, 0)
        for i in range(2): k = (t + i / 2) % 1; drop(p, X(66 + (14 if i else -12) * k * s), 99 - 26 * hump(k), 4.4 * hump(k) ** .5)


@loop(1.4, (-20, -18, 126, 124), .2)
def facepalm(p, t, c):
    k = O.back((t - .04) / .15, 1.) if t < .5 else 1 - O.smooth((t - .84) / .14); hit = hump((t - .13) / .2); shirt(p, c)
    shake = 3.5 * wave((t - .3) / .5, 2) if .3 < t < .8 else 0
    with p.by(shake * .6, 4 * hit + 3 * k, 3 * k + shake, (50, 84)):
        skull(p); eyes(p, 'open', 0, .3, .5) if k < .6 else eyes(p, 'shut'); brows(p, 2 + 3 * k); mouth(p, 'sad' if k > .5 else 'flat'); cap(p); phones(p)
        x, y = 92 - 45 * k, 97 - 46 * k; p.put(p.ln([(94, 101), (110 - 8 * k, 102 - 12 * k), (x + 17, y + 14)], 17), c)
        with p.by(deg=-38 * k, at=(x, y)):
            for i in range(4): p.put(p.rr(x - 17 + 8.6 * i, y - 24 - (3 if i in (1, 2) else 0), x - 9 + 8.6 * i, y + 4, 4), SKIN, .8, .8, .6)
            p.put(p.rr(x - 17, y - 8, x + 18, y + 15, 7), SKIN, .8, 0, .8); p.flat(p.rr(x - 15, y - 10, x + 16, y - 4), SKIN)
    if .15 < t < .36: q = (t - .15) / .21; [p.put(p.ln([(48 + math.cos(a) * (50 + 8 * q), 44 + math.sin(a) * (50 + 8 * q)), (48 + math.cos(a) * (54 + 14 * q), 44 + math.sin(a) * (54 + 14 * q))], 5 * (1 - q) + .5), GOLD, .7, 0, 0) for a in (3.5, 4.0, 5.4, 5.9)]


@loop(1.2, (-26, -98, 126, 114))
def mindblown(p, t, c):
    b = wave(t, 2); shirt(p, c)
    for i in range(6): k = (t + i / 6) % 1; a = math.radians(-165 + 30 * i); star(p, 50 + math.cos(a) * (30 + 44 * k), -14 + math.sin(a) * (22 + 34 * k), 9 * hump(k), (GOLD, PAPER)[i % 2], 90 * k)
    p.put(p.poly(curve([(34, 26), (40, 8), (34, -8), (66, -8), (60, 8), (66, 26)])), ORANGE, 1, 0, .6)
    for i in range(3): k = (t + i / 3) % 1; p.flat(p.ln([(38, 22 - 34 * k), (62, 18 - 34 * k)], 5 * hump(k)), GOLD)
    m = np.zeros((p.n, p.n), bool)
    for x, y, r, i in ((22, -14, 15, 0), (78, -14, 15, 1), (36, -30, 18, 2), (64, -30, 18, 3), (50, -20, 20, 4)): m |= p.el(x, y, r + 1.8 * wave(t, 1, i * .37))
    p.put(m, ORANGE, 1, 1, 1.5); [p.flat(p.el(x, y, r) & ~p.el(x + 2.5, y + 3.5, r * 1.02), GOLD) for x, y, r in ((36, -30, 13), (65, -31, 13), (22, -14, 9), (50, -17, 13))]
    with p.by(0, .8 * b, 0):
        p.put(p.rr(14, 24, 86, 82, 11) & ~p.poly([(10, 10), (90, 10), (90, 26), (78, 32), (68, 25), (57, 33), (46, 26), (35, 33), (24, 26), (10, 32)]), SKIN); phones(p); eyes(p, 'wide', .12 * b, 0, y=53); mouth(p, 'o', .8 + .2 * b, y=74)
    with p.by(26 + 3 * wave(t, 1), -76 - 5 * b, 24 + 8 * wave(t, 1), (50, 10), .62): cap(p)


@loop(1.2, (-20, -18, 116, 114))
def sweat(p, t, c):
    look = O.clamp(2.6 * wave(t, 1), -1, 1); z = .7 * wave(t, 6); shirt(p, c)
    with p.by(z, 0, 0): skull(p); eyes(p, 'open', look, .1); brows(p, 6, 34, 1, 1); mouth(p, 'teeth', y=71); cap(p); phones(p)
    for x, y0, d, r, i in ((20, 32, 40, 6.5, 0.), (49, 32, 14, 5, .35), (77, 30, 46, 6.5, .6), (90, 66, 30, 5.5, .15)): k = (t + i) % 1; drop(p, x + z, y0 + d * k * k, r * min(1, 5 * k, 6 * (1 - k)))
    for s, i in ((-1, .2), (1, .7)): k = (t + i) % 1; drop(p, 50 + s * (46 + 16 * k), 20 - 10 * k, 5.5 * hump(k), s * 55)


@loop(1.5, (-20, -44, 134, 114))
def sleep(p, t, c):
    b = wave(t, 1); shirt(p, c, 1 - b)
    with p.by(-2, 4 - 1.6 * b, -10 + 1.5 * b, (50, 84)):
        skull(p); eyes(p, 'shut', y=54); brows(p, 1, 42); mouth(p, 'o', .15 + .2 * (b + 1) / 2, 52, 73); cap(p); phones(p)
        r = 8 + 6 * b; p.put(p.el(34 - r * .55, 67 + r * .35, r), (196, 234, 255), .7, 0, 0); p.flat(p.el(34 - r * .9, 67, r * .22, r * .3), (255, 255, 255))
    for i in range(3):
        k = (t + i / 3) % 1; q = 11 * hump(k) ** .6 * (.55 + .6 * k); x, y = 88 + 26 * k + 3 * wave(k, 1), 14 - 44 * k
        if q > 1.5:
            with p.readable(x): p.put(p.ln([(x - q * .6, y - q * .7), (x + q * .6, y - q * .7), (x - q * .6, y + q * .7), (x + q * .6, y + q * .7)], 1.2 + q * .32), BLUE, .8, 0, 0)


@loop(.8, (-26, -48, 122, 128))
def shock(p, t, c):
    b = wave(t, 2); j = 3.5 * wave(t, 1); shirt(p, c, 12)
    for i, a in enumerate((-160, -128, -90, -52, -20)): r = 64 + 3 * wave(t, 1, i / 2); a = math.radians(a); p.put(p.ln([(50 + math.cos(a) * r, 42 + math.sin(a) * r), (50 + math.cos(a) * (r + 11), 42 + math.sin(a) * (r + 11))], 5), GOLD, .8, 0, 0)
    skull(p, 104 + j); phones(p); p.flat(p.rr(26, 66, 71, 98 + j, 9), INK); p.flat(p.rr(31, 66, 66, 73, 2), PAPER); p.flat(p.el(48.5, 97 + j, 15, 10) & p.rr(28, 66, 69, 95.5 + j, 7), TONGUE)
    eyes(p, 'wide', .1 * wave(t, 4), .1 * wave(t, 3), y=50); brows(p, 3, 29); cap(p, -9 - 3 * abs(b), -3 * b)


@loop(1.5, (-20, -18, 116, 114))
def side_eye(p, t, c):
    k = O.smooth((t - .12) / .1) * (1 - O.smooth((t - .86) / .1)); blink = hump((t - .04) / .08) if t < .12 else 0; shirt(p, c)
    with p.by(-2.5 * k, 0, -4 * k, (50, 84)):
        skull(p); eyes(p, 'open', k, .12 * k, max(.34 + .1 * k, blink)); brows(p, 0, 33, -3 * k, 3 * k); mouth(p, 'flat', 1 - .9 * k + .4 * k, 48 - 5 * k); cap(p); phones(p)


@loop(1.0, (-20, -18, 130, 114))
def thumbs_up(p, t, c):
    b = max(0., wave(t, 1)); shirt(p, c)
    with p.by(0, 1.5 * wave(t, 1), 5 + 2 * wave(t, 1), (50, 84)): skull(p); eyes(p, 'open', .1, .1, right='happy'); brows(p, 1, 34, 0, 0); mouth(p, 'grin', y=70); cap(p); phones(p)
    with p.by(0, -7 * b, -6 * b, (96, 92), 1 + .08 * b):
        p.put(p.ln([(90, 124), (95, 104)], 18), c, clip=p.rr(-60, -60, 160, 110)); p.put(p.poly(curve([(88, 84), (90, 66), (92, 54), (101, 52), (104, 62), (103, 76), (104, 86)])), SKIN, 1, 1, .8); p.put(p.rr(80, 74, 114, 102, 7), SKIN); [p.flat(p.ln([(97, y), (113, y)], 2.4), INK) for y in (81.5, 88.5, 95)]
    k = (t - .2) % 1; star(p, 116, 54, 12 * hump(k / .6), GOLD, 60 * k)


@loop(1.0, (-22, -8, 122, 142))
def dance(p, t, c):
    s = wave(t, 1); d = abs(wave(t, 1, .25)); y = 4 * d; hip = 50 + 7 * s
    for i, x in ((-1, 34), (1, 66)): up = max(0., i * s) * 9; p.put(p.ln([(hip + i * 10, 96 + y), (x + i * 4 + 2 * s, 114 + y * .5 - up), (x, 131 - up)], 14), NAVY); p.put(p.rr(x - 11 + 2 * i, 128 - up, x + 11 + 2 * i, 138 - up, 4), PAPER, dark=.7)
    A = lambda i: [(hip + i * 17, 74 + y), (hip + i * 38, (76 if i * s > 0 else 70) + y), (hip + i * (44 - 8 * abs(s)), 74 + y - 30 * i * s)]
    arm(p, A(-1), c); arm(p, A(1), c); p.put(p.poly(curve([(50 - 20 + 3 * s, 64 + y), (50 + 20 + 3 * s, 64 + y), (hip + 18, 100 + y), (hip - 18, 100 + y)], n=6)), c); p.flat(p.rr(46 + 5 * s, 78 + y, 55 + 5 * s, 87 + y, 1.5), PAPER)
    with p.by(-3 * s, y - 2, 9 * s, (50, 66), .74, .74): skull(p); eyes(p, 'happy', y=50); mouth(p, 'laugh', .4, y=70); cap(p); phones(p)
    for i, x in ((0, -8), (1, 108)):
        k = (t + i / 2) % 1; q = hump(k) ** .6; X, Y = x + 4 * wave(k, 1), 44 - 34 * k
        if q > .2:
            with p.readable(X), p.by(at=(X, Y), sx=q): p.put(p.el(X - 4, Y + 9, 5.5, 4.4) | p.ln([(X, Y + 8), (X, Y - 8), (X + 8, Y - 3)], 3.6), (CYAN, GOLD)[i], .8, 0, 0)


@loop(1.2, (-34, -40, 142, 118))
def money_rain(p, t, c):
    def note(x, y0, i, z):
        k = (t + i) % 1; r = z * min(1, 7 * k, 7 * (1 - k)); y = y0 + 118 * k; X = x + 6 * wave(k, 1, i)
        if r < .15: return
        with p.by(deg=24 * wave(k, 1, i), at=(X, y), sx=r, sy=r * (.62 + .38 * abs(math.cos(2 * math.pi * k + i)))): p.put(p.rr(X - 15, y - 9, X + 15, y + 9, 1.5), GREEN, .8, 0, .6); p.flat(p.rr(X - 11.5, y - 5.6, X + 11.5, y + 5.6, 1) & ~p.rr(X - 9.6, y - 3.8, X + 9.6, y + 3.8), light(GREEN)); p.flat(p.el(X, y, 4.4), PAPER)
    [note(x, -30, i, 1.) for x, i in ((-6, .1), (22, .62), (50, .3), (80, .85), (106, .45))]; b = abs(wave(t, 1)); shirt(p, c, -2 * b)
    for s in (-1, 1): arm(p, [(50 + 32 * s, 96), (50 + 52 * s, 82), (50 + 55 * s, 54 - 8 * b)], c)
    with p.by(0, -4 * b, 4 * wave(t, 1), (50, 84)): skull(p); eyes(p, 'happy', y=50); brows(p, 2, 34); mouth(p, 'laugh', .8, y=67); cap(p); phones(p)
    note(-2, -24, .8, 1.15); note(104, -24, .15, 1.15); note(112, -20, .7, 1.)


@loop(1.5, (-20, -46, 142, 114))
def think(p, t, c):
    b = wave(t, 1); shirt(p, c)
    with p.by(0, .8 * b, 5 + 1.5 * b, (50, 84)): skull(p); eyes(p, 'open', .75, -.85); brows(p, 0, 34, 0, 4); mouth(p, 'flat', .4, 45, 70); cap(p); phones(p)
    arm(p, [(20, 95), (15, 102), (34, 92 + .8 * b)], c, False); p.put(p.rr(27, 78 + .8 * b, 53, 95 + .8 * b, 6), SKIN, 1, .8, .8); p.put(p.rr(22, 68 + .8 * b, 33, 88 + .8 * b, 5), SKIN, .9, .8, .5)
    p.put(p.el(101, 16, 5 + .5 * b), PAPER, .9, 0, .5); p.put(p.el(111, 2, 7.5 - .5 * b, 6.5), PAPER, .9, 0, .5); p.put(p.rr(58, -41, 137, -8, 16), PAPER, 1, 0, .7)
    for i in range(3): k = hump(((t * 1.35 - i * .2) % 1.35) / .45); p.flat(p.el(78 + 19.5 * i, -24 - 6 * k, 6 + 1.2 * k), BLUE if k > .05 else SLATE)


@loop(.6, (-26, -18, 126, 114))
def typing(p, t, c):
    b = wave(t, 2); shirt(p, c)
    with p.by(.9 * wave(t, 3), 2 + 1.2 * b, 1.5 * wave(t, 1), (50, 84)): skull(p); eyes(p, 'open', .8 * wave(t, 1, .25), .75); brows(p, -5, 38); mouth(p, 'teeth', y=70); cap(p); phones(p)
    for i in range(4): k = (t + i / 4) % 1; s = (-1, 1)[i % 2]; x, y = 50 + s * (46 + 24 * k), 78 - 96 * k + 60 * k * k; r = 9 * hump(k) ** .5; (r > 1.5) and [p.put(p.rr(x - r, y - r, x + r, y + r, 2.4), PAPER, .8, 0, .8), p.flat(p.ln([(x - r * .35, y + r * .1), (x, y - r * .4), (x + r * .35, y + r * .1)], r * .24), (SLATE, BLUE)[i // 2])]
    for s, a in ((-1, 0.), (1, .5)): y = 98 - 15 * abs(wave(t, 1, a / 2)); arm(p, [(50 + 40 * s, 92), (50 + 59 * s, 98), (50 + 45 * s, y)], c)
    p.put(p.rr(20, 78, 80, 108, 4), SLATE); p.put(p.rr(9, 104, 91, 111, 3), STEEL, .9, 0, .5); p.flat(p.rr(44, 87, 56, 99, 2), CYAN)


@loop(1.2, (-46, -84, 146, 114))
def party(p, t, c):
    b = abs(wave(t, 1)); COL = (GOLD, RED, CYAN, GREEN, PINK, BLUE); R = np.random.default_rng(4); Q = [(R.uniform(-.35, .8), R.uniform(.7, 1.15)) for _ in range(28)]
    def paper(I):
        for i in I: k = (t + i / 28) % 1; s = (-1, 1)[i % 2]; a, v = Q[i]; q = 1 - (1 - k) ** 2.4; scrap(p, 50 + s * (57 - 62 * a * q), 26 - 112 * v * q + 104 * k * k, 5.6 * min(1, 7 * k, 5 * (1 - k)), COL[i % 6], k * (1 + i % 2) + i * .13)
    paper(range(10)); shirt(p, c, -3 * b)
    with p.by(0, -6 * b, 6 * wave(t, 1), (50, 84)): skull(p); eyes(p, 'happy', y=50); brows(p, 2, 34); mouth(p, 'laugh', .9, y=66); cap(p); phones(p)
    for s in (-1, 1):
        x, y = 50 + 52 * s, 58 - 6 * b; arm(p, [(50 + 32 * s, 97), (50 + 50 * s, 88), (x, y)], c)
        with p.by(deg=16 * s, at=(x, y)): p.put(p.poly([(x - 4, y - 5), (x + 4, y - 5), (x + 10, y - 26), (x - 10, y - 26)]), (GOLD, CYAN)[s > 0], .9, .8, .8); p.flat(p.poly([(x - 6.5, y - 14), (x + 6.5, y - 14), (x + 8.2, y - 20), (x - 8.2, y - 20)]), RED)
    paper([i for i in range(10, 28) if Q[i][0] < .25])


@loop(1.0, (-74, -34, 116, 114))
def on_fire(p, t, c):
    """Our own scene for "this is on fire": his computer burns, he toasts a marshmallow over it."""
    b = wave(t, 1)
    for i in range(3): k = (t + i / 3) % 1; r = 9 * hump(k) ** .6; r > 1 and p.put(p.el(-46 + 5 * wave(k, 1, i / 3), 4 - 30 * k, r * 1.1, r), SLATE, .8, .8, .6)
    flame(p, -42, 74, 58, 72, t); p.put(p.poly([(-68, 60), (-18, 60), (-14, 98), (-72, 98)]), SLATE); p.flat(p.poly([(-62, 65), (-24, 65), (-21, 92), (-65, 92)]), NAVY); p.flat(p.ln([(-52, 73), (-46, 80)], 3.4) | p.ln([(-46, 73), (-52, 80)], 3.4) | p.ln([(-40, 73), (-34, 80)], 3.4) | p.ln([(-34, 73), (-40, 80)], 3.4) | p.cv(((-51, 89), (-43, 85), (-35, 89)), 3), CYAN); p.put(p.rr(-72, 98, 0, 107, 3), STEEL, .9, 0, .6); flame(p, -62, 101, 20, 26, t, .4); flame(p, -14, 101, 22, 30, t, .1)
    shirt(p, c)
    with p.by(0, .8 * b, 0): skull(p); eyes(p, 'open', -.85, .1, .42); brows(p, 0, 33, 1, 0); mouth(p, 'smile', y=70); cap(p); phones(p)
    p.put(p.ln([(26, 92), (-26, 32 + 2 * b)], 4), S.WOOD, .8, 0, 0)
    with p.by(deg=-40, at=(-28, 30 + 2 * b)): p.put(p.rr(-36, 24 + 2 * b, -19, 37 + 2 * b, 4), PAPER, .9, 0, .8); p.flat(p.rr(-36, 34 + 2 * b, -19, 37.5 + 2 * b, 1.5), S.WOOD)
    arm(p, [(20, 104), (8, 110), (17, 83 + b)], c)


@loop(1.2, (-22, -36, 122, 135))
def loading(p, t, c):
    """Eight blocks go round for ever, the player follows them with his eyes. The bar is stuck at 99 %."""
    n = int(t * 8 + 1e-6)
    with p.readable(50):
        for i in range(8):
            a = math.radians(45 * i - 90); d = (n - i) % 8; q = (CYAN, (96, 172, 216), (84, 134, 180))[d] if d < 3 else SLATE; r = 8.6 if d == 0 else 7; x, y = 50 + 56 * math.cos(a), 38 + 56 * math.sin(a); p.put(p.rr(x - r, y - r, x + r, y + r, 3), q, .9, .8, .8)
        a = math.radians(45 * n - 90)
        with p.by(0, -3, 0, (50, 44), .72): skull(p); eyes(p, 'open', math.cos(a), math.sin(a), .22); brows(p, 3, 34); mouth(p, 'flat', 0.2, y=70); cap(p); phones(p)
        p.put(p.rr(-10, 108, 110, 128, 6), NAVY, 1, 0, 0); w = 74 - 5 * (1 - abs(2 * ((t + .5) % 1) - 1)); p.flat(p.rr(-6, 112, -6 + w, 124, 3), GREEN)
        for x in (77, 86): p.flat(p.arc(x, 115.6, 2.4, 0, 360, 1.9) | p.ln([(x + 2.4, 115.6), (x + 1.8, 121.6)], 1.9), PAPER)
        p.flat(p.el(94.4, 115, 1.7) | p.el(101, 121, 1.7) | p.ln([(94.6, 122), (100.8, 114)], 1.6), PAPER)


# ---------- the second set: eight more of the player, a block cat, a small robot
def pose(t, *K):
    """A value that runs softly from key to key: (time, value). The last key runs on into the first one, so the loop closes."""
    K = [(K[-1][0] - 1, K[-1][1]), *K, (K[0][0] + 1, K[0][1])]
    for (a, u), (b, v) in zip(K, K[1:]):
        if a <= t < b: return u + (v - u) * O.smooth((t - a) / (b - a))
mix = lambda a, b, k: tuple(u + (v - u) * k for u, v in zip(a, b))
def burst(p, x, y, r, q, A, col=GOLD, w=5.):
    """Short lines that fly away from a hit. q 0 to 1: how far it is over. A: the directions in degrees."""
    if 0 <= q < 1:
        for a in np.radians(A): p.put(p.ln([(x + math.cos(a) * (r + 9 * q), y + math.sin(a) * (r + 9 * q)), (x + math.cos(a) * (r + 5 + 15 * q), y + math.sin(a) * (r + 5 + 15 * q))], w * (1 - q) + .8), col, .8, 0, 0)
def puff(p, x, y, r, col=PAPER): r > 1 and p.put(p.el(x - r * .5, y, r * .8) | p.el(x + r * .5, y + r * .1, r * .7) | p.el(x, y - r * .5, r * .7), col, .8, 0, .6)
def palm(p, x, y, deg=0., k=1.):
    """A flat hand, the fingers up."""
    with p.by(deg=deg, at=(x, y), sx=k): p.put(p.rr(x - 13, y - 5, x - 3, y + 6, 4), SKIN, .8, 0, .5); p.put(p.rr(x - 8, y - 19, x + 8, y + 9, 6), SKIN, .9, .8, .8); [p.flat(p.ln([(x + i, y - 16), (x + i, y - 6)], 1.7), INK) for i in (-2.8, 2.8)]
def quest(p, x, y, h, deg, col):
    if h > 3:
        with p.readable(x), p.by(deg=deg, at=(x, y)): p.put(p.arc(x, y - h * .22, h * .25, 175, 410, h * .19) | p.ln([(x + h * .16, y - h * .03), (x, y + h * .1), (x, y + h * .2)], h * .19) | p.el(x, y + h * .5, h * .125), col, 1, 0, .5)
def board(p, y, bend=0., lit=()):
    """A keyboard on the table, broken in the middle when it bends."""
    for s in (-1, 1):
        with p.by(deg=-s * bend, at=(50, y + 14)):
            p.put(p.poly([(50 + 56 * s, y), (50 + 60 * s, y + 18), (50, y + 18), (50, y)]), SLATE, .9, 0, .5)
            for j in range(2):
                for i in range(4): x = 50 + s * (7.5 + 12.6 * i + j * 1.4); p.flat(p.rr(x - 5, y + 2.8 + 7 * j, x + 5, y + 8 + 7 * j, 1.4), CYAN if (s, i) in lit else PAPER)


@loop(1.0, (-42, -46, 142, 122), .4)
def rage(p, t, c):
    """Fists up, down on the keyboard, the keys fly."""
    up = pose(t, (0, .75), (.2, 1.08), (.32, 1.), (.41, -.06), (.6, 0), (.8, .3)); hit = hump((t - .38) / .26); q = (t - .4) % 1; z = 1.6 * wave(t, 5); HOT = (240, 116, 92); shirt(p, c, 4 * hit)
    for s in (-1, 1):
        for i in range(2): k = (t + i / 2 + (s > 0) * .2) % 1; puff(p, 50 + s * (52 + 26 * k), 34 - 34 * k, 10 * hump(k) ** .7)
    with p.by(z, 9 * hit - 5 * up, 3 * hit - 4 * up, (50, 84), 1 + .05 * hit, 1 - .07 * hit + .03 * up):
        p.put(p.rr(14, 14, 86, 82, 11), HOT); eyes(p, 'open', .1, .55 - .5 * up, y=52); brows(p, -8, 40); mouth(p, 'howl' if up > .4 else 'teeth', .5 + .5 * up, y=71); cap(p, -10 * hump((t - .42) / .26)); phones(p)
    board(p, 98 + 2 * hit, 15 * hit)
    for i, (a, v) in enumerate(((-.95, .8), (-.6, 1.1), (-.3, 1.3), (.3, 1.2), (.65, .95), (1., 1.05))):
        if q < .56: k = q / .56; r = 8 * min(1, 5 * (1 - k)); x, y = 50 + 24 * a / abs(a) + 66 * a * k, 94 - 176 * v * k + 170 * k * k; scrap(p, x, y, r, (PAPER, CYAN)[i % 2], .1 * i + k * (1 + i % 2) * .5)
    for s in (-1, 1): arm(p, [(50 + 33 * s, 99), (50 + (50 + 8 * up) * s, 92 - 34 * up), (50 + (25 + 27 * up) * s, 95 - 98 * up)], c); burst(p, 50 + 25 * s, 96, 13, q / .2, (-90 + 62 * s, -90 + 20 * s))


@loop(1.4, (-40, -60, 150, 114), .14)
def wait_what(p, t, c):
    k = pose(t, (0, 0), (.07, -.3), (.2, 1.15), (.28, 1), (.88, 1), (.98, 0)); shirt(p, c)
    for x, y, h, t0, d, col in ((-14, 6, 34, .16, -16, CYAN), (22, -33, 40, .25, -4, GOLD), (124, 22, 34, .34, 14, CYAN)): v = O.back((t - t0) / .14, 2.2) * (1 - O.smooth((t - .86) / .1)) if t > t0 else 0; quest(p, x, y - 3 * wave(t, 2, x / 90) - 4 * v, h * v, d + 5 * wave(t, 1, x / 90), col)
    with p.by(2 * k, 2 * abs(k), 17 * k, (50, 84)):
        skull(p); eye(p, 33, 52, 'open', .1, 0, .5 * max(0, k)); eye(p, 64, 50, 'wide' if k > .5 else 'open'); brows(p, 0, 35, -4 * k, 4 * k); mouth(p, 'o', .25, 44, 71) if k > .5 else mouth(p, 'flat', .8); cap(p, -3 * max(0, k - 1) * 8); phones(p)


@loop(1.2, (-32, -22, 132, 122), .4)
def slow_clap(p, t, c):
    """One clap, no smile."""
    d = pose(t, (0, .95), (.2, 1.12), (.39, 0), (.58, 0), (.95, .93)); hit = hump((t - .37) / .2); shirt(p, c)
    with p.by(0, 3 * hit - 2 * d, -5 + 3 * hit, (50, 84)): skull(p); eyes(p, 'open', 0, -.05, .52); brows(p, 0, 34, -2, 5); p.flat(p.cv(((37, 71), (48, 72), (58, 67)), 4.6), INK); cap(p); phones(p)
    for s in (-1, 1):
        x, y = 50 + s * (8 + 40 * d), 97 - 7 * d; p.put(p.ln([(50 + 33 * s, 99), (50 + (48 + 14 * d) * s, 111 - 3 * d), (x + 5 * s, y + 9)], 17), c)
        with p.by(at=(x, y), sx=-s, sy=1): palm(p, x, y, -6 + 22 * d, 1.12)
    burst(p, 50, 90, 24, (t - .39) / .26, (-150, -122, -58, -30))


@loop(1.4, (-18, -14, 161, 142), .36)
def mic_drop(p, t, c):
    """The arm goes out, the hand opens, the microphone falls. The next one comes from behind his back."""
    def mic(x, y, deg, k=1.):
        if k > .1:
            with p.by(deg=deg, at=(x, y), sx=k): p.put(p.poly([(x - 5, y - 18), (x + 5, y - 18), (x + 7, y + 8), (x - 7, y + 8)]), SLATE, .9, .8, .6); p.put(p.el(x, y + 15, 11.5), STEEL, .9, .8, .8); p.put(p.rr(x - 9, y + 5, x + 9, y + 10, 2), GOLD, .7, 0, 0)
    e = pose(t, (0, 1), (.1, 1.08), (.2, 1), (.58, 1), (.7, 0), (.78, 0), (.93, 1.06)); L = .14; x, y = 80 + 48 * e, 98 - 62 * e + 10 * hump(e); open_ = L < t < .7; cool = O.smooth((t - .32) / .12) * (1 - O.smooth((t - .74) / .14))
    p.put(p.ln([(76, 99), (74 + 30 * e, 102 - 16 * e), (x, y + 4)], 17), c)
    if L < t < .7:
        f = 126; u = (t - L) / .22
        if u < 1: mic(x, y + 14 + (f - 23 - y) * u * u, 40 * u)
        elif u < 1.8: v = (u - 1) / .8; mic(128 + 5 * v, f - 9 - 24 * hump(v), 40 + 50 * v)
        else: v = min(1, (u - 1.8) / .4); mic(133, f - 9 - 6 * hump(v), 90, 1 - O.smooth((t - .62) / .08))
    elif e > .15: mic(x, y + 14, 6 * wave(t, 1))
    burst(p, 128, 126, 15, (t - L - .22) / .16, (-172, -145, -35, -8))
    if open_:
        with p.by(deg=0, at=(x, y)): [p.put(p.ln([(x + 2, y), (x + 2 + 16 * math.cos(a), y + 16 * math.sin(a))], 6.5), SKIN, .8, 0, .5) for a in np.radians((-52, -18, 16, 50))]; p.put(p.rr(x - 9, y - 10, x + 8, y + 10, 5), SKIN, .8, .8, 0); p.flat(p.rr(x + 1, y - 8, x + 9, y + 8, 3), SKIN)
    else: fist(p, x, y)
    shirt(p, c)
    with p.by(-3 * cool, 1.5 * hump((t - .33) / .12) * 2, 3 - 11 * cool, (50, 84)): skull(p); eyes(p, 'open', .75 * (1 - cool), .25 * (1 - cool), .3 + .25 * cool); brows(p, 0, 34, 1, 1 + 5 * cool); mouth(p, 'grin', x=47, y=70); cap(p); phones(p)


@loop(.6, (-40, -12, 146, 146))
def panic_run(p, t, c):
    """Runs to the side his cap looks to, the arms over his head."""
    y = -6 * abs(wave(t, 1, .1)); hip = (56, 101 + y)
    for i in range(3): k = (t + i / 3) % 1; puff(p, 88 + 44 * k, 134 - 12 * k, 10 * hump(k) ** .7)
    for i, (x, h) in enumerate(((104, 40), (112, 70), (102, 98))): k = (t * 2 + i * .37) % 1; p.put(p.ln([(x + 14 * k, h), (x + 14 * k + 20 * hump(k), h)], 4.4), PAPER, .8, 0, 0)
    for i, a in ((-1, .5), (1, 0.)):
        f = 2 * math.pi * (t + a); up = max(0, math.sin(f)); x, h = 54 + 29 * math.cos(f), 131 - 22 * up; K = ((hip[0] + x) / 2 - 11 - 6 * up, (hip[1] + h) / 2 - 5 * up); p.put(p.ln([hip, K, (x, h)], 14), shade(NAVY) if i < 0 else NAVY)
        with p.by(deg=26 * math.cos(f) * up - 34 * (math.cos(f) > 0) * math.cos(f), at=(x, h)): p.put(p.rr(x - 15, h - 5, x + 7, h + 6, 4), PAPER, dark=.7)
    with p.by(-4, y, -13, (50, 100)):
        for s in (-1, 1): w = wave(t, 1, .25 + (s > 0) * .5); arm(p, [(50 + 16 * s, 78), (50 + (40 + 3 * w) * s, 62 + 6 * w), (50 + (43 + 9 * w) * s, 27 + 14 * w)], c)
        p.put(p.poly(curve([(32, 64), (68, 64), (69, 103), (33, 103)], n=6)), c); p.flat(p.rr(40, 80, 49, 89, 1.5), PAPER)
        with p.by(0, 1, 4 * wave(t, 1), (50, 66), .74, .74): skull(p); eyes(p, 'wide', -.35 + .2 * wave(t, 2), .1, y=48); brows(p, 6, 29); mouth(p, 'howl', .75 + .25 * wave(t, 2), 47, 71); cap(p, -4 - 4 * abs(wave(t, 1))); phones(p)
    for i in range(3): k = (t + i / 3) % 1; drop(p, 92 + 38 * k, 34 - 24 * hump(k) + 14 * i * k, 6 * hump(k) ** .6, 65)


@loop(1.4, (-24, -20, 122, 134), .3)
def popcorn(p, t, c):
    """Eats without looking away: left, right, left."""
    def corn(x, y, r): p.put(p.el(x - r * .5, y, r * .7) | p.el(x + r * .5, y - r * .1, r * .66) | p.el(x, y - r * .6, r * .66), PAPER, .75, 0, .6); p.flat(p.el(x, y - r * .1, r * .3), GOLD)
    k = pose(t, (0, 0), (.08, -.1), (.26, 1), (.36, 1), (.54, 0)); look = pose(t, (0, -.85), (.42, -.85), (.5, .85), (.92, .85)); chew = wave((t - .36) / .6, 4) if .36 < t < .96 else 0; shirt(p, c)
    with p.by(1.5 * look, 2 - 1.5 * hump((t - .3) / .2), 3 * look, (50, 84)):
        skull(p); eyes(p, 'wide', look, .05, y=48); brows(p, 2, 29, 1, 1); mouth(p, 'o', .7) if .18 < t < .34 else p.flat(p.cv(((37, 68 + 1.6 * chew), (48, 71.5 - 2.4 * chew), (59, 68 + 1.6 * chew)), 4.6), INK)
        if .34 < t < .98: p.flat(p.el(27, 69 - 1.5 * chew, 5, 4) | p.el(69, 69 + 1.5 * chew, 5, 4), (250, 150, 130))
        cap(p); phones(p)
    x, y = 75 - 20 * k + 12 * hump(k), 97 - 22 * k
    if k <= .3: arm(p, [(85, 99), (102, 112 - 8 * k), (x, y)], c)
    for a, b in ((24, 88), (35, 83), (47, 86), (57, 82), (67, 88)): corn(a - 2, b + 9, 8.5)
    m = p.poly([(12, 98), (76, 98), (68, 129), (20, 129)]); p.put(m, RED, 1, 0, .8); [p.flat(p.poly([(a, 98), (a + 10.6, 98), (44 + (a - 44 + 10.6) * .75, 129), (44 + (a - 44) * .75, 129)]) & m, PAPER) for a in (22.6, 43.8, 65)]; p.put(p.rr(9, 95, 79, 102, 3), PAPER, .8, 0, .4)
    arm(p, [(16, 99), (3, 115), (18, 117)], c)
    if k > .3: arm(p, [(85, 99), (98, 104 - 8 * k), (x, y)], c); t < .33 and corn(x - 7, y - 9, 8)
    for i, (a, v) in enumerate(((-16, 24), (10, 34), (22, 20))): q = (t - .1 - .03 * i) / .34; 0 < q < 1 and corn(52 + a * q * 1.4, 84 - v * 4 * q * (1 - q) + 8 * q, 6 * min(1, 5 * (1 - q)))


@loop(1.4, (-20, -26, 148, 116), .13)
def salute(p, t, c):
    k = pose(t, (0, .1), (.05, -.08), (.16, 1.1), (.24, 1), (.76, 1), (.9, 0)); up = O.clamp(k); z = .5 * wave(t, 6) * (.25 < t < .75); shirt(p, c, -4 * up)
    with p.by(z, -6 * up, 2 - 5 * up, (50, 84), 1 - .02 * up, 1 + .04 * up): skull(p); eyes(p, 'open', 0, -.1, .12 + .5 * (1 - up)); brows(p, -3, 35); mouth(p, 'flat', 1); cap(p); phones(p)
    x, y = 58 + 46 * k + 16 * hump(up), 102 - 76 * k; p.put(p.ln([(82, 100 - 4 * up), (112 + 19 * up, 109 - 43 * up), (x + 8 * up, y + 5)], 17), c)
    with p.by(at=(x, y), sx=-1, sy=1): palm(p, x, y, 78 - 14 * up, 1.2)
    burst(p, 90, 12, 14, (t - .16) / .22, (-120, -80, -40))


@loop(.9, (-28, -92, 128, 114), .22)
def big_brain(p, t, c):
    """The brain grows out of the cap, it glows, he knows it."""
    g = pose(t, (0, .98), (.1, .9), (.24, 1.16), (.34, 1.05), (.5, 1.1), (.7, 1.)); hot = (g - .9) / .26; GLOW = ((255, 206, 70), (255, 236, 150)); shirt(p, c)
    for i in range(7): a = math.radians(-180 + 30 * i); r = 62 + 4 * (i % 2) + 7 * hot; p.put(p.ln([(50 + math.cos(a) * r, -3 + math.sin(a) * r), (50 + math.cos(a) * (r + 9), -3 + math.sin(a) * (r + 9))], 6), GOLD, .8, 0, 0)
    for col, r in zip(GLOW, (55, 48)): p.put(p.el(50, -3, r * g, r * .92 * g), col, 0, 0, 0)
    with p.by(0, 0, 0, (50, 28), g, g * .9):
        m = np.zeros((p.n, p.n), bool)
        for x, y, r in ((14, 6, 17), (24, -16, 19), (44, -28, 18), (64, -26, 18), (80, -12, 18), (88, 8, 16), (50, 2, 36)): m |= p.el(x, y, r)
        p.put(m, PINK, 1, 1, 1.2); d = shade(PINK); [p.flat(p.cv(q, 4.4) & m, d) for q in (((50, -44), (46, -30), (54, -18), (48, 0), (51, 12)), ((8, -4), (20, -6), (26, 4), (22, 14)), ((22, -30), (32, -22), (28, -12), (38, -4)), ((94, -2), (80, -2), (76, 8), (80, 16)), ((78, -28), (68, -18), (74, -10), (62, 0)))]
    skull(p); phones(p); p.flat(p.rr(20, 18, 80, 24, 3), light(SKIN)); s = 2.5 * wave(t, 1)
    eyes(p, 'open', .25, -.35, .36, y=48); brows(p, 0, 33, 0, 5); p.flat(p.cv(((36, 67), (46, 73), (56, 71), (62, 64)), 4.8), INK)
    with p.by(2, -51 - 58 * (g - 1) - 11 * hump((t - .22) / .26), 10 + s, (50, 10), .5): cap(p)


# ---------- the cat: a grey block with a collar in the colour of the shirt
FUR = (146, 158, 190); LEAF = (188, 236, 104)
def strokes(p, L, w):
    """Many straight lines on one mask: a mask for each would cost as much as a whole part."""
    im = Image.new('1', (p.n, p.n)); D = ImageDraw.Draw(im); w *= p.k * math.sqrt(abs(np.linalg.det(p.M[:2, :2]))); r = w / 2
    for q in L: Q = [tuple(v) for v in p.px(q)]; D.line(Q, 1, max(1, round(w))); [D.ellipse((x - r, y - r, x + r, y + r), fill=1) for x, y in Q]
    return np.array(im)
def cat_eye(p, x, y, kind='open', dx=0., dy=0., lid=0., pupil=.4):
    if kind == 'happy': p.flat(p.ln([(x - 10, y + 5), (x, y - 5), (x + 10, y + 5)], 5), INK); return
    if kind == 'shut': p.flat(p.cv(((x - 10, y), (x, y + 5), (x + 10, y)), 4.8), INK); return
    r = 15 if kind == 'wide' else 12; p.flat(p.rr(x - r - 2, y - r - 2, x + r + 2, y + r + 2, 9), INK); m = p.rr(x - r, y - r, x + r, y + r, 8); p.flat(m, LEAF); w = 2.6 + (r - 6) * pupil; h = r * .84; u, v = x + dx * (r - w), y + dy * (r - h) * 1.6; p.flat(p.rr(u - w, v - h, u + w, v + h, min(w, 7)) & m, INK); p.flat(p.rr(u - w + 1, v - h + 2, u - w + 1 + 2 + 3 * pupil, v - h + 5 + 2 * pupil, 1.2) & m, (255, 255, 255))
    if lid > 0: d = y - r - 2 + lid * (2 * r + 2); p.flat(p.rr(x - r - 2, y - r - 2.4, x + r + 2, d, 3), shade(FUR)); p.flat(p.ln([(x - r, d), (x + r, d)], 3), INK)


def cat_head(p, kind='open', dx=0., dy=0., lid=0., pupil=.4, say='calm', face=0., ears=0., k=1.):
    """face: how far eyes and mouth slide down on the block, for a nod. ears: degrees they fall to the side. say: calm smile open tongue flat."""
    for s in (-1, 1):
        with p.by(deg=s * ears, at=(50 + 28 * s, 14)): p.put(p.poly([(50 + 40 * s, 24), (50 + 36 * s, -17), (50 + 30 * s, -17), (50 + 7 * s, 16)]), FUR); p.flat(p.poly([(50 + 34 * s, 14), (50 + 32 * s, -7), (50 + 17 * s, 12)]), PINK)
    p.put(p.rr(6, 8, 94, 74, 15), FUR); p.flat(strokes(p, [[(x, 11), (x, 11 + h + face * .4)] for x, h in ((39, 6), (50, 11), (61, 6))], 5), SLATE); Y = face
    p.flat(strokes(p, [[(50 + 41 * s, y + Y * .8), (50 + 31 * s, 58 + Y * .8 + (y - 58) * .5)] for y in (54, 61) for s in (-1, 1)], 2.2), INK); [cat_eye(p, 50 + 21 * s, 39 + Y, kind, dx, dy, lid, pupil) for s in (-1, 1)]
    p.flat(p.rr(31, 51 + Y, 69, 70 + min(Y, 1), 8), PAPER); p.flat(p.poly(curve([(44, 51 + Y), (56, 51 + Y), (50, 57 + Y)])), INK); p.flat(p.poly(curve([(45.6, 52 + Y), (54.4, 52 + Y), (50, 55.6 + Y)])), PINK)
    if say == 'open': m = p.poly(curve([(39, 60 + Y), (50, 61 + Y), (61, 60 + Y), (57, 62 + 7 * k + Y), (50, 63 + 9 * k + Y), (43, 62 + 7 * k + Y)])); p.flat(p.flatgrow(m), INK); p.flat(p.el(50, 63 + 8 * k + Y, 6, 4 * k) & m, TONGUE)
    elif say == 'flat': p.flat(p.ln([(42, 64 + Y), (58, 64 + Y)], 3.6), INK)
    else:
        if say == 'tongue': p.flat(p.rr(45, 61 + Y, 55, 72 + Y, 4), INK); p.flat(p.rr(46.8, 61 + Y, 53.2, 70 + Y, 3), TONGUE)
        d = 3 if say == 'smile' else 0; p.flat(p.cv(((39 - d, 60 + Y - d), (44, 64.5 + Y), (50, 60 + Y), (56, 64.5 + Y), (61 + d, 60 + Y - d)), 3.6), INK)


def cat_tail(p, P):
    q = curve(P, False, 10); m = p.ln(q, 11); p.put(m, FUR); p.flat(p.ln(q[-9:], 11) & m, SLATE)
def collar(p, c, x=50, y=80, w=27, d=0.): p.put(p.rr(x - w, y - 5, x + w, y + 5, 4), c, .8, .7, .5); p.put(p.rr(x - 5.5 + d, y + 1, x + 5.5 + d, y + 12, 3), GOLD, .8, .6, .6)
def paw(p, x, y, r=9.): p.put(p.rr(x - r, y - r * .8, x + r, y + r * .8, r * .6), PAPER, .9, 0, .7); p.flat(strokes(p, [[(x + i, y + r * .1), (x + i, y + r * .5)] for i in (-r * .3, r * .3)], 1.8), INK)
def cat_sits(p, c, t, tail=0.):
    cat_tail(p, [(70, 106), (98, 109), (108, 88), (104 + tail, 64), (112 + 2 * tail, 48)]); p.put(p.rr(20, 64, 80, 116, 16), FUR); p.flat(p.rr(37, 84, 63, 112, 10), light(FUR)); paw(p, 36, 111, 10); paw(p, 64, 111, 10); collar(p, c)


@loop(1.5, (-20, -40, 132, 124), .22)
def cat_stare(p, t, c):
    """Comes closer and closer, never blinks. Only the tail lives."""
    k = pose(t, (0, 0), (.1, -.08), (.26, .55), (.4, .55), (.56, 1.06), (.64, 1), (.86, 1), (.97, 0)); cat_sits(p, c, t, 6 * wave(t, 3))
    with p.by(0, 10 * k, 7 * O.smooth((t - .66) / .06) * (1 - O.smooth((t - .86) / .08)), (50, 74), 1 + .3 * k): cat_head(p, 'wide', 0, 0, 0, .06 + .94 * O.clamp(k), 'flat', 0, -4 * k)


@loop(1.5, (-20, -30, 126, 124), .36)
def cat_nod(p, t, c):
    d = pose(t, (0, 0), (.14, -.45), (.4, 1.08), (.48, 1), (.62, 1), (.88, -.05)); e = O.clamp(d); cat_sits(p, c, t, 4 * wave(t, 1))
    with p.by(0, 13 * d, 0, (50, 74), 1 + .05 * e, 1 - .1 * d): cat_head(p, 'shut' if d > .55 else 'open', 0, .2 * d, .42 + .5 * e, .55, 'smile', 6 * d, 9 * e)


@loop(1.1, (-46, -24, 150, 142), .72)
def cat_cup(p, t, c):
    """A look at you, a push, a crash. He is not sorry."""
    def cup(x, y, deg, k=1.):
        if k > .05:
            with p.by(deg=deg, at=(x, y), sx=k): p.put(p.arc(x + 14, y - 1, 7, -100, 100, 5), PAPER, .9, 0, 0); p.put(p.rr(x - 14, y - 16, x + 14, y + 16, 5), PAPER); p.flat(p.rr(x - 14, y - 3, x + 14, y + 7), RED)
    x = pose(t, (0, 79), (.08, 79), (.15, 86), (.36, 86), (.5, 107), (.96, 107)); f = (t - .5) / .22; d = pose(t, (0, 0), (.08, 0), (.15, 1), (.22, .2), (.34, .2), (.5, 1), (.58, 1), (.72, 0)); hand = x - 23 - 14 * (1 - d) if t < .6 else 42 + 41 * d
    smug = O.smooth((t - .6) / .1) * (1 - O.smooth((t - .9) / .08)); you = .19 < t < .34 or t > .56; turn = pose(t, (0, 2), (.1, 4), (.22, -7), (.32, -7), (.5, 8), (.64, -5), (.88, -5))
    with p.by(-31, 5, 0, (50, 80), 1.02): p.put(p.rr(22, 62, 78, 100, 14), FUR); collar(p, c, 50, 79)
    if t > .72: r = O.back((t - .72) / .08) * (1 - O.smooth((t - .9) / .08)); r > .2 and p.put(p.el(122, 134, 18 * r, 4.5 * r), S.WOOD, .8, 0, 0); [scrap(p, 122 + a * 20 * O.clamp((t - .72) / .1), 129 - b * hump((t - .72) / .18), 8 * r, col, a) for a, b, col in ((-.8, 18, PAPER), (-.25, 36, RED), (.35, 28, PAPER), (.75, 14, PAPER))]
    p.put(p.rr(-43, 88, 100, 101, 4), S.WOOD); p.put(p.rr(-34, 101, -22, 137, 3) | p.rr(77, 101, 89, 137, 3), shade(S.WOOD), .9, 0, .4)
    if t < .5: cup(x, 72, 5 * d * (t < .3))
    elif f < 1: cup(107 + 12 * f, 72 + 6 * f + 42 * f * f, 12 + 130 * f)
    elif t > .88: q = (t - .88) / .1; cup(79, 72 - 12 * (1 - O.smooth(q)), 0, O.back(q, 1.5))
    with p.by(-31, 5, turn, (50, 80), 1.02): cat_head(p, 'open', 0 if you else .85, 0 if you else .3, .2 + .32 * smug, .5, 'smile' if smug > .4 else 'calm', 0, 3 * smug)
    p.put(p.ln([(4, 84), (hand / 2 + 2, 76), (hand, 80)], 14), FUR); paw(p, hand + 1, 80, 10); burst(p, 122, 130, 13, (t - .72) / .14, (-150, -90, -30))


@loop(.6, (-34, -34, 134, 118))
def cat_type(p, t, c):
    """Both paws as fast as they go, the tongue out."""
    b = wave(t, 1); p.put(p.rr(20, 64, 80, 110, 14), FUR); collar(p, c, 50, 80, 27, 3 * b)
    with p.by(3 * b, 2 + 2.5 * wave(t, 2, .25), 7 * b, (50, 84)): cat_head(p, 'wide', .35 * b, .6, 0, .75, 'tongue', 2, 5)
    board(p, 98, 0, {(-1, 1), (-1, 2)} if b > .3 else {(1, 1), (1, 2)} if b < -.3 else ())
    for i in range(4): k = (t + i / 4) % 1; s = (-1, 1)[i % 2]; scrap(p, 50 + s * (50 + 22 * k), 88 - 112 * k + 66 * k * k, 9 * hump(k) ** .5, (PAPER, CYAN)[i // 2], .06 * i + .5 * k)
    for s in (-1, 1): h = max(0, 1 - 1.5 * max(0, -s * b)) if -s * b > 0 else 1.; y = 100 - 36 * h * (.55 + .45 * max(0, s * b)); p.put(p.ln([(50 + 26 * s, 90), (50 + 41 * s, 92 - 10 * h), (50 + 29 * s, y + 3)], 14), FUR); paw(p, 50 + 29 * s, y, 10)


@loop(1.5, (-20, -46, 138, 116))
def cat_sleep(p, t, c):
    """The lids fall, the head falls after them. Then he wakes with a start and it begins again."""
    d = pose(t, (0, .2), (.1, .62), (.16, .4), (.3, 1.1), (.37, .96), (.44, 1.02), (.82, 1), (.9, -.22)); up = .84 < t < .97; b = wave(t, 2)
    cat_tail(p, [(92, 104), (118, 106), (126, 92), (116, 82 + b)]); p.put(p.rr(-2, 66 - .8 * b, 110, 112, 20), FUR); [p.flat(p.ln([(x, 70), (x, 80)], 5), SLATE) for x in (88, 99)]; collar(p, c, 46, 84, 30)
    with p.by(-2, 27 * d, -7 * max(0, d) + 4 * up, (50, 74), 1 + .05 * hump((t - .28) / .12), 1 - .1 * hump((t - .28) / .12)): cat_head(p, 'wide' if up else 'shut' if .2 < t < .85 else 'open', 0, 0, 0 if up else .5 + .6 * t * (t < .5), .1 if up else .6, 'calm', 2 * max(0, d), 16 * max(0, d) - 8 * up)
    paw(p, 14, 106, 10); paw(p, 82, 106, 10)
    for i in range(3):
        k = (t - .3 - .13 * i) / .5; q = 13 * hump(k) ** .6 * (.6 + .5 * k) * (1 - O.smooth((t - .82) / .06)); x, y = 88 + 28 * k, 22 - 48 * k
        if q > 1.5:
            with p.readable(x): p.put(p.ln([(x - q * .6, y - q * .7), (x + q * .6, y - q * .7), (x - q * .6, y + q * .7), (x + q * .6, y + q * .7)], 1.2 + q * .32), BLUE, .8, 0, 0)


@loop(.9, (-30, -58, 130, 142), .2)
def cat_jump(p, t, c):
    """Down, up, all fours in the air, down again."""
    u = (t - .2) / .56; h = 4 * u * (1 - u) if 0 < u < 1 else 0; q = pose(t, (0, .1), (.12, 1), (.22, -.7), (.48, 0), (.7, -.45), (.8, .9), (.92, -.12)); y = -46 * h; a = O.smooth(h * 1.6)
    for s in (-1, 1): v = (t - .76) / .3 if t > .5 else (t + .24) / .3; 0 < v < 1 and puff(p, 50 + s * (26 + 26 * v), 132 - 6 * v, 10 * hump(v) ** .6)
    for i, (x, z, r) in enumerate(((-12, 2, 15), (112, -6, 17), (6, -40, 12), (98, -44, 12))): k = (t - .3 - .05 * i) / .42; star(p, x, z - 6 * k, r * hump(k), (GOLD, CYAN)[i % 2], 90 * k)
    with p.by(0, y, 5 * wave(t, 1, .1) * a, (50, 134), 1 + .15 * q, 1 - .19 * q):
        cat_tail(p, [(62, 112), (86, 116 - 4 * a), (96, 100 - 10 * a), (92 + 6 * a, 82 - 14 * a)])
        for s in (-1, 1): p.put(p.ln([(50 + 12 * s, 112), (50 + (15 + 9 * a) * s, 128 - 3 * a)], 14), FUR); paw(p, 50 + (16 + 13 * a) * s, 130 - 4 * a, 9.5)
        p.put(p.rr(28, 72, 72, 122, 14), FUR); p.flat(p.rr(39, 92, 61, 118, 9), light(FUR))
        for s in (-1, 1): e = (50 + (33 + 11 * a) * s, 104 - 48 * a); p.put(p.ln([(50 + 17 * s, 88), (50 + (32 + 5 * a) * s, 95 - 16 * a), e], 13), FUR); paw(p, *e, 9)
        collar(p, c, 50, 82, 22)
        with p.by(0, 6 * max(0, q), 0, (50, 78), .8): cat_head(p, 'happy', say='open', k=.6 + .5 * a, ears=-6 * a + 8 * max(0, q))


# ---------- the robot: a white box with a screen for a face, ears and chest in the colour of the shirt
SHELL = (226, 234, 248); GLOW = (110, 236, 255)
def claw(p, x, y, deg=0., wide=1.):
    """A gripper that is open to the right at 0 degrees."""
    with p.by(deg=deg, at=(x, y)): p.put(p.arc(x, y, 8, 48 * wide, 360 - 48 * wide, 6.4), SLATE, .9, .6, .6)
def limb(p, P, w=9.): p.put(p.ln(P, w), STEEL, .9, .6, .8); p.put(p.el(*P[1], w * .72), SLATE, .8, 0, .5)
def bot_body(p, c, y=0.): p.put(p.rr(42, 66 + y, 58, 84 + y, 2), SLATE, .9, 0, .6); p.put(p.rr(19, 80 + y, 81, 140, 12), SHELL, clip=p.rr(-60, -60, 160, 112 + max(0, y))); p.put(p.rr(34, 90 + y, 66, 104 + y, 4), c, .8, .7, .6)
def bot_head(p, c, screen=NAVY, lamp=RED, mast=0.):
    with p.by(deg=mast, at=(50, 6)): p.put(p.ln([(50, 8), (50, -11)], 5), SLATE, .9, 0, 0); p.put(p.el(50, -15, 7), lamp, .9, .8, .6)
    for s in (-1, 1): p.put(p.rr(*sorted((50 + 42 * s, 50 + 55 * s))[:1], 26, max(50 + 42 * s, 50 + 55 * s), 52, 5), c, .9, .7, .6)
    p.put(p.rr(6, 4, 94, 74, 15), SHELL); p.put(p.rr(15, 13, 85, 65, 9), screen, .7, 0, 0)
def cross(p, x, y, r, col, w=6.): p.flat(p.ln([(x - r, y - r), (x + r, y + r)], w) | p.ln([(x + r, y - r), (x - r, y + r)], w), col)
def cog(p, x, y, r, n, deg, col):
    P = [(x + math.cos(a) * q, y + math.sin(a) * q) for i in range(n) for a, q in ((math.radians(deg + 360 / n * (i + j)), r * f) for j, f in ((-.32, .8), (-.2, 1.), (.2, 1.), (.32, .8)))]; p.put(p.poly(P), col, 1, .8, 1); h = p.el(x, y, r * .34); p.flat(p.flatgrow(h, 2), INK); p.flat(h, NAVY)
    for i in range(3): a = math.radians(deg + 120 * i); p.flat(p.el(x + math.cos(a) * r * .56, y + math.sin(a) * r * .56, r * .09), shade(shade(col)))
def heart(p, x, y, r, col=RED, deg=0., edge=.9):
    if r > 1.5: s = np.linspace(0, 2 * math.pi, 48, False); q = np.stack([16 * np.sin(s) ** 3, -(13 * np.cos(s) - 5 * np.cos(2 * s) - 2 * np.cos(3 * s) - np.cos(4 * s)) - 2], 1) * r / 16; a = math.radians(deg); p.put(p.poly(q @ np.array([(math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))]) + (x, y)), col, edge, .8, .8)


@loop(1.2, (-24, -58, 134, 114))
def bot_think(p, t, c):
    """Two gears turn in his head, tooth by tooth."""
    n = math.floor(3 * t + 1e-6); a = 30 * (n + O.back((3 * t - n) / .55, 2.)); j = hump((3 * t - n) / .5); bot_body(p, c)
    with p.by(0, -1.2 * j, 5 + 1.5 * wave(t, 1), (50, 78)):
        cog(p, 82, -29, 19, 6, 30 - 2 * a, ORANGE); cog(p, 40, -2, 36, 12, a, GOLD)
        for s in (-1, 1): p.put(p.rr(min(50 + 42 * s, 50 + 55 * s), 26, max(50 + 42 * s, 50 + 55 * s), 52, 5), c, .9, .7, .6)
        p.put(p.rr(6, 4, 94, 74, 15), SHELL); p.put(p.rr(15, 13, 85, 65, 9), NAVY, .7, 0, 0); q = hump((t - .62) / .1)
        for x, h in ((34, 9), (64, 6)): h = max(1.6, h * (1 - q)); p.flat(p.rr(x + 3 - 7, 30 - h, x + 3 + 7, 30 + h, 3), GLOW)
        p.flat(p.ln([(58, 18), (76, 16)], 4), GLOW); [p.flat(p.el(38 + 13 * i, 53, 4.4), GLOW if i <= n else SLATE) for i in range(3)]
    limb(p, [(25, 95), (2, 106), (21, 82)]); claw(p, 29, 73 - j, -50)


@loop(1.0, (-46, -34, 150, 114), .1)
def bot_error(p, t, c):
    """A jolt, the head hangs on its spring, sparks and smoke. The screen keeps its colour: no flicker."""
    k = pose(t, (0, .9), (.08, -.75), (.2, 1.35), (.32, .75), (.44, 1.12), (.56, .95), (.7, 1.)); z = 3 * wave(t, 5) * (1 - O.smooth((t - .3) / .2)) * (t < .5); bot_body(p, c)
    for i in range(3): r = (t + i / 3) % 1; puff(p, 14 + 8 * wave(r, 1) - 14 * r, 2 - 32 * r, 13 * hump(r) ** .7, SLATE)
    p.put(p.ln([(50 + (8 * (-1) ** i if 0 < i < 6 else 0) + 1.6 * i * k, 84 - 3.2 * i) for i in range(7)], 4), STEEL, .8, 0, 0)
    with p.by(z + 4 * k, -5 + 2 * k, 15 * k, (50, 76)):
        bot_head(p, c, (112, 24, 44), GOLD, -30 * k); [cross(p, x, 33, 9.5, (255, 214, 214), 6.4) for x in (33, 67)]; p.flat(p.ln([(31, 56), (38, 51), (45, 57), (52, 51), (59, 57), (66, 52)], 4), (255, 214, 214)); p.flat(p.ln([(70, 13), (75, 22), (71, 27), (79, 36)], 2.4), INK)
    for x, y, t0, d in ((104, 2, .08, 0), (112, 60, .3, 60), (-16, 62, .46, 200), (108, 20, .68, 20)):
        q = (t - t0) / .24
        if 0 <= q < 1:
            with p.by(6 * math.cos(math.radians(d)) * q * 2, -5 * q, d * .3, (x, y), 1.25 * hump(.25 + .75 * q) ** .5): p.put(p.poly([(x - 2, y - 15), (x + 8, y - 13), (x + 3, y - 3), (x + 10, y - 2), (x - 6, y + 15), (x - 1, y + 2), (x - 8, y + 2)]), GOLD, .9, 0, 0)
            burst(p, x, y, 15, q, (d - 40, d + 10, d + 60), PAPER, 4.5)
    for s in (-1, 1): w = 10 * k * s + 4 * z; limb(p, [(50 + 29 * s, 92), (50 + 48 * s, 92 - w * .5), (50 + 56 * s, 78 - w)]); claw(p, 50 + 59 * s, 70 - w, -90 + 14 * s * k)


@loop(1.0, (-34, -52, 136, 114), .1)
def bot_love(p, t, c):
    """The hearts jump out of the screen, two beats like a real one."""
    b = pose(t, (0, 0), (.06, -.25), (.16, 1.1), (.28, .15), (.4, .8), (.56, 0)); bot_body(p, c)
    for i, (x, w) in enumerate(((-18, 12), (118, 13), (104, 9), (-6, 9))): k = (t + (.0, .45, .8, .6)[i]) % 1; heart(p, x + 5 * wave(k, 1), 34 - 66 * k, w * hump(k) ** .5, (RED, PINK)[i % 2], 14 * wave(k, 1))
    with p.by(0, -5 * max(0, b), 7 * wave(t, 1, .1), (50, 78), 1 + .02 * b, 1 + .03 * b):
        bot_head(p, c, lamp=PINK, mast=-14 * wave(t, 1)); p.flat(p.cv(((40, 54), (50, 60), (60, 54)), 4.6), GLOW); [p.flat(p.rr(x - 5, 52, x + 5, 56, 2), PINK) for x in (24, 76)]
        for s in (-1, 1): heart(p, 50 + 20 * s, 33 - 1.5 * b, 17 + 7 * b, RED, 8 * s); r = 17 + 7 * b; p.flat(p.el(50 + 20 * s - r * .45, 33 - r * .5, r * .16, r * .2), (255, 214, 214))
    y = 88 - 3 * b
    for s in (-1, 1): limb(p, [(50 + 29 * s, 94), (50 + 38 * s, 108), (50 + 15 * s, y + 6)]); claw(p, 50 + 8 * s, y + 3, -90 - 40 * s, .8)


@loop(1.5, (-22, -60, 122, 142), .62)
def bot_lift(p, t, c):
    """Holds the pile up with all he has, has to put it down, breathes, lifts it again."""
    h = pose(t, (0, 1), (.32, 1), (.46, 0), (.54, -.03), (.62, 0), (.74, 1.12), (.82, .97), (.9, 1)); q = pose(t, (0, .25), (.32, .3), (.46, 1), (.6, 1.25), (.74, -.35), (.84, .4)); z = 1.3 * wave(t, 6) * (h > .8); base = 128 - 118 * h; sway = 4 * wave(t, 2) * O.clamp(h) + 7 * hump((t - .7) / .2)
    def pile():
        for i, (w, col, d) in enumerate(((31, BLUE, 0), (28, PAPER, 2), (30, GOLD, -3), (27, PAPER, 3), (29, GREEN, -1))):
            x, y = 50 + d + z + sway * i * .5, base - 10.4 * i - 3 * i * hump((t - .74) / .12)
            with p.by(deg=sway * .5 * i / 4, at=(x, y)):
                if col == PAPER: p.put(p.rr(x - w, y - 9, x + w, y, 1.5), PAPER, .8, 0, .5); p.flat(p.ln([(x - w + 4, y - 4.5), (x + w - 4, y - 4.5)], 1.6), STEEL)
                else: p.put(p.rr(x - w, y - 9, x + w, y, 2.5) | p.rr(x - w, y - 12, x - w + 20, y - 4, 2.5), col, .8, .8, .7)
    P = lambda s: [(50 + 25 * s, 92 + 5 * q), (50 + (43 + 3 * (1 - h)) * s, 92 - 34 * O.clamp(h) + 6 * q), (50 + 33 * s + z, base - 1 + 5 * O.clamp(h))]
    if h > .5: pile()
    for s in (-1, 1): p.put(p.ln([(50 + 13 * s, 112), (50 + (20 + 4 * q) * s, 122 + 1.5 * q), (50 + 16 * s, 132)], 10), STEEL, .9, .6, .8); p.put(p.rr(50 + 18 * s - 13, 127, 50 + 18 * s + 13, 138, 5), SLATE, .9, .6, .6)
    with p.by(z * .5, 7 * q, 0, (50, 120), 1 + .04 * q, 1 - .04 * q):
        p.put(p.rr(27, 82, 73, 120, 10), SHELL); p.put(p.rr(38, 92, 62, 104, 4), c, .8, .7, .6)
        with p.by(0, 0, 0, (50, 84), .74):
            for s in (-1, 1): p.put(p.rr(min(50 + 42 * s, 50 + 55 * s), 26, max(50 + 42 * s, 50 + 55 * s), 52, 5), c, .9, .7, .6)
            p.put(p.rr(6, 4, 94, 74, 15), SHELL); p.put(p.rr(15, 13, 85, 65, 9), NAVY, .7, 0, 0)
            if h > .3: [p.flat(p.ln([(50 + 26 * s, 25), (50 + 12 * s, 33), (50 + 26 * s, 41)], 5.4), GLOW) for s in (-1, 1)]; p.flat(p.ln([(33 + 6.8 * i, 53 + (3 if i % 2 else -3)) for i in range(6)], 4), GLOW)
            else: [p.flat(p.rr(50 + 19 * s - 8, 31, 50 + 19 * s + 8, 37, 2.5), GLOW) for s in (-1, 1)]; p.flat(p.el(50, 53, 6, 5 + 2 * wave(t, 4)), GLOW)
    if h <= .5: pile()
    for s in (-1, 1): limb(p, P(s), 9.5); claw(p, *P(s)[2], -90 if h > .5 else 90 + 90 * s, .9)
    if h > .5: [drop(p, 50 + s * (44 + 14 * k), 40 + 2 * s - 12 * hump(k) + 16 * k * k, 6 * hump(k) ** .6, s * 50) for s, k in ((-1, (2 * t) % 1), (1, (2 * t + .5) % 1))]


# ---------- from the drawings to a loop
@functools.lru_cache(8)
def frames(name, z=1., color=None, flip=False):
    """(premultiplied RGBA frames with shadow, seconds of the loop, (w, h) without the shadow). Same size for every frame: the figure cannot jump."""
    f, sec, box, _ = LOOPS[name]; n = round(sec * RATE); k = UNIT * z * 3; F = []
    for i in range(n): p = Toon(box, k, flip); f(p, i / n, color or PURPLE); F.append(p.done())
    a = np.max([q[..., 3] for q in F], 0); x0, y0, x1, y1 = S.span(a > 8); F = [O.premult(O.shadow(q[y0:y1, x0:x1], EDGE, .42)) for q in F]; [q.setflags(write=False) for q in F]; return F, sec, (int(x1 - x0), int(y1 - y0))


# Words of a script. Words that are in nearly every line, or mean two things, have no reaction on purpose.
WORDS = dict(
    laugh='laugh laughing laughed lol lmao haha hahaha funny hilarious joke joking', cry='cry crying cried tears sob sobbing heartbroken heartbreaking devastated', facepalm='facepalm embarrassing embarrassed cringe dumb silly stupid idiot oops whoops',
    mindblown='mindblown mindblowing mind-blowing mind-blown insane unbelievable incredible genius', sweat='sweat sweating sweaty nervous anxious stressed stressful awkward', sleep='sleep sleeping asleep sleepy boring bored tired nap snoring yawn',
    shock='shock shocked shocking gasp speechless surprised surprising surprise omg', side_eye='sideeye side-eye suspicious sus sketchy shady doubtful skeptical', thumbs_up='thumbsup thumbs-up thumb awesome recommend recommended',
    dance='dance dancing danced dancer groove vibing', money_rain='moneyrain money-rain jackpot millionaire wealthy payday', think='pondering wondering hmm hmmm confusing puzzled', typing='typing typed keyboard',
    party='party celebrate celebrating celebration confetti hooray yay congrats congratulations birthday', on_fire='disaster catastrophe chaos chaotic panic meltdown on-fire', loading='loading buffering spinner lagging',
    rage='rage raging ragequit angry anger furious mad frustrated frustrating annoying annoyed', wait_what='waitwhat huh weird bizarre baffled baffling nonsense', slow_clap='slowclap clap clapping applause bravo sarcastic sarcasm', mic_drop='micdrop nailed nailed-it',
    panic_run='panicking panicked runaway fleeing scared terrified terrifying', popcorn='popcorn drama gossip entertaining', salute='salute saluting respect yes-sir honor honour loyal', big_brain='bigbrain clever brilliant mastermind brainy',
    cat_stare='unblinking judging glare glaring cat', cat_nod='nod nodding nodded agree agreed agreeing indeed', cat_cup='mischief mischievous naughty sabotage petty', cat_type='cat-typing typing-cat keyboard-cat', cat_sleep='drowsy dozing doze snooze exhausted exhausting falling-asleep fell-asleep', cat_jump='joy joyful overjoyed excited exciting thrilled woohoo jumping-for-joy',
    bot_think='ai-thinking robot-thinking bot-thinking computing calculating processing', bot_error='malfunction malfunctioning short-circuit robot-error ai-error hallucinate hallucinated hallucinating hallucination', bot_love='adore adored adorable in-love heart-eyes', bot_lift='heavy lifting heavy-lifting overload overloaded workload')
flat = lambda s: ''.join(c for c in str(s).lower().replace('_', '') if c.isalnum())
LOOK = {flat(k): k for k in LOOPS} | {flat(w): k for k, v in WORDS.items() for w in v.split()}


def find(word):
    """The loop for a word, a feeling or two words that belong together ("side eye", "on fire"), or None. Whole words only."""
    return LOOK.get(flat(word))
def named(s): return s if s in LOOPS else find(s)


# ---------- kind "gif"
@functools.lru_cache(8)
def reel(path, w, h, sec):
    """(RGBA frames, their end times, plays once in s): read from the file frame by frame, only as much as is shown. A frame time of 0 or 10 ms means 100 ms, as in browsers."""
    F, T, t = [], [], 0.
    with Image.open(path) as im:
        n = getattr(im, 'n_frames', 1); k = min(w / im.width, h / im.height); size = max(2, round(im.width * k)), max(2, round(im.height * k)); how = Image.NEAREST if k >= 3 else Image.LANCZOS          # small pixel art stays sharp
        for i in range(n):
            im.seek(i); q = im.convert('RGBA'); d = im.info.get('duration', 100) / 1000; t += d if d > .0101 else .1; T.append(t)          # the time is only known after the frame is read
            a = np.array(q).astype(np.float32); a[..., :3] *= a[..., 3:] / 255; a = np.stack([np.array(Image.fromarray(a[..., j]).resize(size, how)) for j in range(4)], 2); m = np.maximum(a[..., 3:], 1e-3); a[..., :3] *= 255 / m; F.append(np.clip(a + .5, 0, 255).astype(np.uint8))          # soft edges without a dark line
            if t >= sec: break
    return F, T


# ---------- what overlay.py asks
def at_rest(V, g, w, h):
    """The middle, moved inside the frame."""
    fit = lambda v, full, s: O.clamp(v * full, s / 2 + EDGE, full - s / 2 - EDGE) if s + 2 * EDGE < full else full / 2
    return fit(g.get('x', .5), V.W, w), fit(g.get('y', .3), V.H_, h)
def loop_of(V, P, g, sec):
    """(frames, end times, w, h) of a graphic, ready to paint."""
    if g['kind'] == 'reaction':
        f = LOOPS[named(g['name'])]; box = f[2]; z = g.get('size', 1.); z = min(z, (V.W - 2 * EDGE) / (UNIT * (box[2] - box[0]))); F, sec, (w, h) = frames(named(g['name']), round(z, 3), S.colour(V, g.get('color')), bool(g.get('flip'))); return F, [(i + 1) / len(F) * sec for i in range(len(F))], w, h
    room = V.W * O.clamp(g.get('width', .5) * g.get('size', 1.), .08, .92); F, T = reel(V.rel(P, g['file']), round(room), round(V.H_ * .5), round(sec * max(.1, g.get('speed', 1)), 3)); F = [q[:, ::-1] for q in F] if g.get('flip') else F
    if g.get('frame') == 'card':
        b = max(8, round(F[0].shape[1] * .022)); o = []
        for q in F: c = V.box(q.shape[1] + 2 * b, q.shape[0] + 2 * b, (255, 255, 255), None, b * 2.6, 0, 255); O.over(c, O.rounded(q, b * 1.8), b, b); o.append(c)
        F = o
    h, w = F[0].shape[:2]; return [O.premult(O.shadow(np.array(q), EDGE, .42)) for q in F], T, w, h


def draw(V, P, im, g, u, sec, cache, font=None):
    """Pops in past its size and back, loops, is gone in four frames."""
    if 'F' not in cache: cache['F'] = loop_of(V, P, g, sec)
    F, T, w, h = cache['F']; x, y = at_rest(V, g, w, h); fps = P.get('fps', 30); f = int(u * fps + 1e-6); tilt = g.get('tilt', 0.)
    def at(v): e = O.back((max(0., v) * fps + 1) / (.2 * fps), 1.7); return x, y, max(.01, e * (1 - O.clamp((v - sec + .15) / .14) ** 2)), tilt - 10 * (1 - e)
    if g.get('still'): O.put(im, F[O.playing(F, T, u * g.get('speed', 1))], [(x, y, 1., tilt)], 1.); return
    O.put(im, F[O.playing(F, T, u * g.get('speed', 1))], [at(u - s / fps) for s in (O.BLUR if f < 2 else (0,))], min(1., (f + 1) / 2))


def area(V, P, g, sec, font=None):
    """x0 y0 x1 y1 at rest. A loop is measured on a small drawing, so that a check stays quick."""
    if g['kind'] == 'reaction': _, _, w, h = loop_of(V, P, {**g, 'size': .3}, sec); z = min(g.get('size', 1.), (V.W - 2 * EDGE) / (UNIT * (LOOPS[named(g['name'])][2][2] - LOOPS[named(g['name'])][2][0]))) / .3; w, h = w * z, h * z
    else: _, _, w, h = loop_of(V, P, g, .01)
    x, y = at_rest(V, g, w, h); return x - w / 2, y - h / 2, x + w / 2, y + h / 2


# what is heard with a loop, once: (sound, loudness). The rest only pop.
SOUND = dict(facepalm=('thud', .6), mindblown=('boom', .5), shock=('spring', .7), thumbs_up=('glint', .8), money_rain=('register', .8), typing=('typing', .6), party=('sparkle', .8), loading=('tick', .5), on_fire=('airlow', .5), laugh=('spring', .5),
    rage=('thud', .8), wait_what=('scratch', .7), mic_drop=('thud', .7), panic_run=('airfast', .6), popcorn=('plop', .5), salute=('airfast', .6), big_brain=('glint', .8), cat_stare=('heartbeat', .5), cat_nod=('correct', .5), cat_cup=('glass', .9), cat_type=('typing', .6), cat_jump=('spring', .6), bot_think=('tick', .5), bot_error=('glitch', .6), bot_love=('sparkle', .7), bot_lift=('airlow', .5))
def sounds(V, g, a, b):
    E = [(a + .03, 'pop', .8)]; q = SOUND.get(named(g['name'])) if g['kind'] == 'reaction' else None
    if q and q[0] in V.SOUNDS: f = LOOPS[named(g['name'])]; E.append((a + max(.1, f[1] * f[3]), *q))
    return E


def check(V, P, g):
    """[(level, message)] for one graphic."""
    o = []; fail = lambda m: o.append(('FAIL', m)); num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    for f in ('x', 'y', 'size', 'tilt', 'width', 'speed'):
        if f in g and not num(g[f]): fail(f'{f} is a number')
    if num(g.get('size', 1)) and not .4 <= g.get('size', 1) <= 2.5: fail('size is 0.4 to 2.5')
    if num(g.get('speed', 1)) and not .25 <= g.get('speed', 1) <= 4: fail('speed is 0.25 to 4')
    if g['kind'] == 'reaction':
        if not g.get('name'): fail('reaction needs name: ' + ' '.join(LOOPS))
        elif not named(g['name']): fail(f"there is no reaction for {g['name']}. Reactions: " + ' '.join(LOOPS))
        if 'color' in g and S.colour(V, g['color']) is None: fail('color is one of ' + ' '.join(V.COL) + ' or #rrggbb')
        return o
    if g.get('frame', 'plain') not in ('plain', 'card'): fail('frame: plain card')
    if num(g.get('width', .5)) and not .08 <= g.get('width', .5) <= .92: fail('width is 0.08 to 0.92')
    if not g.get('file'): return o + [('FAIL', 'gif needs file')]
    f = V.rel(P, g['file'])
    if not os.path.isfile(f): return o + [('FAIL', f"there is no file {g['file']}")]
    try:
        with Image.open(f) as im:
            if getattr(im, 'n_frames', 1) < 2: o.append(('WARN', 'the file has one frame and does not move. For a still use picture'))
    except (OSError, ValueError): fail(f"{g['file']} is no picture that can be read. gif plays .gif .png .webp, for a film use image")
    if not g.get('own'): o.append(('WARN', 'whose picture is it? Put "own": true when you made it yourself: no memes, clips or characters of others'))
    return o


if __name__ == '__main__':
    R = []
    for name in LOOPS:
        F = frames(name)[0]; R.append(np.concatenate([np.array(Image.fromarray(F[round(i * len(F) / 8) % len(F)]).resize((240, round(240 * F[0].shape[0] / F[0].shape[1])))) for i in range(8)], 1))
    o = np.full((sum(r.shape[0] for r in R), 1920, 3), 120, np.uint8); y = 0
    for r in R: h = r.shape[0]; a = r[..., 3:] / 255.; o[y:y + h] = np.round(o[y:y + h] * (1 - a) + r[..., :3]); y += h
    Image.fromarray(o).save(sys.argv[1])
