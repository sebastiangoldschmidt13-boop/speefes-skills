"""Tests for red_collage.py. Run: python tools/test_red_collage.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, sys
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import red_collage as m
E = lambda f: json.load(open(os.path.join(H, '..', 'examples', f), encoding='utf-8')); n = 0
def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)
g = E('plan.good.json'); r = m.check(g); [print(x) for x in r]; ok(not r, 'good plan is clean'); b = m.check(E('plan.bad.json'))
for s in ('bg must be', 'words need', 'image not found', 'unknown detail', 'the shot before ends', 'two red grounds', 'transition must be', 'over 14 letters', 'more than 3', 'same ground', 'payoff colour', 'wordmark'): ok(any(s in x[2] for x in b), 'bad plan is caught: '+s)
a = np.asarray(m.frame(g, 20)).astype(int); ok(a.shape == (1920, 1080, 3), 'a frame is 1080 by 1920')
sat = a.max(-1)-a.min(-1); red = (a[..., 0] > 150) & (a[..., 1] < 40); ok(red.mean() > .03 and ((sat > 30) & ~(a[..., 0] > a[..., 1:].max(-1)+20)).mean() < .001, 'red is the only hue')
ok(np.array_equal(a, np.asarray(m.frame(g, 20))), 'same frame twice is identical'); ok(m.main(['check', 'missing.json']) == 2, 'missing file is exit code 2'); print(n, 'checks passed')
