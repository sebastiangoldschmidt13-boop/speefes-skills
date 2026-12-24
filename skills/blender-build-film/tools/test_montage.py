"""python test_montage.py          the plan part, without Blender
python test_montage.py --blender also builds a small model and looks at single pictures"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, subprocess, sys, tempfile
sys.dont_write_bytecode = True; HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import numpy as np
import montage_plan as M


def part(n, at, s, **k): at, s = np.array(at, float), np.array(s, float); return dict(name=n, at=at.tolist(), lo=(at - s / 2).tolist(), hi=(at + s / 2).tolist(), size=s.tolist(), diag=float(np.linalg.norm(s)), **k)
TALL = [part('a', (0, 0, 1), (2, 2, 2)), part('b', (0, 0, 3.5), (1, 1, 3))]; LONG = [part('a', (0, 0, .5), (4, 1.6, 1))]
def test_drafts_are_clean():
    for L in (TALL, LONG):
        for sec in (20, 28, 40): P = M.draft(L, 'x.glb', seconds=sec, title='{stones}|STONES'); assert not [x for x in M.check(P, L) if x[0] == 'FAIL']; assert abs(M.Clock(P).sec - sec) < 1
def test_check_finds_faults():
    P = M.draft(TALL, 'x.glb'); bad = lambda **k: any(x[0] == 'FAIL' for x in M.check({**P, **k})); assert bad(model='') and bad(bpm=20) and bad(stones=5) and bad(beats=dict(P['beats'], last=5)) and bad(title='A|B|C') and bad(look=dict(P['look'], hot='orange')) and bad(flight=P['flight'][:2]) and bad(kind='cave') and not bad()
def test_loop_closes():
    for L in (TALL, LONG):
        P = M.draft(L, 'x'); K = M.Clock(P); lo, hi, D = M.box(L); C = M.Camera(P, K, lo, hi, D, dict(s=.13 * D, z=lo[2])); step = np.linalg.norm(np.diff(C.pos, axis=0), axis=1); assert np.linalg.norm(C.pos[0] - C.pos[-1]) <= step.max() and C.b[0] @ C.b[-1] > .9999 and abs(C.fov[0] - C.fov[-1]) < .1; turn = np.degrees(np.arccos(np.clip(np.einsum('ij,ij->i', C.b[1:], C.b[:-1]), -1, 1))); assert turn.max() < 6, turn.max()
        for X in (C.r, C.u): assert abs(np.linalg.norm(X, axis=1) - 1).max() < 1e-6
def test_clock_runs_back_to_the_cube():
    P = M.draft(TALL, 'x'); K = M.Clock(P); assert np.all(np.diff(K.build[K.T < K.t['rewind']]) >= 0) and np.all(np.diff(K.build[K.T >= K.t['rewind']]) <= 1e-9) and K.build[-1] < K.closed and K.hop[0][0] == 0 and abs(K.start[0] - K.start[-1]) < 1e-6
    x = K.inverse(K.t['stones'] + 1); assert abs(np.interp(x, K.T, K.build) - K.t['stones'] - 1) < .05
def test_stones_land_where_they_belong():
    P = M.draft(TALL, 'x'); K = M.Clock(P); lo, hi, D = M.box(TALL); R = np.random.default_rng(2); at = R.uniform(lo, hi, (900, 3)); fl = np.arange(900) < 60; S = M.schedule(dict(at=at, diag=R.uniform(.01, .3, 900) * D, floor=fl), P, K, lo, hi, D); assert np.allclose(M.place(S, 99), at) and np.allclose(M.place(S, -1), S['src']) and (S['t0'] < S['t1']).all() and S['t0'].min() >= K.closed and S['t1'].max() == K.t['last'] and S['t1'][fl].max() < K.t['stones'] + .1; q = S['t1'][~fl] / (K.beat / 16); assert np.abs(q - np.round(q)).max() < 1e-6; low = at[~fl][:, 2] < np.median(at[~fl][:, 2]); assert S['t1'][~fl][low].mean() < S['t1'][~fl][~low].mean()
def test_scene_heart():
    R = np.random.default_rng(1); L = [part(f'p{i}', (*R.uniform(-4, 4, 2), 1), (.5, .5, .5)) for i in range(80)] + [part('ground', (0, 0, -.1), (200, 200, .1))] + [part(f'far{i}', (70 + i, 60, 5), (8, 8, 10)) for i in range(5)]; C = M.heart(L); M.mark(dict(core=C), L); assert {p['name'] for p in L if p.get('back')} == {'ground', *(f'far{i}' for i in range(5))}; assert M.heart(TALL) is None
def test_events():
    P = M.draft(TALL, 'x', title='HI'); K = M.Clock(P); lo, hi, D = M.box(TALL); C = M.Camera(P, K, lo, hi, D, dict(s=.13 * D, z=0)); at = np.random.default_rng(3).uniform(lo, hi, (300, 3)); S = M.schedule(dict(at=at, diag=np.full(300, .1 * D)), P, K, lo, hi, D); E = M.events(P, K, C, [('model', S)], np.ones(K.n), np.zeros(K.n), 'stone'); assert E['stones']['t'] == sorted(E['stones']['t']) and len(E['speed']) == len(E['near']) == K.n and all(0 <= e['t'] <= K.sec for e in E['ev']) and {'slam', 'flat', 'last', 'wave', 'rewind', 'cube', 'end'} <= {e['k'] for e in E['ev']}; json.dumps(E)
def test_letters_stand_still():
    """A letter only moves while it comes and while it leaves. In between it has its place, its size and its turn."""
    T = np.arange(1740) / 60; import montage_plan as M
    for way, out, lead in (('rise', 'pop', None), ('drop', 'home', None), ('rise', 'pop', True)):
        a, o = (10., 14.) if lead is None else (27.6, 2.1); m = M.letter(T, a, o, .1, way, out, 1., None if lead is None else 1.5, lead); still = (T > a + .9) & (T < o) if lead is None else (T < 1.4) | (T > a + .9)
        assert m['show'][still].all() and np.ptp(m['z'][still]) == 0 and np.abs(m['go'][still]).max() == 0 and np.abs(m['spin'][still]).max() == 0 and np.abs(m['tall'][still] - 1).max() < .01 and np.abs(m['tilt'][still]).max() < 1e-6 and np.abs(m['roll'][still]).max() < 1e-6
        gone = (T < a - .4) | (T > o + .8) if lead is None else (T > o + .5) & (T < a - .05); assert not m['show'][gone].any(); on = m['show']; assert (m['tall'][on] > 0).all() and (m['wide'][on] > 0).all()
        if lead is None: assert np.ptp(m['tall'][on]) > .5, 'comes and leaves without life'
    K = M.Clock(M.draft(TALL, 'x', title='A')); t = M.landings(K, 11); assert len(t) == 11 and (np.diff(t) > 0).all() and abs(t[-1] - K.t['title_lock']) < 1e-9 and t[0] >= K.t['title'] - .01


def test_blender_small():
    if '--blender' not in sys.argv: print('   (skipped, needs --blender)'); return
    import build_film as F; from PIL import Image
    with tempfile.TemporaryDirectory() as d:
        m = os.path.join(d, 'm.blend'); subprocess.run([F.exe(), '-b', '--factory-startup', '--python-exit-code', '3', '--python-expr', f"import bpy\nbpy.ops.mesh.primitive_monkey_add(location=(0,0,2.2))\nbpy.context.object.data.materials.append(bpy.data.materials.new('A'))\nbpy.ops.wm.save_as_mainfile(filepath={m!r})"], check=True, capture_output=True); p = os.path.join(d, 'p.json'); run = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, 'montage.py'), *a], capture_output=True, text=True); r = run('plan', m, p, '--stones', '120', '--title', 'TEST'); assert r.returncode == 0, r.stderr; r = run('make', p, os.path.join(d, 'o'), '--at', '0,6,15,27.98', '--samples', '4'); assert r.returncode == 0, r.stdout + r.stderr; f = sorted(os.listdir(os.path.join(d, 'o', 'pictures-full'))); A = [np.asarray(Image.open(os.path.join(d, 'o', 'pictures-full', x)).convert('RGB').resize((54, 96)), float) for x in f if x.endswith('.jpg')]; assert len(A) == 4 and np.abs(A[0] - A[3]).mean() < 3 and np.abs(A[0] - A[2]).mean() > 15 and all(a.std() > 5 for a in A)


if __name__ == '__main__':
    n = 0
    for k, f in list(globals().items()):
        if k.startswith('test_') and callable(f): print(k); f(); n += 1
    print(f'all {n} passed')
