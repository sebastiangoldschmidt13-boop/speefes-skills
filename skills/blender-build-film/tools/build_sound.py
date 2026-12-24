"""Sound of a build film, made in code from the same timeline as the picture. No samples, no generator, no cost.

What each cue should feel like:
grab      a good mouse button: dry, two parts, finger down and a softer up
drag      air that gets brighter while the part comes closer and stops just before the contact, so the snap has room
snap      a magnet latch: hard contact on the frame, a second tick 9 ms later when it seats, body by weight, then a small tuned ring.
          The ring climbs a D minor pentatonic scale step by step. Metal rings, glass sings, rubber thuds, plastic clicks
tick      small parts: a dry pin click, rising in pitch, never two the same
ratchet   for screwed parts: teeth that get faster until the contact
drop      heavy parts: the snap plus a floor hit and grit
burst scan done pick paint dark lamp hero    the stages, one clear gesture each
bed       quiet beat and pad on the grid. Away with --music
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, math, os, subprocess, sys
sys.dont_write_bytecode = True; HERE = os.path.dirname(os.path.abspath(__file__)); PACK = os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE, os.path.join(PACK, 'video-style-studio', 'tools'), os.path.join(PACK, 'game-beat-edit', 'tools')]
import numpy as np
SCALE = [0, 3, 5, 7, 10]; MODES = dict(metal=((1870, 2930, 4310, 6120, 8240), (.26, .22, .16, .10, .07), (1, .8, .7, .45, .3)), glass=((2630, 4180, 6890, 9400), (.34, .26, .16, .1), (1, .7, .4, .2)), plastic=((840, 1730, 2890, 4700), (.045, .035, .025, .02), (1, 1, .8, .5)), rubber=((150, 290, 610, 1250), (.07, .05, .03, .015), (1.2, .8, .4, .35)), wood=((410, 960, 1720, 3100), (.07, .05, .035, .02), (1, .8, .5, .4)), stone=((620, 1390, 2480, 4300), (.05, .04, .03, .02), (1, .9, .7, .5)))
_D = None


def dsp():
    global _D
    if _D is None:
        import reel_sound as R
        R.load_dsp(); _D = R.D
    return _D


def note(n, base=62): return 440 * 2 ** ((base + 12 * (n // 5) + SCALE[n % 5] - 69) / 12)
def climb(n, top=13): n = n % (2 * top); return n if n < top else 2 * top - n       # up two octaves and a half, then back down


class Kit:
    def __init__(self, seed=3): self.D = dsp(); self.SR = self.D.SR; self.r = np.random.default_rng(seed)
    def n(self, s): return max(8, int(s * self.SR))
    def hit(self, freqs, t60, gains, sec=.35, hard=.0004, var=.03):
        D = self.D; v = 1 + self.r.uniform(-var, var, len(freqs)); g = np.array(gains) * self.r.uniform(.75, 1.2, len(gains)); x = D.resonate(D.contact(self.n(sec), hard, self.r, .7), np.array(freqs) * v, t60, g); return D.norm(D.fade(D.filt(x, 'hp', 90), 0, .02))
    def click(self, hi=1., up=.055):
        D = self.D; a = self.hit((2350 * hi, 3900 * hi, 6100 * hi), (.012, .010, .008), (1, .9, .6), .12, .0003); b = self.hit((2900 * hi, 5200 * hi), (.008, .006), (1, .7), .05, .0003); o = np.zeros(self.n(.2)); D.place(o, a, 0); D.place(o, b * .38, up); return o
    def air(self, sec, w=.3, lo=420, hi=2600):
        D = self.D; n = self.n(sec); u = np.linspace(0, 1, n); x = D.sweep(D.noise(n, self.r), 'bp', lo * (hi / lo) ** (u ** 1.6) * (1.15 - .4 * w), 1.1); return D.norm(x * u ** 1.8 * np.clip((1 - u) * n / (.006 * self.SR), 0, 1))
    def ring(self, f, sec=.7, bright=.5):
        D = self.D; n = self.n(sec); x = sum(g * D.sine(f * m, n) * D.decay(n, sec * d) for m, d, g in ((1, .95, 1), (2.0, .6, .35 * bright), (2.76, .35, .30 * bright), (5.4, .16, .16 * bright))); return D.norm(x * D.attack(n, .0015))
    def thump(self, f, sec, w=1.):
        D = self.D; n = self.n(sec); return D.norm(D.sine(D.glide(n, f * 2.3, f, .018)) * D.decay(n, sec) * D.attack(n, .001) + .25 * D.filt(D.noise(n, self.r), 'lp', 700) * D.decay(n, sec * .25))
    def snap(self, stuff, w, k, heavy=False):
        """Contact exactly at sample 0."""
        D = self.D; w = min(1, w); f, t, g = MODES.get(stuff, MODES['plastic']); size = 1.22 - .55 * w; o = np.zeros(self.n(1.3)); D.place(o, self.hit(np.array(f) * size, np.array(t) * (.8 + .8 * w), g, .5), 0); D.place(o, .62 * self.hit((3100 * size, 5200 * size, 7400), (.010, .008, .006), (1, .8, .5), .06, .0002), 0); D.place(o, .50 * self.hit((1450 * size, 2700 * size, 4400), (.018, .014, .01), (1, .8, .5), .08, .0004), .009 + .006 * w); D.place(o, (.16 + .58 * w) * self.thump(190 - 95 * w, .10 + .20 * w), .001); D.place(o, (.30 - .10 * w) * self.ring(note(climb(k)), .55 + .5 * w, .9 if stuff in ('metal', 'glass') else .45), .004)
        if heavy: D.place(o, .95 * self.thump(52, .50), .002); n = self.n(.5); D.place(o, .28 * D.norm(D.filt(D.noise(n, self.r), 'bp', 480, .6) * D.decay(n, .42) * D.attack(n, .012)), .006)
        return o
    def tick(self, stuff, k, w):
        f, t, g = MODES.get(stuff, MODES['plastic']); u = 2 ** (climb(k, 8) / 12); return self.D.norm(self.hit(np.array(f[:4]) * 1.35 * u, np.array(t[:4]) * .6, g[:4], .16, .00025, .05) + .5 * self.hit((3600 * u, 5900 * u), (.007, .005), (1, .7), .16, .0002))


def effects(M):
    """All cues, stereo, contact on the frame."""
    K = Kit(M.P.get('seed', 3)); D, SR = K.D, K.SR; T = M.T; n = int(T['sec'] * SR); o = np.zeros((2, n + 4 * SR)); wet = np.zeros_like(o); ox = lambda f: float(np.clip(M.cur[min(max(0, f), T['frames'] - 1)][0] / M.W * 2 - 1, -1, 1)) * .55; ir = D.space(.7, .010, .45, 1., 2); beat = T['beat']
    def put(x, t, g, p=0., send=.18):
        x = np.asarray(x) * g; x = D.pan(x, p) if x.ndim == 1 else x
        if t < 0: x = x[:, int(-t * SR):]; t = 0
        D.place(o, x, t); D.place(wet, x * send, t)
    for e in T['ev']:
        t, w, k = e['t'], e['w'], e['k']; i = e.get('i'); at = lambda f: float(np.clip(M.project(M.parts[i]['at'], f)[0][0] / M.W * 2 - 1, -1, 1)) * .6
        if k == 'grab': put(K.click(1 + .06 * math.sin(e['step'] * 2.4)), t, .17, ox(e['f']), .08); q = M.T['steps'][min(e['step'], len(T['steps']) - 1)]; d = (q['land'] - q['grab']) / T['fps']; put(K.air(d * .8, M.parts[i]['diag'] / M.D), t + d * .2 - .006, .07 + .10 * min(1, M.parts[i]['diag'] / M.D * 1.5), at(e['f']))
        elif k == 'snap':
            run = e['move'] in ('run', 'swarm'); put(K.snap(e['stuff'], w, e['note'], e['move'] == 'drop'), t, .40 + .36 * min(1, w * 1.4) - .06 * run, at(e['f']), .22)
        elif k == 'tick': put(K.tick(e['stuff'], e['note'], w), t + .004 * e.get('same', 0), (.13 + .16 * min(1, w * 3)) / (1 + .35 * e.get('same', 0)), at(e['f']), .14)
        elif k == 'ratchet':
            m = 9; [put(K.hit((1900 + 60 * j, 3300 + 70 * j, 5200), (.012, .009, .007), (1, .8, .5), .06, .0003), t - .03 - e['d'] * (1 - (j / m) ** .75), .11 + .012 * j, at(e['f']), .06) for j in range(m)]
        elif k == 'click': put(K.click(.82), t, .52, 0, .15)
        elif k == 'burst':
            put(K.thump(47, .9), t, .62, 0, .1); put(K.snap('metal', .8, 0), t, .42, 0, .3); x = D.sweep(D.noise(K.n(.9), K.r), 'bp', D.glide(K.n(.9), 3800, 380, .20), .8) * D.decay(K.n(.9), .8) * D.attack(K.n(.9), .004); put(D.stereo(D.norm(x)), t, .26); [put(K.tick(('metal', 'plastic', 'glass')[j % 3], j, .1), t + .05 + .9 * (j / 26) ** 1.6, .15 * (1 - j / 34), K.r.uniform(-.8, .8), .3) for j in range(26)]
        elif k == 'scan':
            d = e['d'] * .82; m = K.n(d); u = np.linspace(0, 1, m); x = D.norm(D.sweep(D.noise(m, K.r), 'bp', 900 * 6 ** u, 3.) * np.sin(np.pi * u) ** .6); put(x, t, .12, 0, .3); N = max(6, int(d / (beat / 4))); [put(K.ring(note(j % 12, 74), .30, .7), t + j * beat / 4, .055 + .05 * j / N, .6 * math.sin(j * 1.7), .45) for j in range(N)]
        elif k == 'done': [put(K.ring(note(j, 62), 1.8, .8), t + .012 * j, .20, -.5 + .33 * j, .5) for j in (0, 2, 3, 5)]; put(K.thump(58, .5), t, .40); put(K.snap('metal', .5, 5), t, .34)
        elif k == 'pick': put(K.click(1.25), t, .26, ox(e['f']), .1); put(K.ring(note(5 + e['n'], 74), .16, .3), t, .10, ox(e['f']), .3)
        elif k == 'paint':
            put(K.click(1.0), t, .30, ox(e['f']), .1); d = e['d']; m = K.n(d + .25); u = np.linspace(0, 1, m); q = D.sweep(D.noise(m, K.r), 'bp', 700 + 4200 * np.sin(np.pi * u * .8) ** 1.3, .9) * np.sin(np.pi * np.clip(u, 0, 1)) ** .7; put(D.pan(D.norm(q), np.linspace(-.6, .6, m) * (-1) ** e['n']), t, .17, 0, .25); [put(K.ring(note(j + 2 * e['n'], 62), .9, .6), t + .05 * j, .10, -.4 + .2 * j, .5) for j in range(4)]
        elif k == 'dark': m = K.n(.9); put(D.norm(D.filt(D.saw(D.glide(m, 150, 38, .22)), 'lp', 900) * D.decay(m, .9) * D.attack(m, .004)), t, .30, 0, .2); put(K.hit((620, 1300, 2400), (.05, .03, .02), (1, .8, .5), .2, .0008), t, .32)
        elif k == 'lamp':
            put(K.snap('metal', .45, 0), t, .46, ox(e['f']), .35); put(K.thump(66, .42), t, .42); m = K.n(1.4); f = [note(j, 50 + 12 * (e['n'] > 1)) for j in ((0, 3), (0, 2, 3), (0, 2, 3, 5))[min(2, e['n'])]]; x = sum(D.filt(D.saw(q * c, m), 'lp', 1400 + 900 * e['n']) for q in f for c in (.997, 1.004)); put(D.stereo(D.norm(x * D.attack(m, .02) * D.decay(m, 2.2))), t, .15, 0, .5)
        elif k == 'hero': put(K.thump(44, 1.2), t, .60, 0, .1); [put(K.ring(note(j, 50), 3.2, .7), t + .01 * j, .15, -.6 + .2 * j, .6) for j in (0, 2, 3, 5, 7)]; m = K.n(1.1); put(D.stereo(D.norm(D.sweep(D.noise(m, K.r), 'bp', D.glide(m, 5200, 700, .35), .7) * D.decay(m, 1.1) * D.attack(m, .01))), t, .16, 0, .4)
    if 'hero' in T['L']:                                                         # the end pulls into the first picture: a reversed chord and air that stop at the cut
        d = 1.5; m = K.n(d); y = sum(K.ring(note(j, 62), d, .7) for j in (0, 2, 3, 5))[..., :m][::-1]; put(D.fade(D.norm(y), .02, .012), T['sec'] - d, .30, 0, .1); put(D.fade(K.air(1.1, .2, 300, 5200), .02, .012), T['sec'] - 1.12, .22, 0, .1); h0, h1 = T['L']['hero']
        for j, u in enumerate((.30, .62)): m = K.n(1.2); q = np.linspace(0, 1, m); put(D.pan(D.norm(D.sweep(D.noise(m, K.r), 'bp', 500 + 1500 * np.sin(np.pi * q), 1.) * np.sin(np.pi * q) ** 2), np.linspace(-.7, .7, m)), h0 + u * (h1 - h0) - .6, .10, 0, .2)
    r = D.reverb(wet.mean(0), ir, 0, 260, 8500); o = (o + r[:, :o.shape[1]] * 1.0)[:, :n]; return D.filt(D.filt(o, 'hp', 32), 'highshelf', 2300, .7, 4.5)


def bed(M):
    """Soft kick, bass, off-beat hat and a pad: enough to hold the film together, quiet enough for the clicks."""
    K = Kit(11); D, SR = K.D, K.SR; T = M.T; L = T['L']; n = int(T['sec'] * SR); o = np.zeros((2, n + 4 * SR)); beat = T['beat']; off = M.P.get('offset', 0.); B = int((T['sec'] - off) / beat + .01); kick = D.norm(D.filt(K.thump(50, .30), 'lp', 1800)); chords = [(0, 3, 7), (-4, 0, 3), (-7, -4, 0), (-2, 2, 5)]; hz = lambda s, b: 440 * 2 ** ((b + s - 69) / 12); hits = []
    for b in range(B):
        t = off + b * beat; stage = 'hook' if 'hook' in L and t < L['hook'][1] - .01 else 'wire' if t < L['build'][0] - .01 else 'build' if t < L['paint'][0] - .01 else 'paint' if t < L.get('dark', L['hero'][0]) - .01 else 'light' if t < L['hero'][0] - .01 else 'hero'; up = (t - L['build'][0]) / max(1, L['build'][1] - L['build'][0]) if stage == 'build' else 1; c = chords[(b // 4) % 4]
        if stage in ('build', 'paint', 'hero') or stage == 'wire' and b % 2 == 0: D.place(o, D.stereo(kick) * (.34 if stage != 'wire' else .2), t); hits.append(t)
        if stage in ('build', 'paint', 'hero'):
            h = K.n(.05); D.place(o, D.pan(D.norm(D.filt(D.noise(h, K.r), 'hp', 7500) * D.decay(h, .045)), .2) * .10 * (.4 + .6 * up), t + beat / 2)
            for j in (.5, 1.5) if stage != 'paint' else (.5,): m = K.n(beat * .42); D.place(o, D.stereo(D.norm(D.filt(D.saw(hz(c[0], 38), m), 'lp', 420 + 760 * up) * D.fade(np.ones(m), .006, .05))) * .13, t + (j % 1) * beat)
        if b % 4 == 0 and stage != 'light':
            m = K.n(beat * 4 + .5); x = sum(D.saw(hz(s, 62) * d, m, ph) for s, ph in zip(c, (.1, .4, .7)) for d in (.996, 1.005)); D.place(o, D.chorus(D.norm(D.filt(x, 'lp', 900 + 2200 * (up if stage == 'build' else .8 if stage in ('paint', 'hero') else .2), .6) * D.fade(np.ones(m), .25, .5)), .4, .003, .012, .5) * (.17 if stage in ('hook', 'wire') else .20), t)
        if stage == 'hero' and b % 1 == 0:
            for j in range(4): D.place(o, D.pan(K.ring(hz(c[j % 3] + 12 * (j == 3), 74), .35, .4), .5 * (-1) ** j) * .11, t + j * beat / 4)
    o = o[:, :n]
    if 'dark' in L: a, b = int(L['dark'] * SR), int(L['hero'][0] * SR); g = np.ones(n); g[a:b] = .12; g[max(0, a - 2400):a] = np.linspace(1, .12, min(2400, a)); o = o * g
    s = [e['t'] for e in T['ev'] if e['k'] in ('snap', 'burst', 'done', 'lamp')]; return D.filt(o * D.duck(n, np.array(s), .45, .14), 'hp', 34)


def make(M, out, bed=True):
    import soundfile
    D = dsp(); x = effects(M); n = x.shape[1]; x = x / max(np.abs(x).max(), 1e-9) * .9; x = np.tanh(x * 1.5) / np.tanh(1.5) * .9; f = int(.02 * D.SR); soundfile.write(out.replace('.wav', '-fx.wav'), x.T, D.SR, subtype='PCM_24'); said = f'{sum(e["k"] == "snap" for e in M.T["ev"])} snaps, {sum(e["k"] == "tick" for e in M.T["ev"])} ticks'
    if bed: b = globals()['bed'](M); b = D.level(b, D.loudness(x) - 6.5); soundfile.write(out.replace('.wav', '-bed.wav'), b.T, D.SR, subtype='PCM_24'); x = x + b; said += ', bed 6.5 LU under them'
    x = D.limit(x / np.abs(x).max(), -7, 70); x[:, -f:] *= np.linspace(1, 0, f); p = np.abs(x).max(); soundfile.write(out, (x * min(1, .92 / p)).T, D.SR, subtype='PCM_24'); return 'sound: ' + said


# ---------------------------------------------------------------- song, mux, proof
def song(path, bpm, start, ff, lead=10):
    """Tempo and grid of the owner's song. The drop falls on the first part when the song has room before it."""
    import song_map as S
    x, name = S.load(path, ff); m = S.measure(x, bpm); b = m['bpm']; beat = 60 / b
    while b > 170: b /= 2; beat *= 2
    if start is None: start = m['drop'] - lead * beat
    k = round((start - m['drop']) / beat); start = m['drop'] + k * beat
    while start < -.001: start += beat
    return dict(path=path, name=name, bpm=b, start=max(0, start), offset=0., drop=m['drop'])


