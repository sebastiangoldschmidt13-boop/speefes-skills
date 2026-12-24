"""Tests for block_film.py: plan rules, camera, words, poses and block steps. Run: python tools/test_block_film.py
The picture itself is tested with `sheet` in Blender (see Steps in SKILL.md)."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, sys, tempfile
import numpy as np
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import block_film as m, mc_data as D
E = lambda f: json.load(open(os.path.join(H, '..', 'examples', f), encoding='utf-8')); n = 0


def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)


g = E('plan.good.json'); r = m.check(g); [print(*x) for x in r]; ok(not [x for x in r if x[0] == 'FAIL' or 'no skin' not in x[2]], 'good plan is clean (no skin is only a note)'); b = m.check(E('plan.bad.json'))
for s in ('needs world, schem or blocks', 'structure file not found', 'limit 400000', 'pose must be', 'skin file not found', 'no skin given', 'keys must cover', 'is not after', 'move must be', 'on screen', 'over 14 letters', 'plain letters only', 'share a colour', 'each sky key'): ok(any(s in x[2] for x in b), 'bad plan is caught: ' + s)
ok(m.check({})[0][0] == 'FAIL', 'an empty plan is a FAIL'); C = g['camera']; L = g['seconds']; T = np.arange(0, L, 1 / 30); p = np.array([m.view(C, t)[0] for t in T]); cut = [k['t'] for k in C if k.get('move') == 'still']; far = T[1:][np.linalg.norm(np.diff(p, axis=0), axis=1) > 16]; ok(np.isfinite(p).all() and all(any(abs(t - c) < .05 for c in cut) for t in far), 'the camera jumps only at a planned cut')
q = m.project(g, 0, [C[0]['look']]); ok(np.abs(q).max() < 1e-6, 'the camera looks at its target'); ok(m.project(g, 0, [np.array(C[0]['pos']) * 2.]) is None, 'a point behind the camera has no place in the picture')
s = {'seed': 3, 'blocks': [['fill', 0, 0, 0, 2, 2, 2, 'stone'], ['clear', 1, 1, 1, 1, 1, 1], ['set', 5, 0, 0, 'dirt']]}; c = m.cells_of(s, None, D, '.'); ok(len(c) == 27 and (1, 1, 1) not in c and c[5, 0, 0] == 'dirt', 'fill, clear and set build the right blocks')
s = g['sets'][0]; ok(m.cells_of(s, None, D, '.') == m.cells_of(s, None, D, '.'), 'the same seed builds the same place'); ok(all(m.pose(k, .3) is not None for k in m.POSES), 'every pose works')
e = json.loads(json.dumps(g)); e['camera'] = [{'t': 0, 'pos': [0, 60, 60], 'look': [0, 200, 0]}, {'t': 3, 'pos': [0, 60, 58], 'look': [0, 200, 0]}, {'t': 6, 'pos': [0, 60, 60], 'look': [0, 200, 0]}, {'t': L, 'pos': [0, 60, 60], 'look': [0, 200, 0]}]; ok(any('only sky' in x[2] for x in m.check(e)), 'a camera that shows only sky is reported')
def foot(p, t):
    at, y, J, up, sc = m.player_at(p, t); o = []
    for l in ('right', 'left'):
        a, b = (np.radians(J.get(l + j, (0, 0, 0))[0]) for j in ('_leg', '_shin')); v = np.array([-6 * np.sin(a) - 6 * np.sin(a + b), 12 + up - 6 * np.cos(a) - 6 * np.cos(a + b)]); o.append((at[2] + v[0] * m.PX * sc, v[1]))
    return o


for q, v in (('walk', 1.5), ('run', 4.5)):
    p = {'keys': [{'t': 0, 'at': [0, 0, 0], 'yaw': 0, 'pose': q}, {'t': 4, 'at': [0, 0, 4 * v], 'yaw': 0, 'pose': q}]}; F = [foot(p, t) for t in np.arange(1.2, 2.8, 1 / 120)]; d = np.array([min(abs(B[k][0] - A[k][0]) * 120 for k in (0, 1) if A[k][1] < .3) for A, B in zip(F, F[1:]) if min(A[0][1], A[1][1]) < .3]); ok(np.median(d) < .08 * v and len(d) > 60, f'{q}: the standing foot stays, {np.median(d):.2f} of {1.45 * v:.1f} blocks per second'); low = min(y for A in F for _, y in A); ok(low > -.8, f'{q}: no foot sinks into the ground ({low:.1f} pixels)')
S = m.footsteps(p); ok(3 <= len(S) <= 14 and S == sorted(S), 'the footsteps have times for the sound')
for p in g['players']:
    J = [m.player_at(p, t)[2] for t in np.arange(p['keys'][0]['t'], p['keys'][-1]['t'], 1 / 30)]; z = (0, 0, 0); j = max(abs(x - y) for A, B in zip(J, J[1:]) for k in {**A, **B} for x, y in zip(A.get(k, z), B.get(k, z))); ok(j < 32, f"{p['name']}: no joint jumps, at most {j:.0f} degrees in a frame")
e = json.loads(json.dumps(g)); e['players'][0]['keys'] = [{'t': 0, 'at': [0, 0, 0], 'yaw': 180, 'pose': 'walk'}, {'t': 2, 'at': [0, 0, 9], 'yaw': 180, 'pose': 'idle'}, {'t': 4, 'at': [9, 0, 9], 'yaw': 90, 'pose': 'idle'}]; b = m.check(e); ok(any('off where it looks' in x[2] for x in b) and any('slides over' in x[2] for x in b), 'walking backwards and sliding are reported')
w = tempfile.mkdtemp(); os.makedirs(os.path.join(w, 'frames')); f = os.path.join(w, 'frames', 'mine.txt'); open(f, 'w').close()
try: m.own(w); bad = False
except OSError: bad = True
ok(bad and os.path.exists(f), 'a foreign folder is refused and stays untouched'); ok(m.own(m.own(os.path.join(w, 'new'))), 'an own work folder can be used again')
ok(m.main(['check', 'missing.json']) == 2, 'missing file is exit code 2'); ok(m.main(['check', os.path.join(H, '..', 'examples', 'plan.bad.json')]) == 1, 'a FAIL is exit code 1'); print(n, 'checks passed')
