"""Sound of the montage build film: only effects, no music. Every click comes from the event list of the 3D scene, so sound and picture cannot drift.

make(E, out_wav) writes out_wav (48 kHz, 24 bit, stereo) and returns one line. effects(E) returns a (2, n) array. Everything is circular: what rings past the end comes back at the start.
python montage_sound.py events.json out.wav
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, sys
sys.dont_write_bytecode = True
import numpy as np
from scipy.signal import fftconvolve, resample_poly
from scipy.ndimage import minimum_filter1d, uniform_filter1d

_D = None
TARGET_LUFS, CEIL_DB = -15.0, -1.2
MAX_SINGLES = 1000


def dsp():
    global _D
    if _D is None:
        here = os.path.dirname(os.path.abspath(__file__))
        for p in [os.path.join(os.path.dirname(os.path.dirname(here)), 'video-style-studio', 'tools'), os.path.expanduser('~/.claude/skills/sound/scripts')]:
            if os.path.exists(os.path.join(p, 'reel_sound.py')):
                sys.path.insert(0, p)
                import reel_sound as R
                R.load_dsp(); _D = R.D
                return _D
            if os.path.exists(os.path.join(p, 'dsp.py')):
                sys.path.insert(0, p)
                import dsp as D
                _D = D
                return _D
        raise OSError('the skill "sound" is not installed: scripts/dsp.py builds the tones')
    return _D


def rng(*k):
    return np.random.default_rng([int(v) & 0xffffffff for v in k])


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


# ---------------------------------------------------------------- timeline and harmony
CH = dict(Dm=(38, (0, 3, 7, 14)), Bb=(34, (0, 4, 7, 14)), Gm=(31, (0, 3, 7, 14)), A=(33, (0, 4, 7, 10)), Asus=(33, (0, 5, 7, 12)),
          D=(38, (0, 4, 7, 14)), Bm=(35, (0, 3, 7, 10)), G=(31, (0, 4, 7, 14)), Ah=(33, (0, 4, 7, 14)))


class Film:
    def __init__(self, E):
        D = self.D = dsp()
        self.E = E
        self.sec = float(E.get('sec', 28.0)); self.n = D.n_of(self.sec)
        self.bpm = float(E.get('bpm', 120)); self.beat = float(E.get('beat') or 60.0 / self.bpm); self.off = float(E.get('offset', 0.0))
        self.seed = int(E.get('seed', 3))
        self.stuff = E.get('stuff', 'stone'); self.place = bool(E.get('place', False))
        self.ev = sorted((dict(e) for e in E.get('ev', [])), key=lambda e: (e['t'], e['k']))
        S = E.get('stones') or {}
        t = np.asarray(S.get('t', []), float)
        m = len(t)
        col = lambda k, v: np.asarray(S.get(k, [v] * m))
        self.st = dict(t=t, w=np.clip(col('w', .5).astype(float), 0, 1), pan=np.clip(col('pan', 0.).astype(float), -1, 1),
                       stuff=col('stuff', self.stuff), group=col('group', 'model'))
        model = t[~np.isin(self.st['group'], ('title', 'floor'))] if m else t
        first = lambda k, d: next((e for e in self.ev if e['k'] == k), dict(t=d))
        u = self.sec / 28.0
        self.t_slam = first('slam', 1.5 * u)['t']
        self.t_build = float(model.min()) if len(model) else 4 * u
        self.t_last = first('last', float(model.max()) if len(model) else 11 * u)['t']
        h = first('hush', self.t_last + .5); self.t_hush = h['t']
        w = first('wave', self.t_hush + h.get('d', .5)); self.t_wave = w['t']; self.d_wave = w.get('d', 1.5)
        self.t_sky = first('sky', self.sec + 10)['t']                                   # no sky event: the room never opens
        r = first('rewind', 24 * u); self.t_rew = r['t']; self.d_rew = r.get('d', 2.6)
        self.t_cube = first('cube', self.sec - u)['t']
        self.chords = self._chords()
        self.sizes = [0, 0, 0]; self.hop = float(E.get('hop', .125))

    def grid(self, t):
        return self.off + round((t - self.off) / self.beat) * self.beat

    def _chords(self):
        L = [(0.0, 'Dm')]
        a, b = self.t_build, self.t_last
        for i, c in enumerate(('Dm', 'Bb', 'Gm', 'A')):
            L.append((self.grid(a + (b - a) * i / 4) if i else a, c))
        L += [(b, 'Asus'), (self.t_wave, 'D')]
        t, i, bar = self.t_wave + 4 * self.beat, 1, 4 * self.beat
        while t < self.t_rew - self.beat:
            L.append((t, ('D', 'Bm', 'G', 'Ah')[i % 4])); t += bar; i += 1
        L += [(self.t_rew, 'A'), (self.t_cube, 'Dm')]
        return sorted(L, key=lambda x: x[0])

    def chord(self, t):
        name = self.chords[0][1]
        for s, c in self.chords:
            if s <= t + 1e-6:
                name = c
        return name

    def tones(self, t, low, count=16):
        """The chord of time t as MIDI notes, ascending from `low`."""
        root, iv = CH[self.chord(t)]
        pcs = {(root + i) % 12 for i in iv}
        out, m = [], low
        while len(out) < count:
            if m % 12 in pcs:
                out.append(m)
            m += 1
        return out


class Bus:
    """Circular stereo mix bus with sends."""
    def __init__(self, F):
        self.F, self.D = F, F.D
        self.dry = np.zeros((2, F.n)); self.room = np.zeros((2, F.n)); self.tail = np.zeros((2, F.n))

    def add(self, dest, x, t, g):
        n = self.F.n
        s = int(round(t * self.D.SR)) % n
        i = 0
        while i < x.shape[-1]:
            m = min(n - s, x.shape[-1] - i)
            dest[:, s:s + m] += x[:, i:i + m] * g
            i += m; s = 0

    def put(self, x, t, g=1.0, p=0.0, room=.18, tail=0.0):
        x = np.asarray(x, float)
        if x.ndim == 1:
            x = self.D.pan(x, p)
        self.add(self.dry, x, t, g)
        if room: self.add(self.room, x, t, g * room)
        if tail: self.add(self.tail, x, t, g * tail)


def circ(f, x, pad=48000):
    """Run a filter or any causal process over the loop as if it had been playing before."""
    y = np.concatenate([x[..., -pad:], x, x[..., :pad // 4]], -1)
    return f(y)[..., pad:pad + x.shape[-1]]


def cconv(x, ir):
    """Circular stereo convolution of the mono sum with a stereo impulse response."""
    send = x.sum(0); n = send.shape[-1]
    out = np.zeros((2, n))
    for ch in range(2):
        w = fftconvolve(send, ir[ch])
        for i in range(0, len(w), n):
            seg = w[i:i + n]; out[ch, :len(seg)] += seg
    return out


def space_of(F, b):
    D = F.D
    room = D.space(2.4, .022, .50, 1.0, 5) if F.place else D.space(1.1, .008, .45, .8, 6)
    long = D.space(4.2 if F.place else 3.2, .03, .55, 1.0, 9)
    openair = D.space(.45, .06, .7, 1.0, 12)
    t = np.arange(F.n) / D.SR
    sky = np.clip((t - F.t_sky) / .8, 0, 1) * np.clip((F.t_rew - t) / .5 + 1, 0, 1)   # 1 while out in the open
    wet = cconv(b.room * (1 - sky), room) * (.55 if F.place else .45) + cconv(b.room * sky, openair) * .22 + cconv(b.tail, long) * .6
    wet = circ(lambda y: D.filt(D.filt(y, 'hp', 220), 'lp', 8200), wet)
    return b.dry + wet


# ---------------------------------------------------------------- instruments
MAT = dict(
    stone=dict(r=(1, 2.76, 5.4, 8.9), d=(1., .28, .12, .06), g=(1, .34, .18, .10), body=(190, 370, 690), bd=.055, bg=.75, click=2600, dec=.75),
    metal=dict(r=(1, 2.0, 3.01, 4.17, 5.43), d=(1., .66, .45, .3, .18), g=(1, .6, .42, .30, .18), body=(150, 410, 1130), bd=.09, bg=.5, click=4200, dec=1.15),
    wood=dict(r=(1, 2.0, 3.93, 9.2), d=(1., .42, .2, .07), g=(1, .25, .30, .10), body=(130, 260, 540), bd=.07, bg=.95, click=1700, dec=.45),
    glass=dict(r=(1, 2.32, 4.25, 6.63), d=(1., .55, .28, .14), g=(1, .42, .26, .14), body=(520, 1210, 2300), bd=.03, bg=.3, click=6000, dec=1.05),
    plastic=dict(r=(1, 2.0, 3.0, 5.1), d=(1., .5, .28, .14), g=(1, .5, .28, .14), body=(310, 650, 1350), bd=.035, bg=.6, click=3100, dec=.38))


def voice(D, f, stuff, size, r, long=1.0, bright=1.0):
    """One tuned lock: material contact at sample 0, body of the material, tail on pitch f."""
    M = MAT.get(stuff, MAT['stone'])
    d0 = min(2.4, M['dec'] * (.55 + .9 * size) * long)
    n = D.n_of(d0 * 1.05 + .02)
    hard = .00018 + .0009 * size * (1.3 - bright * .6)
    ex = D.contact(n, hard, r, .5)
    tail = D.norm(D.resonate(ex, [f * q for q in M['r']], [d0 * q for q in M['d']], [g * (bright if i else 1) for i, g in enumerate(M['g'])]))
    tail += .35 * D.norm(D.resonate(ex, [f * 1.0028], [d0 * .9], [1]))          # a slow beat, so the ring is alive
    bk = (1.35 - .7 * size)
    body = D.norm(D.resonate(D.filt(D.contact(n, hard * 2, r, .9), 'hp', 90), [q * bk * r.uniform(.96, 1.04) for q in M['body']], [M['bd'], M['bd'] * .7, M['bd'] * .5], [1, .7, .45]))
    k = D.n_of(.012)
    tick = np.zeros(n); tick[:k] = D.filt(r.standard_normal(k), 'hp', M['click'] * (1.2 - .4 * size)) * D.decay(k, .008)
    x = .75 * tail + M['bg'] * (.45 + .55 * size) * body + .5 * bright * D.norm(tick)
    return D.fade(D.norm(x), 0, min(.08, d0 * .25))


CLICK = dict(stone=(1750, 2900, 4700), metal=(2300, 3900, 6400), wood=(900, 1700, 3100), glass=(3100, 5200, 7900), plastic=(1500, 2700, 4300))


def click(D, stuff, size, r, up=0.0):
    """Two hard parts that lock: snap, a second snap a few milliseconds later, a short knock of the body. size 0 small .. 1 big, up: semitones."""
    k = 2 ** (up / 12); n = D.n_of(.07 + .13 * size); a = D.n_of(.0025); gap = D.n_of(r.uniform(.006, .011) * (1 + .5 * size)); f = [q * k * (1.25 - .6 * size) * r.uniform(.985, 1.015) for q in CLICK.get(stuff, CLICK['stone'])]
    ex = np.zeros(n); ex[:a] = r.standard_normal(a) * D.decay(a, .0012); ex[gap:gap + a] += .5 * r.standard_normal(a) * D.decay(a, .0010)
    snap = D.norm(D.filt(ex, 'hp', 2600)); ring = D.norm(D.resonate(ex, f, [.016 + .016 * size, .011 + .01 * size, .007], [1, .7, .5])); body = D.sine(D.glide(n, (560 - 330 * size) * k * 1.7, (560 - 330 * size) * k, .006)) * D.decay(n, .030 + .06 * size) * D.attack(n, .0006)
    return D.fade(D.norm(.55 * snap + .9 * ring + (.55 + .45 * size) * body), 0, .012)


def boing(D, f, sec, r, depth=.35, hz_=5.6):
    """The wobble of the whole building, heard: a low rubbery tone that bends with it."""
    n = D.n_of(sec); t = np.arange(n) / D.SR; x = D.sine(f * (1 + depth * np.exp(-t / .16) * np.sin(2 * np.pi * hz_ * t + .35))) ; x = x + .35 * D.sine(2.01 * f * (1 + depth * np.exp(-t / .16) * np.sin(2 * np.pi * hz_ * t + .35)))
    return D.fade(D.norm(x * D.decay(n, sec * .55) * D.attack(n, .004)), 0, .05)


def puff(D, sec, r, low=240, high=1500):
    """Dust that is pushed away."""
    n = D.n_of(sec); u = np.linspace(0, 1, n); x = D.sweep(np.stack([r.standard_normal(n), r.standard_normal(n)]), 'bp', high * (low / high) ** (u ** .6), .8, 192)
    return D.fade(D.norm(x * (1 - u) ** 2.2 * D.attack(n, .012)), 0, .04)


def drop(D, f, r):
    """Water: a small bubble."""
    n = D.n_of(.09); t = np.arange(n) / D.SR; return D.fade(D.norm(D.sine(f * (1 + 1.4 * t / .09)) * D.decay(n, .035) * D.attack(n, .002)), 0, .01)


def punch(D, f0, f1, sec, tau=.03, sat=2.2):
    n = D.n_of(sec)
    x = D.sine(D.glide(n, f0, f1, tau)) * D.decay(n, sec) * D.attack(n, .002)
    return D.fade(D.drive(x, sat), 0, sec * .15)


def suck(D, sec, r, lo=300, hi=3200):
    """Air drawn in, ending 6 ms before the contact it announces."""
    n = D.n_of(sec); u = np.linspace(0, 1, n)
    x = D.sweep(r.standard_normal(n), 'bp', lo * (hi / lo) ** (u ** 1.5), 1.2, 192)
    return D.fade(D.norm(x * u ** 2.6), .01, .014)


def grit(D, sec, count, r, lo=900, hi=7000):
    n = D.n_of(sec); o = np.zeros((2, n)); g = D.n_of(.006)
    for i in range(count):
        at = int((r.random() ** 1.8) * (n - g - 1))
        x = D.filt(r.standard_normal(g), 'bp', np.exp(r.uniform(np.log(lo), np.log(hi))), 2.5) * D.decay(g, .005)
        o[:, at:at + g] += D.pan(x * (1 - at / n) ** 1.5, r.uniform(-.8, .8))
    return D.norm(o)


def air(D, sec, peak, r, f_far=380, f_near=2600, tone=170., dop=.30):
    """A pass: level, band and pitch from one motion; loudest at `peak` seconds."""
    n = D.n_of(sec); t = np.arange(n) / D.SR
    a = max(.05, peak); b = max(.05, sec - peak)
    x = np.where(t < peak, (t - peak) / a, (t - peak) / b)                       # -1 .. 0 .. 1
    near = 1 / (1 + (x * 2.6) ** 2) - 1 / (1 + 2.6 ** 2)
    near = np.clip(near / near.max(), 0, 1)
    shift = 1 - dop * np.tanh(x * 5)
    body = D.sweep(r.standard_normal(n), 'bp', (f_far + (f_near - f_far) * near) * shift, 1.1, 192)
    low = D.sweep(r.standard_normal(n), 'lp', 140 + 420 * near, .8, 192)
    edge = D.sine(tone * shift) * near ** 3 + .6 * D.sine(tone * 1.5 * shift) * near ** 4
    y = D.norm(body) * near + .7 * D.norm(low) * near ** 1.5 + .22 * edge
    return D.fade(D.norm(y), .03, .05)


def pad(D, notes, sec, cut0, cut1, r, att=.4, rel=.6):
    """Wide detuned saws, each side its own set, filter moving cut0 -> cut1."""
    n = D.n_of(sec + rel); out = np.zeros((2, n))
    for ch, det in ((0, (-.11, .06)), (1, (-.05, .12))):
        for m in notes:
            for d in det:
                out[ch] += D.saw(hz(m + d), n, r.random())
    cut = np.geomspace(cut0, cut1, n)
    out = D.sweep(out, 'lp', cut, .8, 512)
    env = D.attack(n, att) * D.release(n, sec, rel)
    return D.norm(out * env)


def creak(D, sec, f, r):
    """Stick and slip: pulses that speed up, ringing a small joint."""
    n = D.n_of(sec); ex = np.zeros(n); t = 0.
    while t < sec - .004:
        i = D.n_of(t); ex[i:i + 8] += np.hanning(8) * (.3 + .7 * t / sec) * r.uniform(.6, 1)
        t += .022 - .017 * (t / sec)
    return D.fade(D.norm(D.resonate(ex, [f, f * 2.31, f * 3.9], [.03, .02, .012], [1, .6, .3])), .005, .008)


# ---------------------------------------------------------------- cues
def lock(F, b, t, w, p, k, stuff, heavy=False, tail_long=1.0, send=.25, far=0.0, idx=0):
    """A big contact: suck, transient and material, weight, tuned chord tail, grit."""
    D = F.D; r = rng(F.seed, 11, idx)
    low = F.tones(t, 50, 8)
    note = low[k % len(low)]
    size = .35 + .65 * w
    if heavy:
        s = suck(D, .28 if w > .8 else .18, r)
        b.put(s, t - len(s) / D.SR - .010, .16 * w + .05, p * .5, .1)
    b.put(voice(D, hz(note), stuff, size, r, tail_long), t, .30 + .22 * w, p, send, far)
    b.put(voice(D, hz(note + 12), stuff, size * .5, r, .9 * tail_long), t, .27 + .09 * w, -p * .5, send, far * .7)
    b.put(voice(D, hz(low[(k + 2) % len(low)] + 24), stuff, .2, r, 1.3 * tail_long), t + .004, .22 + .06 * w, p * .5 + .25, send * 1.4, far)   # the ring small speakers hear
    k_ = D.n_of(.012)
    b.put(D.norm(D.filt(r.standard_normal(k_), 'hp', 2400) * D.decay(k_, .007)), t, .20 + .26 * w, p * .6, .08)
    b.put(punch(D, 190 - 60 * w, 62 - 14 * w, .16 + .22 * w), t, .16 + .34 * w * w, 0, .04)
    b.put(click(D, stuff, .5 + .5 * w, r, k), t, .42 + .30 * w, p * .5, .10)
    chips_cue(F, b, t, int(4 + 22 * w), .06 + .05 * w, p, idx)
    if heavy:
        root = CH[F.chord(t)][0]
        sub = hz(root - 12 if root > 35 else root)
        b.put(punch(D, sub * 2.2, sub, .4 + .45 * w, .06, 1.8), t, .22 * w, 0, 0)
        k_ = D.n_of(.02); c = np.stack([r.standard_normal(k_), r.standard_normal(k_)]) * D.decay(k_, .012)
        b.put(D.norm(D.filt(c, 'hp', 1500)), t, .30 * w, 0, .25)
        b.put(grit(D, .35 + .5 * w, int(20 + 60 * w), r), t + .045, .08 * w, 0, .4, far)


def chips_cue(F, b, t, n, g, p, idx):
    """Small splinters that fall, tick on the ground and hop."""
    D = F.D; r = rng(F.seed, 71, idx)
    for j in range(n):
        x = t + .10 + .75 * r.random() ** 1.4; q = p * .5 + r.uniform(-.7, .7); up = r.uniform(4, 14); a = g * r.uniform(.3, 1.)
        b.put(click(D, 'stone', .0, r, up), x, a, q, .22); b.put(click(D, 'stone', .0, r, up + 2), x + r.uniform(.05, .09), a * .45, q, .22)


def wings(D, sec, n, r, spread=1.):
    """A flock: every bird beats the air 6 to 8 times a second, loud on the way down."""
    m = D.n_of(sec); o = np.zeros((2, m)); t = np.arange(m) / D.SR
    for j in range(min(14, n)):
        hz_ = r.uniform(6.4, 8.2); late = r.uniform(0, .22) * min(1, sec); k = 0; x = np.zeros(m); q = D.n_of(.055)
        while late + k / hz_ < sec - .07: i = D.n_of(late + k / hz_); x[i:i + q] += (D.filt(r.standard_normal(q), 'bp', r.uniform(500, 1500), .9) * np.sin(np.linspace(0, np.pi, q)) ** 1.6)[:max(0, m - i)] * r.uniform(.6, 1.); k += 1
        o += D.pan(x * np.exp(-t * 1.1 / sec), np.clip(r.uniform(-1, 1) * spread, -1, 1))
    return D.norm(o)


def burner(D, sec, r):
    """A gas flame that opens, roars and shuts."""
    m = D.n_of(sec); u = np.arange(m) / D.SR; e = np.clip(u / .045, 0, 1) * np.clip((sec - u) / .20, 0, 1); x = D.filt(r.standard_normal(m), 'lp', 900) + .5 * D.filt(r.standard_normal(m), 'bp', 2300, .7); w = 1 + .35 * D.filt(r.standard_normal(m), 'lp', 24) / .05 * .05
    return D.fade(D.norm(D.drive(D.norm(x * w), 1.6) * e), .004, .06)


def rotor(D, sec, near, r):
    """Six motors: blades and whine, rising while it comes, falling when it goes."""
    m = D.n_of(sec); t = np.arange(m) / D.SR; d = np.abs(t - near); g = 1 / (1 + (d / .55) ** 2); f = 104 * (1 + .05 * np.sin(t * 2.3) + .16 * np.clip((t - near) / .4, 0, 1)) * (1 - .06 * np.tanh((t - near) * 2)); x = np.zeros(m)
    for q in (0, .011, -.016): ph = 2 * np.pi * np.cumsum(f * (1 + q)) / D.SR; x += np.sin(ph) + .7 * np.sin(2 * ph + 1) + .45 * np.sin(3 * ph) + .3 * np.sin(5 * ph) + .14 * np.sin(11.7 * ph)
    x = D.norm(D.drive(D.norm(x), 1.4)) + .55 * D.norm(D.filt(r.standard_normal(m), 'bp', 1900, .7)) * (1 + .5 * np.sin(2 * np.pi * np.cumsum(f) / D.SR)); return D.fade(D.norm(x * g), .15, .25)


def stones_cue(F, b):
    """Single locks for the leading contacts, grain texture for the rest."""
    D = F.D; st = F.st
    if not len(st['t']):
        return
    for group, t0, t1 in (('model', F.t_build, F.t_last), ('title', None, None)):
        idx = np.flatnonzero((st['group'] == 'title') if group == 'title' else ~np.isin(st['group'], ('title', 'floor')))
        if not len(idx):
            continue
        t = st['t'][idx]; w = st['w'][idx]; p = st['pan'][idx]; stuff = st['stuff'][idx]
        if group == 'title':
            t0, t1 = float(t.min()), float(t.max())
        span = max(.5, t1 - t0)
        bus = Bus(F)
        # the heaviest contact of each 32nd first, then the second of each, until the budget is used
        slot = np.round((t - F.off) / (F.beat / 8)).astype(int)
        order = np.lexsort((np.arange(len(t)), -w, slot))
        rank = np.zeros(len(t), int); c = 0
        for j, i in enumerate(order):
            c = c + 1 if j and slot[order[j - 1]] == slot[i] else 0
            rank[i] = c
        budget = MAX_SINGLES if group == 'model' else 90
        pick = np.lexsort((-w, rank))
        if (rank == 0).sum() > budget:                                             # thin evenly over time, keep the heavy ones
            firsts = np.flatnonzero(rank == 0); firsts = firsts[np.argsort(t[firsts], kind='stable')]
            chunks = np.array_split(firsts, budget)
            pick = np.array([c_[np.argmax(w[c_])] for c_ in chunks if len(c_)])
        singles = np.sort(pick[:budget])
        single = np.zeros(len(t), bool); single[singles] = True
        bank = {}

        def bank_click(up, sc, var, s_):
            key = (up, sc, var, s_)
            if key not in bank:
                bank[key] = click(D, 'metal' if group == 'title' else s_, (.08, .42, .85)[sc], rng(F.seed, 21, up, sc, var), up)
            return bank[key]

        q = np.zeros(len(t))
        by = singles[np.lexsort((t[singles], w[singles]))]
        q[by] = (np.arange(len(by)) + .5) / len(by)                                   # 0 lightest .. 1 heaviest
        for count, i in enumerate(singles[np.argsort(t[singles], kind='stable')]):
            u = float(np.clip((t[i] - t0) / span, 0, 1))
            sc = 2 if q[i] > .92 else 1 if q[i] > .62 else 0
            F.sizes[sc] += group == 'model'
            up = (0, 2, 4, 7, 9, 12)[min(5, int(u * 5.99))] + (0, 0, 2, 0, -3, 2, 0, 5)[count % 8]       # the row of clicks climbs
            gain = (.15 + .22 * w[i] + (.12, .20, .32)[sc]) * (.6 + .4 * u ** .7); s_ = str(stuff[i]); pn = float(p[i]) * .75
            bus.put(bank_click(up, sc, count % 5, s_), t[i], gain, pn, .16)
            bus.put(bank_click(up + 3, max(0, sc - 1), (count + 2) % 5, s_), t[i] + F.hop, gain * .42, pn, .16)       # it hops and lands again
            if sc: bus.put(bank_click(up + 5, 0, (count + 3) % 5, s_), t[i] + F.hop * 1.55, gain * .20, pn, .16)
            if sc == 2 and group == 'model':
                bus.put(punch(D, 170, 58, .2), t[i], (.18 + .14 * w[i]) * (.6 + .4 * u), float(p[i]) * .2, .05)
                bus.put(puff(D, .16, rng(F.seed, 26, int(i))), t[i], .10 + .10 * w[i], 0, .10)
                if count % 3 == 0:
                    s = suck(D, .09, rng(F.seed, 22, int(i)), 600, 3800); bus.put(s, t[i] - len(s) / D.SR, .06, float(p[i]), 0)
        # texture: impulse trains per pitch step and side, one short grain for each
        rest = np.flatnonzero(~single)
        if len(rest):
            per = np.bincount(slot[rest] - slot.min(), minlength=slot.max() - slot.min() + 1)
            amp = (.35 + .65 * w[rest]) / np.sqrt(per[slot[rest] - slot.min()])
            u = np.clip((t[rest] - t0) / span, 0, 1)
            r = rng(F.seed, 23, len(t))
            step = np.clip((u * 5 + r.integers(0, 3, len(rest))).astype(int), 0, 6)
            side = np.clip(((p[rest] + 1) * 1.5).astype(int), 0, 2)
            pos = np.round(t[rest] * D.SR).astype(int) % F.n
            names_, counts_ = np.unique(stuff.astype(str), return_counts=True); mat = str(names_[counts_.argmax()])
            tex = np.zeros((2, F.n))
            for s_ in range(7):
                for sd in range(3):
                    m = (step == s_) & (side == sd)
                    if not m.any():
                        continue
                    train = np.zeros(F.n); np.add.at(train, pos[m], amp[m])
                    g = click(D, mat, .05 * sd, rng(F.seed, 24, s_, sd), 3 + 1.6 * s_)
                    y = fftconvolve(train, g)
                    y[:len(y) - F.n] += y[F.n:]
                    tex += D.pan(y[:F.n], (-.85, 0, .85)[sd])
            rms = lambda a: np.sqrt((a ** 2).mean() + 1e-20)
            tg = rms(bus.dry) / rms(tex) * .38 * min(1.0, len(rest) / 600) ** .35
            bus.dry += tex * tg; bus.room += tex * tg * .12
        # level by ear-independent numbers: the loudest half second of the group is fixed, whatever the count
        e = uniform_filter1d((bus.dry ** 2).sum(0), D.n_of(.5), mode='wrap')
        g = (.165 if group == 'model' else .080) / np.sqrt(e.max() + 1e-20)
        b.dry += bus.dry * g; b.room += bus.room * g


def floor_cue(F, b):
    """Plinth tiles that run out with the ripple: quiet small ticks, a few per 32nd."""
    D = F.D; st = F.st
    idx = np.flatnonzero(st['group'] == 'floor')
    if not len(idx):
        return
    idx = idx[np.argsort(st['t'][idx], kind='stable')]
    t0 = float(st['t'][idx[0]]); span = max(.25, float(st['t'][idx[-1]]) - t0)
    used, bank = {}, {}
    for i in idx:
        t = float(st['t'][i]); slot = int(round(t / (F.beat / 8)))
        used[slot] = used.get(slot, 0) + 1
        if used[slot] > 3:
            continue
        u = (t - t0) / span
        key = (F.tones(t, 74, 12)[min(11, int(u * 6) + used[slot] - 1)], str(st['stuff'][i]))
        if key not in bank:
            bank[key] = click(D, key[1], .12, rng(F.seed, 25, key[0]), key[0] - 74)
        g_ = (.20 + .16 * st['w'][i]) * (1 - .35 * u); b.put(bank[key], t, g_, float(st['pan'][i]) * .85, .2); b.put(bank[key], t + F.hop, g_ * .4, float(st['pan'][i]) * .85, .2)


def cues(F):
    """Everything except rewind and the air of the camera."""
    D = F.D; b = Bus(F)
    hinges = 0
    lamps = 0
    for idx, e in enumerate(F.ev):
        t, k, w, p = e['t'], e['k'], float(e.get('w', .5)), float(e.get('pan', 0.))
        d = float(e.get('d', 0) or 0); num = int(e.get('n', 1) or 1); r = rng(F.seed, 31, idx)
        if k == 'shiver':
            d = d or .9; x = 0.; j = 0
            while x < d - .03:
                u = x / d
                b.put(voice(D, hz(F.tones(t, 62)[j % 3]), F.stuff, .12, rng(F.seed, 32, j), .18, .5 + .5 * u), t + x, .05 + .13 * u, .35 * (-1) ** j, .2)
                x += F.beat / 4 * (1 - .72 * u); j += 1
            m = D.n_of(d); hum = D.sine(hz(F.tones(t, 38)[0]), m) + .5 * D.sine(hz(F.tones(t, 38)[0]) * 2.01, m)
            b.put(D.norm(hum * np.linspace(0, 1, m) ** 1.5 * (1 + .5 * D.sine(np.linspace(9, 22, m)))) * D.fade(np.ones(m), .02, .03), t, .16, 0, .1)
        elif k == 'hop':
            x = air(D, .42, .14, r, 300, 1900, hz(F.tones(t, 57)[0]), -.35)
            b.put(x, t - .04, .24, p, .2)
            b.put(punch(D, 90, 170, .12), t, .14, p, .1)
        elif k == 'slam':
            lock(F, b, t, max(w, .92), p * .3, 0, F.stuff, True, .8, .30, .10, idx)
            b.put(puff(D, .7, r), t, .30, 0, .2); b.put(boing(D, 92, .55, r), t + .01, .20, 0, .05); [b.put(drop(D, f_, r), t + .16 + .11 * j, .10, (-1) ** j * .6, .3) for j, f_ in enumerate((620, 900, 760))]
            for j, x_ in enumerate((.185, .37)): b.put(click(D, F.stuff, .6 - .3 * j, r, 3 * j), t + x_, .22 - .10 * j, 0, .1)
        elif k == 'word_hit':
            d = d or .3
            for j in range(max(1, num)):
                u = j / max(1, num - 1) if num > 1 else 0
                tm = t + d * u * .8
                b.put(voice(D, hz(F.tones(tm, 62)[j % 8]), F.stuff, .3, rng(F.seed, 33, idx, j), .7), tm, .24, -.6 + 1.2 * u, .28)
                b.put(punch(D, 210, 95, .09), tm, .10, -.3 + .6 * u, .05)
                b.put(click(D, F.stuff, .45, rng(F.seed, 48, idx, j), 2 * j), tm, .42, -.6 + 1.2 * u, .12); b.put(click(D, F.stuff, .2, rng(F.seed, 49, idx, j), 2 * j + 3), tm + F.hop * .9, .18, -.6 + 1.2 * u, .12)
        elif k == 'word_out':
            for j in range(max(1, num)): b.put(click(D, F.stuff, .25, rng(F.seed, 47, idx, j), 6 - 3 * j), t + (d or .28) * j / max(1, num), .20, -.5 + j / max(1, num), .15)
            b.put(puff(D, .25, r), t, .10, 0, .1)
        elif k == 'letter':                                                        # a brass letter lands: thud, ring, wobble, and a second small touch after its hop
            b.put(air(D, .30, .27, r, 500, 3200, 240 + 14 * num, -.2), t - .29, .10 + .06 * w, p, .1)
            lock(F, b, t, .42 + .35 * w, p, 0, 'metal', False, .9, .22, .10, idx); b.put(voice(D, hz(F.tones(t, 62)[num % 8]), 'metal', .35, r, .9, .6), t, .15, p, .3); b.put(boing(D, 150 + 9 * num, .35, r), t + .01, .12, p, .05)
            b.put(click(D, 'metal', .30, r, 5 + num % 5), t + .26, .24, p, .15)
        elif k == 'letters_home':
            for j in range(max(1, num)): x_ = t + (d or .5) * j / max(1, num); b.put(click(D, 'metal', .3, rng(F.seed, 61, idx, j), 8 - j), x_ - .09, .22, -.5 + j / max(1, num), .15); b.put(air(D, .5, .40, rng(F.seed, 62, idx, j), 300, 2600, 200 + 22 * j, .4), x_, .09, .4 - .8 * j / max(1, num), .15); b.put(drop(D, 520 + 45 * j, rng(F.seed, 63, idx, j)), x_ + .50, .13, 0, .2)
        elif k == 'tick': b.put(click(D, F.stuff, .06 + .22 * w, r, 5 + (num % 5) * 2 - 6 * w), t, .05 + .24 * w * w, p, .12)
        elif k == 'pop': b.put(boing(D, 190, .4, r, .5), t, .34 * w, p, .15); b.put(puff(D, .4, r, 260, 1700), t, .40 * w, p, .2); b.put(drop(D, 380, r), t + .02, .30 * w, p, .2)
        elif k == 'wings': p1 = float(e.get('pan1', p)); x = wings(D, d or 1., num, r); b.put(x * np.stack([np.linspace(1 - p, 1 - p1, x.shape[1]), np.linspace(1 + p, 1 + p1, x.shape[1])]) * .6, t, .62 * w, 0, .2)
        elif k == 'burner': b.put(burner(D, d or .8, r), t, .62 * w, p, .22, .1); b.put(click(D, 'metal', .3, r, -3), t - .03, .24 * w, p, .1); b.put(punch(D, 95, 55, .3), t, .18 * w, p, .1)
        elif k == 'rotor': b.put(rotor(D, d or 2., float(e.get('near', .6 * (d or 2.))), r), t, .30 * w, p, .12)
        elif k == 'grab': b.put(click(D, 'metal', .55, r, -2), t, .50 * w, p, .15); b.put(click(D, 'metal', .3, r, 4), t + .07, .34 * w, p, .15)
        elif k == 'release': b.put(click(D, 'metal', .4, r, 5), t, .50 * w, p, .15); b.put(air(D, .3, .06, r, 400, 2600, 210, .3), t, .14 * w, p, .1)
        elif k == 'gear':
            for j in range(num): u = (j + .5) / num; q = .5 - np.sin(np.arcsin(1 - 2 * u) / 3); b.put(click(D, 'metal', .16 + .1 * (j % 4 == 0), rng(F.seed, 51, idx, j), 5 + 4 * np.sin(np.pi * u) + (3 if j % 4 == 0 else 0)), t + (d or 1.) * q, .30 * w, p, .16)
            m_ = D.n_of(d or 1.); v_ = np.sin(np.linspace(0, np.pi, m_)); b.put(D.fade(D.norm(D.sine(70 + 60 * v_) + .5 * D.sine(141 + 122 * v_) + .25 * D.filt(r.standard_normal(m_), 'bp', 900, 1.)) * v_, .02, .04), t, .08 * w, p, .15)
        elif k == 'gear_lock': lock(F, b, t, .62 * w + .2, p, 0, 'metal', False, .9, .28, .1, idx); b.put(click(D, 'metal', .3, r, 7), t + F.hop * .8, .26 * w, p, .2); b.put(boing(D, 150, .35, r), t, .10 * w, p, .05)
        elif k == 'chain': [b.put(click(D, 'metal', .10, rng(F.seed, 52, idx, j), 9 + 3 * (j % 3)), t + .09 * j + .03 * r.random(), .20 * w * .8 ** j, p, .3) for j in range(6)]
        elif k == 'lantern': m_ = F.tones(t, 69, 14)[(num * 5) % 14]; b.put(voice(D, hz(m_), 'glass', .15, r, .8, .8), t + .02, .13 * w, p, .35, .3); b.put(puff(D, .34, r, 300, 1200), t, .22 * w, p, .2); b.put(click(D, 'plastic', .2, r, (num * 5) % 9), t, .20 * w, p, .15)
        elif k == 'hinge':
            c = creak(D, .11, 700 * 2 ** (hinges / 6), r)
            b.put(c, t - len(c) / D.SR - .012, .10, p, .12)
            lock(F, b, t, .30 + .09 * hinges, p, hinges, F.stuff, False, .5, .24, 0, idx)
            for j, x_ in enumerate((.125, .25)): b.put(click(D, F.stuff, .45 - .2 * j, r, 2 * hinges + 3 + 2 * j), t + x_, .30 - .14 * j, p, .12)       # the side slaps down and bounces
            b.put(puff(D, .22, r), t, .12, p, .1)
            hinges += 1
        elif k == 'flat':
            x = air(D, .5, .06, r, 200, 900, 70, .2); b.put(x, t - .06, .20, 0, .3)
            lock(F, b, t, max(w, .72), 0, 0, F.stuff, True, .7, .28, .1, idx); b.put(puff(D, .6, r), t, .24, 0, .2); b.put(boing(D, 118, .45, r), t, .16, 0, .05)
        elif k == 'ripple':
            if (F.st['group'] == 'floor').any():                                              # the tiles themselves sound
                continue
            d = d or 1.0; steps = int(np.clip(num if num > 1 else d / (F.beat / 8), 6, 32))
            for j in range(steps):
                u = j / steps; tm = t + d * u
                m = F.tones(tm, 69, 20)[int(u * 9) + (j % 3)]
                b.put(voice(D, hz(m), F.stuff, .1, rng(F.seed, 35, j), .35), tm, .20 * (1 - .55 * u), (-1) ** j * (.1 + .85 * u), .25)
        elif k == 'last':
            lock(F, b, t, 1.0, p * .2, 0, F.stuff, True, 1.0, .32, .25, idx); b.put(puff(D, 1.1, r), t, .34, 0, .3); b.put(boing(D, 78, .9, r, .45), t, .30, 0, .08)
            for j, x_ in enumerate((F.hop, F.hop * 1.55)): b.put(click(D, 'metal', .8 - .4 * j, r, 5 * j), t + x_, .34 - .16 * j, 0, .25)
        elif k == 'select':
            tones = F.tones(t, 86, 4)
            for j, m in enumerate(tones):
                b.put(voice(D, hz(m), 'glass', .05, rng(F.seed, 37, j), .28, 1.2), t + .014 * j, .15, -.45 + .3 * j, .2, .1)
        elif k == 'lamp':
            j = lamps; lamps += 1
            m = F.tones(t, 74, 12)[j % 10]
            b.put(click(D, 'plastic', .5, r, 2 * j), t, .40, p, .12); b.put(voice(D, hz(m), 'glass', .3, r, .5, .7), t + .012, .10, p, .3, .15)
            b.put(punch(D, 240, 110, .08), t, .08, p, .05)
        elif k == 'whoosh':
            d = d or 1.0; pk = .6 * d; p1 = float(e.get('pan1', -p))
            x = air(D, d, pk, r, 320, 2900, hz(F.tones(t, 57)[1]))
            pc = np.interp(np.linspace(0, 1, len(x)), [0, 1], [p, p1])
            b.put(D.pan(x, pc), t - pk, .26 + .22 * w, 0, .22)
            b.put(punch(D, 80, 45, .35), t, .14 * w, 0, 0)
        elif k == 'pass':
            x = air(D, .55, .24, r, 500, 3600, hz(F.tones(t, 62)[2]), .42)
            side = p if abs(p) > .05 else (.7 if idx % 2 else -.7)
            b.put(D.pan(x, np.linspace(side, -side * .4, len(x))), t - .24, .22 + .2 * w, 0, .15)
            b.put(punch(D, 120, 52, .18), t, .16, side * .3, .05)
        elif k == 'sky':
            x = air(D, 1.6, .5, r, 240, 3400, 110, .15); b.put(np.stack([x, np.roll(x, D.n_of(.011))]) * .75, t - .5, .24, 0, .1)
            for j, m in enumerate(F.tones(t, 74, 5)):
                b.put(voice(D, hz(m), 'glass', .5, rng(F.seed, 38, j), 1.6, .5), t + .07 * j, .085, -.8 + .4 * j, .3, .4)
        elif k == 'title_lock':
            lock(F, b, t, max(w, .75), p * .3, 0, F.stuff, True, 2.0, .3, .35, idx)
            b.put(boing(D, 104, .7, r, .4), t, .24, 0, .08); b.put(puff(D, .6, r), t, .2, 0, .2); [b.put(click(D, 'metal', .5 - .2 * j, r, 7 + 5 * j), t + F.hop * (1 + .55 * j), .30 - .14 * j, 0, .25) for j in range(2)]
        elif k == 'hinge_back':
            j = max(0, 5 - int(e.get('n', 1) or 1))
            c = creak(D, .1, 900 * 2 ** (-j / 6), r)[::-1]
            b.put(c, t - len(c) / D.SR - .012, .09, p, .1)
            lock(F, b, t, .46, p, max(0, int(e.get('n', 1) or 1) - 1), F.stuff, False, .6, .14, 0, idx)
        elif k == 'cube':
            y = voice(D, hz(F.tones(t, 50)[0]), F.stuff, .85, r, .55)
            b.put(y, t, .40, 0, .05); b.put(click(D, F.stuff, .9, r), t, .55, 0, .1); b.put(puff(D, .7, r), t, .28, 0, .2); b.put(boing(D, 96, .5, r), t, .22, 0, .05); [b.put(click(D, F.stuff, .5 - .2 * j, r, 3 + 3 * j), t + .185 * (j + 1), .22 - .1 * j, 0, .1) for j in range(2)]
            b.put(punch(D, 170, 52, .26), t, .55, 0, 0)
            k_ = D.n_of(.014); b.put(D.norm(D.filt(r.standard_normal(k_), 'hp', 1800) * D.decay(k_, .008)), t, .30, 0, .04)
    floor_cue(F, b)
    stones_cue(F, b)
    wave_cue(F, b)
    return b


def wave_cue(F, b):
    D = F.D; t = F.t_wave; d = F.d_wave; r = rng(F.seed, 41)
    if not any(e['k'] == 'wave' for e in F.ev):
        return
    k = D.n_of(.05); c = np.stack([r.standard_normal(k), r.standard_normal(k)]) * D.decay(k, .03)
    b.put(D.norm(D.filt(c, 'hp', 1200)), t, .42, 0, .2, .5)
    b.put(punch(D, 150, 55, .4, .05, 2.6), t, .40, 0, 0)
    b.put(punch(D, 105, hz(CH['D'][0] - 12), 1.1, .16, 1.7), t, .24, 0, 0)                  # sub drop to D1
    b.put(puff(D, 1.2, r, 200, 2600), t, .40, 0, .3); b.put(boing(D, 70, .9, r, .4), t, .26, 0, .08)
    x = air(D, d + .9, d * .72, r, 260, 5200, 210., .12); b.put(np.stack([x, np.roll(x, D.n_of(.013))]) * .8, t, .42, 0, .25)
    steps = int(d / (F.beat / 16))
    for j in range(steps):
        u = (j / steps) ** .8; b.put(click(D, ('stone', 'glass', 'metal')[j % 3], .10 + .1 * (j % 2), rng(F.seed, 43, j), 14 * u + (0, 4, 7, 2)[j % 4]), t + d * u, .15 + .16 * np.sin(np.pi * u), -.9 + 1.8 * u, .22, .12)
    n = D.n_of(3.2)                                                                          # metallic wash of light
    wash = np.stack([D.resonate(D.filt(rng(F.seed, 44, ch).standard_normal(n) * D.decay(n, 1.6), 'hp', 3000), [3520, 4699, 5920, 7040, 8870], [.12] * 5, [1, .8, .7, .5, .4]) for ch in range(2)])
    b.put(D.fade(D.norm(wash), .004, .5), t, .14, 0, .1, .3)
    for j in range(70):                                                                    # glints over the scene until the way back
        q = rng(F.seed, 46, j); x_ = t + .4 + (F.t_rew - t - .6) * q.random() ** 1.7; b.put(click(D, 'glass', .0, q, q.uniform(6, 16)), x_, .035 + .05 * q.random(), q.uniform(-.9, .9), .5, .3)


def camera_air(F, b):
    D = F.D
    sp = np.asarray(F.E.get('speed') or [0.], float); nr = np.asarray(F.E.get('near') or [0.], float)
    fps = float(F.E.get('fps', 60))
    t = np.arange(F.n) / D.SR
    curve = lambda a: uniform_filter1d(np.interp(t * fps, np.arange(len(a)), a, period=max(len(a), F.sec * fps)), D.n_of(.12), mode='wrap')
    s = np.clip(curve(sp), 0, 1); q = np.clip(curve(nr), 0, 1)
    if s.max() < .01:
        return
    d = uniform_filter1d(np.gradient(uniform_filter1d(s, D.n_of(.25), mode='wrap')) * D.SR, D.n_of(.1), mode='wrap')
    shift = 1 + .28 * np.tanh(d * 1.2)                                                     # rising while it gathers speed, falling after
    r = rng(F.seed, 51)
    out = np.zeros((2, F.n))
    for ch in range(2):
        nz = r.standard_normal(F.n)
        mid = D.sweep(nz, 'bp', (280 + 1900 * s ** 1.3 + 500 * q) * shift * (1 + .06 * np.sin(2 * np.pi * (.7 + .2 * ch) * t)), 1.0, 512)
        low = D.sweep(r.standard_normal(F.n), 'lp', 120 + 380 * q * s, .8, 512)
        out[ch] = mid * (.25 * s ** 1.6 * (.5 + .7 * q)) + low * (.55 * s * q)
    lean = .35 * np.sin(2 * np.pi * np.cumsum(s) / D.SR / 4.0) * q
    out[0] *= 1 - lean; out[1] *= 1 + lean
    tone = D.sine((hz(62) + 140 * s) * shift) * s ** 3 * q * .025
    out += tone * .7
    b.add(b.dry, out, 0, .40); b.add(b.room, out, 0, .06)
    # wind once outside
    on = np.clip((t - F.t_sky) / 1.2, 0, 1) * np.clip((F.t_rew - t) / .4, 0, 1)
    if on.any():
        w = np.stack([D.sweep(rng(F.seed, 52, ch).standard_normal(F.n), 'bp', 520 + 260 * np.sin(2 * np.pi * (.31 + .09 * ch) * t + ch) + 140 * np.sin(2 * np.pi * 1.3 * t), .7, 512) for ch in range(2)])
        b.add(b.dry, w * on * (.8 + .2 * np.sin(2 * np.pi * .47 * t)), 0, .035)


def backwards(F, x):
    """x (the film so far) read backwards from just before the rewind to the first slam, faster and faster."""
    D = F.D; m = D.n_of(F.d_rew); u = np.linspace(0, 1, m)
    src0, src1 = F.t_rew - .05, F.t_slam
    hole = F.t_wave - F.t_last                                                               # the gap before the wave is left out
    pos = (src0 - hole - (src0 - hole - src1) * (.22 * u + .78 * u ** 2.4))                  # speed rises
    pos = np.where(pos > F.t_last - .02, pos + hole, pos) * D.SR
    y = np.stack([np.interp(pos, np.arange(F.n), x[ch]) for ch in range(2)])
    cut = np.interp(u, [0, .5, 1], [9000, 13000, 16000])
    y = D.sweep(y, 'lp', cut, .7, 256)
    e = np.sqrt(uniform_filter1d((y ** 2).sum(0), D.n_of(.25)) + 1e-12)                       # evens the pieces, then swells
    y = y / np.maximum(e, np.percentile(e, 60)) * (.28 + .72 * u ** 1.6)
    return y / np.abs(y).max()


def rewind_cue(F, b, source):
    D = F.D
    if not any(e['k'] == 'rewind' for e in F.ev):
        return
    t, d = F.t_rew, F.d_rew; r = rng(F.seed, 61)
    y = backwards(F, source)
    stop = max(.2, min(d, F.t_cube - t) - .06)
    y = D.fade(y[:, :D.n_of(stop)], .08, .025)
    b.put(y, t, .55, 0, .12)
    m = y.shape[1]; u = np.linspace(0, 1, m)
    f = 1500 * (110 / 1500) ** u
    sw = D.sine(f * (1 + .012 * np.sin(2 * np.pi * np.cumsum(5 + 26 * u) / D.SR))) + .4 * D.sine(f * 1.498)
    b.put(D.fade(sw * (.25 + .75 * u), .1, .02), t, .03, 0, .25)
    nz = D.sweep(r.standard_normal(m), 'bp', f * 2.5, 5., 192)
    b.put(np.stack([nz, np.roll(nz, D.n_of(.013))]) * D.fade(.3 + .7 * u, .1, .02), t, .075, 0, .15)
    s = suck(D, min(1.1, stop), r, 250, 7000)
    b.put(np.stack([s, np.roll(s, D.n_of(.007))]) * .75, t + stop - len(s) / D.SR, .34, 0, .05)
    st = F.st; back = (F.E.get('back') or [])
    for j, (x_, w_, p_) in enumerate(back[::max(1, len(back) // 420)]):                       # every stone clicks as it leaves its place
        b.put(click(D, F.stuff, .05 + .5 * w_, rng(F.seed, 64, j % 24), 10 - 14 * (x_ - t) / max(.1, d)), x_, .10 + .20 * w_, p_, .14)
    # a ticking that runs backwards: each tick swells and stops
    x = stop; j = 0; gap = .03
    while x > .12:
        g = voice(D, hz(F.tones(t, 69, 12)[j % 9]), F.stuff, .1, rng(F.seed, 62, j), .25)[::-1]
        if all(abs(t + x - e['t']) > .06 for e in F.ev if e['k'] == 'hinge_back'):          # a swelling tick ends sharp: not beside a contact
            b.put(g, t + x - len(g) / D.SR, .13 * (x / stop) + .03, .6 * np.sin(j * 1.9), .08)
        x -= gap; gap *= 1.13; j += 1


def gate(F, x):
    """The breath of silence before the wave."""
    D = F.D
    if not any(e['k'] == 'hush' for e in F.ev) or F.t_wave <= F.t_hush:
        return x
    a, z = D.n_of(F.t_hush), D.n_of(F.t_wave)
    g = np.ones(F.n); k = min(D.n_of(.09), (z - a) // 2)
    g[a:a + k] = .5 + .5 * np.cos(np.linspace(0, np.pi, k))
    g[a:a + k] = .006 + .994 * g[a:a + k]
    g[a + k:z - 48] = .006
    g[z - 48:z] = np.linspace(.006, 1, 48)
    return x * g


def dip(F, kinds=('slam', 'hinge', 'flat', 'last', 'title_lock', 'hinge_back', 'cube'), depth=.7, hold=.05):
    """Gain curve: makes room 35 ms before a contact and `hold` s after it, so the contact reads."""
    D = F.D; g = np.ones(F.n)
    for e in F.ev:
        if e['k'] in kinds:
            a, k, m = D.n_of(.01), D.n_of(hold + .025), D.n_of(.12)
            shape = np.r_[np.linspace(1, 1 - depth, a), np.full(k, 1 - depth), np.linspace(1 - depth, 1, m)]
            idx = (D.n_of(e['t'] - .035) + np.arange(len(shape))) % F.n
            g[idx] = np.minimum(g[idx], shape)
    return g


def effects_raw(F):
    D = F.D
    b = cues(F)
    wind = Bus(F); camera_air(F, wind)
    so_far = space_of(F, b) + space_of(F, wind) * dip(F)
    r = Bus(F)
    rewind_cue(F, r, so_far)
    x = gate(F, so_far + space_of(F, r) * dip(F, depth=.75, hold=.09))
    if any(e['k'] == 'hush' for e in F.ev) and F.t_wave - F.t_hush > .2:                        # one small breath in
        s = suck(D, min(.22, F.t_wave - F.t_hush - .1), rng(F.seed, 63), 900, 5000)
        g = Bus(F); g.put(np.stack([s, np.roll(s, 211)]) * .7, F.t_wave - len(s) / D.SR, .022, 0, 0); x = x + g.dry
    return circ(lambda y: D.filt(y, 'hp', 30), x)


# ---------------------------------------------------------------- master
def true_peak(x):
    return float(np.abs(resample_poly(x, 4, 1, axis=-1)).max())


def limiter(x, ceil):
    """Look-ahead peak limiter on the 4x oversampled peak, circular, no make-up gain."""
    up = np.abs(resample_poly(np.concatenate([x[:, -2048:], x, x[:, :2048]], 1), 4, 1, axis=-1)).max(0)
    pk = up[: len(up) // 4 * 4].reshape(-1, 4).max(1)[2048:2048 + x.shape[1]]
    need = np.minimum(1.0, ceil / (pk + 1e-12))
    g = minimum_filter1d(need, 481, mode='wrap')
    slow = uniform_filter1d(minimum_filter1d(need, 4801, mode='wrap'), 2401, mode='wrap')      # a slow hand under the fast one
    g = np.minimum(uniform_filter1d(g, 241, mode='wrap'), .5 * slow + .5)
    g = uniform_filter1d(minimum_filter1d(g, 97, mode='wrap'), 97, mode='wrap')
    return x * g


def mid_side(D, x):
    """Mono low end: the side is high-passed."""
    m = (x[0] + x[1]) / 2; s = (x[0] - x[1]) / 2
    s = circ(lambda y: D.filt(D.filt(y, 'hp', 140), 'hp', 140), s)
    return np.stack([m + s, m - s])


def render(E):
    F = Film(E); D = F.D
    mix = mid_side(D, effects_raw(F))
    g = D.db(TARGET_LUFS - D.loudness(mix))
    for _ in range(4):
        y = limiter(circ(lambda v: soft(v), mix * g), D.db(CEIL_DB))
        g *= D.db(TARGET_LUFS - D.loudness(y))
    y = limiter(soft(mix * g), D.db(CEIL_DB))
    tp = true_peak(y)
    k = min(1.0, D.db(CEIL_DB) / tp)
    return y * k


def soft(x, knee=.55):
    """Untouched below the knee, rounded above it: takes the single spikes before the limiter."""
    a = np.abs(x)
    return np.where(a <= knee, x, np.sign(x) * (knee + (1 - knee) * np.tanh((a - knee) / (1 - knee))))


def effects(E):
    F = Film(E)
    return mid_side(F.D, effects_raw(F))


def make(E, out_wav):
    import soundfile
    D = dsp(); mix = render(E); mix = mix * min(1.0, D.db(CEIL_DB) / (np.abs(mix).max() + 1e-12)); soundfile.write(out_wav, mix.T, D.SR, subtype='PCM_24'); n = len((E.get('stones') or {}).get('t', []))
    return f'sound: {len(E.get("ev", []))} cues, {n} stones with a click and a hop each, no music, {D.loudness(mix):.1f} LUFS, true peak {20 * np.log10(true_peak(mix)):.1f} dBTP'


if __name__ == '__main__':
    with open(sys.argv[1], encoding='utf-8') as f:
        print(make(json.load(f), sys.argv[2]))
