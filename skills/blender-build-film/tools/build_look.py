"""The layer on top of the 3D pictures: mouse pointer, outline of the held part, snap rings, sparks, dust, glow, small texts. It runs without Blender, so a change here costs a minute.

frame()    one finished picture          sheet()    preview sheet of single moments
film()     all pictures to a silent mp4  contact()  sheet from the finished film
Places come from build_plan.Motion: the 3D point is projected again, so effects sit exactly on the part.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, json, math, os, subprocess, sys
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont
import build_plan as B
FONT = ('C:/Windows/Fonts/bahnschrift.ttf', 'C:/Windows/Fonts/segoeuib.ttf', '/System/Library/Fonts/Helvetica.ttc', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'); STAGES = ('wire', 'clay', 'paint', 'light')
rgb = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)); bgr = lambda h: rgb(h)[::-1]


# ---------------------------------------------------------------- sprites
@functools.lru_cache(64)
def font(px, weight='Bold'):
    f = next((x for x in FONT if os.path.exists(x)), None); f = ImageFont.truetype(f, px) if f else ImageFont.load_default(px)
    try: f.set_variation_by_name(weight)
    except (OSError, ValueError, AttributeError): pass
    return f


@functools.lru_cache(4096)
def text(s, px, col=(255, 255, 255), shadow=True, track=0):
    """Letters as BGRA, soft dark edge under them so they read on any picture."""
    f = font(px); w = int(sum(f.getlength(c) + track for c in s) if track else f.getlength(s)) + 1; m = max(4, px // 3); I = Image.new('L', (w + 2 * m, int(px * 1.25) + 2 * m), 0); d = ImageDraw.Draw(I)
    if track:
        x = m
        for c in s: d.text((x, m), c, 255, f); x += f.getlength(c) + track
    else: d.text((m, m), s, 255, f)
    a = np.asarray(I, np.float32) / 255; o = np.zeros(a.shape + (4,), np.float32); sh = cv2.GaussianBlur(a, (0, 0), max(1, px * .10)) * .75 if shadow else a * 0; t = a + sh * (1 - a); o[..., :3] = np.array(col[::-1], np.float32) * (a / np.maximum(t, 1e-6))[..., None]; o[..., 3] = t; return o


@functools.lru_cache(64)
def pointer(h):
    """The arrow everybody knows, drawn large and scaled down."""
    k = 8; P = np.array([(0, 0), (0, 17.2), (4.1, 13.4), (6.7, 19.6), (9.5, 18.4), (6.9, 12.4), (12.4, 12.4)]) * h / 20 * k; m = int(h * .5) * k; W, H = int(P[:, 0].max()) + 2 * m, int(P[:, 1].max()) + 2 * m; I = Image.new('L', (W, H), 0); q = [tuple(p + m) for p in P]; ImageDraw.Draw(I).polygon(q, 255); E = Image.new('L', (W, H), 0); D = ImageDraw.Draw(E); D.polygon(q, 255); D.line(q + q[:2], 255, int(h * .13 * k), 'curve'); z = (W // k, H // k); a = np.asarray(I.resize(z, Image.LANCZOS), np.float32) / 255; e = np.asarray(E.resize(z, Image.LANCZOS), np.float32) / 255; s = cv2.GaussianBlur(np.roll(e, (int(h * .10), int(h * .05)), (0, 1)), (0, 0), h * .09) * .55; t = e + s * (1 - e); o = np.zeros(a.shape + (4,), np.float32); o[..., :3] = (255 * a / np.maximum(t, 1e-6))[..., None] + (24 * (e - a).clip(0) / np.maximum(t, 1e-6))[..., None]; o[..., 3] = t; return o, m // k


@functools.lru_cache(256)
def box(w, h, r, col, a, edge=None):
    k = 4; I = Image.new('RGBA', (w * k, h * k), (0, 0, 0, 0)); d = ImageDraw.Draw(I); d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), r * k, (*col, int(255 * a)), *(((*edge, 235), 2 * k) if edge else ())); o = np.asarray(I.resize((w, h), Image.LANCZOS), np.float32).copy(); o[..., :3] = o[..., 2::-1]; o[..., 3] /= 255; return o


def paste(img, s, x, y, a=1., scale=1.):
    """BGRA sprite with its corner at x, y. Part pixels count."""
    if a <= .004: return
    h, w = s.shape[:2]; W, H = math.ceil(w * scale) + 1, math.ceil(h * scale) + 1; x0, y0 = math.floor(x), math.floor(y)
    if x0 >= img.shape[1] or y0 >= img.shape[0] or x0 + W <= 0 or y0 + H <= 0: return
    p = s.copy(); p[..., :3] *= p[..., 3:]; p = cv2.warpAffine(p, np.float32([[scale, 0, x - x0], [0, scale, y - y0]]), (W, H), flags=cv2.INTER_LINEAR); l, t = max(0, -x0), max(0, -y0); r, b = min(W, img.shape[1] - x0), min(H, img.shape[0] - y0); q = img[y0 + t:y0 + b, x0 + l:x0 + r]; p = p[t:b, l:r] * a; q[:] = np.clip(q * (1 - p[..., 3:]) + p[..., :3], 0, 255).astype(np.uint8)


def middle(img, s, x, y, a=1., scale=1.): paste(img, s, x - s.shape[1] * scale / 2, y - s.shape[0] * scale / 2, a, scale)


# ---------------------------------------------------------------- one picture
class Look:
    def __init__(self, M, scale=100):
        self.M = M; self.k = M.W * scale / 100 / 1080; self.pk = scale / 100; self.look = {**B.LOOK, **M.P.get('look', {})}; self.acc = np.array(bgr(self.look['accent']), float); self.wire = np.array(bgr(self.look['wire']), float); T = M.T; self.N = len(M.use); self.land = np.sort([q['land'] for q in T['fly'].values()]); self.hit = [e for e in T['ev'] if e['k'] in ('snap', 'tick')]; w, h = M.W * self.pk, M.H * self.pk; y, x = np.mgrid[0:int(h), 0:int(w)].astype(np.float32); r = np.hypot((x / w - .5) * 1.05, (y / h - .5) * .95); self.vig = (1 - .42 * np.clip((r - .34) / .42, 0, 1) ** 2)[..., None]

    def xy(self, X, i): p, z = self.M.project(X, i); return p * self.pk, z

    def frame(self, i, img, mask=None):
        M, T, L, k, f = self.M, self.M.T, self.M.T['L'], self.k, self.M.T['fps']; t = i / f; h, w = img.shape[:2]; img = np.clip(img * self.vig, 0, 255).astype(np.uint8); add = np.zeros_like(img); soft = np.zeros((h // 4, w // 4), np.float32)
        if mask is not None and mask.max() > 8:                                  # held part: orange line round it
            ys, xs = np.where(mask > 8); p = int(26 * k) + 4; y0, y1, x0, x1 = max(0, ys.min() - p), min(h, ys.max() + p), max(0, xs.min() - p), min(w, xs.max() + p); m = mask[y0:y1, x0:x1]; n = max(3, int(round(5 * k)) * 2 + 1); m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)); o = cv2.subtract(cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))), m); o = cv2.GaussianBlur(o, (0, 0), .7 * k + .3).astype(np.float32) / 255; g = cv2.GaussianBlur(o, (0, 0), 7 * k + 1); q = img[y0:y1, x0:x1].astype(np.float32); c = self.acc if t < L['build'][1] else np.array((255, 255, 255.)); s = np.clip(o * 1.1, 0, 1)[..., None]; img[y0:y1, x0:x1] = np.clip(q * (1 - s) + c * s + c * g[..., None] * .75, 0, 255).astype(np.uint8)
        self.link(add, i, k); self.hits(add, soft, i, k); self.scan(add, i, k)
        if soft.max() > .004: d = cv2.resize(cv2.GaussianBlur(soft, (0, 0), 6 * k + 1), (w, h)).clip(0, .55)[..., None]; img = (img * (1 - d) + np.array((205, 200, 196.)) * d).astype(np.uint8)
        s = cv2.resize(img, (w // 4, h // 4), interpolation=cv2.INTER_AREA).astype(np.float32); s = np.maximum(0, s - 176) * 1.25 + cv2.resize(add, (w // 4, h // 4), interpolation=cv2.INTER_AREA).astype(np.float32) * 1.1; s = cv2.GaussianBlur(s, (0, 0), 3.2 * k + .5) * .55 + cv2.GaussianBlur(s, (0, 0), 13 * k + 1) * .42; img = cv2.add(cv2.add(img, add), cv2.resize(np.clip(s, 0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)); self.words(img, i, k); self.mouse(img, i, k); return img

    def link(self, add, i, k):
        """A dotted line from the held part to its place: it says where the part belongs before it gets there."""
        s = next((s for s in self.M.T['steps'] if s['grab'] <= i < s['land'] and s['move'] != 'drop'), None)
        if s is None: return
        n = s['parts'][0]; a, _ = self.xy(self.M.where(n, i), i); b, _ = self.xy(self.M.parts[n]['at'], i); d = b - a; l = np.hypot(*d)
        if l < 24 * k: return
        u = (i - s['grab']) / max(1, s['land'] - s['grab']); c = self.acc * min(1, 4 * u) * min(1, l / (150 * k)); g = 17 * k
        for j in np.arange(g * (1 - (i * .10) % 1), l, g): cv2.circle(add, tuple(((a + d * j / l) * 16).astype(int).tolist()), int(2.6 * k * 16), c.tolist(), -1, cv2.LINE_AA, 4)
        q = 13 * k + 5 * k * math.sin(i * .35); cv2.circle(add, tuple((b * 16).astype(int).tolist()), int(q * 16), c.tolist(), max(1, round(2.5 * k)), cv2.LINE_AA, 4)

    def ring(self, add, X, r, i, c, w, flat=False):
        a = np.linspace(0, 2 * np.pi, 65); u, v = (np.array([1., 0, 0]), np.array([0, 1., 0])) if flat else (self.M.r[i], self.M.up[i]); p, _ = self.xy(np.asarray(X) + r * (np.cos(a)[:, None] * u + np.sin(a)[:, None] * v), i); cv2.polylines(add, [(p * 16).astype(np.int32)], True, [float(x) for x in c], max(1, round(w)), cv2.LINE_AA, 4)

    def hits(self, add, soft, i, k):
        M = self.M; D = M.D; f = M.T['fps']; white = np.array((235, 245, 255.))
        for e in self.hit:
            d = i - e['f']
            if not 0 <= d < .73 * f: continue
            p = M.parts[e['i']]; own = e['k'] == 'snap'; t = d / f; at = np.array(p['at']); near = at + M.b[e['f']] * min(p['size']) * .45; w = e['w']; R = np.random.default_rng([e['i'], 5]); drop = e.get('move') == 'drop'; base = max(p['diag'] * .32, .035 * D)
            u = t / (.34 if own else .20)
            if u < 1:
                g = (1 - u) ** 1.6; r = min(base, .22 * D) * (.55 + .85 * (1 - (1 - u) ** 3)); c = (self.acc * .75 + white * .25) if own else self.wire * .8
                self.ring(add, near, r, i, c * g * (.95 if own else .5), (6.5 if own else 3) * k * (1 - u) + 1)
                if own and w > .16: self.ring(add, near, r * .62, i, white * g * .45, 3 * k * (1 - u) + 1)
            if own and d < 8:                                                    # the contact itself: a small star, gone after a few frames
                c, _ = self.xy(near, i); g = (1 - d / 8) ** 2; q = (26 + 70 * min(1, w * 1.6)) * k * (.6 + .4 * g)
                for a in (0, math.pi / 2): v = np.array([math.cos(a), math.sin(a)]) * q; cv2.line(add, tuple(((c - v) * 16).astype(int).tolist()), tuple(((c + v) * 16).astype(int).tolist()), (white * g).tolist(), max(1, round(3 * k * g)), cv2.LINE_AA, 4)
            n = int((7 + 30 * min(1, w * 1.3)) if own else 3); V = R.normal(size=(n, 3)); V /= np.linalg.norm(V, axis=1)[:, None]; V = V + M.b[e['f']] * .5 + np.array([0, 0, .5]); V *= (R.uniform(.35, 1.15, n) * D * (.42 + .35 * min(1, w)) * (1 if own else .5))[:, None]; life = R.uniform(.22, .62, n) * (1 if own else .6); G = np.array([0, 0, -1.5 * D])
            for j in range(n):
                if t >= life[j]: continue
                X = lambda q: near + V[j] * q * (1 - .55 * q) + G * q * q / 2; (a, b), _ = self.xy(np.stack([X(t), X(max(0, t - .028))]), i); g = (1 - t / life[j]) ** 1.2; c = (self.acc * (1 - g * .5) + white * g * .5) if own else self.wire; cv2.line(add, tuple((a * 16).astype(int).tolist()), tuple((b * 16).astype(int).tolist()), (c * g).tolist(), max(1, round((3.2 if own else 2) * k * g)), cv2.LINE_AA, 4)
            if drop or (own and w > .5):                                         # weight: dust runs away over the floor
                z = p['lo'][2]; q = 1 - math.exp(-t / .22)
                for a in np.linspace(0, 6.283, 34, endpoint=False) + R.uniform(-.08, .08, 34):
                    s = R.uniform(.75, 1.15); X = np.array([at[0] + math.cos(a) * p['size'][0] * .5 * (1 + .42 * q * s), at[1] + math.sin(a) * p['size'][1] * .5 * (1 + .62 * q * s), z + .02 * D * s * q]); c, zz = self.xy(X, i); r = (.012 + .040 * q * s) * D / (zz * M.th) * M.H / 2 * self.pk / 4; cv2.circle(soft, tuple((c / 4).astype(int).tolist()), max(1, int(r)), float(.34 * (1 - t / .74) ** 1.5), -1)

    def scan(self, add, i, k):
        """Click ripples, and the bright line that runs up the drawing."""
        M, T, L, f = self.M, self.M.T, self.M.T['L'], self.M.T['fps']; C = []
        if 'click' in L: C.append((L['click'] * f, None, (235, 245, 255), 210))
        C += [(s['grab'], M.cur[min(s['grab'], T['frames'] - 1)], self.acc, 46) for s in T['steps']]
        for s in T['paint']: C += [(s['pick'], M.swatch(s['k'], len(T['paint'])), bgr(self.tint(s['color'])), 80), (s['hit'], s['point'], bgr(self.tint(s['color'])), 300)]
        C += [(s['on'], M.swatch(s['k'], len(T['lights'])), (200, 236, 255), 95) for s in T['lights']]
        for fr, at, c, size in C:
            u = (i - fr) / (f * (.30 if size < 100 else .55))
            if not 0 <= u < 1: continue
            at = M.mid + M.b[i] * .1 * M.D if at is None else at; p = self.xy(at, i)[0] if len(at) == 3 else np.asarray(at) * self.pk
            for q, g in ((1, 1), (.62, .5)): cv2.circle(add, tuple((p * 16).astype(int).tolist()), int(size * q * k * (.2 + .8 * (1 - (1 - u) ** 3)) * 16), (np.array(c, float) * (1 - u) ** 1.5 * g * .9).tolist(), max(1, round(5 * k * (1 - u))), cv2.LINE_AA, 4)

    def tint(self, h): c = np.array(rgb(h), float); m = c.max(); return '#%02x%02x%02x' % tuple(int(v) for v in (c + (90 - m) if m < 90 else c).clip(0, 255))

    # ---- texts
    def words(self, img, i, k):
        M, T, L, f = self.M, self.M.T, self.M.T['L'], self.M.T['fps']; t = i / f; h, w = img.shape[:2]; cx = w / 2; ez = lambda a, d=.25: float(B.ease((t - a) / d)); z = lambda px: max(8, int(px * k)); hud = ez(L['wire'][0] + .1) * (1 - ez(L['hero'][0] - .1)); n = int(np.searchsorted(self.land, i, 'right'))
        if 'hook' in L:                                                          # one line on the burst: how many parts there are
            u = t - L['click'] - .10; a = min(1, max(0, u / .10)) * (1 - ez(L['hook'][1] - .28))
            if a > 0: s = 1 + .5 * math.exp(-u * 13) * math.cos(u * 26); H = M.P['hook'].get('text', f'{self.N} parts').upper(); px = z(min(150, 1500 / max(6, len(H)))); middle(img, text(H, px), cx, h * .215, a, s)
        if hud > 0:
            y = h * .118; now = 0 if t < L['build'][0] else 1 if t < L['paint'][0] else 2 if t < L.get('dark', L['hero'][0]) else 3; S = [s for s in STAGES if s in ('wire', 'clay') or s == 'paint' and T['paint'] or s == 'light' and T['lights']]; W = [text(s.upper(), z(34), (255, 255, 255) if j == now else (150, 158, 172), track=3 * k) for j, s in enumerate(S)]; m = z(34) // 3; g = 30 * k; tot = sum(q.shape[1] - 2 * m for q in W) + g * (len(W) - 1); x = cx - tot / 2
            for j, q in enumerate(W):
                l = q.shape[1] - 2 * m; paste(img, q, x - m, y - q.shape[0] / 2, hud * (1 if j <= now else .75)); e = [L['wire'], L['build'], L['paint'], L.get('lights', L['hero'])][STAGES.index(S[j])]; u = 1 if j < now else 0 if j > now else min(1, max(0, (t - e[0]) / max(.1, e[1] - e[0]))); b = y + 32 * k; q = img[int(b):int(b + 5 * k) + 1, int(x):int(x + l)]; q[:] = (q * (1 - .35 * hud) + 90 * .35 * hud).astype(np.uint8); v = img[int(b):int(b + 5 * k) + 1, int(x):int(x + l * u)]; v[:] = (v * (1 - hud) + self.acc * hud).astype(np.uint8); x += l + g
            a = ez(L['build'][0] - .25) * (1 - ez(L['paint'][0] - .1)) * hud
            if a > 0:
                last = self.land[n - 1] if n else -99; s = 1 + .10 * math.exp(-(i - last) / 4); c = text(f'{n}', z(92)); q = text(f'/ {self.N} parts', z(38), (190, 198, 210)); m1, m2 = z(92) // 3, z(38) // 3; l = c.shape[1] - 2 * m1 + q.shape[1] - 2 * m2 + 16 * k; x = cx - l / 2; y = h * .187; c_ = (c.shape[1] - 2 * m1) / 2; middle(img, c, x + c_, y, a, s); paste(img, q, x + 2 * c_ + 16 * k - m2, y - q.shape[0] / 2 + 14 * k, a)
        self.tray(img, i, k); s = next((s for s in T['steps'] if s['grab'] - 3 <= i < max(s['end'], s['land']) + 9), None)
        if s and s['label']:                                                     # name of the part, next to the pointer
            a = min(1, (i - s['grab'] + 3) / 6) * min(1, (max(s['end'], s['land']) + 9 - i) / 7); tx = text(s['label'], z(34), shadow=False); m = z(34) // 3; bw, bh = tx.shape[1] - 2 * m + int(40 * k), int(58 * k); p = M.cur[i] * self.pk; right = p[0] + 46 * k + bw < w * .93; x = p[0] + 46 * k if right else p[0] - 30 * k - bw; y = min(p[1] + 34 * k, h * .84); paste(img, box(bw, bh, int(16 * k), (16, 20, 28), .82, tuple(int(v) for v in self.acc[::-1])), x, y, a); paste(img, tx, x + 20 * k - m, y + bh / 2 - tx.shape[0] / 2 + 1 * k, a)
        h0, h1 = L['hero']; u = t - h0 - T['beat']
        if u > 0 and M.P.get('title'):
            Z = str(M.P['title']).upper().split('|'); out = 1 - ez(h1 - .30, .26); y = h * .185
            for j, s in enumerate(Z[:3]):
                v = u - j * T['beat']
                if v <= 0: continue
                px = z(min(132, 1330 / max(5, len(s)))); q = text(s, px, (255, 255, 255) if j < len(Z) - 1 or len(Z) == 1 else rgb(self.look['accent'])); g = 1 + .35 * math.exp(-v * 12) * math.cos(v * 22); middle(img, q, cx, y, min(1, v / .08) * out, g); y += px * 1.12

    def tray(self, img, i, k):
        """Colours to click in the paint stage, switches in the light stage."""
        M, T, L, f = self.M, self.M.T, self.M.T['L'], self.M.T['fps']; t = i / f; z = lambda px: max(8, int(px * k)); ez = lambda a, d=.22: float(B.ease((t - a) / d))
        def card(n, a, y): bw, bh = int((n * 150 + 30) * k), int(172 * k); paste(img, box(bw, bh, int(34 * k), (16, 20, 28), .72), img.shape[1] / 2 - bw / 2, y - 62 * k, a)
        if T['paint']:
            a = ez(L['paint'][0] - .30) * (1 - ez(L['paint'][1] - .12))
            if a > 0:
                n = len(T['paint']); y0 = M.swatch(0, n)[1] * self.pk + 60 * k * (1 - a); card(n, a, y0)
                for s in T['paint']:
                    x = M.swatch(s['k'], n)[0] * self.pk; on = s['pick'] <= i; d = i - s['pick']; r = 40 * k * (1 + (.22 * math.exp(-d / 7) if d >= 0 else 0)); act = on and (s is T['paint'][-1] or i < T['paint'][s['k'] + 1]['pick']); q = int(2 * r) + 2; paste(img, box(q, q, q // 2, rgb(self.tint(s['color'])), 1, (255, 255, 255) if act else (120, 128, 142)), x - q / 2, y0 - q / 2, a); tx = text(s['label'][:9], z(29), (255, 255, 255) if act else (178, 186, 198), False); middle(img, tx, x, y0 + 72 * k, a)
        if T['lights']:
            a = ez(L['dark'] - .10) * (1 - ez(L['hero'][0] - .05))
            if a > 0:
                n = len(T['lights']); y0 = M.swatch(0, n)[1] * self.pk + 60 * k * (1 - a); card(n, a, y0)
                for s in T['lights']: x = M.swatch(s['k'], n)[0] * self.pk; u = float(B.ease((i - s['on']) / 6)); bw, bh = int(92 * k), int(50 * k); paste(img, box(bw, bh, bh // 2, (74, 82, 96), 1), x - bw / 2, y0 - bh / 2, a); paste(img, box(bw, bh, bh // 2, rgb(self.look['accent']), 1), x - bw / 2, y0 - bh / 2, a * u); q = int(40 * k); paste(img, box(q, q, q // 2, (255, 255, 255), 1), x - q / 2 + (u - .5) * 42 * k, y0 - q / 2, a); tx = text(s['label'][:10], z(29), (255, 255, 255) if u > .5 else (178, 186, 198), False); middle(img, tx, x, y0 + 72 * k, a)

    def mouse(self, img, i, k):
        p = self.M.cur[i] * self.pk; d = self.M.press[max(0, i - 2):i + 3].mean(); s, m = pointer(max(12, int(66 * k))); q = 1 - .13 * d; paste(img, s, p[0] - m * q, p[1] - m * q, 1, q)


# ---------------------------------------------------------------- films and sheets
_L = None
def _init(P, parts, pic, scale):
    global _L, _D
    cv2.setNumThreads(1); _L = Look(B.Motion(P, parts), scale); _D = pic


def load(pic, i):
    a = cv2.imread(os.path.join(pic, f'{i:05}.jpg')); m = cv2.imread(os.path.join(pic, f'{i:05}.png'), 0)
    if a is None: raise ValueError(f'no picture {i} in {pic}')
    return a, m


def fit(a, m, w, h):
    """3D pictures smaller than the film are enlarged here, before pointer, effects and text are drawn in full size."""
    if a.shape[1] == w: return a, m
    return cv2.resize(a, (w, h), interpolation=cv2.INTER_LANCZOS4), None if m is None else cv2.resize(m, (w, h), interpolation=cv2.INTER_CUBIC)


def _one(i): a, m = fit(*load(_D, i), int(_L.M.W * _L.pk), int(_L.M.H * _L.pk)); return _L.frame(i, a, m).tobytes()


def film(M, pic, out, ff, scale=100):
    from multiprocessing import Pool
    n = M.T['frames']; W, H = int(M.W * scale / 100), int(M.H * scale / 100); w, h = W // 2 * 2, H // 2 * 2; p = subprocess.Popen([ff, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', str(M.T['fps']), '-i', '-', '-vf', f'crop={w}:{h}:0:0,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709', '-c:v', 'libx264', '-profile:v', 'high', '-preset', 'medium', '-crf', '15', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
    with Pool(min(12 if scale <= 100 else 8, os.cpu_count() or 4), _init, (M.P, M.parts, pic, scale)) as q:
        for a in range(0, n, 48):                                                # in portions: finished 4K pictures must not pile up while ffmpeg works
            for b in q.imap(_one, range(a, min(n, a + 48)), 3): p.stdin.write(b)
    p.stdin.close()
    if p.wait(): raise ValueError('ffmpeg could not write ' + out)


def grid(I, F, T, out):
    """At most 1400 px wide: that is what can still be read."""
    c = min(7, max(4, math.ceil(math.sqrt(len(I) * 1.6)))); w = 1400 // c; R = []
    for a, i in zip(I, F): a = cv2.resize(a, (w, round(w * a.shape[0] / a.shape[1])), interpolation=cv2.INTER_AREA); cv2.rectangle(a, (0, 0), (62, 20), (0, 0, 0), -1); cv2.putText(a, f'{i / T["fps"]:.2f}', (5, 15), 0, .46, (255, 255, 255), 1, cv2.LINE_AA); R.append(a)
    while len(R) % c: R.append(np.zeros_like(R[0]))
    cv2.imwrite(out, np.vstack([np.hstack(R[j:j + c]) for j in range(0, len(R), c)]), [1, 90])


def sheet(M, pic, F, out): a, _ = load(pic, F[0]); L = Look(M, 100 * a.shape[1] / M.W); grid([L.frame(i, *load(pic, i)) for i in F], F, M.T, out)


def contact(film, T, F, out, ff):
    I = []
    for i in F: r = subprocess.run([ff, '-v', 'error', '-ss', f'{max(0, i / T["fps"] - .001):.4f}', '-i', film, '-frames:v', '1', '-f', 'image2pipe', '-c:v', 'mjpeg', '-q:v', '3', '-'], capture_output=True).stdout; a = cv2.imdecode(np.frombuffer(r, np.uint8), 1) if r else None; I.append(a if a is not None else np.zeros((1920, 1080, 3), np.uint8))
    grid(I, F, T, out)
