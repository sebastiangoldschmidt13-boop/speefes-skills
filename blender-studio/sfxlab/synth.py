"""Our own SFX studio. numpy only. Recipes live in sfxlab/recipes.py; this file is the engine.

render(preset, seconds, seed, variant) returns mono float64 audio at 48 kHz, always the same for the same inputs.
variant 0 is the recipe as written. variant 1, 2, 3 ... are seeded small changes of the same recipe (pitch,
layer levels, decay times, the timing of later layers), so repeated footsteps or swings do not sound copied.
A preset marked "loop" is built to repeat without a seam: nothing in it fades in or out.
"""
from __future__ import annotations

import copy

import numpy as np

from . import common
from .recipes import PRESETS

SR = common.OUT_RATE
TAIL_FADE_S = 0.003
HEAD_FADE_S = 0.0001
PEAK_CEILING = 10 ** (-1.0 / 20.0)      # -1 dBFS: no render is louder than this
ANCHOR_WINDOW_S = 0.010
VARY_DEFAULTS = {"semitones": 1.2, "gain_db": 2.0, "time": 0.15}


def list_presets() -> list[str]:
    return sorted(PRESETS)


# ---------------------------------------------------------------- primitives

def make_noise(colour: str, n: int, rng) -> np.ndarray:
    w = rng.standard_normal(n)
    if colour == "white" or n < 8:
        return w
    spec = np.fft.rfft(w)
    f = np.fft.rfftfreq(n, 1.0 / SR)
    f[0] = f[1] if len(f) > 1 else 1.0
    if colour == "pink":
        spec *= 1.0 / np.sqrt(f)
    elif colour == "brown":
        spec *= 1.0 / f
    else:
        raise common.SfxError(f"unknown noise colour {colour!r}")
    spec[0] = 0
    return np.fft.irfft(spec, n)


def _magnitude(f: np.ndarray, spec: dict, hz: float) -> np.ndarray:
    kind = spec["type"]
    order = int(spec.get("order", 2))
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        if kind == "lp":
            return 1.0 / np.sqrt(1.0 + (f / hz) ** (2 * order))
        if kind == "hp":
            m = 1.0 / np.sqrt(1.0 + (hz / f) ** (2 * order))
            m[f == 0] = 0.0
            return m
        if kind == "bp":
            sigma = max(float(spec.get("bw", 1.0)), 0.05) / 2.0
            m = np.exp(-0.5 * (np.log2(f / hz) / sigma) ** 2)
            m[f == 0] = 0.0
            return np.nan_to_num(m)
    raise common.SfxError(f"unknown filter type {kind!r}")


def _fft_filter(x: np.ndarray, spec: dict, hz: float) -> np.ndarray:
    n = len(x)
    size = 1 << int(np.ceil(np.log2(max(n * 2, 16))))
    f = np.fft.rfftfreq(size, 1.0 / SR)
    y = np.fft.irfft(np.fft.rfft(x, size) * _magnitude(f, spec, hz), size)
    return y[:n]


def apply_filter(x: np.ndarray, spec) -> np.ndarray:
    if not spec:
        return x
    if isinstance(spec, (list, tuple)):
        for s in spec:
            x = apply_filter(x, s)
        return x
    hz = spec["hz"]
    if isinstance(hz, (list, tuple)) and len(hz) > 1:
        banks = [_fft_filter(x, spec, float(h)) for h in hz]
        pos = np.linspace(0.0, 1.0, len(x))
        knots = np.linspace(0.0, 1.0, len(hz))
        out = np.zeros_like(x)
        for k, y in enumerate(banks):  # triangular weights between neighbouring cutoffs
            w = np.clip(1.0 - np.abs(pos - knots[k]) / (knots[1] - knots[0]), 0.0, 1.0)
            out += y * w
        return out
    if isinstance(hz, (list, tuple)):
        hz = hz[0]
    return _fft_filter(x, spec, float(hz))


