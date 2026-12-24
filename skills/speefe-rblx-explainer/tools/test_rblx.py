"""Tests for the maps, the stage and the plan check. Studio is not needed: python test_rblx.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import copy, json, math, os, sys, tempfile, xml.dom.minidom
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
print('rblx: all tests passed')
