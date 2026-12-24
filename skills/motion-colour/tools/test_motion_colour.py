"""Tests for motion_colour.py. Run: python tools/test_motion_colour.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import copy, json, os, sys
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import motion_colour as m
E = lambda f: json.load(open(os.path.join(H, '..', 'examples', f), encoding='utf-8'))
n = 0
def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)
ok(abs(m.lab('#ffffff')[0]-1) < 1e-3 and abs(m.lch('#0000ff')[0]-.452) < .002 and abs(m.lch('#ffff00')[0]-.968) < .002, 'OKLab matches the CSS Color 4 values')
ok(all(m.mix(c, c, .5) == c for c in ('#ff9a3c', '#08122f', '#7fe3ff')), 'round trip keeps a colour')
ok(m.hue_gap(350, 10) == 20 and m.hue_gap(10, 350) == -20, 'hue takes the shortest arc')
ok(m.lch(m.mix('#2060ff', '#ff9a3c', .5, 'oklch'))[1] > m.lch(m.mix('#2060ff', '#ff9a3c', .5))[1]*1.5, 'oklch mix stays colourful where oklab goes grey')
r = [m.lch(c)[0] for c in m.ramp('#f2642e')]; ok(r == sorted(r) and len(r) == 6, 'ramp climbs in lightness')
ok(abs(m.contrast('#000000', '#ffffff')-21) < .01, 'contrast of black on white is 21')
g = E('colour-script.good.json'); ok(not m.check(g), 'good example is clean')
b = m.check(E('colour-script.bad.json')); ok(any(x[0] == 'FAIL' and '1.4.3' in x[2] for x in b), 'low text contrast fails')
ok(any('flash' == x[1] for x in b), 'too many flashes fails'); ok(any('jumps' in x[2] for x in b), 'unmarked lightness jump warns')
ok(any('more saturated' in x[2] for x in b), 'early saturation warns'); ok(any('does not exist' in x[2] for x in b), 'unknown scene fails')
k = copy.deepcopy(g); k['scenes'][0]['subject'] = k['scenes'][0]['background'][0]; ok(any('close to the background' in x[2] for x in m.check(k)), 'lost subject warns')
F = lambda hz: [[1. if int(i*hz*2/30) % 2 else 0.]*16 for i in range(60)]
ok(m.swings(F(2), 30)[1] <= 3 < m.swings(F(5), 30)[1], 'flash counter passes 2 Hz and fails 5 Hz')
ok(m.main(['check', 'missing.json']) == 2, 'missing file is exit code 2'); print(n, 'checks passed')