def envelope(n: int, spec: dict | None) -> np.ndarray:
    if not spec:
        return np.ones(n)
    t = np.arange(n) / SR
    kind = spec.get("type", "exp")
    if kind == "exp":
        env = np.exp(-t / max(spec.get("tau", 0.1), 1e-5))
        a = spec.get("attack", 0.0)
        if a > 0:
            env = env * np.minimum(1.0, t / a)
        return env
    if kind == "bell":
        x = np.linspace(0.0, 1.0, n)
        return np.sin(np.pi * x ** spec.get("skew", 1.0)) ** spec.get("power", 1.0)
    if kind == "flat":
        env = np.ones(n)
        a, r = spec.get("attack", 0.005), spec.get("release", 0.02)
        if a > 0:
            env *= np.minimum(1.0, t / a)
        if r > 0:
            env *= np.minimum(1.0, (n / SR - t) / r)
        return env
    raise common.SfxError(f"unknown envelope type {kind!r}")


def _layer_length(layer: dict, remaining: int) -> int:
    if "length" in layer:
        return min(remaining, int(layer["length"] * SR))
    env = layer.get("env") or {}
    if env.get("type") == "exp":
        return min(remaining, int((env.get("attack", 0.0) + 9.0 * env.get("tau", 0.1)) * SR))
    return remaining


def _wave(phase: np.ndarray, kind: str) -> np.ndarray:
    if kind == "sine":
        return np.sin(2 * np.pi * phase)
    if kind == "saw":
        return 2.0 * (phase % 1.0) - 1.0
    if kind == "square":
        return np.where((phase % 1.0) < 0.5, 1.0, -1.0)
    if kind == "tri":
        return 2.0 * np.abs(2.0 * (phase % 1.0) - 1.0) - 1.0
    raise common.SfxError(f"unknown wave {kind!r}")


# ---------------------------------------------------------------- layer kinds

def _noise_layer(layer, n, rng):
    return make_noise(layer.get("colour", "white"), n, rng)


def _tone_layer(layer, n, rng):
    t = np.arange(n) / SR
    fr = layer["freq"]
    if isinstance(fr, (list, tuple)):
        f0, f1, tau = fr
        freq = f1 + (f0 - f1) * np.exp(-t / tau)
    else:
        freq = np.full(n, float(fr))
    vib = layer.get("vibrato")
    if vib:
        freq = freq * (1.0 + vib[1] * np.sin(2 * np.pi * vib[0] * t))
    phase = np.cumsum(freq) / SR
    out = np.zeros(n)
    for mult, g in layer.get("partials", [(1, 1.0)]):
        out += g * _wave(phase * mult, layer.get("wave", "sine"))
    return out


def _modal_layer(layer, n, rng):
    t = np.arange(n) / SR
    out = np.zeros(n)
    det = layer.get("detune", 0.0)
    for f, decay, g in layer["modes"]:
        f = f * (1.0 + det * rng.standard_normal())
        out += g * np.exp(-t / decay) * np.sin(2 * np.pi * f * t + rng.uniform(0, 2 * np.pi))
    return out * np.minimum(1.0, t / 0.0002)


def _grains_layer(layer, n, rng):
    out = np.zeros(n)
    t0, t1 = layer.get("t0", 0.0), layer.get("t1", n / SR)
    lo, hi = layer.get("grain_ms", [2, 6])
    for _ in range(int(layer["count"])):
        start = int((t0 + (t1 - t0) * rng.random() ** layer.get("skew", 1.0)) * SR)
        g = max(8, int(rng.uniform(lo, hi) * SR / 1000.0))
        if start >= n:
            continue
        seg = rng.standard_normal(g) * np.exp(-np.arange(g) / (g / 3.0)) * rng.uniform(0.3, 1.0)
        end = min(n, start + g)
        out[start:end] += seg[: end - start]
    return out


