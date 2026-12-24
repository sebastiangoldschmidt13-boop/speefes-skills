"""Make an own, original track in code on the beats of a song map, so a film can be posted where a chart song cannot be added.

  own_track.py song.json track.wav [--style hardtekk|phonk] [--title "NAME - TITLE (Hardtekk)"] [--take N]
               --plan plan.json     also writes plan.own.json: the same film with this track and its name in the end credit
  own_track.py styles               the styles in one line each

It reads only tempo, bars, kick places, kick strength and how full each bar is. Melody, sound, chords and words of the named song are not in the map,
so they cannot be copied; its name is never read. Same map, style, title and take: same file. Another take: another hook, key and bass line.
track.json beside the wav keeps the title: beat_edit.py draws it in the end credit and lays the track at the first picture.
Exit code 0: done. 1: the map cannot be used. 2: a file or program is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, hashlib, json, os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.dont_write_bytecode = True
import edit_sound as S
LUFS, PEAK, HARD, TAIL = -14., -1.5, .45, 4.                                     # loudness of the file, highest true peak, from this strength a hit is a kick, seconds that ring over the end
MINOR = (0, 2, 3, 5, 7, 8, 10); DARK = (0, 1, 3, 5, 7, 8, 10)
# A hook is two bars of sixteenths: (step, length, scale degree). Written for this tool. Chords: scale degree of the bass for each two bars.
STYLES = {
    'hardtekk': dict(say='distorted kick, rolling bass, screaming saw hook', scale=DARK, roots=(41, 42, 43, 44), lead=24, chords=((0, 0, 5, 6), (0, 3, 0, 1), (0, 5, 3, 6)), hooks=(
        ((0, 3, 0), (3, 3, 4), (6, 2, 3), (8, 2, 4), (11, 3, 7), (14, 2, 5), (16, 3, 4), (19, 3, 3), (22, 2, 1), (24, 4, 0), (28, 2, 1), (30, 2, 3)),
        ((0, 2, 7), (2, 1, 7), (4, 2, 5), (6, 3, 4), (10, 2, 3), (12, 4, 4), (16, 2, 7), (18, 1, 7), (20, 2, 8), (22, 3, 5), (26, 2, 4), (28, 4, 1)),
        ((0, 6, 0), (6, 2, 1), (8, 6, 3), (14, 2, 4), (16, 3, 5), (19, 3, 4), (22, 2, 3), (24, 3, 1), (27, 5, 0)))),
    'phonk': dict(say='cowbell hook, sliding 808, clap, tape', scale=MINOR, roots=(40, 41, 42, 45), lead=24, chords=((0, 0, 5, 4), (0, 6, 5, 6), (0, 0, 3, 4)), hooks=(
        ((0, 2, 7), (3, 2, 7), (6, 2, 9), (8, 2, 8), (10, 1, 7), (11, 3, 4), (14, 2, 6), (16, 2, 7), (19, 2, 7), (22, 2, 11), (24, 2, 9), (26, 2, 8), (28, 2, 6), (30, 2, 4)),
        ((0, 1, 4), (2, 1, 4), (3, 2, 7), (6, 2, 6), (8, 1, 4), (10, 1, 4), (11, 2, 8), (14, 2, 7), (16, 1, 4), (18, 1, 4), (19, 2, 9), (22, 2, 8), (24, 3, 7), (27, 3, 6), (30, 2, 5)),
        ((0, 3, 9), (3, 3, 8), (6, 2, 7), (8, 4, 4), (12, 2, 6), (14, 2, 7), (16, 3, 9), (19, 3, 11), (22, 2, 9), (24, 2, 8), (26, 2, 7), (28, 4, 8))))}
hz = lambda m: 440. * 2 ** ((np.asarray(m) - 69) / 12)


class Map:
    """The song map as a composer needs it: q counts eighth notes from the first picture."""
    def __init__(s, m, style, take=0):
        if style not in STYLES: raise ValueError(f"no style called '{style}': " + ', '.join(STYLES))
        need = ('bpm', 'build', 'bars', 'hits')
        if any(k not in m for k in need) or not 60 <= m['bpm'] <= 260 or m['bars'] < 1: raise ValueError('not a song map of song_map.py')
        s.e = 30 / m['bpm']; s.B = m['build'] * 8; s.E = s.B + m['bars'] * 8; s.sec = s.E * s.e; s.build = m['build']; s.bars = m['bars']; s.hits = sorted((int(q), float(v)) for q, v in m['hits'] if 0 <= q < s.E)
        s.kicks = [(q, min(1.2, v)) for q, v in s.hits if q >= s.B and v > HARD]
        if not s.kicks: raise ValueError('the map has no kick after the drop')
        fact = json.dumps([m['bpm'], m['build'], m['bars'], s.hits, style, take]); s.rng = np.random.default_rng(int.from_bytes(hashlib.sha256(fact.encode()).digest()[:8], 'big')); s.st = STYLES[style]; s.style = style; r = s.rng
        s.root = int(r.choice(s.st['roots'])); s.hook = s.st['hooks'][int(r.integers(len(s.st['hooks'])))]; s.chords = s.st['chords'][int(r.integers(len(s.st['chords'])))]
        w = [float(v) for v in (m.get('bass') or [])[s.build:s.build + s.bars]]; w += [1.] * (s.bars - len(w)); top = max(w) or 1; low = [i for i in range(4, s.bars) if w[i] < .62 * top]
        s.turn = low[0] if low else max(4, s.bars // 2 // 2 * 2) if s.bars >= 8 else s.bars      # the bar after the drop where the second part starts
        s.rest = range(s.turn, min(s.turn + 2, s.bars - 2))                      # two bars of break, then everything comes back
        s.fills = {s.turn - 1, s.bars - 1}

    def note(s, d, octave=0): k = len(s.st['scale']); return s.root + s.st['scale'][d % k] + 12 * (d // k + octave)
    def bass(s, bar): return s.note(s.chords[(bar // 2) % len(s.chords)])        # bar counts from the drop


# ---------------------------------------------------------------- instruments. All start at zero and end at zero
def kick(D, f, v, room, r, hard):
    """Low body and dirty body are two layers, so the low end stays clean while the middle screams."""
    n = D.n_of(min(.42 if hard else .30, room)); p = D.glide(n, 330 if hard else 210, f, .016 if hard else .022); env = D.decay(n, .75 if hard else .42) * D.attack(n, .0008); low = D.sine(p) * env
    dirt = D.filt(D.drive(low * (1.1 if hard else .9), 9 if hard else 4), 'hp', 95); dirt = D.filt(D.filt(dirt, 'peak', 240, 1., 4), 'lp', 7200 if hard else 4200); tick = D.filt(D.noise(n, r), 'hp', 2600) * D.decay(n, .022) * D.attack(n, .0004)
    return D.fade(D.norm(D.filt(D.drive(low, 1.8), 'lp', 150) * .95 + dirt * (.62 if hard else .34) + tick * (.10 if hard else .16)), 0, .02) * v


def bass_roll(D, f, sec, v):
    n = D.n_of(sec); x = D.saw(f * 1., n) + .6 * D.saw(f * 1.006, n, .3) + .5 * D.square(f / 2, n); x = D.sweep(x, 'lp', 180 + (900 + 900 * v) * np.exp(-np.arange(n) / D.SR / .05), 1.6); return D.fade(D.drive(x * .5, 2.6) * D.attack(n, .003), 0, .018) * v


def sub808(D, f0, f1, sec, v):
    n = D.n_of(sec); t = np.arange(n) / D.SR; f = f1 + (f0 - f1) * np.exp(-t / .045); x = D.sine(f) * D.decay(n, 1.5) * D.attack(n, .004); return D.fade(D.filt(D.drive(x, 3.4), 'lp', 1900), 0, .03) * v


def saw_lead(D, f, sec, v, r, bright=1.):
    n = D.n_of(sec); t = np.arange(n) / D.SR; g = f * (1 - .16 * np.exp(-t / .012)) * (1 + .006 * np.sin(2 * np.pi * 6.1 * t) * np.minimum(1, t / .12)); x = np.stack([sum(D.saw(g * (1 + c), n, r.random()) for c in (-.011 * k, .002, .009 * k)) for k in (1., 1.25)]) / 3 + .35 * D.square(g / 2, n)
    x = D.sweep(x, 'lp', np.clip(700 + bright * (2600 + 4200 * v) * (.45 + .55 * np.exp(-t / .09)), 200, 15000), 1.5); return D.fade(D.drive(x, 2.8) * D.attack(n, .004), 0, min(.03, sec / 3)) * v


def cowbell(D, f, sec, v, r):
    n = D.n_of(sec); x = D.square(f, n, r.random()) + .8 * D.square(f * 1.4836, n, r.random()); x = D.filt(D.filt(x, 'bp', min(9000, f * 3.1), .6), 'hp', f * .8) + .28 * D.filt(x, 'bp', f, 1.1); env = .72 * D.decay(n, .16) + .28 * D.decay(n, .75); y = D.filt(D.drive(D.norm(x) * env, 3 + 2 * v), 'lp', 8200); return D.fade(y * D.attack(n, .0012), 0, min(.03, sec / 3)) * v


def voice(D, f, sec, v, r, vowels=((760, 1180, 2500), (420, 820, 2350))):
    """A voice-like chop: rough source through three resonances that move from one vowel to another. No words."""
    n = D.n_of(sec); t = np.arange(n) / D.SR; g = f * (1 + .05 * np.exp(-t / .03) - .03 * t / sec + .008 * np.sin(2 * np.pi * 5.3 * t)); x = D.saw(g, n, r.random()) + .5 * D.saw(g * 1.007, n, r.random()) + .12 * D.noise(n, r); u = np.minimum(1, t / (sec * .7)); y = sum(k * D.sweep(x, 'bp', a + (b - a) * u, q) for a, b, q, k in zip(*vowels, (6, 8, 9), (1, .8, .4)))
    return D.fade(D.drive(D.norm(y), 1.6) * D.attack(n, .012), 0, sec * .35) * v


def snare(D, v, r, tone=195.):
    n = D.n_of(.24); x = D.resonate(D.contact(n, .0018, r, .3), (tone, tone * 1.62, tone * 2.4), (.11, .08, .05), (1, .6, .3)); z = D.filt(D.filt(D.noise(n, r), 'hp', 1400), 'lp', 9500) * (.75 * D.decay(n, .13) + .25 * D.decay(n, .30)); return D.fade(D.drive(.8 * D.norm(x) + .75 * D.norm(z), 1.7) * D.attack(n, .0006), 0, .03) * v


def clap(D, v, r):
    n = D.n_of(.32); env = sum(np.where(np.arange(n) >= D.n_of(a), D.decay(n, k, a), 0) for a, k in ((0, .02), (.009, .02), (.019, .02), (.028, .20))); z = np.stack([D.filt(D.filt(D.noise(n, r), 'bp', 1500, .8), 'hp', 650) + .35 * D.filt(D.noise(n, r), 'hp', 5000) for _ in 'lr']); return D.fade(D.norm(z * env) * D.attack(n, .0008), 0, .04) * v


def hat(D, v, r, length=.05):
    n = D.n_of(max(.05, length * 1.4)); m = sum(D.square(f, n, r.random()) for f in (3170., 4310., 5230., 6110., 7450., 8890.)) / 6; x = D.filt(.6 * m + .8 * D.noise(n, r) * .4, 'hp', 7600); return D.fade(x * D.decay(n, length) * D.attack(n, .0006), 0, .01) * v


def crash(D, sec, r): n = D.n_of(sec); z = np.stack([D.filt(D.noise(n, r), 'hp', 3200) for _ in 'lr']); return D.fade(z * (.55 * D.decay(n, .5) + .45 * D.decay(n, sec * 1.3)) * D.attack(n, .001), 0, sec * .2)


def riser(D, sec, r, f):
    n = D.n_of(sec); u = np.arange(n) / n; z = np.stack([D.sweep(D.noise(n, r), 'bp', 350 * (26 ** u), .9 + u) for _ in 'lr']); s = D.sweep(D.saw(f * 2 ** (2 * u ** 1.6), n) + D.saw(f * 1.01 * 2 ** (2 * u ** 1.6), n, .4), 'lp', 300 * (18 ** u), 1.2); return D.fade((D.norm(z) + .5 * D.norm(s)) * u ** 1.8 * (1 - .35 * u * (np.sin(2 * np.pi * np.cumsum(4 + 14 * u) / D.SR) > 0)), .01, .012)


# ---------------------------------------------------------------- the piece
def compose(M, D):
    """One bus for every part, a little longer than the film. What rings over the end comes back at the start, so the film loops."""
    e, r = M.e, M.rng; hard = M.style == 'hardtekk'; n = round(M.sec * D.SR); part = {}; T = lambda q: q * e; six = e / 2; B, E = M.B, M.E
    def put(k, x, t, p=0.):
        b = part.setdefault(k, np.zeros((2, n + D.n_of(TAIL)))); x = np.asarray(x); D.place(b, D.pan(x, p) * 1.41 if x.ndim == 1 else x, t)
    K = {q for q, _ in M.kicks}; busy = {2 * q for q in K} | {2 * q + 1 for q in K}; Q = [q for q, _ in M.kicks] + [E]
    for (q, v), z in zip(M.kicks, Q[1:]):                                        # kicks: only where the map has them
        b = (q - B) // 8; f = float(hz(M.bass(b) - 12)); put('kick', kick(D, f, .55 + .45 * min(1, v), (z - q) * e * .96, r, hard), T(q))
        if not hard: g = float(hz(M.bass(b) - 12 + (12 if (q - B) % 16 in (11, 14, 15) else 0))); put('bass', sub808(D, float(hz(M.bass(max(0, b - 1)) - 12)) * 1.5, g, min((z - q) * e * .97, 1.3), min(1, v)), T(q))
    for b in range(M.bars):                                                      # after the drop
        q0 = B + 8 * b; rest = b in M.rest; second = b >= M.turn; last = b == M.bars - 1; fill = b in M.fills; hats = 'hats'
        for s in range(16):
            t = T(q0) + s * six; a = 2 * q0 + s; ac = (.55, .28, .8, .4)[s % 4] * r.uniform(.88, 1.08)
            if last and s >= 14: break                                           # the last eighth belongs to the first picture again
            if hard and not rest and a not in busy: put('bass', bass_roll(D, float(hz(M.bass(b))), six * .92, (.7, .62, 1., .75)[s % 4]), t)
            if not rest or s % 4 == 2: put(hats, hat(D, ac, r), t + r.uniform(0, .002), (-.25, .2)[s % 2])
            if s % 4 == 2 and not rest: put(hats, hat(D, .75, r, .16), t, .1)
            if not hard and not rest and b % 4 == 3 and s in (12, 13): [put(hats, hat(D, .4 + .15 * j, r), t + j * six / 3, -.3 + .3 * j) for j in range(3)]
        for q in ((2, 6) if not rest else (4,)): put('snare', clap(D, 1., r), T(q0 + q)); hard or put('snare', snare(D, .55, r, 180), T(q0 + q))
        if fill: [put('snare', snare(D, .35 + .55 * j / 7, r, 180 + 14 * j), T(q0 + 4) + j * six, -.3 + .6 * (j % 2)) for j in range(6 if last else 8)]
        two = b % 2 * 16                                                         # the hook runs over two bars and changes its end every second time
        for s, ln, d in M.hook:
            if not two <= s < two + 16 or (last and s - two >= 14) or (rest and hard and s % 8 and ln < 3): continue
            up = 2 if (b // 2) % 2 and s >= 24 else 0; m = M.note(d + up, 0) + M.st['lead']; t = T(q0) + (s - two) * six; sec = ln * six * .94; v = (1. if s % 8 == 0 else .84) * r.uniform(.93, 1.03)
            if hard:
                if rest: put('voice', voice(D, float(hz(m - 12)), sec * 1.5, v, r), t, .15 * (-1) ** s); continue
                put('lead', saw_lead(D, float(hz(m)), sec, v, r, 1.25 if second else .9), t)
                if second: put('lead', .45 * saw_lead(D, float(hz(m + 12)), sec * .7, v, r, .8), t + .004)
            else:
                put('lead', cowbell(D, float(hz(m)), max(sec, .16), v, r), t + r.uniform(0, .004), .12 * (-1) ** s)
                if second and not rest: put('lead', .42 * cowbell(D, float(hz(m + 12)), .16, v, r), t + .003, -.3)
        if not hard and b % 2: put('voice', voice(D, float(hz(M.root + 24)), e * 1.6, 1., r), T(q0 + 5) if b % 4 == 1 else T(q0 + 3), .35 * (-1) ** (b // 2))
        if hard and b % 4 == 3 and not rest: put('voice', voice(D, float(hz(M.root + 24)), e * 1.8, 1., r, ((620, 1700, 2500), (780, 1200, 2450))), T(q0 + 5), -.2)
        if rest or not hard: ch = [M.bass(b) + 12 + x for x in (0, 7, 12, 15 if M.bass(b) == M.root else 19)]; m_ = D.n_of(8 * e); x = sum(D.saw(float(hz(c)) * (1 + y), m_, r.random()) for c in ch for y in (-.004, .005)); put('pad', D.fade(D.chorus(D.sweep(x, 'lp', (500 if not rest else 1100) + 300 * np.sin(np.arange(m_) / m_ * np.pi), .8), .4, .002, .012, .5), .02, .05), T(q0))
        if b in (0, M.turn, M.rest.stop if len(M.rest) else -1): put('air', crash(D, 1.9, r), T(q0))
    if B:                                                                        # before the drop: thin at first, then brighter and faster, then nothing for two eighths
        end = B - 2; m_ = D.n_of(end * e); u = np.arange(m_) / m_; ch = [M.root + 12, M.root + 19, M.root + 24, M.root + 27]; x = sum(D.saw(float(hz(c)) * (1 + y), m_, r.random()) for c in ch for y in (-.005, .004)); put('pad', D.fade(D.chorus(D.sweep(x, 'lp', 260 * (14 ** (u ** 1.5)), 1.), .3, .002, .013, .5), .25, .02) * (.5 + .5 * u), 0)
        for b in range(M.build):
            for s, ln, d in M.hook:
                q = 8 * b + (s - b % 2 * 16) / 2
                if not b % 2 * 16 <= s < b % 2 * 16 + 16 or q >= end - .01 or (b == 0 and M.build > 1 and s % 4): continue
                w = q / end; f = float(hz(M.note(d) + M.st['lead'])); sec = max(.14, ln * six * .9); y = saw_lead(D, f, sec, .8, r, .12 + .5 * w) if hard else cowbell(D, f, sec, .8, r); put('early', D.filt(y, 'lp', 700 * (9 ** w)) * (.55 + .45 * w), T(q), .2 * (-1) ** s)
        for q, v in M.hits:
            if q < end: put('hats', hat(D, .8, r, .09), T(q), .3)
        for q in range(0, end, 4): put('heart', D.filt(kick(D, float(hz(M.root - 12)), .8, .3, r, False), 'lp', 170), T(q))
        a = max(0, B - 16); step = 0.; q = float(a)
        while q < end - .01: w = (q - a) / max(1, end - a); put('roll', D.filt(snare(D, .25 + .75 * w, r, 170 + 90 * w), 'hp', 120 + 500 * w), T(q), .15 * (-1) ** round(q * 4)); q += 2. if w < .28 else 1. if w < .57 else .5 if w < .85 else .25
        L = min(end, 24) * e; put('air', 1.1 * riser(D, L, r, float(hz(M.root + 12))), T(end) - L)
    back = crash(D, 4 * e, r)[:, ::-1]; put('air', .5 * D.fade(back, .3, .004), T(E) - 4 * e)                             # a reversed cymbal pulls the end into the start
    return part, n


ROOM = {'snare': -13, 'lead': -15, 'voice': -9, 'air': -14, 'early': -9, 'pad': -14, 'roll': -14}
BALANCE = {'hardtekk': dict(kick=-12., bass=-18.5, lead=-14.5, hats=-22.5, snare=-19.5, voice=-18.5, pad=-24., air=-25., early=-21., heart=-22., roll=-23.), 'phonk': dict(kick=-14., bass=-14.5, lead=-14., hats=-22.5, snare=-17.5, voice=-20.5, pad=-27., air=-25., early=-19.5, heart=-22., roll=-23.)}
DUCK = {'bass': (.92, .07), 'lead': (.35, .06), 'pad': (.7, .09), 'voice': (.3, .06), 'hats': (.2, .04), 'air': (.45, .1)}


def peak(D, x):
    from scipy.signal import resample_poly
    return 20 * np.log10(np.abs(resample_poly(x, 4, 1, axis=-1)).max() + 1e-12)


def mix(M, D, part, n):
    """Set every part to its loudness, let the kick make room, close the end over the start, then one master."""
    hits = [q * M.e for q, _ in M.kicks]; ir = D.space(1.1 if M.style == 'hardtekk' else 1.5, .012, .55, 1., 7); o = np.zeros((2, n)); size = next(iter(part.values())).shape[1]; gate = np.ones(n); g0, g1, k = D.n_of((M.B - 2) * M.e), D.n_of(M.B * M.e), D.n_of(.03)
    if M.B: gate[g0:g0 + k] = np.linspace(1, 0, k); gate[g0 + k:g1] = 0; gate[:g0 + k] *= .62 + .16 * np.linspace(0, 1, g0 + k)      # the build stays smaller than the drop
    for name, x in part.items():
        if name == 'lead': x = D.pingpong(x, M.e * 1.5, .42, -13, 5); x = D.wow(x, .0004, .7, .00004, 6.) if M.style == 'phonk' else D.chorus(x, .5, .0012, .009, .25)
        x = D.filt(x, 'hp', {'kick': 30, 'bass': 34 if M.style == 'phonk' else 92, 'heart': 35}.get(name, 190))
        if name in ROOM: x = D.reverb(x, ir, ROOM[name], 350, 7500)
        if name in DUCK: x = x * D.duck(size, hits, *DUCK[name])
        y = x[:, :n].copy(); y[:, :size - n] += x[:, n:]; l = D.loudness(y)
        if np.isfinite(l): o += y * D.db(BALANCE[M.style][name] - l)
    o *= gate; two = D.compress(np.tile(o, 2), -15, 2., 12, 110)[:, n:]; two = D.filt(D.filt(np.tile(two, 2), 'highshelf', 3200, .7, 3.5), 'hp', 28)[:, n:] * (gate > 0); g = D.db(LUFS - D.loudness(two)); clip = lambda x, c: c * np.tanh(x / c); top = D.db(PEAK - .4)
    for _ in range(9): y = clip(two * g, top); g *= D.db(LUFS - D.loudness(y)); top *= min(1., D.db(PEAK - .1 - peak(D, y)))    # memoryless, so the end still fits the start
    y = clip(two * g, top); return y * min(1., D.db(PEAK - peak(D, y)))


def track(m, style='hardtekk', take=0): _, D = S.kit(); M = Map(m, style, take); part, n = compose(M, D); return mix(M, D, part, n), M, D


def side(wav): return os.path.splitext(wav)[0] + '.json'


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['styles']: [print(f'{k:10} {v["say"]}') for k, v in STYLES.items()]; return 0
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('song'); p.add_argument('wav'); p.add_argument('--style', default='hardtekk', choices=sorted(STYLES)); p.add_argument('--title', default=''); p.add_argument('--take', type=int, default=0); p.add_argument('--plan'); a = p.parse_args(argv)
    try:
        m = json.load(open(a.song, encoding='utf-8')); w = os.path.abspath(a.wav)
        if os.path.normcase(side(w)) == os.path.normcase(os.path.abspath(a.song)): raise ValueError('the track needs another name than the song map, or its .json would replace the map')
        x, M, D = track(m, a.style, a.take); import soundfile; soundfile.write(w, x.T, D.SR, subtype='PCM_24'); title = a.title or f'Own track ({a.style.capitalize()})'
        json.dump(dict(title=title, style=a.style, take=a.take, bpm=m['bpm'], drop=round(M.B * M.e, 3), seconds=round(M.sec, 4), made='own_track.py, made in code'), open(side(w), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(f"{w}: {title} | {m['bpm']} BPM, {M.sec:.2f} s, drop {M.B * M.e:.2f} s, {len(M.kicks)} kicks, second part from bar {M.turn + 1} | {D.loudness(x):.1f} LUFS, peak {peak(D, x):.1f} dBTP")
        if a.plan:
            P = json.load(open(a.plan, encoding='utf-8')); o = os.path.splitext(os.path.abspath(a.plan))[0] + '.own.json'; P['track'] = os.path.relpath(w, os.path.dirname(o)).replace('\\', '/'); json.dump(P, open(o, 'w', encoding='utf-8'), indent=1, ensure_ascii=False); print('plan  ', o)
        return 0
    except FileNotFoundError as e: print('missing:', e, file=sys.stderr); return 2
    except (OSError, ValueError, KeyError, TypeError) as e: print('stopped:', type(e).__name__, e, file=sys.stderr); return 1


if __name__ == '__main__': sys.exit(main())
