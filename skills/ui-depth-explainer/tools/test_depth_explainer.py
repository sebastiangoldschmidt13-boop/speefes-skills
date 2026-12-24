"""Tests for depth_explainer.py. Run: python tools/test_depth_explainer.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, sys
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import depth_explainer as m
E = lambda f: json.load(open(os.path.join(H, '..', 'examples', f), encoding='utf-8')); n = 0
def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)
g = E('plan.good.json'); r = m.check(g); [print(x) for x in r]; ok(not r, 'good plan is clean'); b = m.check(E('plan.bad.json'))
for s in ('ground must be', 'move must be', 'transition must be', 'card kind', 'image not found', 'over 38 degrees', 'before the cut', 'words a second', 'arrive together', 'more than one handwritten', 'under the words', 'more than 3 cards', 'without a new shot', 'the shot before ends', 'first 0.3 s'): ok(any(s in x[2] for x in b), 'bad plan is caught: '+s)
a = np.asarray(m.frame(g, 60)).astype(float); ok(a.shape == (1920, 1080, 3), 'a frame is 1080 by 1920'); ok(np.array_equal(a, np.asarray(m.frame(g, 60))), 'same frame twice is identical')
ok(all(120 <= x and x+L <= 888 for s in g['shots'] for _, _, x, _, L in m.layout(s)), 'words stay inside x 120 to 888'); ok(m.main(['check', 'missing.json']) == 2, 'missing file is exit code 2'); print(n, 'checks passed')
