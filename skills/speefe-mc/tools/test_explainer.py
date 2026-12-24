"""Tests for explainer.py: script rules, timing, plan, blocked views and captions. Run: python tools/test_explainer.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import copy, json, os, sys, tempfile
import numpy as np
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import explainer as m
n = 0; E = lambda f: m.load(os.path.join(H, '..', 'examples', f))


def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)


def tone(p, parts, sr=16000):
    x = np.concatenate([np.sin(np.arange(int(d * sr)) * .09) * .4 * (k > 0) for d, k in parts]); w = m.wave.open(p, 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((x * 32767).astype('<i2').tobytes()); w.close()


g = E('short.good.json'); r = m.check(g); ok(not [x for x in r if x[0] == 'FAIL' or 'no skin' not in x[2]], 'the good script is clean (no skin is only a note)'); b = m.check(E('short.bad.json'))
for s in ('which game version', 'needs claim and source', 'not proved in the game', 'has no words', 'is not in the list', 'Give it a fact', 'split it', 'is not said', 'nobody can hear', 'outside the game font', 'shot size must be', 'move must be one of', 'has no picture', 'same view as the line', 'like the line before', 'over 10 words', 'is not used by any line'): ok(any(s in x[2] for x in b), 'bad script is caught: ' + s)
ok(m.check({})[0][0] == 'FAIL', 'an empty script is a FAIL')
S, sp, end = m.spans(g); ok(all(abs(a[1] - b[0]) < 1e-6 for a, b in zip(sp, sp[1:])) and sp[-1][1] == end, 'the picture has no holes')
d = tempfile.mkdtemp(); T = [.5, .9, .7]; Q = {'lines': [{'say': 'one two'}, {'say': 'three four five six'}, {'say': 'seven eight nine'}], '_dir': d}; os.makedirs(os.path.join(d, 'v')); [tone(os.path.join(d, 'v', f'{i + 1:02}.wav'), [(t, 1)]) for i, t in enumerate(T)]
S = m.timing({**Q, 'voice': 'v'})[0]; ok(np.allclose([b - a for a, b in S], T, atol=.01), 'one WAV per line gives exact times')
tone(os.path.join(d, 'all.wav'), [(.5, 1), (.3, 0), (.4, 1), (.08, 0), (.42, 1), (.3, 0), (.7, 1)]); S = m.timing({**Q, 'voice': 'all.wav'})[0]; ok(abs(S[1][0] - .8) < .05 and abs(S[2][0] - 2.0) < .05, 'one WAV is cut at the pauses between lines, not at a breath')
tone(os.path.join(d, 'flat.wav'), [(2, 1)])
try: m.timing({**Q, 'voice': 'flat.wav'}); bad = False
except ValueError: bad = True
ok(bad, 'a voice without pauses is refused')
F = m.film(g); bf, D = m.film_tool(); ok(F['seconds'] == end and not [x for x in bf.check(F) if x[0] == 'FAIL'], 'the film plan is valid for block_film.py'); K = F['camera']; ok(all(x['t'] < y['t'] for x, y in zip(K, K[1:])) and sum(k.get('move') == 'still' for k in K) == len(m.cuts(g, sp)) - 1, 'one hard cut between two views, times go up')
ok(all(k['keys'][-1]['t'] >= end - .05 for k in F['players']), 'every player acts to the end'); e = copy.deepcopy(g); e['lines'][4]['shot']['side'] = 80; ok(any('between the camera and the subject' in x[2] for x in m.check(e)), 'a wall in front of the lens is reported')
G = m.groups(g); ok(all(a[0] < a[1] <= b[0] + 1e-6 for a, b in zip(G, G[1:])) and max(len(x[2]) for x in G) <= 3, 'captions follow each other, at most three words'); ok(any('Silk Touch' in ' '.join(x[2]) for x in G), 'a key phrase is not split'); ok(' '.join(w for x in G for w in x[2]) == ' '.join(l['say'] for l in g['lines']), 'every word is shown once')
try: m.game(None); jar = True
except OSError as x: jar = False; print('SKIP the letters:', x)
if jar:
    c = m.cards(g); z = np.full((640, 360, 3), 90, np.uint8); t = (c[0][0] + .5); a = m.paint(g, z.copy(), t, G, c); ok((a != 90).any(2)[int(640 * .5):].any() and (a != 90).any(2)[:200].any(), 'caption and card are drawn'); ok(not (a != 90).any(2)[:, :8].any() and not (a != 90).any(2)[:, -8:].any(), 'nothing touches the sides')
    W = max(sum(m.lettering(w, 9).shape[1] for w in x[2]) + 36 * (len(x[2]) - 1) for x in G); ok(W < 1080, 'captions fit without getting much smaller'); ok(m.lettering('Grüße', 6).max() > 0, 'other letters use a system font')
ok(m.main(['check', 'missing.json']) == 2, 'missing file is exit code 2'); ok(m.main(['check', os.path.join(H, '..', 'examples', 'short.bad.json')]) == 1, 'a FAIL is exit code 1'); print(n, 'checks passed')
