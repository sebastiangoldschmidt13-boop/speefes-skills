"""Work out a Roblox scene frame by frame: where every body part, prop and camera is. Studio only has to draw it.

A plan is a JSON file; every field is in references/scene-plan.md. Seconds and studs. Coordinates count from the
mark named in "at" (or from the middle of the map). yaw 0 looks to -z, 90 to -x, 180 to +z, -90 to +x.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, math, os
import numpy as np
import stud_maps as sm
from stud_maps import C, rot

G = 196.2; WALK = 16.0; JUMP = 53.15; SUB = 4          # Roblox defaults: gravity, walk speed, speed of a 7.2 stud jump
SIZES = dict(close=3.6, medium=6.2, full=13., wide=22., huge=44.)
FONT = 'FredokaOne'
BODY = dict(Head=((0, 4.5, 0), (2, 1, 1)), Torso=((0, 3, 0), (2, 2, 1)), RArm=((1.5, 3, 0), (1, 2, 1)), LArm=((-1.5, 3, 0), (1, 2, 1)), RLeg=((.5, 1, 0), (1, 2, 1)), LLeg=((-.5, 1, 0), (1, 2, 1)))
JOINT = dict(Head=(0, 4, 0), RArm=(1.5, 3.5, 0), LArm=(-1.5, 3.5, 0), RLeg=(.5, 2, 0), LLeg=(-.5, 2, 0))
STILL = dict(RArm=(0, 0), LArm=(0, 0), RLeg=(0, 0), LLeg=(0, 0), Head=(0, 0), lean=0., drop=0.)
DOES = ('walk', 'jump', 'wave', 'point', 'cheer', 'dance', 'sit', 'hold', 'idle', 'punch', 'oof', 'turn', 'look', 'sleep', 'think', 'type', 'talk', 'present')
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
    return p


class Person:
    def __init__(s, d, org):
        s.id = d['id']; s.d = d; s.org = org; s.at = org + np.array(d.get('at', [0, 0, 0]), float); s.yaw = s.want = d.get('yaw', 0); s.do, s.since, s.arg = d.get('pose', 'idle'), 0., None; s.go = None; s.vy = None; s.y0 = s.at[1]; s.head = 0.; s.look = None; s.p = {k: np.array(v, float) for k, v in STILL.items()}; s.bits = None; s.speed = 0.

    def start(s, a, t, where):
        do = a['do']; s.look = None if do == 'walk' else s.look
        if do == 'walk': s.go = (where(a['to']), a.get('speed', WALK), a.get('id', f'{s.id}.walk')); s.do = a.get('pose', 'hold' if s.do == 'hold' else 'idle'); return
        if do == 'jump': s.vy = JUMP * a.get('power', 1); s.y0 = s.at[1]; s.land = s.org[1] + a['up'] if 'up' in a else s.y0; return
        if do == 'turn': s.want = a['yaw'] if 'yaw' in a else yaw_to(s.at, where(a['to'])); return
        if do == 'look': s.look = a['to']; return
        if do == 'oof':
            r = np.random.default_rng(len(s.id) * 7 + 3); s.bits = {k: [None, None, r.uniform(-1, 1, 3) * [9, 0, 9] + [0, r.uniform(8, 22), 0], r.uniform(-260, 260, 3)] for k in BODY}; s.t_oof = t; return
        s.do, s.since, s.arg = do, 0., a.get('pitch'); s.want = yaw_to(s.at, where(a['to'])) if 'to' in a else s.want

    def step(s, dt, t, where):
        ev = []; s.since += dt; v = 0.
        if s.go:
            q, sp, n = s.go; d = (q - s.at) * [1, 0, 1]; L = np.linalg.norm(d)
            if L > .02: s.want = yaw_to(s.at, q)
            m = min(L, sp * dt); f = m / L if L > 1e-6 else 1; s.at = s.at + d * f
            if s.vy is None: s.at[1] += (q[1] - s.at[1]) * f
            v = sp; s.y0 = s.at[1]
            if L <= sp * dt + 1e-6: s.go = None; ev.append(n + '.arrive')
        s.speed = v
        if s.vy is not None:
            s.at[1] += s.vy * dt - G * dt * dt / 2; s.vy -= G * dt
            if s.vy < 0 and s.at[1] <= s.land: s.at[1] = s.y0 = s.land; s.vy = None; ev.append(s.id + '.land')
        s.yaw += wrap(s.want - s.yaw) * (1 - math.exp(-dt * 14)); h = 0.
        if s.look is not None: h = wrap(yaw_to(s.at, where(s.look)) - s.yaw); s.want += (h - math.copysign(60, h)) * dt * 6 if abs(h) > 60 else 0; h = max(-70, min(70, h))
        s.head += (h - s.head) * (1 - math.exp(-dt * 12)); P = pose('jump' if s.vy is not None else s.do, t, s.since, v, s.arg); k = 1 - math.exp(-dt * 22)
        for n in s.p: s.p[n] = s.p[n] + (np.array(P[n], float) - s.p[n]) * k
        if s.bits:
            for n, b in s.bits.items():
                if b[0] is None: b[0], b[1] = s.limb(n)
                b[2][1] -= G * .55 * dt; b[0] = b[0] + b[2] * dt; b[1] = rot(*(b[3] * dt)) @ b[1]; lo = s.y0 + .5
                if b[0][1] < lo: b[0][1] = lo; b[2] = b[2] * [.6, -.35, .6]; b[3] = b[3] * .5
        return ev

    def root(s): return rot(s.yaw) @ (rot(0, 90) if s.do == 'sleep' else rot(0, float(s.p['lean'])))

    def limb(s, n):
        R = s.root(); k = s.d.get('scale', 1); base = s.at + [0, float(s.p['drop']) * k + (.5 * k if s.do == 'sleep' else 0), 0]; c = np.array(BODY[n][0], float)
        if n == 'Torso': return base + R @ c * k, R
        j = np.array(JOINT[n], float); a, b = s.p[n]; side = 1 if n[0] == 'R' else -1; Q = rot(s.head + (b if n == 'Head' else 0), -a) if n == 'Head' else rot(0, a, side * b); return base + R @ (j + Q @ (c - j)) * k, R @ Q

    def parts(s): return {n: (s.bits[n][0], s.bits[n][1]) if s.bits and s.bits[n][0] is not None else s.limb(n) for n in BODY}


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


def visual(v):
    """A ready made device becomes plain props."""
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


# ---------- one scene
class Scene:
    def __init__(s, P):
        s.P = P; W = sm.world([P['map']])
        if P['map'] not in W: raise ValueError(f"there is no map {P['map']}. Maps: {', '.join(sm.KINDS)}")
        s.map = W[P['map']]; m = P.get('at')
        if isinstance(m, str) and m not in s.map.marks: raise ValueError(f"map {P['map']} has no mark {m}. Marks: {', '.join(s.map.marks)}")
        s.org = s.map.at + (s.map.marks[m][0] if isinstance(m, str) else np.array(m or [0, 0, 0], float)); s.fps = P.get('fps', 30); s.n = round(P['length'] * s.fps); s.props = [dict(p) for p in P.get('props', [])] + [q for v in P.get('visuals', []) for q in visual(v)]; E = [sm.extents(p) for p in s.map.parts if p['alpha'] < .9]; s.lo, s.hi = np.array([e[0] for e in E]), np.array([e[1] for e in E]); s.names = [p['name'] for p in s.map.parts if p['alpha'] < .9]; s.solid = np.array([p['solid'] for p in s.map.parts if p['alpha'] < .9]); s.events = {'start': 0.}; s.track = []; s.play()

    def play(s):
        people = {d['id']: Person(d, s.org) for d in s.P.get('people', [])}; todo = [dict(a) for a in s.P.get('actions', [])]; s.people = people
        def where(q): return people[q].at.copy() if isinstance(q, str) and q in people else s.org + np.array(q, float)
        ids = {p['id'] for p in s.props}
        for p in s.props:
            f = p.get('follow')
            if f is not None and f not in people: raise ValueError(f"prop {p['id']} follows {f}, but there is no such person")
        for f in range(s.n + 1):
            for sub in range(SUB if f else 1):
                t = (f - 1 + (sub + 1) / SUB) / s.fps if f else 0.
                for a in todo[:]:
                    t0 = s.when(a)
                    if t0 is None or t + 1e-6 < t0: continue
                    if a['who'] not in people: raise ValueError(f"action {a['do']}: there is no person {a['who']}")
                    if a['do'] not in DOES: raise ValueError(f"there is no action {a['do']}. Actions: {', '.join(DOES)}")
                    people[a['who']].start(a, t, where); s.events.setdefault(a.get('id', f"{a['who']}.{a['do']}"), round(t, 3)); todo.remove(a)
                if f:
                    for p in people.values(): [s.events.setdefault(e, round(t, 3)) for e in p.step(1 / s.fps / SUB, t, where)]
            s.track.append({k: (p.at.copy(), p.yaw, p.parts(), p.speed, p.bits is not None) for k, p in people.items()})
        for p in s.props: a = s.when(p.get('in', {'t': 0})); s.events.setdefault(p['id'] + '.in', a); b = s.when(p['out']) if 'out' in p else None; p['_t'] = (a, b)
        s.missing = [a.get('after') for a in todo if 'after' in a and s.when(a) is None] + [p['in']['after'] for p in s.props if p['_t'][0] is None]; s.late = [a for a in todo if s.when(a) is not None]

    def when(s, a):
        if 'after' in a: b = s.events.get(a['after']); return None if b is None else b + a.get('delay', 0)
        return a.get('t', 0)

    # ----- cameras
    def subject(s, w, f):
        if isinstance(w, str):
            if w in s.track[f]: T = s.track[f][w]; return T[0] + [0, 2.6, 0], 5.2, T[1]
            q = next((p for p in s.props if p['id'] == w), None)
            if not q: raise ValueError(f'a camera looks at {w}, but there is no such person or prop')
            r = prop_at({**q, 'in': {'t': 0, 'anim': 'none'}, 'idle': ''}, max(0, f / s.fps - (q['_t'][0] or 0)), 0, None, s.org, lambda i: s.track[f][i][0], None); return r[0], float(max(r[2])), 0
        return s.org + np.array(w, float), 2., 0

    def view(s, c, f, turn=0.):
        """(eye, look, fov, roll) of a camera at a frame."""
        t = f / s.fps; a, b = c.get('from', 0), c.get('to', s.P['length']); fov = c.get('fov', 50); u = (min(1, max(0, (t - a - c.get('wait', 0)) / c.get('take', .45))) if c.get('ease') == 'linear' else smooth((t - a - c.get('wait', 0)) / c.get('take', .45))); mix = lambda v: pair(v)[0] + (pair(v)[1] - pair(v)[0]) * u; shake = np.zeros(3)
        for h in c.get('shake', []):
            if 0 <= t - h < .35: k = (1 - (t - h) / .35) ** 2 * .35; shake = shake + k * np.array([math.sin(t * 91), math.sin(t * 113 + 1), 0])
        if 'keys' in c:
            K = c['keys']; i = max(0, sum(k['t'] <= t for k in K) - 1); A, B = K[i], K[min(i + 1, len(K) - 1)]; e = smooth((t - A['t']) / max(.01, B['t'] - A['t'])); g = lambda n, d=None: np.array(A.get(n, d), float) + (np.array(B.get(n, A.get(n, d)), float) - np.array(A.get(n, d), float)) * e; return s.org + g('pos') + shake, s.org + g('look') + shake, float(g('fov', fov)), float(g('roll', 0))
        if 'pos' in c: return s.org + np.array(c['pos'], float) + shake, (s.subject(c['look'], f)[0] if isinstance(c['look'], str) else s.org + np.array(c['look'], float)) + shake, mix(fov), mix(c.get('roll', 0))
        F = c['frame']; who = F.get('who', list(s.track[0])[:1]); who = who if isinstance(who, list) and not all(isinstance(x, (int, float)) for x in who) else [who]; lag = F.get('lag', .12); fs = range(max(0, f - int(lag * s.fps)), min(s.n, f + int(lag * s.fps)) + 1); S = [np.mean([s.subject(w, g)[0] for g in fs], 0) for w in who]; S = [np.array([q[0], s.org[1] + 2.6, q[2]]) for q in S] if F.get('flat') else S; h = [s.subject(w, f)[1] for w in who]; up = F.get('head', 0); S = [q + [0, up / 2, 0] for q in S]; h = [q + up for q in h]; mid = (np.min(S, 0) + np.max(S, 0)) / 2
        z = [SIZES[x] if isinstance(x, str) else x for x in pair(F.get('size', 'full'))]; H = z[0] + (z[1] - z[0]) * u; tag = [isinstance(w, str) and any(q.get('follow') == w and q.get('shape') == 'Text' for q in s.props) and (len(who) > 1 or z[0] >= 13) for w in who]; S = [q + [0, 1.3 * g, 0] for q, g in zip(S, tag)]; h = [q + 2.8 * g for q, g in zip(h, tag)]; mid = (np.min(S, 0) + np.max(S, 0)) / 2; tan = math.tan(math.radians(mix(fov)) / 2)
        if len(who) == 1 and isinstance(who[0], str) and who[0] in s.track[0] and H < 7: mid = mid + [0, 1.35 if H < 4.5 else .7, 0]
        base = 0 if F.get('around') == 'map' else s.track[max(0, round(a * s.fps))][who[0]][1] if isinstance(who[0], str) and who[0] in s.track[0] else 0; an = math.radians(base + 180 + mix(F.get('angle', 25)) + turn); el = math.radians(mix(F.get('height', 8)))
        d = H / 2 / tan; way = np.array([math.sin(an) * math.cos(el), math.sin(el), math.cos(an) * math.cos(el)]); look = mid - [0, H * F.get('low', .04), 0]
        if len(who) > 1:                       # two subjects: the nearest distance that keeps both inside the tall picture
            ok = lambda x: all(inside(mid + x * way, look, mix(fov), q, g / 2, .86) for q, g in zip(S, h)); lo, hi = d, d
            while not ok(hi) and hi < d * 40: lo, hi = hi, hi * 1.5
            for _ in range(24 if hi > d else 0): m = (lo + hi) / 2; lo, hi = (lo, m) if ok(m) else (m, hi)
            d = hi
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
        else:
            hit = next((h for f in fr for h in [s.blocked(*s.view(c, f)[:2])] if h), None); note = ('WARN', f"camera {c['name']}", f'looks through {hit}') if hit else None
        return [s.view(c, f, turn) for f in fr], fr, note

    def frame(s, f, cam=None):
        """Everything that moves, at a frame: name -> (position, turn, size, transparency)."""
        o = {}; t = f / s.fps
        for k, (at, yaw, parts, sp, dead) in s.track[f].items():
            z = s.people[k].d.get('scale', 1)
            for n, (p, R) in parts.items(): o[f'{k}/{n}'] = (p, R, np.array(BODY[n][1], float) * z, 0)
        for d in s.props:
            r = None if d['_t'][0] is None else prop_at(d, t, *d['_t'], s.org, lambda i: s.track[f][i][0], cam)
            if r and 'shift' in d: r = (r[0] + face(cam, r[0]) @ np.array(d['shift'], float), *r[1:])
            if r and 'drain' in d: a, b, h, k = d['drain']; q = a + (b - a) * smooth((t - h) / k); w = r[2][0]; r = (r[0] - r[1][:, 0] * w * (1 - q) / 2, r[1], r[2] * [max(.01, q), 1, 1], r[3])
            o[d['id']] = r
        return o


def face(cam, p): v = np.array(cam) - p if cam is not None else np.array([0, 0, 1.]); return rot(math.degrees(math.atan2(v[0], v[2])), -math.degrees(math.atan2(v[1], math.hypot(v[0], v[2]))))


def project(eye, look, fov, p, roll=0.):
    """Where a point lands in the 9:16 picture: x and y from -1 to 1, and how far away it is."""
    q = look_at(eye, look, roll).T @ (np.array(p) - eye); k = math.tan(math.radians(fov) / 2); return (q[0] / -q[2] / k * 16 / 9, q[1] / -q[2] / k, -q[2]) if q[2] < -.1 else (9., 9., -1.)


def inside(eye, look, fov, p, r, edge=1.): x, y, z = project(eye, look, fov, p); w = r / max(z, .1) / math.tan(math.radians(fov) / 2); return z > 0 and abs(x) + w * .7 * 16 / 9 <= edge and abs(y) + w <= edge


def look_at(eye, look, roll=0.): z = eye - look; z = z / np.linalg.norm(z); x = np.cross([0, 1, 0], z); x = x / max(1e-9, np.linalg.norm(x)); return np.stack([x, np.cross(z, x), z], 1) @ rot(0, 0, roll)


def load(p): P = json.load(open(p, encoding='utf-8')); P.setdefault('name', os.path.splitext(os.path.basename(p))[0]); return P


def check(P):
    """Everything that can be known before Studio opens."""
    o = []; add = lambda *a: o.append(a)
    for k in ('map', 'length', 'cameras'):
        if not P.get(k): add('FAIL', 'plan', f'needs "{k}"')
    if o: return o, None
    ids = [d['id'] for d in P.get('people', []) + P.get('props', []) + P.get('visuals', [])]
    for i in {i for i in ids if ids.count(i) > 1}: add('FAIL', i, 'is used twice as an id')
    try: S = Scene(P)
    except (ValueError, KeyError, TypeError) as e: return o + [('FAIL', 'plan', f'missing field {e}' if isinstance(e, KeyError) else str(e))], None
    for m in S.missing: add('FAIL', 'plan', f'something waits for "{m}", which never happens. Events: {", ".join(S.events)}')
    for a in S.late: add('WARN', f"{a['who']} {a['do']}", 'starts after the scene has ended')
    for k in S.people:
        bad = set(); air = 0; y1 = None
        for f in range(0, S.n + 1, 2):
            at, _, _, _, dead = S.track[f][k]
            if dead: break
            c = at + [0, 2.7, 0]; h = np.where((np.minimum(S.hi, c + [.8, 2., .5]) - np.maximum(S.lo, c - [.8, 2., .5]) > .1).all(1) & S.solid)[0]; bad |= {S.names[i] for i in h}
            under = (S.lo[:, 0] <= at[0] + 1) & (S.hi[:, 0] >= at[0] - 1) & (S.lo[:, 2] <= at[2] + 1) & (S.hi[:, 2] >= at[2] - 1) & (S.hi[:, 1] <= at[1] + .7) & (S.hi[:, 1] >= at[1] - .8); air += not under.any() and y1 is not None and abs(at[1] - y1) < .02; y1 = at[1]  # a jump moves up or down, hanging in the air does not
        if bad: add('FAIL', k, 'goes through ' + ', '.join(sorted(bad)))
        if air > S.fps * .45: add('WARN', k, f'has no ground under the feet for {air * 2 / S.fps:.1f} s')
    for c in P['cameras']:
        if 'name' not in c: add('FAIL', 'camera', 'needs a name'); continue
        if not any(q in c for q in ('frame', 'pos', 'keys')): add('FAIL', f"camera {c['name']}", 'needs "frame", "pos" or "keys"'); continue
        try: V, fr, note = S.shots(c)
        except (ValueError, KeyError) as e: add('FAIL', f"camera {c['name']}", str(e)); continue
        if note: add(*note)
        if not V: add('FAIL', f"camera {c['name']}", 'films no frame: check "from" and "to"'); continue
        if not 20 <= V[0][2] <= 100: add('FAIL', f"camera {c['name']}", 'the field of view must be 20 to 100')
        e = np.array([v[0] for v in V]); inside = ((e[:, None] > S.lo + .02) & (e[:, None] < S.hi - .02)).all(2).any(1)
        if inside.any(): add('FAIL', f"camera {c['name']}", f'is inside a part at {fr[int(np.argmax(inside))] / S.fps:.1f} s')
        if len(e) > 3: v = np.linalg.norm(np.diff(e, axis=0), axis=1) * S.fps; j = np.abs(np.diff(v)).max(); j > 60 and not c.get('shake') and add('WARN', f"camera {c['name']}", 'jerks: spread the move over more time')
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
