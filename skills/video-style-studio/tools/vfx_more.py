"""Second pack of effects for one moment of a film, tied to a word ("at"), and transitions that lie over a cut. All drawn here. V is voice_cut. Same interface as memefx.py.

EFFECTS  impact  lightning  smoke_poof  sparks  glow_outline  hologram  zoom_blur  magnify
CUTS     slide_push  zoom_through  shape_wipe  glitch_cut  page_peel  pixel_melt
All of them change the picture itself: voice_cut.paint calls them before words and graphics, so captions stay clean. "impact" here is a graphic, the shot field of that name is something else.

HOW A TRANSITION SEES BOTH CLIPS. It does not: a graphic gets one finished frame at a time. Its time is counted in frames round the cut (span), half before, half after.
Before the cut only the old clip is there, so only the old clip moves: it zooms, sags, shivers or gets covered, and no gap is opened (page_peel shows a dark gap under the corner). Every frame of it is
kept in the cache. From the cut on the frames are the new clip, and the last kept one lies over it and leaves. So the first frame after the cut still shows the old clip (or the shapes), and the hard cut is hidden.
The price: the old clip stands still while it leaves, 3 to 7 frames, which nobody sees in the motion.

RULES, suggest(role, used, nth): which effect and transition fit a line, and what not to put beside them. film(...): limits for a whole film.
python vfx_more.py    the rules as text.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math
import numpy as np, cv2
import overlay as O, stickers as S, memefx as M

EFFECTS = ('impact', 'lightning', 'smoke_poof', 'sparks', 'glow_outline', 'hologram', 'zoom_blur', 'magnify'); CUTS = ('slide_push', 'zoom_through', 'shape_wipe', 'glitch_cut', 'page_peel', 'pixel_melt'); KINDS = WHOLE = EFFECTS + CUTS
SECONDS = dict(impact=.6, lightning=.6, smoke_poof=.75, sparks=.9, glow_outline=1.1, hologram=1.1, zoom_blur=.5, magnify=1.15)          # without dur or until
LONGEST = dict(impact=1., lightning=1., smoke_poof=1.2, sparks=1.2, glow_outline=2.5, hologram=2.5, zoom_blur=.8, magnify=3.)
FRAMES = dict(slide_push=10, zoom_through=10, shape_wipe=14, glitch_cut=8, page_peel=14, pixel_melt=14); WAYS = ('left', 'right', 'up', 'down'); SHAPES = ('stud', 'block'); PICK = ('bright', 'dark', 'colour')
GREY = M.GREY; WHITE = (255, 255, 255); ease = lambda k: O.clamp(k) ** 2


# ---------- when
def frames(g, fps=30):
    """Length of a transition, always even. "frames" counts at 30 a second."""
    return max(2, 2 * round(g.get('frames', FRAMES[g['kind']]) * fps / 60))


def cut_frame(V, P, g, O_, end):
    """(first frame of the new clip, number of the shot it belongs to or None). "at" means the shot that starts there, 0.2 s of play."""
    fps = P.get('fps', 30); t = V.moment(P, g['at'], O_); t = max(0., t - V.EARLY) if isinstance(g['at'], str) else t; A = V.shots(P, O_, end) if P.get('shots') else []
    near = min(range(1, len(A)), key=lambda i: abs(A[i]['_t'] - t), default=None)
    if near is not None and abs(A[near]['_t'] - t) <= .2: return round(A[near]['_t'] * fps) + int(P.get('cuts_late', 0)), near
    return round(t * fps) + int(P.get('cuts_late', 0)), None


def span(V, P, g, O_, end):
    """From when to when. voice_cut.span asks here for the kinds of this file. A transition is counted in whole frames round its cut."""
    fps = P.get('fps', 30)
    if g['kind'] in CUTS: c, _ = cut_frame(V, P, g, O_, end); h = frames(g, fps) // 2; return max(0., (c - h) / fps - 1e-4), min(end, (c + h) / fps - 1e-4)
    a = max(0., V.moment(P, g['at'], O_) - .06); return a, min(end, V.moment(P, g['until'], O_) - .05 if 'until' in g else a + g.get('dur', SECONDS[g['kind']]))


# ---------- tools. im is changed in place, x y in pixels
def seed(g): return np.random.default_rng([7, int(abs(g.get('x', .5)) * 997), int(abs(g.get('y', .45)) * 991)])
def paint_colour(V, g, k): return S.colour(V, g.get('color', k)) or S.colour(V, k)
def mix(a, b, k): return tuple(int(round(p + (q - p) * k)) for p, q in zip(a, b))
def calm(c, most):
    """The same colour, darker when it is brighter than most (0 to 255). What covers much of the picture may not be a flash of white."""
    v = float(np.dot(c, GREY)); return c if v <= most else tuple(int(p * most / v) for p in c)
def poly(im, P_, c): cv2.fillPoly(im, [np.int32(np.round(np.asarray(P_) * 16))], c, cv2.LINE_AA, 4)
def disc(im, x, y, r, c): cv2.circle(im, (int(round(x * 16)), int(round(y * 16))), int(round(max(0., r) * 16)), c, -1, cv2.LINE_AA, 4) if r > .4 else None
def line(im, a, b, w, c): cv2.line(im, *[tuple(int(round(v * 16)) for v in p) for p in (a, b)], c, max(1, int(round(w))), cv2.LINE_AA, 4)


def tint(im, m, col, x0=0, y0=0):
    """Mix a colour in where the mask (0 to 1) says so. The mask may hang over the edge."""
    r = im[max(0, y0):y0 + m.shape[0], max(0, x0):x0 + m.shape[1]]
    if not r.size: return
    m = m[max(0, -y0):, max(0, -x0):][:r.shape[0], :r.shape[1]]; m = np.ascontiguousarray(m, np.float32); full = np.empty_like(r); full[:] = col; r[:] = cv2.blendLinear(np.ascontiguousarray(r), full, 1 - m, m)


def glow(im, draw_, box, col, soft, k):
    """A soft light round strokes. draw_(mask, scale) paints them on a small mask, box = x0 y0 x1 y1."""
    x0, y0, x1, y1 = (int(v) for v in box); x0, y0, x1, y1 = max(0, x0), max(0, y0), min(im.shape[1], x1), min(im.shape[0], y1); q = 6
    if x1 - x0 < q or y1 - y0 < q: return
    m = np.zeros(((y1 - y0) // q + 1, (x1 - x0) // q + 1), np.uint8); draw_(m, lambda p: ((p[0] - x0) / q, (p[1] - y0) / q), 1 / q); m = cv2.GaussianBlur(m, (0, 0), soft / q).astype(np.float32) / 255 * k; tint(im, np.minimum(cv2.resize(m, (x1 - x0, y1 - y0)), 1), col, x0, y0)


def radial(im, x, y, a, small=2):
    """Zoom blur round a point: the picture and its zoomed copies, up to a times bigger. Sharp at the point itself."""
    if a < .004: return im
    h, w = im.shape[:2]; q = cv2.resize(im, (w // small, h // small), interpolation=cv2.INTER_AREA)
    for i in range(6 if a > .1 else 4): k = 1 + a / 2 ** (i + 1); q = cv2.addWeighted(q, .5, cv2.warpAffine(q, np.float32([[k, 0, x / small * (1 - k)], [0, k, y / small * (1 - k)]]), (w // small, h // small), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), .5, 0)
    yy, xx = np.ogrid[:h // 24, :w // 24]; m = np.clip(np.hypot(xx * 24 + 12 - x, yy * 24 + 12 - y) * a / 14 - .3, 0, 1).astype(np.float32); m = cv2.resize(m, (w, h)); return cv2.blendLinear(im, cv2.resize(q, (w, h), interpolation=cv2.INTER_LINEAR), 1 - m, m)


def warp(im, k, dx, dy, border=cv2.BORDER_REPLICATE, flags=cv2.INTER_LINEAR):
    h, w = im.shape[:2]; return cv2.warpAffine(im, np.float32([[k, 0, dx], [0, k, dy]]), (w, h), flags=flags, borderMode=border)


# ---------- effects of a word
def impact(V, P, im, g, u, sec, cache):
    """A jagged star bursts open and breaks up from the inside, blocks fly off and fall. No flash: it is a coloured shape."""
    if 'R' not in cache:
        R = seed(g); n = 13; a = (np.arange(2 * n) + R.uniform(-.28, .28, 2 * n)) * math.pi / n; r = np.where(np.arange(2 * n) % 2, R.uniform(.50, .60, 2 * n), R.uniform(.86, 1.18, 2 * n)); cache['R'] = np.stack([np.cos(a) * r, np.sin(a) * r], 1); N = 16
        cache['D'] = [(2 * math.pi * (i + R.uniform(-.35, .35)) / N, R.uniform(3.2, 8.2), R.uniform(.075, .19), R.uniform(-14, 14), R.uniform(0, 6), int(R.integers(0, 3)), R.uniform(.8, 1.)) for i in range(N)]
    x, y = g.get('x', .5) * V.W, g.get('y', .45) * V.H_; z = V.W * .21 * g.get('size', 1.); col = paint_colour(V, g, 'o'); hot = mix(col, (255, 236, 150), .72); e = O.out((u + .03) / .13); star = cache['R']; big = z * (.45 + .75 * e); hole = z * 1.42 * O.smooth((u - .05) / .27)
    for i in range(9):          # strokes outside the star
        a = 2 * math.pi * (i + .5) / 9 + .2; k = O.clamp(u / .26); r0, r1 = z * (1.05 + .75 * O.out(k)), z * (1.2 + .95 * O.out(k * 1.3)); w = z * .085 * (1 - k)
        if w > 1 and r1 > r0: c, s = math.cos(a), math.sin(a); [poly(im, [(x + c * r0 - s * v, y + s * r0 + c * v), (x + c * r1, y + s * r1), (x + c * r0 + s * v, y + s * r0 - c * v)], cc) for v, cc in ((w + 4, S.INK), (w * .62, WHITE))]
    k = O.clamp((sec - u) / (sec * .42)); v = u + .02
    for a, sp, s, spin, r, c, late in cache['D']:
        d = z * sp * (1 - math.exp(-5.2 * v)) / 5.2 * 1.25; p = np.array([x + math.cos(a) * d, y + math.sin(a) * d - z * .9 * v + z * 9.5 * v * v / 2]); q = z * s * min(1, k * late * 1.3) * min(1, .5 + v * 8)
        if q < 2: continue
        t = r + spin * v; B = np.array([(math.cos(t + i * math.pi / 2), math.sin(t + i * math.pi / 2)) for i in range(4)]) * q; face = (col, hot, mix(col, S.INK, .35))[c]; poly(im, B * (1 + 6 / q) + p, S.INK); poly(im, B + p, face); poly(im, [p + B[0], p + B[1], p + (B[1] + B[2]) * .32, p + (B[0] + B[3]) * .32], mix(face, WHITE, .4))
    if hole < big * 1.18:
        n = int(big * 1.25) + 14; m = np.zeros((2 * n, 2 * n), np.uint8); c = np.array([n, n]); X, Y = int(x) - n, int(y) - n; cut = np.zeros_like(m); poly(cut, star[::-1] * (hole * .95, -hole) + c, 255) if hole > 2 else None          # the hole is the same star, mirrored: what is left are splinters
        for k, cc in ((1.0, S.INK), (.9, col), (.6, hot)):
            m[:] = 0; poly(m, star * big * k + c, 255); m = cv2.subtract(m, cv2.erode(cut, np.ones((5, 5), np.uint8)) if k == 1. else cut); tint(im, m.astype(np.float32) / 255, cc, X, Y)


def bolt(R, a, b, rough, n=6):
    """Points from a to b, bent again and again in the middle."""
    P_ = np.array([a, b], float); L = np.hypot(*(P_[1] - P_[0]))
    for i in range(n): d = np.diff(P_, axis=0); m = (P_[:-1] + P_[1:]) / 2 + np.stack([-d[:, 1], d[:, 0]], 1) / np.maximum(np.hypot(*d.T), 1e-6)[:, None] * (R.normal(0, rough * L * .55 ** i, len(d)))[:, None]; P_ = np.insert(P_, range(1, len(P_)), m, 0)
    return P_


def lightning(V, P, im, g, u, sec, cache):
    """A branching bolt runs to a point in two frames, stands, and gets thin. The light stays round the bolt, the frame does not flash."""
    x, y = g.get('x', .5) * V.W, g.get('y', .5) * V.H_; a = math.radians(g.get('from', 70 if g.get('x', .5) < .6 else 110)); c, s = math.cos(a), -math.sin(a); far = 1.02 * min(((V.W if c > 0 else 0) - x) / c if abs(c) > .05 else 9e9, ((V.H_ if s > 0 else 0) - y) / s if abs(s) > .05 else 9e9)
    if 'B' not in cache:
        R = seed(g); far = max(far, V.W * .3); A = np.array([x + c * far, y + s * far]); main = bolt(R, A, (x, y), .10); B = [(main, 1., 0.)]; n = len(main)
        for i, (at, side) in enumerate(zip((.16, .34, .52, .68, .8), (1, -1, 1, -1, 1))):
            j = int(n * (at + R.uniform(-.05, .05))); d = main[min(n - 1, j + 6)] - main[j]; w = math.atan2(d[1], d[0]) + side * R.uniform(.45, .85); l = far * R.uniform(.17, .30) * (1.1 - .4 * at); p = bolt(R, main[j], main[j] + l * np.array([math.cos(w), math.sin(w)]), .13, 4); B.append((p, .5, at))
            if i % 2 == 0: j = 7; w += side * -.8; B.append((bolt(R, p[j], p[j] + l * .45 * np.array([math.cos(w), math.sin(w)]), .13, 3), .28, at))
        cache['B'] = B; cache['S'] = [(R.uniform(0, 2 * math.pi), R.uniform(.5, 1.)) for _ in range(11)]
    f = int(u * P.get('fps', 30) + .5); run = min(1., .55 + .45 * f) if f < 2 else 1.; col = paint_colour(V, g, 'a'); dark = mix(col, (20, 12, 70), .82); W_ = V.W * .017 * g.get('size', 1.) * (1.25 if f < 3 else 1.) * (1 - O.smooth((u - .16) / max(.1, sec - .18))) ** .8; J = np.random.default_rng([5, f // 2]); L = []
    if W_ < .6: return
    for p, w, at in cache['B']:
        n = len(p); k = O.clamp((run - at) / max(.05, 1 - at)) if run < 1 else 1.
        if k <= .15: continue
        q = p + (J.normal(0, 2.6, p.shape) * np.minimum(1, np.minimum(np.arange(n), n - 1 - np.arange(n)) / 4)[:, None] if f >= 2 else 0); q = q[:max(2, int(n * k))]; L.append((q, w * np.linspace(1., .72 if w == 1 else .12, n)[:len(q)]))
    E = np.concatenate([q for q, _ in L]); b = 130
    glow(im, lambda m, at, k: [cv2.line(m, *[tuple(int(v) for v in at(r)) for r in (q[i], q[i + 4 if i + 4 < len(q) else -1])], 255, max(1, int(W_ * 5 * w[i] * k))) for q, w in L for i in range(0, len(q) - 1, 4)], (*(E.min(0) - b), *(E.max(0) + b)), col, 42, .8 * min(1., W_ / 12))
    for wide, add, cc in ((1.7, 7, dark), (1.25, 0, col), (.62, 0, (250, 253, 255))):
        for q, w in L: [line(im, q[i], q[i + 1], wide * W_ * w[i] + add * min(1, W_ / 9), cc) for i in range(len(q) - 1)]
    if f >= 1:          # where it hits: a small star and splinters of light
        v = max(0., u - 1 / 30); r = V.W * .055 * g.get('size', 1.) * (1 - O.smooth(v / .3)); e = O.out(v / .2)
        if r > 3: [poly(im, [(x + math.cos(i * math.pi / 8 + .2) * r * (1 if i % 2 else .42) * j, y + math.sin(i * math.pi / 8 + .2) * r * (1 if i % 2 else .42) * j) for i in range(16)], cc) for j, cc in ((1.55, dark), (1.25, col), (.8, (250, 253, 255)))]
        for t, d in cache['S']:
            l = V.W * .16 * d * g.get('size', 1.); w = 9 * (1 - v / .3)
            if w > 1: p = [(x + math.cos(t) * l * j, y + math.sin(t) * l * j) for j in (.25 + .75 * e, .3 + 1.0 * O.out(e))]; line(im, *p, w + 5, dark); line(im, *p, w, mix(col, WHITE, .5))


def smoke_poof(V, P, im, g, u, sec, cache):
    """A drawn cloud: puffs jump out of a point and slow down, then holes eat them up from inside until only thin sickles are left. Something can appear or be gone under it."""
    if 'Q' not in cache: R = seed(g); cache['Q'] = [(2 * math.pi * (i + R.uniform(-.3, .3)) / n, d * R.uniform(.88, 1.12), r * R.uniform(.82, 1.18), R.uniform(0, .3), R.uniform(.72, 1.)) for n, d, r in ((11, 1., .34), (7, .56, .44), (1, 0., .5)) for i in range(n)]
    x, y = g.get('x', .5) * V.W, g.get('y', .45) * V.H_; z = V.W * .23 * g.get('size', 1.); base = calm(paint_colour(V, g, '#eef0f6'), 240); low = mix(base, (92, 100, 140), .42); mid = mix(base, (120, 128, 160), .16); ink = mix(base, (30, 32, 52), .82); C = []; e = O.out((u + .03) / .3); w = 7 * V.W / 1080
    for a, d, r, late, end in cache['Q']:
        v = .09 + .13 * d + .06 * late; gone = O.clamp((u - v) / max(.1, (sec - v - .03) * end)) ** .7; q = z * r * (.35 + .65 * O.back((u + .035) / .15, 1.6)) * (1.12 if d > .8 else 1.) * (1 - .3 * gone)
        if gone < 1: C.append((x + math.cos(a) * z * d * e * (1 + .16 * u), y + math.sin(a) * z * d * .86 * e - z * .5 * u * u - z * .1 * u, q, gone, math.cos(a) * d, math.sin(a) * d))
    if not C: return
    n = z * .75; x0, y0, x1, y1 = max(0, int(min(c[0] for c in C) - n)), max(0, int(min(c[1] for c in C) - n)), min(V.W, int(max(c[0] for c in C) + n)), min(V.H_, int(max(c[1] for c in C) + n))
    if x1 <= x0 or y1 <= y0: return
    r_ = np.ascontiguousarray(im[y0:y1, x0:x1]); o = r_.copy(); m = np.zeros(o.shape[:2], np.uint8); C = [(c[0] - x0, c[1] - y0, *c[2:]) for c in C]
    for X, Y, r, *_ in C: disc(m, X, Y, r + w, 255); disc(o, X, Y, r + w, ink)
    for dx, dy, k, cc in ((0, 0, 1, low), (.05, .10, .86, mid), (.14, .22, .62, base)):
        for X, Y, r, *_ in C: disc(o, X - r * dx, Y - r * dy, r * k, cc)
    H = [(X - r * ca * .5 * (1 - v), Y - r * (sa * .5 - .25) * (1 - v), (r + w) * 1.12 * v ** .75) for X, Y, r, v, ca, sa in C if v > .02]          # the holes sit on the inner side and grow over the whole puff
    for h in H: disc(o, *h[:2], h[2] + w * .8, ink)
    for h in H: disc(m, *h, 0)
    m = m.astype(np.float32) / 255; im[y0:y1, x0:x1] = cv2.blendLinear(o, r_, m, 1 - m)


def sparks(V, P, im, g, u, sec, cache):
    """Hot splinters fly off a point, fall in an arc and go from white over yellow to red."""
    if 'Q' not in cache:
        R = seed(g); n = 40; w, s = math.radians(g.get('way', 90)), math.radians(g.get('spread', 150)); cache['Q'] = [(w + s * ((i + R.uniform(0, 1)) / n - .5), R.uniform(.45, 1.) ** .8, R.uniform(.55, 1.), R.uniform(.6, 1.25), R.uniform(0, .10) if i % 3 else 0.) for i in range(n)]
    x, y = g.get('x', .5) * V.W, g.get('y', .45) * V.H_; z = V.W * g.get('size', 1.); G = 2.9 * z; L = []
    for a, sp, life, w, late in cache['Q']:
        v = u + 1 / 30 - late; k = v / (sec * life)
        if v <= 0 or k >= 1: continue
        at = lambda t: (x + math.cos(a) * sp * 2.2 * z * (1 - math.exp(-2.4 * t)) / 2.4, y - math.sin(a) * sp * 2.7 * z * (1 - math.exp(-2.4 * t)) / 2.4 + G * t * t / 2)
        L.append((at(max(0., v - .055)), at(max(0., v - .022)), at(v), w * V.W * .0145 * min(1.4, g.get('size', 1.) ** .5) * (1 - k ** 2.2), k))
    if not L: return
    E = np.array([p for q in L for p in q[:3]]); b = 50
    glow(im, lambda m, at, k: [cv2.line(m, *[tuple(int(v) for v in at(p)) for p in (q[1], q[2])], 255, max(1, int(q[3] * 3.4 * k))) for q in L], (*(E.min(0) - b), *(E.max(0) + b)), (255, 138, 26), 17, 1.)
    heat = lambda k: mix((255, 250, 214), (255, 206, 60), k / .4) if k < .4 else mix((255, 206, 60), (244, 74, 26), (k - .4) / .6)
    for wide, add in ((1., 5), (1., 0)):
        for p0, p1, p2, w, k in L: c = heat(k) if not add else (150, 44, 14); line(im, p0, p1, w * .5 + add * .8, c); line(im, p1, p2, w + add, c)
    if u < .16: r = V.W * .055 * g.get('size', 1.) * (1 - u / .16) * 1.5; [poly(im, [(x + math.cos(i * math.pi / 6) * r * (1 if i % 2 else .45) * j, y + math.sin(i * math.pi / 6) * r * (1 if i % 2 else .45) * j) for i in range(12)], c) for j, c in ((1.4, (214, 78, 20)), (1.1, (255, 206, 60)), (.7, (255, 250, 214)))]


def subject(q, r, pick, old=None):
    """Mask of the thing in the middle of a small square picture, None when nothing stands out. q RGB, r the radius of the search circle, old the last mask.
    What is bright (dark, colourful) and near the middle is taken as the thing, what lies outside the circle as the ground, and grabCut draws the border between them."""
    n = q.shape[0]; f = q.astype(np.float32); hi, lo = f.max(2), f.min(2); v = (hi - lo) * (.4 + .6 * hi / 255) if pick == 'colour' else f @ GREY * .6 + hi * .4; v = 255 - v if pick == 'dark' else v; v = cv2.GaussianBlur(v, (0, 0), 1.2); yy, xx = np.ogrid[:n, :n]; d = np.hypot(xx - n / 2 + .5, yy - n / 2 + .5); inside = d < r
    s = np.clip(v[inside], 0, 255).astype(np.uint8).reshape(-1, 1); t, _ = cv2.threshold(s, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU); near = d < r * .55; seed_ = (v > t) & near
    if s[s > t].size == 0 or s[s <= t].size == 0 or s[s > t].mean() - s[s <= t].mean() < 26 or seed_.sum() < .02 * inside.sum(): return None
    m = np.full((n, n), cv2.GC_BGD, np.uint8); m[inside] = cv2.GC_PR_BGD; m[(old > .5) & inside if old is not None else seed_] = cv2.GC_PR_FGD; core = seed_ & (d < r * .3); m[core] = cv2.GC_FGD; cv2.setRNGSeed(3)
    try: cv2.grabCut(cv2.GaussianBlur(q, (0, 0), .8), m, None, np.zeros((1, 65)), np.zeros((1, 65)), 2 if old is None else 1, cv2.GC_INIT_WITH_MASK)
    except cv2.error: return None
    m = ((m == cv2.GC_FGD) | (m == cv2.GC_PR_FGD)).astype(np.uint8); e = max(3, int(r * .12)) | 1; ball = lambda e: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (e, e)); m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_CLOSE, ball(e)), cv2.MORPH_OPEN, ball(max(3, e // 2 | 1))); k, lab, st, _ = cv2.connectedComponentsWithStats(m)
    if k < 2: return None
    b = 1 + int(np.argmax([st[i, 4] * math.exp(-(d[lab == i].min() / (r * .3)) ** 2) for i in range(1, k)])); m = (lab == b).astype(np.uint8); a = m.sum() / inside.sum(); return m.astype(np.float32) if .03 < a < .88 else None


def glow_outline(V, P, im, g, u, sec, cache):
    """A line of light runs round the thing in the circle and stays on it. When nothing stands out in the circle, the circle itself glows."""
    x, y = g.get('x', .5) * V.W, g.get('y', .45) * V.H_; r = g.get('radius', .22) * V.W; q = max(4, round(r / 46)); n = int(r * 1.16) // q * 2; X, Y = int(x - n * q / 2), int(y - n * q / 2); col = paint_colour(V, g, 'a'); f = int(u * P.get('fps', 30) + .5); old = cache.get('m')
    if old is None or f % 3 == 0 and 'round' not in cache:          # looks for the thing ten times a second, the line glides between
        new = subject(cv2.resize(cv2.copyMakeBorder(im[max(0, Y):Y + n * q, max(0, X):X + n * q], max(0, -Y), max(0, Y + n * q - V.H_), max(0, -X), max(0, X + n * q - V.W), cv2.BORDER_REPLICATE), (n, n), interpolation=cv2.INTER_AREA), r / q, g.get('pick', 'bright'), cache.get('to')); cache['to'] = new if new is not None else cache.get('to')
        if cache['to'] is None: yy, xx = np.ogrid[:n, :n]; cache['to'] = (np.hypot(xx - n / 2 + .5, yy - n / 2 + .5) < r / q * .93).astype(np.float32); cache['round'] = True
    m = cache['m'] = cache['to'] if old is None else old * .62 + cache['to'] * .38; C, _ = cv2.findContours((cv2.resize(cv2.GaussianBlur(m, (0, 0), 1.3), (n * 2, n * 2), interpolation=cv2.INTER_LINEAR) > .5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not C: return
    c = max(C, key=len)[:, 0].astype(np.float32); k = np.hanning(13); k /= k.sum(); c = np.stack([np.convolve(np.r_[c[-6:, i], c[:, i], c[:6, i]], k, 'valid') for i in (0, 1)], 1) if len(c) > 14 else c; c = (c + .5) * q / 2 + (X, Y); c = np.roll(c, -int(np.argmin(c[:, 1])), 0); run = O.smooth((u + .04) / .24); p = np.r_[c, c[:1]][:max(2, int((len(c) + 1) * run))]; a = O.clamp((sec - u) / .18); w = V.W / 1080 * (.4 + .6 * a); I = np.int32(np.round(p * 16)); b = 90
    glow(im, lambda l, at, s: cv2.polylines(l, [np.int32([at(v) for v in p])], False, 255, max(1, int(34 * w * s))), (*(p.min(0) - b), *(p.max(0) + b)), col, 20, .95 * a)
    for wide, cc in ((19, mix(col, (10, 14, 50), .75)), (12, col), (5, (250, 254, 255))): cv2.polylines(im, [I], False, cc, max(1, round(wide * w * a)), cv2.LINE_AA, 4) if a > .1 else None


def hologram(V, P, im, g, u, sec, cache):
    """A box of blue light opens from a line, lines run through it slowly, corners hold it. The light stays even, nothing flickers."""
    bx = g.get('box', [.18, .28, .82, .62]); x0, x1 = round(bx[0] * V.W), round(bx[2] * V.W); y0, y1 = bx[1] * V.H_, bx[3] * V.H_; e = O.out((u + .035) / .16) * O.smooth((sec - u) / .20); m = (y0 + y1) / 2; h = max(4., (y1 - y0) / 2 * e); a, b = max(0, round(m - h)), min(V.H_, round(m + h)); r = im[a:b, x0:x1]; col = paint_colour(V, g, 'a')
    if 'lut' not in cache: k = np.linspace(0, 1, 256)[:, None]; dark, top = np.array(mix(col, (4, 10, 44), .86), float), np.array(mix(col, WHITE, .55), float); mid = np.array(mix(col, (20, 60, 150), .45), float); cache['lut'] = np.clip(np.where(k < .55, dark + (mid - dark) * k / .55, mid + (top - mid) * (k - .55) / .45), 0, 255).astype(np.uint8)[None]
    G = cv2.cvtColor(r, cv2.COLOR_RGB2GRAY); q = cv2.LUT(cv2.merge([G, G, G]), cache['lut']); q = cv2.addWeighted(q, .80, r, .20, 0); f = u * 30; Y = np.arange(a, b); s = .87 + .13 * np.cos((Y - f * 1.5) * 2 * math.pi / 9); w = ((Y - y0) / max(1, y1 - y0) - (u / sec * 1.3 - .15)) / .09; s = s + .20 * np.exp(-w * w); r[:] = np.clip(q * s[:, None, None].astype(np.float32), 0, 246).astype(np.uint8)
    n = max(2, round(V.W * .003)); lit = mix(col, WHITE, .35); A, B = (x0, a), (x1 - 1, b - 1); cv2.rectangle(im, A, B, lit, n); L = round(V.W * .055); t = round(V.W * .011); l = min(L, (b - a) // 2)
    for X, sx in ((x0, 1), (x1 - 1, -1)):
        for Y_, sy in ((a, 1), (b - 1, -1)): [cv2.rectangle(im, tuple(np.minimum(p, o)), tuple(np.maximum(p, o)), c, -1) for d, c in ((5, S.INK), (0, lit)) for p, o in (((X - sx * (t + d), Y_ - sy * (t + d)), (X + sx * (L + d), Y_ + sy * d)), ((X - sx * (t + d), Y_ - sy * (t + d)), (X + sx * d, Y_ + sy * (l + d))))]


def zoom_blur(V, P, im, g, u, sec, cache):
    """The picture rushes at a point. Full on the word itself (0.06 s after its start), then it dies away."""
    k = (u + .03) / .09 if u < .06 else (1 - O.clamp((u - .06) / max(.1, sec - .06))) ** 2.2; im[:] = radial(im, g.get('x', .5) * V.W, g.get('y', .45) * V.H_, .34 * g.get('size', 1.) * O.clamp(k), 3 if k > .5 else 2)


def stick(im, rgb, a, cx, cy, k=1., deg=0.):
    """A picture with its mask (0 to 1) on the frame, its middle at cx cy. Faster than overlay.put for big ones."""
    h, w = a.shape
    if abs(k - 1) > .003 or deg: M_ = cv2.getRotationMatrix2D((w / 2, h / 2), deg, k); a = cv2.warpAffine(a, M_, (w, h)); rgb = cv2.warpAffine(rgb, M_, (w, h), borderMode=cv2.BORDER_REPLICATE)
    X, Y = round(cx - w / 2), round(cy - h / 2); r = im[max(0, Y):max(0, Y + h), max(0, X):max(0, X + w)]
    if not r.size: return
    s = np.s_[max(0, -Y):max(0, -Y) + r.shape[0], max(0, -X):max(0, -X) + r.shape[1]]; a = np.ascontiguousarray(a[s]); r[:] = cv2.blendLinear(np.ascontiguousarray(rgb[s]), np.ascontiguousarray(r), a, 1 - a)


def lens(V, g, R, side):
    """(colours, mask) of rim, handle and shadow of the glass, the glass itself is empty. The glass is the middle."""
    k = 2; n = int(R * 3.6) // 2 * 2; o = np.zeros((n * k, n * k, 4), np.uint8); c = n * k / 2; r = R * k; d = (side * .7071, .7071); at = lambda t: (c + d[0] * t, c + d[1] * t); col = paint_colour(V, g, 'y'); T = r * .10
    for a, b, w, cc in ((1.08, 1.60, .30, S.INK), (1.16, 1.56, .20, (66, 72, 96)), (1.16, 1.56, .07, (120, 128, 158)), (1.02, 1.20, .17, S.INK), (1.02, 1.17, .10, col)): line(o, at(r * a), at(r * b), r * w, (*cc, 255))
    for e, cc in ((T + 7 * k, S.INK), (T, col), (T * .55, mix(col, WHITE, .5)), (T * .2, col), (0, S.INK)): disc(o, c, c, r + e, (*cc, 255))
    disc(o, c, c, r - 5 * k, (*S.INK, 0)); o = cv2.resize(o, (n, n), interpolation=cv2.INTER_AREA); a = o[..., 3].astype(np.float32) / 255; yy, xx = np.ogrid[:n, :n]; dark = cv2.GaussianBlur(np.roll(a, 14, 0), (0, 0), 13) * .45 * (np.hypot(xx - n / 2 + .5, yy - n / 2 + .5) > R - 3); full = a + dark * (1 - a); rgb = o[..., :3] * (a / np.maximum(full, 1e-4))[..., None]; return np.clip(rgb, 0, 255).astype(np.uint8), full.astype(np.float32)


def magnify(V, P, im, g, u, sec, cache):
    """A lens on a point shows it bigger: for small words and small animals. Stands still, so that it can be read. Near the border the glass moves in, and still shows the point."""
    R = round(g.get('radius', .25) * V.W); z = g.get('zoom', 2.); x, y = g.get('x', .5) * V.W, g.get('y', .45) * V.H_; e = R * 1.15; X, Y = round(O.clamp(x, e, V.W - e)) if 2 * e < V.W else V.W // 2, round(O.clamp(y, e, V.H_ - e)); side = 1 if X <= V.W * .5 else -1
    if 'rim' not in cache:
        cache['rim'] = lens(V, g, R, side); a = np.arange(2 * R, dtype=np.float32) - R + .5; d = np.hypot(a[:, None], a[None]) / R; k = 1 / z * (1 + .22 * np.clip((d - .7) / .3, 0, 1) ** 2); cache['map'] = cv2.convertMaps((a[None] * k + x).astype(np.float32), (a[:, None] * k + y).astype(np.float32), cv2.CV_16SC2); cache['in'] = np.clip((1 - d) * R, 0, 1).astype(np.float32); cache['shade'] = (np.clip((d - .78) / .22, 0, 1) ** 2 * .34).astype(np.float32); cache['shine'] = (np.exp(-(((a[None] + a[:, None]) / R + 1.02) / .10) ** 2) * np.clip((.9 - d) / .12, 0, 1) * .20).astype(np.float32)
    q = cv2.remap(im, *cache['map'], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE); q = cv2.addWeighted(q, 1.45, cv2.GaussianBlur(q, (0, 0), 2.2), -.45, 0); tint(q, cache['shade'], (20, 30, 60)); tint(q, cache['shine'], WHITE); k = O.back((u + .035) / .17, 1.5) * (1 - O.clamp((u - sec + .13) / .12) ** 2 * .98); k = max(.02, k); deg = (1 - min(1., k)) * 12 * side; stick(im, q, cache['in'], X, Y, k, deg); stick(im, *cache['rim'], X, Y, k, deg)


# ---------- transitions. k: share of its half that is over, A: None before the cut, from it on the last picture of the old clip, j: number of the frame
def halves(V, P, im, g, u, sec, cache):
    fps = P.get('fps', 30); n = round(sec * fps); h = frames(g, fps) // 2; c = n - h; j = int(u * fps + .5)
    if j < c: cache['A'] = im.copy(); globals()[g['kind']](V, P, im, g, (j + 1) / (c + 1), None, cache, j)
    elif 'A' in cache: globals()[g['kind']](V, P, im, g, (j - c + 1) / (h + 1), cache['A'], cache, j)          # k is 1 on the first frame that is not touched any more


def turned(im, way): return np.ascontiguousarray(im if way == 'left' else im[:, ::-1] if way == 'right' else im.transpose(1, 0, 2) if way == 'up' else im[::-1].transpose(1, 0, 2))          # every way becomes "left"
def back_again(im, way): return im if way == 'left' else im[:, ::-1] if way == 'right' else im.transpose(1, 0, 2) if way == 'up' else im.transpose(1, 0, 2)[::-1]


def slide_push(V, P, im, g, k, A, cache, j):
    """The old picture starts to move (made 10 % bigger, so that no gap opens), then the new one pushes it out."""
    way = g.get('way', 'left'); q = turned(im, way); h, w = q.shape[:2]; big = lambda p, e: warp(p, 1 + .1 * e, -.1 * e * w, -.05 * e * h); go = lambda k: O.smooth(O.clamp(k) ** .62)
    if A is None: o = big(q, k * k); b = int(w * .08 * k * k)
    else:
        x = round(w * (1 - go(k))); old = big(turned(A, way), 1.); o = np.empty_like(q); o[:, :x] = old[:, w - x:]; o[:, x:] = q[:, :w - x]; b = int(w * (go(k) - go(k - .17)) * .30 * (1 - k)); s = min(46, x)
        if s > 1: o[:, x - s:x] = (o[:, x - s:x] * (1 - np.linspace(0, .42, s) ** 1.3 * (1 - k))[None, :, None]).astype(np.uint8)          # the new picture lies over the old one: a thin shadow
    im[:] = back_again(cv2.blur(o, (2 * b + 1, 1), borderType=cv2.BORDER_REPLICATE) if b > 1 else o, way)


def zoom_through(V, P, im, g, k, A, cache, j):
    """Faster and faster into a point of the old picture, it opens there, and the new one comes up to meet the eye."""
    x, y = g.get('x', .5) * V.W, g.get('y', .45) * V.H_; into = lambda q, z: warp(q, z, x * (1 - z), y * (1 - z), cv2.BORDER_REFLECT_101)
    if A is None: im[:] = radial(into(im, 1 + .62 * k ** 2.2), x, y, .30 * k ** 1.6, 3); return
    e = O.out(k); new = radial(into(im, 1 - .30 * (1 - e) ** 1.2), x, y, .16 * (1 - e), 3); r = 1.35 * O.clamp((k + .02) / .62) ** 1.3
    if r < 1.3: old = radial(into(A, 1.62 + 2.2 * k), x, y, .36, 3); h, w = V.H_ // 16, V.W // 16; yy, xx = np.ogrid[:h, :w]; d = np.hypot(xx * 16 + 8 - x, yy * 16 + 8 - y) / math.hypot(max(x, V.W - x), max(y, V.H_ - y)); m = cv2.resize(np.clip((d - r + .16) / .30, 0, 1).astype(np.float32), (V.W, V.H_)); new = cv2.blendLinear(old, new, m, 1 - m)
    im[:] = new


def tile(V, g, n):
    """One stud plate or one block of n pixels, two shades of it."""
    stud = g.get('shape', 'stud') == 'stud'; col = calm(paint_colour(V, g, 'a' if stud else 'g'), 185); o = []
    for v in (0., .16):
        c = mix(col, S.INK, .10 + v)
        if not stud:
            t = np.random.default_rng(int(v * 100) + 4).choice([-.16, -.08, 0, 0, .10, .2], (8, 8)); t[0] += .16; t[:, 0] += .08; t[-1] -= .20; t[:, -1] -= .12; o.append(cv2.resize(np.array([[mix(c, WHITE, b) if b > 0 else mix(c, S.INK, -b) for b in r] for r in t], np.uint8), (n, n), interpolation=cv2.INTER_NEAREST)); continue
        e = n * 3; q = np.zeros((e, e, 3), np.uint8); q[:] = c; b = round(e * .03); q[:b] = mix(c, WHITE, .35); q[:, :b] = mix(c, WHITE, .2); q[-b:] = mix(c, S.INK, .4); q[:, -b:] = mix(c, S.INK, .28); m = e / 2; r = e * .29
        for d, s, cc in ((.10, 1.04, mix(c, S.INK, .42)), (0, 1., mix(c, S.INK, .12)), (-.04, .97, mix(c, WHITE, .34)), (0, .90, mix(c, WHITE, .10))): disc(q, m + r * d, m + r * d * 1.8, r * s, cc)
        o.append(cv2.resize(q, (n, n), interpolation=cv2.INTER_AREA))
    return o


def shape_wipe(V, P, im, g, k, A, cache, j):
    """Studs or blocks grow over the picture from one side until nothing of it is left, the cut happens under them, then they shrink away in the same order."""
    n = V.W // 5; cols, rows = 5, -(-V.H_ // n); y0 = (V.H_ - rows * n) // 2; way = g.get('way', 'up'); half = frames(g, P.get('fps', 30)) // 2; k = k * (half + 1) / half if A is None else (k * (half + 1) - 1) / half          # the last frame before the cut and the first after it are full
    if 'T' not in cache: cache['T'] = tile(V, g, n)
    for r in range(rows):
        for c in range(cols):
            p, q = c / (cols - 1), r / (rows - 1); late = {'right': p * .75 + q * .25, 'left': (1 - p) * .75 + q * .25, 'down': q * .8 + p * .2, 'up': (1 - q) * .8 + p * .2}[way]; s = O.clamp((k - .55 * late) / .45); s = O.out(s) if A is None else 1 - O.smooth(s); t = min(n, int(n * s + 1.5)) if s > .03 else 0
            if t < 4: continue
            e = cache['T'][(r + c) % 2]; e = e if t == n else cv2.resize(e, (t, t), interpolation=cv2.INTER_LINEAR); X, Y = c * n + (n - t) // 2, y0 + r * n + (n - t) // 2; a = max(0, -Y); z = im[Y + a:Y + t, X:X + t]; z[:] = e[a:a + z.shape[0]]
            if t < n: cv2.rectangle(im, (X, Y), (X + t - 1, Y + t - 1), S.INK, 4)


def glitch_cut(V, P, im, g, k, A, cache, j):
    """Bands jump sideways and the colours come apart, worst at the cut. After it pieces of the old picture still hang in the new one. No white, no flash."""
    h, w = im.shape[:2]; a = k ** 1.5 if A is None else (1 - k) ** 1.4; R = np.random.default_rng([17, j]); q = im; E = np.r_[0, np.cumsum(R.integers(2, 13, 40) * 12)]; E = np.r_[E[E < h], h]; B = list(zip(E, E[1:]))
    if A is not None:
        q = im.copy(); p = O.clamp(1.35 * (1 - k) ** 1.8)
        for y0, y1 in B:
            if R.random() < p: q[y0:y1] = A[y0:y1]
        for _ in range(int(9 * p)): t = 60; X, Y = int(R.integers(0, w // t - 3)) * t, int(R.integers(0, h // t - 1)) * t; b = np.s_[Y:Y + t * int(R.integers(1, 3)), X:X + t * int(R.integers(2, 6))]; q[b] = A[b]
    off = np.zeros(h, np.float32)
    for y0, y1 in B: off[y0:y1] = R.choice([-1, 1]) * R.uniform(.15, 1) * (R.random() < .75)
    im[:] = M.split(M.rows(q, off * w * .20 * a), round(4 + 34 * a)) if a > .02 else q


def page_peel(V, P, im, g, k, A, cache, j):
    """The old picture is a sheet: its corner lifts, then the sheet is pulled off over the new one. Before the cut the gap under the corner is dark."""
    h, w = im.shape[:2]; flip = g.get('way', 'left') == 'right'; face = lambda q: cv2.flip(q, 1) if flip else q; a = math.radians(38); d = np.array([-math.cos(a), -math.sin(a)]); t = np.array([-d[1], d[0]]); far = w * math.cos(a) + h * math.sin(a); s0 = .17          # d runs from the corner that lifts into the sheet, t along the fold
    f = far * (s0 * O.smooth(k) if A is None else s0 + (1 - s0) * (1 - (1 - k) ** 1.9)); fold = np.array([w, h]) + d * f; page = face(im if A is None else A); r = V.W * .09; L = 2600; big = 4000; on = min(1., f / 90); black = cache.setdefault('black', np.zeros_like(im)); one = cache.setdefault('one', np.ones((h, w), np.float32)); n = (1 - k) ** 6; lay = lambda a, b, m, z=np.s_[:]: cv2.blendLinear(a, b, m, cv2.subtract(np.ascontiguousarray(one[z]), m))
    ramp = lambda s, v: cv2.warpAffine(np.interp(np.arange(L) - L / 2, s, v).astype(np.float32)[None].repeat(3, 0), np.float32([[d[0], d[1], L / 2 - fold @ d], [0, 0, 1]]), (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)          # numbers along d, 0 at the fold
    def mask(Q): m = np.zeros((h, w), np.uint8); poly(m, Q, 255); return cv2.multiply(m, 1 / 255., dtype=cv2.CV_32F)
    rest = mask([fold + t * big, fold - t * big, fold - t * big + d * big, fold + t * big + d * big]); F = np.eye(2) - 2 * np.outer(d, d); b = fold - F @ fold; back = cv2.warpAffine(page, np.float32(np.c_[F, b]), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); back = cv2.convertScaleAbs(back, alpha=.24, beta=192)          # the back of the sheet: pale, the picture shines through
    gap = [0., 0., 0.] if A is None else [1 - .30 * (1 - k) - .45 * n, 1 - .42 * (1 - k ** 3) - .3 * n, 1 - .72 * (1 - k ** 4)]; o = lay(page, face(im) if A is not None else black, rest); G = ramp([-r * 5, -r * 1.2, -1, 1, f * .9 + 1, f * .9 + r * 2.4], gap + [1 - .38 * on, 1 - .30 * on, 1.]); o = lay(o, black, G)
    C = [np.array(p) for p in ((0., 0.), (w, 0.), (w, h), (0., h))]; S_ = [(p - fold) @ d for p in C]; up = [p for p, v in zip(C, S_) if v < 0] + [p + (q - p) * v / (v - z) for p, q, v, z in zip(C, C[1:] + C[:1], S_, S_[1:] + S_[:1]) if v * z < 0]          # the part of the sheet that is lifted
    Q = [F @ p + b for p in up]; x0, y0 = np.maximum(0, np.floor(np.min(Q, 0)).astype(int) - 2); x1, y1 = np.minimum((w, h), np.ceil(np.max(Q, 0)).astype(int) + 2)
    if x1 > x0 and y1 > y0: z = np.s_[y0:y1, x0:x1]; flap = np.ascontiguousarray((mask([F @ p + b for p in C])[z] * rest[z])); G = np.ascontiguousarray(ramp([0, r * .22, r * .62, r, r * 1.7, r * 3], [.42, .74, 1., .90, .80, .76])[z]); q = np.ascontiguousarray(back[z]); q = lay(q, np.ascontiguousarray(black[z]), G, z); o[z] = lay(q, np.ascontiguousarray(o[z]), flap, z)
    im[:] = face(o)


def pixel_melt(V, P, im, g, k, A, cache, j):
    """The old picture turns into big pixels, their columns sag, and after the cut they run down and out, each at its own pace."""
    h, w = im.shape[:2]; N = 20; t = w // N; sag = lambda k, l: .13 * O.clamp((k - .3 - .25 * l) / .45) ** 2; rough = lambda q, s: cv2.resize(cv2.resize(q, (w // s, h // s), interpolation=cv2.INTER_AREA), (w, h), interpolation=cv2.INTER_NEAREST)
    if 'late' not in cache: R = np.random.default_rng(23); v = np.cumsum(R.integers(-1, 2, N)); cache['late'] = np.clip((v - v.min()) / max(1, np.ptp(v)) * .75 + R.uniform(0, .25, N), 0, 1)
    if A is None: q = rough(im, t if k > .72 else t // 2 if k > .45 else t // 3 if k > .2 else 9)
    else: q = cache['last'] = cache['last'] if 'last' in cache else rough(A, t)
    for i, l in enumerate(cache['late']):
        X = np.s_[i * t:(i + 1) * t]; y = int(h * (sag(k, l) if A is None else sag(1, l) + O.clamp((k - .30 * l) / .70) ** 1.35)) // (t // 3) * (t // 3)
        if y >= h: continue
        im[y:, X] = q[:h - y, X]
        if A is None: im[:y, X] = q[:1, X]
        else: e = im[y:y + t // 3, X]; e[:] = cv2.convertScaleAbs(e, alpha=.7, beta=66); im[max(0, y - 8):y, X] = S.INK


# ---------- what overlay.py asks
def draw(V, P, im, g, u, sec, cache, font=None): halves(V, P, im, g, u, sec, cache) if g['kind'] in CUTS else globals()[g['kind']](V, P, im, g, u, sec, cache)
def area(V, P, g, sec, font=None): return None          # like the kinds of memefx.WHOLE: they lie under words and graphics, so nothing can cover a caption


def sounds(V, g, a, b):
    """(second, sound, loudness). The hit of a transition lies on its cut."""
    k = g['kind']; c = b - frames(g) / 60 if k in CUTS else a
    E = dict(impact=[(a + .04, 'thud', 1.), (a + .16, 'place', .4)], lightning=[(a + .02, 'airfast', .7), (a + .07, 'boom', .8)], smoke_poof=[(a + .03, 'plop', .8), (a + .08, 'airsoft', .7)], sparks=[(a + .02, 'sparkle', .9)], glow_outline=[(a + .1, 'glint', .7)], hologram=[(a, 'swell', .7)], zoom_blur=[(a + .06, 'airlow', .9)], magnify=[(a + .04, 'pop', .7), (a + .12, 'glass', .5)],
             slide_push=[(c, 'airfast', .9)], zoom_through=[(c, 'whoosh', .9)], shape_wipe=[(c - .16, 'place', .5), (c - .08, 'place', .6), (c, 'place', .7), (c + .13, 'pop', .5)], glitch_cut=[(c, 'glitch', .8)], page_peel=[(c + .02, 'flip', .9)], pixel_melt=[(c, 'reverse', .7)])[k]
    return [(max(0., t), n, v) for t, n, v in E if n in V.SOUNDS]


LEAST = dict(page_peel=12, shape_wipe=10, pixel_melt=10)          # with fewer frames the step at the cut is nearly that of a hard cut
BIGGEST = dict(impact=2., smoke_poof=1.6)          # bigger ones cover the picture and flash
RANGE = dict(size=(.4, 2.5), radius=(.08, .45), zoom=(1.3, 5), spread=(20, 360))
FIELDS = dict(impact=('x', 'y', 'size', 'color'), lightning=('x', 'y', 'size', 'color', 'from'), smoke_poof=('x', 'y', 'size', 'color'), sparks=('x', 'y', 'size', 'way', 'spread'), glow_outline=('x', 'y', 'radius', 'pick', 'color'), hologram=('box', 'color'), zoom_blur=('x', 'y', 'size'), magnify=('x', 'y', 'radius', 'zoom', 'color'), slide_push=('way',), zoom_through=('x', 'y'), shape_wipe=('shape', 'way', 'color'), glitch_cut=(), page_peel=('way',), pixel_melt=())
def check(V, P, g):
    """[(level, message)] for one graphic."""
    o = []; fail = lambda m: o.append(('FAIL', m)); num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool); k = g['kind']; mine = FIELDS[k] + (('frames',) if k in CUTS else ('dur', 'until'))
    spare = [f for f in g if f not in mine + ('kind', 'at', 'quiet') and not f.startswith('_')]
    if k in CUTS and {'dur', 'until'} & set(spare): fail(f'{k} is counted in frames round its cut: use "frames" (6 to 14) in place of ' + ' and '.join(f for f in ('dur', 'until') if f in g)); spare = [f for f in spare if f not in ('dur', 'until')]
    if spare: o.append(('WARN', f'{k} does not know ' + ', '.join(spare) + '. It has ' + (', '.join(mine))))
    for f in mine:
        if f not in g or f in ('color', 'shape', 'pick', 'box', 'until') or f == 'way' and k in CUTS: continue
        if not num(g[f]): fail(f'{f} is a number')
        elif f in ('x', 'y') and not 0 <= g[f] <= 1: fail(f'{f} is 0 to 1, a share of the picture')
        elif f in RANGE and not (lim := (RANGE[f][0], BIGGEST.get(k, RANGE[f][1]) if f == 'size' else RANGE[f][1]))[0] <= g[f] <= lim[1]: fail(f'{f} is {lim[0]} to {lim[1]}')
        elif f == 'frames' and g[f] not in range(6, 15, 2): fail('frames is 6, 8, 10, 12 or 14: half before the cut, half after it')
        elif f == 'dur' and g[f] < .3: fail('dur is at least 0.3 s, shorter is a flicker')
    if num(g.get('frames')) and g['frames'] in range(6, 15, 2) and g['frames'] < LEAST.get(k, 0): o.append(('WARN', f"{k} needs {LEAST[k]} frames or more, with {g['frames']} it looks like a hard cut"))
    way = ('left', 'right') if k == 'page_peel' else WAYS
    if k in CUTS and 'way' in mine and g.get('way', 'left') not in way: fail('way is one of ' + ' '.join(way))
    if g.get('shape', 'stud') not in SHAPES: fail('shape is one of ' + ' '.join(SHAPES))
    if g.get('pick', 'bright') not in PICK: fail('pick is one of ' + ' '.join(PICK))
    if 'color' in mine and 'color' in g and S.colour(V, g['color']) is None: fail('color is one of ' + ' '.join(V.COL) + ' or #rrggbb')
    if k == 'hologram' and 'box' in g:
        b = g['box']
        if not (isinstance(b, (list, tuple)) and len(b) == 4 and all(num(v) and 0 <= v <= 1 for v in b)): fail('box is [x0, y0, x1, y1], each 0 to 1')
        elif b[2] - b[0] < .12 or b[3] - b[1] < .06: fail('box is too small: at least 0.12 wide and 0.06 high, the left upper corner comes first')
    return o


# ---------- the rules of taste, for code that has none
USE = dict(impact='A number, a verdict or a thing hits something. On the word, at the place of the hit.', lightning='Sudden power: a boss, an attack, a rare find. Once in a film.', smoke_poof='Something appears, is gone or is swapped. Put the cut or the swap 0.1 s after its start, under the cloud.', sparks='Work, crafting, metal, a small success. Quieter than impact.', glow_outline='"This one": a thing that stands out from what is round it. In front of a busy picture take magnify or point.', hologram='A plan, a scan, a computer looks at something.', zoom_blur='One word that must be felt, on the beat. The picture stays the same.', magnify='Small words, a price, an animal far away. Leave it 1.2 s or longer when something is to be read.',
           slide_push='The next point of a list, the next place. The way is the way of the story.', zoom_through='Deeper into the matter: from the overview to the detail.', shape_wipe='A new chapter. Studs for Roblox, blocks for Minecraft.', glitch_cut='An error, a trick, a computer. Not beside another glitch.', page_peel='The next page: rules, a guide, a story.', pixel_melt='A dream, a loss, back in time. Once in a film.')
RULES = {          # role of the line: (effects, transitions), the best first
    'hook': (('impact', 'zoom_blur'), ()), 'question': (('magnify', 'hologram'), ()), 'mistake': (('smoke_poof', 'impact'), ('glitch_cut', 'pixel_melt')), 'danger': (('lightning', 'impact'), ('glitch_cut',)), 'twist': (('lightning', 'zoom_blur', 'smoke_poof'), ('zoom_through', 'glitch_cut')),
    'again': ((), ('pixel_melt', 'slide_push')), 'proof': (('magnify', 'glow_outline'), ('zoom_through',)), 'result': (('sparks', 'glow_outline', 'impact'), ('shape_wipe',)), 'money': (('sparks', 'glow_outline'), ()), 'work': (('sparks', 'hologram'), ('slide_push',)), 'wait': (('hologram',), ('pixel_melt',)),
    'joke': (('smoke_poof', 'impact'), ('slide_push',)), 'chapter': ((), ('shape_wipe', 'page_peel', 'slide_push')), 'step': ((), ())}          # a line that explains a step stays clean
HIT = {'impact', 'lightning', 'smoke_poof', 'sparks'}; LOOK = {'magnify', 'glow_outline', 'hologram'}; MOVES = {'punch', 'zoom_blur', 'shockring', 'crt', 'rewind', 'freeze_grey'}
NEVER = (          # pairs that may not be seen at the same time, with the reason
    (set(CUTS), set(KINDS) | set(M.KINDS) | {'flash', 'iris', 'died'}, 'the picture is being exchanged, anything else on it tears'),
    (LOOK, LOOK | {'point', 'ringmark', 'forbid', 'spotlight'}, 'two signs that say "look here"'),
    (LOOK, MOVES, 'the picture moves or breaks under the thing that should be looked at'),
    ({'impact'}, {'lightning'}, 'two hits at once, none is felt'),
    ({'zoom_blur'}, {'punch', 'shockring', 'crt', 'rewind', 'freeze_grey', 'speedlines', 'zoom_blur'}, 'two effects on the whole picture at once'),
    ({'lightning'}, {'alarm', 'flash', 'died', 'spotlight', 'lightning'}, 'two changes of light at once'),
    ({'hologram'}, {'alarm', 'freeze_grey'}, 'two colours over one picture'),
    (HIT, {'freeze_grey'}, 'the picture stands still, the splinters do not'))
BRIGHT = ('lightning', 'shape_wipe'); AT_CUT = ('whip', 'dissolve', 'glitch', 'open', 'zoom', 'flash', 'burst')          # fields of a shot that do something at its start
cuts_in = lambda sec: max(2, round(sec / 13))          # the most transitions in a film: 3 in 40 s. Hard cuts carry a Short


def beside(k):
    """Kinds that may not be seen together with k."""
    return sorted({n for x, y, _ in NEVER for p, q in ((x, y), (y, x)) if k in p for n in q})
def suggest(role, used=(), nth=0):
    """{"effect", "transition": name or None, "why": {name: when to take it}, "never": {name: kinds that may not lie beside it}}. used = names that were in the film already: no effect comes twice. A transition may: one kind for the whole film looks calmer than three."""
    e, c = RULES.get(role, ((), ())); e = [k for k in e if k not in used]; c = sorted(c, key=lambda k: k not in used); E, C = e[nth % len(e)] if e else None, c[nth % len(c)] if c else None; P_ = [k for k in (E, C) if k]; return dict(effect=E, transition=C, why={k: USE[k] for k in P_}, never={k: beside(k) for k in P_})


def film(V, P, O_, A, end):
    """What only shows over the whole film. Silent without the kinds of this file."""
    G = []; o = []; add = lambda *q: o.append(q); fps = P.get('fps', 30)
    for i, g in enumerate(P.get('graphics', [])):
        try: a, b = span(V, P, g, O_, end) if g.get('kind') in KINDS else V.span(P, g, O_, end); G.append((a, b, g, f'graphic {i + 1}'))
        except (ValueError, KeyError, TypeError): pass
    mine = [q for q in G if q[2].get('kind') in KINDS]
    if not mine: return o
    for a, b, g, n in mine:
        k = g['kind']
        if k in CUTS:
            c, i = cut_frame(V, P, g, O_, end); h = frames(g, fps) // 2 / fps
            if i is None: add('FAIL', n, f'{k} at {c / fps:.2f} s: no shot starts there. Give it the same "at" as the shot it leads to'); continue
            for s, w in ((A[i - 1], 'before'), (A[i], 'after')):
                if s['_e'] - s['_t'] < h - 1e-3: add('FAIL', n, f"{k}: the shot {w} the cut is {s['_e'] - s['_t']:.2f} s long, {h:.2f} s are needed. Take fewer frames")
            f = [x for x in AT_CUT if A[i].get(x)]
            if f: add('FAIL', n, f"{k} and {' '.join(f)} of shot {i + 1} on the same cut. Take one of them")
            continue
        if b - a > LONGEST[k] + .05: add('WARN', n, f'{k} for {b - a:.1f} s wears out. At most {LONGEST[k]:.1f} s')
        cut = [s['_t'] for s in A if a + .05 < s['_t'] < b - .05]
        if cut and k in LOOK | {'lightning', 'zoom_blur'}: add('WARN', n, f'{k} runs over the cut at {cut[0]:.2f} s: its place belongs to the shot before')
    for i, (a, b, g, n) in enumerate(G):
        for c, d, h, m in G[i + 1:]:
            if min(b, d) - max(a, c) < .04 or not {g.get('kind'), h.get('kind')} & set(KINDS): continue
            why = next((w for x, y, w in NEVER if g.get('kind') in x and h.get('kind') in y or g.get('kind') in y and h.get('kind') in x), None)
            if why: add('FAIL' if g['kind'] in CUTS and h['kind'] in CUTS else 'WARN', n, f"{g['kind']} together with {h['kind']} ({m}): {why}")
    E = [q for q in G if q[2].get('kind') in EFFECTS + M.KINDS]; C = [q[2]['kind'] for q in mine if q[2]['kind'] in CUTS]; old = sum(len(s[k]) if k in ('impact', 'confetti') else 1 for s in A for k in M.SHOT if s.get(k) is not None and s.get(k) is not False)
    if len(E) + old > M.effects_in(end) and any(q[2]['kind'] in EFFECTS for q in E): add('WARN', 'effects', f'{len(E) + old} in {end:.0f} s, both packs and the shots together. {M.effects_in(end)} are enough')
    if len(C) > cuts_in(end): add('WARN', 'transitions', f'{len(C)} drawn ones in {end:.0f} s. {cuts_in(end)} are enough, hard cuts carry a Short')
    if len(set(C)) > 2: add('WARN', 'transitions', f'{len(set(C))} different kinds: {", ".join(dict.fromkeys(C))}. Stay with one or two')
    if C.count('pixel_melt') > 1 or sum(q[2]['kind'] == 'lightning' for q in mine) > 1: add('WARN', 'effects', 'lightning and pixel_melt work once in a film')
    T = sorted([a for a, b, g, _ in G if g.get('kind') in M.BRIGHT + BRIGHT] + [s['_t'] for s in A for k in ('flash', 'zoom', 'burst', 'glitch') if s.get(k)] + [s['_t'] + h + d for s in A for h in s.get('impact', []) for d in (0, .3)] + [s['_t'] + s[k] for s in A for k in ('freeze', 'gray') if s.get(k) is not None] + [s['_t'] + s.get('spot_at', (0, 9))[0] for s in A if s.get('spot')] + [a + (i + .5) * (b - a) / n for a, b, g, _ in G if g.get('kind') == 'alarm' for n in [M.pulses(g, max(.1, b - a))] for i in range(n)])
    for i in range(len(T) - 3):
        if T[i + 3] - T[i] < 1: add('FAIL', 'flashes', f'more than three changes of light in the second from {T[i]:.2f} s'); break
    return o


if __name__ == '__main__':
    print('\n'.join(f"{k:9} effect: {', '.join(e) or 'none'} | transition: {', '.join(c) or 'none'}" for k, (e, c) in RULES.items())); print(); print('\n'.join(f'{k:13} {v}' for k, v in USE.items())); print(f'\nin 40 s at most {M.effects_in(40)} effects (memefx.py and this file together) and {cuts_in(40)} transitions'); [print('never:', ' '.join(sorted(a)), '+', ' '.join(sorted(b)), '=', w) for a, b, w in NEVER]
