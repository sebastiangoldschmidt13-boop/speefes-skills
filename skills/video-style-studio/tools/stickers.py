"""Own icons ("stickers") and image cards for voice_cut.py. Everything is drawn here: no fonts, no downloads, no logos.

draw(name, size, color) -> RGBA array, cached    find(word) -> icon name or None
sticker(...) and picture(...) paint one graphic on a frame, called like overlay.draw. check, sounds and area belong to them. V is voice_cut.
python stickers.py OUT.png [size]    all icons on one sheet.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, re, sys
import numpy as np, cv2
from PIL import Image, ImageDraw
import overlay as O

INK = (24, 26, 42); PAPER = (252, 249, 240); BLUE = (58, 134, 255); CYAN = (64, 204, 226); GREEN = (56, 200, 104); RED = (242, 66, 66); GOLD = (255, 200, 44); ORANGE = (255, 142, 44); PURPLE = (146, 98, 246); PINK = (255, 138, 170); STEEL = (176, 188, 212); SLATE = (88, 102, 138); WOOD = (184, 116, 62); NAVY = (36, 44, 78)
LINE, RIM = .030, .030            # dark outline and white rim, parts of the icon's box
light = lambda c: tuple(round(v * .42 + 255 * .58) for v in c)
shade = lambda c: tuple(round(v * k) for v, k in zip(c, (.70, .66, .78)))


# ---------- the pen: shapes are masks, coordinates run from 0 to 100
class Pen:
    def __init__(s, n, k=None, mid=(50, 50)):
        s.n = n; s.k = k or n / 180; s.mid = mid; s.rgb = np.full((n, n, 3), 255, np.uint8); s.body = np.zeros((n, n), bool); s.solid = np.zeros((n, n), bool); s.rot = None

    def turn(s, deg=0, x=50, y=50): s.rot = (math.radians(deg), x, y) if deg else None      # everything after this is turned clockwise round x y

    def px(s, P):
        P = np.asarray(P, float)
        if s.rot: a, x, y = s.rot; c, d = math.cos(a), math.sin(a); q = P - (x, y); P = np.stack([q[:, 0] * c - q[:, 1] * d + x, q[:, 0] * d + q[:, 1] * c + y], 1)
        return (P - s.mid) * s.k + s.n / 2

    def poly(s, P): im = Image.new('1', (s.n, s.n)); ImageDraw.Draw(im).polygon([tuple(p) for p in s.px(P)], fill=1); return np.array(im)
    def el(s, x, y, rx, ry=None): t = np.linspace(0, 2 * math.pi, 120, False); return s.poly(np.stack([x + rx * np.cos(t), y + (ry or rx) * np.sin(t)], 1))
    def rr(s, x0, y0, x1, y1, r=0):
        if not r: return s.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
        r = min(r, (x1 - x0) / 2, (y1 - y0) / 2); return s.poly([(x + r * math.cos(t), y + r * math.sin(t)) for x, y, a in ((x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270)) for t in np.radians(np.linspace(a, a + 90, 14))])
    def ln(s, P, w, square=False):
        """A line with round ends."""
        im = Image.new('1', (s.n, s.n)); D = ImageDraw.Draw(im); Q = [tuple(p) for p in s.px(P)]; w *= s.k; D.line(Q, 1, round(w))
        for i, (x, y) in enumerate(Q):
            if not square or 0 < i < len(Q) - 1: D.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=1)
        return np.array(im)
    def arc(s, x, y, r, a, b, w, ry=None, square=False): t = np.radians(np.linspace(a, b, 60)); return s.ln(np.stack([x + r * np.cos(t), y + (ry or r) * np.sin(t)], 1), w, square)
    def blob(s, P): return s.poly(curve(P))
    def cv(s, P, w): return s.ln(curve(P, False), w)

    def put(s, m, col, edge=1., lit=1., dark=1., clip=None):
        """A shape: dark outline, flat tone, light edge at the top left, shadow side at the bottom right."""
        y, x = np.nonzero(m.any(1))[0], np.nonzero(m.any(0))[0]
        if not len(y): return
        e = LINE * s.n * edge; r = math.ceil(max(e, .05 * s.n * dark)) + 3; b = np.s_[max(0, y[0] - r):y[-1] + r + 1, max(0, x[0] - r):x[-1] + r + 1]; m = m[b]; big = grow(m, e) if e else m; q = s.rgb[b]          # only the part of the canvas round the shape
        if clip is not None: big = big & clip[b]; m = m & clip[b]
        s.body[b] |= m; s.solid[b] |= big; q[big] = INK; q[m] = col
        if dark: q[cv2.morphologyEx((m & ~move(m, -.042 * s.n * dark)).astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(1, round(.024 * s.n * dark)),) * 2)) > 0] = shade(col)
        if lit: i = move(m, .012 * s.n); i = i & m; q[i & ~move(i, .018 * s.n * lit)] = light(col)      # a little inside the edge, like a painted glint
    def flat(s, m, col): m = m & s.solid; s.rgb[m] = col


def curve(P, closed=True, n=14):
    """A soft line through points (Catmull-Rom)."""
    P = np.asarray(P, float); Q = np.concatenate([P[-1:], P, P[:2]]) if closed else np.concatenate([P[:1], P, P[-1:]]); o = []
    for a, b, c, d in zip(Q, Q[1:], Q[2:], Q[3:]):
        for t in np.linspace(0, 1, n, False): o.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return np.array(o if closed else o + [P[-1]])


def grow(m, r): return cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 5) <= r
def move(m, d):
    d = round(d); o = np.zeros_like(m)
    if d >= 0: o[d:, d:] = m[:m.shape[0] - d, :m.shape[1] - d]
    else: o[:d, :d] = m[-d:, -d:]
    return o


# ---------- the icons. p = pen, c = main colour
ICONS = {}
def icon(col):
    def add(f): ICONS[f.__name__.strip('_')] = (f, col); return f
    return add


def dollar(p, x, y, r, col, w): p.flat(p.arc(x, y - r * .42, r * .48, -20, -270, w, r * .42) | p.arc(x, y + r * .42, r * .48, -90, 160, w, r * .42) | p.ln([(x, y - r * 1.15), (x, y + r * 1.15)], w * .8), col)
def star5(p, x, y, r, k=.5, a0=-90): return p.poly([(x + math.cos(math.radians(a0 + 36 * i)) * r * (1 if i % 2 == 0 else k), y + math.sin(math.radians(a0 + 36 * i)) * r * (1 if i % 2 == 0 else k)) for i in range(10)])
def round_(p, m, r): return grow(m, r * p.k)


@icon(CYAN)
def robot(p, c):
    p.put(p.ln([(50, 26), (50, 10)], 5), STEEL); p.put(p.el(50, 7, 8), RED)
    p.put(p.rr(0, 42, 18, 70, 6), STEEL); p.put(p.rr(82, 42, 100, 70, 6), STEEL)
    p.put(p.rr(10, 22, 90, 90, 18), c); p.put(p.rr(21, 35, 79, 77, 12), NAVY, .6, 0, 0)
    for x in (37, 63): p.flat(p.el(x, 52, 7.5, 9), (255, 226, 92))
    p.flat(p.arc(50, 60, 9, 20, 160, 4.5), (255, 226, 92))


@icon(PINK)
def brain(p, c):
    p.put(p.poly([(54, 62), (72, 62), (68, 94), (57, 94)]), shade(c))
    p.put(p.el(76, 68, 17, 13), shade(c))
    m = p.el(24, 50, 19, 18) | p.el(33, 30, 18, 17) | p.el(55, 23, 20, 17) | p.el(76, 36, 18, 18) | p.el(82, 52, 14, 13) | p.el(48, 48, 34, 20) | p.el(38, 60, 18, 13); p.put(m, c)
    d = shade(shade(c)); [p.flat(p.cv(q, 3.8), d) for q in (((40, 14), (44, 24), (37, 33), (42, 42)), ((68, 20), (62, 30), (68, 40), (60, 48)), ((8, 46), (18, 44), (26, 50), (24, 60)), ((94, 46), (82, 48), (76, 56), (62, 60), (48, 57), (38, 62)))]


@icon(BLUE)
def chat(p, c):
    p.put(p.rr(2, 10, 98, 74, 24) | p.poly([(20, 62), (16, 95), (52, 70)]), c)
    for x in (27, 50, 73): p.flat(p.el(x, 42, 7.5), (255, 255, 255))


@icon(GREEN)
def prompt(p, c):
    p.put(p.rr(0, 12, 100, 88, 10), NAVY, dark=.6); p.flat(p.rr(0, 12, 100, 30, 10) & p.rr(0, 0, 100, 28), STEEL)
    for i, q in enumerate((RED, GOLD, GREEN)): p.flat(p.el(11 + 12 * i, 20.5, 4), q)
    p.flat(p.ln([(16, 44), (32, 57), (16, 70)], 8.5), c); p.flat(p.rr(44, 65, 74, 74, 1), PAPER)


@icon(GOLD)
def folder(p, c):
    p.put(p.rr(6, 14, 46, 60, 8) | p.rr(6, 24, 94, 60, 8), shade(c)); p.put(p.rr(14, 30, 84, 70, 3), PAPER, .6, 0, 0)
    p.put(p.poly([(2, 44), (98, 44), (93, 88), (7, 88)]), c)


@icon(BLUE)
def file(p, c):
    p.put(p.poly([(14, 2), (60, 2), (86, 28), (86, 98), (14, 98)]), PAPER); p.put(p.poly([(60, 2), (86, 28), (60, 28)]), shade(PAPER), .8, 0, 0)
    p.flat(p.rr(25, 18, 48, 27, 2), c)
    for y, x in ((42, 74), (56, 66), (70, 74), (84, 52)): p.flat(p.ln([(28, y), (x, y)], 5.5), c if y == 84 else (142, 154, 182))


@icon((255, 220, 84))
def note(p, c):
    p.turn(-7); p.put(p.poly([(8, 12), (92, 12), (92, 68), (66, 94), (8, 94)]), c); p.put(p.poly([(92, 68), (66, 94), (68, 70)]), light(c), .8, 0, 0)
    for y, x in ((40, 78), (55, 78), (70, 52)): p.flat(p.ln([(22, y), (x, y)], 5.5), shade(shade(c)))
    p.put(p.el(50, 14, 10), RED)


@icon(STEEL)
def link(p, c):
    p.turn(-45); a = p.rr(-10, 20, 65, 60, 20) & ~p.rr(3, 33, 52, 47, 7); b = p.rr(35, 40, 110, 80, 20) & ~p.rr(48, 53, 97, 67, 7)
    p.put(a, c, dark=.6); p.put(b, CYAN if c == STEEL else shade(c), dark=.6); p.put(a, c, dark=.6, clip=p.rr(51, 10, 90, 90))          # one end over, one end under


@icon(ORANGE)
def graph(p, c):
    N = [((12, 26), 11, CYAN), ((78, 10), 12, GREEN), ((94, 60), 11, PINK), ((58, 92), 11, GOLD), ((10, 78), 12, PURPLE)]; m = (50, 48)
    p.put(np.any([p.ln([m, q], 5, True) for q, _, _ in N] + [p.ln([N[0][0], N[4][0]], 5, True), p.ln([N[1][0], N[2][0]], 5, True)], 0), STEEL, .8, 0, 0)
    for q, r, k in N: p.put(p.el(*q, r), k, dark=.7)
    p.put(p.el(*m, 19), c)


@icon(BLUE)
def database(p, c):
    for y in (68, 42, 16):
        p.put(p.rr(10, y, 90, y + 18) | p.el(50, y + 18, 40, 14) | p.el(50, y, 40, 14), c, dark=1.2); p.flat(p.el(74, y + 19, 4.5), (190, 255, 190))
    p.put(p.el(50, 16, 40, 14), light(c), .7, 0, 0)


@icon(GOLD)
def key(p, c):
    p.turn(-45); p.put((p.rr(40, 42, 106, 58, 3) | p.rr(76, 50, 86, 78, 2) | p.rr(94, 50, 104, 72, 2) | p.el(18, 50, 27)) & ~p.el(11, 50, 9), c, dark=.8)


def padlock(p, c, m):
    p.put(m, STEEL, dark=.6); p.put(p.rr(12, 44, 88, 98, 12), c); p.flat(p.el(50, 65, 8) | p.poly([(47, 66), (53, 66), (56, 84), (44, 84)]), INK)
@icon(GOLD)
def lock(p, c): padlock(p, c, p.ln([(28, 54), (28, 28)], 13, True) | p.arc(50, 28, 22, 180, 360, 13, square=True) | p.ln([(72, 28), (72, 54)], 13, True))
@icon(GREEN)
def open_lock(p, c): padlock(p, c, p.ln([(70, 54), (70, 22)], 13, True) | p.arc(91, 22, 21, 180, 360, 13, square=True) | p.ln([(112, 21), (112, 36)], 13, True))


@icon(BLUE)
def shield(p, c):
    f = lambda k: [(50 + (x - 50) * k, 48 + (y - 48) * k) for x, y in [(50, 0), (70, 9), (92, 13)] + [(92 - 42 * (t ** 2.1), 44 + 56 * math.sin(t * math.pi / 2)) for t in np.linspace(0, 1, 20)] + [(8 + 42 * (t ** 2.1), 44 + 56 * math.sin(t * math.pi / 2)) for t in np.linspace(1, 0, 20)] + [(8, 13), (30, 9)]]
    p.put(p.poly(f(1)), STEEL); p.put(p.poly(f(.78)), c, .7, .8, 0); p.flat(p.poly(f(.78)) & p.rr(50, 0, 100, 100), shade(c)); p.flat(p.ln([(32, 48), (45, 61), (69, 34)], 10), (255, 255, 255))


@icon(RED)
def bug(p, c):
    legs = [((30, 42), (10, 32), (4, 18)), ((28, 58), (2, 58)), ((32, 72), (12, 80), (8, 95))]
    p.put(np.any([p.ln(q if s else [(100 - x, y) for x, y in q], 6) for q in legs for s in (0, 1)], 0), SLATE, .8, 0, 0)
    p.put(p.cv(((44, 14), (38, 4), (28, 0)), 5) | p.cv(((56, 14), (62, 4), (72, 0)), 5), SLATE, .8, 0, 0); p.put(p.el(50, 22, 17, 15), SLATE)
    p.put(p.el(50, 60, 31, 37), c); p.flat(p.ln([(50, 24), (50, 97)], 4.5), INK)
    for x, y, r in ((36, 48, 6), (34, 72, 7), (64, 48, 6), (66, 72, 7)): p.flat(p.el(x, y, r), INK)


@icon(STEEL)
def wrench(p, c):
    p.turn(45); m = p.rr(20, 39, 82, 61) | p.el(8, 50, 25) | p.el(96, 50, 20)
    p.put(m & ~p.poly([(-20, 40), (4, 40), (12, 50), (4, 60), (-20, 60)]) & ~p.el(97, 50, 8), c, dark=.8); p.flat(p.rr(36, 46, 74, 54, 4), shade(c))


@icon((132, 150, 190))
def gear(p, c):
    P = []
    for i in range(8):
        for d, r in ((-15, 37), (-10, 50), (10, 50), (15, 37)): a = math.radians(i * 45 + d); P.append((50 + r * math.cos(a), 50 + r * math.sin(a)))
    h = p.el(50, 50, 15); p.put((p.poly(P) | p.el(50, 50, 38)) & ~h, c); p.flat((p.el(50, 50, 25) & ~h), shade(c))


@icon(ORANGE)
def plug(p, c):
    p.put(p.cv(((50, 72), (50, 88), (62, 97), (78, 92), (92, 98)), 9), SLATE, dark=.4)
    for x in (31, 60): p.put(p.rr(x, 0, x + 10, 34, 3), STEEL, dark=.5)
    p.put(p.rr(16, 28, 84, 42, 5) | p.rr(22, 36, 78, 60) | p.el(50, 60, 28, 20), c); p.flat(p.poly([(54, 42), (40, 60), (49, 60), (45, 74), (61, 55), (51, 55)]), PAPER)


@icon(SLATE)
def server(p, c):
    for y in (2, 35, 68):
        p.put(p.rr(4, y, 96, y + 28, 6), c, dark=.8)
        p.flat(p.el(18, y + 14, 5), GREEN if y != 35 else GOLD); p.flat(p.el(32, y + 14, 5), GREEN)
        for x in (52, 63, 74, 85): p.flat(p.ln([(x, y + 9), (x, y + 19)], 5), INK)


@icon((236, 244, 255))
def cloud(p, c): p.put(p.el(24, 58, 23, 22) | p.el(46, 38, 27, 27) | p.el(76, 56, 24, 24) | p.rr(20, 52, 80, 80), c, dark=1.5)


@icon(CYAN)
def laptop(p, c):
    p.put(p.rr(12, 12, 88, 72, 7), SLATE); p.flat(p.rr(19, 19, 81, 65, 2), NAVY)
    for y, a, b, q in ((29, 26, 44, c), (39, 32, 62, GOLD), (49, 32, 52, PINK), (58, 26, 38, c)): p.flat(p.ln([(a, y), (b, y)], 5), q)
    p.put(p.poly([(6, 72), (94, 72), (104, 88), (-4, 88)]), STEEL, dark=.8); p.flat(p.rr(38, 73, 62, 78, 2), SLATE)


@icon(CYAN)
def phone(p, c):
    p.turn(8); p.put(p.rr(22, 0, 78, 100, 11), NAVY); p.flat(p.rr(27, 10, 73, 88, 3), c); p.flat(p.ln([(44, 5), (56, 5)], 3), STEEL)
    for i, q in enumerate((RED, GOLD, GREEN, PURPLE)): x, y = 32 + 20 * (i % 2), 18 + 21 * (i // 2); p.flat(p.rr(x, y, x + 16, y + 16, 4), q)
    p.flat(p.rr(32, 64, 68, 82, 4), PAPER); p.flat(p.el(50, 94, 2.8), STEEL)


def dial(p, x, y, r, c):
    p.put(p.el(x, y, r), c); p.put(p.el(x, y, r * .76), PAPER, .7, 0, .6)
    for i in range(0, 12, 3): t = math.radians(i * 30); p.flat(p.ln([(x + r * q * math.cos(t), y + r * q * math.sin(t)) for q in (.6, .66)], 4), SLATE)
@icon(RED)
def clock(p, c):
    p.put(p.ln([(26, 84), (16, 97)], 9) | p.ln([(74, 84), (84, 97)], 9), SLATE); p.put(p.ln([(50, 18), (50, 4)], 6) | p.ln([(41, 2), (59, 2)], 6), SLATE, dark=0)
    for x, t in ((20, -40), (80, 40)): p.turn(t, x, 16); p.put(p.el(x, 16, 18, 13) & p.rr(0, 0, 100, 20), GOLD)
    p.turn(); dial(p, 50, 56, 40, c); p.flat(p.ln([(50, 57), (50, 36)], 6.5) | p.ln([(50, 57), (64, 63)], 6.5), INK); p.flat(p.el(50, 57, 4), RED)
@icon(BLUE)
def stopwatch(p, c):
    p.put(p.rr(44, 6, 56, 24), STEEL); p.put(p.rr(34, -4, 66, 10, 4), STEEL); p.turn(45, 50, 58); p.put(p.rr(45, 8, 55, 22), STEEL); p.put(p.rr(40, 3, 60, 13, 3), STEEL)
    p.turn(); dial(p, 50, 58, 42, c); t = np.radians(np.linspace(-90, 30, 30)); p.flat(p.poly([(50, 58)] + [(50 + 27 * math.cos(a), 58 + 27 * math.sin(a)) for a in t]), ORANGE); p.flat(p.ln([(50, 58), (73.4, 71.5)], 5.5), INK); p.flat(p.el(50, 58, 5), INK)


@icon((255, 206, 92))
def hourglass(p, c):
    g = [(20, 10), (80, 10), (78, 28), (57, 50), (78, 72), (80, 90), (20, 90), (22, 72), (43, 50), (22, 28)]; p.put(p.poly(g), (206, 236, 250)); s = p.poly(g)
    p.flat(p.poly([(27, 30), (73, 30), (54, 49), (54, 60), (46, 60), (46, 49)]) & s, c); p.flat(p.poly([(50, 62), (76, 82), (78, 92), (22, 92), (24, 82)]) & s, c); p.flat(p.ln([(50, 48), (50, 74)], 4), c)
    p.put(p.rr(8, 0, 92, 14, 5), WOOD, dark=.6); p.put(p.rr(8, 86, 92, 100, 5), WOOD, dark=.6)


@icon(GOLD)
def coin(p, c):
    p.put(p.el(60, 50, 38, 47) | p.rr(40, 3, 60, 97) | p.el(40, 50, 38, 47), shade(c), dark=0); [p.flat(p.ln([(66, y), (100, y)], 3) & p.body & ~p.el(40, 50, 40, 47), shade(shade(c))) for y in range(14, 90, 12)]
    p.put(p.el(40, 50, 38, 47), c, .7); p.flat(p.el(40, 50, 29, 37), shade(c)); p.flat(p.el(41.5, 51.5, 27.5, 35.5), c); dollar(p, 41, 51, 19, shade(shade(c)), 6.5)


@icon(GREEN)
def money(p, c):
    for y, a in ((40, 9), (28, 1), (14, -9)):          # three loose bundles, not one block
        p.turn(a, 50, y + 24); p.put(p.rr(0, y, 100, y + 48, 5), c if y == 14 else light(c), dark=.7)
    p.flat(p.rr(7, 21, 93, 55, 3) & ~p.rr(11, 25, 89, 51, 2), light(c)); p.put(p.el(50, 38, 16), PAPER, .6, 0, 0); dollar(p, 50, 38, 9.5, shade(shade(c)), 4.2)
    for x in (22, 78): p.flat(p.el(x, 38, 4.5), light(c))


def chart(p, c, up):
    H = (22, 34, 48) if up else (48, 34, 22); [p.put(p.rr(6 + 31 * i, 98 - h, 6 + 31 * i + 23, 98, 3), STEEL, dark=.8) for i, h in enumerate(H)]; f = (lambda y: y) if up else (lambda y: 62 - y)
    L = [(4, f(58)), (32, f(34)), (50, f(44)), (76, f(16))]; m = p.ln(L, 11); a = p.poly([(98, f(-6)), (92, f(34)), (60, f(2))]); p.put(m | round_(p, a, 2), c, dark=.6)
@icon(GREEN)
def chart_up(p, c): chart(p, c, True)
@icon(RED)
def chart_down(p, c): chart(p, c, False)


@icon(GOLD)
def warning(p, c): p.put(round_(p, p.poly([(50, 12), (92, 84), (8, 84)]), 9), c); p.flat(p.poly([(43, 32), (57, 32), (54, 62), (46, 62)]) | p.el(50, 32, 7) | p.el(50, 62, 4) | p.el(50, 77, 6.5), INK)
@icon(GREEN)
def check(p, c): p.put(p.ln([(12, 54), (39, 80), (88, 20)], 25), c)
@icon(RED)
def cross(p, c): p.put(p.ln([(14, 14), (86, 86)], 25) | p.ln([(86, 14), (14, 86)], 25), c)
@icon(PURPLE)
def question(p, c): p.put(p.arc(50, 28, 25, 180, 395, 19) | p.cv(((70, 43), (56, 52), (50, 66)), 19), c); p.put(p.el(50, 94, 12), c)


@icon((255, 216, 70))
def bulb(p, c):
    p.put(p.rr(34, 70, 66, 92, 4) | p.el(50, 92, 11, 8), STEEL); p.flat(p.ln([(35, 83), (65, 79)], 4), SLATE); p.flat(p.ln([(36, 92), (64, 88)], 4), SLATE)
    p.put(p.el(50, 36, 36) | p.poly([(20, 52), (80, 52), (66, 76), (34, 76)]), c, dark=1.2); p.flat(p.ln([(42, 74), (38, 46), (46, 52), (50, 44), (54, 52), (62, 46), (58, 74)], 4.5), shade(shade(c))); p.flat(p.arc(50, 36, 26, 190, 240, 6), (255, 255, 255))


@icon(GOLD)
def star(p, c): p.put(round_(p, star5(p, 50, 52, 46, .54), 5), c, dark=1.2)
@icon(GOLD)
def trophy(p, c):
    for s in (-1, 1): p.put(p.arc(50 + 30 * s, 24, 18, 0, 360, 8, 17), c, dark=.5)
    p.put(p.rr(44, 58, 56, 84), shade(c), dark=.6); p.put(p.rr(24, 82, 76, 98, 3), WOOD); p.put(p.poly([(20, 2), (80, 2)] + [(50 + 30 * math.cos(t), 24 + 42 * math.sin(t)) for t in np.linspace(0, math.pi, 30)]), c, dark=1.2); p.flat(star5(p, 50, 30, 15, .46), PAPER)


@icon(ORANGE)
def fire(p, c):
    p.put(p.poly(np.concatenate([curve([(50, 99), (22, 90), (12, 66), (20, 44), (30, 30)], False), curve([(30, 30), (33, 40), (40, 44)], False), curve([(40, 44), (44, 22), (62, 0)], False), curve([(62, 0), (64, 22), (80, 40), (88, 66), (78, 90), (50, 99)], False)])), RED if c == ORANGE else shade(c), dark=.6)
    p.flat(p.poly(np.concatenate([curve([(50, 95), (28, 86), (22, 66), (32, 52)], False), curve([(32, 52), (38, 58), (46, 56), (58, 26)], False), curve([(58, 26), (62, 42), (76, 56), (78, 72), (70, 88), (50, 95)], False)])), c)
    p.flat(p.poly(np.concatenate([curve([(50, 95), (36, 88), (34, 74), (50, 54)], False), curve([(50, 54), (64, 72), (64, 88), (50, 95)], False)])), (255, 226, 92))
@icon(GOLD)
def bolt(p, c): p.put(round_(p, p.poly([(58, 2), (16, 56), (44, 56), (34, 98), (84, 38), (54, 38), (74, 2)]), 2.5), c)


@icon(RED)
def rocket(p, c):
    p.turn(45); p.put(p.poly(curve([(38, 82), (34, 98), (50, 122), (66, 98), (62, 82)], False)), ORANGE, dark=0); p.flat(p.poly(curve([(43, 82), (42, 94), (50, 108), (58, 94), (57, 82)], False)), (255, 226, 92))
    p.put(p.poly([(32, 48), (10, 72), (12, 92), (36, 80)]), c); p.put(p.poly([(68, 48), (90, 72), (88, 92), (64, 80)]), c)
    b = p.poly(np.concatenate([curve([(50, -18), (32, 8), (27, 42), (36, 84)], False), curve([(64, 84), (73, 42), (68, 8), (50, -18)], False)])); p.put(b, PAPER); p.flat(b & p.rr(0, -30, 100, 12), c); p.flat(b & p.rr(0, 12, 100, 16), INK)
    p.put(p.el(50, 36, 12), CYAN, .8, 1, 0); p.flat(b & p.rr(0, 72, 100, 77), INK)


@icon((62, 68, 96))
def bomb(p, c):
    p.put(p.cv(((62, 22), (70, 6), (84, 6), (90, 18)), 6), WOOD, .9, 0, 0); p.put(star5(p, 92, 20, 17, .5, -70), ORANGE, .8, 0, 0); p.flat(p.el(92, 20, 6), (255, 236, 130))
    p.turn(25, 44, 60); p.put(p.rr(33, 12, 55, 30, 3), STEEL); p.turn(); p.put(p.el(42, 60, 38), c); p.flat(p.arc(42, 60, 26, 195, 250, 7), light(c))


@icon((190, 232, 250))
def magnifier(p, c):
    p.turn(45); p.put(p.rr(84, 40, 126, 60, 8), RED); p.put(p.rr(72, 44, 88, 56), STEEL); p.put(p.el(40, 50, 40), SLATE); p.put(p.el(40, 50, 28), c, .5, 0, .8); p.turn(); p.flat(p.arc(43, 43, 19, 170, 250, 6), (255, 255, 255))


@icon(BLUE)
def eye(p, c):
    for x0, y0, x1, y1 in ((24, 30, 15, 14), (50, 20, 50, 2), (76, 30, 85, 14)): p.put(p.ln([(x0, y0), (x1, y1)], 7), SLATE, .8, 0, 0)
    a = p.poly(np.concatenate([curve([(-4, 54), (22, 28), (50, 20), (78, 28), (104, 54)], False), curve([(104, 54), (78, 80), (50, 88), (22, 80), (-4, 54)], False)])); p.put(a, (255, 255, 255)); p.put(p.el(50, 53, 25), c, .6, 0, .7); p.flat(p.el(50, 53, 12), INK); p.flat(p.el(58, 45, 6), (255, 255, 255))


@icon((150, 164, 194))
def trash(p, c):
    p.put(p.poly([(14, 28), (86, 28), (78, 100), (22, 100)]), c)
    for a, b in ((34, 37), (50, 50), (66, 63)): p.flat(p.ln([(a, 44), (b, 86)], 6.5), INK)
    p.put(p.rr(36, 0, 64, 20, 6) & ~p.rr(43, 7, 57, 22), c, dark=0); p.put(p.rr(4, 13, 96, 29, 6), c, dark=.7)


def cube(p, x, y, r, c):
    """A box seen from above a corner, x y = the near corner of its lid."""
    a, b = r * .9, r * .46; p.put(p.poly([(x - a, y - b), (x - a, y - b + r), (x, y + r), (x + a, y - b + r), (x + a, y - b), (x, y - 2 * b)]), c, 1, 0, 0); p.flat(p.poly([(x, y), (x + a, y - b), (x + a, y - b + r), (x, y + r)]), shade(c)); p.flat(p.poly([(x, y), (x - a, y - b), (x, y - 2 * b), (x + a, y - b)]), light(c)); w = 2.6; p.flat(p.ln([(x, y), (x, y + r)], w) | p.ln([(x - a, y - b), (x, y), (x + a, y - b)], w), INK)
@icon((214, 152, 88))
def box(p, c):
    cube(p, 50, 46, 50, c); p.flat(p.poly([(20, 31.6), (65, 11), (80, 18), (35, 38.8)]), PAPER); p.flat(p.poly([(20, 31.6), (35, 38.8), (35, 56), (20, 49)]), PAPER); p.flat(p.ln([(50, 46), (50, 96)], 2.6) | p.ln([(5, 25), (50, 46), (95, 25)], 2.6), INK); p.flat(p.poly([(62, 76), (80, 67), (80, 74), (62, 83)]), shade(shade(c)))
@icon(ORANGE)
def blocks(p, c): cube(p, 27, 66, 28, CYAN); cube(p, 79, 66, 28, GREEN); cube(p, 53, 27, 28, c)


@icon(WOOD)
def chest(p, c):
    lid = p.poly([(2, 46)] + [(50 - 48 * math.cos(t), 40 - 34 * math.sin(t) ** .6) for t in np.linspace(0, math.pi, 40)] + [(98, 46)]); body = lid | p.rr(2, 44, 98, 94, 4); p.put(p.rr(2, 44, 98, 94, 4), c); p.put(lid, c, dark=.5)
    for x in (12, 76): p.flat(p.rr(x, 0, x + 12, 100) & body, GOLD)
    p.flat(p.rr(0, 42, 100, 50) & body, INK); p.put(p.rr(38, 36, 62, 64, 5), GOLD, .9); p.flat(p.el(50, 48, 4.5) | p.rr(48, 48, 52, 58), INK)


@icon((166, 172, 190))
def gate(p, c):
    p.put(p.rr(14, 22, 86, 98), c); a = p.rr(29, 56, 71, 98) | p.el(50, 56, 21); p.put(a, NAVY, .8, 0, 0)
    b = np.any([p.rr(x, 0, x + 5, 92) for x in (35, 47.5, 60)] + [p.rr(0, y, 100, y + 5) for y in (50, 66, 82)], 0) & a; p.flat(b, GOLD)
    for x in (-6, 80):          # a tower on each side with a pointed roof
        p.put(p.rr(x, 24, x + 26, 98), c, dark=.8); p.put(p.poly([(x + 13, -12), (x + 31, 27), (x - 5, 27)]), RED, dark=.7); p.flat(p.rr(x + 9, 42, x + 17, 58, 4), INK)
    for x in (30, 45, 60): p.flat(p.rr(x, 22, x + 9, 28), shade(c))


@icon(PURPLE)
def player(p, c):
    p.put(p.rr(12, 80, 88, 104, 6), c); p.put(p.rr(38, 70, 62, 88), shade((240, 178, 132)), .8, 0, 0); p.put(p.rr(16, 18, 84, 78, 10), (246, 190, 146))
    p.flat(p.rr(31, 42, 41, 56, 3) | p.rr(59, 42, 69, 56, 3), INK); p.flat(p.rr(33, 44, 37, 48) | p.rr(61, 44, 65, 48), PAPER); p.flat(p.poly([(37, 63), (63, 63), (58, 71), (42, 71)]), INK); p.flat(p.rr(43, 63, 57, 66), PAPER)
    p.put(p.rr(13, 0, 87, 34, 9) & p.rr(0, -10, 100, 32), ORANGE); p.put(p.rr(4, 26, 70, 37, 4), ORANGE, .9, 1, .7); p.flat(p.rr(44, 8, 56, 20, 2), PAPER)          # a cap with its brim to one side
    p.put(p.rr(76, 38, 94, 64, 5), CYAN, dark=.7)


@icon(BLUE)
def crowd(p, c):
    def bust(x, y, k, q): p.put(p.rr(x - 25 * k, y + 20 * k, x + 25 * k, y + 90 * k, 20 * k) & p.rr(-50, -50, 150, 94), q, dark=.8); p.put(p.el(x, y, 17 * k), (255, 214, 170) if q != c else (255, 226, 190), dark=.8)
    bust(18, 32, .9, GREEN); bust(82, 32, .9, ORANGE); bust(50, 34, 1.15, c)


@icon(RED)
def arrow(p, c): p.put(round_(p, p.poly([(4, 34), (50, 34), (50, 8), (97, 50), (50, 92), (50, 66), (4, 66)]), 3), c)
@icon(RED)
def target(p, c):
    p.put(p.el(46, 56, 44), c); p.flat(p.el(46, 56, 33), PAPER); p.flat(p.el(46, 56, 22), c); p.flat(p.el(46, 56, 10), PAPER)
    p.put(p.ln([(46, 56), (84, 18)], 6), GOLD, .8, 0, 0); p.put(p.poly([(76, 26), (78, 6), (92, -8), (94, 8), (110, 10), (96, 24)]), CYAN, .9)


# ---------- second pack. Helpers first
def iso(x0, y0, s): return lambda x, y, z: (x0 + (x - y) * .9 * s, y0 + (x + y) * .46 * s - z * s)          # x to the right and near, y to the left and near, z up
def slab(p, q, x0, y0, z0, x1, y1, z1, c):
    """A box between two corners in the view q = iso(...)."""
    p.put(p.poly([q(x0, y0, z1), q(x1, y0, z1), q(x1, y0, z0), q(x1, y1, z0), q(x0, y1, z0), q(x0, y1, z1)]), c, 1, 0, 0); p.flat(p.poly([q(x1, y1, z1), q(x1, y0, z1), q(x1, y0, z0), q(x1, y1, z0)]), shade(c)); p.flat(p.poly([q(x0, y0, z1), q(x1, y0, z1), q(x1, y1, z1), q(x0, y1, z1)]), light(c)); p.flat(p.ln([q(x1, y1, z1), q(x1, y1, z0)], 2.6) | p.ln([q(x0, y1, z1), q(x1, y1, z1), q(x1, y0, z1)], 2.6), INK)
def pointer(p, a, b, w, head, col, edge=.8): a, b = np.array(a, float), np.array(b, float); d = (b - a) / math.hypot(*(b - a)); s = np.array((-d[1], d[0])); p.put(p.ln([a, b], w) | p.poly([b + s * head, b + d * head * 1.6, b - s * head]), col, edge, .8, .7)
GLYPH = {'1': [[(.1, .24), (.55, 0), (.55, 1)]], '2': [[(0, .24), (.14, .06), (.5, 0), (.86, .06), (1, .26), (.84, .5), (0, 1), (1, 1)]], '4': [[(.72, 1), (.72, 0), (0, .68), (1, .68)]], 'T': [[(0, 0), (1, 0)], [(.5, 0), (.5, 1)]], 'K': [[(0, 0), (0, 1)], [(1, 0), (0, .6)], [(.32, .42), (1, 1)]], '#': [[(.36, 0), (.2, 1)], [(.8, 0), (.64, 1)], [(.06, .32), (1, .32)], [(0, .68), (.94, .68)]]} | dict.fromkeys('0O', [[(.5 + .5 * math.cos(t), .5 + .5 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 40)]])
def glyph(p, s, x, y, w, h, t): return np.any([p.ln([(x + a * w, y + b * h) for a, b in L], t) for L in GLYPH[s]], 0)
def heart_shape(p, r=27.5, x=22.5, y=33, tip=97):          # two circles and the lines that touch them
    d = math.hypot(x, tip - y); a = math.atan2(x, tip - y) + math.asin(r / d); L = math.sqrt(d * d - r * r); X, Y = L * math.sin(a), tip - L * math.cos(a); return p.el(50 - x, y, r) | p.el(50 + x, y, r) | p.poly([(50, tip), (50 - X, Y), (50 - x, y), (50 + x, y), (50 + X, Y)])
def play_sign(p, x, y, r): return round_(p, p.poly([(x - r * .5, y - r * .8), (x + r * .85, y), (x - r * .5, y + r * .8)]), r * .12)


# Roblox building
@icon(STEEL)
def basepart(p, c):
    q = iso(50, 56, 25); slab(p, q, -1, -1, -.55, 1, 1, .55, c); pointer(p, q(0, 0, .55), q(0, 0, 1.7), 6, 9, GREEN); pointer(p, q(1, 0, 0), q(1.75, 0, 0), 6, 9, RED); pointer(p, q(0, 1, 0), q(0, 1.75, 0), 6, 9, BLUE)
@icon(BLUE)
def luau(p, c):
    p.put(p.rr(16, 6, 84, 94), PAPER); p.put(p.rr(2, -4, 90, 15, 10), shade(PAPER), dark=.8); p.put(p.rr(10, 85, 98, 104, 10), shade(PAPER), dark=.8)
    p.flat(p.ln([(37, 30), (24, 43), (37, 56)], 6.5) | p.ln([(63, 30), (76, 43), (63, 56)], 6.5), c); p.flat(p.ln([(55, 27), (45, 59)], 6), ORANGE); p.flat(p.ln([(27, 72), (60, 72)], 5.5), (142, 154, 182))
@icon(PURPLE)
def remote_event(p, c):
    p.put(np.any([p.arc(50, 24, r, a - 48, a + 48, 8) for r in (25, 43) for a in (0, 180)], 0), c, .9, .8, .5)
    p.put(np.any([p.ln(q, 7) for q in (((50, 28), (26, 100)), ((50, 28), (74, 100)), ((40, 58), (68, 80)), ((60, 58), (32, 80)))], 0), STEEL, .9, .8, .4); p.put(p.el(50, 24, 12), RED)
@icon(CYAN)
def spawn(p, c):
    p.put(p.el(50, 88, 52, 17) | p.rr(-2, 78, 102, 88) | p.el(50, 78, 52, 17), STEEL); p.flat(p.el(50, 78, 42, 12), (255, 236, 130)); p.flat(p.el(50, 78, 30, 8), GOLD)
    p.put(np.any([p.ln([(x, a), (x, b)], 7) for x, a, b in ((0, 56, 36), (100, 56, 36), (7, 18, 0), (93, 18, 0))], 0), GOLD, .9, .8, .4); p.put(p.rr(37, -14, 63, 11, 6) | p.rr(33, 15, 67, 50, 3) | p.rr(17, 15, 29.5, 48, 4) | p.rr(70.5, 15, 83, 48, 4) | p.rr(33, 52, 48, 80, 3) | p.rr(52, 52, 67, 80, 3), c, dark=.45); p.flat(p.el(45, -2, 2.8) | p.el(55, -2, 2.8), INK)
@icon(GREEN)
def baseplate(p, c):
    q = iso(50, 44, 13.6); slab(p, q, -2, -2, -.55, 2, 2, .25, c); C = [q(x, y, .25) for x in (-1.35, -.45, .45, 1.35) for y in (-1.35, -.45, .45, 1.35)]
    top = np.any([p.el(x, y - 3, 4.6, 2.7) for x, y in C], 0); p.put(top | np.any([p.el(x, y - .6, 4.6, 2.7) for x, y in C], 0), shade(c), .5, 0, 0); p.flat(top, light(c))
@icon(ORANGE)
def curve_(p, c):
    p.put(p.ln([(4, 0), (4, 94), (102, 94)], 8), SLATE, dark=.4); p.put(p.ln([(18, 78), (60, 78)], 4) | p.ln([(92, 12), (50, 12)], 4), STEEL, .7, 0, 0); t = np.linspace(0, 1, 40); B = lambda a, b, d, e: a * (1 - t) ** 3 + 3 * b * t * (1 - t) ** 2 + 3 * d * t * t * (1 - t) + e * t ** 3
    p.put(p.ln(np.stack([B(18, 62, 48, 92), B(78, 78, 12, 12)], 1), 10), c, dark=.6); p.put(p.el(60, 78, 6) | p.el(50, 12, 6), CYAN, .8, .8, .5); p.put(np.any([p.poly([(x - 11, y), (x, y - 11), (x + 11, y), (x, y + 11)]) for x, y in ((18, 78), (92, 12))], 0), GOLD, .9, 1, .6)
@icon(GREEN)
def playtest(p, c): p.put(round_(p, p.poly([(14, 6), (94, 50), (14, 94)]), 7), c, dark=1.3)
@icon(PURPLE)
def player_count(p, c):
    p.put(p.rr(0, 30, 104, 88, 13), NAVY, dark=.7); p.flat(glyph(p, '1', 55, 45, 14, 28, 7) | glyph(p, '2', 74, 45, 16, 28, 7), PAPER); p.put(p.el(92, 26, 9), GREEN, .9, 1, .6)
    p.put(p.rr(4, 52, 46, 104, 19) & p.rr(-20, 0, 120, 88), c, .9, 1, .8); p.put(p.el(25, 32, 17), (255, 214, 170), .9, 1, .9)


# language models
@icon(PURPLE)
def prompt_bubble(p, c):
    p.put(p.rr(0, 4, 100, 76, 13) | p.poly([(58, 70), (86, 70), (86, 100)]), c); p.flat(p.ln([(16, 23), (80, 23)], 6.5) | p.ln([(16, 40), (54, 40)], 6.5) | p.ln([(16, 57), (38, 57)], 6.5), PAPER); p.flat(p.rr(48, 48, 53, 66), GOLD)
    p.put(p.el(80, 55, 13), PAPER, .7, 0, .5); p.flat(p.ln([(80, 62), (80, 49)], 4) | p.ln([(74.5, 54), (80, 48.5), (85.5, 54)], 4), c)
@icon(CYAN)
def text_token(p, c):
    for i, (s, q, y, a) in enumerate((('T', c, 6, -6), ('O', GOLD, 26, 4), ('K', PINK, 4, 7))): x = 36 * i; p.turn(a, x + 16, y + 30); p.put(p.rr(x, y, x + 32, y + 58, 7), q); p.flat(glyph(p, s, x + 8.5, y + 16, 15, 26, 7), INK)
@icon(ORANGE)
def context_window(p, c):
    p.put(p.rr(0, 8, 74, 94, 8), PAPER, dark=.7); p.flat(p.rr(0, 8, 74, 40, 8) & p.rr(0, 0, 100, 23), SLATE); [p.flat(p.el(9 + 10 * i, 16, 3.2), q) for i, q in enumerate((RED, GOLD, GREEN))]
    for i, (a, b) in enumerate(((8, 46), (28, 66), (8, 54), (36, 66))): p.flat(p.rr(a, 30 + 15 * i, b, 40 + 15 * i, 4), (BLUE, STEEL)[i % 2])
    p.put(p.rr(83, -12, 109, 106, 12), NAVY, dark=0); p.flat(p.rr(89.5, 16, 102.5, 99, 6), c); p.flat(p.rr(89.5, 16, 102.5, 36, 6), RED)
@icon(PURPLE)
def skill_card(p, c):
    p.turn(15, 50, 100); p.put(p.rr(20, 6, 84, 98, 8), BLUE); p.turn(-8, 50, 100); p.put(p.rr(12, 0, 78, 98, 8), GOLD); p.flat(p.rr(19, 7, 71, 91, 5), c); p.flat(p.rr(19, 62, 71, 91, 5), shade(c)); p.put(round_(p, star5(p, 45, 36, 19, .52), 2), PAPER, .8, 0, .6); p.flat(p.ln([(29, 71), (61, 71)], 5) | p.ln([(35, 82), (55, 82)], 5), PAPER)
@icon(WOOD)
def rules(p, c):
    p.turn(6); p.put(p.rr(8, 8, 92, 102, 8), c); p.put(p.rr(17, 18, 83, 94, 3), PAPER, .6, 0, 0); p.put(p.rr(32, 5, 68, 21, 5) | p.el(50, 4, 10), STEEL, .9, 1, .7)
    for y, k in ((38, 1), (57, 1), (76, 0)): p.flat(p.ln([(24, y), (29, y + 5), (38, y - 6)], 5) if k else p.ln([(25, y - 6), (36, y + 5)], 5) | p.ln([(36, y - 6), (25, y + 5)], 5), GREEN if k else RED); p.flat(p.ln([(48, y), (74, y)], 5.5), (142, 154, 182))
@icon(GREEN)
def chip(p, c):
    p.put(np.any([p.rr(20 + 18 * i, -4, 27 + 18 * i, 104, 2) | p.rr(-4, 20 + 18 * i, 104, 27 + 18 * i, 2) for i in range(4)], 0), GOLD, .9, .8, .5); p.put(p.rr(9, 9, 91, 91, 8), NAVY)
    p.flat(np.any([p.ln(q, 3) for q in (((22, 50), (32, 50)), ((68, 50), (78, 50)), ((50, 22), (50, 32)), ((50, 68), (50, 78)), ((22, 26), (34, 38)), ((78, 74), (66, 62)))], 0), CYAN); p.put(p.rr(31, 31, 69, 69, 5), c, .8)
def bot(p, x, y, k, c):
    p.put(p.ln([(x, y - 30 * k), (x, y - 48 * k)], 6 * k) | p.el(x, y - 50 * k, 8 * k), RED, .8, .8, .5); p.put(p.rr(x - 47 * k, y - 14 * k, x + 47 * k, y + 14 * k, 6 * k), STEEL, .8, .8, .5); p.put(p.rr(x - 38 * k, y - 34 * k, x + 38 * k, y + 34 * k, 15 * k), c, .9); p.flat(p.rr(x - 28 * k, y - 23 * k, x + 28 * k, y + 21 * k, 10 * k), NAVY); p.flat(p.el(x - 12 * k, y - 5 * k, 6 * k, 8 * k) | p.el(x + 12 * k, y - 5 * k, 6 * k, 8 * k) | p.arc(x, y + 5 * k, 8 * k, 20, 160, 4 * k), (255, 226, 92))
@icon(CYAN)
def robot_team(p, c): bot(p, 16, 36, .62, GREEN); bot(p, 84, 36, .62, ORANGE); bot(p, 50, 68, .86, c)
@icon(RED)
def toolbox(p, c):
    p.turn(-14, 18, 40); p.put(p.rr(15, 14, 22, 60), STEEL, .8, .8, .4); p.put(p.rr(10, -14, 27, 20, 6), ORANGE, .9); p.turn(10, 80, 40); p.put(p.rr(77, 0, 86, 60), WOOD, .9, .8, .5); p.put(p.rr(62, -12, 101, 5, 4), STEEL, .9); p.turn()
    p.put(p.rr(34, 24, 66, 50, 9) & ~p.rr(41, 31, 59, 50, 4), SLATE, .9, .8, .5); p.put(p.rr(0, 38, 100, 98, 7), c); p.flat(p.rr(0, 57, 100, 60.5), INK); p.put(p.rr(41, 50, 59, 71, 4), GOLD, .9); p.flat(p.rr(47.5, 58, 52.5, 66, 2), INK)


# notes
@icon(GREEN)
def tag(p, c):
    p.turn(-38); m = round_(p, p.poly([(0, 50), (24, 22), (104, 22), (104, 78), (24, 78)]), 3) & ~p.el(20, 50, 7); p.put(m, c); p.flat(glyph(p, '#', 47, 33, 38, 34, 7), PAPER); p.put(p.cv(((20, 50), (2, 44), (-12, 58), (-24, 48)), 4.5), WOOD, .7, 0, 0)
@icon(BLUE)
def table_view(p, c):
    m = p.rr(0, 4, 92, 82, 6); p.put(m, PAPER, dark=.7); p.flat(m & p.rr(0, 0, 100, 24), c); p.flat(m & (p.rr(0, 42, 100, 62)), (222, 230, 246)); p.flat(m & np.any([p.rr(x, 0, x + 3, 100) for x in (29, 60)] + [p.rr(0, y, 100, y + 3) for y in (23, 42, 61)], 0), INK)
    for y in (33.5, 52.5, 71.5): p.flat(p.ln([(8, y), (21, y)], 4.5) | p.ln([(39, y), (52, y)], 4.5) | p.ln([(70, y), (82, y)], 4.5), (142, 154, 182))
    p.flat(np.any([p.ln([(a, 14), (a + 12, 14)], 4.5) for a in (9, 40, 70)], 0), PAPER); p.put(p.rr(54, 58, 108, 94, 6), GOLD); p.flat(p.ln([(65, 76), (76, 85), (96, 67)], 7), INK)
@icon(RED)
def calendar(p, c):
    m = p.rr(2, 12, 98, 102, 9); p.put(m, PAPER); p.flat(m & p.rr(0, 0, 100, 37), c); p.flat(m & p.rr(0, 36, 100, 39), INK); p.put(np.any([p.rr(x - 4.5, -2, x + 4.5, 25, 4.5) for x in (27, 73)], 0), STEEL, .9, .8, .5)
    for i in range(12): x, y = 20 + 20 * (i % 4), 52 + 17 * (i // 4); p.flat(p.rr(x - 6, y - 5, x + 6, y + 5, 2), (160, 172, 200) if i != 6 else c)
    p.flat(p.arc(60, 69, 13, 0, 360, 4.5, 12), c)
@icon(GOLD)
def pencil(p, c):
    p.turn(45); p.put(p.rr(36, -20, 64, 4, 7), PINK); p.put(p.rr(36, -6, 64, 6), STEEL, .9, .8, .6); p.put(p.poly([(36, 84), (64, 84), (50, 116)]), (246, 212, 168)); p.flat(p.poly([(44.5, 104), (55.5, 104), (50, 118)]), INK); p.put(p.rr(36, 6, 64, 86), c); p.flat(p.rr(45, 6, 47.5, 86) | p.rr(54, 6, 56.5, 86), shade(c))
@icon(BLUE)
def book(p, c):
    p.turn(-11); p.put(p.poly([(-4, 20), (50, 28), (104, 20), (104, 90), (54, 98), (46, 98), (-4, 90)]), c); L = np.concatenate([curve([(3, 12), (28, 8), (50, 20)], False), curve([(50, 90), (28, 78), (3, 82)], False)]); R = L * (-1, 1) + (100, 0); p.put(p.poly(L), PAPER, .8, 0, .5); p.put(p.poly(R), PAPER, .8, 0, .7)
    for y in (28, 42, 56): q = curve([(12, y - 2), (28, y - 2), (42, y + 5)], False); p.flat(p.ln(q, 4.5), (142, 154, 182)); y != 28 and p.flat(p.ln(q * (-1, 1) + (100, 0), 4.5), (142, 154, 182))
    p.put(p.poly([(74, 8), (87, 6), (87, 42), (80.5, 34), (74, 43)]), RED, .7, 0, 0)


# things of a game
@icon((206, 218, 238))
def sword(p, c):
    p.turn(45); b = p.poly([(39, 72), (39, 0), (50, -18), (61, 0), (61, 72)]); p.put(b, c, dark=0); p.flat(b & p.rr(50, -30, 70, 80), shade(c)); p.flat(b & p.rr(48.6, 0, 51.4, 72), SLATE); p.put(p.rr(43, 78, 57, 104), WOOD); p.flat(p.ln([(44, 88), (56, 84)], 3) | p.ln([(44, 97), (56, 93)], 3), INK); p.put(p.el(50, 107, 9), GOLD); p.put(p.rr(22, 68, 78, 81, 6), GOLD)
@icon(STEEL)
def pickaxe(p, c):
    p.turn(45); p.put(p.rr(44, 0, 56, 116, 4), WOOD); p.put(p.poly(np.concatenate([curve([(-8, 40), (16, 10), (50, -4), (84, 10), (108, 40)], False), curve([(108, 40), (80, 26), (50, 20), (20, 26), (-8, 40)], False)])), c); p.put(p.rr(38, -8, 62, 24, 4), SLATE, .9)
@icon(RED)
def heart(p, c): p.put(heart_shape(p), c, dark=1.3); p.flat(p.arc(27, 30, 13, 180, 265, 7), (255, 214, 214))
@icon(PURPLE)
def potion(p, c):
    p.put(p.el(50, 66, 38) | p.rr(37, 8, 63, 50), (220, 240, 252)); m = p.el(50, 66, 31); p.flat(m & p.rr(0, 56, 100, 100), c); p.flat(m & ~move(m, -.05 * p.n) & p.rr(0, 56, 100, 100), shade(c)); p.flat(p.el(50, 57, 29.5, 5), light(c)); p.flat(p.el(38, 72, 5) | p.el(53, 82, 3.6) | p.el(57, 68, 3), light(c)); p.flat(p.arc(50, 66, 31, 195, 235, 5), (255, 255, 255))
    p.put(p.rr(38, -10, 62, 10, 4), WOOD); p.put(p.rr(30, 6, 70, 17, 5), STEEL, .9, 1, .6)
@icon(ORANGE)
def torch(p, c):
    p.turn(24); p.put(p.poly([(40, 52), (60, 52), (55, 118), (45, 118)]), WOOD); f = lambda k: [(50 + (x - 50) * k, 48 + (y - 48) * k) for x, y in ((50, 52), (30, 44), (22, 24), (32, 4), (38, 14), (46, -8), (60, -26), (62, -6), (76, 10), (78, 28), (68, 45))]
    p.put(p.blob(f(1)), RED); p.flat(p.blob(f(.74)), c); p.flat(p.blob(f(.44)), (255, 226, 92)); p.put(p.rr(32, 44, 68, 62, 5), SLATE); p.flat(p.rr(33, 51, 67, 55), GOLD)
@icon(PURPLE)
def egg(p, c):
    t = np.linspace(0, 2 * math.pi, 120, False); m = p.poly(np.stack([50 + 37 * np.cos(t) * (1 + .14 * np.sin(t)), 52 + 48 * np.sin(t)], 1)); p.put(m, (255, 240, 212), dark=1.4); p.flat(m & (p.cv(((8, 32), (22, 26), (36, 32), (50, 26), (64, 32), (78, 26), (92, 32)), 8) | p.rr(0, 82, 100, 104)), c); p.flat(m & np.any([p.el(x, 71, 4.5) for x in (18, 34, 50, 66, 82)], 0), GOLD); p.flat(m & p.ln([(8, 46), (24, 54), (36, 44), (48, 57), (60, 45), (72, 56), (92, 45)], 4.5), INK)
@icon(RED)
def dynamite(p, c):
    p.turn(18); p.put(p.cv(((50, 14), (48, -2), (62, -12), (76, -8)), 5), WOOD, .8, 0, 0); p.put(star5(p, 80, -8, 16, .5, -70), ORANGE, .8, 0, 0); p.flat(p.el(80, -8, 6), (255, 236, 130))
    for x in (6, 66, 36): p.put(p.rr(x, 16 if x != 36 else 10, x + 28, 98 if x != 36 else 104, 6), c)
    p.put(p.rr(0, 46, 100, 66, 4), NAVY, .9, .8, .6); p.flat(p.rr(4, 54, 96, 58), GOLD)
@icon(STEEL)
def bucket(p, c):
    p.put(p.arc(50, 34, 42, 180, 360, 6, 40), SLATE, .9, .8, .3); p.put(p.poly([(6, 34), (94, 34), (80, 100), (20, 100)]), c, dark=1.2); p.flat(p.poly([(10.5, 54), (89.5, 54), (88, 61), (12, 61)]), shade(c)); p.put(p.el(50, 34, 46, 14), light(c), .9, 0, 0); p.put(p.el(50, 35, 37, 9), BLUE, .6, 0, 0); p.flat(p.cv(((28, 34), (38, 31), (48, 34), (58, 31)), 3), (210, 232, 255)); p.put(p.el(6, 36, 6) | p.el(94, 36, 6), SLATE, .8, .8, .4)
@icon((152, 176, 214))
def armour(p, c):
    p.put(p.poly([(20, 80), (49, 84), (46, 108), (14, 100)]) | p.poly([(80, 80), (51, 84), (54, 108), (86, 100)]), shade(c), .9); m = p.poly(np.concatenate([curve([(22, 10), (34, 4)], False), curve([(34, 4), (40, 18), (50, 23), (60, 18), (66, 4)], False), curve([(66, 4), (78, 10), (88, 44), (76, 70), (82, 90)], False), curve([(82, 90), (50, 97), (18, 90)], False), curve([(18, 90), (24, 70), (12, 44), (22, 10)], False)])); p.put(m, c, dark=1.3)
    p.flat(m & p.cv(((16, 46), (32, 58), (50, 48), (68, 58), (84, 46)), 4.5), shade(shade(c))); p.flat(m & p.ln([(50, 24), (50, 98)], 3), INK); p.flat(m & p.cv(((10, 74), (50, 82), (90, 74)), 8), GOLD); p.flat(m & p.cv(((34, 4), (40, 18), (50, 23), (60, 18), (66, 4)), 8), GOLD)
    p.put(p.el(8, 26, 20, 17), c); p.put(p.el(92, 26, 20, 17), c); p.flat(p.el(8, 28, 4.5) | p.el(92, 28, 4.5), GOLD); p.put(p.poly([(50, 28), (59, 38), (50, 48), (41, 38)]), RED, .7, .8, .5)
@icon((74, 214, 196))
def gem(p, c):
    A, B, C, D, E, F, G, H = (22, 10), (50, 10), (78, 10), (102, 40), (68, 40), (32, 40), (-2, 40), (50, 98); p.put(p.poly([A, C, D, H, G]), c, 1, 0, 0); w = tuple(round(v * .3 + 255 * .7) for v in light(c))
    for q, k in (((G, A, F), c), ((A, B, F), light(c)), ((B, E, F), w), ((B, C, E), light(c)), ((C, D, E), shade(c)), ((G, F, H), light(c)), ((F, E, H), c), ((E, D, H), shade(c))): p.flat(p.poly(q), k)
    p.flat(np.any([p.ln(q, 2.4) for q in ((G, D), (A, F, B, E, C), (F, H, E))], 0), shade(shade(c)))
@icon(GREEN)
def island(p, c):
    p.put(p.poly(curve([(6, 60), (94, 60), (84, 78), (66, 84), (54, 108), (40, 90), (20, 82)])), WOOD); p.flat(p.el(30, 76, 4) | p.el(66, 74, 5) | p.el(50, 88, 3.5), shade(WOOD)); p.put(p.rr(56, 14, 65, 52), WOOD, .9, .8, .6); p.put(p.el(60, -4, 20, 17) | p.el(44, 10, 15, 13) | p.el(77, 10, 15, 13) | p.el(60, 12, 18, 13), shade(c)); p.put(p.rr(-2, 46, 102, 62, 8) | p.el(22, 62, 9, 8) | p.el(52, 62, 8, 11) | p.el(80, 62, 10, 7), c); p.put(p.el(22, 46, 11, 8) & p.rr(0, 0, 100, 48), STEEL, .8)


# feelings and marks
@icon(RED)
def exclamation(p, c):
    for x, a in ((26, -9), (74, 9)): p.turn(a, x, 100); p.put(round_(p, p.poly([(x - 13, 2), (x + 13, 2), (x + 6, 58), (x - 6, 58)]), 4) | p.el(x, 86, 13), c)
@icon((250, 248, 242))
def skull(p, c):
    p.put(p.el(50, 40, 46, 41) | p.rr(24, 56, 76, 98, 9), c, dark=1.3); p.flat(p.el(31, 46, 13, 14) | p.el(69, 46, 13, 14) | p.poly([(50, 58), (57, 71), (43, 71)]), INK); p.flat(np.any([p.ln([(x, 84), (x, 100)], 4) for x in (37, 50, 63)], 0), INK); p.flat(p.el(27, 41, 3.6) | p.el(65, 41, 3.6), (255, 255, 255))
@icon(PURPLE)
def score_100(p, c):
    p.put(p.poly([(28, 60), (10, 104), (28, 98), (38, 110), (50, 72)]) | p.poly([(72, 60), (90, 104), (72, 98), (62, 110), (50, 72)]), BLUE); t = np.linspace(0, 2 * math.pi, 240, False); r = 45 + 4 * np.cos(14 * t); p.put(p.poly(np.stack([50 + r * np.cos(t), 42 + r * np.sin(t)], 1)), c); p.put(p.el(50, 42, 36), PAPER, .7, 0, 0)
    p.flat(glyph(p, '1', 18, 30, 11, 25, 7) | glyph(p, '0', 36.5, 30, 14, 25, 7) | glyph(p, '0', 60, 30, 14, 25, 7), INK)
@icon(GOLD)
def crown(p, c):
    p.put(round_(p, p.poly([(4, 26), (28, 54), (50, 10), (72, 54), (96, 26), (88, 84), (12, 84)]), 2), c, dark=1.2); p.put(p.el(4, 22, 8) | p.el(50, 6, 9) | p.el(96, 22, 8), RED, .9); p.put(p.rr(7, 76, 93, 95, 5), c); p.flat(p.el(50, 85.5, 5.5), RED); p.flat(p.el(27, 85.5, 4.5) | p.el(73, 85.5, 4.5), BLUE)
@icon(ORANGE)
def boom(p, c):
    R = (50, 24, 44, 23, 54, 26, 43, 22, 52, 25, 46, 23, 55, 24, 42, 22, 50, 25, 45, 23); f = lambda k: p.poly([(50 + r * k * math.cos(i * math.pi / 10 - 1.4), 50 + r * k * math.sin(i * math.pi / 10 - 1.4)) for i, r in enumerate(R)])
    p.put(np.any([p.el(*q) for q in ((18, 26, 13), (84, 30, 12), (24, 80, 13), (78, 80, 13))], 0), STEEL, .9); p.put(f(1.12), RED, .9, 1, .7); p.flat(f(.9), c); p.flat(f(.64), GOLD); p.flat(f(.36), PAPER)
@icon(PURPLE)
def eyes(p, c):
    p.put(p.cv(((32, 14), (26, 0), (14, -6)), 6) | p.cv(((68, 14), (74, 0), (86, -6)), 6), c, .9, .8, .4); p.put(p.el(50, 56, 45, 50) & p.rr(-10, 0, 110, 80), c); p.put(p.el(32, 44, 16, 19) | p.el(70, 44, 16, 19), PAPER, .8, 0, .7); p.flat(p.el(40, 47, 7.5, 10) | p.el(78, 47, 7.5, 10), INK); p.flat(p.el(42, 43, 2.8) | p.el(80, 43, 2.8), PAPER)
    p.put(p.rr(-8, 72, 108, 100, 5), WOOD); p.flat(p.ln([(8, 88), (40, 88)], 3) | p.ln([(58, 92), (94, 92)], 3), shade(WOOD)); p.put(np.any([p.el(x, 73, 6, 9) for x in (4, 15, 85, 96)], 0), c, .8, .8, .5)
@icon(RED)
def broken_heart(p, c):
    Z = [(50, -20), (50, 20), (38, 36), (60, 50), (42, 66), (50, 120)]
    for a, x in ((-11, -60), (11, 160)): p.turn(a, 50, 104); p.put(heart_shape(p) & p.poly(Z + [(x, 120), (x, -20)]), c)
    p.turn(-11, 50, 104); p.flat(p.arc(27, 30, 13, 180, 265, 7), (255, 214, 214))
@icon(RED)
def siren(p, c):
    p.put(np.any([p.ln([(50 + r * math.cos(a), 50 + r * math.sin(a)) for r in (43, 57)], 8) for a in np.radians((-180, -135, -90, -45, 0))], 0), GOLD, .9, .8, .4); p.put(p.rr(22, 40, 78, 86) | p.el(50, 42, 28, 26), c, dark=1.2); p.flat(p.rr(42, 48, 58, 84, 7), (255, 226, 92)); p.flat(p.arc(50, 42, 19, 185, 250, 5), (255, 222, 222)); p.put(p.rr(6, 80, 94, 102, 6), SLATE)
@icon(RED)
def running_out(p, c):
    p.put(p.ln([(60, 74), (78, 88), (70, 106), (84, 108)], 8) | p.ln([(40, 76), (26, 92), (6, 88), (0, 98)], 8), NAVY, .9, 0, 0); p.put(p.ln([(86, 44), (102, 54), (114, 42)], 7) | p.ln([(14, 46), (-2, 40), (-10, 54)], 7), NAVY, .9, 0, 0)
    p.turn(8, 50, 44); dial(p, 50, 42, 40, c); t = np.radians(np.linspace(-140, -90, 20)); p.flat(p.poly([(50, 42)] + [(50 + 28 * math.cos(a), 42 + 28 * math.sin(a)) for a in t]), c); p.flat(p.ln([(50, 42), (29, 24)], 5.5) | p.ln([(50, 42), (50, 22)], 5.5), INK); p.flat(p.el(50, 42, 4.5), INK); p.turn(); p.put(p.poly([(98, -4), (105, 10), (91, 10)]) | p.el(98, 12, 7), CYAN, .8, .8, .5)
def upright(p, c, f): p.put(round_(p, p.poly([(x, f(y)) for x, y in ((33, 97), (33, 50), (6, 50), (50, 3), (94, 50), (67, 50), (67, 97))]), 3), c)
@icon(GREEN)
def arrow_up(p, c): upright(p, c, lambda y: y)
@icon(ORANGE)
def arrow_down(p, c): upright(p, c, lambda y: 100 - y)


# world, pictures and sound
@icon(GREEN)
def map_(p, c):
    a, b, d = p.poly([(-6, 26), (31, 8), (31, 86), (-6, 104)]), p.poly([(31, 8), (69, 26), (69, 104), (31, 86)]), p.poly([(69, 26), (106, 8), (106, 86), (69, 104)]); p.put(a | b | d, light(c), dark=.6); p.flat(b, c); p.flat(p.cv(((-8, 56), (14, 46), (31, 56), (52, 54), (69, 72), (108, 58)), 8) & p.body, CYAN); p.flat(p.ln([(31, 8), (31, 86)], 2.4) | p.ln([(69, 26), (69, 104)], 2.4), INK)
    p.flat(np.any([p.ln(q, 5) for q in (((8, 86), (16, 80)), ((26, 74), (35, 74)), ((46, 78), (55, 79)))], 0), RED); p.put(p.ln([(64, 4), (94, 38)], 13) | p.ln([(94, 4), (64, 38)], 13), RED)
@icon(PURPLE)
def portal(p, c):
    p.put(p.rr(-2, 88, 102, 107, 4), SLATE); p.put(p.rr(8, 76, 92, 92, 3), SLATE); p.put(p.el(50, 48, 41, 52), STEEL); p.put(p.el(50, 48, 31, 41), c, .7, 0, 0); r = np.linspace(1, .08, 50)
    for a in (0, 2.1, 4.2): p.flat(p.ln(np.stack([50 + 25 * r * np.cos(a + 4.6 * (1 - r)), 48 + 34 * r * np.sin(a + 4.6 * (1 - r))], 1), 5), light(c))
    p.flat(p.el(50, 48, 6, 8), PAPER)
@icon(GREEN)
def flag(p, c):
    p.put(p.el(14, 100, 20, 7), WOOD, .9, .8, .6); p.put(p.poly(np.concatenate([curve([(16, 6), (40, 0), (66, 12), (100, 4)], False), curve([(100, 58), (66, 66), (40, 54), (16, 60)], False)])), c, dark=1.2); p.flat(star5(p, 56, 33, 17, .5), PAPER); p.put(p.rr(9, -6, 19, 100, 4), STEEL, .9, .8, .5); p.put(p.el(14, -7, 8), GOLD, .9)
@icon(CYAN)
def mesh(p, c):
    H = [(50 + 48 * math.cos(math.radians(60 * i)), 50 + 48 * math.sin(math.radians(60 * i))) for i in range(6)]; T = [(50 + 25 * math.cos(math.radians(a)), 50 + 25 * math.sin(math.radians(a))) for a in (30, 150, 270)]; p.put(p.poly(H), c, .8, 0, 0)
    F = [((H[0], H[1], T[0]), shade(c)), ((H[1], T[1], T[0]), shade(c)), ((H[1], H[2], T[1]), c), ((H[2], H[3], T[1]), c), ((H[3], T[1], T[2]), light(c)), ((H[3], H[4], T[2]), light(c)), ((H[4], H[5], T[2]), light(c)), ((H[5], T[2], T[0]), c), ((H[5], H[0], T[0]), shade(c)), (T, light(c))]; [p.flat(p.poly(q), k) for q, k in F]
    p.flat(np.any([p.ln([*q, q[0]], 2.6) for q, _ in F], 0), INK); p.put(np.any([p.el(x, y, 7) for x, y in H + T], 0), ORANGE, .8, .8, .5)
@icon((58, 66, 104))
def video(p, c):
    p.put(p.rr(2, 36, 98, 98, 6), c)
    for a, y in ((0, 24), (-15, 7)): p.turn(a, 4, 22); m = p.rr(2, y, 98, y + 16, 2); p.put(m, PAPER, 1, 0, 0); p.flat(np.any([p.poly([(x, y), (x + 13, y), (x + 13 + (9 if a else -9), y + 16), (x + (9 if a else -9), y + 16)]) for x in range(-4, 110, 27)], 0) & m, INK)
    p.turn(); p.flat(play_sign(p, 49, 69, 20), GOLD)
@icon(BLUE)
def download(p, c): p.put(p.ln([(4, 66), (4, 94), (96, 94), (96, 66)], 15), SLATE, dark=.6); p.put(round_(p, p.poly([(35, -4), (65, -4), (65, 32), (86, 32), (50, 74), (14, 32), (35, 32)]), 3), c)
@icon(PURPLE)
def gamepad(p, c):
    p.put(p.rr(18, 12, 34, 30, 5) | p.rr(66, 12, 82, 30, 5), SLATE, .9, .8, .5); p.put(p.blob([(22, 22), (50, 26), (78, 22), (98, 36), (106, 78), (92, 92), (72, 74), (50, 71), (28, 74), (8, 92), (-6, 78), (2, 36)]), c, dark=1.2); p.flat(p.rr(16, 40, 36, 47, 1.5) | p.rr(22.5, 33.5, 29.5, 53.5, 1.5), INK)
    for x, y, q in ((74, 34, GREEN), (74, 53, GOLD), (64, 43.5, PINK), (84, 43.5, GOLD)): p.flat(p.el(x, y, 5.2), q)
    p.flat(p.ln([(45, 40), (55, 40)], 4), PAPER); p.put(p.el(39, 62, 7) | p.el(61, 62, 7), SLATE, .7, .8, .5)
@icon((236, 190, 134))
def palette(p, c):
    p.put(p.blob([(48, 6), (82, 16), (98, 44), (86, 62), (66, 62), (58, 74), (62, 90), (44, 100), (12, 84), (-2, 50), (14, 18)]) & ~p.el(40, 78, 8.5), c)
    for x, y, q in ((18, 58, RED), (24, 34, GOLD), (48, 22, GREEN), (74, 30, BLUE)): p.flat(p.el(x, y, 9), q)
    p.turn(40, 74, 62); p.put(p.rr(70, 24, 78, 62, 3), WOOD, .9, .8, .5); p.turn(40, 74, 62); p.put(p.rr(68, 58, 80, 70, 2), STEEL, .8, .8, .5); p.put(p.poly(curve([(68, 70), (80, 70), (81, 82), (74, 96), (67, 82)])), PURPLE, .8, .8, .6)
@icon(CYAN)
def image(p, c):
    p.turn(12); p.put(p.rr(6, 8, 98, 80, 4), STEEL); p.turn(-5); p.put(p.rr(0, 14, 96, 92, 5), PAPER); w = p.rr(8, 22, 88, 78, 2); p.flat(w, c); p.flat(w & p.el(70, 38, 9), (255, 236, 130)); p.flat(w & p.poly([(30, 90), (66, 46), (104, 90)]), shade(GREEN)); p.flat(w & p.poly([(-10, 90), (32, 38), (72, 90)]), GREEN)
@icon(BLUE)
def speaker(p, c): p.put(p.arc(46, 50, 24, -48, 48, 9) | p.arc(46, 50, 46, -48, 48, 9), ORANGE, dark=.5); p.put(round_(p, p.poly([(-2, 34), (18, 34), (46, 8), (46, 92), (18, 66), (-2, 66)]), 3), c); p.flat(p.rr(18, 20, 21, 80) & p.body, INK)
@icon(RED)
def microphone(p, c):
    p.turn(38); p.put(p.poly([(33, 40), (67, 40), (59, 116), (41, 116)]), NAVY); p.put(p.rr(42, 112, 58, 122, 3), STEEL, .9, .8, .5); m = p.el(50, 10, 28); p.put(m, STEEL, dark=1.2); p.flat(m & np.any([p.ln([(20, y), (80, y + 0)], 2.6) for y in (-6, 5, 16)] + [p.ln([(x, -20), (x, 40)], 2.6) for x in (39, 50, 61)], 0), SLATE); p.put(p.rr(27, 32, 73, 45, 5), c, .9); p.flat(p.rr(46, 58, 54, 74, 4), GREEN)
@icon((70, 178, 190))
def camera(p, c):
    p.put(p.rr(12, 12, 28, 30, 3), RED, .9, .8, .5); m = p.rr(0, 22, 100, 90, 10) | p.poly([(32, 26), (39, 6), (69, 6), (76, 26)]); p.put(m, STEEL); p.flat(m & p.rr(-5, 38, 105, 76), c); p.flat(p.rr(82, 28, 92, 34, 2), (255, 236, 130)); p.put(p.el(52, 56, 29), SLATE); p.put(p.el(52, 56, 19), NAVY, .6, 0, 0); p.flat(p.el(52, 56, 11), BLUE); p.flat(p.el(45, 49, 5), (255, 255, 255))
@icon(RED)
def shop(p, c):
    p.put(p.rr(6, 30, 94, 100, 3), (255, 230, 186)); p.put(p.rr(56, 56, 82, 100, 2), WOOD, .7, .8, .6); p.flat(p.el(76, 79, 2.6), GOLD); p.put(p.rr(16, 56, 46, 82, 2), CYAN, .7, .8, 0); m = p.poly([(4, 2), (96, 2), (104, 36), (-4, 36)]) | np.any([p.el(6.8 + 21.6 * i, 37, 10.8, 10) for i in range(5)], 0); p.put(m, c)
    p.flat(m & np.any([p.poly([(22.4 + 36.8 * i, 0), (40.8 + 36.8 * i, 0), (39.2 + 43.2 * i, 50), (17.6 + 43.2 * i, 50)]) for i in (0, 1)], 0), PAPER)
@icon(PINK)
def gift(p, c):
    p.put(p.blob([(50, 24), (36, 26), (16, 20), (14, 2), (30, -4), (44, 8)]) | p.blob([(50, 24), (64, 26), (84, 20), (86, 2), (70, -4), (56, 8)]), GOLD); p.flat(p.el(28, 11, 6, 5) | p.el(72, 11, 6, 5), shade(GOLD)); p.put(p.rr(8, 44, 92, 102, 4), c); p.flat(p.rr(41, 44, 59, 102), GOLD); p.put(p.rr(0, 26, 100, 49, 5), c); p.flat(p.rr(41, 26, 59, 49), GOLD); p.put(p.el(50, 22, 10, 9), GOLD, .8)
@icon((252, 249, 240))
def cursor(p, c): p.put(np.any([p.ln([(26 + r * math.cos(a), 22 + r * math.sin(a)) for r in (19, 33)], 7.5) for a in np.radians((158, 203, 248, 293, 338))], 0), GOLD, .9, .8, .4); p.put(round_(p, p.poly([(26, 20), (26, 94), (43, 78), (56, 106), (70, 99), (57, 72), (80, 70)]), 2), c, dark=1.2)
@icon(ORANGE)
def branch(p, c):
    p.put(p.ln([(22, 12), (22, 90)], 9) | p.cv(((22, 74), (34, 58), (62, 50), (76, 34), (78, 20)), 9), SLATE, .9, .8, .4)
    for x, y, q in ((22, 8, BLUE), (22, 92, BLUE), (78, 18, c)): p.put(p.el(x, y, 15), q); p.flat(p.el(x, y, 5.5), PAPER)
@icon(GOLD)
def bell(p, c):
    p.turn(12); p.put(p.el(50, 92, 13), shade(c)); p.put(p.el(50, 2, 9), c); p.put(p.poly(np.concatenate([curve([(4, 84), (18, 66), (22, 34), (50, 4)], False), curve([(50, 4), (78, 34), (82, 66), (96, 84)], False)])), c, dark=1.3); p.put(p.rr(-2, 76, 102, 91, 7), c); p.flat(p.arc(50, 38, 19, 185, 235, 6), (255, 244, 200))


# ---------- from a drawing to a sticker
@functools.lru_cache(512)
def draw(name, size=160, color=None):
    """RGBA array (read only) size x size. color = (r, g, b) in place of the icon's own main colour."""
    f, own = ICONS[name]; c = tuple(color) if color is not None else own; t = Pen(650); f(t, c); b = span(t.body); L = max(b[2] - b[0], b[3] - b[1]) / t.k      # first small, to see how big it is
    mid = tuple(((b[i] + b[i + 2]) / 2 - t.n / 2) / t.k + 50 for i in (0, 1)); part = t.body.sum() / t.k ** 2 / L ** 2; whole = .925 - .09 * min(1., max(0., (part - .55) / .4))      # a full square looks bigger than a star
    n = max(8, int(size)) * 4; p = Pen(n, (whole - 2 * (LINE + RIM)) * n / L, mid); f(p, c)
    full = grow(p.solid, RIM * n); a = np.dstack([p.rgb, full.astype(np.uint8) * 255]); a[full & ~p.solid, :3] = 255; q = np.array(Image.fromarray(a).reduce(4)); q.setflags(write=False); return q


