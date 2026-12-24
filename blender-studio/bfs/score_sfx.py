"""Layered sound effects for bfs.score: every event is a transient, a body and a tail built from several sources.

Used by bfs.score; it has no command of its own. numpy and scipy only. Optional SoundFont one-shots (thunder, concert
bass drum, taiko) are rendered by the caller and passed in as `samples`.

Timing: every "hit" effect starts at sample 0, so placing it at round(t * RATE) puts its onset on the cue time. A
"swell" (riser) starts at t and ends at its loudest point at t + for_s. A "bed" (wind, embers) fades in from t.
Levels are peaks in the pre-master mix at intensity 1.0. The envelope, modal and swept band-pass ideas follow the
roblox-sfx-forge skill; the code here is this repo's own copy. Nothing here has been heard by the author.
"""

import math

import numpy as np
from scipy import signal

RATE = 48000

# level_db: peak at intensity 1; send_db: reverb send; band: where the checker looks for it; shape: hit, swell or bed
KINDS = {
    "footstep": {"level_db": -5.0, "send_db": -15.0, "band": (60, 4000), "shape": "hit", "for_s": 0.35},
    "cloth": {"level_db": -8.0,"send_db": -17.0, "band": (900, 8000), "shape": "hit", "for_s": 0.45},
    "grip": {"level_db": -7.0, "send_db": -15.0, "band": (150, 3500), "shape": "hit", "for_s": 0.4},
    "sword-draw": {"level_db": -6.0, "send_db": -11.0, "band": (1500, 9000), "shape": "hit", "for_s": 0.9},
    "whoosh": {"level_db": -1.5, "send_db": -13.0, "band": (250, 5000), "shape": "hit", "for_s": 0.45},
    "charge": {"level_db": -12.0, "send_db": -14.0, "band": (900, 8000), "shape": "hit", "for_s": 1.0},
    "lightning": {"level_db": -3.0, "send_db": -9.0, "band": (1500, 10000), "shape": "hit", "for_s": 1.4},
    "impact": {"level_db": -1.0, "send_db": -9.0, "band": (40, 400), "shape": "hit", "for_s": 1.8},
    "boom": {"level_db": -4.0, "send_db": -12.0, "band": (25, 160), "shape": "hit", "for_s": 2.5},
    "debris": {"level_db": -1.5,"send_db": -12.0, "band": (500, 7000), "shape": "hit", "for_s": 1.4},
    "sparks": {"level_db": -6.5, "send_db": -14.0, "band": (2500, 10000), "shape": "hit", "for_s": 0.8},
    "embers": {"level_db": -10.0,"send_db": -15.0, "band": (500, 6000), "shape": "bed", "for_s": 3.0},
    "riser": {"level_db": -2.0,"send_db": -14.0, "band": (300, 8000), "shape": "swell", "for_s": 1.2},
    "heartbeat": {"level_db": -8.0, "send_db": -24.0, "band": (35, 220), "shape": "hit", "for_s": 0.35},
    "wind": {"level_db": -15.0, "send_db": -16.0, "band": (100, 1500), "shape": "bed", "for_s": 4.0},
}


# ------------------------------------------------------------------ kit
def count(seconds):
    return max(1, int(round(seconds * RATE)))


def amp(db_value):
    return 10.0 ** (db_value / 20.0)


def filt(x, kind, freq, order=2):
    """kind: lp, hp or bp (freq is then (low, high)). Causal, along the first axis."""
    nyq = RATE / 2.0
    if kind == "bp":
        wn = [max(15.0, freq[0]) / nyq, min(freq[1], nyq * 0.96) / nyq]
        sos = signal.butter(order, wn, btype="band", output="sos")
    else:
        sos = signal.butter(order, min(max(freq, 15.0), nyq * 0.96) / nyq,
                            btype="low" if kind == "lp" else "high", output="sos")
    return signal.sosfilt(sos, x, axis=0)


def unit(x):
    """Scale to a peak of 1."""
    p = float(np.max(np.abs(x))) if x.size else 0.0
    return x if p <= 0 else x / p


