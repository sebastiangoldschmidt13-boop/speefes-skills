"""Tests for pixelkit.py and pixel_film.py. Run: python tools/test_pixel_film.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, sys
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import pixel_film as m, pixelkit as K
X = lambda f: os.path.join(H, '..', 'examples', f); E = lambda f: json.load(open(X(f), encoding='utf-8')); n = 0
def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)
g = m.check(E('cards.good.json')); [print(x) for x in g]; ok(not g, 'good cards are clean')
b = m.check(E('cards.bad.json')); has = lambda s: any(s in x[2] for x in b)
for s in ('needs', 'px wide', 'words on one line', 'off the half-beat grid', 'no card on frame 1', 'no key word'): ok(has(s), 'bad cards are caught: '+s)
ok(abs(K.Clock(122, 1).at(16)-30) < 1e-6, '1 pickup beat + 15 bars at 122 BPM is 30 s')
ok(np.allclose(K.lab2rgb(K.rgb2lab(K.hx('#ff9a3c'))), K.hx('#ff9a3c'), atol=1e-4), 'OKLab round trip')
im = np.random.default_rng(1).random((K.H, K.W, 3)); ok(all(np.isin(f.reshape(-1, 3)[:, 0], np.append(im[..., 0], .5)).all() for f in (K.zoom(im, 1.7), K.whip(im, 20), K.shift(im, 3, 2))), 'transitions only move pixels, never blur them')
F = m.film(X('five_chains.py')); a = F.frame(500); ok(a.shape == (384, 216, 3) and np.isfinite(a).all(), 'the example film draws a frame')
ok(np.array_equal(F.frame(500), a), 'the same frame is drawn the same way twice')
ok(m.main(['check', 'missing.json']) == 2, 'missing file is exit code 2'); print(n, 'checks passed')