def span(m): y, x = np.nonzero(m.any(1))[0], np.nonzero(m.any(0))[0]; return x[0], y[0], x[-1] + 1, y[-1] + 1


# ---------- from a word of the script to an icon. Words that are in nearly every line (how, why, see, next, never) have none on purpose
WORDS = dict(
    robot='ai bot robot agent assistant claude chatgpt gpt gemini llm model subagent automation automatic autopilot', brain='brain think thinking thought memory remember mind smart intelligence learn context reason reasoning forget forgot',
    chat='chat message talk conversation reply answer comment dialog discord', prompt='prompt terminal command console code coding cli shell programming powershell bash', folder='folder directory vault project workspace', file='file document doc script page pdf markdown readme text heading',
    note='note reminder todo list task sticky', link='link url chain backlink connect connection connected', graph='graph network web node graphview obsidian relation', database='database datastore data storage sql store record',
    key='key apikey password login credential access', lock='lock locked secure private secret closed', open_lock='unlock unlocked openlock public permission', shield='shield security safe safety protect protection defend guard anticheat',
    bug='bug glitch exploit exploiter debug virus malware insect', wrench='wrench fix fixed repair tool build builder maintenance', gear='gear setting config configuration option setup engine mechanic cog', plug='plug plugin api connector integration socket extension addon install mcp',
    server='server host hosting backend rack datacenter', cloud='cloud upload online weather', laptop='laptop computer pc desktop macbook developer dev website browser', phone='phone mobile smartphone iphone android app',
    clock='clock time hour minute alarm schedule daily', hourglass='hourglass wait waiting slow patience loading sand', stopwatch='stopwatch timer seconds speedrun countdown cooldown quick', coin='coin token robux gold currency credit price cost buy',
    money='money cash dollar bucks paid pay salary rich profit revenue income', chart_up='chart growth grow increase rise rising gain stats statistics analytics views trend viral', chart_down='decrease drop dropping fall falling loss lose decline worse chartdown', warning='warning danger dangerous careful error alert caution risk risky beware',
    check='check yes correct done works working finished ready approve approved checkmark tick', cross='cross wrong fail failed failure ban banned mistake broken incorrect', question='question ask unknown mystery confused help quiz', bulb='bulb idea tip trick hint lightbulb insight creative',
    star='star best favorite favourite rating review perfect legendary', trophy='trophy win won winner winning champion prize award victory leaderboard', fire='fire hot flame burn burning lava streak', bolt='bolt lightning fast faster speed power energy electric electricity instant instantly thunder',
    rocket='rocket launch ship publish boost startup deploy', bomb='bomb explode crash', magnifier='magnifier search find found research zoom inspect magnifyingglass google lookup', eye='eye watch vision visible hidden',
    trash='trash delete deleted remove garbage bin junk rubbish trashcan', box='box package crate item product delivery parcel inventory', chest='chest treasure loot reward lootbox', gate='gate door castle entrance dungeon entry',
    player='player avatar character noob gamer head skin user', crowd='crowd people team everyone community group friends audience subscriber follower multiplayer everybody', arrow='arrow direction forward', target='target goal aim focus accuracy bullseye dart', blocks='block roblox game cube brick voxel studio obby',
    # second pack
    basepart='basepart wedgepart primitive gizmo', luau='luau lua localscript modulescript serverscript snippet syntax function variable', remote_event='remoteevent remotefunction remote signal broadcast antenna replicate replication wireless', spawn='spawn respawn spawnpoint spawnlocation spawner',
    baseplate='baseplate stud', curve='curve easing tween keyframe animation animate bezier interpolation', playtest='playtest playtester play', player_count='playercount concurrent ccu playerbase population',
    prompt_bubble='promptbubble instruction instruct', text_token='texttoken tokenizer tokenize tokenization subword vocabulary alphabet', context_window='contextwindow contextlength compaction', skill_card='skillcard skill ability talent perk expertise',
    rules='rules ruleset guideline checklist claudemd requirement policy', chip='chip processor cpu gpu ram hardware', robot_team='robotteam swarm orchestrator orchestrate orchestration multiagent parallel', toolbox='toolbox toolkit toolset',
    tag='tag hashtag label', table_view='tableview table spreadsheet csv column', calendar='calendar week weekly month monthly weekend appointment', pencil='pencil write writing wrote written edit editor draw drawing sketch', book='book wiki knowledge documentation tutorial lesson encyclopedia',
    sword='sword fight battle combat weapon pvp blade attack', pickaxe='pickaxe mining miner dig digging ore', heart='heart love health healthbar hp heal', potion='potion elixir brew flask poison', torch='torch torchlight lantern', egg='egg hatch incubator hatchery',
    dynamite='dynamite tnt explosive detonate detonator', bucket='bucket pail water', armour='armour armor chestplate breastplate', gem='gem diamond crystal jewel emerald ruby gemstone', island='island terrain biome landscape jungle forest',
    exclamation='exclamation important attention urgent', skull='skull dead death die died dying kill killer deadly', score_100='score100 hundredpercent flawless', crown='crown king queen royal vip', boom='boom blast explosion kaboom', eyes='eyes peek spy stare', broken_heart='brokenheart breakup hate',
    siren='siren emergency police ambulance', running_out='runningout deadline timeout expire hurry rush', arrow_up='arrowup upward higher upgrade levelup', arrow_down='arrowdown downward lower downgrade nerf reduce',
    map='map minimap location waypoint', portal='portal teleport teleporter warp', flag='flag checkpoint milestone quest', mesh='mesh meshpart polygon wireframe vertex vertices', video='video clip film movie footage', download='download', gamepad='gamepad controller joystick xbox playstation',
    palette='palette color colour paint painter painting artist', image='image photo picture screenshot thumbnail', speaker='speaker audio volume loud music noise', microphone='microphone mic voice voiceover podcast', camera='camera viewport', shop='shop market marketplace gamepass purchase merchant',
    gift='gift giveaway bonus', cursor='cursor click mouse pointer button clickable', branch='branch git commit github merge fork', bell='bell notification notify ping')
