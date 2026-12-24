"""python test_voice_mix.py: clear voice, bed under it, and the picture effects for landings and wins. Needs numpy, scipy and OpenCV."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import os, sys
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, voice_mix as M
SR = M.SR


def talk(sec=6., dull=True):
    """Buzz with syllables: 1.6 s of speech, .6 s of silence, every second phrase twice as loud."""
    t = np.arange(int(sec * SR)) / SR; p = np.cumsum(110 + 12 * np.sin(2 * np.pi * .7 * t)) / SR; x = sum(np.sin(2 * np.pi * k * p) / k ** (1.6 if dull else 1.) for k in range(1, 60)); return x * (.55 + .45 * np.sin(2 * np.pi * 4 * t)) * (t % 2.2 < 1.6) * .1 * (1 + (t % 4.4 > 2.2))


def test_loudness():
    t = np.arange(SR * 3) / SR; x = np.sin(2 * np.pi * 997 * t) * .1; assert abs(M.loudness(x) - -20) < .3, M.loudness(x)      # both channels full


def test_clear():
    v = talk(); c = M.clear(v); z = np.zeros((2, len(v))) + 1e-7; a, b = M.numbers(v, z), M.numbers(c, z); assert b['clear'] > a['clear'] + 3 and b['even'] < a['even'] and abs(M.loudness(c) + 16) < .3, (a, b)


def test_mix():
    v = talk(); n = np.random.default_rng(2).normal(size=(2, len(v))); R = [M.mix(v, n * g) for g in (.15, .01)]
    for x, r in R: assert abs(r['LUFS'] - M.LOUD) < .6 and r['peak'] <= M.PEAK + .1 and 9 < r['over'] < 20, r
    assert R[0][1]['ducked'] > R[1][1]['ducked'] + 6, [r for _, r in R]


def test_empty_bed():
    x, r = M.mix(talk(), np.zeros((2, 6 * SR))); assert np.isfinite(x).all() and abs(r['LUFS'] - M.LOUD) < 1, r


def test_effects():
    import story_fx as X
    F = np.full((960, 540, 3), 90, np.uint8); a = X.puff(F, .1, .5, .7); assert (a != F).any() and (a[:480] == F[:480]).all() and (X.puff(F, .5, .5, .7) == F).all()
    c = X.confetti(F, .4, .5, .5); assert (c != F).any(2).sum() > 500 and (X.confetti(F, 1.7) == F).all(); q = X.lines(F, .2); assert (q != F).any() and (q[430:440, 265:275] == F[430:440, 265:275]).all()


def test_roblox_sounds():
    import voice_cut as V
    old = V.scene_log; V.scene_log = lambda P, s: ('x.mp4', {'events': [dict(name=n, t=t) for n, t in (('j0', .5), ('j1', 1.), ('hop_go.arrive', 1.5), ('run_go', .4), ('run_go.arrive', 1.4))], 'cameras': {'c': .3}}, '')
    try: q = V.rbx_moves({'game': 'roblox'}, [dict(clip='s/c', _t=10., _e=12.)]); at = lambda k: [round(x[0], 2) for x in q if x[1] == k]; assert at('jump') == [10.2, 10.7] and at('land') == [10.68, 11.18] and [round(x[3], 2) for x in q if x[1] == 'steps'] == [1.0], q
    finally: V.scene_log = old


if __name__ == '__main__':
    n = 0
    for k, f in list(globals().items()):
        if k.startswith('test_') and callable(f): f(); n += 1
    print(f'{n} voice mix tests passed')
