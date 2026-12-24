"""Depth explainer from a JSON plan: tilted cards on lit paper, green board or meadow, words that come into focus one by one.

Commands: check plan.json | sheet plan.json out.png --at 0,1,2 | render plan.json out.mp4 --ffmpeg PATH
Shot keys: start end ground(paper|board|meadow|dark) move(in|out|left|right|up) transition(whip|focus|cut) cards words cursor
Card: kind(note|browser|glass|grid|image) title lines at[x,y] size[w,h] tilt[pitch,yaw,roll] from(seconds) image
      widget(checks|wave|chart|bar|icons|none) is the moving part that floats above the card. Left out: note gets checks, glass a sound wave, grid icons.
      value(0 to 1) for bar, bpm for wave.
Word: {"t": 0.2, "text": "Hello", "accent": true}. Words are placed for you, in lines, inside the safe area.
Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read. Style limits come from one measured reel or are house values.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, json, math, os, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
W, H = 1080, 1920; PAD = 130
GR = {'paper': '#cfccb8', 'board': '#253c2a', 'meadow': '#7f9a4f', 'dark': '#14171a'}; INK = {'paper': '#1d211c', 'board': '#f4f2e4', 'meadow': '#fbfbf0', 'dark': '#f2f1ea'}; ACC = {'paper': '#4a6b2c', 'board': '#e3d27a', 'meadow': '#fff0a0', 'dark': '#b9d48a'}
KINDS = ('note', 'browser', 'glass', 'grid', 'image'); MOVES = ('in', 'out', 'left', 'right', 'up'); TR = ('whip', 'focus', 'cut')
FONTS = {'b': ['C:/Windows/Fonts/seguisb.ttf', 'C:/Windows/Fonts/arialbd.ttf'], 'r': ['C:/Windows/Fonts/segoeui.ttf', 'C:/Windows/Fonts/arial.ttf'], 'x': ['C:/Windows/Fonts/segoeuib.ttf', 'C:/Windows/Fonts/arialbd.ttf'], 'h': ['C:/Windows/Fonts/Inkfree.ttf', 'C:/Windows/Fonts/segoesc.ttf']}
@lru_cache(64)
def font(k, s): p = next((f for f in FONTS[k] if os.path.exists(f)), None); return ImageFont.truetype(p, s) if p else ImageFont.load_default(s)
def rgb(h): return tuple(int(h[i:i+2], 16) for i in (1, 3, 5))
def ease(x): x = min(1, max(0, x)); return 1-(1-x)**3
def smooth(x): x = min(1, max(0, x)); return x*x*(3-2*x)
def noise(h, w, cell, seed):
    g = np.random.default_rng(seed).random((h//cell+3, w//cell+3)); return np.asarray(Image.fromarray((g*255).astype(np.uint8)).resize((w, h), Image.BICUBIC)).astype(np.float32)/255
@lru_cache(6)
def ground(k):
    """Drawn 1.25 times larger than the picture so the camera has room to move."""
    w, h = int(W*1.25), int(H*1.25); y, x = np.mgrid[0:h, 0:w].astype(np.float32); c = np.array(rgb(GR[k]), np.float32); a = np.repeat((noise(h, w, 3, 1)*.6+noise(h, w, 40, 2)*.9)[..., None], 3, 2)*14-10+c
    if k == 'meadow':
        n = noise(h, w, 160, 3)*.6+noise(h, w, 70, 4)*.4; g = np.clip(y/h+(n-.5)*.5, 0, 1)[..., None]; a = np.array([104, 132, 66])*(1-g)+np.array([44, 74, 30])*g; r = np.random.default_rng(8); L = Image.new('RGB', (w, h)); d = ImageDraw.Draw(L)
        for _ in range(130): q = int(r.integers(14, 70)); X, Y = r.integers(0, w), r.integers(int(h*.25), h); v = int(r.integers(14, 60)); d.ellipse((X-q, Y-q, X+q, Y+q), fill=(v, v, int(v*.45)))
        a = a+np.asarray(L.filter(ImageFilter.GaussianBlur(9))).astype(np.float32)
    else:                                                                    # window light with leaf shadows
        u = (x*.94+y*.34); v = (y*.94-x*.34); win = np.clip(np.sin(u/w*9.2)*5+2.2, 0, 1)*np.clip(np.sin(v/h*8+1)*5+3, 0, 1); lf = Image.new('L', (w, h), 255); d = ImageDraw.Draw(lf); r = np.random.default_rng(6)
        for _ in range(150):
            X, Y, L_, q = r.integers(-50, w), r.integers(-50, int(h*.95)), r.integers(40, 130), r.random()*3.14; n = 14; P = [(X+math.cos(q)*L_*t-math.sin(q)*L_*.2*math.sin(t*3.14)*s, Y+math.sin(q)*L_*t+math.cos(q)*L_*.2*math.sin(t*3.14)*s) for s, ts in ((1, np.linspace(0, 1, n)), (-1, np.linspace(1, 0, n))) for t in ts]; d.polygon(P, fill=40)
        m = win*np.asarray(lf.filter(ImageFilter.GaussianBlur(7))).astype(np.float32)/255; m = np.asarray(Image.fromarray((m*255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(12))).astype(np.float32)/255; s = {'paper': 1, 'board': .5, 'dark': .28}[k]
        a = a*(1-.2*s)+m[..., None]*np.array([74, 66, 44])*s
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
def rr(size, r, fill): im = Image.new('RGBA', size, (0, 0, 0, 0)); ImageDraw.Draw(im).rounded_rectangle((0, 0, size[0]-1, size[1]-1), r, fill=fill); return im
def wrap(txt, f, w):
    out = ['']
    for x in txt.split():
        if out[-1] and f.getlength(out[-1]+' '+x) > w: out.append(x)
        else: out[-1] = (out[-1]+' '+x).strip()
    return out
@lru_cache(32)
def card(js, on):
    c = json.loads(js); w, h = c.get('size', [760, 560]); k = c.get('kind', 'note'); y = 44; dark = k == 'browser'
    im = rr((w, h), 34, {'note': (250, 249, 243, 255), 'browser': (24, 27, 30, 255), 'glass': (248, 252, 238, 120), 'grid': (30, 50, 36, 255), 'image': (240, 240, 235, 255)}[k]); d = ImageDraw.Draw(im); t = (236, 238, 232) if dark or k == 'grid' else (28, 32, 28); wd = c.get('widget', AUTO.get(k)); x0 = 118 if wd == 'checks' else 52; hi = Image.new('RGBA', (w, h)); g = ImageDraw.Draw(hi); g.rounded_rectangle((1, 1, w-2, h-2), 33, outline=(255, 255, 255, 46 if dark or k == 'grid' else 230), width=2); im.alpha_composite(hi); im = shade(im, k);  d = ImageDraw.Draw(im); s = tuple(int(v*.62+(60 if dark or k == 'grid' else 60)) for v in t)
    if k == 'browser':
        d.rounded_rectangle((0, 0, w-1, 76), 34, fill=(40, 44, 48, 255)); d.rectangle((0, 42, w, 76), fill=(40, 44, 48, 255)); [d.ellipse((30+i*32, 28, 48+i*32, 46), fill=(110, 116, 118)) for i in range(3)]; d.rounded_rectangle((150, 20, w-40, 56), 18, fill=(24, 27, 30)); y = 116
        if c.get('address'): d.text((172, 23), c['address'], font=font('r', 23), fill=(170, 176, 174))
    if k == 'glass': d.rounded_rectangle((1, 1, w-2, h-2), 34, outline=(255, 255, 255, 210), width=3)
    if k == 'image' and c.get('image'):
        p = Image.open(c['image']).convert('RGB'); q = max(w/p.width, h/p.height); p = p.resize((int(p.width*q)+1, int(p.height*q)+1), Image.LANCZOS).crop((0, 0, w, h)); im.paste(p, (0, 0), im.getchannel('A')); return im
    if c.get('title'):
        for l in wrap(c['title'], font('x', 64), w-100): d.text((50, y), l, font=font('x', 64), fill=t); y += 78
        y += 12
    if k == 'grid':
        L = c.get('lines', []); n = 2; cw = (w-100-24)//2; ch = (h-y-50-24*((len(L)+1)//2-1))//max(1, (len(L)+1)//2)
        for i, l in enumerate(L):
            X, Y = 50+i % n*(cw+24), y+i//n*(ch+24); hot = i == c.get('pick', -1) and on; d.rounded_rectangle((X, Y, X+cw, Y+ch), 20, fill=(227, 210, 122, 255) if hot else (52, 76, 56, 255)); f = font('b', 44)
            for j, q in enumerate(wrap(l, f, cw-48)): d.text((X+24, Y+22+j*52), q, font=f, fill=(26, 32, 24) if hot else (238, 240, 230))
    else:
        for i, l in enumerate(c.get('lines', [])):
            f = font('r', 44); q = wrap(l, f, w-x0-78); hot = i == c.get('pick', -1) and on
            if hot: d.rounded_rectangle((34, y-8, w-34, y+56*len(q)+8), 16, fill=(206, 224, 160, 255) if not dark else (70, 96, 52, 255))
            im.info[f'line{i}'] = y+29
            for r in q: d.text((x0, y), r, font=f, fill=t if hot else s); y += 56
            y += 18
    im.info['end'] = y; return im
def shade(im, k):
    """A soft light from the upper left over the face of a card, so it is a sheet and not a flat colour."""
    w, h = im.size; y, x = np.mgrid[0:h, 0:w].astype(np.float32); v = np.clip(1.05-.11*(x/w*.5+y/h*.8), .86, 1.06) if k != 'glass' else 1+.10*(1-y/h); a = np.asarray(im).astype(np.float32); a[..., :3] *= np.repeat(np.asarray(v)[..., None], 3, 2); return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), 'RGBA')
AUTO = {'note': 'checks', 'glass': 'wave', 'grid': 'icons'}; WIDGETS = ('checks', 'wave', 'chart', 'bar', 'icons', 'none')
def widget(c, base, t, dur):
    """The living part of a card, drawn on its own layer that floats a little above it."""
    k = c.get('kind', 'note'); wd = c.get('widget', AUTO.get(k, 'none')); w, h = base.size
    if wd == 'none' or k == 'image': return None
    q = Image.new('RGBA', (w*2, h*2)); d = ImageDraw.Draw(q); S = lambda *v: [a*2 for a in v]; ink = (28, 32, 28, 255) if k in ('note', 'glass') else (236, 238, 232, 255); ac = {'note': (94, 138, 52, 255), 'glass': (250, 252, 240, 255), 'browser': (140, 206, 96, 255), 'grid': (227, 210, 122, 255)}[k]; y0 = base.info.get('end', h-160)+14; y1 = h-46
    if wd == 'checks':
        for i in range(len(c.get('lines', []))):
            y = base.info.get(f'line{i}', 0); u = ease((t-.35-i*.28)/.22); d.rounded_rectangle(S(52, y-21, 94, y+21), 20, outline=ink[:3]+(110,), width=4)
            if u > 0: r = 21*(1.25-.25*u); d.rounded_rectangle(S(73-r, y-r, 73+r, y+r), 20, fill=ac); P = [(61, y+1), (70, y+10), (86, y-9)]; m = P[:2]+[(70+16*u, y+10-19*u)]; d.line([v*2 for a in m for v in a], fill=(255, 255, 255, 255), width=10, joint='curve')
    if wd == 'bar' or wd == 'checks' and y1-y0 > 84:
        u = ease((t-.3)/max(.6, dur*.6)); y = y1-22; d.rounded_rectangle(S(52, y, w-150, y+18), 18, fill=ink[:3]+(38,)); d.rounded_rectangle(S(52, y, 52+max(18, (w-202)*u*c.get('value', .8)), y+18), 18, fill=ac); d.text(S(w-128, y-15), f"{int(100*u*c.get('value', .8))}%", font=font('b', 72), fill=ink)
    if wd == 'wave' and y1-y0 > 50:
        n = 34; bw = (w-104)/n; b = t*c.get('bpm', 120)/60; hit = math.exp(-4*(b % 1)); play = (t/dur)
        for i in range(n): a = abs(math.sin(i*1.7)*.6+math.sin(i*.61+1)*.5); e = (y1-y0)*(.16+.60*a*(.72+.28*math.sin(t*7+i*1.3))+.20*hit*a); x = 52+i*bw; m = (y0+y1)/2; d.rounded_rectangle(S(x, m-e/2, x+bw*.56, m+e/2), 9, fill=ac if i/n < play else ink[:3]+(90,))
    if wd == 'chart' and y1-y0 > 70:
        [d.line(S(52, y0+(y1-y0)*j/3, w-52, y0+(y1-y0)*j/3), fill=ink[:3]+(34,), width=3) for j in range(4)]; u = ease((t-.25)/max(.7, dur*.55)); N = 60; P = [(52+(w-104)*j/N, y1-(y1-y0)*(.10+.74*(j/N)**1.6+.07*math.sin(j*.5))) for j in range(int(N*u)+1)]
        if len(P) > 1: d.polygon([v*2 for p in P+[(P[-1][0], y1), (52, y1)] for v in p], fill=ac[:3]+(60,)); d.line([v*2 for p in P for v in p], fill=ac, width=12, joint='curve'); x, y = P[-1]; d.ellipse(S(x-14, y-14, x+14, y+14), fill=(255, 255, 255, 255), outline=ac, width=10)
    if wd == 'icons':
        L = c.get('lines', []); ty = 44+(78*len(wrap(c['title'], font('x', 64), w-100))+12 if c.get('title') else 0); cw = (w-124)//2; ch = (h-ty-50-24*((len(L)+1)//2-1))//max(1, (len(L)+1)//2)
        for i in range(len(L)):
            X, Y = 50+i % 2*(cw+24)+cw-70, ty+i//2*(ch+24)+ch-68; e = 36*ease((t-.25-i*.09)/.25); hot = i == c.get('pick', -1) and c.get('_hot'); v = (26, 32, 24, 255) if hot else ac; spin = t*1.6+i
            if e < 3: continue
            if i % 4 == 0: d.ellipse(S(X-e, Y-e, X+e, Y+e), outline=v, width=9); d.line(S(X, Y, X+e*.6*math.cos(spin), Y+e*.6*math.sin(spin)), fill=v, width=9)
            if i % 4 == 1: d.arc(S(X-e, Y-e, X+e, Y+e), -90, -90+360*(1-(t*.4) % 1), fill=v, width=9); d.ellipse(S(X-6, Y-6, X+6, Y+6), fill=v)
            if i % 4 == 2: [d.rounded_rectangle(S(X-e+j*e*.72, Y+e-e*2*(.35+.3*j)*(.85+.15*math.sin(spin+j)), X-e+j*e*.72+e*.48, Y+e), 5, fill=v) for j in range(3)]
            if i % 4 == 3: P = [(X+e*math.sin(a*math.pi/5+.2*math.sin(spin))*(1 if a % 2 == 0 else .45), Y-e*math.cos(a*math.pi/5+.2*math.sin(spin))*(1 if a % 2 == 0 else .45)) for a in range(10)]; d.polygon([v_*2 for p in P for v_ in p], fill=v)
    return q.resize((w, h), Image.LANCZOS)
def tilt(im, p, yw, rl, z):
    """Perspective placement. Returns the picture and the offset of its centre."""
    w, h = im.size; F = 1700; a, b, c = map(math.radians, (p, yw, rl)); P = []
    for x, y in ((-w/2, -h/2), (w/2, -h/2), (w/2, h/2), (-w/2, h/2)):
        x, y = x*z, y*z; x, y = x*math.cos(c)-y*math.sin(c), x*math.sin(c)+y*math.cos(c); Z = y*math.sin(a); y *= math.cos(a); Z += x*math.sin(b); x *= math.cos(b); k = F/(F+Z); P.append((x*k, y*k))
    mx, my = min(q[0] for q in P), min(q[1] for q in P); ow, oh = int(max(q[0] for q in P)-mx)+3, int(max(q[1] for q in P)-my)+3; D = [(x-mx+1, y-my+1) for x, y in P]; A, B = [], []
    for (X, Y), (u, v) in zip(D, ((0, 0), (w, 0), (w, h), (0, h))): A += [[X, Y, 1, 0, 0, 0, -u*X, -u*Y], [0, 0, 0, X, Y, 1, -v*X, -v*Y]]; B += [u, v]
    return im.transform((ow, oh), Image.PERSPECTIVE, np.linalg.solve(np.array(A, float), np.array(B, float)), Image.BICUBIC), mx, my
def layout(s):
    """Word boxes: lines of 1 to 4 words, centred, starting at words_y."""
    y = s.get('words_y', 330); lines = [[]]; X = 0; out = []
    for w in s.get('words', []):
        a = w.get('accent'); f = font('h' if a else 'x', 128 if a else 100); L = f.getlength(w['text'])-(0 if a else len(w['text'])*2.5)
        if lines[-1] and (X+L > 760 or w.get('new_line')): lines.append([]); X = 0
        lines[-1].append((w, f, L)); X += L+26
    for ln in lines:
        x = 504-(sum(q[2] for q in ln)+26*(len(ln)-1))/2
        for w, f, L in ln: out.append((w, f, x, y+(12 if w.get('accent') else 0), L)); x += L+26
        y += 122
    return out
def draw(s, t):
    dur = s['end']-s['start']; g = s.get('ground', 'paper'); u = smooth(t/dur)*.55+t/dur*.45; m = s.get('move', 'in'); B = ground(g); bw, bh = B.size; z = 1.0+(.12*u if m == 'in' else .12*(1-u) if m == 'out' else .05); vw, vh = bw/1.25/z, bh/1.25/z; px = {'left': 90, 'right': -90}.get(m, 0)*(u-.5); py = -90*(u-.5) if m == 'up' else 0
    x0 = min(max(0, (bw-vw)/2+px*.5), bw-vw); y0 = min(max(0, (bh-vh)/2+py*.5), bh-vh); im = B.resize((W, H), Image.BILINEAR, (x0, y0, x0+vw, y0+vh))
    for c in s.get('cards', []):
        q = ease((t-c.get('from', 0))/.45)
        if q <= 0: continue
        k = json.dumps(c, sort_keys=True); hot = bool(s.get('cursor')) and t >= s['cursor']['t']; p = card(k, hot); a, b, r = c.get('tilt', [12, -14, 3]); dr = 1-.35*u; Z = z*(.9+.1*q)
        T, mx, my = tilt(p, a*dr+(1-q)*14, b*dr, r*dr, Z); cx, cy = c.get('at', [540, 1000]); X = int(cx+px*1.3+mx); Y = int(cy+py*1.3+(1-q)*120+my); al = T.getchannel('A').point(lambda v: int(v*q))
        if c.get('kind') == 'glass': bl = im.crop((X, Y, X+T.width, Y+T.height)).filter(ImageFilter.GaussianBlur(16)); im.paste(bl, (X, Y), T.getchannel('A').point(lambda v: 255 if v > 60 else 0).point(lambda v: int(v*q)))
        sh = Image.new('L', (T.width+240, T.height+240), 0); sh.paste(T.getchannel('A').point(lambda v: 255 if v > 60 else v), (120, 120)); sh = sh.resize((sh.width//6, sh.height//6)).filter(ImageFilter.GaussianBlur(7)).resize(sh.size, Image.BILINEAR)
        if c.get('kind') != 'glass': im.paste((8, 12, 8), (X-120+30, Y-120+54), sh.point(lambda v: int(v*.42*q)))
        im.paste(T.convert('RGB'), (X, Y), al); wl = widget({**c, '_hot': hot}, p, t-c.get('from', 0), dur)
        if wl:                                                              # nearer to the eye than its card: it slides further and throws its own small shadow
            T, nx, ny = tilt(wl, a*dr+(1-q)*14, b*dr, r*dr, Z*1.012); o = (int(cx+px*1.3+nx-b*dr*.35), int(cy+py*1.3+(1-q)*120+ny+3)); A = T.getchannel('A').point(lambda v: int(v*q)); im.paste((8, 12, 8), (o[0]+7, o[1]+13), A.filter(ImageFilter.GaussianBlur(7)).point(lambda v: int(v*.32))); im.paste(T.convert('RGB'), o, A)
    ink, acc = rgb(INK[g]), rgb(ACC[g]); light = sum(ink) > 380
    for w, f, x, y, L in layout(s):
        q = (t-w['t'])/.2
        if q <= 0: continue
        q = min(1, q); e = ease(q); M = Image.new('L', (int(L)+2*PAD, int(f.size*1.5)+2*PAD), 0); d = ImageDraw.Draw(M); X = PAD
        if w.get('accent'): d.text((X, PAD), w['text'], font=f, fill=255, stroke_width=2, stroke_fill=255)
        else:
            for ch in w['text']: d.text((X, PAD), ch, font=f, fill=255); X += f.getlength(ch)-2.5
        S = M.resize((M.width//4, M.height//4)).filter(ImageFilter.GaussianBlur(4)).resize(M.size, Image.BILINEAR)
        if e < .99: M = M.filter(ImageFilter.GaussianBlur(20*(1-e)))
        o = (int(x-PAD), int(y-PAD+22*(1-e))); im.paste((6, 9, 6) if light else (238, 236, 220), o, S.point(lambda v: int(v*(.6 if light else .7)*e))); im.paste(acc if w.get('accent') else ink, o, M.point(lambda v: int(v*(.25+.75*e))))
    c = s.get('cursor')
    if c and t > c['t']-.7:
        q = smooth((t-c['t']+.7)/.6); x = c['at'][0]+(1-q)*260; y = c['at'][1]+(1-q)*340; k = 1-.14*math.exp(-((t-c['t'])/.07)**2); P = [(0, 0), (0, 74), (18, 58), (31, 88), (45, 82), (32, 53), (56, 53)]; L = Image.new('RGBA', (160, 160)); d = ImageDraw.Draw(L); d.polygon([(20+a*k, 20+b*k) for a, b in P], fill=(255, 255, 255, 255), outline=(20, 20, 20, 255), width=5); im.paste((0, 0, 0), (int(x-10), int(y-4)), L.getchannel('A').filter(ImageFilter.GaussianBlur(8)).point(lambda v: v//2)); im.paste(L.convert('RGB'), (int(x-20), int(y-20)), L.getchannel('A'))
        r = (t-c['t'])/.4
        if 0 < r < 1: R = Image.new('L', (400, 400)); ImageDraw.Draw(R).ellipse((200-170*r, 200-170*r, 200+170*r, 200+170*r), outline=int(230*(1-r)), width=7); im.paste((255, 255, 255), (int(x-200), int(y-200)), R)
    return im
@lru_cache(1)
def vignette(): y, x = np.mgrid[0:H, 0:W].astype(np.float32); return (1-.34*np.clip(np.hypot((x-W/2)/W, (y-H/2)/H)*1.35-.28, 0, 1)**1.4)[..., None]
def frame(P, i):
    fps = P.get('fps', 30); t = i/fps+1e-6; S = P['shots']; k = next((j for j, s in enumerate(S) if s['start'] <= t < s['end']), len(S)-1); s = S[k]; im = draw(s, t-s['start']); st = .13
    a = s['end']-t; b = t-s['start']; nx = S[k+1].get('transition', 'whip') if k+1 < len(S) else None; me = s.get('transition', 'whip') if k else None
    for d, kind, sign in ((a, nx, 1), (b, me, -1)):
        if d >= st or kind in (None, 'cut'): continue
        q = (1-d/st)**1.6
        if kind == 'whip': n = max(1, int(150*q)); im = Image.fromarray(np.roll(np.asarray(im), int(-sign*230*q), 1)).filter(ImageFilter.BoxBlur((n, 0)))
        if kind == 'focus':
            im = im.filter(ImageFilter.GaussianBlur(26*q)); o = S[k+sign] if 0 <= k+sign < len(S) else s; c = np.add(rgb(GR[s.get('ground', 'paper')]), rgb(GR[o.get('ground', 'paper')]))/2; im = Image.blend(im, Image.new('RGB', im.size, tuple(int(v) for v in c)), .5*q)
    x = np.asarray(im).astype(np.float32)*vignette()+np.random.default_rng(i).normal(0, 2.0, (H, W, 1)); return Image.fromarray(np.clip(x, 0, 255).astype(np.uint8))
def check(P):
    out = []; add = lambda lv, w, m: out.append((lv, w, m)); t = 0; S = P.get('shots', [])
    if not S: return [('FAIL', 'plan', 'no shots')]
    for i, s in enumerate(S):
        w = f'shot {i+1}'; L = s['end']-s['start']; W_ = s.get('words', [])
        if abs(s['start']-t) > .02: add('FAIL', w, f"starts at {s['start']}, the shot before ends at {t}")
        t = s['end']
        for k, v in (('ground', tuple(GR)), ('move', MOVES), ('transition', TR)):
            if k in s and s[k] not in v: add('FAIL', w, f'{k} must be one of {", ".join(v)}')
        for c in s.get('cards', []):
            if c.get('widget', 'none') not in WIDGETS: add('FAIL', w, 'widget must be one of '+', '.join(WIDGETS))
            if c.get('kind', 'note') not in KINDS: add('FAIL', w, 'card kind must be one of '+', '.join(KINDS))
            if c.get('kind') == 'image' and not os.path.exists(c.get('image', '')): add('FAIL', w, 'card image not found')
            if any(abs(v) > 38 for v in c.get('tilt', [0])): add('WARN', w, 'a card tilts over 38 degrees: its text stops being readable')
            if sum(len(l.split()) for l in c.get('lines', [])) > 26: add('WARN', w, 'over 26 words on a card: show less, the voice explains')
        if W_:
            if W_[-1]['t']+.6 > L: add('FAIL', w, f"last word lands {L-W_[-1]['t']:.1f} s before the cut, needs 0.6 s")
            if len(W_)/L > 3.2: add('WARN', w, f'{len(W_)/L:.1f} words a second is faster than most people read (house maximum 3.2)')
            if any(b['t']-a['t'] < .08 for a, b in zip(W_, W_[1:])): add('WARN', w, 'words arrive together. One at a time, on the voice')
            if sum(bool(x.get('accent')) for x in W_) > 1: add('WARN', w, 'more than one handwritten accent word')
            b = max(y+f.size*1.2 for _, f, _, y, _ in layout(s))
            for c in s.get('cards', []):
                if c.get('at', [540, 1000])[1]-c.get('size', [760, 560])[1]/2 < b-30: add('WARN', w, f'a card sits under the words (words end near y {b:.0f})')
        if len(s.get('cards', [])) > 3: add('WARN', w, 'more than 3 cards in one shot')
        if L > 5: add('WARN', w, f'{L:.1f} s without a new shot. The measured reel stayed under 5 s most of the time')
    if len({s.get('ground', 'paper') for s in S}) < 2 and len(S) > 2: add('WARN', 'colour', 'one ground for the whole film: change it when the topic changes')
    if not S[0].get('words') or S[0]['words'][0]['t'] > .3: add('WARN', 'hook', 'no word in the first 0.3 s')
    return out
_P = {}
def job(a): p, i = a; _P.setdefault(p, json.load(open(p, encoding='utf-8'))); return frame(_P[p], i)
def raw(a): return job(a).tobytes()
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest='c', required=True); q.add_parser('check').add_argument('plan')
    s = q.add_parser('sheet'); s.add_argument('plan'); s.add_argument('out'); s.add_argument('--at', required=True); s.add_argument('--cols', type=int, default=6)
    s = q.add_parser('render'); s.add_argument('plan'); s.add_argument('out'); s.add_argument('--ffmpeg', default='ffmpeg'); s.add_argument('--workers', type=int, default=max(1, min(10, (os.cpu_count() or 2)-4)))
    a = p.parse_args(argv)
    try:
        P = json.load(open(a.plan, encoding='utf-8')); r = check(P); f = sum(x[0] == 'FAIL' for x in r)
        if a.c == 'check' or f: [print(*x, sep=' | ') for x in r]; print(f'{f} FAIL, {len(r)-f} WARN'); return int(f > 0)
        fps = P.get('fps', 30)
        if a.c == 'sheet':
            ts = [(a.plan, int(float(t)*fps)) for t in a.at.split(',')]
            with ProcessPoolExecutor(min(8, len(ts))) as ex: fr = [x.resize((270, 480), Image.LANCZOS) for x in ex.map(job, ts)]
            o = Image.new('RGB', (a.cols*274, -(-len(fr)//a.cols)*484)); [o.paste(x, (i % a.cols*274, i//a.cols*484)) for i, x in enumerate(fr)]; o.save(a.out)
        else:
            n = round(P['shots'][-1]['end']*fps); X = subprocess.Popen([a.ffmpeg, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(fps), '-i', '-', '-an', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', a.out], stdin=subprocess.PIPE)
            with ProcessPoolExecutor(a.workers) as ex:
                for b in ex.map(raw, ((a.plan, i) for i in range(n)), chunksize=4): X.stdin.write(b)
            X.stdin.close()
            if X.wait(timeout=60): raise OSError('ffmpeg failed')
        print('wrote', a.out); return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e: print('cannot read or write:', repr(e), file=sys.stderr); return 2
if __name__ == '__main__': sys.exit(main())