def noise(n, rng):
    return rng.standard_normal(n)


def pink(n, rng):
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1.0 / RATE)
    spec /= np.sqrt(np.maximum(f, 20.0))
    spec[f < 15.0] = 0.0
    return unit(np.fft.irfft(spec, n))


def brown(n, rng):
    x = signal.lfilter([1.0], [1.0, -0.995], rng.standard_normal(n))
    return unit(filt(x, "hp", 22.0))


def env(n, attack, decay, hold=0.0):
    """Raised-cosine attack, optional hold, then an exponential fall that reaches about -60 dB after `decay` seconds."""
    a = min(n, int(attack * RATE))
    h = min(n - a, int(hold * RATE))
    out = np.ones(n)
    if a:
        out[:a] = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, a, endpoint=False))
    t = np.arange(n - a - h) / RATE
    out[a + h:] = np.exp(-6.9 * t / max(decay, 1e-4))
    return out


def curve(n, points):
    """Straight lines through (seconds, value) points."""
    t = np.arange(n) / RATE
    return np.interp(t, [p[0] for p in points], [p[1] for p in points])


def wander(n, rate_hz, rng):
    """A smooth random control signal between 0 and 1 that changes about rate_hz times a second."""
    knots = max(3, int(n / RATE * rate_hz) + 3)
    values = rng.random(knots)
    x = np.linspace(0.0, knots - 1.0, n)
    i = np.minimum(x.astype(int), knots - 2)
    frac = 0.5 - 0.5 * np.cos((x - i) * math.pi)
    return values[i] * (1 - frac) + values[i + 1] * frac


def sine(freq, n, phase=0.0):
    f = np.full(n, float(freq)) if np.isscalar(freq) else np.asarray(freq, dtype=float)
    return np.sin(2 * math.pi * np.cumsum(f) / RATE + phase)


def saw(freq, n):
    f = np.full(n, float(freq)) if np.isscalar(freq) else np.asarray(freq, dtype=float)
    return 2.0 * np.mod(np.cumsum(f) / RATE, 1.0) - 1.0


def glide(f0, f1, n, tau):
    return f1 + (f0 - f1) * np.exp(-(np.arange(n) / RATE) / max(tau, 1e-4))


def modal(freqs, amps, t60s, n, rng, detune=0.0):
    """A struck object: decaying partials. t60 is the time to -60 dB of each partial."""
    t = np.arange(n) / RATE
    y = np.zeros(n)
    for f, a, t60 in zip(freqs, amps, t60s):
        d = 1.0 + (rng.uniform(-detune, detune) if detune else 0.0)
        y += a * np.sin(2 * math.pi * f * d * t) * np.exp(-6.9 * t / max(t60, 1e-3))
    return y


def swept(x, points, q=1.5, block=128):
    """Band-pass whose centre follows (fraction of the length, Hz) points; filter state carried across blocks."""
    out = np.zeros_like(x)
    n = len(x)
    zi = None
    xs = [p[0] for p in points]
    logs = [math.log(p[1]) for p in points]
    for s in range(0, n, block):
        f = math.exp(np.interp(s / max(n - 1, 1), xs, logs))
        lo, hi = f / (2 ** (0.5 / q)), f * (2 ** (0.5 / q))
        sos = signal.butter(2, [max(lo, 20) / (RATE / 2), min(hi, RATE * 0.48) / (RATE / 2)], btype="band",
                            output="sos")
        if zi is None:
            zi = np.zeros((sos.shape[0], 2))
        out[s:s + block], zi = signal.sosfilt(sos, x[s:s + block], zi=zi)
    return out


def drive(x, amount):
    return np.tanh(x * amount) / math.tanh(amount)


def pan(mono, p):
    """Constant-power pan of a mono signal to (n, 2). p is a number or an array in -1..1."""
    angle = (np.clip(p, -1.0, 1.0) + 1.0) * math.pi / 4.0
    return np.stack([mono * np.cos(angle), mono * np.sin(angle)], axis=1) * math.sqrt(2.0)


