"""Synth recipes: every preset is a list of layers that sfxlab.synth mixes.

HOW TO TUNE
  Each layer is a dict. Layers are mixed by adding them, then the master stage removes DC, scales the peak
  to `peak`, and fades the last 3 ms.  A layer is first scaled so its own peak is 1.0, then multiplied by
  `gain`, so `gain` reads as "how loud is this layer against the others" (0.0 to 1.0).

LAYER KINDS (all times in seconds, all frequencies in Hz)
  noise        colour white|pink|brown, optional filter and env.
  tone         freq (a number or [from, to, tau] for a glide), wave sine|saw|square|tri,
               partials [(multiple, gain), ...], vibrato [rate, depth].
  modal        modes [(freq, decay_seconds, gain), ...]: damped sine "ringing" for wood and metal.
               detune = random +- fraction on every mode, different for every seed.
  grains       count tiny noise bursts between t0 and t1 (skew > 1 packs them early), grain_ms [lo, hi].
  bubbles      count rising chirps between t0 and t1, f_range [lo, hi], rise, decay_ms [lo, hi].
  pulse_train  impulses at a gliding rate (freq path), jitter, then filtered: stick-slip creaks.
  tones_random count sine sparkles at random pitches: f_range, start_range, length_range.

COMMON FIELDS
  start     when the layer begins.        length  how long (default: until the end or the envelope dies).
  gain      level against other layers.   env     envelope, see below.     filter  one filter or a list.
  am        {"rate": hz, "depth": 0..1, "jitter": x}: amplitude flutter (flapping cloth, moving fabric).

PRESET FIELDS
  seconds, peak, layers.  peak is a linear level; nothing renders above -1 dBFS (0.891).
  vary      {"semitones", "gain_db", "time"}: how far --variant N may move the recipe (synth.VARY_DEFAULTS).
  anchor    "peak": the loudest moment, not the start, belongs on the picture event (swings).
  loop      True: seamless loop. Only the loop layer kinds below may be used.
  dc        "envelope": remove DC in proportion to the sound's own level (silence stays silent). Without it the
            plain mean is subtracted, as the older presets always have been.

LOOP LAYER KINDS
  loop_noise   noise over exactly the loop length: colour, filter (hz must be a single number), sweep_to (a second
               filter the tone moves to as the swell rises), swell.
  loop_events  per_s bubbles or grains (event), f_range, rise, decay_ms, filter, swell; late ones wrap round.
  swell        {"shape": "wave"|"gusts", "period_s", "depth", "sharp", "lag", "harmonics", "group"}; layers with the
               same group rise and fall together.

ENVELOPES
  {"type": "exp", "attack": a, "tau": t}          linear attack, then exponential decay with time constant t
  {"type": "bell", "skew": s, "power": p}         swell over the layer length; skew < 1 peaks earlier
  {"type": "flat", "attack": a, "release": r}     steady with fades

FILTERS (zero phase, no ringing before the hit)
  {"type": "lp"|"hp", "hz": f, "order": n}        Butterworth-shaped slopes
  {"type": "bp", "hz": f, "bw": octaves}          band around f, bw octaves wide
  hz may be a list: the cutoff then glides through those values across the layer (a whoosh).
"""

