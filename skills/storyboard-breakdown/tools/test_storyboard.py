"""Tests for storyboard.py. Run: python tools/test_storyboard.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, sys, tempfile
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); sys.dont_write_bytecode = True
import motionkit as mk, storyboard as m
E = lambda f: mk.load(os.path.join(H, '..', 'examples', f)); n = 0


def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)


g = E('plan.good.json'); r = m.check(g); [print(*x) for x in r]; ok(not r, 'good plan is clean'); b = m.check(E('plan.bad.json'))
for s in ['must start at 0', 'must go up', 'after the end']: ok(any(s in x[2] for x in b), 'bad plan is caught: ' + s)
W, Z = 640, 360; a = m.draw(g, 1, W, Z); ok(a.shape == (Z, W, 3) and np.isfinite(a).all(), 'a frame has the right size')
s = m._sketch(json.dumps(g, sort_keys=True), 0); ok(np.ptp(s, 2).max() < .02 and s.mean() > .7, 'the sketch is grey pencil on pale paper'); ok(max(np.ptp(m.film_frame(g, u), 2).mean() for u in (1, 3, 5, 7)) > .02, 'the film stays in colour')
ok(np.array_equal(a, m.draw(g, 1, W, Z)), 'same moment twice is identical'); ok(np.abs(a - m.draw(g, 1.3, W, Z)).mean() > .001, 'the picture moves')
ok(mk.run_cli('t', m.draw, m.check, ['check', 'missing.json']) == 2, 'missing file is exit code 2')
ok(mk.run_cli('t', m.draw, m.check, ['check', os.path.join(H, '..', 'examples', 'plan.bad.json')]) == 1, 'a FAIL is exit code 1')
print(n, 'checks passed')
