"""Own reaction loops and the owner's own GIFs for voice_cut.py. Every figure and every move is drawn here: no memes, no clips, no characters of others.

kind "reaction": a blocky player (cap, headset, own design) that acts in a loop.    find(word or feeling) -> name or None
kind "gif": an animated picture file (GIF, APNG, WebP) of the owner's own, cut out or as a card, with the file's own frame times.
frames(name, size, color, flip) -> RGBA frames, cached    draw, area, sounds, check are called by overlay.py. V is voice_cut.
python reactions.py OUT.png    every loop as a strip of 8 frames.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import contextlib, functools, math, os, sys
import numpy as np, cv2
from PIL import Image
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
    party='party celebrate celebrating celebration confetti hooray yay congrats congratulations birthday', on_fire='disaster catastrophe chaos chaotic panic meltdown on-fire', loading='loading buffering spinner lagging')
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
SOUND = dict(facepalm=('thud', .6), mindblown=('boom', .5), shock=('spring', .7), thumbs_up=('glint', .8), money_rain=('register', .8), typing=('typing', .6), party=('sparkle', .8), loading=('tick', .5), on_fire=('airlow', .5), laugh=('spring', .5))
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
