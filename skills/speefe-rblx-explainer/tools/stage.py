"""Work out a Roblox scene frame by frame: where every body part, prop and camera is. Studio only has to draw it.

A plan is a JSON file; every field is in references/scene-plan.md. Seconds and studs. Coordinates count from the
mark named in "at" (or from the middle of the map). yaw 0 looks to -z, 90 to -x, 180 to +z, -90 to +x.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, math, os
import numpy as np
import stud_maps as sm, anims
from stud_maps import C, rot

G = 196.2; WALK = 16.0; JUMP = 53.15; SUB = 4          # Roblox defaults: gravity, walk speed, speed of a 7.2 stud jump
SIZES = dict(close=3.6, medium=6.2, full=13., wide=22., huge=44.)
FONT = 'FredokaOne'
BODY = dict(Head=((0, 4.5, 0), (2, 1, 1)), Torso=((0, 3, 0), (2, 2, 1)), RArm=((1.5, 3, 0), (1, 2, 1)), LArm=((-1.5, 3, 0), (1, 2, 1)), RLeg=((.5, 1, 0), (1, 2, 1)), LLeg=((-.5, 1, 0), (1, 2, 1)))
JOINT = dict(Head=(0, 4, 0), RArm=(1.5, 3.5, 0), LArm=(-1.5, 3.5, 0), RLeg=(.5, 2, 0), LLeg=(-.5, 2, 0))
STILL = dict(RArm=(0, 0), LArm=(0, 0), RLeg=(0, 0), LLeg=(0, 0), Head=(0, 0), lean=0., drop=0., roll=0., side=0., back=0.)
DOES = ('walk', 'jump', 'wave', 'point', 'cheer', 'dance', 'sit', 'hold', 'idle', 'punch', 'oof', 'turn', 'look', 'sleep', 'think', 'type', 'talk', 'present', 'shrug', 'cross', 'facepalm', 'shock', 'laugh', 'clap', 'explain', 'lookup', 'sway', 'float', 'spin', 'run')
RUN = 28.0; SPIN = 540.; RESTS = ('idle', 'sway')
MOODS = ('day', 'vivid', 'sunset', 'night', 'studio', 'storm', 'arcade')          # what each one looks like is in studio_stage.luau
SHIRTS = ('blue', 'red', 'orange', 'purple', 'pink', 'teal', 'cyan', 'green', 'white', 'black', 'grey', 'brown')
EASE = lambda u: u * u * (3 - 2 * u)


def smooth(u): u = min(1, max(0, u)); return u ** 3 * (u * (6 * u - 15) + 10)
def pop(u): return 0 if u <= 0 else 1 if u >= 1 else 1 + 2.2 * (u - 1) ** 3 + 1.2 * (u - 1) ** 2
def pair(v): return (v[0], v[1]) if isinstance(v, (list, tuple)) else (v, v)
def col(c): return C[c] if isinstance(c, str) and c in C else tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) if isinstance(c, str) else tuple(c)
def yaw_to(a, b): return math.degrees(math.atan2(-(b[0] - a[0]), -(b[2] - a[2])))
def wrap(a): return (a + 180) % 360 - 180


def pose(do, t, since, speed=0., arg=None):
    """Joint angles (pitch forward, spread outward) in degrees. The walk is the classic one: arms and legs swing against each other."""
    s = math.sin; p = {k: v for k, v in STILL.items()}; k = s(t * 2) * 2.2; p['RArm'], p['LArm'] = (k, 2), (-k, 2)
    if speed > .5: a = 48 * min(1.15, speed / WALK) * s(t * 9.4 * max(.7, speed / WALK) ** .6); p.update(RArm=(a, 2), LArm=(-a, 2), RLeg=(-a * .85, 0), LLeg=(a * .85, 0), lean=-3 * speed / WALK)
    if do == 'wave': p['RArm'] = (0, 150 + 18 * s(since * 13))
    if do == 'point': p['RArm'] = (90 + (arg or 0), 0)
    if do == 'cheer': j = abs(s(since * 8)); p.update(RArm=(170 + 10 * j, 12), LArm=(170 + 10 * j, 12), drop=.7 * j)
    if do == 'dance': b = since * 8.4; p.update(RArm=(70 + 60 * s(b), 25), LArm=(70 - 60 * s(b), 25), RLeg=(max(0, 28 * s(b)), 4), LLeg=(max(0, -28 * s(b)), 4), lean=5 * s(b * .5), drop=.25 * abs(s(b)), Head=(8 * s(b * 2), 0))
    if do == 'sit': p.update(RLeg=(90, 4), LLeg=(90, 4), drop=-1.5, RArm=(28, 2), LArm=(28, 2))
    if do == 'sleep': p.update(RArm=(0, 4), LArm=(0, 4))
    if do == 'hold': p['RArm'] = (90 + (p['RArm'][0] if speed < .5 else 6 * s(t * 18)), 0)
    if do == 'punch': u = (since % .5) / .5; p['RArm'] = (95 * (EASE(u / .35) if u < .35 else 1 - EASE((u - .35) / .65)), 0); p['lean'] = -6 * (u < .5)
    if do == 'think': p.update(RArm=(140, -22), Head=(10, 12 * s(since * 1.6)))
    if do == 'type': p.update(RArm=(70 + 9 * s(since * 21), -8), LArm=(70 + 9 * s(since * 19 + 1), -8), Head=(14, 0))
    if do == 'talk': b = since * 3.3; p.update(RArm=(52 + 26 * s(b), 6 + 9 * s(b * .7)), LArm=(30 - 24 * s(b * .8 + 1), 6), Head=(4 * s(b * 1.6), 9 * s(b * .45)), lean=-2 + 2 * s(b * .5), drop=.07 * abs(s(b)))
    if do == 'present': b = since * 3.3; u = min(1, since / .25); p.update(LArm=(150 * u + 8 * s(b), 6 + 22 * u), RArm=(24 + 14 * s(b * .8), 6), Head=(-9 * u + 3 * s(b * 1.5), -16 * u), lean=-1.5, drop=.05 * abs(s(b)))
    if do == 'jump': p.update(RArm=(172, 5), LArm=(172, 5), RLeg=(-14, 0), LLeg=(16, 0))
    k = pop(since / .3); A = lambda a, b=0: (a * k, b * k)                        # settle-in: a small overshoot, then still
    if do == 'shrug': p.update(RArm=A(28, 80), LArm=A(28, 80), Head=(-6 * k, 12 * s(since * 2.2)), drop=.15 * k)
    if do == 'cross': p.update(RArm=A(62, -56), LArm=A(76, -52), Head=(-4 * k, 7 * s(since * 1.3)))
    if do == 'facepalm': p.update(RArm=A(136, -46), LArm=(4, 4), Head=(15 * k, 6 * s(since * 5)), lean=-5 * k)
    if do == 'shock': p.update(RArm=A(158, 40), LArm=A(158, 40), RLeg=A(24, 10), LLeg=A(-14, 10), Head=(-12 * k, 0), lean=10 * k, back=1.6 * k, drop=1.3 * s(math.pi * min(1, since / .3)))
    if do == 'laugh': b = abs(s(since * 11)); p.update(RArm=A(40 + 8 * b, -36), LArm=A(50 - 8 * b, -36), Head=(-22 * k + 9 * b, 7 * s(since * 3)), lean=(7 + 5 * b) * k, drop=.3 * b)
    if do == 'clap': b = abs(s(since * 8.5)); p.update(RArm=A(83, -48 + 42 * b), LArm=A(93, -48 + 42 * b), Head=(0, 6 * s(since * 4)), drop=.12 * (1 - b))
    if do == 'explain': u = since * 1.7; h = s(math.pi * (u % 1)); side = int(u) % 2; on, off = (48 + 48 * h, 10 + 34 * h), (34, 4); p.update(RArm=off if side else on, LArm=on if side else off, Head=(7 * s(u * 6.3), (14 if side else -14) * h), lean=-3 + 3 * h, drop=.12 * h)
    if do == 'lookup': p.update(RArm=A(168, 30), LArm=A(8, 8), Head=(-34 * k, 0), lean=5 * k)
    if do == 'sway': w = s(since * 2.1); p.update(RArm=(7 * w, 5), LArm=(-7 * w, 5), Head=(2 * s(since * 4.2), 9 * s(since * 1.05)), roll=4 * w, side=.22 * w)
    if do == 'float': u = EASE(min(1, since / .6)); p.update(RArm=(12, (38 + 5 * s(since * 2.4)) * u), LArm=(12, (38 + 5 * s(since * 2.4 + 1)) * u), RLeg=(12 * u, 5), LLeg=(-9 * u, 5), drop=u * (2 + .3 * s(since * 2.4)))
    if do == 'spin': p.update(RArm=A(0, 80), LArm=A(0, 80))
    if do == 'run': r = s(t * 13); p.update(RArm=(70 * r, 4), LArm=(-70 * r, 4), RLeg=(-62 * r, 0), LLeg=(62 * r, 0), lean=-14, drop=.25 * abs(r))
    return p


class Person:
    def __init__(s, d, org):
        s.mix = anims.Mix() if 'user' in d and d.get('rig', 'R15') == 'R15' else None; s.now = [['idle', 0., 1.]]; s.id = d['id']; s.d = d; s.org = org; s.at = org + np.array(d.get('at', [0, 0, 0]), float); s.yaw = s.want = d.get('yaw', 0); s.do, s.since, s.arg = d.get('pose', 'idle'), 0., None; s.go = None; s.vy = None; s.y0 = s.at[1]; s.head = 0.; s.look = None; s.p = {k: np.array(v, float) for k, v in STILL.items()}; s.bits = None; s.speed = 0.; s.rest = s.do if s.do in RESTS else 'idle'; s.until = None; s.spin = 0.; s.born = d.get('born')

    def start(s, a, t, where):
        do = a['do']; move = do == 'walk' or do == 'run' and 'to' in a; s.look = None if move else s.look
        if move: s.go = (where(a['to']), a.get('speed', RUN if do == 'run' else WALK), a.get('id', f'{s.id}.{do}')); s.do = 'run' if do == 'run' else a.get('pose', 'hold' if s.do == 'hold' else 'idle'); s.until = None; return
        if do == 'jump': s.vy = JUMP * a.get('power', 1); s.y0 = s.at[1]; s.land = s.org[1] + a['up'] if 'up' in a else s.y0; return
        if do == 'turn': s.want = a['yaw'] if 'yaw' in a else yaw_to(s.at, where(a['to'])); return
        if do == 'look': s.look = a['to']; return
        if do == 'oof':
            r = np.random.default_rng(len(s.id) * 7 + 3); s.bits = {k: [None, None, r.uniform(-1, 1, 3) * [9, 0, 9] + [0, r.uniform(8, 22), 0], r.uniform(-260, 260, 3)] for k in BODY}; s.t_oof = t; return
        s.until = t + a['take'] if 'take' in a else None; s.do, s.since, s.arg = do, 0., a.get('pitch'); s.want = yaw_to(s.at, where(a['to'])) if 'to' in a else s.want

    def step(s, dt, t, where):
        ev = []; s.since += dt; v = 0.
        if s.until is not None and t >= s.until - 1e-6: s.do, s.since, s.until = s.rest, 0., None
        if s.do == 'spin': s.spin += SPIN * dt
        elif s.spin: q = math.ceil(s.spin / 360 - .001) * 360; s.spin = 0. if s.spin + SPIN * dt >= q else s.spin + SPIN * dt          # finish the turn, never unwind
        if s.go:
            q, sp, n = s.go; d = (q - s.at) * [1, 0, 1]; L = np.linalg.norm(d)
            if L > .02: s.want = yaw_to(s.at, q)
            m = min(L, sp * dt); f = m / L if L > 1e-6 else 1; s.at = s.at + d * f
            if s.vy is None: s.at[1] += (q[1] - s.at[1]) * f
            v = sp; s.y0 = s.at[1]
            if L <= sp * dt + 1e-6:
                s.go = None; ev.append(n + '.arrive')
                if s.do == 'run': s.do, s.since = s.rest, 0.
        s.speed = v
        if s.vy is not None:
            s.at[1] += s.vy * dt - G * dt * dt / 2; s.vy -= G * dt
            if s.vy < 0 and s.at[1] <= s.land: s.at[1] = s.y0 = s.land; s.vy = None; ev.append(s.id + '.land')
        s.yaw += wrap(s.want - s.yaw) * (1 - math.exp(-dt * 14)); h = 0.
        if s.look is not None: h = wrap(yaw_to(s.at, where(s.look)) - s.yaw); s.want += (h - math.copysign(60, h)) * dt * 6 if abs(h) > 60 else 0; h = max(-70, min(70, h))
        s.head += (h - s.head) * (1 - math.exp(-dt * 12)); P = pose('jump' if s.vy is not None else s.do, t, s.since, v, s.arg); k = 1 - math.exp(-dt * 22)
        if s.mix: s.now = s.mix.step(dt, s.do, v, s.vy) + ([['lookl' if s.head > 0 else 'lookr', 0., round(min(1, abs(s.head) / 70), 3)]] if abs(s.head) > 1 else [])
        for n in s.p: s.p[n] = s.p[n] + (np.array(P[n], float) - s.p[n]) * k
        if s.bits:
            for n, b in s.bits.items():
                if b[0] is None: b[0], b[1] = s.limb(n)
                b[2][1] -= G * .55 * dt; b[0] = b[0] + b[2] * dt; b[1] = rot(*(b[3] * dt)) @ b[1]; lo = s.y0 + .5
                if b[0][1] < lo: b[0][1] = lo; b[2] = b[2] * [.6, -.35, .6]; b[3] = b[3] * .5
        return ev

    def root(s): return rot(s.yaw + s.spin) @ (rot(0, 90) if s.do == 'sleep' else rot(0, float(s.p['lean']), float(s.p['roll'])))

    def limb(s, n):
        R = s.root(); k = s.d.get('scale', 1); base = s.at + [0, float(s.p['drop']) * k + (.5 * k if s.do == 'sleep' else 0), 0]; c = np.array(BODY[n][0], float)
        if s.p['side'] or s.p['back']: base = base + rot(s.yaw) @ [float(s.p['side']), 0, float(s.p['back'])] * k
        if n == 'Torso': return base + R @ c * k, R
        j = np.array(JOINT[n], float); a, b = s.p[n]; side = 1 if n[0] == 'R' else -1; Q = rot(s.head + (b if n == 'Head' else 0), -a) if n == 'Head' else rot(0, a, side * b); return base + R @ (j + Q @ (c - j)) * k, R @ Q

    def parts(s, t=0.):
        o = {n: (s.bits[n][0], s.bits[n][1]) if s.bits and s.bits[n][0] is not None else s.limb(n) for n in BODY}
        if s.born is None: return o
        u = (t - s.born) / .35; y = [0, -5.4 * s.d.get('scale', 1) * (1 - pop(u)), 0]; return {n: None if u <= 0 else (p + y, R) for n, (p, R) in o.items()}          # comes up out of the ground


# ---------- props
def prop_at(d, t, t0, t1, org, follow, cam):
    """(position of the middle, turn, scale, transparency) of a prop, or None while it is not there."""
    if t < t0: return None
    n = d.get('in', {}).get('anim', 'pop'); take = d.get('in', {}).get('take', {'pop': .23, 'drop': .4, 'rise': .45, 'grow': .5, 'none': 0}[n]); u = (t - t0) / take if take else 1; S = np.ones(3); size = np.array(d.get('size', [2, 2, 2]), float); p = np.array(d.get('at', [0, 0, 0]), float) + [0, size[1] / 2, 0]; turn = np.array(d.get('turn', [0, 0, 0]), float); al = d.get('alpha', 0)
    if d.get('follow') is not None: p = p + follow(d['follow']) - org
    if n == 'pop': S = S * max(.02, pop(u))
    if n == 'drop':
        h = d['in'].get('height', 12); p[1] += h * (1 - min(1, u) ** 2) if u < 1 else 0; q = (t - t0 - take) / .22
        if 0 <= q < 1: k = math.sin(q * math.pi) * .18 * (1 - q); S = np.array([1 + k, 1 - k, 1 + k]); p[1] -= size[1] * k / 2
    if n == 'rise': p[1] -= size[1] * (1 - smooth(u))
    if n == 'grow': k = max(.02, smooth(u)); S = np.array([1, k, 1]); p[1] -= size[1] * (1 - k) / 2
    for i, k in enumerate(K := d.get('keys', [])):
        a = K[i - 1] if i else {'t': 0}; e = smooth((t - t0 - a['t']) / max(.01, k['t'] - a['t']))
        for f in ('move', 'turn', 'scale'):
            if f in k or f in a: z = 1 if f == 'scale' else 0; A, B = (np.array(x.get(f, [z] * 3), float) * np.ones(3) for x in (a, {**{f: a.get(f, [z] * 3)}, **k})); w = A + (B - A) * e
            else: continue
            if t - t0 >= a['t'] and (i == len(K) - 1 or t - t0 < k['t']): p, turn, S = (p + w, turn, S) if f == 'move' else (p, turn + w, S) if f == 'turn' else (p, turn, S * w)
    if 'fade' in d: al = al + (1 - al) * min(1, max(0, (t - t0 - d['fade'][0]) / d['fade'][1]))
    if 'cycle' in d: per, high, ph = d['cycle']; w = ((t - t0) / per + ph) % 1; p[1] += w * high; al = al + (1 - al) * w * w
    if 'bob' in d.get('idle', ''): p[1] += .35 * math.sin((t - t0) * 3)
    if 'spin' in d.get('idle', ''): turn = turn + [(t - t0) * d.get('spin', 120), 0, 0]
    if t1 is not None and t >= t1:
        v = (t - t1) / d['out'].get('take', .18)
        if v >= 1 or d['out'].get('anim') == 'none': return None
        S = S * max(.02, 1 - v) if d['out'].get('anim', 'pop') == 'pop' else S; al = al + (1 - al) * v if d['out'].get('anim') == 'fade' else al; p[1] -= 8 * v * v * (d['out'].get('anim') == 'drop')
    R = rot(*turn)
    if d.get('face') == 'camera' and cam is not None: v = cam - (org + p); R = rot(math.degrees(math.atan2(v[0], v[2])), -math.degrees(math.atan2(v[1], math.hypot(v[0], v[2])))) @ R
    return org + p, R, S * size, al


def text(i, s, at, size=2.4, color='white', **k): return {'id': i, 'shape': 'Text', 'text': s, 'at': at, 'size': [max(3, len(s) * size * .62), size, .2], 'color': color, 'face': 'camera', **k}


def crowd(v):
    """A crowd becomes ordinary people and actions, so walking, checks and cameras work on them."""
    i, n = v['id'], v.get('n', 8)
    if not 1 <= n <= 40: raise ValueError(f'crowd {i}: n must be 1 to 40')
    cols = max(1, v.get('cols', math.ceil(math.sqrt(n)))); gap = v.get('gap', 5); yaw = v.get('yaw', 0); do = v.get('do', 'sway'); r = np.random.default_rng(v.get('seed', 6)); a = np.array(v.get('at', [0, 0, 0]), float); people, acts = [], []
    if do not in DOES or do in ('walk', 'turn', 'look'): raise ValueError(f'crowd {i}: there is no pose {do}')
    gone = set(r.choice(n, max(0, min(n, v.get('lose', n // 2))), replace=False).tolist()) if 'leave' in v else set()
    for k in range(n):
        row, c = divmod(k, cols); x = (c - (min(cols, n - row * cols) - 1) / 2) * gap; off = rot(yaw) @ [x, 0, row * gap]; born = v.get('t', 0) + k * v.get('every', .12); who = f'{i}.{k}'; A = lambda **q: acts.append({'who': who, 'soft': True, **q})
        people.append({'id': who, 'at': (a + off).tolist(), 'yaw': yaw, 'born': born, 'look': {'skin': 'yellow', 'shirt': SHIRTS[r.integers(len(SHIRTS))], 'pants': ('lime', 'dark', 'blue', 'black')[r.integers(4)]}}); lag = float(r.uniform(0, .3))
        if 'to' in v: A(t=born + .35, do='walk', to=(np.array(v['to'], float) + off).tolist(), **({'pose': 'run', 'speed': RUN} if do == 'run' else {})); A(after=f'{who}.walk.arrive', delay=lag, do=do)
        else: A(t=born + .35 + lag, do=do)
        if k in gone: side = math.copysign(1, x if x else r.uniform(-1, 1)); A(t=v['leave'] + lag, do='walk', to=(np.array(v.get('to', a), float) + off + rot(yaw) @ [side * (cols * gap / 2 + 14) - x, 0, 0]).tolist())
    return people, acts


def ring(n, r, size): return [(k, [r * math.cos(w), 0, -r * math.sin(w)], math.degrees(w) + 90) for k in range(n) for w in [2 * math.pi * k / n]]          # segment number, place, yaw along the circle


def device(v):
    """Scenery and effects made of parts. Front is -z at turn 0, the way a person at yaw 0 looks."""
    i, t = v['id'], v['type']; a = np.array(v.get('at', [0, 0, 0]), float); s = float(v.get('t', 0)); end = v.get('until'); yaw = v.get('turn', 0); Q = rot(yaw); c = v.get('color'); o = []
    out = {'out': {'t': end, 'anim': 'none'}} if end else {}; f = {'follow': v['follow']} if 'follow' in v else {}; r = np.random.default_rng(v.get('seed', 5)); IN = lambda x=None, n='pop', **k: {'in': {'t': round(s if x is None else x, 3), 'anim': n, **k}}
    def B(n, pos, size, col, **k): o.append({'id': f'{i}.{n}', 'shape': 'Block', 'at': (a + Q @ np.array(pos, float)).tolist(), 'size': list(size), 'color': col, 'turn': [yaw, 0, 0], **IN(), **out, **k})
    def T(n, words, pos, size, col, wide=None, **k): B(n, pos, [min(wide or 99, max(1, len(words) * size * .62)), size, .1], col, shape='Text', text=words, turn=[yaw + 180, 0, 0], **k)          # flat on a front face
    def E(n, pos, size, col, mat='Neon', life=None, at=0., **k): o.append({'id': f'{i}.{n}', 'shape': 'Block', 'at': (a + np.array(pos, float) - [0, size[1] / 2, 0]).tolist(), 'size': list(size), 'color': col, 'material': mat, **IN(s + at, 'none'), **({'out': {'t': round(s + life, 3), 'anim': 'none'}} if life else out), **k})          # an effect part, pos = its middle
    def steps(n, st, make):
        for k, x in enumerate(st): q = st[k + 1][0] if k + 1 < len(st) else end; make(f'{n}{k}', x, {**IN(x[0], 'none'), **({'out': {'t': q, 'anim': 'none'}} if q is not None else {})})
    if t == 'ladder':
        w, h = v.get('size', [2, 2]); u = v.get('unit', 1); ax = v.get('axis', 'y'); st = v['steps']; top = max(x[1] for x in st); word = v.get('text', 'stud')
        if ax not in ('x', 'y', 'z'): raise ValueError(f'ladder {i}: axis must be x, y or z')
        if any(q[1] < p[1] or q[0] < p[0] for p, q in zip(st, st[1:])) or not 1 <= top <= 60: raise ValueError(f'ladder {i}: steps must only grow, up to 60')
        had = 0
        for when, count, *_ in st:
            for k in range(had, count): pos, size = dict(x=(((k + .5) * u, 0, 0), (u, h, w)), y=((0, k * u, 0), (w, u, h)), z=((0, 0, (k + .5) * u), (w, h, u)))[ax]; B(f's{k}', pos, size, 'white' if k % 2 == 0 else 'black', **IN(when + (k - had) * min(.04, .3 / max(1, count - had)), take=.18))
            had = max(had, count)
        lab = lambda n, x, k: (lambda m, j: o.append({**text(f'{i}.{n}', f'{m} {word}' + ('' if m == 1 else 's'), (a + Q @ np.array(dict(x=(m * u / 2, h + .9, 0), y=(0, m * u + .9, 0), z=(0, h + .9, m * u / 2))[ax], float)).tolist(), v.get('letters', 1.8), ('lime', 'yellow', 'orange', 'red')[round(j * 3 / max(1, len(st) - 1))]), **k, **IN(x[0], 'pop', take=.15)}))(x[1], st.index(x))
        steps('l', st, lab)
    elif t == 'bubble':
        words = str(v['text']); z = v.get('size', 1.2); w, h = max(3, len(words) * z * .62) + 1.2, z + 1.2; y = v.get('up', 6.3) + h / 2; who = v['follow']
        def b(n, sx, sy, dx, dy, dz, col, dp=.2, **k): o.append({'id': f'{i}.{n}', 'shape': 'Bar', 'at': (a + [0, y - sy / 2, 0]).tolist(), 'size': [sx, sy, dp], 'color': col, 'face': 'camera', 'shift': [dx, dy, dz], 'group': True, 'follow': who, **IN(), **out, **({'material': 'Neon'} if n[0] == 'p' else {}), **k})
        for n, col, g, dz, dp in (('rim', 'black', .18, -.12, .1), ('pan', '#e8e8e8', 0, 0, .2)):          # the pan glows a little: white stays white in the shade
            W, H, q = w + 2 * g, h + 2 * g, .5 + g; b(f'{n}m', W, H - 2 * q, 0, 0, dz, col, dp); [b(f'{n}e{k}', W - 2 * q, q, 0, k * (H - q) / 2, dz, col, dp) for k in (-1, 1)]
            for k, (x, yy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))): b(f'{n}c{k}', dp * .9, 2 * q, x * (W / 2 - q), yy * (H / 2 - q), dz, col, 2 * q, shape='Cylinder', turn=[90, 0, 0])
            d = .8 + g * 2; b(f'{n}t', d, d, 0, -h / 2 - .05, dz - .02, col, dp * .8, turn=[0, 0, 45])
        o.append({**text(f'{i}.t', words, (a + [0, y - z / 2, 0]).tolist(), z, v.get('color', 'black')), 'shift': [0, 0, .3], 'group': True, 'follow': who, **IN(), **out})
    elif t == 'door':
        w, h = v.get('size', [5, 8]); fr = v.get('frame', 'brown')
        for k in (-1, 1): B(f'p{k + 1}', (k * (w / 2 + .4), 0, 0), (.8, h, 1), fr)
        B('top', (0, h, 0), (w + 1.6, .8, 1), fr)
        hole = lambda n, x, k: B(n, (0, 0, .2), (w, h, .3), x[1], material='SmoothPlastic' if x[1] in ('black', 'dark') else 'Neon', **k)
        st = v.get('state', []); first = [s, c or 'black']; steps('in', [first] + [x for x in st], hole)
        if 'text' in v: B('sign', (0, h + .8, -.1), (w + 1.6, 1.8, .6), 'white'); T('t', str(v['text']), (0, h + 1, -.47), 1.4, 'black', w + 1.2)
    elif t == 'desk':
        col = c or 'wood'; B('top', (0, 1.35, 0), (6, .25, 3), col)
        for k, (x, z) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))): B(f'leg{k}', (x * 2.6, 0, z * 1.1), (.4, 1.35, .4), col)
        B('base', (0, 1.6, .55), (2.4, .12, 1.4), 'grey'); B('lid', (0, 1.72, -.3), (2.4, 1.5, .12), 'grey', turn=[yaw, -12, 0]); B('glow', (0, 1.82, -.22), (2.1, 1.25, .05), 'cyan', material='Neon', turn=[yaw, -12, 0]); B('logo', (0, 2.3, -.4), (.5, .5, .05), 'white', material='Neon', turn=[yaw, -12, 0])
    elif t == 'chest':
        col = c or 'brown'; op = v.get('open'); B('box', (0, 0, 0), (4, 2, 2.6), col); B('band', (0, 1.4, -1.36), (4.1, .4, .1), 'yellow'); B('lock', (0, .8, -1.45), (.8, .9, .2), 'yellow')
        keys = lambda m, p: {} if op is None else {'keys': [{'t': round(op - s, 3), 'move': [0, 0, 0], 'turn': [0, 0, 0]}, {'t': round(op - s + .3, 3), 'move': (Q @ np.array(m, float)).tolist(), 'turn': [0, p, 0]}]}
        def lid(n, pos, size, col):          # turns about the hinge at the back
            d = np.array([pos[0], pos[1] + size[1] / 2 - 2, pos[2] - 1.3]); e = rot(0, 105) @ d; B(n, pos, size, col, **keys(e - d, 105))
        lid('lid', (0, 2, 0), (4, 1, 2.6), col); lid('strap', (0, 3, 0), (.6, .15, 2.7), 'yellow')
        if op is not None: B('gold', (0, 2, 0), (3.4, .5, 2), 'yellow', material='Neon', **IN(op))
    elif t == 'podium':
        for n, x, h, col, num in (('a', 0, 3, 'yellow', '1'), ('b', 4, 2, 'light', '2'), ('c', -4, 1.4, 'orange', '3')): B(n, (x, 0, 0), (4, h, 4), c or col); T(f't{n}', num, (x, h / 2 - .55, -2.07), 1.1, 'white')
    elif t == 'screen':
        w, h = v.get('size', [9, 6]); rows = v.get('rows', []); z = h / (max(3, len(rows)) + 1.5)
        for k in (-1, 1): B(f'leg{k + 1}', (k * w * .3, 0, 0), (.6, 1.6, .6), 'dark'); B(f'foot{k + 1}', (k * w * .3, 0, -.6), (1.6, .3, .6), 'dark')
        B('back', (0, 1.6, 0), (w + .8, h + .8, .5), 'black'); B('face', (0, 2, -.3), (w, h, .2), c or 'sky', screen=[w, h])
        for k, (when, words, *q) in enumerate(rows): T(f'r{k}', str(words), (0, 2 + h - (k + 1.25) * z, -.47), z * .75, q[0] if q else 'white', w - .6, **IN(when, take=.15))
    elif t == 'boom':
        z = v.get('size', 1); grow = lambda a0, a1, t1, **k: {'keys': [{'t': 0, 'scale': a0}, {'t': t1, 'scale': a1, **k}]}
        E('core', (0, 0, 0), (3.6 * z,) * 3, 'white', life=.7, shape='Ball', fade=(.15, .25), **grow(.3, 1.2, .14)); E('shell', (0, 0, 0), (5.5 * z,) * 3, 'orange', life=.7, shape='Ball', alpha=.3, fade=(.12, .45), **grow(.25, 1.5, .3))
        for k in range(9): w = 2 * math.pi * k / 9; E(f'smoke{k}', (0, 0, 0), (float(r.uniform(2, 3)) * z,) * 3, 'dark' if k % 2 else 'black', 'SmoothPlastic', .7, .08, shape='Ball', fade=(.3, .32), **grow(.3, 1.25, .6, move=(np.array([math.cos(w) * 4.5, r.uniform(1, 4.5), math.sin(w) * 4.5]) * z).tolist()))
        for k in range(18): d = r.normal(size=3); d[1] = abs(d[1]); d /= np.linalg.norm(d); E(f'shard{k}', (0, 0, 0), (.55 * z,) * 3, 'yellow' if k % 2 else 'orange', life=.7, fade=(.4, .3), keys=[{'t': .55, 'move': (d * float(r.uniform(6, 10)) * z).tolist(), 'turn': r.uniform(-300, 300, 3).tolist()}])
    elif t == 'ring':
        R = v.get('size', 10); n = 28; seg = 2 * math.pi * R / n * 1.05
        for k, p, w in ring(n, 1., R): d = np.array(p); E(f'{k}', d + [0, .2, 0], (seg, .35, .9), c or 'white', life=.6, turn=[w, 0, 0], fade=(.3, .3), keys=[{'t': 0, 'scale': [1 / R, 1, 1]}, {'t': .5, 'move': (d * (R - 1)).tolist(), 'scale': [1, 1, 1]}])
    elif t == 'sparks':
        n = v.get('n', 20); R = v.get('reach', 4)
        for k in range(n):
            d = r.normal(size=3); d[1] = abs(d[1]) * .8; d /= np.linalg.norm(d); m = d * R * float(r.uniform(.6, 1.1)); E(f'{k}', d * .6, (.22, .22, .9), c or ('yellow', 'white', 'orange')[k % 3], life=.55, turn=[math.degrees(math.atan2(-d[0], -d[2])), math.degrees(math.asin(d[1])), 0], fade=(.3, .25), keys=[{'t': .25, 'move': (m * .8).tolist()}, {'t': .55, 'move': (m - [0, R * .35, 0]).tolist()}], **f)
    elif t == 'aura':
        n = v.get('n', 4); who = v['follow']
        for j in range(n):
            for k, p, w in ring(12, v.get('radius', 2.6), 0): E(f'{j}_{k}', np.array(p) + [0, .3, 0], (1.45, .22, .22), c or 'yellow', turn=[w, 0, 0], cycle=(v.get('period', .9), v.get('height', 5.5), j / n), follow=who)
    elif t == 'trail':
        n = v.get('n', 4); who = v['follow']
        for j in range(n):
            for limb, (_, size) in BODY.items(): o.append({'id': f'{i}.{j}{limb}', 'shape': 'Block', 'size': list(size), 'color': c or 'cyan', 'material': 'Neon', 'alpha': round(.45 + .45 * j / n, 3), 'ghost': (who, limb, (j + 1) * v.get('gap', .07)), **IN(s, 'none'), **out})
    elif t == 'beam':
        w, h = v.get('size', [4, 40]); thin = {'keys': [{'t': 0, 'scale': [1, .05, .05]}, {'t': .18, 'scale': 1}]}
        for n, k, col, al in (('core', .35, 'white', .05), ('mid', .65, c or 'yellow', .55), ('outer', 1., c or 'yellow', .8)): E(n, (0, h / 2, 0), (h, w * k, w * k), col, shape='Cylinder', turn=[0, 0, 90], alpha=al, **thin, **f)
        E('pad', (0, .1, 0), (.2, w * 1.6, w * 1.6), c or 'yellow', shape='Cylinder', turn=[0, 0, 90], alpha=.4, **f)
    if t in EFFECTS and len(o) > 60: raise ValueError(f'visual {i}: {len(o)} parts, an effect takes 60 at most. Make "n" smaller')
    return o


def visual(v):
    """A ready made device becomes plain props."""
    if v.get('type') in DEVICES: return device(v)
    i, t = v['id'], v['type']; a = np.array(v.get('at', [0, 0, 0]), float); s = float(v.get('t', 0)); end = v.get('until'); out = {'out': {'t': end}} if end else {}; c = v.get('color', 'yellow'); P = lambda n, **k: {'id': f'{i}.{n}', **out, **k}; at = lambda x=0, y=0, z=0: (a + [x, y, z]).tolist(); IN = lambda x, n='pop', **k: {'in': {'t': round(x, 3), 'anim': n, **k}}
    if t == 'label': return [{**text(i, v['text'], at(), v.get('size', 2.4), c), **IN(s), **out, **({'follow': v['follow']} if 'follow' in v else {})}]
    if t in ('counter', 'countdown'):
        st = v['steps'] if t == 'counter' else [[s + k * v.get('every', 1), str(v.get('n', 3) - k)] for k in range(v.get('n', 3))] + ([[s + v.get('n', 3) * v.get('every', 1), v['last']]] if 'last' in v else []); e = [x[0] for x in st[1:]] + [end]; return [{**text(f'{i}.{k}', str(x[1]), at(), v.get('size', 3), x[2] if len(x) > 2 else c), **IN(x[0], take=.12), **({'out': {'t': q, 'anim': 'none'}} if q else {}), **({'follow': v['follow']} if 'follow' in v else {})} for k, (x, q) in enumerate(zip(st, e))]
    if t == 'arrow': return [P('stem', shape='Block', at=at(0, 2, 0), size=[.8, 2, .8], color=c, material='Neon', idle='bob', **IN(s)), *[P(f'tip{k}', shape='Block', at=at(0, 1.4 - k * .5, 0), size=[2.4 - k * .8, .5, .8], color=c, material='Neon', idle='bob', **IN(s)) for k in range(3)]]
    if t == 'verdict': ok = v.get('ok', True); return [P('box', shape='Block', at=at(), size=[4.4, 4.4, .6], color='lime' if ok else 'red', face='camera', **IN(s)), *[P(f'm{k}', shape='Bar', at=at(0, 2.2 - .3, 0), size=[.7, L, .4], color='white', face='camera', turn=[0, 0, z], shift=q, **IN(s + .05)) for k, (L, z, q) in enumerate(((1.6, 45, (-.95, -.35, .5)), (3.2, -40, (.45, .1, .5))) if ok else ((3.6, 45, (0, 0, .5)), (3.6, -45, (0, 0, .5))))]]
    if t == 'area':
        w, d = v.get('size', [16, 16]); y = .05; o = []
        for k, (x, z, W, D) in enumerate(((0, -d / 2, w, .5), (w / 2, 0, .5, d), (0, d / 2, w, .5), (-w / 2, 0, .5, d))): o.append(P(f'e{k}', shape='Block', at=at(x, y, z), size=[W, .25, D], color=c, material='Neon', **IN(s + k * .1)))
        return o + ([{**text(f'{i}.t', v['text'], at(0, 2, 0), 2.6, 'white'), **IN(s + .4), **out}] if 'text' in v else [])
    if t == 'measure': b = np.array(v['to'], float); d = b - a; L = float(np.linalg.norm(d)); m = (a + b) / 2; y = yaw_to(a, b); return [P('tape', shape='Block', at=(m + [0, .1, 0]).tolist(), size=[.7, .2, L], color=c, material='Neon', turn=[y, 0, 0], **IN(s, take=.3)), *[P(f'end{k}', shape='Block', at=(q + [0, .1, 0]).tolist(), size=[3, .3, .5], color='white', turn=[y, 0, 0], **IN(s + .1 * k)) for k, q in enumerate((a, b))], {**text(f'{i}.t', v.get('text', f'{L:.0f} STUDS'), (m + [0, 1.4, 0]).tolist(), v.get('size', 2.4), 'white'), **IN(s + .25), **out}]
    if t == 'bars': o = []; h = max(x[1] for x in v['bars']); H = v.get('height', 10); [o.extend([P(f'b{k}', shape='Block', at=at(k * 5, 0, 0), size=[3.4, max(.4, H * x / h), 3.4], color=(q[0] if q else ('blue', 'orange', 'lime', 'red', 'purple')[k % 5]), **IN(s + k * v.get('every', .3), 'grow')), {**text(f'{i}.l{k}', str(n), at(k * 5, H * x / h + .5, 0), 1.7, 'white'), **IN(s + k * v.get('every', .3) + .4), **out}]) for k, (n, x, *q) in enumerate(v['bars'])]; return o
    if t == 'tower': n = v.get('n', 6); e = v.get('every', .15); w = v.get('size', 3); return [P(f'b{k}', shape='Block', at=at(0, k * w, 0), size=[w, w, w], color=c if c != 'rainbow' else ('red', 'orange', 'yellow', 'lime', 'cyan', 'purple')[k % 6], **IN(s + k * e, 'drop', height=9, take=.3)) for k in range(n)]
    if t == 'rain': r = np.random.default_rng(v.get('seed', 4)); return [P(f'c{k}', shape=v.get('shape', 'Coin'), at=at(*(r.uniform(-1, 1) * v.get('radius', 6) if q != 1 else r.integers(0, 3) * .5 for q in range(3))), size=[v.get('size', 1.8)] * 3 if v.get('shape', 'Coin') != 'Coin' else [.4, 1.8, 1.8], color=c, turn=[r.uniform(0, 360), 0, 0], **IN(s + k * v.get('every', .05), 'drop', height=22, take=.55)) for k in range(v.get('n', 24))]
    if t == 'burst': r = np.random.default_rng(v.get('seed', 5)); return [{'id': f'{i}.{k}', 'shape': v.get('shape', 'Block'), 'at': at(), 'size': [v.get('size', .8)] * 3, 'color': c, 'in': {'t': s, 'anim': 'none'}, 'out': {'t': s + .55, 'take': .25}, 'keys': [{'t': .5, 'move': (r.normal(size=3) * [1, .6, 1] * v.get('reach', 4) + [0, 2, 0]).tolist(), 'turn': r.uniform(-300, 300, 3).tolist()}]} for k in range(v.get('n', 14))]
    if t == 'health':
        w = 5; f0, f1 = v.get('from', 1), v.get('to', .2); f = {'follow': v['follow']} if 'follow' in v else {}; y = 6.4 if f else 0
        return [P('back', shape='Bar', at=at(0, y, 0), size=[w + .4, .9, .1], color='black', face='camera', **IN(s), **f), P('bar', shape='Bar', at=at(0, y + .15, 0), size=[w, .6, .14], color='lime' if f1 > .35 else 'red', face='camera', shift=(0, 0, .1), drain=[f0, f1, v.get('hit', s + .6), v.get('take', .3)], **IN(s), **f)]
    if t == 'versus': return [P('l', shape='Block', at=at(-9, .05, 0), size=[16, .2, 16], color=v.get('colors', ['blue', 'red'])[0], **IN(s)), P('r', shape='Block', at=at(9, .05, 0), size=[16, .2, 16], color=v.get('colors', ['blue', 'red'])[1], **IN(s + .1)), {**text(f'{i}.vs', 'VS', at(0, 3.5, 0), 4, 'yellow'), **IN(s + .3), **out}, *[{**text(f'{i}.n{k}', n, at((-9, 9)[k], 7.5, 0), 2.4, 'white'), **IN(s + .15 * k), **out} for k, n in enumerate(v.get('names', []))]]
    if t == 'path': o = []; Q = [np.array(q, float) for q in v['points']]; n = 0; [o.append(P(f's{(n := n + 1)}', shape='Block', at=(p + (q - p) * j / m + [0, .08, 0]).tolist(), size=[1, .25, 1.6], color=c, material='Neon', turn=[yaw_to(p, q), 0, 0], **IN(s + n * v.get('every', .06)))) for p, q in zip(Q, Q[1:]) for m in [max(1, int(np.linalg.norm(q - p) // 3))] for j in range(m)]; return o
    raise ValueError(f'visual {i}: there is no type {t}')


VISUALS = ('label', 'counter', 'countdown', 'arrow', 'verdict', 'area', 'measure', 'bars', 'tower', 'rain', 'burst', 'health', 'versus', 'path')
EFFECTS = ('boom', 'ring', 'sparks', 'aura', 'trail', 'beam')
DEVICES = ('ladder', 'bubble', 'door', 'desk', 'chest', 'podium', 'screen') + EFFECTS


# ---------- one scene
class Scene:
    def __init__(s, P):
        s.P = P; W = sm.world([P['map']])
        if P['map'] not in W: raise ValueError(f"there is no map {P['map']}. Maps: {', '.join(sm.KINDS)}")
        s.map = W[P['map']]; m = P.get('at')
        if isinstance(m, str) and m not in s.map.marks: raise ValueError(f"map {P['map']} has no mark {m}. Marks: {', '.join(s.map.marks)}")
        s.org = s.map.at + (s.map.marks[m][0] if isinstance(m, str) else np.array(m or [0, 0, 0], float)); s.fps = P.get('fps', 30); s.n = round(P['length'] * s.fps); V = P.get('visuals', []); K = [(v, crowd(v)) for v in V if v.get('type') == 'crowd']; s.crowds = {v['id']: [d['id'] for d in q[0]] for v, q in K}; s.cast = list(P.get('people', [])) + [d for _, q in K for d in q[0]]; s.acts = list(P.get('actions', [])) + [d for _, q in K for d in q[1]]; s.props = [dict(p) for p in P.get('props', [])] + [q for v in V if v.get('type') != 'crowd' for q in visual(v)]; E = [sm.extents(p) for p in s.map.parts if p['alpha'] < .9]; s.lo, s.hi = np.array([e[0] for e in E]), np.array([e[1] for e in E]); s.names = [p['name'] for p in s.map.parts if p['alpha'] < .9]; s.solid = np.array([p['solid'] for p in s.map.parts if p['alpha'] < .9]); s.events = {'start': 0., **{v['id'] + '.in': v.get('t', 0) for v, _ in K}, **{v['id'] + '.open': v['open'] for v in V if v.get('type') == 'chest' and 'open' in v}}; s.track = []; s.play()

    def play(s):
        s.real = []; people = {d['id']: Person(d, s.org) for d in s.cast}; todo = [dict(a) for a in s.acts]; s.people = people
        def where(q): return people[q].at.copy() if isinstance(q, str) and q in people else s.org + np.array(q, float)
        ids = {p['id'] for p in s.props}
        for p in s.props:
            f = p.get('follow', p.get('ghost', [None])[0])
            if f is not None and f not in people: raise ValueError(f"prop {p['id']} follows {f}, but there is no such person")
        for f in range(s.n + 1):
            for sub in range(SUB if f else 1):
                t = (f - 1 + (sub + 1) / SUB) / s.fps if f else 0.
                for a in todo[:]:
                    t0 = s.when(a)
                    if t0 is None or t + 1e-6 < t0: continue
                    if a['who'] not in people: raise ValueError(f"action {a['do']}: there is no person {a['who']}")
                    if a['do'] not in DOES and not (people[a['who']].mix and anims.known(a['do'])): raise ValueError(f"there is no action {a['do']}" + (' for a noob: it is an emote, only a real avatar ("user") can do it' if anims.known(a['do']) else f". Actions: {', '.join(DOES)}. Emotes of a real avatar: {', '.join(anims.EMOTES)}"))
                    people[a['who']].start(a, t, where); s.events.setdefault(a.get('id', f"{a['who']}.{a['do']}"), round(t, 3)); todo.remove(a)
                if f:
                    for p in people.values(): [s.events.setdefault(e, round(t, 3)) for e in p.step(1 / s.fps / SUB, t, where)]
            s.real.append({k: (p.at + [0, -1.15 * p.d.get('scale', 1) if p.do == 'sit' and not p.go else 0, 0], rot(p.yaw + p.spin), p.now) for k, p in people.items() if p.mix}); s.track.append({k: (p.at.copy(), p.yaw, p.parts(f / s.fps), p.speed, p.bits is not None) for k, p in people.items()})
        for p in s.props: a = s.when(p.get('in', {'t': 0})); s.events.setdefault(p['id'] + '.in', a); b = s.when(p['out']) if 'out' in p else None; p['_t'] = (a, b)
        s.missing = [a.get('after') for a in todo if 'after' in a and s.when(a) is None and not a.get('soft')] + [p['in']['after'] for p in s.props if p['_t'][0] is None]; s.late = [a for a in todo if s.when(a) is not None and not a.get('soft')]

    def when(s, a):
        if 'after' in a: b = s.events.get(a['after']); return None if b is None else b + a.get('delay', 0)
        return a.get('t', 0)

    # ----- cameras
    def subject(s, w, f):
        if isinstance(w, str):
            if w in s.track[f]: T = s.track[f][w]; q = 1.17 * s.people[w].d.get('scale', 1) if s.people[w].mix else 1; return T[0] + [0, 2.6 * q, 0], 5.2 * q, T[1]
            q = next((p for p in s.props if p['id'] == w), None)
            if not q: raise ValueError(f'a camera looks at {w}, but there is no such person or prop')
            r = prop_at({**q, 'in': {'t': 0, 'anim': 'none'}, 'idle': ''}, max(0, f / s.fps - (q['_t'][0] or 0)), 0, None, s.org, lambda i: s.track[f][i][0], None); return r[0], float(max(r[2])), 0
        return s.org + np.array(w, float), 2., 0

    def view(s, c, f, turn=0.):
        """(eye, look, fov, roll) of a camera at a frame."""
        t = f / s.fps; a, b = c.get('from', 0), c.get('to', s.P['length']); fov = c.get('fov', 50); u = (min(1, max(0, (t - a - c.get('wait', 0)) / c.get('take', .45))) if c.get('ease') == 'linear' else smooth((t - a - c.get('wait', 0)) / c.get('take', .45))); mix = lambda v: pair(v)[0] + (pair(v)[1] - pair(v)[0]) * u; shake = np.zeros(3)
        if c.get('snap'): u = 1 - (1 - min(1, max(0, (t - a - c.get('wait', 0)) / c.get('take', .45)))) ** 3          # off at once, soft landing
        for h in c.get('shake', []):
            if 0 <= t - h < .35: k = (1 - (t - h) / .35) ** 2 * .35; shake = shake + k * np.array([math.sin(t * 91), math.sin(t * 113 + 1), 0])
        def person(w):
            if w not in s.track[0]: raise ValueError(f'a camera follows {w}, but there is no such person')
            return w
        if 'chase' in c:                       # the game's own camera: behind a person, a little late
            h = c['chase']; w = person(h['who']); fs = range(max(0, f - int(h.get('lag', .2) * s.fps)), f + 1); p = np.mean([s.track[g][w][0] for g in fs], 0); ys = range(max(0, f - int(max(.6, 3 * h.get('lag', .2)) * s.fps)), f + 1); Y = rot(math.degrees(float(np.average(np.unwrap([math.radians(s.track[g][w][1]) for g in ys]), weights=np.minimum(np.arange(1, len(ys) + 1), np.arange(len(ys), 0, -1))))) + h.get('orbit', 0) * smooth((t - a) / max(.01, b - a))); side = h.get('side', 0)
            return p + Y @ [side, h.get('up', 6.5), h.get('back', 13)] + shake, p + Y @ [side, 3.2, -4] + shake, mix(c.get('fov', 70)), mix(c.get('roll', 0))
        if 'eyes' in c:                        # first person: from the head, the way the head looks
            w = person(c['eyes']['who']); fs = range(max(0, f - int(c['eyes'].get('lag', .1) * s.fps)), f + 1); H = [s.track[g][w][2]['Head'] or (s.track[g][w][0] + [0, 4.5, 0], rot(s.track[g][w][1])) for g in fs]; p = np.mean([q[0] for q in H], 0); d = np.mean([-q[1][:, 2] for q in H], 0); d = d / np.linalg.norm(d)
            return p + d * .3 + shake, p + d * 10 + shake, mix(c.get('fov', 70)), mix(c.get('roll', 0))
        if 'keys' in c:
            K = c['keys']; i = max(0, sum(k['t'] <= t for k in K) - 1); A, B = K[i], K[min(i + 1, len(K) - 1)]; e = smooth((t - A['t']) / max(.01, B['t'] - A['t'])); g = lambda n, d=None: np.array(A.get(n, d), float) + (np.array(B.get(n, A.get(n, d)), float) - np.array(A.get(n, d), float)) * e; return s.org + g('pos') + shake, s.org + g('look') + shake, float(g('fov', fov)), float(g('roll', 0))
        if 'pos' in c: return s.org + np.array(c['pos'], float) + shake, (s.subject(c['look'], f)[0] if isinstance(c['look'], str) else s.org + np.array(c['look'], float)) + shake, mix(fov), mix(c.get('roll', 0))
        F = c['frame']; who = F.get('who', list(s.track[0])[:1]); who = who if isinstance(who, list) and not all(isinstance(x, (int, float)) for x in who) else [who]; who = [m for w in who for m in (s.crowds.get(w, [w]) if isinstance(w, str) else [w])]; lag = F.get('lag', .12); fs = range(max(0, f - int(lag * s.fps)), min(s.n, f + int(lag * s.fps)) + 1); S = [np.mean([s.subject(w, g)[0] for g in fs], 0) for w in who]; S = [np.array([q[0], s.org[1] + 2.6, q[2]]) for q in S] if F.get('flat') else S; h = [s.subject(w, f)[1] for w in who]; up = F.get('head', 0); S = [q + [0, up / 2, 0] for q in S]; h = [q + up for q in h]; mid = (np.min(S, 0) + np.max(S, 0)) / 2
        z = [SIZES[x] if isinstance(x, str) else x for x in pair(F.get('size', 'full'))]; H = z[0] + (z[1] - z[0]) * u; tag = [isinstance(w, str) and any(q.get('follow') == w and q.get('shape') == 'Text' for q in s.props) and (len(who) > 1 or z[0] >= 13) for w in who]; S = [q + [0, 1.3 * g, 0] for q, g in zip(S, tag)]; h = [q + 2.8 * g for q, g in zip(h, tag)]; mid = (np.min(S, 0) + np.max(S, 0)) / 2; tan = math.tan(math.radians(mix(fov)) / 2)
        if len(who) == 1 and isinstance(who[0], str) and who[0] in s.track[0] and (c.get('snap') or H < 7): mid = mid + [0, float(np.interp(H, [3.6, 6.2, 7.5], [1.35, .7, 0])) if c.get('snap') else 1.35 if H < 4.5 else .7, 0]
        base = 0 if F.get('around') == 'map' else s.track[max(0, round(a * s.fps))][who[0]][1] if isinstance(who[0], str) and who[0] in s.track[0] else 0; an = math.radians(base + 180 + mix(F.get('angle', 25)) + turn); el = math.radians(mix(F.get('height', 8)))
        d = H / 2 / tan; way = np.array([math.sin(an) * math.cos(el), math.sin(el), math.cos(an) * math.cos(el)]); look = mid - [0, H * F.get('low', .04), 0]
        if len(who) > 1:                       # two subjects: the nearest distance that keeps both inside the tall picture
            ok = lambda x: all(inside(mid + x * way, look, mix(fov), q, g / 2, .86) for q, g in zip(S, h)); lo, hi = d, d
            while not ok(hi) and hi < d * 40: lo, hi = hi, hi * 1.5
            for _ in range(24 if hi > d else 0): m = (lo + hi) / 2; lo, hi = (lo, m) if ok(m) else (m, hi)
            d = hi
        if c.get('drift'): t1 = a + c.get('wait', 0) + c.get('take', .45); d *= 1 - c['drift'] * min(1, max(0, (t - t1) / max(.01, b - t1)))
        if c.get('hand'): shake = shake + c['hand'] * H * np.array([math.sin(t * 5.3) + .5 * math.sin(t * 11.7 + 2), math.sin(t * 4.1 + 1) + .5 * math.sin(t * 9.3), 0]) / 1.5
        return mid + d * way + shake, look + shake, mix(fov), mix(c.get('roll', 0))

    def blocked(s, eye, look, near=1.6):
        """Name of the map part between the camera and what it films, or None."""
        d = look - eye; L = np.linalg.norm(d); d = d / L
        with np.errstate(divide='ignore', invalid='ignore'): a, b = (s.lo - eye) / d, (s.hi - eye) / d
        t0 = np.nanmax(np.minimum(a, b), 1); t1 = np.nanmin(np.maximum(a, b), 1); h = np.where((t1 > np.maximum(t0, 0)) & (t0 < L - near) & (t1 > .05))[0]; return s.names[h[np.argmin(t0[h])]] if len(h) else None

    def shots(s, c):
        """The camera of every frame. A framed camera that looks through a wall is turned to the nearest free side."""
        a, b = round(c.get('from', 0) * s.fps), round(c.get('to', s.P['length']) * s.fps); fr = range(max(0, a), min(s.n, b)); turn = 0; note = None
        if 'frame' in c:
            for k in sorted(range(-170, 180, 10), key=abs):
                if not any(s.blocked(*s.view(c, f, k)[:2]) for f in list(fr)[::max(1, len(fr) // 8)]): turn = k; break
            else: note = ('FAIL', f"camera {c['name']}", 'finds no free view on its subject. Raise "height" or make "size" smaller')
            if turn: note = ('WARN', f"camera {c['name']}", f'was turned by {turn} degrees, because a wall stood in the way')
        elif 'eyes' not in c:
            hit = next((h for f in fr for h in [s.blocked(*s.view(c, f)[:2])] if h), None); note = ('WARN', f"camera {c['name']}", f'looks through {hit}') if hit else None
        return [s.view(c, f, turn) for f in fr], fr, note

    def hidden(s, c): return c.get('eyes', {}).get('who')          # whose own parts this camera must not see

    def frame(s, f, cam=None, hide=None):
        """Everything that moves, at a frame: name -> (position, turn, size, transparency)."""
        o = {}; t = f / s.fps
        for k, (at, yaw, parts, sp, dead) in s.track[f].items():
            z = s.people[k].d.get('scale', 1)
            for n, q in parts.items(): o[f'{k}/{n}'] = None if q is None or k == hide else (q[0], q[1], np.array(BODY[n][1], float) * z, 0)
        for d in s.props:
            r = None if d['_t'][0] is None else prop_at(d, t, *d['_t'], s.org, lambda i: s.track[f][i][0], cam)
            if hide and d.get('follow') == hide: r = None                  # what that person wears or carries would fill a first person view
            if r and 'shift' in d: r = (r[0] + face(cam, r[0]) @ np.array(d['shift'], float) * (r[2][1] / d['size'][1] if d.get('group') else 1), *r[1:])
            if r and 'ghost' in d:
                who, n, lag = d['ghost']; past = s.track[max(0, f - round(lag * s.fps))][who]; q = past[2][n]
                r = None if q is None or who == hide or np.linalg.norm(past[0] - s.track[f][who][0]) < .6 else (q[0], q[1], np.array(BODY[n][1], float) * s.people[who].d.get('scale', 1), r[3])
            if r and 'drain' in d: a, b, h, k = d['drain']; q = a + (b - a) * smooth((t - h) / k); w = r[2][0]; r = (r[0] - r[1][:, 0] * w * (1 - q) / 2, r[1], r[2] * [max(.01, q), 1, 1], r[3])
            o[d['id']] = r
        return o


def face(cam, p): v = np.array(cam) - p if cam is not None else np.array([0, 0, 1.]); return rot(math.degrees(math.atan2(v[0], v[2])), -math.degrees(math.atan2(v[1], math.hypot(v[0], v[2]))))


def project(eye, look, fov, p, roll=0.):
    """Where a point lands in the 9:16 picture: x and y from -1 to 1, and how far away it is."""
    q = look_at(eye, look, roll).T @ (np.array(p) - eye); k = math.tan(math.radians(fov) / 2); return (q[0] / -q[2] / k * 16 / 9, q[1] / -q[2] / k, -q[2]) if q[2] < -.1 else (9., 9., -1.)


def inside(eye, look, fov, p, r, edge=1.): x, y, z = project(eye, look, fov, p); w = r / max(z, .1) / math.tan(math.radians(fov) / 2); return z > 0 and abs(x) + w * .7 * 16 / 9 <= edge and abs(y) + w <= edge


def look_at(eye, look, roll=0.): z = eye - look; z = z / np.linalg.norm(z); x = np.cross([0, 1, 0], z); x = x / max(1e-9, np.linalg.norm(x)); return np.stack([x, np.cross(z, x), z], 1) @ rot(0, 0, roll)


def screens(S, cameras):
    """Where the face of every screen is in every frame of every camera: top left, top right, bottom right, bottom left, in shares of the picture."""
    o = {}
    for d in S.props:
        if 'screen' not in d or d['_t'][0] is None: continue
        w, h = d['screen']; R = rot(*d['turn']); m = S.org + np.array(d['at'], float) + [0, h / 2, 0]; Q = [m + R @ [x * w / 2, y * h / 2, -d['size'][2] / 2] for x, y in ((1, 1), (-1, 1), (-1, -1), (1, -1))]; key = d['id'].rsplit('.', 1)[0]
        for c in cameras:
            V, fr, _ = S.shots(c); L = []
            for f, (eye, look, fov, roll) in zip(fr, V):
                q = [project(eye, look, fov, p, roll) for p in Q]; t = f / S.fps; there = t >= d['_t'][0] and (d['_t'][1] is None or t < d['_t'][1])
                L.append([[round(float(x + 1) / 2, 4), round(float(1 - y) / 2, 4)] for x, y, z in q] if there and all(z > 0 for _, _, z in q) else None)
            o.setdefault(key, {})[c['name']] = L
    return o


def load(p): P = json.load(open(p, encoding='utf-8')); P.setdefault('name', os.path.splitext(os.path.basename(p))[0]); return P


def check(P):
    """Everything that can be known before Studio opens."""
    o = []; add = lambda *a: o.append(a)
    for k in ('map', 'length', 'cameras'):
        if not P.get(k): add('FAIL', 'plan', f'needs "{k}"')
    if o: return o, None
    ids = [d['id'] for d in P.get('people', []) + P.get('props', []) + P.get('visuals', [])]
    for i in {i for i in ids if ids.count(i) > 1}: add('FAIL', i, 'is used twice as an id')
    if P.get('mood', 'day') not in MOODS: add('FAIL', 'mood', f"there is no mood {P['mood']}. Moods: {', '.join(MOODS)}")
    for who, q in [(d.get('id'), d.get('pose')) for d in P.get('people', []) + P.get('actions', [])] + [(d.get('who'), d.get('do')) for d in P.get('actions', [])]:
        live = any(d['id'] == who and 'user' in d and d.get('rig', 'R15') == 'R15' for d in P.get('people', [])); known = anims.known(q) if q else 0
        if q is not None and q not in DOES and not (live and known): add('FAIL', str(who or 'action'), f"{q} is an emote: only a real avatar (\"user\") can do it" if known else f"there is no pose {q}. Actions: {', '.join(DOES)}. Emotes of a real avatar: {', '.join([*anims.EMOTES, 'nope'])}")
    try: S = Scene(P)
    except (ValueError, KeyError, TypeError) as e: return o + [('FAIL', 'plan', f'missing field {e}' if isinstance(e, KeyError) else str(e))], None
    for m in S.missing: add('FAIL', 'plan', f'something waits for "{m}", which never happens. Events: {", ".join(S.events)}')
    for a in S.late: add('WARN', f"{a['who']} {a['do']}", 'starts after the scene has ended')
    for k in S.people:
        bad = set(); air = 0; y1 = None
        for f in range(0, S.n + 1, 2):
            at, _, limbs, _, dead = S.track[f][k]
            if dead: break
            if limbs['Torso'] is None: continue
            c = at + [0, 2.7, 0]; h = np.where((np.minimum(S.hi, c + [.8, 2., .5]) - np.maximum(S.lo, c - [.8, 2., .5]) > .1).all(1) & S.solid)[0]; bad |= {S.names[i] for i in h}
            under = (S.lo[:, 0] <= at[0] + 1) & (S.hi[:, 0] >= at[0] - 1) & (S.lo[:, 2] <= at[2] + 1) & (S.hi[:, 2] >= at[2] - 1) & (S.hi[:, 1] <= at[1] + .7) & (S.hi[:, 1] >= at[1] - .8); air += not under.any() and y1 is not None and abs(at[1] - y1) < .02; y1 = at[1]  # a jump moves up or down, hanging in the air does not
        if bad: add('FAIL', k, 'goes through ' + ', '.join(sorted(bad)))
        if air > S.fps * .45: add('WARN', k, f'has no ground under the feet for {air * 2 / S.fps:.1f} s')
    for c in P['cameras']:
        if 'name' not in c: add('FAIL', 'camera', 'needs a name'); continue
        if not any(q in c for q in ('frame', 'pos', 'keys', 'chase', 'eyes')): add('FAIL', f"camera {c['name']}", 'needs "frame", "pos", "keys", "chase" or "eyes"'); continue
        try: V, fr, note = S.shots(c)
        except (ValueError, KeyError) as e: add('FAIL', f"camera {c['name']}", str(e)); continue
        if note: add(*note)
        if not V: add('FAIL', f"camera {c['name']}", 'films no frame: check "from" and "to"'); continue
        if not 20 <= V[0][2] <= 100: add('FAIL', f"camera {c['name']}", 'the field of view must be 20 to 100')
        e = np.array([v[0] for v in V]); inside = ((e[:, None] > S.lo + .02) & (e[:, None] < S.hi - .02)).all(2).any(1)
        if inside.any(): add('FAIL', f"camera {c['name']}", f'is inside a part at {fr[int(np.argmax(inside))] / S.fps:.1f} s')
        if len(e) > 3: v = np.linalg.norm(np.diff(e, axis=0), axis=1) * S.fps; j = np.abs(np.diff(v)).max(); j > 60 and not c.get('shake') and not c.get('snap') and add('WARN', f"camera {c['name']}", 'jerks: spread the move over more time')
        moving = any(d[3] > .5 for f in list(fr)[:: 3] for d in S.track[f].values()) or any(p['_t'][0] is not None and fr[0] / S.fps - .3 <= p['_t'][0] <= fr[-1] / S.fps for p in S.props) or any(fr[0] / S.fps <= t <= fr[-1] / S.fps for n, t in S.events.items() if n != 'start') or np.ptp(e, 0).max() > .3
        for d in S.props:
            if d.get('shape') != 'Text' or d['_t'][0] is None: continue
            cut = big = 0
            for j in range(0, len(V), 3):
                q = prop_at(d, fr[j] / S.fps, *d['_t'], S.org, lambda i: S.track[fr[j]][i][0], V[j][0])
                if not q: continue
                x, y, z = project(*V[j][:3], q[0]); k = math.tan(math.radians(V[j][2]) / 2) * max(z, .1); w, h = q[2][0] / 2 / k * 16 / 9, q[2][1] / 2 / k; seen = z > 0 and abs(x) - w < 1 and abs(y) - h < 1; cut += seen and (abs(x) + w > 1 or abs(y) + h > 1); big += seen and h > .16
            if cut > 2: add('WARN', f"camera {c['name']}", f'cuts off the text "{d["text"]}" at the edge')
            if big > 2: add('WARN', f"camera {c['name']}", f'the text "{d["text"]}" is very big in the picture')
        if not moving: add('WARN', f"camera {c['name']}", 'nothing moves in this shot')
    return o, S
