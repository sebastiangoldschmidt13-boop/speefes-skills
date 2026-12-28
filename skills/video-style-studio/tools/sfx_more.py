"""More short sound effects for explainer and gaming edits, all built from sines and noise in code. Needs numpy only.

  python sfx_more.py OUT.wav        every sound once, 0.4 s apart

MORE  name -> function(seed, length=None) -> float32 stereo (2, n) at 48 kHz. Another seed gives another take, so repeats are never identical.
      length in seconds counts for: typing, risehit, reverse, airsoft, airfast, airlow, slip, ooh, cheer.
LOUD  level of each sound, on the same scale as reel_sound.LOUD (peak of the sound in the bed, before the voice pushes the bed down).
PEAK  share of a sound that lies before its moment, so that its hit lands on the cut. 0 when not listed.
use   when to take which sound."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import sys, zlib
import numpy as np

SR = 48000
NOTE = lambda m: 440 * 2 ** ((m - 69) / 12)


# ---------- tools
def N(sec): return int(round(sec * SR))
def rng(name, seed): return np.random.default_rng([zlib.crc32(name.encode()), int(seed)])
def var(r, a): return 1 + a * r.uniform(-1, 1)                    # 1 give or take a
def step(seed, a): return 1 + a * ((3 * seed) % 7 - 3) / 3                  # the same, but evenly spread over seven takes: two takes never lie on one pitch
def decay(n, t60): return np.exp(-6.9078 * np.arange(n) / SR / t60)   # falls 60 dB in t60 seconds
def unit(x): return x / (np.abs(x).max() + 1e-12)
def sine(f): return np.sin(2 * np.pi * np.cumsum(f) / SR)
def glide(n, a, b, tau): return b + (a - b) * np.exp(-np.arange(n) / SR / tau)


def fade(x, a, b):
    """Rounded start (a seconds) and end (b seconds)."""
    x = np.array(x, float); n = x.shape[-1]; i, k = min(n, N(a)), min(n, N(b))
    if i: x[..., :i] *= .5 - .5 * np.cos(np.pi * np.arange(i) / i)
    if k: x[..., n - k:] *= .5 + .5 * np.cos(np.pi * np.arange(1, k + 1) / k)
    return x


def band(x, lo=None, hi=None, order=2):
    """Keep what lies between lo and hi hertz."""
    n = x.shape[-1]; m = n + N(.1); f = np.fft.rfftfreq(m, 1 / SR); g = np.ones(len(f))
    if lo: g /= np.sqrt(1 + (lo / np.maximum(f, 1e-3)) ** (2 * order))
    if hi: g /= np.sqrt(1 + (f / hi) ** (2 * order))
    return np.fft.irfft(np.fft.rfft(x, m) * g, m)[..., :n]


def noise(r, n, lo=None, hi=None, order=2): return unit(band(r.standard_normal(n), lo, hi, order))


def moving(r, n, gain):
    """Noise whose colour changes: gain(f, u) is the level at f hertz when the share u of the sound has passed."""
    w, h = 1024, 256; k = n // h + 6; f = np.fft.rfftfreq(w, 1 / SR); win = np.sin(np.pi * (np.arange(w) + .5) / w); x = r.standard_normal((k + 4) * h + w); o = np.zeros(len(x))
    for i in range(k + 4): o[i * h:i * h + w] += np.fft.irfft(np.fft.rfft(x[i * h:i * h + w] * win) * gain(f, min(max((i * h - w / 2) / n, 0), 1)), w) * win
    return unit(o[w:w + n])


def bump(f, c, wide): return np.exp(-.5 * (np.log2(np.maximum(f, 1) / c) / wide) ** 2)    # a hill at c hertz, wide in octaves


def rich(f, tilt=1., top=9000, odd=False):
    """A tone with overtones (saw, or square with odd=True) along the pitch curve f, none above top hertz."""
    p = 2 * np.pi * np.cumsum(f) / SR; o = np.zeros(len(f))
    for k in range(1, int(min(60, top / max(f.min(), 20))) + 1, 2 if odd else 1): o += np.sin(k * p) / k ** tilt * np.clip((top - k * f) / (top * .2), 0, 1)
    return unit(o)


def ring(n, f, ratios, t60, gains, r=None, soft=.0006):
    """Something struck: every part of the body rings on its own, high parts die first."""
    t = np.arange(n) / SR; o = np.zeros(n)
    for q, g in zip(ratios, gains):
        if f * q < 18000: o += g * np.sin(2 * np.pi * f * q * (var(r, .004) if r is not None else 1) * t) * np.exp(-6.9078 * t / (t60 * q ** -.6))
    return unit(fade(o, soft, .004))


def thump(n, a, b, tau, t60, drive=1.4): return np.tanh(drive * sine(glide(n, a, b, tau)) * decay(n, t60)) * np.minimum(1, np.arange(n) / N(.002))
def snap(r, sec, lo, hi, t60): n = N(sec); return fade(noise(r, n, lo, hi) * decay(n, t60), .0004, .003)


def put(o, x, t, g=1., pan=0.):
    """Lay x into o from second t. pan: -1 left, 1 right."""
    a = N(t); m = min(x.shape[-1], o.shape[-1] - a)
    if m <= 0: return
    if x.ndim == 1: p = (pan + 1) * np.pi / 4; x = np.stack([x * np.cos(p), x * np.sin(p)]) * 1.4142
    o[:, a:a + m] += x[:, :m] * g


def peak(x):
    """Highest point between the samples too (4 times finer)."""
    n = x.shape[-1] + 512; X = np.fft.rfft(x, n); return float(np.abs(np.fft.irfft(X, 4 * n) * 4).max())


def done(x, a=.001, b=.02):
    """Stereo, no rumble and no offset, clean ends, true peak -1.5 dBFS."""
    x = np.stack([x, x]) if x.ndim == 1 else x; x = fade(band(x, 22, None, 1), a, b); x = x - (x.sum(1) / x.shape[1])[:, None] * fade(np.ones(x.shape[1]), a, b)
    return (x * (10 ** (-1.5 / 20) / max(peak(x), 1e-9))).astype(np.float32)


def played(src, speed):
    """A record or tape: src read at a changing speed (1 = normal, below 0 = backwards)."""
    p = N(.8) + np.cumsum(speed); return np.interp(p, np.arange(len(src)), src) * np.minimum(1, np.abs(speed)) ** .6


def groove(r, sec, f):
    """A little bit of made-up music for the needle or the tape to lie on."""
    n = N(sec); return unit(sum(rich(np.full(n, f * q), 1.1, 5000) for q in (1, 1.26, 1.5)) + .5 * noise(r, n, 300, 7000))


# ---------- hits and low sounds
def deepboom(seed, length=None):                                      # sinks, then bends back up a little: that turn is the joke
    r = rng('deepboom', seed); n = N(1.3); t = np.arange(n) / SR; k = step(seed, .09); f = k * (glide(n, 128, 43, .05) + 30 * np.clip((t - .2) / .5, 0, 1) ** 1.3)
    x = np.tanh(3.2 * sine(f) * decay(n, 1.25)); s = ring(n, 232 * k, (1, 1.59, 2.14, 2.65), .4, (1, .7, .5, .3), r, .002); return done(x + .55 * s + .3 * noise(r, n, 300, 1500) * decay(n, .09), .002, .2)


def subdrop(seed, length=None):
    r = rng('subdrop', seed); n = N(1.25); u = np.linspace(0, 1, n); f = 118 * step(seed, .09) * (30 / 118) ** (u ** .75); a = np.minimum(1, u * 1.25 / .006) * (1 - u) ** .8; return done(np.tanh(1.7 * sine(f)) * a + .16 * (sine(3 * f) + .7 * sine(4 * f) + .5 * sine(5 * f)) * a, .002, .15)


def thud(seed, length=None):
    r = rng('thud', seed); n = N(.3); k = step(seed, .1); return done(thump(n, 165 * k, 66 * k, .014, .17, 1.8) + .55 * noise(r, n, 250, 1900) * decay(n, .05) + .2 * noise(r, n, 2000, 6000) * decay(n, .018), .0008, .05)


def door(seed, length=None):
    r = rng('door', seed); o = np.zeros((2, N(.75))); k = step(seed, .09); n = N(.7)
    put(o, thump(N(.4), 120 * k, 58 * k, .02, .3, 2.), 0); put(o, ring(n, 97 * k, (1, 1.62, 2.4, 3.9, 5.2), .3, (.8, 1, .7, .5, .3), r, .0015), 0, .7); put(o, noise(r, n, 150, 3500) * decay(n, .09), 0, .8)
    for i, t in enumerate((.052, .087, .115)): put(o, snap(r, .05, 900, 4200, .03), t * var(r, .1), .3 - .08 * i, .3 * (-1) ** i)       # the frame and the latch rattle
    put(o, np.stack([noise(r, n, 120, 1100) for _ in range(2)]) * decay(n, .5), .01, .1); return done(o, .0008, .1)


def heartbeat(seed, length=None):
    r = rng('heartbeat', seed); o = np.zeros((2, N(.62))); k = step(seed, .09)
    for t, f, g in ((0, 74, 1.), (.2 * var(r, .06), 92, .7)): n = N(.34); put(o, thump(n, f * 1.5 * k, f * .72 * k, .03, .24, 4.) + .3 * noise(r, n, 100, 420) * decay(n, .1), t, g)
    return done(o, .003, .08)


# ---------- before and into a cut
def risehit(seed, length=None):                                       # length is the rise alone; the hit always lies at 70 %
    r = rng('risehit', seed); up = min(1.5, max(.6, length or 1.)); a = N(up); n = N(up / .7); u = np.linspace(0, 1, a); o = np.zeros((2, n)); k = step(seed, .09); m = n - a
    air = np.stack([moving(r, a, lambda f, q: bump(f, 350 * k * 15 ** q, .7)) for _ in range(2)]); tone = rich(110 * k * 4 ** (u ** 1.4), 1.2, 6000) * (.65 + .35 * np.sin(2 * np.pi * np.cumsum(6 + 16 * u) / SR))
    put(o, fade((air * .8 + tone * .4) * u ** 2, .02, .022), 0, .55); put(o, thump(m, 130 * k, 46 * k, .035, m / SR * 1.5, 2.), up); put(o, np.stack([noise(r, m, 400, 6000) for _ in range(2)]) * decay(m, m / SR * .6), up, .45); return done(o, .01, .12)


def reverse(seed, length=None):                                       # a cymbal and a chord played backwards: grows, then stops dead
    r = rng('reverse', seed); n = N(length or .65); k = var(r, .06); s = n / SR; c = np.stack([noise(r, n, 700 * k, 9000, 1) for _ in range(2)]) * decay(n, s * 1.5); b = sum(ring(n, NOTE(m) * k, (1, 2, 3.01), s * 1.3, (1, .4, .2)) for m in (57, 64, 69))
    return done((c * .75 + unit(b) * .5)[:, ::-1] * np.linspace(0, 1, n) ** .5, .02, .004)


def _air(name, seed, sec, lo, hi, at, wide, swirl=0.):
    """Something flies past: level, brightness and place follow one path, nearest at the share `at`."""
    r = rng(name, seed); n = N(sec * (1 if swirl < 0 else var(r, .1))); u = np.linspace(0, 1, n); lo, hi = lo * var(r, .12), hi * var(r, .12); near = lambda q: 1 / (1 + ((q - at) / .19) ** 2); side = 1 if seed % 2 else -1
    x = np.stack([moving(r, n, lambda f, q: bump(f, lo * (hi / lo) ** near(q), wide)) for _ in range(2)]); e = near(u) ** 1.25 * np.sin(np.pi * u) ** .6 * (1 + abs(swirl) * np.sin(2 * np.pi * (2.5 * u + r.random()))); p = (np.clip((u - at) * 1.7 * side, -.8, .8) + 1) * np.pi / 4
    return done(x * e * np.stack([np.cos(p), np.sin(p)]), .01, .03)


def airsoft(seed, length=None): return _air('airsoft', seed, length or .52, 260, 1300, .5, .75)
def airfast(seed, length=None): return _air('airfast', seed, length or .27, 700, 3600, .6, .75)
def airlow(seed, length=None): return _air('airlow', seed, length or .75, 90, 480, .45, .7, .3)


def tapestop(seed, length=None):
    r = rng('tapestop', seed); n = N(.72); u = np.linspace(0, 1, n); x = played(groove(r, 2.4, 262 * var(r, .1)), (1 - u) ** (1.5 * var(r, .15)) * 1.05); return done(band(x, 50, 5200) * (1 - u ** 6), .004, .05)


def scratch(seed, length=None):                                       # forward, hard back, a short push, then the platter stands
    r = rng('scratch', seed); n = N(.58); u = np.linspace(0, 1, n); k = var(r, .15); v = np.interp(u, (0, .12, .2, .42, .5, .68, .86, 1), (1, 1, -3.6 * k, -2.4, 2.2, 3.2 / k, .25, 0)); v = np.convolve(np.pad(v, 240, 'edge'), np.hanning(481) / 240, 'valid')
    x = band(played(groove(r, 2.6, 230 * k), v), 250, 7000) + .12 * noise(r, n, 1500, 6000) * np.minimum(1, np.abs(v) / 3); return done(x, .004, .04)


def glitch(seed, length=None):
    r = rng('glitch', seed); o = np.zeros((2, N(.36))); t = 0.
    while t < .3:
        d = r.uniform(.014, .046); n = N(d); k = r.integers(4)
        if k == 0: x = rich(np.full(n, r.uniform(180, 900)), .8, 9000, True)
        elif k == 1: x = np.repeat(r.uniform(-1, 1, n // 9 + 1), 9)[:n]                       # noise in steps, like a broken file
        elif k == 2: x = sine(np.linspace(r.uniform(2500, 5000), r.uniform(300, 900), n))
        else: x = np.tile(noise(r, N(.004), 400, 8000), n // N(.004) + 1)[:n]                 # a sliver that hangs
        put(o, fade(x, .0008, .0012), t, r.uniform(.55, 1), r.uniform(-.7, .7)); t += d + (r.uniform(.008, .03) if r.random() < .4 else 0)
    return done(band(o, 140, 9500), .001, .02)


# ---------- answers and money
def correct(seed, length=None):                                       # three quick steps up on small bars
    r = rng('correct', seed); o = np.zeros((2, N(.95))); m = 74 + (0, 2, -2, 3, 1, -1, 4)[seed % 7]
    for i, s in enumerate((0, 5, 9)): n = N(.95 - .085 * i); put(o, ring(n, NOTE(m + s), (1, 2, 3.93, 9.2), .5 + .16 * i, (1, .16, .2, .05), r, .0012), .085 * i * var(r, .06), .62 + .19 * i, -.2 + .2 * i)
    return done(o, .001, .15)


def wrong(seed, length=None):                                         # two rough low tones, the second lower and longer
    r = rng('wrong', seed); o = np.zeros((2, N(.62))); f = 172 * step(seed, .08)
    for t, d, q in ((0, .15, 1.), (.2, .38, .84)): n = N(d); put(o, fade(band(rich(np.full(n, f * q), .9, 3600, True) + .8 * rich(np.full(n, f * q * 1.059), 1., 3600), 90, 2600), .006, .05), t)
    return done(o, .003, .03)


def register(seed, length=None):                                      # lever, bell, coins, drawer
    r = rng('register', seed); o = np.zeros((2, N(1.15))); k = var(r, .05); put(o, thump(N(.1), 260, 120, .01, .07), 0, .5); put(o, snap(r, .05, 1200, 5000, .03), .004, .45)
    for t, g in ((.075, 1.), (.135, .55)): put(o, ring(N(.95), 2090 * k, (1, 1.48, 2.36, 3.1), .85, (1, .7, .4, .2), r, .0004), t, g * .75, .1)
    for i in range(9): put(o, ring(N(.16), r.uniform(3300, 6200), (1, 1.41, 1.93), .12, (1, .6, .4), r, .0003), .19 + .034 * i * var(r, .35), r.uniform(.12, .3), r.uniform(-.7, .7))
    put(o, thump(N(.2), 190, 95, .015, .12), .36, .4); put(o, snap(r, .08, 500, 2600, .05), .36, .3); return done(o, .0006, .2)


def ping(seed, length=None):
    r = rng('ping', seed); n = N(.7); f = NOTE((86, 88, 83, 90, 85, 91, 81)[seed % 7]); t = np.arange(n) / SR; x = sine(f * (1 - .05 * np.exp(-t / .008))) * decay(n, .55) + .22 * sine(np.full(n, f * 2.76)) * decay(n, .16) + .1 * sine(np.full(n, f * 5.4)) * decay(n, .05); return done(x, .0015, .12)


def countdown(seed, length=None):                                     # odd and even seeds answer each other: tick, tock
    r = rng('countdown', seed); n = N(.13); f = (1480 if seed % 2 == 0 else 1130) * step(seed, .04); return done(ring(n, f, (1, 1.83, 2.9), .075, (1, .5, .25), r, .0005) + .4 * thump(n, 330, 210, .01, .05) + .25 * snap(r, .13, 2500, 7000, .012), .0005, .03)


# ---------- desk, paper, small things
def camera(seed, length=None):
    r = rng('camera', seed); o = np.zeros((2, N(.4))); g = var(r, .12)
    for t, lo, hi, d, a in ((0, 1800, 6500, .02, .8), (.03 * g, 700, 2600, .035, .7), (.105 * g, 2300, 8000, .022, 1.), (.128 * g, 450, 1700, .04, .65)): put(o, snap(r, .07, lo, hi, d), t, a, r.uniform(-.15, .15))
    put(o, ring(N(.06), 3150 * var(r, .06), (1, 1.6, 2.3), .03, (1, .6, .4), r, .0003), .105 * g, .35); n = N(.2); put(o, fade(noise(r, n, 1400, 3600) * (.55 + .45 * np.sin(2 * np.pi * 95 * np.arange(n) / SR)), .02, .08), .16, .13); return done(o, .0005, .04)


def mouse(seed, length=None):
    r = rng('mouse', seed); o = np.zeros((2, N(.15))); f = 2350 * var(r, .08)
    for t, q, g in ((0, 1., 1.), (.072 * var(r, .15), 1.28, .6)): put(o, ring(N(.05), f * q, (1, 1.7, 2.6), .022, (1, .6, .35), r, .0003) + .5 * snap(r, .05, 2000, 8000, .01) + .3 * ring(N(.05), 420 * q, (1,), .03, (1,), r, .0006), t, g)
    return done(o, .0004, .02)


def typing(seed, length=None):                                        # as many keys as fit; the last one is the big one
    r = rng('typing', seed); d = max(.25, length or 1.2); o = np.zeros((2, N(d))); t = .004; last = d - .17; T = []
    while t < last - .07: T.append(t); t += r.uniform(.072, .118) + (r.uniform(.05, .11) if r.random() < .14 else 0)
    for i, t in enumerate(T + [last]):
        big = i == len(T); wide = not big and i % 6 == 5; q = var(r, .13) * (.68 if big or wide else 1); p = r.uniform(-.45, .45); g = 1. if big else r.uniform(.55, .85)
        put(o, ring(N(.07), 560 * q, (1, 2.3, 4.1), .035, (.6, .6, .4), r, .0006) * .55 + snap(r, .07, 1500 * q, 6000 * q, .024), t, g, p); put(o, snap(r, .03, 2600 * q, 8000, .012), t + r.uniform(.042, .058), g * .4, p)
    return done(o, .001, .02)


def flip(seed, length=None):                                          # a sheet turns: air and flutter, then it slaps down
    r = rng('flip', seed); n = N(.32 * var(r, .1)); u = np.linspace(0, 1, n); e = np.sin(np.pi * u ** .75) ** 1.4; f = 1 + .75 * np.sin(2 * np.pi * np.cumsum(22 + 30 * u) / SR) * u
    x = np.stack([moving(r, n, lambda f, q: bump(f, 1100 + 1700 * np.sin(np.pi * q), .85)) for _ in range(2)]) * e * f; [put(x, snap(r, .012, 2200, 7000, .006), n / SR * r.uniform(.3, .92), r.uniform(.15, .5), r.uniform(-.6, .6)) for _ in range(12)]; put(x, snap(r, .06, 700, 4500, .035), n / SR * .8, .9); return done(x, .006, .03)


def slip(seed, length=None):                                          # a sheet is pushed over the table and stops
    r = rng('slip', seed); d = (length or .42) * var(r, .06); n = N(d); u = np.linspace(0, 1, n); v = np.sin(np.pi * np.clip(u / .86, 0, 1) ** .8) ** .9; g = 1 + .3 * noise(r, n, None, 60)
    x = np.stack([moving(r, n, lambda f, q: bump(f, 1500 + 1100 * np.sin(np.pi * min(q / .86, 1)), .8)) for _ in range(2)]) * v * g; put(x, snap(r, .05, 500, 3000, .025), d * .84, .45); return done(x, .012, .02)


def spring(seed, length=None):                                        # a ruler on the table edge: the wobble gets faster while it dies
    r = rng('spring', seed); n = N(.8); t = np.arange(n) / SR; k = step(seed, .13); w = np.sin(2 * np.pi * np.cumsum(8.5 * k + 13 * t) / SR); f = 185 * k * 2 ** (.75 * w * np.exp(-t / .33) + .35 * t); return done(rich(f, 1.7, 5000) * decay(n, .85) * (.75 + .25 * w), .003, .08)


def plop(seed, length=None):
    r = rng('plop', seed); n = N(.17); t = np.arange(n) / SR; f = 360 * step(seed, .2) * np.exp(np.minimum(t, .06) / .045); return done(sine(f) * np.minimum(1, t / .012) * np.exp(-np.maximum(t - .045, 0) / .02) + .12 * snap(r, .17, 1500, 5000, .01), .001, .03)


def glass(seed, length=None):
    r = rng('glass', seed); return done(ring(N(.34), 2750 * var(r, .1), (1, 2.32, 4.25), .3, (1, .45, .2), r, .0003), .0004, .08)


def glint(seed, length=None):                                         # a few points of light, climbing
    r = rng('glint', seed); o = np.zeros((2, N(.75))); m = 98 + int(r.integers(-2, 3))
    for i, s in enumerate((0, 4, 7, 12, 16)): put(o, ring(N(.4), NOTE(m + s) * var(r, .004), (1, 2.01), .3, (1, .2), r, .001), .05 * i * var(r, .2), .9 - .13 * i, r.uniform(-.7, .7))
    return done(o, .001, .12)


# ---------- people
def _crowd(name, seed, d, vowels, tune, many, hiss, late):
    """Many throats: each has its own pitch, start and size; the mouth (three resonances) moves from the first to the second vowel."""
    r = rng(name, seed); n = N(d); o = np.zeros((2, n)); t = np.arange(n) / SR
    mouth = lambda f, q, z=1.: sum(g * bump(f, z * (a + (b - a) * q), .24) for a, b, g in zip(*vowels, (1, .6, .22))) + .07 * bump(f, 900, 1.1)
    for _ in range(many):
        s = r.uniform(0, late); m = n - N(s); u = np.linspace(0, 1, m); f0 = (r.uniform(105, 170) if r.random() < .55 else r.uniform(190, 300)) * 2 ** (tune(u) * var(r, .3)) * (1 + .012 * np.sin(2 * np.pi * r.uniform(4, 6.5) * u * d + r.uniform(0, 6))) * (1 + .01 * noise(r, m, None, 12)); p = 2 * np.pi * np.cumsum(f0) / SR; z = var(r, .1); x = np.zeros(m)
        i = np.arange(0, m + 240, 240); c = np.interp(i, np.arange(m), f0)
        for k in range(1, int(min(22, 3300 / f0.min())) + 1): x += np.sin(k * p + r.uniform(0, 6.28)) * np.interp(np.arange(m), i, mouth(k * c, np.minimum(i / m, 1), z)) / k ** .35
        put(o, unit(x) * np.sin(np.pi * u ** .75) ** 1.5, s, r.uniform(.5, 1), r.uniform(-.85, .85))
    o = o / np.abs(o).max() + hiss * np.stack([moving(r, n, lambda f, q: mouth(f, q)) for _ in range(2)]) * np.sin(np.pi * np.linspace(0, 1, n) ** .75) ** 1.5; return r, o


def ooh(seed, length=None): return done(_crowd('ooh', seed, length or 1.25, ((330, 780, 2300), (420, 900, 2400)), lambda u: .32 * np.sin(np.pi * u ** .8), 26, .35, .16)[1], .03, .2)


def cheer(seed, length=None):
    d = length or 1.7; r, o = _crowd('cheer', seed, d, ((620, 1150, 2600), (780, 1350, 2800)), lambda u: .3 + .35 * np.sin(np.pi * u ** .7), 30, .8, .22); n = o.shape[1]
    for t in np.sort(r.uniform(.08, d - .1, int(70 * d))): put(o, snap(r, .03, 900, 3800, .016), t, r.uniform(.1, .32) * np.sin(np.pi * (t / d) ** .7), r.uniform(-.9, .9))      # hands
    return done(o, .04, .3)


# ---------- the lists
MORE = {f.__name__: f for f in (deepboom, subdrop, thud, door, heartbeat, risehit, reverse, airsoft, airfast, airlow, tapestop, scratch, glitch, correct, wrong, register, ping, countdown, camera, mouse, typing, flip, slip, spring, plop, glass, glint, ooh, cheer)}
PEAK = {'risehit': .7, 'reverse': 1., 'airsoft': .5, 'airfast': .6, 'airlow': .45}
LOUD = {'deepboom': 0.38, 'subdrop': 0.16, 'thud': 0.34, 'door': 0.44, 'heartbeat': 0.19, 'risehit': 0.36, 'reverse': 0.32, 'airsoft': 0.27, 'airfast': 0.27, 'airlow': 0.26, 'tapestop': 0.23, 'scratch': 0.16, 'glitch': 0.11, 'correct': 0.25, 'wrong': 0.13, 'register': 0.18, 'ping': 0.20, 'countdown': 0.24, 'camera': 0.42, 'mouse': 0.50, 'typing': 0.32, 'flip': 0.15, 'slip': 0.11, 'spring': 0.19, 'plop': 0.10, 'glass': 0.12, 'glint': 0.11, 'ooh': 0.16, 'cheer': 0.15}
use = {
    'deepboom': 'A funny or absurd reveal: the word that turns the story, at most twice in a film.',
    'subdrop': 'The floor falls away: the one biggest moment, right on the cut.',
    'thud': 'A stamp, a verdict or a heavy word lands on the picture.',
    'door': 'Something is final: a way is shut, an idea is out.',
    'heartbeat': 'Tension while the answer is still open, one beat for each cut.',
    'risehit': 'Leads into a big picture: the hit lands on the cut, the rise starts 0.6 to 1.5 s earlier.',
    'reverse': 'Pulls the ear into a cut and stops dead on it.',
    'airsoft': 'A calm move of the camera or a panel that glides in.',
    'airfast': 'A quick cut, a small thing that flies in, an arrow.',
    'airlow': 'A big thing moves: a wide shot, a gate, a full-screen change.',
    'tapestop': 'The story stops: "but there is one problem".',
    'scratch': 'Wait, what? A claim is thrown out in the middle of a sentence.',
    'glitch': 'An error, a crash, something digital goes wrong.',
    'correct': 'The right answer, a test that passes, a green tick.',
    'wrong': 'The wrong answer, a test that fails, a red cross.',
    'register': 'Money, a price, something sold or saved.',
    'ping': 'A message, a hint or a new thing on the screen.',
    'countdown': 'Every step of a number that counts, tick and tock in turn.',
    'camera': 'A still picture, a screenshot, a proof is taken.',
    'mouse': 'A click on a button in a screen recording.',
    'typing': 'Text is written on a screen; give it the length of the typing.',
    'flip': 'The next page, the next card, the next point of a list.',
    'slip': 'A sheet, a note or a source slides in; also a marker over a sentence.',
    'spring': 'Something jumps, bounces or fails in a silly way.',
    'plop': 'A small label or an icon appears.',
    'glass': 'A tiny accent on one word or one detail.',
    'glint': 'Something shines: a rare item, a clean result, the last picture.',
    'ooh': 'A surprise with an audience; listen to it before you use it.',
    'cheer': 'A win with an audience; listen to it before you use it.',
}


def write(path, x):
    import wave
    with wave.open(path, 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(x, -1, 1).T * 32767).round().astype('<i2').tobytes())


if __name__ == '__main__':
    if len(sys.argv) != 2: print(__doc__); raise SystemExit(2)
    gap = np.zeros((2, N(.4))); write(sys.argv[1], np.concatenate([q for f in MORE.values() for q in (f(0), gap)], 1)); print('wrote', sys.argv[1])
