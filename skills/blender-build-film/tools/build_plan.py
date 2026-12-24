"""Order, rhythm, camera and movement of a build film. Pure numpy: no Blender, no pictures. build_film.py, build_3d.py, build_look.py and build_sound.py read the same result.

draft()    parts in, plan out: what goes first, what travels together, how each step moves
check()    a list of (FAIL or WARN, place, text)
compile_() the timeline: every contact on a frame, from which picture, cursor and sound are made
motion()   camera, place and turn of every part, cursor, for every frame
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import fnmatch, math, re
import numpy as np

MOVES = ('drag', 'drop', 'run', 'screw', 'swarm')
SIDE = {'l', 'r', 'fl', 'fr', 'rl', 'rr', 'left', 'right', 'front', 'back', 'rear', 'top', 'bottom'}
LOOK = dict(clay='#cfc8bd', wire='#59c8ff', accent='#ff9a2e', back='#1b2230', view='auto', floor=True)
CAM = dict(az=35, el=16, orbit=110, lens=38)
HEX = re.compile(r'#[0-9a-fA-F]{6}$')


# ---------------------------------------------------------------- names
def words(name): return [w for w in re.split(r'[^A-Za-z0-9]+|(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=\d)', name) if w]
def stem(name): return '_'.join(w.lower() for w in words(name) if not w.isdigit() and w.lower() not in SIDE) or 'part'


def label(name, common=()):
    w = [x for x in words(name) if not x.isdigit() and x.lower() not in SIDE and x.lower() not in common and len(x) > 1]
    return ' '.join(w[-3:]).lower()


def common(names):
    """Words that stand in nearly every name say nothing: leave them out of labels."""
    n = {}
    for x in names:
        for w in {q.lower() for q in words(x)}: n[w] = n.get(w, 0) + 1
    return {w for w, k in n.items() if len(names) > 3 and k > .6 * len(names)}


# ---------------------------------------------------------------- draft
def _like(a, b, tol=.12): return all(abs(x - y) <= tol * max(x, y, 1e-9) for x, y in zip(sorted(a), sorted(b)))


def families(P):
    """Same shape and the same kind of name, or simply the same mesh: they go in as one run."""
    G = []
    for p in P:
        k = stem(p['name'])
        for g in G:
            q = g[0]
            if len(g) < 24 and _like(p['size'], q['size']) and ((k == stem(q['name'])) or (p['faces'] == q['faces'] and _like(p['size'], q['size'], .02))): g.append(p); break
        else: G.append([p])
    return G


def round_part(s):
    a, b, c = sorted(s)
    return b > 0 and (abs(b - c) < .06 * c and a < .62 * c) and a > .04 * c


def key(p, lo, D):
    """Low goes before high, hidden before visible, a cover after what it covers. see: free sight from outside, 0 to 1. hides: its share of all blocked sight."""
    h = (p['at'][2] - lo) / max(D, 1e-9); return .62 * p.get('see', .5) + .70 * h + 1.6 * min(.45, p.get('hides', 0)) - .12 * p['diag'] / D


def draft(parts, model='', bpm=120, seconds=30, title=None, most=42):
    """A usable plan from nothing but boxes, names and sight."""
    short = seconds < 34; hook, wire, settle, hero, pb, lb = (4, 2, 1.5, 8, 1, .5) if short else (6, 4, 2, 14, 2, 1); room = seconds * bpm / 60 - hook - wire - settle - hero - 5 * pb - 3 * lb - 2; most = max(4, min(most, round(room / 1.08)))
    P = [p for p in parts if not p.get('stage')]; lo = np.min([p['lo'] for p in P], 0); hi = np.max([p['hi'] for p in P], 0); D = float(np.linalg.norm(hi - lo)); com = common([p['name'] for p in P]); G = families(P); worth = lambda g: max(p['diag'] for p in g) * (1 + .15 * min(len(g), 8)) * (1 + .3 * np.mean([p.get('see', .5) for p in g]))
    want = min(most, max(6, round(6 + 5.2 * math.log2(max(1, len(G)))))) if len(G) > 6 else len(G); G.sort(key=lambda g: -worth(g)); head, rest = G[:want], G[want:]; K = [np.mean([key(p, lo[2], D) for p in g]) for g in head]; mid = lambda g: np.mean([p['at'] for p in g], 0); H = [dict(main=g, extra=[], k=k, box=(np.min([p['lo'] for p in g], 0), np.max([p['hi'] for p in g], 0)), st=stem(g[0]['name']).split('_')) for g, k in zip(head, K)]
    for g in rest:                                                               # small things travel with a big neighbour that comes at about the same time
        c, k, s = mid(g), np.mean([key(p, lo[2], D) for p in g]), stem(g[0]['name']).split('_')
        def far(h): gap = np.linalg.norm(np.maximum(0, np.maximum(h['box'][0] - c, c - h['box'][1]))) / D; same = len([1 for a, b in zip(s, h['st']) if a == b]) / max(1, len(s)); return 2.2 * gap + .8 * abs(h['k'] - k) - .35 * same + .012 * len(h['extra'])
        min(H, key=far)['extra'] += g
    def under(a, b):                                                             # a carries b: b stands on it and covers a good part of it
        o = np.minimum(a['box'][1], b['box'][1])[:2] - np.maximum(a['box'][0], b['box'][0])[:2]; s = np.minimum(a['box'][1] - a['box'][0], b['box'][1] - b['box'][0])[:2]; return a is not b and -.03 * D < a['box'][1][2] - b['box'][0][2] < .10 * D and a['box'][0][2] < b['box'][0][2] - .02 * D and np.all(o > .3 * s)
    left, out, done = sorted(H, key=lambda h: h['k']), [], None                  # next is the lowest key that touches what stands already
    while left:
        touch = lambda h: done is None or np.all(h['box'][0] <= done[1] + .02 * D) and np.all(h['box'][1] >= done[0] - .02 * D); free = [h for h in left if not any(under(a, h) for a in left)] or left; h = next((h for h in free if touch(h)), free[0]); left.remove(h); out.append(h); done = h['box'] if done is None else (np.minimum(done[0], h['box'][0]), np.maximum(done[1], h['box'][1]))
    S = []
    for h in out:
        g = h['main']; big = max(p['diag'] for p in g) / D; c = mid(g)
        if len(g) >= 3 or len(g) == 2: mv = 'run'
        elif big > .55: mv = 'drop'
        elif round_part(g[0]['size']) and big > .05: mv = 'screw'
        else: mv = 'drag'
        g = sorted(g, key=lambda p: (round(p['at'][2] / D, 1), p['at'][0] + p['at'][1] * .3)); x = sorted(h['extra'], key=lambda p: np.linalg.norm(np.array(p['at']) - c)); S.append(dict(label=label(g[0]['name'], com), parts=[p['name'] for p in g], move=mv, **({'with': [p['name'] for p in x]} if x else {})))
    pace(S, room); M = {}
    for p in P:
        for m, a in p.get('mats', {}).items(): M.setdefault(m, dict(area=0, big=p, ba=0)); M[m]['area'] += a; (a > M[m]['ba'] and M[m].update(big=p, ba=a))
    info = {m['name']: m for p in P for m in p.get('matinfo', [])}; O = sorted(M, key=lambda m: -M[m]['area']); groups = {}
    for m in O: i = info.get(m, {}); groups.setdefault(i.get('kind', 'paint') if len(O) > 5 else m, []).append(m)
    pal = [dict(label=k if len(O) > 5 else label(k) or 'colour', materials=v, color=info.get(v[0], {}).get('color', '#888888'), at=M[v[0]]['big']['name'], beats=pb) for k, v in groups.items()][:6]
    for k in list(groups)[6:]: pal[-1]['materials'] += groups[k]
    dark = sum(info.get(m, {}).get('luma', .4) * M[m]['area'] for m in O) / max(1e-9, sum(v['area'] for v in M.values())); own = any(i.get('glow') for i in info.values()); n = len(P)
    return dict(model=model, title=title or f'{n} parts|one build', bpm=bpm, fps=60, size=[1080, 1920], seed=3, hook=dict(beats=hook), wire=wire, steps=S, settle=settle, paint=pal, lights=[dict(label='rim', lamps=['rim'], beats=lb), dict(label='key', lamps=['key'], beats=lb), dict(label='own' if own else 'top', lamps=['own', 'top'] if own else ['top'], beats=1)], hero=dict(beats=hero, turn=360), camera=dict(CAM), look=dict(LOOK, back='#2c3954' if dark < .12 else '#1b2230', env=.62 if dark < .12 else .9 if dark < .4 else .55, hero_gain=.85 if dark < .4 else .5))


def pace(S, want=None):
    """Two beats each at first, then faster and faster, with air again for the last one: a timelapse in rhythm. want: beats for the whole build."""
    n = len(S); w = []
    for i, s in enumerate(S):
        u = i / max(1, n - 1); b = 2 if u < .06 or i == n - 1 else 1.5 if u < .16 else 1; b = max(b, 1.5) if s['move'] in ('drop', 'screw') else b; w.append(b)
    if want:
        have = lambda: sum(w) + sum(tail(s) for s in S)
        for q in (1.5, 1, .75, .5):
            for i in range(n - 2, 0, -1):
                if have() > want and w[i] > q: w[i] = q
        for r in range(2):
            for i in range(n):
                if have() < want - .5 and w[i] < 2.5: w[i] += .5
    for s, b in zip(S, w): s['beats'] = b
    return S


def gap(n): return .5 if n <= 4 else .25 if n <= 12 else .125                      # beats between the parts of a run
def tail(s): return gap(len(s['parts'])) * (len(s['parts']) - 1) if s.get('move') in ('run', 'swarm') else 0


# ---------------------------------------------------------------- check
def resolve(P, parts):
    """Names and patterns with * become lists of part numbers, in the order of the plan. Patterns take what is still free."""
    N = [p['name'] for p in parts]; ix = {}
    for i, x in enumerate(N): ix.setdefault(x, i)
    skip = {i for i, x in enumerate(N) if parts[i].get('stage') or any(fnmatch.fnmatch(x, q) for q in P.get('skip', []))}; used, twice, no = {}, [], []; exact = {ix[n] for s in P.get('steps', []) for k in ('parts', 'with') for n in s.get(k, []) if n in ix}
    def take(L, w):
        R = []
        for q in L:
            if q in ix: M = [ix[q]]; (ix[q] in used and twice.append(f'{q} in {used[ix[q]]} and {w}'))
            else: M = [i for i, x in enumerate(N) if fnmatch.fnmatch(x, q) and i not in used and i not in exact and i not in skip]; (M or no.append(f'{w}: "{q}"'))
            for i in M:
                if i not in used: used[i] = w; R.append(i)
        return R
    S = [(take(s.get('parts', []), f'step {k + 1}'), None) for k, s in enumerate(P.get('steps', []))]; S = [(a, take(s.get('with', []), f'step {k + 1}')) for k, ((a, _), s) in enumerate(zip(S, P.get('steps', [])))]
    return S, dict(twice=twice, unknown=no, missing=[N[i] for i in range(len(N)) if i not in used and i not in skip], skip=skip)


def check(P, parts=None):
    R = []; add = lambda *a: R.append(a)
    if not isinstance(P.get('steps'), list) or not P['steps']: add('FAIL', 'steps', 'no steps: run build_film.py plan MODEL plan.json'); return R
    if not P.get('model'): add('FAIL', 'model', 'say which file is built')
    if not 60 <= P.get('bpm', 0) <= 200: add('FAIL', 'bpm', 'between 60 and 200')
    if P.get('size', [1080, 1920])[1] < P.get('size', [1080, 1920])[0]: add('WARN', 'size', 'wider than high. Reels and Shorts want 1080x1920')
    for k, v in P.get('look', {}).items():
        if k in ('clay', 'wire', 'accent', 'back') and not HEX.match(str(v)): add('FAIL', f'look.{k}', f'"{v}" is not a colour like #ff9a2e')
    for i, s in enumerate(P['steps']):
        w = f'step {i + 1}'
        if s.get('move', 'drag') not in MOVES: add('FAIL', w, f'move "{s.get("move")}": use {", ".join(MOVES)}')
        if not s.get('parts'): add('FAIL', w, 'has no parts')
        b = s.get('beats', 1)
        if not isinstance(b, (int, float)) or b < .5: add('FAIL', w, 'beats: at least 0.5, the eye needs time to see the grab')
        elif b * 60 / max(P.get('bpm', 120), 1) > 2.6: add('WARN', w, f'{b * 60 / P["bpm"]:.1f} s for one part: it stops feeling like a timelapse')
        if len(s.get('label', '')) > 18: add('WARN', w, f'label "{s["label"]}" is long. Two short words')
    if not P.get('paint'): add('WARN', 'paint', 'no paint step: the film stays grey')
    if len(P.get('paint', [])) > 6: add('FAIL', 'paint', 'at most 6 swatches fit on the picture')
    for i, s in enumerate(P.get('lights', [])):
        for l in s.get('lamps', []):
            if l not in ('rim', 'key', 'top', 'fill', 'own'): add('FAIL', f'light {i + 1}', f'lamp "{l}": use rim, key, top, fill, own')
    for t in str(P.get('title', '')).split('|'):
        if len(t) > 16: add('WARN', 'title', f'"{t}" is long: at most 16 letters a line')
    if parts is not None and not any(r[0] == 'FAIL' for r in R):
        _, r = resolve(P, parts); short = lambda L: ', '.join(L[:6]) + (f' and {len(L) - 6} more' if len(L) > 6 else '')
        if r['unknown']: add('FAIL', 'steps', 'no free part for ' + short(r['unknown']))
        if r['twice']: add('FAIL', 'steps', 'twice: ' + short(r['twice']))
        if r['missing']: add('FAIL', 'steps', f'{len(r["missing"])} parts never arrive: ' + short(r['missing']) + '. Add them to a step ("with") or to "skip"')
        mats = {m for p in parts for m in p.get('mats', {})}
        for i, s in enumerate(P.get('paint', [])):
            for m in s.get('materials', []):
                if m != '*' and not any(fnmatch.fnmatch(q, m) for q in mats): add('FAIL', f'paint {i + 1}', f'no material "{m}"')
        if not any(r[0] == 'FAIL' for r in R):
            T = compile_(P, parts); n = T['sec']
            if n > 60: add('WARN', 'length', f'{n:.0f} s. Under 45 s is seen to the end more often: lower beats, or plan --seconds')
            big = [s for s in T['ev'] if s['k'] == 'snap' and s['w'] > .3]; big or add('WARN', 'steps', 'no heavy part: the sound has no peak')
    return R


# ---------------------------------------------------------------- timeline
def compile_(P, parts):
    """Every moment of the film in frames. ev: what is seen and heard at that frame. fly: when each part is grabbed and lands."""
    fps = P.get('fps', 60); beat = 60 / P['bpm']; F = lambda t: int(round(t * fps)); S, _ = resolve(P, parts); D = _diag(parts); ev, fly, steps = [], {}, []; t = P.get('offset', 0.); L = {}
    note = 0; hook = P.get('hook') or None; add = lambda t, k, w=.3, **x: ev.append(dict(f=F(t), t=F(t) / fps, k=k, w=round(float(w), 3), **x))
    if hook: h = hook.get('beats', 6) * beat; L['click'] = t + h * .32; L['hook'] = (t, t + h); add(L['click'], 'click', .8); add(L['click'] + .03, 'burst', 1); t += h
    L['wire'] = (t, t + P.get('wire', 4) * beat); add(t, 'scan', .5, d=P.get('wire', 4) * beat); t += P.get('wire', 4) * beat; L['build'] = (t, 0); W = lambda i: min(1, (parts[i]['diag'] / D) ** .8 * 1.25); last = t; base = lambda i: parts[i].get('stuff', 'plastic')
    for k, (s, (A, B)) in enumerate(zip(P['steps'], S)):
        if not A: continue
        mv = s.get('move', 'drag'); b = s.get('beats', 1) * beat; c = last + b; sp = gap(len(A)) * beat; H = []
        for j, i in enumerate(A):
            q = c + (j * sp if mv in ('run', 'swarm') else j * .125 * beat); H.append(q); lead = min(b * .62, .62) if j == 0 else min(.42, .30 + .02 * j); fly[i] = dict(step=k, grab=F(q - lead), land=F(q), lead=j == 0, move=mv, j=j, n=len(A)); add(q, 'snap', W(i), i=i, step=k, note=note + j, stuff=base(i), move=mv, own=True)
        note += 1; end = H[-1] if mv in ('run', 'swarm') else c; add(c - (min(b * .62, .62)), 'grab', .3, i=A[0], step=k); steps.append(dict(k=k, parts=A, more=B, grab=F(c - min(b * .62, .62)), land=F(c), end=F(end), move=mv, label=s.get('label', '')))
        if mv == 'screw': add(c, 'ratchet', W(A[0]), d=min(b * .62, .62) * .55, i=A[0])
        if B:                                                                    # the small things tick in on the grid until the next step is well on its way
            nb = P['steps'][k + 1].get('beats', 1) * beat if k + 1 < len(S) else P.get('settle', 2) * beat; room = max(.5 * beat, nb * .92); g = beat / 4 if len(B) <= room / (beat / 4) else beat / 8; slots = max(1, int(room / g + 1e-6)); per = math.ceil(len(B) / slots)
            for j, i in enumerate(B): q = end + (1 + j // per) * g; fly[i] = dict(step=k, grab=F(q - .36), land=F(q), lead=False, move='follow', j=j, n=len(B)); add(q, 'tick', W(i), i=i, step=k, note=j // per, stuff=base(i), same=j % per)
        last = end
    L['build'] = (L['build'][0], last); t = last + P.get('settle', 2) * beat; add(last + .5 * P.get('settle', 2) * beat, 'done', 1); L['paint'] = (t, 0); paint = []
    for k, s in enumerate(P.get('paint', [])): b = s.get('beats', 2) * beat; paint.append(dict(k=k, pick=F(t + b * .28), hit=F(t + b * .62), d=max(.45, b * .9), **s)); add(t + b * .28, 'pick', .3, n=k); add(t + b * .62, 'paint', .8, n=k, d=max(.45, b * .9)); t += b
    if paint: t = max(t, paint[-1]['hit'] / fps + paint[-1]['d'] + .1)
    t = math.ceil((t - P.get('offset', 0.)) / beat - 1e-6) * beat + P.get('offset', 0.); L['paint'] = (L['paint'][0], t); lights = []
    if P.get('lights'):
        L['dark'] = t; add(t, 'dark', .6); t += 1.5 * beat
        for k, s in enumerate(P['lights']): b = s.get('beats', 1) * beat; lights.append(dict(k=k, on=F(t), **s)); add(t, 'lamp', .5 + .25 * k, n=k); t += b
        L['lights'] = (L['dark'], t)
    t += .5 * beat * bool(P.get('lights')); h = P.get('hero', {}).get('beats', 14) * beat; L['hero'] = (t, t + h); add(t, 'hero', 1, d=h); t += h; n = F(t); ev.sort(key=lambda e: e['f']); return dict(fps=fps, beat=beat, sec=n / fps, frames=n, ev=ev, fly=fly, steps=steps, paint=paint, lights=lights, L=L, S=S)


def _diag(parts): P = [p for p in parts if not p.get('stage')]; return float(np.linalg.norm(np.max([p['hi'] for p in P], 0) - np.min([p['lo'] for p in P], 0)))


# ---------------------------------------------------------------- movement
def ease(u): u = np.clip(u, 0, 1); return u * u * u * (u * (u * 6 - 15) + 10)
def smooth(x, s):
    """Centred Gaussian: the camera starts to move a little before it has to."""
    k = int(3 * s) + 1; g = np.exp(-.5 * (np.arange(-k, k + 1) / max(s, 1e-6)) ** 2); g /= g.sum(); x = np.asarray(x, float); y = x.reshape(len(x), -1); y = np.stack([np.convolve(np.pad(c, k, 'edge'), g, 'valid') for c in y.T], 1); return y.reshape(x.shape)


def basis(az, el):
    """Right, up and back of a camera that looks at the model from angle az (0 = from -Y, 90 = from +X)."""
    a, e = np.radians(az), np.radians(el); b = np.stack([np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)], -1); r = np.stack([np.cos(a), np.sin(a), np.zeros_like(a)], -1); return r, np.cross(b, r), b


def turn(axis, ang):
    a = np.asarray(axis, float); a = a / max(1e-9, np.linalg.norm(a)); h = np.asarray(ang)[..., None] / 2; return np.concatenate([np.cos(h), np.sin(h) * a], -1)


def qmul(a, b): w, x, y, z = np.moveaxis(a, -1, 0); W, X, Y, Z = np.moveaxis(b, -1, 0); return np.stack([w * W - x * X - y * Y - z * Z, w * X + x * W + y * Z - z * Y, w * Y - x * Z + y * W + z * X, w * Z + x * Y - y * X + z * W], -1)


class Motion:
    """Camera (pos, right, up, back, lens) and for each part its flight: first frame, places, quaternions, sizes."""
    def __init__(self, P, parts):
        self.P, self.parts, self.T = P, parts, compile_(P, parts); T = self.T; n = T['frames']; self.W, self.H = P.get('size', [1080, 1920]); self.D = _diag(parts); self.R = np.random.default_rng(P.get('seed', 3)); use = [i for i in range(len(parts)) if i in T['fly']]; self.use = use; self.lo = np.min([parts[i]['lo'] for i in use], 0); self.hi = np.max([parts[i]['hi'] for i in use], 0); self.mid = (self.lo + self.hi) / 2; self._camera(n); self.path = {i: self._fly(i) for i in use}; self.hook = {i: self._burst(i) for i in use} if 'hook' in T['L'] else {}; self._cursor(n)

    # camera
    def _camera(self, n):
        P, T, D, f = self.P, self.T, self.D, self.T['fps']; C = {**CAM, **P.get('camera', {})}; L = T['L']; az = np.full(n, float(C['az'])); el = np.full(n, float(C['el'])); lo = np.tile(self.lo, (n, 1)).astype(float); hi = np.tile(self.hi, (n, 1)).astype(float); fill = np.ones(n); F = lambda t: int(round(t * f)); B0, B1 = F(L['build'][0]), F(L['build'][1]); half = C['orbit'] / 2
        az[B0:B1] = C['az'] - half + (2 * half) * np.linspace(0, 1, max(1, B1 - B0)); az[F(L['wire'][0]):B0] = C['az'] - half; az[B1:] = C['az'] + half * .35; bl, bh = None, None; prev = F(L['wire'][0]) + (B0 - F(L['wire'][0])) * 2 // 3
        for s in T['steps']:
            I = s['parts'] + s['more'][:12]; a, b = np.min([self.parts[i]['lo'] for i in I], 0), np.max([self.parts[i]['hi'] for i in I], 0); bl, bh = (a, b) if bl is None else (np.minimum(bl, a), np.maximum(bh, b)); o = P['steps'][s['k']].get('cam', {}); z = o.get('zoom', .38); e = max(s['end'], s['land']) + 6; c, r = (a + b) / 2, np.maximum((b - a) / 2 * 1.4, .10 * D); q = slice(prev, n if s is T['steps'][-1] else e); g = .45 + .55 * s['k'] / max(1, len(P['steps']) - 1); lo[q] = (bl * (1 - g) + self.lo * g) * (1 - z) + (c - r) * z; hi[q] = (bh * (1 - g) + self.hi * g) * (1 - z) + (c + r) * z
            if 'az' in o: az[prev:e] = o['az']
            if 'el' in o: el[prev:e] = o['el']
            prev = e
        lo[B1 + 8:] = self.lo; hi[B1 + 8:] = self.hi; az = smooth(az, .55 * f); el = smooth(el, .5 * f); lo = smooth(lo, .42 * f); hi = smooth(hi, .42 * f); H0, H1 = F(L['hero'][0]), n; u = np.linspace(0, 1, H1 - H0); a0 = C['az'] + half * .35; full = P.get('hero', {}).get('turn', 360); goal = float(C['az']) + full - (a0 - C['az']); k = ease(u) * .45 + u * .55; az[H0:] = az[H0] + (C['az'] + full - az[H0]) * k; el[H0:] = el[H0] + (C['el'] - el[H0]) * u + 5 * np.sin(u * np.pi * 2) * (1 - u * .5); off = np.zeros(n); off[H0:] = 1; z = np.ones(n); z[H0:] = 1 - .13 * np.sin(np.pi * u) ** 2
        if 'hook' in L: h1 = F(L['hook'][1]); cl = F(L['click']); m = np.arange(h1 + 30) / f; off[:h1] = 1; z[:h1] = np.interp(m[:h1], [0, L['click'], L['click'] + .25, L['hook'][1]], [1, .93, 1.02, 1.1]); z[h1:] = np.where(np.arange(n - h1) < 40, 1 + .1 * (1 - ease(np.arange(n - h1) / 40)), z[h1:])
        th = math.tan(math.radians(C['lens']) / 2); tw = th * self.W / self.H; r, up, b = basis(az, el); c = (lo + hi) / 2; X = np.stack([np.where(np.array(m), hi, lo) for m in np.ndindex(2, 2, 2)], 1) - c[:, None]; x, y, d = (np.einsum('nkc,nc->nk', X, q) for q in (r, up, b)); off = smooth(off, .22 * f); need = np.maximum(d + np.abs(x) / (tw * C.get('wide', .90)), d + np.abs(y) / (th * .54)).max(1); need = smooth(need, .12 * f); self.dist = need * z; c = c + up * (need * th * (-.03 + .15 * off))[:, None]; self.pos = c + b * self.dist[:, None]; self.r, self.up, self.b = r, up, b; self.th, self.tw = th, tw; self.look = c
        for e in T['ev']:                                                        # a heavy landing moves the camera a little
            if e['k'] in ('snap', 'burst', 'done') and e['w'] > .42 and (e['k'] != 'snap' or e.get('move') == 'drop' or e['w'] > .7):
                m = np.arange(n - e['f']) / f; s = self.dist[e['f']] * .0075 * min(1, e['w']) * np.exp(-m / .11) * np.sin(m * 62); self.pos[e['f']:] += self.up[e['f']:] * s[:, None]

    def project(self, X, i):
        """Pixels of world points at frame i, and their distance."""
        v = np.asarray(X, float) - self.pos[i]; z = -(v @ self.b[i]); z = np.maximum(z, 1e-6); return np.stack([self.W / 2 * (1 + (v @ self.r[i]) / (z * self.tw)), self.H / 2 * (1 - (v @ self.up[i]) / (z * self.th))], -1), z

    def unproject(self, x, y, z, i): return self.pos[i] - self.b[i] * z + self.r[i] * (x * z * self.tw) + self.up[i] * (y * z * self.th)

    # parts
    def _fly(self, i):
        p, q, T, D, f = self.parts[i], self.T['fly'][i], self.T, self.D, self.T['fps']; R = np.random.default_rng([self.P.get('seed', 3), i]); at = np.array(p['at'], float); g, l = max(1, q['grab']), q['land']; l = max(l, g + 6); big = p['diag'] / D; pop = 9 if q['lead'] else 5; a = max(0, g - pop - (6 if q['lead'] else 0)); fr = np.arange(a, l + 14); xy, z = self.project(at, l); nx = (xy[0] / self.W * 2 - 1); toC = self.b[l]; out = at - self.mid; out[2] = max(out[2], 0) + .15 * D; out = out / (np.linalg.norm(out) + 1e-9); ins = out + .8 * toC + np.array([0, 0, .5]); ins /= np.linalg.norm(ins); mv = q['move']; side = 1 if (nx > .12 or abs(nx) <= .12 and i % 2) else -1
        if mv == 'drop' or big > .62: hold = at + np.array([0, 0, 1.]) * D * .27 + toC * .05 * D; ins = np.array([0, 0, 1.])
        elif mv == 'follow': s = R.normal(size=3); hold = at + (ins + .45 * s / np.linalg.norm(s)) * D * R.uniform(.22, .36); a = max(0, g - 3); fr = np.arange(a, l + 14)
        else:
            j = q['j'] if mv in ('run', 'swarm') else 0; s = side * (-1) ** j if mv == 'swarm' else side; hold = self.unproject(np.clip(s * (.50 - .05 * (j % 4)), -.62, .62), -.40 - .07 * (j % 3) + .55 * big, max(z * .80, self.dist[l] * .45), g)
            if big > .3: hold = hold * .5 + (at + ins * D * .5) * .5
        pre = at + ins * D * min(.16, .05 + big * .3); mid = (hold + pre) / 2 + np.array([0, 0, 1.]) * D * .06 + self.r[l] * D * .05 * side; u = np.clip((fr - g) / (l - g), 0, 1); w = np.where(u < .74, .84 * ease(u / .74 * .93) / ease(.93), .84 + .16 * np.clip((u - .74) / .26, 0, 1) ** 2.2)[:, None]; X = (1 - w) ** 3 * hold + 3 * w * (1 - w) ** 2 * mid + 3 * w * w * (1 - w) * pre + w ** 3 * at; late = np.maximum(0, fr - l) / f; bob = (fr < g) * np.sin(fr * .16) * .006 * D; X[:, 2] += bob
        amp = .42 if big < .3 else .16; ax = R.normal(size=3); ang = amp * R.uniform(.7, 1.3) * (1 - ease(u / .82)); Q = turn(ax, ang)
        if mv == 'screw': k = int(np.argmin(p['size'])); e = np.eye(3)[k]; Q = qmul(turn(e, 2 * np.pi * 1.25 * (1 - ease(np.clip((u - .1) / .9, 0, 1)))), Q)
        s = np.clip((fr - a) / max(1, g - a), 0, 1) - 1; s = np.clip(1 + 2.4 * s ** 3 + 1.4 * s ** 2, .001, 2); s = np.where(fr >= l, 1 + .035 * (1 - big) * np.exp(-late / .045) * np.cos(late * 55), s); X[fr >= l] = at; Q[fr >= l] = [1, 0, 0, 0]; s[-1] = 1; return dict(f0=int(a), at=X, q=Q, s=s, land=int(l), grab=int(g))

    def _burst(self, i):
        """The finished thing flies apart at the click. Fast, then slow, then gone."""
        T, D, f = self.T, self.D, self.T['fps']; R = np.random.default_rng([self.P.get('seed', 3), i, 7]); p = self.parts[i]; at = np.array(p['at'], float); c = int(round(T['L']['click'] * f)) + 1; e = int(round(T['L']['hook'][1] * f)); fr = np.arange(c, e + 1); t = (fr - c) / f; v = at - self.mid; v[2] += .10 * D; v = v / (np.linalg.norm(v) + .12 * D) + R.normal(size=3) * .16; far = D * R.uniform(.35, .80) * (1 - .35 * p['diag'] / D); k = 1 - np.exp(-t / .16) + .34 * t; X = at + v * (far * k)[:, None]; X[:, 2] = np.maximum(X[:, 2], self.lo[2] + .02 * D) if self.P.get('look', {}).get('floor', True) else X[:, 2]; Q = turn(R.normal(size=3), R.uniform(.5, 2.2) * (1 - .5 * p['diag'] / D) * k); o = (e - fr) / f; s = np.clip(o / .20 - R.uniform(0, .4), 0, 1); s = np.maximum(.001, s * s * (3 - 2 * s)); return dict(f0=int(c), at=X, q=Q, s=s)

    def where(self, i, fr):
        """Place of part i at a frame, None while it is not there."""
        h = self.path[i]; k = fr - h['f0']; return None if k < 0 else h['at'][min(k, len(h['at']) - 1)]

    # cursor
    def swatch(self, k, n): return np.array([self.W / 2 + (k - (n - 1) / 2) * 150 * self.W / 1080, self.H * .775])

    def spot(self, i, fr):
        """A point on the camera side of a part."""
        p = self.parts[i]; return np.array(p['at'], float) + self.b[fr] * min(p['size']) * .3

    def _cursor(self, n):
        T, W, H = self.T, self.W, self.H; K = []; f = T['fps']; L = T['L']; add = lambda fr, xy, down=0, on=None: K.append((int(fr), np.array(xy, float), down, on)); mid = lambda fr: self.project(self.mid + self.b[fr] * .1 * self.D, fr)[0]
        if 'hook' in L: c = int(round(L['click'] * f)); add(0, (W * 1.12, H * .86)); add(c - 5, mid(c)); add(c + 3, mid(c), 1); add(c + 30, mid(c) + (W * .10, H * .06))
        else: add(0, (W * .8, H * .8))
        for s in T['steps']:
            i = s['parts'][0]; add(s['grab'], self.project(self.where(i, s['grab']), s['grab'])[0], 0, i); rel = s['land'] - (11 if s['move'] == 'drop' else 0); add(rel, self.project(self.where(i, rel), rel)[0], 1, i)
            if s['move'] in ('run', 'swarm'):
                for j in s['parts'][1:]: l = T['fly'][j]['land']; (l - K[-1][0] >= 4 and add(l, self.project(self.parts[j]['at'], l)[0], 2))
        for s in T['paint']: i = next((k for k, p in enumerate(self.parts) if p['name'] == s.get('at')), self.use[0]); add(s['pick'], self.swatch(s['k'], len(T['paint'])), 2); s['point'] = self.spot(i, s['hit']).tolist(); add(s['hit'], self.project(s['point'], s['hit'])[0], 2)
        for s in T['lights']: add(s['on'], self.swatch(s['k'], len(T['lights'])), 2)
        h = int(L['hero'][0] * f); add(h + 30, (W * 1.12, H * .86)); K.sort(key=lambda k: k[0]); K = [k for a, k in enumerate(K) if a == 0 or k[0] > K[a - 1][0]]; XY = np.zeros((n, 2)); press = np.zeros(n); hold = np.full(n, -1)
        for (a, A, _, i), (b, B, d, j) in zip(K, K[1:]):
            m = np.arange(a, min(b, n - 1) + 1)
            if d == 1 and i is not None and i == j:                              # it holds the part: the pointer goes where the part goes
                for q in m: XY[q] = self.project(self.where(i, q), q)[0]
                press[m] = 1; hold[m] = i; continue
            u = ease((m - a) / max(1, b - a))[:, None]; v = B - A; XY[m] = A + v * u + np.array([-v[1], v[0]]) * .10 * np.sin(np.pi * u) * (1 if (a // 7) % 2 else -1)
            if d == 2: press[max(a, b - 2):b + 5] = 1
        XY[K[-1][0]:] = K[-1][1]
        if 'hook' in L: c = int(round(L['click'] * f)); press[c - 1:c + 5] = 1
        off = np.clip(XY, [W * .05, H * .06], [W * .94, H * .90]); q = h + 6; c0 = int(round(L['click'] * f)) - 8 if 'hook' in L else 0; XY[c0:q] = off[c0:q]; self.cur, self.press, self.hold = XY, press, hold; self.keys = K
