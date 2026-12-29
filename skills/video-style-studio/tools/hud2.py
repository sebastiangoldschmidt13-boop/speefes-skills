"""More game HUD graphics: comments, crafting, tiers, a gauge for the whole film, places, ability titles, buttons that ask for a like. Own design, everything is drawn here. V is voice_cut.

comment_card   a viewer's comment. The name is never shown, there is only a soft bar
comment_wall   the first card, then 6 to 20 more until they cover the person, blown away by one hit
hud_craft      3 x 3 slots, an arrow, a result that flashes
hud_tier       a badge with a name, a value that counts up and the sum behind it
hud_gauge      hearts, percent of a world or "7 of 10", for the whole film
hud_place      3rd, 2nd, 1st place with their values
ability_title  "SKILL 1" and its name, changing cleanly
hud_ask        one to three buttons that are pressed while the voice asks: like, subscribe, follow, comment, share, save
Called like hud.py: draw, area, sounds, check, film, suggest, and span for the seconds. Plates, letters and icons are those of hud.py and stickers.py.
Every second in a plan may also be words that are said: "five hearts". They count from the start of the graphic, in hud_gauge from the start of the film.
Text is never cut off: it wraps, then gets smaller down to 34 px, and what does not fit then is a FAIL.
python hud2.py    when to take what.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os
import numpy as np, cv2
from PIL import Image, ImageDraw
import overlay as O, stickers as S, hud as H
from hud import INK, UPPER, SLOT, LINE, WHITE, SOFT, GREEN, PAD, LOW, WIDE, BAND, RIGHT, clamp, back, out, smooth, num, plain, mix, on, put, cut, burst, heart, contrast, leaving

KINDS = ('comment_card', 'comment_wall', 'hud_craft', 'hud_tier', 'hud_gauge', 'hud_place', 'ability_title', 'hud_ask')
PLACE = dict(comment_card=(.5, .3), comment_wall=(.45, .363), hud_craft=(.5, .3), hud_tier=(.5, .2), hud_gauge=(.07, .33), hud_place=(.5, .4), ability_title=(.5, .186), hud_ask=(.5, .53))
LEAST = dict(comment_card=1.4, comment_wall=2.6, hud_craft=1.8, hud_tier=1.4, hud_gauge=1.5, hud_place=2.2, ability_title=1.2, hud_ask=1.4)          # seconds, below that nobody can read it
LONGEST = dict(comment_card=7., comment_wall=8., hud_craft=6., hud_tier=12., hud_gauge=9e9, hud_place=7., ability_title=9e9, hud_ask=5.)
PAPER = (250, 247, 238); PEN = (22, 24, 36); MARK = (255, 222, 92); GOLD, SILVER, BRONZE = (255, 200, 56), (196, 208, 226), (226, 146, 86)
LADDER = ((214, 158, 104), (186, 196, 214), (255, 206, 66), (92, 226, 132), (84, 226, 240), (206, 142, 255), (255, 128, 128))          # tier 1 to 7
WALL = (28, 214, 944, 1166)          # x0 y0 x1 y1 that the wall of comments covers: under the chapter pill, over the captions, left of the buttons
FALL = .24; GONE = .42          # seconds a card of the wall falls, seconds the blow takes
MARGIN = 12


# ---------- letters
class Kit(H.Kit):
    """The kit of hud.py with letters that wrap and shrink and are never cut off. What stays too long lies in .cuts, and check makes a FAIL of it."""
    def __init__(s, *q): super().__init__(*q); s.ways = {}
    def wide(s, t, h): return s.V.letters(t, h, WHITE, s.font).shape[1]
    def gap(s, h): return round(h * .3)          # between two words. Their pictures already bring the width of the dark edge
    def row(s, ws, h): return sum(s.wide(w, h) for w in ws) + s.gap(h) * (len(ws) - 1)
    def wrap(s, ws, h, room):
        """Words in as few lines as possible, those of about the same length. None: one word alone is too wide."""
        if max(s.wide(w, h) for w in ws) > room: return None
        def fill(room):
            L = [[]]
            for w in ws:
                if L[-1] and s.row(L[-1] + [w], h) > room: L.append([])
                L[-1].append(w)
            return L
        L = fill(room); lo = max(s.wide(w, h) for w in ws)
        for k in np.linspace(lo, room, 9):
            q = fill(k)
            if len(q) <= len(L): return q
        return L
    def fit(s, t, h, room, rows=1, least=LOW):
        """([[word, ...], ...], height of a capital letter)."""
        ws = str(t).split() or ['']; h = max(least, round(h * s.z))
        while True:
            L = s.wrap(ws, h, room)
            if L and len(L) <= rows: return L, h
            if h == least: s.cuts.append(str(t))
            if h <= 8: return L or [ws], h
            h = max(least, h - 2) if h > least else h - 2
    def word(s, t, h, col=WHITE, rim=None):
        """(picture, y of the middle of a capital letter in it) at just this height. With rim: letters in col with an edge in the colour rim, for a light card."""
        key = (t, h, col, rim)
        if key not in s.words:
            q = s.V.letters(t, h, WHITE if rim else tuple(col), s.font)
            if rim: a = np.clip((q[..., :3].min(2).astype(np.float32) - 30) / 222, 0, 1) * (q[..., 3] / 255.); r = max(1, round(h * .06)); e = cv2.GaussianBlur(cv2.dilate(a, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))), (0, 0), .6); al = a + e * (1 - a); q = np.dstack([(np.array(col, np.float32) * a[..., None] + np.array(rim, np.float32) * (e * (1 - a))[..., None]), al * 255]).round().astype(np.uint8)
            else: q = O.premult(q)
            y = np.nonzero(s.V.letters('H', h, WHITE, s.font)[..., :3].min(2).max(1) > 200)[0]; s.words[key] = q, (y[0] + y[-1] + 1) / 2
        return s.words[key]
    def text(s, t, h, col=WHITE, wide=9999., rim=None, least=LOW):
        """One line as (picture, middle), smaller when it is too wide."""
        t = str(t); h = max(least, round(h * s.z))
        while s.wide(t, h) > wide:
            if h == least: s.cuts.append(t)
            if h <= 8: break
            h = max(least, h - 2) if h > least else h - 2
        return s.word(t, h, col, rim)
    def lines(s, o, L, h, x, y, col=WHITE, rim=None, side='l', step=1.5, room=0):
        """Wrapped lines onto o, y is the middle of the first. Gives [(x, y, width, word)] of every word."""
        R = []
        for i, ws in enumerate(L):
            p = x + (0 if side == 'l' else (room - s.row(ws, h)) / 2)
            for w in ws: q = s.wide(w, h); o is not None and s.say(o, s.word(w, h, col, rim), p, y + i * step * h); R.append((p, y + i * step * h, q, w)); p += q + s.gap(h)
        return R

    def advance(s, c, h):
        """How far one sign moves on. All digits get the way of the widest one: a running number never jumps."""
        k = 'digit' if c.isdigit() else c
        if (k, h) not in s.ways: s.ways[k, h] = max(s.wide(q * 2, h) - s.wide(q, h) for q in (map(str, range(10)) if k == 'digit' else [c]))
        return s.ways[k, h]
    def rest(s, h): return s.wide('0', h) - s.wide('00', h) + s.wide('0', h)          # the dark edge on both ends together
    def long(s, t, h): return sum(s.advance(c, h) for c in t) + s.rest(h)
    def number(s, o, t, h, x, y, col=WHITE, field=None, rim=None, al=1.):
        """A number in equal cells, its last digit at the right end of the field, which begins at x."""
        p = x + (s.long(field, h) - s.long(t, h) if field else 0)
        for c in t:
            a = s.advance(c, h)
            if c != ' ': q = s.word(c, h, col, rim); s.say(o, q, p + (a + s.rest(h) - q[0].shape[1]) / 2, y, 'l', al)
            p += a
    def number_fits(s, t, h, room):
        h = max(LOW, round(h * s.z))
        while s.long(t, h) > room and h > LOW: h = max(LOW, h - 2)
        if s.long(t, h) > room: s.cuts.append(t)
        return h

    def slab(s, w, h, line=LINE, r=28, low=10):
        """The dark plate of hud.py standing on a thick lower edge."""
        o = s.plate(w, h, mix(line, INK, .45), r); q = s.V.box(w, h - low, INK, line, s.rad(min(r, h // 2)), 4, 255); m = (q[..., :3] == INK).all(2); m[(h - low) // 2:] = False; q[m, :3] = UPPER; on(o, O.premult(q), PAD, PAD); return o
    def tile(s, d, fill, line, e=4, r=.2): return O.premult(s.V.box(d, d, fill, line, s.rad(round(d * r)), e, 255))


def pil(w, h, f, k=3):
    """A small drawing, made k times as big: f(pen, k). Premultiplied."""
    im = Image.new('RGBA', (round(w * k), round(h * k)), (0, 0, 0, 0)); f(ImageDraw.Draw(im), k); return O.premult(np.array(im.resize((round(w), round(h)), Image.LANCZOS)))
def grey_of(q, k=.8): c = q[..., :3].astype(np.float32); g = c @ np.array([.3, .59, .11], np.float32); o = q.copy(); o[..., :3] = np.minimum(q[..., 3:], c * (1 - k) + g[..., None] * k * .7).astype(np.uint8); return o
def lit(q, k): o = q.copy(); o[..., :3] = cv2.addWeighted(q[..., :3], 1 - k, cv2.merge([q[..., 3]] * 3), k, 0); return o          # nearer to white, the edge stays
def shine(q, p, wide=.12, k=.5):
    """A slanted band of light over a picture, p from 0 to 1 is its way across."""
    if not 0 < p < 1: return q
    h, w = q.shape[:2]; x = np.arange(w)[None] / w + np.arange(h)[:, None] / h * .35; b = np.clip(1 - np.abs(x - (-.2 + 1.75 * p)) / wide, 0, 1).astype(np.float32) * k; o = q.astype(np.float32); o[..., :3] += (o[..., 3:] - o[..., :3]) * b[..., None]; return o.round().astype(np.uint8)
def rays(r, n, col, turn, al=.34):
    """Beams of light round a point, soft to the outside."""
    k = 2; m = np.zeros((2 * r // k, 2 * r // k), np.uint8); c = r / k
    for i in range(n): a = 2 * math.pi * i / n + turn; cv2.fillPoly(m, [np.round(np.array([(c, c), *[(c + math.cos(a + d) * c * 1.1, c + math.sin(a + d) * c * 1.1) for d in (-1.2 / n, 1.2 / n)]]) * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
    y, x = np.ogrid[:2 * r // k, :2 * r // k]; f = np.clip(1 - np.hypot(x - c, y - c) / c, 0, 1) ** .8 * al; a = cv2.resize((m * f).astype(np.uint8), (2 * r, 2 * r), interpolation=cv2.INTER_LINEAR); return np.dstack([cv2.multiply(a, np.full_like(a, v), scale=1 / 255) for v in col] + [a])


# ---------- the seconds of a plan. Each may be words that are said, span finds them
def raw(g):
    """All seconds of a graphic as they stand in the plan, in one fixed order."""
    k = g['kind']
    if k == 'comment_card': return list(g.get('words') or [])
    if k == 'comment_wall': return [g['hit']] if 'hit' in g else []
    if k in ('hud_craft', 'hud_place'): return list(g.get('hits') or [])
    if k == 'hud_ask': return list(g.get('press') or [])
    return [q[0] for q in g.get({'hud_tier': 'steps', 'hud_gauge': 'values', 'ability_title': 'items'}[k]) or []]
def seconds(g):
    if '_t' in g: return list(g['_t'])
    R = raw(g); w = next((q for q in R if not num(q)), None)
    if w is not None: raise ValueError(f'"{w}" are words: only voice_cut.span finds their second')
    a = g['at'] if g['kind'] == 'hud_gauge' and num(g.get('at')) else 0.; return [float(q) - a for q in R]
def span(V, P, g, O_, end):
    """From when to when, asked by voice_cut.span. What is wrong with a plan comes back as a ValueError in words."""
    if 'at' not in g and g['kind'] != 'hud_gauge': raise ValueError(f'{g["kind"]} needs "at": a second of the film or words that are said')
    try: return find(V, P, g, O_, end)
    except (KeyError, TypeError, IndexError, AttributeError): g.pop('_t', None); raise ValueError(f'the seconds of {g["kind"]} cannot be read: they are numbers or words that are said. Its fields are in cut-format.md') from None
def find(V, P, g, O_, end):
    """Words in the plan become seconds here. hud_gauge without "at" and "dur" stands through the whole film."""
    k = g['kind']; whole = k == 'hud_gauge'; a = max(0., V.moment(P, g['at'], O_) - .06) if 'at' in g or not whole else 0.; b = V.moment(P, g['until'], O_) - .05 if 'until' in g else a + g['dur'] if 'dur' in g else end if whole else a + 3.; b = min(b, end); g.pop('_t', None); R = raw(g)
    if k == 'comment_wall' and 'hit' in g and 'dur' not in g and 'until' not in g: b = min(end, (V.moment(P, g['hit'], O_) - .04 if isinstance(g['hit'], str) else a + float(g['hit'])) + GONE)          # it ends with the blow
    if k == 'comment_card' and g.get('spoken'):
        A = [V.norm(w[0]) for w in O_]; ws = [V.norm(w) for w in str(g['text']).split()]; i = next((i for i, w in enumerate(O_) if w[1] >= a - .3), len(O_)); T = []
        for w in ws:          # one after the other in what is said from here on. A word that nobody says comes with the one before
            j = next((j for j in range(i, min(len(A), i + 4)) if A[j] == w), None) if w else None
            if j is not None: T.append(max(0., O_[j][1] - a - .04)); i = j + 1
            else: T.append(T[-1] if T else 0.)
        if len(set(T)) < max(2, len(ws) * .5): raise ValueError(f'"{g["text"]}" is not said here: "spoken" needs the words in a line from {a:.1f} s on')
        g['_t'] = T
    elif R: g['_t'] = [max(0., (V.moment(P, q, O_) - .04 if isinstance(q, str) else float(q) + (0. if whole else a)) - a) for q in R]
    return a, b


# ---------- a comment
FACES = (((94, 176, 255), (255, 214, 170), (92, 58, 40)), ((255, 168, 92), (236, 188, 146), (38, 34, 46)), ((132, 214, 128), (150, 104, 74), (30, 26, 30)), ((196, 150, 255), (255, 224, 190), (222, 92, 70)), ((255, 136, 152), (204, 150, 112), (250, 206, 96)), ((98, 214, 214), (120, 196, 110), (48, 104, 62)))
@functools.lru_cache(64)
def avatar(d, seed, shut=False):
    """A round picture of a block head: nobody's face."""
    ground, skin, hair = FACES[seed % len(FACES)]; way = seed % 5
    def f(p, k):
        z = d * k / 100; r = lambda x0, y0, x1, y1, q, c: p.rounded_rectangle((x0 * z, y0 * z, x1 * z, y1 * z), q * z, c); p.ellipse((0, 0, 100 * z, 100 * z), (*INK, 255)); p.ellipse((5 * z, 5 * z, 95 * z, 95 * z), (*ground, 255))
        r(24, 74, 76, 112, 10, (*mix(ground, INK, .55), 255)); r(29, 27, 71, 77, 9, (*INK, 255)); r(32, 30, 68, 74, 7, (*skin, 255))
        if way == 0: r(29, 22, 71, 42, 8, (*hair, 255)); r(29, 30, 38, 54, 3, (*hair, 255))
        elif way == 1: r(27, 20, 73, 40, 9, (*hair, 255)); r(20, 36, 60, 43, 3, (*mix(hair, WHITE, .3), 255))
        elif way == 2: [r(30 + 10 * i, 17 + 3 * (i % 2), 42 + 10 * i, 40, 5, (*hair, 255)) for i in range(3)]
        elif way == 3: r(26, 20, 74, 40, 10, (*hair, 255)); r(26, 30, 36, 76, 4, (*hair, 255)); r(64, 30, 74, 76, 4, (*hair, 255))
        else: r(29, 24, 71, 38, 6, (*hair, 255)); r(44, 14, 56, 30, 5, (*hair, 255))
        for x in (42, 58): r(x - 3.5, 50, x + 3.5, 53 if shut else 60, 2, (*PEN, 255))
        p.arc((41 * z, 54 * z, 59 * z, 69 * z), 20, 160, (*PEN, 255), max(1, round(3 * z)))
    q = pil(d, d, f, 4); y, x = np.ogrid[:d, :d]; m = np.clip(d / 2 - np.hypot(x - d / 2 + .5, y - d / 2 + .5) + .5, 0, 1)[..., None]; q = (q * m).astype(np.uint8); q.setflags(write=False); return q


