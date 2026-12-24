"""Effects for a beat edit, and the owner's song laid on the drop. beat_edit.py make --go calls this.

  edit_sound.py list WORD        sounds of the installed Minecraft with that word in the name, for "mc:NAME" in the plan
  edit_sound.py made             names of the sounds made in code
  edit_sound.py mux plan.json --film FILM --fx FX.wav --track TRACK.wav --out OUT    an own track of own_track.py and the effects under a finished picture

Made by itself: air that peaks on every moving cut, a click on every hard kick, a riser that stops two eighths before the drop,
a deep hit on the drop and on lonely heavy kicks. The low end stays free for the song.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, json, os, re, shutil, subprocess, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); PACK = os.path.dirname(os.path.dirname(HERE)); sys.dont_write_bytecode = True; sys.path[:0] = [HERE, os.path.join(PACK, 'video-style-studio', 'tools')]
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'
MADE = ('whoosh', 'cut', 'pass', 'boom', 'riser', 'swell', 'tick', 'click', 'pop', 'clink', 'shutter', 'motor', 'buzz', 'stamp', 'grain', 'beat', 'chime', 'step', 'dig', 'place')


def kit():
    import reel_sound as R
    R.load_dsp(); return R, R.D


def at(v, B):
    """12 is the twelfth eighth note, "d+8" is eight after the drop, "d-6" six before."""
    if isinstance(v, str):
        m = re.fullmatch(r'd\s*([+-]\s*[\d.]+)?', v.strip())
        if not m: raise ValueError(f'fx: at "{v}" is neither a number nor d+N')
        return B + float((m[1] or '0').replace(' ', ''))
    return float(v)


def effects(L, out):
    R, D = kit(); SR = D.SR; T = lambda q: q * L.e; B = L.B; n = round(L.sec * SR); o = np.zeros((2, n + 3 * SR)); miss = []; real = 0
    def put(x, t, g, p=0):
        x = np.asarray(x); x = D.norm(D.stereo(x) if x.ndim == 1 else x); a = (p + 1) * np.pi / 4; k = round(t * SR)
        if k < 0: x = x[:, -k:]; k = 0
        if k < n: D.place(o, x * np.array([[np.cos(a)], [np.sin(a)]]) * 1.41 * g, k / SR)
    for i, f in enumerate(L.P.get('fx') or []):
        s = f['sound']; q = at(f['at'], B); ln = f.get('len'); g = f.get('gain', .6)
        if s.startswith('mc:'):
            x = R.game_sound(s[3:], f.get('take', i), f.get('take', i), ln)
            if x is None: miss.append(s); continue
            real += 1; put(D.fade(x, .001, min(.3, (ln or 1) * .4)), T(q), g * .42, f.get('pan', 0))
        elif s in MADE: put(R.fx(s, 'crisp', f.get('take', i), ln), T(q), g * .4, f.get('pan', 0))
        else: miss.append(s)
    if L.P.get('auto_fx', True):
        for i, c in enumerate(L.S):
            k = c['in']; t = T(c['q']); p = {'whipL': -.5, 'whipR': .5}.get(k, 0)
            if i and k in ('whipL', 'whipR', 'spin', 'zoom', 'blocks'): x = R.fx('whoosh', 'crisp', i, .30 if c['len'] < 4 else .42); put(x, t - .55 * x.shape[1] / SR, .13 if c['q'] < B else .16, p)
            if c.get('scene') or c.get('title'):
                K = [q - c['q'] for q, s in L.song['hits'] if c['q'] <= q < c['q'] + c['len'] and s > .3]; words = (c.get('title') or c.get('scene'))
                if c.get('title'): [put(D.filt(R.fx('stamp', 'grit', i + j), 'hp', 90), T(c['q'] + q) + (.06 if not j else 0), .26) for j, q in enumerate((K or [0])[:len(words['text'].split('|'))])]
                elif words['type'] in ('box', 'twist'): [put(R.fx('whoosh', 'crisp', i + j, .34), T(c['q'] + q) - .06, .22, .5 * (-1) ** j) for j, q in enumerate(K)]
                else: put(R.fx('swell', 'crisp', i, T(c['len'])), t, .14); [put(R.fx('dig', 'block', i + j), t + .015 * j, .09, -.8 + .2 * j) for j in range(9)]; [put(R.fx('pass', 'crisp', i + j, .5), T(c['q'] + q) + .1, .20, .6 * (-1) ** j) for j, q in enumerate(K[1:])]
            if k == 'blocks': [put(R.fx('place', 'block', j), t - .12 + j * .02, .06, -.6 + .24 * j) for j in range(6)]
            if k == 'glitch': put(R.fx('buzz', 'grit', i)[..., :int(.13 * SR)], t, .10)
        if B >= 16: x = R.fx('riser', 'crisp', 1, T(min(14, B - 2))); put(x, T(B - 2) - x.shape[-1] / SR, .20)
        H = {int(q): s for q, s in L.song['hits']}
        for q in range(B, L.end, 8):
            alone = sum(H.get(q + j, 0) > .6 for j in range(1, 7)) == 0 and H.get(q, 0) > .6
            if q == B or alone: put(D.filt(R.fx('boom', 'neon', q), 'hp', 45), T(q), .55 if q == B else .3)
        for q, s in H.items():
            if q >= B and s > .45: put(D.filt(R.fx('cut', 'crisp', q), 'hp', 170), T(q), .10 * min(1, s))
    o = o[:, :n]; o[:, -int(.03 * SR):] *= np.linspace(1, 0, int(.03 * SR)); pk = np.abs(o).max()
    if pk > 0: o = np.tanh(o / pk * 1.5) / np.tanh(1.5) * .84
    import soundfile; soundfile.write(out, o.T, SR, subtype='PCM_24'); return f'effects: {real} from the installed game, the rest made' + (f' | NOT FOUND, left out: {miss}' if miss else '')


def loud(p, ff=FF):
    e = subprocess.run([ff, '-hide_banner', '-i', p, '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True, errors='replace').stderr; g = lambda k: float((re.findall(k, e) or ['-99'])[-1]); return g(r'I:\s+(-?[\d.]+)'), g(r'Peak:\s+(-?[\d.]+)')


UNDER = 8.                                                                       # so many LU lie the effects below an own track


def mux(L, film, fx, out, song=None, ff=FF, track=None):
    """Effects alone, or the song from its measured start with the effects under it. About -14 LUFS, peak under -1 dBTP."""
    m = out + '.mix.wav'; y = out + '.lim.wav'; said = 'effects only'
    if track:                                                                    # made on this map: it starts with the first picture and needs no search
        a, b = loud(track, ff)[0], loud(fx, ff)[0]; k = a - UNDER - b if b > -60 else 0.; k = 10 ** (k / 20) * L.P.get('fx_level', .55) / .55; I = ['-i', track, '-i', fx]; g = f'[0:a]aresample=48000,apad=whole_dur={L.sec:.4f}[m];[1:a]volume={k:.4f}[f];[m][f]amix=inputs=2:normalize=0,atrim=0:{L.sec:.4f}[o]'; said = f'own track from the first picture, drop at {L.B * L.e:.2f} s, effects {a - b - 20 * np.log10(max(k, 1e-6)):.1f} LU under it'
    elif song:
        import song_map as M
        x, _ = M.load(song, ff); r = M.align(x, L.song)
        if not r['fits']: raise ValueError(f"this file runs near {r['bpm']} BPM, the plan was cut for {L.song['bpm']}: another version of the song? Measure it with song_map.py map")
        I = ['-i', song, '-i', fx]; g = f"[0:a]atrim={r['start']}:{r['start'] + L.sec - r['lead']:.4f},asetpts=PTS-STARTPTS,aresample=48000,adelay={int(r['lead'] * 1000)}:all=1,apad=whole_dur={L.sec:.4f},afade=t=out:st={L.sec - .25:.3f}:d=0.25[m];[1:a]volume={L.P.get('fx_level', .55)}[f];[m][f]amix=inputs=2:normalize=0[o]"; said = f"song from {r['start']} s, drop at {L.B * L.e:.2f} s of the film"
    else: I = ['-i', fx]; g = '[0:a]anull[o]'
    try:
        subprocess.run([ff, '-v', 'error', '-y', *I, '-filter_complex', g, '-map', '[o]', '-ar', '48000', '-ac', '2', '-c:a', 'pcm_f32le', m], check=True); v = min(30, -14 - loud(m, ff)[0])
        for top in (.80, .72, .64, .57):                                         # packing to AAC can lift a peak again: then once more with a lower ceiling
            for _ in range(3):                                                   # the limiter takes some loudness away: measure and correct
                subprocess.run([ff, '-v', 'error', '-y', '-i', m, '-af', f'volume={v:.2f}dB,alimiter=limit={top}:attack=2:release=60:level=false:latency=true', '-ar', '48000', y], check=True); d = -14 - loud(y, ff)[0]
                if not track or abs(d) < .15 or v + d > 30: break
                v += d
            subprocess.run([ff, '-v', 'error', '-y', '-i', film, '-i', y, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '320k', '-movflags', '+faststart', out], check=True)
            if loud(out, ff)[1] <= -1.05: break
    finally: [os.remove(f) for f in (m, y) if os.path.exists(f)]
    a = loud(out, ff); return f'{said} | {a[0]:g} LUFS, peak {a[1]:g} dBTP' + (' | WARN peak above -1' if a[1] > -1 else '')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('c', choices=['list', 'made', 'mux']); p.add_argument('word', nargs='?', default=''); [p.add_argument('--' + k) for k in ('film', 'fx', 'track', 'out')]; a = p.parse_args(argv)
    if a.c == 'made': print(' '.join(MADE)); return 0
    if a.c == 'mux':
        F = (a.word, a.film, a.fx, a.track); miss = [f or 'plan, --film, --fx, --track' for f in F if not f or not os.path.exists(f)]
        if miss or not a.out: print('missing:', ', '.join(miss) or '--out', file=sys.stderr); return 2
        if any(os.path.abspath(a.out) == os.path.abspath(f) for f in F): print('--out must be a new file', file=sys.stderr); return 1
        import beat_edit; print(mux(beat_edit.Plan(a.word, False), a.film, a.fx, a.out, track=a.track)); return 0
    try: R, _ = kit(); S = R.block_tool().LIFE.Sounds(); J = json.load(open(S.path('minecraft/sounds.json'), encoding='utf-8'))
    except (OSError, ValueError, TypeError) as e: print('no installed Minecraft Java found:', e, file=sys.stderr); return 2
    N = [k for k in sorted(J) if a.word.lower() in k]; print('\n'.join('mc:' + k for k in N[:80]) or 'nothing with that word'); return 0 if N else 1


if __name__ == '__main__': sys.exit(main())
