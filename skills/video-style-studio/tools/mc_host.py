"""A host for story shorts: a figure made from any 64 x 64 skin that stands in front of the film, talks with its hands and reacts. Drawn on the processor, no Blender, no game.

  mc_host.py sheet SKIN.png OUT.jpg [--slim]        every gesture on one sheet
In a cut file: "host": {"skin": "me.png", "slim": false, "eyes": [[1, 4], [5, 4]], "acts": [{"at": "two weeks", "do": "point_up", "size": "half", "x": 0.5}]}
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os, sys
import numpy as np, cv2

# joint angles in degrees. arm: forward, out to the side, twist, elbow. leg: forward, out, knee. head and body: turn, nod, tilt. Forward and up is negative.
G = dict(
    stand={}, talk=dict(armR=[-34, 6, 0, -62], armL=[-22, 8, 0, -48], head=[4, 2, 2]), open=dict(armR=[-44, 34, 0, -34], armL=[-44, 34, 0, -34], head=[0, -4, 0]),
    point_up=dict(armR=[-150, 16, 0, -8], armL=[4, 6, 0, -10], head=[-6, -16, 0]), point_side=dict(armR=[-84, 62, 0, -6], armL=[4, 6, 0, -10], head=[-24, 0, 0], body=[-8, 0, 0]), point_you=dict(armR=[-88, -6, 0, -2], armL=[4, 6, 0, -12], head=[0, 4, 0]),
    think=dict(armR=[-72, -22, 0, -96], armL=[-40, -30, 0, -58], head=[8, -8, 7]), facepalm=dict(armR=[-118, -26, 0, -72], armL=[4, 5, 0, -8], head=[0, 24, 0], body=[0, 8, 0]), shrug=dict(armR=[-28, 44, 0, -72], armL=[-28, 44, 0, -72], head=[0, -2, 12]),
    crossed=dict(armR=[-58, -34, 0, -48], armL=[-50, -34, 0, -52], head=[0, 5, 0]), cheer=dict(armR=[-166, 22, 0, -10], armL=[-166, 22, 0, -10], head=[0, -16, 0]), shock=dict(armR=[-122, 2, 0, -74], armL=[-122, 2, 0, -74], head=[0, -8, 0], body=[0, -8, 0]),
    sad=dict(armR=[6, 2, 0, -4], armL=[6, 2, 0, -4], head=[0, 34, 0], body=[0, 14, 0]), look_left=dict(armR=[2, 4, 0, -8], armL=[2, 4, 0, -8], head=[48, 0, 0]), look_right=dict(armR=[2, 4, 0, -8], armL=[2, 4, 0, -8], head=[-48, 0, 0]), back=dict(turn=180, armR=[0, 4, 0, -8], armL=[0, 4, 0, -8]),
    walk=dict(walk=1), type=dict(armR=[-62, -8, 0, -34], armL=[-62, -8, 0, -34], head=[0, 14, 0], tap=1), present=dict(armL=[-52, 66, 0, -14], armR=[4, 6, 0, -12], head=[16, -6, 0]))
KEYS = dict(head=3, body=3, armR=4, armL=4, legR=3, legL=3)
FACE = dict(front=1., side=.80, back=.72, top=1.12, low=.66)


def rot(x=0, y=0, z=0):
    a, b, c = np.radians([x, y, z]); X = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]]); Y = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]]); Z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]]); return Z @ Y @ X


@functools.lru_cache(8)
def skin(path):
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if im is None: raise OSError('no skin at ' + path)
    if im.ndim != 3 or im.shape[1] != 64 or im.shape[0] not in (32, 64): raise ValueError('a skin has 64 x 64 pixels, this picture has ' + 'x'.join(map(str, im.shape[1::-1])))
    if im.shape[2] == 3: im = np.dstack([im, np.full(im.shape[:2], 255, np.uint8)])
    return cv2.cvtColor(im, cv2.COLOR_BGRA2RGBA)


def box(P, w, h, d, u, v, grow=0., clear=False):
    """One quad per skin pixel. Middle on top at 0, hangs down. Front looks to -y, the figure's right hand is at -x."""
    Q, C = [], []; g = grow; W, D, H = w / 2 + g, d / 2 + g, h + 2 * g
    def side(n, m, uu, vv, at, a, b, light):
        for i in range(n):
            for j in range(m):
                if not (0 <= vv + j < P.shape[0] and 0 <= uu + i < 64): continue
                c = P[vv + j, uu + i]
                if clear and c[3] < 128: continue
                p = at + a * i / n + b * j / m; Q.append([p, p + a / n, p + a / n + b / m, p + b / m]); C.append((*(np.clip(c[:3] * light, 0, 255)),))
    A = lambda *x: np.array(x, float)
    side(w, h, u + d, v + d, A(-W, -D, g), A(2 * W, 0, 0), A(0, 0, -H), FACE['front']); side(d, h, u, v + d, A(-W, D, g), A(0, -2 * D, 0), A(0, 0, -H), FACE['side']); side(d, h, u + d + w, v + d, A(W, -D, g), A(0, 2 * D, 0), A(0, 0, -H), FACE['side'])
    side(w, h, u + 2 * d + w, v + d, A(W, D, g), A(-2 * W, 0, 0), A(0, 0, -H), FACE['back']); side(w, d, u + d, v, A(-W, D, g), A(2 * W, 0, 0), A(0, -2 * D, 0), FACE['top']); side(w, d, u + d + w, v, A(-W, -D, g - H), A(2 * W, 0, 0), A(0, 2 * D, 0), FACE['low'])
    return np.array(Q).reshape(-1, 4, 3), np.array(C).reshape(-1, 3)


