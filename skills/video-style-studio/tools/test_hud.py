"""Tests of hud.py: python test_hud.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import sys; sys.dont_write_bytecode = True
import os, time
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_cut as V, hud as H, overlay as O, stickers as S, memefx as M
P = {'fps': 30}; FONT = 'C:/Windows/Fonts/arialbd.ttf'; F_ = lambda a, b, **g: {'from': a, 'to': b, **g}
BLACK, WHITE = np.zeros((V.H_, V.W, 3), np.uint8), np.full((V.H_, V.W, 3), 255, np.uint8)
CASES = [dict(kind='hud_health', dur=2., **F_(5, 2, text='focus')), dict(kind='hud_health', dur=2., style='bar', **F_(80, 22)), dict(kind='hud_health', dur=2., **F_(1, 3.5)), dict(kind='hud_xp', dur=2.2, **F_(30, 100, level=7)), dict(kind='hud_xp', dur=2., to=60),
         dict(kind='hud_toast', dur=1.8, text='First forked skill', title='Unlocked', icon='rocket'), dict(kind='hud_toast', dur=1.8, text='Done', enter='left'), dict(kind='hud_quest', dur=2.4, items=['Fork the work', 'Start isolated', 'Return summary'], done=[.5, 1., 1.5]), dict(kind='hud_quest', dur=2., items=['One'], done=[None]),
         dict(kind='hud_timer', dur=3., **F_(5, 0, text='context left')), dict(kind='hud_timer', dur=2.6, **F_(90, 0, take=2.)), dict(kind='hud_timer', dur=2., **F_(0, 3.5, digits=1)), dict(kind='hud_versus', dur=2.2, items=['Main chat', 'Subagent'], values=[1200, 3400]), dict(kind='hud_versus', dur=2.4, items=['Fox', 'Chicken'], values=[[0, 50, 50], [1., 92, 15]], win=True),
         dict(kind='hud_counter', dur=2., to=12480, text='tokens saved', icon='coin'), dict(kind='hud_counter', dur=2., **F_(100, 8.5, digits=1, unit='%')), dict(kind='hud_combo', dur=2.4, to=5), dict(kind='hud_alert', dur=1.6, text='Fox inside'), dict(kind='hud_alert', dur=1.6, color='r', enter='top'),
         dict(kind='hud_selection', dur=2., items=['robot', 'folder', None, 'chest', 'gear'], now=4, text='Forked agent'), dict(kind='hud_damage', dur=2., x=.5, y=.5, hits=[12, 'MISS', [.8, 45, True]]), dict(kind='hud_target', dur=1.6, x=.3, y=.45, text='Last fox'), dict(kind='hud_target', dur=1.6, x=.5, y=.45),
         dict(kind='hud_arrow', dur=1.6, x=.45, y=.5, text='Read this'), dict(kind='hud_arrow', dur=1.6, x=.4, y=.5, side='left'), dict(kind='hud_cursor', dur=1.8, x=.5, y=.45, clicks=2)]
FIRST = {g['kind']: g for g in reversed(CASES)}; assert set(FIRST) == set(H.KINDS) and len(H.KINDS) == 14
name = lambda g: f"{g['kind']} {[v for k, v in g.items() if k != 'kind']}"

def two(g, i, c, font=FONT, P=P):
    """Frame i drawn on black and on white."""
    a, b = BLACK.copy(), WHITE.copy()
    for im in (a, b): r = H.draw(V, P, im, g, i / P['fps'], g['dur'], c, font); assert r is None and im.dtype == np.uint8 and im.shape == BLACK.shape
    return a, b
def cover(a, b): return (255 - (b[::3, ::3, 1] - a[::3, ::3, 1])).astype(np.float32) / 255          # how much every third pixel is covered, 0 to 1
def alpha(*q, **k): return cover(*two(*q, **k))
def box(a, t=.35): y, x = np.nonzero(a > t); return tuple(3 * int(v) for v in (x.min(), y.min(), x.max() + 1, y.max() + 1)) if len(x) else None

def flashes(L):
    """Pairs of opposite changes of light of at least 10 % of white inside the worst second (how photosensitivity guidelines count)."""
    ext = [L[0]]; at = [0]; way = 0
    for i, v in enumerate(L[1:], 1):
        if way >= 0 and v >= ext[-1] or way <= 0 and v <= ext[-1]: ext[-1] = v; at[-1] = i; way = way or np.sign(v - L[0])
        elif abs(v - ext[-1]) >= 25.5: ext.append(v); at.append(i); way = -way if way else np.sign(v - ext[-2])
    big = [at[i] for i in range(1, len(ext)) if abs(ext[i] - ext[i - 1]) >= 25.5]; return max([sum(a <= b < a + 30 for b in big) / 2 for a in big] or [0])
assert flashes([0, 255] * 15) > 10 and flashes([100.] * 30) == 0 and 1.5 <= flashes(list(128 + 100 * np.sin(np.arange(30) / 30 * 2 * np.pi * 2))) <= 2.5

# start, middle, end; nothing before and after; inside its area; the clear part of the picture; calm; 5 to 8 frames in and out with an overshoot
for g in CASES:
    c = {}; n = round(g['dur'] * 30); q = name(g); assert all((a == BLACK).all() and (b == WHITE).all() for a, b in [two(g, i, c) for i in (-1, n, n + 40)]), q
    x0, y0, x1, y1 = H.area(V, P, g, g['dur'], FONT); assert x1 > x0 and y1 > y0; X0, Y0, X1, Y1 = (int(max(0, v)) // 4 for v in (x0, y0, x1, y1)); L = []; much = []
    for i in range(n):
        a, b_ = two(g, i, c); A = cover(a, b_); b = box(A); much.append(A.sum())
        if i in (0, n // 2, n - 1): assert A.max() > (.9 if i == n // 2 else .1), (q, i, A.max())
        if b and 9 <= i < n - 9:
            assert g['kind'] == 'hud_cursor' or g['kind'] == 'hud_combo' and min(abs(i / 30 - t) for t in H.steps(g)) < .3 or b[0] >= x0 - 30 and b[1] >= y0 - 30 and b[2] <= x1 + 30 and b[3] <= y1 + 34, (q, i, b, (x0, y0, x1, y1))
            assert b[2] <= .905 * V.W and b[3] <= .62 * V.H_, (q, i, b)
        dark, light = (v[::4, ::4].astype(np.float32) @ M.GREY for v in (a, b_))          # any grey behind it lies between the two. Light over the box of the graphic itself, and over each ninth of the picture as in test_memefx.py
        L.append([v for k in (0., .5, 1.) for m in [dark + (light - dark) * k] for v in [m[Y0:Y1, X0:X1].mean(), *m.reshape(3, 160, 3, 90).mean((1, 3)).ravel()]])
    assert much[-1] < .75 * max(much), (q, 'stops dead')
    for j, l in enumerate(zip(*L)): assert flashes([float(v) for v in l]) <= 3, (q, j, flashes([float(v) for v in l]))
for fps in (24, 30, 60):
    assert 5 <= H.Kit(V, {'fps': fps}, {}, FONT, 2.).n <= 8, fps
for g in (FIRST['hud_quest'], FIRST['hud_versus'], FIRST['hud_selection']):          # grows past its size, then stands; and leaves within eight frames
    c = {}; w = [(lambda b: b[2] - b[0] if b else 0)(box(alpha(g, i, c), .5)) for i in range(12)]; assert max(w[:7]) > w[9] + 5 and abs(w[9] - w[11]) <= 3 and w[0] < w[9], (g['kind'], w)
    n = round(g['dur'] * 30); a = [alpha(g, i, c).sum() for i in range(n - 14, n)]; assert abs(a[2] - a[4]) < .02 * a[0] and a[-1] < .5 * a[0], g['kind']
g = FIRST['hud_toast']; c = {}; y = [box(alpha(g, i, c), .3)[3] for i in range(12)]; assert max(y) > y[-1] and y[0] < y[-1]          # the toast slides a little too far and back

# places: any corner, any size, stays in the picture
for g in CASES:
    for x, y, z in ((0, 0, .5), (1, 1, 1.6)):
        h = dict(g, x=x, y=y, size=z); a = alpha(h, round(g['dur'] * 15), {})
        if g['kind'] in H.PLATES: b = box(a, .8); assert b[0] > 2 and b[1] > 2 and b[2] < V.W - 2 and b[3] < V.H_ - 2 or H.area(V, P, h, g['dur'], FONT)[3] - H.area(V, P, h, g['dur'], FONT)[1] > V.H_, (name(h), b)

# letters: never below 34 px, whatever the size and however long the text. Contrast 4.5 to 1 for every colour used
real = V.letters; asked = []; V.letters = lambda t, h, *a: (asked.append((h, tuple(a[0]))), real(t, h, *a))[1]
for g in CASES:
    h = dict(g, size=.5); [h.update({k: 'W' * 28}) for k in ('text', 'title') if k in h]; h.update(items=['W' * 14] * 2) if g['kind'] == 'hud_versus' else h.update(items=['W' * 28] * 3) if g['kind'] == 'hud_quest' else None; alpha(h, 30, {}); c = {}; [alpha(g, i, c) for i in (3, 40)]
V.letters = real; assert min(h for h, _ in asked) == 34 and all(H.contrast(c, H.UPPER) >= 4.5 for _, c in asked), [c for _, c in asked if H.contrast(c, H.UPPER) < 4.5]
q = real('H', 34, (255, 255, 255), FONT); y = np.nonzero(q[..., :3].min(2).max(1) > 128)[0]; assert np.ptp(y) + 1 >= 33 and q[..., :3][q[..., 3] > 250].min() < 40          # they come with a dark edge
assert 20.9 < H.contrast((0, 0, 0), (255, 255, 255)) < 21.1 and min(H.contrast(c, H.UPPER) for c in (*V.COL.values(), H.SOFT, H.DONE)) >= 4.5

# live values: what stands there at the end is what was asked for
K = lambda g: H.Kit(V, P, g, FONT, g['dur']); said = []; say = H.Kit.text; H.Kit.text = lambda s, t, *a: (said.append(str(t)), say(s, t, *a))[1]
def seen(g, u): said.clear(); c = {}; alpha(g, 0, c); said.clear(); H.draw(V, P, BLACK.copy(), g, u, g['dur'], c, FONT); return list(said)
assert '5' in seen(CASES[9], .1) and '0' in seen(CASES[9], 2.6) and '2' in seen(CASES[9], 1.7) and '1:30' in seen(CASES[10], .01) and '0:00' in seen(CASES[10], 2.1) and '22' in seen(CASES[1], 1.4) and '80' in seen(CASES[1], .1) and '100 / 100' in seen(CASES[3], 1.6) and 'LEVEL UP' not in seen(CASES[3], .3)
assert '1,200' in seen(CASES[12], 1.6) and '3,400' in seen(CASES[12], 1.6) and '92' in seen(CASES[13], 1.5) and '3/3' in seen(CASES[7], 1.6) and '0/3' in seen(CASES[7], .2) and '1/3' in seen(CASES[7], .6); H.Kit.text = say
im = [BLACK.copy(), BLACK.copy()]; [H.draw(V, P, m, dict(FIRST['hud_counter'], to=t), 1.6, 2., {}, FONT) for m, t in zip(im, (12480, 12481))]; assert (im[0] != im[1]).any()          # the wheels stop at the number
assert H.reels(dict(to=12480), 2.)[0][-1][1] > H.reels(dict(to=12480), 2.)[0][0][1]

# check of one graphic: silent for good ones, a fault that says what is wrong for each bad field, and it never falls over
for g in CASES: assert not H.check(V, P, g), (name(g), H.check(V, P, g))
bad = lambda k, *drop, **g: any(l == 'FAIL' for l, _ in H.check(V, P, {a: b for a, b in {**FIRST[k], **g}.items() if a not in drop})); has = lambda o, s: any(s in ' '.join(q) for q in o); warn = lambda k, s, **g: has([q for q in H.check(V, P, dict(FIRST[k], **g)) if q[0] == 'WARN'], s)
for k, need in H.NEED.items():
    for f in need: m = H.check(V, P, {a: b for a, b in FIRST[k].items() if a != f}); assert any(l == 'FAIL' and f'needs {f}' in t for l, t in m), (k, f, m)
JUNK = ('x', None, [], {}, True, -1, 9e9, float('nan'), [None], [[1]], [1, 'x', 3], '#zz')
for k in H.KINDS:
    for f in (*H.FIELDS[k], *H.ALL, 'color', 'dur'):
        R = [H.check(V, P, dict(FIRST[k], **{f: v})) for v in JUNK]; assert all(l in ('FAIL', 'WARN') and isinstance(t, str) and len(t) > 8 for r in R for l, t in r); assert sum(any(l == 'FAIL' for l, _ in r) for r in R) >= 6, (k, f, [bool(r) for r in R])
        for v, r in zip(JUNK, R):          # what check lets pass can be drawn
            h = dict(FIRST[k], **{f: v})
            if f != 'dur' and not any(l == 'FAIL' for l, _ in r): alpha(h, 20, {}); H.sounds(V, h, 0., h['dur'])
assert bad('hud_health', of=30) and bad('hud_health', to=9) and bad('hud_xp', to=10) and bad('hud_combo', to=20) and bad('hud_combo', hits=[0, .5]) and bad('hud_combo', every=.2) and bad('hud_combo', hits=[0, .2, .4, .6]) and bad('hud_damage', hits=[[0, 1], [.2, 1], [.4, 1], [.6, 1]]) and bad('hud_timer', to=5) and bad('hud_selection', now=6) and bad('hud_selection', items=['robot', 'unicornfish']) and bad('hud_toast', icon='unicornfish') and bad('hud_versus', values=[[1, 2, 3], [0, 1, 2]]) and bad('hud_versus', colors=['a', 'zz']) and bad('hud_versus', of=100) and bad('hud_quest', done=[1, 2, 3, 4])
assert bad('hud_quest', done=[.5, 1., 9.]) and bad('hud_toast', color='#202040') and not bad('hud_toast', color='#ffd0ff') and bad('hud_arrow', side='up') and bad('hud_cursor', clicks=9)
assert warn('hud_toast', 'caption band', y=.7) and warn('hud_target', 'right 12 %', x=.9) and warn('hud_damage', 'caption band', y=.75) and warn('hud_toast', 'too short', dur=.5) and warn('hud_alert', 'wears out', dur=5.) and warn('hud_toast', 'no field', txet='a') and warn('hud_toast', 'gets cut off', text='W' * 28) and warn('hud_quest', 'more time', dur=1.6)
assert has(H.check(V, P, {**{a: b for a, b in FIRST['hud_health'].items() if a not in ('from', 'to')}, 'start': 5, 'end': 2}), 'x') is False          # start and end are read too

# sounds: only names there are, inside the graphic, and none for nothing
class ALLOWED: COL = V.COL; W = V.W; H_ = V.H_; SOUNDS = type('any', (), {'__contains__': lambda s, k: True})()
for g in CASES:
    s = H.sounds(ALLOWED, g, 3., 3. + g['dur']); assert s and s == H.sounds(V, g, 3., 3. + g['dur']), (name(g), [n for _, n, _ in s if n not in V.SOUNDS]); assert all(3 <= t < 3 + g['dur'] and 0 < v <= 1 for t, _, v in s), name(g)
assert [round(t, 2) for t, n, _ in H.sounds(V, FIRST['hud_quest'], 0., 2.4) if n == 'click'] == [.5, 1., 1.5]

# the rules
assert set(H.LONGEST) == set(H.LEAST) == set(H.use) == set(H.FIELDS) == set(H.KINDS) and set(H.PLACE) == set(H.PLATES) and set(H.RULES) >= set(M.RULES) and {k for L in H.RULES.values() for k in L} == set(H.KINDS)
used = []
for i in range(4): q = H.suggest('danger', used)['hud']; assert q not in used; used += [q] * bool(q)
assert used == ['hud_alert', 'hud_health', 'hud_timer'] and H.suggest('nothing') == dict(hud=None, why=None) and all(H.suggest(r)['why'] for r in H.RULES)

# the whole film
A = [dict(_t=t, _e=t + 4) for t in range(0, 40, 4)]; film = lambda *G, A=A, end=40.: H.film(V, dict(P, graphics=list(G)), [], A, end); at = lambda k, t, **g: {**FIRST[k], 'at': t, **g}
assert film(dict(kind='text', text='a', at=1), *[dict(kind='flash', at=1 + i / 5) for i in range(5)]) == [] and film(at('hud_health', 1), at('hud_counter', 9), at('hud_toast', 20)) == [] and H.hud_in(40) == 5
assert has(film(*[at('hud_toast', 4 * i + 1) for i in range(6)]), '5 are enough') and has(film(at('hud_alert', 1), at('hud_alert', 20)), 'not believed') and has(film(at('hud_target', 1), at('hud_arrow', 1)), 'one of them') and has(film(at('hud_toast', 1), at('hud_counter', 1), at('hud_xp', 1)), 'third')
assert has(film(at('hud_combo', 1), dict(kind='flash', at=1.2, dur=.1)), 'more than three') and has(film(at('hud_damage', 1), A=[dict(q, flash=1) for q in [dict(_t=1.3, _e=4.)]]), 'more than three') and film(dict(kind='hud_quest', at=1), dict(kind='hud_damage', at=1, hits='x')) == []
assert has(film(at('hud_damage', 1), dict(kind='alarm', at=1, dur=2., rate=2)), 'more than three') and not has(film(at('hud_damage', 1), dict(kind='alarm', at=9, dur=2., rate=1)), 'more than three')          # counted with the pulses of memefx
for k in H.KINDS:          # faults that check has named do not stop the look at the whole film
    for f in (*H.FIELDS[k], 'dur', 'until', 'at'):
        for v in JUNK: assert isinstance(film(at(k, 1) | {f: v}, dict(kind='alarm', at=1, dur=2., rate=v)), list)

# voice_cut and overlay: registered, or patched in for this test
there = set(H.KINDS) <= set(V.NEW); old = V.NEW, V.GRAPHICS, O.memes
if not there: V.NEW = (*V.NEW, *H.KINDS); V.GRAPHICS = (*V.GRAPHICS, *H.KINDS)
if O.memes('hud_toast') is not H: O.memes = lambda k, f=O.memes: H if k in H.KINDS else f(k); there = False
for g in CASES:
    a, b = BLACK.copy(), BLACK.copy(); O.draw(V, P, a, g, .8, g['dur'], {}, FONT); H.draw(V, P, b, g, .8, g['dur'], {}, FONT); assert (a == b).all() and a.any(), name(g)
    assert np.allclose(O.area(V, P, g, g['dur'], FONT), H.area(V, P, g, g['dur'], FONT)) and not set(H.KINDS) & set(V.WHOLE)
V.NEW, V.GRAPHICS, O.memes = old

# the game's own block letters (font None), if they are here
try: V.letters('A', 40, (255, 255, 255), None); blocks = True
except Exception: blocks = False
if blocks:
    for g in CASES: c = {}; assert alpha(g, 20, c, None, dict(P, game='minecraft')).max() > .9 and alpha(g, round(g['dur'] * 30), c, None, dict(P, game='minecraft')).max() == 0, name(g)

# speed: the mean over a graphic, its first frame included, letters not in memory, also at the shortest length that check lets pass. The better of two runs, other work goes on
ms = {}
for g in CASES + [dict(g, dur=H.LEAST[g['kind']], **({'to': 4, 'every': .34} if g['kind'] == 'hud_combo' else {})) for g in FIRST.values()]:
    T = []
    for _ in range(2):
        getattr(V.letters, 'cache_clear', int)(); im = np.full_like(BLACK, 90); c = {}; n = round(g['dur'] * 30); t = time.perf_counter()
        for i in range(n): H.draw(V, P, im, g, i / 30, g['dur'], c, FONT)
        T.append((time.perf_counter() - t) / n * 1000)
    ms[name(g)] = min(T)
worst = max(ms, key=ms.get); assert ms[worst] < 25, (worst, ms[worst])
print(f'all tests passed, {len(H.KINDS)} kinds in {len(CASES)} settings. Mean {np.mean(list(ms.values())):.1f} ms a frame, slowest {ms[worst]:.1f} ms ({worst[:40]}). Block letters {"tested" if blocks else "not here"}. {"Registered" if there else "Not registered yet: tested patched in"}')
