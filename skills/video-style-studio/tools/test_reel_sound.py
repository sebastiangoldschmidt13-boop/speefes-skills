"""Tests for reel_sound.py: cues, every sound in every voice, music, mix and levels. Run: python tools/test_reel_sound.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, sys, tempfile
import numpy as np
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import reel_sound as m
n = 0


def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)


P = {'bpm': 120, 'shots': [{'start': 0, 'end': 2, 'kind': 'deck', 'text': 'SIDE'}, {'start': 2, 'end': 4, 'kind': 'phone', 'text': 'one'}, {'start': 4, 'end': 7, 'kind': 'ring', 'words': ['ALL', 'NIGHT']}]}
C = m.cues(P, 'synthwave-lyric-edit'); T = [e['t'] for e in C['events']]; ok(C['voice'] == 'neon' and C['seconds'] == 7, 'style gives the voice, the plan gives the length'); ok(all(any(abs(t - c) < .02 for t in T) for c in (2, 4)), 'every cut has a sound'); ok(T == sorted(T) and max(T) < 7, 'cues are in order and inside the film')
ok(sum(e['sound'] == 'key' for e in C['events']) >= 7, 'typed words tick'); ok(json.dumps(m.cues(P, 'neon')['events']) == json.dumps(C['events']), 'a voice name works as style')
F = {'seconds': 6, 'loop': True, 'camera': [{'t': 0}, {'t': 1, 'move': 'whip'}, {'t': 3, 'stop': True}, {'t': 6}], 'words': [{'text': 'dig', 'start': 1.2}], 'players': [{'keys': [{'t': 0, 'pose': 'walk', 'at': [0, 0, 0]}, {'t': 2, 'pose': 'mine', 'at': [0, 0, 0]}, {'t': 4, 'pose': 'idle', 'at': [0, 0, 0]}]}]}
B = m.cues(F, 'block-world-song-film'); s = {e['sound'] for e in B['events']}; ok({'whoosh', 'boom', 'place', 'step', 'dig'} <= s and B['loop'], 'a Minecraft film gets whips, words, footsteps and digging')
G = {'seconds': 5, 'sets': [{'name': 'yard', 'blocks': [['fill', -3, -1, -3, 3, -1, 3, 'oak_planks'], ['set', 0, 0, -1, 'stone'], ['set', 2, 0, 0, 'nether_portal[axis=x]']]}], 'camera': [{'t': 0, 'pos': [0, 2, 5], 'look': [0, 0, 0]}, {'t': 5, 'pos': [0, 2, 5], 'look': [0, 0, 0]}], 'players': [{'name': 'me', 'keys': [{'t': 0, 'pose': 'walk', 'at': [0, 0, 3], 'yaw': 180}, {'t': 1.5, 'pose': 'mine', 'at': [0, 0, 1], 'yaw': 180}, {'t': 4, 'at': [0, 0, 1], 'yaw': 180}]}], 'mining': [{'block': [0, 0, -1], 'by': 'me', 'start': 1.6, 'end': 3.8, 'drop': 'item/flint'}], 'animals': [{'kind': 'pig', 'keys': [{'t': 0, 'at': [2, 0, 2]}]}]}
g = m.cues(G, 'block-world-song-film')['events']; name = lambda s_: [e['game'] for e in g if e['sound'] == s_]; hit = m.block_tool().LIFE.digs(G)[0]['hits']
ok(set(name('step')) == {'block.wood.step'}, 'steps sound like the block under the feet'); ok([e['t'] for e in g if e['sound'] == 'dig'] == [round(t, 3) for t in hit] and name('dig')[-1] == 'block.stone.break', 'each stroke of the arm has one sound and the last one breaks the block'); ok('entity.item.pickup' in name('pop') and name('cry') and 'block.portal.ambient' in name('ambience'), 'drops, animals and portals are heard')
root = os.path.join(H, '..', '..')
for st in m.STYLE:
    p = os.path.join(root, st, 'examples', 'plan.good.json')
    if not os.path.exists(p): continue
    q = json.load(open(p, encoding='utf-8')); q.setdefault('seconds', 9) if not q.get('shots') else 0; c = m.cues(q, st); ok(c['seconds'] > 3 and (len(c['events']) > 5 or not q.get('shots')), f"{st}: its example gets {len(c['events'])} sounds")
q = json.load(open(os.path.join(root, 'pixel-lyric-video', 'examples', 'cards.good.json'), encoding='utf-8')); q['seconds'] = 30; c = m.cues(q, 'pixel-lyric-video'); beat = 60 / q['bpm']
ok(len(c['events']) >= len(q['cards']) and all(abs((e['t'] / beat) - round(e['t'] / beat)) < .01 for e in c['events'] if e['sound'] in ('stamp', 'pop')), 'pixel word cards get their sound on the beat')
ok(c['end_hit'] >= 26.8, 'a long film without shots has no silent hole before the end')
for bad in (lambda: m.cues(P, 'nothing'), lambda: m.cues({}, 'neon')):
    try: bad(); r = False
    except ValueError: r = True
    ok(r, 'a wrong style or an empty plan is refused')
S = [{'start': 1.4 * i} for i in range(6)]; b = m.fit_bpm(S, 100); ok(max(abs(1.4 * i * b / 60 - round(1.4 * i * b / 60)) for i in range(6)) < .05, 'without a tempo the cuts land on beats')
ok(all(v['job'] and len(v['chords']) == 4 for v in m.VOICES.values()) and set(m.STYLE.values()) <= set(m.VOICES), 'every voice is briefed'); ok(len({json.dumps([v['chords'], v['low'], v['bed'], v['drums']]) for v in m.VOICES.values()}) == len(m.VOICES), 'no two voices share a band and chords')
try: D = m.load_dsp()
except OSError as e: print('SKIP the tones:', e); print(n, 'checks passed'); sys.exit(0)
names = sorted(set(m.LOUD) - {'cry', 'ambience'}); used = {x[0] for v in m.KIND.values() for x in v} | set(m.BEHIND.values()) | s; ok(used <= set(names), 'every sound a cue can ask for has a level'); bad = []
for v in m.VOICES:
    for k in names:
        x = m.fx(k, v, 1); a = np.abs(x).max()
        if not np.isfinite(x).all() or a < .05 or np.abs(x[..., -24:]).max() > .06 * a: bad.append((v, k))
ok(not bad, f'{len(names)} sounds in {len(m.VOICES)} voices: finite, audible, none cut off {bad[:4]}'); a, b = m.fx('key', 'neon', 0), m.fx('key', 'neon', 1); k = min(a.shape[-1], b.shape[-1]); ok(np.abs(a[..., :k] - b[..., :k]).max() > .05, 'repeated keys are not the same file'); ok(np.array_equal(m.fx('boom', 'warm', 2), m.fx('boom', 'warm', 2)), 'the same cue gives the same sound')
for st in ('pixel-lyric-video', 'storyboard-breakdown', 'red-collage-reel'): c = m.cues(dict(seconds=12), st); x = m.music(c); q = m.D.SR; db = lambda z: 20 * np.log10(np.sqrt((z ** 2).mean()) + 1e-9); ok(db(x[:, int(10.2 * q):int(10.8 * q)]) > db(x[:, int(4 * q):int(8 * q)]) - 26, f'{st}: the last chord still rings under the last picture')
w = tempfile.mkdtemp(); M = m.music(C); E = m.effects(C); X = m.mix(M, E, C); ok(M.shape == E.shape == X.shape == (2, 7 * m.D.SR), 'all parts have the length of the film')
for f, x in (('music.wav', M), ('sfx.wav', E), ('mix.wav', X)): m.write(os.path.join(w, f), x)
R = m.check(C, w); ok(not [r for r in R if r[0] == 'FAIL'], 'the mix passes the level check'); Q = dict(C, seconds=9); ok(any(r[0] == 'FAIL' for r in m.check(Q, w)), 'a wrong length is a FAIL')
os.makedirs(os.path.join(w, 'v')); y = np.sin(np.arange(m.D.SR) * .03) * (.5 + .5 * np.sin(np.arange(m.D.SR) * .0004)) * .4; [m.write(os.path.join(w, 'v', f'{i:02}.wav'), np.stack([y, y])) for i in (1, 2)]; v = m.speech(os.path.join(w, 'v'), M.shape[1]); g = m.under(v); ok(v.shape == M.shape and g[int(.7 * m.D.SR)] < .4 and g[int(6 * m.D.SR)] > .9, 'music goes down under a voice and comes back'); Y = m.mix(M, E, C, v); ok(abs(m.D.loudness(Y) + 14) < 1 and m.true_peak(Y) <= -1, 'the mix with a voice keeps level and peak')
hit = np.abs(E[:, int(1.9 * m.D.SR):int(2.1 * m.D.SR)]).max(); ok(hit > .03, 'the effect is there at the cut'); ok(m.main(['make', 'missing.json', w]) == 2, 'missing file is exit code 2'); print(n, 'checks passed')
