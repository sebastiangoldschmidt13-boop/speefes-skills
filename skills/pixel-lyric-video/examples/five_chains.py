"""FIVE CHAINS: a complete 30 s film made with pixelkit. Read it as the worked example. Words are original."""
import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
"""FIVE CHAINS: 30.0 s, 122 BPM, 1 pickup beat + 15 bars. Original story and words."""
import math, numpy as np
from pixelkit import *
CK = Clock(122, 1); B = CK.b; FPS, DUR = 30, 30.0
INK, CREAM, CYAN, FIRE = hx('#050a1c'), hx('#fff3d6'), hx('#7fe3ff'), hx('#ff9a3c')
COLD = ramp('#030616','#050b22','#08122f','#0c1b40','#123055')
WARM = ramp('#1a0630','#3d0f4d','#7d1d5a','#c93a4f','#f5793b')
MOON = ramp('#0a1430','#142449','#233c66','#3f6088','#6f93ad','#b5d0d6')
COM = ramp('#fffbe6','#ffe08a','#ffab3f','#f2642e','#a82c3f','#4d1745')
ICE = ramp('#ffffff','#d2fbff','#7fe3ff','#2fa4e0','#1f5cae','#152d6b')
STEEL = (hx('#0a1330'), hx('#8fb0c4'), hx('#e6f4f2'))
HOLD = [('FEAR', 3), ('DOUBT', 4), ('SHAME', 5), ('GRAVITY', 6)]   # snaps on beat 3 of its bar
SNAP = [CK.at(b, 3) for _, b in HOLD]+[CK.at(9)]
HITS = [(CK.at(1), 5), (CK.at(2), 3), *[(s, 5) for s in SNAP[:4]], (CK.at(8, 3), 3), (CK.at(9), 8), (CK.at(11), 3), (CK.at(12), 3), (CK.at(14), 9)]

def warm(k): return np.array([mix(a, b, k) for a, b in zip(COLD, WARM)])
def age(t, t0): return t-t0
def rot(x, y, a): c, s = math.cos(a), math.sin(a); return x*c-y*s, x*s+y*c

def hero(img, x, y, s, a=0., t=0., glow=None, reach=1.):
    """Hooded figure, ~10 units tall, a = lean. Scarf streams behind. Returns the ankle point."""
    P = lambda u, v: (x+rot(u*s, v*s, a)[0], y+rot(u*s, v*s, a)[1])
    k = math.sin(t*9)*.35
    limbs = [((0,-1),(1.7*reach,-5.6*reach),1.0),((0,-1),(-1.9,1.2+k),.95),((0,2),(.9,6+k*.6),1.15),((0,2),(-1.1,5.6-k*.6),1.15),((0,-1.4),(0,2.2),2.3)]
    body, lit = hx('#1c2c5a'), hx('#4a6fae')
    if glow is not None: lit = glow
    for pas, extra in ((INK, 2.2), (body, 0)):
        for p, q, w in limbs: line(img, *P(*p), *P(*q), pas, w*s+extra)
        disc(img, *P(0,-3.1), 1.75*s+extra/2, pas)
    line(img, *P(.55,-1.4), *P(.6,1.8), lit, max(1, .7*s)); disc(img, *P(1.7*reach,-5.7*reach), .6*s, hx('#ffd9b0'))
    disc(img, *P(.55,-3.0), 1.0*s, hx('#ffd9b0')); disc(img, *P(.15,-3.5), 1.05*s, body); disc(img, *P(.9,-3.0), .22*s, INK)
    pts = [P(-.2-i*.9, -1.7+math.sin(t*11-i*.8)*.22*i+.25*i) for i in range(8)]
    for i in range(7): line(img, *pts[i], *pts[i+1], CYAN if i % 3 else hx('#c9f6ff'), max(1.2, (1.15-.1*i)*s))
    return P(0, 5.6)