@functools.lru_cache(8)
def parts(path, slim=False, eyes=None):
    """Every limb with both skin layers, once open eyed and once blinking."""
    P = skin(path); a = 3 if slim else 4; new = P.shape[0] == 64; o = {}
    B = P.copy()
    for x, y in eyes or ():                                  # a blink: the pixel above the eye closes it
        B[8 + y, 8 + x] = B[8 + y - 1, 8 + x]; B[8 + y, 40 + x, 3] = 0
    def limb(S, w, h, d, uv, over):
        q, c = box(S, w, h, d, *uv)
        if new and over: r, e = box(S, w, h, d, *over, .5 if h == 8 else .28, True); q, c = np.concatenate([q, r]), np.concatenate([c, e])
        return q, c
    o['head'] = limb(P, 8, 8, 8, (0, 0), (32, 0)); o['blink'] = limb(B, 8, 8, 8, (0, 0), (32, 0)); o['body'] = limb(P, 8, 12, 4, (16, 16), (16, 32)); o['armR'] = limb(P, a, 12, 4, (40, 16), (40, 32)); o['armL'] = limb(P, a, 12, 4, (32, 48) if new else (40, 16), (48, 48)); o['legR'] = limb(P, 4, 12, 4, (0, 16), (0, 32)); o['legL'] = limb(P, 4, 12, 4, (16, 48) if new else (0, 16), (0, 48)); return o


def bend(Q, at, a):
    if not a: return Q
    k = np.clip((at + 1.4 - Q[..., 2]) / 2.8, 0, 1); g = np.radians(a) * k; y, z = Q[..., 1], Q[..., 2] - at; R = Q.copy(); R[..., 1] = y * np.cos(g) - z * np.sin(g); R[..., 2] = y * np.sin(g) + z * np.cos(g) + at; return R


