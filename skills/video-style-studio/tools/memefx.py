"""Short effects for one moment of a film, tied to a word ("at"), and the rules when to use them. Drawn here or borrowed from story.py. V is voice_cut.

WHOLE   change the picture itself. voice_cut.paint calls them before words and graphics, so letters and stickers stay clean.
        punch  freeze_grey  speedlines  alarm  crt  rewind  shockring    own work
        spotlight  confetti                                  story.py's spot and confetti, here tied to a word in place of a shot
OVER    lie on the picture like a sticker: letters_shake  tier
Not here, because it is there already: shot fields whip flash zoom burst shake punch push impact freeze gray dim fringe slide puff glitch open dissolve;
        kinds flash iris stamp mark forbid point ringmark died.
A graphic only sees the pictures from its own start on: "rewind" is the look of a tape that runs back, no real way back.

RULES, suggest(role, used, nth): which reaction and effect fit a line. film(...): limits for a whole film, called by overlay.check.
python memefx.py    the rules as text.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math
import numpy as np, cv2
import overlay as O, stickers as S

WHOLE = ('punch', 'freeze_grey', 'speedlines', 'spotlight', 'alarm', 'crt', 'rewind', 'shockring', 'confetti'); OVER = ('letters_shake', 'tier'); KINDS = WHOLE + OVER
LONGEST = dict(punch=2., freeze_grey=2., speedlines=1.2, spotlight=3., alarm=2.5, crt=1.5, rewind=1.2, shockring=1.2, confetti=2., letters_shake=2., tier=2.5)          # seconds, after that it wears out
GREY = np.array([.299, .587, .114], np.float32)


# ---------- the whole picture. im is changed in place
def scaled(im, k, x, y, dx=0., dy=0.):
    """The picture k times as big round x y, moved by dx dy. Never shows an edge."""
    h, w = im.shape[:2]; tx, ty = O.clamp(x * (1 - k) + dx, w * (1 - k), 0), O.clamp(y * (1 - k) + dy, h * (1 - k), 0); return cv2.warpAffine(im, np.float32([[k, 0, tx], [0, k, ty]]), (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def punch(V, P, im, g, u, sec, cache):
    """In three frames close to a point, a shake of 2 pixels, stands still, and with the last frame it is back at once."""
    fps = P.get('fps', 30); f = u * fps; Z = g.get('zoom', 1.35) - 1; x, y = g.get('x', .5) * V.W, g.get('y', .42) * V.H_
    at = lambda v: 1 + Z * O.out((v + 1) / 3); a = 2.4 * math.exp(-5 * max(0., u - .1)) * (f > 1); s = V.W / 1080
    if f < 1.5: im[:] = np.mean([scaled(im, at(f - d), x, y) for d in (0, .3, .6)], 0).astype(np.uint8); return
    im[:] = scaled(im, at(f), x, y, a * s * math.sin(f * 2.4), a * s * math.cos(f * 3.1))


def freeze_grey(V, P, im, g, u, sec, cache):
    """The picture stops and turns grey, a pen draws a ring or an arrow on one thing. The ring keeps its inside in colour. Creeps closer by 3 %, so that the film does not look stuck."""
    if 'held' not in cache:
        cache['held'] = im.copy(); q = im.astype(np.float32) @ GREY; h, w = q.shape; yy, xx = np.ogrid[:h, :w]; edge = np.clip(np.hypot((xx - w / 2) / w, (yy - h / 2) / h) * 1.7 - .55, 0, 1); q = np.clip((q - 128) * 1.12 + 118, 0, 255) * (1 - .45 * edge); cache['grey'] = np.repeat(np.clip(q, 0, 255).astype(np.uint8)[..., None], 3, 2)
        m = g.get('ring')
        if m: r = m[2] * w; d = np.hypot(xx - m[0] * w, yy - m[1] * h); k = np.clip((r * .97 - d) / 5, 0, 1)[..., None]; cache['grey'] = np.round(cache['grey'] * (1 - k) + cache['held'] * k).astype(np.uint8)
    e = O.clamp((u + .03) / .13); q = cache['grey'] if e >= 1 else cv2.addWeighted(cache['grey'], e, cache['held'], 1 - e, 0); m = g.get('ring') or g.get('arrow'); x, y = (m[0], m[1]) if m else (.5, .45); k = 1 + .03 * O.clamp(u / max(.1, sec)); im[:] = scaled(q, k, x * V.W, y * V.H_)
    v = u - .22; c = {'color': g.get('color', 'y')}
    if g.get('ring') and v >= 0: O.ring(V, im, dict(c, rx=m[2] * k, ry=m[2] * k, size=1.1), x * V.W, y * V.H_, v, 1.)
    if g.get('arrow') and v >= 0: S.mark(V, im, dict(c, arrow=(x, y), **{'from': g.get('from', (135 if x > .62 else 45) * (1 if y > .22 else -1))}), v, lambda a, b: (a * V.W, b * V.H_))


def alarm(V, P, im, g, u, sec, cache):
    """The edge glows red and fades again, at most twice a second."""
    if 'edge' not in cache:
        h, w = im.shape[0] // 4, im.shape[1] // 4; yy, xx = np.mgrid[:h, :w]; a = .30 * w; ix, iy = np.maximum(a - np.minimum(xx, w - 1 - xx), 0), np.maximum(a - np.minimum(yy, h - 1 - yy), 0); m = np.clip(np.hypot(ix, iy) / a, 0, 1) ** 2.4; cache['edge'] = cv2.resize(m.astype(np.float32), (im.shape[1], im.shape[0]))[..., None]
    n = pulses(g, sec); a = (.5 - .5 * math.cos(2 * math.pi * n * u / sec)) ** .8; k = cache['edge'] * (.92 * a); im[:] = (im * (1 - k) + np.array([236, 22, 30], np.float32) * k).astype(np.uint8)
def pulses(g, sec): return max(1, int(sec * O.clamp(g.get('rate', 1.7), .5, 2.) + 1e-6))


def split(im, n):
    """Red to the left, blue to the right."""
    if n < 1: return im
    o = im.copy(); o[:, :-n, 0] = im[:, n:, 0]; o[:, n:, 2] = im[:, :-n, 2]; return o
def rows(im, off):
    """Every row moved sideways by its own number of pixels."""
    h, w = im.shape[:2]; x = np.tile(np.arange(w, dtype=np.float32), (h, 1)) - np.asarray(off, np.float32)[:, None]; y = np.tile(np.arange(h, dtype=np.float32)[:, None], (1, w)); return cv2.remap(im, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def tape(V, P, im, g, u, sec, cache, back):
    fps = P.get('fps', 30); f = int(u * fps + 1e-6); h, w = im.shape[:2]; R = np.random.default_rng(900 + f // 2); y = np.arange(h); near = O.clamp(min(u, sec - u - 1 / fps) / .1)          # near = 0 at both ends: there the picture jumps
    off = 3 * np.sin(y / 90 + u * 9) + 38 * (1 - near) * np.sin(y / 37 + f); S_ = np.zeros(h)
    bands = [(int((.86 - .9 * ((u * 1.9 + i / 3) % 1)) * h), .05 + .02 * i) for i in range(3)] if back else [(int((u * .55 + .2) % 1.15 * h), .035)]
    for a, t in bands: k = np.clip(1 - np.abs(y - a) / (t * h), 0, 1); S_ = np.maximum(S_, k); off = off + k * (46 if back else 14) * np.repeat(R.uniform(-1, 1, h // 6 + 1), 6)[:h]
    q = split(rows(im, off), round((9 if back else 6) + 12 * (1 - near)))
    if back: m = (q.astype(np.float32) @ GREY)[..., None]; q = q * .55 + m * .45 * np.array([.86, .98, 1.1], np.float32)
    line = np.where(y // 3 % 2, .80, 1.06)
    if 'round' not in cache: yy, xx = np.ogrid[:h, :w]; cache['round'] = (1 - .5 * np.clip(((xx / w - .5) * 2) ** 10 + ((yy / h - .5) * 2) ** 16, 0, 1))[..., None].astype(np.float32)
    q = q * (line[:, None, None] * cache['round']).astype(np.float32); n = np.repeat(np.repeat(R.random((h // 4 + 1, w // 24 + 1), np.float32), 4, 0), 24, 1)[:h, :w]; k = (S_[:, None] * (n > .62) * (.62 if back else .28))[..., None].astype(np.float32); im[:] = np.clip(q * (1 - k) + 225 * k, 0, 255).astype(np.uint8)
def crt(V, P, im, g, u, sec, cache):
    """An old screen: lines, split colours, a band that runs down, a jump at both ends."""
    tape(V, P, im, g, u, sec, cache, False)
def rewind(V, P, im, g, u, sec, cache):
    """A tape that runs back: pale colours, noise that runs up, two arrows to the left."""
    tape(V, P, im, g, u, sec, cache, True); h, w = im.shape[:2]; z = w * .085; x0, y0 = g.get('x', .5) * w, g.get('y', .3) * h
    if int(u * 4) % 4 != 3 or sec < .8:
        for d, c in ((7, (16, 18, 30)), (0, (255, 255, 255))):
            for i in (-1, 1): X = x0 + i * z * .92 + d; cv2.fillPoly(im, [np.int32(np.array([(X - z * .85, y0 + d), (X + z * .85, y0 - z + d), (X + z * .85, y0 + z + d)]) * 8)], c, cv2.LINE_AA, 3)


def shockring(V, P, im, g, u, sec, cache):
    """A ring runs out from a point and bends the picture a little, like a drop on water."""
    T = min(sec, .7); k = (u + .02) / T
    if k >= 1: return
    h, w = im.shape[0] // 8, im.shape[1] // 8; x, y = g.get('x', .5) * w, g.get('y', .45) * h
    if 'd' not in cache: yy, xx = np.mgrid[:h, :w].astype(np.float32); dx, dy = xx + .5 - x, yy + .5 - y; d = np.hypot(dx, dy) + 1e-3; cache.update(d=d, nx=dx / d, ny=dy / d, xx=xx, yy=yy)
    far = math.hypot(max(x, w - x), max(y, h - y)); r = far * 1.1 * O.out(k * .8); wide = w * (.07 + .07 * k); fade = (1 - k) ** .8; e = np.exp(-((cache['d'] - r) / wide) ** 2); s = (cache['d'] - r) / wide; push = e * s * 1.65 * 34 * fade * g.get('size', 1.)          # pixels, away from the ring on both sides
    H, W = im.shape[:2]; big = lambda q: cv2.resize(q.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
    X = big(cache['nx'] * push); Y = big(cache['ny'] * push); gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32)); q = cv2.remap(im, gx - X, gy - Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    a = big((np.exp(-((cache['d'] - r) / (wide * .22)) ** 2) * .5 - np.exp(-((cache['d'] - r + wide * .75) / (wide * .5)) ** 2) * .2) * fade)[..., None]; im[:] = np.clip(q + a * 200, 0, 255).astype(np.uint8)


def speedlines(V, P, im, g, u, sec, cache):
    """White rays with a dark edge from the border to a point, a new drawing every 1/15 s. The shot field lines draws them in game pixels and without the edge."""
    n = int(u * 15 + 1e-6); h, w = im.shape[:2]
    if cache.get('n') != n:
        R = np.random.default_rng(n + 3); x, y = g.get('x', .5) * w, g.get('y', .45) * h; m = [np.zeros((h, w), np.uint8) for _ in range(2)]; N = 34
        for i in range(N):
            a = 2 * math.pi * (i + R.uniform(-.4, .4)) / N; c, s = math.cos(a), math.sin(a); far = min((w - x if c > 0 else x) / max(abs(c), 1e-3), (h - y if s > 0 else y) / max(abs(s), 1e-3)); d = far * R.uniform(.62, .9); b = w * R.uniform(.006, .021)
            for q, e in ((m[0], 0), (m[1], w * .006)): r0, r1 = d - e * 5, far + 80; cv2.fillPoly(q, [np.int32(np.array([(x + c * r0, y + s * r0), (x + c * r1 - s * (b + e), y + s * r1 + c * (b + e)), (x + c * r1 + s * (b + e), y + s * r1 - c * (b + e))]) * 8)], 255, cv2.LINE_AA, 3)
        cache.update(n=n, a=m[0][..., None] / 255., b=m[1][..., None] / 255.)
    k = O.clamp(min(u + .04, sec - u) / .1); im[:] = (im * (1 - .75 * k * cache['b'])) * (1 - k * cache['a']) + 255 * k * cache['a']
def spotlight(V, P, im, g, u, sec, cache): im[:] = V.story().shot(im, {'spot': (g.get('x', .5), g.get('y', .45), g.get('radius', .24)), 'spot_at': (0, sec)}, u, None)
def confetti(V, P, im, g, u, sec, cache):
    Q = [[0, g.get('x', .5), g.get('y', .5)]] if 'x' in g or 'y' in g else [[0, .06, .52], [.07, .94, .52]]; im[:] = V.story().shot(im, {'confetti': Q}, u * max(1., 1.68 / sec), None)          # from both sides, always to its end


# ---------- on the picture
def word(V, g, font, size, col):
    """[(letter as a sprite, its middle from the middle of the word)], width, height. A word that is too wide gets smaller."""
    t = str(g['text']); cut = lambda q: q[:, S.span(q[..., 3] > 0)[0]:S.span(q[..., 3] > 0)[2]]; L = [None if c == ' ' else cut(V.letters(c, size, col, font)) for c in t]; e = size * .13; step = [size * .45 if q is None else q.shape[1] - e for q in L]; w = sum(step) + e; k = min(1., V.W * .88 / w)
    if k < .98: return word(V, g, font, max(8, int(size * k * .98)), col)
    x = -w / 2; o = []
    for q, s in zip(L, step):
        if q is not None: o.append((O.premult(O.shadow(np.array(q), S.EDGE, .4)), x + s / 2 + e / 2))
        x += s
    return o, w, max(q.shape[0] for q in L if q is not None)


def letters_shake(V, P, im, g, u, sec, cache, font):
    """One word, every letter trembles for itself. Strong at first, then less."""
    if 'w' not in cache: cache['w'] = word(V, g, font, round(190 * g.get('size', 1.)), S.colour(V, g.get('color', 'r')))
    L, w, h = cache['w']; x, y = spot(V, g, w, h); fps = P.get('fps', 30); f = int(u * fps + 1e-6); a = V.W / 1080 * (4 + 9 * math.exp(-5 * u)); end = 1 - O.clamp((u - sec + .13) / .12)
    for i, (q, d) in enumerate(L):
        R = np.random.default_rng([f // 2, i]); jx, jy, r = R.uniform(-1, 1, 3); p = O.clamp((f + 1 - .7 * i) / 4)
        if p > 0: O.put(im, q, [(x + d + a * jx, y + a * jy, max(.05, 1.5 - .5 * O.back(p, 1.2)), r * (2 + a * .35))], min(1., p * 2) * end)


GOOD = ('W', 'WIN', 'YES', 'YEP', 'GG', 'S', 'A', 'BIG W', 'EASY', 'DONE', 'FIXED', 'LEGIT'); BAD = ('L', 'NOPE', 'NO', 'FAIL', 'F', 'D', 'BIG L', 'WRONG', 'BUSTED', 'SUS', 'CAP', 'RIP')
def badge(V, g, font):
    """A thick plate with the word: a burst for good, a cracked plate for bad, a plain one for the rest."""
    t = str(g['text']).upper(); z = g.get('size', 1.); n = len(t); col = S.colour(V, g.get('color')) or (S.GREEN if t in GOOD else S.RED if t in BAD else S.GOLD); size = round((230 if n < 3 else 150 if n < 6 else 110) * z)
    while True:
        q = V.letters(t, size, (255, 255, 255), font); w, h = q.shape[1] + size * (.42 if n < 3 else .6), q.shape[0] + size * (.2 if n < 3 else .42); w = max(w, h * 1.04)
        if S.extent(w + h * .4, h * 1.4, g.get('tilt', 6))[0] * 1.02 < V.W - 2 * S.EDGE or size < 20: break
        size = int(size * .9)
    k = 3; a = h * .16; W, H = math.ceil(w + 2 * a + size * .3), math.ceil(h + 2 * a + size * .42); p = S.Pen(max(W, H) * k, k); c = p.n / k / 2; p.mid = (c, c); x0, y0, x1, y1 = c - w / 2, c - h / 2 - size * .05, c + w / 2, c + h / 2 - size * .05; r = h * .16
    if t in GOOD:
        v = np.linspace(0, 2 * math.pi, 721); q2 = (h / w) ** .5 if n > 2 else 1.; e = np.stack([np.sign(np.cos(v)) * np.abs(np.cos(v)) ** q2 * w / 2, np.sign(np.sin(v)) * np.abs(np.sin(v)) ** q2 * h / 2], 1); L = np.r_[0, np.cumsum(np.hypot(*np.diff(e, axis=0).T))]; m = 2 * max(6, round(L[-1] / (h * .42)))
        T = [(c + x + x / math.hypot(x, y) * d, (y0 + y1) / 2 + y + y / math.hypot(x, y) * d) for i in range(m) for x, y in [[np.interp(L[-1] * i / m, L, e[:, j]) for j in (0, 1)]] for d in [a * (1.15 if i % 2 == 0 else .1)]]; face = S.grow(p.poly(T), 3 * k)
    else: face = p.rr(x0, y0, x1, y1, r)
    thick = round(size * .11 * k); side = face.copy()
    for d in range(0, thick, 2): side[d:] |= face[:face.shape[0] - d]          # the plate is thick, seen a little from above
    e = size * .055 * k; body = S.grow(side, e); rim = S.grow(body, e); o = np.zeros((p.n, p.n, 4), np.uint8); o[rim] = (255, 255, 255, 255); o[body] = (*S.INK, 255); o[side] = (*S.shade(col), 255); o[S.grow(face, e * .5)] = (*S.INK, 255); o[face] = (*col, 255)
    inner = ~S.grow(~face, e * .9); o[face & ~inner] = (*S.light(col), 255); half = np.zeros_like(face); half[int((y0 + y1) / 2 * k):] = True; o[inner & half] = (*(round(v * .92) for v in col), 255)
    if t in BAD:
        for s, X, Y, D in ((1, x1 - w * .13, y0, 1), (-1, x0 + w * .10, y1, -1)): C = [(X, Y - 4 * D), (X - .05 * h * s, Y + .13 * h * D), (X + .05 * h * s, Y + .20 * h * D), (X - .02 * h * s, Y + .36 * h * D)]; o[p.ln(C, h * .034) & face] = (*S.INK, 255)
    o = np.array(O.Image.fromarray(o).reduce(k)); lx, ly = round(c - q.shape[1] / 2), round((y0 + y1) / 2 - q.shape[0] / 2 + size * .02); O.over(o, q, lx, ly); b = S.span(o[..., 3] > 8); return np.array(o[b[1]:b[3], b[0]:b[2]])


def tier(V, P, im, g, u, sec, cache, font):
    """Falls on the picture in three frames, bounces once, four sparks fly off."""
    if 'q' not in cache: q = badge(V, g, font); cache.update(q=O.premult(O.shadow(q, S.EDGE, .5)), wh=(q.shape[1], q.shape[0]))
    w, h = cache['wh']; x, y = spot(V, g, *S.extent(w, h, g.get('tilt', 6))); fps = P.get('fps', 30); f = u * fps; deg = g.get('tilt', 6); v = u - 2 / fps
    def at(f): k = O.clamp((f + 1) / 3); return x, y - 60 * (1 - k), 1 + 1.1 * (1 - k) ** 1.4 - (.09 * math.exp(-9 * max(0., v)) * math.cos(38 * v) if k >= 1 else 0), deg + 10 * (1 - k)
    if 0 <= v < .22:
        k = v / .22; e = O.out(k)
        for i in range(10): a = math.radians(36 * i + 12); c, s = math.cos(a), math.sin(a); d = (w * .52 + 20, h * .52 + 20); A = [(x + c * (d[0] + 90 * j), y + s * (d[1] + 90 * j)) for j in (.15 + .75 * e, .15 + 1.1 * O.clamp(e * 1.5))]; [cv2.line(im, *[tuple(int(round(n * 8)) for n in p) for p in A], col, max(1, round(wd * (1 - k) + 1)), cv2.LINE_AA, 3) for wd, col in ((20, S.INK), (11, (255, 255, 255)))]
    end = O.clamp((u - sec + .13) / .12); p = at(f); O.put(im, cache['q'], [at(f - s) for s in (0, .3, .6)] if f < 2 else [(p[0], p[1], p[2] * (1 - .9 * end ** 2), p[3])], min(1., (f + 1) / 2) * (1 - end * .5))


def spot(V, g, w, h):
    """The middle of a sprite, moved inside the frame."""
    fit = lambda v, full, s: O.clamp(v, s / 2 + S.EDGE, full - s / 2 - S.EDGE) if s + 2 * S.EDGE < full else full / 2
    return fit(g.get('x', .5) * V.W, V.W, w), fit(g.get('y', .3) * V.H_, V.H_, h)


# ---------- what overlay.py asks
def draw(V, P, im, g, u, sec, cache, font=None):
    k = g['kind']; f = globals()[k]; f(V, P, im, g, u, sec, cache) if k in WHOLE else f(V, P, im, g, u, sec, cache, font)


def area(V, P, g, sec, font=None):
    """x0 y0 x1 y1 of the two kinds that lie on the picture, None for the ones that change all of it."""
    if g['kind'] in WHOLE: return None
    if g['kind'] == 'tier': q = badge(V, g, font); w, h = S.extent(q.shape[1], q.shape[0], g.get('tilt', 6)); x, y = spot(V, g, w, h)
    else: _, w, h = word(V, g, font, round(190 * g.get('size', 1.)), (255, 255, 255)); x, y = spot(V, g, w, h)
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def sounds(V, g, a, b):
    """(second, sound, loudness)."""
    k = g['kind']; t = str(g.get('text', '')).upper(); n = pulses(g, max(.1, b - a))
    E = dict(punch=[(a + .07, 'thud', .8)], freeze_grey=[(a + .02, 'camera', .8)] + ([(a + .24, 'slip', .8)] if g.get('ring') or g.get('arrow') else []), speedlines=[(a + .08, 'airfast', .9)], spotlight=[(a, 'swell', .8)], alarm=[(a + (i + .3) * (b - a) / n, 'wrong', .5) for i in range(min(n, 2))],
             crt=[(a, 'glitch', .8)], rewind=[(b, 'reverse', .8)], shockring=[(a + .02, 'boom', .6)], confetti=[(a + .03, 'pop', .7), (a + .06, 'sparkle', 1.)], letters_shake=[(a + .02, 'rumble', .5)], tier=[(a + .08, 'thud', 1.)] + ([(a + .2, 'correct' if t in GOOD else 'wrong', .7)] if t in GOOD + BAD else []))[k]
    return [e for e in E if e[1] in V.SOUNDS]


def check(V, P, g):
    """[(level, message)] for one graphic."""
    o = []; fail = lambda m: o.append(('FAIL', m)); num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool); k = g['kind']; inside = lambda L, n: isinstance(L, (list, tuple)) and len(L) == n and all(num(v) and 0 <= v <= 1 for v in L)
    for f in ('x', 'y', 'size', 'zoom', 'radius', 'rate', 'tilt', 'from'):
        if f in g and not num(g[f]): fail(f'{f} is a number'); return o
    for f in ('x', 'y'):
        if not 0 <= g.get(f, .5) <= 1: fail(f'{f} is 0 to 1')
    if not 1.05 <= g.get('zoom', 1.35) <= 2: fail('zoom is 1.05 to 2')
    if not .4 <= g.get('size', 1.) <= 2: fail('size is 0.4 to 2')
    if not .08 <= g.get('radius', .24) <= .6: fail('radius is 0.08 to 0.6 of the width')
    if g.get('rate', 1.7) > 2: fail('rate: at most 2 pulses a second')
    if k in OVER and not str(g.get('text', '')).strip(): fail(f'{k} needs text')
    if k == 'letters_shake' and len(str(g.get('text', '')).split()) > 1: o.append(('WARN', 'letters_shake is for one word'))
    if k == 'tier' and len(str(g.get('text', ''))) > 8: o.append(('WARN', 'tier is for a word of up to 8 letters. For more use stamp'))
    if k == 'freeze_grey':
        if 'ring' in g and not (inside(g['ring'], 3) and g['ring'][2] >= .03): fail('ring is [x, y, radius], each 0 to 1')
        if 'arrow' in g and not inside(g['arrow'], 2): fail('arrow is [x, y], each 0 to 1')
        if 'ring' in g and 'arrow' in g: fail('ring or arrow, one thing at a time')
    if 'color' in g and S.colour(V, g['color']) is None: fail('color is one of ' + ' '.join(V.COL) + ' or #rrggbb')
    if k == 'freeze_grey' and g.get('color', 'y') not in V.COL: fail('color of the pen is one of ' + ' '.join(V.COL))
    return o


# ---------- the rules of taste, for code that has none
RULES = {          # role of the line: (reactions, effects), the best first. effects with text: ("tier", "NOPE")
    'hook': (('shock', 'side_eye', 'mindblown'), ('punch', 'letters_shake', 'speedlines')),
    'question': (('think', 'side_eye'), ('spotlight',)),
    'mistake': (('facepalm', 'sweat', 'on_fire', 'cry'), ('freeze_grey', ('tier', 'NOPE'), 'alarm')),
    'danger': (('sweat', 'on_fire', 'shock'), ('alarm', 'freeze_grey')),
    'twist': (('mindblown', 'shock'), ('shockring', 'punch', 'crt')),
    'again': (('facepalm', 'side_eye'), ('rewind',)),
    'proof': ((), ('spotlight', 'freeze_grey', 'punch')),
    'result': (('thumbs_up', 'party', 'dance'), (('tier', 'W'), 'confetti', 'shockring')),
    'money': (('money_rain',), ('punch',)),
    'work': (('typing',), ('speedlines',)),
    'wait': (('loading', 'sleep'), ('crt',)),
    'joke': (('laugh', 'dance'), ('punch',)),
    'step': ((), ())}          # a line that explains a step stays clean: there the picture has to be read
NEVER = (          # pairs that may not be seen at the same time, with the reason
    ({'reaction', 'gif'}, {'reaction', 'gif'}, 'two figures at once: the eye does not know where to look'),
    (set(WHOLE) - {'confetti'}, set(WHOLE), 'two effects on the whole picture at once'),
    ({'letters_shake', 'tier', 'stamp', 'big'}, {'letters_shake', 'tier', 'stamp', 'big'}, 'two big words at once'),
    ({'freeze_grey'}, {'reaction', 'gif'}, 'the picture stands still for one thing, a dancing figure takes the look away'),
    ({'alarm', 'crt', 'rewind'}, {'letters_shake'}, 'everything trembles, the word cannot be read'),
    ({'punch', 'shockring', 'freeze_grey'}, {'point', 'ringmark', 'forbid'}, 'the picture moves, the mark does not: it slips off its thing'),
    ({'confetti'}, {'alarm', 'freeze_grey'}, 'a party and a problem'))
reactions_in = lambda sec: max(2, round(sec / 10)); effects_in = lambda sec: max(2, round(sec / 13))          # the most in a film of so many seconds: 4 and 3 in 40 s
BRIGHT = ('flash', 'died', 'freeze_grey', 'spotlight', 'crt', 'rewind', 'speedlines', 'confetti'); SHOT = ('impact', 'freeze', 'gray', 'spot', 'lines', 'confetti')


def suggest(role, used=(), nth=0):
    """{"reaction": name or None, "effect": name, (name, text) or None} for a line. used = names that were in the film already: nothing comes twice."""
    r, e = RULES.get(role, ((), ())); free = lambda L: [q for q in L if (q if isinstance(q, str) else q[0]) not in used and q not in used]; r, e = free(r), free(e); return dict(reaction=r[nth % len(r)] if r else None, effect=e[nth % len(e)] if e else None)


def film(V, P, O_, A, end):
    """What only shows over the whole film: too many, too close, the wrong pair, cuts under a frozen picture. Says nothing about films without the new kinds."""
    G = []; o = []
    for i, g in enumerate(P.get('graphics', [])):
        try: a, b = V.span(P, g, O_, end); G.append((a, b, g, f'graphic {i + 1}'))
        except (ValueError, KeyError, TypeError): pass
    mine = [q for q in G if q[2].get('kind') in KINDS + ('reaction', 'gif')]; add = lambda *q: o.append(q)
    if not mine: return o
    for a, b, g, n in mine:
        k = g['kind']; d = b - a
        if k in LONGEST and d > LONGEST[k] + .05: add('WARN', n, f'{k} for {d:.1f} s wears out. At most {LONGEST[k]:.1f} s')
        if k in ('reaction', 'gif') and not .7 <= d <= 3.5: add('WARN', n, f'{d:.1f} s: a figure needs 0.7 s to be read and is stale after 3.5 s')
        cut = [s['_t'] for s in A if a + .05 < s['_t'] < b - .02]
        if k == 'freeze_grey' and cut: add('FAIL', n, f'the cut at {cut[0]:.2f} s lies under the frozen picture. End freeze_grey before it')
        elif k in ('punch', 'spotlight') and cut: add('WARN', n, f'{k} runs over the cut at {cut[0]:.2f} s: its place belongs to the shot before')
    for i, (a, b, g, n) in enumerate(G):
        for c, d, h, m in G[i + 1:]:
            if min(b, d) - max(a, c) < .1 or not {g.get('kind'), h.get('kind')} & set(KINDS + ('reaction', 'gif')): continue
            why = next((w for x, y, w in NEVER if g.get('kind') in x and h.get('kind') in y or g.get('kind') in y and h.get('kind') in x), None)
            if why: add('WARN', n, f"{g['kind']} together with {h['kind']} ({m}): {why}")
    F = [q for q in mine if q[2]['kind'] in ('reaction', 'gif')]; E = [q for q in mine if q[2]['kind'] in KINDS]; old = sum(len(s[k]) if k in ('impact', 'confetti') else 1 for s in A for k in SHOT if s.get(k) is not None and s.get(k) is not False)
    if len(F) > reactions_in(end): add('WARN', 'reactions', f'{len(F)} in {end:.0f} s. {reactions_in(end)} are enough')
    if len(E) + old > effects_in(end): add('WARN', 'effects', f'{len(E) + old} in {end:.0f} s, with those of the shots. {effects_in(end)} are enough')
    seen = [str(q[2].get('name') or q[2].get('file')) for q in F]; [add('WARN', 'reactions', f'{x} comes {seen.count(x)} times. A joke works once') for x in dict.fromkeys(seen) if seen.count(x) > 1]
    T = sorted([a for a, b, g, _ in G if g.get('kind') in BRIGHT] + [s['_t'] for s in A for k in ('flash', 'zoom', 'burst', 'glitch') if s.get(k)] + [s['_t'] + h + d for s in A for h in s.get('impact', []) for d in (0, .3)] + [s['_t'] + s[k] for s in A for k in ('freeze', 'gray') if s.get(k) is not None] + [s['_t'] + s.get('spot_at', (0, 9))[0] for s in A if s.get('spot')] + [a + (i + .5) * (b - a) / n for a, b, g, _ in G if g.get('kind') == 'alarm' for n in [pulses(g, max(.1, b - a))] for i in range(n)])
    for i in range(len(T) - 3):
        if T[i + 3] - T[i] < 1: add('FAIL', 'flashes', f'more than three changes of light in the second from {T[i]:.2f} s'); break
    return o


if __name__ == '__main__':
    say = lambda L: ', '.join(q if isinstance(q, str) else ' '.join(q) for q in L) or 'none'
    print('\n'.join(f'{k:9} reaction: {say(r)} | effect: {say(e)}' for k, (r, e) in RULES.items())); print(f'in 40 s at most {reactions_in(40)} reactions and {effects_in(40)} effects'); [print('never:', ' '.join(sorted(a)), '+', ' '.join(sorted(b)), '=', w) for a, b, w in NEVER]
