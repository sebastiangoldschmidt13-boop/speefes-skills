"""Tests of asks.py: python test_asks.py (no voice, no graphics card needed)."""
import json, os, shutil, sys, tempfile, wave
import asks as A
import numpy as np, cv2
bad = []
def ok(what, q): print('ok  ' if q else 'FAIL', what); q or bad.append(what)
def tone(f, s, sr=24000):
    with wave.open(f, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.sin(np.arange(int(s * sr)) / 20) * 8000).astype(np.int16).tobytes())
def clip(f, s):
    v = cv2.VideoWriter(f, cv2.VideoWriter_fourcc(*'mp4v'), 30, (54, 96)); [v.write(np.full((96, 54, 3), i % 200, np.uint8)) for i in range(int(s * 30))]; v.release()
P = A.pool(); ok('ids are different', len({a['id'] for a in P}) == len(P)); ok('sentences are different', len({a['say'].lower() for a in P}) == len(P))
ok('at most twelve words', all(len(a['say'].split()) <= 12 for a in P)); ok('known buttons', all(set(a['do']) <= {'like', 'subscribe', 'follow', 'comment', 'share', 'save'} and 1 <= len(a['do']) <= 3 for a in P))
ok('nobody subscribes on TikTok', not [a for a in A.pool('tiktok') if 'subscri' in a['say'].lower()]); ok('nobody only follows on YouTube', not [a for a in A.pool('youtube') if 'follow' in a['say'].lower()])
ok('right on YouTube and on Instagram', all(('subscri' in a['say'].lower()) == ('follow' in a['say'].lower()) for a in A.pool('shorts'))); ok('no number and no part two', not [a for a in P if any(c.isdigit() for c in a['say']) or 'part two' in a['say'].lower()])
for place, about in (('shorts', 'minecraft'), ('tiktok', 'roblox'), ('tiktok', 'ai'), ('tiktok', 'obsidian')):
    used = []
    for _ in range(40): used.append(A.pick(place, about, used)['id'])
    n = len(A.pool(place, about)); ok(f'{place} {about}: all {n} lines come before one comes again', all(len(set(used[i:i + n])) == n for i in range(len(used) - n)))
d = tempfile.mkdtemp()
try:
    os.makedirs(d + '/voice'); os.makedirs(d + '/scenes/main'); os.makedirs(d + '/takes'); [tone(f'{d}/voice/{i:02}.wav', 2) for i in (1, 2)]; [tone(f'{d}/takes/{a["id"]}.wav', 2.4) for a in P]; clip(d + '/scenes/main/a.mp4', 5); clip(d + '/scenes/main/b.mp4', 1)
    cut = dict(game='roblox', scenes='scenes', voice='voice', lines=[dict(say='One.'), dict(say='Two?')], shots=[{'at': 0, 'clip': 'main/a', 'from': .1}, {'at': 'line 2', 'clip': 'main/b', 'from': 0}], graphics=[dict(kind='big', at=0)], captions=dict(keys={}), sounds=[]); A.keep(d + '/cut.json', cut)
    words = dict(key=[['01.wav', 1, 1], ['02.wav', 1, 1], 'One.', 'Two?'], lines=[[0, 2], [2.07, 4.07]], words=[['One.', 0, 1, 0], ['Two?', 2.1, 3, 1]], seconds=4.07); A.keep(d + '/words.json', words)
    a = A.add(d, d + '/takes', 'tiktok', 'roblox'); C = A.read(d + '/cut.json'); ok('one line, one shot, one graphic more', (len(C['lines']), len(C['shots']), len(C['graphics'])) == (3, 3, 2)); ok('its voice is there', os.path.exists(d + '/voice/03.wav')); ok('over the first picture', C['shots'][-1]['clip'] == 'main/a')
    b = A.add(d, d + '/takes', 'tiktok', 'roblox', [a]); C = A.read(d + '/cut.json'); ok('a second time changes it, not two', len(C['lines']) == 3 and b != a)
    W = dict(words, key=[['01.wav', 1, 1], ['02.wav', 1, 1], ['03.wav', 1, 1], 'One.', 'Two?', 'x'], lines=words['lines'] + [[4.1, 6]], words=words['words'] + [['x', 4.1, 5, 2]]); A.keep(d + '/words.json', W)
    ok('taken out', A.strip(d) == b); C = A.read(d + '/cut.json'); ok('the film is as it was', C == cut); ok('the word times too', A.read(d + '/words.json') == words); ok('its voice is gone', not os.path.exists(d + '/voice/03.wav')); ok('nothing to take out', A.strip(d) is None)
    [clip(f'{d}/scenes/main/{c}.mp4', x) for c, x in (('a', 1.1), ('b', 1.8), ('c', 2.7), ('e', 2))]; A.keep(d + '/cut.json', dict(cut, shots=[{'at': 0, 'clip': f'main/{c}', 'from': .1} for c in 'abce'])); A.add(d, d + '/takes', 'tiktok', 'roblox'); Z = [x for x in A.read(d + '/cut.json')['shots'] if x.get('ask')]
    ok('short clips: several pictures, none under 0.8 s', len(Z) >= 2 and [z['clip'] for z in Z] == ['main/a', 'main/b', 'main/c'][:len(Z)] and all(float(b['at'][6:]) - float(a['at'][6:]) > .75 for a, b in zip(Z, Z[1:]))); A.strip(d); A.add(d, d + '/takes', 'tiktok', 'roblox', first=['main/c', 'main/b']); ok('the presenter first', [x['clip'] for x in A.read(d + '/cut.json')['shots'] if x.get('ask')][:2] == ['main/c', 'main/b'][:2]); A.strip(d); ok('all of them go again', not [x for x in A.read(d + '/cut.json')['shots'] if x.get('ask')])
    A.keep(d + '/cut.json', dict(cut, shots=[dict(cut['shots'][0], grade='eq=gamma=1.4'), cut['shots'][1]])); clip(d + '/scenes/main/a.mp4', 5); A.add(d, d + '/takes', 'tiktok', 'roblox'); ok('as bright as the same clip in the film', [x.get('grade') for x in A.read(d + '/cut.json')['shots'] if x.get('ask') and x['clip'] == 'main/a'] == ['eq=gamma=1.4']); A.strip(d)
    [tone(f'{d}/voice/{i:02}.wav', 28.5) for i in (1, 2)]; ok('a long film stays without', A.add(d, d + '/takes', 'tiktok', 'ai') is None and len(A.read(d + '/cut.json')['lines']) == 2)
finally: shutil.rmtree(d, ignore_errors=True)
print(len(bad), 'FAIL'); sys.exit(bool(bad))
