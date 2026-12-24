"""Tests without network. The Blender test skips where Blender is missing. Run: python tools/test_trailer.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, pathlib, sys, tempfile
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.dont_write_bytecode = True; sys.path.insert(0, HERE)
import trailer as T, trailer_motion as M, trailer_scene as W
EX = os.path.join(HERE, '..', 'examples'); load = lambda n: json.load(open(os.path.join(EX, n), encoding='utf-8'))
def test_good_plan_is_ready(): assert T.check(load('plan.good.json'))[0] == []
def test_bad_plan_names_each_problem():
    e = ' '.join(T.check(load('plan.bad.json'))[0])
    for w in ('moonwalk', 'glim, who is not', 'place must be', 'nori, who is not', 'without a block shape', 'no gaps'): assert w in e, w
def test_hook_note(): P = load('plan.good.json'); q = P['shots'][0]; q['particles'] = []; q['characters'][0].pop('flame'); q['characters'][0]['beats'] = [{'t': 0}]; q['creatures'] = []; assert any('first second' in h for h in T.check(P)[1])
def test_camera_in_the_ground_is_an_error(): P = load('plan.good.json'); P['shots'][0]['camera'] = {'move': 'push', 'from': [0, -4, -2], 'look': 'nori'}; assert any('inside the ground' in e for e in T.check(P)[0])
def test_lost_subject_is_an_error(): P = load('plan.good.json'); P['shots'][0]['camera'] = {'move': 'push', 'from': [0, -4, 1], 'look': 'nori', 'offset': [6, 0, 0]}; assert any('leaves the picture' in e for e in T.check(P)[0])
def test_song_moves_cuts_a_little():
    P = load('plan.good.json'); Q = T.expand(P, dict(eighth=.25, hits=[[n, 1] for n in range(60)])); S = Q['shots']; assert all(a['end'] == b['start'] for a, b in zip(S, S[1:])); assert all(abs(a['end']-b['end']) <= .17 for a, b in zip(S, P['shots']))
def test_overlap_forearm_is_later_than_arm():
    C = dict(name='a', beats=[{'t': 0}, {'t': .5, 'act': 'cower'}]); R = M.act(C, 2, 60); W_ = lambda j: np.abs(R[j][:, 0]-R[j][24, 0]); goal = lambda j: abs(M.POSES['cower'][j][0]-R[j][24, 0]); half = lambda j: int(np.argmax(W_(j) > .5*goal(j)))
    assert half('body') <= half('armR') < half('foreR'); assert W_('foreR').max() > 1.08*goal('foreR')
def test_blinks_are_short_and_regular(): b = M.blinks([{'t': 0}], 20, 1); assert 6 < len(b) < 14; assert sum(M.lid([1.], k/30) > .9 for k in range(60)) == 4
def test_foot_stands_still_while_walking():
    C = dict(name='a', path=[{'t': 0, 'at': [0, 0, 0]}, {'t': 2, 'at': [0, -2.4, 0], 'ease': 'line'}], beats=[{'t': 0, 'act': 'walk'}]); R = M.act(C, 2, 60); th, sh = np.radians(R['thighR'][:, 0]), np.radians(R['shinR'][:, 0]); y = R['at'][:, 1]+.27*np.sin(th)+.27*np.sin(th+sh); v = np.abs(np.diff(y))*60; assert np.median(np.sort(v)[:40]) < .55
def test_giant_stands_up(): R = M.creature(dict(kind='mossback', beats=[{'t': 0, 'rise': 0, 'eyes': 0}, {'t': .5, 'eyes': 1, 'rise': 1}]), 3, 30); assert R['rise'][0] == 0 and abs(R['rise'][-1]-1) < .06 and R['lid'][5] == 1
def test_places_have_flat_ground_for_the_cast():
    for p in W.PLACES: C, h, air = W.land(p, 1); assert all(h(x, y) == 0 for x in range(-2, 3) for y in range(-2, 3)), p; assert (0, 0, 0) not in C and (0, 0, -1) in C, p
def test_cues_are_inside_the_film(): c = T.cues(T.expand(load('plan.good.json'))); assert all(0 <= e['t'] < c['seconds'] for e in c['events']); assert any(e['sound'] == 'step' for e in c['events'])
def test_colours_from_a_skin_are_numbers(): assert W.L((.1, .2, .3)) == (.1, .2, .3) and abs(W.L('#ffffff')[0]-1) < 1e-6
def test_a_damaged_picture_is_noticed(tmp_path):
    from PIL import Image
    f = str(tmp_path/'a.png'); Image.fromarray(np.random.default_rng(1).integers(0, 255, (60, 40, 3), np.uint8)).save(f); assert T.whole(f, (40, 60)) and not T.whole(f, (41, 60)) and not T.whole(f+'x'); b = bytearray(open(f, 'rb').read()); b[len(b)//2] ^= 255; open(f, 'wb').write(b); assert not T.whole(f)
def test_full_shadow_memory_never_passes(tmp_path):
    import subprocess, beat_3d as BE
    from PIL import Image
    seen, keep, find = [], subprocess.run, BE.blender
    def fake(limit):
        def run(a, stdout=None, **_):
            J = json.load(open(a[-2], encoding='utf-8')); seen.append((J['shadow'], len(J['frames']))); [Image.new('RGB', (4, 4)).save(os.path.join(a[-1], f'{n:05}.png')) for n in J['frames']]
            if J['shadow'] > limit: stdout.write('Error: Shadow buffer full, may result in missing shadows (7083 / 4096)\n')
            return subprocess.CompletedProcess(a, 0)
        return run
    P = T.expand(load('plan.good.json')); BE.blender = lambda exe=None: 'blender'
    try:
        subprocess.run = fake(.5); d = str(tmp_path/'a'); T.frames(P, 0, d, [0, 1]); T.frames(P, 0, d, [2]); assert seen == [(1., 2), (.5, 2), (.5, 1)]
        subprocess.run = fake(0); stopped = False
        try: T.frames(P, 0, str(tmp_path/'b'), [0, 1])
        except SystemExit as e: stopped = 'flicker' in str(e)
        assert stopped
    finally: subprocess.run, BE.blender = keep, find
def test_4k_size_and_lock(tmp_path):
    assert T.SIZES['4k'] == [2160, 3840]; k = str(tmp_path/'lock')
    with T.turn_4k(True, k): assert os.path.isdir(k)
    assert not os.path.exists(k)
    try:
        with T.turn_4k(True, k): raise ValueError
    except ValueError: pass
    assert not os.path.exists(k)
    with T.turn_4k(True, k): open(os.path.join(k, 'owner.txt'), 'w').write('somebody else')
    assert os.path.isdir(k)
def test_no_pictures_in_the_skill(): assert not [f for r, _, F in os.walk(os.path.join(HERE, '..')) for f in F if f.lower().endswith(('.png', '.jpg', '.mp4', '.wav', '.blend', '.webm', '.pyc'))]
def test_blender_renders_one_small_picture(tmp_path):
    import beat_3d as BE
    try: BE.blender()
    except FileNotFoundError: return 'skip: Blender is not installed'
    from PIL import Image
    P = T.expand(load('plan.good.json')); T.frames(P, 0, str(tmp_path), [6], scale=15, samples=4); a = np.asarray(Image.open(tmp_path/'00006.png').convert('L'), float)/255; assert a.shape == (288, 162) and .02 < a.mean() < .6 and a.std() > .04
if __name__ == '__main__':
    n = 0
    for k, f in list(globals().items()):
        if k.startswith('test_'):
            with tempfile.TemporaryDirectory() as t: r = f(pathlib.Path(t)) if f.__code__.co_argcount else f()
            print(r or 'ok', k); n += not r
    print(n, 'tests passed')
