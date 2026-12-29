"""Self-test of the test film (race_film.py). Run after every change: python tools/test_race.py
With forms behind it, `python tools/test_race.py DIR/form.json`, it puts these through the same checks: good for a form with real measurements.
All numbers in here are MADE UP. No Studio, no Blender."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import contextlib, copy, io, json, os, sys, tempfile
sys.dont_write_bytecode = True; sys.stdout.reconfigure(encoding='utf-8')
import numpy as np, race_film as rf, stage as st
E = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'examples'); load = lambda f: json.load(open(f, encoding='utf-8')); bare = lambda o: json.loads(json.dumps(o))

def spoken(form, rate=2.7, wait=0.):
    """(words, lines) as words.json has them, every word as long as its letters."""
    O, L, t = [], [], wait
    for i, x in enumerate(form['lines']):
        Q = x['say'].split(); n = sum(len(w) + 2 for w in Q); d = len(Q) / rate; a = t
        for w in Q: O.append((w, t, t + d * (len(w) + 2) / n, i)); t += d * (len(w) + 2) / n
        L.append((a, t)); t += .07
    return O, L
SHOT = []; shoot = rf.Race.shoot
def watched(s, kind, who, *a, **k): o = shoot(s, kind, who, *a, **k); SHOT.append((s.R['course'], kind, tuple(who), round(float(o[1][5]), 2))); return o
rf.Race.shoot = watched
def film(form, look=0, rate=2.7, user=None, wait=0.): O, L = spoken(form, rate, wait); return (*rf.build('main', form, O, L, user, look), O, L)

def sound_plan(F, D):
    """What must hold in every test film: cuts on their words, clips without a gap, one sign at a time, everything inside the film."""
    P, shots, G, snd, O, L = D; C = {c['name']: c for c in P['cameras']}; end = P['length']; at = []
    for s in shots: c = C[s['clip'].split('/')[1]]; at.append(c['from'] + s['from'])
    assert at[0] == 0 and shots[0].get('open') and len(C) == len(shots); D_ = np.diff(at + [end]); assert D_[1:].min() > .8 and .6 <= round(D_[0], 3) <= 1.25, ('the second picture comes after', D_[0], D_)
    assert D_[:-1].max() <= 3.7, ('a picture stands too long', D_.round(2))
    for s, a, b in zip(shots, at, at[1:] + [end]): c = C[s['clip'].split('/')[1]]; assert c['to'] >= b - .02 or b == end, (c, b)
    for a, b in zip(P['cameras'], P['cameras'][1:]):
        w = [np.array(c['keys'][0]['pos']) - np.array(c['keys'][0]['look']) for c in (a, b)]; q = [v / np.linalg.norm(v) for v in w]; d = [np.linalg.norm(v) for v in w]
        assert np.degrees(np.arccos(np.clip(q[0] @ q[1], -1, 1))) > 14 or not .7 < d[0] / d[1] < 1.4, ('the same angle twice', a['name'], b['name'])
    assert all(np.linalg.norm(np.array(c['keys'][0]['pos']) - c['keys'][-1]['pos']) > .2 for c in P['cameras']), 'a camera stands still'
    assert all(0 <= g['at'] < g['until'] <= end + .001 for g in G if 'until' in g), [g for g in G if 'until' in g and not 0 <= g['at'] < g['until'] <= end]
    top = sorted((g['at'], g['until'], g['kind']) for g in G if g['kind'] in ('big', 'hud_timer', 'board')); assert all(a[1] <= b[0] + .001 for a, b in zip(top, top[1:])), ('two signs in one place', [(a, b) for a, b in zip(top, top[1:]) if a[1] > b[0] + .001])
    T = [g for g in G if g['kind'] in ('shape_wipe', 'slide_push', 'page_peel', 'zoom_through')]; assert len(T) <= 3 and {g['at'] for g in T} <= {s['at'] for s in shots[1:]}
    B = [g for g in G if g['kind'] == 'board']; assert [[r[1] for r in g['rows']] for g in B] == [rf.shown(r) for r in F['rounds']], 'the board must have what was measured'
    assert all(0 <= s['at'] <= end for s in snd); [st.col(q['color']) for q in P['props'] if 'color' in q]; st.col(P['floor'])

EDIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'video-style-studio', 'tools'); sys.path.append(EDIT)
try: import voice_cut as V
except ImportError: V = None
def editor(F, D):
    """What the editor next door says about lines and graphics."""
    if not V: return
    P, shots, G, snd, O, L = D; C = {**rf.cutfile(F), 'shots': shots, 'graphics': [g for g in G if g['kind'] != 'comment_card'], 'sounds': snd, '_dir': '.'}; end = P['length']; bad = [x for x in V.overlay().check(V, C, O, L, V.shots(C, O, end), end) if x[0] != 'ok']; assert not bad, bad
def reactions(F, D):
    """Winner cheers, the other one shrugs, at a tie they look at each other."""
    ch = [g for g in D[2] if g['kind'] == 'chapters']; tm = [g for g in D[2] if g['kind'] == 'hud_timer']
    for r, (R, c) in enumerate(zip(F['rounds'], ch)):
        t = next((g for g in tm if c['at'] <= g['at'] < c['until']), None); who = ('me2', 'noob2') if r % 2 == 0 else ('me', 'noob'); won = rf.verdict(R)
        if not t: continue
        t0 = t['at'] - .06 - t['from']
        for i, w in enumerate(who):
            if not R['runs'][i].get('there', True): continue
            A = [a for a in D[0]['actions'] if a['who'] == w and t0 + R['runs'][i]['seconds'] < a['t'] < c['until'] - .1 and a['do'] in ('cheer', 'celebrate', 'shrug', 'clap', 'facepalm', 'look')]
            if A: assert A[0]['do'] in (('cheer', 'celebrate') if won == i else ('shrug',)), (r + 1, w, A[0]['do'])
            if won is None and A and all(q.get('there', True) for q in R['runs']): assert any(a['do'] == 'look' for a in A), (r + 1, w)
def ending(D):
    """Names on the steps and heads: inside the picture, above the captions, below the title."""
    P = D[0]; c = P['cameras'][-1]; K = c['keys']; end = P['length']; N = [q for q in P['props'] if q['id'].startswith('plate')]; assert len(N) == 2
    for t in np.linspace(c['from'] + D[1][-1]['from'], end - .03, 12):
        j = max(k for k in range(len(K) - 1) if K[k]['t'] <= t); w = st.smooth((t - K[j]['t']) / (K[j + 1]['t'] - K[j]['t'])); eye, look = (np.array(K[j][n]) + (np.array(K[j + 1][n]) - K[j][n]) * w for n in ('pos', 'look'))
        for q in N:
            b, z = np.array(q['at']), q['size']; E_ = [st.project(eye, look, K[0]['fov'], b + [h * z[0] / 2, y, 0]) for h in (-1, 1) for y in (0, z[1])]; assert all(abs(x) < .95 and (1 - y) / 2 < .625 for x, y, _ in E_), ('a name on a step is cut off or under the captions', round(t, 2), [(round(x, 2), round((1 - y) / 2, 2)) for x, y, _ in E_])
        for i in (0, 1): y = st.project(eye, look, K[0]['fov'], np.array([next(q for q in P['props'] if q['id'] == f'step{i}')['at'][0], next(q for q in P['props'] if q['id'] == f'step{i}')['size'][1] + 5.3, rf.CZ]))[1]; assert (1 - y) / 2 > .215, ('a head is under the title', round((1 - y) / 2, 3))
def rf_cut(D): return next(c['from'] + s['from'] for s in D[1] for c in D[0]['cameras'] if str(s['at']).startswith('line 2') and s['clip'].endswith(c['name']))          # when line 2 starts
def as_measured(F, D, S, far=1.6):
    """The runners in the film against the measurement: when they cross the finish, and where they are every 0.1 s."""
    P, G = D[0], D[2]; ch = [g for g in G if g['kind'] == 'chapters']; tm = [g for g in G if g['kind'] == 'hud_timer']; seen = 0; org = S.track[0]['noob'][0] - np.array(next(p for p in P['people'] if p['id'] == 'noob')['at'], float); X = lambda q: rf.CX + rf.LONG / 2 - (q - org[0])
    for r, (R, c) in enumerate(zip(F['rounds'], ch)):
        g = next((g for g in tm if c['at'] <= g['at'] < c['until']), None)
        if not g: continue
        t0 = g['at'] - .06 - g['from']; copy_ = ('me2', 'noob2') if r % 2 == 0 else ('me', 'noob'); base = rf.COURSES[R['course']]['base']; a, b = round(c['at'] * 30) + 2, round(c['until'] * 30) - 2
        for i, q in enumerate(R['runs']):
            Z = np.array([[f / 30 - t0, X(S.track[f][copy_[i]][0][0]), S.track[f][copy_[i]][0][1] - org[1] - base] for f in range(a, min(b, len(S.track)))]); hop = F.get('hop', [True, False])[i]; run = rf.Run(R['course'], q, hop, i)
            if q.get('there', True) and Z[0, 1] < 40 and Z[-1, 1] > rf.LONG: t = np.interp(rf.LONG, Z[:, 1], Z[:, 0]); assert abs(t - q['seconds']) < .05, (R['course'], i, 'arrives after', t, 'measured', q['seconds']); seen += 1
            if not q.get('there', True): assert Z[:, 1].max() < rf.LONG, 'the one who is stuck gets through'
            for k, (x, y) in enumerate(run.path):          # a sample can lie up to two frames beside its time
                w = Z[abs(Z[:, 0] - k * .1) < .07]
                if len(w) < 4: continue
                u = np.linspace(w[0, 0], w[-1, 0], 30); e = np.min(np.hypot(np.interp(u, w[:, 0], w[:, 1]) - x, np.interp(u, w[:, 0], w[:, 2]) - y)); assert e < far, (R['course'], F['names'][i], f'{k / 10} s', 'film and measurement are apart by', round(float(e), 2), (x, y)); seen += 1
            if hop: assert np.ptp(Z[:, 2]) > 5, 'a jumper has to jump'
    return seen

def full(F, look=0, rate=2.7, user=None, wait=0., far=1.6):
    assert rf.check(F) == [], rf.check(F); D = film(F, look, rate, user, wait); sound_plan(F, D); editor(F, D); reactions(F, D); ending(D); hid = [x for x in SHOT[-len(D[1]) + 1:] if x[3] > (.4 if len(x[2]) == 1 else .65)]; assert not hid, ('somebody is hidden', hid); r, S = st.check(D[0]); bad = [x for x in r if x[0] == 'FAIL']; assert not bad, bad; return D, as_measured(F, D, S, far)

if sys.argv[1:]:
    for f in sys.argv[1:]:
        F = load(f)
        for rate in (2.7, 3.3, 3.7, 4.2): D, n = full(F, F.get('look', 0), rate); print(f'{f}: {rate} words a second, {D[0]["length"]} s, {len(D[1])} pictures, {n} places as measured')
    sys.exit()

F = load(os.path.join(E, 'race.form.json')); assert F['made_up'] and 'user' not in F
for rate in (2.2, 2.7, 3.3, 4.): D, n = full(F, 1, rate); assert n > 40, n
full(F, 0, 3.3, None, .5)          # half a second of silence before the first word

# other rounds, made up: every course, two and four rounds, ties, both stuck, the second runner wins, both jump
def form(R, hop=(True, False), n=1):
    L = [dict(role='hook', say='Watch these two run, only one is quick.', title='Who is quick?'), dict(role='who', say='We both run the same distance here.', title='Same distance')]
    for i, r in enumerate(R, 1): L += [dict(role='go', round=i, say='Here we go, both on the line and off.', title=''), dict(role='result', round=i, say='That is the time for this one.', title='Result')]
    return dict(names=['Hopper', 'Noob'], hop=list(hop), made_up=True, rounds=R, lines=L + [dict(role='end', say='What do I test next?', title='Next?')])
run = lambda s, there=True, **k: dict(seconds=s, there=there, **k); rnd = lambda c, a, b: dict(course=c, runs=[a, b])
A = [form([rnd('flat', run(3.), run(3.04)), rnd('water', run(3.1), run(8., False))]), form([rnd('blocks', run(3.3), run(6., False)), rnd('ice', run(3.4), run(2.9)), rnd('ramp', run(3.), run(3.5)), rnd('stairs', run(3.2), run(3.2))]), form([rnd('blocks', run(5., False, x=20.), run(5., False)), rnd('ramp', run(4.6), run(2.4))]), form([rnd('water', run(6., False), run(6., False)), rnd('flat', run(3.), run(3.6))], (True, True))]
for k, Q in enumerate(A):
    for rate in (2.4, 3.6): full(Q, k, rate)
assert rf.verdict(A[0]['rounds'][0]) is None and rf.shown(A[0]['rounds'][0]) == ['3.0 s', '3.0 s'] and rf.shown(A[0]['rounds'][1]) == ['3.10 s', 'stuck'] and rf.verdict(A[1]['rounds'][1]) == 1 and rf.verdict(A[2]['rounds'][0]) is None

# a path as Studio returns it: samples lie up to one frame beside their time, and the walker hangs at a wall
rng = np.random.default_rng(3); Q = copy.deepcopy(A[0])
for r in Q['rounds']:
    for i, q in enumerate(r['runs']): p = rf.Run(r['course'], q, not i, i); q['path'] = [[round(v, 2) for v in p.at(max(0., k * .1 + rng.uniform(-1, 1) / 60))] for k in range(round(q['seconds'] * 10))]
for rate in (2.7, 3.6): D, n = full(Q, 2, rate, far=2.4); assert n > 60, n          # a frame is almost a stud in height, on top of what the fit leaves
a = rf.Run('flat', Q['rounds'][0]['runs'][0], True); v = np.diff([a.at(t)[0] for t in np.arange(0, 2.9, 1 / 30)]) * 30; assert np.ptp(v) < 3, ('the runner stutters', v.round(1)); assert 4 <= len(a.arcs) <= 7, len(a.arcs)

# looks change colours and drawn transitions, nothing else. An avatar only changes who presents
D = [film(F, k, 3.3) for k in range(4)]; assert all(bare([c for c in d[0]['cameras']]) == bare(D[0][0]['cameras']) and bare(d[1]) == bare(D[0][1]) for d in D); D = full(F, 0, 3.3, 1)[0]; assert [p['id'] for p in D[0]['people'] if p.get('user')] == ['me', 'me2']

# a viewer's comment: free sky in the upper third while it is there, no other sign beside it. An editor without that kind of graphic gets the film with its title instead
Q = {**F, 'comment': 'depends on the terrain tho'}; old = rf.knows
for there in (True, False):
    rf.knows = lambda k: there
    for rate in (2.2, 3.3, 4.2):
        D = full(Q, 1, rate)[0]; P, G = D[0], D[2]; K = [g for g in G if g['kind'] == 'comment_card']; assert len(K) == there and (not there or K[0]['text'] == Q['comment'] and K[0]['at'] == 0 and 1.9 <= K[0]['until'] <= 3.), K
        if there: assert all(g['at'] >= K[0]['until'] for g in G if g['kind'] in ('big', 'chapters', 'hud_timer', 'board')), G
        else: assert G == film(F, 1, rate)[2]
        S = st.check(P)[1]; e = K[0]['until'] if there else 1.; tops = []
        for f in range(int(e * 30)):
            s = [x for x, y in zip(D[1], [next(c for c in P['cameras'] if x['clip'].endswith(c['name']))['from'] + x['from'] for x in D[1]]) if y <= f / 30 + 1e-6][-1]; c = next(c for c in P['cameras'] if s['clip'].endswith(c['name'])); u = [k['t'] for k in c['keys']]; w = st.smooth((f / 30 - u[0]) / (u[1] - u[0])); a, b = c['keys'][0], c['keys'][1]; eye, look = (np.array(a[n]) + (np.array(b[n]) - a[n]) * w for n in ('pos', 'look')); org = S.track[0]['noob'][0] - np.array(next(p for p in P['people'] if p['id'] == 'noob')['at'], float)
            for i in (('me', 'noob') if f / 30 < rf_cut(D) else ('me2', 'noob2')): x, y, z = st.project(eye, look, a['fov'], S.track[f][i][0] - org + [0, 5.4, 0]); tops += [y] if z > 0 and abs(x) < 1 else []
        assert max(tops) < .36, ('a head is under the comment', max(tops))
rf.knows = old

# faults of a form, in plain words
def faulty(word, f): Q = copy.deepcopy(F); f(Q); o = rf.check(Q); assert any(word in x for x in o), (word, o)
faulty('needs "names"', lambda q: q.pop('rounds')); faulty('two different', lambda q: q.update(names=['A', 'a'])); faulty('measured', lambda q: q.pop('made_up')); faulty('2 to 4 wanted', lambda q: q.update(rounds=q['rounds'][:1])); faulty('no course', lambda q: q['rounds'][0].update(course='lava'))
faulty('the "hook"', lambda q: q['lines'][0].update(role='who')); faulty('question', lambda q: q['lines'][-1].update(say='Bye for now everybody')); faulty('one line "result"', lambda q: q['lines'].pop(3)); faulty('"go"', lambda q: q['lines'].pop(2)); faulty('not in order', lambda q: q['lines'].insert(1, q['lines'].pop(5)))
faulty('seconds must be', lambda q: q['rounds'][0]['runs'][0].update(seconds=0)); faulty('ends at', lambda q: q['rounds'][0]['runs'][0].update(path=[[k, 0] for k in range(30)])); faulty('goes back', lambda q: q['rounds'][0]['runs'][0].update(path=[[48 - k, 0] for k in range(30)])); faulty('the run took', lambda q: q['rounds'][0]['runs'][0].update(path=[[k * 5, 0] for k in range(10)])); faulty('title', lambda q: q['lines'][1].update(title='x' * 30)); faulty('number of a round', lambda q: q.update(hook=7)); faulty('never a name', lambda q: q.update(comment=chr(64) + 'somebody says no')); faulty('feel', lambda q: q['lines'][1].update(feel='sleepy'))

# out of a measurement, facts, and the command line there and back
M = [dict(course='flat', hop=h, time=t, there=True, x=48, path=[[round(48 * k / 30, 2), 0] for k in range(31)]) for h, t in ((True, 3.), (True, 3.02), (False, 3.), (False, 3.))]
assert [q['seconds'] for q in rf.rounds(dict(returned=json.dumps(M)), ['flat'])[0]['runs']] == [3., 3.]
for bad in (M[:2], M[:1] + [dict(M[1], time=4.)] + M[2:]):
    try: rf.rounds(bad, ['flat']); raise SystemExit('a missing or shaky measurement went through')
    except ValueError: pass
C = rf.cutfile(F); assert all('made up' in f['source'] and f['proof'] != 'game' for f in C['facts'].values()) and [x.get('fact') for x in C['lines']][:4] == ['r3', None, 'r1', 'r1']
C = rf.cutfile({**{k: v for k, v in F.items() if k != 'made_up'}, 'source': 'own measurement'}); assert C['facts']['r2'] == dict(claim='24 steps, each 1 up and 2 deep, 48 studs: Jumping 3.1 s, Walking 3.6 s', source='own measurement', proof='game')
with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
    f, j = os.path.join(E, 'race.form.json'), lambda n: os.path.join(d, n); assert rf.main([]) == 0 and rf.main(['check', f]) == 0 and rf.main(['cut', f, j('cut.json')]) == 0; O, L = spoken(F, 3.3)
    with open(j('words.json'), 'w') as h: json.dump(dict(words=O, lines=L), h)
    assert rf.main(['build', f, d]) == 0; C, P = load(j('cut.json')), load(j('scene.json')); assert bare(film(F, 1, 3.3)[0]) == P and len(C['shots']) == len(P['cameras']) and C['graphics'] and C['sounds'] and len(C['lines']) == 10
assert 'MADE UP' in out.getvalue(); print('race_film: all tests passed')