PRESETS = {
    # ---------------------------------------------------------------- interface
    "ui-click": {
        "seconds": 0.12, "peak": 0.8,
        "layers": [
            {"kind": "tone", "freq": 3200, "gain": 0.8, "env": {"type": "exp", "attack": 0.0003, "tau": 0.004}},
            {"kind": "tone", "freq": 6400, "gain": 0.2, "env": {"type": "exp", "attack": 0.0002, "tau": 0.002}},
            {"kind": "noise", "colour": "white", "gain": 0.15, "filter": {"type": "hp", "hz": 3500, "order": 2},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.0015}},
        ],
    },
    "ui-confirm": {
        "seconds": 0.6, "peak": 0.8,
        "layers": [
            {"kind": "tone", "freq": 784, "partials": [(1, 1.0), (2, 0.35), (3, 0.1)], "gain": 0.7,
             "env": {"type": "exp", "attack": 0.004, "tau": 0.09}},
            {"kind": "tone", "freq": 1175, "start": 0.08, "partials": [(1, 1.0), (2, 0.3), (3, 0.08)], "gain": 0.75,
             "env": {"type": "exp", "attack": 0.004, "tau": 0.16}},
            {"kind": "tone", "freq": 2349, "start": 0.08, "gain": 0.15, "env": {"type": "exp", "attack": 0.003, "tau": 0.1}},
            {"kind": "noise", "colour": "white", "gain": 0.12, "filter": {"type": "hp", "hz": 5000, "order": 2},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.002}},
        ],
    },
    # ---------------------------------------------------------------- magic and air
    "magic-shimmer": {
        "seconds": 1.8, "peak": 0.75,
        "layers": [
            {"kind": "tones_random", "count": 28, "f_range": [1800, 7500], "start_range": [0.0, 0.9],
             "length_range": [0.4, 0.9], "gain": 0.6, "env": {"type": "bell", "skew": 0.5, "power": 1.0}},
            {"kind": "tone", "freq": 523, "partials": [(1, 1.0), (1.5, 0.5), (2, 0.4)], "vibrato": [5.5, 0.004],
             "gain": 0.35, "start": 0.05, "length": 1.5, "env": {"type": "bell", "skew": 0.6, "power": 1.4}},
            {"kind": "grains", "count": 40, "t0": 0.0, "t1": 1.3, "skew": 1.0, "grain_ms": [2, 6], "gain": 0.25,
             "filter": {"type": "hp", "hz": 6000, "order": 2}},
        ],
    },
    "whoosh-air": {
        "seconds": 1.0, "peak": 0.8,
        "layers": [
            {"kind": "noise", "colour": "pink", "gain": 1.0,
             "filter": {"type": "bp", "hz": [500, 1800, 3200, 900], "bw": 2.0},
             "env": {"type": "bell", "skew": 0.8, "power": 1.5}},
            {"kind": "noise", "colour": "white", "gain": 0.12, "filter": {"type": "hp", "hz": 4000, "order": 2},
             "env": {"type": "bell", "skew": 0.8, "power": 3.0}},
        ],
    },
    # ---------------------------------------------------------------- footsteps
    "footstep-gravel": {
        "seconds": 0.45, "peak": 0.8,
        "layers": [
            {"kind": "noise", "colour": "brown", "gain": 0.5, "length": 0.25, "filter": {"type": "lp", "hz": 180, "order": 2},
             "env": {"type": "exp", "attack": 0.002, "tau": 0.05}},
            {"kind": "grains", "count": 70, "t0": 0.0, "t1": 0.30, "skew": 2.2, "grain_ms": [1.5, 7], "gain": 0.9,
             "filter": {"type": "bp", "hz": 3200, "bw": 2.5}},
            {"kind": "noise", "colour": "white", "gain": 0.35, "filter": {"type": "bp", "hz": 1800, "bw": 2.0},
             "env": {"type": "exp", "attack": 0.002, "tau": 0.035}},
        ],
    },
    "footstep-wood": {
        "seconds": 0.4, "peak": 0.8,
        "layers": [
            {"kind": "modal", "modes": [(95, 0.09, 1.0), (210, 0.07, 0.6), (380, 0.05, 0.4), (720, 0.035, 0.25)],
             "detune": 0.03, "gain": 0.9},
            {"kind": "noise", "colour": "pink", "gain": 0.5, "filter": {"type": "bp", "hz": 700, "bw": 1.5},
             "env": {"type": "exp", "attack": 0.001, "tau": 0.012}},
            {"kind": "noise", "colour": "white", "gain": 0.2, "filter": {"type": "hp", "hz": 2500, "order": 2},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.001}},
        ],
    },
    # ---------------------------------------------------------------- impacts
    "impact-metal": {
        "seconds": 1.6, "peak": 0.8,
        "layers": [
            {"kind": "modal", "modes": [(410, 0.55, 1.0), (1127, 0.45, 0.8), (1923, 0.35, 0.6), (2870, 0.28, 0.45),
                                        (4310, 0.2, 0.35), (6120, 0.12, 0.2)], "detune": 0.02, "gain": 0.8},
            {"kind": "noise", "colour": "white", "gain": 0.6, "filter": {"type": "hp", "hz": 3000, "order": 2},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.003}},
            {"kind": "noise", "colour": "pink", "gain": 0.35, "filter": {"type": "bp", "hz": 800, "bw": 2.0},
             "env": {"type": "exp", "attack": 0.0005, "tau": 0.03}},
        ],
    },
    "impact-wood": {
        "seconds": 0.5, "peak": 0.8,
        "layers": [
            {"kind": "modal", "modes": [(180, 0.07, 1.0), (405, 0.06, 0.7), (760, 0.045, 0.5), (1240, 0.03, 0.3)],
             "detune": 0.03, "gain": 0.85},
            {"kind": "noise", "colour": "pink", "gain": 0.6, "filter": {"type": "bp", "hz": 1100, "bw": 2.0},
             "env": {"type": "exp", "attack": 0.0005, "tau": 0.008}},
            {"kind": "noise", "colour": "brown", "gain": 0.4, "filter": {"type": "lp", "hz": 300, "order": 2},
             "env": {"type": "exp", "attack": 0.001, "tau": 0.03}},
        ],
    },
    "hit-body": {
        "seconds": 0.4, "peak": 0.8,
        "layers": [
            {"kind": "tone", "freq": [150, 48, 0.07], "gain": 0.9, "length": 0.3,
             "env": {"type": "exp", "attack": 0.001, "tau": 0.07}},
            {"kind": "noise", "colour": "pink", "gain": 0.55, "filter": {"type": "bp", "hz": 1200, "bw": 2.0},
             "env": {"type": "exp", "attack": 0.0005, "tau": 0.025}},
            {"kind": "noise", "colour": "white", "gain": 0.3, "filter": {"type": "hp", "hz": 2500, "order": 2},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.002}},
            {"kind": "noise", "colour": "brown", "gain": 0.5, "filter": {"type": "lp", "hz": 250, "order": 2},
             "env": {"type": "exp", "attack": 0.001, "tau": 0.06}},
        ],
    },
    "explosion-soft": {
        "seconds": 2.6, "peak": 0.85,
        "layers": [
            {"kind": "noise", "colour": "brown", "gain": 1.0, "filter": {"type": "lp", "hz": [1400, 500, 150], "order": 2},
             "env": {"type": "exp", "attack": 0.012, "tau": 0.6}},
            {"kind": "tone", "freq": [62, 28, 0.5], "gain": 0.7, "length": 1.5, "env": {"type": "exp", "attack": 0.01, "tau": 0.5}},
            {"kind": "noise", "colour": "white", "gain": 0.35, "filter": {"type": "bp", "hz": 2500, "bw": 2.5},
             "env": {"type": "exp", "attack": 0.002, "tau": 0.04}},
            {"kind": "noise", "colour": "pink", "gain": 0.3, "start": 0.15, "filter": {"type": "lp", "hz": 900, "order": 2},
             "env": {"type": "exp", "attack": 0.05, "tau": 0.9}},
        ],
    },
    # ---------------------------------------------------------------- doors and water
    "door-creak": {
        "seconds": 1.8, "peak": 0.75,
        "layers": [
            {"kind": "pulse_train", "freq": [38, 62, 45, 90, 55], "jitter": 0.06, "start": 0.1, "length": 1.4, "gain": 0.8,
             "filter": {"type": "bp", "hz": 620, "bw": 0.9}, "env": {"type": "bell", "skew": 0.9, "power": 1.2}},
            {"kind": "pulse_train", "freq": [70, 110, 80], "jitter": 0.08, "start": 0.2, "length": 1.1, "gain": 0.3,
             "filter": {"type": "bp", "hz": 1100, "bw": 0.8}, "env": {"type": "bell", "skew": 1.0, "power": 1.5}},
            {"kind": "noise", "colour": "pink", "gain": 0.25, "start": 0.1, "length": 1.4,
             "filter": {"type": "bp", "hz": 260, "bw": 1.5}, "env": {"type": "bell", "skew": 0.9, "power": 1.2}},
        ],
    },
    "water-splash": {
        "seconds": 1.2, "peak": 0.8,
        "layers": [
            {"kind": "noise", "colour": "white", "gain": 0.8, "length": 0.6, "filter": {"type": "lp", "hz": [7000, 2500], "order": 2},
             "env": {"type": "exp", "attack": 0.002, "tau": 0.12}},
            {"kind": "noise", "colour": "pink", "gain": 0.4, "filter": {"type": "bp", "hz": 1200, "bw": 2.5},
             "env": {"type": "exp", "attack": 0.01, "tau": 0.2}},
            {"kind": "bubbles", "count": 24, "t0": 0.02, "t1": 0.8, "skew": 1.8, "f_range": [400, 2200], "rise": 1.8,
             "decay_ms": [15, 60], "gain": 0.5},
        ],
    },

    # ================================================================ second batch (2026-11-29)
    # Same idea as above: a transient, a body that says the material, a tail. Written by number, not by ear.

    # ---------------------------------------------------------------- breaking and hard materials
    "glass-break": {
        "seconds": 1.4, "peak": 0.8,
        "layers": [
            # the crack: a very short, very bright burst
            {"kind": "noise", "colour": "white", "gain": 0.7, "filter": {"type": "hp", "hz": 4000, "order": 2},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.004}},
            # the pane ringing: high, thin, inharmonic modes that die quickly
            {"kind": "modal", "modes": [(2350, 0.22, 1.0), (3410, 0.18, 0.8), (4870, 0.14, 0.7), (6320, 0.11, 0.55),
                                        (8050, 0.08, 0.4)], "detune": 0.03, "gain": 0.6},
            # the shards: many tiny bright grains, falling off over time
            {"kind": "grains", "count": 90, "t0": 0.02, "t1": 1.0, "skew": 1.7, "grain_ms": [0.8, 3.5], "gain": 0.7,
             "filter": {"type": "bp", "hz": 5200, "bw": 2.0}},
            # a few larger pieces landing: slightly lower, a little ring
            {"kind": "bubbles", "count": 7, "t0": 0.25, "t1": 1.1, "skew": 1.2, "f_range": [2600, 4200], "rise": 0.2,
             "decay_ms": [6, 18], "gain": 0.25},
        ],
    },
    "wood-crack": {
        "seconds": 0.35, "peak": 0.8,
        "layers": [
            # the snap: mid band, very fast
            {"kind": "noise", "colour": "white", "gain": 0.8, "filter": {"type": "bp", "hz": 1500, "bw": 2.5},
             "env": {"type": "exp", "attack": 0.0002, "tau": 0.004}},
            # the splinter: a short run of grains, mid-low
            {"kind": "grains", "count": 14, "t0": 0.0, "t1": 0.08, "skew": 1.5, "grain_ms": [2, 6], "gain": 0.45,
             "filter": {"type": "bp", "hz": 1100, "bw": 2.0}},
            # the body of the branch
            {"kind": "modal", "modes": [(140, 0.06, 1.0), (330, 0.05, 0.6), (610, 0.035, 0.4)], "detune": 0.04, "gain": 0.7},
            {"kind": "noise", "colour": "brown", "gain": 0.4, "filter": {"type": "lp", "hz": 260, "order": 2},
             "env": {"type": "exp", "attack": 0.001, "tau": 0.03}},
        ],
    },
    "metal-clank": {
        "seconds": 0.9, "peak": 0.8,
        "layers": [
            # a short, dull metal body, quicker and lower than impact-metal
            {"kind": "modal", "modes": [(310, 0.20, 1.0), (845, 0.16, 0.8), (1530, 0.12, 0.6), (2410, 0.09, 0.45),
                                        (3770, 0.06, 0.3)], "detune": 0.03, "gain": 0.8},
            {"kind": "noise", "colour": "white", "gain": 0.5, "filter": {"type": "hp", "hz": 2500, "order": 2},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.002}},
            {"kind": "noise", "colour": "pink", "gain": 0.4, "filter": {"type": "bp", "hz": 600, "bw": 2.0},
             "env": {"type": "exp", "attack": 0.0005, "tau": 0.02}},
        ],
    },
    "footstep-metal": {
        "seconds": 0.45, "peak": 0.8,
        "layers": [
            # a boot on a metal plate: a heel thud, then the plate ringing
            {"kind": "noise", "colour": "brown", "gain": 0.6, "length": 0.15, "filter": {"type": "lp", "hz": 220, "order": 2},
             "env": {"type": "exp", "attack": 0.001, "tau": 0.03}},
            {"kind": "modal", "modes": [(260, 0.12, 1.0), (690, 0.10, 0.7), (1480, 0.08, 0.5), (2900, 0.05, 0.35)],
             "detune": 0.03, "gain": 0.65},
            {"kind": "noise", "colour": "white", "gain": 0.35, "filter": {"type": "hp", "hz": 2500, "order": 2},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.0015}},
        ],
    },
    "bell-soft": {
        "seconds": 2.6, "peak": 0.75,
        "layers": [
            # a church-bell-like set: hum, prime, minor third, fifth, nominal, then higher partials; long decays
            {"kind": "modal", "modes": [(220, 2.0, 0.7), (440, 1.8, 1.0), (528, 1.4, 0.6), (660, 1.1, 0.45),
                                        (880, 0.9, 0.55), (1188, 0.55, 0.3), (1760, 0.35, 0.2)],
             "detune": 0.004, "gain": 0.9},
            # the soft strike (a felt mallet, not a hammer)
            {"kind": "noise", "colour": "pink", "gain": 0.25, "filter": {"type": "bp", "hz": 900, "bw": 2.0},
             "env": {"type": "exp", "attack": 0.002, "tau": 0.012}},
        ],
    },

    # ---------------------------------------------------------------- soft materials
    "paper-rustle": {
        "seconds": 0.9, "peak": 0.8,
        "layers": [
            # many small dry grains in the upper mids: fibres catching
            {"kind": "grains", "count": 130, "t0": 0.0, "t1": 0.7, "skew": 1.0, "grain_ms": [1.0, 5.0], "gain": 0.9,
             "filter": {"type": "bp", "hz": 4800, "bw": 2.2}},
            # a thin swish of air from the movement
            {"kind": "noise", "colour": "white", "gain": 0.18, "length": 0.8, "filter": {"type": "bp", "hz": 3500, "bw": 2.5},
             "env": {"type": "bell", "skew": 1.0, "power": 1.5}},
        ],
    },
    "cloth-swish": {
        "seconds": 0.6, "peak": 0.8,
        "layers": [
            # a soft, low-mid band that rises and falls: fabric moving past a mic
            {"kind": "noise", "colour": "pink", "gain": 1.0, "filter": {"type": "bp", "hz": [350, 1100, 600], "bw": 2.5},
             "env": {"type": "bell", "skew": 0.9, "power": 1.4}},
            {"kind": "noise", "colour": "brown", "gain": 0.35, "filter": {"type": "lp", "hz": 400, "order": 2},
             "env": {"type": "bell", "skew": 1.0, "power": 1.2}},
            {"kind": "grains", "count": 25, "t0": 0.05, "t1": 0.5, "skew": 1.0, "grain_ms": [2, 6], "gain": 0.12,
             "filter": {"type": "bp", "hz": 3000, "bw": 2.0}},
        ],
    },
    "rope-creak": {
        "seconds": 1.2, "peak": 0.75,
        "layers": [
            # slow stick-slip: a low pulse rate, resonance lower than a door hinge
            {"kind": "pulse_train", "freq": [22, 36, 28, 48, 30], "jitter": 0.10, "start": 0.05, "length": 1.0, "gain": 0.8,
             "filter": {"type": "bp", "hz": 420, "bw": 0.8}, "env": {"type": "bell", "skew": 1.0, "power": 1.2}},
            # fibres scraping: a quiet rough band
            {"kind": "noise", "colour": "pink", "gain": 0.22, "start": 0.05, "length": 1.0,
             "filter": {"type": "bp", "hz": 900, "bw": 1.8}, "env": {"type": "bell", "skew": 1.0, "power": 1.4}},
            {"kind": "grains", "count": 40, "t0": 0.05, "t1": 1.0, "skew": 1.0, "grain_ms": [1, 4], "gain": 0.2,
             "filter": {"type": "bp", "hz": 2200, "bw": 2.0}},
        ],
    },
    "footstep-snow": {
        "seconds": 0.5, "peak": 0.8,
        "layers": [
            # a soft, low squeak of compression, no hard thud
            {"kind": "noise", "colour": "brown", "gain": 0.45, "length": 0.2, "filter": {"type": "lp", "hz": 140, "order": 2},
             "env": {"type": "exp", "attack": 0.004, "tau": 0.05}},
            # fine crunch: longer, softer grains than gravel, lower band
            {"kind": "grains", "count": 85, "t0": 0.0, "t1": 0.34, "skew": 1.4, "grain_ms": [3, 12], "gain": 0.9,
             "filter": {"type": "bp", "hz": 1700, "bw": 2.2}},
            {"kind": "noise", "colour": "pink", "gain": 0.3, "length": 0.3, "filter": {"type": "bp", "hz": 1200, "bw": 2.0},
             "env": {"type": "exp", "attack": 0.01, "tau": 0.06}},
        ],
    },

    # ---------------------------------------------------------------- swings and air
    "sword-whoosh": {
        "seconds": 0.5, "peak": 0.8,
        "layers": [
            # a narrow, fast band sweeping high: a thin blade cutting air
            {"kind": "noise", "colour": "white", "gain": 1.0, "filter": {"type": "bp", "hz": [1400, 4600, 2400], "bw": 1.4},
             "env": {"type": "bell", "skew": 0.7, "power": 2.0}},
            {"kind": "noise", "colour": "white", "gain": 0.15, "filter": {"type": "hp", "hz": 5000, "order": 2},
             "env": {"type": "bell", "skew": 0.7, "power": 3.0}},
            # a faint metallic ring riding the swing
            {"kind": "tone", "freq": [2600, 1900, 0.2], "gain": 0.07, "length": 0.4, "env": {"type": "bell", "skew": 0.7, "power": 2.0}},
        ],
    },
    "punch-whoosh": {
        "seconds": 0.35, "peak": 0.8,
        "layers": [
            # a heavier, lower swing than the sword: wide band, low centre
            {"kind": "noise", "colour": "pink", "gain": 1.0, "filter": {"type": "bp", "hz": [300, 1300, 600], "bw": 2.5},
             "env": {"type": "bell", "skew": 0.7, "power": 1.6}},
            {"kind": "noise", "colour": "brown", "gain": 0.45, "filter": {"type": "lp", "hz": 350, "order": 2},
             "env": {"type": "bell", "skew": 0.75, "power": 1.5}},
        ],
    },
    "wind-gust": {
        "seconds": 2.2, "peak": 0.75,
        "layers": [
            # slow swells of low, soft noise; no bright components at all
            {"kind": "noise", "colour": "brown", "gain": 1.0, "filter": {"type": "lp", "hz": [250, 600, 350, 700, 300], "order": 2},
             "env": {"type": "bell", "skew": 1.0, "power": 1.0}},
            {"kind": "noise", "colour": "pink", "gain": 0.4, "filter": {"type": "bp", "hz": [350, 900, 500, 1000, 400], "bw": 2.0},
             "env": {"type": "bell", "skew": 1.1, "power": 1.5}},
        ],
    },

    # ---------------------------------------------------------------- nature and energy
    "rain-tick": {
        "seconds": 1.5, "peak": 0.75,
        "layers": [
            # many tiny drop impacts spread evenly: the main texture
            {"kind": "grains", "count": 240, "t0": 0.0, "t1": 1.4, "skew": 1.0, "grain_ms": [0.5, 2.5], "gain": 0.9,
             "filter": {"type": "hp", "hz": 3000, "order": 2}},
            # fewer, slightly bigger drops with a short pitched plink
            {"kind": "bubbles", "count": 30, "t0": 0.0, "t1": 1.4, "skew": 1.0, "f_range": [1800, 4200], "rise": 0.8,
             "decay_ms": [4, 14], "gain": 0.3},
            # the bed: a thin hiss of many drops too small to hear singly
            {"kind": "noise", "colour": "white", "gain": 0.12, "filter": {"type": "hp", "hz": 4500, "order": 2},
             "env": {"type": "flat", "attack": 0.1, "release": 0.2}},
        ],
    },
    "bird-chirp-synth": {
        "seconds": 0.7, "peak": 0.7,
        "layers": [
            # three short rising/falling whistles, each with a faint 2nd harmonic and fast vibrato
            {"kind": "tone", "freq": [3000, 4600, 0.03], "partials": [(1, 1.0), (2, 0.18)], "vibrato": [38, 0.015],
             "start": 0.02, "length": 0.09, "gain": 1.0, "env": {"type": "bell", "skew": 1.0, "power": 1.2}},
            {"kind": "tone", "freq": [4800, 3300, 0.04], "partials": [(1, 1.0), (2, 0.18)], "vibrato": [42, 0.012],
             "start": 0.16, "length": 0.11, "gain": 0.85, "env": {"type": "bell", "skew": 1.0, "power": 1.2}},
            {"kind": "tone", "freq": [3400, 5200, 0.025], "partials": [(1, 1.0), (2, 0.18)], "vibrato": [36, 0.015],
             "start": 0.32, "length": 0.08, "gain": 0.9, "env": {"type": "bell", "skew": 1.0, "power": 1.2}},
            {"kind": "tone", "freq": [5200, 3600, 0.03], "partials": [(1, 1.0), (2, 0.15)], "vibrato": [40, 0.012],
             "start": 0.44, "length": 0.10, "gain": 0.7, "env": {"type": "bell", "skew": 1.0, "power": 1.2}},
            # a breath of outdoor air under the calls; also the only part a seed changes
            {"kind": "noise", "colour": "pink", "gain": 0.03, "filter": {"type": "bp", "hz": 5500, "bw": 2.0},
             "env": {"type": "flat", "attack": 0.05, "release": 0.1}},
        ],
    },
    "electric-zap": {
        "seconds": 0.6, "peak": 0.8,
        "layers": [
            # a fast falling buzz: saw wave gliding down
            {"kind": "tone", "freq": [3800, 900, 0.12], "wave": "saw", "gain": 0.6, "length": 0.45,
             "env": {"type": "exp", "attack": 0.001, "tau": 0.12}},
            # the crackle: irregular sharp pulses, high-passed
            {"kind": "pulse_train", "freq": [260, 420, 140, 60], "jitter": 0.35, "gain": 0.7, "length": 0.5,
             "filter": {"type": "hp", "hz": 2500, "order": 2}, "env": {"type": "exp", "attack": 0.001, "tau": 0.15}},
            # mains hum under it: 50 Hz and a harmonic, so it reads as electricity
            {"kind": "tone", "freq": 50, "wave": "saw", "gain": 0.3, "length": 0.5, "env": {"type": "exp", "attack": 0.002, "tau": 0.2}},
            {"kind": "noise", "colour": "white", "gain": 0.3, "filter": {"type": "hp", "hz": 4000, "order": 2},
             "env": {"type": "exp", "attack": 0.0002, "tau": 0.06}},
        ],
    },
    "fire-crackle": {
        "seconds": 2.0, "peak": 0.75,
        "layers": [
            # the pops and snaps: sparse, short, mid-bright, uneven (skew packs a few early)
            {"kind": "grains", "count": 55, "t0": 0.0, "t1": 1.8, "skew": 1.3, "grain_ms": [0.8, 4.0], "gain": 0.9,
             "filter": {"type": "bp", "hz": 2400, "bw": 2.2}},
            # a handful of louder, lower pops
            {"kind": "grains", "count": 8, "t0": 0.05, "t1": 1.8, "skew": 1.0, "grain_ms": [3, 8], "gain": 0.6,
             "filter": {"type": "bp", "hz": 900, "bw": 2.0}},
            # the roar: soft low noise, steady
            {"kind": "noise", "colour": "pink", "gain": 0.3, "filter": {"type": "lp", "hz": 700, "order": 2},
             "env": {"type": "flat", "attack": 0.15, "release": 0.3}},
            # the hiss of burning moisture
            {"kind": "noise", "colour": "white", "gain": 0.1, "filter": {"type": "hp", "hz": 4500, "order": 2},
             "env": {"type": "flat", "attack": 0.15, "release": 0.3}},
        ],
    },
    # ---------------------------------------------------------------- effects pairings (added 2026-11-29)
    "smoke-soft": {
        "seconds": 2.4, "peak": 0.7,
        "layers": [
            # a low, slow breath: brown noise swelling and ebbing, no bright content
            {"kind": "noise", "colour": "brown", "gain": 1.0, "filter": {"type": "lp", "hz": [160, 320, 220, 280, 150], "order": 2},
             "env": {"type": "bell", "skew": 1.0, "power": 1.3}},
            # a faint airy layer a little later, like gas leaving a vent
            {"kind": "noise", "colour": "pink", "gain": 0.22, "start": 0.2, "filter": {"type": "bp", "hz": [450, 700, 500], "bw": 2.0},
             "env": {"type": "bell", "skew": 1.1, "power": 1.8}},
        ],
    },
    "flash-crack": {
        "seconds": 0.15, "peak": 0.8,
        "layers": [
            # the crack: a very short, bright burst
            {"kind": "noise", "colour": "white", "gain": 1.0, "filter": {"type": "hp", "hz": 3500, "order": 2},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.004}},
            # a falling click under it so it has a pitch to hang on
            {"kind": "tone", "freq": [5200, 900, 0.01], "gain": 0.5, "length": 0.08,
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.012}},
            # a short mid body, gone in a tenth of a second
            {"kind": "noise", "colour": "pink", "gain": 0.45, "filter": {"type": "bp", "hz": 1800, "bw": 2.0},
             "env": {"type": "exp", "attack": 0.0003, "tau": 0.025}},
        ],
    },
    "gun-shot-small": {
        "seconds": 0.9, "peak": 0.85,
        "layers": [
            # the crack: bright and instant
            {"kind": "noise", "colour": "white", "gain": 1.0, "filter": {"type": "bp", "hz": 2200, "bw": 3.0},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.012}},
            {"kind": "noise", "colour": "white", "gain": 0.5, "filter": {"type": "hp", "hz": 5000, "order": 2},
             "env": {"type": "exp", "attack": 0.0001, "tau": 0.003}},
            # the punch: a fast pitch drop
            {"kind": "tone", "freq": [190, 55, 0.04], "gain": 0.8, "length": 0.3,
             "env": {"type": "exp", "attack": 0.0005, "tau": 0.06}},
            # the body of the report
            {"kind": "noise", "colour": "brown", "gain": 0.8, "filter": {"type": "lp", "hz": 450, "order": 2},
             "env": {"type": "exp", "attack": 0.0008, "tau": 0.12}},
            # a short room tail
            {"kind": "noise", "colour": "pink", "gain": 0.22, "start": 0.04, "filter": {"type": "lp", "hz": 1200, "order": 2},
             "env": {"type": "exp", "attack": 0.02, "tau": 0.25}},
        ],
    },
}