def pose(name, t=0.):
    """Angles of a gesture at time t, with small life of its own: breath, a talking hand, steps, typing."""
    g = G[name]; p = {k: np.array(list(g.get(k, [0] * n)), float) for k, n in KEYS.items()}; p['turn'] = np.array([float(g.get('turn', 0))]); s = math.sin
    if not g.get('armR') and name in ('stand', 'walk'): p['armR'] += [0, 4, 0, -8]; p['armL'] += [0, 4, 0, -8]
    p['head'] += [3 * s(1.1 * t), 1.5 * s(1.7 * t + 1), 1.2 * s(.9 * t)]; p['body'] += [1.5 * s(.8 * t), 0, 0]
    if name in ('talk', 'open', 'shrug', 'present'): p['armR'] += [9 * s(5.1 * t), 3 * s(3.3 * t), 0, 10 * s(4.3 * t + 1)]; p['armL'] += [7 * s(4.6 * t + 2), 3 * s(2.9 * t), 0, 9 * s(3.9 * t)]; p['head'] += [0, 4 * s(4.7 * t), 0]
    if name in ('point_up', 'point_side', 'point_you'): p['armR'] += [6 * s(6.5 * t), 0, 0, 0]
    if name == 'cheer': p['armR'] += [12 * s(11 * t), 0, 0, 0]; p['armL'] += [12 * s(11 * t), 0, 0, 0]
    if g.get('walk'): a = s(9.5 * t); p['armR'] += [36 * a, 0, 0, -10]; p['armL'] += [-36 * a, 0, 0, -10]; p['legR'] += [-34 * a, 0, max(0, 22 * a)]; p['legL'] += [34 * a, 0, max(0, -22 * a)]
    if g.get('tap'): p['armR'] += [5 * s(21 * t), 0, 0, 0]; p['armL'] += [5 * s(19 * t + 1), 0, 0, 0]
    return p


def mix(a, b, k): return {n: a[n] * (1 - k) + b[n] * k for n in a}
def spring(x): return 0. if x <= 0 else 1. if x >= 1 else 1 - math.exp(-6.2 * x) * math.cos(8.2 * x) * (1 - x)


def draw(path, p, px=34, slim=False, eyes=None, blink=False, turn=0., tilt=6., line=6):
    """RGBA cut-out, px screen pixels per skin pixel. Returns picture and the place of the feet in it."""
    M = parts(path, slim, eyes); aw = 3 if slim else 4; Q, C = [], []
    def add(k, T, at, elbow=None, ang=0):
        q, c = M[k]; q = bend(q, elbow, ang) if elbow is not None else q; Q.append(q @ T.T + at); C.append(c)
    b = p['body']; B = rot(b[1], b[2], b[0]); hip = np.array([0, 0, 12.]); top = lambda *v: hip + B @ np.array(v, float)
    add('body', B, top(0, 0, 12)); h = p['head']; add('blink' if blink else 'head', B @ rot(h[1], h[2], h[0]), top(0, 0, 12) + B @ rot(h[1], h[2], h[0]) @ np.array([0, 0, 8.]))
    for k, s in (('armR', -1), ('armL', 1)): a = p[k]; R = B @ rot(a[0], 0, 0) @ rot(0, -s * a[1], a[2]) if abs(a[0]) < 45 else B @ rot(0, 0, s * a[1]) @ rot(a[0], 0, a[2]); add(k, R, top(s * (4 + aw / 2), 0, 10) + R @ np.array([0, 0, 2.]), -6, a[3])
    for k, s in (('legR', -1), ('legL', 1)): a = p[k]; R = rot(a[0], -s * a[1], 0); add(k, R, np.array([s * 2., 0, 12]), -6, a[2])
    Q = np.concatenate(Q); C = np.concatenate(C); V = rot(tilt, 0, 0) @ rot(0, 0, turn + float(p['turn'][0])); Q = Q @ V.T; dist = 95.; f = dist / (dist + Q[..., 1]); X = Q[..., 0] * f * px; Y = -Q[..., 2] * f * px; pad = line * 2 + 4
    front = (X[:, 1] - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (Y[:, 1] - Y[:, 0]) * (X[:, 2] - X[:, 0]) > 0; Q, C, X, Y = Q[front], C[front], X[front], Y[front]
    x0, y0 = X.min() - pad, Y.min() - pad; w, hh = int(X.max() - x0 + pad), int(Y.max() - y0 + pad); o = np.zeros((hh, w, 4), np.uint8); P = np.stack([X - x0, Y - y0], -1); mid = P.mean(1, keepdims=True); P = mid + (P - mid) * (1 + 1.2 / px); P = np.round(P * 16).astype(np.int32)
    for i in np.argsort(-Q[..., 1].mean(1)): cv2.fillConvexPoly(o, P[i], (*[int(v) for v in C[i]], 255), cv2.LINE_8, 4)
    if line:
        a = o[..., 3]; k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * line + 1,) * 2); e = cv2.GaussianBlur(cv2.dilate(a, k), (0, 0), .8); m = a[..., None] > 0; o[..., :3] = np.where(m, o[..., :3], (9, 9, 12)); o[..., 3] = np.maximum(a, e)
    return o, (-x0, -y0)


