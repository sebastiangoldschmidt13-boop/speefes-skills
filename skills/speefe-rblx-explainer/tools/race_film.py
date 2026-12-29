"""A test film: two runners, 2 to 4 courses, and what was really measured. The runners move as they were measured, in time and height.

  python race_film.py courses                          what can be raced on
  python race_film.py rounds RESULT.json flat ramp     "rounds" for a form, out of what a measurement in Studio returned
  python race_film.py check FORM.json                  is the form filled in right?
  python race_film.py cut FORM.json CUT.json           the cut file with lines and facts, before the voice is spoken
  python race_film.py build FORM.json DIR              after `voice_cut.py words`: DIR/scene.json, and shots, graphics and sounds in DIR/cut.json

The form (examples/race.form.json):
  "names": the two runners, the first one is the presenter. "hop": who jumps, [true, false]. "source": how it was measured, or "made_up": true.
  "rounds": course, title, and "runs": for each runner seconds, there (did they arrive?) and path, [x, y] every 0.1 s over 48 studs, y from the height they stand at. Without a path they run evenly.
  "comment", may be left out: what a viewer wrote, without the name. It lies over the upper third of the first 2 to 3 seconds, the runners stay below it.
  "hook", may be left out: the round the film opens with. Else the one with the biggest difference.
  "lines": say, role (hook, who, guess, go, result, why, end), round (0: before the first one), title.
A race is never made faster or slower. When the words are shorter than the race, the picture starts later in the race.
The camera stands at -z and looks to +z: +x is LEFT in the picture, so the runners go to -x.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, math, os, re, sys
import numpy as np
import desk_film as df, importlib.util
_here = os.path.dirname(os.path.abspath(__file__)); _own = importlib.util.spec_from_file_location('rblx_stage', os.path.join(_here, 'stage.py')); st = importlib.util.module_from_spec(_own); _own.loader.exec_module(st)  # by its path: a program that uses this tool may have a "stage" of its own

ROLES = ('hook', 'who', 'guess', 'go', 'result', 'why', 'end'); LONG = 48; NAME = 12; TITLE = 24; ROUND = 10; COMMENT = 90
CX, CZ = -40., 20.; LANE = (CZ - 3.5, CZ + 3.5); WIDE = 16; IN, OUT = 12, 14          # the middle of the course, clear of the spawn pad; platform before the start and after the finish
RUNUP = 6 / st.WALK; STOP = (6., 5.); TIE = .05; DEEP = -14.                            # they cross the start at full speed, as in the measurement; behind the finish they run out; two frames apart is a tie; under the plate the second copy waits
BOX = (-.86, .72, -.5, .5)                                                             # where runners and their names may be: captions below, game signs above, buttons of the app on the right
wx = lambda X: CX + LONG / 2 - X
line_up = lambda X, *K: float(np.interp(X, *zip(*K)))


# ---------- the courses. A new one: its ground, the height of its start, and what it is built of
def tiles(B, c, a, b, top, low=0., cols=None):
    """A platform from a to b with a tile every 4 studs, so that one sees the speed."""
    n = max(1, round((b - a) / 4)); w = (b - a) / n; [B((a + w * (k + .5), (top + low) / 2), (w, top - low), (cols or (c['pad'], '#ffffff'))[k % 2]) for k in range(n)]
def ends(B, c, base, up): tiles(B, c, -IN, 0, base); tiles(B, c, LONG, LONG + OUT, base + up)
def flat(B, c, base): tiles(B, c, -IN, LONG + OUT, base)
def ice(B, c, base): ends(B, c, base, 0); tiles(lambda *q: B(*q, material='Ice'), c, 0, LONG, base, 0, ('#8fe6ff', '#c9f4ff'))
def ramp(B, c, base):
    ends(B, c, base, 24); a = math.atan2(24, LONG); d = math.hypot(24, LONG); n = 12
    for k in range(n): m = (k + .5) / n; B((LONG * m + .5 * math.sin(a), base + 24 * m - .5 * math.cos(a)), (d / n, 1.), (c['b'], '#ffffff')[k % 2], roll=-math.degrees(a))
    for k in range(1, 8): h = base + 3 * k - 1.3; B((6 * k + 3, h / 2), (6, h), c['wall'])
def stairs(B, c, base): ends(B, c, base, 24); [B((2 * k + 1, (base + k + 1) / 2), (2, base + k + 1), (c['b'], '#ffffff')[k % 2]) for k in range(24)]
def blocks(B, c, base): ends(B, c, base, 24); tiles(B, c, 0, 8, base); [B((8 * k + 4, (base + 4 * k) / 2), (8, base + 4 * k), (c['b'], c['a'])[k % 2]) for k in range(1, 6)]
def water(B, c, base): ends(B, c, base, 0); B((LONG / 2, .15), (LONG, .3), '#f2dfa4'); B((LONG / 2, base / 2 + .1), (LONG, base - .4), '#2fa8ff', alpha=.55, material='SmoothPlastic')
COURSES = {          # about, ground at x for one who walks, ground one sees (nothing behind it is visible), height of the start, parts, where a walker without a path gets stuck
    'flat': dict(about='flat ground', ground=lambda X: 0., base=.3, build=flat), 'ice': dict(about='flat ground of ice', ground=lambda X: 0., base=.3, build=ice),
    'ramp': dict(about='24 studs up over 48', ground=lambda X: line_up(X, (0, 0), (LONG, 24)), base=.3, build=ramp),
    'stairs': dict(about='24 steps, each 1 up and 2 deep', ground=lambda X: 0. if X < 0 else min(24., math.floor(X / 2) + 1.), base=.3, build=stairs),
    'blocks': dict(about='6 steps, each 4 up and 8 long', ground=lambda X: max(0., min(24., 4. * math.floor(X / 8))), base=.3, build=blocks, stuck=7.),
    'water': dict(about='a pool, 48 studs wide', ground=lambda X: line_up(X, (0, 0), (4, -4.5), (18, -3.4), (LONG - .1, -3.4), (LONG, 0)), seen=lambda X: 0. if X < 0 or X > LONG else -6.7, base=7., build=water, stuck=45.75)}


# ---------- one measured run
class Run:
    """Where a runner is, tau seconds after crossing the start. `knots` are straight pieces of the way, `arcs` its jumps."""
    def __init__(s, course, r, hop, i=0):
        s.c = COURSES[course]; s.there = bool(r.get('there', True)); s.T = float(r['seconds']); s.end = s.c['ground'](LONG + 1); s.stop = LONG + STOP[i]; P = np.array(r.get('path') or s.made(hop, r.get('x')), float); n = len(P); t = np.arange(n) * .1; y = P[:, 1]; s.path = P
        s.arcs = [s.firm(a, t, P) for a in s.hops(t, y, n)]; low = y.copy()
        for a in s.arcs: k = (t > a[0]) & (t < a[3]); low[k] = np.interp(t[k], [a[0], a[3]], [a[1], a[4]])
        Q = [(float(a), float(b), float(c)) for a, b, c in zip(t, P[:, 0], low)]; Q[0] = (0., 0., Q[0][2]); s.stuck = None
        if s.there: Q = [q for q in Q if q[0] < s.T - .02] + [(s.T, float(LONG), float(s.end))]
        else:
            k = next(k for k in range(n) if P[k:, 0].max() - P[k, 0] < .15); s.stuck = max(.1, float(t[k])); Q = Q[:k + 1]
        s.knots = s.thin(Q); out = s.T + (s.stop - LONG) / st.WALK
        s.knots = [(-RUNUP, -6., 0.)] + s.knots + ([(out, s.stop, s.end)] if s.there else []); s.done = out if s.there else s.stuck; s.K = np.array(s.knots)

    def made(s, hop, x):
        """No path was measured: an even speed, and jumps as Roblox makes them. For tests and drafts."""
        x = x if x is not None else s.c.get('stuck', 40.); v = LONG / s.T if s.there else st.WALK; o = []; X = y = 0.; vy = None; G_ = s.c['ground']; far = lambda X: X if s.there else min(x, X)
        def clean(X, y):
            """Does a jump from here come down on something, or against a wall?"""
            h, w = y, st.JUMP
            while True:
                X = far(X + v / 120); h += w / 120; w -= st.G / 120; g = G_(X)
                if h < g - .7: return False
                if w < 0 and h <= g: return True
        for k in range(round(s.T * 120)):
            if hop and vy is None and (clean(X, y) or G_(X + v / 60) > y + 1.5): vy = st.JUMP
            if k % 12 == 0: o.append([round(X, 2), round(y, 2)])
            X = far(X + v / 120); g = G_(X)
            if vy is None: y = g; continue
            y += vy / 120; vy -= st.G / 120
            if vy < 0 and y <= g: y, vy = g, None
        return o

    def hops(s, t, y, n):
        """[take-off, height there, speed up, landing, height there]. Every jump is a parabola with Roblox's gravity; where two of them meet the next one starts. That gives moments between the samples."""
        g = st.G / 2; at = lambda q, u: q[0] + q[1] * u - g * u * u; A = []; i = 0
        def fit(K):
            if len(K) > 1: return np.linalg.lstsq(np.stack([np.ones(len(K)), t[K]], 1), y[K] + g * t[K] ** 2, rcond=None)[0]
            k = K[0]; h = y[k - 1]; u = t[k] - (st.JUMP - math.sqrt(max(0., st.JUMP ** 2 - 4 * g * (y[k] - h)))) / (2 * g); return np.array([h - st.JUMP * u - g * u * u, st.JUMP + 2 * g * u])          # one sample alone: a jump of normal strength from the height before
        while i < n - 1:
            if y[i + 1] - y[i] < 2: i += 1; continue
            K = [i + 1, i + 2] if i + 2 < n else [i + 1]
            while K[-1] + 1 < n and abs(at(fit(K), t[K[-1] + 1]) - y[K[-1] + 1]) < 1: K.append(K[-1] + 1)
            while K[0] and (not A or K[0] - 1 > A[-1][1][-1]) and t[K[0] - 1] > 0 and abs(at(fit(K), t[K[0] - 1]) - y[K[0] - 1]) < 1: K.insert(0, K[0] - 1)
            A.append((fit(K), K)); i = K[-1]
        def root(q, h, late): d = max(0., q[1] ** 2 - 4 * g * (h - q[0])); return (q[1] + (1 if late else -1) * math.sqrt(d)) / (2 * g)
        o = []
        for k, (q, K) in enumerate(A):
            joined = lambda p, r: r[1][0] == p[1][-1] + 1 and abs(r[0][1] - p[0][1]) > 1; u = (A[k - 1][0][0] - q[0]) / (q[1] - A[k - 1][0][1]) if k and joined(A[k - 1], A[k]) else max(0., root(q, y[max(0, K[0] - 1)], False)); last = k + 1 < len(A) and joined(A[k], A[k + 1])
            w = (q[0] - A[k + 1][0][0]) / (A[k + 1][0][1] - q[1]) if last else None; h = float(at(q, w)) if last else float(s.end if K[-1] == n - 1 and s.there else y[min(n - 1, K[-1] + 1)]); w = w if last else root(q, h, True)
            u = max(u, o[-1][3]) if o else u
            if w > u + .05: o.append((float(u), float(at(q, u)), float(q[1] - 2 * g * u), float(w), h))
        return o

    def firm(s, a, t, P):
        """Take-off and landing on the ground of the course, when the measurement has them near it: a sample one frame off is a stud in height. The flight keeps its moments."""
        def on(u, h): q = s.c['ground'](float(np.interp(u, t, P[:, 0]))); return q if 'seen' not in s.c and abs(q - h) < 1.7 else h
        h, k = on(a[0], a[1]), on(a[3], a[4]); d = a[3] - a[0]; return a[0], h, (k - h) / d + st.G / 2 * d, a[3], k

    @staticmethod
    def thin(Q):
        """As few straight pieces as the measurement allows: the samples lie up to one frame beside their time, taken one by one the runner would stutter."""
        a, b = np.array(Q[0]), np.array(Q[-1])
        if len(Q) < 3: return list(Q)
        M = np.array(Q); k = (M[:, 0] - a[0]) / max(1e-9, b[0] - a[0]); e = np.max(np.abs(M[:, 1:] - (a[1:] + (b[1:] - a[1:]) * k[:, None])) / [.4, .3], 1); i = int(e.argmax()); return list(Q) if len(Q) < 3 else [Q[0], Q[-1]] if e[i] <= 1 else Run.thin(Q[:i + 1])[:-1] + Run.thin(Q[i:])

    def at(s, tau):
        """(x, height)"""
        K = s.K; X = float(np.interp(tau, K[:, 0], K[:, 1])); a = next((a for a in s.arcs if a[0] <= tau < a[3]), None); return X, a[1] + a[2] * (tau - a[0]) - st.G / 2 * (tau - a[0]) ** 2 if a else float(np.interp(tau, K[:, 0], K[:, 2]))