def finish(film, wav, out, song, sec, ff):
    import edit_sound as E, soundfile
    D = dsp(); src = wav
    if song:
        r = subprocess.run([ff, '-v', 'error', '-ss', f"{song['start']:.4f}", '-t', f'{sec:.4f}', '-i', song['path'], '-ac', '2', '-ar', str(D.SR), '-f', 'f32le', '-'], capture_output=True).stdout; y = np.frombuffer(r, np.float32).reshape(-1, 2).T.astype(float); x, _ = soundfile.read(wav); x = x.T; n = x.shape[1]; z = np.zeros((2, n)); m = min(n, y.shape[1]); z[:, :m] = y[:, :m]; f = min(m, int(.4 * D.SR)); z[:, m - f:m] *= np.linspace(1, 0, f); z = D.level(z, D.loudness(x) - 1.5); src = wav.replace('.wav', '-song.wav'); soundfile.write(src, ((z + x) * .5).T, D.SR, subtype='FLOAT')
    s = E.mux(None, film, src, out, None, ff); return s.replace('effects only', 'song and effects' if song else 'own bed and effects')


def onsets(path, ff):
    """Jumps of the high band, in steps of one millisecond."""
    from scipy.signal import butter, sosfiltfilt
    r = subprocess.run([ff, '-v', 'error', '-i', path, '-vn', '-ac', '1', '-ar', '48000', '-f', 'f32le', '-'], capture_output=True).stdout; x = np.frombuffer(r, np.float32).astype(float); y = sosfiltfilt(butter(4, [1500, 12000], 'band', fs=48000, output='sos'), x) ** 2; e = y[:len(y) // 48 * 48].reshape(-1, 48).mean(1); e = np.convolve(e, np.ones(3) / 3, 'same'); past = np.convolve(e, np.r_[np.zeros(9), np.ones(8) / 8], 'same'); return np.log10(e + 1e-7) - np.log10(past + 1e-7)


def sync(film, T, ff):
    """Is there a hit in the finished film where the picture has a contact? Compared with the same places moved by 70 ms, which must do worse."""
    o = onsets(film, ff); C = np.array([e['t'] for e in T['ev'] if e['k'] == 'snap']); w = 25
    def look(S): R = [(int(np.argmax(o[max(0, int(s * 1000) - w):int(s * 1000) + w])) - min(w, int(s * 1000)), o[max(0, int(s * 1000) - w):int(s * 1000) + w].max()) for s in S if s * 1000 + w < len(o)]; return np.array(R)
    r = look(C); hit = (np.abs(r[:, 0]) <= 17) & (r[:, 1] > .5); g = [min(abs(C - (c + .07))) for c in C]; far = look(np.array([c + .07 for c, q in zip(C, g) if q > .04])); miss = np.mean((np.abs(far[:, 0]) <= 17) & (far[:, 1] > .5)) if len(far) else 0; s = float(np.mean(hit)); return dict(ok=s >= .9, share=s, text=f"sound on contact: {hit.sum()} of {len(r)} snaps within one frame, middle error {np.median(r[hit, 0]) if hit.any() else 99:+.0f} ms (places moved by 70 ms: {miss:.0%})" + ('' if s >= .9 else ' | FAIL'))


def share(film, out, sec, ff, mb=27):
    """1080 wide, two passes, a size that every messenger takes."""
    k = min(9000, int(mb * 8000 / sec - 200)); log = out + '.pass'; base = [ff, '-v', 'error', '-y', '-i', film, '-vf', "scale='min(1080,iw)':-2:flags=lanczos,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709", '-c:v', 'libx264', '-preset', 'slow', '-b:v', f'{k}k', '-maxrate', f'{int(k * 1.6)}k', '-bufsize', f'{k * 2}k', '-pix_fmt', 'yuv420p', '-passlogfile', log]
    try: subprocess.run(base + ['-pass', '1', '-an', '-f', 'null', '-'], check=True); subprocess.run(base + ['-pass', '2', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out], check=True)
    finally: [os.remove(os.path.join(os.path.dirname(os.path.abspath(out)), f)) for f in os.listdir(os.path.dirname(os.path.abspath(out))) if f.startswith(os.path.basename(log))]