plain = lambda s: re.sub(r'[^a-z0-9]', '', str(s).lower())
LOOK = {plain(k): k for k in ICONS} | {w: k for k, v in WORDS.items() for w in v.split()}


def find(word):
    """The icon for a word of the script, or None. Whole words only, small endings are taken off."""
    w = re.sub(r"[\u2019']s?$", '', str(word).lower().strip(' .,!?:;"()*')); w = plain(w); T = [w]
    for end, new in (('ies', 'y'), ('es', ''), ('s', ''), ('ing', ''), ('ing', 'e'), ('ed', ''), ('ed', 'e')):
        if w.endswith(end) and len(w) - len(end) >= 3: q = w[:-len(end)]; T.append(q + new); end in ('ing', 'ed') and q[-1] == q[-2] and T.append(q[:-1])
    return next((LOOK[q] for q in T if q in LOOK), None)


def named(s): return s if s in ICONS else find(s)
def colour(V, c):
    """A letter of voice_cut.COL or "#rrggbb"."""
    if c is None: return None
    if c in V.COL: return tuple(V.COL[c])
    m = re.fullmatch(r'#?([0-9a-fA-F]{6})', str(c)); return tuple(bytes.fromhex(m[1])) if m else None


# ---------- kind "sticker"
SIZE, EDGE, STEP = 230, 36, .07          # pixels at size 1, the room a shadow needs, seconds between the icons of a row
def row(V, g):
    """(pixels of one icon, [middle x], middle y): moved inside the frame, with room for the overshoot."""
    n = int(g.get('count', 1)); room = V.W - 2 * EDGE; z = min(SIZE * g.get('size', 1.), room / (n * 1.02 + .15)); z = max(24, round(z)); w = z * (n * 1.02 + .13) / 2 + EDGE; h = z * 1.15 / 2 + EDGE
    x = O.clamp(g.get('x', .5) * V.W, w, V.W - w); y = O.clamp(g.get('y', .3) * V.H_, h, V.H_ - h); return z, [x + (i - (n - 1) / 2) * z * 1.02 for i in range(n)], y
