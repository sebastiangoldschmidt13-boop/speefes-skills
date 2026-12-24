"""Tests for make_film.py. One tiny film is really made. Run: python tools/test_make_film.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import contextlib, io, json, os, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); sys.dont_write_bytecode = True
import make_film as m
n = 0


def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)


def cli(*a):
    o = io.StringIO()
    with contextlib.redirect_stdout(o): c = m.main(list(map(str, a)))
    return c, o.getvalue()


K = json.load(open(os.path.join(H, 'styles.json'), encoding='utf-8')); ok({s['name'] for s in K if s['category'] != 'support' and not s.get('own')} == set(m.TOOL), 'every style of the pack is known'); ok(all(os.path.exists(m.tool(s)) for s in m.TOOL), 'every style tool is there')
P = {'shots': [{'start': 0, 'end': 2}, {'start': 2, 'end': 4}]}; ok(m.times(P) == [.8, 1.7, 2.8, 3.7], 'a short plan gets two pictures a shot'); ok(len(m.times({'shots': [{'start': i, 'end': i + 1} for i in range(40)]})) <= 12, 'a long plan gets at most twelve'); ok(len(m.times({'seconds': 12})) == 8, 'a plan without shots is spread evenly')
T = tempfile.mkdtemp(); p = os.path.join(T, 'plan.json'); Q = {'fps': 30, 'shots': [{'start': 0, 'end': 1.2, 'words': [{'t': 0, 'text': 'Hello'}], 'cards': [{'title': 'One', 'lines': ['two', 'three']}]}]}; json.dump(Q, open(p, 'w')); O = os.path.join(T, 'out')
c, o = cli('ui-depth-explainer', p, O); ok(c == 0 and os.path.exists(os.path.join(O, 'sheet.jpg')), 'the first call makes the sheet'); ok(len(o.splitlines()) <= 6, 'it says so in a few lines'); from PIL import Image; ok(max(Image.open(os.path.join(O, 'sheet.jpg')).size) <= m.SIDE, 'the sheet is small enough to read cheaply'); ok(not os.path.exists(os.path.join(O, 'final.mp4')), 'nothing is rendered before --go')
c, o = cli('ui-depth-explainer', p, O, '--go', '--mute', '--mb', .05); ok(c == 0 and 'render' in o and os.path.getsize(os.path.join(O, 'final.mp4')) > 1000, 'with --go the film is made'); ok(os.path.exists(os.path.join(O, 'share.mp4')), 'a big film gets a small copy')
c, o = cli('ui-depth-explainer', p, O, '--go', '--mute'); ok('unchanged' in o, 'an unchanged plan is not rendered twice'); Q['shots'][0]['words'][0]['text'] = 'Bye'; json.dump(Q, open(p, 'w')); c, o = cli('ui-depth-explainer', p, O, '--go', '--mute'); ok('unchanged' not in o, 'a changed plan is rendered again')
Q['shots'][0]['ground'] = 'lava'; json.dump(Q, open(p, 'w')); c, o = cli('ui-depth-explainer', p, O, '--go'); ok(c == 1 and 'FAIL' in o and 'render' not in o, 'a FAIL stops before rendering'); ok(cli('ui-depth-explainer', os.path.join(T, 'no.json'), O)[0] == 2, 'a missing plan is exit code 2'); ok(cli('pixel-lyric-video', p, O)[0] == 2, 'pixel films ask for their cards')
ok(m.full({'skin': 'plan.json', 'text': 'no file.'}, T) == {'skin': p.replace('\\', '/'), 'text': 'no file.'}, 'files beside the plan are still found from the work folder')
ok(cli('ui-depth-explainer', p, os.path.join(H, 'out'))[0] == 2 and not os.path.exists(os.path.join(H, 'out')), 'films are never written into the skills folder')
Q['shots'][0]['ground'] = 'paper'; json.dump(Q, open(p, 'w')); import wave; w = wave.open(os.path.join(T, 's.wav'), 'wb'); w.setparams((1, 2, 48000, 0, 'NONE', '')); w.writeframes(b''.join(int(9000 * ((i // 60) % 2 * 2 - 1)).to_bytes(2, 'little', signed=True) for i in range(48000 * 3))); w.close(); c, o = cli('ui-depth-explainer', p, O, '--go', '--sound', os.path.join(T, 's.wav'), '--start', 1); print(o) if c else None; ok(c == 0 and 'yours from second 1' in o and abs(m.length(os.path.join(O, 'final.mp4'), m.FF) - 1.2) < .08, 'an own song fits the length of the film')
print(n, 'checks passed')
