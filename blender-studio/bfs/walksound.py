"""Sound for a POV walk: every sound placed in the hall around the walking camera (stereo pan by where it is relative to
where the camera looks, level by distance, a hallway reverb), timed from the compiled walk (bfs.povwalk).

    python -m bfs.walksound mix   --walk <walk.json> --out <new .wav> [--mood creepy|calm] [--seed 1]
    python -m bfs.walksound check --wav <file.wav> --walk <walk.json>

Layers (all made here or by sfxlab's own synth; no downloads, no samples):
  footsteps   carpet (sfxlab step-wool) / water (sfxlab step-water), at each step of the walk, at the foot
  breathing   inhales and exhales from the walk's breath list, gasps; close and dry
  room tone   low pink rumble and air
  lamp hum    120 Hz mains buzz from every lit lamp, following the walk's light keys (flicker crackles, dies with them)
  lamp clunk  relay clunk and glass tink when a lamp goes off
  sounds{}    clock (tick-tock, positional), phone (rotary bell in ring windows, the last one cut dead), drip,
              door (wind and birds while open, slam with sub boom), drone (creepy pad rising to the slam), end_silence
Every level is a house value (dBFS at 1 m). Claude cannot hear: check() finds faults (clipping, silence, misses), the
owner's ear judges the sound. Tests: bfs\\tests\\test_walksound.py.
"""

import argparse
import json
import math
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

SR = 48000


class SoundError(ValueError):
    pass


def db(x):
    return 10 ** (x / 20.0)


def lp(x, hz, order=2):
    return sosfilt(butter(order, min(hz, SR * 0.45), "low", fs=SR, output="sos"), x)


def hp(x, hz, order=2):
    return sosfilt(butter(order, hz, "high", fs=SR, output="sos"), x)


def bp(x, lo, hi, order=2):
    return sosfilt(butter(order, [lo, min(hi, SR * 0.45)], "band", fs=SR, output="sos"), x)


def pink(n, rng):
    w = rng.normal(0, 1, n)
    f = np.fft.rfft(w)
    k = np.arange(len(f))
    k[0] = 1
    y = np.fft.irfft(f / np.sqrt(k), n)
    return y / (np.std(y) + 1e-12)


def env_ad(n, a, d):
    """attack a samples, exponential-ish decay over d samples."""
    e = np.ones(n)
    a = max(1, min(a, n))
    e[:a] = np.linspace(0, 1, a)
    t = np.arange(n - a)
    e[a:] = np.exp(-t / max(d, 1))
    return e


def unit(x):
    m = np.max(np.abs(x)) if len(x) else 0
    return x / m if m > 0 else x


class Listener:
    """Camera position and yaw at any time, from the walk frames."""

    def __init__(self, walk):
        self.fps = walk["fps"]
        fd = np.array(walk["frame_data"], float)
        self.t = np.arange(len(fd)) / self.fps
        self.fd = fd

    def at(self, t):
        i = np.clip(t * self.fps, 0, len(self.fd) - 1)
        i0 = int(np.floor(i))
        i1 = min(i0 + 1, len(self.fd) - 1)
        u = i - i0
        return self.fd[i0] * (1 - u) + self.fd[i1] * u

    def gains(self, t, src, ref=1.0):
        """(left, right, distance, behind) for a source at src heard at time t. Yaw + is left."""
        x, y, z, yaw = self.at(t)[:4]
        dx, dy, dz = src[0] - x, src[1] - y, src[2] - z
        d = math.sqrt(dx * dx + dy * dy + dz * dz)
        az = math.degrees(math.atan2(-dx, dy)) - yaw
        az = (az + 180) % 360 - 180
        p = max(-1.0, min(1.0, math.sin(math.radians(az))))
        g = ref / max(d, ref)
        return g * math.sqrt((1 + p) / 2), g * math.sqrt((1 - p) / 2), d, abs(az) > 100


class Mix:
    def __init__(self, seconds, listener):
        self.n = int(round(seconds * SR))
        self.dry = np.zeros((self.n, 2))
        self.send = np.zeros(self.n)
        self.L = listener

    def add(self, mono, t, gl, gr, send=0.0):
        i = int(round(t * SR))
        if i >= self.n or len(mono) == 0:
            return
        if i < 0:
            mono = mono[-i:]
            i = 0
        m = mono[: self.n - i]
        self.dry[i:i + len(m), 0] += m * gl
        self.dry[i:i + len(m), 1] += m * gr
        self.send[i:i + len(m)] += m * send * (gl + gr) / 2

    def place(self, mono, t, src, level_db, send=0.25, ref=1.0):
        gl, gr, d, behind = self.L.gains(t, src, ref)
        if behind:
            mono = lp(mono, 3500)
        k = db(level_db)
        self.add(mono, t, gl * k, gr * k, send * (1 + min(d, 12) / 6))

    def centre(self, mono, t, level_db, send=0.05, pan=0.0):
        k = db(level_db)
        self.add(mono, t, k * math.sqrt((1 + pan) / 2), k * math.sqrt((1 - pan) / 2), send)