def verdict(R):
    """0 or 1: who won, None: a tie."""
    a, b = R['runs']; A, B = a.get('there', True), b.get('there', True)
    return None if not A and not B or A and B and abs(a['seconds'] - b['seconds']) <= TIE else 0 if A and (not B or a['seconds'] < b['seconds']) else 1
def shown(R):
    """The two results as the board has them. A tie gets the one digit in which it is one."""
    q = [r['seconds'] for r in R['runs']]; d = 1 if verdict(R) is None and f'{q[0]:.1f}' == f'{q[1]:.1f}' else 2; return [f"{r['seconds']:.{d}f} s" if r.get('there', True) else 'stuck' for r in R['runs']]
def called(R): return (R.get('title') or R['course']).strip()
def clash(R): a, b = (r['seconds'] if r.get('there', True) else 99 for r in R['runs']); return abs(a - b)          # how far apart the two came in


def check(form):
    """Faults of a form, in plain words."""
    if any(k not in form for k in ('names', 'rounds', 'lines')): return ['the form needs "names", "rounds" and "lines"']
    if any(k not in x for x in form['lines'] for k in ('role', 'say')): return ['every line needs "role" and "say"']
    o = []; N, R, L = form['names'], form['rounds'], form['lines']
    if len(N) != 2 or len({x.strip().lower() for x in N}) != 2: o.append('"names" are two different runners')
    for x in N:
        if not 1 <= len(x.strip()) <= NAME: o.append(f'the name "{x}" has {len(x)} letters, 1 to {NAME} wanted')
    if not (isinstance(form.get('hop', [True, False]), list) and len(form.get('hop', [True, False])) == 2): o.append('"hop" says for each of the two whether they jump: [true, false]')
    q = form.get('comment')
    if q is not None and not (isinstance(q, str) and 2 <= len(q.strip()) <= COMMENT and '@' not in q): o.append(f'"comment" is what the viewer wrote, 2 to {COMMENT} letters, and never a name or an @')
    if not form.get('source') and not form.get('made_up'): o.append('say how it was measured in "source", or "made_up": true')
    if not 2 <= len(R) <= 4: o.append(f'{len(R)} rounds, 2 to 4 wanted')
    for i, r in enumerate(R, 1):
        if r.get('course') not in COURSES: o.append(f'round {i}: there is no course {r.get("course")}. Courses: ' + ', '.join(COURSES)); continue
        if len(called(r)) > ROUND: o.append(f'round {i}: the title "{called(r)}" has {len(called(r))} letters, {ROUND} at most')
        if len(r.get('runs', [])) != 2: o.append(f'round {i}: "runs" are the results of the two runners'); continue
        for n, q in zip(N, r['runs']):
            t = q.get('seconds'); p = q.get('path') or []; w = f'round {i}, {n}'
            if not isinstance(t, (int, float)) or not 1 <= t <= 20: o.append(f'{w}: seconds must be 1 to 20'); continue
            if p and (len(p) < 5 or any(len(v) != 2 for v in p)): o.append(f'{w}: the path is a list of [x, y], one every 0.1 s'); continue
            if p and abs(len(p) * .1 - t) > .35: o.append(f'{w}: the path has {len(p)} places, one every 0.1 s, but the run took {t} s')
            if p and any(b[0] < a[0] - .5 for a, b in zip(p, p[1:])): o.append(f'{w}: the path goes back')
            if p and q.get('there', True) and p[-1][0] < LONG - 4: o.append(f'{w}: arrived, but the path ends at {p[-1][0]} of {LONG} studs')
            if p and not q.get('there', True) and max(v[0] for v in p) >= LONG: o.append(f'{w}: did not arrive, but the path reaches the finish')
    if form.get('hook') is not None and form['hook'] not in range(1, len(R) + 1): o.append(f'"hook" is the number of a round, 1 to {len(R)}')
    if not L: return o + ['no lines']
    if L[0]['role'] != 'hook' or any(x['role'] == 'hook' for x in L[1:]): o.append('line 1, and only line 1, is the "hook"')
    if L[-1]['role'] != 'end' or any(x['role'] == 'end' for x in L[:-1]): o.append('the last line, and only that one, is the "end"')
    elif not L[-1]['say'].strip().endswith('?'): o.append('the last line must be a question to the viewer')
    M = L[1:-1]; seq = [x.get('round', 0) for x in M]
    if seq != sorted(seq): o.append('the rounds are not in order')
    for x in [x for x in M if x.get('round', 0) > len(R)]: o.append(f'there is no round {x["round"]}')
    for r in range(1, len(R) + 1):
        K = [x['role'] for x in M if x.get('round', 0) == r]
        if K.count('result') != 1: o.append(f'round {r} needs one line "result"')
        elif 'go' not in K[:K.index('result')]: o.append(f'round {r} needs a line "go" before its result')
        if 'why' in K and 'result' in K and K.index('why') < K.index('result'): o.append(f'round {r}: "why" comes after the result')
    for i, x in enumerate(L, 1):
        t = x.get('title', '').strip()
        if x['role'] not in ROLES: o.append(f'line {i}: role is one of ' + ', '.join(ROLES))
        if len(x['say'].split()) < 3: o.append(f'line {i} is too short to show anything')
        if x['role'] != 'go' and not 2 <= len(t) <= TITLE: o.append(f'line {i}: the title needs 2 to {TITLE} letters, it has {len(t)}')
        if x['role'] in ('go', 'result', 'why') and not x.get('round'): o.append(f'line {i}: {x["role"]} needs its round')
        if x.get('feel', 'normal') not in df.FEELS: o.append(f'line {i}: feel is one of ' + ', '.join(df.FEELS))
    return o