def _bubbles_layer(layer, n, rng):
    out = np.zeros(n)
    t0, t1 = layer.get("t0", 0.0), layer.get("t1", n / SR)
    flo, fhi = layer["f_range"]
    dlo, dhi = layer["decay_ms"]
    for _ in range(int(layer["count"])):
        start = int((t0 + (t1 - t0) * rng.random() ** layer.get("skew", 1.0)) * SR)
        tau = rng.uniform(dlo, dhi) / 1000.0
        g = int(6 * tau * SR)
        if start >= n or g < 8:
            continue
        tt = np.arange(g) / SR
        f = np.exp(rng.uniform(np.log(flo), np.log(fhi))) * (1.0 + layer.get("rise", 1.5) * tt / (6 * tau))
        seg = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt / tau) * rng.uniform(0.3, 1.0)
        end = min(n, start + g)
        out[start:end] += seg[: end - start]
    return out


def _pulse_layer(layer, n, rng):
    path = layer["freq"]
    base = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(path)), path)
    jit = layer.get("jitter", 0.0)
    if jit:
        win = max(3, int(0.02 * SR))
        j = np.convolve(rng.standard_normal(n + win), np.ones(win) / win, mode="same")[:n]
        j /= (np.std(j) or 1.0)
        base = base * (1.0 + jit * j)
    phase = np.cumsum(np.maximum(base, 1.0)) / SR
    pulses = np.diff(np.floor(phase), prepend=np.floor(phase[0])) > 0
    return pulses.astype(np.float64)


def _tones_random_layer(layer, n, rng):
    out = np.zeros(n)
    flo, fhi = layer["f_range"]
    s_lo, s_hi = layer["start_range"]
    l_lo, l_hi = layer["length_range"]
    for _ in range(int(layer["count"])):
        start = int(rng.uniform(s_lo, s_hi) * SR)
        length = int(rng.uniform(l_lo, l_hi) * SR)
        end = min(n, start + length)
        if end - start < 8:
            continue
        m = end - start
        f = np.exp(rng.uniform(np.log(flo), np.log(fhi)))
        env = np.sin(np.pi * np.linspace(0, 1, m) ** 0.5)
        out[start:end] += rng.uniform(0.4, 1.0) * env * np.sin(2 * np.pi * f * np.arange(m) / SR + rng.uniform(0, 6.28))
    return out


KINDS = {
    "noise": _noise_layer, "tone": _tone_layer, "modal": _modal_layer, "grains": _grains_layer,
    "bubbles": _bubbles_layer, "pulse_train": _pulse_layer, "tones_random": _tones_random_layer,
}

# layers that already carry their own timing; their envelope is applied only when one is given
SELF_ENVELOPED = {"modal", "grains", "bubbles", "tones_random"}


def render_layer(layer: dict, total: int, rng) -> np.ndarray:
    start = int(layer.get("start", 0.0) * SR)
    if start >= total:
        return np.zeros(total)
    kind = layer["kind"]
    if kind not in KINDS:
        raise common.SfxError(f"unknown layer kind {kind!r}")
    if kind in ("grains", "bubbles", "tones_random"):
        n = total - start  # these place events across the buffer themselves
    elif kind == "modal":
        n = min(total - start, int(7 * max(d for _, d, _ in layer["modes"]) * SR))
    else:
        n = _layer_length(layer, total - start)
    if n < 2:
        return np.zeros(total)
    x = KINDS[kind](layer, n, rng)
    x = apply_filter(x, layer.get("filter"))
    if kind not in SELF_ENVELOPED or layer.get("env"):
        x = x * envelope(n, layer.get("env"))
    if layer.get("am"):
        x = x * _flutter(layer["am"], n, rng)
    peak = np.max(np.abs(x))
    if peak > 1e-12:
        x = x / peak * layer.get("gain", 1.0)
    out = np.zeros(total)
    out[start:start + n] = x
    return out