def hall_ir(seconds=1.4, rt60=1.05, seed=2):
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    decay = np.exp(-6.91 * t / rt60)
    ir = np.stack([lp(rng.normal(0, 1, n), 5200) * decay, lp(rng.normal(0, 1, n), 5000) * decay], 1)
    ir[: int(0.018 * SR)] = 0                       # pre-delay
    return ir / np.sqrt((ir ** 2).sum(0, keepdims=True))


# ------------------------------------------------------------------ the sounds themselves
def synth_preset(name, seed, variant=0):
    from sfxlab import synth
    return np.asarray(synth.render(name, seed=seed, variant=variant), float)


def breath(kind, dur, intensity, rng):
    n = max(1, int(dur * SR))
    noise = rng.normal(0, 1, n)
    t = np.linspace(0, 1, n)
    if kind == "in":
        sig = bp(noise, 900, 3200) * 0.7 + bp(noise, 350, 900) * 0.3
        e = np.sin(np.pi * np.clip(t * 1.1, 0, 1)) ** 1.5
    elif kind == "out":
        sig = bp(noise, 300, 1500) * 0.8 + bp(noise, 1500, 2600) * 0.15
        e = np.clip(t * 6, 0, 1) * np.exp(-t * 2.2)
    else:  # gasp: a sharp, bright inhale with a little voice catch
        sig = bp(noise, 1400, 5200) + 0.25 * bp(noise, 500, 1200)
        tt = np.arange(n) / SR
        sig += 0.08 * np.sign(np.sin(2 * np.pi * 190 * tt)) * np.exp(-tt * 9)
        e = np.clip(t * 12, 0, 1) * np.exp(-t * 4.0)
    return unit(sig * e) * (0.35 + 0.65 * intensity)


def tick(high, rng):
    n = int(0.06 * SR)
    tt = np.arange(n) / SR
    f = 3300 if high else 2650
    s = np.sin(2 * np.pi * f * tt) * np.exp(-tt * 160) + 0.5 * np.sin(2 * np.pi * 950 * tt) * np.exp(-tt * 90)
    s += 0.3 * hp(rng.normal(0, 1, n), 4000) * np.exp(-tt * 400)
    return unit(s)


def phone_bell(seconds, rng):
    """Two bells struck alternately by a clapper at 20 Hz, inharmonic partials, a little rattle."""
    n = int(seconds * SR)
    tt = np.arange(n) / SR
    out = np.zeros(n)
    for k, f0 in enumerate((1320.0, 1540.0)):
        partials = sum(a * np.sin(2 * np.pi * f0 * r * tt) for r, a in ((1.0, 1.0), (2.76, 0.45), (5.40, 0.2), (8.93, 0.08)))
        strikes = np.zeros(n)
        for s in np.arange(k / 40.0, seconds, 1 / 20.0):
            i = int(s * SR)
            strikes[i:i + 1] = 1.0
        out += fftconvolve(strikes, np.exp(-np.arange(int(0.25 * SR)) / SR * 14), "full")[:n] * partials / 6
    out += 0.05 * bp(rng.normal(0, 1, n), 2000, 6000) * (0.5 + 0.5 * np.sin(2 * np.pi * 20 * tt))
    return unit(out)


def drip(rng):
    n = int(0.35 * SR)
    tt = np.arange(n) / SR
    f = 900 + 800 * np.clip(tt / 0.025, 0, 1)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 28)
    s += 0.2 * bp(rng.normal(0, 1, n), 2500, 6000) * np.exp(-tt * 200)
    return unit(s)


def clunk(rng):
    n = int(0.5 * SR)
    tt = np.arange(n) / SR
    s = 0.9 * np.sin(2 * np.pi * 78 * tt) * np.exp(-tt * 38)
    s += 0.7 * bp(rng.normal(0, 1, n), 1800, 4500) * np.exp(-tt * 420)
    s += 0.18 * np.sin(2 * np.pi * 2870 * tt) * np.exp(-tt * 9)            # glass tink of the dome
    s += 0.05 * np.sin(2 * np.pi * 4420 * tt) * np.exp(-tt * 12)
    return unit(s)