# ---------- the camera
def way(az, el): a, e = math.radians(az), math.radians(el); return np.array([-math.sin(a) * math.cos(e), math.sin(e), -math.cos(a) * math.cos(e)])          # az 0: from the side, 90: from ahead, -90: from behind
def glide(a, b, p, q, l, m, f):
    """Even motion from p to q between a and b. The stage eases every move in and out, so the keys lie far outside the shot: only the even middle is filmed."""
    p, q, l, m = (np.array(v, float) for v in (p, q, l, m)); d = b - a; e0, e1 = st.smooth(.4), st.smooth(.6); s = 1 / (e1 - e0); R = lambda v: [round(float(x), 4) for x in v]; o = []
    for t, k in ((a - 2 * d, -e0 * s), (b + 2 * d, (1 - e0) * s)): o.append(dict(t=round(t, 4), pos=R(p + (q - p) * k), look=R(l + (m - l) * k), fov=f))
    return dict(keys=o)
VIEWS = dict(          # (az, el) to choose from, field of view, how far it swings, does it go along?
    side=(((32, 12), (24, 18), (42, 16), (-32, 14), (-12, 14)), 48, 6, True), front=(((74, 12), (104, 14), (66, 20), (112, 20), (90, 26)), 55, -6, True), chase=(((-72, 20), (-106, 20), (-66, 30), (-112, 32), (-90, 36)), 60, 6, True), near=(((52, 8), (128, 8), (76, 10), (104, 10), (36, 14), (144, 14), (58, 24), (118, 24), (8, 10), (-24, 13), (-46, 16)), 42, 5, True), stuck=(((38, 34), (142, 34), (52, 42), (128, 42), (24, 26), (4, 9), (-26, 14), (-50, 18)), 44, 5, False),
    finish=(((60, 5), (120, 6), (48, 9), (74, 9), (106, 12), (90, 16)), 56, 4, False), line=(((70, 8), (112, 9), (40, 12), (56, 16)), 46, -5, False), both=(((64, 8), (116, 10), (40, 12), (140, 14), (84, 16), (24, 22), (62, 30), (120, 30)), 46, 5, False), over=(((14, 30), (150, 32), (40, 36), (-24, 32)), 50, -7, False))
