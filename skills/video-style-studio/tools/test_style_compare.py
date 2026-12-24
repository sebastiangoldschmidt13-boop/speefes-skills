"""Tests for style_compare.py with made-up frames, so no video is needed. Run: python tools/test_style_compare.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import os, sys
import numpy as np
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import style_compare as m
E = lambda f: open(os.path.join(H, '..', 'examples', f), encoding='utf-8').read(); n = 0


def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)


top = lambda q: (m.pick(q) or [(0, {'name': None})])[0][1]['name']; ok(top(E('brief.good.txt')) == 'saas-launch-film', 'a clear brief finds its style'); ok(top(E('brief.bad.txt')) is None, 'a vague brief finds none, so the owner is asked')
for q, w in (('Minecraft music video for my song', 'block-world-song-film'), ('I explain an editing trick to camera', 'matte-type-tutorial'), ('show the storyboard of my film', 'storyboard-breakdown'), ('warm about us film for my studio', 'warm-brand-story'), ('neon sunset lyric edit', 'synthwave-lyric-edit'), ('scrapbook collage for my album', 'mixed-media-lyric')): ok(top(q) == w, f'"{q}" gives {w}')
root = os.path.dirname(os.path.dirname(H)); ok(len({s['name'] for s in m.STYLES}) == len(m.STYLES), 'no style is listed twice'); lost = [s['name'] for s in m.STYLES if not os.path.exists(os.path.join(root, s['name'], 'SKILL.md'))]; print('   not beside this skill:', lost or 'none')
r = np.random.default_rng(1); F = np.repeat(r.integers(0, 255, (1, m.SH, m.SW, 3), np.uint8), 60, 0); move = np.stack([np.roll(F[0], 3 * i, 1) for i in range(60)]); a, b = m.compare(move, move)[1], m.compare(move, F)
ok(a > 99, 'a film is 100 close to itself'); ok(b[1] < a - 5 and any('motion' in x[0] for x in b[0][:3]), 'a still copy scores lower and the gap is named motion'); ok(m.main(['score', 'missing.mp4', 'missing2.mp4', '--ffmpeg', 'no-such-ffmpeg']) == 2, 'missing files are exit code 2'); print(n, 'checks passed')
