"""python test_montage_sound.py     actors, physics clock and sound of the montage, without Blender's window. Needs Blender's python for nothing."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import os, re, sys, tempfile, wave
sys.dont_write_bytecode = True; HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import numpy as np
import montage_plan as M, montage_sound as N
from test_montage import part, TALL

def small(extra=()):
    P = M.draft(TALL, 'x', title='HI'); K = M.Clock(P); lo, hi, D = M.box(TALL); C = M.Camera(P, K, lo, hi, D, dict(s=.13 * D, z=0)); at = np.random.default_rng(3).uniform(lo, hi, (120, 3)); S = M.schedule(dict(at=at, diag=np.full(120, .1 * D)), P, K, lo, hi, D); E = M.events(P, K, C, [('model', S)], np.full(K.n, .3), np.zeros(K.n), 'stone'); E['ev'] += list(extra); E['ev'].sort(key=lambda e: e['t']); return P, K, E
def level(x, sr, t, d=.05): i = int(t * sr); return float(np.sqrt((x[i:i + int(d * sr)] ** 2).mean()) + 1e-12)
def read(f):
    with wave.open(f) as w: n = w.getsampwidth(); b = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, n); x = sum(b[:, i].astype(np.int64) << (8 * (i + 4 - n)) for i in range(n)).astype(np.int32) / 2 ** 31; return x.reshape(-1, w.getnchannels()).mean(1), w.getframerate()
def test_every_actor_sound_is_heard():
    code = open(os.path.join(HERE, 'montage_sound.py'), encoding='utf-8').read()
    for f in ('montage_actors.py', 'montage_3d.py'):
        for k in re.findall(r"\.say\([^\n]*?, '([a-z_]+)'", open(os.path.join(HERE, f), encoding='utf-8').read()): assert f"k == '{k}'" in code, f'no sound for "{k}"'
def test_no_song():
    code = open(os.path.join(HERE, 'montage_sound.py'), encoding='utf-8').read() + open(os.path.join(HERE, 'montage.py'), encoding='utf-8').read(); assert '--music' not in code
def test_sound_sits_on_the_picture():
    t0 = 13.37; quiet = small(); loud = small([dict(t=t0, k='gear_lock', w=1., pan=0.), dict(t=t0 + 2, k='rotor', w=1., pan=0., d=1.5, near=.8)])
    with tempfile.TemporaryDirectory() as d:
        a, b = os.path.join(d, 'a.wav'), os.path.join(d, 'b.wav'); N.make(quiet[2], a); N.make(loud[2], b); (x, sr), (y, _) = read(a), read(b); assert len(x) == len(y) and abs(len(x) / sr - quiet[1].sec) < .01 and np.abs(y).max() <= 1.
        assert level(y, sr, t0, .03) > 1.5 * level(x, sr, t0, .03) and abs(20 * np.log10(level(x, sr, 0, 5) / level(y, sr, 0, 5))) < 3
def test_actor_plans_are_checked():
    P = M.draft(TALL, 'x.glb'); bad = lambda **k: any(x[0] == 'FAIL' for x in M.check({**P, **k}, TALL)); assert not bad() and bad(actors=[dict(model='dragon')]) and bad(debris=9999) and bad(counts=['a']) and bad(moves=[dict(parts=['zzz'], sway=3)]) and not bad(moves=[dict(parts=['a'], sway=3)])
    b = P['beats']; assert bad(moves=[dict(parts=['a'], pivot='a', turn=[[b['last'] + 1, 0], [b['last'] + 3, 40]])]) and not bad(moves=[dict(parts=['a'], pivot='a', turn=[[b['last'] + 1, 0], [b['last'] + 3, 40], [b['last'] + 5, 360]])])
def test_debris_flies_back():
    K = M.Clock(M.draft(TALL, 'x')); src = open(os.path.join(HERE, 'montage_physics.py'), encoding='utf-8').read(); s = {}; exec('import numpy as np\n' + src[src.index('def clock(K)'):src.index('\n\ndef solve')], s); c = s['clock'](K); a = K.T < K.t['rewind']; assert np.allclose(c[a], K.T[a]) and np.all(np.diff(c[~a]) <= 1e-9) and np.abs(np.diff(c)).max() < 1.2 and c[-1] < K.t['slam'] + 1

if __name__ == '__main__':
    n = 0
    for k, f in list(globals().items()):
        if k.startswith('test_') and callable(f): print(k); f(); n += 1
    print(f'all {n} passed')