def put(bus, x, at_s, gain=1.0):
    """Add x (mono or stereo) into a stereo bus from at_s; the part past the end is dropped."""
    i = int(round(at_s * RATE))
    if i >= len(bus) or i < 0:
        return bus
    j = min(len(bus), i + len(x))
    part = x[:j - i]
    bus[i:j] += (part if part.ndim == 2 else np.stack([part, part], axis=1)) * gain
    return bus


def faded(x, n, fraction=0.45):
    """The first n samples of a recorded layer, let down smoothly over the last `fraction` of them."""
    y = np.array(x[:n])
    k = max(1, int(len(y) * fraction))
    y[-k:] *= (0.5 + 0.5 * np.cos(np.linspace(0.0, math.pi, k)))[:, None]
    return y


def times(rng, seconds, rate_from, rate_to, start=0.0):
    """Random event times whose density moves from rate_from to rate_to (per second); the first is at `start`."""
    out, t = [], start
    while t < seconds:
        out.append(t)
        frac = (t - start) / max(seconds - start, 1e-3)
        rate = rate_from * (rate_to / rate_from) ** frac
        t += float(rng.exponential(1.0 / rate)) + 0.0015
    return out


def click(rng, low, high, seconds):
    n = count(seconds)
    pad = 256
    x = filt(noise(n + pad, rng), "bp", (low, high))[pad:]
    return unit(x * env(n, 0.0002, seconds))


def loose(mono, rng, spread=0.4):
    """Widen a mono noise layer: a few milliseconds of difference between the sides."""
    d = count(rng.uniform(0.004, 0.011))
    late = np.concatenate([np.zeros(d), mono[:-d]]) if d < len(mono) else mono
    return np.stack([mono, (1 - spread) * mono + spread * late], axis=1)


# ------------------------------------------------------------------ effects
def footstep(seconds, rng, p, samples):
    n = count(max(seconds, 0.3))
    bus = np.zeros((n, 2))
    heel = sine(glide(135, 62, n, 0.025), n) * env(n, 0.002, 0.09)
    knock = unit(filt(noise(n, rng), "lp", 700)) * env(n, 0.001, 0.035)
    sole = unit(filt(noise(n, rng), "bp", (300, 2800))) * env(n, 0.008, 0.11)
    put(bus, pan(heel * 0.9 + knock * 0.6, p), 0.0)
    put(bus, pan(sole, p), 0.014, 0.4)
    for t in times(rng, 0.2, 90, 25, 0.02):
        put(bus, pan(click(rng, 1800, 6500, rng.uniform(0.002, 0.007)), p + rng.uniform(-0.2, 0.2)), t,
            rng.uniform(0.05, 0.22))
    return bus


def cloth(seconds, rng, p, samples):
    seconds = max(seconds, 0.3)
    n = count(seconds)
    shape = env(n, 0.006, 0.12)
    t = np.arange(n) / RATE
    for _ in range(4):
        centre, width = rng.uniform(0.08, seconds * 0.8), rng.uniform(0.02, 0.055)
        shape += rng.uniform(0.35, 0.8) * np.exp(-((t - centre) / width) ** 2)
    grain = 0.55 + 0.45 * wander(n, 60, rng)
    common = noise(n, rng)
    sides = [unit(filt(0.75 * common + 0.65 * noise(n, rng), "bp", (700, 7200))) * shape * grain for _ in range(2)]
    low = unit(filt(noise(n, rng), "lp", 320)) * env(n, 0.005, 0.12)
    bus = np.stack(sides, axis=1) * pan(np.ones(n), p)
    return bus + pan(low, p) * 0.35