class Race:
    """One round on its strip, or the race of the hook: from a to b in the film, with its start at t0."""
    def __init__(s, R, hop, a, b, t0, copy): s.R, s.a, s.b, s.t0, s.copy = R, a, b, t0, copy; s.c = COURSES[R['course']]; s.runs = [Run(R['course'], r, h, i) for i, (r, h) in enumerate(zip(R['runs'], hop))]; s.won = verdict(R); s.F = t0 + s.first(); s.last = None; s.rock = s.c.get('seen', s.c['ground'])
    def first(s): A = [r.T for r in s.runs if r.there]; return min(A) if A else max(r.stuck for r in s.runs)
    def feet(s, i, t): X, y = s.runs[i].at(t - s.t0); return np.array([wx(X), s.c['base'] + y, LANE[i]])
    def solid(s, x, z): X = CX + LONG / 2 - x; return s.c['base'] + s.rock(X) if -IN <= X <= LONG + OUT and abs(z - CZ) <= WIDE / 2 else 0.

    def fit(s, who, u, v, az, el, fov, named, swing, along, roof):
        """The nearest camera from this side that keeps everybody, feet to name, inside BOX (up to roof) for the whole shot. (eye, eye, look, look, distance, how much is hidden)"""
        T = np.linspace(u if along else min(max(u, s.F - .2), v - .5), v, max(6, round((v - u) * 14))); k = (T - u) / (v - u); F = np.array([[s.feet(i, t) for i in who] for t in T]); top = 6.2 + 2.4 * named; tan = math.tan(math.radians(fov) / 2)
        def mid(t): q = [(np.min(E, 0) + np.max(E, 0)) / 2 for i in who for E in [np.array([s.feet(i, t + e) for e in np.linspace(-.3, .3, 9)])]]; return np.mean([[s.feet(i, t)[0], m[1], m[2]] for i, m in zip(who, q)], 0) + [0, top / 2, 0]
        c0, c1 = (mid(u), mid(v)) if along else ((F.min((0, 1)) + F.max((0, 1))) / 2 + [0, top / 2, 0],) * 2; w0, w1 = way(az, el), way(az + swing, el); d = 26.; off = np.zeros(2); X_ = [wx(x) - 1.2 for x in (0, LONG)]; least = 9. if len(who) == 1 else 12.; push = 1 - df.PUSH * (v - u)
        def place(): A = [st.look_at(w, np.zeros(3)) for w in (w0, w1)]; l = [c + A_[:, 0] * off[0] + A_[:, 1] * off[1] for c, A_ in zip((c0, c1), A)]; return l[0] + w0 * d, l[1] + w1 * d * push, l[0], l[1]
        half = 2.6 if named else 1.6; corner = np.array([[h, y] for h in (-half, half) for y in (0, top)])
        def seen(P):
            """The box of all corners of all runners at all moments, as st.project has them, but in one go."""
            e = P[0] + (P[1] - P[0]) * k[:, None]; l = P[2] + (P[3] - P[2]) * k[:, None]; z = e - l; z = z / np.linalg.norm(z, axis=1)[:, None]; x = np.stack([z[:, 2], 0 * z[:, 0], -z[:, 0]], 1); x = x / np.linalg.norm(x, axis=1)[:, None]; y = np.cross(z, x)
            Q = F[:, :, None] + x[:, None, None] * corner[None, None, :, :1] + np.array([0, 1, 0]) * corner[None, None, :, 1:] - e[:, None, None]; far = np.maximum(.1, -np.einsum('nijc,nc->nij', Q, z)); u_, v_ = np.einsum('nijc,nc->nij', Q, x) / far / tan * 16 / 9, np.einsum('nijc,nc->nij', Q, y) / far / tan
            return np.array([u_.min(), v_.min()]), np.array([u_.max(), v_.max()])
        for n in range(16):
            lo, hi = seen(place()); z = max((hi[0] - lo[0]) / (BOX[1] - BOX[0]), (hi[1] - lo[1]) / (roof - BOX[2])); m = (lo + hi) / 2 - [(BOX[0] + BOX[1]) / 2, (BOX[2] + roof) / 2]; off += m * [9 / 16, 1] * d * tan; d = min(150., max(least, d * z ** .8))
        while d < 150:
            lo, hi = seen(place())
            if max(BOX[0] - lo[0], hi[0] - BOX[1], BOX[2] - lo[1], hi[1] - roof) < .02: break
            d *= 1.03
        P = place(); hid = 0.
        for n, a in list(enumerate(k))[::3]:
            e, l = P[0] + (P[1] - P[0]) * a, P[2] + (P[3] - P[2]) * a
            if e[1] < s.solid(e[0], e[2]) + 1.1: hid += 1.5
            for j, i in enumerate(who):
                f = F[n][j]; g = f + [0, 3.2, 0]; hid += sum(any(q[1] < s.solid(q[0], q[2]) - .05 for q in (e + (G_ - e) * h for h in np.linspace(.05, .96, 40))) for G_ in (g, f + [0, .15, 0])) / 2 / len(who)
                hid += any(abs(q[2] - CZ - WIDE / 2 - .6) < 1. and any(abs(q[0] - x) < 3 for x in X_) for q in (e + (g - e) * h for h in np.linspace(.05, .96, 40))) / len(who)
                o = s.feet(1 - i, T[n]) + [0, 3.2, 0]; A, B = st.project(e, l, fov, g), st.project(e, l, fov, o); size = 1.3 / A[2] / tan
                if 0 < B[2] < A[2] and abs(A[0] - B[0]) < 2.9 * size * 16 / 9 and abs(A[1] - B[1]) < 4 * size: hid += 1. / len(who)
                if named and j == 0: a_, b_ = (st.project(e, l, fov, h + [0, 4.4, 0]) for h in (g, o)); hid += .3 * (abs(a_[1] - b_[1]) < .09 and abs(a_[0] - b_[0]) < 4.8 / A[2] / tan * 16 / 9)
                if len(who) == 1 and 0 < B[2] < A[2] * 1.6 and abs(B[0]) < 1 + 1.6 / B[2] / tan * 16 / 9: hid += .35          # half of the other one in the picture
        return (*P, d, hid / max(1, len(k[::3])))

    def shoot(s, kind, who, u, v, named, roof=BOX[3]):
        """The best side for a kind of picture: nobody hidden, near, and not where the last one stood."""
        V, fov, swing, along = VIEWS[kind]; best = None
        for n, (az, el) in enumerate(V):
            q = s.fit(who, u, v, az, el, fov, named, swing, along, roof); z = 9 * q[5] + .008 * q[4] + .06 * n + (0 if s.last is None or not .5 < q[4] / s.last[1] < 2 else 3. if abs(st.wrap(az - s.last[0])) < 20 else 1. if abs(st.wrap(az - s.last[0])) < 28 else 0)          # near after far is another picture, from the same side too
            if best is None or z < best[0]: best = (z, az, q)
        q = best[2]; s.last = best[1], q[4]; return glide(u, v, q[0], q[1], q[2], q[3], fov), q