def chain(img, x0, y0, x1, y1, w=2, t=0, slack=0.):
    n = max(2, int(math.hypot(x1-x0, y1-y0)/(w*1.7)))
    pts = [(lerp(x0,x1,i/n), lerp(y0,y1,i/n)+math.sin(i/n*math.pi)*slack) for i in range(n+1)]
    for i in range(n): line(img, *pts[i], *pts[i+1], STEEL[0], w+1.6)
    for i in range(n):
        a, b = pts[i], pts[i+1]
        if i % 2: line(img, *a, *b, STEEL[1], max(1, w*.45))
        else: line(img, lerp(a[0],b[0],.1), lerp(a[1],b[1],.1), lerp(a[0],b[0],.9), lerp(a[1],b[1],.9), STEEL[2], w*.8)

def bigchain(img, x, y0, y1, w=15, t=0):
    '''Vertical chain in close-up: face-on rings and edge-on bars take turns.'''
    p = w*2.35; n0, n1 = int(y0//p)-1, int(y1//p)+1; off = t
    for pas in (1, 0):
        for i in range(n0, n1+1):
            if i % 2 != pas: continue
            cy = i*p+off
            if not (y0-p < cy < y1+p): continue
            d = np.hypot(XX-x, np.maximum(np.abs(YY-cy)-w*.75, 0)); clip = (YY >= y0) & (YY <= y1)
            e = np.abs(d-w*.62) if i % 2 == 0 else d
            img[clip & (e < w*.27+2.2)] = INK; m = clip & (e < w*.27); band(img, m, np.clip(.72-(XX-x)/w*.4+(noise(XX/4, YY/3, 5)-.5)*.2, 0, .999), MOON[1:])
            img[m & (XX-x < -w*.1) & (e < w*.12)] = STEEL[2]

def shards(img, cx, cy, a, n, sp, cols, s=0, grav=90, size=2.4):
    g = np.random.default_rng(s)
    for i in range(n):
        th, v = g.random()*6.283, sp*(.3+g.random()); x, y = cx+math.cos(th)*v*a, cy+math.sin(th)*v*a+grav*a*a
        r = size*(.4+g.random())*max(0, 1-a/1.3)
        if r > .4:
            q = th+a*8*(g.random()-.5); poly(img, [(x+math.cos(q+j*2.1)*r*(1+.5*(j==0)), y+math.sin(q+j*2.1)*r*(1+.5*(j==0))) for j in range(3)], cols[i % len(cols)])

def counter(img, t):
    """Five links at the top that break one by one: the progress bar that keeps people watching."""
    for i in range(5):
        x, y = 64+i*18, 66; a = t-SNAP[i]
        if a < 0:
            for r, c in ((8.4, INK), (6, STEEL[2]), (2.4, INK)): line(img, x-3.4, y, x+3.4, y, c, r)
        elif a < .9:
            for sgn in (-1, 1):
                X, Y = x+sgn*(3+a*22), y+70*a*a-14*a
                line(img, X-1, Y, X+1, Y, INK, 7); line(img, X-1, Y, X+1, Y, FIRE if a < .25 else STEEL[1], 4)

# ---------- shots ----------
PEGS = [(26,318),(64,303),(108,298),(152,303),(190,318)]
def moonshot(t, k, cam=0., zoom=1., empty=False, spark=(190,150,3.)):
    img = sky(warm(k), .05, 3, t*3, 0); stars(img, t, 120, 5)
    cx, cy, r = 108, 298+176*zoom+cam, 176*zoom
    broke = sum(t >= s for s in SNAP[:4]); lift = 7*broke+3*math.sin(t*2.2)
    last = max([s for s in SNAP[:4] if t >= s], default=None)
    if last is not None: lift += 10*math.exp(-(t-last)*5)*math.cos((t-last)*22)
    hx_, hy = 98, 226-lift*1.1+cam
    sx, sy, sr = spark
    comet(img, sx, sy, -.62+.05*math.sin(t*3), 30+sr*7, sr, COM, t)
    planet(img, cx, cy, r, MOON, (.55,-.8), 11, 0, 26, rim=mix(hx('#b5d0d6'), FIRE, min(1, k*1.6)))
    order = [0, 4, 1, 3, 2]
    for n, i in enumerate(order):
        px, py = PEGS[i][0], PEGS[i][1]+cam
        disc(img, px, py+2, 4, INK); disc(img, px, py+1, 2.5, STEEL[1])
        if empty or t >= SNAP[n]:
            a = 9 if empty else t-SNAP[n]; g = min(1, a*2.2)
            chain(img, px, py, lerp(lerp(px, hx_, .45), px+(12 if px < 108 else -12), g), lerp(lerp(py, hy, .45), py+5, g), 2.8)
        else:
            j = .8*math.sin(t*50+i) if 0 < SNAP[n]-t < B*2 else 0
            chain(img, px+j, py, hx_-1, hy+19, 2.8)
    if not empty:
        hero(img, hx_, hy, 4.1, .16, t, glow=FIRE if k > .1 else None)
    for n, s in enumerate(SNAP[:4]):
        if 0 <= t-s < 1.1:
            px, py = PEGS[order[n]]; X, Y = lerp(px, hx_, .5), lerp(py+cam, hy+15, .5)
            shards(img, X, Y, t-s, 26, 120, [STEEL[2], STEEL[1], FIRE, COM[1]], n); burst(img, X, Y, 78, (t-s)/.5, COM[:5], n+3)
    return img

def closeup(t):
    '''Bar 1: the figure fills the frame, straining. Chains cut across the corners.'''
    a = t-CK.at(1); img = sky(warm(.06), .07, 3, t*10, 0, 60, 8); stars(img, t, 80, 21)
    d = np.hypot((XX-216)/1.1, YY-120); band(img, d < 120-6*math.sin(t*6), np.clip(d/125+(fbm(XX/10, YY/6-t*3, 2)-.5)*.25, 0, .999), np.array([mix(COM[3], COLD[3], q) for q in (.55, .7, .82, .92)]))
    pull = 1-math.exp(-a*3); j = 1.4*math.sin(t*44); x, y = 96+j, 262-10*pull-3*math.sin(t*5)
    for (px, py, w), (u, v) in zip(((-20,330,6),(236,352,6),(20,400,8),(204,410,8),(112,420,9)), ((-14,2),(12,4),(-8,34),(10,34),(0,44))):
        chain(img, px, py, x+u, y+v, w, t, 2*math.sin(t*30+px))
    hero(img, x, y, 9.6, .14, t, glow=hx('#ff9a3c')); return img

def flyby(t):
    '''Bar 2: the spark is a comet, and it passes close enough to touch.'''
    a = (t-CK.at(2))/(4*B); img = sky(warm(.12), .07, 3, t*60, 0, 60, 8); stars(img, t, 110, 22, -t*220, t*150, 6)
    p = ease_out(a*1.25); x, y = lerp(196, 74, p), lerp(150, 286, p); comet(img, x, y, -.76, 330, lerp(16, 40, p), COM, t)
    shards(img, x, y, (t*2.3) % 1, 34, 120, COM[1:4], int(t*2.3), 0, 3.2); return img

def linkshot(t, t_snap, k):
    """Extreme close-up: two giant links, a crack that glows, then the break."""
    a = t-t_snap; img = sky(warm(k), .09, 8, t*26, 0, 60, 5); stars(img, t, 50, 6)
    comet(img, 30, 138, .5, 40, 4, COM, t)
    gap = 0 if a < 0 else 90*ease_out(a*1.6); jit = 1.5*math.sin(t*70)*ss(-1, 0, a) if a < 0 else 0
    ux, uy = .8, .6
    def link(cx, cy, L, w, ang, half=0):
        q = np.array([math.cos(ang), math.sin(ang)]); u = (XX-cx)*q[0]+(YY-cy)*q[1]; v = -(XX-cx)*q[1]+(YY-cy)*q[0]
        d = np.hypot(np.maximum(np.abs(u)-L, 0), v); e = np.abs(d-w)
        img[e < 13] = INK; m = e < 10.5
        val = np.clip(.5-(v*.6-u*.12)/w*.38-(d-w)/34+(fbm(u/26, v/5, 5)-.5)*.35, 0, .999); band(img, m, val, MOON[1:])
        img[m & (e < 2) & (v < 0) & (noise(u/7, v/7, 3) > .35)] = STEEL[2]
    ang = math.atan2(uy, ux)
    link(108-ux*(92+gap)+jit, 222-uy*(92+gap), 40, 27, ang); link(108+ux*(92+gap)+jit, 222+uy*(92+gap), 40, 27, ang)
    link(108-ux*gap*.4+jit, 222-uy*gap*.4-(gap*.35), 44, 22, ang+.02+gap*.004)
    if a < 0:
        p = ss(-2*B, 0, a); g = np.random.default_rng(3); x, y = 118., 196.
        for i in range(int(p*11)):
            nx, ny = x+g.uniform(-7, 5), y+5; line(img, x, y, nx, ny, COM[3], 4); line(img, x, y, nx, ny, COM[0], 1.6); x, y = nx, ny
    else:
        shards(img, 112, 220, a, 46, 210, [STEEL[2], STEEL[1], MOON[2], FIRE], 9, 120, 6); burst(img, 112, 220, 190, a/.6, COM[:5], 7, 34)
    return img

def farshot(t, t_snap, k):
    """Scale break: the whole moon, one thread of chain, a tiny figure."""
    a = t-t_snap; img = sky(warm(k), .06, 4, t*6, 0); stars(img, t, 190, 7)
    up = 0 if a < 0 else 46*ease_out(a*1.1); r = 58-6*ss(0, 1, max(a, 0)); my = 300+up*.5
    comet(img, 158, 176, -.7, 90, 12, COM, t)
    planet(img, 84, my, r, MOON, (.6,-.75), 11, t*.12, 20, rim=FIRE)
    x, y = 112, 206-up+2*math.sin(t*3)
    for n, X in enumerate((78, 100)):
        if n == 0 and a >= 0: chain(img, X, my-r, X+8, my-r-20+18*min(1, a*2), 1.4)
        else: chain(img, X, my-r+1, x-1, y+9, 1.4)
    hero(img, x, y, 1.75, .3, t, glow=FIRE)
    if 0 <= a < 1.1: shards(img, 95, 238, a, 24, 110, [STEEL[2], FIRE], 4); burst(img, 95, 236, 96, a/.5, COM[:5], 12)
    return img

def fist(t):
    """The twist: the last chain is held by a hand. Opens at bar 9."""
    a = t-CK.at(9); me = t-CK.at(8, 3); op = 0 if a < 0 else ease_out(a*2.4)
    k = .1 if me < 0 else .35; cols = warm(k)*(.55 if me < 0 else .9)
    img = sky(cols, .05, 9, t*8, 0, 50, 6)
    if me >= 0:
        d = np.hypot(XX-108, (YY-235)*.8)/(150*min(1, .35+me*2.5))+(fbm(XX/12, YY/12+t, 6)-.5)*.3
        band(img, d < 1, np.clip(d, 0, .999), np.array([mix(COM[3], cols[2], .35), mix(COM[4], cols[2], .4), COM[5], cols[1]]))
    SK = ramp('#2a1030','#5b2440','#a34e4c','#e08a5e','#ffc48c','#ffe6bd') if me >= 0 else ramp('#0a1230','#152146','#26365f','#40547d','#6e86a3','#a9c0c9')
    fall = 0 if a < 0 else 300*a*a
    def cap(x0, y0, x1, y1, w, sh=0.):
        L = math.hypot(x1-x0, y1-y0)+.01; u = np.clip(((XX-x0)*(x1-x0)+(YY-y0)*(y1-y0))/L/L, 0, 1)
        dx, dy = XX-lerp(x0, x1, u), YY-lerp(y0, y1, u); d = np.hypot(dx, dy); img[d < w+2.4] = INK
        band(img, d < w, np.clip(.52-dy/w*.36+dx/w*.16+sh+(fbm(XX/9, YY/4, 2)-.5)*.22, 0, .999), SK)
    j = 1.2*math.sin(t*46) if a < 0 else 0
    bigchain(img, 108+j, 232+fall, 400, 17, fall)
    cap(196, 420, 140, 292, 27, -.12)                               # forearm
    cap(132, 268, 106, 232, 31, -.04)                               # palm
    if a < 0: bigchain(img, 108+j, 134, 214, 17)
    elif fall < 200: bigchain(img, 108, 134+fall*1.2, min(H, 214+fall*1.2), 17, fall*1.2)
    for i in range(4):                                              # fingers curl over the chain, then open
        y = 205+i*19; x0, y0 = lerp(138, 126-i*3, op), lerp(y, 222+i*11, op)
        x1, y1 = lerp(82+i*2, 52-i*8+i*i*7, op), lerp(y+2, 128+i*27-(i==0)*2, op); cap(x0+j, y0, x1+j, y1, 9.6-.5*(i == 3), .04)
    cap(lerp(136, 142, op)+j, lerp(266, 240, op), lerp(92, 168, op)+j, lerp(276, 160, op), 10.5, .1)
    if 0 <= a < 1.0:
        burst(img, 104, 215, 230, a/.7, COM[:5], 21, 40); shards(img, 108, 210, a, 40, 230, [STEEL[2], FIRE, COM[1]], 5, 120, 5)
    return img

def cloudbank(img, y0, s, t, cols, sp, amp=34, sc=46.):
    top = y0-amp*(fbm(XX/sc+t*sp, YY*0+s, s, 4)-.35)*2; m = YY > top
    v = np.clip((YY-top)/60+(fbm(XX/16+t*sp*2.8, YY/7, s+2)-.5)*.6, 0, .999); band(img, m, v, cols)

def flight(t):
    """Straight up, no brakes. Clouds fall past."""
    a = t-CK.at(9, 3); img = sky(ramp('#2b0a45','#6a1758','#b92f55','#ee6340','#ffb04a'), .07, 3, 0, -t*160, 60, 12)
    C = ramp('#fff0c9','#ffc97a','#f58a4b','#c94a55','#7d2560')
    for i in range(7):
        g = np.random.default_rng(i+40); y = ((g.random()*560+t*(170+60*i)) % 560)-90; x = g.random()*W; r = 26+22*g.random()
        d = np.hypot((XX-x)/1.9, YY-y)/r+(fbm(XX/13, (YY-y)/9, i, 3)-.5)*1.1; band(img, d < .8, np.clip(d*.75+(YY-y)/r*.28, 0, .999), C)
    speed_lines(img, t, 26, hx('#fff0c9'), 4, lo=20, hi=80)
    comet(img, 156+7*math.sin(t*5), 176+8*math.sin(t*3), 1.45, 190, 11, COM, t)
    x, y = 84+4*math.sin(t*4), 246-22*ease_out(a*.8); comet(img, x-3, y+10, 1.66, 130, 9, ICE, t, 7)
    hero(img, x, y, 5.6, .12, t, glow=hx('#ffc48c')); return img

def city(t):
    a = t-CK.at(11); img = sky(ramp('#12082e','#2a0f4f','#5a1a6e','#a52d79','#ef5f73'), .06, 5, t*14, 0); stars(img, t, 60, 8)
    d = np.hypot(XX-150, YY-238); band(img, d < 46, np.clip(d/46*.8+(noise(XX/20, YY/2.5, 4)-.5)*.3, 0, .999), ramp('#fff0b8','#ffcc6e','#ff8f5a','#ef5f73'))
    X = lerp(34, 172, ss(-.6, 4*B, a)); Y = 212-44*math.sin(min(1, a/(4*B)*1.1)*3.1416)
    for L, (sp, base, wmin, hm, body, edge) in enumerate(((14,300,12,70,'#3a1660','#6b2a86'),(34,330,16,96,'#1d0d45','#8a3a8e'),(74,372,24,120,'#0b0626','#ff8f5a'))):
        off = a*sp+L*37; b, e = hx(body), hx(edge); i0 = int(off//wmin)-1
        for i in range(i0, i0+W//wmin+3):
            h = int(40+hm*_h(i, L)); x0 = int(i*wmin-off); x1 = x0+wmin-1; y0 = base-h
            xa, xb = max(x0, 0), min(x1, W)
            if xa >= xb: continue
            img[y0:H, xa:xb] = b; img[y0:y0+1+(L == 2), xa:xb] = e
            if 0 <= x1-1 < W: img[y0:H, x1-1] = e*.75
            if _h(i, L+9) > .6: img[max(y0-12, 0):y0, min(max(x0+wmin//2, 0), W-1)] = b
            for wy in range(y0+5, H, 6):
                for wx in range(x0+3, x1-3, 5):
                    if 0 <= wx < W-2 and _h(wx+int(off), wy*7+L) > (.62 if wx > X else .3): img[wy:wy+2+(L == 2), wx:wx+2] = hx('#ffd98a') if _h(wx+int(off), wy) > .35 else CYAN
    comet(img, X+18, Y-12, 3.05, 170, 10, COM, t); comet(img, X-6, Y+8, 3.0, 120, 6, ICE, t, 7); hero(img, X, Y+7, 3.9, 1.25, t, glow=FIRE); return img
def _h(a, b): return float(_hh(a*127+b*311))
def _hh(n): n = (int(n)*2654435761) & 0xffffffff; n ^= n >> 15; n = (n*2246822519) & 0xffffffff; return ((n ^ (n >> 13)) & 0xffff)/65535

def ocean(t):
    a = t-CK.at(12); hz = 262; img = sky(ramp('#06163a','#0b3263','#12638a','#2fa9ab','#a8ead0'), .05, 6, t*10, 0); stars(img, t, 60, 12)
    cloudbank(img, hz+4, 21, t, ramp('#a8ead0','#54bfb4','#1f7f97','#135577'), .15, 22)
    x = lerp(216, 92, ease_out(a*.75)); y = 196+5*math.sin(t*4)
    m = YY >= hz; dy = (YY-hz); w = noise(XX/(5+dy*.22)+t*2, dy/2.2-t*5, 9); v = np.clip(.1+dy/150+(w-.5)*.55, 0, .999); band(img, m, v, ramp('#1b7f9c','#125a82','#0c3a67','#07224a','#041430'))
    refl = np.abs(XX-x-(noise(YY/3-t*9, YY*0, 3)-.5)*26) < (5+dy*.12)*(w > .42); q = m & refl; band(img, q, np.clip(dy/125, 0, .999), COM[1:5])
    comet(img, x+12, y-12, -.12, 190, 13, COM, t); comet(img, x-10, y+14, .04, 150, 7, ICE, t, 7)
    g = np.random.default_rng(int(t*12))
    for i in range(46):
        X, p = x+10+g.random()*110, g.random(); Y = hz+2-p*(26*math.exp(-(X-x)/60)); disc(img, X, Y, .8+p, CREAM if p > .5 else hx('#a8ead0'))
    img = img[:, ::-1].copy(); hero(img, W-1-(x-8), y+12, 4.0, 1.25, t, glow=FIRE); return img   # keep flying left to right, same as the city

def duel(t):
    """Cold and warm spiral into each other: the complementary pair meets."""
    a = (t-CK.at(13))/(4*B); img = sky(ramp('#05030f','#0d0722','#190c38','#2b1150','#451a63'), .08, 7, t*12, 0); stars(img, t, 150, 14)
    R = 104*(1-ease_in(a)*.93); th = -1.1+a*a*9.5
    for s, cols, off in ((17, COM, 0), (15, ICE, math.pi)):
        for j in range(60, 0, -1):
            b_ = max(0, a-j*.0045); r2 = 104*(1-ease_in(b_)*.93); q = -1.1+b_*b_*9.5+off; w_ = s*.62*(1-j/62)**1.3*(.7+.6*_h(j, int(t*12)))
            disc(img, 108+math.cos(q)*r2, 226+math.sin(q)*r2*.8, w_, cols[min(5, 1+j//12)])
        comet(img, 108+math.cos(th+off)*R, 226+math.sin(th+off)*R*.8, th+off-1.57, 46, s, cols, t)
    if a > .75: burst(img, 108, 226, 40+60*(a-.75)*4, .25+.1*math.sin(t*40), ICE[:4], int(t*12), 20)
    return img

def sun(img, cx, cy, r, t):
    d = np.hypot(XX-cx, YY-cy); th = np.arctan2(YY-cy, XX-cx)
    fl = fbm(np.cos(th)*4+t*.3+9, np.sin(th)*4+d/r*.8-t*1.6+9, 3, 3); f = d/r-.75*np.clip(fl-.38, 0, 1); band(img, f < 1.12, np.clip((f-.72)/.4, 0, .999), COM[2:])
    dx, dy = (XX-cx)/r, (YY-cy)/r; band(img, d < r, np.clip(d/r*.62+(fbm(dx*4+t*.4, dy*9, 8)-.5)*.75+.1, 0, .999), COM[:4])
def nova(t):
    a = t-CK.at(14); img = sky(np.array([mix(x, y, ss(0, 1.9, a)) for x, y in zip(ramp('#5a1030','#a82c3f','#f2642e','#ffab3f','#ffe08a'), ramp('#0b0618','#1c0b33','#3d1149','#7d1d5a','#c93a4f'))]), .09, 6, t*20, 0, 60, 8)
    stars(img, t, 90, 14)
    for i in range(3):
        r = (a-.09*i)*230
        if 0 < r < 260: ring(img, 108, 226, r, 3.4-i, [COM[0], ICE[2], COM[2]][i], i, t)
    sun(img, 108, 226, 12+50*ease_out(a*1.8), t); shards(img, 108, 226, a, 60, 240, [CREAM, CYAN, FIRE], 31, 0, 4.5)
    burst(img, 108, 226, 260, a/.9, COM[:5], 33, 44); return img
def ending(t):
    """The sun settles above the same moon. Broken chains, nobody held. Loops into frame 1."""
    a = t-CK.at(15); p = ss(0, 2.6*B, a); k = lerp(.8, .0, ss(.1, 3.5*B, a))
    img = moonshot(t, k, lerp(60, 0, p), 1, True, (190, 150, .1)); x, y = lerp(108, 190, p), lerp(226, 150, p); r = lerp(58, 4.2, p)
    if r > 9: sun(img, x, min(y, 226), r, t)
    else: comet(img, x, y, -.62, 30+r*7, r, COM, t)
    if r > 9: planet(img, 108, 474+lerp(60, 0, p), 176, MOON, (.55,-.8), 11, 0, 26, rim=FIRE)
    return img

CL = ramp('#fff0c9','#ffc97a','#f58a4b','#c94a55','#7d2560')
def art(t):
    '''Shots plus the designed cut between each pair. st = 12 fps steps from the cut.'''
    img = shot(t); st = 1/12
    for bar, kind in ((1,'pull'),(2,'whip'),(3,'zoomout'),(4,'zoom'),(5,'zoomout'),(6,'pull'),(7,'iris'),(9.5,'cloud'),(11,'cloud'),(12,'whip'),(13,'rise'),(15,'none')):
        c = CK.at(int(bar), 3 if bar % 1 else 1); q = (t-c)/st
        if not -3 <= q < 3: continue
        o, i = int(-q)+1, int(q)                     # o: steps left before the cut, i: steps after
        if kind == 'zoom': img = zoom(img, [2.9, 1.8, 1.25][o-1], 62, 262) if q < 0 else zoom(img, [1.35, 1.12, 1][i])
        if kind == 'zoomout': img = zoom(img, [1.5, 1.2, 1][i], 100, 230) if q >= 0 else img
        if kind == 'pull': img = zoom(img, [1.9, 1.35, 1.1][i], 112, 206) if q >= 0 else img
        if kind == 'iris': img = iris(img, 112, 170, [14, 50, 130][o-1], INK, t) if q < 0 else iris(img, 108, 235, [60, 130, 230][i], INK, t)
        if kind == 'cloud': img = cover(img, [.98, .68, .34][o-1] if q < 0 else [1.12, 1.45, 1.78][i], CL, c)
        if kind == 'whip': img = whip(img, [-90, -44, -14][o-1], [12, 7, 3][o-1]) if q < 0 else whip(img, [60, 22, 6][i], [10, 5, 2][i])
        if kind == 'rise': img = shift(img, 0, [150, 70, 20][o-1]) if q < 0 else shift(img, 0, [-90, -34, -8][i])
    return img
def shot(t):
    b = CK.at
    if b(1) <= t < b(2): return closeup(t)
    if b(2) <= t < b(3): return flyby(t)
    if t < b(4):
        s = (lerp(190, 172, t/b(3)), lerp(150, 176, t/b(3)), 4.2+min(t, 6)*.8); k = .22*ss(SNAP[0], SNAP[0]+.3, t)
        return moonshot(t, k, 10*math.exp(-t*3), 1, False, s)
    if t < b(5): return linkshot(t, SNAP[1], .2+.12*ss(SNAP[1], SNAP[1]+.3, t))
    if t < b(6): return moonshot(t, .34+.14*ss(SNAP[2], SNAP[2]+.3, t), 0, 1, False, (170, 182, 9.5+.8*(t-b(5))))
    if t < b(7): return farshot(t, SNAP[3], .5+.12*ss(SNAP[3], SNAP[3]+.3, t))
    if t < b(9, 3): return fist(t)
    if t < b(11): return flight(t)
    if t < b(12): return city(t)
    if t < b(13): return ocean(t)
    if t < b(14): return duel(t)
    if t < b(15): return nova(t)
    return ending(t)

# words: (start, end, text, y, size, colour, tilt)
b = CK.at; C_, F_, Y_ = CREAM, FIRE, CYAN
WORDS = [(0, b(2), '5 CHAINS', 97, 40, F_, -4), (b(1), b(2), 'HOLD ME.', 132, 36, C_, -4),
 (b(2), b(3), 'ONE', 97, 28, C_, -4), (b(2,2), b(3), 'SPARK', 132, 44, F_, -5)]
WORDS += [(b(n), CK.at(n,3), w, 112, 50, C_, -5) for w, n in HOLD]
WORDS += [(b(n,3), b(n+1), g, 108, 46, F_, 4) for (w, n), g in zip(HOLD, ('GONE.','BROKEN.','BYE.','WHO?'))]
WORDS += [(b(7,1), b(8), 'ONE', 92, 34, C_, -4), (b(7,2), b(8), 'LEFT', 126, 46, C_, -4),
 (b(8), b(8,3), "WHO'S", 86, 30, C_, -4), (b(8,2), b(8,3), 'HOLDING IT?', 116, 34, C_, -4), (b(8,3), b(9), 'ME.', 104, 60, F_, -5),
 (b(9), b(10), 'LET', 88, 42, C_, -5), (b(9,2), b(10), 'GO', 132, 58, C_, -5),
 (b(10), b(11), 'HIGHER', 106, 46, C_, -8), (b(11), b(12), 'LOUDER', 106, 46, Y_, -5), (b(12), b(13), 'BRIGHTER', 106, 44, C_, -5),
 (b(13), b(14), 'TOO', 90, 32, Y_, -4), (b(13,2), b(14), 'CLOSE?', 124, 46, F_, -5), (b(14,3), b(15), 'GOOD.', 108, 54, C_, -5),
 (b(15), DUR, 'WHICH CHAIN', 94, 32, C_, -4), (b(15,2), DUR, 'IS YOURS?', 126, 38, F_, -4)]

def words(img, t):
    if t < CK.at(9)+.9: counter(img, t)
    for s, e, w, y, z, c, tl in WORDS:
        if s-1e-6 <= t < e-1e-6:
            a = t-s; dx = dy = 0
            if a < .1: z = int(z*1.12)                               # one-step pop, no easing
            if w in dict(HOLD) and e-t < B: dx = int(round(1.4*math.sin(t*75)))
            text(img, w, 100+dx, y, z, c, INK, mix(INK, c, .28), 1, tl, 146)

def frame(i):
    t = i/FPS+1e-6; edges = [0]+[CK.at(n, q) for n in range(1, 16) for q in (1, 3)]; t0 = max(e for e in edges if e <= t+1e-3)
    tq = t0+math.floor((t-t0)*12+1e-6)/12; img = art(min(tq+1e-4, DUR-1e-3))
    for s, amp in HITS:
        q = tq-s+1e-4
        if 0 <= q < .5: k = amp*math.exp(-q*7); img = shift(img, k*math.cos(q*75), k*math.sin(q*61+1))
    words(img, t); return img