def crackle(rng):
    n = int(0.09 * SR)
    tt = np.arange(n) / SR
    s = bp(rng.normal(0, 1, n), 1500, 7000) * (rng.random(n) > 0.82) * np.exp(-tt * 40)
    return unit(s + 0.3 * np.sin(2 * np.pi * 120 * tt) * np.exp(-tt * 30))


def drone(n, start, peak, cut, tail, rng, seconds):
    tt = np.arange(n) / SR
    out = np.zeros(n)
    rise = np.clip((tt - start) / max(peak - start, 0.1), 0, 1) ** 1.6
    rise[tt >= cut] = 0
    for f, a in ((55.0, 1.0), (58.27, 0.8), (77.78, 0.45), (110.0, 0.3), (116.5, 0.22)):
        out += a * np.sin(2 * np.pi * f * tt + rng.uniform(0, 6.28)) * (0.8 + 0.2 * np.sin(2 * np.pi * 0.13 * tt))
    air = lp(pink(n, rng), 900) * 0.35 * (0.6 + 0.4 * np.sin(2 * np.pi * 0.07 * tt))
    whine = 0.12 * np.sin(2 * np.pi * (1760 + 9 * np.sin(2 * np.pi * 0.31 * tt)) * tt) * np.clip((tt - (peak - 4)) / 4, 0, 1)
    body = unit(out) * 0.8 + air + whine
    sig = body * rise
    t_tail = tt - cut
    rumble = lp(pink(n, rng), 70, 4) * 2.5 * np.where(t_tail >= 0, np.exp(-np.clip(t_tail, 0, None) / max(tail / 3, 0.1)), 0)
    return sig, rumble


# ------------------------------------------------------------------ the mix
def key_at(keys, t):
    v = keys[0][1]
    for kt, kv in keys:
        if kt <= t:
            v = kv
        else:
            break
    return v