# ---------- the stage
class Set(df.Stage):
    def course(s, p, R, a, b):
        """The strip of a round, there from a to b."""
        c, C = s.c, COURSES[R['course']]; n = [0]; kw = dict(anim='none', end=b)
        def B(at, size, col, roll=0., **k): n[0] += 1; s.block(f'{p}{n[0]}', (wx(at[0]), at[1], CZ), (size[0], size[1], WIDE), col, a, **kw, **(dict(turn=[0, 0, roll]) if roll else {}), **k)
        C['build'](B, c, C['base']); up = C['base'] + C['ground'](LONG + 1); L = lambda i, x, y, z, size, col, **k: s.block(p + i, (x, y, z), size, col, a, **kw, **k)
        L('s', wx(0) + .5, C['base'] + .03, CZ, (1., .1, WIDE), df.GOOD, material='Neon'); [L(f'f{j}{k}', wx(LONG) - .6 - 1.2 * j, up + .03, CZ - WIDE / 2 + 1 + 2 * k, (1.2, .1, 2.), ('#14182a', '#ffffff')[(j + k) % 2]) for j in range(2) for k in range(8)]
        for j, y in enumerate((C['base'], up)): L(f'p{j}', wx((0, LONG)[j]) + .4, y + 4.5, CZ + WIDE / 2 + .6, (.6, 9, .6), '#ffffff'); [L(f'q{j}{k}{m}', wx((0, LONG)[j]) - .4 - k, y + 8.4 - m, CZ + WIDE / 2 + .6, (1., 1., .2), df.GOOD if not j else ('#14182a', '#ffffff')[(k + m) % 2]) for k in range(3) for m in range(2)]          # flags on the far side: nothing stands before the runners
    def tag(s, i, who, name, col, a, b): w = max(3., len(name) * .95); s.block(i, (0, 7.6, 0), (w, 1.5, .1), col, a, 'none', b, 'Text', text=name, face='camera', follow=who)


def run_on(S, who, i, G):
    """All actions of one runner in one race: comes up, runs as measured, stands."""
    r = G.runs[i]; base = G.c['base']; e = G.a - G.t0; at = lambda X, y: [round(wx(X), 4), round(base + y, 4), LANE[i]]; soon = lambda t: max(G.a + .01, t); X, y = r.at(e); K = r.knots
    if G.a > 0: S.act(who, G.a, 'walk', to=at(X, y), speed=.01)
    for (t, x, h), (t1, x1, h1) in zip(K, K[1:]):
        if t1 <= e + .001 or G.t0 + t >= G.b or x1 - x < .05: continue
        v = (x1 - x) / (t1 - t); o = .06 if t1 < K[-1][0] else 0.; S.act(who, soon(G.t0 + t), 'walk', to=at(x1 + v * o, h1 + max(-40., min(40., (h1 - h) / (t1 - t))) * o), speed=round(v, 4))          # aims a little too far: the next piece takes over before it stops
    for t, h, v, t1, h1 in r.arcs:
        if t1 <= e + .02 or G.t0 + t >= G.b: continue
        S.act(who, soon(G.t0 + t), 'jump', power=round((v - st.G * max(0., e - t)) / st.JUMP, 4), up=round(base + h1, 4))
    return r


def play(S, G, people, shots):
    """What both do before the start and after the finish. shots: (from, to, eye, role)."""
    real = S.user is not None
    for i, who in enumerate(people):
        r = run_on(S, who, i, G); go = G.t0 - RUNUP; back = G.t0 + r.done + .04; n = m = 0; o = people[1 - i]; gone = G.t0 + max(q.done for q in G.runs) + .06
        for u, v, eye, role in shots:
            to = [round(float(eye[0]), 2), 0, round(float(eye[2]), 2)]
            if u < go - .5: S.act(who, max(u, G.a + .02), (df.TALK['normal'][n % 3] if not i else ('sway', 'think', 'shrug')[n % 3]) if role != 'guess' else ('think', 'shrug')[(i + n) % 2], to=to); n += 1
            for t in [max(u, back)] if v > back + .15 and u >= G.a and r.there else []:
                if G.won is None: S.act(who, t, 'shrug', to=to); t > gone - .1 and S.act(who, t + .02, 'look', to=o)
                else: S.act(who, t, (('celebrate' if real and not i and not m % 2 else 'cheer') if G.won == i else ('shrug', 'clap', 'facepalm')[m % 3]), to=to)
                m += 1
        if go > G.a + .1: S.act(who, max(G.a + .03, go - .42), 'idle'); S.act(who, max(G.a + .03, go - .42), 'turn', yaw=90)
        if not r.there and G.t0 + r.stuck < G.b: S.act(who, max(G.a + .02, G.t0 + r.stuck + .02), 'run')          # runs on the spot against the wall


def down(S, who, t, to, yaw):
    """Off the stage in one step, under the plate, to where this copy comes up next. A real avatar has no way to be hidden, so there are two of each runner and they take turns."""
    S.act(who, t, 'jump', power=-60, up=DEEP); S.act(who, t, 'walk', to=[round(to[0], 4), DEEP, round(to[2], 4)], speed=1e5); S.act(who, t + .2, 'idle'); S.act(who, t + .2, 'turn', yaw=yaw)


