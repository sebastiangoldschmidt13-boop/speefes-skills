"""Minecraft song film from a JSON plan: your own maps, skins and blocks, a flying camera and 3D words, rendered in Blender.

Commands: check plan.json                      rules for time, words, camera, colour and files
          sheet plan.json out.png --at 0,1,2   test frames at 30 percent size
          render plan.json out.mp4 [--scale 100] [--jobs 3] [--range A B] [--save film.blend]
Options for sheet and render: --blender PATH --ffmpeg PATH --work DIR (baked meshes and frames, keep it outside your notes)
All positions are Minecraft coordinates: x east, y up, z toward the viewer. Plan fields are listed in references/plan-format.md.
Exit code 0: no FAIL. 1: a FAIL. 2: something could not be read or run. Limits come from one measured reel or are house values.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, json, math, os, random, shutil, subprocess, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import mc_life as LIFE
SKY = {  # top, horizon, sun strength, sun colour, cloud colour, sky light, stars
 'pink': ('#7f8ce8', '#ffc9d2', 3.3, '#ffe3c2', '#ffd3ea', .95, 0), 'day': ('#4f93f5', '#cbe4ff', 3.6, '#fff2dc', '#ffffff', 1., 0),
 'sunset': ('#5a4fae', '#ff9a72', 3.0, '#ffb27a', '#ffb0a8', .85, 0), 'night': ('#06104f', '#3558d6', 2.1, '#a9bcff', '#8f9cf0', .95, 1)}
POSES = ('idle', 'walk', 'run', 'wave', 'cheer', 'sit', 'fly', 'hold', 'reach', 'mine', 'sleep', 'look_up', 'carry'); MOVES = ('flow', 'orbit', 'whip', 'push', 'still'); PX = .9375/16
sm = lambda u: (lambda x: x*x*(3-2*x))(min(1, max(0, u)))
def span(K, t):
    if t <= K[0]['t']: return K[0], K[0], 0
    for a, b in zip(K, K[1:]):
        if t <= b['t']: return a, b, (t-a['t'])/max(b['t']-a['t'], 1e-6)
    return K[-1], K[-1], 0
def view(cam, t):
    """Camera position, target and lens at time t. Each key says how the camera arrives: flow, orbit, whip, push or still."""
    a, b, u = span(cam, t); i = cam.index(a); m = b.get('move', 'flow'); L = lambda x, y, k: np.array(x, float)*(1-k)+np.array(y, float)*k
    if m == 'still': u = 0 if u < 1 else 1
    if m == 'flow' and a is not b:
        T = lambda j, f: np.zeros(3) if j in (0, len(cam)-1) or cam[j].get('stop') else (np.array(cam[j+1][f], float)-np.array(cam[j-1][f], float))/(cam[j+1]['t']-cam[j-1]['t']); d = b['t']-a['t']; h = lambda f: (2*u**3-3*u**2+1)*np.array(a[f], float)+(u**3-2*u**2+u)*d*T(i, f)+(-2*u**3+3*u**2)*np.array(b[f], float)+(u**3-u**2)*d*T(i+1, f)
        return h('pos'), h('look'), float(L(a.get('lens', 26), b.get('lens', 26), sm(u)))
    k = sm(u) if m == 'orbit' else u**3 if m == 'push' else (.5*(2*u)**3.2 if u < .5 else 1-.5*(2-2*u)**3.2); look = L(a['look'], b['look'], k)
    if m in ('orbit', 'whip'):
        p, q = np.array(a['pos'], float)-a['look'], np.array(b['pos'], float)-b['look']; r0, r1 = math.hypot(p[0], p[2]), math.hypot(q[0], q[2]); g0, g1 = math.atan2(p[0], p[2]), math.atan2(q[0], q[2]); g = g0+((g1-g0+math.pi) % (2*math.pi)-math.pi)*k; r = r0+(r1-r0)*k; pos = look+np.array([math.sin(g)*r, p[1]+(q[1]-p[1])*k, math.cos(g)*r])
    else: pos = L(a['pos'], b['pos'], k)
    return pos, look, float(L(a.get('lens', 26), b.get('lens', 26), k))
def project(P, t, pts):
    """World points to picture coordinates, -1 to 1 both ways. None when behind the camera."""
    pos, look, lens = view(P['camera'], t); f = look-pos; f /= np.linalg.norm(f); r = np.cross(f, (0, 1, 0)); r /= np.linalg.norm(r); u = np.cross(r, f); v = np.array(pts, float)-pos; d = v@f
    if d.min() < .3: return None
    k = 12/lens; return np.stack([v@r/d/(k*9/16), v@u/d/k], 1)
def word_box(w):
    n = sum(4 if c in " iIl.,!'" else 6 for c in w['text']) if w.get('style') != 'script' else len(w['text'])*8; s = w.get('size', .15); a, h = n*s/2, 4.5*s; y = math.radians(w.get('yaw', 0)); return [(w['at'][0]+i*math.cos(y), w['at'][1]+j, w['at'][2]-i*math.sin(y)) for i in (-a, a) for j in (-h, h)]
def check(P, files=True):
    out = []; add = lambda lv, w, m: out.append((lv, w, m)); L = P.get('seconds', 0); cam = P.get('camera', []); W = P.get('words', []); base = P.get('_dir', '.')
    if not L or not P.get('sets') or len(cam) < 2: return [('FAIL', 'plan', 'needs seconds, sets and at least 2 camera keys')]
    here = lambda f: f if os.path.isabs(f) else os.path.join(base, f)
    for s in P['sets']:
        n = s.get('name', 'set')
        if not any(k in s for k in ('world', 'schem', 'blocks')): add('FAIL', n, 'needs world, schem or blocks')
        if files and 'schem' in s and not os.path.exists(here(s['schem'])): add('FAIL', n, 'structure file not found')
        if 'world' in s:
            b = s['world']['box']; v = np.prod([abs(b[i+3]-b[i])+1 for i in range(3)])
            if v > 400000: add('FAIL', n, f'{v} blocks in the box, limit 400000. Cut a smaller piece')
            if files:
                import mc_data
                try: mc_data.world_path(s['world']['path'])
                except OSError as e: add('FAIL', n, str(e))
    for p in P.get('players', []):
        for k in p['keys']:
            if k.get('pose', 'idle') not in POSES: add('FAIL', p.get('name', 'player'), 'pose must be one of '+', '.join(POSES))
        for a, b in zip(p['keys'], p['keys'][1:]):
            d = np.subtract(b['at'], a['at'])[[0, 2]]; T = b['t']-a['t']; v = float(np.hypot(*d))/max(T, 1e-6)/a.get('scale', p.get('scale', 1)); q = a.get('pose', 'idle'); off = abs((math.degrees(math.atan2(d[0], d[1]))-a.get('yaw', 0)+180) % 360-180)
            if q in STEP and v > .4 and off > 50: add('WARN', p.get('name', 'player'), f"goes {off:.0f} degrees off where it looks at {a['t']} s: set yaw to {math.degrees(math.atan2(d[0], d[1])):.0f}")
            if q in ('idle', 'sit', 'carry', 'mine', 'cheer') and .4 < v < 20 and abs(b['at'][1]-a['at'][1]) < .5 and not b.get('hop') and not p.get('on'): add('WARN', p.get('name', 'player'), f"slides over the ground in pose {q} at {a['t']} s: use walk or run")
            if q == 'walk' and v > 3.2: add('WARN', p.get('name', 'player'), f"walks {v:.1f} of its own blocks per second at {a['t']} s: use run or give it more time")
        if p.get('skin') and files and not os.path.exists(here(p['skin'])): add('FAIL', p.get('name', 'player'), 'skin file not found: '+p['skin'])
        if not p.get('skin'): add('WARN', p.get('name', 'player'), 'no skin given: the game\'s default skin is used. Ask the owner for theirs')
    N = {s.get('name', str(i)) for i, s in enumerate(P['sets'])}; who = {p.get('name') for p in P.get('players', [])}
    for m in P.get('mining', []):
        if len(m.get('block', [])) != 3: add('FAIL', 'mining', 'block needs [x, y, z] inside its place'); continue
        if m.get('set') and m['set'] not in N: add('FAIL', 'mining', f"no place called {m['set']}")
        if m.get('by') and m['by'] not in who: add('FAIL', 'mining', f"no player called {m['by']}")
        try: H = LIFE.digs({**P, 'mining': [m]})[0]
        except ValueError as e: add('FAIL', 'mining', str(e)); continue
        if len(H['hits']) < 3: add('WARN', 'mining', f"only {len(H['hits'])} strokes: the cracks jump. Give it at least 1.5 s")
        s = next((q for q in P['sets'] if q.get('name') == m.get('set')), P['sets'][0]); p = next((q for q in P.get('players', []) if q.get('name') == m.get('by')), None)
        if p and not s.get('yaw') and s.get('scale', 1) == 1:
            at = player_at(p, H['start'])[0]; z = p['keys'][0].get('scale', p.get('scale', 1)); d = np.array(m['block'])+.5+s.get('at', (0, 0, 0))-at; a = span(p['keys'], H['start'])[0]; r = math.hypot(d[0], d[2])
            if r > 2.6*z or abs(d[1]) > 3*z: add('WARN', 'mining', f"{m['by']} stands {r:.1f} blocks from the block it mines: reach is about 1 to 2.5")
            elif r > .6 and abs((math.degrees(math.atan2(d[0], d[2]))-a.get('yaw', 0)+180) % 360-180) > 40: add('WARN', 'mining', f"{m['by']} does not look at the block: set yaw to {math.degrees(math.atan2(d[0], d[2])):.0f}")
    for m in P.get('animals', []):
        A = LIFE.ANIMALS.get(m.get('kind'))
        if not A: add('FAIL', 'animals', 'kind must be one of '+', '.join(LIFE.ANIMALS)); continue
        if m.get('variant', A['kinds'][0]) not in A['kinds']: add('FAIL', m['kind'], 'variant must be one of '+', '.join(A['kinds']))
        if not m.get('keys') or any(k.get('pose', 'idle') not in LIFE.ACTS for k in m['keys']): add('FAIL', m['kind'], 'needs keys, each pose one of '+', '.join(LIFE.ACTS)); continue
        for a, b in zip(m['keys'], m['keys'][1:]):
            d = np.subtract(b['at'], a['at'])[[0, 2]]; v = float(np.hypot(*d))/max(b['t']-a['t'], 1e-6)
            if b['t']-a['t'] < .05: continue                      # a jump between two shots
            if a.get('pose', 'idle') != 'walk' and v > .1: add('WARN', m['kind'], f"slides at {a['t']} s: use pose walk")
            if a.get('pose') == 'walk' and v > 1.8*m.get('scale', 1): add('WARN', m['kind'], f"walks {v:.1f} blocks per second at {a['t']} s: over 1.8 looks like skating")
            if a.get('pose') == 'walk' and v > .1 and abs((math.degrees(math.atan2(d[0], d[1]))-a.get('yaw', 0)+180) % 360-180) > 40: add('WARN', m['kind'], f"walks sideways at {a['t']} s: set yaw to {math.degrees(math.atan2(d[0], d[1])):.0f}")
    for d in P.get('decals', []):
        if not (d.get('texture') or d.get('file')) or len(d.get('at', [])) != 3: add('FAIL', 'decals', 'each needs texture or file, and at')
        elif d.get('file') and files and not os.path.exists(here(d['file'])): add('FAIL', 'decals', 'file not found: '+d['file'])
        if d.get('on') and d['on'] not in N: add('FAIL', 'decals', f"no place called {d['on']}")
    if cam[0]['t'] > 0 or cam[-1]['t'] < L-.05: add('FAIL', 'camera', 'keys must cover the whole film')
    for a, b in zip(cam, cam[1:]):
        if b['t'] <= a['t']: add('FAIL', 'camera', f"key at {b['t']} is not after {a['t']}"); continue
        if b.get('move', 'flow') not in MOVES: add('FAIL', 'camera', 'move must be one of '+', '.join(MOVES))
        if b['t']-a['t'] > 3: add('WARN', 'camera', f"no new camera key for {b['t']-a['t']:.1f} s. The reel changes its move about every second")
    if not any(b['t'] <= a['t'] for a, b in zip(cam, cam[1:])):
        gone = 0
        for i in range(int(L*4)):
            t = i/4; S = [s for s in P['sets'] if s.get('show', [0, L])[0] <= t <= s.get('show', [0, L])[1]]; q = [project(P, t, np.array([np.add(s.get('at', [0, 0, 0]), [0, y, 0]) for y in (0, 12)], float)) for s in S]
            gone = 0 if any(p is not None and np.abs(p).min(0).max() < 1.6 for p in q) else gone+1
            if gone == 6: add('WARN', 'camera', f'looks at no place from {t-1.25:.1f} s on: the picture is only sky. Aim it at a set')
    for w in W:
        n = len(w['text'].split()); d = w['end']-w['start']
        if d+.01 < n/3: add('FAIL', w['text'], f'on screen {d:.2f} s, needs {n/3:.2f} s')
        if len(w['text']) > 14: add('WARN', w['text'], 'over 14 letters: split it, words arrive one at a time')
        if any(ord(c) > 126 for c in w['text']): add('FAIL', w['text'], 'the block font has plain letters only')
        T = [w['start']+.12+(d-.24)*i/4 for i in range(5)]; q = [project(P, t, word_box(w)) for t in T]; ok = [p is not None and p[:, 0].min() > -.95 and p[:, 0].max() < .86 and p[:, 1].min() > -.42 and p[:, 1].max() < .78 for p in q]
        if sum(ok) < 3 and not w.get('fly_by'): j = ok.index(False); add('WARN', w['text'], f'outside the safe picture for most of its time (at {T[j]:.1f} s '+('behind the camera' if q[j] is None else f'x {q[j][:, 0].min():.2f} to {q[j][:, 0].max():.2f}, y {q[j][:, 1].min():.2f} to {q[j][:, 1].max():.2f}')+'). Safe is x -0.95 to 0.86, y -0.42 to 0.78')
    C = [w.get('color') for w in W]
    if any(a == b for a, b in zip(C, C[1:])): add('WARN', 'words', 'neighbouring words share a colour. Each word gets its own')
    S = P.get('sky', [])
    if not S or any(s['look'] not in SKY for s in S): add('FAIL', 'sky', 'each sky key needs a look: '+', '.join(SKY))
    elif len({s['look'] for s in S}) < 2: add('WARN', 'sky', 'one sky for the whole film. The reel goes pink day, night, pink day')
    if P.get('loop', True):
        a, b = view(cam, 0), view(cam, L)
        if np.linalg.norm(a[0]-b[0]) > 6 and not P.get('loop_note'): add('WARN', 'loop', 'the last camera key is far from the first. End where it began, or write how it loops in loop_note')
    if W and min(w['start'] for w in W) > .5: add('WARN', 'hook', 'no word in the first half second')
    return out
# ---------- bake: everything becomes plain faces ----------
def rgb(h): return tuple(int(h[i:i+2], 16)/255 for i in (1, 3, 5))
def ragged(x, z, s): return .5+.25*math.sin(x*.7+s)+.25*math.cos(z*.8+s*1.7)+.18*math.sin((x+z)*1.3+s)
def cells_of(s, G, D, base):
    """All blocks of a set as {(x, y, z): state}."""
    R = random.Random(s.get('seed', 1)); c = {}
    if 'world' in s:
        w = s['world']; raw = D.read_box(w['path'], w['box'], w.get('dimension', 'overworld')); b = w['box']; nx, nz = abs(b[3]-b[0]), abs(b[5]-b[2]); g = D.ground(raw); cx, cz = nx/2, nz/2; mid = sorted(g.values())[len(g)//2] if g else 0; dep = w.get('depth', max(5, min(nx, nz)//4)); drop = set(w.get('drop', []))
        for (x, y, z), k in raw.items():
            if D.name(k) in drop: continue
            if w.get('island', True):
                e = math.hypot((x-cx)/(cx+.5), (z-cz)/(cz+.5)) if w.get('round', True) else max(abs(x-cx)/(cx+.5), abs(z-cz)/(cz+.5)); e += .13*(ragged(x, z, s.get('seed', 1))-.5)
                if e > 1 or y < g.get((x, z), mid)-1-dep*(1-e)**.6*(.75+.5*ragged(x*1.7, z*1.7, 3)): continue
            c[x-round(cx), y-mid, z-round(cz)] = k
    if 'schem' in s:
        raw = D.read_structure(os.path.join(base, s['schem'])); mx, mz = (max(k[i] for k in raw)//2 for i in (0, 2)); c.update({(x-mx, y, z-mz): k for (x, y, z), k in raw.items()})
    rng = lambda q: [range(min(q[i], q[i+3]), max(q[i], q[i+3])+1) for i in range(3)]
    for op, *q in s.get('blocks', []):
        if op in ('fill', 'walls', 'clear'):
            X, Y, Z = rng(q)
            for x in X:
                for y in Y:
                    for z in Z:
                        if op == 'clear': c.pop((x, y, z), None)
                        elif op == 'fill' or x in (X[0], X[-1]) or z in (Z[0], Z[-1]): c[x, y, z] = q[6] if isinstance(q[6], str) else R.choice(q[6])
        elif op == 'set': c[tuple(q[:3])] = q[3]
        elif op == 'island':                                    # x, y, z of the centre, radius x, radius z, depth
            for x in range(-q[3]-1, q[3]+2):
                for z in range(-q[4]-1, q[4]+2):
                    e = math.hypot(x/q[3], z/q[4])+.2*(ragged(x, z, s.get('seed', 1))-.5)
                    if e <= 1:
                        n = int(2+q[5]*(1-e)**.7*(.6+.8*ragged(x*1.9, z*1.9, 5)))
                        for y in range(n): c.setdefault((q[0]+x, q[1]-y, q[2]+z), 'grass_block[snowy=false]' if y == 0 else 'dirt' if y < 3 else 'stone')
        elif op == 'scatter':                                   # x0, z0, x1, z1, y, chance, [states]: only on grass with air above
            for x in range(q[0], q[2]+1):
                for z in range(q[1], q[3]+1):
                    if R.random() < q[5] and D.name(c.get((x, q[4]-1, z), '')) in ('grass_block', 'moss_block', 'podzol') and (x, q[4], z) not in c:
                        k = R.choice(q[6]); c[x, q[4], z] = k
                        if 'half=lower' in k: c[x, q[4]+1, z] = k.replace('lower', 'upper')
        elif op == 'tree':
            x, y, z, kind = q; h = R.randint(4, 6)
            for i in range(h): c[x, y+i, z] = kind+'_log[axis=y]'
            for a in range(-3, 4):
                for b in range(-3, 4):
                    for j in range(-1, 3):
                        if math.hypot(a, b)+max(0, j)*.9 < 3.2-R.random()*.5: c.setdefault((x+a, y+h+j, z+b), kind+'_leaves[distance=1,persistent=true]')
        else: raise ValueError('unknown block step '+op)
    return c
class Mesh:
    def __init__(s): s.v, s.u, s.t, s.c, s.e, s.g, s.w = [], [], [], [], [], [], []
    def add(s, v, u, t, c, e=0, g=0, w=(0, 0, 0, 0)): s.v.append(v); s.u.append(u); s.t.append(t); s.c.append(c); s.e.append(e); s.g.append(g); s.w.append(w)
Q0 = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], float)
def bake_cells(cells, G, D, M, tex, group=lambda p: 0, solid_extra=()):
    st = {k: D.name(k) for k in set(cells.values())}; solid = {p for p, k in cells.items() if st[k] not in ('water', 'lava') and G.bake(k)[1]} | set(solid_extra); wet = {p for p, k in cells.items() if st[k] == 'water' or 'waterlogged=true' in k or st[k] in ('seagrass', 'kelp', 'kelp_plant', 'tall_seagrass')}; lamps = []
    for p, k in cells.items():
        n = st[k]; x, y, z = p; gl = D.GLOW.get(n, (1 if 'lamp' in n or 'bulb' in n else .1) if n.startswith(D.LIT) and 'lit=true' in k else 0); g = group(p); o = np.array(p, float); sway = LIFE.sways(n); hi = 'half=upper' in k
        if gl and ('lit=false' not in k): fc = D.DIRS.get(D.props(k).get('facing'), (0, 0, 0)) if gl == .1 else (0, 0, 0); lamps.append((x+.5+fc[0], y+.5+fc[1], z+.5+fc[2], max(gl, .5)))
        for (c, u, t, cu, ti, f) in G.bake(k, (x*3129871 ^ z*116129781 ^ y) & 0xffff)[0]:
            if cu:
                q = tuple(np.add(p, D.DIRS[cu]))
                if q in solid: continue
                if n == st.get(cells.get(q)) and ('glass' in n or 'ice' in n): continue
            nrm = np.array(D.DIRS[f]); shade = np.ones(4)
            if cu:                                              # corner shading, the way the game's smooth lighting does it
                i = int(np.argmax(np.abs(nrm))); a, b = [j for j in range(3) if j != i]
                for m in range(4):
                    d = np.sign(c[m]-8).astype(int); A = np.add(p, nrm); e1 = np.zeros(3, int); e1[a] = d[a]; e2 = np.zeros(3, int); e2[b] = d[b]; s1, s2, s3 = (tuple(A+w) in solid for w in (e1, e2, e1+e2)); shade[m] = (1, .84, .7, .56)[3 if s1 and s2 else s1+s2+s3]
            M.add(c/16+o+(nrm*.002 if 'overlay' in t else 0), u, tex(t, sway > 0), np.outer(shade, ti), gl, g, (0, 0, 0, 0) if not sway else [sway]*4 if sway < 1 else np.clip(c[:, 1]/16, 0, 1)+hi)
        if p in wet:
            top = (x, y+1, z) not in wet; h = .89 if top else 1.; T = tex('block/water_still'); col = np.tile(G.tint('water_cauldron', 0), (4, 1))
            for f, d in D.DIRS.items():
                q = tuple(np.add(p, d))
                if q in wet or q in solid or (f == 'up' and not top): continue
                M.add(np.array(D.corners(f, (0, 0, 0), (1, h, 1)))+o, Q0, T, col, 0, g)
        elif n == 'lava':
            for f, d in D.DIRS.items():
                q = tuple(np.add(p, d))
                if st.get(cells.get(q)) != 'lava' and q not in solid: M.add(np.array(D.corners(f, (0, 0, 0), (1, .89, 1)))+o, Q0, tex('block/lava_still'), np.ones((4, 3)), 1, g)
    return lamps
def bake_cubes(cells, M, D, tex, size=1., off=(0, 0, 0), g=0, glow=0):
    """Plain coloured cubes: {(x, y, z): (r, g, b)}. For words, item sprites and clouds."""
    for p, col in cells.items():
        for f, d in D.DIRS.items():
            if tuple(np.add(p, d)) not in cells: M.add((np.array(D.corners(f, (0, 0, 0), (1, 1, 1)))+p)*size+off, Q0, tex('*flat'), np.tile(col, (4, 1)), glow, g)
def script_cells(txt, h=26):
    from PIL import Image, ImageDraw, ImageFont
    p = next((f for f in ('C:/Windows/Fonts/segoescb.ttf', 'C:/Windows/Fonts/segoesc.ttf', '/System/Library/Fonts/Supplemental/Brush Script.ttf') if os.path.exists(f)), None); f = ImageFont.truetype(p, h) if p else ImageFont.load_default(h); im = Image.new('L', (int(f.getlength(txt))+20, h*2)); ImageDraw.Draw(im).text((8, 4), txt, font=f, fill=255); a = np.asarray(im) > 105; ys, xs = np.where(a); return {(int(x-xs.min()), int(ys.max()-y)) for y, x in zip(ys, xs)}, int(xs.max()-xs.min()+1)
def sprite_cells(G, t):
    a = np.asarray(G.image(t)).astype(float)/255; H = a.shape[0]; return {(int(x), H-1-int(y), 0): tuple(a[y, x, :3]) for y, x in np.argwhere(a[..., 3] > .4)}
def bake(P, work):
    """Write scene.npz, textures and scene.json into the work folder. Returns a short report."""
    import mc_data as D
    from PIL import Image
    shutil.rmtree(os.path.join(work, 'tex'), ignore_errors=True); os.makedirs(os.path.join(work, 'tex')); G = D.Game(P.get('jar'), P.get('packs', [])); T = {}; obj = {}; info = {'sets': [], 'players': [], 'words': [], 'sprites': [], 'move': {}, 'sway': [], 'bits': [], 'digs': [], 'decals': [], 'animals': []}; base = P.get('_dir', '.'); L = P['seconds']; loop = P.get('loop', True); digs = LIFE.digs(P); world = {}
    def tex(t, sway=False):
        if t not in T:
            T[t] = len(T)
            if not t.startswith('*'):
                m = LIFE.strip(G, t); (m[0] if m else G.image(t)).save(os.path.join(work, 'tex', f'{T[t]}.png'))
                if m: info['move'][T[t]] = [m[1], LIFE.beats(m[2], L, loop)]
        if sway and T[t] not in info['sway']: info['sway'].append(T[t])
        return T[t]
    def keep(n, M): obj[n] = M
    for i, s in enumerate(P['sets']):
        c = cells_of(s, G, D, base); nm = s.get('name', str(i)); world[nm] = dict(c); own_ = {}
        for j, m in enumerate(digs):
            if m.get('set', P['sets'][0].get('name', '0')) == nm:
                if tuple(m['block']) not in c: raise ValueError(f"mining: no block at {m['block']} in the place {nm}")
                own_[j] = (tuple(m['block']), c.pop(tuple(m['block'])))
        M = Mesh(); K = 16; gr = lambda p: 0; sw, gw = s.get('swap'), s.get('grow'); lim = [min(p[j] for p in c) for j in range(3)], [max(p[j] for p in c) for j in range(3)]
        def order(p, how): q = {'up': (p[1]-lim[0][1])/max(1, lim[1][1]-lim[0][1]), 'right': (p[0]-lim[0][0])/max(1, lim[1][0]-lim[0][0]), 'left': 1-(p[0]-lim[0][0])/max(1, lim[1][0]-lim[0][0])}.get(how, 0); return min(K-1, max(0, int((q*.8+.2*random.Random(hash(p)).random())*K)))
        if sw:
            mp = sw['map']; to = lambda k: mp[D.name(k)]+(k[k.index('['):] if '[' in k and '[' not in mp[D.name(k)] else ''); ch = {p for p, k in c.items() if D.name(k) in mp}; rest = {p: k for p, k in c.items() if p not in ch}; full = {p for p in ch if G.bake(c[p])[1]}
            la = bake_cells(rest, G, D, M, tex, solid_extra=full); keepsolid = {p for p, k in rest.items() if G.bake(k)[1]}; bake_cells({p: c[p] for p in ch}, G, D, M, tex, lambda p: 1+order(p, sw.get('from', 'right')), keepsolid); la += bake_cells({p: to(c[p]) for p in ch}, G, D, M, tex, lambda p: 1+K+order(p, sw.get('from', 'right')), keepsolid)
        else: la = bake_cells(c, G, D, M, tex, (lambda p: 1+order(p, gw.get('from', 'up'))) if gw else gr)
        hard = {p for p, k in c.items() if D.name(k) not in ('water', 'lava') and G.bake(k)[1]} if own_ else ()
        for j, (p, k) in own_.items():                          # the block that gets mined is its own object, so it can crack and go
            B = Mesh(); bake_cells({p: k}, G, D, B, tex, solid_extra=hard-{p} if hard else ()); keep(f'dig{j}', B); F = [q[0] for q in G.bake(k)[0]]; lo, hi = (np.min([q.min(0) for q in F], 0)/16, np.max([q.max(0) for q in F], 0)/16) if F else (np.zeros(3), np.ones(3))
            for n in range(10):
                B = Mesh(); [B.add(np.array(D.corners(f, lo-.004, hi+.004))+p, Q0, tex(f'block/destroy_stage_{n}'), np.full((4, 3), .42)) for f in D.DIRS]; keep(f'crack{j}_{n}', B)
            m = digs[j]; bt = LIFE.bit_texture(G, k); R = random.Random(j+4); mid = np.array(p)+(lo+hi)/2; who = next((q for q in P.get('players', []) if q.get('name') == m.get('by')), None); at = np.array(player_at(who, m['start'])[0]) if who else mid+(0, 0, 3); d = at-(mid+np.array(s.get('at', (0, 0, 0)))); d[1] = .3; face = mid+d/max(np.linalg.norm(d), .01)*.55; fl = p[1] if (p[0], p[1]-1, p[2]) in c else p[1]-3; Q = [(z, bt) for t in m['hits'][:-1] for z in LIFE.throw(R, face, 3, t, .55, fl, (.25, .5), .16)]+[(z, bt) for z in LIFE.throw(R, mid, 34, m['end'], 1., fl)]
            for (t, path, z), b in Q: x, y = R.randrange(0, 13)/16, R.randrange(0, 13)/16; info['bits'].append(dict(tex=b, crop=[x, y], t=t, path=path, size=[z]*len(path), set=i))
            dr = m.get('drop'); info['digs'].append({**{q: m[q] for q in ('start', 'end', 'cracks', 'hits')}, 'id': j, 'set': i, 'drop': bool(dr), 'mid': mid.tolist(), 'floor': fl, 'take': m.get('take', m['end']+1.1), 'back': m.get('back'), 'by': m.get('by')})
            if dr:
                B = Mesh()
                if '/' in dr: q = sprite_cells(G, dr); w = max(x for x, _, _ in q)+1; bake_cubes(q, B, D, tex, .5/16, (-w/64, -w/64, -.5/32), 0, .2)
                else: bake_cells({(0, 0, 0): dr}, G, D, B, tex); B.v = [(np.asarray(v)-.5)*.3 for v in B.v]
                keep(f'drop{j}', B)
        if s.get('life', True) is not False and not s.get('keys'): info['bits'] += [{**q, 'set': i} for q in LIFE.air(c, G, P, {**s, 'life': s.get('life') if isinstance(s.get('life'), dict) else {}}, i+5)]
        keep(f'set{i}', M); sel = []
        for l in sorted(la, key=lambda q: -q[3]):
            if all(math.dist(l[:3], q[:3]) > s.get('lamp_gap', 4) for q in sel) and len(sel) < s.get('lamps', 10): sel.append(l)
        info['sets'].append({'lamps': sel, 'blocks': len(c), 'low': lim[0], 'high': lim[1]})
    for i, p in enumerate(P.get('players', [])):
        f = os.path.join(base, p['skin']) if p.get('skin') else None; im = Image.open(f).convert('RGBA') if f else G.image('entity/player/'+('slim/alex' if p.get('slim') else 'wide/steve'))
        if im.size != (64, 64): raise ValueError(f'skin must be 64 by 64, this one is {im.size}')
        k = f'*skin{i}'; T[k] = len(T); im.save(os.path.join(work, 'tex', f'{T[k]}.png')); parts = {}
        for n, (pv, par, F) in G.skin_parts(p.get('slim', False)).items():
            M = Mesh(); [M.add(c*PX, u, T[k], np.ones((4, 3))) for c, u, *_ in F]
            if n == 'right_fore' and p.get('item'): bake_cubes({(0, y, x): c for (x, y, _), c in sprite_cells(G, p['item']).items()}, M, D, tex, PX*.95, (-.5*PX, -8*PX, -1*PX))
            keep(f'player{i}_{n}', M); parts[n] = (list(pv), par)
        info['players'].append(parts)
    for i, p in enumerate(P.get('players', [])):                # dust under running feet, in the colour of the ground
        if p.get('on') or p.get('scale', 1) > 3: continue
        for t in footsteps(p):
            a = span(p['keys'], t)[0]; at = player_at(p, t)[0]
            if a.get('pose') != 'run': continue
            for j, s in enumerate(P['sets']):
                k = world[s.get('name', str(j))].get(tuple(int(math.floor(q)) for q in np.array(at)-s.get('at', (0, 0, 0))-(0, .2, 0))) if not s.get('yaw') and s.get('scale', 1) == 1 else None
                if k and D.name(k) not in ('water', 'lava'): R = random.Random(int(t*1000)); info['bits'] += [dict(tex=LIFE.bit_texture(G, k), crop=[R.randrange(0, 13)/16, R.randrange(0, 13)/16], t=t0, path=q, size=[z*.8]*len(q), set=None) for t0, q, z in LIFE.throw(R, np.array(at)+(0, .08, 0), 4, t, .5, at[1], (.2, .4), .12)]; break
    for i, m in enumerate(P.get('animals', [])):
        A = LIFE.animal_parts(G, m); parts = {}
        for n, (pv, F) in A.items(): M = Mesh(); [M.add(c*PX, u, tex(t), np.tile(col, (4, 1))) for c, u, t, col in F]; keep(f'animal{i}_{n}', M); parts[n] = list(pv)
        info['animals'].append(parts)
    for i, d in enumerate(P.get('decals', [])):
        if d.get('file'): t = '*pic'+str(i); T[t] = len(T); im = Image.open(os.path.join(base, d['file'])).convert('RGBA'); im.thumbnail((1024, 1024)); im.save(os.path.join(work, 'tex', f'{T[t]}.png')); wh = im.size
        else:
            t = d['texture']; im = G.image(t)
            if im is None: raise ValueError(f'decals: the game has no texture {t}')
            tex(t); wh = im.size
        w, h = d.get('size') or (wh[0]/16, wh[1]/16); z = d.get('thick', 1/16 if t.startswith('painting/') else 0); M = Mesh(); col = np.tile(rgb(d.get('tint', '#ffffff')), (4, 1)); M.add(np.array(D.corners('south', (-w/2, -h/2, 0), (w/2, h/2, z))), Q0, T[t], col, d.get('glow', 0)*.3)
        if z: [M.add(np.array(D.corners(f, (-w/2, -h/2, 0), (w/2, h/2, z))), Q0*(1 if f in ('north',) else .06), tex('painting/back'), np.ones((4, 3))) for f in D.DIRS if f != 'south']
        keep(f'decal{i}', M)
    seen = {}
    for q in info['bits']:
        k = (q['tex'], tuple(q.get('crop') or ()), tuple(q.get('tint', (1, 1, 1))), q.get('glow', 0)); u = Q0*.25+q['crop'] if q.get('crop') else Q0
        if k not in seen: seen[k] = f'bit{len(seen)}'; M = Mesh(); M.add(np.array([(-.5, .5, 0), (.5, .5, 0), (.5, -.5, 0), (-.5, -.5, 0)]), u, tex(q['tex']), np.tile(k[2], (4, 1)), k[3]*.22); keep(seen[k], M)
        q['mesh'] = seen[k]
    for i, w in enumerate(P.get('words', [])):
        col = rgb(w.get('color', '#ffd23f')); ed = rgb(w['edge']) if w.get('edge') else tuple(v*.3+b for v, b in zip(col, (.05, .0, .1)))
        if w.get('style') == 'script': px, wd = script_cells(w['text']); L = [{q for q in px if j*wd/14 <= q[0] < (j+1)*wd/14} for j in range(14)]; L = [q for q in L if q]
        else: L, wd = G.glyphs(w['text'])
        for j, q in enumerate(L):
            M = Mesh(); fr = {(x, y, 1): col for x, y in q}; bk = {(x+a, y+b, z): ed for x, y in q for a in (-1, 0, 1) for b in (-1, 0, 1) for z in (-1, 0)}; s = w.get('size', .15)*(.42 if w.get('style') == 'script' else 1); o = (-wd*s/2, -3.5*s if w.get('style') != 'script' else -10*s, 0); bake_cubes(fr, M, D, tex, s, o, 0, .55); bake_cubes(bk, M, D, tex, s, o, 0, .12); keep(f'word{i}_{j}', M)
        info['words'].append(len(L))
    for i, s in enumerate(P.get('sprites', [])):
        c = sprite_cells(G, s['texture']); M = Mesh(); W = max(x for x, _, _ in c)+1; bake_cubes(c, M, D, tex, 1/16, (-W/32, -W/32, -1/32), 0, s.get('glow', .35)); keep(f'sprite{i}', M)
    R = random.Random(9)
    for i in range(4):
        c = {}; B = [(R.uniform(-5, 5), R.uniform(-1, 1.6), R.uniform(-3, 3), R.uniform(2, 3.8)) for _ in range(6)]
        for x in range(-9, 10):
            for y in range(-4, 6):
                for z in range(-7, 8):
                    if any(math.dist((x, y*1.5, z), b[:3]) < b[3] for b in B) and y > -2: c[x, y, z] = (1, 1, 1)
        M = Mesh(); bake_cubes(c, M, D, lambda t: tex('*cloud'), 1); keep(f'cloud{i}', M)
    M = Mesh(); H = {(x, z): int(2.2*math.sin(x*.31)+2*math.cos(z*.37+x*.12)+1.3*math.sin(z*.8)) for x in range(-48, 49) for z in range(-48, 49)}
    bake_cubes({(x, y, z): (1, 1, 1) for (x, z), h in H.items() for y in range(min(h, min(H.get((x+a, z+b), h) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)))), h+1)}, M, D, lambda t: tex('*cloud'), 2.2); keep('sea', M)
    arr = {}
    for n, M in obj.items():
        for k, v, d in (('v', M.v, np.float32), ('u', M.u, np.float32), ('t', M.t, np.int32), ('c', M.c, np.float32), ('e', M.e, np.float32), ('g', M.g, np.int32), ('w', M.w, np.float32)): arr[n+'/'+k] = np.array(v, d)
    np.savez(os.path.join(work, 'scene.npz'), **arr); info['textures'] = [(t, (G.alpha(t) if not t.startswith('*') else 1 if 'skin' in t or 'pic' in t else 0)) for t in T]; json.dump({'plan': P, 'info': info}, open(os.path.join(work, 'scene.json'), 'w', encoding='utf-8'))
    return {'faces': sum(len(M.t) for M in obj.values()), 'textures': len(T), 'blocks': [s['blocks'] for s in info['sets']], 'cannot draw': dict(G.missing), 'jar': G.jar}
# ---------- motion ----------
def pose(n, t, steps=None):
    """Joint angles in degrees (x, y, z) and a lift in pixels. Minus x swings a limb forward."""
    s = math.sin; w = 2*math.pi; d = {}; up = 0
    if n in ('walk', 'run'):
        A, D, kn = (37, .5, 52) if n == 'walk' else (45, 1/3, 116); h = t*STEP[n][1] if steps is None else steps; q = s(math.pi*h+math.pi/2); c = s(math.pi*h)  # D: part of the cycle a foot stands
        def leg(p):  # hip and knee: the foot goes back in a straight line while it stands, then swings forward with a bent knee
            p %= 1; k = (p-D)/(1-D); return (-math.degrees(math.asin((1-2*p/D)*s(math.radians(A)))), 0) if p < D else (A*math.cos(math.pi*k), kn*s(math.pi*k**(.75 if n == 'walk' else 1)))
        (r, rk), (l, lk) = leg(h/2), leg(h/2+.5); p = h/2 % .5; up = 12*math.cos(math.radians(r if h/2 % 1 < D else l))-12 if p < D else 12*math.cos(math.radians(A))-12+3.2*s(math.pi*(p-D)/(.5-D)); f = -22 if n == 'walk' else -65
        d = {'right_leg': (r, 0, 0), 'left_leg': (l, 0, 0), 'right_shin': (rk, 0, 0), 'left_shin': (lk, 0, 0), 'right_arm': (A*.9*q, 0, -4), 'left_arm': (-A*.9*q, 0, 4), 'right_fore': (f, 0, 0), 'left_fore': (f, 0, 0), 'body': (3 if n == 'walk' else 13, 5*q, 0), 'head': (-2 if n == 'walk' else -11, -4*q, 0)}
    else:
        b = s(t*2.4); d = {'right_arm': (0, 0, -4-2*b), 'left_arm': (0, 0, 4+2*b), 'right_fore': (-9, 0, 0), 'left_fore': (-9, 0, 0), 'head': (2*b, 7*s(t*1.3), 0), 'body': (.8*b, 0, 0)}
        if n == 'wave': d.update(right_arm=(0, 0, -150), right_fore=(0, 0, 28*s(t*w*2.2)-10), head=(-6, 0, -6))
        if n == 'cheer': d.update(right_arm=(-168+8*s(t*w*2), 0, -14), left_arm=(-168-8*s(t*w*2), 0, 14), right_fore=(-12, 0, 0), left_fore=(-12, 0, 0), head=(-18, 0, 0)); up = 5*abs(s(t*w*1.1))
        if n == 'sit': d.update(right_leg=(-86, 9, 0), left_leg=(-86, -9, 0), right_shin=(82, 0, 0), left_shin=(82, 0, 0), right_arm=(-18, 0, -5), left_arm=(-18, 0, 5)); up = -9.5
        if n == 'fly': d.update(root=(72, 0, 0), right_arm=(-172, 0, -6), left_arm=(18, 0, 14), right_leg=(8+7*b, 0, 0), left_leg=(-3-7*b, 0, 0), right_shin=(14, 0, 0), left_shin=(24, 0, 0), head=(-52, 0, 0))
        if n == 'hold': d.update(right_arm=(-58, 22, 0), left_arm=(-58, -22, 0), right_fore=(-26, 0, 0), left_fore=(-26, 0, 0), head=(16, 0, 0))
        if n == 'carry': d.update(right_arm=(-14, 0, -7), left_arm=(-14, 0, 7), right_fore=(-46, 0, 0), left_fore=(-46, 0, 0), head=(3+1.5*b, 5*s(t*1.1), 0), body=(1.5, 0, 0))
        if n == 'reach': d.update(right_arm=(-96, 0, 0), right_fore=(-6, 0, 0), head=(-4, 0, 0), body=(5, -12, 0))
        if n == 'mine': q = (t*LIFE.SWING) % 1; d.update(right_arm=(-125+95*sm(q*2.2)-95*sm((q-.5)*2), -8, 0), right_fore=(-20, 0, 0), body=(6, 10*s(q*w), 0), head=(8, 0, 0))
        if n == 'sleep': d.update(root=(-90, 0, 0), head=(0, 0, 0))
        if n == 'look_up': d.update(head=(-34, 0, 0), body=(-4, 0, 0))
    return d, up
STEP = {'walk': (24*math.sin(math.radians(37))*PX, 1.9), 'run': (36*math.sin(math.radians(45))*PX, 2.7)}  # blocks per step for a player of size 1, and steps per second on the spot
def stride(p, t):
    """Steps taken so far. On a path the ground covered sets the step, so the standing foot does not slide; on the spot time does."""
    n = 0
    for a, b in zip(p['keys'], p['keys'][1:]):
        if t <= a['t']: break
        q = a.get('pose', 'idle')
        if q not in STEP: continue
        L, f = STEP[q]; d = math.dist(a['at'][::2], b['at'][::2])/(L*a.get('scale', p.get('scale', 1))); T = max(b['t']-a['t'], 1e-6); u = min((t-a['t'])/T, 1); n += d*sm(u) if d/T > .4 else T*u*f
    return n
def footsteps(p):
    """Times at which a foot lands, for the sound."""
    o = []; K = p['keys']; last = math.floor(stride(p, K[0]['t']))
    for i in range(int((K[-1]['t']-K[0]['t'])*120)+1):
        t = K[0]['t']+i/120; k = math.floor(stride(p, t))
        if k > last: o.append(round(t, 3)); last = k
    return o
def blend(d0, d1):
    """Seconds from one pose to the next: a long way takes longer."""
    return .2+.0017*max([abs(x-y) for j in {**d0, **d1} for x, y in zip(d0.get(j, (0, 0, 0)), d1.get(j, (0, 0, 0)))]+[0])
def ease_over(x):
    """0 to 1 with a small swing past the end, like an arm that has weight."""
    x = min(max(x, 0), 1); return sm(x)+.32*x*x*(1-x)*math.sin(math.pi*x)
def player_at(p, t):
    """Place, turn, joint angles and size of a player at time t, blended between keys."""
    K = p['keys']; a, b, u = span(K, t); k = sm(u); at = np.array(a['at'], float)*(1-k)+np.array(b['at'], float)*k; at[1] += b.get('hop', 0)*math.sin(math.pi*u); y0, y1 = a.get('yaw', 0), b.get('yaw', 0); yaw = y0+((y1-y0+180) % 360-180)*k; i = K.index(a); cur = a.get('pose', 'idle'); prv = K[i-1].get('pose', 'idle') if i else cur; n = stride(p, t); (d1, u1), (d0, u0) = pose(cur, t, n), pose(prv, t, n); x = (t-a['t'])/blend(d0, d1) if i else 1; J = {}
    for j in {**d0, **d1}:  # the body leads, the lower arms and shins follow
        m = ease_over(x*1.25-(.25 if j.endswith(('fore', 'shin')) else .12 if j.endswith(('arm', 'leg')) else 0)); J[j] = tuple(np.array(d0.get(j, (0, 0, 0)))*(1-m)+np.array(d1.get(j, (0, 0, 0)))*m)
    m = sm(x); s0, s1 = a.get('scale', p.get('scale', 1)), b.get('scale', p.get('scale', 1)); return at, yaw, J, u0*(1-m)+u1*m, s0+(s1-s0)*k
# ---------- Blender ----------
def lin(c): return tuple(v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in c)
def build(work, scale=100):
    """Runs inside Blender. Clears the open file, then makes the film from the baked data."""
    import bpy
    from mathutils import Matrix, Vector, Euler
    J = json.load(open(os.path.join(work, 'scene.json'), encoding='utf-8')); P, I = J['plan'], J['info']; Z = np.load(os.path.join(work, 'scene.npz')); bpy.ops.wm.read_factory_settings(use_empty=True); S = bpy.context.scene; F = P.get('fps', 30); N_ = round(P['seconds']*F); C = S.collection.objects; B = lambda v: (v[0], -v[2], v[1]); fr = lambda t: 1+t*F
    # fog and sky colours are shared, so one set of keys drives everything
    fog = bpy.data.node_groups.new('Air', 'ShaderNodeTree'); fog.interface.new_socket('In', in_out='INPUT', socket_type='NodeSocketShader'); al_ = fog.interface.new_socket('Alpha', in_out='INPUT', socket_type='NodeSocketFloat'); al_.default_value = 1; fog.interface.new_socket('Out', in_out='OUTPUT', socket_type='NodeSocketShader'); n = fog.nodes; k = fog.links; gi, go, cd, mr, mx, em = (n.new(x) for x in ('NodeGroupInput', 'NodeGroupOutput', 'ShaderNodeCameraData', 'ShaderNodeMapRange', 'ShaderNodeMixShader', 'ShaderNodeEmission')); FG = P.get('fog', [80, 330, .8]); mr.inputs['From Min'].default_value, mr.inputs['From Max'].default_value, mr.inputs['To Max'].default_value = FG; k.new(cd.outputs['View Distance'], mr.inputs['Value']); mu_ = n.new('ShaderNodeMath'); mu_.operation = 'MULTIPLY'; k.new(mr.outputs[0], mu_.inputs[0]); k.new(gi.outputs[1], mu_.inputs[1]); k.new(mu_.outputs[0], mx.inputs[0]); k.new(gi.outputs[0], mx.inputs[1]); k.new(em.outputs[0], mx.inputs[2]); k.new(mx.outputs[0], go.inputs[0])
    mats = {}; cloudcol = []; starsm = None
    def lines(tree, how='LINEAR'):
        for c in tree.animation_data.action.layers[0].strips[0].channelbags[0].fcurves:
            for q in c.keyframe_points: q.interpolation = how
    def mat(t, glow):
        nonlocal starsm
        key = (t, round(glow, 2))
        if key in mats: return mats[key]
        nm, al = I['textures'][t]; m = bpy.data.materials.new(f'{nm} {glow:.2f}'); m.use_nodes = True; T = m.node_tree; n, k = T.nodes, T.links; b = n['Principled BSDF']; o = n['Material Output']; b.inputs['Roughness'].default_value = .86; b.inputs['Specular IOR Level'].default_value = .22; vc = n.new('ShaderNodeVertexColor'); vc.layer_name = 'Col'; col = vc.outputs['Color']
        if t in I['sway'] and P.get('wind', 1):                 # leaves and plants move in the wind: more at the top than at the root
            g_ = n.new('ShaderNodeTexCoord'); dt = n.new('ShaderNodeVectorMath'); dt.operation = 'DOT_PRODUCT'; dt.inputs[1].default_value = (.55, .8, .35); k.new(g_.outputs['Object'], dt.inputs[0]); cx = n.new('ShaderNodeCombineXYZ'); vd = n.new('ShaderNodeVectorDisplacement'); vd.space = 'OBJECT'; vd.inputs['Midlevel'].default_value = 0; vd.inputs['Scale'].default_value = 1; m.displacement_method = 'DISPLACEMENT'
            for ax, hz, am in (('X', .42, .10), ('Y', .31, .07)):
                ad = n.new('ShaderNodeMath'); k.new(dt.outputs['Value'], ad.inputs[0]); r_ = max(1, round(P['seconds']*hz)); ad.inputs[1].default_value = 0; ad.inputs[1].keyframe_insert('default_value', frame=1); ad.inputs[1].default_value = math.tau*r_; ad.inputs[1].keyframe_insert('default_value', frame=N_+1); sn = n.new('ShaderNodeMath'); sn.operation = 'SINE'; k.new(ad.outputs[0], sn.inputs[0]); mw = n.new('ShaderNodeMath'); mw.operation = 'MULTIPLY'; k.new(sn.outputs[0], mw.inputs[0]); k.new(vc.outputs['Alpha'], mw.inputs[1]); ms = n.new('ShaderNodeMath'); ms.operation = 'MULTIPLY'; ms.inputs[1].default_value = am*P.get('wind', 1); k.new(mw.outputs[0], ms.inputs[0]); k.new(ms.outputs[0], cx.inputs[ax])
            k.new(cx.outputs[0], vd.inputs['Vector']); k.new(vd.outputs[0], o.inputs['Displacement']); lines(T)
        if not nm.startswith('*') or 'skin' in nm or 'pic' in nm:
            im = n.new('ShaderNodeTexImage'); im.image = bpy.data.images.load(os.path.join(os.path.abspath(work), 'tex', f'{t}.png'), check_existing=True); im.interpolation = 'Closest'; im.extension = 'EXTEND'
            if 'pic' in nm: im.interpolation = 'Linear'
            if str(t) in I['move']:                             # a strip of frames: the picture jumps from one to the next, as in the game
                c_, bt = I['move'][str(t)]; uv_ = n.new('ShaderNodeUVMap'); uv_.uv_map = 'UV'; va = n.new('ShaderNodeVectorMath'); va.operation = 'MULTIPLY_ADD'; va.inputs[1].default_value = (1, .998/c_, 1); k.new(uv_.outputs[0], va.inputs[0]); k.new(va.outputs[0], im.inputs['Vector'])
                for s_, f_ in bt: va.inputs[2].default_value = (0, 1-(f_+.999)/c_, 0); va.inputs[2].keyframe_insert('default_value', index=1, frame=1+s_*F)
                lines(T, 'CONSTANT')
            mu = n.new('ShaderNodeMix'); mu.data_type = 'RGBA'; mu.blend_type = 'MULTIPLY'; mu.inputs[0].default_value = 1; A, B_ = [i for i in mu.inputs if i.type == 'RGBA']; k.new(im.outputs['Color'], A); k.new(col, B_); col = [q for q in mu.outputs if q.type == 'RGBA'][0]
            if al: k.new(im.outputs['Alpha'], b.inputs['Alpha'])
            if 'water' in nm: b.inputs['Roughness'].default_value = .08; b.inputs['Specular IOR Level'].default_value = .6
        if nm == '*cloud': mm = n.new('ShaderNodeRGB'); cloudcol.append(mm.outputs[0]); col = mm.outputs[0]; k.new(col, b.inputs['Emission Color']); b.inputs['Emission Strength'].default_value = .34
        k.new(col, b.inputs['Base Color'])
        if glow: k.new(col, b.inputs['Emission Color']); b.inputs['Emission Strength'].default_value = glow*(1 if nm == '*flat' else P.get('lamp_glow', 3.2))
        g = n.new('ShaderNodeGroup'); g.node_tree = fog; g.inputs[1].default_value = 1; k.new(b.outputs[0], g.inputs[0]); [k.new(l.from_socket, g.inputs[1]) for l in list(b.inputs['Alpha'].links)]; k.new(g.outputs[0], o.inputs['Surface']); mats[key] = m; return m
    data = {}
    def mesh(n, grp=None):
        if (n, grp) in data: return data[n, grp]
        v, u, t, c, e, g, sw_ = (Z[f'{n}/{q}'] for q in 'vutcegw')
        if grp is not None: q = g == grp; v, u, t, c, e, sw_ = v[q], u[q], t[q], c[q], e[q], sw_[q]
        if not len(v): return None
        w = v.reshape(-1, 3); me = bpy.data.meshes.new(n); me.vertices.add(len(w)); me.vertices.foreach_set('co', np.stack([w[:, 0], -w[:, 2], w[:, 1]], 1).ravel()); me.loops.add(len(w)); me.loops.foreach_set('vertex_index', np.arange(len(w), dtype=np.int32).reshape(-1, 4)[:, ::-1].ravel()); me.polygons.add(len(v)); me.polygons.foreach_set('loop_start', np.arange(0, len(w), 4, dtype=np.int32)); keys = sorted(set(zip(t.tolist(), np.round(e, 2).tolist()))); [me.materials.append(mat(*q)) for q in keys]; ix = {q: i for i, q in enumerate(keys)}; me.polygons.foreach_set('material_index', np.array([ix[q] for q in zip(t.tolist(), np.round(e, 2).tolist())], np.int32)); uv = me.uv_layers.new(name='UV'); q = u.copy(); q[..., 1] = 1-q[..., 1]; uv.data.foreach_set('uv', q[:, ::-1].ravel()); a = me.color_attributes.new('Col', 'FLOAT_COLOR', 'CORNER'); L = np.ones((len(v), 4, 4), np.float32); cc = c[:, ::-1]; L[..., :3] = np.where(cc <= .04045, cc/12.92, ((cc+.055)/1.055)**2.4); L[..., 3] = sw_[:, ::-1]; a.data.foreach_set('color', L.ravel()); me.update(calc_edges=True); me.validate(); data[n, grp] = me; return me
    def put(nm, me, parent=None, at=(0, 0, 0)): o = bpy.data.objects.new(nm, me); C.link(o); o.parent = parent; o.location = B(at); return o
    def track(o, path, frames, values, kind=1):
        """Write whole curves at once. values: one row per frame. kind: 0 jump, 1 straight, 2 smooth."""
        V = np.asarray(values, np.float32); V = V[:, None] if V.ndim == 1 else V; o.animation_data_create(); a = o.animation_data.action
        if a is None: a = bpy.data.actions.new(o.name); o.animation_data.action = a
        for i in range(V.shape[1]):
            if len(frames) > 2 and np.ptp(V[:, i]) < 1e-7 and path not in ('scale',): fs, v = np.float32([1]), V[:1, i]
            else: fs, v = np.asarray(frames, np.float32), V[:, i]
            c = a.fcurve_ensure_for_datablock(o, path, index=i); c.keyframe_points.add(len(fs)); c.keyframe_points.foreach_set('co', np.stack([fs, v], 1).ravel()); c.keyframe_points.foreach_set('interpolation', np.full(len(fs), kind, np.int32)); c.update()
    def step(o, T, kind=0): track(o, 'scale', [fr(t) for t, _ in T], [[max(s, .0001)]*3 for _, s in T], kind)
    FR = np.arange(N_+1)+1
    CUT = [int(math.ceil(k['t']*F-1e-6)) for k in P['camera'] if k.get('move') == 'still' and k['t'] < P['seconds']]      # first frame after each hidden cut
    def hold_cuts(o):                                           # what jumps with a cut must not be smeared by motion blur
        for c in o.animation_data.action.layers[0].strips[0].channelbags[0].fcurves:
            if len(c.keyframe_points) == N_+1:
                for f in CUT: c.keyframe_points[max(0, f-1)].interpolation = 'CONSTANT'
    roots = {}
    for i, s in enumerate(P['sets']):
        r = put('Set '+s.get('name', str(i)), None, None, s.get('at', (0, 0, 0))); r.rotation_euler[2] = math.radians(s.get('yaw', 0)); r.scale = [s.get('scale', 1)]*3; roots[s.get('name', str(i))] = r; gs = np.unique(Z[f'set{i}/g']); sw, gw = s.get('swap'), s.get('grow')
        for g in gs:
            o = put(f'Blocks {i} {g}', mesh(f'set{i}', int(g)), r)
            if sw and g: j = (g-1) % 16; t = sw['start']+(sw['end']-sw['start'])*j/15; step(o, [(0, 1 if g <= 16 else 0), (t, 0 if g <= 16 else 1)])
            if gw and g:
                t = gw['start']+(gw['end']-gw['start'])*(g-1)/15; step(o, [(0, 0), (t, 1)])
                track(o, 'location', [fr(t), fr(t+.1), fr(t+.2)], [(0, 0, 2.5), (0, 0, .3), (0, 0, 0)])
        for q, (x, y, z, e) in enumerate(I['sets'][i]['lamps']): l = bpy.data.lights.new('Lamp', 'POINT'); l.use_shadow = q < s.get('lamp_shadows', 6); l.energy = 60*e*s.get('scale', 1)**2*s.get('lamp_power', 1); l.color = (1, .66, .34); l.shadow_soft_size = .3; put('Lamp', l, r, (x, y+.1, z)); rr = random.Random(q+i); ph = [(rr.randint(3, 9), rr.random()*6.3) for _ in range(3)]; fl = np.arange(0, N_+1, 3); track(l, 'energy', fl+1, l.energy*(1+.05*sum(np.sin(fl/N_*math.tau*a*max(1, round(P['seconds']/5))+b) for a, b in ph)))
        if s.get('keys'):
            X = []
            for q in range(N_+1): a, b, u = span(s['keys'], q/F); m = sm(u); X.append((*B(np.array(a['at'], float)*(1-m)+np.array(b['at'], float)*m), a.get('scale', 1)*(1-m)+b.get('scale', 1)*m, math.radians(a.get('yaw', 0)*(1-m)+b.get('yaw', 0)*m)))
            X = np.array(X); sh = s.get('show', [0, P['seconds']+1]); X[:, 3] = [v if sh[0]-1e-6 <= q/F < sh[1]-1e-6 else .0001 for q, v in enumerate(X[:, 3])]; track(r, 'location', FR, X[:, :3]); track(r, 'scale', FR, X[:, [3, 3, 3]]); track(r, 'rotation_euler', FR, np.stack([X[:, 4]*0, X[:, 4]*0, X[:, 4]], 1)); hold_cuts(r)
        if s.get('show') and not s.get('keys'): step(r, [(0, 0), (s['show'][0], s.get('scale', 1)), (s['show'][1], 0)] if s['show'][0] > 0 else [(0, s.get('scale', 1)), (s['show'][1], 0)])
    eul = lambda a: Euler((math.radians(a[0]), -math.radians(a[2]), math.radians(a[1])), 'YXZ')
    for i, p in enumerate(P.get('players', [])):
        par = roots.get(p.get('on')); r = put('Player '+p.get('name', str(i)), None, par); hip = put('Hip', None, r, (0, 12*PX, 0)); O = {}; parts = I['players'][i]
        for n in ('body', 'head', 'right_arm', 'right_fore', 'left_arm', 'left_fore', 'right_leg', 'right_shin', 'left_leg', 'left_shin'): pv, pa = parts[n]; q = parts[pa][0] if pa else (0, 12, 0); O[n] = put(n, mesh(f'player{i}_{n}'), O[pa] if pa else hip, [(a-b)*PX for a, b in zip(pv, q)]); O[n].rotation_mode = 'YXZ'
        hip.rotation_mode = 'YXZ'; a0, a1 = p.get('show', [0, P['seconds']+1])
        X = {'l': [], 'r': [], 's': [], 'hl': [], 'hr': [], **{n: [] for n in O}}
        for q in range(N_+1):
            t = q/F; at, yaw, Jn, up, sc = player_at(p, t); X['l'].append(B(at)); X['r'].append((0, 0, math.radians(yaw))); X['s'].append([sc if a0 <= t < a1 else .0001]*3); X['hl'].append(B((0, (12+up)*PX, 0))); X['hr'].append(tuple(eul(Jn.get('root', (0, 0, 0))))); [X[n].append(tuple(eul(Jn.get(n, (0, 0, 0))))) for n in O]
        track(r, 'location', FR, X['l']); track(r, 'rotation_euler', FR, X['r']); track(r, 'scale', FR, X['s']); track(hip, 'location', FR, X['hl']); track(hip, 'rotation_euler', FR, X['hr']); [track(o, 'rotation_euler', FR, X[n]) for n, o in O.items()]; [hold_cuts(o) for o in (r, hip, *O.values())]
    names = {s.get('name', str(i)): s for i, s in enumerate(P['sets'])}; SL = P['sets']
    def there(s, p):                                            # a point of a place in film coordinates
        if s is None: return np.array(p, float)
        y = math.radians(s.get('yaw', 0)); x, h, z = np.array(p, float)*s.get('scale', 1); return np.array([x*math.cos(y)+z*math.sin(y), h, -x*math.sin(y)+z*math.cos(y)])+s.get('at', (0, 0, 0))
    seen = lambda s, t: s is None or 'show' not in s or s['show'][0] <= t < s['show'][1]
    for q in I['bits']:                                         # small flat pieces that always face the camera
        s = SL[q['set']] if q['set'] is not None else None; z = s.get('scale', 1) if s else 1; J_ = range(int(len(q['path'])*F/30)); X = {}
        for j in J_:
            f = int(round(q['t']*F))+j
            if f > N_ and not q.get('wrap'): break
            t = (f % N_)/F; e = min(len(q['path'])-1, int(j*30/F)); X.setdefault(f//N_, []).append((f % N_, there(s, q['path'][e]), q['size'][e]*z*seen(s, t)))
        for run_ in X.values():
            if not run_: continue
            o = put('Bit', mesh(q['mesh'])); o.rotation_mode = 'QUATERNION'; fs = [v[0]+1 for v in run_]; P_ = [Vector(B(v[1])) for v in run_]; track(o, 'location', fs, [tuple(v) for v in P_]); track(o, 'rotation_quaternion', fs, [tuple((Vector(B(view(P['camera'], (f-1)/F)[0]))-v).to_track_quat('-Y', 'Z')) for f, v in zip(fs, P_)]); track(o, 'scale', [fs[0]-1, *fs, fs[-1]+1], [[.0001]*3]+[[max(.0001, v[2])]*3 for v in run_]+[[.0001]*3], 0)
    for m in I['digs']:
        s = SL[m['set']]; r = roots[s.get('name', str(m['set']))]; j = m['id']; o = put('Mined block', mesh(f'dig{j}'), r); C_ = m['cracks']; step(o, [(0, 1), (m['end'], 0)]+([(m['back'], 1)] if m.get('back') else []))
        for a, (t, n_) in enumerate(C_): c = put(f'Crack {n_}', mesh(f'crack{j}_{n_}'), r); step(c, [(0, 0), (t, 1), (C_[a+1][0] if a+1 < len(C_) else m['end'], 0)])
        if m['drop']:                                           # the item hops out, turns on the ground and flies to the player
            o = put('Drop', mesh(f'drop{j}')); X = []; g0 = m['floor']+.28; who = next((p for p in P['players'] if p.get('name') == m['by']), None) if m['by'] else None
            for q in range(N_+1):
                t = q/F; d = t-m['end']; h = max(g0+.06*math.sin(t*3), m['mid'][1]+1.9*d-6*d*d) if d < .7 else g0+.06*math.sin(t*3); p = there(s, (m['mid'][0]+.12*min(d, .5), h, m['mid'][2]+.3*min(max(d, 0), .5))); u = min(1, max(0, (t-m['take'])/.16)); p = p*(1-u*u)+(player_at(who, t)[0]+np.array((0, .9*who.get('scale', 1), 0)))*u*u if who else p; X.append((*B(p), s.get('scale', 1)*(1-.5*u) if d >= 0 and (u < 1 or not who) else .0001, t*2.2))
            X = np.array(X); track(o, 'location', FR, X[:, :3]); track(o, 'scale', FR, X[:, [3, 3, 3]], 0); track(o, 'rotation_euler', FR, np.stack([X[:, 4]*0, X[:, 4]*0, X[:, 4]], 1))
    for i, m in enumerate(P.get('animals', [])):
        r = put('Animal '+m['kind'], None, roots.get(m.get('on'))); parts = I['animals'][i]; O = {n: put(n, mesh(f'animal{i}_{n}'), r, [v*PX for v in pv]) for n, pv in parts.items()}; X = {n: [] for n in ('l', 'r', 's', *O)}; a0, a1 = m.get('show', [0, P['seconds']+1])
        for q in range(N_+1):
            t = q/F; at, yaw, sc, Jn, drop = LIFE.animal_at(m, t); X['l'].append(B(at)); X['r'].append((0, 0, math.radians(yaw))); X['s'].append([sc if a0 <= t < a1 else .0001]*3)
            for n in O: X[n].append((*eul(Jn.get(n, (0, 0, 0))), (parts['head'][1]+drop)*PX))
        track(r, 'location', FR, X['l']); track(r, 'rotation_euler', FR, X['r']); track(r, 'scale', FR, X['s'])
        for n, o in O.items():
            o.rotation_mode = 'YXZ'; V = np.array(X[n]); track(o, 'rotation_euler', FR, V[:, :3])
            if n == 'head': track(o, 'location', FR, np.stack([V[:, 0]*0+o.location.x, V[:, 0]*0+o.location.y, V[:, 3]], 1))
    for i, d in enumerate(P.get('decals', [])):
        o = put('Decal', mesh(f'decal{i}'), roots.get(d.get('on')), d['at']); up = {'up': -90, 'down': 90}.get(d.get('side'), d.get('pitch', 0)); o.rotation_mode = 'XYZ'; o.rotation_euler = (math.radians(up), 0, math.radians(d.get('yaw', 0)))
        if 'start' in d or 'end' in d: t0, t1 = d.get('start', 0), d.get('end', P['seconds']+1); step(o, ([(0, 0)] if t0 > 0 else [])+[(t0, 1), (t1, 0)])
    for i, w in enumerate(P.get('words', [])):
        r = put('Word '+w['text'], None, roots.get(w.get('on')), w['at']); r.rotation_euler = (math.radians(w.get('pitch', 0)), 0, math.radians(w.get('yaw', 0))); L = I['words'][i]; lag = 0 if w['start'] <= 0 else min(.05, .3/max(1, L)) if w.get('style') != 'script' else .5/L; amb = random.Random(i)
        for j in range(L):
            o = put(w['text'][:1], mesh(f'word{i}_{j}'), r); t = w['start']+j*lag; T = [(t, .3), (t+.05, 1.12), (t+.12, 1)] if w.get('style') != 'script' else [(t, 1)]
            K = ([(0, 0), (t-1/F, 0)]+T if t > 0 else [(0, 1)])+([(w['end']-.07, 1), (w['end'], 0)] if w['end'] < P['seconds']-.01 else []); step(o, K, 1)
            if w.get('bob', True): Y = np.arange(int((w['end']-w['start'])*8)+2)/8; track(o, 'location', [fr(w['start']+y) for y in Y], [(0, 0, w.get('size', .15)*.4*math.sin(y*5.2+j*.7)) for y in Y])
    for i, s in enumerate(P.get('sprites', [])):
        o = put('Sprite', mesh(f'sprite{i}'), roots.get(s.get('on')), s['at']); a, b = s.get('start', 0), s.get('end', P['seconds']+1); z = s.get('size', 1); K = s.get('keys')
        X = []
        for q in range(N_+1):
            t = q/F; v = sm((t-a)/.12)*(1-sm((t-b+.1)/.1)) if a > 0 else 1-sm((t-b+.1)/.1); c, d, u = span(K, t) if K else (s, s, 0); m = u if s.get('steady') else sm(u); at = np.array(c['at'], float)*(1-m)+np.array(d['at'], float)*m; at[1] += 0 if K else s.get('float', .08)*math.sin(t*3+i); X.append((*B(at), max(.0001, z*v), math.radians(s.get('pitch', 0)), math.radians(s.get('roll', 0)), math.radians(s.get('yaw', 0)+s.get('spin', 0)*t)))
        X = np.array(X); track(o, 'location', FR, X[:, :3]); track(o, 'scale', FR, X[:, [3, 3, 3]]); track(o, 'rotation_euler', FR, X[:, 4:])
    cl = P.get('clouds', {}); R = random.Random(3); CE = cl.get('centres', [(0, 0, 0)]); ce = CE[0]
    for ce in CE:
        for q in range(cl.get('count', 46)):
            a = R.uniform(0, math.tau); d = R.uniform(cl.get('near', 42), 150); o = put('Cloud', mesh(f'cloud{q % 4}'), None, (ce[0]+math.sin(a)*d, ce[1]+R.uniform(cl.get('low', 2), cl.get('high', 60)), ce[2]+math.cos(a)*d)); o.scale = [R.uniform(.6, 1.7)]*3; o.rotation_euler[2] = R.choice((0, math.pi/2))
            if not P.get('loop', True): track(o, 'delta_location', [1, N_], [(0, 0, 0), (P['seconds']*.5, 0, 0)])
        if cl.get('sea', True): put('Cloud sea', mesh('sea'), None, (ce[0], ce[1]+cl.get('sea_y', -26), ce[2]))
    ce = CE[0]
    cd = bpy.data.cameras.new('Camera'); cam = put('Camera', cd); S.camera = cam; cd.sensor_fit = 'VERTICAL'; cd.sensor_height = 24; cd.clip_end = 900; cd.clip_start = .05; cam.rotation_mode = 'QUATERNION'; last = None
    X = []
    for q in range(N_+1): p, l, le = view(P['camera'], q/F); r = Vector(B(l-p)).to_track_quat('-Z', 'Y'); r = -r if last and last.dot(r) < 0 else r; last = r.copy(); X.append((*B(p), *r, le))
    X = np.array(X); cam.rotation_quaternion = X[0, 3:7]; cam.location = X[0, :3]; cd.lens = X[0, 7]
    for o, path, x in ((cam, 'location', X[:, :3]), (cam, 'rotation_quaternion', X[:, 3:7]), (cd, 'lens', X[:, 7:])):
        track(o, path, FR, x)
    hold_cuts(cam); hold_cuts(cd)
    wo = bpy.data.worlds.new('Sky'); S.world = wo; wo.use_nodes = True; n = wo.node_tree.nodes; k = wo.node_tree.links; bg = n['Background']; tc, se, mr, mx = (n.new(x) for x in ('ShaderNodeTexCoord', 'ShaderNodeSeparateXYZ', 'ShaderNodeMapRange', 'ShaderNodeMix')); mr.inputs['From Min'].default_value = -.05; mr.inputs['From Max'].default_value = .34; mx.data_type = 'RGBA'; A, B_ = [i for i in mx.inputs if i.type == 'RGBA']; k.new(tc.outputs['Generated'], se.inputs[0]); k.new(se.outputs['Z'], mr.inputs['Value']); k.new(mr.outputs[0], mx.inputs[0]); k.new([o for o in mx.outputs if o.type == 'RGBA'][0], bg.inputs['Color'])
    sd = bpy.data.lights.new('Sun', 'SUN'); su = put('Sun', sd); su.rotation_euler = (math.radians(P.get('sun', [46, 32])[0]), 0, math.radians(P.get('sun', [46, 32])[1])); sd.angle = .025
    sm_ = bpy.data.materials.new('Stars'); sm_.use_nodes = True; sb = sm_.node_tree.nodes['Principled BSDF']; sb.inputs['Base Color'].default_value = (0, 0, 0, 1); sb.inputs['Emission Color'].default_value = (.8, .88, 1, 1); V, Fc = [], []
    for q in range(260):
        d = Vector((R.gauss(0, 1), R.gauss(0, 1), abs(R.gauss(0, 1))+.12)).normalized(); r = d.to_track_quat('Z', 'Y'); z = R.uniform(.5, 1.4); Fc.append(range(len(V), len(V)+4)); V += [d*620+r@Vector((a*z, b*z, 0)) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    me = bpy.data.meshes.new('Stars'); me.from_pydata(V, [], [list(f) for f in Fc]); me.materials.append(sm_); so = put('Stars', me); so.location = B(ce)
    for q in P['sky']:
        f = fr(q['t']); top, hor, e, c, cc, amb, st = SKY[q['look']]; B_.default_value = (*lin(rgb(top)), 1); A.default_value = (*lin(rgb(hor)), 1); em.inputs[0].default_value = (*lin(rgb(hor)), 1); bg.inputs['Strength'].default_value = amb; sd.energy = e; sd.color = lin(rgb(c)); sb.inputs['Emission Strength'].default_value = st*3; so.scale = [1 if st else .001]*3
        for s in (A, B_, em.inputs[0], bg.inputs['Strength'], sb.inputs['Emission Strength']): s.keyframe_insert('default_value', frame=f)
        for s in cloudcol: s.default_value = (*lin(rgb(cc)), 1); s.keyframe_insert('default_value', frame=f)
        so.keyframe_insert('scale', frame=f); sd.keyframe_insert('energy', frame=f); sd.keyframe_insert('color', frame=f)
    r = S.render; r.engine = 'BLENDER_EEVEE'; S.eevee.taa_render_samples = P.get('samples', 32); S.eevee.shadow_pool_size = '2048'; r.use_motion_blur = P.get('motion_blur', True); r.motion_blur_shutter = P.get('shutter', .5); r.motion_blur_position = 'START'; S.eevee.use_raytracing = P.get('raytracing', True); r.resolution_x, r.resolution_y, r.resolution_percentage = 1080, 1920, scale; r.fps = F; S.frame_start = 1; S.frame_end = N_; S.view_settings.view_transform = P.get('view', 'Standard'); S.view_settings.exposure = P.get('exposure', 0); r.image_settings.file_format = 'PNG'; r.image_settings.compression = 15; return S
def inside(argv):
    import bpy
    work, out, scale, frames, save = argv; S = build(work, int(scale))
    if save != '-': bpy.ops.file.pack_all(); bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(save))
    for i in json.loads(frames):
        S.frame_set(i+1); S.render.filepath = os.path.join(os.path.abspath(out), f'{i:05}.png'); bpy.ops.render.render(write_still=True)
def find_blender():
    for c in (os.environ.get('BLENDER', ''), *sorted(glob.glob('C:/Program Files/Blender Foundation/Blender */blender.exe'), reverse=True), '/Applications/Blender.app/Contents/MacOS/Blender', shutil.which('blender') or ''):
        if c and os.path.exists(c): return c
    raise OSError('Blender not found. Pass --blender PATH')
LOOK = "format=gbrp,split[a][b];[b]curves=all='0/0 0.74/0 1/1',gblur=sigma={s}[c];[a][c]blend=all_mode=screen:all_opacity=0.42,format=gbrp"
def own(work):
    """Make the work folder. Refuse a folder with frames or tex that this tool did not make, because both get emptied."""
    mark = os.path.join(work, '.block-film-work')
    if not os.path.exists(mark) and any(os.path.exists(os.path.join(work, d)) for d in ('frames', 'tex')): raise OSError(f'{work} holds a frames or tex folder this tool did not make. Choose an empty --work folder')
    os.makedirs(work, exist_ok=True); open(mark, 'w').close(); return work
def run(P, a, frames, scale):
    work = own(a.work or os.path.splitext(os.path.abspath(a.out))[0]+'_work'); r = bake(P, work); print('baked', r); fd = os.path.join(work, 'frames'); shutil.rmtree(fd, ignore_errors=True); os.makedirs(fd); n = max(1, min(getattr(a, 'jobs', 1), len(frames))); bl = a.blender or find_blender(); ps = []
    for j in range(n):
        part = frames[len(frames)*j//n:len(frames)*(j+1)//n]; log = open(os.path.join(work, f'blender{j}.log'), 'w'); ps.append((subprocess.Popen([bl, '-b', '--factory-startup', '--python-exit-code', '3', '--python', os.path.abspath(__file__), '--', '@inside', work, fd, str(scale), json.dumps(part), (getattr(a, 'save', None) or '-') if j == 0 else '-'], stdout=log, stderr=subprocess.STDOUT), log))
    bad = [p.wait() for p, _ in ps]; [l.close() for _, l in ps]; miss = [i for i in frames if not os.path.exists(os.path.join(fd, f'{i:05}.png'))]
    if any(bad) or miss: raise OSError(f'Blender stopped, {len(miss)} frames missing. '+open(os.path.join(work, 'blender0.log'), errors='replace').read()[-900:])
    return fd
def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest='c', required=True); q.add_parser('check').add_argument('plan')
    for c in ('sheet', 'render'):
        s = q.add_parser(c); s.add_argument('plan'); s.add_argument('out'); s.add_argument('--blender'); s.add_argument('--ffmpeg', default='ffmpeg'); s.add_argument('--work'); s.add_argument('--scale', type=int, default=100 if c == 'render' else 30)
        if c == 'sheet': s.add_argument('--at', required=True); s.add_argument('--cols', type=int, default=6)
        else: s.add_argument('--jobs', type=int, default=3); s.add_argument('--range', type=int, nargs=2); s.add_argument('--save')
    a = p.parse_args(argv)
    try:
        P = json.load(open(a.plan, encoding='utf-8')); P['_dir'] = os.path.dirname(os.path.abspath(a.plan)); r = check(P); f = sum(x[0] == 'FAIL' for x in r)
        if a.c == 'check' or f: [print(*x, sep=' | ') for x in r]; print(f'{f} FAIL, {len(r)-f} WARN'); return int(f > 0)
        F = P.get('fps', 30); N = round(P['seconds']*F)
        if a.c == 'sheet':
            from PIL import Image
            ts = sorted({min(N-1, int(float(t)*F)) for t in a.at.split(',')}); fd = run(P, a, ts, a.scale); im = [Image.open(os.path.join(fd, f'{i:05}.png')).convert('RGB') for i in ts]; w, h = im[0].size; o = Image.new('RGB', (a.cols*(w+4), -(-len(im)//a.cols)*(h+4))); [o.paste(x, (i % a.cols*(w+4), i//a.cols*(h+4))) for i, x in enumerate(im)]; o.save(a.out)
        else:
            fs = list(range(*(a.range or (0, N)))); fd = run(P, a, fs, a.scale); big = max(1, a.scale/100); x = subprocess.run([a.ffmpeg, '-v', 'error', '-y', '-framerate', str(F), '-start_number', str(fs[0]), '-i', os.path.join(fd, '%05d.png'), '-filter_complex', LOOK.format(s=max(2, 22*a.scale//100))+f',scale={round(540*big)*2}:{round(960*big)*2}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-maxrate', f'{round(20*big**2)}M', '-bufsize', f'{round(30*big**2)}M', '-g', str(F*2), '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-an', '-movflags', '+faststart', a.out], capture_output=True, text=True, timeout=300+len(fs)*big**2*2)
            if x.returncode: raise OSError(x.stderr[-400:])
        print('wrote', a.out); return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as e: print('cannot read or run:', repr(e), file=sys.stderr); return 2
if __name__ == '__main__':
    if '--' in sys.argv and '@inside' in sys.argv: inside(sys.argv[sys.argv.index('@inside')+1:])
    else: sys.exit(main())