def swap_time(g, sec): return O.clamp(g.get('swap_at', sec * .5), 0, max(0., sec - .15))


def sticker(V, P, im, g, u, sec, cache, font=None):
    """An icon pops in past its size and back, sways a little, turns into "swap" on the way, is gone in four frames."""
    fps = P.get('fps', 30); z, X, y = row(V, g); step = min(STEP, sec * .25 / len(X)); turn = swap_time(g, sec) if g.get('swap') else None
    def pic(k, c):
        if (k, c) not in cache: cache[k, c] = O.premult(O.shadow(np.array(draw(k, z, c)), EDGE, .42))
        return cache[k, c]
    for i, x in enumerate(X):
        v = u - i * step
        if v < -1e-6: continue
        new = turn is not None and v >= turn - 1e-6; q = pic(named(g['swap']), None) if new else pic(named(g['name']), colour(V, g.get('color')))
        def at(v):
            p = (max(0., v) * fps + 1) / (.2 * fps); e = O.back(p, 2.); s = e; a = -14 * (1 - e) + 2.2 * math.sin(2 * math.pi * v / 2.4 + i) * O.clamp(v / .4)
            if turn is not None: d = v - turn; s *= 1 - .5 * O.clamp(1 + d / .1) ** 2 if not new else .5 + .5 * O.back((max(0., d) * fps + 1) / (.2 * fps), 2.)
            return x, y + 3 * math.sin(2 * math.pi * v / 2.1 + i) * O.clamp(v / .4), max(.01, s * (1 - O.clamp((u - sec + .16) / .14) ** 2)), a
        O.put(im, q, [at(v - s / fps) for s in (O.BLUR if v * fps < 1.5 else (0,))], min(1., (v * fps + 1) / 2))


