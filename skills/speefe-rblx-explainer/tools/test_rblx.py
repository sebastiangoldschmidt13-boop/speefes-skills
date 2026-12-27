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
print('rblx: all tests passed')