def sheet(K, w, h, dark, acc, band=0, tail=False, r=30, low=12):
    """The card itself with its shadow: dark edge, body, a tinted head, a coloured lower edge, for the first card a tip that points down."""
    r = K.rad(r); body = (32, 37, 56) if dark else PAPER; head = (46, 53, 78) if dark else mix(body, acc, .3); t = 34 if tail else 0; e = 6
    def f(p, k):
        z = lambda *q: tuple(v * k for v in q)
        if tail: p.polygon([z(74, h - 12), z(150, h - 12), z(84, h + t)], (*INK, 255))
        p.rounded_rectangle(z(0, 0, w - 1, h - 1), r * k, (*INK, 255)); p.rounded_rectangle(z(e, e, w - 1 - e, h - 1 - e), max(0, r - e) * k, (*mix(acc, INK, .12), 255))
        if tail: p.polygon([z(86, h - 14), z(136, h - 14), z(91, h + t - 14)], (*mix(acc, INK, .12), 255))
        p.rounded_rectangle(z(e, e, w - 1 - e, h - 1 - e - low), max(0, r - e) * k, (*body, 255))
        if band: p.rounded_rectangle(z(e, e, w - 1 - e, e + band), max(0, r - e) * k, (*head, 255)); p.rectangle(z(e, e + band * .5, w - 1 - e, e + band), (*head, 255))
    q = pil(w, h + t, f, 2); a = q[..., 3:]; s = np.where(a > 0, np.minimum(255, q[..., :3].astype(np.uint16) * 255 // np.maximum(a, 1)), 0).astype(np.uint8); return O.premult(O.shadow(np.dstack([s, a]), PAD))
def bar(w, h, col, k=1.):
    """Where a name would stand: a soft bar, never letters."""
    o = np.zeros((round(h), round(w)), np.float32); cv2.rectangle(o, (round(h * .5), round(h * .3)), (round(w - h * .5), round(h * .7)), 1., -1); o = cv2.GaussianBlur(cv2.GaussianBlur(o, (0, 0), h * .15), (0, 0), h * .06); a = np.clip(o * 1.15, 0, 1) * k * 255; return np.dstack([a * (v / 255) for v in col] + [a]).round().astype(np.uint8)
def say_time(K): L = seconds(K.g); return L if L else None
def reply_sign(n, col): return pil(n, n, lambda p, k: (p.line([(v * n * k / 100) for v in (24, 12, 24, 44, 28, 54, 38, 58, 70, 58)], (*col, 255), round(n * k * .13), 'curve'), p.polygon([(v * n * k / 100) for v in (62, 34, 94, 58, 62, 82)], (*col, 255))), 4)


def comment_card(K):
    g = K.g; dark = g.get('look', 'paper') == 'dark'; acc = K.col('a'); z = K.z; seed = int(g.get('seed', 0)); pad = round(34 * z); d = round(92 * z); band = d + round(26 * z); ink, rim = (WHITE, None) if dark else (PEN, WHITE); top = round(1120 * .2)
    L, h = K.fit(g['text'], 56, WIDE - 2 * pad, 5); reply = K.text(g.get('reply', 'My answer'), 40, SOFT if dark else (74, 82, 108), WIDE - 2 * pad - round(300 * z), rim); likes = g.get('likes'); n = plain(likes) if likes is not None else ''; more = plain(likes + 1) if likes is not None else ''; hs = round(54 * z); nh = max(LOW, round(40 * z)); nw = K.long(more, nh) if n else 0
    foot = round(84 * max(.8, z)); w = min(WIDE, max(round(600 * z), max(K.row(q, h) for q in L) + 2 * pad, reply[0].shape[1] + hs * 2 + nw + 2 * pad + 60)); step = 1.52; bh = round(len(L) * step * h + .78 * h); H0 = 6 + band + bh + foot + 14; base = sheet(K, w, H0, dark, acc, band, True)
    K.on(base, avatar(d, seed), pad - 6, 6 + (band - d) / 2); bw = round((250 + 37 * (seed * 7 % 5)) * z); K.on(base, bar(bw, 60 * z, mix(acc, INK, .3) if not dark else (128, 140, 176), .62), pad + d + 4, 6 + band * .34 - 30 * z); K.on(base, bar(bw * .55, 44 * z, mix(acc, INK, .3) if not dark else (128, 140, 176), .34), pad + d + 4, 6 + band * .7 - 22 * z)
    y0 = 6 + band + .52 * h + .5 * step * h; words = K.lines(None, L, h, pad, y0); fy = H0 - 14 - foot * .5; yl = round(H0 - 14 - foot); cv2.line(base, (PAD + pad, PAD + yl), (PAD + w - pad, PAD + yl), (*mix(PAPER, INK, .16), 255) if not dark else (*LINE, 255), 3)
    K.on(base, reply_sign(round(50 * z), mix(acc, INK, .35) if not dark else acc), pad, fy - 27 * z); K.say(base, reply, pad + 60 * z, fy); hx = w - pad - nw - (10 if n else 0) - hs / 2; red = (242, 58, 78); full, empty = (cut([heart(hs * .4)], c, 4, 3, shade=c == red)[0] for c in (red, SLOT if dark else (214, 210, 204)))
    T = say_time(K); beat = (max(T) + .3 if T else K.live * .42) if K.sec > 1 else 9.; blink = avatar(d, seed, True)
    if T is None: K.lines(base, L, h, pad, y0, ink, rim)
    def live(o, u):
        if T is not None:
            if u < T[0]:          # somebody is typing
                for i in range(3): cv2.circle(o, (round(PAD + pad + (.45 + .8 * i) * h), round(PAD + y0 - .22 * h * max(0., math.sin(9 * u - .9 * i)))), round(.21 * h), (*(SOFT if dark else (112, 120, 146)), 255), -1, cv2.LINE_AA)
            now = max((i for i, t in enumerate(T) if u >= t), default=-1)
            if now >= 0 and u - T[now] < .55 and not dark: x, y, q, _ = words[now]; m = h * .2; e = out((u - T[now]) * K.fps / 3 + .34); cv2.rectangle(o, (round(PAD + x - m * .3), round(PAD + y - h * .78)), (round(PAD + x + m * .3 + q * e), round(PAD + y + h * .8)), (*MARK, 255), -1, cv2.LINE_AA)
            for i, ((x, y, q, t), s) in enumerate(zip(words, T)):
                if u >= s: K.say(o, K.word(t, h, K.V.COL['y'] if dark and i == now and u - s < .55 else ink, rim), x + q / 2, y, 'c', 1., .7 + .3 * K.pop(u - s, 2.4))
        v = u - beat; (u % 1.9) > 1.8 and K.on(o, blink, pad - 6, 6 + (band - d) / 2); k = K.bump(v, .5) if v >= 0 else 1.; K.mid(o, full if v >= 0 else empty, hx, fy, k * (1 + .06 * max(0., math.sin(2 * math.pi * 1.2 * v)) * (v > .5)))
        n and K.number(o, more if v >= 0 else n, nh, w - pad - nw, fy, ink, more, rim)
    return w, H0, base, live


# ---------- the wall of comments
def mini(K, L, h, w, H0, dark, acc, seed):
    """A smaller card: head with the round picture and the soft bar, then the words. The letters are as big as they are, nothing is scaled."""
    d = round(54); band = 66; o = sheet(K, w, H0, dark, acc, band, False, 22, 10); K.on(o, avatar(d, seed), 14, 12); c = mix(acc, INK, .3) if not dark else (128, 140, 176); K.on(o, bar(w * (.34 + .06 * (seed * 3 % 4)), 50, c, .6), 14 + d + 4, 14); hs = cut([heart(17)], (242, 58, 78), 4, 3)[0]; K.on(o, hs, w - 20 - hs.shape[1], 39 - hs.shape[0] / 2)
    y = 6 + band + (H0 - 16 - band) / 2 - (len(L) - 1) * .72 * h; K.lines(o, L, h, 16, y, WHITE if dark else PEN, None if dark else WHITE, 'c', 1.44, w - 32); return o
def heap(K):
    """Where every card of the wall lies: [(lines, letter height, x, y, height, column, layer)], from the bottom up, two columns, a new layer when both are full."""
    x0, y0, x1, y1 = WALL; items = K.g['items']; cw = (x1 - x0 + 14) // 2; room = cw - 40; high = lambda n, h: 6 + 66 + round(n * 1.44 * h + .66 * h) + 16; full = y1 - y0
    for h in range(58, LOW - 1, -2):
        F = [K.wrap(str(t).split(), h, room) for t in items]
        if h > LOW and any(f is None or len(f) > 4 for f in F): continue
        for i, f in enumerate(F):
            if f is None or len(f) > 4: K.cuts.append(str(items[i])); F[i] = f[:4] if f else [[str(items[i])[:6]]]
        Q = []; y = [0, 0]; layer = 0
        for i, f in enumerate(F):
            H0 = high(len(f), h); c = 0 if y[0] <= y[1] else 1
            if y[c] + H0 > full + 26: c = 1 - c
            if y[c] + H0 > full + 26: layer += 1; y = [0, 0]; c = layer % 2
            Q.append([f, h, c, layer, H0]); y[c] += H0 - 8
        if layer == 0 or h == LOW: break
    o = []
    for n in range(layer + 1):          # each full column is stretched so that it reaches from the bottom to the top
        for c in (0, 1):
            C = [q for q in Q if q[2] == c and q[3] == n]; rest = full - sum(q[4] - 8 for q in C) - 8
            if C and (n < layer or n == 0 or rest < .3 * full):
                for i, q in enumerate(C): q[4] += round(rest / len(C))
    for n in range(layer + 1):
        y = [y1, y1]
        for q in (q for q in Q if q[3] == n): f, h, c, _, H0 = q; q.append(y[c] - H0); y[c] -= H0 - 8
    return [(f, h, x0 + c * (x1 - x0 - cw), y, H0, cw, n) for f, h, c, n, H0, y in Q]
def wall_times(g, sec):
    """(second the pile starts, seconds between two cards, second of the blow)."""
    T = seconds(g); hit = T[0] if T else sec - GONE; n = len(g['items']); wait = g.get('wait', min(1.2, hit * .34)); return wait, g.get('every', min(.3, max(0., hit - .35 - FALL - wait) / max(1, n - 1))), hit
def comment_wall(V, P, im, g, u, sec, c, font):
    if 'k' not in c:
        K = c['k'] = Kit(V, P, {**{k: v for k, v in g.items() if k not in ('hit', '_t', 'size')}, 'kind': 'comment_card', 'words': None}, font, sec); K.g['reply'] = g.get('reply', 'My answer'); c['first'] = make_kit(K, comment_card); R = np.random.default_rng([5, len(g['items'])]); cols = [K.col('a'), *(V.COL[q] for q in 'yogp')]; Q = []; K2 = Kit(V, P, g, font, sec); K2.words = K.words
        for i, (f, h, x, y, H0, w, n) in enumerate(heap(K2)):
            a = float(R.uniform(-2.2, 2.2)); q = mini(K2, f, h, w, H0, i % 5 == 3 or g.get('look') == 'dark', cols[i % 5], i + 1); W, T = q.shape[1] + 20, q.shape[0] + 20; m = cv2.getRotationMatrix2D((q.shape[1] / 2, q.shape[0] / 2), a, 1.); m[:, 2] += 10; q = cv2.warpAffine(q, m, (W, T), flags=cv2.INTER_CUBIC); q[..., :3] = np.minimum(q[..., :3], q[..., 3:]); Q.append((q, x + w / 2 + float(R.uniform(-5, 5)), y + H0 / 2 + float(R.uniform(-3, 3)), a))
        c['cards'] = Q; c['star'] = [cut([burst(r, 14, .66, .1)], q, 9, 8, False)[0] for r, q in ((330, (255, 158, 54)), (210, (255, 232, 130)))]; c['ray'] = rays(520, 13, (255, 244, 200), .1, .8); c['rnd'] = R.uniform(-1, 1, (len(Q) + 1, 3))
    K, (w, h, base, live, x, y), Q = c['k'], c['first'], c['cards']; wait, every, hit = wall_times(g, sec); v = u - hit; Hh, Ww = base.shape[:2]; f = u * K.fps
    if v < 0:
        down = sum(u >= wait + i * every + FALL for i in range(len(Q)))
        if down < len(Q) or 'pile' not in c or c['pile'][0] != down:
            k, o = c.get('pile', (99, None))
            if k > down: k, o = 0, np.zeros((V.H_, V.W, 4), np.uint8)
            if k != down:
                for q, qx, qy, _ in Q[k:down]: on(o, q, qx - q.shape[1] / 2, qy - q.shape[0] / 2)
                c['pile'] = (down, o)
            elif 'pile' not in c or c['pile'][0] != down: c['pile'] = (down, o)
        j = u - wait - (down - 1) * every - FALL if down else 9.; jolt = 7 * math.exp(-14 * j) * math.cos(34 * j) if j < .3 else 0.
        if u < wait + len(Q) * every + 2 * FALL:          # the first card is still to be seen
            b = base.copy(); live(b, min(u, wait + FALL)); e = 1 - back((f + 1) / (K.n + 2), 1.2); put(im, b, [(x, y - (y + h) * e + jolt, 1., -7 * e)]) if e else on(im, b, x - Ww / 2, y - Hh / 2 + jolt)
        o = c['pile'][1]; y0 = max(0, round(min([qy - q.shape[0] / 2 for q, _, qy, _ in Q[:down]] or [0]))); down and on(im, o[y0:WALL[3] + 60], 0, y0 + jolt)
        for i in range(down, len(Q)):
            t = u - wait - i * every
            if t < 0: break
            k = clamp((t * K.fps + 1) / (FALL * K.fps)); q, qx, qy, _ = Q[i]; e = 1 - k * k; put(im, q, [(qx, qy - 250 * e, 1 + .06 * e, 6 * c['rnd'][i][0] * e)], min(1., (t * K.fps + 1.4) / 2))
        return
    k = clamp((v * K.fps + .3) / (GONE * K.fps)); cx, cy = (WALL[0] + WALL[2]) / 2, y + 60; e = out(k) * .55 + k * .45; al = 1 - clamp((k - .55) / .45) ** 1.5          # the blow
    for i, (q, qx, qy, _) in enumerate([(base, x, y, 0.), *Q]):
        if i == 0:
            if k < .2: continue
            q = c.setdefault('stood', shown(base, live, wait + FALL))
        r = c['rnd'][i]; dx, dy = qx - cx, qy - cy; n = math.hypot(dx, dy) + 80; far = 1500 * e * (.8 + .3 * abs(r[1])); put(im, q, [(qx + (dx / n + .25 * r[2]) * far, qy + (dy / n - .12) * far, 1 + .5 * e, r[0] * 160 * e)], al)
    s = back(clamp((v * K.fps + 1) / 4), 2.2); on(im, c['ray'], cx - 520, cy - 520, 1 - clamp((k - .3) / .5)); [put(im, q, [(cx, cy, s * (1 + .3 * k), (-14 if j else 10) + 30 * k)], 1 - clamp((k - .2) / .4)) for j, q in enumerate(c['star'])]
def shown(base, live, u): o = base.copy(); live(o, u); return o


# ---------- crafting
@functools.lru_cache(64)
def picture(f, n):
    """A small picture of the film maker. Few pixels stay square."""
    im = Image.open(f).convert('RGBA'); k = n / max(im.size); w, h = max(1, round(im.width * k)), max(1, round(im.height * k)); im = im.resize((w, h), Image.NEAREST if max(im.size) <= 64 else Image.LANCZOS); o = Image.new('RGBA', (n, n), (0, 0, 0, 0)); o.paste(im, ((n - w) // 2, (n - h) // 2)); return O.premult(np.array(o))
def is_file(t): return isinstance(t, str) and os.path.splitext(t)[1].lower() in ('.png', '.webp', '.jpg', '.jpeg')
def thing(K, t, n): return picture(K.V.rel(K.P, t) if '_dir' in K.P or os.path.isabs(t) else t, round(n)) if is_file(t) else K.icon(t, n)
def craft_times(g, sec):
    """[second of each filled slot], second of the result."""
    n = sum(t is not None for t in g['items']); T = seconds(g)
    if T: return T[:n], T[-1]
    t = min(.25, sec * .1); e = min(.22, sec * .42 / max(1, n)); return [t + i * e for i in range(n)], t + n * e + min(.35, sec * .12)
def hud_craft(K):
    g = K.g; z = K.z; items = (list(g['items']) + [None] * 9)[:9]; T, tr = craft_times(g, K.sec); col = K.col('y'); d = round(116 * z); s = d + round(12 * z); p = round(30 * z); grid = 3 * s - round(12 * z); arrow = round(118 * z); big = round(196 * z); w = p * 2 + grid + arrow + big + round(24 * z); lab = K.text(str(g.get('title', 'Recipe')).upper(), 44, col, w - 2 * p); head = round(88 * max(.8, z)); name, nh = K.fit(g['text'], 44, big + round(76 * z), 2) if g.get('text') else ([], 0); h = head + grid + p + 10; base = K.slab(w, h, LINE, 34)
    K.say(base, lab, p, head * .56); cv2.line(base, (round(PAD + p + lab[0].shape[1] + 14), round(PAD + head * .56)), (PAD + w - p, round(PAD + head * .56)), (*LINE, 255), 4, cv2.LINE_AA)
    def well(n, line=LINE, e=4): q = K.tile(n, (22, 25, 40), line, e); r = K.rad(round(n * .15)); i = K.V.box(n - 2 * e - 4, n - 2 * e - 10, SLOT, None, r, 0, 255); on(q, O.premult(i), e + 2, e + 8); return q          # a slot sunk into the plate
    W1, W2 = well(d), well(big, mix(col, INK, .25), 7); W3 = well(d, col, 5); xs = [p + i * s + d / 2 for i in range(3)]; ys = [head + i * s + d / 2 for i in range(3)]; bx = p + grid + arrow + round(12 * z) + big / 2; by = head + (grid / 2 if not name else big / 2 + round(8 * z)); ax = p + grid + round(6 * z) + arrow / 2; fill = [i for i, t in enumerate(items) if t is not None]
    [K.mid(base, W1, xs[i % 3], ys[i // 3]) for i in range(9)]; a = np.array([(-46, -13), (4, -13), (4, -36), (46, 0), (4, 36), (4, 13), (-46, 13)]) * z; A0, A1 = cut([a], SLOT, 5, 0, False)[0], cut([a], col, 5, 0)[0]; K.mid(base, A0, ax, by); K.mid(base, W2, bx, by); I = [thing(K, items[i], d * .88) for i in fill]; res = thing(K, g['result'], big * .76); q0 = grey_of(res, .9); n = g.get('count', 1); nt = K.text(f'x{n}', 52, WHITE) if n > 1 else None; chip = O.premult(K.V.box(nt[0].shape[1] + 12, round(max(58, 72 * z)), UPPER, mix(col, INK, .25), K.rad(16), 4, 255)) if nt else None          # the number stands on its own small plate

    done = K.lines(None, name, nh, bx - (big + 76 * z) / 2, (by + big / 2 + (head + grid)) / 2 - (len(name) - 1) * .66 * nh + 4, col, None, 'c', 1.32, big + 76 * z) if name else []; ring = cut([burst(big * .66, 12, .8)], WHITE, 1, 0, False)[0]; ray = [rays(round(big * .46), 9, col, i * math.pi * 2 / 9 / 12, .5) for i in range(12)]; inner = K.rad(round(big * .15)); mask = np.array(K.V.box(big, big, WHITE, None, inner, 0, 255))[..., 3]; ray = [np.array(q) for q in ray]
    def live(o, u):
        v = u - tr
        for x, y, q, t in done: K.say(o, K.word(t, nh, SOFT if v < 0 else col), x, y)
        for j, (i, t) in enumerate(zip(fill, T)):
            if u < t: continue
            q = u - t; x, y = xs[i % 3], ys[i // 3]; q < .16 and K.mid(o, W3, x, y); K.mid(o, I[j], x, y - 46 * z * (1 - out((q * K.fps + 1) / 4)) + (3 * math.sin(4.2 * v + i) if v > .4 else 0), max(.05, K.pop(q, 3.)))
        k = clamp((u - (T[-1] if T else 0) - .05) / max(.05, tr - (T[-1] if T else 0) - .05)); m = round(A1.shape[1] * smooth(k)); m and K.on(o, A1[:, :m], ax - A1.shape[1] / 2, by - A1.shape[0] / 2)
        if v < 0: K.mid(o, q0, bx, by, .9, .38); return None
        if v < .1: K.mid(o, ring, bx, by, .7 + 3 * v, .95)
        else: K.mid(o, ray[int((v - .1) * 9) % 12], bx, by)
        K.mid(o, lit(res, .85) if v < .07 else shine(res, (v % 1.6 - .5) / .5), bx, by + 5 * math.sin(3.4 * v) * clamp(v / .4), max(.05, (.6 + .4 * K.pop(v, 3.4)) * 1.06))
        if nt: k = max(.05, K.pop(v - .08, 3.)); x = bx + big / 2 - chip.shape[1] / 2 + 12 * z; y = by + big / 2 - 22 * z; K.mid(o, chip, x, y, k); K.say(o, nt, x, y, 'c', 1., k)
        return 0, 0, 1 + .05 * math.exp(-9 * v) * math.sin(26 * v)
    return w, h, base, live


# ---------- tiers
def tier_steps(g, sec):
    """[(second, name, value, sum)]. Without "steps" there is one, made of name, to and sum."""
    if g.get('steps'): return [(t, str(q[1]), q[2], str(q[3]) if len(q) > 3 and q[3] else '') for t, q in zip(seconds(g), g['steps'])]
    return [(0., str(g['name']), g['to'], str(g.get('sum', '')))]
def tier_run(g, sec):
    """[(second a value starts to run, seconds it takes)]."""
    Q = tier_steps(g, sec); return [(t + .12, min(g.get('take', .7), max(.1, ((Q[i + 1][0] if i + 1 < len(Q) else sec - .4) - t - .2)))) for i, (t, *_) in enumerate(Q)]
def tidy(t): return ' '.join('\u00d7' if w in ('x', 'X', '*') else w for w in t.split())
def shield(r): return [(-.86 * r, -.72 * r), (0, -r), (.86 * r, -.72 * r), (.86 * r, .18 * r), (.5 * r, .7 * r), (0, 1.02 * r), (-.5 * r, .7 * r), (-.86 * r, .18 * r)]
def hud_tier(K):
    g = K.g; z = K.z; Q = tier_steps(g, K.sec); R = tier_run(g, K.sec); n0 = int(g.get('number', 1)); digits = int(g.get('digits', 0)); start = g.get('from', 0); d = round(196 * z); p = round(28 * z); room = WIDE - d - 3 * p; col = [S.colour(K.V, g['color']) if g.get('color') is not None else LADDER[(n0 - 1 + i) % 7] for i in range(len(Q))]; F = [plain(q[2], digits) for q in Q]
    vh = min(K.number_fits(f, 112, room) for f in F); N = [K.text(q[1].upper(), 58, col[i], room) for i, q in enumerate(Q)]; U = [K.text(tidy(q[3]) if K.font else q[3], 44, SOFT, room - (40 * z * len(Q) + 24 if len(Q) > 1 else 0)) if q[3] else None for q in Q]; low = any(U) or len(Q) > 1; pips = len(Q) * round(40 * z) if len(Q) > 1 else 0
    inner = max(max(K.long(f, vh) for f in F), max(q[0].shape[1] for q in N), max(u[0].shape[1] if u else 0 for u in U) + (pips + 24 if pips else 0), round(300 * z)); w = d + 3 * p + inner; r1 = round(82 * max(.7, z)); r2 = round(vh * 1.42); r3 = round(72 * max(.7, z)) if low else 0; h = p + r1 + r2 + r3 + p // 2 + 10; plates = [K.slab(w, h, mix(c, INK, .3), 32) for c in dict.fromkeys(col)]; plates = dict(zip(dict.fromkeys(col), plates)); x0 = 2 * p + d; by = (h - 10) / 2; bx = p + d / 2
    B = [cut([shield(d * .47)], c, 7, 6)[0] for c in col]; inside = [cut([shield(d * .33)], mix(c, INK, .5), 3, 0, False)[0] for c in col]; num_ = [K.text(str(n0 + i), 92, WHITE, d * .56) for i in range(len(Q))]; star = [cut([burst(d * .72, 13, .74)], mix(c, WHITE, .35), 7, 6, False)[0] for c in col]
    pip = lambda c, on_: pil(36 * z, 36 * z, lambda p_, k: [p_.polygon([((18 + dx * q) * z * k, (18 + dy * q) * z * k) for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0))], (*f, 255)) for q, f in ((17.5, (8, 9, 15)), (12, c if on_ else LINE))], 4); P1 = [pip(c, True) for c in col]; P0 = pip(LINE, False)
    def live(o, u):
        i = max(0, sum(u >= q[0] - 1e-6 for q in Q) - 1); v = u - Q[i][0]; t, take = R[i]; c = col[i]; o[:] = plates[c]; k = clamp((u - t) / take); a = start if i == 0 else Q[i - 1][2]; b = Q[i][2]; now = b if k >= 1 else a + (b - a) * (1 - (1 - k) ** 2.4); now = now if digits else round(now)
        j = u - t - take; punch = i > 0 or v < .5; m = 1 - out((v * K.fps + 1) / 5) if i else 0.
        K.say(o, N[i], x0 + 30 * m, p + r1 * .46, 'l', 1 - m); K.number(o, plain(now, digits), vh, x0, p + r1 + r2 * .46, c if 0 <= j < .1 else WHITE, F[i]); U[i] and K.say(o, U[i], x0 + 30 * m, p + r1 + r2 + r3 * .42, 'l', 1 - m)
        for q in range(len(Q) if pips else 0): K.mid(o, P1[q] if q <= i else P0, w - p - pips + (q + .5) * pips / len(Q), p + r1 + r2 + r3 * .42, K.bump(v, .6) if q == i and i else 1.)
        if i and v < .3: K.mid(o, star[i], bx, by, .6 + .75 * out(v / .16), 1 - clamp((v - .12) / .18))
        e = (1 + .55 * (1 - clamp((v * K.fps) / 4)) - .1 * math.exp(-10 * max(0., v - .13)) * math.sin(24 * max(0., v - .13))) if i else 1.; b_ = B[i] if not (i and v < .067) else lit(B[i], .7); K.mid(o, shine(b_, (v % 2.1 - .75) / .45), bx, by, min(1.45, e)); K.mid(o, inside[i], bx, by, min(1.45, e)); K.say(o, num_[i], bx, by - 3, 'c', 1., min(1.45, e))
        q = 8 * math.exp(-10 * v) if i else 0.; return q * math.sin(66 * v), q * .5 * math.cos(51 * v), (1 + .07 * math.exp(-11 * v) * math.cos(19 * v) if i else 1.) * (1 + .025 * math.exp(-10 * j) * math.sin(24 * j) if j >= 0 else 1.)
    return w, h, plates[col[0]], live


# ---------- the gauge that stays
def gauge_keys(g): return [(t, float(q[1])) for t, q in zip(seconds(g), g['values'])]
def gauge_at(g, u):
    """(value shown at second u, value before, value after, seconds since the last change). Only the second counts, nothing is remembered from frame to frame."""
    Q = gauge_keys(g); i = max(0, sum(u >= t - 1e-6 for t, _ in Q) - 1); a, b = Q[max(0, i - 1)][1], Q[i][1]
    if i == 0: return b, b, b, 99.
    v = u - Q[i][0]; take = .55 if g.get('style', 'hearts') == 'percent' else .22; return a + (b - a) * smooth((v * 1. + 1 / 60) / take), a, b, v
def world(d):
    """A small round world of our own, (whole, before it is there)."""
    def f(p, k, sea, land, land2, rim):
        n = d * k; p.ellipse((0, 0, n, n), (*WHITE, 255)); p.ellipse((n * .035,) * 2 + (n * .965,) * 2, (*INK, 255)); p.ellipse((n * .085,) * 2 + (n * .915,) * 2, (*sea, 255)); p.chord((n * .085, n * .085, n * .915, n * .915), 20, 160, (*rim, 255))
        for q, c in ((((18, 34), (30, 22), (46, 26), (52, 38), (44, 50), (30, 50), (24, 44)), land), (((58, 20), (70, 22), (76, 32), (66, 36)), land2), (((60, 48), (76, 46), (84, 56), (76, 70), (66, 72), (58, 60)), land), (((28, 64), (42, 60), (52, 70), (44, 80), (32, 78)), land2)): p.polygon([(x * n / 100, y * n / 100) for x, y in q], (*c, 255))
        p.arc((n * .15, n * .15, n * .85, n * .85), 195, 250, (*mix(sea, WHITE, .6), 255), round(n * .045))
    return pil(d, d, lambda p, k: f(p, k, (64, 156, 244), (98, 214, 104), (76, 188, 92), (44, 122, 214)), 4), pil(d, d, lambda p, k: f(p, k, SLOT, (104, 114, 150), (92, 101, 136), (42, 47, 70)), 4)
def hud_gauge(K):
    g = K.g; z = K.z; st = g.get('style', 'hearts'); of = float(g.get('of', dict(hearts=5, percent=100, ticks=10)[st])); up = g.get('way', 'up') == 'up'; col = K.col(dict(hearts=(242, 58, 78), percent='g', ticks='y')[st]); W1 = max(round(124 * z), min(142, max(K.wide(str(g['text']).upper(), LOW) if g.get('text') else 0, K.long(plain(of) + '%', LOW) - 18 if st == 'percent' else K.wide(f'of {int(of)}', LOW) - 2 if st == 'ticks' else 0))); vals = [q for _, q in gauge_keys(g)]; lab = K.text(str(g['text']).upper(), 34, SOFT, W1 if up else 420) if g.get('text') else None; lt = 58 if lab else 0; edge = lambda b, a: GREEN if b > a else (255, 92, 92)
    def frame(w, h): return K.slab(w, h, LINE, 26), {q: K.slab(w, h, q, 26) for q in (GREEN, (255, 92, 92))}
    if st == 'hearts':
        n = int(of); c = min(92 * z, 640 / n); r = c * .37; m = 16 * z; w, h = (W1, round(n * c + 2 * m + lt + 8)) if up else (max(round(n * c + 2 * m), lab[0].shape[1] + 40 if lab else 0), round(c + 2 * m * .8 + lt + 8)); base, F = frame(w, h); full, empty, white = (cut([heart(r)], q, max(3, c * .055), max(3, c * .045), shade=q is not WHITE)[0] for q in (col, SLOT, WHITE)); pos = [(w / 2, h - 8 - m - (i + .5) * c) if up else ((w - n * c) / 2 + (i + .5) * c, lt + (h - 8 - lt) / 2) for i in range(n)]; Wf = full.shape[1]; half = full[:, :Wf // 2]
        for o in (base, *F.values()): lab and K.say(o, lab, w / 2, 12 + lt * .45, 'c'); [K.mid(o, empty, *p) for p in pos]
        def live(o, u):
            _, a, b, v = gauge_at(g, u)
            if v < .45: o[:] = F[edge(b, a)]
            low = b <= .3 * of
            for i, (x, y) in enumerate(pos):
                k, was = clamp(b - i), clamp(a - i); k, was = round(k * 2) / 2, round(was * 2) / 2; q = (u * 1. - i * .09) % 1.8; e = 1 + (.09 * max(0., math.sin(2 * math.pi * 1.5 * u)) if low else .06 * math.sin(math.pi * q / .3) if q < .3 else 0.)
                if k > was and v < .6: e = .5 + .5 * K.pop(v, 3.4)
                if k == 1: K.mid(o, full, x, y, e)
                elif k: K.on(o, half, x - Wf / 2, y - full.shape[0] / 2)
                if was > k and v < .5:          # the lost part turns white, then drops off
                    s = full if v >= .1 else white; s0, s1 = round(Wf * k), round(Wf * was); t = max(0., v - .1); K.on(o, s[:, s0:s1], x - Wf / 2 + s0 + 60 * t, y - full.shape[0] / 2 - 90 * t + 700 * t * t, 1 - clamp((t - .1) / .3))
            return knock(b - a, v)
    elif st == 'percent':
        d = round(104 * z); hot, cold = world(d); T = plain(of) + '%'; nh = K.number_fits(T, 46, W1 + 18 if up else 9999.); nw = K.long(T, nh); bw, bh = round(390 * z), round(40 * z); w, h = (max(W1, nw), 14 + lt + d + round(nh * 1.6) + 20) if up else (round(d + bw + nw + 92), d + 34 + lt); base, F = frame(w, h); X, Y = (w / 2, 12 + lt + d / 2) if up else (18 + d / 2, lt + (h - 10 - lt) / 2); nx, ny = ((w - nw) / 2, 12 + lt + d + nh * .86) if up else (w - 24 - nw, Y); bx = 36 + d
        for o in (base, *F.values()): lab and K.say(o, lab, w / 2, 12 + lt * .45, 'c'); K.mid(o, cold, X, Y); up or K.track(o, bx, Y - bh / 2, bw, bh)
        fill = None if up else K.fill(bw, bh, col); N = None if up else K.notches(bw, bh, 10)
        def live(o, u):
            now, a, b, v = gauge_at(g, u)
            if v < .45: o[:] = F[edge(b, a)]
            k = clamp(now / of); e = K.bump(v, .22) if v < .8 else 1. + .012 * math.sin(2.2 * u); s = round(d * (.09 + .82 * k)) if k > 0 else 0; q = np.array(cold); yy = d - s
            if s: x = np.arange(d); wave = np.round(yy + 2.4 * z * np.sin(x / d * 9 + 3 * u)).astype(int) * (k < 1); m = np.arange(d)[:, None] >= wave[None]; q[m] = hot[m]
            t = plain(round(now)) + '%'; K.mid(o, lit(q, .55) if v < .1 else q, X, Y, e); up or (K.on(o, fill[:, :round(bw * k)], bx, Y - bh / 2), K.on(o, N, bx, Y - bh / 2)); K.number(o, t, nh, (w - K.long(t, nh)) / 2 if up else nx, ny, edge(b, a) if v < .45 else WHITE, None if up else T); return knock(b - a, v)
    else:
        n = int(of); T = str(n); nh = max(LOW, round((54 if up else 50) * z)); s = min(46 * z, 460 / n) if up else min(42 * z, 420 / n); gap = max(4, s * .18); th = round(s - gap); two = K.text(f'of {n}' if not up or K.wide(f'of {n}', LOW) <= W1 + 2 else f'/{n}', 34 if up else 44, SOFT, W1 + 2 if up else 400); nw = K.long(T, nh)          # the block letters of the game are wider
        if up: w = max(W1, two[0].shape[1] + 2); tw = round(76 * z); h = round(16 + lt + n * s + nh * 1.5 + 62 + 14); box = [(w / 2 - tw / 2, 16 + lt + (n - 1 - i) * s) for i in range(n)]; size = (tw, th); nx, ny = (w - nw) / 2, 16 + lt + n * s + nh * .72; tx, ty = w / 2, ny + nh * .55 + 40
        else: tw = round(58 * z); w = round(max(n * s + 40 + 24 + nw + two[0].shape[1] + 24, 0)); h = tw + 44 + lt; box = [(22 + i * s, lt + 17) for i in range(n)]; size = (th, tw); nx, ny = 22 + n * s + 18, lt + 17 + tw / 2; tx, ty = nx + nw + 12, ny
        base, F = frame(w, h); peg = lambda c, k=0: O.premult(K.V.box(*size, c, (8, 9, 15), K.rad(max(4, min(size) // 4)), 4, 255)); dim = peg(SLOT); on_ = peg(col); i = on_.copy(); m = np.zeros(size[::-1], bool); m[5:5 + max(3, size[1] // 4), 7:-7] = True; i[m & (i[..., 3] == 255), :3] = mix(col, WHITE, .5); on_ = i; hot = peg(WHITE)
        for o in (base, *F.values()): lab and K.say(o, lab, w / 2, 12 + lt * .45, 'c'); [K.on(o, dim, *p) for p in box]; K.say(o, two, tx, ty, 'c' if up else 'l')
        def live(o, u):
            _, a, b, v = gauge_at(g, u)
            if v < .45: o[:] = F[edge(b, a)]
            sweep = (u % 2.2) / .5 * n
            for i, p in enumerate(box):
                new = min(a, b) <= i < max(a, b); t = v - (.05 * (i - a) if b > a else .05 * (a - 1 - i)); there = i < b if t >= 0 or not new else i < a
                if there: q = lit(on_, .5) if abs(sweep - i) < .6 and v > .6 else on_; c = K.bump(t, .3) if new and 0 <= t < .6 else 1.; K.mid(o, hot if new and 0 <= t < .1 else q, p[0] + size[0] / 2, p[1] + size[1] / 2, c)
                elif new and 0 <= t < .1: K.on(o, hot, *p)
            t = plain(b); K.number(o, t, nh, (w - K.long(t, nh)) / 2 if up else nx, ny, edge(b, a) if v < .45 else WHITE, None if up else T); return knock(b - a, v)
    return w, h, base, live
def knock(way, v):
    """A loss shakes the gauge, a gain lifts it."""
    if v > 1: return None
    return (6 * math.exp(-9 * v) * math.sin(60 * v), 0, 1.) if way < 0 else (0, 0, 1 + .05 * math.exp(-10 * v) * math.cos(20 * v))
def gauge(V, P, im, g, t, end, cache, font=None):
    """For a film that is not made by voice_cut: the gauge at second t of a film that lasts end. Same second, same picture, whatever is cut below it."""
    a = g['at'] if num(g.get('at')) else 0.; b = g['until'] if num(g.get('until')) else a + g['dur'] if 'dur' in g else end; draw(V, P, im, {'kind': 'hud_gauge', **g}, t - a, b - a, cache, font)


# ---------- places
def place_times(g, sec):
    """Seconds at which 3rd, 2nd and 1st stand up."""
    T = seconds(g)
    if T: return T
    n = len(g['items']); L = [0., min(.75, sec * .2), min(1.7, sec * .42)]; return L[:n] if n == 3 else [0., min(1., sec * .3)]
def hud_place(K):
    g = K.g; z = K.z; items = g['items']; n = len(items); T = place_times(g, K.sec)[::-1]; digits = int(g.get('digits', 0)); unit = g.get('unit', ''); cw = round(250 * z); gap = round(8 * z); w = n * cw + (n - 1) * gap + 24; high = [round(v * z) for v in (452, 350, 262)]; cols = [K.col(GOLD), SILVER, BRONZE]; order = {3: (1, 0, 2), 2: (1, 0)}[n]; X = [12 + order.index(i) * (cw + gap) + cw / 2 for i in range(n)]; crown = K.icon(g.get('icon', 'crown'), 150 * z); N = []; top = 0; F = [plain(q[1], digits) for q in items]
    vh = min(K.number_fits(f + unit, 66, cw - 34 * z) for f in F)
    for i, q in enumerate(items):
        L, h = K.fit(q[0], 46, cw - 26, 2); lw = max(K.row(r, h) for r in L); t = K.plate(max(lw + 32, round(120 * z)), round(len(L) * 1.34 * h + .72 * h), mix(cols[i], INK, .35), 20); b = t.shape[1] - 2 * PAD; K.lines(t, L, h, 16, .36 * h + .67 * h, WHITE, None, 'c', 1.34, b - 32); N.append(t); top = max(top, high[i] + t.shape[0] - 2 * PAD + 16 + (crown.shape[0] * .92 if i == 0 else 0))
    foot_ = round(30 * z); h = round(top + 8) + foot_; floor = O.premult(K.V.box(w, foot_ + 6, UPPER, LINE, K.rad(14), 4, 255)); base = np.zeros((h + 2 * PAD, w + 2 * PAD, 4), np.uint8); D = []; slab = round(40 * z)
    for i in range(n):          # a block with a top side, a front and the number on it
        c, H0 = cols[i], high[i]; f = mix(c, INK, .1); o = pil(cw, H0 + 30, lambda p, k: (p.rounded_rectangle((0, 0, cw * k - 1, (H0 + 60) * k), K.rad(20) * k, (*INK, 255)), p.rounded_rectangle((6 * k, 6 * k, (cw - 6) * k, (H0 + 60) * k), K.rad(15) * k, (*mix(c, INK, .42), 255)), p.rounded_rectangle((6 * k, 6 * k, (cw - 6) * k, slab * k), K.rad(12) * k, (*mix(c, WHITE, .42), 255)), p.rectangle((6 * k, (slab - 6) * k, (cw - 6) * k, slab * k), (*c, 255)), p.rounded_rectangle((20 * k, (slab + 16) * k, (cw - 20) * k, (H0 - 18) * k), K.rad(14) * k, (*mix(c, INK, .76), 255))), 2)
        f_ = np.linspace(1, .8, H0 + 30)[:, None, None]; o[..., :3] = (o[..., :3] * f_).astype(np.uint8); D.append(o)
    big = [K.text(str(i + 1), (180, 118, 72)[i], mix(cols[i], WHITE, .15), cw * .7) for i in range(n)]; R = [rays(round(330 * z), 11, cols[0], i * 2 * math.pi / 11 / 14, .6) for i in range(14)]; spark = cut([burst(150 * z, 13, .7)], WHITE, 1, 0, False)[0]
    def live(o, u):
        r = leaving(K, u); sink = r * r
        j = u - T[0] - 7 / K.fps; j > 0 and K.mid(o, R[int(j * 7) % 14], X[0], h - foot_ - high[0] - 70 * z, min(1., .4 + .6 * out(j / .25)), 1 - sink)          # behind all of them
        for i in range(n)[::-1]:
            v = u - T[i]
            if v < 0: continue
            e = back((v * K.fps + 1) / 8, 1.1); rise = (high[i] + 20) * (1 - e) + sink * high[i] * 1.0; x = X[i]; g0 = h - foot_; y = g0 - high[i] + rise; j = v - 7 / K.fps; al = 1 - sink
            part = max(0, min(high[i] + 30, round(g0 - y))); part and (K.on(o, D[i][:part], x - cw / 2, y), 0 <= j < .1 and K.on(o, lit(D[i][:min(part, slab)], .7 * (1 - j / .1)), x - cw / 2, y))
            if part > high[i] * .75:
                k = out((v - .12) / .55); s = plain((items[i][1] * k) if digits else round(items[i][1] * k), digits); W0 = K.long(F[i] + unit, vh); vy = g0 - 30 * z - vh * .72 + rise; K.say(o, big[i], x, y + slab + 14 * z + (vy - vh * .8 - y - slab - 14 * z) / 2, 'c', al, K.bump(j, .25) if 0 <= j < .7 else 1.); K.number(o, s + unit, vh, x - W0 / 2, vy, WHITE, F[i] + unit, None, al)
            if j > 0:
                t = N[i]; q = K.pop(j, 2.6); ty = y - 12 - (t.shape[0] / 2 - PAD); K.on(o, t, x - t.shape[1] / 2, ty - t.shape[0] / 2 - 26 * (1 - out((j * K.fps + 1) / 5)), al * clamp((j * K.fps + 1) / 3))
                if i == 0: q = j - .12; j < .12 and K.mid(o, spark, x, y - 60 * z, .6 + 3 * j, .8); q > 0 and K.mid(o, shine(crown, (q % 1.9 - .6) / .5), x, ty - t.shape[0] / 2 + PAD - crown.shape[0] * .42 - 240 * (1 - out((q * K.fps + 1) / 6)) - 4 * math.sin(3 * q) * clamp(q), 1., al * clamp((q * K.fps + 1) / 3))
        m = round(floor.shape[1] * out((u * K.fps + 1) / 5) / 2); c0 = floor.shape[1] // 2; m > 8 and K.on(o, floor[:, c0 - m:c0 + m], w / 2 - m, h - foot_ - 3, 1 - sink)          # what they stand on
        L = [(i, u - T[i] - 5 / K.fps) for i in range(n) if u >= T[i] + 5 / K.fps]; m = min(L, key=lambda q: q[1]) if L else None; return (0, (12 if m[0] == 0 else 6) * math.exp(-11 * m[1]) * math.cos(40 * m[1]), 1.) if m and m[1] < .5 and not r else None
    return w, h, base, live


# ---------- names of abilities
def ability_title(K):
    g = K.g; z = K.z; T = seconds(g); L = [str(q[1]) for q in g['items']]; n0 = int(g.get('number', 1)); cols = [K.col(q) for q in ((84, 226, 240), (255, 216, 61), (255, 158, 54), (206, 142, 255), (104, 232, 104))]; C = [K.col('y') if g.get('color') is not None else cols[i % 5] for i in range(len(L))]; word = str(g.get('title', 'Skill')).upper(); Q = []; I = g.get('icons') or []
    for i, t in enumerate(L):
        a = K.text(f'{word} {n0 + i}' if g.get('count', True) else word, 46, PEN, 420, mix(C[i], WHITE, .55)); q = tint(K.text(t.upper(), 128, WHITE, WIDE), mix(WHITE, C[i], .5)); tw, th = a[0].shape[1] + round(56 * z), round(72 * max(.75, z)); s = th * .22; body = [(-tw / 2 + s, -th / 2), (tw / 2 + s, -th / 2), (tw / 2 - s, th / 2), (-tw / 2 - s, th / 2)]; tag = cut([body], C[i], 6, 5, False)[0]; H_ = tag.shape[0]; W_ = tag.shape[1]; on(tag, a[0], W_ / 2 - a[0].shape[1] / 2, H_ / 2 - a[1]); Q.append((tag, q, shade(q[0])))
    nh = max(q[1][0].shape[0] for q in Q); th = Q[0][0].shape[0]; bw = round(max(420 * z, *(min(WIDE, q[1][0].shape[1]) * .8 for q in Q))) if len(Q) else 0; w = max(max(q[1][0].shape[1], q[0].shape[1]) for q in Q); w = max(w, bw + 12); mh = max(q[1][0].shape[0] * .78 for q in Q); h = round(th + mh + 40); E = 170; base = np.zeros((h + 2 * PAD, w + 2 * (PAD + E), 4), np.uint8); cx = w / 2 + E; ends = [*T[1:], K.live]; y1 = th / 2; y2 = th + mh * .5 + 2; y3 = h - 13; bars = {c: K.fill(bw, 16, c) for c in set(C)}; ic = [K.icon(t, th * 1.25) if t else None for t in I]
    def live(o, u):
        i = max(0, sum(u >= t - 1e-6 for t in T) - 1); v = u - T[i]; f = v * K.fps; OUT, IN = 3, 5; r = leaving(K, u) ** 1.5
        def show(i, dx, al, k=1., wide=1.): tag, q, dim = Q[i]; K.mid(o, tag, cx + dx, y1, k, al); al > 0 and i < len(ic) and ic[i] is not None and K.mid(o, ic[i], cx + dx - tag.shape[1] / 2, y1, k, al); K.on(o, dim, cx - dx * 1.4 - dim.shape[1] / 2, y2 - q[1] - 16, al); K.say(o, q, cx - dx * 1.4, y2, 'c', al)
        if i and f < OUT: p = (f + 1) / (OUT + 1); show(i - 1, -110 * p * p, 1 - p); return None          # first the old one leaves, then the new one comes: never both
        f -= OUT if i else 0; e = back((f + 1) / IN, 1.7); al = clamp((f + 1) / 3) * (1 - r); show(i, 150 * (1 - e) + 90 * r, al, 1 + .16 * math.exp(-.5 * max(0., f - 1)) * (f < 12))
        k = 1 - clamp(v / max(.1, ends[i] - T[i])); m = round(bw * k); K.on(o, O.premult(K.V.box(bw + 12, 28, (8, 9, 15), LINE, K.rad(14), 3, 255)), cx - bw / 2 - 6, y3 - 14, al); m > 1 and K.on(o, bars[C[i]][:, :m], cx - bw / 2, y3 - 8, al); return None
    return w, h, base, live
def shade(q):
    """The soft shadow of a big word."""
    m = cv2.GaussianBlur(np.pad(q[..., 3], 24), (0, 0), 9); o = np.zeros((*m.shape, 4), np.uint8); o[..., 3] = (m * .5).astype(np.uint8); return o
def tint(t, col):
    """White letters that take on a colour to the bottom. The dark edge stays."""
    q, y = t; h = np.nonzero(q[..., :3].min(2).max(1) > 200)[0]; k = np.clip((np.arange(len(q)) - (h[0] + h[-1]) / 2) / max(1, (h[-1] - h[0]) / 2), 0, 1)[:, None, None]; o = q.astype(np.float32); o[..., :3] *= 1 - k * (1 - np.array(col, np.float32) / 255); return o.round().astype(np.uint8), y


# ---------- asking for a like. Own shapes, no sign of any app, and never a number: how many did it is not known
ASKS = ('like', 'subscribe', 'follow', 'comment', 'share', 'save'); SAID = dict(subscribe=('Subscribe', 'Subscribed'), follow=('Follow', 'Following')); ASK_LOW = 40; ASK_ROOM = (930, 1500)          # smallest capital letter, and the right and lower end: the buttons of the app stand behind them
BLOCKS = dict(          # the signs of the blocky style, # is the shape, o a mark in it
    like='......##.....|......###....|......###....|.....####....|....#########|##.##########|##.##########|##.#########.|##.##########|##.#########.|##.#########.|##..#######..',
    comment='.###########.|#############|#############|##oo#ooo#oo##|##oo#ooo#oo##|#############|#############|.###########.|...####......|...###.......|...##........',
    share='.......#.....|.......##....|.......###...|..#########..|.###########.|.############|.###########.|.##########..|.###...###...|.###...##....|.###...#.....|.###.........',
    save='.#########.|.#########.|.#########.|.#########.|.#########.|.#########.|.#########.|.#########.|.####.####.|.###...###.|.##.....##.|.#.......#.',
    tick='.......##|......###|##...###.|###.###..|.#####...|..###....|...#.....', plus='...###...|...###...|...###...|#########|#########|#########|...###...|...###...|...###...')
@functools.lru_cache(64)
def ask_sign(name, n, blocky, body, line, mark):
    """A sign n wide: body in one colour, its edge in another, the marks in it in a third. Premultiplied."""
    if blocky: q = np.array([list(r) for r in BLOCKS[name].split('|')]); k = max(2, round(n / (13 if q.shape[1] > 9 else 9))); m, d = q != '.', q == 'o'; i = cv2.erode(np.pad(m, 1).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3)))[1:-1, 1:-1] > 0
    else:
        k = 4; im, dots = (Image.new('L', (n * k, n * k), 0) for _ in range(2)); p, p2 = ImageDraw.Draw(im), ImageDraw.Draw(dots); z = n * k / 100; xy = lambda *Q: [(x * z, y * z) for x, y in Q]
        if name == 'like': p.polygon([(x * z + 50 * z, y * z + 50 * z) for x, y in heart(50)], 255)
        elif name == 'comment': p.rounded_rectangle((3 * z, 9 * z, 97 * z, 75 * z), 28 * z, 255); p.polygon(xy((20, 60), (20, 99), (56, 70)), 255); [p2.ellipse(((x - 6.5) * z, 35.5 * z, (x + 6.5) * z, 48.5 * z), 255) for x in (28, 50, 72)]
        elif name == 'share': p.polygon(xy((6, 94), (6, 50), (12, 36), (26, 30), (50, 30), (50, 4), (98, 46), (50, 88), (50, 62), (36, 62), (36, 94)), 255)
        elif name == 'save': p.polygon(xy((18, 2), (82, 2), (82, 98), (50, 72), (18, 98)), 255)
        elif name == 'tick': p.line(xy((12, 54), (39, 81), (88, 24)), 255, round(22 * z), 'curve'); [p.ellipse(((x - 11) * z, (y - 11) * z, (x + 11) * z, (y + 11) * z), 255) for x, y in ((12, 54), (88, 24))]
        else: p.rounded_rectangle((39 * z, 8 * z, 61 * z, 92 * z), 9 * z, 255); p.rounded_rectangle((8 * z, 39 * z, 92 * z, 61 * z), 9 * z, 255)
        m = cv2.GaussianBlur(np.pad(np.array(im), 4 * k), (0, 0), max(1., 3 * z)) > 127; d = np.pad(np.array(dots), 4 * k) > 127; i = cv2.distanceTransform(m.astype(np.uint8), cv2.DIST_L2, 5) > max(3., n * .085) * k          # the blur makes all corners round
    o = np.zeros((*m.shape, 4), np.uint8); o[m] = (*line, 255); o[i] = (*body, 255); o[d] = (*mark, 255); o = np.kron(o, np.ones((k, k, 1), np.uint8)) if blocky else cv2.resize(o, (o.shape[1] // k, o.shape[0] // k), interpolation=cv2.INTER_AREA); o.setflags(write=False); return o
def ask_key(w, h, blocky, body, edge):
    """An empty button with its shadow: dark edge, body, a thick lower lip. All opaque, so what stands on it is read on any ground."""
    if blocky: u = 6; q = np.zeros((h, w, 4), np.uint8); q[u:h - u] = q[:, u:w - u] = (*INK, 255); q[u:h - u, u:w - u] = (*mix(edge, INK, .35), 255); q[u:h - 3 * u, u:w - u] = (*mix(edge, WHITE, .45), 255); q[2 * u:h - 3 * u, 2 * u:w - 2 * u] = (*body, 255)
    else: q = pil(w, h, lambda p, k: [p.rounded_rectangle((a * k, a * k, (w - a) * k - 1, (h - a - b) * k - 1), (h / 2 - a) * k, (*c, 255)) for a, b, c in ((0, 0, INK), (6, 0, mix(edge, INK, .35)), (6, 9, mix(edge, WHITE, .45)), (11, 9, body))])
    o = np.zeros((h + 2 * PAD, w + 2 * PAD, 4), np.uint8); on(o, shade(q), PAD - 24, PAD - 14); on(o, q, PAD, PAD); return o
def ask_blocky(K): return K.g.get('style', 'game' if K.mc else 'clean') == 'game'
def ask_times(g, sec):
    """The second at which each button is pressed. Without "press" evenly over the time it stands."""
    n = len(g['do']); return seconds(g) or [sec * (i + 1) / (n + 1) for i in range(n)]
def hud_ask(K):
    g = K.g; do = g['do']; T = ask_times(g, K.sec); B = ask_blocky(K); acc = K.col('y'); red = (255, 84, 104)
    def widths(z): h = max(96, round(124 * z)); t = max(ASK_LOW, round(46 * z)); s = max(34, round(42 * z)); p = max(13, round(30 * z)); return h, t, s, p, max(10, round(20 * z)), [2 * p + s + 6 + max(K.wide(w, t) for w in SAID[d]) if d in SAID else h for d in do]
    for room, z in [(r, z) for r in (2 * ASK_ROOM[0] - K.V.W, ASK_ROOM[0] - MARGIN) for z in np.arange(K.z, .55, -.04)]:          # in the middle of the picture if it can be, else a little to the left
        h, t, s, p, gap, L = widths(z); w = sum(L) + gap * (len(L) - 1)
        if w <= room: break
    else: K.cuts.append(' '.join(do))
    X = [sum(L[:i]) + gap * i + q / 2 for i, q in enumerate(L)]; Y = (h - (18 if B else 9)) / 2 + (6 if B else 1); E = 30; base = np.zeros((h + 2 * (PAD + E), w + 2 * (PAD + E), 4), np.uint8); Q = []
    for d, q in zip(do, L):          # each button before and after it is pressed
        if d in SAID:
            R = []
            for word, body, edge, sign, col, rim, ink in ((SAID[d][0], acc, acc, 'plus', PEN, mix(acc, WHITE, .55), PEN), (SAID[d][1], UPPER, acc, 'tick', WHITE, None, acc)):
                o = ask_key(q, h, B, body, edge); i = ask_sign(sign, s, B, ink, ink, ink); x = (q - s - 6 - K.wide(word, t)) / 2; K.mid(o, i, x + s / 2, Y); K.say(o, K.word(word, t, col, rim), x + s + 6, Y); R.append(o)
        else:
            n = round(h * .62 if B else h * .56); c = red if d == 'like' and not B else acc; R = [ask_key(q, h, B, UPPER, e) for e in (LINE, c)]; K.mid(R[0], ask_sign(d, n, B, SLOT, WHITE, WHITE), q / 2, Y); K.mid(R[1], ask_sign(d, n, B, c, WHITE, PEN), q / 2, Y)
        Q.append(R)
    cy = E + h / 2
    def live(o, u):
        now = next((i for i, a in enumerate(T) if u < a), None)
        for i, (d, x, a) in enumerate(zip(do, X, T)):          # a like throws a few sparks: they lie below the buttons
            v = u - a
            if d == 'like' and 0 <= v < .36:
                e = out(v / .3); k = 1 - clamp((v - .1) / .26)
                for j in range(12):
                    c, q = math.cos(j * math.pi / 6 + .26), math.sin(j * math.pi / 6 + .26); f = max(abs(c), abs(q)) if B else 1; c, q = c / f, q / f; tip = x + c * (h * .5 + 26)
                    if tip - 10 < -K.free[0] or tip + 10 > w + K.free[1]: continue          # no spark behind the edge
                    r1 = h * .5 - 8 + 34 * e; r0 = r1 - 22 * k; at = lambda r: (round((PAD + E + x + c * r) * 16), round((PAD + cy + q * r) * 16)); col = (acc, WHITE)[j % 2]
                    for f, m in ((INK, 9), (col, 4)): M = max(1, round(m * k + 1)); xy, xz = at(r0), at(r1); cv2.rectangle(o, (round(xz[0] / 16) - M, round(xz[1] / 16) - M), (round(xz[0] / 16) + M, round(xz[1] / 16) + M), (*f, 255), -1) if B else cv2.line(o, xy, xz, (*f, 255), 2 * M, cv2.LINE_AA, 4)
        for i, (d, x, a) in enumerate(zip(do, X, T)):
            v = u - a; q = Q[i][v >= 0]; k = K.bump(v, -.12) if v >= 0 else 1 - .12 * clamp(1 + v / .08) + (.03 * (.5 - .5 * math.cos(8 * u)) if i == now and v < -.08 else 0.)
            if v >= 0 and d not in SAID and v * K.fps < 4: m = round(PAD + h * (1 - (v * K.fps + 1) / 5)); q = np.concatenate([Q[i][0][:m], q[m:]])          # the colour fills it from below
            K.mid(o, q, E + x, cy, min(k, 1 + min(K.free) / L[i]))
        return 0, 3 * math.sin(2.2 * u), 1.
    return w, h, base, live


# ---------- what overlay.py asks
MADE = dict(comment_card=comment_card, hud_craft=hud_craft, hud_tier=hud_tier, hud_gauge=hud_gauge, hud_place=hud_place, ability_title=ability_title, hud_ask=hud_ask)
def make_kit(K, f):
    V, g, k = K.V, K.g, K.g['kind']; w, h, base, live = f(K); e = 6 if k == 'hud_gauge' else MARGIN; fit = lambda v, full, s: clamp(v, s / 2 + e, full - s / 2 - e) if s + 2 * e < full else full / 2; x, y = PLACE[k]
    if k == 'hud_ask':          # with room for the sparks of a like, and for the little too much of the entrance
        do = g['do']; far = lambda d: min(42 if d == 'like' else 14, (ASK_ROOM[0] - w) / 2); x = clamp(g.get('x', x) * V.W, w / 2 + far(do[0]), ASK_ROOM[0] - w / 2 - far(do[-1])); K.free = x - w / 2, ASK_ROOM[0] - x - w / 2
        return w, h, base, live, x, clamp(g.get('y', y) * V.H_, h / 2 + 42, ASK_ROOM[1] - h / 2 - (42 if 'like' in do else 14))
    return w, h, base, live, fit(g.get('x', x) * V.W, V.W, w), fit(g.get('y', y) * V.H_, V.H_, h)
def make(V, P, g, font, sec): K = Kit(V, P, g, font, sec); return K, *make_kit(K, MADE[g['kind']])


def draw(V, P, im, g, u, sec, cache, font=None):
    """Comes in, stands, leaves. The picture hangs only on u."""
    if not 0 <= u < sec: return
    k = g['kind']
    if k == 'comment_wall': comment_wall(V, P, im, g, u, sec, cache, font); return
    if 'made' not in cache: cache['made'] = make(V, P, g, font, sec)
    K, w, h, base, live, x, y = cache['made']; o = base.copy(); dx, dy, s, turn = (*(live(o, u) or (0, 0, 1.)), 0.)[:4]; f = u * K.fps; r = leaving(K, u); q = clamp((r - .2) / .8); al = 1.; H0, W0 = o.shape[:2]; X, Y = x + dx, y + dy
    if k in ('comment_card', 'hud_gauge'): q = clamp(r / .9)          # nearly out of the picture with the last frame
    if k == 'comment_card': e = 1 - back((f + 1) / (K.n + 2), 1.25); Y -= (y + h / 2 + PAD) * (e + 1.05 * q * q * q - .02 * math.sin(math.pi * clamp(r / .35))); turn += -8 * e + 5 * q * q
    elif k in ('hud_craft', 'hud_tier', 'hud_ask'): p = clamp((f + 1) / K.n); al = min(1., (f + 1) / 3) * (1 - clamp((r - .25) / .75) ** 1.5); s *= (.45 + .55 * back(p, 1.6)) * (1 + .06 * math.sin(math.pi * clamp(r / .35))) * (1 - .55 * q * q); s = min(s, 1 + min(K.free) / w) if k == 'hud_ask' else s
    elif k == 'hud_gauge': e = 1 - back((f + 1) / K.n, 1.3) + q * q; up = K.g.get('way', 'up') == 'up'; X += (-(x + w / 2) if x < V.W / 2 else V.W - x + w / 2) * e * up; al = 1. if up else min(1., (f + 1) / 3); Y -= (y + h / 2) * e * (not up)
    if abs(s - 1) < .002 and abs(turn) < .05: on(im, o, X - W0 / 2, Y - H0 / 2, al)
    else: put(im, o, [(X, Y, s, turn)], al)


def area(V, P, g, sec, font=None):
    """x0 y0 x1 y1 of everything it covers once it stands."""
    if g['kind'] == 'comment_wall': return tuple(map(float, WALL))
    _, w, h, _, _, x, y = make(V, P, g, font, sec); return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def lights(g, sec):
    """The seconds after its start at which something flashes or turns bright."""
    k = g['kind']
    if k == 'comment_wall': return [0., wall_times(g, sec)[2]]
    if k == 'hud_craft': return [craft_times(g, sec)[1]]
    if k == 'hud_tier': return [q[0] for q in tier_steps(g, sec)][1:]
    if k == 'hud_gauge': Q = gauge_keys(g); return [b[0] for a, b in zip(Q, Q[1:]) if a[1] != b[1]]
    if k == 'hud_place': return place_times(g, sec)
    if k == 'hud_ask': return ask_times(g, sec)
    return [0.]
def marks(g, sec):
    """Every second at which something happens: they have to lie inside the graphic."""
    k = g['kind']; return seconds(g) if k in ('comment_card', 'ability_title', 'hud_gauge') else [wall_times(g, sec)[2]] if k == 'comment_wall' else [*craft_times(g, sec)[0], craft_times(g, sec)[1]] if k == 'hud_craft' else [q[0] for q in tier_steps(g, sec)] if k == 'hud_tier' else ask_times(g, sec) if k == 'hud_ask' else place_times(g, sec)


def sounds(V, g, a, b):
    """(second, sound, loudness)."""
    k = g['kind']; sec = max(.1, b - a); E = []
    if k == 'comment_card': E = [(.02, 'airfast', .6), (.2, 'plop', .7)] + ([(K_, 'tick', .3) for K_ in seconds(g)[::2]] if seconds(g) else [])
    elif k == 'comment_wall': w, e, hit = wall_times(g, sec); n = len(g['items']); s = max(1, math.ceil(.12 / max(e, 1e-3))); E = [(.02, 'airfast', .6), (.2, 'plop', .7)] + [(w + i * e + FALL, 'slip' if i % 2 else 'plop', .45) for i in range(0, n, s)] + [(hit, 'boom', .9), (hit + .04, 'whoosh', .8)]
    elif k == 'hud_craft': T, r = craft_times(g, sec); E = [(.03, 'plop', .5)] + [(t, 'click', .6) for t in T] + [(r, 'chime', .8), (r + .05, 'sparkle', .7)]
    elif k == 'hud_tier':
        Q = tier_steps(g, sec); E = [(.03, 'plop', .5)] + [(t + i * .1, 'tick', .35) for t, d in tier_run(g, sec) for i in range(1, int(d / .1))] + [(q[0], 'thud', .7) for q in Q[1:]] + [(t + d, 'ding', .6) for t, d in tier_run(g, sec)]
    elif k == 'hud_gauge': Q = gauge_keys(g); E = [(y[0], 'thud' if y[1] < x[1] else 'correct', .6) for x, y in zip(Q, Q[1:]) if x[1] != y[1]]
    elif k == 'hud_place': T = place_times(g, sec); E = [(t + .2, 'thud', .5 + .1 * i) for i, t in enumerate(T)] + [(T[-1] + .32, 'chime', .9), (T[-1] + .4, 'sparkle', .7)]
    elif k == 'hud_ask': E = [(t, 'pop' if d == 'like' else 'click', .35) for d, t in zip(g['do'], ask_times(g, sec))]
    else: E = [(t + .04, 'airfast', .6) for t in seconds(g)] + [(t + .16, 'click', .5) for t in seconds(g)]
    return [(a + t, n, v) for t, n, v in E if 0 <= t < sec and n in V.SOUNDS]


# ---------- the checks
from hud import N, W, ONE, LIST, YES, TAKE, ICON, BIG
WHEN = lambda q: num(q) and 0 <= q <= 600 or isinstance(q, str) and 0 < len(q.strip()) <= 60
SAY = lambda n: lambda q: isinstance(q, str) and 0 < len(q.strip()) <= n and '\n' not in q
THING = lambda q: isinstance(q, str) and (is_file(q) or S.named(q) is not None)
COMMENT = {'text': W(120), 'seed': N(0, 999, True), 'likes': N(0, 9999998, True), 'reply': W(30), 'look': ONE('paper', 'dark')}
FIELDS = dict(          # field: (test, what it is). x, y and size are in ALL
    comment_card={**COMMENT, 'words': LIST(1, 40, WHEN, 'is a list with a second for every word of the text'), 'spoken': YES}, comment_wall={**COMMENT, 'items': LIST(6, 20, SAY(60), 'is a list of 6 to 20 more comments, each of 1 to 60 letters'), 'wait': N(.4, 5), 'every': N(.04, 1), 'hit': (WHEN, 'is a second, or words that are said')},
    hud_craft={'items': LIST(1, 9, lambda q: q is None or THING(q), 'is a list of up to 9 slots, row by row: an icon name (see stickers.py), a .png beside the cut file, or null for an empty one'), 'result': (THING, 'is an icon name (see stickers.py) or a .png beside the cut file'), 'count': N(1, 99, True), 'title': W(16), 'text': W(28), 'hits': LIST(2, 10, WHEN, 'is a list with a second for every filled slot and one for the result')},
    hud_tier={'name': W(16), 'to': BIG, 'from': BIG, 'sum': W(20), 'steps': LIST(1, 7, lambda q: isinstance(q, (list, tuple)) and len(q) in (3, 4) and WHEN(q[0]) and SAY(16)(q[1]) and num(q[2]) and 0 <= q[2] <= 1e9 and (len(q) == 3 or q[3] is None or SAY(20)(q[3])), 'is a list of 1 to 7 tiers, each [second, name, value] or [second, name, value, sum]'), 'number': N(1, 90, True), 'take': N(.1, 5), 'digits': N(0, 2, True)},
    hud_gauge={'values': LIST(1, 40, lambda q: isinstance(q, (list, tuple)) and len(q) == 2 and WHEN(q[0]) and num(q[1]) and 0 <= q[1] <= 1e6, 'is a list of [second of the film, value]'), 'style': ONE('hearts', 'percent', 'ticks'), 'of': N(1, 1e6), 'text': W(14), 'way': ONE('up', 'across')},
    hud_place={'items': LIST(2, 3, lambda q: isinstance(q, (list, tuple)) and len(q) == 2 and SAY(24)(q[0]) and num(q[1]) and 0 <= q[1] <= 1e9, 'is a list of 2 or 3 [name, value], the winner first'), 'hits': LIST(2, 3, WHEN, 'is a list with a second for each place, the last place first'), 'unit': W(3), 'digits': N(0, 2, True), 'icon': ICON},
    ability_title={'items': LIST(1, 9, lambda q: isinstance(q, (list, tuple)) and len(q) == 2 and WHEN(q[0]) and SAY(24)(q[1]), 'is a list of 1 to 9 [second, name]'), 'title': W(12), 'number': N(1, 90, True), 'count': YES, 'icons': LIST(1, 9, lambda q: q is None or ICON[0](q), 'is a list of icon names, null for none')},
    hud_ask={'do': (lambda v: LIST(1, 3, lambda q: isinstance(q, str) and q in ASKS, '')[0](v) and len(set(v)) == len(v), 'is a list of 1 to 3 different ones of ' + ' '.join(ASKS)), 'press': LIST(1, 3, WHEN, 'is a list with a second, or words that are said, for each button'), 'style': ONE('game', 'clean')})
SIZE = N(.6, 1.4); ALL = {'x': N(0, 1), 'y': N(0, 1), 'size': SIZE}; FREE = H.FREE
NEED = dict(comment_card=('text',), comment_wall=('text', 'items'), hud_craft=('items', 'result'), hud_tier=(), hud_gauge=('values',), hud_place=('items',), ability_title=('items',), hud_ask=('do',))


def times(g, sec):
    """[(level, message)]: does it fit into its seconds?"""
    k = g['kind']; o = []; T = marks(g, sec)
    if sec < LEAST[k] - .05: o.append(('WARN', f'{k} for {sec:.1f} s is too short to read. At least {LEAST[k]:.1f} s: give it "dur" or "until"'))
    if sec > LONGEST[k] + .05: o.append(('WARN', f'{k} for {sec:.1f} s wears out. At most {LONGEST[k]:.1f} s'))
    if T and max(T) >= sec: o.append(('FAIL', f'second {max(T):.2f} lies behind the end of the graphic, which stays {sec:.2f} s'))
    elif T and max(T) > sec - .3 and k != 'hud_gauge': o.append(('WARN', f'the last thing happens at {max(T):.2f} s and the graphic leaves at {sec:.2f} s: give it more time'))
    if k == 'comment_wall':
        w, e, hit = wall_times(g, sec); last = w + (len(g['items']) - 1) * e + FALL
        if e < .04 or last > hit - .1: o.append(('FAIL', f'{len(g["items"])} cards do not land before the blow at {hit:.2f} s: more seconds, a smaller "every" or fewer cards'))
        if sec - hit > GONE + .1: o.append(('WARN', f'the blow is over {sec - hit - GONE:.1f} s before the end: nothing is to be seen then'))
        elif sec - hit < GONE - .05: o.append(('FAIL', f'the blow at {hit:.2f} s needs {GONE} s and the graphic ends at {sec:.2f} s'))
    if k == 'hud_ask' and min(T) < .3: o.append(('WARN', f'a button is pressed at {min(T):.2f} s, before anybody has seen it. If the word was said earlier in the film too, name the right one: "like#2"'))
    if k == 'ability_title':
        for a, b in zip(T, [*T[1:], sec]):
            if b - a < .9: o.append(('WARN', f'the name from {a:.2f} s on stands only {b - a:.2f} s. A name needs 0.9 s'))
    if k == 'hud_tier':
        for a, b in zip(T, [*T[1:], sec]):
            if b - a < .7: o.append(('WARN', f'the tier from {a:.2f} s on stands only {b - a:.2f} s. It needs 0.7 s'))
    return o


def check(V, P, g):
    """[(level, message)] for one graphic."""
    o = []; k = g['kind']; fail = lambda m: o.append(('FAIL', m)); F = {**FIELDS[k], **ALL}
    if k == 'hud_tier' and not g.get('steps'): [fail(f'hud_tier needs {f}, or "steps" for several tiers: {f} {F[f][1]}') for f in ('name', 'to') if f not in g]
    for f in NEED[k]:
        if f not in g: fail(f'{k} needs {f}: {f} {F[f][1]}')
    for f, v in g.items():
        if f in F:
            if not F[f][0](v): fail(f'{f} {F[f][1]}')
        elif f == 'name' and k.startswith('comment'): o.append(('WARN', 'the name of a viewer is never shown. Take it out of the file: "seed" changes the round picture and the bar'))
        elif f not in FREE and not str(f).startswith('_') and (k, f) != ('hud_ask', 'ask'): o.append(('WARN', f'{k} has no field {f}. It has ' + ' '.join(F)))
    if g.get('color') is not None:
        q = S.colour(V, g['color']) if isinstance(g['color'], str) else None
        if q is None: fail('color is one of ' + ' '.join(V.COL) + ' or #rrggbb')
        elif contrast(q, UPPER) < 4.5: fail(f'color {g["color"]} is too dark: {contrast(q, UPPER):.1f} to 1 on the dark plate, 4.5 is needed')
    if 'dur' in g and not (num(g['dur']) and .1 <= g['dur'] <= 600): fail('dur is a number of seconds from 0.1')
    if any(l == 'FAIL' for l, _ in o): return o
    try: T = seconds(g)
    except ValueError as e: fail(str(e)); return o
    if k == 'hud_ask' and T and len(T) != len(g['do']): fail(f'press needs {len(g["do"])} seconds, one for each button')
    if k == 'hud_ask' and len(set(T)) < len(T): fail('two buttons are pressed in the same moment: give each its own second or word')
    elif k != 'hud_ask' and (T != sorted(T) or len(set(T)) < len(T) and k != 'comment_card'): fail('the seconds go up, each later than the one before')
    if k == 'comment_card' and 'words' in g and len(g['words']) != len(g['text'].split()): fail(f'words needs a second for each of the {len(g["text"].split())} words')
    if k == 'hud_craft':
        n = sum(t is not None for t in g['items'])
        if not n: fail('items: at least one slot is filled')
        if 'hits' in g and len(g['hits']) != n + 1: fail(f'hits needs {n + 1} seconds: one for each of the {n} filled slots and one for the result')
        for t in (*g['items'], g['result']):
            if is_file(t) and not os.path.isfile(V.rel(P, t) if '_dir' in P or os.path.isabs(t) else t): fail(f'there is no picture {t}')
    if k == 'hud_place' and 'hits' in g and len(g['hits']) != len(g['items']): fail(f'hits needs {len(g["items"])} seconds, one for each place')
    if k in ('hud_tier', 'ability_title') and raw(g) and raw(g)[0] != 0: fail('the first one starts at second 0: it comes with the graphic')
    if k == 'ability_title' and len(g.get('icons', [])) > len(g['items']): fail('there are more icons than names')
    if k == 'hud_gauge':
        st = g.get('style', 'hearts'); of = g.get('of', dict(hearts=5, percent=100, ticks=10)[st]); most = dict(hearts=10, percent=1e6, ticks=20)[st]
        if of != int(of) or of > most: fail(f'{st}: "of" is a whole number up to {most:g}')
        if any(q[1] > of for q in g['values']): fail(f'values are at most "of", which is {of:g}')
        if st == 'hearts' and any(q[1] * 2 != int(q[1] * 2) for q in g['values']): fail('hearts are whole or half: 3 or 3.5')
        if st == 'ticks' and any(q[1] != int(q[1]) for q in g['values']): fail('ticks are whole: 7 of 10')
    if any(l == 'FAIL' for l, _ in o): return o
    sec = g['dur'] if 'dur' in g and 'until' not in g else max([3., *(t + 1. for t in T)]); t = H.close(lights(g, sec))
    if t is not None: fail(f'more than three hits in the second from {t:.2f} s: too much flicker')
    if 'dur' in g and 'until' not in g: o += times(g, sec)
    if any(l == 'FAIL' for l, _ in o): return o
    try:
        font = V.font_file(P)
        if k == 'comment_wall': K = Kit(V, P, {**g, 'kind': 'comment_card', 'words': None, '_t': []}, font, sec); make_kit(K, comment_card); K2 = Kit(V, P, g, font, sec); heap(K2); K.cuts += K2.cuts; x0, y0, x1, y1 = WALL
        else: K, w, h, _, _, x, y = make(V, P, g, font, sec); x0, y0, x1, y1 = x - w / 2, y - h / 2, x + w / 2, y + h / 2
    except OSError: return o          # the font is not here: voice_cut says so itself
    for t in dict.fromkeys(K.cuts): fail(f'"{t}" does not fit, even with letters of {LOW} px. Say it shorter' + (', or give it a larger size' if g.get('size', 1) < 1 else ''))
    if y0 < BAND[1] * V.H_ and y1 > BAND[0] * V.H_: o.append(('WARN', f'lies in the caption band (y {BAND[0]} to {BAND[1]}). It reaches from {y0 / V.H_:.2f} to {y1 / V.H_:.2f}'))
    if x1 > RIGHT * V.W + 1: o.append(('WARN', f'reaches into the right 12 % where the app has its buttons (x {x1 / V.W:.2f}, keep under {RIGHT})'))
    if min(x0, y0) < 0 or x1 > V.W or y1 > V.H_: fail('does not fit into the picture: give it a smaller size')
    return o


# ---------- the rules of taste, for code that has none
use = {
    'comment_card': 'A film that answers one viewer: his question is the hook.', 'comment_wall': 'Everybody asked for the same thing. Once, at the start.', 'hud_craft': 'Parts become one thing: ingredients, files, steps.',
    'hud_tier': 'The same thing in bigger and bigger steps, each with its value.', 'hud_gauge': 'One number that carries the whole film: lives, how much of the world is done, 7 of 10.', 'hud_place': 'The ending of a comparison: who came third, second, first.',
    'ability_title': 'Several abilities or tools are shown one after the other.', 'hud_ask': 'The voice asks for a like, to subscribe or to follow. Once, on the word.'}
RULES = {'hook': ('comment_card', 'comment_wall', 'ability_title'), 'question': ('comment_card',), 'again': ('comment_wall',), 'work': ('hud_craft',), 'step': ('hud_craft', 'ability_title'), 'list': ('ability_title', 'hud_craft'), 'number': ('hud_tier',), 'result': ('hud_place', 'hud_craft'), 'compare': ('hud_place', 'hud_tier'), 'proof': ('hud_tier',), 'ending': ('hud_place',), 'loss': ('hud_gauge',), 'streak': ('hud_gauge',), 'joke': ('comment_wall',), 'ask': ('hud_ask',)}


def suggest(role, used=(), nth=0):
    """{"hud": kind or None, "why": when to take it} for a line. used = kinds that were in the film already: nothing comes twice."""
    L = [k for k in RULES.get(role, ()) if k not in used]; k = L[nth % len(L)] if L else None; return dict(hud=k, why=use.get(k))


def film(V, P, O_, A, end):
    """What only shows over the whole film. Silent without kinds of this file."""
    import memefx as M
    G = []; o = []; add = lambda *q: o.append(q)
    for i, g in enumerate(P.get('graphics', [])):
        try: a, b = V.span(P, g, O_, end); b > a and G.append((a, b, g, f'graphic {i + 1}'))
        except Exception: pass
    mine = []; T = []
    for a, b, g, n in G:
        k = g.get('kind'); own = k in KINDS
        try:
            if own: L = lights(g, b - a); mine.append((a, b, g, n)); 'dur' not in g and [add(l, n, m) for l, m in times(g, b - a)]
            elif k in H.KINDS: L = H.lights(g, b - a)
            elif k == 'alarm' and num(g.get('rate', 1.7)): L = [(i + .5) * (b - a) / M.pulses(g, max(.1, b - a)) for i in range(M.pulses(g, max(.1, b - a)))]
            else: L = [0.] if k in M.BRIGHT else []
            T += [(a + t, own) for t in L]
        except Exception: continue          # check has said what is wrong with it
    if not mine: return o
    for k in ('comment_wall', 'hud_gauge', 'hud_place', 'hud_ask'):
        if sum(g['kind'] == k for _, _, g, _ in mine) > 1: add('WARN', 'hud', f'{k} comes more than once. Once in a film is enough')
    for a, b, g, n in mine:
        if g['kind'] != 'hud_gauge':
            for c, d, h, m in G:
                if h is not g and h.get('kind') in (*H.KINDS, *KINDS) and h.get('kind') != 'hud_gauge' and (c <= a or h.get('kind') in H.KINDS) and min(b, d) - max(a, c) > .3: add('WARN', n, f'stands together with {m} ({h["kind"]}): one plate at a time')
    T += [(s['_t'], False) for s in A for k in ('flash', 'zoom', 'burst', 'glitch') if s.get(k)]; T.sort()
    for i in range(len(T) - 3):
        if T[i + 3][0] - T[i][0] < 1 - 1e-6 and any(q for _, q in T[i:i + 4]): add('FAIL', 'flashes', f'more than three changes of light in the second from {T[i][0]:.2f} s, hud2 graphics counted in'); break
    return o


if __name__ == '__main__':
    print('\n'.join(f'{k:9} {", ".join(L)}' for k, L in RULES.items())); print(); print('\n'.join(f'{k:14} {v}' for k, v in use.items()))