# ---------- kind "picture"
ENTER = ('left', 'right', 'up')
def zooming(g):
    z = g.get('zoom', 1); return (.5, .5, float(z)) if isinstance(z, (int, float)) else tuple(float(v) for v in z)
def marked(g):
    """The mark as {"rect": 4 numbers} or {"arrow": 2 numbers}. A bare list of 4 or 2 numbers is fine too."""
    m = g.get('mark'); return m if m is None or isinstance(m, dict) else {'rect': m} if len(m) == 4 else {'arrow': m}
def extent(w, h, deg): a = math.radians(abs(deg)); return w * math.cos(a) + h * math.sin(a), w * math.sin(a) + h * math.cos(a)


def card(V, P, g, sec):
    """(frames, their end times, picture w, h, border, middle x, y, tilt) of a picture card at rest."""
    f = V.rel(P, g['file']); Z = zooming(g)[2]; tilt = g.get('tilt', -2.5); w = V.W * O.clamp(g.get('width', .7), .1, .95); fps = P.get('fps', 30)
    for _ in range(2):          # the second time smaller, if the turned card would touch the edge of the frame
        F, E = O.source(V, f, O.even(w * Z), O.even(V.H_ * .56 * Z), 'width', sec, fps); h0, w0 = F[0].shape[:2]; pw, ph = O.even(w0 / Z), O.even(h0 / Z); b = max(8, round(pw * .018)); ew, eh = extent(pw + 2 * b, ph + 2 * b, tilt); k = (V.W - 2 * EDGE) / ew
        if k >= 1: break
        w = pw * k * .995
    x = O.clamp(g.get('x', .5) * V.W, ew / 2 + EDGE, V.W - ew / 2 - EDGE); y = O.clamp(g.get('y', .36) * V.H_, eh / 2 + EDGE, V.H_ - eh / 2 - EDGE); return F, E, pw, ph, b, x, y, tilt


