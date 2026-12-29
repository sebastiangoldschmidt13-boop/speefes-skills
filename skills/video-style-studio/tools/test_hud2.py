"""Tests of hud2.py: python test_hud2.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import sys; sys.dont_write_bytecode = True
import os, time, json
if os.name == 'nt': import ctypes; ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)          # below normal: other work goes first
import numpy as np, cv2; cv2.setNumThreads(4)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_cut as V, hud as H1, hud2 as H, overlay as O, memefx as M
P = {'fps': 30}; FONT = 'C:/Windows/Fonts/arialbd.ttf'
BLACK, WHITE = np.zeros((V.H_, V.W, 3), np.uint8), np.full((V.H_, V.W, 3), 255, np.uint8)
ASK = ['Do the ocean next', 'Can you build a castle?', 'What about lava', 'Try it with 100 blocks', 'Make it bigger', 'Do this in one hour', 'Show the inside', 'Now without tools', 'Please do a volcano', 'Two players?', 'Do the moon', 'Upside down house', 'Is this real?', 'With only wood', 'Do a tiny one', 'Make a roller coaster', 'How long did it take?', 'Do it blind', 'A secret door please', 'Now at night']
CASES = [dict(kind='comment_card', dur=3.4, text='Can you build a whole city in one day?', likes=1204, words=[.35, .5, .7, .85, 1., 1.25, 1.45, 1.6, 1.8]), dict(kind='comment_card', dur=2.4, text='Do the hardest one next', look='dark', color='o', seed=3, reply='Watch this'), dict(kind='comment_card', dur=2.4, look='dark', text='One two three', words=[.3, .6, .9]),
         dict(kind='comment_wall', dur=4.2, text='Can you do my idea next?', likes=88, items=ASK[:12]), dict(kind='comment_wall', dur=5., text='Please make a part 2', items=ASK), dict(kind='comment_wall', dur=3., text='More', items=ASK[:6]),
         dict(kind='hud_craft', dur=3.4, items=['gem', 'gem', 'gem', None, 'torch', None, None, 'torch', None], result='pickaxe', text='Super pick', count=2), dict(kind='hud_craft', dur=2.4, items=['potion', 'fire'], result='bolt', hits=[.3, .7, 1.2]),
         dict(kind='hud_tier', dur=4.4, steps=[[0, 'Wood', 512, '8 x 64'], [1.4, 'Stone', 4096, '8 x 512'], [2.8, 'Diamond', 262144, '64 x 4096']]), dict(kind='hud_tier', dur=2., name='Gold', to=99.5, digits=1, number=3), dict(kind='hud_tier', dur=2., name='Gold', to=4096, sum='8 x 512', color='g'),
         dict(kind='hud_gauge', dur=3., values=[[0, 5], [1, 3.5], [2, 4]], text='Hp'), dict(kind='hud_gauge', dur=3., style='percent', values=[[0, 9], [1, 64], [2, 100]]), dict(kind='hud_gauge', dur=3., style='ticks', values=[[0, 6], [1, 7], [2, 5]]), dict(kind='hud_gauge', dur=3., way='across', x=.5, y=.17, values=[[0, 5], [1, 2.5]]), dict(kind='hud_gauge', dur=3., style='percent', way='across', x=.5, y=.17, values=[[0, 5], [1, 73]]), dict(kind='hud_gauge', dur=3., style='ticks', way='across', x=.5, y=.17, values=[[0, 6], [1, 7]]),
         dict(kind='hud_place', dur=4., items=[['Ocean base', 98], ['Sky tower', 91], ['Mud hut', 47]], unit='%'), dict(kind='hud_place', dur=3., items=[['Fox', 1200], ['Hen', 800]], hits=[0, .8]),
         dict(kind='ability_title', dur=4.2, items=[[0, 'Fire dash'], [1.4, 'Ice wall'], [2.8, 'Thunder strike']], icons=['fire', None, 'bolt']), dict(kind='ability_title', dur=1.8, items=[[0, 'Grapple']], title='Tool', count=False),
         dict(kind='hud_ask', dur=2.6, do=['like', 'subscribe']), dict(kind='hud_ask', dur=3., do=['like', 'subscribe', 'follow'], style='game', press=[1.4, .5, 1.9]), dict(kind='hud_ask', dur=1.6, do=['comment', 'share', 'save'], color='a')]
FIRST = {g['kind']: g for g in reversed(CASES)}; assert set(FIRST) == set(H.KINDS) and len(H.KINDS) == 8 and not set(H.KINDS) & set(H1.KINDS)
name = lambda g: f"{g['kind']} {[v for k, v in g.items() if k != 'kind']}"; frames = lambda g: round(g['dur'] * 30)

def one(g, i, c, ground=BLACK, font=FONT, P=P): im = ground.copy(); assert H.draw(V, P, im, g, i / P['fps'], g['dur'], c, font) is None and im.dtype == np.uint8 and im.shape == ground.shape; return im
def two(g, i, c, **k): return one(g, i, c, **k), one(g, i, c, WHITE, **k)
def cover(a, b): return (255 - (b[::3, ::3, 1].astype(np.int16) - a[::3, ::3, 1])).astype(np.float32) / 255
def box(a, t=.35): y, x = np.nonzero(a > t); return tuple(3 * int(v) for v in (x.min(), y.min(), x.max() + 1, y.max() + 1)) if len(x) else None
def flashes(L):
    """Pairs of opposite changes of light of at least 10 % of white inside the worst second, as in test_hud.py."""
    ext = [L[0]]; at = [0]; way = 0
    for i, v in enumerate(L[1:], 1):
        if way >= 0 and v >= ext[-1] or way <= 0 and v <= ext[-1]: ext[-1] = v; at[-1] = i; way = way or np.sign(v - L[0])
        elif abs(v - ext[-1]) >= 25.5: ext.append(v); at.append(i); way = -way if way else np.sign(v - ext[-2])
    big = [at[i] for i in range(1, len(ext)) if abs(ext[i] - ext[i - 1]) >= 25.5]; return max([sum(a <= b < a + 30 for b in big) / 2 for a in big] or [0])
assert flashes([0, 255] * 15) > 10 and flashes([100.] * 30) == 0

# what every letter does while a graphic is drawn: the size it was asked in, and for each word its place on the plate and the ground below it
real = V.letters; asked = []; words = []; say = H1.Kit.say
def listen(s, o, w, x, y, side='l', al=1., k=1.):
    q = w[0]; n = q.shape[1]; x0 = x - {'l': 0, 'c': n / 2, 'r': n}[side]; key = next((k_ for k_, v in s.words.items() if v[0] is q), None); a, b = round(H.PAD + y - 14), round(H.PAD + y + 14); r = o[max(0, a):b, round(max(0, H.PAD + x0 + 8)):round(max(1, H.PAD + x0 + n - 8))].reshape(-1, 4); r = r[r[:, 3] == 255]; words.append((key, x0, y, n, o.shape[1] - 2 * H.PAD, k, tuple(np.median(r[:, :3], 0)) if len(r) else None)); return say(s, o, w, x, y, side, al, k)
def spy(on): V.letters = (lambda t, h, *a: (asked.append(h), real(t, h, *a))[1]) if on else real; H1.Kit.say = listen if on else say; asked.clear(); words.clear()

# nothing before and after, something in every frame, inside its area, calm, comes and goes
for g in CASES:
    c = {}; n = frames(g); q = name(g); k = g['kind']; assert H.check(V, P, g) == [], (q, H.check(V, P, g)); assert all((a == BLACK).all() and (b == WHITE).all() for a, b in [two(g, i, c) for i in (-1, n, n + 40)]), q
    x0, y0, x1, y1 = H.area(V, P, g, g['dur'], FONT); X0, Y0, X1, Y1 = (int(max(0, v)) // 4 for v in (x0, y0, x1, y1)); L = []; much = []; hit = H.marks(g, g['dur'])[0] if k == 'comment_wall' else 9e9
    for i in range(n):
        a, b_ = two(g, i, c); A = cover(a, b_); b = box(A); much.append(A.sum()); assert A.max() > .06, (q, i, 'empty frame', A.max())
        if b and 12 <= i < n - 9 and i / 30 < hit and not (k == 'ability_title' and min(abs(i / 30 - t) for t in H.seconds(g)) < .4): assert b[0] >= x0 - 30 - 15 * (k == 'hud_tier') and b[1] >= y0 - 64 - 250 * (k == 'comment_wall') and b[2] <= x1 + 30 + 5 * (k == 'comment_wall') and b[3] <= y1 + 40, (q, i, b, (x0, y0, x1, y1))
        if b and 12 <= i < n - 9 and i / 30 < hit: assert b[0] >= 0 and b[2] <= .905 * V.W and b[3] <= .625 * V.H_, (q, i, b)
        dark, light = (v[::4, ::4].astype(np.float32) @ M.GREY for v in (a, b_)); L.append([v for z in (0., .5, 1.) for m in [dark + (light - dark) * z] for v in [m[Y0:Y1, X0:X1].mean(), *m.reshape(3, 160, 3, 90).mean((1, 3)).ravel()]])
    assert much[0] < .97 * max(much) and much[-1] < .75 * max(much), (q, 'no way in or out', much[0], much[-1], max(much))
    for j, l in enumerate(zip(*L)): assert flashes([float(v) for v in l]) <= 3, (q, j, flashes([float(v) for v in l]))

# a little life while it stands
for g in CASES:
    c = {}; n = frames(g); I = [one(g, i, c) for i in range(n // 2, n - 9, 6)]; assert any((a != b).any() for a, b in zip(I, I[1:])), name(g)

# same second, same picture: with a new cache, with a used one, and backwards
for g in CASES:
    n = frames(g); I = sorted({3, n // 3, 2 * n // 3, n - 3}); c = {}; fwd = {i: one(g, i, c) for i in range(n) if i in I or i % 14 == 0}
    for i in I[::-1]: assert (one(g, i, c) == fwd[i]).all() and (one(g, i, {}) == fwd[i]).all(), (name(g), i)

# letters: 34 px or more at any size, every word on its plate, 4.5 to 1 against what lies below it
for g in CASES:
    for z in (.6, 1., 1.4):
        spy(True); h = dict(g, size=z); r = H.check(V, P, h); c = {}; ok = not any(l == 'FAIL' for l, _ in r); assert ok or z != 1, (name(h), r)
        if ok:
            for i in range(0, frames(g), 3 if z == 1 else 9): one(h, i, c)
            assert not asked or min(asked) >= 34, (name(h), min(asked))
            for key, x, y, w, W, k, ground in words:
                if key is None: continue
                t, size, col, rim = (*key, None)[:4]
                if g['kind'] not in ('ability_title', 'hud_place') and k <= 1.001: assert x > -8 and x + w < W + 8, (name(h), key, x, w, W)
                if rim: assert ground is None or H.contrast(col, ground) >= 4.5, (name(h), key, ground)
                else: assert H.contrast(col, H.UPPER) >= 4.5 and (ground is None or H.contrast(col, ground) >= 4.5), (name(h), key, ground)
        spy(False)
y = np.nonzero(real('H', 34, (255, 255, 255), FONT)[..., :3].min(2).max(1) > 128)[0]; assert np.ptp(y) + 1 >= 33

# text is never cut off: what is said is drawn, or it is a FAIL
def piped(g):
    """The faults in the order voice_cut asks: first span, then check."""
    g = {'at': 0., **g}
    try: H.span(V, P, g, [], 30.)
    except ValueError as e: return [('FAIL', str(e))]
    return H.check(V, P, g)
def bad(k, *drop, **g):
    g = {a: b for a, b in {**FIRST[k], **g}.items() if a not in drop}; a, b = (any(l == 'FAIL' for l, _ in f(dict(g))) for f in (lambda g: H.check(V, P, g), piped)); assert a == b, (k, g, a, b); return a
for g in CASES: assert piped(g) == [], (name(g), piped(g))
has = lambda o, s: any(s in ' '.join(q) for q in o); warn = lambda k, s, **g: has([q for q in H.check(V, P, dict(FIRST[k], **g)) if q[0] == 'WARN'], s); no = lambda k, **g: has(H.check(V, P, dict({a: b for a, b in FIRST[k].items() if a not in ('words', 'icons')}, **g)), 'does not fit'); W_ = 'W' * 28
assert no('comment_card', text='W' * 60) and no('comment_card', text='wide words ' * 10 + 'aaaaa') is False and no('comment_card', reply='W' * 28) and no('hud_craft', text=W_) and no('hud_craft', title='W' * 16, size=.6) and no('hud_tier', steps=[[0, 'W' * 16, 1]], size=1.4) and no('hud_gauge', text='W' * 9) and no('ability_title', items=[[0, 'W' * 24]]) and no('hud_place', items=[['W' * 20, 1], ['a', 1]]) and no('comment_wall', items=[*ASK[:6], 'W' * 40]) and no('hud_place', items=[['a', 10 ** 9], ['b', 1]])
for t in ('a', 'Why does my castle always fall into the sea when it rains', 'supercalifragilistic', 'WWWW ' * 12):
    g = dict(kind='comment_card', dur=2., text=t); r = H.check(V, P, g); spy(True); one(g, 30, {}); got = {key[0] for key, *_ in words if key}; spy(False); assert has(r, 'does not fit') or set(t.split()) <= got, (t, r)
for g in (CASES[3], CASES[4]): spy(True); one(g, 110, {}); got = {key[0] for key, *_ in words if key}; spy(False); assert {w for t in g['items'] for w in t.split()} <= got

# numbers: every digit has its fixed place while a value runs, with both kinds of letters
def grid(g, final, font, i0, i1, P=P):
    c = {}; at = set(); spy(True)
    for i in range(i0, i1): words.clear(); one(g, i, c, font=font, P=P); at |= {round(x + w / 2) for key, x, y, w, *_ in words if key and len(key[0]) == 1 and key[0].isdigit() and key[1] > 80}
    spy(False); return at
try: real('A', 40, (255, 255, 255), None); FONTS = (FONT, None)
except Exception: FONTS = (FONT,)
for f in FONTS:
    K = H.Kit(V, P, {'kind': 'hud_tier'}, f, 2.); assert len({K.long(f'{i:03}', 60) for i in range(0, 999, 37)}) == 1; assert 3 <= len(grid(dict(kind='hud_tier', dur=2., name='Gold', to=987654), '987654', f, 0, 50)) - 0 <= 7
    c = [H.make(V, P, dict(kind='hud_tier', dur=2., name='Gold', to=v), f, 2.)[1] for v in (111111, 888888)]; assert c[0] == c[1]

# the wall covers the person behind it, just before the blow; the more cards, the same
for g in [g for g in CASES if g['kind'] == 'comment_wall'] + [dict(FIRST['comment_wall'], items=ASK[:n], dur=5.) for n in (7, 9, 11, 14, 17, 19)]:
    hit = H.marks(g, g['dur'])[0]; x0, y0, x1, y1 = (v // 3 for v in H.WALL); A = cover(*two(g, int(hit * 30) - 1, {}))[y0 + 6:y1 - 6, x0 + 6:x1 - 6]; assert (A > .9).mean() > .9, (len(g['items']), (A > .9).mean()); assert cover(*two(g, frames(g) - 1, {})).mean() < .1

# the name of a viewer is never shown
a, b = (one(dict(FIRST['comment_card'], name=n), 60, {}) for n in ('Zed_the_Great', 'Bob')); assert (a == b).all() and warn('comment_card', 'never shown', name='Bob')
spy(True); one(dict(FIRST['comment_card'], name='Zed'), 60, {}); one(dict(FIRST['comment_wall'], name='Zed'), 60, {}); assert not any('Zed' in str(k) for k, *_ in words); spy(False)

# the gauge hangs only on the second of the film: cut the film in any way and it goes on
g = dict(style='ticks', values=[[0, 6], [10, 7], [20, 9]]); film_ = lambda t, c: (lambda im: (H.gauge(V, P, im, g, t, 30., c, FONT), im)[1])(BLACK.copy()); c = {}; pics = {t: film_(t, c) for t in (3., 9.9, 10.05, 15., 25.)}
assert all((film_(t, {}) == p).all() for t, p in pics.items()) and (pics[9.9] != pics[10.05]).any() and film_(29.5, {}).any()
assert [H.gauge_at({'kind': 'hud_gauge', **g}, t)[2] for t in (0, 9.99, 10, 19.9, 20, 29)] == [6, 6, 7, 7, 9, 9] and H.gauge_at({'kind': 'hud_gauge', 'at': 4., 'values': [[0, 1], [10, 2]]}, 6.)[2] == 2
c = {}; I = [one(CASES[11], i, c) for i in (25, 32, 45, 80)]; assert all((a != b).any() for a, b in zip(I, I[1:]))          # full, white flash, falling half, healed

# places: any corner, any size, stays in the picture
for g in FIRST.values():
    if g['kind'] == 'comment_wall': continue
    for x, y, z in ((0, 0, .6), (1, 1, 1.4)): h = dict(g, x=x, y=y, size=z); a = H.area(V, P, h, g['dur'], FONT); assert has(H.check(V, P, h), 'into the picture') or a[0] >= 0 and a[1] >= 0 and a[2] <= V.W and a[3] <= V.H_, (name(g), a)
for g in FIRST.values():          # stands under the chapter pill, over the captions, and the gauge beside the plates of hud.py
    a = H.area(V, P, g, g['dur'], FONT); assert a[1] > 195 and a[3] < .625 * V.H_ and a[2] < .88 * V.W + 1, (name(g), a)
for g in CASES[11:14]: assert H.area(V, P, g, 3., V.font_file(P))[2] <= (V.W - H.WIDE) / 2 + 8, name(g)

# check of one graphic: a fault for each missing and each bad field, it never falls over, and what it lets pass can be drawn
for k, need in H.NEED.items():
    for f in need: m = H.check(V, P, {a: b for a, b in FIRST[k].items() if a != f}); assert any(l == 'FAIL' and f'needs {f}' in t for l, t in m), (k, f, m)
assert has(H.check(V, P, dict(kind='hud_tier', dur=2.)), 'hud_tier needs name')
JUNK = ('x', None, [], {}, True, -1, 9e9, float('nan'), [None], [[1]], [1, 'x', 3], '#zz')
for k in H.KINDS:
    for f in (*H.FIELDS[k], *H.ALL, 'color', 'dur'):
        for v in JUNK:
            h = dict(FIRST[k], **{f: v}); r = H.check(V, P, h); assert all(l in ('FAIL', 'WARN') and isinstance(t, str) and len(t) > 8 for l, t in r), (k, f, v, r)
            if f != 'dur' and not any(l == 'FAIL' for l, _ in r) and 'words that are' not in str(r):
                try: one(h, 20, {}); H.sounds(V, h, 0., h['dur'])
                except ValueError as e: assert 'only voice_cut.span' in str(e), (k, f, v)
assert bad('comment_card', words=[1, 2]) and bad('comment_wall', items=ASK[:5]) and bad('comment_wall', items=[*ASK, 'x']) and bad('comment_wall', dur=1.) and bad('comment_wall', hit=4.1) and bad('hud_craft', items=['unicornfish']) and bad('hud_craft', result='no_such.png') and bad('hud_craft', hits=[.1, .2]) and bad('hud_craft', items=[None]) and bad('hud_tier', steps=[[0, 'a', 1], [.2, 'b', 2], [.4, 'c', 3], [.6, 'd', 4], [.8, 'e', 5]])
assert bad('hud_gauge', values=[[0, 6]]) and bad('hud_gauge', values=[[0, 3.3]]) and bad('hud_gauge', style='ticks', values=[[0, 2.5]]) and bad('hud_gauge', of=30) and bad('hud_gauge', values=[[0, 1], [0, 2]]) and bad('hud_place', items=[['a', 1]]) and bad('hud_place', hits=[0, 1]) and bad('ability_title', items=[[1, 'late']]) and bad('ability_title', items=[[0, 'a'], [9, 'b']]) and bad('hud_craft', color='#202040') and not bad('hud_craft', color='#ffd0ff') and bad('ability_title', items=[[0, 'a']], icons=['fire', 'bolt'])
assert warn('hud_craft', 'caption band', y=.7) and warn('comment_card', 'too short', dur=1.0, words=[.1] * 9) and warn('hud_place', 'wears out', dur=9.) and warn('hud_craft', 'no field', txet='a') and warn('ability_title', 'needs 0.9 s', items=[[0, 'a'], [.5, 'b']], icons=[None]) and not has(H.check(V, P, dict(FIRST['hud_gauge'], dur=60.)), 'wears out')

# hud_ask: big letters, inside the safe middle, there within a quarter of a second, never a number, pressed on the word
from itertools import permutations
ALL_DO = [list(q) for n in (1, 2, 3) for q in permutations(H.ASKS, n) if n < 3 or list(q) == sorted(q)]
for game, font in [('roblox', FONT), *([('minecraft', None)] if None in FONTS else [])]:
    PG = dict(P, game=game); tall = lambda h: np.ptp(np.nonzero(real('H', h, (255, 255, 255), font)[..., :3].min(2).max(1) > 128)[0]) + 1; assert tall(H.ASK_LOW) >= 39 + (font is None), tall(H.ASK_LOW)
    for do in ALL_DO:
        for z in (.6, 1., 1.4):
            for at in ({}, dict(x=1, y=1), dict(x=0, y=0)):
                g = dict(kind='hud_ask', dur=2.6, do=do, size=z, **at); K, w, h, _, _, x, y = H.make(V, PG, g, font, 2.6); assert not K.cuts and x - w / 2 >= 5 and x + w / 2 <= V.W - 150 and y + h / 2 <= V.H_ - 420, (do, z, at, x - w / 2, x + w / 2)
                assert all(key[1] >= 40 for key in K.words), K.words.keys()
                if not at: assert y - h / 2 > V.MC_TEXT_Y + 100 and y + h / 2 + 30 < V.MC_TOP - 15          # between the big words and the captions, sparks counted in
    for do in (['like', 'subscribe', 'follow'], ['like', 'follow'], ['comment', 'share', 'save']):
        for st in ('game', 'clean'):
            g = dict(kind='hud_ask', dur=2.6, do=do, style=st); c = {}; spy(True); I = [one(g, i, c, font=font, P=PG) for i in range(78)]; said = {key[0] for key, *_ in words if key}; grounds = [(key, r) for key, *_, r in words]; spy(False)
            assert said == {t for d in do if d in H.SAID for t in H.SAID[d]} and all(r is not None and H.contrast(key[2], r) >= 4.5 for key, r in grounds), (said, grounds)
            full = cover(I[7], one(g, 7, c, WHITE, font=font, P=PG)); A = H.area(V, PG, g, 2.6, font); b = box(full, .9); assert b[2] - b[0] > .95 * (A[2] - A[0]), (do, st, b, A)
            for i, t in enumerate(H.ask_times(g, 2.6)): f = round(t * 30); assert (I[f - 4] != I[f + 5]).any(-1).sum() > 2500, (do, st, i)          # to be seen
    assert (one(dict(kind='hud_ask', dur=2., do=['like']), 30, {}, font=font, P=PG) == one(dict(kind='hud_ask', dur=2., do=['like'], style='game' if font is None else 'clean'), 30, {}, font=font, P=PG)).all()
    for g in (dict(do=['subscribe', 'follow', 'like']), dict(do=['like', 'subscribe', 'follow'], x=1, y=1), dict(do=['like'], x=1, y=1)):          # drawn pixels, not the box: the entrance swings over, a like throws sparks
        g = dict(kind='hud_ask', dur=2., **g); a, b = {}, {}; p = [round(t * 30) for t in H.ask_times(g, 2.)][g['do'].index('like')]
        for i in [*range(8), *range(p, p + 11), *range(51, 60)]: Y, X = np.nonzero((one(g, i, b, WHITE, font=font, P=PG).astype(int) - one(g, i, a, BLACK, font=font, P=PG)).mean(-1) < 128); assert not len(X) or X.max() < V.W - 150 and Y.max() < V.H_ - 420, (game, g, i, X.max(), Y.max())
assert all(H.contrast(H.PEN, q) >= 4.5 and H.contrast(q, H.UPPER) >= 4.5 for q in V.COL.values()) and H.check(V, P, dict(kind='hud_ask', dur=2., do=['like'], color='r', ask=True)) == []          # every letter for "color"; "ask" is the mark of asks.py
assert H.contrast((255, 84, 104), H.UPPER) >= 4.5 and [round(t, 2) for t in H.ask_times(dict(kind='hud_ask', do=['like', 'save', 'share']), 2.)] == [.5, 1., 1.5]
s = H.sounds(V, dict(kind='hud_ask', do=['like', 'save', 'share']), 5., 7.); assert [n for _, n, _ in s] == ['pop', 'click', 'click'] and all(v <= .4 for *_, v in s)
assert bad('hud_ask', do=[]) and bad('hud_ask', do=['like', 'like']) and bad('hud_ask', do=['bell']) and bad('hud_ask', do=[*H.ASKS[:4]]) and bad('hud_ask', press=[.5]) and bad('hud_ask', press=[.5, .5]) and bad('hud_ask', press=[.5, 9.]) and bad('hud_ask', style='neon') and not bad('hud_ask', press=[1.4, .6]) and warn('hud_ask', 'anybody has seen', press=[.1, 1.]) and warn('hud_ask', 'no field', likes=900)

# small pictures as items
here = os.path.dirname(os.path.abspath(__file__)); f = os.path.join(here, '_hud2_test.png'); cv2.imwrite(f, np.dstack([np.full((16, 16), v, np.uint8) for v in (40, 200, 250, 255)]))
try: g = dict(kind='hud_craft', dur=2.4, items=['_hud2_test.png'], result='_hud2_test.png'); P2 = {**P, '_dir': here}; assert H.check(V, P2, g) == [] and (one(g, 45, {}, P=P2) == (250, 200, 40)).all(2).sum() > 5000
finally: os.remove(f)

# sounds: only names there are, inside the graphic
class ALLOWED: COL = V.COL; W = V.W; H_ = V.H_; SOUNDS = type('any', (), {'__contains__': lambda s, k: True})()
for g in CASES: s = H.sounds(ALLOWED, g, 3., 3. + g['dur']); assert s and s == H.sounds(V, g, 3., 3. + g['dur']), (name(g), {n for _, n, _ in s if n not in V.SOUNDS}); assert all(3 <= t < 3 + g['dur'] and 0 < v <= 1 for t, _, v in s), name(g)

# the rules
assert set(H.LONGEST) == set(H.LEAST) == set(H.use) == set(H.FIELDS) == set(H.KINDS) == set(H.PLACE) == set(H.NEED) and {k for L in H.RULES.values() for k in L} == set(H.KINDS)
used = []; [used.append(H.suggest('hook', used)['hud']) for _ in range(3)]; assert used == list(H.RULES['hook']) and H.suggest('nothing') == dict(hud=None, why=None)

# voice_cut and overlay: registered, or patched in for this test
there = set(H.KINDS) <= set(V.NEW) and set(H.KINDS) <= set(V.GRAPHICS) and O.memes('hud_gauge') is H; old = V.NEW, V.GRAPHICS, O.memes, V.span
if not there: V.NEW = (*V.NEW, *H.KINDS); V.GRAPHICS = (*V.GRAPHICS, *H.KINDS); O.memes = lambda k, f=O.memes: H if k in H.KINDS else f(k); V.span = lambda P, g, O_, end, f=V.span: H.span(V, P, g, O_, end) if g.get('kind') in H.KINDS else f(P, g, O_, end)
for g in CASES: a, b = BLACK.copy(), BLACK.copy(); O.draw(V, P, a, g, .8, g['dur'], {}, FONT); H.draw(V, P, b, g, .8, g['dur'], {}, FONT); assert (a == b).all() and a.any(), name(g); assert np.allclose(O.area(V, P, g, g['dur'], FONT), H.area(V, P, g, g['dur'], FONT)) and not set(H.KINDS) & set(V.WHOLE)

# seconds that are words, spoken cards, and the gauge through the whole film
WORDS = [(w, 1 + .4 * i, 1.3 + .4 * i, 0) for i, w in enumerate('Can you build a city in one day I lost two hearts and now the ice wall comes boom'.split())]; at = lambda w: next(q[1] for q in WORDS if q[0] == w); sp = lambda g, end=30.: V.span(P, g, WORDS, end)
g = dict(kind='hud_gauge', values=[[0, 5], ['two hearts', 3]]); assert sp(g) == (0., 30.) and abs(g['_t'][1] - at('two')) < .1 and H.check(V, P, g) == [] and sp(g) == (0., 30.)
g = dict(kind='hud_gauge', at=5., values=[[0, 5], [8, 3]]); a, b = sp(g); assert abs(g['_t'][1] - (8 - a)) < 1e-6 and b == 30.
g = dict(kind='comment_card', at='Can you build', text='Can you build a city in one day?', spoken=True, dur=4.5); a, b = sp(g); assert len(g['_t']) == 8 and all(abs(a + t - w[1]) < .1 for t, w in zip(g['_t'], WORDS)) and H.check(V, P, g) == []
try: sp(dict(kind='comment_card', at=1., text='nobody says these words here', spoken=True, dur=3.)); raise SystemExit('must not pass')
except ValueError as e: assert 'is not said' in str(e)
g = dict(kind='ability_title', at='I lost', items=[[0, 'Heal'], ['ice wall', 'Ice wall']], until=9.); a, b = sp(g); assert abs(a + g['_t'][1] - at('ice')) < .1
g = dict(kind='hud_ask', at='ice wall', do=['subscribe', 'like'], press=['boom', 'comes'], dur=2.6); a, b = sp(g); assert all(abs(a + t - at(w)) < .05 for t, w in zip(g['_t'], ('boom', 'comes'))) and H.check(V, P, g) == []
g = dict(kind='comment_wall', at=1., text='Hi', items=ASK[:6], hit='boom'); a, b = sp(g); assert abs(a + g['_t'][0] - at('boom')) < .1 and abs(b - at('boom') - H.GONE) < .1 and H.times(g, b - a) == [] or b - a > H.LONGEST['comment_wall'], (a, b, g['_t'], H.times(g, b - a))
for k in H.KINDS:          # a plan that is wrong is a ValueError, nothing else
    for f in (*H.FIELDS[k], 'at', 'dur'):
        for v in ('x', None, [], {}, [None], [[1]], [1, 'x', 3]):
            try: sp(dict(FIRST[k], **{'at': 1., f: v}))
            except ValueError as e: assert len(str(e)) > 8
try: sp(dict(FIRST['hud_craft'])); raise SystemExit('must not pass')
except ValueError as e: assert 'needs "at"' in str(e)
if there:          # overlay.py looks at a whole plan and brings the sounds
    G = [dict(kind='hud_gauge', values=[[0, 5], ['two hearts', 3]]), dict(kind='comment_card', at='Can you build', text='Can you build a city in one day?', spoken=True, dur=4.), dict(kind='hud_place', at=12., dur=4., items=[['a', 2], ['b', 1]])]; Q = dict(P, graphics=G, captions={'y': .8}); A = [dict(_t=0., _e=20., clip='a', at=0)]; [V.span(P, g_, WORDS, 20.) for g_ in G]; r = O.check(V, Q, WORDS, [(0., 20.)], A, 20.); assert r == [], r
    s = O.sounds(V, Q, WORDS, A, 20.); assert {n for _, n, _ in s} >= {'thud', 'plop', 'chime'}; assert has(O.check(V, dict(Q, graphics=[*G, dict(kind='hud_craft', at=12.5, dur=3., items=['gem'], result='nothing')]), WORDS, [(0., 20.)], A, 20.), 'result is an icon name')
json.dumps({'graphics': [g]})          # a plan can still be saved

# the whole film
A = [dict(_t=t, _e=t + 4) for t in range(0, 40, 4)]; film = lambda *G, A=A, end=40.: H.film(V, dict(P, graphics=list(G)), [], A, end); on = lambda k, t, **g: {**FIRST[k], 'at': t, **g}
assert film(dict(kind='text', text='a', at=1)) == [] and film(on('comment_card', 1), on('hud_tier', 9), on('hud_place', 20)) == [] and film({k: v for k, v in on('hud_gauge', 0).items() if k not in ('dur', 'at')}, on('comment_card', 5)) == []
assert has(film(on('comment_wall', 1), on('comment_wall', 20)), 'more than once') and has(film(on('hud_craft', 1), on('hud_tier', 1.5)), 'one plate at a time') and has(film(on('hud_craft', 1), {**dict(kind='hud_toast', text='a', dur=2.), 'at': 1.5}), 'one plate')
assert has(film(on('hud_craft', 1), *[dict(kind='flash', at=2.3 + i / 9, dur=.1) for i in range(4)]), 'more than three') and has(film(on('hud_gauge', 0), A=[dict(q, flash=1) for q in [dict(_t=.8 + i / 9, _e=2.) for i in range(3)]]), 'more than three')
for k in H.KINDS:
    for f in (*H.FIELDS[k], 'dur', 'until', 'at'):
        for v in JUNK: assert isinstance(film(on(k, 1) | {f: v}), list)
V.NEW, V.GRAPHICS, O.memes, V.span = old

# the game's own block letters
for g in CASES if None in FONTS else ():
    P3 = dict(P, game='minecraft'); r = H.check(V, P3, g); assert not has(r, 'does not fit') or g['kind'] == 'ability_title', (name(g), r); c = {}; assert one(g, 25, c, font=None, P=P3).any() and not one(g, frames(g), c, font=None, P=P3).any(), name(g)

# speed: the mean over a graphic with its first frame, letters not in memory. The better of two runs
ms = {}
for g in CASES:
    T = []
    for _ in range(2):
        getattr(V.letters, 'cache_clear', int)(); H.avatar.cache_clear(); im = np.full_like(BLACK, 90); c = {}; n = frames(g); t = time.perf_counter()
        for i in range(n): H.draw(V, P, im, g, i / 30, g['dur'], c, FONT)
        T.append((time.perf_counter() - t) / n * 1000)
    ms[name(g)] = min(T)
worst = max(ms, key=ms.get); assert ms[worst] < 60, (worst, ms[worst])
print(f'all tests passed, {len(H.KINDS)} kinds in {len(CASES)} settings. Mean {np.mean(list(ms.values())):.1f} ms a frame, slowest {ms[worst]:.1f} ms ({worst[:40]}). Block letters {"tested" if None in FONTS else "not here"}. {"Registered" if there else "Not registered yet: tested patched in"}')
