"""Picture graphics, framings, cut effects and lively captions of voice_cut.py. Everything here runs only when its field is in the cut file (references/cut-format.md). V is voice_cut."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, subprocess
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

EMOJI = 'C:/Windows/Fonts/seguiemj.ttf'
ENTER = ('drop', 'pop', 'rise', 'left', 'right', 'none'); EXIT = ('pop', 'fade', 'up'); FRAMES = ('plain', 'card', 'browser', 'phone'); ICONS = ('dot', 'tick', 'lock', 'star')
BLUR = tuple(i / 14 for i in range(11))                        # the shutter is open for two thirds of a frame
STILL = ('.png', '.jpg', '.jpeg', '.webp', '.gif'); MOVIE = ('.mp4', '.webm'); MARKS = ('point', 'ringmark', 'forbid', 'hud_damage', 'hud_target', 'hud_arrow', 'hud_cursor'); RED = (232, 34, 34)
clamp = lambda x, a=0., b=1.: min(b, max(a, x))
out = lambda k: 1 - (1 - clamp(k)) ** 3
back = lambda k, c=1.4: 1 + (c + 1) * (clamp(k) - 1) ** 3 + c * (clamp(k) - 1) ** 2      # past the place and back
smooth = lambda k: clamp(k) ** 2 * (3 - 2 * clamp(k))
even = lambda x: int(round(x / 2)) * 2


def stickers():
    """The kinds sticker and picture lie in their own file."""
    import stickers as m; return m


def memes(k):
    """The kinds reaction and gif lie in reactions.py, the effects of one moment in memefx.py and vfx_more.py, the game HUD in hud.py."""
    return next((m for m in packs() if k in m.KINDS), None)


@functools.lru_cache(1)
def packs():
    """Every file next door that brings own kinds."""
    import importlib; return [importlib.import_module(n) for n in ('reactions', 'memefx', 'vfx_more', 'hud', 'hud2') if os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), n + '.py'))]


# ---------- pictures
@functools.lru_cache(32)
def source(V, f, w, h, mode, sec, fps):
    """(RGBA frames, seconds at which each ends) of a picture or clip. mode "width": w wide and at most h high; "cover" and "contain": exactly w x h."""
    def size(sw, sh):
        k = max(w / sw, h / sh) if mode == 'cover' else min(w / sw, h / sh); return max(2, even(sw * k)), max(2, even(sh * k))
    def fit(q):
        if mode == 'cover': y, x = (q.shape[0] - h) // 2, (q.shape[1] - w) // 2; return q[y:y + h, x:x + w]
        if mode == 'contain':
            o = blurred(q[..., :3], w, h); o = np.dstack([o, np.full((h, w), 255, np.uint8)]); over(o, q, (w - q.shape[1]) // 2, (h - q.shape[0]) // 2); return o
        return q
    if f.lower().endswith(MOVIE):
        sw, sh = V.probe(f)[:2]; a, b = size(sw, sh); r = subprocess.run([V.FF, '-v', 'error', '-i', f, '-t', f'{sec:.3f}', '-vf', f'fps={fps},scale={a}:{b}:flags=lanczos:in_color_matrix={V.matrix(f)}', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-'], capture_output=True).stdout
        n = len(r) // (a * b * 4)
        if not n: raise OSError('cannot read ' + f)
        return [fit(q) for q in np.frombuffer(r[:n * a * b * 4], np.uint8).reshape(n, b, a, 4)], [(i + 1) / fps for i in range(n)]
    F, T, t = [], [], 0.
    with Image.open(f) as im:
        for i in range(getattr(im, 'n_frames', 1)):
            im.seek(i); d = im.info.get('duration', 100) / 1000; t += d if d > .011 else .1; q = im.convert('RGBA'); F.append(fit(np.array(q.resize(size(*q.size), Image.LANCZOS)))); T.append(t)
            if t >= sec: break
    return F, T


def playing(F, T, u): return int(np.searchsorted(T, u % T[-1] + 1e-6, 'right')) % len(F)


def over(o, q, x, y):
    """RGBA q onto RGBA o, top left at x y, both inside."""
    s = o[max(0, y):y + q.shape[0], max(0, x):x + q.shape[1]]; q = q[max(0, -y):, max(0, -x):][:s.shape[0], :s.shape[1]]; s = s[:q.shape[0], :q.shape[1]]; a = q[..., 3:] / 255.; b = s[..., 3:] / 255.; al = a + b * (1 - a)
    s[..., :3] = np.round((q[..., :3] * a + s[..., :3] * b * (1 - a)) / np.maximum(al, 1e-6)); s[..., 3:] = np.round(al * 255)


def rounded(q, r):
    m = Image.new('L', (q.shape[1], q.shape[0]), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, q.shape[1] - 1, q.shape[0] - 1), r, 255); q = q.copy(); q[..., 3] = np.minimum(q[..., 3], np.array(m)); return q


def shadow(q, pad=36, k=.5):
    """The same picture with a soft shadow under it, the middle stays the middle."""
    o = np.zeros((q.shape[0] + 2 * pad, q.shape[1] + 2 * pad, 4), np.uint8); o[pad + 12:pad + 12 + q.shape[0], pad:pad + q.shape[1], 3] = (q[..., 3] * k).astype(np.uint8); o[..., 3] = cv2.GaussianBlur(o[..., 3], (0, 0), 13); over(o, q, pad, pad); return o


def premult(q):
    q = q.copy(); q[..., :3] = (q[..., :3] * (q[..., 3:] / 255.) + .5).astype(np.uint8); return q


def put(im, q, at, al=1.):
    """Premultiplied RGBA on the frame. at = [(cx, cy, scale, degrees)]: more than one is motion blur."""
    h, w = q.shape[:2]; H, W = im.shape[:2]; M = []
    for cx, cy, k, a in at: m = cv2.getRotationMatrix2D((w / 2, h / 2), a, max(.01, k)); m[:, 2] += (cx - w / 2, cy - h / 2); M.append(m)
    c = np.array([(0, 0, 1), (w, 0, 1), (0, h, 1), (w, h, 1)], float).T; p = np.concatenate([m @ c for m in M], 1); x0, y0 = max(0, int(p[0].min())), max(0, int(p[1].min())); x1, y1 = min(W, int(math.ceil(p[0].max()))), min(H, int(math.ceil(p[1].max())))
    if x1 <= x0 or y1 <= y0 or al <= 0: return
    s = 0.
    for m in M: m[:, 2] -= (x0, y0); s = s + cv2.warpAffine(q, m, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR).astype(np.float32)
    s *= al / len(M); r = im[y0:y1, x0:x1]; r[:] = np.clip(r * (1 - s[..., 3:] / 255) + s[..., :3] + .5, 0, 255).astype(np.uint8)


def hot(V, g): return V.COL.get(g.get('color', 'a'), V.COL['a'])
def text(V, s, h, col, font, wide, rim=None):
    q = V.letters(str(s), round(h), col, font) if rim is None else flat(str(s), round(h), col, font)
    if q.shape[1] > wide: q = cv2.resize(q, (int(wide), max(1, round(q.shape[0] * wide / q.shape[1]))), interpolation=cv2.INTER_AREA)
    return q


def flat(s, h, col, font):
    """Letters without a rim: on a panel or a coloured pill."""
    f = ImageFont.truetype(font, max(8, round(h))) if isinstance(font, str) else font; a, b, c, d = f.getbbox(s); A, D = f.getmetrics(); im = Image.new('L', (max(1, c - a) + 4, max(1, d - b) + 4), 0); ImageDraw.Draw(im).text((2 - a, 2 - b), s, font=f, fill=255); m = np.array(im); o = np.zeros((*m.shape, 4), np.uint8); o[..., :3] = col; o[..., 3] = m; return o


def blurred(im, w, h, dim=.55):
    k = max(w / im.shape[1], h / im.shape[0]); q = cv2.resize(im, (max(w // 8, round(im.shape[1] * k / 8)), max(h // 8, round(im.shape[0] * k / 8))), interpolation=cv2.INTER_AREA); y, x = (q.shape[0] - h // 8) // 2, (q.shape[1] - w // 8) // 2; q = cv2.GaussianBlur(q[y:y + h // 8, x:x + w // 8], (0, 0), 5); return (cv2.resize(q, (w, h), interpolation=cv2.INTER_CUBIC) * dim).astype(np.uint8)


# ---------- the graphics
def framed(V, g, pic, font):
    """The picture in its frame."""
    kind = g.get('frame', 'plain'); h, w = pic.shape[:2]
    if kind == 'plain': return rounded(pic, 26)
    if kind == 'phone':
        e = max(14, round(w * .035)); o = V.box(w + 2 * e, h + 2 * e, (14, 14, 18), (120, 126, 140), e * 4, 5, 255); over(o, rounded(pic, e * 3), e, e); n = round(w * .28); over(o, V.box(n, e * 2, (14, 14, 18), None, e, 0, 255), (o.shape[1] - n) // 2, e + e // 2); return o
    if kind == 'browser':
        bar = 78; o = V.box(w + 12, h + bar + 6, (36, 40, 52), (100, 108, 128), 30, 3, 255)
        for i, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))): cv2.circle(o, (40 + i * 40, bar // 2), 12, (*c, 255), -1, cv2.LINE_AA)
        if g.get('title'): q = text(V, g['title'], 28, V.COL['w'], font, w - 200); over(o, q, max(160, (o.shape[1] - q.shape[1]) // 2), (bar - q.shape[0]) // 2)
        over(o, rounded(pic, 16), 6, bar); return o
    p = 22; R = [text(V, g[k], s, V.COL.get(g.get('color', 'y'), V.COL['y']) if k == 'title' else V.COL['w'], font, w - 10) for k, s in (('title', 50), ('text', 36)) if g.get(k)]
    o = V.box(w + 2 * p, h + 2 * p + sum(r.shape[0] + 6 for r in R) + (8 if R else 0), (22, 25, 36), (74, 82, 112), 40, 4, 250); over(o, rounded(pic, 22), p, p); y = p + h + 12
    for r in R: over(o, r, (o.shape[1] - r.shape[1]) // 2, y); y += r.shape[0] + 6
    return o


def chrome(g):
    """(pixels beside the picture, above and below it) that the frame adds."""
    return {'card': (44, 44 + 140 * bool(g.get('title') or g.get('text'))), 'browser': (12, 84), 'phone': (80, 80)}.get(g.get('frame'), (0, 0))


def icon(name, n, col):
    s = n * 3; o = np.zeros((s, s, 4), np.uint8); c = (*col, 255); P = lambda *p: (np.array(p) * s).astype(np.int32)
    if name == 'dot': cv2.circle(o, (s // 2, s // 2), int(s * .3), c, -1, cv2.LINE_AA)
    elif name == 'tick': cv2.polylines(o, [P((.12, .52), (.4, .8), (.9, .2))], False, c, int(s * .17), cv2.LINE_AA)
    elif name == 'lock': cv2.ellipse(o, (s // 2, int(s * .42)), (int(s * .22), int(s * .28)), 0, 180, 360, c, int(s * .11), cv2.LINE_AA); cv2.rectangle(o, tuple(P((.18, .42))[0]), tuple(P((.82, .92))[0]), c, -1)
    else: cv2.fillPoly(o, [np.array([(s / 2 + math.cos(-math.pi / 2 + i * math.pi / 5) * s * (.48 if i % 2 == 0 else .21), s * .53 + math.sin(-math.pi / 2 + i * math.pi / 5) * s * (.48 if i % 2 == 0 else .21)) for i in range(10)], np.int32)], c, cv2.LINE_AA)
    return cv2.resize(o, (n, n), interpolation=cv2.INTER_AREA)


def emoji(chars, px):
    """RGBA of colour emoji, or None without the font."""
    if not os.path.exists(EMOJI): return None
    f = ImageFont.truetype(EMOJI, px); s = chars.replace('\ufe0f', ''); a, b, c, d = f.getbbox(s); im = Image.new('RGBA', (max(1, c - a) + 8, max(1, d - b) + 8), (0, 0, 0, 0)); ImageDraw.Draw(im).text((4 - a, 4 - b), s, font=f, embedded_color=True); return np.array(im)


def arrow(z, frm, curve):
    """(RGBA arrow, tip inside it, unit vector from the tip towards where it comes from)."""
    a = math.radians(frm); d = np.array((math.cos(a), -math.sin(a))); L = 330 * z; head = 120 * z; wide = 48 * z; edge = max(5, round(11 * z))
    e = -d
    if curve: t = math.radians(35); e = np.array(((math.cos(t), -math.sin(t)), (math.sin(t), math.cos(t)))) @ e
    base = -e * head * .85; tail = d * L; mid = base - e * L * .45 if curve else (tail + base) / 2; line = np.array([(1 - k) ** 2 * tail + 2 * k * (1 - k) * mid + k * k * base for k in np.linspace(0, 1, 40)]); n = np.array((-e[1], e[0])); tri = np.array([(0, 0), -e * head + n * head * .6, -e * head - n * head * .6])
    lo = np.minimum(line.min(0), tri.min(0)) - wide - edge; hi = np.maximum(line.max(0), tri.max(0)) + wide + edge; w, h = (hi - lo).astype(int) + 1; m = np.zeros((h * 2, w * 2), np.uint8); P = lambda q: ((q - lo) * 2).astype(np.int32)
    cv2.polylines(m, [P(line)], False, 255, int(wide * 2), cv2.LINE_AA); cv2.fillPoly(m, [P(tri)], 255, cv2.LINE_AA); m = cv2.resize(m, (int(w), int(h)), interpolation=cv2.INTER_AREA); big = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * edge + 1,) * 2))
    o = np.zeros((h, w, 4), np.uint8); o[..., :3] = 255; o[..., 3] = big; q = np.zeros_like(o); q[..., :3] = RED; q[..., 3] = m; over(o, q, 0, 0); p = shadow(o); return p, -lo + 36, d


def sprite(V, P, g, font, u, sec, cache):
    """RGBA of a graphic without its movement and the size of its body. u = seconds since it came."""
    k = g['kind']; z = g.get('size', 1.); W, T = V.W, V.H_
    if k == 'image':
        ex, ey = chrome(g); w = even(min(W * g.get('wide', .7) * z, W - ex - 24)); F, E = source(V, V.rel(P, g['file']), w, even(T * .64 - ey), 'width', sec, P.get('fps', 30)); i = playing(F, E, u)
        if cache.get('i') != i: q = framed(V, g, F[i], font); cache.update(i=i, q=(premult(shadow(q)), (q.shape[1], q.shape[0])))
        return cache['q']
    live = round(min(u, g.get('take', min(1.2, sec * .6)) + .1) * P.get('fps', 30)) if k in ('count', 'stat') else 0
    if cache.get('i') == live: return cache['q']
    col = V.COL.get(g.get('color', 'y'), V.COL['y'])
    if k == 'pill':
        t = text(V, g['text'], 36 * z, V.COL.get(g.get('color', 'w'), V.COL['w']), font, W * .8); n = round(44 * z) if g.get('icon') else 0; h = t.shape[0] + round(24 * z); q = V.box(t.shape[1] + n + (14 if n else 0) + round(60 * z), h, (16, 18, 28), (130, 138, 165), h // 2, 3, 238); x = round(28 * z)
        if n: over(q, icon(g['icon'], n, V.COL.get(g.get('color', 'y'), V.COL['y'])), x, (h - n) // 2); x += n + 14
        over(q, t, x, (h - t.shape[0]) // 2)
    elif k == 'count':
        a, b = g.get('start', 0), g.get('end', 10); v = a + (b - a) * out(u / max(.05, g.get('take', min(1., sec * .6)))); n = text(V, f"{v:.{g.get('digits', 0)}f}{g.get('unit', '')}", 180 * z, col, font, W * .9); R = [n]
        if g.get('text'): t = text(V, g['text'], 46 * z, V.COL['w'], font, W * .8); p = V.box(t.shape[1] + 64, t.shape[0] + 24, (16, 18, 28), None, (t.shape[0] + 24) // 2, 0, 228); over(p, t, 32, 12); R.append(p)
        q = V.stackpic(R, 0, lambda w, h: np.zeros((int(h), int(w), 4), np.uint8), gap=8)
    elif k == 'steps':
        now = int(g.get('now', 1)) - 1; R = []
        for i, s in enumerate(g['items']):
            t = text(V, s, 30 * z, V.COL['w'] if i == now else (160, 166, 184), font, 420); h = t.shape[0] + 24; p = V.box(t.shape[1] + 44, h, (36, 130, 66) if i == now else (16, 18, 28), (255, 255, 255) if i == now else (80, 86, 108), h // 2, 4 if i == now else 2, 245 if i == now else 222); over(p, t, 22, 12); R.append(p)
        q = np.zeros((max(r.shape[0] for r in R), sum(r.shape[1] for r in R) + 12 * (len(R) - 1), 4), np.uint8); x = 0
        for r in R: over(q, r, x, 0); x += r.shape[1] + 12
        if q.shape[1] > W * .94: q = cv2.resize(q, (int(W * .94), round(q.shape[0] * W * .94 / q.shape[1])), interpolation=cv2.INTER_AREA)
    elif k == 'chapters':          # where are we in the list: a small line and a row of numbers, the current one opened with its name
        now = int(g.get('now', 1)) - 1; R = []; lit = hot(V, g)
        for i, s in enumerate(g['items']):
            on = i == now; t = text(V, f'{i + 1}  {s}' if on else str(i + 1), 32 * z, (12, 16, 28) if on else (225, 230, 242) if i < now else (128, 136, 158), font, W * .5, rim=0); h = round(58 * z); p = V.box(t.shape[1] + round((44 if on else 32) * z), h, lit if on else (16, 18, 28), None, h // 2, 0, 255 if on else 0); over(p, t, (p.shape[1] - t.shape[1]) // 2, (h - t.shape[0]) // 2); R.append(p)
        e = round(8 * z); w = sum(r.shape[1] for r in R) + e * (len(R) + 1); h = R[0].shape[0] + 2 * e; q = V.box(w, h, (16, 18, 28), None, h // 2, 0, 235); x = e
        for r in R: over(q, r, x, e); x += r.shape[1] + e
        if g.get('line'): q = V.stackpic([text(V, str(g['line']).upper(), 28 * z, V.COL['w'], font, W * .8), q], 0, lambda w, h: np.zeros((int(h), int(w), 4), np.uint8), gap=round(6 * z))
        if q.shape[1] > W * .94: q = cv2.resize(q, (int(W * .94), round(q.shape[0] * W * .94 / q.shape[1])), interpolation=cv2.INTER_AREA)
    elif k == 'big':          # one to four key words, the *starred* one in colour
        R = []
        for line in str(g['text']).split('\n'):
            X = [text(V, w.strip('*'), 104 * z, col if w.startswith('*') else V.COL['w'], font, W * .9) for w in line.split()]; gap = round(26 * z); o = np.zeros((max(x.shape[0] for x in X), sum(x.shape[1] for x in X) + gap * (len(X) - 1), 4), np.uint8); x0 = 0
            for x in X: over(o, x, x0, o.shape[0] - x.shape[0]); x0 += x.shape[1] + gap
            R.append(o if o.shape[1] <= W * .88 else cv2.resize(o, (int(W * .88), round(o.shape[0] * W * .88 / o.shape[1])), interpolation=cv2.INTER_AREA))
        q = V.stackpic(R, 0, lambda w, h: np.zeros((int(h), int(w), 4), np.uint8), gap=round(4 * z))
    elif k == 'stat':          # a dark panel: what is counted, the number, a bar that fills
        a, b = g.get('start', 0), g['end']; m = out(u / max(.05, g.get('take', min(1.2, sec * .6)))); v = a + (b - a) * m; w, h = round(W * g.get('wide', .82)), round(286 * z); q = V.box(w, h, (16, 18, 28), None, round(30 * z), 0, 236); x = round(38 * z)
        over(q, text(V, str(g.get('text', '')).upper(), 28 * z, (176, 184, 206), font, w * .8, rim=0), x, round(24 * z)); n = text(V, f"{v:.{g.get('digits', 0)}f}{g.get('unit', '')}", 122 * z, col if m > .99 else V.COL['w'], font, w * .6); over(q, n, x, round(62 * z))
        if 'of' in g: t = text(V, f"/ {g['of']}{g.get('unit', '')}", 58 * z, (150, 158, 180), font, w * .35, rim=0); over(q, t, x + n.shape[1] + round(18 * z), round(62 * z) + round(122 * z) - t.shape[0] - round(4 * z))
        y = h - round(40 * z); e = w - 2 * x; f = clamp(v / g.get('of', max(a, b) or 1)); th = round(12 * z); cv2.line(q, (x, y), (x + e, y), (58, 64, 84, 255), th, cv2.LINE_AA); f > .01 and cv2.line(q, (x, y), (x + round(e * f), y), (*hot(V, g), 255), th, cv2.LINE_AA)
    elif k == 'recap':          # a picture out of the film itself, as a small card with its number
        w = round(W * .30 * z); h = round(w * 1.28); c = cv2.VideoCapture(V.rel(P, g['file'])); c.set(cv2.CAP_PROP_POS_MSEC, 1000 * g.get('from', .5)); ok, f = c.read(); c.release(); f = f[..., ::-1] if ok else np.zeros((1920, 1080, 3), np.uint8)
        H0, W0 = f.shape[:2]; zz = g.get('zoom', 1.25); cw = W0 / zz; ch = cw * 1.28; x0 = int(clamp(g.get('cx', .5) * W0 - cw / 2, 0, W0 - cw)); y0 = int(clamp(g.get('cy', .5) * H0 - ch / 2, 0, H0 - ch)); f = cv2.resize(f[y0:int(y0 + ch), x0:int(x0 + cw)], (w, h), interpolation=cv2.INTER_AREA)
        q = V.box(w + 12, h + 12, hot(V, g), None, 34, 0, 255); over(q, rounded(np.dstack([f, np.full(f.shape[:2], 255, np.uint8)]), 28), 6, 6); t = text(V, str(g.get('n', 1)), 46 * z, (12, 16, 28), font, w * .5, rim=0); p = V.box(round(66 * z), round(60 * z), hot(V, g), None, 18, 0, 255); over(p, t, (p.shape[1] - t.shape[1]) // 2, (p.shape[0] - t.shape[0]) // 2); over(q, p, 14, 14)
        if g.get('text'): t = text(V, g['text'], 44 * z, V.COL['w'], font, w * .9); over(q, t, (q.shape[1] - t.shape[1]) // 2, q.shape[0] - t.shape[0] - 18)
    elif k == 'forbid':
        n = round(W * .4 * z); m = np.zeros((n * 2, n * 2), np.uint8); c = n; r = int(n * .86); cv2.circle(m, (c, c), r, 255, int(n * .22), cv2.LINE_AA); e = int(r * .7); cv2.line(m, (c - e, c - e), (c + e, c + e), 255, int(n * .22), cv2.LINE_AA); m = cv2.resize(m, (n, n), interpolation=cv2.INTER_AREA)
        big = cv2.dilate(m, np.ones((9, 9), np.uint8)); q = np.zeros((n, n, 4), np.uint8); q[..., :3] = 255; q[..., 3] = (big * .7).astype(np.uint8); red = np.zeros_like(q); red[..., :3] = RED; red[..., 3] = m; over(q, red, 0, 0); q[..., 3] = (q[..., 3] * .76).astype(np.uint8)
    else:
        q = emoji(str(g['text']), round(230 * z))
        if q is None: q = np.zeros((2, 2, 4), np.uint8)
    cache.update(i=live, q=(premult(q if k == 'forbid' else shadow(q)), (q.shape[1], q.shape[0]))); return cache['q']


PLACE = dict(image=(.5, .36), pill=(.22, .11), count=(.5, .3), forbid=(.5, .4), emoji=(.5, .3), steps=(.5, .07), chapters=(.5, .085), big=(.5, .2), stat=(.5, .2), recap=(.5, .42), point=(.5, .4), ringmark=(.5, .4))
def place(V, g): x, y = PLACE.get(g['kind'], (.5, .5)); return g.get('x', x) * V.W, g.get('y', y) * V.H_


def draw(V, P, im, g, u, sec, cache, font):
    """One graphic on the frame, u seconds after it came, sec long."""
    k = g['kind']; fps = P.get('fps', 30); left = sec - u
    if k == 'emoji' and not os.path.exists(EMOJI): return
    if k in ('sticker', 'picture'): getattr(stickers(), k)(V, P, im, g, u, sec, cache, font); return
    if memes(k): memes(k).draw(V, P, im, g, u, sec, cache, font); return
    if k == 'panel':
        side = g.get('side', 'bottom'); h = even(V.H_ * clamp(g.get('share', .5), .4, .6)); F, E = source(V, V.rel(P, g['file']), V.W, h, g.get('fit', 'cover'), sec, fps); i = playing(F, E, u)
        if cache.get('i') != i:
            o = np.zeros((h + 28, V.W, 4), np.uint8); o[..., 3] = np.r_[np.linspace(0, 110, 28), np.zeros(h)][:, None].astype(np.uint8)
            if side == 'top': o = o[::-1].copy()            # line and shadow lie on the inner edge, the picture stays upright
            y0 = 28 if side == 'bottom' else 0; o[y0:y0 + h] = F[i]; e = 28 if side == 'bottom' else h - 8; o[e:e + 8] = (255, 255, 255, 255); cache.update(i=i, q=premult(o))
        q = cache['q']; off = lambda v: (h + 28) * max(1 - out((v * fps + 1) / (.3 * fps)), clamp((v - sec + .24) / .22) ** 2); y = lambda v: (V.H_ - (h + 28) / 2 + off(v)) if side == 'bottom' else ((h + 28) / 2 - off(v))
        fi = int(u * fps + 1e-6); put(im, q, [(V.W / 2, y(u - s / fps), 1., 0.) for s in (BLUR if fi < 2 else (0,))]); return
    x, y = place(V, g)
    if k == 'ringmark': ring(V, im, g, x, y, u, left); return
    if k == 'point':
        if 'q' not in cache: q, tip, d = arrow(g.get('size', 1.), g.get('from', 45), g.get('curve')); cache['q'] = premult(q), tip, d
        q, tip, d = cache['q']; mid = np.array((q.shape[1], q.shape[0])) / 2
        def at(v): far = 340 * (1 - back((v * fps + 1) / (.3 * fps), 1.2)) + 18 * abs(math.sin(math.pi * 1.5 * max(0., v - .3))); c = np.array((x, y)) - tip + mid + d * far; return float(c[0]), float(c[1]), 1., 0.
        fi = int(u * fps + 1e-6); put(im, q, [at(u - s / fps) for s in (BLUR if fi < 2 else (0,))], min(1., (fi + 1) / 2, left / .1)); return
    q, _ = sprite(V, P, g, font, u, sec, cache); enter = g.get('enter', 'pop') if k == 'image' else 'pop'; leave = g.get('exit', 'fade') if k == 'image' else 'fade'; tilt = g.get('tilt', 0); idle = g.get('float', k in ('image', 'emoji'))
    def at(v):
        p = (v * fps + 1) / (.3 * fps); cx, cy, s, a = x, y, 1., float(tilt); e = back(p)
        if enter == 'pop': s = .35 + .65 * e
        elif enter == 'drop': cy -= 520 * (1 - e)
        elif enter == 'rise': cy += 520 * (1 - e)
        elif enter in ('left', 'right'): cx += 640 * (1 - e) * (-1 if enter == 'left' else 1)
        if enter != 'none': a += (-1 if enter == 'right' else 1) * 5 * math.sin(max(0., v) * 15) * math.exp(-max(0., v) * 8)
        if idle: cy += 6 * math.sin(2 * math.pi * v / 2.8) * clamp(v / .4); a += .4 * math.sin(2 * math.pi * v / 3.7) * clamp(v / .4)
        r = clamp((v - sec + .2) / .18)
        if leave == 'up': cy -= 700 * r * r
        elif leave == 'pop': s *= 1 + .14 * math.sin(math.pi * min(r, .5)) - 1.14 * clamp((r - .5) * 2) ** 2
        return cx, cy, s, a
    if k == 'recap':          # comes up big in the middle, then flies into its place in the row
        n, of = g.get('n', 1), g.get('of', 3); rest = g.get('hold', .55); s1 = min(1., .92 / (of * .315)) * .98; tx, ty = V.W * (.5 + (n - (of + 1) / 2) * .315 * s1), V.H_ * g.get('row', .2)
        def fly(v): e = clamp((v - rest) / .28); e = e * e * (3 - 2 * e); p = back((v * fps + 1) / (.3 * fps)); return x + (tx - x) * e, y + (ty - y) * e - 60 * math.sin(math.pi * e), (.4 + .6 * p) * (1.32 + (s1 - 1.32) * e), 6 * (1 - p) - 7 * math.sin(math.pi * e)
        put(im, q, [fly(u - s / fps) for s in (BLUR if 0 < u - rest < .28 or u * fps < 2 else (0,))], min(1., (u * fps + 1) / 3) * (1 - clamp((u - sec + .2) / .18))); return
    if k == 'chapters': a = 1. if g.get('stay') else min(1., (u * fps + 1) / 5); put(im, q, [(x, y - 30 * (1 - a), 1., 0.)], a * (1 - clamp((u - sec + .1) / .1) * (not g.get('stays')))); return
    if k == 'big': p = clamp((u * fps + 1) / 6); e = 1 - (1 - p) ** 3; put(im, q, [(x, y + 46 * (1 - e), .9 + .1 * e + .05 * math.sin(math.pi * p), 0.)], e * (1 - clamp((u - sec + .14) / .12))); return
    fi = int(u * fps + 1e-6); r = clamp((u - sec + .2) / .18); al = (min(1., (fi + 1) / 3) if enter != 'none' else 1.) * (1 - r if leave != 'pop' else 1.)
    if k == 'count': c = 1 + .12 * max(0., 1 - abs(u - g.get('take', min(1., sec * .6)) - .07) / .09); X, Y, s, a = at(u); put(im, q, [(X, Y, s * c, a)], al); return
    put(im, q, [at(u - s / fps) for s in (BLUR if fi < 2 and enter != 'none' else (0,))], al)


def ring(V, im, g, x, y, u, left):
    """An ellipse drawn by hand: a little more than once round, not quite closed."""
    W = V.W; rx, ry = g.get('rx', .18) * W, g.get('ry', .1) * W; p = smooth((u + .03) / .4); z = g.get('size', 1.)
    t = np.linspace(0, 2.24 * math.pi * p, max(2, int(140 * p))); w = 1 + .05 * np.sin(2.3 * t + 1) + .05 * (t / math.pi) - .06; a = t - 1.9; px = rx * w * np.cos(a); py = ry * w * np.sin(a); c, s = math.cos(-.07), math.sin(-.07); pts = np.stack([x + px * c - py * s, y + px * s + py * c], 1)
    col = V.COL.get(g.get('color', 'r'), V.COL['r']); n = int(max(rx, ry) * 1.2) + 40; x0, y0 = max(0, int(x) - n), max(0, int(y) - n); r = im[y0:int(y) + n, x0:int(x) + n]
    if not r.size: return
    for wide, c, al in ((round(28 * z), (20, 8, 10), .45), (round(16 * z), col, 1.)):
        m = np.zeros(r.shape[:2], np.uint8); cv2.polylines(m, [((pts - (x0, y0)) * 4).astype(np.int32)], False, 255, max(1, wide), cv2.LINE_AA, 2); m = m[..., None] / 255. * al * clamp(left / .12); r[:] = (r * (1 - m) + np.array(c) * m).astype(np.uint8)


# ---------- the shots
def cropped(V, s, f, at, n, fps, speed, w, h, look):
    """A tighter framing out of the same clip, taken from the source at the larger size; "crop_to" moves there."""
    a = s.get('crop', [.5, .5, 1]); b = s.get('crop_to', a); top = clamp(max(a[2], b[2]), 1, 1.8); W2, H2 = even(w * top), even(h * top)
    for j, im in enumerate(V.frames(f, at, n, fps, speed, w=W2, h=H2, look=look)):
        e = smooth(j / max(1, n - 1)); z = clamp(a[2] + (b[2] - a[2]) * e, 1, 1.8); ww, hh = w * top / z, h * top / z; x0 = clamp((a[0] + (b[0] - a[0]) * e) * W2 - ww / 2, 0, W2 - ww); y0 = clamp((a[1] + (b[1] - a[1]) * e) * H2 - hh / 2, 0, H2 - hh)
        if a == b: x, y = round(x0), round(y0); yield im[y:y + h, x:x + w].copy()
        else: yield cv2.warpAffine(im, np.float32([[w / ww, 0, -x0 * w / ww], [0, h / hh, -y0 * h / hh]]), (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def blurfill(V, P, s, f, at, n, fps, speed, w, h, look):
    """A wide clip or picture in full width in the middle, over its own blurred copy."""
    if isinstance(s['blurfill'], str):
        with Image.open(V.rel(P, s['blurfill'])) as q: pic = np.array(q.convert('RGB').resize((w, max(2, even(w * q.height / q.width))), Image.LANCZOS))
        if pic.shape[0] > h: y = (pic.shape[0] - h) // 2; pic = pic[y:y + h]
        S = (pic for _ in range(n))
    else: sw, sh = V.probe(f)[:2]; S = V.frames(f, at, n, fps, speed, w=w, h=min(h, even(w * sh / sw)), look=look)
    for im in S:
        o = blurred(im, w, h); y = (h - im.shape[0]) // 2; o[y:y + im.shape[0]] = im; yield o


def cut(V, im, s, j, fps, prev):
    """What happens at the start of a shot: out of a zoom blur, a crossfade, a glitch."""
    u = j / fps
    if s.get('open') and u < .25:
        e = 1 - u / .25; k = 1 + .35 * e * e; im = (sum(V.zoomed(im, k * (1 + .16 * e * i / 7)).astype(np.float32) for i in range(8)) / 8).astype(np.uint8)
    if s.get('dissolve') and prev is not None:
        n = round(clamp(s['dissolve'], .1, .25) * fps)
        if j < n: a = (j + 1) / (n + 1); im = (prev * (1 - a) + im * a + .5).astype(np.uint8)
    if s.get('glitch') and j < 3:
        R = np.random.default_rng(31 + j); d = (34, 22, 10)[j]; o = im.copy(); o[..., 0] = np.roll(im[..., 0], d, 1); o[..., 2] = np.roll(im[..., 2], -d, 1)
        for _ in range(7 - 2 * j): y = int(R.integers(0, im.shape[0] - 160)); n = int(R.integers(24, 150)); o[y:y + n] = np.roll(o[y:y + n], int(R.integers(-3 * d, 3 * d)), 1)
        im = o
    return im


# ---------- captions
def plate(V, im, w, h, x, y): V.lay(im, V.box(w, h, (12, 12, 18), None, min(30, h // 3), 0, 195), x, y)


def caption(V, P, im, t, a, ws, starts, y0):
    """"pop", "box" and "sing" of the captions of a film that is not Minecraft."""
    c = P['captions']; fps = P.get('fps', 30); f = max(0, int((t - a) * fps + 1e-6)); tot = sum(q.shape[1] for q in ws) + 26 * (len(ws) - 1); fit = min(1, V.W * (.82 if c.get('sing') else .9) / tot)
    k = fit * (.7 + .3 * min(1., f / 2) if c.get('pop') else 1 + .1 * max(0, 1 - (t - a) / .09)); now = max((i for i, s in enumerate(starts) if s - .05 <= t), default=0) if c.get('sing') else None; x = V.W / 2 - tot * k / 2
    if c.get('box'): plate(V, im, round(tot * k) + 64, round(max(q.shape[0] for q in ws) * k) + 30, V.W / 2, y0)
    last = []
    for i, q in enumerate(ws):
        w = q.shape[1] * k
        if now is None: V.lay(im, q, x + w / 2, y0, k)
        elif i == now: last = [(q, x + w / 2, y0, k * 1.15)]
        else: d = q.copy(); d[..., :3] = (d[..., :3] * .66).astype(np.uint8); V.lay(im, d, x + w / 2, y0, k)
        x += w + 26 * k
    for q in last: V.lay(im, *q)                                  # the spoken word lies over its neighbours


def mc_caption(V, P, im, t, a, q, y):
    c = P['captions']; f = max(0, int((t - a) * P.get('fps', 30) + 1e-6))
    if c.get('pop') and f < 2: k = .7 + .15 * f; s = cv2.resize(q, (round(q.shape[1] * k), round(q.shape[0] * k)), interpolation=cv2.INTER_NEAREST)
    else: s = q
    top = V.MC_TOP if y is None else round(y * V.H_ - q.shape[0] / 2); mid = top + q.shape[0] / 2
    if c.get('box'): plate(V, im, s.shape[1] + 44, s.shape[0] + 12, V.W / 2, mid)
    V.over(im, s, (V.W - s.shape[1]) // 4 * 2, round(mid - s.shape[0] / 2))


# ---------- sounds and check
def sounds(V, P, O, A, end):
    """(second, sound, loudness) of the entrances."""
    E = [(s['_t'] + .1, 'whoosh', .9) for s in A if s.get('open')]
    for g in P.get('graphics', []):
        k = g.get('kind')
        if k not in V.NEW or g.get('quiet') or k == 'emoji' and not os.path.exists(EMOJI): continue
        a, b = V.span(P, g, O, end); fly = k in ('panel', 'point') or k == 'image' and g.get('enter', 'pop') in ('drop', 'rise', 'left', 'right')
        if k in ('sticker', 'picture'): E += stickers().sounds(V, g, a, b); continue
        if memes(k): E += memes(k).sounds(V, g, a, b); continue
        if k == 'chapters': E += [(a + .02, 'click', .5)] if not g.get('stay') else []; continue
        if k == 'recap': E += [(a + .03, 'pop', .8), (a + g.get('hold', .55) + .06, 'whoosh', .5)]; continue
        if k in ('count', 'stat'):
            d = min(b - a, g.get('take', min(1.2, (b - a) * .6))); E += [(a + i * .1, 'tick', .55) for i in range(max(1, int(d / .1)))] if g.get('start', 0) != g.get('end', 10) else []
        elif not (k == 'image' and g.get('enter') == 'none'): E.append((a + (.1 if fly else .03), 'whoosh' if fly else 'pop', .8))
    return E


def area(V, P, g, sec, font):
    """x0 y0 x1 y1 of a graphic at rest, or None when it has no fixed place."""
    k = g['kind']
    if k in ('flash', 'iris'): return None
    if k == 'panel': h = V.H_ * clamp(g.get('share', .5), .4, .6); return (0, 0, V.W, h) if g.get('side') == 'top' else (0, V.H_ - h, V.W, V.H_)
    x, y = (None, None)
    if k == 'ringmark': x, y = place(V, g); rx, ry = g.get('rx', .18) * V.W, g.get('ry', .1) * V.W; return x - rx, y - ry, x + rx, y + ry
    if k == 'point': q, tip, _ = arrow(g.get('size', 1.), g.get('from', 45), g.get('curve')); x, y = place(V, g); x0, y0 = x - tip[0], y - tip[1]; return x0 + 36, y0 + 36, x0 + q.shape[1] - 36, y0 + q.shape[0] - 36
    if k == 'recap': return None          # it moves
    if k in ('sticker', 'picture'): return stickers().area(V, P, g, sec)
    if memes(k): return memes(k).area(V, P, g, sec, font)
    if k in V.NEW: _, (w, h) = sprite(V, P, g, font, 9., .2 if k == 'image' else sec, {}); x, y = place(V, g)
    else:
        if k == 'text' and V.is_mc(P): q = V.mc_words(((str(g['text']), V.MC_COL['y']),), round(12 * g.get('size', 1.))); y = g.get('y', V.MC_TEXT_Y / V.H_) * V.H_
        else: q = V.graphic(P, g, 9., sec, font); y = g.get('y', {'chat': .8, 'toast': .12, 'died': .42}.get(k, .24)) * V.H_
        w, h = min(q.shape[1], V.W * .92), q.shape[0]; x = g.get('x', .5) * V.W
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def check(V, P, O, S, A, end):
    o = []; add = lambda *a: o.append(a); bad = set(); G = P.get('graphics', [])
    for i, g in enumerate(G):
        k = g.get('kind'); n = f'graphic {i + 1}'
        if k not in V.NEW: continue
        def fail(m): add('FAIL', n, m); bad.add(i)
        if k in ('sticker', 'picture'): [fail(m) if l == 'FAIL' else add(l, n, m) for l, m in stickers().check(V, P, g)]; continue
        if memes(k): [fail(m) if l == 'FAIL' else add(l, n, m) for l, m in memes(k).check(V, P, g)]; continue
        miss = [x for x in {'image': ('file',), 'panel': ('file',), 'pill': ('text',), 'emoji': ('text',), 'steps': ('items',), 'chapters': ('items',), 'big': ('text',), 'stat': ('end',), 'recap': ('file',), 'count': ('end',), 'point': ('x', 'y'), 'ringmark': ('x', 'y')}.get(k, ()) if x not in g]
        if miss: fail(f'{k} needs ' + ', '.join(miss)); continue
        if k in ('image', 'panel', 'recap'):
            f = V.rel(P, g['file'])
            if not os.path.isfile(f): fail(f"there is no file {g['file']}")
            elif not f.lower().endswith(STILL + MOVIE): fail('file: ' + ' '.join(STILL + MOVIE))
        for key, names in (('enter', ENTER), ('exit', EXIT), ('frame', FRAMES)) if k == 'image' else (('side', ('bottom', 'top')), ('fit', ('cover', 'contain'))) if k == 'panel' else (('icon', ICONS),) if k == 'pill' else ():
            if key in g and g[key] not in names: fail(f'{key}: ' + ' '.join(names))
        if k == 'panel' and not .4 <= g.get('share', .5) <= .6: add('WARN', n, 'share is 0.4 to 0.6')
        if k == 'chapters' and not 0 <= g.get('now', 1) <= len(g['items']): fail('now counts from 1, 0 lights none')
        if k == 'steps' and not 1 <= g.get('now', 1) <= len(g['items']): fail('now counts from 1 up to the number of items')
        if k == 'emoji' and not os.path.exists(EMOJI): add('WARN', n, 'there is no colour emoji font here: it is left out')
        elif k == 'emoji' and '\u200d' in g['text']: add('WARN', n, 'joined emoji come apart here. Use a single one')
    fields = ('crop', 'crop_to', 'open', 'dissolve', 'glitch', 'blurfill'); last = -9.
    for i, s in enumerate(A):
        n = f'shot {i + 1}'
        for key in ('crop', 'crop_to'):
            c = s.get(key)
            if c is not None and not (isinstance(c, list) and len(c) == 3 and all(isinstance(v, (int, float)) for v in c) and 0 <= c[0] <= 1 and 0 <= c[1] <= 1 and 1 <= c[2] <= 1.8): add('FAIL', n, f'{key} is [x, y, zoom]: x y 0 to 1, zoom 1 to 1.8')
        if s.get('crop') or s.get('crop_to'):
            if s['clip'] == 'room': add('WARN', n, 'crop does nothing without a clip')
            elif s.get('blurfill'): add('WARN', n, 'blurfill shows the whole width, crop is left out')
        b = s.get('blurfill')
        if isinstance(b, str) and not os.path.isfile(V.rel(P, b)): add('FAIL', n, f'there is no picture {b}')
        if b and not isinstance(b, str) and s['clip'] == 'room': add('FAIL', n, 'blurfill needs a clip or a picture file')
        if s.get('open') and i and not any(abs(s['_t'] - a) <= .2 for a, _ in S): add('WARN', n, 'open is for the first shot or where a new line starts')
        if 'dissolve' in s:
            if not .1 <= s['dissolve'] <= .25: add('WARN', n, 'dissolve is 0.1 to 0.25 s')
            if not i: add('WARN', n, 'the first shot has nothing to dissolve from')
        if s.get('glitch'):
            if s['_t'] - last < 1: add('FAIL', n, 'two glitches within a second')
            last = s['_t']
    if not any(g.get('kind') in V.NEW for g in G): return o
    import memefx, vfx_more, hud, hud2; o += memefx.film(V, P, O, A, end) + vfx_more.film(V, P, O, A, end) + hud.film(V, P, O, A, end) + hud2.film(V, P, O, A, end)
    try: font = V.font_file(P)
    except OSError: return o
    R = []
    for i, g in enumerate(G):
        if i in bad or g.get('kind') not in V.GRAPHICS: continue
        try: a, b = V.span(P, g, O, end); q = area(V, P, g, b - a, font)
        except (OSError, ValueError, KeyError, TypeError): continue
        if q: R.append((i, g, a, b, q))
    c = P.get('captions', {})
    for i, g, a, b, (x0, y0, x1, y1) in R:
        if g['kind'] not in V.NEW or not c.get('on', True): continue
        for s in A:
            if min(b, s['_e']) - max(a, s['_t']) <= .1: continue
            y = s.get('caption_y', c.get('y')); y = (V.MC_TOP + 40 if V.is_mc(P) else .625 * V.H_) if y is None else y * V.H_
            if y0 < y + 55 and y1 > y - 55 and x0 < V.W * .8 and x1 > V.W * .2: add('WARN', f'graphic {i + 1}', 'covers the caption line. Move it, or give the shot a caption_y'); break
    for j, (i, g, a, b, p) in enumerate(R):
        for m, h, c_, d, q in R[j + 1:]:
            k = (g['kind'], h['kind'])
            if not (k[0] in V.NEW or k[1] in V.NEW) or k[0] in MARKS or k[1] in MARKS: continue      # arrows, rings and no-signs are made to lie on things
            if min(b, d) - max(a, c_) > .3 and min(p[2], q[2]) - max(p[0], q[0]) > 8 and min(p[3], q[3]) - max(p[1], q[1]) > 8: add('WARN', f'graphics {i + 1} and {m + 1}', 'lie over each other')
    return o