def pen_line(q, pts, wide, col):
    for w, c in ((wide * 1.75, (255, 255, 255, 255)), (wide, (*col, 255))): cv2.polylines(q, [np.round(np.asarray(pts) * 8).astype(np.int32)], False, c, max(1, round(w)), cv2.LINE_AA, 3)


def mark(V, q, m, v, to):
    """The marker drawn by hand on the picture q, v seconds after it began. to(x, y) = place of a picture point now."""
    if v < 0: return
    h, w = q.shape[:2]; col = colour(V, m.get('color')) or O.RED; wide = max(9, w * .019)
    if 'rect' in m:
        x0, y0, x1, y1 = m['rect']; (a, b), (c, d) = to(min(x0, x1), min(y0, y1)), to(max(x0, x1), max(y0, y1)); r = min(c - a, d - b) * .16; s = w * .008; p = O.smooth((v + .03) / .4)
        C = [(a + r, b + s), (c - r, b - s), (c, b + r - s), (c + s, d - r), (c - r, d), (a + r, d + s), (a, d - r), (a - s, b + r), (a + r * .8, b - s), (a + r * 2.6, b - s * 2)]; L = curve(C, False, 10); pen_line(q, L[:max(2, round(len(L) * p))], wide, col); return
    x, y = m['arrow']; tip = np.array(to(x, y)); away = np.array((.5 * w, .5 * h)) - tip; n = math.hypot(*away); d = away / n if n > .12 * w else np.array((.707, -.707))
    if 'from' in m: t = math.radians(m['from']); d = np.array((math.cos(t), -math.sin(t)))
    L = max(.36 * min(w, h), wide * 9); side = np.array((-d[1], d[0])); p = O.smooth((v + .03) / .25); head = wide * 4.2; k = np.linspace(0, 1, 30)[:max(2, round(30 * p))][:, None]; line = tip + d * (L * (1 - k) + wide * .4 * k) + side * L * .09 * np.sin(math.pi * k)
    pen_line(q, line, wide, col)
    if v > .17: e = head * O.back((v - .17) / .13, 2.); g = d + side * .22; g = g / math.hypot(*g); s = np.array((-g[1], g[0])); pen_line(q, [tip + (g * .78 + s * .62) * e, tip, tip + (g * .78 - s * .62) * e], wide, col)