def grip(seconds, rng, p, samples):
    seconds = max(seconds, 0.2)
    n = count(seconds + 0.15)
    bus = np.zeros((n, 2))
    hand = unit(filt(noise(n, rng), "bp", (180, 1100))) * env(n, 0.0015, 0.08)
    thud = sine(glide(150, 85, n, 0.03), n) * env(n, 0.002, 0.09)
    put(bus, pan(hand * 0.9 + thud * 0.65, p), 0.0)
    t = 0.018
    while t < seconds:                                     # leather creak: stick and slip, faster as the hands close
        frac = t / seconds
        m = count(0.03)
        u = rng.uniform(0.9, 1.12) * (1.0 + 0.18 * frac)
        grain = modal([540 * u, 1180 * u, 2050 * u], [1.0, 0.7, 0.35], [0.022, 0.016, 0.01], m, rng, 0.02)
        level = math.sin(math.pi * min(0.98, 0.08 + frac * 0.9)) ** 0.7 * rng.uniform(0.25, 1.0)
        put(bus, pan(unit(grain), p + rng.uniform(-0.15, 0.15)), t, 0.5 * level)
        t += rng.uniform(0.006, 0.017) * (1.0 - 0.45 * frac)
    metal = modal([2150, 3385, 5120], [1.0, 0.55, 0.25], [0.12, 0.08, 0.05], count(0.2), rng, 0.01)
    put(bus, pan(metal, p + 0.1), 0.035, 0.14)
    squeeze = unit(filt(noise(count(0.12), rng), "bp", (250, 900))) * env(count(0.12), 0.02, 0.1)
    put(bus, pan(squeeze, p), seconds * 0.55, 0.35)
    return bus


def sword_draw(seconds, rng, p, samples):
    seconds = max(seconds, 0.6)
    n = count(seconds + 0.9)
    bus = np.zeros((n, 2))
    m = count(0.25)
    crack = unit(filt(noise(m, rng), "bp", (1500, 7500))) * env(m, 0.0006, 0.05)
    stone = sine(glide(170, 88, m, 0.03), m) * env(m, 0.001, 0.14)
    clank = unit(modal([742, 1630, 2890, 4420], [0.7, 0.55, 0.4, 0.2], [0.16, 0.11, 0.08, 0.05], m, rng, 0.01))
    put(bus, pan(crack * 0.75 + stone * 0.7 + clank * 0.55, p), 0.0)
    scrape_s = seconds * 0.52
    k = count(scrape_s)
    rough = noise(k, rng) * (0.25 + wander(k, 85, rng) ** 2 * 1.4)
    shape = curve(k, [(0.0, 0.35), (0.04, 0.55), (scrape_s * 0.86, 1.0), (scrape_s, 0.0)])
    for side, shift in ((0, 1.0), (1, 1.013)):
        layer = np.zeros(k)
        for f, w in ((1850, 1.0), (3050, 0.85), (4550, 0.5), (6300, 0.25)):
            layer += w * swept(rough, [(0.0, f * 0.82 * shift), (1.0, f * 1.28 * shift)], q=7.0)
        bus[:k, side] += unit(layer) * shape * 0.75
    squeal = sine(glide(3900, 2500, k, scrape_s * 0.7)[::-1] * (1 + 0.004 * sine(31, k)), k) * shape
    put(bus, pan(squeal * (0.5 + 0.5 * wander(k, 28, rng)), p), 0.0, 0.09)
    ring_at = scrape_s * 0.82
    r = count(seconds + 0.9 - ring_at)
    base = np.array([1180.0, 1881.0, 2520.0, 3130.0, 4246.0, 5710.0])
    weights = [1.0, 0.75, 0.55, 0.4, 0.22, 0.12]
    decays = [1.25, 1.05, 0.85, 0.7, 0.45, 0.3]
    for side, shift in ((0, 1.0), (1, 1.0042)):
        shing = modal(base * shift, weights, decays, r, rng, 0.0012) + 0.6 * modal(base * shift * 1.0031, weights,
                                                                                   decays, r, rng)
        shing = unit(shing) * env(r, 0.006, 1.3)
        i = int(round(ring_at * RATE))
        bus[i:i + r, side] += shing[:len(bus) - i] * 0.5
    return filt(bus, "lp", 11000)