def mix(walk, mood="creepy", seed=1, target_db=None) -> np.ndarray:
    if walk.get("schema") != "bs.povwalk.walk.v1":
        raise SoundError("walk schema must be bs.povwalk.walk.v1")
    rng = np.random.default_rng(seed)
    seconds = float(walk["seconds"])
    L = Listener(walk)
    M = Mix(seconds, L)
    snd = walk.get("sounds", {})
    n = M.n
    tt = np.arange(n) / SR
    end_silence = float(snd.get("end_silence", seconds + 1))
    creepy = mood == "creepy"

    # footsteps at the feet (a little below and ahead of the eye)
    for i, st in enumerate(walk["steps"]):
        name = "step-water" if st["surface"] == "water" else "step-wool"
        s = synth_preset(name, seed=seed * 31 + i, variant=i % 4)
        lvl = -13.0 if st["surface"] == "water" else -17.0
        if st.get("settle"):
            lvl -= 6
        x, y = st["pos"]
        M.place(s, st["t"] - 0.01, (x, y, 0.0), lvl, send=0.12, ref=1.6)

    # breathing, close
    for b in walk.get("breaths", []):
        lvl = (-30.0 if b["kind"] == "out" else -27.0) + 8 * (b["intensity"] - 0.4)
        if b["kind"] == "gasp":
            lvl = -14.0
        M.centre(breath(b["kind"], b["dur"], b["intensity"], rng), b["t"], lvl, send=0.04)

    # room tone, faded out for the end silence
    room = lp(pink(n, rng), 420) * db(-44) + hp(rng.normal(0, 1, n), 5000) * db(-62)
    room *= np.clip((end_silence - tt) / 0.25, 0, 1)
    M.dry += np.stack([room, np.roll(room, 37)], 1)

    # lamps: hum follows each lamp's light keys; clunk when one goes off; crackle on flicker dips
    hum_cfg = snd.get("hum", {})
    prefix = hum_cfg.get("lamp_prefix", "DRMC_lamp_")
    ys = hum_cfg.get("lamp_ys", [])
    hz = float(hum_cfg.get("z", 2.4))
    lamp_keys = {i: [[0.0, 1.0]] for i in range(len(ys))}
    for Lt in walk.get("lights", []):
        for name in Lt.get("objects", []):
            if name.startswith(prefix):
                try:
                    lamp_keys[int(name[len(prefix):])] = Lt["keys"]
                except (ValueError, KeyError):
                    pass
    block = 1024
    buzz = np.sin(2 * np.pi * 120 * tt) + 0.45 * np.sin(2 * np.pi * 240 * tt + 1) + 0.25 * np.sign(np.sin(2 * np.pi * 120 * tt)) * 0.3
    buzz = lp(buzz, 1800) * (0.85 + 0.15 * lp(rng.normal(0, 1, n), 6) * 8)
    gl_t = np.zeros(n)
    gr_t = np.zeros(n)
    for i, y in enumerate(ys):
        keys = lamp_keys[i]
        for b0 in range(0, n, block):
            t = b0 / SR
            f = key_at(keys, t)
            if f <= 0:
                continue
            gl, gr, _d, _b = L.gains(t, (0.0, y, hz), ref=1.0)
            gl_t[b0:b0 + block] += gl * f
            gr_t[b0:b0 + block] += gr * f
        prev = 1.0
        for kt, kv in keys:
            if prev > 0.5 and kv == 0.0 and kt > 0.1:
                M.place(clunk(rng), kt, (0.0, y, hz), -10.0, send=0.5)
            elif prev - kv > 0.3 and kv > 0:
                M.place(crackle(rng), kt, (0.0, y, hz), -24.0, send=0.2)
            prev = kv
    k = db(-41 if creepy else -46)
    smooth_l = lp(gl_t, 30)
    smooth_r = lp(gr_t, 30)
    M.dry[:, 0] += buzz * smooth_l * k
    M.dry[:, 1] += buzz * smooth_r * k

    # clock ticking (a clock with no hands)
    if "clock" in snd:
        c = snd["clock"]
        stop = float(c.get("stop", seconds))
        t, hi = 0.37, True
        while t < min(stop, seconds):
            M.place(tick(hi, rng), t, c["pos"], -26.0, send=0.35)
            t += 1.0
            hi = not hi

    # the phone rings; the last ring is cut dead
    if "phone" in snd:
        p = snd["phone"]
        for a, b in p.get("rings", []):
            M.place(phone_bell(b - a, rng), a, p["pos"], -5.0, send=0.45)

    if "drip" in snd:
        d = snd["drip"]
        r2 = np.random.default_rng(d.get("seed", 3))
        t = 0.8
        while t < end_silence:
            M.place(drip(rng), t, d["pos"], -27.0, send=0.5)
            t += r2.uniform(1.4, 3.1)

    # the door: wind and far birds while it is open, then the slam
    if "door" in snd:
        dd = snd["door"]
        open_until = float(dd.get("open_until", seconds))
        wind = synth_preset("wind-loop", seed=seed + 5)
        if len(wind) < n:
            wind = np.tile(wind, int(np.ceil(n / len(wind))))
        wind = lp(wind[:n], 1600) * np.clip((open_until - tt) / 0.03, 0, 1)
        for b0 in range(0, n, block):
            t = b0 / SR
            gl, gr, _d, _b = L.gains(t, dd["pos"], ref=3.0)
            M.dry[b0:b0 + block, 0] += wind[b0:b0 + block] * gl * db(-24)
            M.dry[b0:b0 + block, 1] += wind[b0:b0 + block] * gr * db(-24)
        t = 1.3
        r3 = np.random.default_rng(seed + 8)
        while t < open_until - 0.5 and not creepy:
            M.place(synth_preset("bird-chirp-synth", seed=int(t * 10)), t, dd["pos"], -20.0, send=0.6, ref=3.0)
            t += r3.uniform(1.5, 3.5)
        if "slam" in dd:
            ts = float(dd["slam"])
            slam = synth_preset("impact-wood", seed=seed + 11)
            M.place(slam, ts, dd["pos"], 8.0, send=1.2, ref=3.0)
            sub = np.sin(2 * np.pi * 44 * np.arange(int(0.9 * SR)) / SR) * np.exp(-np.arange(int(0.9 * SR)) / SR * 4.5)
            M.centre(sub, ts, -6.0, send=0.3)
            M.place(synth_preset("metal-clank", seed=seed + 12), ts + 0.03, dd["pos"], -6.0, send=0.9, ref=3.0)

    if creepy and "drone" in snd:
        dr = snd["drone"]
        sig, rumble = drone(n, float(dr["start"]), float(dr["peak"]), float(dr["cut"]), float(dr.get("tail", 2.0)), rng, seconds)
        sig = sig * db(-20)
        rumble = rumble * db(-22) * np.clip((end_silence + 0.4 - tt) / 0.4, 0, 1)
        M.dry[:, 0] += sig + rumble
        M.dry[:, 1] += np.roll(sig, 23) + rumble
        M.send += sig * 0.4

    wet = np.stack([fftconvolve(M.send, ir_c, "full")[:n] for ir_c in hall_ir().T], 1)
    out = M.dry + wet * db(-8)
    out = hp(out.T, 25).T
    return master(out, TARGET_RMS_DB if target_db is None else target_db)


