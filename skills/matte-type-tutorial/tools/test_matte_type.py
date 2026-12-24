"""Tests for matte_type.py. Run: python tools/test_matte_type.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, sys, tempfile
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); sys.dont_write_bytecode = True
import motionkit as mk, matte_type as m
E = lambda f: mk.load(os.path.join(H, '..', 'examples', f)); n = 0


def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)


g = E('plan.good.json'); r = m.check(g); [print(*x) for x in r]; ok(not r, 'good plan is clean'); b = m.check(E('plan.bad.json'))
for s in ['no PNG frames', 'behind must be', '1 to 3 at a time', 'after the shot ends', 'past the last row', 'needs italic', 'open with the finished', 'once more at the end']: ok(any(s in x[2] for x in b), 'bad plan is caught: ' + s)
W, Z = 360, 640; seen = set()
for i, s in enumerate(g['shots']):
    a = m.draw(g, (s['start'] + s['end']) / 2, W, Z); seen.add(s['kind']); ok(a.shape == (Z, W, 3) and np.isfinite(a).all() and a.std() > .01, f"shot {i + 1} ({s['kind']}) draws a picture")
ok(seen == set(m.KINDS), 'the good plan shows every kind')
ok(all(np.isfinite(m.draw(g, x, 270, 480)).all() for s in g['shots'] for x in (s['start'], s['end'] - 1 / 30)), 'the first and last picture of every shot can be drawn')
t = g['shots'][1]['start'] + .4; a = m.draw(g, t, W, Z); ok(np.array_equal(a, m.draw(g, t, W, Z)), 'same moment twice is identical'); ok(np.abs(a - m.draw(g, t + .2, W, Z)).mean() > .001, 'the picture moves')
ok(mk.run_cli('t', m.draw, m.check, ['check', 'missing.json']) == 2, 'missing file is exit code 2')
ok(mk.run_cli('t', m.draw, m.check, ['check', os.path.join(H, '..', 'examples', 'plan.bad.json')]) == 1, 'a FAIL is exit code 1')
print(n, 'checks passed')
