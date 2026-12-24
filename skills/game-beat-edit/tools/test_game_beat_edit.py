"""Tests for the beat edit tools. No network, no game: songs and clips are made here. Run: python tools/test_game_beat_edit.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import contextlib, io, json, os, subprocess, sys, tempfile
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); sys.dont_write_bytecode = True
import beat_edit as E, clip_shots as C, edit_sound as S, song_map as M

if __name__ == '__main__':                                                       # the tools start worker processes, which load this file again
    n = 0


    def ok(c, w):
        global n; n += 1; print('ok  ' if c else 'FAIL', w)
        if not c: sys.exit(1)


    def cli(m, *a):
        o = io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o): c = m.main([str(x) for x in a])
        return c, o.getvalue()


    def song(bpm, drop, pat, bars=6):
        e = 30 / bpm; r = np.random.default_rng(1); N = int((drop + bars * 8 * e + 1) * M.SR); x = r.normal(0, .01, N); t = np.arange(int(.14 * M.SR)) / M.SR; k = np.sin(2 * np.pi * (50 * t + 2.4 * (1 - np.exp(-t / .03)))) * np.exp(-t / .07); h = np.diff(r.normal(0, 1, 660), prepend=0) * np.exp(-np.arange(660) / 200) * .25
        for q, y in [(q, h) for q in range(-int(drop / e), bars * 8, 2)] + [(b * 8 + p, k) for b in range(bars) for p in pat]:
            i = int((drop + q * e) * M.SR)
            if 0 <= i < N - len(y): x[i:i + len(y)] += y
        return x


    for bpm, drop, pat in ((128, 12.2, (0, 2, 4, 6)), (170, 9.0, (0, 3, 6)), (150, 9.7, (0, 2, 4, 6))):
        x = song(bpm, drop, pat); m = M.measure(x); K = {q % 8 for q, s in m['hits'] if q >= m['build'] * 8 and s > .45}; ok(m['bpm'] == bpm and abs(m['drop'] - drop) < .03, f'{bpm} BPM and the drop are found'); ok(K == set(pat), f'the kicks of the {bpm} song sit on {pat}')
        a = M.align(np.r_[np.zeros(int(1.7 * M.SR)), x], m); ok(a['fits'] and abs(a['start'] + m['build'] * 8 * m['eighth'] - 1.7 - drop) < .03, 'the song is laid on the drop')
    x = song(170, 9.0, (0, 3, 6)); m = M.measure(x, build=2, bars=2); ok(not M.align(song(155, 9.0, (0, 2, 4, 6)), m)['fits'], 'another version of the song is refused')
    T = tempfile.mkdtemp(); J = lambda *p: os.path.join(T, *p); os.makedirs(J('clips')); json.dump({'song': 'Me - Test', **m}, open(J('song.json'), 'w'))
    for f, a, b in (('one', 'testsrc2=s=960x540:r=30:d=4', 'gradients=s=960x540:r=30:d=4:c0=0x1040c0:c1=0xf08020:speed=.05'), ('two', 'gradients=s=960x540:r=30:d=4:c0=0x204020:c1=0x80f0a0:speed=.08', 'testsrc=s=960x540:r=30:d=4')): subprocess.run([E.FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', a, '-f', 'lavfi', '-i', b, '-filter_complex', '[0]format=yuv420p,setsar=1[a];[1]format=yuv420p,setsar=1[b];[a][b]concat=n=2:v=1', J('clips', f + '.mp4')], check=True)
    c, o = cli(C, J('clips')); s = json.load(open(J('clips', 'one.shots.json'))); ok(c == 0 and len(s['shots']) == 2 and abs(s['shots'][0]['b'] - 4) < .1, 'the cut inside a clip is found'); ok(os.path.exists(J('clips', 'one.jpg')) and s['size'] == [960, 540], 'a contact sheet is written'); ok(cli(C, J('clips'))[1].startswith('all clips'), 'finished clips are not read twice'); ok(cli(C, T)[0] == 2, 'a folder without videos is reported')
    M_ = np.zeros((60, 26, 156), bool); M_[30:, 8:12, 40:110:2] = True; ok(C.letters(M_)[0] in range(28, 38) and C.letters(M_)[1] == 60 and C.letters(np.random.default_rng(1).random((60, 26, 156)) > .9) is None, 'subtitles are found with their time, a busy picture is not')
    c, o = cli(E, 'draft', J('clips'), J('song.json'), J('plan.json')); ok(c == 0, 'a first plan is written'); c, o = cli(E, 'check', J('plan.json')); ok(c == 1 and 'author and licence' in o, 'a clip without author and licence is refused')
    json.dump([dict(file=k + '.mp4', author='Me', licence='own recording', page='') for k in ('one', 'two')], open(J('clips', 'clips.json'), 'w')); cli(E, 'draft', J('clips'), J('song.json'), J('plan.json')); P = json.load(open(J('plan.json'), encoding='utf-8')); c, o = cli(E, 'check', J('plan.json')); ok(c == 0, 'with the clip book the plan passes'); ok(sum(s['len'] for s in P['shots']) == 32, 'the plan fills the measured bars')


    def bad(w, f, files=True):
        Q = json.loads(json.dumps(P)); f(Q); json.dump(Q, open(J('bad.json'), 'w')); c, o = cli(E, 'check', J('bad.json')); ok(w in o, 'the check says: ' + w)


    i = next(i for i, s in enumerate(P['shots']) if s['clip'] != 'black')
    bad('no shot starts on the drop', lambda Q: Q.update(shots=[{**Q['shots'][0], 'len': 32}])); bad('is not one of', lambda Q: Q['shots'][i].update({'in': 'star'})); bad('no clip called', lambda Q: Q['shots'][i].update(clip='nine')); bad('the clip ends at', lambda Q: Q['shots'][i].update({'from': 1, 'to': 99})); bad('crosses a cut', lambda Q: Q['shots'][i].update({'clip': 'one', 'from': 3.5, 'to': 4.5})); bad('to must be later', lambda Q: Q['shots'][i].update({'from': 2, 'to': 1})); bad('leaves empty edges', lambda Q: Q['shots'][i].update(zoom=[.8, 1])); bad('eighths, the measured song has', lambda Q: Q['shots'].append(dict(Q['shots'][i]))); bad('times as fast', lambda Q: Q['shots'][-1].update({'clip': 'one', 'from': 0, 'to': 3.9, 'len': 1})); bad('no file', lambda Q: Q['clips'].update(one='gone.mp4')); bad('same moment', lambda Q: Q['shots'].__setitem__(-2, {**Q['shots'][i + 1], 'len': Q['shots'][-2]['len']}))
    import beat_3d as B, math
    ok(all(len(v) == 7 and max(v) < 32 for v in B.F.values()) and not B.missing('SEVEN|COPPER MOONS 2!') and B.missing('Größe') == ['Ö'], 'the block font knows its letters and names a missing one'); ok(B.cells('HI')[1] == 11, 'a word knows its width')
    K = [[0, 1], [.35, 1], [.53, .8], [.71, .8]]; a, b = B.orbit(0, K, 1.41), B.orbit(1.41, K, 1.41); fill = B.W / 2 + B.FAR; ok(abs(a[1] - fill) < .01 and abs(b[1] - fill) < .01 and abs(b[0] - len(B.turns(K, 1.41))) < .01, 'the box begins and ends with a full picture'); Y = B.flight(1.41, K, 60, 80); ok(abs(Y[0] + B.FAR) < 1e-6 and abs(Y[-1] - (80 - B.FAR)) < 1e-6 and all(y >= x for x, y in zip(Y, Y[1:])), 'the flight lands exactly in front of the next picture')
    sc = dict(len=8, scene=dict(type='box', clips=[{'clip': 'one', 'from': .5}])); bad('scene type must be', lambda Q: Q['shots'].__setitem__(i, {'len': Q['shots'][i]['len'], 'scene': dict(type='star', clips=[{'clip': 'one', 'from': .5}])})); bad('two 3D scenes in a row', lambda Q: Q['shots'].__setitem__(slice(-2, None), [sc, sc])); bad('the block font has no', lambda Q: Q['shots'][i].update(title={'text': 'GRÖSSE'})); bad('too short to read', lambda Q: Q['shots'][-1].update(len=1, title={'text': 'ONE|TWO|SIX'})); bad('ends before this scene does', lambda Q: Q['shots'].__setitem__(i, {'len': 8, 'scene': dict(type='box', clips=[{'clip': 'one', 'from': 7.9}])}))
    P['size'] = [270, 480]; P['fps'] = 30; P['fx'] = [dict(at='d+4', sound='boom'), dict(at='d-3', sound='nothing-like-this')]; json.dump(P, open(J('plan.json'), 'w')); L = E.Plan(J('plan.json')); ok(sum(len(L.span(k)) for k in range(len(L.S))) == L.n, 'every picture belongs to exactly one shot'); ok(abs(L.span([s['q'] for s in L.S].index(L.B))[0] / L.fps - L.B * L.e) <= 1 / L.fps, 'the drop starts on its picture')
    ok(all(len(E.Made.kicks(type('X', (), {'L': L}), c, c['q'] * L.e, L.span(q)[0] / L.fps)) == sum(c['q'] <= h[0] < c['q'] + c['len'] for h in L.song['hits']) for q, c in enumerate(L.S)), 'no 3D scene loses its first kick')
    k = max(range(len(L.S)), key=lambda k: L.S[k]['len'] if L.S[k]['clip'] != 'black' else 0); t, v = E.remap(L, k); ok(abs(v[0] - L.S[k]['from']) < 1e-6 and abs(v[-1] - L.S[k]['to']) < 1e-6 and (np.diff(v) >= 0).all(), 'the speed ramp covers exactly its piece'); h = L.B * L.e; ok(E.move(L, len(L.S) - 1, h)[2] >= 1 and L.pulse(h + .001, .08) > L.pulse(h + .15, .08), 'the picture pushes on the kick')
    D_ = E.Plan(J('plan.json')); n_ = next(k for k in range(len(D_.S)) if D_.S[k]['clip'] in D_.V); f_ = D_.V[D_.S[n_]['clip']]['file']; b_ = bytearray(open(f_, 'rb').read()); r_ = np.random.default_rng(3); E.Src(D_, n_)
    for i_ in range(200, len(b_) * 8 // 10, max(60, len(b_) // 300)): b_[i_:i_ + 40] = r_.bytes(40)
    open(J('hurt.mp4'), 'wb').write(b_); D_.V = {k: {**v, 'file': J('hurt.mp4')} for k, v in D_.V.items()}
    try: E.Src(D_, n_); ok(False, 'a damaged clip is refused')
    except ValueError as e_: ok('damaged near' in str(e_) or 'no pictures' in str(e_), 'a damaged clip is refused')
    v_ = np.zeros((200, 400, 3), np.uint8); v_[-9:] = 255; X_ = type('X', (), dict(H=200, W=400, l=0)); g_ = {**L.S[k], 'x': [.5, .5], 'zoom': [1.15, 1.15], 'in': 'cut'}; U_ = E.Plan(J('plan.json')); U_.P = {**U_.P, 'tilt': 0}; U_.HT, U_.HS = np.array([-9.]), np.array([0.]); w_ = []
    for y_, z_ in ((.5, 1.05), (.44, 1.15), (.44, 1)): U_.S[k] = {**g_, 'y': y_, 'zoom': [z_, z_]}; w_.append(int(E.warp(U_, v_, X_, k, (g_['q'] + g_['len'] * .6) * L.e)[-6:].max()))
    ok(w_[0] > 200 and w_[1] == 0 and w_[2] > 200, 'y looks higher and hides the lower edge, and never shows an empty one')
    ok(S.at('d+8', 16) == 24 and S.at('d-6', 16) == 10 and S.at(3, 16) == 3, 'sounds can be placed from the drop')
    c, o = cli(E, 'make', J('plan.json'), J('out')); ok(c == 0 and os.path.getsize(J('out', 'sheet.jpg')) > 3000, 'the preview is drawn'); ok(cli(E, 'make', J('plan.json'), os.path.join(E.PACK, 'game-beat-edit', 'x'))[0] == 2, 'a work folder inside the skills is refused')
    import soundfile; soundfile.write(J('song.wav'), x * .7, M.SR); c, o = cli(E, 'make', J('plan.json'), J('out'), '--go', '--jobs', '4', '--song', J('song.wav')); ok(os.path.exists(J('out', 'final.mp4')) and 'song from' in o, 'film, effects and song become one file'); ok('NOT FOUND' in o and 'nothing-like-this' in o, 'an unknown sound is named'); d = open(J('out', 'description.txt'), encoding='utf-8').read(); ok('own recording' in d and 'Test' in d, 'the description names clips and song')
    y, _ = M.load(J('out', 'final.mp4')); q = M.band(y, 35, 120); a = int((h - .5) / M.DT); z = q[a:a + int(1 / M.DT)]; ok(abs(h - .5 + np.argmax(z > .5 * z.max()) * M.DT - h) < .04, 'the first kick is heard on the drop picture')
    c, o = cli(E, 'make', J('plan.json'), J('out'), '--go', '--jobs', '4'); ok('render 0 of' in o and 'move the song until the drop falls on' in o, 'nothing is rendered twice, and without a song the tool says where the drop is')
    # ---- the own track, other names, 4K
    import hashlib, own_track as O; sha = lambda f: hashlib.sha256(open(f, 'rb').read()).hexdigest(); _, D = S.kit()
    g = dict(song='Somebody - A Known Song', bpm=160, eighth=.1875, build=1, bars=6, hits=[[2, .16], [4, .16]] + [[8 + 8 * b + p, 1. if p == 0 else .7] for b in range(6) for p in (0, 3, 5)], bass=[.1] + [1.] * 6); W = {}
    for k in O.STYLES:
        y, G_, _ = O.track(g, k); W[k] = y; ok(abs(y.shape[1] / D.SR - 10.5) < 1e-3 and abs(D.loudness(y) + 14) < .5 and O.peak(D, y) < -1, f'the {k} track has the length of the film, -14 LUFS and a peak under -1 dBTP'); part_, n_ = O.compose(O.Map(g, k), D); z = np.abs(part_['kick']).max(0); w_ = [np.flatnonzero(z[int(q * .1875 * D.SR) - 900:int(q * .1875 * D.SR) + 2400] > .1 * z.max())[0] - 900 for q, _ in G_.kicks]
        ok(len(w_) == 18 and max(abs(v) for v in w_) / D.SR < 1 / 60, f'every {k} kick starts within one picture of its hit'); q = int(8 * .1875 * D.SR); ok(np.abs(y[:, q - int(.3 * D.SR):q - 200]).max() < 1e-3 < np.abs(y[:, q:q + 4800]).max(), 'it is silent before the drop'); ok(np.abs(y[:, 0] - y[:, -1]).max() < .35, 'the end runs into the start')
    e_ = 40 * 2 ** np.arange(0, 8.2, 1 / 3); third = lambda x: np.array([10 * np.log10(p_[(q_ >= l) & (q_ < h)].mean()) for p_, q_ in [(np.abs(np.fft.rfft(x.mean(0))) ** 2, np.fft.rfftfreq(x.shape[1], 1 / D.SR))] for l, h in zip(e_, e_[1:])])
    ok(np.abs(third(W['hardtekk']) - third(W['phonk'])).mean() > 2 and abs(np.corrcoef(W['hardtekk'].mean(0), W['phonk'].mean(0))[0, 1]) < .3, 'the styles are different music: other sound, other notes'); ok(np.array_equal(W['phonk'], O.track({**g, 'song': 'Other - Name'}, 'phonk')[0]), 'the name of the measured song changes nothing'); ok(not np.array_equal(W['phonk'], O.track(g, 'phonk', 1)[0]), 'another take is another track')
    json.dump({k: v for k, v in g.items() if k != 'bars'}, open(J('g.json'), 'w')); ok(cli(O, J('g.json'), J('g.wav'))[0] == 1 and cli(O, J('none.json'), J('g.wav'))[0] == 2 and cli(O, J('song.json'), J('song.wav'))[0] == 1, 'a map without bars, a missing map and a name that would replace the map are refused')
    for i_ in 'ab': subprocess.run([sys.executable, os.path.join(H, 'own_track.py'), J('song.json'), J(i_ + '.wav'), '--style', 'hardtekk', '--title', 'Me - Own Thing', '--plan', J('plan.json')], check=True, capture_output=True)
    ok(sha(J('a.wav')) == sha(J('b.wav')), 'the same map gives the same file'); V = E.Plan(J('plan.own.json')); ok(E.names(V)[-1] == 'Music: Me - Own Thing' and not any('Test' in v for v in E.names(V)) and E.names(L)[-1] == 'Song: Me - Test', 'the end credit names the own track and no longer the song')
    old = {k: sha(J('out', k)) for k in ('final.mp4', 'picture.mp4', 'fx.wav', 'description.txt')}; c, o = cli(E, 'make', J('plan.own.json'), J('out'), '--go', '--jobs', '4', '--name', 'own'); d = open(J('out', 'description_own.txt'), encoding='utf-8').read(); ok('own track from the first picture' in o and 'Me - Own Thing' in d and 'Me - Test' not in d, 'the plan lays its own track and names it in the description'); ok(all(sha(J('out', k)) == v for k, v in old.items()), 'with --name the first film stays as it was')
    y, r_ = M.load(J('out', 'final_own.mp4')), subprocess.run([E.FF, '-hide_banner', '-i', J('out', 'final_own.mp4'), '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr; I = [float(v.split('I:')[1].split('LUFS')[0]) for v in r_.splitlines() if 'I:' in v][-1]; I2 = max(float(v.split('Peak:')[1].split('dBFS')[0]) for v in r_.splitlines() if 'Peak:' in v); ok(abs(I + 14) < .6 and I2 <= -1, 'the finished film is at -14 LUFS with a true peak under -1 dBTP')
    c, o = cli(S, 'mux', J('plan.own.json'), '--film', J('out', 'picture_own.mp4'), '--fx', J('out', 'fx_own.wav'), '--track', J('a.wav'), '--out', J('mux.mp4')); ok(c == 0 and os.path.exists(J('mux.mp4')), 'a track can be laid under a finished picture'); ok(cli(S, 'mux', J('plan.own.json'), '--film', J('mux.mp4'), '--fx', J('out', 'fx_own.wav'), '--track', J('a.wav'), '--out', J('mux.mp4'))[0] != 0, 'and never over its own source')
    json.dump({**json.load(open(J('b.json'), encoding='utf-8')), 'bpm': 99}, open(J('b.json'), 'w')); c, o = cli(E, 'check', J('plan.own.json')); ok(c == 1 and 'another song map' in o, 'a track of another map is refused')
    for z_ in (None, '4k'):                                                     # the colour split on a hit must not bring the opposite edge in
        V_ = E.Plan(J('plan.json'), size=z_); f_ = np.zeros((V_.h, V_.w, 3), np.uint8); f_[:, :V_.w // 2] = (40, 60, 200); f_[:, V_.w // 2:] = (200, 60, 40); o_ = E.grade(V_, f_, 0, V_.B * V_.e + .001); j_ = V_.w // 5; q_ = V_.vig; r_ = o_ / q_
        ok(V_.pulse(V_.B * V_.e + .001, .10) > .9 and np.abs(r_[:, 0] - r_[:, j_]).max() < .1 and np.abs(r_[:, -1] - r_[:, -1 - j_]).max() < .1, f'no foreign colour at the picture edge on a hit ({z_ or "plan size"})')
    V = E.Plan(J('plan.json'), size='4k'); ok((V.w, V.h) == (2160, 3840) and (E.Plan(J('plan.json')).w, E.Plan(J('plan.json')).h) == (270, 480), '4K is an option and the plan keeps its own size'); k_ = min((k for k in range(len(V.S)) if V.S[k]['clip'] != 'black'), key=lambda k: V.S[k]['len']); c = E.part((J('plan.json'), k_, J('k.mp4'), E.FF, '4k')); r_ = subprocess.run([E.FF, '-hide_banner', '-i', J('k.mp4')], capture_output=True, text=True).stderr
    ok(c == len(V.span(k_)) and '2160x3840' in r_ and '(High)' in r_ and 'yuv420p(tv, bt709' in r_ and 'unknown' not in r_, 'a 4K shot is 2160x3840, High, yuv420p, bt709')
    for T_ in (1.41, 1.6, .95): A_, Z_ = B.slabs(0, K, T_), B.slabs(T_, K, T_); ok(max(map(abs, A_[0])) < .02 and all(abs(abs(v) - len(B.turns(K, T_))) < .02 for v in Z_[0]) and A_[1] < 1e-6 and Z_[1] < 1e-6, f'the slabs of a {T_} s twist begin and end as one flat picture')
    import cv2
    good_ = cv2.imencode('.png', np.random.default_rng(1).integers(0, 255, (90, 50, 3), np.uint8))[1].tobytes(); hurt_ = bytearray(good_); hurt_[len(good_) // 2] ^= 8; turn_ = []
    for name_, b_ in (('g', good_), ('h', bytes(hurt_)), ('s', good_[:len(good_) // 2]), ('e', b'')): open(J(name_ + '.png'), 'wb').write(b_)
    ok(B.whole(J('g.png')) and not any(B.whole(J(k_)) for k_ in ('h.png', 's.png', 'e.png', 'none.png')), 'a damaged, cut or missing 3D picture is noticed')
    def fake_(cmd, **k_):
        todo_ = json.load(open(cmd[-2], encoding='utf-8'))['frames']; turn_.append(todo_)
        for i_ in todo_: open(os.path.join(cmd[-1], f'{i_:05}.png'), 'wb').write(bytes(hurt_) if i_ == 2 and len(turn_) < 2 or i_ == bad_ else good_)
        return type('R', (), dict(returncode=0, stdout=said_, stderr=''))()
    said_ = ''; old_, find_ = B.subprocess.run, B.blender; B.subprocess.run, B.blender, bad_ = fake_, lambda e: 'blender', None
    try:
        B.render(dict(frames=[1, 2, 3]), J('fake')); ok(turn_ == [[1, 2, 3], [2]], 'only the damaged picture is made again'); bad_ = 3
        try: B.render(dict(frames=[1, 2, 3]), J('fake')); ok(False, 'x')
        except ValueError as e_: ok('1 pictures missing' in str(e_), 'a picture that stays damaged stops with a clear message')
        import contextlib, io; bad_, w_ = None, []
        for said_ in ('Shadow buffer full, may result in missing shadows', ''):
            with contextlib.redirect_stdout(io.StringIO()) as c_: B.render(dict(frames=[1]), J('fake'))
            w_.append(c_.getvalue())
        ok(w_[0].startswith('WARN') and 'shadow memory full' in w_[0] and 'WARN' not in w_[1], 'a full shadow memory in Blender is reported')
    finally: B.subprocess.run, B.blender = old_, find_
    if B.found():
        for kind_ in ('box', 'twist'):
            j = max(k for k in range(1, len(L.S) - 1) if L.S[k]['len'] >= 2 and L.S[k]['clip'] != 'black' and L.S[k - 1]['clip'] != 'black'); P['shots'][j] = {'len': P['shots'][j]['len'], 'scene': dict(type=kind_, clips=[{'clip': 'one', 'from': .5}, {'clip': 'two', 'from': .5}])}; P['shots'][j + 1]['in'] = 'cut'; P['shots'][0]['title'] = {'text': 'GO'}; json.dump(P, open(J('plan.json'), 'w')); L = E.Plan(J('plan.json')); R = L.span(j); G = dict(E.shot(L, j, [R[0], R[len(R) // 2], R[-1]])); q = dict(E.shot(L, j - 1, [R[0] - 1]))[R[0] - 1]; z = dict(E.shot(L, j + 1, [R[-1] + 1]))[R[-1] + 1]; far = lambda x, y: abs(x.astype(int) - y).mean()
            ok(far(G[R[0]], q) < far(G[R[len(R) // 2]], q) * .6, f'the {kind_} scene starts on the picture before it'); ok(far(G[R[-1]], z) < far(G[R[len(R) // 2]], z) * .7, 'and ends on the picture after it'); w = L.span(0); w = w[len(w) // 2]; A = dict(E.shot(L, 0, [w]))[w]; L.S[0].pop('title'); ok(far(A, dict(E.shot(L, 0, [w]))[w]) > 1, 'the block word is in the picture')
    else: print('skip Blender is not installed: 3D pictures not tested')
    print(n, 'checks passed')