# ====================================================================== foley batch (2026-11-29)
# Used by sfxlab/foley.py. Every number below is a house choice made on paper; nobody has judged these by ear.
# The older footstep-* presets above are left exactly as they were.

def _noise(colour, gain, ftype, hz, attack, tau, start=0.0, bw=None, **more):
    """A filtered noise burst: the transient, body or tail of a hit."""
    filt = {"type": ftype, "hz": hz}
    if bw is not None:
        filt["bw"] = bw
    layer = {"kind": "noise", "colour": colour, "gain": gain, "filter": filt,
             "env": {"type": "exp", "attack": attack, "tau": tau}}
    if start:
        layer["start"] = start
    layer.update(more)
    return layer


def _swell(colour, gain, ftype, hz, skew, power, start=0.0, length=None, bw=None, **more):
    """Filtered noise that rises and falls: movement through air, fabric, a push of water."""
    filt = {"type": ftype, "hz": hz}
    if bw is not None:
        filt["bw"] = bw
    layer = {"kind": "noise", "colour": colour, "gain": gain, "filter": filt,
             "env": {"type": "bell", "skew": skew, "power": power}}
    if start:
        layer["start"] = start
    if length is not None:
        layer["length"] = length
    layer.update(more)
    return layer


def _grains(count, gain, t1, ms, ftype, hz, start=0.0, bw=None, skew=1.0):
    """Many tiny bursts: grit, blades, crystals, debris."""
    filt = {"type": ftype, "hz": hz}
    if bw is not None:
        filt["bw"] = bw
    layer = {"kind": "grains", "count": count, "t0": 0.0, "t1": t1, "skew": skew, "grain_ms": list(ms),
             "gain": gain, "filter": filt}
    if start:
        layer["start"] = start
    return layer