def whoosh(seconds, rng, p, samples):
    seconds = max(seconds, 0.12)
    tail = min(0.14, seconds * 0.35)
    n = count(seconds + tail)
    shape = curve(n, [(0.0, 0.0), (0.006, 0.62), (seconds * 0.45, 1.0), (seconds * 0.75, 0.42), (seconds, 0.1),
                      (seconds + tail, 0.0)])
    air = unit(swept(noise(n, rng), [(0.0, 480), (0.45, 2300), (1.0, 520)], q=1.3))
    body = unit(filt(noise(n, rng), "bp", (110, 480)))
    edge = unit(filt(noise(n, rng), "bp", (3200, 7000)))
    flutter = 0.8 + 0.2 * wander(n, 45, rng)
    mono = (air * shape + body * shape ** 1.4 * 0.75 + edge * shape ** 3 * 0.3) * flutter
    travel = np.linspace(p - 0.55, p + 0.55, n)
    bus = pan(mono, travel)
    m = count(0.03)
    snap = unit(filt(noise(m, rng), "bp", (900, 4500))) * env(m, 0.0008, 0.018)
    put(bus, pan(snap, p - 0.4), 0.0, 0.42)
    return bus


def charge(seconds, rng, p, samples):
    seconds = max(seconds, 0.3)
    n = count(seconds + 0.25)
    bus = np.zeros((n, 2))
    level = curve(n, [(0.0, 0.32), (seconds * 0.9, 1.0), (seconds, 0.8), (seconds + 0.25, 0.0)])
    f = np.linspace(57.0, 92.0, n)
    hum = saw(f, n) + 0.65 * saw(f * 2.013, n) + 0.35 * saw(f * 4.031, n)
    buzz = 0.62 + 0.38 * np.abs(sine(f * 1.0, n))
    hum = unit(filt(hum * buzz, "lp", 2300)) * level
    bus += loose(hum, rng, 0.5) * 0.5
    whine = sine(np.geomspace(620, 2400, n) * (1 + 0.012 * sine(23, n)), n) * level ** 2
    put(bus, pan(whine * (0.4 + 0.6 * wander(n, 35, rng)), p), 0.0, 0.1)
    m = count(0.08)
    zap = unit(filt(noise(m, rng), "bp", (1200, 8000))) * env(m, 0.0005, 0.05)
    put(bus, pan(zap, p), 0.0, 0.85)
    for t in times(rng, seconds, 22, 95):
        g = click(rng, rng.uniform(1300, 3000), rng.uniform(4500, 8500), rng.uniform(0.0012, 0.008))
        put(bus, pan(g, p + rng.uniform(-0.7, 0.7)), t, rng.uniform(0.12, 0.75) * (0.4 + 0.6 * t / seconds))
    return bus


def lightning(seconds, rng, p, samples):
    seconds = max(seconds, 0.6)
    n = count(seconds + 0.4)
    bus = np.zeros((n, 2))
    for at, gain, decay in ((0.0, 1.0, 0.09), (0.031, 0.6, 0.06), (0.082, 0.75, 0.11), (0.168, 0.42, 0.14)):
        m = count(decay + 0.02)
        when = at if at == 0 else at + rng.uniform(-0.007, 0.009)
        for side in (0, 1):
            crack = unit(filt(filt(noise(m, rng), "hp", 650), "lp", 10000)) * env(m, 0.0004, decay)
            i = int(round(when * RATE))
            bus[i:i + m, side] += crack[:n - i] * gain * 1.15
    for t in times(rng, min(0.6, seconds), 380, 40, 0.004):       # the tearing: dense crackle that thins out
        g = click(rng, rng.uniform(1400, 2600), rng.uniform(4200, 9000), rng.uniform(0.0006, 0.003))
        strength = min(1.0, rng.pareto(2.5) * 0.35 + 0.1) * math.exp(-t / 0.2)
        put(bus, pan(g, p + rng.uniform(-0.8, 0.8)), t, strength * 0.7)
    roll = curve(n, [(0.0, 0.45), (0.045, 1.0), (seconds * 0.35, 0.42), (seconds * 0.75, 0.12), (seconds + 0.4, 0.0)])
    for side in (0, 1):
        thunder = unit(filt(brown(n, rng), "lp", 330)) * (0.25 + wander(n, 11, rng) ** 2) * roll
        rumble = unit(filt(noise(n, rng), "bp", (190, 950))) * wander(n, 17, rng) ** 2 * roll * env(n, 0.01, seconds)
        bus[:, side] += unit(thunder) * 0.72 + rumble * 0.3
    sub = sine(glide(96, 37, n, 0.09), n) * env(n, 0.003, 0.6)
    put(bus, pan(sub, 0.0), 0.0, 0.5)
    if samples and "thunder" in samples:
        put(bus, faded(samples["thunder"], n), 0.0, 0.42)
    return drive(filt(bus, "lp", 11000) * 0.75, 1.3)


