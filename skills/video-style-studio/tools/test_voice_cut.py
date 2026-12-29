"""Tests for voice_cut.py. Needs numpy, Pillow and ffmpeg, no game: python test_voice_cut.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, subprocess, sys, tempfile, wave
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import voice_cut as v

with tempfile.TemporaryDirectory() as d:
    for i, s in enumerate((2.0, 1.5)):
        os.makedirs(d + '/voice', exist_ok=True); w = wave.open(f'{d}/voice/{i + 1:02}.wav', 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes((np.sin(np.arange(int(s * 16000)) / 20) * 6000).astype('<i2').tobytes()); w.close()
    os.makedirs(d + '/scenes/a'); subprocess.run([v.FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'mandelbrot=s=270x480:r=30', '-t', '4', '-vf', 'scroll=h=0.02', '-pix_fmt', 'yuv420p', d + '/scenes/a/cam.mp4'], check=True)
    json.dump({'kind': 'roblox', 'events': [{'name': 'go', 't': 1.5}], 'cameras': {'cam': .5}}, open(d + '/scenes/a/log.json', 'w'))
    P = {'game': 'roblox', 'font': 'none.ttf', 'facts': {'s': {'claim': 'x', 'source': 'y', 'proof': 'game'}}, 'lines': [{'say': 'Red blocks hurt a lot.'}, {'say': 'Three blue ones never do.', 'fact': 's'}], 'shots': [{'at': 0, 'clip': 'a/cam'}, {'at': 'blue ones', 'clip': 'a/cam', 'from': 'go+0.5'}]}
    p = d + '/c.json'; json.dump(P, open(p, 'w')); v.whisper = lambda: None; Q = v.load(p); O, S, t = v.timing(Q)
    assert len(O) == 10 and abs(t - 3.57) < .01 and O[5][3] == 1 and abs(O[5][1] - 2.07) < .01                    # ten words, the gap of 0.07 s
    assert v.moment(Q, 'blue ones', O) == O[6][1] and v.moment(Q, 'line 2+0.5', O) == O[5][1] + .5
    try: v.moment(Q, 'green ones', O); assert False
    except ValueError: pass
    assert abs(v.clip_time(Q, 'a/cam', 'go+0.5') - 1.5) < 1e-9; assert v.matrix(d + '/scenes/a/cam.mp4') == 'bt709'
    r = v.check(Q); assert not [x for x in r if x[0] == 'FAIL'], r
    bad = lambda **k: [x for x in v.check(v.load(json.dump({**P, **k}, open(p, 'w')) or p)) if x[0] == 'FAIL']
    assert bad(lines=[{'say': 'Hi and welcome.'}, P['lines'][1]]) and bad(lines=[P['lines'][0], {'say': 'Three blue ones never do.'}]) and bad(lines=[P['lines'][0], {'say': 'Blue ones might help.'}])
    assert bad(shots=[{'at': 0, 'clip': 'a/cam', 'from': 3.5}]) and bad(shots=[{'at': 0, 'clip': 'a/none'}]) and bad(graphics=[{'kind': 'sparkle', 'at': 0}]) and bad(shots=[{'at': 0, 'clip': 'a/cam', 'from': 'never'}])
    w = ['one', 'two', 'three', 'four']; a = v.align(w, 10, 12, [('one', 0, .3), ('too', .3, .7), ('three', .7, 1.4), ('four', 1.4, 1.9)]); assert a[2][1] == 10.7 and 10.29 < a[1][1] < 10.31 and a[3][2] == 11.9  # a misheard word lies between its neighbours
    # motion: a still frame is found, a steady film passes
    assert v.smooth(d + '/scenes/a/cam.mp4')[0][0] == 'ok'
    subprocess.run([v.FF, '-v', 'error', '-y', '-i', d + '/scenes/a/cam.mp4', '-vf', 'loop=loop=1:size=1:start=50,setpts=N/30/TB', '-pix_fmt', 'yuv420p', d + '/s.mp4'], check=True); assert v.smooth(d + '/s.mp4')[0][0] == 'WARN'
    f = v.box(300, 90, (20, 20, 20), (255, 255, 255), 8); im = np.zeros((v.T, v.W, 3), np.uint8); v.lay(im, f, 5, 5); assert im[:50, :150].any() and not im[60:].any()        # half outside the picture
    # Minecraft log: a tick, and the moment a value changes after an event
    os.makedirs(d + '/scenes/m'); import shutil; shutil.copy(d + '/scenes/a/cam.mp4', d + '/scenes/m/cam.mp4'); json.dump([{'name': 'cam', 'from': 10}], open(d + '/scenes/m/cameras_used.json', 'w'))
    json.dump({'lead': 20, 'events': [{'name': 'land', 't': 30, 'rec': 50}], 'player': {'columns': ['t', 'rec', 'health'], 'rows': [[k, k + 20, 20. if k < 36 else 11.] for k in range(0, 90)]}}, open(d + '/scenes/m/log.json', 'w'))
    assert abs(v.clip_time(Q, 'm/cam', 'tick 40') - 1.6) < 1e-9 and abs(v.clip_time(Q, 'm/cam', 'land') - 1.1) < 1e-9 and abs(v.clip_time(Q, 'm/cam', 'health@land-0.3') - 1.1) < 1e-9
    for w in ('mana@land', 'health@never', 'tick 500'):
        try: v.clip_time(Q, 'm/cam', w); assert False, w
        except ValueError: pass
    # two views side by side, a filter, a burst
    X = {**P, 'music': {'on': False}, 'captions': {'on': False}, 'shots': [{'at': 0, 'clip': 'a/cam', 'grade': 'eq=saturation=0', 'split': {'clip': 'a/cam', 'from': 1}}, {'at': 'blue ones', 'clip': 'a/cam', 'from': 'go+0.5', 'burst': True}]}; json.dump(X, open(p, 'w')); assert not bad(shots=X['shots']) and bad(shots=[{'at': 0, 'clip': 'a/cam', 'split': {'clip': 'a/none'}}])
    json.dump(X, open(p, 'w')); Y = v.load(p); O2, _, t2 = v.timing(Y); F = v.picture(Y, O2, v.shots(Y, O2, t2), t2, d + '/x.mp4', None); g = F[0].astype(int); assert np.abs(g[..., 0] - g[..., 2]).max() < 14 and g[100, v.W // 8].min() > 215 and (F[1].min(2) > 190).mean() > .25, 'split, grade, burst'
# letters: every word is drawn, and all words of a line share one height, with or without a tail (g, y, p)
from PIL import ImageFont
ttf = next((f for f in ('C:/Windows/Fonts/arialbd.ttf', '/System/Library/Fonts/Supplemental/Arial Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf') if os.path.exists(f)), None)
if ttf:
    q = [v.letters(x, 60, (255, 255, 255), ttf) for x in ('whole', 'way', 'STUDS')]; assert all(x is not None and x[..., 3].any() for x in q) and len({x.shape[0] for x in q}) == 1
    low = [np.nonzero((x[..., :3].min(2) > 200) & (x[..., 3] > 200))[0].max() for x in q]; assert abs(int(low[0]) - int(low[2])) <= 2 and low[1] > low[0] + 5, low
# a Minecraft film: captions, big words, whip, shake, per-shot cuts, sounds
W = [('One', .03, .19, 0), ('green', .19, .4, 0), ('block,', .4, .6, 0), ('wins', 1.2, 1.5, 0), ('here.', 1.5, 1.9, 0)]; M = {'game': 'minecraft'}
assert v.span(M, {'kind': 'text', 'at': 'wins'}, W, 9) == (1.2, 3.2) and [round(x, 2) for x in v.span(M, {'kind': 'text', 'at': 'wins', 'until': 'here'}, W, 9)] == [1.2, 1.42]
assert v.span({'game': 'roblox'}, {'kind': 'text', 'at': 'wins'}, W, 9) == (1.14, 2.34)                             # other games as before
a, lead = v.mc_effect('pop'); b, early = v.mc_effect('whoosh'); assert lead == 0 and early == .22 and a.shape == (2, 4320) and b.shape == (2, 21600) and .03 < abs(a).max() < .037 and .06 < abs(b).max() < .13
F = np.zeros((v.T, v.W, 3), np.uint8); F[:, 500:580] = 255; g = lambda u, **s: v.grade(F.copy(), {'_mc': True, **s}, u, 2., None)
assert g(.03, whip='right')[100, 470].min() > 20 and (g(.1, whip='right') == F).all() and (g(1.98, _whip_next=True) != F).any() and (g(1., _whip_next=True) == F).all()        # a smear on both sides of the cut, no slide
assert (g(.1, shake=[.5]) != F).any() and (g(1.9, shake=[.5])[900] != F[900]).any(), 'closer for the whole shot'
if v.mc_sheet() is not None:
    C = v.mc_captions({**M, 'captions': {'keys': {'green': 'g'}}}, W, 3.)
    assert [round(x, 2) for c in C for x in c[:2]] == [0, 1.05, 1.05, 2.5]                                          # three words or a comma, held until the next, the last 0.6 s
    q = C[0][2]; assert q.shape[0] == 9 * 7 + 12 and ((q[..., :3] == v.MC_COL['g']).all(2) & (q[..., 3] > 250)).any()
    assert v.mc_words((('ab', (255, 255, 255)),), 7).shape[1] == v.mc_words((('AB', (255, 255, 255)),), 7).shape[1] == 13 * 7 + 12
with tempfile.TemporaryDirectory() as d:
    os.makedirs(d + '/scenes/a'); subprocess.run([v.FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'mandelbrot=s=270x480:r=30', '-f', 'lavfi', '-i', 'sine=f=300', '-t', '4', '-vf', 'scroll=h=0.02', '-pix_fmt', 'yuv420p', '-shortest', d + '/scenes/a/cam.mp4'], check=True)
    w = wave.open(d + '/voice.wav', 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes((np.sin(np.arange(3 * 16000) / 20) * 6000).astype('<i2').tobytes()); w.close()
    X = {**M, 'voice': 'voice.wav', 'cuts_late': 1, 'music': {'on': False}, 'facts': {}, 'lines': [{'say': 'Blue ones hurt a lot today.'}], 'shots': [{'at': 0, 'clip': 'a/cam'}, {'at': 'hurt', 'clip': 'a/cam', 'from': 1, 'whip': 'right'}, {'at': 'today', 'clip': 'a/cam', 'from': 2, 'shake': [.1]}], 'graphics': [{'kind': 'text', 'text': '0', 'at': 'lot'}], 'sounds': [{'at': 'lot', 'sound': 'pop'}]}
    json.dump(X, open(d + '/c.json', 'w')); v.whisper = lambda: None; P = v.load(d + '/c.json'); assert v.make(P, d + '/f.mp4') == 0
    lu, tp = v.measure(d + '/f.mp4'); assert -15.5 < lu < -12.5 and tp < -.5, (lu, tp)
    K = json.load(open(d + '/f_fx.json'))['skip']; assert [k[2] for k in K] == ['whip', 'cut', 'shake']
    O, _, sec = v.timing(P); A = v.shots(P, O, sec + .35)
    n = subprocess.run([v.FF.replace('ffmpeg', 'ffprobe'), '-v', 'error', '-select_streams', 'v', '-count_frames', '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', d + '/f.mp4'], capture_output=True, text=True).stdout.strip(' \n,')
    assert int(n) == round((sec + .35) * 30) + 1, 'one frame later than on the word'
with tempfile.TemporaryDirectory() as d:      # pictures keep their brightness through the RGB round trip
    subprocess.run([v.FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x6a8f4b:s=1080x1920:r=30', '-t', '0.2', '-pix_fmt', 'yuv420p', d + '/c.mp4'], check=True)
    g = lambda *a, **k: np.frombuffer(subprocess.run([v.FF, '-v', 'error', *a, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-'], capture_output=True, **k).stdout, np.uint8)[:1080 * 1920].astype(float)
    rgb = next(iter(v.frames(d + '/c.mp4', 0, 1, 30)))
    out = g('-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1080x1920', '-i', '-', '-vf', f'scale=out_color_matrix={v.matrix(d + "/c.mp4")}:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p', input=rgb.tobytes())
    assert abs(out.mean() - g('-i', d + '/c.mp4').mean()) < .4
# the first sentence was not heard at all: the words must still come one after the other, over the whole line
ws = 'These are five copies of me. Not even lava can hurt them.'.split(); R = v.align(ws, 6.3, 9.4, [('Not', .09, .42), ('even', .42, .86), ('lava', .86, 1.34), ('can', 1.34, 1.75), ('hurt', 1.75, 2.19), ('them.', 2.19, 3.08)], True)
assert all(p[2] <= q[1] + .001 for p, q in zip(R, R[1:])) and 7.6 < R[6][1] < 8.2, R
R = v.align(['Red', 'around', 'the', 'lock?'], 0, 2, [('Red', 0, .4), ('the', .9, 1.1), ('lock?', 1.1, 2)]); assert R[1][1:] == (.4, .9), R      # one word that was heard differently is filled in as before
print('voice_cut: all tests passed')
