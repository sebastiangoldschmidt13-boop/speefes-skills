"""Tests of memefx.py: python test_memefx.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import sys; sys.dont_write_bytecode = True
import os
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_cut as V, memefx as M, reactions as R
P = {'fps': 30}; FONT = 'C:/Windows/Fonts/arialbd.ttf'
rng = np.random.default_rng(1); BASE = cv2.resize(rng.integers(0, 255, (48, 27, 3), np.uint8), (V.W, V.H_), interpolation=cv2.INTER_CUBIC)
def run(g, sec, base=BASE, still=False):
    """The frames of an effect, small, on a picture that moves a little."""
    c = {}; o = []
    for i in range(round(sec * 30)):
        im = np.ascontiguousarray(base if still else np.roll(base, i * 2, 1)).copy(); r = M.draw(V, P, im, g, i / 30, sec, c, FONT); assert r is None and im.dtype == np.uint8 and im.shape == base.shape; o.append(im[::6, ::6].astype(np.float32))
    return o
ARG = dict(freeze_grey=dict(ring=[.5, .4, .2]), letters_shake=dict(text='BROKEN'), tier=dict(text='NOPE'))

def flashes(L):
    """Pairs of opposite changes of light of at least 10 % of white inside the worst second (how photosensitivity guidelines count)."""
    ext = [L[0]]; at = [0]; way = 0
    for i, v in enumerate(L[1:], 1):
        if way >= 0 and v >= ext[-1] or way <= 0 and v <= ext[-1]: ext[-1] = v; at[-1] = i; way = way or np.sign(v - L[0])
        elif abs(v - ext[-1]) >= 25.5: ext.append(v); at.append(i); way = -way if way else np.sign(v - ext[-2])
    big = [at[i] for i in range(1, len(ext)) if abs(ext[i] - ext[i - 1]) >= 25.5]; return max([sum(a <= b < a + 30 for b in big) / 2 for a in big] or [0])
assert flashes([0, 255] * 15) > 10 and flashes([100.] * 30) == 0 and 1.5 <= flashes(list(128 + 100 * np.sin(np.arange(30) / 30 * 2 * np.pi * 2))) <= 2.5

for k in M.KINDS:          # does something, stays calm, in the middle and in each of nine parts of the picture
    F = run(dict(ARG.get(k, {}), kind=k), 1.2, still=True); clean = BASE[::6, ::6].astype(np.float32); assert max(np.abs(q - clean).mean() for q in F) > .5, k
    for part in [np.s_[:]] + [np.s_[y * 107:y * 107 + 106, x * 60:x * 60 + 60] for y in range(3) for x in range(3)]:
        L = [float((q[part] @ M.GREY).mean()) for q in F]; assert flashes(L) <= 3, (k, part, flashes(L))
F = run(dict(kind='alarm', rate=2), 2.); red = [q[2, 90, 0] - q[2, 90, 1] for q in F]; tops = sum(red[i] > 100 and red[i] >= red[i - 1] and red[i] > red[i + 1] for i in range(1, len(red) - 1)); assert tops == 4, tops
F = run(dict(kind='alarm'), 1.2, np.full_like(BASE, 200), True); assert max(q[..., 1].max() for q in F) <= 201 and max(q[0, 0, 0] for q in F) >= 230          # corners turn red, nothing runs over

# punch: there in three frames, the point stays where it is, gone with the last frame
dot = np.zeros_like(BASE); cv2.circle(dot, (700, 800), 40, (255, 255, 255), -1)
def dots(i, sec=.8): im = dot.copy(); M.draw(V, P, im, dict(kind='punch', x=700 / 1080, y=800 / 1920, zoom=1.5), i / 30, sec, {}); y, x = np.nonzero(im[..., 0] > 128); return x.mean(), y.mean(), np.sqrt(len(x) / np.pi)
a, b, c = dots(2), dots(5), dots(20); assert abs(a[2] - 60) < 2 and abs(c[2] - 60) < 1.5 and all(abs(q[0] - 700) < 3.5 and abs(q[1] - 800) < 3.5 for q in (a, b, c)) and max(abs(b[0] - 700), abs(b[1] - 800)) > .2
edge = np.full_like(BASE, 99); M.draw(V, P, edge, dict(kind='punch', x=0., y=1., zoom=1.5), .2, 1., {}); assert (edge == 99).all()          # never a black border

# freeze: holds its first picture, grey, the ring keeps its colour, and creeps on
col = np.zeros_like(BASE); col[:] = (200, 60, 40); c = {}; g = dict(kind='freeze_grey', ring=[.5, .5, .2])
for i in range(30): im = (col if i == 0 else 255 - col).copy(); M.draw(V, P, im, g, i / 30, 1., c)
assert np.ptp(im[300, 540].astype(int)) <= 2 and abs(im[960, 540].astype(int) - (200, 60, 40)).max() < 6
F = run(dict(kind='freeze_grey'), 1.); assert min(np.abs(a - b).mean() for a, b in zip(F[6:], F[7:])) > .02, 'looks stuck'

# spotlight: dark outside, untouched inside. shockring: bends, and is over
im = np.full_like(BASE, 200); M.draw(V, P, im, dict(kind='spotlight', x=.5, y=.5), .5, 1., {}); assert im[960, 540, 0] >= 199 and im[60, 60, 0] < 80 and im.mean() > 6
im = BASE.copy(); M.draw(V, P, im, dict(kind='shockring'), .9, 1.2, {}); assert (im == BASE).all()

# words stay in the frame, area fits, any length
for k in M.OVER:
    for t in ('W', 'NOPE', 'BROKEN', 'UNBELIEVABLE'):
        for x, y in ((0, 0), (1, 1), (.5, .3)):
            g = dict(kind=k, text=t, x=x, y=y); im = np.full_like(BASE, 90); M.draw(V, P, im, g, .7, 1.4, {}, FONT); d = np.abs(im.astype(int) - 90).max(2) > 60; yy, xx = np.nonzero(d); x0, y0, x1, y1 = M.area(V, P, g, 1.4, FONT)
            assert xx.min() > 2 and xx.max() < V.W - 3 and yy.min() > 2 and yy.max() < V.H_ - 3 and x0 - 25 <= xx.min() and xx.max() <= x1 + 25 and y0 - 25 <= yy.min() and yy.max() <= y1 + 25, (k, t, x, y)
assert M.area(V, P, dict(kind='punch'), 1.) is None

# check of one graphic
bad = lambda **g: any(l == 'FAIL' for l, _ in M.check(V, P, g))
assert all(not M.check(V, P, dict(ARG.get(k, {}), kind=k)) for k in M.KINDS)
assert bad(kind='tier') and bad(kind='alarm', rate=5) and bad(kind='punch', zoom=4) and bad(kind='freeze_grey', ring=[.5, .5]) and bad(kind='freeze_grey', ring=[.1, .1, .1], arrow=[.1, .1]) and bad(kind='punch', x='mid') and bad(kind='tier', text='W', color='zz') and bad(kind='spotlight', x=3)
for k in M.KINDS: assert M.sounds(V, dict(ARG.get(k, {}), kind=k), 1., 2.), k
assert set(M.LONGEST) == set(M.KINDS)

# the whole film: silent without the new kinds, speaks up for too many, wrong pairs, cuts under a freeze
A = [dict(_t=t, _e=t + 4) for t in range(0, 40, 4)]; film = lambda *G, A=A, end=40.: M.film(V, dict(P, graphics=list(G)), [], A, end); at = lambda k, t, d=1., **g: dict(ARG.get(k, {}), kind=k, at=t, dur=d, **g); has = lambda o, s: any(s in ' '.join(q) for q in o)
assert film(dict(kind='text', text='a', at=1), dict(kind='flash', at=1), dict(kind='flash', at=1.2), dict(kind='flash', at=1.4), dict(kind='flash', at=1.6)) == []
good = [at('reaction', 1, 1.5, name='shock'), at('punch', 5), at('reaction', 13, 1.5, name='facepalm'), at('freeze_grey', 17), at('reaction', 33, 1.5, name='party'), at('tier', 37)]; assert film(*good) == [], film(*good)
assert has(film(*[at('reaction', 4 * i + 1, name=n) for i, n in enumerate(list(R.LOOPS)[:5])]), '4 are enough') and has(film(*[at('punch', 4 * i + 1) for i in range(4)]), '3 are enough') and has(film(at('punch', 1), at('tier', 9), A=[dict(q, impact=[1]) for q in A]), 'with those of the shots')
assert has(film(at('reaction', 1, name='cry'), at('reaction', 21, name='cry')), 'comes 2 times') and has(film(at('freeze_grey', 3.5)), 'FAIL') and has(film(at('punch', 1), at('alarm', 1.5)), 'at once') and has(film(at('tier', 1), dict(kind='big', text='a', at=1)), 'two big words') and has(film(at('reaction', 1, 6., name='cry')), 'stale') and has(film(at('crt', 1, 3.)), 'wears out')
assert has(film(at('punch', 1), dict(kind='point', x=.5, y=.5, at=1)), 'slips off')
assert has(film(at('freeze_grey', 1, .3), at('crt', 1.4, .3), dict(kind='flash', at=1.6, dur=.1), dict(kind='flash', at=1.9, dur=.1)), 'more than three')
assert (M.reactions_in(40), M.effects_in(40)) == (4, 3)

# voice_cut and overlay know every kind, and the ones for the whole picture are drawn before the words
import overlay as O
assert set(M.WHOLE) <= set(V.WHOLE) and set(M.KINDS) | set(R.KINDS) <= set(V.NEW) and all(O.memes(k) is M for k in M.KINDS) and all(O.memes(k) is R for k in R.KINDS) and O.memes('sticker') is None

# the rules name only what exists, and hand out nothing twice
for r, (a, b) in M.RULES.items(): assert all(n in R.LOOPS for n in a) and all((n if isinstance(n, str) else n[0]) in M.KINDS for n in b), r
used = []
for i in range(4): q = M.suggest('mistake', used); assert q['reaction'] not in used; used += [q['reaction']] + ([q['effect'] if isinstance(q['effect'], str) else q['effect'][0]] if q['effect'] else [])
assert M.suggest('mistake', used) == dict(reaction=None, effect=None) and M.suggest('step') == M.suggest('what') == dict(reaction=None, effect=None)
print('all tests passed,', len(M.KINDS), 'effects')
