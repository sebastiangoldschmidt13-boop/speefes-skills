"""Tests for script_check.py. Run: python tools/test_script_check.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import copy, json, os, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import script_check as m
E = lambda f: json.load(open(os.path.join(H, '..', 'examples', f), encoding='utf-8')); n = 0
def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)
g = E('script.good.json'); r = m.check(g); [print(x) for x in r]; ok(not r, 'good script is clean')
b = m.check(E('script.bad.json')); has = lambda s, lv='FAIL': any(x[0] == lv and s in x[2] for x in b)
for s in ('at 3 a second', 'but the shot before ends', 'the video is', 'transition kind', 'no picture', 'open question', 'payoff: true', 'music source', 'words_from', 'flashes'): ok(has(s), 'bad script fails on: '+s)
for s in ('safe area', 'no words in the first frame', 'Change the picture before 3 s', 'no ask', 'missing send_reason', 'sit on beat', 'no sound effect'): ok(has(s, 'WARN'), 'bad script warns on: '+s)
k = copy.deepcopy(g); k['audio']['commercial'] = True; ok(any('non-commercial' in x[2] for x in m.check(k)), 'library music in a commercial post fails')
k = copy.deepcopy(g); k['audio']['music'] = {'source': 'owner_licensed'}; ok(any('licence named' in x[2] for x in m.check(k)), 'licensed track without a licence fails')
ok(m.bars(122, 30, 1)[1] == 2.459 and len(m.bars(122, 30, 1)) == 15, 'bar times match the measured film')
with tempfile.TemporaryDirectory() as t:
    p = os.path.join(t, 'a.json'); ok(m.main(['new', p, '--title', 'x', '--bpm', '120']) == 0 and m.main(['check', p]) == 1, 'an empty skeleton is not accepted'); ok(m.main(['new', p, '--title', 'x']) == 2, 'never overwrites a script')
ok('LET GO' in m.table(g), 'table prints the words'); ok(m.main(['check', 'missing.json']) == 2, 'missing file is exit code 2'); print(n, 'checks passed')
