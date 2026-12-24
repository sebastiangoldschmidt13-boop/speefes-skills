"""Tests for game_look.py. No network: a small clip is made here. Run: python tools/test_game_look.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import contextlib, io, json, os, sys, tempfile
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); sys.dont_write_bytecode = True
import game_look as g, synth_lyric as m
n = 0


def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)


def cli(*a):
    o = io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o): c = g.main(list(a))
    return c, o.getvalue()


for name, want in (('CC BY 3.0', 'film'), ('CC BY-SA 4.0', 'alike'), ('CC BY-NC 4.0', 'no'), ('CC BY-ND 4.0', 'no'), ('', 'no'), ('All rights reserved', 'no'), ('MIT', 'film'), ('GPL', 'alike')): ok(g.licence(name) == want, f'licence {name or "(none)"} is {want}')
ok(g.licence('CC0') not in ('no', 'alike') and g.licence('Public domain') not in ('no', 'alike'), 'public domain may be used')
real = g.one; g.one = lambda *a, **k: dict(title='x', page='p', author='a', licence='CC BY-NC 4.0', licence_link='', seconds=60, height=720, thumb='', files={720: 'u'}); T = tempfile.mkdtemp(); c, o = cli('pull', 'https://commons.wikimedia.org/wiki/File:X', T, '--at', '1'); g.one = real
ok(c == 1 and not os.path.exists(os.path.join(T, 'clip01.mp4')), 'a clip without a free licence is refused before anything is fetched')
b = bytes([0x1A, 0x45, 0xDF, 0xA3, 0x82, 1, 2, 0xEC, 0x40, 3, 9, 9, 9]); ok(list(g.ebml(b, 0, len(b)))[:2] == [(0x1A45DFA3, 5, 2), (0xEC, 10, 3)], 'the WebM reader finds the parts')
f = os.path.join(T, 'game.mp4'); g.ff('-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30:d=3', '-f', 'lavfi', '-i', 'gradients=s=640x360:r=30:d=3:c0=0x1040c0:c1=0xf08020:speed=.05', '-filter_complex', '[0][1]concat=n=2:v=1', '-pix_fmt', 'yuv420p', f)
D = os.path.join(T, 'work'); c, o = cli('add', f, D, '--rights', 'own', '--owner', 'Me', '--at', '0,3', '--len', '2.5'); ok(c == 0, 'an own recording is taken'); B = g.book(D); ok(len(B) == 2 and all(x['author'] == 'Me' and x['date'] for x in B), 'owner and date are kept for every clip')
c, o = cli('add', f, D, '--rights', 'policy', '--owner', 'Me'); ok(c != 0, 'a publisher policy needs its link')
c, o = cli('study', D); J = json.load(open(os.path.join(D, 'game.json'), encoding='utf-8')); ok(c == 0 and len(J['colors']) == 5 and all(len(x) == 7 for x in J['colors']) and J['moments'], 'study finds five colours and moments')
L = [m.mk.rgb(x).sum() for x in J['colors']]; ok(max(L) - min(L) > .5, 'the colours reach from light to dark')
p = os.path.join(D, 'film.json'); c, o = cli('plan', D, p, '--title', 'LAST LAP', '--lines', 'one|two|three|four', '--hud', 'race'); P = m.mk.load(p); ok(c == 0 and not [x for x in m.check(P) if x[0] == 'FAIL'], 'the first plan passes the check'); ok(P['credits'] and P['stars'] is False, 'the plan names who owns the clips')
seen = {s.get('look') for s in P['shots'] if s['kind'] == 'clip'}; ok({'grade', 'duo', 'wire', 'poster', 'panels'} <= seen, 'the plan uses five looks')
A = [m.draw(P, s['start'] + .5, 270, 480) for s in P['shots']]; ok(all(np.isfinite(a).all() and a.std() > .02 for a in A), 'every shot of the plan can be drawn')
s = next(s for s in P['shots'] if s['kind'] == 'clip'); ok(np.abs(m.draw(P, s['start'] + .4, 270, 480) - m.draw(P, s['start'] + .8, 270, 480)).mean() > .004, 'the clip plays'); Q = json.loads(json.dumps(P)); Q['_dir'] = P['_dir']; Q['credits'] = []; e = P['shots'][-1]['end'] - .5; ok(np.abs(m.draw(P, e, 270, 480) - m.draw(Q, e, 270, 480))[350:385].max() > .3, 'the makers of the clips are named on screen at the end'); ok(any(x[0] == 'FAIL' and x[1] == 'credits' for x in m.check(Q)), 'a shown clip without credits is a FAIL')
W = json.loads(json.dumps(P)); W['_dir'] = P['_dir']; k = next(s for s in W['shots'] if s['kind'] == 'clip'); k['look'] = 'window'; ok(np.isfinite(m.draw(W, k['start'] + .5, 270, 480)).all(), 'the look window can be drawn too')
print(n, 'checks passed')