def _flutter(am: dict, n: int, rng) -> np.ndarray:
    """Amplitude flutter between 1 and 1 - depth at `rate` Hz; `jitter` makes the rate wander (flapping cloth)."""
    rate = np.full(n, float(am["rate"]))
    jit = am.get("jitter", 0.0)
    if jit:
        win = max(3, int(0.03 * SR))
        j = np.convolve(rng.standard_normal(n + win), np.ones(win) / win, mode="same")[:n]
        j /= (np.std(j) or 1.0)
        rate = np.maximum(rate * (1.0 + jit * j), 0.5)
    phase = np.cumsum(rate) / SR + rng.random()
    return 1.0 - am.get("depth", 0.5) * (0.5 + 0.5 * np.cos(2 * np.pi * phase))


# ---------------------------------------------------------------- loops: everything repeats exactly every `total` samples

def periodic_swell(spec: dict | None, total: int, seed: int, variant: int) -> np.ndarray:
    """A curve from (1 - depth) to 1 whose period divides the loop. Layers with the same `group` share its shape.

    shape "wave"  one rounded rise and fall every period_s (rounded to a whole number of waves per loop), with the
                  waves of one loop slightly unequal; `lag` (fraction of a wave) delays a layer behind the crest.
    shape "gusts" a few whole-cycle sines with seeded phases: irregular, still seamless.
    sharp > 1 narrows the loud part.
    """
    if not spec:
        return np.ones(total)
    rng = np.random.default_rng([int(seed), int(spec.get("group", 0)) + 1, int(variant) + 1, 555])
    cycles = max(1, int(round((total / SR) / spec.get("period_s", 4.0))))
    x = np.arange(total) / total
    if spec.get("shape", "wave") == "gusts":
        c = np.zeros(total)
        for k in range(1, int(spec.get("harmonics", 4)) + 1):
            c += rng.uniform(0.4, 1.0) / k * np.sin(2 * np.pi * k * cycles * x + rng.uniform(0, 2 * np.pi))
        span = float(np.ptp(c))
        c = (c - c.min()) / span if span > 1e-12 else np.ones(total)
    else:
        phase, uneven = rng.random(), rng.uniform(0, 2 * np.pi)
        c = 0.5 - 0.5 * np.cos(2 * np.pi * (cycles * x + phase - spec.get("lag", 0.0)))
        c = c * (0.82 + 0.18 * np.sin(2 * np.pi * x + uneven))
    c = np.clip(c, 0.0, 1.0) ** spec.get("sharp", 1.0)
    depth = spec.get("depth", 1.0)
    return 1.0 - depth + depth * c


def _circular_filter(x: np.ndarray, spec) -> np.ndarray:
    """Filter over exactly the loop length, so the filter wraps from the end to the start like the audio will."""
    if not spec:
        return x
    if isinstance(spec, (list, tuple)):
        for s in spec:
            x = _circular_filter(x, s)
        return x
    f = np.fft.rfftfreq(len(x), 1.0 / SR)
    return np.fft.irfft(np.fft.rfft(x) * _magnitude(f, spec, float(spec["hz"])), len(x))


def _unit_rms(x: np.ndarray) -> np.ndarray:
    rms = float(np.sqrt(np.mean(x ** 2)))
    return x / rms if rms > 1e-12 else x


def _loop_noise_layer(layer, total, rng, seed, variant):
    """Noise shaped by `filter`; with `sweep_to` the tone moves toward that second filter as the swell rises."""
    raw = make_noise(layer.get("colour", "white"), total, rng)
    swell = periodic_swell(layer.get("swell"), total, seed, variant)
    x = _unit_rms(_circular_filter(raw, layer.get("filter")))
    if layer.get("sweep_to"):
        spec = layer.get("swell") or {}
        w = periodic_swell(dict(spec, depth=1.0, sharp=1.0), total, seed, variant) if spec else np.zeros(total)
        x = (1.0 - w) * x + w * _unit_rms(_circular_filter(raw, layer["sweep_to"]))
    return x * swell