def picture(V, P, im, g, u, sec, cache, font=None):
    """An image as a card: slides in from a side or up, zooms slowly, a marker is drawn on it, slides out."""
    fps = P.get('fps', 30)
    if 'card' not in cache: cache['card'] = card(V, P, g, sec)
    F, E, w, h, b, x, y, tilt = cache['card']; zx, zy, Z = zooming(g); m = marked(g); t0 = m.get('at', min(.5, sec * .3)) if m else 0; i = O.playing(F, E, u); now = (i, round(u * fps) if Z > 1 else 0, min(round((u - t0) * fps), 14) if m else 0)
    if cache.get('now') != now:
        e = O.smooth(u / max(.1, sec)); z = 1 + (Z - 1) * e; H0, W0 = F[i].shape[:2]; ww, hh = W0 / z, H0 / z; x0 = O.clamp((.5 + (zx - .5) * e) * W0 - ww / 2, 0, W0 - ww); y0 = O.clamp((.5 + (zy - .5) * e) * H0 - hh / 2, 0, H0 - hh)
        q = np.array(F[i]) if (W0, H0) == (w, h) and z == 1 else cv2.warpAffine(F[i], np.float32([[w / ww, 0, -x0 * w / ww], [0, h / hh, -y0 * h / hh]]), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        if m: a = q[..., 3:] / 255.; q[..., :3] = np.round(q[..., :3] * a + 255 * (1 - a)); q[..., 3] = 255; mark(V, q, m, u - t0, lambda px, py: ((px * W0 - x0) * w / ww, (py * H0 - y0) * h / hh))
        if 'shell' not in cache: cache['shell'] = O.premult(O.shadow(V.box(w + 2 * b, h + 2 * b, (255, 255, 255), None, b * 2.6, 0, 255), EDGE)); cache['hole'] = O.rounded(np.full((h, w, 4), 255, np.uint8), b * 1.8)[..., 3]          # border and shadow stay, only the picture changes
        o = cache['shell'].copy(); e = EDGE + b; r = o[e:e + h, e:e + w, :3]; al = cv2.merge([cv2.multiply(q[..., 3], cache['hole'], scale=1 / 255)] * 3); r[:] = cv2.add(cv2.multiply(q[..., :3], al, scale=1 / 255), cv2.multiply(r, 255 - al, scale=1 / 255)); cache.update(now=now, q=o)
    side = g.get('enter', 'up'); dx, dy = {'left': (-1, 0), 'right': (1, 0)}.get(side, (0, 1)); far = 700
    def at(v):
        e = 1 - O.back((v * fps + 1) / (.27 * fps), 1.1); r = O.clamp((v - sec + .17) / .17) ** 2; k = O.clamp(v / .4); return x + dx * far * (e + r), y + dy * far * (e + r) + 4 * math.sin(2 * math.pi * v / 3.1) * k, 1., tilt + (9 if side != 'right' else -9) * (e + r) + .35 * math.sin(2 * math.pi * v / 3.7) * k
    f = int(u * fps + 1e-6); O.put(im, cache['q'], [at(u - s / fps) for s in (O.BLUR if f < 3 else (0,))], min(1., (f + 1) / 2, max(.15, (sec - u) / .1)))


# ---------- what overlay.py asks about both kinds
def area(V, P, g, sec):
    """x0 y0 x1 y1 at rest."""
    if g['kind'] == 'sticker': z, X, y = row(V, g); return X[0] - z / 2, y - z / 2, X[-1] + z / 2, y + z / 2
    _, _, w, h, b, x, y, tilt = card(V, P, g, .1); w, h = extent(w + 2 * b, h + 2 * b, tilt); return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def sounds(V, g, a, b):
    """(second, sound, loudness) for a graphic from a to b."""
    if g['kind'] == 'sticker':
        n = int(g.get('count', 1)); step = min(STEP, (b - a) * .25 / n); return [(a + .03 + i * step, 'pop', .8 if not i else .5) for i in range(n)] + ([(a + swap_time(g, b - a), 'click', .8)] if g.get('swap') else [])
    m = marked(g); return [(a + .1, 'whoosh', .8)] + ([(a + m.get('at', min(.5, (b - a) * .3)) + .03, 'click', .5)] if m else [])


def check(V, P, g):
    """[(level, message)] for one graphic."""
    o = []; fail = lambda m: o.append(('FAIL', m)); num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool); k = g['kind']; inside = lambda L, n: isinstance(L, (list, tuple)) and len(L) == n and all(num(v) and 0 <= v <= 1 for v in L)
    for f in ('x', 'y', 'size', 'swap_at', 'width', 'tilt'):
        if f in g and not num(g[f]): fail(f'{f} is a number')
    if k == 'sticker':
        if not g.get('name'): fail('sticker needs name')
        for f in ('name', 'swap'):
            if g.get(f) and not named(g[f]): fail(f'{f}: there is no icon for {g[f]}. Icons: ' + ' '.join(ICONS))
        if not (num(g.get('count', 1)) and g.get('count', 1) in range(1, 9)): fail('count is 1 to 8')
        if num(g.get('size', 1)) and not .4 <= g.get('size', 1) <= 3: fail('size is 0.4 to 3')
        if 'color' in g and colour(V, g['color']) is None: fail('color is one of ' + ' '.join(V.COL) + ' or #rrggbb')
        return o
    if not g.get('file'): fail('picture needs file')
    elif not os.path.isfile(V.rel(P, g['file'])): fail(f"there is no file {g['file']}")
    elif not g['file'].lower().endswith(O.STILL): fail('file: ' + ' '.join(O.STILL))
    if g.get('enter', 'up') not in ENTER: fail('enter: ' + ' '.join(ENTER))
    if num(g.get('width', .7)) and not .1 <= g.get('width', .7) <= .95: fail('width is 0.1 to 0.95 of the frame')
    if num(g.get('tilt', 0)) and abs(g.get('tilt', 0)) > 15: fail('tilt is -15 to 15 degrees')
    z = g.get('zoom', 1)
    if not (num(z) and 1 <= z <= 2 or isinstance(z, (list, tuple)) and len(z) == 3 and inside(z[:2], 2) and num(z[2]) and 1 <= z[2] <= 2): fail('zoom is 1 to 2, or [x, y, zoom]')
    m = g.get('mark')
    if m is not None:
        if isinstance(m, dict): ok = inside(m.get('rect'), 4) != inside(m.get('arrow'), 2) and num(m.get('at', 0)) and num(m.get('from', 0)) and ('color' not in m or colour(V, m['color']) is not None)
        else: ok = inside(m, 4) or inside(m, 2)
        if not ok: fail('mark is {"rect": [x0, y0, x1, y1]} or {"arrow": [x, y], "from": degrees}, 0 to 1 of the picture, with "at" in seconds and "color"')
    return o


if __name__ == '__main__':
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 160; N = list(ICONS); o = Image.new('RGB', (10 * n, -(-len(N) // 10) * n), (110, 200, 255))
    for i, k in enumerate(N): q = Image.fromarray(draw(k, n)); o.paste(q, (i % 10 * n, i // 10 * n), q)
    o.save(sys.argv[1])