def second(a, b, mine, W):
    """desk_film.soon wants three pictures. A short first line gets two: the word nearest to 0.95 s."""
    bare = lambda t: re.sub(r'[^a-z0-9]', '', t.lower()); ok = [w for w in mine[1:] if df.words(w[0]) == [bare(w[0])] and .6 <= w[1] - .08 - a <= 1.25 and b - w[1] > .85]
    if not ok: return None
    w = min(ok, key=lambda w: abs(w[1] - .95)); k = [x for x in W if bare(x[0]) == bare(w[0])].index(w); return [(w[1] - .08, bare(w[0]) + (f'#{k + 1}' if k else ''))]


def build(name, form, W, spans, user=None, look=0, scenes='scenes'):
    """W: (word, from, to, line). spans: (from, to) of each line. Returns the scene plan, and shots, graphics and sounds for the cut. The same call as in desk_film.py."""
    said = [[w for w in W if w[3] == i] for i in range(len(spans))]; spans = [(w[0][1], max(w[-1][2], a[1])) if w else tuple(a) for w, a in zip(said, spans)]
    c = df.LOOKS[look % len(df.LOOKS)]; S = Set(c, user); L = form['lines']; N = [x.strip() for x in form['names']]; R = form['rounds']; hop = form.get('hop', [True, False]); n = len(L); COL = ('#ffffff', c['pad'])
    early = [0.] + [.08 + min(.12, max(0., (spans[i][0] - spans[i - 1][1] - .08) * .6)) for i in range(1, n)]; start = [0.] + [max(0, spans[i][0] - early[i]) for i in range(1, n)]; length = round(spans[-1][1] + .8, 3); stop = start[1:] + [length]; swap = lambda t: max(0., round(t * 30) / 30 - .02)          # the stage changes between two pictures, half a frame before the cut
    res = [next(i for i, x in enumerate(L) if x['role'] == 'result' and x['round'] == r) for r in range(1, len(R) + 1)]; first = [1] + [next(i for i, x in enumerate(L) if i and x.get('round') == r) for r in range(2, len(R) + 1)] + [n - 1]
    h = form.get('hook') or 1 + max(range(len(R)), key=lambda k: clash(R[k])); G = [Race(R[h - 1], hop, 0., swap(start[1]), 0., 0)]; T0 = G[0].first(); G[0] = Race(R[h - 1], hop, 0., swap(start[1]), -min(.45 * T0, max(.35, T0 - stop[0] + .1)), 0)          # the film opens in the middle of the race in which most happens
    for r in range(len(R)): q = Race(R[r], hop, 0, 1, 0., 0); G.append(Race(R[r], hop, swap(start[first[r]]), swap(start[first[r + 1]]), start[res[r]] + .35 - q.first(), (r + 1) % 2))          # the winner comes in just after the cut to the result
    card = carded(form, start, G); own = lambda i: 0 if not i else next(r + 1 for r in range(len(R)) if first[r] <= i < first[r + 1]); cast = [['me', 'noob'], ['me2', 'noob2']]; end = swap(start[-1]); at_end = len(G) % 2
    cams, shots, seq, turns = [], [], [[] for _ in G], {}
    def turn(k, d): turns[k] = turns.get(k, -1) + 1; return d[turns[k] % len(d)]
    last = None
    def film(i, j, u, v, word, cam):
        nm = f's{i + 1:02}{"abcd"[j]}'; f0 = max(0, round(u - .1, 3)); cams.append(dict(name=nm, **{'from': f0, 'to': round(min(length, v + .22), 3)}, **cam)); shots.append(dict(at=word, clip=f'{name}/{nm}', **{'from': round(u - f0, 3)}, **({'open': True} if not shots else {})))
    for i, x in enumerate(L):
        a, b = start[i], stop[i]; mine = said[i]; head = (f'line {i + 1}-{early[i] - .08:.2f}' if early[i] > .085 else f'line {i + 1}') if i else 0; C = df.cuts(a, b, mine, W, 1.65); C = (df.soon(a, b, mine, W, C) or second(a, b, mine, W) or C) if not i else C
        P = [(a, head)] + (C if i < n - 1 or b - a > 5 else []); P = [(p[0], P[j + 1][0] if j + 1 < len(P) else b, p[1]) for j, p in enumerate(P)]
        if i == n - 1:
            for j, (u, v, word) in enumerate(P): film(i, j, u, v, word, finale(u, v, j))
            continue
        g = G[own(i)]
        for j, (u, v, word) in enumerate(P):
            m = (u + v) / 2; go = g.t0 - RUNUP; calm = min((0, 1), key=lambda k: np.ptp([g.feet(k, t)[1] for t in np.linspace(u, v, 12)]) + .1 * (turns.get('calm', 0) % 2 == k))
            if u - .02 <= g.F - .1 and g.F < v - .15 and i and x['role'] == 'result': kind, who = 'finish', [0, 1] if g.won is None or clash(g.R) < 1 or g.runs[1 - g.won].at(g.F - g.t0)[0] > LONG - 16 else [g.won]          # the other one is in it when he is near
            elif v < go + .3: kind, who = turn('pre', (('near', [0]), ('near', [1]), ('line', [0, 1]))) if x['role'] in ('who', 'why') else turn('ask', (('line', [0, 1]), ('near', [1]), ('near', [0])))
            elif u < g.F - .2: kind, who = (('side', [0, 1]), ('near', [calm]), ('front', [0, 1]), ('chase', [0, 1]))[j % 4] if not i else ('chase', [0, 1]) if u < g.t0 and last != 'chase' else turn('run', (('side', [0, 1]), ('front', [0, 1]), ('near', [calm]), ('chase', [0, 1])))
            elif g.won is None: kind, who = turn('tie', (('both', [0, 1]), ('near', [0]), ('over', [0, 1]), ('near', [1])))
            elif not g.runs[1 - g.won].there: kind, who = turn('held', (('stuck', [1 - g.won]), ('both', [0, 1]), ('stuck', [1 - g.won]), ('over', [0, 1])))          # the one who is stuck is the story
            else: kind, who = turn('won', (('near', [1 - g.won]), ('both', [0, 1]), ('near', [g.won]), ('over', [0, 1])))
            if kind == 'near' and i and u < g.F and g.R is G[0].R and go < u: kind, who = 'side', [0, 1]          # the opening had that one
            if kind == last: kind, who = ('both', [0, 1]) if u > g.F and last != 'both' else ('front', [0, 1]) if last != 'front' and go < u < g.F else ('over', [0, 1])
            if len(who) > 1 and abs(np.subtract(*(q.at(m - g.t0)[0] for q in g.runs))) > 14 and kind != 'chase': kind, who = ('side', [0, 1]) if last != 'side' else ('stuck', [1 - g.won]) if g.won is not None and u > g.F else ('near', [calm])          # so far apart only the wide side view has both
            last = kind; named = len(who) > 1 and kind != 'over'; cam, q = g.shoot(kind, who, u, v, named, .27 if u < card - .05 else .38 if x['role'] == 'result' else BOX[3]); film(i, j, u, v, word, cam); seq[own(i)].append((u, v, q[0], x['role'])); 
            if named: [S.tag(f'n{i}{j}{k}', cast[g.copy][k], N[k], COL[k], u if u <= 0 else swap(u), swap(v)) for k in (0, 1)]
    for k, g in enumerate(G):          # who is where: this copy plays, the other one goes to where it comes up next
        S.course(f'c{k}', g.R, g.a, g.b); play(S, g, cast[g.copy], seq[k]); later = next((q for q in G[k + 1:] if q.copy == g.copy), None)
        for i, who in enumerate(cast[g.copy]): X, _ = later.runs[i].at(later.a - later.t0) if later else (0, 0); down(S, who, g.b, [wx(X), 0, LANE[i]] if later else podium(form, i), 90 if later else 0)
    for k in (0, 1):
        g = next((q for q in G if q.copy == k), None)
        for i, who in enumerate(cast[k]):
            X, y = g.runs[i].at(g.a - g.t0); pos = [round(wx(X), 4), round(g.c['base'] + y, 4) if g.a <= 0 else DEEP, LANE[i]]
            S.people.append(dict(id=who, at=pos, yaw=90, pose='idle', **(dict(user=user) if user and not i else dict(look=dict(skin='yellow', shirt=('blue', 'red')[i], pants=('lime', 'blue')[i])))))
    for i, who in enumerate(cast[at_end]):          # the end: both on their steps, a few fans behind
        p = podium(form, i); S.act(who, end, 'walk', to=[p[0], p[1], p[2]], speed=.01); S.act(who, end + .02, ('celebrate' if user and not i else 'cheer') if p[1] > 2.5 or not wins(form)[2] else 'clap', to=[p[0], 0, p[2] - 30]); S.act(who, start[-1] + (length - start[-1]) * .5, ('point', 'shrug')[i], to=[CX, 0, CZ - 30])
    for i, h_ in ((0, podium(form, 0)[1]), (1, podium(form, 1)[1])): p = podium(form, i); S.block(f'step{i}', (p[0], h_ / 2, p[2]), (4, h_, 4), (c['a'], c['b'])[i], end, 'none'); S.text(f'plate{i}', N[i], (p[0], h_ / 2, p[2] - 2.1), 3.7, min(1.3, h_ - .5), '#ffffff', end, None, 'none')
    S.block('rug', (CX, .1, CZ), (26, .2, 18), c['pad'], end, 'none')
    for j, (dx, dz) in enumerate(((7.4, 3.4), (-7.4, 3.4), (0, 5.4), (5.6, 7), (-5.6, 7), (2.4, 9), (-2.4, 9), (8.4, 9), (-8.4, 9))): S.noob(f'fan{j}', (CX + dx, .2, CZ + dz), 0, end + .04 * j, 'cheer')
    graphics(S, form, G, L, start, stop, c, N, own, first, shots, cams, look, length)
    plan = dict(name=name, map='baseplate', at='open', length=length, mood='vivid', floor=c['floor'], sun='front', fps=30, people=S.people, actions=sorted(S.acts, key=lambda q: q['t']), props=S.props, visuals=S.vis, cameras=cams)
    return plan, shots, S.gfx, sorted(S.snd, key=lambda q: q['at'])


