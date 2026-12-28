"""Tests for stickers.py (own icons, the kinds sticker and picture). Needs numpy, Pillow and cv2: python test_stickers.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import itertools, os, sys, tempfile, time
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
import voice_cut as v, stickers as s

N = list(s.ICONS); assert len(N) >= 45
# every icon: clear corners, 60 to 95 % of its box (the longer side), a white rim, a dark line inside it
A = {}
for k in N:
    q = s.draw(k, 160); a = q[..., 3]; assert q.shape == (160, 160, 4) and q.dtype == np.uint8 and s.draw(k, 160) is q, k
    assert not (a[0].any() or a[-1].any() or a[:, 0].any() or a[:, -1].any()), k + ' touches its box'
    x0, y0, x1, y1 = s.span(a > 0); big = max(x1 - x0, y1 - y0) / 160; assert .6 <= big <= .95 and min(x1 - x0, y1 - y0) / 160 > .5, (k, big)
    rgb = q[a > 200][:, :3].astype(int); assert (rgb.min(1) > 245).mean() > .05 and (rgb.max(1) < 60).mean() > .06, k + ' has no rim or no line'; A[k] = a > 128
# no two look the same: the shapes, laid over each other
same = sorted(((float((A[a] & A[b]).sum() / (A[a] | A[b]).sum()), a, b) for a, b in itertools.combinations(N, 2)), reverse=True)
print('closest shapes:', ', '.join(f'{a}/{b} {i:.2f}' for i, a, b in same[:6]))
for i, a, b in same:
    if i > .86: d = np.abs(s.draw(a)[..., :3].astype(int) - s.draw(b)[..., :3])[A[a] & A[b]].mean(); assert i < .92 and d > 45, (a, b, i, d)
assert (s.draw('star', 160, (255, 0, 0)) != s.draw('star', 160)).any() and s.draw('robot', 300).shape[0] == 300

# the second pack is there, and an icon is drawn in under 0.2 s at the size of a frame. Processor time, not the clock on the wall: other programs may be busy
PACK2 = 'basepart luau remote_event spawn baseplate curve playtest player_count prompt_bubble text_token context_window skill_card rules chip robot_team toolbox tag table_view calendar pencil book sword pickaxe heart potion torch egg dynamite bucket armour gem island exclamation skull score_100 crown boom eyes broken_heart siren running_out arrow_up arrow_down map portal flag mesh video download gamepad palette image speaker microphone camera shop gift cursor branch bell'.split()
assert len(PACK2) == len(set(PACK2)) == 60 and set(PACK2) <= set(N) and len(N) >= 111 and callable(s.curve) and callable(map)          # an icon function must not hide a helper
import cv2; cv2.setNumThreads(1)          # else the time of all its threads is added up
def seconds(k, n=2): t = time.process_time(); [s.draw.__wrapped__(k, s.SIZE) for _ in range(n)]; return (time.process_time() - t) / n
slow = [k for k in N if seconds(k) >= .2]; slow = {k: b for k in slow if (b := min(seconds(k) for _ in range(6))) >= .2}; assert not slow, slow

# words
right = dict(AI='robot', agents='robot', Claude='robot', remembers='brain', memory='brain', message='chat', terminal='prompt', folders='folder', script='file', notes='note', links='link', database='database', password='key', locked='lock', unlocked='open_lock', safe='shield', bugs='bug', fixing='wrench', settings='gear', plugin='plug', server='server', upload='cloud', time='clock', waiting='hourglass', tokens='coin', cash='money', idea='bulb', win='trophy', winning='trophy', fastest=None, search='magnifier', deleted='trash', people='crowd', players='player', Roblox='blocks', stopped=None, explodes='bomb')
right |= dict(Luau='luau', remotes='remote_event', respawns='spawn', baseplate='baseplate', tweening='curve', keyframes='curve', playtesting='playtest', CCU='player_count', instructions='prompt_bubble', tokenizer='text_token', skills='skill_card', guidelines='rules', GPU='chip', orchestrator='robot_team', toolbox='toolbox', tags='tag', spreadsheet='table_view', calendar='calendar', writing='pencil', wiki='book', swords='sword', mining='pickaxe', hearts='heart', potions='potion', torches='torch', hatched='egg', bucket='bucket', armor='armour', diamonds='gem', terrain='island', important='exclamation', dead='skull', flawless='score_100', king='crown', eyes='eyes', emergency='siren', upgrade='arrow_up', nerfed='arrow_down', teleport='portal', checkpoint='flag', MeshPart='mesh', clips='video', downloading='download', controller='gamepad', colors='palette', screenshots='image', volume='speaker', voiceover='microphone', camera='camera', gamepass='shop', giveaway='gift', clicked='cursor', commits='branch', notifications='bell')
right |= dict(table='table_view', MCP='plug', deadline='running_out', explosion='boom', boom='boom', blast='boom', TNT='dynamite', portal='portal', map='map', eye='eye', block='blocks', datastore='database', subagent='robot', context='brain')          # the first nine (and eyes, in the line above) moved here from an older icon, the last five stayed
right |= {'CLAUDE.md': 'rules', 'context window': 'context_window', 'player count': 'player_count', 'running out': 'running_out', 'broken heart': 'broken_heart', 'data store': 'database'}
right['open lock'] = 'open_lock'; right["Claude's"] = 'robot'; right['errors!'] = 'warning'
for w, k in right.items(): assert s.find(w) == k, (w, s.find(w), k)
for w in 'the a an is it this that these said does do has was were been being and or but if of to in on at by as with for from so then than they he she we you i one ones there here his hers us use used can will would still just like very more most some all any not no off out up down into also when where which who what why how see look say next never true false bad because really thing things 5 100 $5 right back part parts base based count rule ruled ruling mine present light sound sounds art window windows save saved free feel point sheet date order lives max hundred hundreds tree trees request'.split() + ['', ' ', '...']: assert s.find(w) is None, (w, s.find(w))
L = [w for x in s.WORDS.values() for w in x.split()]; assert len(L) == len(set(L)), [w for w in L if L.count(w) > 1]; assert set(s.WORDS) == set(N) and all(s.find(k) == k and s.find(k.replace('_', ' ')) == k for k in N)

# both kinds on a frame
grey = lambda: np.full((v.T, v.W, 3), 90, np.uint8); hit = lambda im: np.abs(im.astype(int) - 90).sum(2) > 6; out = lambda im: any(hit(e[None]).any() for e in (im[0], im[-1], im[:, 0], im[:, -1]))          # paint on the edge of the frame
def film(P, g, sec, F=None):
    c = {}; o = []
    for f in range(round(sec * 30)) if F is None else F: im = grey(); getattr(s, g['kind'])(v, P, im, g, f / 30, sec, c, None); o.append(im)
    return o
P = {'_dir': '', 'fps': 30}; g = {'kind': 'sticker', 'name': 'robot'}; R = film(P, g, 1.2); wide = [int(np.ptp(np.nonzero((np.abs(r.astype(int) - 90).sum(2) > 200).any(0))[0])) if (np.abs(r.astype(int) - 90).sum(2) > 200).any() else 0 for r in R]
assert all(hit(r).any() for r in R), 'begin, middle and end show it'; assert max(wide[1:6]) > 1.05 * wide[15] and wide[0] < wide[15] and wide[-1] < .8 * wide[15] and abs(wide[7] - wide[15]) < 12, wide
for g in ({}, {'count': 5}, {'size': 3}, {'count': 8, 'size': 3}, {'swap': 'open_lock'}):
    for x, y in ((0, 0), (1, 1), (.97, .4), (.5, .5)):
        q = {**g, 'kind': 'sticker', 'name': 'lock', 'x': x, 'y': y}; b = s.area(v, P, q, 1.); assert x not in (0, 1) or (b[0] < 100 if not x else b[2] > v.W - 100), 'stands where it was put'; assert b[0] >= 0 and b[1] >= 0 and b[2] <= v.W and b[3] <= v.T
        for r in film(P, q, 1., (0, 1, 2, 3, 4, 5, 9, 14, 15, 16, 17, 18, 24, 27, 29)): assert hit(r[::4, ::4]).any() and not out(r), (q, 'leaves the frame')
g = {'kind': 'sticker', 'name': 'lock', 'swap': 'open lock', 'size': 2, 'swap_at': .5}; a, b = film(P, g, 1.4, (10, 25)); green = lambda r: ((r[..., 1].astype(int) - r[..., 0] > 60) & (r[..., 1] > 120)).sum(); assert green(a) < 50 < 5000 < green(b), 'the lock opens'
assert (np.ptp(np.nonzero(hit(film(P, {'kind': 'sticker', 'name': 'coin', 'count': 3}, 1., (15,))[0]).any(0))[0])) > 600
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    P['_dir'] = d; Image.new('RGB', (800, 600), (20, 90, 220)).save(d + '/a.png'); Image.new('RGBA', (300, 900), (20, 90, 220, 0)).save(d + '/tall.png'); g = {'kind': 'picture', 'file': 'a.png'}; blue = lambda r: (r[..., 2].astype(int) - r[..., 0] > 150)
    for e in s.ENTER:
        r = film(P, {**g, 'enter': e}, 1.5, (0, 2, 22, 44)); assert all(hit(x).any() for x in r) and blue(r[2])[691, 540], e; assert not out(r[2]); x = np.nonzero(hit(r[1]).any(0))[0].mean(); assert x < 480 if e == 'left' else x > 600 if e == 'right' else abs(x - 540) < 30, (e, x)
    for x, y, w in ((0, 0, .95), (1, 1, .5)): m = film(P, {**g, 'x': x, 'y': y, 'width': w, 'tilt': 12}, 1.5, (22,))[0]; assert hit(m).any() and not out(m)
    assert hit(film(P, {**g, 'file': 'tall.png', 'mark': [.2, .2, .6, .6]}, 1.5, (22,))[0]).any()
    red = lambda r: ((r[..., 0] > 200) & (r[..., 1] < 70) & (r[..., 2] < 70)).sum()
    for m in ({'rect': [.2, .2, .7, .7], 'at': .5}, {'arrow': [.4, .6], 'at': .5}): a, b, c = film(P, {**g, 'mark': m}, 2., (12, 18, 40)); assert red(a) == 0 < red(b) < red(c), m      # drawn in time, not all at once
    Image.fromarray(np.dstack([np.tile(np.linspace(0, 255, 800, dtype=np.uint8), (600, 1))] * 3)).save(d + '/ramp.png'); a, b = film(P, {**g, 'file': 'ramp.png', 'zoom': [1, .5, 2], 'tilt': 0}, 2., (12, 50)); assert int(b[691, 540, 0]) - int(a[691, 540, 0]) > 40, 'the slow zoom goes to its place'
    bad = lambda **k: [m for l, m in s.check(v, P, k) if l == 'FAIL']
    assert not bad(kind='sticker', name='lock', swap='open_lock', count=3, color='g') and not bad(kind='sticker', name='memory', color='#ff8800') and not bad(**g, zoom=1.2, mark={'arrow': [.5, .5], 'from': 90}, tilt=5)
    for k in ({}, {'name': 'the'}, {'name': 'lock', 'swap': 'the'}, {'name': 'lock', 'count': 0}, {'name': 'lock', 'color': 'teal'}, {'name': 'lock', 'x': 'left'}): assert bad(kind='sticker', **k), k
    for k in ({'file': 'no.png'}, {'enter': 'spin'}, {'zoom': 3}, {'mark': [1, 2]}, {'mark': {}}, {'tilt': 40}): assert bad(**{**g, **k}), k
    E = [e[1] for e in s.sounds(v, {'kind': 'sticker', 'name': 'lock', 'swap': 'open_lock', 'count': 2}, 1., 2.) + s.sounds(v, {**g, 'mark': [.1, .1, .5, .5]}, 1., 2.)]; assert E == ['pop', 'pop', 'click', 'whoosh', 'click'] and set(E) <= set(v.SOUNDS)
print(f'stickers: all tests passed, {len(N)} icons')
