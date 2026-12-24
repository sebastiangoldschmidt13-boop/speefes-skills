"""Picture effects for story shorts: impact frames, a particle room for diagrams, freeze, vertical slide, colour fringe, labels, picture cards, a pixel no-sign, two-way compare, and a host cut out of his own clip.

Plain functions on RGB pictures (numpy, height x width x 3). voice_cut.py calls them from the fields described in cut-format.md.
  story_fx.py demo PICTURE OUT.jpg     every effect on one picture, as a sheet
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, sys
import numpy as np, cv2

IMPACT_SEC = .46                                             # whole hit. Two changes of brightness, below the limit of three flashes a second
PALETTES = dict(gold=((255, 176, 32), (255, 244, 214), (22, 14, 34), (64, 214, 200)), ice=((58, 160, 255), (236, 250, 255), (10, 18, 44), (150, 110, 255)),
                lime=((126, 214, 60), (246, 255, 228), (14, 30, 18), (255, 196, 40)), mono=((190, 190, 190), (255, 255, 255), (8, 8, 8), (110, 110, 110)))
ease = lambda x: 1 - (1 - min(1., max(0., x))) ** 3


def figure_mask(im, box=None, cell=6, need=30):
    """Who stands out: cells whose colour is far from the middle colour of their own row. Works when sky, floor or wall behind is even. box = x0 y0 x1 y1 as shares."""
    h, w = im.shape[:2]; q = cv2.resize(im, (w // cell, h // cell), interpolation=cv2.INTER_AREA); L = cv2.cvtColor(q, cv2.COLOR_RGB2LAB).astype(np.float32); d = np.linalg.norm(L - np.median(L, axis=1, keepdims=True), axis=2)
    m = (d > need).astype(np.uint8); m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    if box: x0, y0, x1, y1 = [int(v * n) for v, n in zip(box, (m.shape[1], m.shape[0]) * 2)]; k = np.zeros_like(m); k[y0:y1, x0:x1] = 1; m &= k
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8); keep = [i for i in range(1, n) if st[i, 4] > .0012 * m.size]; m = np.isin(lab, keep).astype(np.uint8)
    return cv2.resize(m, (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)


def streaks(h, w, cx, cy, seed, count, colours, inner=.16, wide=.05):
    """Hard rays from one point, drawn small and blown up, so that they look like game pixels."""
    s = 6; H, W = h // s, w // s; o = np.zeros((H, W, 3), np.uint8); a = np.zeros((H, W), np.uint8); R = np.random.default_rng(seed); far = math.hypot(W, H)
    for i in range(count):
        t = R.uniform(0, 2 * math.pi); r0 = far * inner * R.uniform(.7, 1.8); b = wide * R.uniform(.2, 1.) * R.choice((.4, 1.)); c, d = cx * W, cy * H
        p = np.array([(c + r0 * math.cos(t), d + r0 * math.sin(t)), (c + far * math.cos(t - b), d + far * math.sin(t - b)), (c + far * math.cos(t + b), d + far * math.sin(t + b))], np.int32); cv2.fillPoly(o, [p], colours[int(R.integers(len(colours)))]); cv2.fillPoly(a, [p], 255)
    up = lambda x: cv2.resize(x, (w, h), interpolation=cv2.INTER_NEAREST)
    return up(o), up(a) > 0


def impact(im, u, mask=None, at=(.5, .45), look='gold', box=None):
    """The picture u seconds after a hit. Three drawings of about five frames each: dark figures on colour, on rays, light outline on dark. Then the game picture again."""
    if not 0 <= u < IMPACT_SEC: return im
    h, w = im.shape[:2]; hot, pale, ink, other = PALETTES[look]; m = figure_mask(im, box) if mask is None else mask; step = u / IMPACT_SEC; seed = int(u * 24) + 11; yy, xx = np.mgrid[0:h:6, 0:w:6]; r = np.hypot((xx - at[0] * w), (yy - at[1] * h)) / math.hypot(w, h)
    dots = ((yy // 6 + xx // 6) % 2) * .07; up = lambda x: cv2.resize(x.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)
    if step < .34: o = np.empty_like(im); o[:] = hot; o[up(r + dots < .22 + .25 * step)] = pale; q, a = streaks(h, w, *at, seed, 26, [tuple(int(v * .82) for v in hot)], .3, .03); a &= ~up(r + dots < .3); o[a] = q[a]; o[m] = ink
    elif step < .7: o = np.empty_like(im); o[:] = pale; q, a = streaks(h, w, *at, seed, 34, [hot, other, ink], .2, .05); o[a] = q[a]; o[m] = ink
    else:
        k = np.ones((9, 9), np.uint8); edge = cv2.dilate(m.astype(np.uint8), k).astype(bool) & ~m; o = (im * .28 + np.array(ink) * .72).astype(np.uint8); ring = up(np.abs(r - (.1 + .5 * (step - .7))) < .006); o[ring] = pale; o[m] = (im[m] * .75 + np.array(pale) * .25).astype(np.uint8); o[edge] = pale; f = ease((step - .84) / .16); o = (o * (1 - f) + im * f).astype(np.uint8)
    return fringe(o, 7 * (1 - step))


def fringe(im, px):
    """Red to one side, blue to the other: a cheap lens after a hit."""
    n = int(round(px))
    if n < 1: return im
    o = im.copy(); o[:, n:, 0] = im[:, :-n, 0]; o[:, :-n, 2] = im[:, n:, 2]; return o


def slide(prev, im, u, sec=.2, way='up'):
    """The new picture pushes the old one out, with blur along the way."""
    if prev is None or u >= sec: return im
    h = im.shape[0]; e = ease(u / sec); off = int(round(h * e)); two = np.concatenate([prev, im], 0) if way == 'up' else np.concatenate([im, prev], 0); y = off if way == 'up' else h - off; o = two[y:y + h]; b = int(150 * (1 - e)) | 1; return cv2.blur(o, (1, b)) if b > 2 else o


def freeze(im, u, sign=True):
    """Held picture loses its colour, two bars show that time stands still. The caller holds the frame."""
    g = im.mean(2, keepdims=True); f = min(1., u / .12) * .8; o = np.clip(im * (1 - f) + g * f, 0, 255).astype(np.uint8)
    if sign:
        h, w = o.shape[:2]; c, y, b, t = w // 2, int(h * .36), w // 36, h // 28
        for x in (c - 2 * b, c + b): cv2.rectangle(o, (x - 5, y - t - 5), (x + b + 5, y + t + 5), (20, 20, 24), -1); cv2.rectangle(o, (x, y - t), (x + b, y + t), (255, 255, 255), -1)
    return o


def puff(im, u, x, y, size=1., drift=(0., 0.), sec=.42):
    """Dust where feet meet the ground: a flat ring and round clouds with a dark edge, u seconds after the landing. x y as shares, drift = shares a second the ground moves on the screen."""
    if not 0 <= u < sec: return im
    h, w = im.shape[:2]; k = u / sec; e = 1 - (1 - k) ** 3; cx, cy = (x + drift[0] * u) * w, (y + drift[1] * u) * h; r = w * .13 * size * (.25 + e); al = (1 - k) ** .7; o = im.copy(); R = np.random.default_rng(int(x * 997) + int(y * 991))
    cv2.ellipse(o, (int(cx), int(cy)), (int(r * 1.25), int(r * .34)), 0, 0, 360, (255, 255, 255), max(2, int(w * .011 * size * (1 - k))), cv2.LINE_AA); C = []
    for i in range(9):
        a = math.pi * (i / 8) + R.uniform(-.12, .12); q = R.uniform(.75, 1.1); C.append((int(cx + math.cos(a) * r * q), int(cy - abs(math.sin(a)) * r * .5 * q - w * .012 * e), max(1, int(w * .03 * size * R.uniform(.7, 1.2) * (1 - k) ** .8))))
    [cv2.circle(o, (a, b), c + 4, (70, 84, 72), -1, cv2.LINE_AA) for a, b, c in C]; [cv2.circle(o, (a, b), c, (250, 252, 244), -1, cv2.LINE_AA) for a, b, c in C]
    return cv2.addWeighted(o, al, im, 1 - al, 0)


PAPER = [(255, 211, 61), (255, 92, 92), (75, 190, 255), (124, 232, 122), (214, 122, 255), (255, 255, 255)]


def confetti(im, u, x=.5, y=.5, n=90, sec=1.6):
    """Paper from one point: up, turned by the air, down again."""
    if not 0 <= u < sec: return im
    h, w = im.shape[:2]; R = np.random.default_rng(23); o = im.copy(); fade_ = min(1., (sec - u) / .35)
    for i in range(n):
        a = R.uniform(-math.pi * .95, -math.pi * .05); v = R.uniform(.5, 1.5) * w; drag = R.uniform(1.6, 2.6); s = R.uniform(.010, .021) * w; spin = R.uniform(5, 14); t = (1 - math.exp(-drag * u)) / drag; px = x * w + math.cos(a) * v * t + math.sin(u * 5 + i) * w * .012; py = y * h + math.sin(a) * v * 1.25 * t + .5 * w * 1.15 * u * u; b = abs(math.cos(spin * u + i)) * .85 + .15; c = PAPER[i % len(PAPER)]
        cv2.fillPoly(o, [cv2.boxPoints(((px, py), (s, s * 1.5 * b), math.degrees(spin * u * .5 + i))).astype(np.int32)], tuple(int(q * (.7 + .3 * b)) for q in c), cv2.LINE_AA)
    return o if fade_ >= 1 else cv2.addWeighted(o, fade_, im, 1 - fade_, 0)


def lines(im, u, at=(.5, .45), strength=.75):
    """White speed lines that come in from the edge, a new drawing every 1/15 s."""
    h, w = im.shape[:2]; q, a = streaks(h, w, *at, int(u * 15) + 3, 40, [(255, 255, 255)], .36, .034); a = cv2.GaussianBlur((a * 255).astype(np.uint8), (0, 0), 2)[..., None] / 255. * strength; return (im * (1 - a) + 255 * a).astype(np.uint8)


@functools.lru_cache(4)
def _specks(seed, n): R = np.random.default_rng(seed); return R.uniform(0, 1, (n, 2)), R.uniform(.25, 1., n), R.uniform(0, 1, n)
def room(h, w, t, tint=(70, 230, 170), seed=5, n=520):
    """Dark room, a soft light behind the host, drifting square specks: the place for diagrams and the host. Draw your things on top."""
    P, z, c = _specks(seed, n); H, W = h // 3, w // 3; a = np.array(tint, float); b = np.array((70, 130, 255), float)
    y, x = np.mgrid[:H, :W]; g = np.exp(-(((x / W - .5) / .55) ** 2 + ((y / H - .42 - .02 * math.sin(.9 * t)) / .36) ** 2)); g = np.round(g * 14) / 14; o = np.clip(np.array((13., 14., 19.)) + g[..., None] * (a * .30 + 6), 0, 255).astype(np.uint8)   # soft light in steps behind the host
    for (x, y), d, k in zip(P, z, c):
        X = int((x + .012 * t * d) % 1 * W); Y = int((y - .035 * t * d) % 1 * H); s = 1 if d < .75 else 2 if d < .95 else 4; v = (a if k < .75 else b) * (d ** 2) * (.45 + .3 * math.sin(3 * t + 9 * k)); o[Y:Y + s, X:X + s] = np.clip(v, 0, 255)
    return cv2.resize(o, (w, h), interpolation=cv2.INTER_NEAREST)


def no_sign(px, white=False):
    """Square no-sign out of 16 x 16 pixels, RGBA."""
    g = np.zeros((16, 16), np.uint8); g[1:15, 1:15] = 1; g[3:13, 3:13] = 0; g[1, 1] = g[1, 14] = g[14, 1] = g[14, 14] = 0
    for i in range(3, 13): g[15 - i, max(3, i - 1):min(13, i + 1)] = 1
    s = np.zeros((18, 17, 4), np.uint8); s[1:17, :16][g > 0] = (120, 12, 16, 255); s[:16, :16][g > 0] = (255, 255, 255, 255) if white else (232, 34, 34, 255); return cv2.resize(s, (px, round(px * 18 / 17)), interpolation=cv2.INTER_NEAREST)


def card(pic, w, line=6, radius=18):
    """A still or a frame as a card with a light edge, RGBA."""
    h = round(pic.shape[0] * w / pic.shape[1]); q = cv2.resize(pic, (w, h), interpolation=cv2.INTER_AREA); o = np.zeros((h, w, 4), np.uint8)
    def fill(i, c): cv2.rectangle(o, (i + radius, i), (w - 1 - i - radius, h - 1 - i), c, -1); cv2.rectangle(o, (i, i + radius), (w - 1 - i, h - 1 - i - radius), c, -1); [cv2.circle(o, p, radius, c, -1, cv2.LINE_AA) for p in ((i + radius, i + radius), (w - 1 - i - radius, i + radius), (i + radius, h - 1 - i - radius), (w - 1 - i - radius, h - 1 - i - radius))]
    fill(0, (240, 240, 240, 255)); a = o[..., 3].copy(); o[:] = 0; fill(line, (1, 1, 1, 255)); inner = o[..., 3] > 127; o[..., :3] = 240; o[..., 3] = a; o[inner, :3] = q[inner]; return o


def put(im, q, cx, cy, alpha=1.):
    """RGBA on the picture, middle at cx cy, may hang over the edge."""
    H, W = im.shape[:2]; h, w = q.shape[:2]; x, y = int(round(cx - w / 2)), int(round(cy - h / 2)); x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0: return im
    s = q[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32); a = s[..., 3:] / 255 * alpha; im[y0:y1, x0:x1] = (im[y0:y1, x0:x1] * (1 - a) + s[..., :3] * a).astype(np.uint8); return im


def outline(q, px=5, colour=(8, 8, 10)):
    """Dark line round an RGBA cut-out, so that the host stands off from any background."""
    a = q[..., 3]; k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * px + 1,) * 2); d = cv2.dilate(a, k); o = np.empty_like(q); f = a[..., None].astype(np.float32) / 255; o[..., :3] = (q[..., :3] * f + np.array(colour) * (1 - f)).astype(np.uint8); o[..., 3] = d; return o


def compare(a, b, line=10):
    """Two pictures of full size: middle halves side by side, white bar between."""
    w = a.shape[1]; q = w // 4; o = np.concatenate([a[:, q:q + w // 2], b[:, q:q + w - w // 2]], 1); o[:, w // 2 - line // 2:w // 2 + line // 2] = 245; return o


def demo(src, out):
    im = cv2.cvtColor(cv2.imread(src), cv2.COLOR_BGR2RGB); h, w = im.shape[:2]; m = figure_mask(im); T = [im, np.repeat((m * 255).astype(np.uint8)[..., None], 3, 2)] + [impact(im, u, look=l) for l, u in (('gold', .06), ('gold', .22), ('gold', .35), ('ice', .22), ('lime', .06))] + [freeze(im, .3), slide(im, im[::-1], .05)]
    r = room(h, w, 1.); put(r, card(im[h // 4:h // 2], int(w * .8)), w / 2, h * .3); put(r, no_sign(int(w * .3)), w / 2, h * .6); T += [r, put(im.copy(), no_sign(int(w * .4)), w / 2, h * .45), compare(im, impact(im, .22))]
    T = [cv2.resize(t, (270, round(270 * h / w))) for t in T]; O = np.concatenate([np.concatenate(T[i:i + 6], 1) for i in (0, 6)], 0); cv2.imwrite(out, cv2.cvtColor(O, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] != 'demo': print(__doc__); sys.exit(2)
    demo(sys.argv[2], sys.argv[3])