def wins(form): V = [verdict(r) for r in form['rounds']]; a, b = V.count(0), V.count(1); return a, b, a != b
def podium(form, i): a, b, d = wins(form); return [CX + (3. if not i else -3.), 2. if not d else 3.2 if (a > b) == (not i) else 1.8, CZ]
def finale(a, b, j):
    """Both on their steps, then slowly back until the fans are in it."""
    K = lambda t, x, y, d, up: dict(t=round(t, 3), pos=[round(CX + x, 3), round(y, 3), round(CZ - d, 3)], look=[CX, up, CZ], fov=50); return dict(keys=[K(a - .4, 2., 6.4, 24.6, 2.5), K(a + .3, 1.8, 6.4, 24.8, 2.5), K(a + 1.3, 1.2, 8., 27., 2.2), K(b + .8, -.6, 9., 29.4, 1.9)])


def knows(kind):
    """Can the editor next door draw this?"""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'video-style-studio', 'tools')
    if d not in sys.path and os.path.exists(os.path.join(d, 'voice_cut.py')): sys.path.append(d)
    try: import voice_cut; return kind in voice_cut.GRAPHICS
    except ImportError: return False
def carded(form, start, G):
    """Until when the viewer's comment is there: line 1, but 2 to 3 seconds, and gone before the countdown. 0: no comment."""
    if not form.get('comment'): return 0.
    e = min(3., max(2., start[1] - .03)); return e if G[1].t0 - RUNUP > e + 1.6 else min(e, start[1] - .03)