def _loop_events_layer(layer, total, rng, seed, variant):
    """Bubbles or grains scattered over the loop, more of them where the swell is high; late ones wrap to the start."""
    out = np.zeros(total)
    count = int(round(layer["per_s"] * total / SR))
    weight = np.cumsum(periodic_swell(layer.get("swell"), total, seed, variant) + 1e-9)
    weight /= weight[-1]
    for _ in range(count):
        start = int(np.searchsorted(weight, rng.random()))
        tau = rng.uniform(*layer["decay_ms"]) / 1000.0
        g = min(total, max(8, int(6 * tau * SR)))
        tt = np.arange(g) / SR
        if layer.get("event", "bubble") == "bubble":
            flo, fhi = layer["f_range"]
            f = np.exp(rng.uniform(np.log(flo), np.log(fhi))) * (1.0 + layer.get("rise", 1.5) * tt / (6 * tau))
            seg = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt / tau) * np.minimum(1.0, tt / 0.001)
        else:
            seg = rng.standard_normal(g) * np.exp(-tt / tau) * np.minimum(1.0, tt / 0.0005)
        seg *= np.minimum(1.0, (g - np.arange(g)) / max(1.0, g * 0.1)) * rng.uniform(0.3, 1.0)
        np.add.at(out, (start + np.arange(g)) % total, seg)
    return _circular_filter(out, layer.get("filter"))


LOOP_KINDS = {"loop_noise": _loop_noise_layer, "loop_events": _loop_events_layer}


def render_loop_layer(layer: dict, total: int, rng, seed: int, variant: int) -> np.ndarray:
    kind = layer["kind"]
    if kind not in LOOP_KINDS:
        raise common.SfxError(f"layer kind {kind!r} cannot be used in a loop preset")
    x = LOOP_KINDS[kind](layer, total, rng, seed, variant)
    peak = np.max(np.abs(x))
    return x / peak * layer.get("gain", 1.0) if peak > 1e-12 else x


# ---------------------------------------------------------------- variation

def _scale(value, factor):
    return [v * factor for v in value] if isinstance(value, (list, tuple)) else value * factor


def _scale_filter(spec, factor):
    if isinstance(spec, (list, tuple)):
        return [_scale_filter(s, factor) for s in spec]
    return dict(spec, hz=_scale(spec["hz"], factor))


def vary_layers(preset: dict, rng) -> list[dict]:
    """A changed copy of a preset's layers. The preset itself is never touched.

    One shared pitch offset plus a smaller one per layer, a level change per layer, decay and length changes, and a
    timing change for layers that start later. A layer that starts at 0 still starts at 0, so the onset stays put.
    The ranges are the preset's "vary" entry, else VARY_DEFAULTS.
    """
    v = dict(VARY_DEFAULTS, **preset.get("vary", {}))
    semis, gain_db, time = v["semitones"], v["gain_db"], v["time"]
    shared = rng.uniform(-semis, semis)
    layers = copy.deepcopy(preset["layers"])
    for i, layer in enumerate(layers):
        pitch = 2.0 ** ((shared + rng.uniform(-0.35, 0.35) * semis) / 12.0)
        length = 1.0 + rng.uniform(-time, time)
        level = rng.uniform(-gain_db, gain_db) * (0.5 if i == 0 else 1.0)
        layer["gain"] = layer.get("gain", 1.0) * 10 ** (level / 20.0)
        if layer.get("start"):
            layer["start"] = layer["start"] * (1.0 + rng.uniform(-time, time))
        if layer.get("env"):
            if "tau" in layer["env"]:
                layer["env"]["tau"] *= length
        if "length" in layer:
            layer["length"] *= length
        for key in ("filter", "sweep_to"):
            if layer.get(key):
                layer[key] = _scale_filter(layer[key], pitch)
        if "modes" in layer:
            layer["modes"] = [(f * pitch * (1.0 + rng.uniform(-0.025, 0.025)), d * (1.0 + rng.uniform(-time, time)),
                               g * 10 ** (rng.uniform(-gain_db, gain_db) / 20.0)) for f, d, g in layer["modes"]]
        if "freq" in layer:
            fr = layer["freq"]
            if layer["kind"] == "tone" and isinstance(fr, (list, tuple)):
                layer["freq"] = [fr[0] * pitch, fr[1] * pitch, fr[2] * length]
            else:
                layer["freq"] = _scale(fr, pitch)
        if "f_range" in layer:
            layer["f_range"] = _scale(layer["f_range"], pitch)
        if "decay_ms" in layer:
            layer["decay_ms"] = _scale(layer["decay_ms"], length)
        if "count" in layer:
            layer["count"] = max(1, int(round(layer["count"] * (1.0 + rng.uniform(-time, time)))))
        if "per_s" in layer:
            layer["per_s"] *= 1.0 + rng.uniform(-time, time)
        if "t1" in layer:
            layer["t1"] = max(layer.get("t0", 0.0), layer["t1"] * length)
        if layer.get("am"):
            layer["am"]["rate"] *= 1.0 + rng.uniform(-time, time)
    return layers