# how big and where: skin pixels per picture height, and the place of the feet as a share of the picture height
SIZES = dict(head=(.052, 1.93), half=(.0335, 1.36), full=(.0172, .90), small=(.0105, .885))


class Host:
    """Plays a list of acts [{t, do, size, x, turn, until}] over the film."""
    def __init__(s, path, acts, slim=False, eyes=None):
        s.path, s.slim, s.eyes = path, slim, tuple(map(tuple, eyes)) if eyes else None; s.acts = sorted(acts, key=lambda a: a['t'])
        for a in s.acts:
            if a['do'] not in G: raise ValueError(f"host cannot do '{a['do']}': " + ' '.join(G))
            if a.get('size', 'half') not in SIZES: raise ValueError('host size: ' + ' '.join(SIZES))
    def at(s, t):
        """RGBA, x, y of its upper left corner for a picture W x H, or None."""
        i = max((k for k, a in enumerate(s.acts) if a['t'] <= t), default=None)
        if i is None or t >= s.acts[i].get('until', 1e9): return None
        a = s.acts[i]; before = s.acts[i - 1] if i and s.acts[i - 1].get('until', 1e9) > a['t'] - .02 else None; u = t - a['t']; p = pose(a['do'], t); k = 1.
        if before is not None: p = mix(pose(before['do'], t), p, spring(u / .42))
        z, foot = SIZES[a.get('size', 'half')]; x = a.get('x', .5); turn = a.get('turn', 0.)
        if before is not None and before.get('size', 'half') == a.get('size', 'half'): e = 1 - (1 - min(1, u / .3)) ** 3; x = before.get('x', .5) * (1 - e) + x * e; turn = before.get('turn', 0.) * (1 - e) + turn * e
        rise = 0. if before is not None and before.get('size', 'half') == a.get('size', 'half') else 1 - spring(u / .45)
        if (left := a.get('until', 1e9) - t) < .16: rise = max(rise, (1 - left / .16) ** 2)
        if a['do'] == 'walk': x += a.get('go', .0) * u
        return p, z, foot + rise * (.42 if foot > 1 else .5), x, turn, (t * .37 % 1) < .04
    def paint(s, im, t):
        q = s.at(t)
        if q is None: return im
        import story_fx as X
        p, z, foot, x, turn, blink = q; h, w = im.shape[:2]; c, (fx, fy) = draw(s.path, p, z * h, s.slim, s.eyes, blink, turn, line=max(3, round(h / 320))); return X.put(im, c, x * w - fx + c.shape[1] / 2, foot * h - fy + c.shape[0] / 2)


def sheet(path, out, slim=False):
    T = []
    for n in G:
        im = np.full((480, 300, 3), (92, 140, 196), np.uint8); H = Host(path, [dict(t=0, do=n, size='full')], slim); im = H.paint(im, .8); cv2.putText(im, n, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, .7, (255, 255, 255), 2, cv2.LINE_AA); T.append(im)
    for z in SIZES: im = np.full((480, 300, 3), (40, 44, 52), np.uint8); T.append(Host(path, [dict(t=0, do='talk', size=z)], slim).paint(im, .8))
    while len(T) % 8: T.append(np.zeros_like(T[0]))
    O = np.concatenate([np.concatenate(T[i:i + 8], 1) for i in range(0, len(T), 8)], 0); cv2.imwrite(out, cv2.cvtColor(O, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])


if __name__ == '__main__':
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    if len(a) != 3 or a[0] != 'sheet': print(__doc__); sys.exit(2)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); sheet(a[1], a[2], '--slim' in sys.argv)