def _glide(f0, f1, tau_f, gain, attack, tau, start=0.0, **more):
    """A sine that glides in pitch: the weight of a landing, the gulp of water."""
    layer = {"kind": "tone", "freq": [f0, f1, tau_f], "gain": gain, "env": {"type": "exp", "attack": attack, "tau": tau}}
    if start:
        layer["start"] = start
    layer.update(more)
    return layer


def _modal(modes, gain, start=0.0, detune=0.04):
    layer = {"kind": "modal", "modes": modes, "detune": detune, "gain": gain}
    if start:
        layer["start"] = start
    return layer


def _bubbles(count, gain, t1, f_range, rise, decay_ms, start=0.0, skew=1.4):
    layer = {"kind": "bubbles", "count": count, "t0": 0.0, "t1": t1, "skew": skew, "f_range": list(f_range),
             "rise": rise, "decay_ms": list(decay_ms), "gain": gain}
    if start:
        layer["start"] = start
    return layer


# how far a variant may move a footstep; interface sounds move much less
_STEP_VARY = {"semitones": 1.6, "gain_db": 2.5, "time": 0.18}
_UI_VARY = {"semitones": 0.25, "gain_db": 0.8, "time": 0.05}


def _step(seconds, peak, layers):
    return {"seconds": seconds, "peak": peak, "vary": _STEP_VARY, "layers": layers}


