"""Pixel-lyric toolkit: low-res painting, OKLab colour, brush lettering, beat clock.

Everything is drawn at 216x384 and scaled 5x with nearest neighbour to 1080x1920.
Colours are float RGB 0..1. Motion is stepped to 12 fps by the renderer; words are not.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, SCALE = 216, 384, 5
YY, XX = np.mgrid[0:H, 0:W].astype(np.float32)

# ---------- colour (OKLab, B. Ottosson 2020) ----------
def _lin(c): return np.where(c <= .04045, c/12.92, ((c+.055)/1.055)**2.4)
def _gam(c):
    c = np.clip(c, 0, 1); return np.where(c <= .0031308, c*12.92, 1.055*c**(1/2.4)-.055)
_M1 = np.array([[.4122214708,.5363325363,.0514459929],[.2119034982,.6806995451,.1073969566],[.0883024619,.2817188376,.6299787005]])
_M2 = np.array([[.2104542553,.7936177850,-.0040720468],[1.9779984951,-2.4285922050,.4505937099],[.0259040371,.7827717662,-.8086757660]])
_I1, _I2 = np.linalg.inv(_M1), np.linalg.inv(_M2)
def rgb2lab(c): return np.cbrt(_lin(np.asarray(c, float)) @ _M1.T) @ _M2.T
def lab2rgb(l): return _gam(((np.asarray(l, float) @ _I2.T)**3) @ _I1.T)
def hx(s): s = s.lstrip('#'); return np.array([int(s[i:i+2], 16) for i in (0, 2, 4)])/255.
def mix(a, b, t):
    """Mix two colours in OKLab so the middle does not go grey-muddy or jump in lightness."""
    return lab2rgb(rgb2lab(a)*(1-t)+rgb2lab(b)*t)
def ramp(*hexes): return np.array([hx(h) for h in hexes])

# ---------- maths ----------
def ss(a, b, x): x = np.clip((x-a)/(b-a), 0, 1); return x*x*(3-2*x)
def lerp(a, b, t): return a+(b-a)*t
def ease_out(t): t = min(max(t, 0), 1); return 1-(1-t)**3
def ease_in(t): t = min(max(t, 0), 1); return t**3
def _hash(ix, iy, s):
    h = (ix.astype(np.int64)*374761393 + iy.astype(np.int64)*668265263 + s*1442695041) & 0xffffffff
    h = ((h ^ (h >> 13))*1274126177) & 0xffffffff
    return ((h ^ (h >> 16)) & 0xffff)/65535.
def noise(x, y, s=0):
    xi, yi = np.floor(x), np.floor(y); u, v = x-xi, y-yi
    u, v = u*u*(3-2*u), v*v*(3-2*v)
    a, b, c, d = (_hash(xi+i, yi+j, s) for i, j in ((0,0),(1,0),(0,1),(1,1)))
    return (a*(1-u)+b*u)*(1-v)+(c*(1-u)+d*u)*v
def fbm(x, y, s=0, o=4):
    t, a, n = 0, .5, 0
    for i in range(o): t = t+a*noise(x*2**i, y*2**i, s+i*17); n += a; a *= .5
    return t/n

# ---------- painting ----------
def band(img, mask, val, cols):
    """Paint cols[k] where val (0..1) falls in band k: flat cel bands, no gradients."""
    k = np.clip((val*len(cols)).astype(int), 0, len(cols)-1)
    img[mask] = cols[k][mask]
def sky(cols, wob=.05, s=3, ox=0, oy=0, sx=70., sy=9.):
    img = np.zeros((H, W, 3))
    v = YY/H + (fbm((XX+ox)/sx, (YY+oy)/sy, s)-.5)*wob*4
    band(img, np.ones((H, W), bool), np.clip(v, 0, .999), cols); return img
def stars(img, t, n=130, s=5, dx=0, dy=0, stretch=0, col=None):
    r = np.random.default_rng(s); col = hx('#dfe9ff') if col is None else col
    for x, y, m, p in zip(r.random(n)*W, r.random(n)*H, r.random(n), r.random(n)*6.28):
        depth = .3+.7*m; X, Y = int((x+dx*depth) % W), int((y+dy*depth) % H)
        b = .35+.65*m*(.6+.4*math.sin(t*4+p))
        for k in range(1+int(stretch*depth)):
            yy = Y-k
            if 0 <= yy < H: img[yy, X] = img[yy, X]*(1-b)+col*b
def line(img, x0, y0, x1, y1, col, w=1):
    n = int(max(abs(x1-x0), abs(y1-y0)))+1
    for i in range(n+1):
        x, y = lerp(x0, x1, i/n), lerp(y0, y1, i/n); disc(img, x, y, w/2, col)
def disc(img, cx, cy, r, col):
    x0, x1, y0, y1 = int(cx-r-1), int(cx+r+2), int(cy-r-1), int(cy+r+2)
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if x0 >= x1 or y0 >= y1: return
    m = (XX[y0:y1, x0:x1]-cx)**2+(YY[y0:y1, x0:x1]-cy)**2 <= max(r, .55)**2
    img[y0:y1, x0:x1][m] = col
def poly(img, pts, col):
    im = Image.new('L', (W, H), 0); ImageDraw.Draw(im).polygon([(float(a), float(b)) for a, b in pts], fill=255)
    img[np.asarray(im) > 127] = col
def planet(img, cx, cy, r, cols, light=(-.6, -.7), s=1, rot=0., craters=0, rim=None):
    dx, dy = (XX-cx)/r, (YY-cy)/r; d2 = dx*dx+dy*dy; m = d2 < 1
    z = np.sqrt(np.clip(1-d2, 0, 1)); lx, ly = light; lz = .55; n = math.sqrt(lx*lx+ly*ly+lz*lz)
    lam = (dx*lx+dy*ly+z*lz)/n
    c, q = math.cos(rot), math.sin(rot); u, v = dx*c-dy*q, dx*q+dy*c
    tex = fbm(u*3.2+9, v*3.2+4, s)-.5+.5*(fbm(u*11, v*4, s+3, 2)-.5)
    v_ = lam*.62+.3+tex*.5
    g = np.random.default_rng(s); pit = np.zeros((H, W)); lip = np.zeros((H, W))
    for _ in range(craters):
        a, b, rr = g.random()*6.28, math.sqrt(g.random())*.95, (.05+.12*g.random()**2)*(1 if r < 100 else .62)
        px, py = b*math.cos(a), b*math.sin(a); e = np.hypot(u-px, (v-py)*1.15)/rr
        new = e < 1.3; pit[new] = 0; lip[new] = 0; pit = np.where(e < 1, .17+.13*((v-py)/rr < -.1), pit); lip = np.where((e >= 1) & new & (v > py), .17, lip)
    band(img, m, np.clip(v_-pit+lip, 0, .999), cols)
    if rim is not None:
        e = m & (d2 > (1-1.6/r)**2) & (lam > .15); img[e] = rim
def comet(img, x, y, ang, L, r, cols, t, s=2):
    """Head at x,y; tail streams along ang (radians). cols: core -> outer."""
    c, q = math.cos(ang), math.sin(ang); u = (XX-x)*c+(YY-y)*q; v = -(XX-x)*q+(YY-y)*c
    w = r*(1+.35*np.clip(u, 0, None)/r**1)*np.clip(1-u/L, 0, 1)**.55
    n = fbm(u/9-t*9, v/2.6, s)
    e = np.abs(v)/np.maximum(w, .01)+u/L*.9+(n-.5)*1.5
    m = (u > 0) & (u < L) & (e < 1); band(img, m, np.clip(e, 0, .999), cols)
    d = np.hypot(XX-x, YY-y); k = d/(r*1.25)+(fbm(XX/5+t*7, YY/5, s+4)-.5)*.35
    band(img, k < 1, np.clip(k*.75, 0, .999), cols)
def burst(img, cx, cy, R, p, cols, s=1, rays=26):
    """Impact star. p 0..1 is age: fast out, thins as it dies."""
    if p >= 1: return
    g = np.random.default_rng(s); a = np.arctan2(YY-cy, XX-cx); d = np.hypot(XX-cx, YY-cy)
    ln = R*ease_out(p*2.2); f = np.zeros((H, W))
    for i in range(rays):
        th, l, wd = g.random()*6.283-3.1416, (.35+.65*g.random()**2)*ln, (.05+.09*g.random())*(1-p)
        da = np.abs((a-th+np.pi) % (2*np.pi)-np.pi); inner = l*ease_in(p)
        f = np.maximum(f, np.where((d < l) & (d > inner), np.clip(1-da/(wd*(1-d/np.maximum(l, 1))+1e-4), 0, 1), 0))
    core = R*.17*(1-p)**1.2*(.55+.45*min(1, p*6)); ph = g.random()*6.28
    spk = 1+.42*np.abs(np.cos(a*3+ph))**6+.3*np.abs(np.cos(a*5.5+ph*2))**8+(noise(a*6+20, d*0+s, s)-.5)*.35
    f = np.maximum(f, np.clip(1.55-d/np.maximum(core*spk, .1), 0, 1))
    band(img, f > .05, np.clip(1-f, 0, .999), cols)
def ring(img, cx, cy, r, w, col, s=0, t=0):
    d = np.hypot(XX-cx, (YY-cy))+(noise(XX/7+t, YY/7, s)-.5)*4
    img[(np.abs(d-r) < w)] = col
def speed_lines(img, t, n, col, s=4, up=True, lo=14, hi=60):
    g = np.random.default_rng(s)
    for i in range(n):
        x, sp, L, ph = g.random()*W, 380+500*g.random(), lo+(hi-lo)*g.random(), g.random()*(H+120)
        y = (ph+t*sp) % (H+120)-60; a, b = int(max(y, 0)), int(min(y+L, H))
        if a < b: img[a:b, int(x)] = img[a:b, int(x)]*.35+col*.65
def shift(img, dx, dy):
    """Camera shake: whole-pixel shift with edge repeat, so the grid never blurs."""
    dx, dy = int(round(dx)), int(round(dy))
    return img[np.clip(np.arange(H)-dy, 0, H-1)][:, np.clip(np.arange(W)-dx, 0, W-1)]

# ---------- transitions (all keep the pixel grid: no blur, no sub-pixel moves) ----------
def zoom(img, k, cx=W/2, cy=H/2):
    '''Punch or zoom-through: nearest-neighbour scale about a point.'''
    return img[np.clip((cy+(np.arange(H)-cy)/k).astype(int), 0, H-1)][:, np.clip((cx+(np.arange(W)-cx)/k).astype(int), 0, W-1)]
def whip(img, d, smear=9):
    '''Whip pan: push sideways by d pixels and smear each row into blocks.'''
    o = np.roll(img, int(d), 1); n = max(1, int(smear)); q = (np.arange(W)//(n*2))*(n*2)
    keep = noise(YY[:, :1]/3, YY[:, :1]*0+d, 5)[:, 0] > .72; r = o[:, np.clip(q, 0, W-1)]; r[keep] = o[keep]; return r
def iris(img, cx, cy, r, col, t=0):
    '''Close or open to a rough-edged circle.'''
    o = img.copy(); o[np.hypot(XX-cx, YY-cy)+(noise(XX/9, YY/9+t, 3)-.5)*14 > r] = col; return o
def cover(img, amt, cols, t=0, s=4):
    '''Cloud wipe from the bottom: amt 0 clear, 1 covered, 2 cleared past the top.'''
    e = YY/H+(fbm(XX/34, YY/30-t*2, s)-.5)*.5; lo, hi = 1.25-1.5*min(amt, 1), 1.25 if amt <= 1 else 1.25-1.5*(amt-1)
    m = (e > lo) & (e < hi); v = np.clip(np.minimum(np.minimum(e-lo, hi-e)*2.2, .42)+(fbm(XX/24, YY/13-t, s+2)-.42)*1.5, 0, .999); o = img.copy(); band(o, m, v, cols); return o

# ---------- lettering ----------
FONTS = [r'C:\Windows\Fonts\segoeprb.ttf', r'C:\Windows\Fonts\comicbd.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']
_cache = {}
def word_mask(txt, size, fat=1, tilt=-4, seed=0):
    key = (txt, size, fat, tilt, seed)
    if key in _cache: return _cache[key]
    path = next((f for f in [os.environ.get('PIXEL_FONT', '')]+FONTS if f and os.path.exists(f)), None)
    f = ImageFont.truetype(path, size) if path else ImageFont.load_default(size)
    g = np.random.default_rng(sum(map(ord, txt))+seed)
    glyphs, x = [], 4
    can = Image.new('L', (W*3, size*3), 0)
    for ch in txt:
        w = f.getlength(ch); L = Image.new('L', (int(w)+size, size*2), 0)
        ImageDraw.Draw(L).text((size//2, size//4), ch, font=f, fill=255, stroke_width=fat, stroke_fill=255)
        L = L.rotate(float(g.uniform(-4, 4)), Image.BICUBIC)
        can.paste(255, (int(x)-size//2, size//3+int(g.integers(-1, 2))), L); x += w+fat*1.2
    can = can.rotate(-tilt, Image.BICUBIC, expand=False) if tilt else can
    m = np.asarray(can) > 120; ys, xs = np.where(m)
    m = m[ys.min():ys.max()+1, xs.min():xs.max()+1] if len(ys) else m[:1, :1]
    _cache[key] = m; return m
def _dil(m, r=1):
    o = m.copy()
    for dx in range(-r, r+1):
        for dy in range(-r, r+1):
            if abs(dx)+abs(dy) <= r+(r > 1): o |= np.roll(np.roll(m, dx, 1), dy, 0)
    return o
def text(img, txt, cx, cy, size, fill, outline, shadow=None, fat=1, tilt=-4, maxw=184, dx=0, dy=0, align='c'):
    """One word group: fill + dark outline + offset shadow. Shrinks to maxw so it never leaves the safe area."""
    m = word_mask(txt, size, fat, tilt)
    while m.shape[1] > maxw and size > 8: size -= 1; m = word_mask(txt, size, fat, tilt)
    h, w = m.shape; x0 = int(cx-(w/2 if align == 'c' else 0)+dx); y0 = int(cy-h/2+dy)
    full = np.zeros((H, W), bool)
    X0, Y0, X1, Y1 = max(x0, 0), max(y0, 0), min(x0+w, W), min(y0+h, H)
    if X0 >= X1 or Y0 >= Y1: return None
    full[Y0:Y1, X0:X1] = m[Y0-y0:Y1-y0, X0-x0:X1-x0]
    o = _dil(full, 2)
    if shadow is not None: img[np.roll(np.roll(o, 2, 1), 3, 0)] = shadow
    img[o] = outline; img[full] = fill
    return (X0, Y0, X1, Y1)

# ---------- beat clock ----------
class Clock:
    """bpm plus a pickup (in beats) before bar 1. Times are computed, never accumulated."""
    def __init__(s, bpm, pickup=1, beats=4): s.b, s.p, s.n = 60./bpm, pickup, beats
    def at(s, bar, beat=1): return (s.p+(bar-1)*s.n+(beat-1))*s.b
    def pulse(s, t, decay=7): x = (t/s.b) % 1; return math.exp(-x*decay)

def upscale(img): return (np.clip(img, 0, 1)*255+.5).astype(np.uint8).repeat(SCALE, 0).repeat(SCALE, 1)