def impact(seconds, rng, p, samples):
    seconds = max(seconds, 1.0)
    n = count(seconds + 0.5)
    bus = np.zeros((n, 2))
    m = count(0.09)
    knock = unit(filt(noise(m, rng), "bp", (130, 3200))) * env(m, 0.0004, 0.065)
    tick = unit(filt(noise(m, rng), "bp", (2000, 7000))) * env(m, 0.0002, 0.012)
    put(bus, loose(knock, rng, 0.35), 0.0, 0.85)
    put(bus, pan(tick, p), 0.0, 0.5)
    f = glide(118, 33, n, 0.13)
    sub = sine(f, n) + 0.38 * sine(2 * f, n) + 0.16 * sine(3 * f, n)
    sub = drive(unit(sub) * env(n, 0.002, min(1.6, seconds * 0.85)), 1.8)
    put(bus, pan(sub, 0.0), 0.0, 0.95)
    stone = unit(modal([94, 172, 266, 395, 548, 781], [1.0, 0.8, 0.6, 0.45, 0.3, 0.2],
                       [0.55, 0.4, 0.3, 0.22, 0.15, 0.1], n, rng, 0.025))
    put(bus, pan(stone, p), 0.0, 0.45)
    for side in (0, 1):
        crush = unit(filt(noise(n, rng), "lp", 1100)) * env(n, 0.001, 0.38) * (0.5 + 0.5 * wander(n, 30, rng))
        bus[:, side] += crush * 0.42
    for t in times(rng, seconds, 55, 5, 0.05):
        u = math.exp(rng.uniform(math.log(240), math.log(2800)))
        g = unit(modal([u, u * 1.52, u * 2.2], [1.0, 0.6, 0.35], [0.045, 0.03, 0.018], count(0.06), rng, 0.04))
        put(bus, pan(g, rng.uniform(-0.8, 0.8)), t, rng.uniform(0.06, 0.28) * math.exp(-t / (seconds * 0.55)))
    for name, gain in (("bassdrum", 0.8), ("taiko", 0.6)):
        if samples and name in samples:
            put(bus, faded(samples[name], n), 0.0, gain)
    return drive(bus * 0.6, 1.5)


def boom(seconds, rng, p, samples):
    seconds = max(seconds, 1.2)
    n = count(seconds + 0.4)
    bus = np.zeros((n, 2))
    m = count(0.2)
    thump = unit(filt(noise(m, rng), "lp", 240)) * env(m, 0.0015, 0.12) + sine(glide(92, 47, m, 0.04), m) * env(
        m, 0.002, 0.16)
    put(bus, pan(unit(thump), p), 0.0, 0.85)
    f = glide(54, 38, n, 0.4)
    low = (sine(f, n) + 0.55 * sine(f * 1.51, n) + 0.28 * sine(f * 2.02, n)) * env(n, 0.004, seconds * 0.9)
    put(bus, pan(unit(low), 0.0), 0.0, 0.9)
    common = unit(filt(brown(n, rng), "lp", 125))
    for side in (0, 1):
        own = unit(filt(brown(n, rng), "lp", 125))
        bus[:, side] += (0.75 * common + 0.35 * own) * (0.35 + wander(n, 7, rng)) * env(n, 0.02, seconds) * 0.6
    return drive(bus * 0.6, 1.4)