_FOLEY = {
    # ---------------------------------------------------------------- footsteps: heel at 0, toe roll, surface tail
    "step-stone": _step(0.40, 0.80, [
        _noise("white", 1.0, "bp", 2400, 0.0003, 0.006, bw=2.0),                      # heel click
        _noise("pink", 0.75, "bp", 650, 0.001, 0.018, bw=1.6),                        # heel body
        _glide(140, 70, 0.025, 0.45, 0.002, 0.03),                                    # weight
        _modal([(1850, 0.016, 1.0), (2630, 0.012, 0.7), (3920, 0.009, 0.5)], 0.35),   # hard, very short ring
        _noise("white", 0.45, "bp", 3200, 0.002, 0.008, start=0.075, bw=1.8),         # toe
        _noise("pink", 0.30, "bp", 900, 0.002, 0.015, start=0.075, bw=1.5),
        _grains(18, 0.18, 0.14, (0.5, 2.0), "hp", 4500, start=0.008),                 # grit scuff
        _noise("pink", 0.07, "lp", 1800, 0.010, 0.07, start=0.012),                   # small room tail
    ]),
    "step-wood": _step(0.50, 0.80, [
        _noise("pink", 0.80, "bp", 900, 0.0008, 0.009, bw=1.8),                       # heel knock
        _modal([(105, 0.085, 1.0), (232, 0.065, 0.7), (415, 0.045, 0.45), (780, 0.025, 0.25)], 1.0),   # board
        _noise("white", 0.30, "hp", 2800, 0.0002, 0.0012),                            # click
        _modal([(150, 0.05, 1.0), (345, 0.04, 0.6), (640, 0.025, 0.35)], 0.45, start=0.085),           # toe
        _noise("pink", 0.30, "bp", 1400, 0.001, 0.007, start=0.085, bw=1.6),
        {"kind": "pulse_train", "freq": [60, 95, 70], "jitter": 0.12, "start": 0.12, "length": 0.14, "gain": 0.07,
         "filter": {"type": "bp", "hz": 700, "bw": 0.8}, "env": {"type": "bell", "skew": 1.0, "power": 1.3}},  # creak
        _noise("brown", 0.15, "lp", 500, 0.010, 0.08, start=0.01),                    # hollow tail
    ]),
    "step-grass": _step(0.45, 0.60, [
        _noise("brown", 0.60, "lp", 160, 0.003, 0.035),                               # soft weight
        _noise("pink", 0.80, "bp", 2600, 0.005, 0.035, bw=2.2),                       # blades pressed flat
        _grains(60, 0.80, 0.22, (2.0, 8.0), "bp", 3400, bw=1.6, skew=1.6),            # rustle
        _grains(8, 0.30, 0.12, (1.0, 2.5), "bp", 2200, bw=1.5),                       # a few stems snapping
        _noise("pink", 0.35, "bp", 4300, 0.015, 0.04, start=0.09, bw=1.5),            # toe brushing through
        _grains(30, 0.40, 0.16, (2.0, 6.0), "bp", 4000, start=0.085, bw=1.5),
    ]),
    "step-gravel": _step(0.50, 0.80, [
        _noise("brown", 0.60, "lp", 200, 0.002, 0.04),                                # weight
        _noise("white", 0.80, "bp", 1700, 0.001, 0.020, bw=2.0),                      # first crunch
        _grains(55, 0.90, 0.16, (1.5, 6.0), "bp", 3000, bw=2.2, skew=2.0),            # small stones
        _grains(10, 0.50, 0.20, (3.0, 9.0), "bp", 1100, start=0.008, bw=1.5),         # bigger stones
        _grains(45, 0.70, 0.17, (1.0, 5.0), "bp", 3800, start=0.085, bw=2.0, skew=1.5),   # toe push
        _noise("white", 0.35, "bp", 2500, 0.008, 0.03, start=0.085, bw=2.0),
        _grains(12, 0.20, 0.20, (1.0, 3.0), "hp", 4000, start=0.20),                  # settling
    ]),
    "step-sand": _step(0.50, 0.55, [
        _noise("brown", 0.70, "lp", 220, 0.005, 0.05),                                # dull weight
        _noise("pink", 0.80, "bp", [1200, 2400], 0.006, 0.05, bw=2.4),                # compression
        _grains(220, 0.45, 0.20, (0.4, 1.6), "bp", 3600, bw=1.8, skew=1.4),           # fine grain hiss
        _swell("pink", 0.50, "bp", [2600, 1500], 0.8, 1.5, start=0.10, length=0.20, bw=2.0),   # toe push
        _grains(120, 0.30, 0.18, (0.4, 1.2), "bp", 4200, start=0.10, bw=1.6),
    ]),
    "step-snow": _step(0.55, 0.65, [
        _noise("brown", 0.50, "lp", 140, 0.004, 0.05),                                # weight
        _noise("pink", 0.80, "bp", 1300, 0.003, 0.03, bw=2.0),                        # first crunch
        {"kind": "pulse_train", "freq": [220, 480, 330, 600], "jitter": 0.25, "start": 0.01, "length": 0.20,
         "gain": 0.35, "filter": {"type": "bp", "hz": 1500, "bw": 1.2},
         "env": {"type": "bell", "skew": 0.7, "power": 1.3}},                         # compression squeak
        _grains(90, 0.80, 0.22, (2.0, 10.0), "bp", 1900, bw=1.8, skew=1.3),           # crystals
        _grains(55, 0.55, 0.18, (2.0, 8.0), "bp", 2600, start=0.11, bw=1.6),          # toe
        _noise("pink", 0.30, "bp", 900, 0.010, 0.04, start=0.11, bw=1.8),
    ]),
    "step-metal": _step(0.55, 0.75, [
        _noise("brown", 0.60, "lp", 240, 0.001, 0.025),                               # heel thud
        _modal([(212, 0.16, 1.0), (547, 0.13, 0.7), (1130, 0.10, 0.55), (1870, 0.075, 0.4), (3140, 0.05, 0.3),
                (4650, 0.03, 0.2)], 0.75),                                            # the plate rings
        _noise("white", 0.55, "bp", 4200, 0.0002, 0.0015, bw=1.8),                    # boot click
        _noise("pink", 0.45, "bp", 1500, 0.0006, 0.008, bw=1.8),
        _modal([(547, 0.06, 0.6), (1130, 0.05, 0.8), (2420, 0.035, 0.5)], 0.35, start=0.08),          # toe
        _noise("white", 0.25, "bp", 5000, 0.0003, 0.001, start=0.08, bw=1.4),
        _grains(10, 0.12, 0.15, (1.0, 2.0), "bp", 3500, start=0.04, bw=1.5),          # loose plate rattle
    ]),
    "step-wool": _step(0.40, 0.40, [
        _noise("brown", 1.0, "lp", 190, 0.004, 0.04),                                 # muffled weight
        _glide(110, 70, 0.03, 0.50, 0.004, 0.035),
        _noise("pink", 0.55, "bp", 650, 0.004, 0.03, bw=1.8),                         # fibres giving way
        _swell("pink", 0.20, "bp", [900, 500], 0.8, 1.4, start=0.07, length=0.14, bw=1.6),            # soft toe
        _grains(25, 0.10, 0.12, (3.0, 8.0), "bp", 1100, bw=1.5),
    ]),
    "step-water": _step(0.55, 0.70, [
        _noise("white", 0.90, "bp", 1500, 0.001, 0.012, bw=2.5),                      # slap on the surface
        _noise("brown", 0.50, "lp", 300, 0.003, 0.04),                                # cavity thud
        _glide(180, 420, 0.04, 0.35, 0.003, 0.035),                                   # plunk
        _noise("white", 0.45, "bp", [5000, 2800], 0.010, 0.07, start=0.006, bw=2.2),  # spray
        _bubbles(16, 0.50, 0.20, (500, 2400), 1.6, (8, 30), start=0.01, skew=1.6),
        _swell("pink", 0.40, "bp", [700, 1500, 900], 0.8, 1.4, start=0.10, length=0.22, bw=2.0),      # foot slosh
        _bubbles(8, 0.20, 0.22, (1500, 4000), 0.6, (4, 12), start=0.20),              # drips back
    ]),

    # ---------------------------------------------------------------- swings: the loudest part goes on the fast frame
    "swoosh-light": {"seconds": 0.34, "peak": 0.70, "anchor": "peak", "layers": [
        _swell("pink", 1.0, "bp", [700, 2600, 1500], 0.75, 2.2, bw=1.8),              # moving air
        _swell("white", 0.35, "bp", [2500, 6500, 3500], 0.75, 3.5, bw=0.9),           # thin leading edge
        _swell("brown", 0.15, "lp", 450, 0.8, 2.0),                                   # a little weight
    ]},
    "swoosh-heavy": {"seconds": 0.68, "peak": 0.80, "anchor": "peak", "layers": [
        _swell("brown", 0.90, "lp", [150, 600, 250], 0.75, 2.0),                      # the mass
        _swell("pink", 1.0, "bp", [220, 950, 380], 0.75, 2.2, bw=2.0),                # body
        _swell("pink", 0.35, "bp", [400, 1400, 600], 0.75, 3.0, bw=1.2, am={"rate": 28, "depth": 0.5, "jitter": 0.3}),
        _swell("white", 0.18, "bp", [1200, 3200, 1500], 0.75, 4.0, bw=1.2),           # edge at the fastest point
        {"kind": "tone", "freq": [92, 55, 0.2], "gain": 0.30, "env": {"type": "bell", "skew": 0.75, "power": 3.0}},
    ]},
    "swoosh-cape": {"seconds": 0.75, "peak": 0.65, "anchor": "peak", "layers": [
        _swell("pink", 1.0, "bp", [300, 900, 450], 0.75, 1.6, bw=2.2, am={"rate": 13, "depth": 0.75, "jitter": 0.35}),
        _swell("white", 0.28, "bp", [2200, 4200, 2600], 0.75, 2.2, bw=1.6,
               am={"rate": 23, "depth": 0.8, "jitter": 0.4}),                         # fabric edge fluttering
        _swell("brown", 0.40, "lp", 300, 0.75, 1.6, am={"rate": 9, "depth": 0.7, "jitter": 0.3}),
        _grains(18, 0.30, 0.36, (3.0, 10.0), "bp", 1400, start=0.14, bw=1.8),         # cloth snaps
        _noise("pink", 0.25, "bp", 1800, 0.001, 0.014, start=0.46, bw=1.8),           # the last flap
    ]},
    "swoosh-sword": {"seconds": 0.46, "peak": 0.75, "anchor": "peak", "layers": [
        _swell("white", 1.0, "bp", [1600, 5200, 2600], 0.70, 2.6, bw=0.9),            # the blade in the air
        _swell("white", 0.45, "bp", [2400, 7800, 4000], 0.70, 3.5, bw=0.5),           # a second, thinner edge
        _swell("pink", 0.45, "bp", [500, 1600, 800], 0.72, 2.2, bw=1.8),              # air body
        {"kind": "tone", "freq": [3150, 2750, 0.2], "partials": [(1, 1.0), (1.51, 0.5), (2.31, 0.3)], "gain": 0.07,
         "env": {"type": "bell", "skew": 0.70, "power": 2.0}},                        # steel singing
    ]},

    # ---------------------------------------------------------------- body movement
    "jump": {"seconds": 0.48, "peak": 0.70, "layers": [
        _noise("pink", 0.80, "bp", 1100, 0.002, 0.025, bw=2.2),                       # push-off scuff
        _noise("brown", 0.70, "lp", 220, 0.002, 0.045),                               # push-off weight
        _grains(14, 0.30, 0.08, (1.0, 4.0), "bp", 3000, bw=2.0),
        _swell("pink", 0.50, "bp", [350, 900, 1900], 0.8, 1.6, start=0.03, length=0.40, bw=1.8),      # rising air
        _swell("pink", 0.25, "bp", [700, 1500], 0.8, 1.4, start=0.04, length=0.24, bw=1.8,
               am={"rate": 18, "depth": 0.6, "jitter": 0.3}),                         # clothes
    ]},
    "land-soft": {"seconds": 0.60, "peak": 0.65, "layers": [
        _noise("pink", 0.70, "bp", 800, 0.002, 0.020, bw=2.0),                        # first foot
        _noise("brown", 1.0, "lp", 200, 0.003, 0.07),                                 # body weight
        _glide(110, 60, 0.05, 0.50, 0.003, 0.06),
        _noise("pink", 0.45, "bp", 900, 0.002, 0.018, start=0.028, bw=2.0),           # second foot
        _swell("pink", 0.18, "bp", [1500, 700], 0.8, 1.4, start=0.05, length=0.32, bw=1.8,
               am={"rate": 12, "depth": 0.5, "jitter": 0.3}),                         # clothes settling
        _grains(16, 0.20, 0.20, (1.0, 4.0), "bp", 3200, bw=2.0, skew=1.6),
    ]},
    "land-heavy": {"seconds": 1.30, "peak": 0.87, "layers": [
        _noise("white", 0.70, "bp", 2200, 0.0005, 0.012, bw=2.5),                     # crack of contact
        _glide(150, 38, 0.06, 1.0, 0.001, 0.16),                                      # punch
        _noise("brown", 0.90, "lp", [500, 180, 90], 0.002, 0.18),                     # ground
        _noise("pink", 0.60, "bp", 520, 0.001, 0.045, bw=1.8),                        # knock
        _noise("pink", 0.50, "bp", 700, 0.002, 0.03, start=0.04, bw=1.8),             # second foot
        _grains(70, 0.35, 0.60, (1.5, 7.0), "bp", 2400, start=0.03, bw=2.2, skew=2.0),                # debris
        _noise("pink", 0.20, "lp", [1600, 500], 0.030, 0.25, start=0.05),             # dust
        _swell("pink", 0.15, "bp", [900, 450], 0.8, 1.4, start=0.07, length=0.42, bw=1.8,
               am={"rate": 10, "depth": 0.5, "jitter": 0.3}),
    ]},
    "cloth-rustle": {"seconds": 0.85, "peak": 0.55, "vary": {"semitones": 1.8, "gain_db": 3.0, "time": 0.2}, "layers": [
        _swell("pink", 0.80, "bp", [900, 1900, 1100], 0.8, 1.5, length=0.30, bw=1.8,
               am={"rate": 24, "depth": 0.6, "jitter": 0.5}),
        _swell("pink", 1.0, "bp", [600, 1500, 800], 1.0, 1.6, start=0.22, length=0.32, bw=2.0,
               am={"rate": 17, "depth": 0.7, "jitter": 0.5}),
        _swell("white", 0.35, "bp", [2500, 4200, 2200], 0.9, 1.5, start=0.46, length=0.32, bw=1.6,
               am={"rate": 29, "depth": 0.65, "jitter": 0.5}),
        _grains(80, 0.22, 0.72, (1.5, 6.0), "bp", 2600, bw=2.0),                      # fibres
        _swell("brown", 0.15, "lp", 350, 1.0, 1.2, length=0.75),
    ]},
    "splash-big": {"seconds": 1.90, "peak": 0.85, "layers": [
        _noise("white", 0.90, "bp", 1800, 0.001, 0.025, bw=3.0),                      # slap
        _glide(120, 45, 0.08, 0.80, 0.002, 0.12),                                     # plunge
        _noise("brown", 0.70, "lp", [600, 250], 0.003, 0.20),                         # cavity
        _noise("white", 0.60, "lp", [8000, 3000], 0.015, 0.22, start=0.01),           # crown spray
        _glide(140, 360, 0.09, 0.35, 0.010, 0.07, start=0.09),                        # gulp
        _bubbles(55, 0.55, 1.20, (300, 1800), 1.8, (12, 55), start=0.05, skew=1.8),
        _grains(120, 0.25, 1.00, (1.0, 4.0), "bp", 3500, start=0.25, bw=2.0, skew=1.3),               # water falling back
        _bubbles(18, 0.22, 1.10, (1500, 4500), 0.7, (4, 14), start=0.50),             # last drops
    ]},

    # ---------------------------------------------------------------- loops
    "wind-loop": {"seconds": 8.0, "peak": 0.50, "loop": True, "vary": {"semitones": 2.0, "gain_db": 2.0, "time": 0.2},
                  "layers": [
        {"kind": "loop_noise", "colour": "brown", "gain": 0.80, "filter": {"type": "lp", "hz": 130},
         "sweep_to": {"type": "lp", "hz": 320}, "swell": {"shape": "gusts", "period_s": 8.0, "depth": 0.55, "group": 1}},
        {"kind": "loop_noise", "colour": "pink", "gain": 1.0, "filter": {"type": "bp", "hz": 340, "bw": 2.0},
         "sweep_to": {"type": "bp", "hz": 850, "bw": 1.8},
         "swell": {"shape": "gusts", "period_s": 8.0, "depth": 0.70, "group": 1}},
        {"kind": "loop_noise", "colour": "white", "gain": 0.12, "filter": {"type": "bp", "hz": 620, "bw": 0.2},
         "sweep_to": {"type": "bp", "hz": 930, "bw": 0.18},
         "swell": {"shape": "gusts", "period_s": 8.0, "depth": 0.95, "sharp": 2.0, "group": 2}},    # whistle
        {"kind": "loop_noise", "colour": "white", "gain": 0.07, "filter": {"type": "bp", "hz": 3500, "bw": 1.8},
         "swell": {"shape": "gusts", "period_s": 8.0, "depth": 0.90, "sharp": 2.0, "group": 1}},    # air hiss
    ]},
    "water-loop": {"seconds": 10.0, "peak": 0.55, "loop": True,
                   "vary": {"semitones": 1.5, "gain_db": 2.0, "time": 0.15}, "layers": [
        {"kind": "loop_noise", "colour": "pink", "gain": 0.30, "filter": {"type": "lp", "hz": 700},
         "swell": {"shape": "gusts", "period_s": 10.0, "depth": 0.30, "group": 3}},                 # far water
        {"kind": "loop_noise", "colour": "brown", "gain": 1.0, "filter": {"type": "lp", "hz": 220},
         "sweep_to": {"type": "lp", "hz": 950},
         "swell": {"shape": "wave", "period_s": 5.0, "depth": 0.85, "sharp": 2.0, "group": 1}},     # the wave builds
        {"kind": "loop_noise", "colour": "pink", "gain": 0.45, "filter": {"type": "bp", "hz": 1800, "bw": 2.4},
         "swell": {"shape": "wave", "period_s": 5.0, "depth": 0.97, "sharp": 5.0, "lag": 0.06, "group": 1}},  # breaks
        {"kind": "loop_noise", "colour": "pink", "gain": 0.12, "filter": {"type": "bp", "hz": 5500, "bw": 1.4},
         "swell": {"shape": "wave", "period_s": 5.0, "depth": 0.95, "sharp": 3.0, "lag": 0.18, "group": 1}},  # foam
        {"kind": "loop_events", "event": "bubble", "per_s": 14, "f_range": [450, 2200], "rise": 1.4,
         "decay_ms": [8, 30], "gain": 0.18,
         "swell": {"shape": "wave", "period_s": 5.0, "depth": 0.85, "sharp": 2.0, "lag": 0.14, "group": 1}},
        {"kind": "loop_events", "event": "bubble", "per_s": 2.0, "f_range": [180, 420], "rise": 0.9,
         "decay_ms": [30, 80], "gain": 0.16},                                                       # lapping
    ]},

    # ---------------------------------------------------------------- impacts
    "impact-stone": {"seconds": 0.75, "peak": 0.82, "layers": [
        _noise("white", 0.90, "bp", 3200, 0.0002, 0.006, bw=2.0),                     # crack
        _noise("pink", 0.80, "bp", 900, 0.001, 0.020, bw=1.6),                        # knock
        _noise("brown", 0.80, "lp", 200, 0.002, 0.07),                                # body
        _modal([(940, 0.040, 1.0), (1610, 0.030, 0.7), (2700, 0.022, 0.5)], 0.35),
        _grains(40, 0.35, 0.35, (1.0, 4.0), "bp", 3600, start=0.015, bw=2.0, skew=2.0),               # chips
        _noise("pink", 0.10, "lp", 1500, 0.010, 0.12, start=0.02),
    ]},
    "impact-soft": {"seconds": 0.50, "peak": 0.65, "layers": [
        _noise("brown", 1.0, "lp", 220, 0.003, 0.06),                                 # padded thud
        _glide(120, 55, 0.04, 0.70, 0.002, 0.05),
        _noise("pink", 0.50, "bp", 500, 0.002, 0.025, bw=1.8),
        _noise("pink", 0.20, "bp", 1600, 0.004, 0.035, start=0.008, bw=1.8),          # cloth on contact
    ]},
    "impact-heavy": {"seconds": 1.50, "peak": 0.87, "layers": [
        _noise("white", 0.70, "bp", 2600, 0.0003, 0.010, bw=3.0),                     # crack
        _glide(95, 30, 0.12, 1.0, 0.001, 0.28),                                       # boom
        _noise("brown", 0.90, "lp", [700, 200, 90], 0.002, 0.25),                     # body
        _grains(30, 0.40, 0.20, (2.0, 8.0), "bp", 1200, bw=1.8, skew=1.6),            # crunch
        _noise("pink", 0.20, "lp", 900, 0.020, 0.30, start=0.04),                     # tail
    ]},

    # ---------------------------------------------------------------- interface
    "ui-hover": {"seconds": 0.08, "peak": 0.35, "vary": _UI_VARY, "layers": [
        {"kind": "tone", "freq": 2600, "gain": 0.8, "env": {"type": "exp", "attack": 0.001, "tau": 0.006}},
        {"kind": "tone", "freq": 3900, "gain": 0.25, "env": {"type": "exp", "attack": 0.0008, "tau": 0.004}},
        _noise("white", 0.06, "hp", 6000, 0.0001, 0.001),
    ]},
    "ui-back": {"seconds": 0.40, "peak": 0.60, "vary": _UI_VARY, "layers": [
        {"kind": "tone", "freq": 880, "partials": [(1, 1.0), (2, 0.25)], "gain": 0.75,
         "env": {"type": "exp", "attack": 0.003, "tau": 0.05}},
        {"kind": "tone", "freq": 587, "partials": [(1, 1.0), (2, 0.25)], "gain": 0.8, "start": 0.075,
         "env": {"type": "exp", "attack": 0.003, "tau": 0.08}},
        _noise("white", 0.10, "hp", 5000, 0.0001, 0.0015),
    ]},
    "ui-error": {"seconds": 0.45, "peak": 0.65, "vary": _UI_VARY, "layers": [
        {"kind": "tone", "freq": 196, "wave": "square", "gain": 0.7, "length": 0.12,
         "filter": {"type": "lp", "hz": 1500}, "env": {"type": "flat", "attack": 0.003, "release": 0.02}},
        {"kind": "tone", "freq": 233, "wave": "square", "gain": 0.45, "length": 0.12,
         "filter": {"type": "lp", "hz": 1500}, "env": {"type": "flat", "attack": 0.003, "release": 0.02}},
        {"kind": "tone", "freq": 175, "wave": "square", "gain": 0.7, "start": 0.16, "length": 0.20,
         "filter": {"type": "lp", "hz": 1300}, "env": {"type": "flat", "attack": 0.003, "release": 0.06}},
        {"kind": "tone", "freq": 208, "wave": "square", "gain": 0.45, "start": 0.16, "length": 0.20,
         "filter": {"type": "lp", "hz": 1300}, "env": {"type": "flat", "attack": 0.003, "release": 0.06}},
    ]},
    "ui-toggle": {"seconds": 0.12, "peak": 0.60, "vary": _UI_VARY, "layers": [
        _glide(1400, 2100, 0.010, 0.7, 0.0005, 0.012),
        _modal([(1900, 0.012, 1.0), (3100, 0.008, 0.5)], 0.45, detune=0.01),
        _noise("white", 0.20, "hp", 4500, 0.0001, 0.0012),
    ]},
    "ui-notify": {"seconds": 1.00, "peak": 0.65, "vary": _UI_VARY, "layers": [
        _modal([(1319, 0.22, 1.0), (2638, 0.10, 0.25), (3960, 0.05, 0.1)], 0.8, detune=0.002),
        _modal([(1760, 0.32, 1.0), (3520, 0.13, 0.22), (5290, 0.06, 0.08)], 0.85, start=0.12, detune=0.002),
        _noise("white", 0.08, "hp", 6000, 0.0001, 0.002),
    ]},
    "item-pickup": {"seconds": 0.45, "peak": 0.65, "vary": _UI_VARY, "layers": [
        _glide(500, 1250, 0.03, 0.9, 0.002, 0.05),                                    # pop upward
        _glide(1000, 2000, 0.03, 0.45, 0.002, 0.07, start=0.05),
        {"kind": "tones_random", "count": 6, "f_range": [3000, 6000], "start_range": [0.05, 0.16],
         "length_range": [0.08, 0.18], "gain": 0.2},                                  # sparkle
        _noise("white", 0.10, "hp", 5000, 0.0001, 0.0015),
    ]},
}

# A hit in this batch has its DC removed along its own loudness, so the silence after it stays at zero.
for _preset in _FOLEY.values():
    if not _preset.get("loop"):
        _preset["dc"] = "envelope"
PRESETS.update(_FOLEY)
