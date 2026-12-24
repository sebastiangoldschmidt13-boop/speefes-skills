"""Motion for block trailer films: acting, faces, creatures, camera and light over time. Plain numpy, no Blender needed.

Positions are blocks: x right, y away from the viewer, z up. Yaw 0 faces the viewer, plus turns toward +x. Times are seconds from the start of the shot.
Every joint is a damped spring that chases its pose: the body leads, the lower arms and ears come late and swing past. That gives overlap and follow-through by itself.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math
import numpy as np
HZ = 120
LEG, STEP = .54, {'walk': (30, .54), 'run': (46, .80)}          # leg length; swing in degrees and ground covered per step
# pose: joint -> degrees. arm = (swing, out, spread): minus swing is forward, plus out lifts it sideways (for a raised arm minus does), plus spread opens it. fore: minus bends the elbow. head and body: plus x looks down, plus z turns to +x
POSES = {
 'idle': dict(armR=(4, 7, 0), armL=(4, 7, 0), foreR=(-14, 0, 0), foreL=(-14, 0, 0)),
 'lantern': dict(armR=(-62, 6, 4), foreR=(-34, 0, 0), armL=(6, 9, 0), foreL=(-26, 0, 0), body=(3, 0, 5)),
 'peer': dict(armR=(-84, 4, 2), foreR=(-14, 0, 0), armL=(14, 16, 0), foreL=(-40, 0, 0), body=(14, 0, 6), head=(-10, 0, 0), dip=.06),
 'startle': dict(armR=(-112, -24, 36), foreR=(-46, 0, 0), armL=(-106, -26, 36), foreL=(-52, 0, 0), body=(-15, 0, 0), head=(-6, 0, 0)),
 'cower': dict(armR=(-104, 4, -14), foreR=(-84, 0, 0), armL=(-108, 4, -14), foreL=(-80, 0, 0), body=(20, 0, 0), head=(12, 0, 0), dip=.16),
 'wonder': dict(armR=(-30, 26, 8), foreR=(-42, 0, 0), armL=(-22, 24, 8), foreL=(-36, 0, 0), body=(-7, 0, 0), head=(-14, 0, 0)),
 'reach': dict(armR=(-112, 0, 6), foreR=(-8, 0, 0), armL=(16, 14, 0), foreL=(-30, 0, 0), body=(9, 0, 12), head=(-12, 0, 0)),
 'cup': dict(armR=(-66, 0, -16), foreR=(-34, 0, 0), armL=(-66, 0, -16), foreL=(-34, 0, 0), body=(6, 0, 0), head=(16, 0, 0)),
 'cheer': dict(armR=(-168, -44, 0), foreR=(-14, 0, 0), armL=(-168, -44, 0), foreL=(-14, 0, 0), body=(-10, 0, 0), head=(-16, 0, 0)),
 'point': dict(armR=(-94, 0, 10), foreR=(-2, 0, 0), armL=(8, 12, 0), foreL=(-30, 0, 0), body=(2, 0, 10)),
 'ride': dict(armR=(-34, 16, 0), foreR=(-30, 0, 0), armL=(-34, 16, 0), foreL=(-30, 0, 0), thighR=(-84, 0, -12), thighL=(-84, 0, 12), shinR=(70, 0, 0), shinL=(70, 0, 0), dip=.40, body=(-3, 0, 0)),
 'walk': dict(body=(5, 0, 0), foreR=(-24, 0, 0), foreL=(-24, 0, 0)), 'run': dict(body=(17, 0, 0), foreR=(-76, 0, 0), foreL=(-76, 0, 0), head=(-13, 0, 0))}
# face: lids 0 open 1 shut (minus is wide), brow height, brow tilt (plus is worried), mouth width, mouth open, smile
MOODS = {'calm': (0, 0, 0, .5, 0, .15), 'worried': (-.05, .35, .9, .36, .05, -.5), 'scared': (-.3, .8, 1., .42, .55, -.6), 'awe': (-.35, .95, .25, .34, .8, .1), 'happy': (.12, .45, .1, .8, .45, 1.), 'grin': (.0, .4, 0, .9, 0, 1.), 'firm': (.22, -.45, -.8, .5, 0, -.1), 'sad': (.3, .1, 1., .4, 0, -.8)}
SPRING = {'body': (3.4, .72), 'head': (3.6, .66), 'arm': (3.0, .58), 'fore': (2.5, .48), 'thigh': (5., .8), 'shin': (5., .8), 'ear': (2.3, .26), 'dip': (3.6, .5), 'eye': (9., .9)}
CAMS = ('push', 'crane', 'orbit', 'whip', 'face', 'track', 'hold', 'keys'); KINDS = ('glim', 'mossback')
sm = lambda u: (lambda x: x*x*(3-2*x))(min(1., max(0., u)))
def ease(u, how='soft'):
    u = min(1., max(0., u)); return u if how == 'line' else 1-(1-u)**3 if how == 'out' else u**2.4 if how == 'in' else (.5*(2*u)**3.4 if u < .5 else 1-.5*(2-2*u)**3.4) if how == 'whip' else u*.35+sm(u)*.65 if how == 'drift' else sm(u)
def path(K, t):
    """Place, turn and speed on the ground between keys. hop is a jump height on the way to that key."""
    if t <= K[0].get('t', 0) or len(K) == 1: return np.array(K[0]['at'], float), K[0].get('yaw', 0)
    for a, b in zip(K, K[1:]):
        if t <= b['t']:
            u = (t-a.get('t', 0))/max(b['t']-a.get('t', 0), 1e-6); k = ease(u, b.get('ease', 'drift')); p = np.array(a['at'], float)*(1-k)+np.array(b['at'], float)*k; p[2] += b.get('hop', 0)*4*u*(1-u); y0, y1 = a.get('yaw', 0), b.get('yaw', a.get('yaw', 0)); return p, y0+((y1-y0+180) % 360-180)*sm(u*1.6)
    return np.array(K[-1]['at'], float), K[-1].get('yaw', K[-2].get('yaw', 0) if len(K) > 1 else 0)
def beat_at(B, t):
    i = 0
    for j, b in enumerate(B):
        if t >= b.get('t', 0): i = j
    return i
def blinks(B, T, seed=1):
    """Shut for 4 frames: with every head turn, else every 1.6 to 3 s."""
    r = np.random.default_rng(seed); o = [b['t'] for b in B[1:] if b.get('blink', True) and (b.get('look') != B[B.index(b)-1].get('look'))]; t = r.uniform(.5, 1.4)
    while t < T:
        if all(abs(t-q) > .5 for q in o): o.append(float(t))
        t += r.uniform(1.6, 3.)
    return sorted(o)
def lid(o, t): return max([1. if .035 <= t-q < .035+4/30 else .6 if 0 <= t-q < .035+5.4/30 else 0. for q in o] or [0.])
def stance(ph, A):
    """Thigh and shin of one leg. First half of its cycle the foot stands and moves back evenly, second half it swings through."""
    u = ph % 2; s = math.sin(math.radians(A))
    if u < 1: a = -math.degrees(math.asin(s*(1-2*u))); return a, 4+7*math.sin(math.pi*u)
    v = u-1; return A-2*A*sm(v), 4+math.sin(math.pi*v)*A*1.9
def act(C, T, fps, seen=lambda n, t: None):
    """All curves of one character. Returns {name: array [frame, 3]} with degrees, 'at', 'yaw', 'squash', 'eye', 'face'."""
    B = sorted(C.get('beats') or [{'t': 0}], key=lambda b: b.get('t', 0)); K = C.get('path') or [{'t': 0, 'at': C.get('at', (0, 0, 0)), 'yaw': C.get('yaw', 0)}]; N = int(round(T*fps)); pre = 1.5; J = ['body', 'head', 'armR', 'armL', 'foreR', 'foreL', 'thighR', 'thighL', 'shinR', 'shinL', 'earR', 'earL', 'dip', 'eye']; x = {j: np.zeros(3) for j in J}; v = {j: np.zeros(3) for j in J}; q, qv = 0., 0.; O = {j: [] for j in J+['at', 'yaw', 'squash', 'face']}; F = np.array(MOODS[B[0].get('mood', 'calm')], float); ph = 0.; bl = blinks(B, T, C.get('seed', 1)); dt = 1/HZ; sc = C.get('scale', 1); last = path(K, -pre)[0]; lv = np.zeros(3); n = 0; hit = set()
    def target(i, t, sp):
        b = B[i]; p = b.get('act', 'idle'); P = POSES[p]; w = lambda f, k=0: math.sin(2*math.pi*f*t+k); g = {j: np.array(P.get(j, (0, 0, 0)), float) if j != 'dip' else np.array((P.get('dip', 0), 0, 0), float) for j in J}
        if p in STEP:
            A, L = STEP[p]; s = math.sin(math.pi*ph); g['armR'] += (A*.9*s, 7, 0); g['armL'] += (-A*.9*s, 7, 0); g['body'] += (0, 3*math.sin(math.pi*ph), 8*s); g['head'] += (0, 0, -8*s)
        else: g['body'] += (1.3*w(.34), 0, 0); g['armR'] += (1.5*w(.34, 1), 1.5*w(.29), 0); g['armL'] += (1.5*w(.34, 2), 1.5*w(.31), 0)
        if p == 'cheer': g['armR'] += (12*w(2.6), 0, 0); g['armL'] += (-12*w(2.6), 0, 0)
        if p in ('cower', 'startle'): tr = 2.2*w(9.5); g['head'] += (0, 0, tr); g['foreR'] += (tr, 0, 0); g['foreL'] += (-tr, 0, 0)
        return g
    for step_ in range(int(round((T+pre)*HZ))+1):
        t = step_*dt-pre; at, yaw = path(K, max(t, 0)); mv = at-last; last = at; d = float(np.hypot(mv[0], mv[1])); i = beat_at(B, t); b = B[i]; vel = mv/dt; acc = np.clip((vel-lv)/dt, -60, 60); lv = lv*.75+vel*.25; p = b.get('act', 'idle')
        if p in STEP: ph += d/(STEP[p][1]*sc) if d > 1e-5 else (dt*(1.9 if p == 'walk' else 2.8) if b.get('on_spot') else 0)
        g = target(i, t, d)
        if i+1 < len(B) and 0 < B[i+1]['t']-t < .1 and B[i+1].get('act', p) != p: h = target(i+1, t, d); g = {j: g[j]-.16*(h[j]-g[j]) for j in g}      # a short move the other way first
        lk = b.get('look'); lk = seen(lk, max(t, 0)) if isinstance(lk, str) else lk; e = np.zeros(3)
        if lk is not None:                                       # eyes jump first, the head follows, the body takes a third
            dv = np.array(lk, float)-(at+np.array((0, 0, 1.32*sc))); ty = (math.degrees(math.atan2(dv[0], -dv[1]))-yaw+180) % 360-180; tp = -math.degrees(math.atan2(dv[2], math.hypot(dv[0], dv[1]))); ty = max(-100, min(100, ty)); g['body'][2] += ty*.28; g['head'][2] += ty*.5; g['head'][0] = max(-44, min(26, tp*.7)); e = np.array((max(-1, min(1, (ty-x['body'][2]-x['head'][2])/30)), max(-1, min(1, -(tp-x['head'][0])/26)), 0))
        if b.get('eyes') is not None: e = np.array((*b['eyes'], 0), float)
        g['eye'] = e; g['head'][1] += b.get('tilt', 0)
        for s, k in (('R', 1), ('L', -1)): g['ear'+s] = np.array((-x['head'][0]*.3+v['head'][0]*-.05+vel[2]*5*0+math.hypot(vel[0], vel[1])*5, k*(6+4*MOODS[b.get('mood', 'calm')][1]), 0))+(-v['head'][0]*.06, 0, 0)
        for j in J:
            if p in STEP and j[:-1] in ('thigh', 'shin'): continue
            f, z = SPRING[j if j in SPRING else j[:-1]]; w = 2*math.pi*f*b.get('snap', 1); v[j] = v[j]+dt*(w*w*(g[j]-x[j])-2*z*w*v[j]); x[j] = x[j]+dt*v[j]
        if p in STEP:
            A = STEP[p][0]
            for s, o in (('R', 0), ('L', 1)):
                th, sh = stance(ph+o, A); k = .35 if t > 0 else 1; x['thigh'+s] = x['thigh'+s]*(1-k)+np.array((th, 0, 0))*k; x['shin'+s] = x['shin'+s]*(1-k)+np.array((sh, 0, 0))*k
        for m, a_, s_ in [(('b', j), bb['t'], -bb.get('squash', .14 if bb.get('act') in ('startle', 'cheer') else .06)) for j, bb in enumerate(B) if j]+[(('k', j), kk['t'], -.22) for j, kk in enumerate(K) if kk.get('hop')]+[(('l', j), K[j-1]['t'], .16) for j, kk in enumerate(K) if j and kk.get('hop')]:
            if t >= a_ and m not in hit: hit.add(m); qv += s_*26
        w = 2*math.pi*3.7; qv += dt*(-w*w*q-2*.36*w*qv); q += dt*qv
        fm = np.array(MOODS[b.get('mood', 'calm')], float); F = F+(fm-F)*(1-math.exp(-dt/.028))
        if t >= -1e-9 and n <= N and t+1e-9 >= n/fps:
            legs = min(LEG, max(.27*math.cos(math.radians(x['thigh'+s][0]))+.27*math.cos(math.radians(x['thigh'+s][0]+x['shin'+s][0])) for s in 'RL')); f = F.copy(); f[0] = max(f[0], lid(bl, t)); [O[j].append(x[j].copy()) for j in J if j != 'dip']; O['dip'].append((LEG-legs if p in STEP else x['dip'][0], 0, 0)); O['at'].append(at.copy()); O['yaw'].append((0, 0, yaw)); O['squash'].append((max(-.3, min(.3, q)), 0, 0)); O['face'].append(f); n += 1
    R = {k: np.array(v_, float) for k, v_ in O.items()}
    if not any(b.get('act') in STEP for b in B):                 # standing: knees bend so the feet stay on the ground while the hip sinks
        for s in 'RL':
            if not any(b.get('act') == 'ride' for b in B): a = np.degrees(np.arccos(np.clip(1-np.maximum(R['dip'][:, 0], 0)/LEG, .3, 1))); R['thigh'+s][:, 0] -= a; R['shin'+s][:, 0] += 2*a
    return R
def head_of(C, R, i):
    """Middle of the head in the world, good enough to aim and focus."""
    s = C.get('scale', 1); a = math.radians(R['yaw'][i, 2]); b = math.radians(R['body'][i, 0]); f = -math.sin(b)*.8*-1; return R['at'][i]+np.array((math.sin(a)*f, -math.cos(a)*f, 1.34-R['dip'][i, 0]))*s
def creature(C, T, fps):
    """Path, turn, ears and light of a creature. glim floats and looks where it goes; mossback stands up, opens its eyes and walks."""
    N = int(round(T*fps)); K = C.get('path') or [{'t': 0, 'at': C.get('at', (0, 0, 0)), 'yaw': C.get('yaw', 0)}]; B = sorted(C.get('beats') or [{'t': 0}], key=lambda b: b.get('t', 0)); g = C.get('kind', 'glim') == 'glim'; O = {k: [] for k in ('at', 'yaw', 'ear', 'lid', 'light', 'rise', 'neck', 'walk', 'tilt', 'squash')}; bl = blinks(B, T, C.get('seed', 3)); e, ev = np.zeros(2), np.zeros(2); L = B[0].get('light', 1.); R = B[0].get('rise', 0.); Rv = 0.; E = B[0].get('eyes', 1.); NK = np.array(B[0].get('neck', (0, 0)), float); last, ly = path(K, 0); w = 0.; q = qv = 0.; dt = 1/HZ; n = 0; hv = np.zeros(3); done = set()
    for s in range(int(round(T*HZ))+1):
        t = s*dt; at, yaw = path(K, t); vel = (at-last)/dt; last = at; hv = hv*.93+vel*.07; b = B[beat_at(B, t)]; w += math.hypot(vel[0], vel[1])*dt; k = 1-math.exp(-dt/b.get('fade', .12)); L += (b.get('light', L)-L)*k; E += (b.get('eyes', E)-E)*(1-math.exp(-dt/.07)); NK += (np.array(b.get('neck', NK), float)-NK)*(1-math.exp(-dt/.22))
        om = 2*math.pi*b.get('rate', .75); Rv += dt*(om*om*(b.get('rise', R)-R)-2*.62*om*Rv); R += dt*Rv
        tg = np.array((math.hypot(hv[0], hv[1])*9+hv[2]*-7, 8*math.sin(t*9))); om = 2*math.pi*2.6; ev += dt*(om*om*(tg-e)-2*.24*om*ev); e = e+dt*ev
        for j, bb in enumerate(B):
            if j and t >= bb['t'] and j not in done: done.add(j); qv -= bb.get('squash', .1)*28
        om = 2*math.pi*4; qv += dt*(-om*om*q-2*.3*om*qv); q += dt*qv
        if n <= N and t+1e-9 >= n/fps:
            p = at.copy()
            if g: p[2] += .07*math.sin(t*4.1+C.get('seed', 3))+.03*math.sin(t*9.3)
            O['at'].append(p); O['yaw'].append(yaw); O['ear'].append(e.copy()); O['lid'].append(max(lid(bl, t), 1-E)); O['light'].append(L*(1+.05*math.sin(t*13)+.04*math.sin(t*21.7))); O['rise'].append(R); O['neck'].append(NK.copy()); O['walk'].append(w); O['tilt'].append(max(-28, min(28, math.hypot(hv[0], hv[1])*7))); O['squash'].append(max(-.3, min(.3, q))); n += 1
    return {k: np.array(v, float) for k, v in O.items()}
def shake(t, a, seed=0): return a*np.array([sum(math.sin(t*f*6.283+seed*1.7+i*2.1+f)/f**.6 for f in (.31, .83, 1.7))/2.2 for i in range(3)])
def camera(S, T, fps, seen):
    """Position, aim, lens, focus point, f-stop and roll for each frame. seen(name, t) gives the place of a figure."""
    c = S['camera']; m = c.get('move', 'hold'); N = int(round(T*fps)); pt = lambda q, t: np.array(seen(q, t) if isinstance(q, str) else q, float); O = []; how = c.get('ease', {'whip': 'whip', 'push': 'drift', 'crane': 'soft', 'orbit': 'drift', 'track': 'line'}.get(m, 'drift')); aim = None; fo = None
    for i in range(N+1):
        t = i/fps; u = t/T
        if m == 'whip': a, b = c.get('whip', (.4, .62)); u = (u-a)/(b-a)
        k = ease(u, how); A = pt(c['look'], t); A = A*(1-k)+pt(c['look_to'], t)*k if 'look_to' in c else A; A = A+np.array(c.get('offset', (0, 0, 0)), float); aim = A if aim is None else aim+(A-aim)*(1-math.exp(-1/fps/c.get('lag', .10)))
        if m == 'keys':
            Q = c['keys']; p = path([{'t': q['t'], 'at': q['pos'], 'ease': q.get('ease', 'soft')} for q in Q], t)[0]
        elif m == 'orbit': a0, a1 = (math.radians(v) for v in c['angle']); r0, r1 = c.get('radius', (4, 4)); h0, h1 = c.get('height', (1.5, 1.5)); a, r = a0+(a1-a0)*k, r0+(r1-r0)*k; q = pt(c.get('round', c['look']), t); p = np.array((q[0]+r*math.sin(a), q[1]-r*math.cos(a), h0+(h1-h0)*k))
        elif m == 'track': q = pt(c['look'], t); p = q+np.array(c['from'], float)*(1-k)+np.array(c.get('to', c['from']), float)*k; p[2] = max(p[2], .25)
        else: p = np.array(c['from'], float)*(1-k)+np.array(c.get('to', c['from']), float)*k
        if m == 'track': aim = A
        l0, l1 = (c.get('lens', 35), c.get('lens', 35)) if not isinstance(c.get('lens', 35), (list, tuple)) else c['lens']; f = c.get('focus', c['look'])
        if isinstance(f, list) and f and isinstance(f[0], dict): j = beat_at(f, t); g = pt(f[j]['on'], t)
        else: g = pt(f, t)
        d = float(np.linalg.norm(g-p)); d = max(.3, d-c.get('near', .30 if isinstance(f, str) or isinstance(f, list) and isinstance(f[0], dict) else 0)); fo = d if fo is None else fo+(d-fo)*(1-math.exp(-1/fps/.09)); j = shake(t, c.get('hand', .012), S.get('seed', 1)); bump = sum(s_*math.exp(-(t-q)/.16)*(t >= q) for q, s_ in c.get('hits', [])); O.append((*(p+j+shake(t*9, .05*bump, 5)), *(aim+j*.6), l0+(l1-l0)*k, fo, c.get('fstop', 1.8), c.get('roll', (0, 0))[0]*(1-k)+c.get('roll', (0, 0))[1]*k))
    return np.array(O, float)
def solve(S, fps):
    """Every curve of a shot: characters, creatures, camera. Pure numbers."""
    T = S['end']-S['start']; Cr = {c.get('name', c.get('kind', 'glim')): c for c in S.get('creatures', [])}; Ch = {c['name']: c for c in S.get('characters', [])}; Rc = {n: creature(c, T, fps) for n, c in Cr.items()}; Ra = {}
    def seen(n, t):
        n, _, part = n.partition('.')
        if n in Rc: r = Rc[n]; i = min(len(r['at'])-1, max(0, int(round(t*fps)))); s = Cr[n].get('scale', 1); y = math.radians(r['yaw'][i]); return r['at'][i] if Cr[n].get('kind', 'glim') == 'glim' else r['at'][i]+np.array((math.sin(y)*3.3, -math.cos(y)*3.3, .6+1.7*r['rise'][i]))*s
        if n in Ra: r = Ra[n]; i = min(len(r['at'])-1, max(0, int(round(t*fps)))); return head_of(Ch[n], r, i) if part != 'body' else r['at'][i]+np.array((0, 0, .8))*Ch[n].get('scale', 1)
        if n in Ch: p = path(Ch[n].get('path') or [{'t': 0, 'at': Ch[n].get('at', (0, 0, 0))}], t)[0]; return p+np.array((0, 0, 1.3))
        raise KeyError(f'nobody is called {n}')
    for n, c in Ch.items(): Ra[n] = act(c, T, fps, seen)
    return dict(characters=Ra, creatures=Rc, camera=camera(S, T, fps, seen), seen=seen)
def project(cam, p, aspect=9/16):
    """Picture coordinates, -1 to 1, of a world point for one camera row. None behind it. The sensor is 24 high."""
    f = cam[3:6]-cam[:3]; f = f/np.linalg.norm(f); r = np.cross(f, (0, 0, 1)); r /= np.linalg.norm(r); u = np.cross(r, f); v = np.array(p, float)-cam[:3]; d = v@f
    return None if d < .15 else (v@r/d/(12/cam[6])/aspect, v@u/d/(12/cam[6]))