def debris(seconds, rng, p, samples):
    seconds = max(seconds, 0.4)
    n = count(seconds + 0.3)
    bus = np.zeros((n, 2))
    for k, t in enumerate(times(rng, seconds, 95, 14)):
        u = math.exp(rng.uniform(math.log(380), math.log(4800)))
        size = rng.uniform(0.012, 0.055)
        g = modal([u, u * 1.47, u * 2.09], [1.0, 0.65, 0.4], [size, size * 0.7, size * 0.45], count(size * 1.5), rng,
                  0.05)
        grit = click(rng, u * 0.8, min(u * 2.6, 9000), 0.004)
        g[:len(grit)] += grit * 0.8
        level = (1.0 if k == 0 else rng.uniform(0.12, 0.95) ** 1.4) * math.exp(-t / (seconds * 0.9))
        put(bus, pan(unit(g), p + rng.uniform(-0.75, 0.75)), t, level * 0.75)
    for t in [0.0] + list(rng.uniform(0.05, seconds * 0.7, 5)):    # a few heavier lumps
        m = count(0.18)
        lump = unit(filt(noise(m, rng), "lp", 480)) * env(m, 0.001, 0.09) + 0.8 * sine(
            rng.uniform(85, 175), m) * env(m, 0.002, 0.1)
        put(bus, pan(unit(lump), p + rng.uniform(-0.6, 0.6)), t, 0.55 * math.exp(-t / (seconds * 0.6)))
    for side in (0, 1):
        sand = unit(filt(noise(n, rng), "bp", (1400, 6000))) * wander(n, 28, rng) ** 3 * env(n, 0.005, seconds)
        bus[:, side] += sand * 0.3
    return bus


def sparks(seconds, rng, p, samples):
    seconds = max(seconds, 0.2)
    n = count(seconds + 0.15)
    bus = np.zeros((n, 2))
    for k, t in enumerate(times(rng, seconds, 70, 12)):
        g = click(rng, rng.uniform(2600, 4200), rng.uniform(6000, 9500), rng.uniform(0.0008, 0.005))
        level = 1.0 if k == 0 else rng.uniform(0.15, 0.85) * math.exp(-t / (seconds * 0.8))
        where = p + rng.uniform(-0.8, 0.8)
        put(bus, pan(g, where), t, level)
        if rng.random() < 0.25 or k == 0:
            ping = unit(modal([rng.uniform(3100, 6800)], [1.0], [0.03], count(0.04), rng))
            put(bus, pan(ping, where), t, level * 0.3)
    for side in (0, 1):
        sizzle = unit(filt(noise(n, rng), "bp", (3000, 8500))) * wander(n, 42, rng) ** 4 * env(n, 0.003, seconds)
        bus[:, side] += sizzle * 0.28
    return filt(bus, "lp", 11000)


def embers(seconds, rng, p, samples):
    seconds = max(seconds, 0.5)
    n = count(seconds)
    bus = np.zeros((n, 2))
    for t in times(rng, seconds - 0.1, 9, 5, 0.02):
        g = click(rng, rng.uniform(600, 1800), rng.uniform(2800, 6000), rng.uniform(0.0015, 0.009))
        put(bus, pan(g, p + rng.uniform(-0.75, 0.75)), t, rng.uniform(0.15, 1.0) ** 1.5)
    for side in (0, 1):
        hiss = unit(filt(pink(n, rng), "bp", (450, 2600))) * (0.4 + 0.6 * wander(n, 3, rng))
        flame = unit(filt(brown(n, rng), "bp", (70, 260))) * wander(n, 4, rng)
        bus[:, side] += hiss * 0.1 + flame * 0.22
    fade = curve(n, [(0.0, 0.0), (min(0.25, seconds / 4), 1.0), (seconds - min(0.7, seconds / 3), 1.0),
                     (seconds, 0.0)])
    return bus * fade[:, None]


