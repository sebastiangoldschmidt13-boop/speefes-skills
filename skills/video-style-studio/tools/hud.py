"""Game HUD graphics for a short film: health, level, timer, combo and so on, tied to a word ("at"). Own design, everything is drawn here. V is voice_cut.

PLATES  stand at a place:      hud_health hud_xp hud_toast hud_quest hud_timer hud_versus hud_counter hud_combo hud_alert hud_selection
POINTS  belong to a point:     hud_damage hud_target hud_arrow hud_cursor          they need x and y
Called like memefx.py: draw, area, sounds, check, film, suggest. Icons come from stickers.py by name.
Built in: letters at least 34 px high with a dark edge, in and out in 5 to 8 frames, one flash for one hit, nothing in the caption band or the right 12 % unless you put it there (check warns).
"from" and "to" are the numbers a kind runs between; "start" and "end" mean the same, as in count and timer.
python hud.py    when to take what.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math
import numpy as np, cv2
import overlay as O, stickers as S

PLATES = tuple('hud_' + k for k in ('health', 'xp', 'toast', 'quest', 'timer', 'versus', 'counter', 'combo', 'alert', 'selection')); POINTS = ('hud_damage', 'hud_target', 'hud_arrow', 'hud_cursor'); KINDS = PLATES + POINTS
PLACE = dict(hud_health=(.5, .17), hud_xp=(.5, .19), hud_toast=(.5, .17), hud_quest=(.5, .3), hud_timer=(.5, .185), hud_versus=(.5, .19), hud_counter=(.5, .28), hud_combo=(.5, .3), hud_alert=(.5, .205), hud_selection=(.5, .46))
LEAST = dict(hud_health=1.2, hud_xp=1.4, hud_toast=1.2, hud_quest=1.5, hud_timer=1.2, hud_versus=1.4, hud_counter=1.2, hud_combo=1., hud_alert=.9, hud_selection=1.2, hud_damage=.6, hud_target=.9, hud_arrow=.7, hud_cursor=.9)          # seconds, below that nobody can read it
LONGEST = dict(hud_health=5., hud_xp=4., hud_toast=3.5, hud_quest=12., hud_timer=15., hud_versus=8., hud_counter=4., hud_combo=5., hud_alert=2.5, hud_selection=4., hud_damage=5., hud_target=4., hud_arrow=3.5, hud_cursor=4.)
BAND = (.62, .84); RIGHT = .88          # the captions and the buttons of the app: keep out
INK = (16, 18, 28); UPPER = (27, 31, 47); SLOT = (52, 58, 84); LINE = (96, 106, 146); WHITE = (255, 255, 255); SOFT = (190, 198, 220); DONE = (150, 160, 186); GREEN = (86, 214, 116); PAD = 36; LOW = 34; WIDE = 800          # LOW: smallest height of a capital letter, WIDE: widest plate, both in pixels
clamp, back, out, smooth = O.clamp, O.back, O.out, O.smooth


def lum(c): return sum(k * (v / 3294.6 if v <= 10.31 else ((v / 255 + .055) / 1.055) ** 2.4) for k, v in zip((.2126, .7152, .0722), c))
def contrast(a, b): a, b = sorted((lum(a), lum(b))); return (b + .05) / (a + .05)
def ends(g, a, b): return g.get('from', g.get('start', a)), g.get('to', g.get('end', b))
def num(v): return isinstance(v, (int, float)) and not isinstance(v, bool)
def plain(v, digits=0): return f'{v:,.{digits}f}'
def mix(a, b, k): return tuple(round(x + (y - x) * k) for x, y in zip(a, b))


# ---------- tools. All pictures are premultiplied RGBA
def on(o, q, x, y, al=1.):
    """q onto the frame or onto another picture, top left at x y."""
    x, y = round(x), round(y); h, w = q.shape[:2]; H, W = o.shape[:2]; a, b, c, d = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
    if a >= b or c >= d or al <= .004: return
    s = q[a - y:b - y, c - x:d - x]; r = o[a:b, c:d]; n = r.shape[2]; s = cv2.convertScaleAbs(s, alpha=al) if al < 1 else np.ascontiguousarray(s)
    r[:] = cv2.add(cv2.multiply(r, cv2.merge([255 - s[..., 3]] * n), scale=1 / 255), s if n == 4 else s[..., :3])


def put(im, q, at, al=1.):
    """q turned and k times as big, its middle at cx cy: at = [(cx, cy, k, degrees)]. Like overlay.put, in whole numbers and so a good deal faster."""
    (cx, cy, k, a), = at; h, w = q.shape[:2]
    if k <= .02 or al <= 0: return
    c, d = abs(math.cos(math.radians(a))) * k, abs(math.sin(math.radians(a))) * k; e = (w * c + h * d) / 2 + 1; f = (w * d + h * c) / 2 + 1; x0, y0 = max(0, math.floor(cx - e)), max(0, math.floor(cy - f)); x1, y1 = min(im.shape[1], math.ceil(cx + e)), min(im.shape[0], math.ceil(cy + f))
    if x1 <= x0 or y1 <= y0: return
    m = cv2.getRotationMatrix2D((w / 2, h / 2), a, k); m[:, 2] += (cx - w / 2 - x0, cy - h / 2 - y0); on(im, cv2.warpAffine(q, m, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR), x0, y0, al)


def cut(polys, col, ink=6, rim=5, shade=True):
    """A thing cut out of polygons: flat colour with a darker side, dark edge, white rim. (picture, x and y of the point 0 0 in it)."""
    P = [np.asarray(p, float) for p in polys]; e = ink + rim + 2; lo = np.floor(np.min([p.min(0) for p in P], 0)) - e; hi = np.ceil(np.max([p.max(0) for p in P], 0)) + e; w, h = (hi - lo).astype(int); k = 3 if max(w, h) < 260 else 2; m = np.zeros((h * k, w * k), np.uint8)
    for p in P: cv2.fillPoly(m, [np.round((p - lo) * k * 16).astype(np.int32)], 255, cv2.LINE_8, 4)
    far = cv2.distanceTransform(255 - m, cv2.DIST_L2, 5); m = m > 0; o = np.zeros((h * k, w * k, 4), np.uint8); o[far <= (ink + rim) * k] = 255; o[far <= ink * k] = (*INK, 255); o[m] = (*col, 255)
    if shade: d = max(1, round(.05 * min(w, h) * k)); o[m & ~S.move(m, -d)] = (*S.shade(col), 255); i = S.move(m, d // 2) & m; o[i & ~S.move(i, max(2, d // 2))] = (*S.light(col), 255)
    return cv2.resize(o, (w, h), interpolation=cv2.INTER_AREA), -lo[0], -lo[1]


def burst(r, n, deep=.72, turn=0.): return [(math.cos(a) * q, math.sin(a) * q) for i in range(2 * n) for a, q in [(math.pi * i / n + turn, r * (1 if i % 2 == 0 else deep))]]
def heart(r): t = np.linspace(0, 2 * math.pi, 90, False); return np.stack([np.sin(t) ** 3 * 16, -(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t)) - 2.5], 1) * r / 16


class Kit:
    """What a graphic needs while it is on: size, font, its pictures."""
    def __init__(s, V, P, g, font, sec):
        s.V, s.P, s.g, s.font, s.sec = V, P, g, font, sec; s.z = g.get('size', 1.); s.fps = P.get('fps', 30); s.n = min(clamp(round(.2 * s.fps), 5, 8), max(1, sec * s.fps / 2.5)); s.mc = V.is_mc(P); s.words = {}; s.cuts = []
        s.col = lambda d: S.colour(V, g['color']) if g.get('color') is not None else V.COL.get(d, d)
        s.live = max(.1, sec - (s.n + 1) / s.fps)          # seconds until it starts to leave

    def rad(s, r): return 6 if s.mc else r          # a film with block letters gets square plates
    def text(s, t, h, col=WHITE, wide=9999.):
        """(picture, y of the middle of a capital letter in it). Too wide: smaller, down to LOW, then cut off."""
        t = str(t); key = (t, h, col, wide)
        if key in s.words: return s.words[key]
        L = lambda t, h: s.V.letters(t, h, tuple(col), s.font); h = max(LOW, round(h * s.z)); q = L(t, h)
        while q.shape[1] > wide and h > LOW: h = max(LOW, min(h - 1, int(h * wide / q.shape[1]))); q = L(t, h)
        if q.shape[1] > wide:
            s.cuts.append(t); c = t
            while len(c) > 1 and q.shape[1] > wide: c = c[:-1].rstrip(' .'); q = L(c + '..', h)
        y = np.nonzero((L('H', h) if col == WHITE else s.V.letters('H', h, WHITE, s.font))[..., :3].min(2).max(1) > 200)[0]; s.words[key] = O.premult(q), (y[0] + y[-1] + 1) / 2; return s.words[key]

    def plate(s, w, h, line=LINE, r=28):
        """A dark plate with its shadow, upper half a little lighter."""
        q = s.V.box(w, h, INK, line, s.rad(min(r, h // 2)), 4, 244); e = 4; m = (q[..., :3] == INK).all(2); m[h // 2:] = False; m[:e] = False; q[m, :3] = UPPER; return O.premult(O.shadow(q, PAD))
    def icon(s, name, n, col=None): return O.premult(np.array(S.draw(S.named(name), max(24, round(n)), col)))

    def on(s, o, q, x, y, al=1.): on(o, q, x + PAD, y + PAD, al)
    def mid(s, o, q, x, y, k=1., al=1.):
        """The middle of q at x y, k times as big."""
        if k <= .02: return
        if abs(k - 1) > .004: q = cv2.resize(q, (max(1, round(q.shape[1] * k)), max(1, round(q.shape[0] * k))), interpolation=cv2.INTER_LINEAR)
        s.on(o, q, x - q.shape[1] / 2, y - q.shape[0] / 2, al)
    def say(s, o, word, x, y, side='l', al=1., k=1.):
        """A text: x is its left end, middle or right end, y the middle of its capitals."""
        q, m = word
        if abs(k - 1) > .004: q = cv2.resize(q, (max(1, round(q.shape[1] * k)), max(1, round(q.shape[0] * k))), interpolation=cv2.INTER_LINEAR); m *= k
        s.on(o, q, x - q.shape[1] * {'l': 0, 'c': .5, 'r': 1}[side], y - m, al)

    def pop(s, v, much=2.): return max(0., back((v * s.fps + 1) / s.n, much)) if v >= -1e-6 else 0.          # 0 to 1 in n frames, a little past it
    def bump(s, v, much): return 1 + much * math.exp(-11 * v) * math.cos(16 * v) if v >= 0 else 1.
    def fill(s, w, h, col):
        """The inside of a bar: three tones."""
        q = s.V.box(w, h, col, None, s.rad(h // 2) if not s.mc else 0, 0, 255); a = q[..., 3:].copy(); q[:round(h * .36), :, :3] = mix(col, WHITE, .38); q[h - round(h * .22):, :, :3] = S.shade(col); return O.premult(np.dstack([q[..., :3], a]))
    def track(s, o, x, y, w, h):
        """The empty bar with its dark edge, onto o."""
        s.on(o, O.premult(s.V.box(w + 12, h + 12, (8, 9, 15), LINE, s.rad(h // 2 + 6), 3, 255)), x - 6, y - 6); s.on(o, O.premult(s.V.box(w, h, SLOT, None, 0 if s.mc else h // 2, 0, 255)), x, y)
    def notches(s, w, h, n):
        """Slanted marks over a bar."""
        o = np.zeros((h, w, 4), np.uint8); [cv2.line(o, (round(w * i / n + h * .14) * 8, 0), (round(w * i / n - h * .14) * 8, h * 8), (*[round(v * .55) for v in INK], 140), 3, cv2.LINE_AA, 3) for i in range(1, n)]; return o


def leaving(K, u): return clamp((K.n + 1 - (K.sec - u) * K.fps) / (K.n + 1))          # 0 while it stands, below 1 in its last frame
def tone(k): return (86, 214, 116) if k > .5 else (255, 158, 54) if k > .25 else (242, 66, 66)


# ---------- the plates. Each gives (width, height, what never changes, what is drawn on it at second u). The last one may return (dx, dy, size) for the whole plate
def health(K):
    g, V = K.g, K.V; bar = g.get('style', 'hearts') == 'bar'; of = g.get('of', 100 if bar else 5); a, b = ends(g, of, 0); t0 = g.get('wait', min(.4, K.sec * .28)); lab = K.text(str(g['text']).upper(), 38, SOFT, 660) if g.get('text') else None; top = round(62 * max(1, K.z)) if lab else 0
    shake = lambda v: (11 * math.exp(-8 * v) * math.sin(v * 62), 4 * math.exp(-8 * v) * math.sin(v * 47), 1.) if v >= 0 and b < a else (0, 0, 1.); low = 0 < b <= .3 * of
    if not bar:
        n = int(of); c = min(104 * K.z, (WIDE - 48) / n); w, h = max(round(n * c + 48), lab[0].shape[1] + 48 if lab else 0), round(c + 40 + top); base = K.plate(w, h); x0 = (w - n * c) / 2; y0 = top + 20 + c / 2; r = c * .37; lab and K.say(base, lab, w / 2, 20 + top * .42, 'c'); col = K.col((242, 58, 78)); e = max(3, c * .055)
        full, empty, white = (cut([heart(r)], q, e, e * .8, shade=q is not WHITE)[0] for q in (col, SLOT, WHITE)); W = full.shape[1]; part = lambda q, p, s: q[:, round(W * clamp(p)):round(W * clamp(s))]
        for i in range(n): K.mid(base, empty, x0 + (i + .5) * c, y0)
        def live(o, u):
            v = u - t0; stay = min(a, b) if v >= 0 else a; beat = 1 + .1 * max(0., math.sin(2 * math.pi * 1.4 * v)) if low and v > .5 else 1.
            for i in range(n):
                x = x0 + (i + .5) * c - W / 2; y = y0 - full.shape[0] / 2; k = clamp(stay - i)
                if k >= 1: K.mid(o, full, x + W / 2, y0, beat)
                elif k > 0: K.on(o, part(full, 0, k), x, y)
                p, s = clamp(min(a, b) - i), clamp(max(a, b) - i)
                if v < 0 or p >= s: continue
                if b < a: j = max(0., v - .1); al = 1 - clamp((j - .12) / .28); K.on(o, part(white if v < .1 else full, p, s), x + W * p + 18 * j, y - 60 * j + 620 * j * j, al)          # white for three frames, then it drops off
                else: q = v - .07 * (i - int(a)); q >= 0 and (K.mid(o, full, x + W / 2, y0, .5 + .5 * K.pop(q, 3.)) if p == 0 and s == 1 else K.on(o, part(full, p, s), x + W * p, y))
            return shake(v)
        return w, h, base, live
    bw, bh = round(520 * K.z), round(56 * max(.7, K.z)); num_ = lambda v: K.text(plain(math.ceil(v - 1e-6)), 58); nw = max(num_(q)[0].shape[1] for q in (a, b, of)); ic = round(104 * K.z); bw = min(bw, WIDE - ic - nw - 70); w, h = ic + bw + nw + 66, max(ic, bh) + 32 + top; base = K.plate(w, h); x0, y0 = ic + 24, top + (h - top) / 2 - bh / 2; lab and K.say(base, lab, x0, 20 + top * .42)
    K.track(base, x0, y0, bw, bh); F = {q: K.fill(bw, bh, q) for q in {K.col(tone(k)) for k in (1, .4, .1)}}; lost, white = K.fill(bw, bh, (255, 170, 160)), K.fill(bw, bh, WHITE); N = K.notches(bw, bh, 10); H = cut([heart(ic * .36)], (242, 58, 78), 5, 4)[0]
    def live(o, u):
        v = u - t0; k = smooth((v - .12) / .35) if v > 0 else 0.; now = a if v < 0 else b if b < a else a + (b - a) * k; p = round(bw * clamp(now / of)); trail = round(bw * clamp((a + (b - a) * k) / of)) if v >= 0 and b < a else p
        K.on(o, F[K.col(tone(now / of))][:, :p], x0, y0); trail > p and K.on(o, (white if v < .1 else lost)[:, p:trail], x0 + p, y0); K.on(o, N, x0, y0); K.say(o, num_(a + (b - a) * k), w - 24, y0 + bh / 2, 'r')
        K.mid(o, H, 14 + ic / 2, y0 + bh / 2, (1 + .1 * max(0., math.sin(2 * math.pi * 1.4 * v)) if low and v > .5 else 1.) * K.bump(v, .25)); return shake(v)
    return w, h, base, live


def full_at(g, sec):
    """(seconds until the bar starts, seconds it fills, does it reach the top)."""
    of = g.get('of', 100); a, b = ends(g, 0, of); t = min(.25, sec * .15); return t, min(g.get('take', min(1., sec * .4)), max(.1, sec - t - .5)), b >= of
def xp(K):
    g = K.g; of = g.get('of', 100); a, b = ends(g, 0, of); t0, take, up = full_at(g, K.sec); col = K.col('a'); lv = g.get('level'); d = round(142 * K.z); bw, bh = min(round(520 * K.z), WIDE - d - 60), round(50 * max(.7, K.z)); hp = max(d + 24, bh + 100); top = round(150 * max(.8, K.z)) if up else 0; w, h = d + bw + 56, hp + top
    base = np.zeros((h + 2 * PAD, w + 2 * PAD, 4), np.uint8); on(base, K.plate(w, hp), 0, top); x0, y0 = d + 28, top + hp - bh - 28; K.track(base, x0, y0, bw, bh); F, G = K.fill(bw, bh, col), K.fill(bw, bh, mix(col, WHITE, .55)); N = K.notches(bw, bh, 10); K.say(base, K.text('XP', 40, SOFT), x0, top + (hp - bh - 22) / 2)
    hexa = [(math.cos(math.pi / 6 + math.pi / 3 * i) * d * .42, math.sin(math.pi / 6 + math.pi / 3 * i) * d * .42) for i in range(6)]; H = cut([hexa], mix(col, INK, .62), 6, 5)[0]; star = K.icon('star', d * .6); done = K.text(str(g.get('text', 'LEVEL UP')).upper(), 88, K.V.COL['y'], w - 20); sh = [K.icon('star', 70 * K.z)] if done[0].shape[1] < w - 170 * K.z else []; bx, by = 14 + d / 2, top + hp / 2
    def live(o, u):
        v = u - t0; f = smooth(v / take); p = round(bw * clamp((a + (b - a) * f) / of)); j = v - take if up else -1.; K.on(o, (F if not 0 <= j < .1 else G)[:, :p], x0, y0); K.on(o, N, x0, y0); K.say(o, K.text(f'{plain(a + (b - a) * f)} / {plain(of)}', 40, WHITE, bw * .74), x0 + bw, top + (hp - bh - 22) / 2, 'r')
        k = K.bump(j, .4); K.mid(o, H, bx, by, min(1.18, k)); K.say(o, K.text(lv + (j >= 0), 62, WHITE, d * .74), bx, by, 'c', 1., min(1.18, k)) if lv is not None else K.mid(o, star, bx, by, min(1.18, k))
        if j >= 0:
            e = K.pop(j, 2.4); K.say(o, done, w / 2, top * .5, 'c', min(1., e), max(.05, .4 + .6 * e)); x = done[0].shape[1] / 2 + 44 * K.z
            for q in sh: [K.mid(o, q, w / 2 + s * (x + 10 * (e - 1)), top * .5 - 4 * math.sin(5 * j + s), max(.05, K.pop(j - .06, 2.6))) for s in (-1, 1)]
        return 0, 0, 1 + .05 * math.exp(-9 * j) * math.sin(24 * j) if j >= 0 else 1.
    return w, h, base, live


def toast(K):
    g = K.g; col = K.col('y'); d = round(150 * K.z); room = WIDE - d - 70; A, B = K.text(str(g.get('title', 'Achievement')).upper(), 38, col, room), K.text(g['text'], 54, WHITE, room); w, h = d + 62 + max(A[0].shape[1], B[0].shape[1]), d + 32; base = K.plate(w, h, r=34); K.on(base, O.premult(K.V.box(d, d, mix(col, INK, .58), col, K.rad(24), 5, 255)), 16, 16); I = K.icon(g.get('icon', 'trophy'), d * .82); half = 28 * max(1., K.z) + 8
    def live(o, u):
        v = u - 4 / K.fps; e = K.pop(v, 3.); K.mid(o, I, 16 + d / 2, 16 + d / 2, e)
        for q, y, t in ((A, h / 2 - half, 2), (B, h / 2 + half, 3)): p = clamp((u * K.fps + 1 - t) / 5); K.say(o, q, d + 38 + 26 * (1 - out(p)), y, 'l', p)
    return w, h, base, live


def ticks(g): return [v if num(v) else None for v in (list(g.get('done', [])) + [None] * len(g['items']))[:len(g['items'])]]
def quest(K):
    g = K.g; T = ticks(g); n = len(g['items']); rh = round(78 * max(.85, K.z)); c = round(50 * max(.8, K.z)); room = WIDE - c - 84; col = K.col('y'); title = K.text(str(g.get('title', 'Quest')).upper(), 44, col, room - 60); R = [K.text(t, 42, WHITE, room) for t in g['items']]; D = [K.text(t, 42, DONE, room) for t in g['items']]
    head = round(84 * max(.85, K.z)); count = lambda k: K.text(f'{k}/{n}', 44); w = max(max(r[0].shape[1] for r in R) + c + 84, title[0].shape[1] + count(n)[0].shape[1] + 100); h = head + n * rh + 18; base = K.plate(w, h); K.say(base, title, 28, head * .54); cv2.line(base, (PAD + 28, PAD + head - 4), (PAD + w - 28, PAD + head - 4), (*LINE, 255), 3)
    for i in range(n): K.on(base, O.premult(K.V.box(c, c, SLOT, LINE, K.rad(12), 4, 255)), 28, head + (i + .5) * rh - c / 2)
    I = K.icon('check', c * 1.35)
    def live(o, u):
        done = sum(t is not None and u >= t for t in T); last = max((u - t for t in T if t is not None and u >= t), default=9.); near = min((u - t for t in T if t is not None and u >= t), default=9.); K.say(o, count(done), w - 28, head * .54, 'r', 1., K.bump(near, .3) if near < .5 else 1.)
        for i, t in enumerate(T):
            y = head + (i + .5) * rh; v = u - t if t is not None else -1.; x = 28 + c + 22
            if v < 0: K.say(o, R[i], x, y); continue
            K.say(o, D[i], x, y); L = (D[i][0].shape[1] - 6) * out((v * K.fps + 1) / 6); cv2.line(o, (round(PAD + x + 3), round(PAD + y)), (round(PAD + x + 3 + L), round(PAD + y)), (*GREEN, 255), 6, cv2.LINE_AA); K.mid(o, I, 28 + c / 2 + 3, y - 4, K.pop(v, 3.4))
    return w, h, base, live


def clock(v, digits, minutes):
    if minutes: q = math.ceil(v - 1e-6); return f'{q // 60}:{q % 60:02d}'
    return plain(math.ceil(v - 1e-6) if not digits else v, digits)
def timing(g, sec):
    """(from, to, seconds it runs): without "take" the end stands for a moment before the plate leaves."""
    a, b = ends(g, 10, 0); return a, b, min(g.get('take', max(.3, sec - .5)), max(.1, sec))
def timer(K):
    g = K.g; a, b, take = timing(g, K.sec); d = g.get('digits', 0); m = max(a, b) >= 60; red = g.get('red', 3) if a > b else -1; col, hot = K.col('w'), K.V.COL['r']; wide = max(K.text(clock(v, d, m), 128, col)[0].shape[1] for v in (a, b, *([10 ** len(str(int(max(a, b)))) - 1] if not m else [])))
    lab = K.text(str(g['text']).upper(), 38, SOFT, 600) if g.get('text') else None; ic = round(132 * K.z); top = round(58 * max(1, K.z)) if lab else 0; w = max(ic + wide + 76, lab[0].shape[1] + 60 if lab else 0); h = top + round(200 * max(.6, K.z)) + 34; A, B = K.plate(w, h), K.plate(w, h, hot); bw = w - 60; yb = h - 34; ym = top + (yb - top) / 2 + (4 if lab else 0); x0 = (w - ic - wide - 20) / 2
    for o in (A, B): lab and K.say(o, lab, w / 2, 10 + top * .5, 'c'); K.track(o, 30, yb, bw, 14)
    I, J = K.icon('stopwatch', ic), K.icon('stopwatch', ic, (242, 66, 66)); F = {c: O.premult(K.V.box(bw, 14, c, None, K.rad(7), 0, 255)) for c in (GREEN, hot)}; every = take / max(1e-6, abs(a - b))
    def live(o, u):
        k = clamp(u / take); v = a + (b - a) * k; s = v <= red + 1e-6
        if s: o[:] = B
        since = (u % every) if k < 1 else u - take; z = 1 + (.2 if s else .1) * math.exp(-12 * since) if every >= .25 or k >= 1 else 1.; K.mid(o, J if s else I, x0 + ic / 2, ym); K.say(o, K.text(clock(v, d, m), 128, hot if s else col), x0 + ic + 20 + wide / 2, ym, 'c', 1., z); K.on(o, F[hot if s else GREEN][:, :max(0, round(bw * (1 - k if a > b else k)))], 30, yb)
        return (5 * math.exp(-9 * since) * math.sin(70 * since), 0, 1.) if s and every >= .25 else None
    return w, h, A, live


def keys(g, sec):
    """[[second, left, right], ...] of versus."""
    v = g['values']; return [list(q) for q in v] if isinstance(v[0], (list, tuple)) else [[min(.25, sec * .15), 0, 0], [min(.25, sec * .15) + g.get('take', min(1., sec * .45)), *v]]
def versus(K):
    g = K.g; Q = keys(g, K.sec); of = g.get('of', max([100 if max(max(q[1:]) for q in Q) <= 100 else 0] + [max(q[1:]) for q in Q])); cs = [S.colour(K.V, c) for c in g.get('colors', ('a', 'o'))]; w = min(WIDE, round(800 * K.z)); gap = 118; bw, bh = (w - 48 - gap) // 2, round(46 * max(.75, K.z)); d = g.get('digits', 0); rows = round(78 * max(.8, K.z)); foot = round(92 * max(.7, K.z)); h = rows + bh + foot + 30; base = K.plate(w, h); X = (24, w - 24 - bw); y0 = rows + 12; N = [K.text(t, 48, WHITE, bw) for t in g['items']]; E = []
    for i in (0, 1): K.track(base, X[i], y0, bw, bh); K.say(base, N[i], X[i] if not i else X[1] + bw, 10 + rows / 2, 'lr'[i]); E.append(K.fill(bw, bh, cs[i]))
    M = K.notches(bw, bh, 5); B = cut([burst(62, 11, .8)], (242, 66, 66), 5, 5)[0]; vs = K.text('VS', 44); T = K.icon('trophy', 84) if g.get('win') else None; t1 = Q[-1][0]
    def live(o, u):
        v = [float(np.interp(smooth_time(u, Q), [q[0] for q in Q], [q[1 + i] for q in Q])) for i in (0, 1)]
        for i in (0, 1):
            p = round(bw * clamp(v[i] / of)); s = E[i][:, :p] if i else E[i][:, bw - p:]; K.on(o, s, X[i] + (0 if i else bw - p), y0); K.on(o, M if i else M[:, ::-1], X[i], y0); K.say(o, K.text(plain(v[i], d), 64, cs[i], bw), X[i] + (0 if not i else bw), y0 + bh + 6 + foot / 2, 'lr'[i])
        e = K.pop(u - 3 / K.fps, 2.6); e > .1 and (K.mid(o, B, w / 2, y0 + bh / 2, e), K.say(o, vs, w / 2, y0 + bh / 2, 'c', 1., e))
        if T is not None and u >= t1 and v[0] != v[1]: i = int(v[1] > v[0]); s = N[i][0].shape[1] + 50; K.mid(o, T, min(X[0] + s, w / 2 - 50) if not i else max(X[1] + bw - s, w / 2 + 50), 10 + rows / 2, K.pop(u - t1, 3.))
    return w, h, base, live
def smooth_time(u, Q):
    """The second u, slowed down near every key so that the bars start and stop softly."""
    for a, b in zip(Q, Q[1:]):
        if a[0] <= u < b[0]: return a[0] + (b[0] - a[0]) * smooth((u - a[0]) / (b[0] - a[0]))
    return u


def reels(g, sec):
    """[(sign or digit, seconds after which its reel stands)]. The reels stop one after the other, from the left."""
    b = ends(g, 0, 0)[1]; t = plain(b, g.get('digits', 0)); n = sum(c.isdigit() for c in t); T = min(g.get('take', min(1.2, sec * .6)), max(.2, sec - .4)); o = []; i = 0
    for c in t: o.append((c, T * (.5 + .5 * (i + 1) / n) if c.isdigit() else 0.)); i += c.isdigit()
    return o, T
def counter(K):
    g = K.g; R, T = reels(g, K.sec); a = plain(abs(ends(g, 0, 0)[0]), g.get('digits', 0)); start = [int(c) for c in a if c.isdigit()][::-1]; col = K.col('y'); lab = K.text(str(g['text']).upper(), 42, SOFT, 700) if g.get('text') else None; ic = round(120 * K.z) if g.get('icon') else 0; H = 128
    while True:
        D = {WHITE: [K.text(i, H, WHITE) for i in range(10)]}; cw = max(q[0].shape[1] for q in D[WHITE]) + 10; U = K.text(g['unit'], H * .62, col) if g.get('unit') else None; W = {c: cw + 6 if c.isdigit() else K.text(c, H)[0].shape[1] for c, _ in R}; w = sum(W[c] for c, _ in R) + (U[0].shape[1] + 12 if U else 0) + (ic + 14 if ic else 0) + 52
        if w <= WIDE or round(H * K.z) <= LOW: break
        H *= clamp(WIDE / w, .5, .96)
    D[col] = [K.text(i, H, col) for i in range(10)]
    ch = round(max(LOW, H * K.z) * 1.72); top = round(62 * max(1, K.z)) if lab else 0; w = max(w, lab[0].shape[1] + 52 if lab else 0); h = top + ch + 44; base = K.plate(w, h); lab and K.say(base, lab, w / 2, 16 + top * .5, 'c'); y0 = top + 22; x = (w - sum(W[c] for c, _ in R) - (U[0].shape[1] + 12 if U else 0) - (ic + 14 if ic else 0)) / 2
    if ic: K.mid(base, K.icon(g['icon'], ic), x + ic / 2, y0 + ch / 2); x += ic + 14
    def strip(q):
        o = np.zeros((ch * 11, cw, 4), np.uint8)
        for i in range(11): t, m = D[q][i % 10]; on(o, t, (cw - t.shape[1]) / 2, ch * (i + .5) - m)
        return np.concatenate([o, o[ch:2 * ch]])
    Z = {q: strip(q) for q in D}; y = np.abs(np.linspace(-1, 1, ch)); veil = np.zeros((ch, cw, 4), np.uint8); veil[..., 3] = (np.clip((y - .62) / .38, 0, 1) ** 1.3 * 215)[:, None]; C = []; k = sum(c.isdigit() for c, _ in R)
    for c, t in R:
        if c.isdigit(): k -= 1; K.on(base, O.premult(K.V.box(cw, ch, (40, 46, 70), LINE, K.rad(14), 3, 255)), x, y0); s = start[k] if k < len(start) else 0; C.append((x, t, s, 10 * max(1, round(t * 2.2)) + (int(c) - s) % 10))
        else: K.say(base, K.text(c, H, col), x + W[c] / 2, y0 + ch / 2, 'c')
        x += W[c]
    U and K.say(base, U, x + 8, y0 + ch / 2)
    def live(o, u):
        for x, t, s, far in C:
            q = lambda u: s + far * (1 - (1 - clamp(u / t)) ** 2.2); p = q(u); d = abs(q(u + .5 / K.fps) - q(u - .5 / K.fps)); r = round((p % 10) * ch); z = Z[col if u >= t else WHITE][r:r + ch]
            if u >= t: z = np.array(Z[col][round((p % 10) * ch):][:ch]); j = 14 * math.exp(-16 * (u - t)) * math.sin(30 * (u - t)); z = np.roll(z, round(j), 0)          # it snaps in
            elif d > .12: z = cv2.blur(z, (1, max(1, round(min(d, .8) * ch))))
            K.on(o, z, x, y0); K.on(o, veil, x, y0)
        return 0, 0, 1 + .07 * math.exp(-10 * (u - T)) * math.sin(min(math.pi, 20 * (u - T))) if u >= T else 1.
    return w, h, base, live


def steps(g):
    """The seconds at which the combo climbs."""
    a, b = ends(g, 2, 2); n = int(min(b - a, 98)) + 1; return [float(t) for t in g['hits']][:n] if 'hits' in g else [i * g.get('every', .45) for i in range(n)]
def combo(K):
    g = K.g; T = steps(g); a = int(ends(g, 2, 2)[0]); cols = [WHITE, WHITE, K.V.COL['y'], K.V.COL['y']]; name = str(g.get('text', 'COMBO')).upper(); Q = []; lab = K.text(name, 56, WHITE, 420)
    for i in range(len(T)):
        k = i / max(1, len(T) - 1) if len(T) > 4 else i / 3; c = K.col(cols[min(3, round(k * 3))]); q, m = K.text(f'x{a + i}', 124 * (1 + .55 * min(1., k)), c, 560); r = max(q.shape[1] * .62, q.shape[0] * .74); Q.append((q, m, cut([np.array(burst(r, 9 + 2 * min(i, 4), .8 - .1 * min(1., k), .2 + i)) * (1.12, .86)], mix((70, 80, 220), (196, 30, 60), min(1., k)), 7, 6)[0]))
    w = max(max(q[2].shape[1] for q in Q), lab[0].shape[1]) + 8; hb = max(q[2].shape[0] for q in Q); h = hb + round(56 * max(.7, K.z)) + 20; base = np.zeros((h + 2 * PAD, w + 2 * PAD, 4), np.uint8); P = []
    for q, m, b in Q: o = base.copy(); K.mid(o, b, w / 2, hb / 2); K.on(o, q, w / 2 - q.shape[1] / 2, hb / 2 - m); K.say(o, lab, w / 2, hb / 2 + b.shape[0] / 2 + lab[0].shape[0] / 2 - 2, 'c'); P.append(shade_under(o))
    def live(o, u):
        i = max(0, sum(u >= t - 1e-6 for t in T) - 1); o[:] = P[i]; v = u - T[i]; e = min(.28 + .11 * i, max(.12, WIDE / Q[i][2].shape[1] - 1))
        if i == 0: return None
        f = v * K.fps; s = 1 + e * (1 - f / 3) if f < 3 else 1 - .12 * math.exp(-9 * (v - .1)) * math.cos(26 * (v - .1)); a = (3 + 2.4 * i) * math.exp(-9 * v); return a * math.sin(70 * v), a * math.cos(55 * v), s, (3 + i) * math.exp(-8 * v) * (1 if i % 2 else -1)
    return w, h, base, live
def shade_under(o):
    """A soft shadow below it. The shadow is black: it only adds to the alpha."""
    a = o[..., 3]; m = np.zeros_like(a); m[10:] = a[:-10] // 2; o = o.copy(); o[..., 3] = cv2.add(a, cv2.multiply(cv2.GaussianBlur(m, (0, 0), 9), 255 - a, scale=1 / 255)); return o


def alert(K):
    g = K.g; col = K.col('y'); ic = round(128 * max(.6, K.z)); room = WIDE - 2 * ic - 80; A = K.text(str(g.get('title', 'Warning')).upper(), 92, col, room); B = K.text(g['text'], 44, WHITE, WIDE - 70) if g.get('text') else None; w = min(WIDE, max(A[0].shape[1] + 2 * ic + 80, B[0].shape[1] + 70 if B else 0, round(700 * K.z))); s = round(30 * max(.7, K.z)); hm = max(ic, A[0].shape[0]) + 20; h = 2 * s + hm + (66 * max(.8, K.z) if B else 0) + 28; h = round(h); base = K.plate(w, h, col, 22); per = s * 2; sw = w - 24
    I = K.icon('warning', ic); y1 = 12 + s + 2 + hm / 2; B and K.say(base, B, w / 2, y1 + hm / 2 + 24 * max(.8, K.z), 'c'); Z = np.zeros((s, sw + per, 4), np.uint8); Z[:] = (*INK, 255); [cv2.fillPoly(Z, [np.array([(x, s), (x + s, s), (x + 2 * s, 0), (x + s, 0)], np.int32)], (*col, 255), cv2.LINE_AA) for x in range(-2 * per, sw + per, per)]
    def live(o, u):
        p = round(u * per * 1.1) % per; K.on(o, Z[:, p:p + sw], 12, 12); K.on(o, Z[:, per - p:per - p + sw], 12, h - 12 - s); k = 1 + .05 * math.sin(2 * math.pi * 1.6 * u); v = u - 2 / K.fps; K.say(o, A, w / 2, y1, 'c', 1., k)
        for x in (24 + ic / 2, w - 24 - ic / 2): K.mid(o, I, x, y1, K.pop(v, 3.) * (2 - k))
        a = 13 * math.exp(-7 * u); return a * math.sin(60 * u), 0, 1.
    return w, h, base, live


def hops(g, sec):
    """[seconds at which the light moves on], second of the jump."""
    a, b = int(ends(g, 1, 1)[0]), int(g.get('now', 1)); n = abs(b - a); t = min(.3, sec * .2); step = min(.12, sec * .3 / max(1, n)); return [t + i * step for i in range(1, n + 1)], t + n * step + .06
def selection(K):
    g = K.g; L = g['items']; n = len(L); a, b = int(ends(g, 1, 1)[0]), int(g.get('now', 1)); T, tj = hops(g, K.sec); col = K.col('y'); d = round(min(140 * K.z, (WIDE - 36) / n - 12)); w = n * (d + 12) + 24; big = round(d * 1.3); lift = round(d * .55); top = round(d * .62); lab = K.text(g['text'], 50, WHITE, WIDE - 40) if g.get('text') else None; foot = round(84 * max(.8, K.z)) if lab else 0; w = max(w, lab[0].shape[1] + 48 if lab else 0); h = top + d + 36 + foot
    base = np.zeros((h + 2 * PAD, w + 2 * PAD, 4), np.uint8); on(base, K.plate(w, d + 36 + foot), 0, top); X = [(w - n * (d + 12) + 12) / 2 + i * (d + 12) + d / 2 for i in range(n)]; y0 = top + 18 + d / 2; tile = lambda s, q, l, e: O.premult(K.V.box(s, s, q, l, K.rad(round(s * .2)), e, 255)); slot = tile(d, (40, 46, 70), LINE, 4); lit = tile(d, mix(col, INK, .6), col, 7); I = [K.icon(t, d * .78) if t else None for t in L]
    for i in range(n): K.mid(base, slot, X[i], y0); I[i] is not None and i != b - 1 and K.mid(base, I[i], X[i], y0)
    up = np.zeros((big + 2 * PAD, big + 2 * PAD, 4), np.uint8); q = K.V.box(big, big, mix(col, INK, .55), col, K.rad(round(big * .2)), 9, 255); up = O.premult(O.shadow(q, PAD)); j = K.icon(L[b - 1], big * .8) if L[b - 1] else None; j is not None and on(up, j, PAD + (big - j.shape[1]) / 2, PAD + (big - j.shape[0]) / 2)
    def live(o, u):
        i = a - 1 + (1 if b > a else -1) * sum(u >= t for t in T); v = u - tj
        if v < 0:
            K.mid(o, lit, X[i], y0)
            for m in {i, b - 1}: I[m] is not None and K.mid(o, I[m], X[m], y0)
            return
        e = K.pop(v, 2.6); K.mid(o, up, X[b - 1], y0 - lift * e + 5 * math.sin(4 * v) * clamp(v / .4), d / big + (1 - d / big) * e); p = clamp((v * K.fps + 1) / 5); lab and K.say(o, lab, w / 2, top + d + 30 + foot * .42, 'c', p, .7 + .3 * back(p))
    return w, h, base, live


def make(V, P, g, font, sec):
    """(kit, width, height, still part, moving part, middle x, middle y) of a plate, kept inside the frame."""
    K = Kit(V, P, g, font, sec); w, h, base, live = globals()[g['kind'][4:]](K); fit = lambda v, full, s: clamp(v, s / 2 + 20, full - s / 2 - 20) if s + 40 < full else full / 2; x, y = PLACE[g['kind']]; return K, w, h, base, live, fit(g.get('x', x) * V.W, V.W, w), fit(g.get('y', y) * V.H_, V.H_, h)


def plate(V, P, im, g, u, sec, c, font):
    """Comes in, stands, leaves."""
    if 'made' not in c: c['made'] = make(V, P, g, font, sec)
    K, w, h, base, live, x, y = c['made']; o = base.copy(); dx, dy, s, turn = (*(live(o, u) or (0, 0, 1.)), 0.)[:4]; H, W = o.shape[:2]; x0, y0 = round(x - w / 2) - PAD, round(y - h / 2) - PAD; f = u * K.fps; r = leaving(K, u); slide = g['kind'] in ('hud_toast', 'hud_alert'); side = g.get('enter', 'top' if g['kind'] == 'hud_toast' else 'left')
    def at(f):
        p = clamp((f + 1) / K.n); r = clamp((K.n + 1 - sec * K.fps + f) / (K.n + 1)); q = clamp((r - .2) / .8); X, Y, k = x0 + W / 2 + dx, y0 + H / 2 + dy, s
        if slide:
            e = 1 - back(p, 1.) + q * q * 1.02 - .02 * math.sin(math.pi * clamp(r / .35))
            if side == 'top': Y -= (y + h / 2 + PAD) * e
            else: X -= (x + w / 2 + PAD) * e
        else: k *= (.45 + .55 * back(p, 1.6)) * (1 + .06 * math.sin(math.pi * clamp(r / .35))) * (1 - .55 * q * q)
        return X, Y, k, turn
    al = min(1., (f + 1) / 3) * (1 - clamp((r - .25) / .75) ** 1.5 if not slide else 1.); A = [at(f)]; b = [abs(p - q) * .45 for p, q in zip(at(f - .5)[:2], at(f + .5)[:2])] if slide and (f < 3 or r > .3) else (0, 0)
    if max(b) > 3: n = (round(b[0]) | 1, round(b[1]) | 1); o = cv2.blur(o, (min(n[0], 61), min(n[1], 61)), borderType=cv2.BORDER_CONSTANT)
    if len(A) == 1 and abs(A[0][2] - 1) < .002 and abs(turn) < .05: on(im, o, A[0][0] - W / 2, A[0][1] - H / 2, al)
    else: put(im, o, A, al)


# ---------- the points
def where(V, g): return g['x'] * V.W, g['y'] * V.H_
def strikes(g):
    """[(second, text, critical)]."""
    H = g['hits']; return [(i * g.get('every', .4), h, False) if not isinstance(h, (list, tuple)) else (h[0], h[1], bool(h[2]) if len(h) > 2 else False) for i, h in enumerate(H)]
def lasts(H, i, sec):
    """How long number i stays: the last one until the end."""
    return sec - H[i][0] if i == len(H) - 1 else min(1. if H[i][2] else .85, sec - H[i][0])
def flight(V, g, i, crit, v, w, h, z):
    """Middle of a number v seconds after its hit: thrown up and to the side, critical ones straight up."""
    v = min(v, .65 if crit else .51) if i == len(g['hits']) - 1 else v; x, y = where(V, g); s = (1 if i % 2 == 0 else -1) * (.35 if crit else 1.); return clamp(x + s * (z * (30 + 190 * v) + (0 if crit else w * .32)), w / 2 + 12, V.W - w / 2 - 12), clamp(y - z * (52 + (560 if crit else 480) * v - (430 if crit else 470) * v * v), h / 2 + 12, V.H_ - h / 2 - 12)
def damage(V, P, im, g, u, sec, c, font):
    if 'k' not in c:
        K = c['k'] = Kit(V, P, g, font, sec); c['q'] = []; c['h'] = strikes(g)
        for t, q, crit in c['h']:
            q, m = K.text(q if isinstance(q, str) else plain(q), 150 if crit else 96, V.COL['y'] if crit else K.col('w'), 560); s = np.zeros((q.shape[0] + 2 * PAD, q.shape[1] + 2 * PAD, 4), np.uint8)
            if crit: b = cut([np.array(burst(q.shape[1] * .5 + 58 * K.z, 12, .74)) * (1.05, max(.62, min(1., (q.shape[0] + 70 * K.z) / (q.shape[1] + 60 * K.z))))], (214, 32, 48), 7, 6)[0]; s = np.zeros((max(b.shape[0], q.shape[0]) + 2 * PAD, max(b.shape[1], q.shape[1]) + 2 * PAD, 4), np.uint8); on(s, b, (s.shape[1] - b.shape[1]) / 2, (s.shape[0] - b.shape[0]) / 2)
            on(s, q, (s.shape[1] - q.shape[1]) / 2, s.shape[0] / 2 - m); c['q'].append((t, crit, shade_under(s)))
    K = c['k']
    for i, (t, crit, q) in enumerate(c['q']):
        v = u - t; life = lasts(c['h'], i, sec)
        if not -1e-6 <= v < life: continue
        left = clamp((K.n + 1 - (life - v) * K.fps) / (K.n + 1)); e = K.pop(v, 2.8 if crit else 2.6); x, y = flight(V, g, i, crit, v, q.shape[1] - 2 * PAD, q.shape[0] - 2 * PAD, K.z); a = 9 * math.exp(-8 * v) * math.sin(66 * v) if crit else 0.; put(im, q, [(x + a, y, (.3 + .7 * e) * (1 - .5 * left ** 2), (-7 if i % 2 == 0 else 7) * max(.4, 1 - .4 * v))], min(1., (v * K.fps + 1) / 2) * (1 - left ** 1.5))


def tag(K, t, h=46, wide=520): q, m = K.text(t, h, WHITE, wide); w, H = q.shape[1] + 44, round(max(LOW, h * K.z) * 1.5) + 34; o = K.plate(w, H, r=20); K.say(o, (q, m), 22, H / 2); return o, w, H          # a small plate with one text
def beside(V, g, w, h, r):
    """Where the label of a target stands: up and to the side with more room, inside the clear part."""
    x, y = where(V, g); s = 1 if x + r + 70 + w < RIGHT * V.W else -1 if x - r - 70 - w > 20 else 0; cx = clamp(x + s * (r + 70 + w / 2), 20 + w / 2, RIGHT * V.W - w / 2 - 4); up = -1 if y - r - 60 - h > 20 else 1; return cx, y + up * (r + 44 + h / 2 if not s else r * .72 + h * .3 + 20), s, up
def target(V, P, im, g, u, sec, c, font):
    if 'k' not in c: K = c['k'] = Kit(V, P, g, font, sec); c['tag'] = tag(K, g['text']) if g.get('text') else None
    K = c['k']; r = g.get('radius', .11) * V.W * K.z; x, y = where(V, g); col = K.col('r'); f = u * K.fps; p = back((f + 1) / (K.n + 1), 1.9); end = leaving(K, u); al = min(1., (f + 1) / 3) * (1 - clamp((end - .2) / .8) ** 1.4); locked = u - (K.n + 1) / K.fps; R = r * (1 + 1.15 * (1 - p)) * (1 + .5 * clamp((end - .25) / .75) ** 2 - .06 * math.sin(math.pi * clamp(end / .4))) + (2.5 * math.sin(5 * locked) if locked > 0 else 0); a = math.radians(50 * (1 - p)); C, D = math.cos(a), math.sin(a)
    e = R + 40; w0 = lambda px, py: (x + px * C - py * D, y + px * D + py * C); L = [[w0(sx * R, sy * R * .45), w0(sx * R, sy * R * .8), w0(sx * R * .93, sy * R * .93), w0(sx * R * .8, sy * R), w0(sx * R * .45, sy * R)] for sx in (-1, 1) for sy in (-1, 1)]; wide = max(9, r * .1); lines = [(q, wide) for q in L]; hot = mix(col, WHITE, .75 * (1 - clamp(locked / .12))) if locked > 0 else WHITE
    if locked > 0: k = 7 + 5 * K.pop(locked); lines += [([(x - k, y), (x + k, y)], 6), ([(x, y - k), (x, y + k)], 6)]
    B = [x - e * 1.5, y - e * 1.5, x + e * 1.5, y + e * 1.5]
    if c['tag'] and locked > 0:
        q, w, h = c['tag']; cx, cy, s, up = beside(V, g, w, h, r); A = np.array((x + s * R * .93, y + up * R * .93) if s else (x, y + up * R)); Z = np.array((cx - s * w / 2, cy) if s else (clamp(x, cx - w / 2 + 20, cx + w / 2 - 20), cy - up * h / 2)); k = out((locked * K.fps + 1) / 5); lines.append(([tuple(A), tuple(A + (Z - A) * k)], 6)); B = [min(B[0], cx - w), min(B[1], cy - h), max(B[2], cx + w), max(B[3], cy + h)]
    pen(im, lines, hot, B, al)
    if c['tag'] and locked > 3 / K.fps: v = locked - 3 / K.fps; put(im, q, [(cx, cy, .4 + .6 * K.pop(v, 2.), 0.)], min(1., (v * K.fps + 1) / 3) * (1 - clamp((end - .2) / .8) ** 1.4))
def pen(im, lines, col, box, al=1.):
    """Lines with a dark edge, only inside the box."""
    x0, y0, x1, y1 = max(0, int(box[0])), max(0, int(box[1])), min(im.shape[1], int(box[2]) + 1), min(im.shape[0], int(box[3]) + 1)
    if x1 <= x0 or y1 <= y0 or al <= 0: return
    r = im[y0:y1, x0:x1]; o = np.ascontiguousarray(r).copy(); I = [([np.round((np.asarray(p, float) - (x0, y0)) * 16).astype(np.int32)], w) for p, w in lines]; [cv2.polylines(o, p, False, INK, round(w + min(10, 2 + w)), cv2.LINE_AA, 4) for p, w in I]; [cv2.polylines(o, p, False, tuple(map(int, col)), round(w), cv2.LINE_AA, 4) for p, w in I]; r[:] = o if al >= 1 else cv2.addWeighted(o, al, r, 1 - al, 0)


SIDES = {'top': (0, -1), 'bottom': (0, 1), 'left': (-1, 0), 'right': (1, 0)}
def pointing(V, P, g, font, sec, c):
    """The arrow and where it rests: (kit, picture, tip in it, way away from the point, label, its distance)."""
    if 'k' not in c:
        K = c['k'] = Kit(V, P, g, font, sec); z = 1.15 * K.z; d = np.array(SIDES[g.get('side', 'top')], float); n = np.array((-d[1], d[0])); q, tx, ty = cut([[d * a * z + n * b * z for a, b in ((0, 0), (72, 74), (72, 32), (158, 26), (158, -26), (72, -32), (72, -74))]], K.col('y'), 7, 6); t = tag(K, g['text']) if g.get('text') else None; c.update(q=q, tip=np.array((tx, ty)), d=d, tag=t, far=14 + 158 * z + 46 + (abs(d[0]) * t[1] + abs(d[1]) * t[2]) / 2 if t else 0)
    return c['k'], c['q'], c['tip'], c['d'], c['tag'], c['far']
def arrow(V, P, im, g, u, sec, c, font):
    K, q, tip, d, t, far = pointing(V, P, g, font, sec, c); f = u * K.fps; r = leaving(K, u); X = np.array(where(V, g)); v = max(0., u - .2); m = np.array((q.shape[1], q.shape[0])) / 2
    def at(f): e = 1 - back((f + 1) / K.n, 1.5); return 14 + 230 * e + 34 * abs(math.sin(math.pi * 1.6 * v)) + 90 * clamp((r - .2) / .8) ** 2 - 8 * math.sin(math.pi * clamp(r / .35))
    al = min(1., (f + 1) / 3) * (1 - clamp((r - .25) / .75) ** 1.4); put(im, q, [(*(X + d * at(f) - tip + m), 1., 0.)], al)
    if t: cx, cy = label_at(V, X + d * far, t); put(im, t[0], [(cx + d[0] * (at(f) - 14) * .35, cy + d[1] * (at(f) - 14) * .35, .5 + .5 * back((f + 1) / K.n, 1.6), 0.)], al)
def label_at(V, p, t): return clamp(p[0], 20 + t[1] / 2, V.W - 20 - t[1] / 2), clamp(p[1], 20 + t[2] / 2, V.H_ - 20 - t[2] / 2)


def path(V, g, sec):
    """(start, seconds of the way, [seconds of the clicks]) of the pointer."""
    x, y = where(V, g); a = g.get('from'); a = (a[0] * V.W, a[1] * V.H_) if a else (x + (.24 if x < .5 * V.W else -.24) * V.W, y + (.13 if y < .42 * V.H_ else -.13) * V.H_); t = g.get('take', min(.6, sec * .45)); return a, t, [t + .1 + i * .4 for i in range(int(g.get('clicks', 1)))]
def cursor(V, P, im, g, u, sec, c, font):
    if 'k' not in c: K = c['k'] = Kit(V, P, g, font, sec); z = 1.3 * K.z; c['q'] = cut([np.array([(0, 0), (0, 92), (22, 73), (38, 108), (57, 99), (41, 65), (70, 63)]) * z], WHITE, 6, 0 if g.get('color') is None else 4, shade=False)
    K = c['k']; q, tx, ty = c['q']; a, t, C = path(V, g, sec); x, y = where(V, g); f = u * K.fps; r = leaving(K, u); k = smooth(u / max(.05, t)); n = np.array((-(y - a[1]), x - a[0])); bow = .12 * math.sin(math.pi * k); over_ = .025 * math.sin(math.pi * clamp((u - t) / .12)) if u > t else 0.; k += over_; X = np.array(a) + (np.array((x, y)) - a) * k + n * bow; press = 0.; col = K.col('y')
    for s in C:
        v = u - s
        if -.05 <= v < .12: press = max(press, 1 - abs(v - .02) / .1)
        if 0 <= v < .4:
            e = out(v / .4); R = (24 + 78 * e) * K.z; w = 4 + 13 * (1 - e); L = [([(x + R * math.cos(b), y + R * math.sin(b)) for b in np.linspace(0, 2 * math.pi, 49)], w)] + [([(x + math.cos(b) * R * 1.2, y + math.sin(b) * R * 1.2), (x + math.cos(b) * R * (1.2 + .3 * (1 - e)), y + math.sin(b) * R * (1.2 + .3 * (1 - e)))], w) for b in np.radians(range(200, 341, 35))]; pen(im, L, col, (x - R * 2, y - R * 2, x + R * 2, y + R * 2), 1 - clamp((v - .2) / .2))
    s = (.4 + .6 * back((f + 1) / K.n, 1.8)) * (1 - .2 * press) * (1 + .05 * math.sin(math.pi * clamp(r / .35))) * (1 - .55 * clamp((r - .2) / .8) ** 2); m = np.array((q.shape[1] / 2 - tx, q.shape[0] / 2 - ty)) * s; put(im, q, [(*(X + m), s, 0.)], min(1., (f + 1) / 3) * (1 - clamp((r - .25) / .75) ** 1.4))


# ---------- what overlay.py asks
def draw(V, P, im, g, u, sec, cache, font=None):
    if not 0 <= u < sec: return
    k = g['kind']; plate(V, P, im, g, u, sec, cache, font) if k in PLATES else globals()[k[4:]](V, P, im, g, u, sec, cache, font)


def area(V, P, g, sec, font=None):
    """x0 y0 x1 y1 of everything it covers once it stands."""
    k = g['kind']
    if k in PLATES: _, w, h, _, _, x, y = make(V, P, g, font, sec); return x - w / 2, y - h / 2, x + w / 2, y + h / 2
    K = Kit(V, P, g, font, sec); x, y = where(V, g)
    if k == 'hud_target':
        r = g.get('radius', .11) * V.W * K.z * 1.05; B = [x - r, y - r, x + r, y + r]
        if g.get('text'): _, w, h = tag(K, g['text']); cx, cy, *_ = beside(V, g, w, h, r / 1.05); B = [min(B[0], cx - w / 2), min(B[1], cy - h / 2), max(B[2], cx + w / 2), max(B[3], cy + h / 2)]
        return tuple(B)
    if k == 'hud_arrow':
        c = {}; _, q, tip, d, t, far = pointing(V, P, g, font, sec, c); a = np.array((x, y)) + d * 14 - tip; b = a + (q.shape[1], q.shape[0]); a, b = np.minimum(a, a + d * 34), np.maximum(b, b + d * 34)
        if t: p = np.array(label_at(V, np.array((x, y)) + d * far, t)); e = np.array((t[1], t[2])) / 2; a, b = np.minimum(a, np.minimum(p - e, p - e + d * 12)), np.maximum(b, np.maximum(p + e, p + e + d * 12))
        return *map(float, a), *map(float, b)
    if k == 'hud_cursor': R = 105 * K.z; return x - R, y - R, x + max(R, 91 * K.z), y + 142 * K.z
    B = []          # damage: every number on its whole way
    H = strikes(g)
    for i, (t, q, crit) in enumerate(H):
        q = K.text(q if isinstance(q, str) else plain(q), 150 if crit else 96, WHITE, 560)[0]; w, h = q.shape[1] * 1.08 + (130 * K.z if crit else 0), q.shape[0] * 1.08 + (110 * K.z if crit else 0)          # with the pop
        for v in np.linspace(0, max(.05, lasts(H, i, sec)), 9): X, Y = flight(V, g, i, crit, v, w, h, K.z); B.append((X - w / 2, Y - h / 2, X + w / 2, Y + h / 2))
    B = np.array(B); return *map(float, B[:, :2].min(0)), *map(float, B[:, 2:].max(0))


def lights(g, sec):
    """The seconds after its start at which something flashes or turns bright."""
    k = g['kind']
    if k == 'hud_health': a, b = ends(g, g.get('of', 100 if g.get('style') == 'bar' else 5), 0); return [g.get('wait', min(.4, sec * .28))] if a != b else []
    if k == 'hud_xp': t, take, up = full_at(g, sec); return [t + take] if up else []
    if k == 'hud_damage': return [t for t, _, _ in strikes(g)]
    if k == 'hud_combo': return steps(g)
    if k == 'hud_timer': a, b, take = timing(g, sec); return [take * clamp((a - g.get('red', 3)) / (a - b))] if a > b else []
    return [0.]


def sounds(V, g, a, b):
    """(second, sound, loudness)."""
    k = g['kind']; sec = max(.1, b - a); E = []
    if k == 'hud_health': x, y = ends(g, g.get('of', 100 if g.get('style') == 'bar' else 5), 0); t = lights(g, sec); E = [(.03, 'plop', .5)] + ([(t[0], 'thud', .8)] if t and y < x else [(t[0], 'correct', .6)] if t else []) + ([(t[0] + .5, 'heartbeat', .8)] if t and 0 < y <= .3 * g.get('of', 100 if g.get('style') == 'bar' else 5) else [])
    elif k == 'hud_xp': t, take, up = full_at(g, sec); E = [(.03, 'plop', .5)] + [(t + i * .1, 'tick', .4) for i in range(int(take / .1))] + ([(t + take, 'chime', .9), (t + take + .05, 'sparkle', .8)] if up else [])
    elif k == 'hud_toast': E = [(.06, 'airfast', .7), (.16, 'chime', .8)]
    elif k == 'hud_quest': T = sorted(t for t in ticks(g) if t is not None); E = [(.05, 'slip', .8)] + [(t, 'click', .7) for t in T] + ([(T[-1] + .06, 'correct', .7)] if len(T) == len(g['items']) else [])
    elif k == 'hud_damage': E = [(t, 'boom' if c else 'thud', .6 if c else .45) for t, _, c in strikes(g)]
    elif k == 'hud_timer':
        x, y, take = timing(g, sec); step = take / max(1e-6, abs(x - y)); step *= max(1, math.ceil(.25 / step)); E = [(i * step, 'countdown', .6) for i in range(int(take / step + 1e-6))] + ([(take, 'door', .7)] if x > y else [(take, 'ding', .7)])
    elif k == 'hud_versus': Q = keys(g, sec); E = [(.03, 'cards', .7)] + [(p[0], 'tick', .5) for p in Q[1:-1]] + [(Q[-1][0], 'ding', .7)]
    elif k == 'hud_counter': R, T = reels(g, sec); E = [(i * .1, 'tick', .4) for i in range(1, int(T * .5 / .1))] + [(t, 'click', .6) for c, t in R if c.isdigit()] + [(T + .02, 'ding', .8)]
    elif k == 'hud_target': E = [(.05, 'airfast', .7), (.23, 'click', .9)]
    elif k == 'hud_arrow': E = [(.08, 'airfast', .7), (.2, 'plop', .7)]
    elif k == 'hud_combo': E = [(t, 'ding', .7) for t in steps(g)] + [(t, 'thud', .5) for t in steps(g)[-1:]]
    elif k == 'hud_alert': E = [(.06, 'airlow', .7), (.12, 'wrong', .7)]
    elif k == 'hud_cursor': _, t, C = path(V, dict(x=.5, y=.5, **{q: g[q] for q in ('take', 'clicks') if q in g}), sec); E = [(t * .5, 'airsoft', .4)] + [(s, 'mouse', .9) for s in C]
    else: T, t = hops(g, sec); E = [(.03, 'plop', .5)] + [(s, 'click', .5) for s in T] + [(t + .04, 'pop', .8)]
    return [(a + t, n, v) for t, n, v in E if 0 <= t < sec and n in V.SOUNDS]


# ---------- the checks
def N(lo, hi, whole=False): return lambda v: num(v) and lo <= v <= hi and (not whole or v == int(v)), f'is a {"whole " * whole}number from {lo:g} to {hi:g}'
def W(n): return lambda v: isinstance(v, str) and 0 < len(v.strip()) <= n and '\n' not in v, f'is one line of 1 to {n} letters'
def ONE(*L): return lambda v: isinstance(v, str) and v in L, 'is one of ' + ' '.join(L)
def LIST(lo, hi, f, say): return lambda v: isinstance(v, (list, tuple)) and lo <= len(v) <= hi and all(f(q) for q in v), say
YES = (lambda v: isinstance(v, bool), 'is true or false'); XY = LIST(2, 2, lambda q: num(q) and 0 <= q <= 1, 'is [x, y], each 0 to 1'); SEC = N(0, 60); BIG = N(0, 1e9); TAKE = N(.1, 30); WORD = lambda q: isinstance(q, str) and 0 < len(q.strip()) <= 28 and '\n' not in q
ICON = (lambda v: isinstance(v, str) and S.named(v) is not None, 'is the name of an icon in stickers.py, or a word for one: ' + ' '.join(list(S.ICONS)[:12]) + ' ...')
HIT = lambda h: num(h) and 0 <= h < 1e7 or isinstance(h, str) and 0 < len(h) <= 8 or isinstance(h, (list, tuple)) and len(h) in (2, 3) and num(h[0]) and 0 <= h[0] <= 60 and (num(h[1]) and 0 <= h[1] < 1e7 or isinstance(h[1], str) and 0 < len(h[1]) <= 8) and (len(h) == 2 or isinstance(h[2], bool))
FIELDS = dict(          # field: (test, what it is). The fields every graphic has are in ALL
    hud_health={'to': BIG, 'from': BIG, 'of': N(1, 1e9), 'style': ONE('hearts', 'bar'), 'wait': SEC, 'text': W(24)}, hud_xp={'to': BIG, 'from': BIG, 'of': N(1, 1e9), 'level': N(0, 998, True), 'text': W(14), 'take': TAKE},
    hud_toast={'text': W(28), 'title': W(24), 'icon': ICON, 'enter': ONE('top', 'left')}, hud_quest={'items': LIST(1, 5, WORD, 'is a list of 1 to 5 lines, each of 1 to 28 letters'), 'done': LIST(0, 5, lambda q: q is None or num(q) and 0 <= q <= 60, 'is a list with a second for every item, null for one that stays open'), 'title': W(20)},
    hud_timer={'from': N(0, 5999), 'to': N(0, 5999), 'take': TAKE, 'red': N(0, 5999), 'digits': N(0, 2, True), 'text': W(24)}, hud_versus={'items': LIST(2, 2, lambda q: isinstance(q, str) and 0 < len(q.strip()) <= 14 and '\n' not in q, 'is a list of two names, each of 1 to 14 letters'), 'values': (lambda v: isinstance(v, (list, tuple)) and (len(v) == 2 and all(num(q) and 0 <= q < 1e7 for q in v) or 1 <= len(v) <= 12 and all(isinstance(q, (list, tuple)) and len(q) == 3 and num(q[0]) and 0 <= q[0] <= 60 and all(num(p) and 0 <= p < 1e7 for p in q[1:]) for q in v)), 'is [left, right] or a list of [second, left, right]'), 'of': N(1, 1e9), 'colors': (None, 'is a list of two colours'), 'digits': N(0, 1, True), 'take': TAKE, 'win': YES},
    hud_counter={'to': N(0, 999999999), 'from': N(0, 999999999), 'take': TAKE, 'digits': N(0, 2, True), 'unit': W(5), 'text': W(24), 'icon': ICON}, hud_combo={'to': N(1, 99, True), 'from': N(1, 99, True), 'every': N(.34, 5), 'hits': LIST(1, 12, lambda q: num(q) and 0 <= q <= 60, 'is a list of 1 to 12 seconds'), 'text': W(12)},
    hud_alert={'title': W(12), 'text': W(30), 'enter': ONE('left', 'top')}, hud_selection={'items': LIST(2, 7, lambda q: q is None or ICON[0](q), 'is a list of 2 to 7 icon names (see stickers.py), null for an empty slot'), 'now': N(1, 7, True), 'from': N(1, 7, True), 'text': W(24)},
    hud_damage={'hits': LIST(1, 12, HIT, 'is a list of 1 to 12 numbers, or of [second, number], or [second, number, true] for a critical one'), 'every': N(.34, 5)}, hud_target={'text': W(22), 'radius': N(.04, .4)}, hud_arrow={'side': ONE(*SIDES), 'text': W(22)}, hud_cursor={'from': XY, 'take': N(.1, 5), 'clicks': N(0, 3, True)})
ALL = {'x': N(0, 1), 'y': N(0, 1), 'size': N(.5, 2)}; FREE = {'kind', 'at', 'dur', 'until', 'quiet', 'color', 'still'}
NEED = dict(hud_health=('to',), hud_xp=('to',), hud_toast=('text',), hud_quest=('items',), hud_versus=('items', 'values'), hud_counter=('to',), hud_combo=('to',), hud_selection=('items', 'now'), hud_damage=('x', 'y', 'hits'), hud_target=('x', 'y'), hud_arrow=('x', 'y'), hud_cursor=('x', 'y'))
RUNS = ('hud_health', 'hud_xp', 'hud_timer', 'hud_counter', 'hud_combo')          # there "start" and "end" are read as "from" and "to"


def close(T, n=3): T = sorted(T); return next((T[i] for i in range(len(T) - n) if T[i + n] - T[i] < 1 - 1e-6), None)          # the second from which more than n lie within one
def times(g, sec):
    """[(level, message)]: does it fit into its seconds?"""
    k = g['kind']; o = []; T = {'hud_quest': lambda: [t for t in ticks(g) if t is not None], 'hud_damage': lambda: [t for t, _, _ in strikes(g)], 'hud_combo': lambda: steps(g), 'hud_versus': lambda: [q[0] for q in keys(g, sec)], 'hud_cursor': lambda: path_times(g, sec), 'hud_health': lambda: [g.get('wait', 0)], 'hud_xp': lambda: [g.get('take', 0)], 'hud_counter': lambda: [g.get('take', 0)], 'hud_timer': lambda: [g.get('take', 0)]}.get(k, list)()
    if sec < LEAST[k] - .05: o.append(('WARN', f'{k} for {sec:.1f} s is too short to read. At least {LEAST[k]:.1f} s: give it "dur" or "until"'))
    if sec > LONGEST[k] + .05: o.append(('WARN', f'{k} for {sec:.1f} s wears out. At most {LONGEST[k]:.1f} s'))
    if T and max(T) >= sec: o.append(('FAIL', f'second {max(T):.2f} lies behind the end of the graphic, which stays {sec:.2f} s'))
    elif T and max(T) > sec - .3: o.append(('WARN', f'the last thing happens at {max(T):.2f} s and the graphic leaves at {sec:.2f} s: give it more time'))
    return o
def path_times(g, sec): t = g.get('take', min(.6, sec * .45)); return [t] + [t + .1 + i * .4 for i in range(int(g.get('clicks', 1)))]


def check(V, P, g):
    """[(level, message)] for one graphic."""
    o = []; k = g['kind']; fail = lambda m: o.append(('FAIL', m)); F = {**FIELDS[k], **ALL}; alias = {'start': 'from', 'end': 'to'} if k in RUNS else {}
    for f in NEED.get(k, ()):
        if f not in g and not any(a in g for a, b in alias.items() if b == f): fail(f'{k} needs {f}: {f} {F[f][1]}')
    for f, v in g.items():
        q = alias.get(f, f)
        if q in F and F[q][0]:
            if not F[q][0](v): fail(f'{f} {F[q][1]}')
        elif q not in F and f not in FREE and not str(f).startswith('_'): o.append(('WARN', f'{k} has no field {f}. It has ' + ' '.join(F)))
    cols = [(n, c) for n, c in [('color', g.get('color'))] if n in g and c is not None]
    if 'colors' in g and k == 'hud_versus':
        if isinstance(g['colors'], (list, tuple)) and len(g['colors']) == 2: cols += [('colors', c) for c in g['colors']]
        else: fail('colors is a list of two colours')
    for f, c in cols:
        q = S.colour(V, c) if isinstance(c, str) else None
        if q is None: fail(f'{f} is one of ' + ' '.join(V.COL) + ' or #rrggbb')
        elif contrast(q, UPPER) < 4.5: fail(f'{f} {c} is too dark: {contrast(q, UPPER):.1f} to 1 on the dark plate, 4.5 is needed')
    if 'dur' in g and not (num(g['dur']) and .1 <= g['dur'] <= 600): fail('dur is a number of seconds from 0.1')
    if any(l == 'FAIL' for l, _ in o): return o
    a, b = ends(g, None, None); of = g.get('of', 100 if k == 'hud_xp' or g.get('style') == 'bar' else 5)
    if k in ('hud_health', 'hud_xp'):
        if max(b, a or 0) > of: fail(f'from and to are at most "of", which is {of:g}')
        if k == 'hud_health' and g.get('style', 'hearts') == 'hearts' and not (of == int(of) and of <= 10): fail('hearts: "of" is a whole number up to 10. For more take "style": "bar"')
        if k == 'hud_xp' and b < (a or 0): fail('hud_xp only climbs: to is at least from')
    if k == 'hud_combo':
        n = int(b - (a or 2)) + 1
        if not 1 <= n <= 12: fail('hud_combo climbs from "from" (2) to "to", at most 12 steps')
        elif 'hits' in g and len(g['hits']) != n: fail(f'hits needs a second for each of the {n} steps')
        elif 'hits' in g and list(g['hits']) != sorted(g['hits']): fail('hits: the seconds go up')
        elif 'hits' in g and g['hits'][0] > .01: fail('hits starts at 0: the first number comes with the graphic')
    if k == 'hud_timer' and timing(g, 5.)[0] == timing(g, 5.)[1]: fail('from and to are the same: nothing runs')
    if k == 'hud_quest' and len(g.get('done', [])) > len(g['items']): fail('done has more seconds than there are items')
    if k == 'hud_selection' and max(g['now'], g.get('from', 1)) > len(g['items']): fail(f'now and from count the slots from 1 to {len(g["items"])}')
    if k == 'hud_versus': T = [q[0] for q in keys(g, 5.)]; (T != sorted(set(T))) and fail('values: the seconds go up'); 'of' in g and max(max(q[1:]) for q in keys(g, 5.)) > g['of'] and fail(f'values are at most "of", which is {g["of"]:g}')
    if any(l == 'FAIL' for l, _ in o): return o
    sec = g.get('dur', 1.2) if 'until' not in g else None; t = close(lights(g, sec or 60.))
    if t is not None: fail(f'more than three hits in the second from {t:.2f} s: too much flicker')
    if sec: o += times(g, sec)
    if any(l == 'FAIL' for l, _ in o): return o
    try:
        font = V.font_file(P)
        if k in PLATES: K, w, h, _, _, x, y = make(V, P, g, font, sec or 3.); x0, y0, x1, y1 = x - w / 2, y - h / 2, x + w / 2, y + h / 2
        else: K = Kit(V, P, g, font, sec or 3.); g.get('text') and k in ('hud_target', 'hud_arrow') and tag(K, g['text']); x0, y0, x1, y1 = area(V, P, g, sec or 3., font)
    except OSError: return o          # the font is not here: voice_cut says so itself
    for t in dict.fromkeys(K.cuts): o.append(('WARN', f'"{t}" is too long and gets cut off. Letters are never smaller than {LOW} px: say it shorter'))
    if y0 < BAND[1] * V.H_ and y1 > BAND[0] * V.H_: o.append(('WARN', f'lies in the caption band (y {BAND[0]} to {BAND[1]}). It reaches from {y0 / V.H_:.2f} to {y1 / V.H_:.2f}'))
    if x1 > RIGHT * V.W + 1: o.append(('WARN', f'reaches into the right 12 % where the app has its buttons (x {x1 / V.W:.2f}, keep under {RIGHT})'))
    if min(x0, y0) < 0 or x1 > V.W or y1 > V.H_: o.append(('WARN', 'is partly outside the picture'))
    return o


# ---------- the rules of taste, for code that has none
use = {
    'hud_health': 'Something costs you: a mistake, a price, a risk. The loss is the point.', 'hud_xp': 'Progress that is finished in this line: learned, built, reached.', 'hud_toast': 'One thing is unlocked or done, with a name.',
    'hud_quest': 'A plan or a list whose points are ticked off while you speak.', 'hud_damage': 'Single blows with a number: minutes, tokens, coins lost each time.', 'hud_timer': 'Time runs out, or how long something takes.',
    'hud_versus': 'Two things against each other with measured values.', 'hud_counter': 'One big result number.', 'hud_target': 'Look here: one thing in a full picture, with its name.', 'hud_arrow': 'The simple "this one". Not together with hud_target.',
    'hud_combo': 'The same good thing again and again, each time stronger.', 'hud_alert': 'A danger before it happens, once in a film.', 'hud_cursor': 'A click on a screen or a card.', 'hud_selection': 'A choice out of several tools or things.'}
RULES = {          # role of the line: kinds, the best first. The roles of memefx.py, and some for numbers and pointing
    'hook': ('hud_alert', 'hud_counter', 'hud_target'), 'question': ('hud_selection', 'hud_timer'), 'mistake': ('hud_health', 'hud_damage'), 'danger': ('hud_alert', 'hud_health', 'hud_timer'), 'twist': ('hud_target', 'hud_counter'), 'again': ('hud_combo', 'hud_damage'), 'proof': ('hud_counter', 'hud_target', 'hud_versus'),
    'result': ('hud_xp', 'hud_toast', 'hud_counter'), 'money': ('hud_counter', 'hud_damage'), 'work': ('hud_quest', 'hud_xp'), 'wait': ('hud_timer',), 'joke': ('hud_toast', 'hud_combo'), 'step': ('hud_quest', 'hud_cursor'),
    'list': ('hud_quest', 'hud_selection'), 'compare': ('hud_versus',), 'number': ('hud_counter',), 'point': ('hud_arrow', 'hud_target'), 'click': ('hud_cursor',), 'choice': ('hud_selection',), 'deadline': ('hud_timer', 'hud_alert'), 'loss': ('hud_health', 'hud_damage'), 'streak': ('hud_combo',)}
hud_in = lambda sec: max(2, round(sec / 8))          # the most in a film of so many seconds: 5 in 40 s


def suggest(role, used=(), nth=0):
    """{"hud": kind or None, "why": when to take it} for a line. used = kinds that were in the film already: nothing comes twice."""
    L = [k for k in RULES.get(role, ()) if k not in used]; k = L[nth % len(L)] if L else None; return dict(hud=k, why=use.get(k))


def film(V, P, O_, A, end):
    """What only shows over the whole film: too many, two at once, flicker together with the other effects. Silent without hud kinds."""
    import memefx as M
    G = []; o = []; add = lambda *q: o.append(q)
    for i, g in enumerate(P.get('graphics', [])):
        try: a, b = V.span(P, g, O_, end); G.append((a, b, g, f'graphic {i + 1}'))
        except Exception: pass
    mine = []
    for q in G:
        if q[2].get('kind') not in KINDS or q[1] <= q[0]: continue
        try: L = [q[0] + t for t in lights(q[2], q[1] - q[0])]; late = times(q[2], q[1] - q[0]) if 'until' in q[2] else []
        except Exception: continue          # check has said what is wrong with it
        mine.append((*q, L)); [add(l, q[3], m) for l, m in late]
    if not mine: return o
    for i, (a, b, g, n, _) in enumerate(mine):
        for c, d, h, m, _ in mine[i + 1:]:
            if min(b, d) - max(a, c) > .3 and {g['kind'], h['kind']} == {'hud_target', 'hud_arrow'}: add('WARN', n, f'hud_target and hud_arrow ({m}) at once: one of them is enough')
        if sum(c <= a < d for c, d, *_ in mine) > 2: add('WARN', n, 'the third hud graphic at the same time: nobody reads three')
    if len(mine) > hud_in(end): add('WARN', 'hud', f'{len(mine)} in {end:.0f} s. {hud_in(end)} are enough')
    K = [g['kind'] for _, _, g, _, _ in mine]; K.count('hud_alert') > 1 and add('WARN', 'hud', f'hud_alert comes {K.count("hud_alert")} times. The second warning is not believed')
    own = [t for *_, L in mine for t in L]; other = [a for a, b, g, _ in G if g.get('kind') in M.BRIGHT] + [a + (i + .5) * (b - a) / n for a, b, g, _ in G if g.get('kind') == 'alarm' and num(g.get('rate', 1.7)) for n in [M.pulses(g, max(.1, b - a))] for i in range(n)] + [s['_t'] for s in A for k in ('flash', 'zoom', 'burst', 'glitch') if s.get(k)]
    T = sorted([(t, 1) for t in own] + [(t, 0) for t in other])
    for i in range(len(T) - 3):
        if T[i + 3][0] - T[i][0] < 1 - 1e-6 and any(q for _, q in T[i:i + 4]): add('FAIL', 'flashes', f'more than three changes of light in the second from {T[i][0]:.2f} s, hud graphics counted in'); break
    return o


if __name__ == '__main__':
    print('\n'.join(f'{k:9} {", ".join(L)}' for k, L in RULES.items())); print(); print('\n'.join(f'{k:14} {v}' for k, v in use.items())); print(f'\nin 40 s at most {hud_in(40)}')
