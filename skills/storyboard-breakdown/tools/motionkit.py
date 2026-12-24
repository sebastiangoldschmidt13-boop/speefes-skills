"""Shared drawing engine of the Reel Style Pack: layers with real perspective, shadow, blur, ghosts, glow and grain.

A film module gives draw(plan, t, W, H) -> HxWx3 floats 0..1. run_cli() adds check, sheet and render to it.
Layers are premultiplied HxWx4 float32. Every skill in the pack carries the same copy of this file.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, functools, json, math, os, pathlib, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONTS = {'geo': ['GOTHICB.TTF', 'segoeuib.ttf', 'arialbd.ttf'], 'sans': ['segoeuib.ttf', 'arialbd.ttf'], 'light': ['segoeui.ttf', 'arial.ttf'],
         'ui': ['segoeui.ttf', 'arial.ttf'], 'mono': ['consola.ttf', 'cour.ttf'], 'type': ['LTYPEB.TTF', 'courbd.ttf'], 'cond': ['FRADMCN.TTF', 'HATTEN.TTF', 'impact.ttf'],
         'slab': ['ROCKEB.TTF', 'ROCKB.TTF', 'ariblk.ttf'], 'black': ['ariblk.ttf', 'arialbd.ttf'], 'serif': ['georgia.ttf', 'times.ttf'], 'serifi': ['georgiai.ttf', 'timesi.ttf'],
         'fat': ['BOD_PSTC.TTF', 'BOD_BLAR.TTF', 'georgiab.ttf'], 'hand': ['segoesc.ttf', 'Inkfree.ttf'], 'script': ['BRUSHSCI.TTF', 'segoescb.ttf'], 'marker': ['segoeprb.ttf', 'Inkfree.ttf']}


def font_path(name):
    if os.path.exists(name):
        return name
    for f in FONTS.get(name, [name]):
        for d in ('C:/Windows/Fonts', '/usr/share/fonts/truetype', '/Library/Fonts'):
            if os.path.exists(f'{d}/{f}'):
                return f'{d}/{f}'
    raise ValueError(f'font {name!r} not found')


@functools.lru_cache(256)
def font(name, size):
    return ImageFont.truetype(font_path(name), max(4, int(size)))


def rgb(c):
    if isinstance(c, str):
        c = c.lstrip('#'); return np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255
    return np.asarray(c, np.float32)


def clamp(x, a=0., b=1.): return max(a, min(b, x))
def lerp(a, b, k): return a + (b - a) * k
def out3(x): return 1 - (1 - clamp(x)) ** 3
def out5(x): return 1 - (1 - clamp(x)) ** 5
def io3(x): x = clamp(x); return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2
def back(x, s=1.7): x = clamp(x) - 1; return x * x * ((s + 1) * x + s) + 1
def seg(t, a, d): return clamp((t - a) / max(d, 1e-6))
def rnd(i, j=0): return (math.sin(i * 127.1 + j * 311.7) * 43758.5453) % 1


def mix(a, b, k):
    """Blend two colours in OKLab."""
    M = np.array([[.4122214708, .5363325363, .0514459929], [.2119034982, .6806995451, .1073969566], [.0883024619, .2817188376, .6299787005]])
    N = np.array([[.2104542553, .7936177850, -.0040720468], [1.9779984951, -2.4285922050, .4505937099], [.0259040371, .7827717662, -.8086757660]])
    f = lambda c: N @ np.cbrt(M @ np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4))
    v = np.linalg.inv(M) @ (np.linalg.inv(N) @ lerp(f(rgb(a).astype(float)), f(rgb(b).astype(float)), k)) ** 3
    return np.clip(np.where(v <= .0031308, v * 12.92, 1.055 * np.clip(v, 0, None) ** (1 / 2.4) - .055), 0, 1).astype(np.float32)


def canvas(W, H, c): return np.broadcast_to(rgb(c), (H, W, 3)).astype(np.float32).copy()


@functools.lru_cache(16)
def _radial(W, H, cx, cy, r):
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    return np.hypot(x - cx * W, y - cy * H) / (r * math.hypot(W, H) / 2)


def ground(W, H, inner, outer, cx=.5, cy=.45, r=1.05, p=1.6):
    k = np.clip(_radial(W, H, cx, cy, r), 0, 1)[..., None] ** p
    return rgb(inner) * (1 - k) + rgb(outer) * k


def vertical(W, H, stops):
    ys = np.linspace(0, 1, H); at = [s[0] for s in stops]; c = np.array([rgb(s[1]) for s in stops])
    return np.repeat(np.stack([np.interp(ys, at, c[:, i]) for i in range(3)], 1)[:, None], W, 1).astype(np.float32)


@functools.lru_cache(8)
def _noise(W, H, seed): return np.random.default_rng(seed).normal(0, 1, (H, W, 1)).astype(np.float32)


@functools.lru_cache(32)
def clouds(W, H, seed=0, base=4, octaves=5):
    r = np.random.default_rng(seed); o = np.zeros((H, W), np.float32); a = 1.
    for i in range(octaves):
        n = base * 2 ** i
        o += a * cv2.resize(r.random((max(2, int(n * H / W) + 1), n + 1)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC); a *= .55
    return (o - o.min()) / (o.max() - o.min())


def grain(im, amount, i): return im + np.roll(_noise(im.shape[1], im.shape[0], i % 4), (i * 37) % 91, 1) * amount


def layer(img):
    """PIL RGBA image to a premultiplied float layer."""
    a = np.asarray(img.convert('RGBA'), np.float32) / 255; a = a.copy(); a[..., :3] *= a[..., 3:]; return a


@functools.lru_cache(64)
def picture(path, w=None, cut=None):
    im = Image.open(path).convert('RGBA')
    if w: im = im.resize((w, max(1, im.height * w // im.width)), Image.LANCZOS)
    return layer(im)


def text(s, name, size, color='#ffffff', track=0, pad=.35, stroke=0, stroke_color='#000000', align='center'):
    return _text(s, name, max(4, int(size)), hexc(color), track, pad, stroke, hexc(stroke_color), align)


@functools.lru_cache(512)
def _text(s, name, size, color, track, pad, stroke, stroke_color, align):
    f = font(name, size); L = s.split('\n'); lh = int(size * 1.12)
    def width(q): return sum(f.getlength(c) + track for c in q) - track if track else f.getlength(q)
    W = int(max(width(q) for q in L)) + 2; p = int(size * pad) + stroke; H = lh * len(L)
    im = Image.new('RGBA', (W + 2 * p, H + 2 * p), tuple(int(v * 255) for v in rgb(color)) + (0,)); d = ImageDraw.Draw(im)
    for i, q in enumerate(L):
        x = p + {'center': (W - width(q)) / 2, 'left': 0, 'right': W - width(q)}[align]; y = p + i * lh + lh / 2
        kw = dict(fill=color, anchor='lm', stroke_width=stroke, stroke_fill=stroke_color)
        if track:
            for c in q: d.text((x, y), c, font=f, **kw); x += f.getlength(c) + track
        else: d.text((x, y), q, font=f, **kw)
    return layer(im)


def text_w(s, name, size, track=0): return font(name, size).getlength(s) + track * max(0, len(s) - 1)


def hexc(c): return '#%02x%02x%02x' % tuple(int(round(clamp(float(v)) * 255)) for v in rgb(c))


def fit(s, name, size, width):
    w = max(text_w(q, name, size) for q in s.split('\n')); return int(size * min(1, width / max(w, 1)))


def tint(L, c): o = L.copy(); o[..., :3] = rgb(c) * L[..., 3:]; return o


def soften(L, s):
    if s < .4: return L
    p = int(s * 2.5) + 1; return cv2.GaussianBlur(cv2.copyMakeBorder(L, p, p, p, p, cv2.BORDER_CONSTANT), (0, 0), s)


def put(im, L, x, y, scale=1., rot=0., alpha=1., tilt=(0, 0), blur=0., shadow=None, ghosts=None, add=False, sx=1., sy=1., persp=1.6):
    """Draw layer L centred on x, y. rot and tilt (pitch, yaw) in degrees. shadow=(dx, dy, blur, strength).
    ghosts=(dx, dy, n) smears along a direction. add=True lights the picture instead of covering it."""
    if alpha <= .003 or scale <= .002: return im
    H, W = im.shape[:2]
    if ghosts:
        dx, dy, n = ghosts
        for i in range(n):
            k = i / max(1, n - 1) - .5
            put(im, L, x + dx * k, y + dy * k, scale, rot, alpha * (1.6 / n if n > 1 else 1), tilt, blur, None, None, add, sx, sy, persp)
        return im
    if shadow:
        dx, dy, b, s = shadow; S = np.zeros_like(L); S[..., 3] = L[..., 3]; f = max(1, int(b * max(scale, .05) / 6) + 1)
        put(im, soften(cv2.resize(S, (max(2, S.shape[1] // f), max(2, S.shape[0] // f)), interpolation=cv2.INTER_AREA), b / f), x + dx, y + dy, scale * f, rot, alpha * s, tilt, 0, None, None, False, sx, sy, persp)
    while scale * max(abs(sx), abs(sy)) < .5 and min(L.shape[:2]) > 8:
        L = cv2.resize(L, (max(2, L.shape[1] // 2), max(2, L.shape[0] // 2)), interpolation=cv2.INTER_AREA); scale *= 2
    if blur > .4: L = soften(L, blur / max(scale, .05))
    h, w = L.shape[:2]; a, p, q = map(math.radians, (rot, *tilt)); D = persp * max(W, H)
    P = np.array([[-w / 2 * sx, -h / 2 * sy, 0], [w / 2 * sx, -h / 2 * sy, 0], [w / 2 * sx, h / 2 * sy, 0], [-w / 2 * sx, h / 2 * sy, 0]]) * scale
    Rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    Rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    Ry = np.array([[math.cos(q), 0, math.sin(q)], [0, 1, 0], [-math.sin(q), 0, math.cos(q)]])
    P = P @ (Ry @ Rx @ Rz).T; z = D / np.maximum(D + P[:, 2], D * .1); Q = np.stack([P[:, 0] * z + x, P[:, 1] * z + y], 1)
    x0, y0 = np.floor(Q.min(0)).astype(int) - 1; x1, y1 = np.ceil(Q.max(0)).astype(int) + 2; x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 <= x0 or y1 <= y0: return im
    if abs((Q[1, 0] - Q[0, 0]) * (Q[3, 1] - Q[0, 1]) - (Q[1, 1] - Q[0, 1]) * (Q[3, 0] - Q[0, 0])) < 2: return im
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), np.float32(Q - [x0, y0]))
    R = cv2.warpPerspective(L, M, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT) * alpha
    v = im[y0:y1, x0:x1]
    if add: v += R[..., :3]
    else: v *= 1 - R[..., 3:]; v += R[..., :3]
    return im


def round_rect(w, h, r, color='#ffffff', alpha=1., line=None, line_w=2):
    return _round_rect(max(1, int(w)), max(1, int(h)), int(r), hexc(color), alpha, line, line_w)


@functools.lru_cache(128)
def _round_rect(w, h, r, color, alpha, line, line_w):
    s = 2; im = Image.new('RGBA', (w * s, h * s), (0, 0, 0, 0))
    m = s if min(w, h) > 5 else 0
    ImageDraw.Draw(im).rounded_rectangle([m, m, w * s - m - 1, h * s - m - 1], r * s, fill=tuple(int(v * 255) for v in rgb(color)) + (int(alpha * 255),), outline=line, width=line_w * s if line else 0)
    return layer(im.resize((w, h), Image.LANCZOS))


def strokes(W, H, lines, color, width, taper=False):
    """Lines given as point arrays, drawn smooth on a full layer. width may shrink to the ends (taper)."""
    m = np.zeros((H, W), np.uint8)
    for p in lines:
        p = np.asarray(p, float)
        if len(p) < 2: continue
        if taper:
            for i in range(len(p) - 1):
                k = math.sin(math.pi * clamp((i + .7) / len(p))) ** .6
                cv2.line(m, tuple(int(v * 16) for v in p[i]), tuple(int(v * 16) for v in p[i + 1]), 255, max(1, int(width * k)), cv2.LINE_AA, 4)
        else: cv2.polylines(m, [np.int32(p * 16)], False, 255, max(1, int(width)), cv2.LINE_AA, 4)
    a = m.astype(np.float32)[..., None] / 255
    return np.concatenate([rgb(color) * a, a], 2)


def over(im, L, alpha=1.): im *= 1 - L[..., 3:] * alpha; im += L[..., :3] * alpha; return im


def curve(points, n=60):
    """Catmull-Rom through points."""
    P = np.asarray(points, float); P = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]]); o = []
    k = len(P) - 3
    for i in range(k):
        a, b, c, d = P[i:i + 4]; t = np.linspace(0, 1, max(2, n // k), endpoint=i == k - 1)[:, None]
        o.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3))
    o = np.vstack(o); q = np.linspace(0, len(o) - 1, n); i = np.arange(len(o))
    return np.stack([np.interp(q, i, o[:, 0]), np.interp(q, i, o[:, 1])], 1)


def glow(im, amount=.35, size=18, floor=.65):
    s = cv2.resize(np.clip(im - floor, 0, 2), None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA)
    return im + cv2.resize(cv2.GaussianBlur(s, (0, 0), size / 4) + .6 * cv2.GaussianBlur(s, (0, 0), size), (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR) * amount * 2


def smear(im, dx, dy=0):
    n = int(max(abs(dx), abs(dy)))
    if n < 3: return im
    n |= 1; k = np.zeros((n, n), np.float32); c = n // 2
    cv2.line(k, (int(c - dx / 2), int(c - dy / 2)), (int(c + dx / 2), int(c + dy / 2)), 1, 1); return cv2.filter2D(im, -1, k / k.sum(), borderType=cv2.BORDER_REFLECT)


def zoom(im, k, cx=.5, cy=.5, rot=0., border=cv2.BORDER_REFLECT):
    H, W = im.shape[:2]; M = cv2.getRotationMatrix2D((cx * W, cy * H), rot, k); return cv2.warpAffine(im, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=border)


def drift(im, t, d, i=0, rate=.03, kick=.045, sway=1.):
    """Camera that never stands still: quick settle after the cut, then a slow push in (even shots) or out (odd shots) with a little sway."""
    k = clamp(t / max(d, .1)); a = rate * min(d, 4); z = 1.012 + a * (k if i % 2 == 0 else 1 - k) + kick * (1 - out3(t / .5)); return zoom(im, z, .5 + .10 * math.sin(t * .8 + i), .44 + .06 * math.cos(t * .7 + i * 2), .45 * sway * math.sin(t * (.9 + .5 * (sway > 1)) + i * 1.7))


def split_rgb(im, d):
    d = int(round(d))
    if not d: return im
    x = np.arange(im.shape[1]); m = im.shape[1] - 1  # repeat the edge: a wrapped shift paints a coloured stripe
    return np.stack([im[:, np.clip(x - d, 0, m), 0], im[..., 1], im[:, np.clip(x + d, 0, m), 2]], 2)


def size_of(plan): w, h = plan.get('size', [1080, 1920]); return int(w), int(h)


def _frame(a):
    draw, plan, t, W, H, i = a
    cv2.setNumThreads(1); return (np.clip(draw(plan, t, W, H), 0, 1) * 255 + .5).astype(np.uint8)


def load(path):
    p = json.loads(pathlib.Path(path).read_text(encoding='utf-8')); p['_dir'] = str(pathlib.Path(path).resolve().parent); return p


def sheet(draw, plan, out, at, cols, zoom_=.3, jobs=8):
    W, H = size_of(plan)
    with ProcessPoolExecutor(min(jobs, len(at))) as ex:
        F = list(ex.map(_frame, [(draw, plan, t, W, H, 0) for t in at]))
    w, h = int(W * zoom_), int(H * zoom_); S = Image.new('RGB', (cols * (w + 4), -(-len(F) // cols) * (h + 4)))
    for i, f in enumerate(F):
        im = Image.fromarray(f).resize((w, h), Image.LANCZOS); ImageDraw.Draw(im).text((5, 3), f'{at[i]:.2f}', fill=(255, 40, 90)); S.paste(im, (i % cols * (w + 4), i // cols * (h + 4)))
    S.save(out); print('wrote', out)


def render(draw, plan, out, ff, jobs=8, crf=16):
    W, H = size_of(plan); fps = plan.get('fps', 30); n = int(round(duration(plan) * fps))
    e = subprocess.Popen([ff, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(fps), '-i', '-', '-an', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
                          '-c:v', 'libx264', '-crf', str(crf), '-preset', 'medium', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', str(out)], stdin=subprocess.PIPE)
    with ProcessPoolExecutor(jobs) as ex:
        for k in range(0, n, jobs * 4):
            for f in ex.map(_frame, [(draw, plan, i / fps, W, H, i) for i in range(k, min(n, k + jobs * 4))], chunksize=2): e.stdin.write(f.tobytes())
    e.stdin.close()
    if e.wait(): raise ValueError('ffmpeg failed')
    print(f'wrote {out}: {n} frames, {n / fps:.2f} s')


def duration(plan): return max(s['end'] for s in plan['shots'])


def base_check(plan, kinds, words_of):
    """Rules every style shares. Returns [(level, where, what)]."""
    F = []; S = plan.get('shots') or []
    if not S: return [('FAIL', 'plan', 'no shots')]
    W, H = size_of(plan)
    if W % 2 or H % 2: F.append(('FAIL', 'size', 'width and height must be even'))
    if W > H * .85: F.append(('WARN', 'size', 'the scenes are laid out for upright video (9:16, also 4:5). Wider than that, words overlap or leave the picture: look at every shot'))
    for i, s in enumerate(S):
        n = f"shot {i + 1} ({s.get('kind')})"
        if s.get('kind') not in kinds: F.append(('FAIL', n, f"kind must be one of {', '.join(kinds)}"))
        if s['end'] - s['start'] < .3: F.append(('FAIL', n, 'shorter than 0.3 s'))
        if i and abs(s['start'] - S[i - 1]['end']) > .001: F.append(('FAIL', n, f"starts at {s['start']}, the shot before ends at {S[i - 1]['end']}"))
        w = words_of(s)
        if w and w / 4 > s['end'] - s['start'] + .4: F.append(('WARN', n, f'{w} words in {s["end"] - s["start"]:.1f} s. About 4 a second is the most people follow (house, from 238 words a minute)'))
        bpm = plan.get('bpm')
        if bpm and i:
            b = (s['start'] - plan.get('beat0', 0)) * bpm / 60; off = abs(b - round(b)) * 60 / bpm
            if off > .06: F.append(('WARN', n, f'cut is {off * 1000:.0f} ms off the beat (house limit 60)'))
    if abs(S[0]['start']) > .001: F.append(('FAIL', 'shot 1', 'must start at 0'))
    return F


def run_cli(doc, draw, check, argv=None):
    p = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='cmd', required=True)
    c = s.add_parser('check'); c.add_argument('plan')
    c = s.add_parser('sheet'); c.add_argument('plan'); c.add_argument('out'); c.add_argument('--at'); c.add_argument('--n', type=int, default=16); c.add_argument('--cols', type=int, default=8); c.add_argument('--zoom', type=float, default=.2)
    c = s.add_parser('render'); c.add_argument('plan'); c.add_argument('out'); c.add_argument('--ffmpeg', default='ffmpeg'); c.add_argument('--jobs', type=int, default=8)
    a = p.parse_args(argv)
    try:
        plan = load(a.plan); F = check(plan)
        for f in F: print(' | '.join(f))
        bad = sum(f[0] == 'FAIL' for f in F); print(f'{bad} FAIL, {len(F) - bad} WARN')
        if bad or a.cmd == 'check': return int(bool(bad))
        if a.cmd == 'sheet':
            D = duration(plan); at = [float(x) for x in a.at.split(',')] if a.at else [D * (i + .5) / a.n for i in range(a.n)]
            sheet(draw, plan, a.out, at, a.cols, a.zoom)
        else: render(draw, plan, a.out, a.ffmpeg, a.jobs)
        return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as e:
        print('ERROR', type(e).__name__, e); return 2


def lit(im, mask, base, light=(-.5, -.6), rim=.5):
    """Shade a flat mask as a round body: the distance to its edge gives a height, the height a slope, the slope the light."""
    x, y, w, h = cv2.boundingRect((mask > .004).astype(np.uint8)); q = 6; b = slice(max(0, y - q), y + h + q), slice(max(0, x - q), x + w + q); im, mask = im[b], mask[b]; m = (mask > .5).astype(np.uint8)          # only the part of the picture that is touched
    if not m.any(): return
    d = cv2.distanceTransform(m, cv2.DIST_L2, 5); R = max(4., float(np.percentile(d[m > 0], 97))); h = np.sqrt(np.clip(1 - (1 - np.clip(d / R, 0, 1)) ** 2, 0, 1)) * R; h = cv2.GaussianBlur(h, (0, 0), max(1.2, R * .10)); gx, gy = cv2.Sobel(h, cv2.CV_32F, 1, 0, ksize=3) / 8, cv2.Sobel(h, cv2.CV_32F, 0, 1, ksize=3) / 8; nz = 1 / np.sqrt(gx * gx + gy * gy + 1); k = np.clip((-gx * light[0] - gy * light[1] + .75) * nz, 0, 1.4); spec = np.clip((-gx * light[0] * 1.1 - gy * light[1] * 1.1 + .55) * nz, 0, 1.2) ** 14; edge = np.clip(1 - nz * 1.5, 0, 1) * np.clip(gx, 0, 1)
    c = rgb(base) * (.42 + .62 * k[..., None]) + .55 * np.clip(spec, 0, 1)[..., None] + rim * edge[..., None] * np.array([.55, .72, 1.], np.float32); a = mask[..., None]; im[:] = im * (1 - a) + np.clip(c, 0, 1) * a


def mask_of(im, polys):
    m = np.zeros(im.shape[:2], np.float32); [cv2.fillPoly(m, [np.int32(np.array(p) * 16)], 1., cv2.LINE_AA, 4) for p in polys]; return m


def soft_shadow(im, x, y, rx, ry, k=.5):
    p = int(ry * 3 + 4); b = slice(max(0, int(y - ry) - p), max(0, int(y + ry) + p)), slice(max(0, int(x - rx) - p), max(0, int(x + rx) + p)); v = im[b]
    if not v.size: return
    m = np.zeros(v.shape[:2], np.float32); cv2.ellipse(m, (int(x) - b[1].start, int(y) - b[0].start), (max(1, int(rx)), max(1, int(ry))), 0, 0, 360, 1., -1, cv2.LINE_AA); v *= 1 - k * cv2.GaussianBlur(m, (0, 0), max(1., ry * .7))[..., None]


def capsule(p, q, r0, r1):
    """Outline of a finger-like shape from p to q with two end radii."""
    p, q = np.array(p, float), np.array(q, float); d = q - p; n = np.array([-d[1], d[0]]) / max(1e-6, np.hypot(*d)); w = math.atan2(n[1], n[0]); return [q + r1 * np.array([math.cos(w - v), math.sin(w - v)]) for v in np.linspace(0, math.pi, 10)] + [p + r0 * np.array([math.cos(w + math.pi - v), math.sin(w + math.pi - v)]) for v in np.linspace(0, math.pi, 10)]