def riser(seconds, rng, p, samples):
    seconds = max(seconds, 0.3)
    n = count(seconds)
    x = np.linspace(0.0, 1.0, n)
    beat = np.cumsum(5.5 + 15.0 * x) / RATE
    tremble = 1.0 - 0.45 * x * (0.5 + 0.5 * np.sin(2 * math.pi * beat))
    f = 98.0 * 2.0 ** (2.2 * x ** 1.5)
    tone = unit(filt(saw(f, n) + saw(f * 1.009, n) + 0.5 * saw(f * 1.498, n), "lp", 3600)) * x ** 2.1
    bus = np.zeros((n, 2))
    for side in (0, 1):
        air = unit(swept(noise(n, rng), [(0.0, 300), (0.6, 1500), (1.0, 6200)], q=1.7)) * x ** 1.9
        bus[:, side] = (air * 0.85 + tone * 0.34) * tremble
    stop = count(0.012)
    bus[-stop:] *= np.linspace(1.0, 0.0, stop)[:, None]
    lead = count(0.03)
    bus[:lead] *= np.linspace(0.0, 1.0, lead)[:, None]
    return bus


def heartbeat(seconds, rng, p, samples):
    n = count(max(seconds, 0.4))
    bus = np.zeros((n, 2))
    for at, high, low, length, gain in ((0.0, 82, 47, 0.17, 1.0), (0.17, 96, 58, 0.13, 0.62)):
        m = count(length + 0.04)
        f = glide(high, low, m, 0.028)
        body = (sine(f, m) + 0.5 * sine(2 * f, m) + 0.22 * sine(3 * f, m)) * env(m, 0.004, length)
        skin = unit(filt(noise(m, rng), "lp", 175)) * env(m, 0.002, 0.05)
        put(bus, pan(drive(unit(body) * 0.9 + skin * 0.45, 1.3), p), at, gain)
    return filt(bus, "lp", 900)


def wind(seconds, rng, p, samples):
    seconds = max(seconds, 0.5)
    n = count(seconds)
    bus = np.zeros((n, 2))
    gust = 0.5 + 0.5 * wander(n, 0.8, rng)
    for side in (0, 1):
        low = unit(filt(pink(n, rng), "bp", (85, 430)))
        points = [(i / 6.0, float(rng.uniform(330, 760))) for i in range(7)]
        whistle = unit(swept(pink(n, rng), points, q=3.8, block=512))
        air = unit(filt(noise(n, rng), "bp", (1500, 3800)))
        own = 0.75 + 0.25 * wander(n, 2.2, rng)
        bus[:, side] = (low * 0.75 + whistle * 0.42 * wander(n, 0.9, rng) + air * 0.045) * gust * own
    fade = curve(n, [(0.0, 0.0), (min(0.4, seconds / 4), 1.0), (seconds - min(0.9, seconds / 3), 1.0), (seconds, 0.0)])
    return bus * fade[:, None] * pan(np.ones(n), p * 0.6)


MAKERS = {"footstep": footstep, "cloth": cloth, "grip": grip, "sword-draw": sword_draw, "whoosh": whoosh,
          "charge": charge, "lightning": lightning, "impact": impact, "boom": boom, "debris": debris,
          "sparks": sparks, "embers": embers, "riser": riser, "heartbeat": heartbeat, "wind": wind}


def gain_db(kind, intensity):
    """Peak level in dB of an event: the kind's level, lowered for a weaker intensity (0 is about 14 dB down)."""
    return KINDS[kind]["level_db"] + 20.0 * math.log10(0.2 + 0.8 * min(1.0, max(0.0, intensity)))


def render(kind, seconds=None, intensity=0.7, rng=None, position=0.0, samples=None):
    """One event as stereo samples (n, 2), scaled to its level, starting at the event time."""
    if kind not in MAKERS:
        raise ValueError(f"unknown effect {kind!r}; have {', '.join(sorted(MAKERS))}")
    rng = rng if rng is not None else np.random.default_rng(0)
    seconds = KINDS[kind]["for_s"] if seconds is None else seconds
    out = MAKERS[kind](seconds, rng, position, samples)
    longest = 0.012 if kind == "riser" else 0.22               # a riser stops dead; everything else is let down
    tail = min(len(out) // 5, count(longest))
    if tail > 1:
        out[-tail:] *= (0.5 + 0.5 * np.cos(np.linspace(0.0, math.pi, tail)))[:, None]
    return unit(out) * amp(gain_db(kind, intensity))
