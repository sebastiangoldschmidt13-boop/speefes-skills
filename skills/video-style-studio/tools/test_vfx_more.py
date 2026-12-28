"""Tests of vfx_more.py: python test_vfx_more.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import sys; sys.dont_write_bytecode = True
import os, time
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_cut as V, memefx as M, vfx_more as X, overlay as O
P = {'fps': 30}; rng = np.random.default_rng(1); soft = lambda n, lo=0, hi=255: cv2.resize(rng.integers(lo, hi, (n * 16 // 9, n, 3), np.uint8), (V.W, V.H_), interpolation=cv2.INTER_CUBIC)
BASE = soft(27); RED = np.stack([soft(18, 130)[..., 0], soft(18, 0, 60)[..., 0], soft(18, 0, 60)[..., 0]], 2); OLD, NEW = RED, np.ascontiguousarray(RED[::-1, :, ::-1])          # the old clip is red, the new one blue, so one can count what is seen of which
THING = np.full_like(BASE, 60); cv2.ellipse(THING, (540, 864), (150, 200), 0, 0, 360, (250, 200, 60), -1); TIME = {}
small = lambda im: im[::6, ::6].astype(np.float32); fail = lambda o: any(l == 'FAIL' for l, *_ in o)

def run(k, A=BASE, B=None, sec=None, fps=30, **g):
    """All frames of one graphic, small. A transition gets A before the cut and B from it on, like in a film."""
    g = dict(g, kind=k); c = {}; o = []; n = X.frames(g, fps) if k in X.CUTS else round((sec or X.SECONDS[k]) * fps)
    for i in range(n):
        im = (A if B is None or i < n // 2 else B).copy(); t = time.perf_counter(); r = X.draw(V, {'fps': fps}, im, g, i / fps + (1e-4 if k in X.CUTS else 0), n / fps, c); TIME.setdefault(k, []).append(time.perf_counter() - t); assert r is None and im.dtype == np.uint8 and im.shape == A.shape, k; o.append(small(im))
    return o

def flashes(L):
    """Pairs of opposite changes of light of at least 10 % of white inside the worst second, as in test_memefx.py."""
    ext = [L[0]]; at = [0]; way = 0
    for i, v in enumerate(L[1:], 1):
        if way >= 0 and v >= ext[-1] or way <= 0 and v <= ext[-1]: ext[-1] = v; at[-1] = i; way = way or np.sign(v - L[0])
        elif abs(v - ext[-1]) >= 25.5: ext.append(v); at.append(i); way = -way if way else np.sign(v - ext[-2])
    big = [at[i] for i in range(1, len(ext)) if abs(ext[i] - ext[i - 1]) >= 25.5]; return max([sum(a <= b < a + 30 for b in big) / 2 for a in big] or [0])
assert flashes([0, 255] * 15) > 10 and flashes([100.] * 30) == 0
PARTS = [np.s_[:]] + [np.s_[y * 107:y * 107 + 106, x * 60:x * 60 + 60] for y in range(3) for x in range(3)]; light = lambda q: float((q @ X.GREY).mean())

# effects: seen at the start, in the middle and at the end, calm in every part, never a white picture, fast in and soft out
worst = 0
for k in X.EFFECTS:
    for base in (BASE, THING, np.full_like(BASE, 225), np.full_like(BASE, 12)):
        F = run(k, base); clean = small(base); D = [float(np.abs(q - clean).mean()) for q in F]; n = len(F)
        if k == 'zoom_blur' and base.std() < 1: assert max(D) < .5; continue          # a blur of one flat colour is that colour
        assert min(D[1], D[n // 2]) > .02 and max(D[-4:]) > .001, (k, D)
        assert max(D[:max(4, n // 3)]) > .5 * max(D) and D[-1] < .6 * max(D), (k, 'fast in, soft out', D)
        for part in PARTS: worst = max(worst, flashes([light(clean[part])] + [light(q[part]) for q in F] + [light(clean[part])])); assert worst <= 3, (k, part, worst)
        L = [light(q) for q in F]; assert max((q.min(2) > 250).mean() for q in F) < .25 and max(abs(a - b) for a, b in zip(L, L[1:])) < 25.5, (k, 'white or a jump of light')
    assert X.SECONDS[k] < 1.2 and X.SECONDS[k] < X.LONGEST[k] and not X.check(V, P, dict(kind=k))
for k in ('impact', 'smoke_poof', 'sparks', 'glow_outline', 'magnify'): assert all((q[-20:] == small(BASE)[-20:]).all() for q in run(k, x=.5, y=.3, **({} if k != 'sparks' else dict(way=90, spread=40, size=.5)))), (k, 'far away nothing changes')
for k in X.EFFECTS:          # at every edge, big and small
    for x, y in ((0, 0), (1, 1), (.02, .5)): run(k, sec=.3, **(dict(x=x, y=y) if k != 'hologram' else {}), **(dict(size=X.BIGGEST.get(k, 2.5)) if 'size' in X.FIELDS[k] else {}))
# the ends of what check lets through: as bright, as big and as slow as it gets
EDGE = [dict(kind=k, size=X.BIGGEST.get(k, 2.5), **c) for k in X.EFFECTS if 'size' in X.FIELDS[k] for c in ([{}, dict(color='w')] if 'color' in X.FIELDS[k] else [{}])] + [dict(kind='magnify', radius=.45, zoom=5), dict(kind='glow_outline', radius=.45), dict(kind='hologram', box=[0, 0, 1, 1], color='w')] + [dict(kind='shape_wipe', shape=s, color=c) for s in X.SHAPES for c in ('w', 'y', '#ffffff')]
for g in EDGE:
    assert not X.check(V, P, g), g; best = None; q_ = {k: v for k, v in g.items() if k != 'kind'}
    for base in (np.full_like(BASE, 12), np.full_like(BASE, 225), THING):
        F = run(g['kind'], base, **q_); a = small(base)
        for part in PARTS: worst = max(worst, flashes([light(a[part])] + [light(q[part]) for q in F] + [light(a[part])])); assert worst <= 3, (g, worst)
        assert max((q.min(2) > 250).mean() for q in F) < .25 and max(light(q) for q in F) < max(190, light(a) + 8), (g, 'a flash of white', max(light(q) for q in F))
    for i in range(12):
        TIME[g['kind']] = []; run(g['kind'], THING, **q_); best = TIME[g['kind']] if best is None else [min(p, q) for p, q in zip(best, TIME[g['kind']])]
        if np.mean(best) < .050: break
    assert np.mean(best) < .060, (g, round(1000 * float(np.mean(best))), 'ms a frame')
e = np.abs(run('glow_outline', THING, sec=1.)[15] - small(THING)).max(2) > 40; yy, xx = np.nonzero(e); assert abs(xx.min() * 6 - 390) < 60 and abs(xx.max() * 6 - 690) < 60 and abs(yy.min() * 6 - 664) < 60, 'the line lies on the thing'
q = THING.copy(); X.draw(V, P, q, dict(kind='magnify', zoom=2), .5, 1.2, {}); assert abs(int((q[864, 290:790, 0] > 150).sum()) - 500) < 40 and abs(int(q[864, 540, 0]) - 250) < 12, 'twice as big, same colour'

SHARE = {}
# transitions: the old clip before the cut, both in it, the new one after it. The hard step at the cut is gone
for k in X.CUTS:
    for g in [dict(way=w) for w in (('left', 'right') if k == 'page_peel' else X.WAYS)] if 'way' in X.FIELDS[k] else [{}]:
        for fr in (6, X.FRAMES[k], 14):
            F = run(k, OLD, NEW, frames=fr, **g, **(dict(color='g') if k == 'shape_wipe' else {})); a, b = small(OLD), small(NEW); hard = np.abs(a - b).mean(); h = fr // 2; assert len(F) == fr
            blue = [float((q[..., 2] > q[..., 0] + 40).mean()) for q in F]; SHARE[k] = max(SHARE.get(k, 0), blue[h]) if fr == X.FRAMES[k] else SHARE.get(k, 0); assert max(blue[:h]) == 0, (k, 'nothing of the new clip before the cut')
            if fr == X.FRAMES[k]: assert blue[h] < .5 and blue[-1] > .85, (k, g, 'the cut may not exchange half of the picture in one frame', [round(v, 2) for v in blue])
            assert np.abs(F[h - 1] - a).mean() > .02 * hard and np.abs(F[h] - b).mean() > .1 * hard, (k, g, fr, 'does something on both sides')
            for part in PARTS: worst = max(worst, flashes([light(a[part])] + [light(q[part]) for q in F] + [light(b[part])] * 5)); assert worst <= 3, (k, part, worst)
F = run('shape_wipe', OLD, NEW); assert np.abs(F[6] - F[7]).mean() < .5, 'fully covered on both sides of the cut'
c = {}; q = NEW.copy(); X.draw(V, P, q, dict(kind='slide_push'), .2, 10 / 30, c); assert (q == NEW).all(), 'without a picture of the old clip it leaves the new one alone'
assert len(run('slide_push', OLD, NEW, fps=60)) == 20

# when: whole frames round the cut, whatever the time of the word, and nothing is drawn before or after
W_ = [('one', 0., .3, 0), ('two', 1.013, 1.3, 0), ('three', 2.207, 2.6, 0), ('four', 3.1, 3.5, 0)]
for late in (0, 1):
    for fps in (30, 60):
        Q = dict(fps=fps, cuts_late=late, lines=[{'say': 'one two three four'}], shots=[dict(at=0, clip='a'), dict(at='two', clip='b'), dict(at='three', clip='c')])
        for k in X.CUTS:
            for at in ('three', 2.207 - V.EARLY):
                g = dict(kind=k, at=at); a, b = X.span(V, Q, g, W_, 4.); T = [i for i in range(4 * fps) if a <= i / fps < b]; cut = round((2.207 - V.EARLY) * fps) + late; h = X.frames(g, fps) // 2; assert T == list(range(cut - h, cut + h)) and X.cut_frame(V, Q, g, W_, 4.) == (cut, 2), (k, T, cut)
        a, b = X.span(V, Q, dict(kind='impact', at='two'), W_, 4.); assert abs(a - .953) < 1e-6 and abs(b - a - .6) < 1e-6 and X.span(V, Q, dict(kind='magnify', at='two', until='three'), W_, 4.)[1] < 2.207

# speed: under 60 ms a frame on average. The same run again and again, of every frame the fastest time: other work on the PC only adds to it
ms = {}
for k in X.KINDS:
    best = None
    for i in range(12):
        TIME[k] = []; run(k, OLD, NEW if k in X.CUTS else None); best = TIME[k] if best is None else [min(p, q) for p, q in zip(best, TIME[k])]; ms[k] = 1000 * float(np.mean(best))
        if i and ms[k] < 45: break
assert max(ms.values()) < 60, ({k: round(v) for k, v in ms.items()}, 'ms a frame, 60 is the limit')

# sounds, check, rules
assert set(X.LONGEST) == set(X.SECONDS) == set(X.EFFECTS) and set(X.FRAMES) == set(X.CUTS) and set(X.FIELDS) == set(X.USE) == set(X.KINDS) and not set(X.KINDS) & set(M.KINDS) and all(callable(getattr(X, k)) for k in X.KINDS)
for k in X.KINDS: E = X.sounds(V, dict(kind=k), 1., 1 + (X.FRAMES[k] / 30 if k in X.CUTS else X.SECONDS[k])); assert E and all(n in V.SOUNDS and .8 < t < 2 and 0 < v <= 1 for t, n, v in E), k
class NoSound: SOUNDS = ()
assert X.sounds(NoSound, dict(kind='impact'), 1., 2.) == []
assert abs(X.sounds(V, dict(kind='slide_push'), 2 - 5 / 30, 2 + 5 / 30)[0][0] - 2) < 1e-6
bad = lambda **g: fail(X.check(V, P, g))
for g in (dict(kind='impact', size=2.4), dict(kind='smoke_poof', size=2), dict(kind='sparks', size=9), dict(kind='impact', x=3), dict(kind='impact', x='mid'), dict(kind='impact', color='zz'), dict(kind='impact', dur=.1), dict(kind='magnify', zoom=1), dict(kind='magnify', radius=.9), dict(kind='glow_outline', pick='red'), dict(kind='hologram', box=[.1, .2, .3]), dict(kind='hologram', box=[.5, .5, .4, .9]), dict(kind='slide_push', frames=7), dict(kind='slide_push', frames=30), dict(kind='slide_push', way='in'), dict(kind='page_peel', way='up'), dict(kind='slide_push', dur=1), dict(kind='shape_wipe', shape='heart'), dict(kind='zoom_through', y=True)): assert bad(**g), g
assert X.check(V, P, dict(kind='page_peel', at=1, frames=6)) == [('WARN', 'page_peel needs 12 frames or more, with 6 it looks like a hard cut')] and X.check(V, P, dict(kind='slide_push', at=1, frames=6)) == []
assert X.check(V, P, dict(kind='impact', at=1, zoom=2))[0][0] == 'WARN' and all(not X.check(V, P, dict(kind=k, at=1)) for k in X.KINDS)
for r, (e, c) in X.RULES.items(): assert set(e) <= set(X.EFFECTS) and set(c) <= set(X.CUTS), r
assert set(M.RULES) <= set(X.RULES) and set(X.KINDS) == {k for e, c in X.RULES.values() for k in e + c}
q = X.suggest('danger'); assert q['effect'] == 'lightning' and q['transition'] == 'glitch_cut' and 'impact' in q['never']['lightning'] and q['why']['lightning'] and X.suggest('danger', ['lightning'])['effect'] == 'impact' and X.suggest('danger', ['lightning', 'impact'])['effect'] is None
assert X.suggest('chapter', ['page_peel'])['transition'] == 'page_peel' and X.suggest('step') == X.suggest('what') == dict(effect=None, transition=None, why={}, never={})
assert all('punch' in X.beside(k) for k in ('magnify', 'zoom_blur', 'slide_push')) and 'slide_push' in X.beside('slide_push')

# the whole film
S = [dict(at=t, clip='a') for t in range(0, 40, 4)]; end = 40.
def film(*G, **more): Q = dict(P, shots=[{**s, **more.get(str(i), {})} for i, s in enumerate(more.get('shots', S))], graphics=list(G)); return X.film(V, Q, [], V.shots(Q, [], end), end)
has = lambda o, s, l=None: any(s in ' '.join(q) and l in (None, q[0]) for q in o); at = lambda k, t, **g: dict(kind=k, at=t, **g); cut = 8 - V.EARLY
assert film(dict(kind='text', text='a', at=1), *[at('flash', 1 + i / 5) for i in range(4)]) == [] and film() == []
good = [at('impact', 1), at('slide_push', cut), at('magnify', 13), at('slide_push', 20), at('sparks', 37)]; assert film(*good) == [], film(*good)
assert has(film(at('slide_push', 10)), 'no shot starts there', 'FAIL') and has(film(at('slide_push', 0)), 'no shot starts there', 'FAIL') and has(film(at('slide_push', cut), **{'2': dict(whip='right')}), 'on the same cut', 'FAIL')
short = [dict(at=0, clip='a'), dict(at=4, clip='a'), dict(at=4.2, clip='a')]; assert has(film(at('page_peel', 4), shots=short), 'Take fewer frames', 'FAIL') and has(film(at('slide_push', 4), at('glitch_cut', 4)), 'together with', 'FAIL')
assert has(film(at('impact', 1), at('lightning', 1.2)), 'together with', 'WARN') and has(film(at('magnify', 1), at('punch', 1.2)), 'together with') and has(film(at('magnify', 1), dict(kind='point', x=.5, y=.5, at=1)), 'together with') and has(film(at('impact', cut), at('slide_push', cut)), 'exchanged')
assert has(film(*[at('sparks', 4 * i + 1) for i in range(4)]), '3 are enough') and has(film(*[at('slide_push', 4 * i) for i in range(1, 6)]), 'hard cuts carry') and has(film(at('slide_push', 4), at('glitch_cut', 12), at('page_peel', 20)), 'Stay with') and has(film(at('magnify', 2)), 'runs over the cut') is False and has(film(at('magnify', 3.5)), 'runs over the cut') and has(film(at('impact', 1, dur=2.5)), 'wears out') and has(film(at('lightning', 1), at('lightning', 13)), 'once in a film')
assert has(film(at('lightning', 1), at('flash', 1.3, dur=.1), at('flash', 1.6, dur=.1), at('flash', 1.8, dur=.1)), 'more than three', 'FAIL')

# in voice_cut and overlay, once the kinds are registered there
told = set(X.KINDS) <= set(V.NEW)
if told:
    assert set(X.KINDS) <= set(V.WHOLE) and set(X.KINDS) <= set(V.GRAPHICS) and all(O.memes(k) is X for k in X.KINDS) and all(X.area(V, P, dict(kind=k), 1.) is None for k in X.KINDS)
    g = dict(kind='page_peel', at='three'); Q = dict(fps=30, lines=[{'say': 'one two three four'}], shots=[dict(at=0, clip='a'), dict(at='three', clip='b')]); assert V.span(Q, g, W_, 4.) == X.span(V, Q, g, W_, 4.)
    A = V.shots(dict(Q, graphics=[at('slide_push', 1.)]), W_, 4.); assert has(O.check(V, dict(Q, graphics=[at('slide_push', 1.)]), W_, [], A, 4.), 'no shot starts there', 'FAIL')
if told:          # through the painter of voice_cut, with captions: to the pixel the same outside of its time, and no letter touched inside
    FONT = 'C:/Windows/Fonts/arialbd.ttf'; Q = dict(fps=30, lines=[{'say': 'one two three four'}], shots=[dict(at=0, clip='a'), dict(at='three', clip='b')]); C = V.captions(Q, W_, FONT); assert C
    def paint(im, t, G): im = im.copy(); V.paint(Q, im, t, G, C, FONT); return im
    for k in X.KINDS:
        g = dict(kind=k, at='three', y=.6) if 'y' in X.FIELDS[k] else dict(kind=k, at='three', **(dict(box=[.1, .4, .9, .8]) if k == 'hologram' else {})); a, b = V.span(Q, g, W_, 4.); G = [(a, b, g, {})]; cut = round((2.207 - V.EARLY) * 30); lo, hi = [i for i in range(120) if a <= i / 30 < b][::len([i for i in range(120) if a <= i / 30 < b]) - 1]; letters = 0
        for i in range(lo - 2, hi + 3):
            clip = OLD if i < cut else NEW; plain, got = paint(clip, i / 30, []), paint(clip, i / 30, G)
            if not lo <= i <= hi: assert (plain == got).all(), (k, i, 'touched outside of its time'); continue
            solid = (paint(np.zeros_like(OLD), i / 30, []) == paint(np.full_like(OLD, 255), i / 30, [])).all(2); letters += int(solid.sum()); assert (plain[solid] == got[solid]).all(), (k, i, 'covers a caption')
        assert letters > 5000, (k, letters)
print('share of the new clip in the first frame after the cut (hard cut: 100 %):', ', '.join(f'{k} {v:.0%}' for k, v in SHARE.items()))
print('all tests passed,', len(X.EFFECTS), 'effects', len(X.CUTS), 'transitions,', f'worst second {worst:g} changes of light, slowest {max(ms, key=ms.get)} {max(ms.values()):.0f} ms,', 'registered' if told else 'NOT registered in voice_cut.py yet')