TARGET_RMS_DB = -18.5      # house value: body RMS; gave about -15 LUFS on DRMC (the post presets aim at -14 +/- 2)


def master(out, target_db, ceiling_db=-1.0, release_s=0.08):
    """Lift the whole mix so its body sits at target_db RMS, then a peak limiter (5 ms hold, smooth release)."""
    mono = out.mean(1)
    body = mono[: int(len(mono) * 0.85)]
    rms = np.sqrt(np.mean(body ** 2)) + 1e-12
    out = out * (db(target_db) / rms)
    ceil = db(ceiling_db)
    peak = np.max(np.abs(out), 1)
    need = np.minimum(1.0, ceil / np.maximum(peak, 1e-12))
    hold = int(0.005 * SR)
    from scipy.ndimage import minimum_filter1d
    g = minimum_filter1d(need, size=2 * hold + 1)
    a = math.exp(-1.0 / (release_s * SR))
    sm = np.empty_like(g)
    cur = 1.0
    for i in range(len(g)):              # instant attack (g already looks ahead by the hold), smooth release
        cur = g[i] if g[i] < cur else g[i] + (cur - g[i]) * a
        sm[i] = cur
    out = out * sm[:, None]
    return np.clip(out, -ceil, ceil)


def write_wav(path, x):
    p = Path(path)
    if p.exists():
        raise SoundError(f"{p} exists: never overwritten")
    p.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != SR or w.getsampwidth() != 2:
            raise SoundError("expects 48 kHz 16-bit")
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float) / 32767
        return x.reshape(-1, w.getnchannels())


def check(x, walk) -> dict:
    faults, notes = [], []
    seconds = len(x) / SR
    if abs(seconds - walk["seconds"]) > 0.05:
        faults.append(f"length {seconds:.2f} s, walk is {walk['seconds']} s")
    peak = float(np.max(np.abs(x)))
    if peak >= 0.999:
        faults.append("clipped")
    if not np.isfinite(x).all():
        faults.append("not finite")
    mono = x.mean(1)
    rms = float(np.sqrt(np.mean(mono ** 2)))
    if rms < db(-45):
        faults.append(f"almost silent: RMS {20 * math.log10(rms + 1e-12):.1f} dBFS")
    env = np.sqrt(np.convolve(hp(mono, 150) ** 2, np.ones(480) / 480, "same"))
    missed = 0
    for st in walk["steps"]:
        i = int(st["t"] * SR)
        before = env[max(0, i - 4800):max(1, i - 960)].mean()
        after = env[i:i + 4800].max() if i < len(env) else 0
        if after < before * 1.15:
            missed += 1
    if walk["steps"] and missed > len(walk["steps"]) // 3:
        faults.append(f"{missed} of {len(walk['steps'])} footsteps do not stand out from the sound around them")
    notes.append(f"peak {20 * math.log10(peak + 1e-12):.1f} dBFS, RMS {20 * math.log10(rms + 1e-12):.1f} dBFS, "
                 f"{len(walk['steps']) - missed}/{len(walk['steps'])} steps audible as onsets")
    notes.append("Claude cannot hear: this proves no faults, not a good sound. The owner's ear judges it.")
    return {"faults": faults, "notes": notes, "exit": 1 if faults else 0}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.walksound")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mix")
    m.add_argument("--walk", required=True)
    m.add_argument("--out", required=True)
    m.add_argument("--mood", default="creepy", choices=("creepy", "calm"))
    m.add_argument("--seed", type=int, default=1)
    m.add_argument("--target-rms", type=float, default=None, help="body RMS in dBFS (default TARGET_RMS_DB)")
    c = sub.add_parser("check")
    c.add_argument("--wav", required=True)
    c.add_argument("--walk", required=True)
    a = ap.parse_args(argv)
    try:
        walk = json.loads(Path(a.walk).read_text(encoding="utf-8"))
        if a.cmd == "mix":
            x = mix(walk, a.mood, a.seed, a.target_rms)
            write_wav(a.out, x)
            rep = check(x, walk)
            print(json.dumps({"out": a.out, **rep}, indent=2))
            return rep["exit"]
        rep = check(read_wav(a.wav), walk)
        print(json.dumps(rep, indent=2))
        return rep["exit"]
    except (SoundError, OSError, json.JSONDecodeError) as e:
        print(f"walksound: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