# ---------------------------------------------------------------- render

def _remove_dc(mix: np.ndarray, how: str | None) -> np.ndarray:
    """Zero the mean. "envelope" takes it out where the sound is, so a silent tail is not lifted off zero."""
    if how == "envelope":
        win = max(1, int(0.005 * SR))
        weight = np.convolve(np.abs(mix), np.ones(win) / win, mode="same")[: len(mix)]
        total = float(weight.sum())
        if total > 1e-12:
            return mix - mix.sum() * weight / total
    return mix - np.mean(mix)


def render(preset: str, seconds: float | None = None, seed: int = 1, variant: int = 0) -> np.ndarray:
    """Mono float64 audio at 48 kHz. Same preset, seconds, seed and variant always give the same samples."""
    if preset not in PRESETS:
        raise common.SfxError(f"unknown preset {preset!r}; choose from: {', '.join(list_presets())}")
    p = PRESETS[preset]
    secs = float(seconds if seconds is not None else p["seconds"])
    if secs <= 0:
        raise common.SfxError("--seconds must be above 0")
    seed, variant = int(seed), int(variant)
    if variant < 0:
        raise common.SfxError("--variant must be 0 or more")
    total = int(round(secs * SR))
    layers = p["layers"] if variant == 0 else vary_layers(p, np.random.default_rng([seed, variant, 977, 5]))
    loop = bool(p.get("loop"))
    mix = np.zeros(total)
    for i, layer in enumerate(layers):
        rng = np.random.default_rng([seed, i] if variant == 0 else [seed, i, variant, 771])
        mix += render_loop_layer(layer, total, rng, seed, variant) if loop else render_layer(layer, total, rng)
    mix = _remove_dc(mix, None if loop else p.get("dc"))
    peak = np.max(np.abs(mix))
    if peak > 1e-12:
        mix = mix / peak * min(p.get("peak", 0.8), PEAK_CEILING)
    if loop:
        return mix
    fo = min(total, int(TAIL_FADE_S * SR))
    if fo > 1:
        mix[-fo:] *= np.linspace(1.0, 0.0, fo)
    fi = min(total, max(2, int(HEAD_FADE_S * SR)))
    mix[:fi] *= np.linspace(0.0, 1.0, fi)
    return mix


def anchor_sample(preset: str, audio: np.ndarray) -> int:
    """The sample of a render that should land on the picture event.

    0 for hits and steps (the sound starts on the frame). For a preset with anchor "peak" (a swing), the middle of its
    loudest 10 ms, so the loudest part of the swoosh lands on the fastest frame of the swing.
    """
    if PRESETS[preset].get("anchor") != "peak" or not len(audio):
        return 0
    win = max(1, int(ANCHOR_WINDOW_S * SR))
    power = np.convolve(audio ** 2, np.ones(win) / win, mode="same")
    return int(np.argmax(power))


def spectral_centroid(x: np.ndarray, sr: int = SR) -> float:
    spec = np.abs(np.fft.rfft(x))
    f = np.fft.rfftfreq(len(x), 1.0 / sr)
    s = spec.sum()
    return float((f * spec).sum() / s) if s > 0 else 0.0