def graphics(S, form, G, L, start, stop, c, N, own, first, shots, cams, look, length):
    """Round, clock, result, key words. One thing at a time in the upper part."""
    R = form['rounds']; names = [' '.join(w[:1].upper() + w[1:] for w in called(r).split()) for r in R]; n = len(L); say = lambda t: df.tint(' '.join(w[:1].upper() + w[1:] for w in t.split())); busy = []; r3 = lambda t: round(float(t), 3)
    def add(a, b, **k): S.gfx.append(dict(at=r3(a), until=r3(b), **k)); busy.append((a, b))
    card = carded(form, start, G) if knows('comment_card') else 0.
    if card: add(0., card, kind='comment_card', text=form['comment'].strip())
    clock = sorted(range(len(R)), key=lambda k: -clash(R[k]))[:max(2, round(length / 8))]          # the editor allows one game sign in 8 seconds: the round with the least in it goes without
    for r, g in enumerate(G[1:]):
        a, b = start[first[r]], start[first[r + 1]]; e = max(a + .06, g.t0); go = g.t0 - RUNUP; res = next(i for i, x in enumerate(L) if x['role'] == 'result' and x['round'] == r + 1); K = []
        S.gfx.append(dict(kind='chapters', at=r3(max(a, card + .05) if card else a), until=r3(b), items=names, now=r + 1, color=c['key'], y=.082))
        if go > a + .1:          # 3, 2, 1 when there is time, else only GO
            one = .5; k = min(3, int((go - a - .5) / one)); k = k if k > 1 else 0
            for j in range(k): add(go - one * (k - j), go - one * (k - j) + one - .04, kind='big', text=str(k - j), y=.22, color='y', quiet=True); S.sound(go - one * (k - j), 'tick', -6)
            add(go, g.t0 + .16, kind='big', text='*GO!*', y=.22, color='g', quiet=True); S.sound(go, 'ding', -5); K = [go - one * k]; e = g.t0 + .22
        S.sound(max(a + .02, g.t0 - .05), 'airfast', -8)
        if g.F - e > .8 and r in clock: S.gfx.append({**dict(kind='hud_timer', at=r3(e + .06), until=r3(g.F + .4), take=r3(g.F - e), to=r3(g.first()), red=0, digits=2, y=.185), 'from': r3(max(0., e - g.t0))}); busy.append((e, g.F + .4))
        S.gfx.append(dict(kind='board', at=r3(g.F + .5), until=r3(stop[res]), title=L[res]['title'].strip(), rows=[[a_, b_] for a_, b_ in zip(N, shown(R[r]))], every=.12, y=.21, x=.47)); busy.append((g.F + .45, stop[res]))
        S.sound(g.F, 'ooh' if g.won is None else 'cheer', -6); S.sound(g.F + .5, ('pop', 'plop'), -8)
        for q in g.runs:
            if not q.there and g.t0 + q.stuck + .1 < g.b: S.sound(g.t0 + q.stuck + .1, 'wrong', -9)
    for i, x in enumerate(L):
        t = x.get('title', '').strip()
        if x['role'] in ('go', 'result') or not t: continue
        a = max(start[i] + .1 if i else 0., card + .05 if card else 0.); b = stop[i] - .03
        for p, q in busy: b = min(b, p - .03) if p < b and q > a and p > a else b
        if b - a > .7 and not any(p < b and q > a for p, q in busy): S.gfx.append(dict(kind='big', at=r3(a), until=r3(b), text=say(t), y=.17, color=c['key'], quiet=not i))
    S.gfx.append(dict(kind='speedlines', at=.05, until=.8, x=.5, y=.5, quiet=True)); S.sound(0, 'airfast', -6); S.sound(start[-1] + .1, 'cheer', -9)
    kinds = (('shape_wipe', 'slide_push'), ('page_peel', 'shape_wipe'), ('zoom_through', 'shape_wipe'))[look % 3]; most = min(3, max(2, round(length / 13))); new = [f for f in first[1:-1]][:most]
    for j, i in enumerate(new): S.gfx.append(dict(kind=kinds[j % 2], at=next(s['at'] for s in shots if s['clip'].endswith(f's{i + 1:02}a')), **({'shape': 'stud'} if kinds[j % 2] == 'shape_wipe' else {})))


def told(form, r): R = form['rounds'][r - 1]; return f'{COURSES[R["course"]]["about"]}, {LONG} studs: ' + ', '.join(f'{n} {r_["seconds"]} s' if r_.get('there', True) else f'{n} does not arrive within {r_["seconds"]} s' for n, r_ in zip(form['names'], R['runs']))
def cutfile(form):
    """The cut file before the voice: lines and facts. Each measured round is one fact."""
    L, R = form['lines'], form['rounds']; H = form.get('hook') or 1 + max(range(len(R)), key=lambda k: clash(R[k])); fact = lambda x: H if x['role'] == 'hook' else x.get('round') if x['role'] in ('go', 'result', 'why') else 0; made = form.get('made_up')
    return dict(game='roblox', fps=30, scenes='scenes', voice='voice', facts={f'r{r}': dict(claim=told(form, r), source='made up, not measured' if made else form['source'], proof='none' if made else 'game') for r in range(1, len(R) + 1)},
                lines=[dict(say=x['say'], **(dict(read=x['read']) if x.get('read', x['say']) != x['say'] else {}), feel=x.get('feel', 'normal'), **(dict(fact=f'r{fact(x)}') if fact(x) else dict(opinion=True))) for x in L], shots=[], captions=dict(df.CAPTIONS, keys={}), music=dict(on=False), sound_design=True, graphics=[], sounds=[])


def rounds(result, courses):
    """"rounds" for a form out of what the measurement returned: a list of course, hop, time, there, path. Runner 1 jumps, runner 2 walks. The first repeat is taken, the others must agree."""
    q = result.get('returned', result) if isinstance(result, dict) else result; q = json.loads(q) if isinstance(q, str) else q; o = []
    for c in courses:
        runs = []
        for hop in (True, False):
            A = [x for x in q if x.get('course') == c and x.get('hop') == hop and not x.get('error')]
            if not A: raise ValueError(f'{c}: nobody measured {"jumping" if hop else "walking"}')
            if len({x['there'] for x in A}) > 1 or max(x['time'] for x in A) - min(x['time'] for x in A) > 2 * TIE: raise ValueError(f'{c}: the repeats do not agree: ' + ', '.join(f'{x["time"]} s' for x in A))
            runs.append(dict(seconds=A[0]['time'], there=A[0]['there'], path=A[0]['path']))
        o.append(dict(course=c, title=c, runs=runs))
    return o


def main(a):
    if any(x in ('-h', '--help') for x in a): print(__doc__); return 0
    if not a or a[0] == 'courses': [print(f'{k:8}{v["about"]}') for k, v in COURSES.items()]; return 0
    if a[0] == 'rounds': print(json.dumps(rounds(json.load(open(a[1], encoding='utf-8')), a[2:]))); return 0
    form = json.load(open(a[1], encoding='utf-8')); B = check(form); [print('FAIL |', b) for b in B]
    if B or a[0] == 'check': print(f'{len(form["lines"])} lines, {len(form["rounds"])} rounds, {sum(len(x["say"].split()) for x in form["lines"])} words,' if not B else '', 'fine' if not B else f'{len(B)} faults'); form.get('made_up') and print('MADE UP numbers: only for a test, never to be shown as measured'); return bool(B)
    put = lambda f, o: open(f, 'w', encoding='utf-8', newline='\n').write(json.dumps(o, ensure_ascii=False, indent=1))
    if a[0] == 'cut': put(a[2], cutfile(form)); print('wrote', a[2]); return 0
    W = json.load(open(os.path.join(a[2], 'words.json'), encoding='utf-8')); f = os.path.join(a[2], 'cut.json'); C = json.load(open(f, encoding='utf-8')); P, C['shots'], C['graphics'], C['sounds'] = build('main', form, [tuple(x) for x in W['words']], [tuple(x) for x in W['lines']], form.get('user'), form.get('look', 0)); put(os.path.join(a[2], 'scene.json'), P); put(f, C); print(f'{len(P["cameras"])} cameras, {P["length"]} s, {len(P["props"])} props, {len(P["people"])} people, {len(C["graphics"])} graphics, {len(C["sounds"])} sounds'); return 0


if __name__ == '__main__': sys.exit(main(sys.argv[1:]))
