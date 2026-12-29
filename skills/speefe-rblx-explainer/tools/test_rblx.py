"""Tests for the maps, the stage and the plan check. Studio is not needed: python test_rblx.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import copy, hashlib, json, math, os, sys, tempfile, xml.dom.minidom
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import stage as st, stud_maps as sm, rblx_scene as rs, tiles as tl
W = sm.world(); assert len(W) == 10
with tempfile.TemporaryDirectory() as d: f = os.path.join(d, 'w.rbxlx'); assert sm.write(f, W) > 600; xml.dom.minidom.parse(f)
E = os.path.join(H, '..', 'examples'); E = E if os.path.isdir(E) else os.path.join(H, 'plans')   # installed skill, or the working copy
P = json.load(open(os.path.join(E, 'race.scene.json' if E.endswith('examples') else 'race.json'), encoding='utf-8')); r, S = st.check(P); assert not [x for x in r if x[0] == 'FAIL'], r
assert abs(S.events['go.arrive'] - .4 - 48 / 16) < .02 and S.events['go.arrive'] == S.events['hopgo.arrive']               # 48 studs at 16 a second, jumping or not
top = max(t['hop'][0][1] for t in S.track) - S.org[1]; assert 7.0 < top < 7.4, top                                         # a 7.2 stud jump
for c in P['cameras']:                                                                                                    # everybody a camera frames is inside its picture
    V, fr, _ = S.shots(c); who = c['frame']['who']; who = who if isinstance(who, list) else [who]
    for f, v in zip(fr, V):
        for w in who: x, y, z = st.project(*v[:3], S.track[f][w][0] + [0, 2.6, 0]); assert z > 0 and abs(x) < 1 and abs(y) < 1, (c['name'], f, w)
B = json.load(open(os.path.join(E, 'bad.scene.json' if E.endswith('examples') else 'bad.json'), encoding='utf-8')); assert [x for x in st.check(B)[0] if x[0] == 'FAIL']
def broken(f): Q = copy.deepcopy(P); f(Q); return any(x[0] == 'FAIL' for x in st.check(Q)[0])
assert broken(lambda q: q.update(map='mars')) and broken(lambda q: q.update(at='nowhere')) and broken(lambda q: q['actions'].append({'who': 'run', 'after': 'never', 'do': 'wave'})) and broken(lambda q: q['cameras'][0].update(frame={'who': 'ghost'})) and broken(lambda q: q['visuals'].append(q['visuals'][0]))
Q = copy.deepcopy(P); Q.update(map='town', at='street'); Q['actions'] = [{'who': 'run', 't': 0, 'do': 'walk', 'to': (W['town'].marks['house1'][0] - W['town'].marks['street'][0]).tolist()}]; st.check(Q)
R = st.look_at(np.array([0, 5., 20]), np.array([0, 5., 0])); assert np.allclose(R, np.eye(3))
# old plans give the same frames as before the engine grew: this number comes from the untouched code, never refresh it to make the test pass
def rnd(v):
    if isinstance(v, dict): return {k: rnd(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [rnd(x) for x in v]
    if hasattr(v, 'tolist'): return rnd(v.tolist())
    return round(float(v), 5) + 0.0 if isinstance(v, float) else v
R2 = st.load(os.path.join(E, 'race.scene.json' if E.endswith('examples') else 'race.json')); r, S = st.check(R2); o = [rs.things(R2, S), r, S.events]
for c in R2['cameras']: V, fr, _ = S.shots(c); o.append([[e, l, f, ro, rs.pack(S, i, e, l)] for i, (e, l, f, ro) in zip(fr, V)])
assert hashlib.sha256(json.dumps(rnd(o), sort_keys=True).encode()).hexdigest()[:16] == '41cd6ff55b66adf2'
# the newer parts
def plan(**k): return {'map': 'baseplate', 'at': 'open', 'length': 3, 'people': [{'id': 'a', 'at': [0, 0, 0]}], 'cameras': [{'name': 'c', 'frame': {'who': 'a'}}], **k}
def fails(**k): return [x for x in st.check(plan(**k))[0] if x[0] == 'FAIL']
def jerks(**k): return any('jerks' in x[2] for x in st.check(plan(cameras=[{'name': 'c', 'frame': {'who': 'a', 'size': ['close', k.pop('to')], 'angle': 0}, **k}]))[0])
for do in st.DOES[18:]:                                                                                                   # every new pose plays, stays finite and ends after "take"
    S = st.Scene(plan(actions=[{'who': 'a', 't': .2, 'do': do, 'take': 1}])); assert all(np.isfinite(p).all() and np.isfinite(R).all() for t in S.track for p, R in t['a'][2].values()) and S.people['a'].do == 'idle', do
for do in ('cross', 'facepalm', 'clap', 'laugh'):                                                                        # arms sit in front of the chest, not in it
    at, _, L, _, _ = st.Scene(plan(actions=[{'who': 'a', 't': 0, 'do': do}])).track[30]['a']
    for n in ('RArm', 'LArm'): q = L['Torso'][1].T @ (L[n][0] - L['Torso'][0]); assert q[2] < -.2 or (do == 'facepalm' and n == 'LArm'), (do, n, q)
S = st.Scene(plan(actions=[{'who': 'a', 't': 0, 'do': 'run', 'to': [14, 0, 0]}])); assert abs(S.events['a.run.arrive'] - .5) < .05 and S.people['a'].do == 'idle'
crowd = lambda **k: {'type': 'crowd', 'id': 'f', 'at': [20, 0, 0], **k}
S = st.Scene(plan(length=5, visuals=[crowd(n=10, cols=5, to=[20, 0, -10], do='cheer', leave=3, lose=4)], cameras=[{'name': 'c', 'frame': {'who': 'f'}}])); assert len(S.people) == 11 and S.frame(0)['f.9/Head'] is None and S.frame(60)['f.9/Head'] is not None and not S.missing
x = lambda f: sorted(S.track[f][k][0][0] for k in S.crowds['f']); assert x(150)[-1] - x(150)[0] > x(60)[-1] - x(60)[0] + 10
assert not fails(visuals=[crowd(n=40)]) and fails(visuals=[crowd(n=41)]) and fails(visuals=[crowd(do='fly')])
assert fails(actions=[{'who': 'a', 't': 9, 'do': 'fly'}]) and fails(people=[{'id': 'a', 'pose': 'fly'}]) and fails(mood='foggy') and not fails(mood='night')
for k in ('chase', 'eyes'): assert fails(cameras=[{'name': 'c', k: {'who': 'ghost'}}]) and not fails(cameras=[{'name': 'c', k: {'who': 'a'}}])
S = st.Scene(plan()); c = {'name': 'c', 'eyes': {'who': 'a'}}; e, l, *_ = S.view(c, 10); assert 4.2 < e[1] - S.org[1] < 4.8 and l[2] < e[2] - 5 and S.frame(10, e, S.hidden(c))['a/Head'] is None and S.frame(10, e)['a/Head'] is not None
e = S.view({'chase': {'who': 'a'}}, 30)[0] - S.org; assert e[2] > 10 and e[1] > 5                                           # behind and above
far = lambda c, f: np.linalg.norm(np.subtract(*S.view(c, f)[:2])); c = {'frame': {'who': 'a'}, 'drift': .06}; assert abs(far(c, 89) / far(c, 10) - .941) < .005
assert jerks(to='huge', take=.1) and not jerks(to='huge', take=.1, snap=True) and not jerks(to='medium', take=.25, snap=True)
for t in st.EFFECTS:
    v = {'type': t, 'id': 'x', 'follow': 'a'}; assert 0 < len(st.visual(v)) <= 60 and not fails(visuals=[v]), t
assert fails(visuals=[{'type': 'sparks', 'id': 'x', 'n': 61}]) and fails(visuals=[{'type': 'trail', 'id': 'x', 'follow': 'ghost'}])
assert len([p for p in st.visual({'type': 'ladder', 'id': 'l', 'steps': [[0, 1], [1, 5]]}) if p['id'].startswith('l.s')]) == 5 and fails(visuals=[{'type': 'ladder', 'id': 'l', 'steps': [[0, 3], [1, 1]]}]) and fails(visuals=[{'type': 'ladder', 'id': 'l', 'axis': 'w', 'steps': [[0, 1]]}])
for name in ('ladder.scene.json', 'studio.scene.json'):
    if os.path.exists(os.path.join(E, name)): r, S = st.check(st.load(os.path.join(E, name))); assert not [x for x in r if x[0] == 'FAIL'], r
P2 = plan(visuals=[{'type': 'screen', 'id': 'tv', 'at': [0, 0, 5]}], cameras=[{'name': 'c', 'pos': [0, 5, -20], 'look': [0, 5, 5]}]); S = st.Scene(P2)
with tempfile.TemporaryDirectory() as d: rs.log(P2, S, d); q = json.load(open(os.path.join(d, 'log.json')))['screens']['tv']['c']; tl_, tr, br, bl = q[0]; assert len(q) == 90 and tl_[0] < tr[0] and tl_[1] < bl[1] and br[0] > bl[0] and all(0 < a < 1 for p in q[0] for a in p)
# strips: a point lands on the same captured pixel whether it goes through the film picture or through the tipped camera
for fov in (38, 50, 70):
    L = tl.layout(fov, 1641, 665); f = 960 / math.tan(math.radians(fov) / 2); rng = np.random.default_rng(1); seen = np.zeros(1920, bool)
    for t in L:
        y0, y1 = t['rows']; seen[y0:y1] = True; assert t['density'] >= 1.2, (fov, t['density'])
        for u, v in zip(rng.integers(0, 1080, 200), rng.integers(y0, y1, 200)):
            d = np.array([(u + .5 - 540) / f, (960 - v - .5) / f, -1.]) * rng.uniform(5, 200); q = tl.pitch(t['pitch']).T @ d; ft = 665 / 2 / math.tan(math.radians(t['fov']) / 2)
            x, y = q[0] / -q[2] * ft + 1641 / 2 - .5, 665 / 2 - q[1] / -q[2] * ft - .5
            assert abs(x - t['mx'][v - y0, u]) < .01 and abs(y - t['my'][v - y0, u]) < .01 and -1 < x < 1642 and -1 < y < 666, (fov, u, v, x, y)
    assert seen.all()
    total = np.zeros(1920)
    for t in L: total[t['rows'][0]:t['rows'][1]] += t['w'][:, 0, 0]
    assert np.allclose(total, 1)                                                                                          # the blend weights add up
    pic, worst = tl.stitch([np.full((665, 1641, 3), 90, np.uint8)] * len(L), L); assert pic.shape == (1920, 1080, 3) and worst < .5 and abs(int(pic.min()) - 90) <= 1 and abs(int(pic.max()) - 90) <= 1
# the back end: what only the client can do is in the file, and a player can stand on a check point's pad and touch it
assert 'Bounce = function' not in sm.BACKEND and 'Bounce' in sm.CLIENT
assert all(not p['solid'] for p in W['obby'].parts if p['name'] == 'Pad')
C = json.load(open(os.path.join(H, 'plans', 'film.json'), encoding='utf-8')) if os.path.exists(os.path.join(H, 'plans', 'film.json')) else None
if C: assert not [x for x in st.check(C)[0] if x[0] == 'FAIL']
# a real avatar: Roblox's own animations below, our gestures on top, the weights always between 0 and 1 and never an empty body
import anims
Q = copy.deepcopy(P); Q['people'][0] = {'id': 'run', 'at': [0, 0, 0], 'yaw': 0, 'user': 1}; Q['actions'] = [{'who': 'run', 't': .2, 'do': 'explain'}, {'who': 'run', 't': 1, 'do': 'walk', 'to': [20, 0, 0]}, {'who': 'run', 't': 2.6, 'do': 'salute'}, {'who': 'run', 't': 3.4, 'do': 'jump'}]; Q['visuals'] = []; S = st.Scene(Q); S.check = 0
mix = lambda t: {n: w for n, _, w in S.real[round(t * S.fps)]['run'][2]}
assert mix(0) == {'idle': 1.} and mix(.8)['explain'] > .95 and mix(.8)['idle'] > .95 and mix(1.8)['run'] > .9 and mix(1.8).get('idle', 0) < .1 and mix(3.2)['salute'] > .9 and mix(3.55)['jump'] > .8, [mix(x) for x in (.8, 1.8, 3.2, 3.55)]
assert all(0 <= w <= 1 for F in S.real for _, _, w in F['run'][2]) and all(abs(sum(w for n, _, w in F['run'][2] if n not in anims.GESTURES) - 1) < .01 for F in S.real)
names = {n for F in S.real for n, _, _ in F['run'][2]}; T = {x['name']: x for x in anims.tracks(names)}; assert T['explain']['keys'] and T['salute']['id'] and T['run']['own'] and {n for n in names} <= set(T)
assert all(set(q) <= {'RightShoulder', 'LeftShoulder', 'RightElbow', 'LeftElbow', 'Neck', 'Waist'} for g in anims.GESTURES.values() for _, q in g['keys']) and all(anims.known(d) for d in st.DOES if d not in ('walk', 'jump', 'turn', 'look', 'run'))
k = rs.pack(S, 10, np.array([0, 5., 20]), np.array([0, 3., 0])); assert 'run' in k['real'] and not any(n.startswith('run/') for n in k['at']) and any(n.startswith('hop/') for n in k['at'])
Q['actions'].append({'who': 'hop', 't': 1, 'do': 'salute'}); assert any('only a real avatar' in x[2] for x in st.check(Q)[0])
assert rs.lua(1543500001) == '1543500001' and rs.lua({'id': 10921255446}) == '{["id"]=10921255446}' and rs.lua(.5) == '0.5'          # long numbers stay whole
# the desk film (desk_film.py). A real avatar presents: the hype and shock gestures of the presenter are emotes. Times of the words are made up, 2.7 words a second
import contextlib, io, re, desk_film as df
WIPES = ('shape_wipe', 'slide_push', 'page_peel', 'zoom_through')
def spoken(form, rate=2.7):
    """(words, lines) as words.json has them, every word as long as its letters."""
    O, L, t = [], [], 0.
    for i, x in enumerate(form['lines']):
        Q = x['say'].split(); n = sum(len(w) + 2 for w in Q); d = len(Q) / rate; a = t
        for w in Q: O.append((w, t, t + d * (len(w) + 2) / n, i)); t += d * (len(w) + 2) / n
        L.append((a, t)); t += .07
    return O, L
def desk(form, look=0, rate=2.7): O, L = spoken(form, rate); return (*df.build('main', form, O, L, 1, look), O, L)
def sound_plan(form, D):
    """What must hold in every desk film: cuts without a gap inside their clips, short shots, everything inside the film."""
    P, shots, G, snd, O, L = D; C = {c['name']: c for c in P['cameras']}; T = [C[s['clip'].split('/')[1]]['from'] + s['from'] for s in shots] + [P['length']]; own = [int(s['clip'].split('/')[1][1:3]) - 1 for s in shots]; flat = lambda s: re.sub(r'[^a-z0-9]', '', s.lower())
    assert T[0] == 0 and shots[0]['open'] and len(C) == len(shots) and L[-1][1] < P['length'] < L[-1][1] + 1
    for i, s in enumerate(shots):
        x = form['lines'][own[i]]; d = T[i + 1] - T[i]; c = C[s['clip'].split('/')[1]]; assert d > (.8 if i else .6) and c['to'] >= T[i + 1] - .002, (s, d)
        if x['part'] != 'end': assert d <= (4.01 if x['show'] in ('laptop', 'type') else 3.2), (s, d)          # a line on the laptop stays whole up to 4 s; the last line is one shot, as long as it is spoken
        if i and not s['at'].startswith('line '): w, k = (s['at'].split('#') + ['1'])[:2]; t = [q[1] for q in O if flat(q[0]) == flat(w)][int(k) - 1]; assert abs(t - .08 - T[i]) < .01, s          # the cut lies on the word it names
    cuts = [g for g in G if g['kind'] in WIPES]; G = [g for g in G if g['kind'] not in WIPES]; assert len(cuts) <= 3 and all(any(s['at'] == g['at'] and not s.get('whip') and not s.get('open') for s in shots) for g in cuts), cuts          # a drawn change of picture lies on a cut, and never on one that moves by itself
    assert sum(g['kind'].startswith('hud_') for g in G) <= 6 and not [g for g in G if g['kind'].startswith('hud_') for b in G if b['kind'] == 'big' and b['at'] < g['until'] and g['at'] < b['until']], 'a game sign over a title'
    assert all(0 <= g['at'] < g['until'] <= P['length'] and g['at'] < L[-1][1] for g in G) and all(0 <= q['at'] <= L[-1][1] for q in snd) and snd
    N = df.points(form); assert [(g['now'], g['items']) for g in G if g['kind'] == 'chapters'] == [(i + 1, N) for i in range(len(N))]
    for g in G:
        if g['kind'] == 'recap': c = C[os.path.basename(g['file'])[:-4]]; assert 0 < g['from'] < c['to'] - c['from'] and form['lines'][int(c['name'][1:3]) - 1]['part'] == g['n'], g          # a picture of that point
    assert P['mood'] == 'vivid' and all(st.col(c) for c in [P['floor']] + [p['color'] for p in P['props']])
F = json.load(open(os.path.join(E, 'desk.form.json'), encoding='utf-8')); assert df.check(F) == [] and [g['n'] for g in desk(F)[2] if g['kind'] == 'recap'] == [1, 2, 3]
def faulty(f, words): Q = copy.deepcopy(F); f(Q); B = df.check(Q); assert any(words in b for b in B), (words, B)
line = lambda i, **k: lambda q: q['lines'][i].update(k)
for f, words in ((lambda q: q.update(names=['One']), '2 to 5 points'), (lambda q: q['names'].__setitem__(0, 'a name of a point that is long'), '16 at most'), (lambda q: q.update(lines=[]), 'no lines'), (line(0, show='face', items=[]), 'line 1 must be acted'), (line(0, show='links'), 'line 1 must be acted'), (line(4, show='face'), 'point 1 is only told'),
                 (lambda q: q['names'].append('Four'), 'point 4 has no line'), (lambda q: q['lines'].insert(2, q['lines'].pop(7)), 'not in order'), (lambda q: q['lines'].pop(), 'must be part "end"'), (line(1, show='juggle'), 'no show juggle'), (line(5, items=['one']), '2 to 2 items'), (line(1, items=['x']), 'takes no items'),
                 (line(0, items=['much too long for a sign', 'good']), '16 at most'), (line(1, title='x'), '2 to 24 letters'), (line(3, title='x' * 47), '2 to 46 letters'), (line(2, page=''), 'sentence of the page'), (line(1, feel='angry'), 'feel is one of')): faulty(f, words)
for rate in (2.2, 2.7, 3.3, 4.): sound_plan(F, desk(F, 0, rate))
NAMES = dict(compare=['bad', 'good'], gate=['shut', 'open'], swap=['before', 'after'], robots=['Ana', 'Ben', 'Cy'], levels=['one', 'two', 'three', 'four'], links=['core', 'file', 'tool', 'page', 'note', 'test'])
say = lambda p, k, i: dict(part=p, say='Here are nine short words that somebody says now.', show=k, title='Key words', items=NAMES.get(k, []), feel=df.FEELS[i % 5])
def bare(x): return {k: bare(v) if k != 'kind' or v not in WIPES else 'wipe' for k, v in x.items() if k not in ('color', 'floor', 'shape') and not (k == 'name' and x.get('kind') == 'reaction')} if isinstance(x, dict) else [bare(v) for v in x] if isinstance(x, (list, tuple)) else x
seen = set()
for look, first in enumerate((0, 5, 2, 7)):          # a hook and five points: every kind on several stands, every look
    K = [df.ACTED[(first + i) % len(df.ACTED)] for i in range(6)]; seen |= set(K); Q = dict(names=['Alpha', 'Beta', 'Gamma', 'Delta', 'Omega'], lines=[say(p, k, p + look) for p, k in enumerate(K)] + [dict(part='recap', say='So alpha, beta, gamma, delta, omega.', show='face', title='', items=[], feel='hype'), say('end', 'face', look)])
    assert df.check(Q) == [], df.check(Q); D = desk(Q, look); sound_plan(Q, D); bad = [x for x in st.check(D[0])[0] if x[0] == 'FAIL']; assert not bad, (K, bad)
    assert all(bare(desk(Q, n)[:4]) == bare(D[:4]) for n in range(4))          # a look changes colours, the face that reacts and the kind of the wipe, so what holds in one holds in all
assert seen == set(df.ACTED) and len({p['floor'] for p in df.LOOKS}) == len(df.LOOKS) == 4
assert not [x for x in st.check(desk(F)[0])[0] if x[0] == 'FAIL']
with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):          # the commands: cut, words by hand, build
    f, c = os.path.join(d, 'form.json'), os.path.join(d, 'cut.json'); json.dump({**F, 'user': 1}, open(f, 'w', encoding='utf-8')); assert df.main(['check', f]) == 0 and df.main(['cut', f, c]) == 0; C = json.load(open(c, encoding='utf-8')); assert [('fact' in x) for x in C['lines']] == [bool(x.get('page')) for x in F['lines']] and all(C['facts'][x['fact']]['source'] for x in C['lines'] if 'fact' in x)
    O, L = spoken(F); json.dump(dict(words=O, lines=L), open(os.path.join(d, 'words.json'), 'w')); assert df.main(['build', f, d]) == 0; C = json.load(open(c, encoding='utf-8')); assert C['shots'] and C['graphics'] and C['sounds'] and st.load(os.path.join(d, 'scene.json'))['people'][0]['user'] == 1
    json.dump({**F, 'names': ['One']}, open(f, 'w', encoding='utf-8')); assert df.main(['check', f]) == 1 and df.main(['build', f, d]) == 1
# mood and floor: the names here and in Studio are the same
assert not fails(mood='vivid', floor='#a99bf2') and set(re.findall(r'^\t(\w+) = \{ time', open(os.path.join(H, 'studio_stage.luau'), encoding='utf-8').read(), re.M)) == set(st.MOODS) - {'day'}
import tempfile as _t, rblx_scene as _r  # Studio's old pictures go, but only our own
_d = _t.mkdtemp(); _n = __import__('time').time()
for _f, _m in (('wob-1', 300), ('wob-2', 5), ('wob-3', 9000), ('other', 300)): _p = os.path.join(_d, _f); open(_p, 'w').close(); os.utime(_p, (_n - _m,) * 2)
assert _r.sweep(_n - 1000, 60, _d) == 1 and sorted(os.listdir(_d)) == ['other', 'wob-2', 'wob-3']
import desk_film as _k, copy as _c  # the green side is the good one
_f = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'examples', 'desk.form.json'), encoding='utf-8')); _x = next(x for x in _f['lines'] if x['show'] in _k.ACTED); _x.update(show='gate', items=['script wild', 'game loses']); assert any('green side' in y for y in _k.check(_f)); _x['items'] = ['script wild', 'slow and safe']; assert any('green side' in y for y in _k.check(_f)); _x['items'] = ['script wild', 'no lag']; assert not any('green side' in y for y in _k.check(_f))
_f = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'examples', 'desk.form.json'), encoding='utf-8')); _W, _L, _t0 = [], [], 0.  # silence before a line: every clip still covers its shot
for _i, _x in enumerate(_f['lines']):
    _a = _t0; _t0 += .5 * (_i % 3 == 1)
    for _w in _x['say'].split(): _W.append((_w, _t0, _t0 + .24, _i)); _t0 += .26
    _L.append((_a, _t0)); _t0 += .07
_P, _S = _k.build('main', _f, _W, _L)[:2]; _c2 = {c['name']: c for c in _P['cameras']}
def _at(q):
    if not isinstance(q, str): return float(q)
    _m = __import__('re').match(r'line (\d+)([+-][\d.]+)?$', q)
    return next(w[1] for w in _W if w[3] == int(_m[1]) - 1) + float(_m[2] or 0) if _m else None
_T = [_at(q['at']) for q in _S]
for _q, _a, _b in zip(_S, _T, _T[1:]):
    if None not in (_a, _b): _c3 = _c2[_q['clip'].split('/')[-1]]; assert _c3['to'] - _c3['from'] >= _b - _a + _q.get('from', 0) - .02, (_q, _a, _b)
# the first line shows a second picture, a face, after about a second
import desk_film as DF_
said = 'same move same keyframes why does one look stiff and one look alive'.split(); W0 = [(w, .1 + .3 * j, .36 + .3 * j, 0) for j, w in enumerate(said)]; got = DF_.soon(0., 4.1, W0, W0, [])
assert got and .6 <= got[0][0] <= 1.25 and got[1][0] - got[0][0] > .8 and DF_.soon(0., 1.2, W0[:3], W0[:3], []) is None
long_ = 'If a client fires events faster than the limit, the server processes the excess events later instead of dropping them, and they keep their order.'; q_ = _k.shown(long_, 'Too many events are handled later')  # the laptop shows a piece that can be read in time
assert len(q_.replace('...', '').split()) <= 12 and 'excess events later' in q_ and _k.shown('Six short words stay as they are', 'x') == 'Six short words stay as they are'
assert 'not' in _k.shown('Rules with paths do not load at launch, they load when Claude opens a file that fits to the paths in them', 'Rules with paths load later').split()
print('rblx: all tests passed')
