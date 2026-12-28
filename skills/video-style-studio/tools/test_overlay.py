"""Tests for overlay.py (picture graphics, framings, cut effects, captions). Needs numpy, Pillow, cv2 and ffmpeg, no game: python test_overlay.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, subprocess, sys, tempfile, wave
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image, ImageFont
import voice_cut as v, overlay as o

ttf = next(f for f in ('C:/Windows/Fonts/arialbd.ttf', '/System/Library/Fonts/Supplemental/Arial Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf') if os.path.exists(f))
grey = lambda: np.full((v.T, v.W, 3), 90, np.uint8)
changed = lambda im: (np.abs(im.astype(int) - 90).sum(2) > 24)

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    os.makedirs(d + '/voice'); os.makedirs(d + '/scenes/a')
    w = wave.open(d + '/voice/01.wav', 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes((np.sin(np.arange(2 * 16000) / 20) * 6000).astype('<i2').tobytes()); w.close()
    subprocess.run([v.FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30', '-t', '3', '-pix_fmt', 'yuv420p', d + '/scenes/a/wide.mp4'], check=True)
    Image.new('RGB', (400, 300), (10, 200, 10)).save(d + '/a.png'); G = [Image.new('RGB', (100, 80), c) for c in ((250, 0, 0), (0, 0, 250))]; G[0].save(d + '/g.gif', save_all=True, append_images=G[1:], duration=[200, 400], loop=0)
    P = {'_dir': d, 'font': ttf, 'lines': [{'say': 'Blue ones stay here today.'}], 'facts': {}, 'shots': [{'at': 0, 'clip': 'a/wide'}]}
    def paint(g, u, sec=2., im=None): return v.paint(P, grey() if im is None else im, u, [(0., sec, g, {})], [], ttf)
    # a picture: every frame and enter name draws, at rest in its place
    for f in o.FRAMES: m = changed(paint({'kind': 'image', 'file': 'a.png', 'frame': f, 'title': 'T', 'text': 'x', 'float': False}, 1.)); assert m[691, 540] and not m[1500:].any(), f
    first = {e: paint({'kind': 'image', 'file': 'a.png', 'enter': e, 'float': False}, 0.) for e in o.ENTER}
    assert changed(first['none'])[691, 540] and np.nonzero(changed(first['drop']).any(1))[0].mean() < 600 < 780 < np.nonzero(changed(first['rise']).any(1))[0].mean() and np.nonzero(changed(first['left']).any(0))[0].mean() < 400
    gif = lambda u: paint({'kind': 'image', 'file': 'g.gif', 'float': False}, u)[691, 540]
    assert gif(.1)[0] > 200 and gif(.4)[2] > 200 and gif(.7)[0] > 200, 'the gif keeps its own frame times and loops'
    assert changed(paint({'kind': 'image', 'file': 'scenes/a/wide.mp4'}, 1.))[691, 540]
    subprocess.run([v.FF, '-v', 'error', '-y', '-i', d + '/scenes/a/wide.mp4', '-t', '1', '-c:v', 'libvpx-vp9', '-b:v', '200k', d + '/a.webm'], check=True); assert changed(paint({'kind': 'image', 'file': 'a.webm'}, 1.5))[691, 540], 'webm plays and loops'
    assert np.nonzero(changed(paint({'kind': 'image', 'file': 'a.png', 'enter': 'right', 'float': False}, 0.)).any(0))[0].mean() > 700
    # panel: covers its share only
    m = changed(paint({'kind': 'panel', 'file': 'a.png', 'share': .4}, 1.)); assert m[1200:].all() and not m[:1100].any()
    m = changed(paint({'kind': 'panel', 'file': 'a.png', 'side': 'top'}, 1.)); assert m[:900].all() and not m[1000:].any()
    two = Image.new('RGB', (1080, 960), (230, 0, 0)); two.paste((0, 0, 230), (0, 480, 1080, 960)); two.save(d + '/two.png')
    for side, y in (('bottom', 960), ('top', 0)): im = paint({'kind': 'panel', 'file': 'two.png', 'side': side}, 1.); assert im[y + 100, 540, 0] > 200 and im[y + 860, 540, 2] > 200, side + ' is upside down'
    for g in ({'kind': 'pill', 'text': 'hint', 'icon': 'lock'}, {'kind': 'pill', 'text': 'hint', 'icon': 'star'}, {'kind': 'point', 'x': .5, 'y': .4, 'curve': True}, {'kind': 'ringmark', 'x': .5, 'y': .4}, {'kind': 'forbid'}, {'kind': 'count', 'end': 9, 'text': 'left'}, {'kind': 'steps', 'items': ['a', 'b'], 'now': 2}): assert changed(paint(g, 1.)).sum() > 1500, g
    if os.path.exists(o.EMOJI): im = paint({'kind': 'emoji', 'text': '\U0001F525'}, 1.); assert (im[..., 0].astype(int) - im[..., 2] > 100).sum() > 2000, 'colour emoji'
    # the list film: chapters, key words, a number on a panel, pictures of the film itself
    box = lambda m: (np.nonzero(m.any(1))[0][[0, -1]].tolist(), np.nonzero(m.any(0))[0][[0, -1]].tolist()); near = lambda im, c, tol=30: (np.abs(im.astype(int) - v.COL[c]).max(2) < tol)
    ch = {'kind': 'chapters', 'items': ['Alpha', 'Beta', 'Gamma']}; lit = lambda **k: near(paint({**ch, **k}, 1.), k.get('color', 'a'))
    (y0, y1), (x0, x1) = box(changed(paint(ch, 1.))); assert abs((y0 + y1) / 2 - .085 * v.T) < 25 and abs((x0 + x1) / 2 - v.W / 2) < 25
    X = [np.nonzero(lit(now=n).any(0))[0].mean() for n in (1, 2, 3)]; assert X[0] < X[1] < X[2] and lit(now=0).sum() < 50 < 1500 < lit().sum() and lit(color='g').sum() > 1500          # the open pill moves on; 0 opens none
    assert changed(paint({**ch, 'line': 'three habits'}, 1.)).sum() > changed(paint(ch, 1.)).sum() + 1500
    dim = lambda g, u: np.abs(paint(g, u).astype(int) - 90).sum(); assert dim(ch, 0.) < dim(ch, 1.) * .5 < dim({**ch, 'stay': True}, 0.) and dim(ch, 1.96) < dim(ch, 1.) * .7 < dim({**ch, 'stays': True}, 1.96)          # stay: no entrance, stays: no way out
    ky = lambda t, **k: paint({'kind': 'big', 'text': t, **k}, 1.); assert near(ky('three *habits*'), 'y').sum() > 1500 > 50 > near(ky('three habits'), 'y').sum() and near(ky('three *habits*', color='r'), 'r').sum() > 1500
    (y0, y1), _ = box(changed(ky('one\ntwo'))); (a0, a1), _ = box(changed(ky('one'))); assert y1 - y0 > (a1 - a0) * 1.4 and abs((a0 + a1) / 2 - .2 * v.T) < 25
    _, (x0, x1) = box(changed(ky('a very long row of key words that has no end'))); assert x0 > 0 and x1 < v.W - 1
    sb = {'kind': 'stat', 'text': 'visits', 'end': 50, 'of': 100}; bar = lambda u, **k: near(paint({**sb, **k}, u), 'a').any(0).sum(); full = bar(1.6, end=100); assert bar(.1) < bar(1.6) and .4 < bar(1.6) / full < .6 and near(paint(sb, 1.6), 'y').sum() > 1500 > 50 > near(paint(sb, .1), 'y').sum()          # the bar fills to its share, the number is lit when it is there
    _, (x0, x1) = box(changed(paint({**sb, 'wide': .5}, 1.6))); _, (a0, a1) = box(changed(paint(sb, 1.6))); assert x1 - x0 < (a1 - a0) * .75
    rc = {'kind': 'recap', 'file': 'scenes/a/wide.mp4', 'text': 'Alpha', 'n': 1, 'of': 3}; mid = lambda g, u: [sum(q) / 2 for q in box(changed(paint(g, u)))]
    assert abs(mid(rc, .5)[0] - .42 * v.T) < 40 and abs(mid(rc, .5)[1] - v.W / 2) < 25 and abs(mid(rc, 1.5)[0] - .2 * v.T) < 40; X = [mid({**rc, 'n': n}, 1.5)[1] for n in (1, 2, 3)]; assert X[0] < X[1] - 200 and X[1] < X[2] - 200 and abs(X[1] - v.W / 2) < 25          # big in the middle, then its own place in the row
    assert abs(mid({**rc, 'hold': .1, 'row': .3}, .5)[0] - .3 * v.T) < 40 and (paint({**rc, 'from': .1}, .5) != paint({**rc, 'from': 2.}, .5)).any() and (paint(rc, .5) != paint({**rc, 'zoom': 2}, .5)).any()
    _, (x0, x1) = box(np.any([changed(paint({**rc, 'n': n, 'of': 5}, 1.5)) for n in (1, 5)], 0)); assert x0 >= 0 and x1 < v.W - 1
    # an arrow in a spot shot stays bright
    s = {'spot': [.2, .8, .1]}; im = v.story().shot(grey(), s, 1., None); assert im[760, 540, 0] < 40; im = paint({'kind': 'point', 'x': .5, 'y': .4, 'from': 0}, 1., im=im); assert ((im[..., 0] > 220) & (im[..., 1] < 60)).sum() > 3000
    # framings
    f = d + '/scenes/a/wide.mp4'; get = lambda s, n=10: list(o.cropped(v, s, f, 0, n, 30, 1., v.W, v.T, None))
    a = get({'crop': [.5, .5, 1]}); b = get({'crop': [.5, .5, 1.5]}); plain = list(v.frames(f, 0, 10, 30)); assert a[0].shape == (v.T, v.W, 3) and (a[3] == plain[3]).all() and (b[3] != plain[3]).any()
    c = get({'crop': [.5, .5, 1], 'crop_to': [.5, .5, 1.5]}); e = lambda x, y: np.abs(x.astype(int) - y).mean(); assert e(c[0], plain[0]) < 4 and e(c[9], b[9]) < 4 < e(c[9], plain[9])
    g = next(o.blurfill(v, P, {'blurfill': True}, f, 0, 1, 30, 1., v.W, v.T, None)); assert g.shape == (v.T, v.W, 3) and g[:300].mean() < g[800:1100].mean() and np.abs(np.diff(g[100].astype(int), axis=0)).mean() < 3
    g = next(o.blurfill(v, P, {'blurfill': 'a.png'}, None, 0, 1, 30, 1., v.W, v.T, None)); assert tuple(g[960, 5]) == (10, 200, 10) and g[50, 5, 1] < 150
    # cut effects: only at the start
    x = a[0]
    for s in ({'open': True}, {'glitch': True}, {'dissolve': .2}): assert (o.cut(v, x.copy(), s, 0, 30, a[0][::-1]) != x).any() and (o.cut(v, x.copy(), s, 12, 30, a[0][::-1]) == x).all(), s
    # captions: the spoken word stands out, pop starts small; without the new fields they are as before
    O = [('Blue', 0, .4, 0), ('ones', .5, .9, 0)]; K = v.captions({'captions': {}}, O, ttf); assert len(K[0]) == 3
    Q = {'captions': {'sing': True, 'pop': True, 'box': True}}; K = v.captions(Q, O, ttf); assert K[0][3] == [0, .5]
    white = lambda t: (v.paint(Q, grey(), t, [], K, ttf).min(2) > 240); at = lambda t: np.nonzero(white(t).any(0))[0].mean()
    assert at(.3) < v.W / 2 < at(.7); assert white(0.).sum() < white(.3).sum()
    if v.mc_sheet() is not None:
        M = v.mc_captions({'game': 'minecraft', 'captions': {'sing': True}}, O, 2.); assert [round(k[0], 2) for k in M] == [0, .45] and (M[0][2] != M[1][2]).any(); v.paint({'game': 'minecraft', 'captions': {'sing': True, 'pop': True, 'box': True}}, grey(), .1, [], M, None)
    # sounds
    A = [{'_t': 0., '_e': 2., 'open': True}]; Q = {'graphics': [{'kind': 'image', 'at': .5, 'enter': 'drop'}, {'kind': 'pill', 'at': 1}, {'kind': 'count', 'at': 1, 'end': 5}, {'kind': 'panel', 'at': 1, 'quiet': True}, {'kind': 'image', 'at': 1, 'enter': 'none'}]}
    E = o.sounds(v, Q, [], A, 2.); assert [e[1] for e in E[:3]] == ['whoosh', 'whoosh', 'pop'] and {e[1] for e in E[3:]} == {'tick'}
    Q = {'graphics': [{'kind': 'chapters', 'at': 0, 'items': ['a']}, {'kind': 'chapters', 'at': 0, 'items': ['a'], 'stay': True}, {'kind': 'big', 'at': .5, 'text': 'x'}, {'kind': 'recap', 'at': 1, 'dur': 1, 'file': 'x.mp4', 'hold': .4}, {'kind': 'big', 'at': 1, 'text': 'x', 'quiet': True}]}
    assert [e[1] for e in o.sounds(v, Q, [], [], 2.)] == ['click', 'pop', 'pop', 'whoosh'] and {e[1] for e in o.sounds(v, {'graphics': [{'kind': 'stat', 'at': 0, 'end': 5}]}, [], [], 2.)} == {'tick'} and not o.sounds(v, {'graphics': [{'kind': 'stat', 'at': 0, 'start': 5, 'end': 5}]}, [], [], 2.)
    # check
    def check(G=(), shots=None):
        p = d + '/c.json'; json.dump({'font': ttf, 'lines': P['lines'], 'graphics': list(G), 'shots': shots or P['shots']}, open(p, 'w')); return v.check(v.load(p))
    v.whisper = lambda: None; fails = lambda *a: [x for x in check(*a) if x[0] == 'FAIL']; warns = lambda *a: ' / '.join(f'{x[1]} {x[2]}' for x in check(*a) if x[0] == 'WARN')
    ok = {'kind': 'image', 'file': 'a.png', 'at': 0, 'y': .25}
    assert not fails([ok]), fails([ok])
    for bad in ({'file': 'none.png'}, {'enter': 'spin'}, {'frame': 'tv'}, {'exit': 'left'}): assert fails([{**ok, **bad}]), bad
    assert fails([{'kind': 'point', 'at': 0}]) and fails([{'kind': 'panel', 'at': 0, 'file': 'none.png'}])
    assert 'caption line' in warns([{**ok, 'y': .625}]) and 'caption line' not in warns([ok])
    assert 'lie over' in warns([ok, {'kind': 'pill', 'text': 'x', 'at': 0, 'x': .5, 'y': .25}]) and 'lie over' not in warns([ok, {'kind': 'point', 'at': 0, 'x': .5, 'y': .25}])
    assert 'lie over' in warns([ok, {'kind': 'card', 'text': 'x', 'at': 0, 'y': .25}])
    four = [{'kind': 'chapters', 'items': ['a', 'b'], 'now': 2, 'at': 0}, {'kind': 'big', 'text': 'x', 'at': 0}, {'kind': 'stat', 'end': 5, 'at': 0}, {'kind': 'recap', 'file': 'scenes/a/wide.mp4', 'at': 0}]
    for g, needs in zip(four, ('items', 'text', 'end', 'file')): assert not fails([g]), fails([g]); assert fails([{k: x for k, x in g.items() if k != needs}]), g['kind'] + ' without ' + needs
    assert fails([{**four[0], 'now': 3}]) and not fails([{**four[0], 'now': 0}]) and fails([{**four[3], 'file': 'none.mp4'}]) and 'lie over' in warns([four[1], four[2]]) and 'lie over' not in warns([four[0], four[1]])
    two = lambda **k: [{'at': 0, 'clip': 'a/wide'}, {'at': 'stay', 'clip': 'a/wide', **k}]
    assert fails((), two(crop=[.5, .5, 2.5])) and fails((), two(blurfill='none.png')) and not fails((), two(blurfill='a.png')) and 'open is for' in warns((), two(open=True))
    assert fails((), [{'at': 0, 'clip': 'a/wide', 'glitch': True}, {'at': 'stay', 'clip': 'a/wide', 'glitch': True}])
    assert 'same moment' not in warns((), two(crop=[.5, .5, 1.4]))
    # a whole film with everything in it
    json.dump({'game': 'roblox', 'font': ttf, 'lines': P['lines'], 'music': {'on': False}, 'captions': {'pop': True, 'box': True, 'sing': True}, 'shots': [{'at': 0, 'clip': 'a/wide', 'open': True, 'crop': [.4, .5, 1.3]}, {'at': 'stay', 'blurfill': 'a.png', 'dissolve': .2, 'glitch': True}], 'graphics': [ok, {'kind': 'count', 'at': 'here', 'end': 5, 'y': .3}, {**four[0], 'until': 'stay'}, {'kind': 'recap', 'at': 'stay', 'dur': 1, 'file': 'scenes/a/wide.mp4'}]}, open(d + '/m.json', 'w'))
    assert v.make(v.load(d + '/m.json'), d + '/m.mp4') == 0 and os.path.getsize(d + '/m.mp4') > 50000
    if v.mc_sheet() is not None:       # a Minecraft film goes through the other mixer and the other captions
        json.dump({'game': 'minecraft', 'lines': P['lines'], 'music': {'on': False}, 'captions': {'pop': True, 'box': True, 'sing': True}, 'shots': [{'at': 0, 'clip': 'a/wide', 'open': True}, {'at': 'stay', 'clip': 'a/wide', 'from': 1, 'crop': [.5, .5, 1.5]}], 'graphics': [{'kind': 'image', 'file': 'a.png', 'at': 0, 'y': .3, 'enter': 'drop'}, {'kind': 'count', 'at': 'here', 'end': 5, 'y': .2}]}, open(d + '/n.json', 'w'))
        assert v.make(v.load(d + '/n.json'), d + '/n.mp4') == 0 and os.path.getsize(d + '/n.mp4') > 50000
print('overlay: all tests passed')
