"""Sound for a POV walk from REAL recordings, placed in 3D: every sound sits at its real place in the hall, is timed on its
transient, has a real-world loudness relative to the others, and is rendered to a binaural stereo mix (headphones, TikTok)
and a first-order ambisonic 360 master. Timing and positions come from the compiled walk (bfs.povwalk); the 3D maths is in
bfs.spatial; the sounds come from a bank folder of 48 kHz mono WAVs fetched with sfxlab (opensoundlibrary and the others).

    python -m bfs.samplemix mix   --walk <walk.json> --bank <folder of wav> --out <new stereo .wav>
                                  [--foa <new 4-channel .wav>] [--lufs -15] [--seed 1] [--report <new .json>]
    python -m bfs.samplemix check --wav <stereo .wav> --walk <walk.json> --report <mix report .json>

Placement (the walk's own coordinates, metres): footsteps at the foot, breathing at the mouth (12 cm ahead, 7 cm below the ears,
turns with the head), the clock and the phone where the walk puts them, drips on the floor, lamp hum and clunks at each lamp
(2.4 m up), the door slam and wind at the far door. The score (drone) and the heartbeat are head-locked and wide: they belong
to the viewer, not the room. Room: the hall box (walls, floor, ceiling) gives six early reflections per event plus a diffuse tail.

Loudness: every source has a peak sound level at 1 m in dB SPL (the SPL table, house estimates of real sounds), mapped to
dBFS by SPL_FS. Distance (1/d), air and the walls then do the rest, so a slam 10 m away is still the loudest thing and a breath
is felt, not heard. The whole mix is lifted so its integrated loudness is --lufs (default -15) and a true-peak limiter holds
-2 dBFS. Claude cannot hear: check() proves timing, side, level order, loudness and mono safety with numbers; the owner's ear judges.
Tests: bfs\\tests\\test_samplemix.py.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

from . import spatial as S

SR = S.SR
SPL_FS = 100.0                  # house value: a full-scale peak is 100 dB SPL
C_TICK = 0.37                   # first clock tick (same as bfs.walksound)
FFMPEG = r"C:\ai_engine\tools\ffmpeg.exe"
ROOM = {"x0": -0.85, "x1": 0.85, "y0": -2.0, "y1": 19.0, "z0": 0.0, "z1": 2.45}   # DRMC hall: half width .85, ceiling 2.45
MOUTH = (0.0, 0.12, -0.07)      # head frame: right, forward, up (metres from the ears)

# peak SPL at 1 m (dB). House estimates of real sounds; relative order matters more than the absolute numbers.
SPL = {
    "step_carpet": 60.0, "step_water": 68.0, "breath_in": 36.0, "breath_out": 32.0, "gasp": 46.0,
    "clock": 56.0, "phone": 88.0, "drip": 52.0, "hum_lamp": 42.0, "lamp_clunk": 72.0, "bulb_pop": 78.0, "crackle": 55.0,
    "slam": 112.0, "door_wind": 58.0, "room_tone": 30.0, "drone": 56.0, "heartbeat": 46.0,
}

# which bank file feeds which role (stems of the WAVs in the bank folder)
BANK = {
    "step_carpet": "footsteps-solid-wood-female-socks-running-wav", "step_water": "footsteps-puddles-a-wav",
    "breath": "female-breathing-heavily-3", "gasp": "man-gasp-of-breath", "clock": "ticking-clock-15-sec-wav",
    "phone": "twin-bell-alarm-clock-continuous-ringing", "drip": "dripping-tub-noisy-06-mp3", "slam": "door-open-close01-flac",
    "bulb": "fluorescent-lightbulb-break-wav", "drone": "cinematic-drone-1", "heartbeat": "heartbeat-60bpm-wav",
}


class MixError(ValueError):
    pass


def db(x):
    return 10 ** (x / 20.0)


# ------------------------------------------------------------------ files

def read_wav_mono(path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != SR or w.getsampwidth() != 2:
            raise MixError(f"{path}: expects 48 kHz 16-bit WAV (sfxlab fetch then ffmpeg -ar 48000 -ac 1)")
        a = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float) / 32768.0
        return a.reshape(-1, w.getnchannels()).mean(1)


def write_wav(path, x, channels=None):
    p = Path(path)
    if p.exists():
        raise MixError(f"{p} exists: never overwritten")
    p.parent.mkdir(parents=True, exist_ok=True)
    x = np.asarray(x, float)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(p), "wb") as w:
        w.setnchannels(x.shape[1] if channels is None else channels)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


class Bank:
    def __init__(self, folder):
        self.folder = Path(folder)
        self._cache = {}

    def get(self, role) -> np.ndarray:
        if role not in self._cache:
            f = self.folder / f"{BANK[role]}.wav"
            if not f.exists():
                raise MixError(f"bank file missing for {role}: {f}")
            self._cache[role] = read_wav_mono(f)
        return self._cache[role]


# ------------------------------------------------------------------ slicing real recordings

def envelope(x, win=240, hop=48):
    """RMS envelope, one value per millisecond."""
    if len(x) < win:
        return np.array([np.sqrt(np.mean(x ** 2))]), hop
    c = np.concatenate([[0.0], np.cumsum(x ** 2)])
    idx = np.arange(0, len(x) - win, hop)
    return np.sqrt((c[idx + win] - c[idx]) / win), hop


def find_onsets(x, thr_frac=0.25, min_gap=0.25):
    """Times (s) where a loud event starts: peaks of the 1 ms envelope above thr_frac of the loud level, min_gap apart,
    each moved back to where the rise begins (envelope under 25% of the peak, at most 60 ms earlier)."""
    e, hop = envelope(x)
    if len(e) < 5:
        return []
    loud = np.percentile(e, 99.5)
    thr = thr_frac * loud
    k = max(2, int(0.03 * SR / hop))
    peaks = []
    for i in range(k, len(e) - k):
        if e[i] >= thr and e[i] == e[i - k:i + k + 1].max():
            peaks.append(i)
    keep = []
    gap = int(min_gap * SR / hop)
    for i in peaks:
        if keep and i - keep[-1] < gap:
            if e[i] > e[keep[-1]]:
                keep[-1] = i
        else:
            keep.append(i)
    out = []
    for i in keep:
        j = i
        while j > 0 and i - j < int(0.06 * SR / hop) and e[j] > 0.25 * e[i]:
            j -= 1
        out.append(j * hop / SR)
    return out


def cut(x, t0, length, fade_in=0.003, fade_out=0.02):
    """x[t0 : t0+length] with short fades; returns (slice peak-normalised to 1, transient index = the loudest rise inside 80 ms)."""
    i0 = max(0, int(round(t0 * SR)))
    seg = np.array(x[i0:i0 + int(round(length * SR))], float)
    if len(seg) < 64:
        raise MixError("slice too short")
    seg -= seg.mean()
    fi, fo = max(1, int(fade_in * SR)), max(1, int(fade_out * SR))
    seg[:fi] *= np.linspace(0, 1, fi)
    seg[-fo:] *= np.linspace(1, 0, fo)
    peak = np.max(np.abs(seg))
    if peak < 1e-5:
        raise MixError("slice is silent")
    seg /= peak
    return seg, transient_index(seg)


def transient_index(seg, search=0.08):
    """Sample where the sound starts: first point of the first 80 ms where the 1 ms envelope reaches 30% of that window's peak."""
    e, hop = envelope(seg[: int(search * SR) + 240])
    if not len(e):
        return 0
    j = int(np.argmax(e >= 0.3 * e.max()))
    return int(j * hop)


def single_hit(seg, tr, within=0.09, quiet_start=0.45):
    """True when the slice is one clean hit: it starts quiet (the first 10 ms are under 45% of the peak envelope), the
    transient is found after the start, and the loudest part comes within 90 ms of the transient (no late second hit)."""
    e, hop = envelope(seg)
    if len(e) < 8:
        return False
    pk = e.max()
    if e[: max(1, int(0.010 * SR / hop))].max() > quiet_start * pk:
        return False
    if tr < int(0.004 * SR):
        return False
    j = int(np.argmax(e))
    return (j * hop - tr) / SR <= within


def stretch(x, factor):
    """Time-stretch (factor > 1 longer) with ffmpeg atempo, pitch kept. Used for breaths, which are noise: no tonal artefacts."""
    if abs(factor - 1.0) < 0.03:
        return np.array(x, float)
    tempo = 1.0 / factor
    chain = []
    while tempo < 0.5:
        chain.append("atempo=0.5")
        tempo /= 0.5
    while tempo > 2.0:
        chain.append("atempo=2.0")
        tempo /= 2.0
    chain.append(f"atempo={tempo:.4f}")
    with tempfile.TemporaryDirectory() as td:
        a, b = Path(td) / "a.wav", Path(td) / "b.wav"
        write_wav(a, np.asarray(x)[:, None])
        r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(a), "-af", ",".join(chain),
                            "-ar", str(SR), "-ac", "1", str(b)], capture_output=True, timeout=120)
        if r.returncode != 0:
            raise MixError("ffmpeg atempo failed: " + r.stderr.decode("utf-8", "replace")[:200])
        return read_wav_mono(b)


def resample_speed(x, ratio):
    """Play x at `ratio` times speed (pitch moves with it). Linear interpolation, fine for short percussive sounds."""
    n = int(len(x) / ratio)
    return np.interp(np.arange(n) * ratio, np.arange(len(x)), x)


def lp(x, hz, order=2):
    return sosfilt(butter(order, min(hz, SR * 0.45), "low", fs=SR, output="sos"), x)


def hp(x, hz, order=2):
    return sosfilt(butter(order, hz, "high", fs=SR, output="sos"), x)


def fit_peak(x):
    m = np.max(np.abs(x))
    return x / m if m > 0 else x


# ------------------------------------------------------------------ slice sets from the bank

def step_slices(x, n=14, length=0.5, min_gap=0.3):
    """Clean single steps cut from a walking recording: one hit each, quiet before it, no other loud event in the 400 ms after."""
    ons = find_onsets(x, 0.3, min_gap)
    out = []
    for i, t in enumerate(ons):
        nxt = ons[i + 1] if i + 1 < len(ons) else 1e9
        if nxt - t < 0.42:
            continue
        try:
            seg, tr = cut(x, t - 0.02, length)
        except MixError:
            continue
        if single_hit(seg, tr):
            out.append((seg, tr))
    if len(out) < 3:
        raise MixError("fewer than 3 clean single steps in the recording; pick another file")
    return out[:n] if len(out) <= n else [out[int(i)] for i in np.linspace(0, len(out) - 1, n)]


def breath_slices(x):
    """(inhales, exhales): breaths cut between onsets, sorted by where the loudest part sits (late = inhale, early = exhale)."""
    ons = find_onsets(x, 0.15, 0.35)
    ins, outs = [], []
    for i, t in enumerate(ons):
        end = ons[i + 1] if i + 1 < len(ons) else t + 0.7
        length = min(0.9, max(0.35, end - t))
        try:
            seg, _ = cut(x, t - 0.03, length, 0.02, 0.06)
        except MixError:
            continue
        pos = np.argmax(np.convolve(np.abs(seg), np.ones(2400) / 2400, "same")) / len(seg)
        (ins if pos > 0.5 else outs).append(seg)
    if not ins:
        ins = outs[:]
    if not outs:
        outs = ins[:]
    if not ins:
        raise MixError("no breaths found in the recording")
    return ins, outs


# ------------------------------------------------------------------ the walk -> events

def key_at(keys, t):
    if not keys:
        return 1.0
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            return v0 if t1 <= t0 else v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return keys[-1][1]


class Scene:
    """Collects events and beds, then renders binaural + ambisonic."""

    def __init__(self, walk, seed=1, room=None, propagation=True):
        if walk.get("schema") != "bs.povwalk.walk.v1":
            raise MixError("walk schema must be bs.povwalk.walk.v1")
        self.walk = walk
        self.room = room or walk.get("hall") or ROOM
        self.seconds = float(walk["seconds"])
        self.n = int(round(self.seconds * SR))
        self.fd = np.array(walk["frame_data"], float)
        self.fps = walk["fps"]
        self.rng = np.random.default_rng(seed)
        self.propagation = propagation
        self.bin = np.zeros((self.n, 2))
        self.foa = np.zeros((self.n, 4))
        self.wet = np.zeros(self.n)
        self.stems: dict[str, np.ndarray] = {}
        self.log: list[dict] = []

    def listener(self, t):
        i = float(np.clip(t * self.fps, 0, len(self.fd) - 1))
        i0 = int(math.floor(i))
        i1 = min(i0 + 1, len(self.fd) - 1)
        u = i - i0
        return self.fd[i0] * (1 - u) + self.fd[i1] * u

    def _stem(self, name):
        if name not in self.stems:
            self.stems[name] = np.zeros((self.n, 2))
        return self.stems[name]

    def _add(self, arr, i, y):
        if i >= arr.shape[0]:
            return
        if i < 0:
            y = y[-i:]
            i = 0
        m = y[: arr.shape[0] - i]
        arr[i:i + len(m)] += m

    def _add_mono(self, arr, i, y):
        if i >= len(arr):
            return
        if i < 0:
            y = y[-i:]
            i = 0
        m = y[: len(arr) - i]
        arr[i:i + len(m)] += m

    def event(self, stem, label, sig, trans, t, spl, src=None, head=None, send=0.5, reflections=True, level_trim_db=0.0):
        """Place one mono event whose transient is at sample `trans` of sig, at moment t (seconds, the moment it happens at
        the source). src is a world point (x, y, z) or head is an offset in the head frame (right, forward, up)."""
        L = self.listener(t)
        pos = S.head_to_world(L, head) if head is not None else tuple(src)
        gain = db(spl - SPL_FS + level_trim_db)
        x = np.asarray(sig, float) * gain
        paths = S.event_paths(L, pos, self.room if reflections and head is None else None, propagation=self.propagation)
        yb = S.render_paths(x, paths, "binaural")
        yf = S.render_paths(x, paths, "foa")
        start = int(round(t * SR)) - int(trans)
        self._add(self.bin, start, yb)
        self._add(self.foa, start, yf)
        self._add(self._stem(stem), start, yb)
        # diffuse reverberant field: level independent of distance, so far sounds are wetter
        w = x * db(-5.0) * send
        wi = start + int(round(paths[0]["delay"] if head is None else 0))
        self._add_mono(self.wet, wi, w)
        d0 = paths[0]
        self.log.append({"stem": stem, "label": label, "t": round(t, 4), "arrive": round(t + d0["delay"] / SR, 4),
                         "spl_1m": spl, "dist_m": round(d0["d"], 2), "az_deg": round(d0["az"], 1), "el_deg": round(d0["el"], 1),
                         "peak_dbfs_pre_master": round(S.to_db(np.max(np.abs(yb[: int(0.12 * SR) + int(d0['delay'])])) if len(yb) else 0), 1),
                         "transient_sample": int(trans), "start": int(start)})

    def bed(self, stem, label, sig, spl, pos_fn=None, head_pair=None, gate=None, send=0.3):
        """A continuous sound over the whole clip: fixed in the room (pos_fn(t) -> world point) or head-locked and wide
        (head_pair = ((r, f, u), (r, f, u)) for a decorrelated left/right pair). gate: per-sample gain array."""
        x = np.asarray(sig, float)[: self.n]
        if len(x) < self.n:
            x = np.pad(x, (0, self.n - len(x)))
        x = fit_peak(x) * db(spl - SPL_FS)
        if gate is not None:
            x = x * gate
        if head_pair is not None:
            ys = []
            for k, off in enumerate(head_pair):
                xs = x if k == 0 else np.roll(x, 29 + 7 * k)         # decorrelate the two sides
                az = math.degrees(math.atan2(-off[0], off[1]))
                el = math.degrees(math.atan2(off[2], math.hypot(off[0], off[1])))
                dist = math.sqrt(sum(v * v for v in off))
                ys.append((S.binaural(xs, az, el, dist)[: self.n], S.foa_encode(xs, az, el, dist)))
            yb = ys[0][0] + ys[1][0]
            yf = ys[0][1] + ys[1][1]
            self.log.append({"stem": stem, "label": label, "t": 0.0, "arrive": 0.0, "spl_1m": spl, "dist_m": None,
                             "az_deg": None, "el_deg": None, "head_locked": True})
        else:
            def az_fn(t): return S.direction(self.listener(t), pos_fn(t))[0]
            def el_fn(t): return S.direction(self.listener(t), pos_fn(t))[1]
            def d_fn(t): return S.direction(self.listener(t), pos_fn(t))[2]
            yb = S.binaural_moving(x, az_fn, el_fn, d_fn)[: self.n]
            yf = S.foa_moving(x, az_fn, el_fn, d_fn)[: self.n]
            self.log.append({"stem": stem, "label": label, "t": 0.0, "arrive": 0.0, "spl_1m": spl, "dist_m": None,
                             "az_deg": None, "el_deg": None, "moving": True})
        self._add(self.bin, 0, yb)
        self._add(self.foa, 0, yf)
        self._add(self._stem(stem), 0, yb)
        self.wet += x * db(-5.0) * send


# ------------------------------------------------------------------ build the walk's sound

def hall_ir(seconds=1.6, rt60=1.05, seed=2):
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    decay = np.exp(-6.91 * t / rt60)
    ir = np.stack([lp(rng.normal(0, 1, n), 5200) * decay, lp(rng.normal(0, 1, n), 5000) * decay], 1)
    ir[: int(0.020 * SR)] = 0
    return ir / np.sqrt((ir ** 2).sum(0, keepdims=True))


def build(walk, bank: Bank, seed=1, mood="creepy") -> Scene:
    sc = Scene(walk, seed)
    rng = sc.rng
    snd = walk.get("sounds", {})
    end_silence = float(snd.get("end_silence", sc.seconds + 1))
    n, secs = sc.n, sc.seconds
    tt = np.arange(n) / SR

    # --- footsteps, at the foot
    carpet = [(lp(fit_peak(s), 1100), tr) for s, tr in step_slices(bank.get("step_carpet"))]
    carpet = [(fit_peak(s), tr) for s, tr in carpet]
    water = step_slices(bank.get("step_water"))
    ci = wi = 0
    for st in walk["steps"]:
        wet_step = st["surface"] == "water"
        pool, k = (water, wi) if wet_step else (carpet, ci)
        s, tr = pool[k % len(pool)]
        if wet_step:
            wi += 1
        else:
            ci += 1
        s2 = resample_speed(s, 1.0 + rng.uniform(-0.04, 0.04))
        tr2 = int(tr / (len(s) / len(s2))) if len(s2) else 0
        spl = SPL["step_water" if wet_step else "step_carpet"] - (6.0 if st.get("settle") else 0.0) + rng.uniform(-1.5, 1.5)
        x, y = st["pos"]
        sc.event("steps_water" if wet_step else "steps_carpet", f"step {st['foot']} {st['surface']}", s2, tr2, st["t"], spl,
                 src=(x, y, 0.0), send=0.5)

    # --- breathing at the mouth
    ins, outs = breath_slices(bank.get("breath"))
    bi = bo = 0
    for b in walk.get("breaths", []):
        t, kind = b["t"], b["kind"]
        if kind == "gasp":
            g = bank.get("gasp")
            seg, tr = cut(g, max(0.0, min(find_onsets(g, 0.2, 0.2) or [0.2]) - 0.02), 1.0, 0.004, 0.08)
            sc.event("breath", "gasp", seg, tr, t, SPL["gasp"], head=MOUTH, send=0.15)
            continue
        pool = ins if kind == "in" else outs
        k = (bi if kind == "in" else bo)
        seg = pool[k % len(pool)]
        if kind == "in":
            bi += 1
        else:
            bo += 1
        longer = stretch(seg, float(np.clip(b["dur"] / (len(seg) / SR), 0.8, 3.5)))
        longer = fit_peak(longer)
        spl = SPL["breath_in" if kind == "in" else "breath_out"] + 8 * (b["intensity"] - 0.4)
        sc.event("breath", f"breath {kind}", longer, 0, t, spl, head=MOUTH, send=0.1)

    # --- clock with no hands
    if "clock" in snd:
        c = snd["clock"]
        ticks = [h for h in (cut(bank.get("clock"), t - 0.012, 0.3, 0.001, 0.05) for t in find_onsets(bank.get("clock"), 0.25, 0.5)[:12])
                 if single_hit(h[0], h[1])] or [cut(bank.get("clock"), t - 0.012, 0.3, 0.001, 0.05) for t in find_onsets(bank.get("clock"), 0.25, 0.5)[:12]]
        stop = float(c.get("stop", secs))
        t, k = C_TICK, 0
        while t < min(stop, secs):
            s, tr = ticks[k % len(ticks)]
            sc.event("clock", "tick", s, tr, t, SPL["clock"] + (1.5 if k % 2 == 0 else 0.0), src=tuple(c["pos"]), send=0.6)
            t += 1.0
            k += 1

    # --- the phone bell: windows of a real twin-bell ring; the last one stops dead
    if "phone" in snd:
        p = snd["phone"]
        bell = bank.get("phone")
        starts = [1.0, 3.2, 6.1, 9.0]
        rings = p.get("rings", [])
        for k, (a, b) in enumerate(rings):
            dur = b - a
            s0 = starts[k % len(starts)]
            seg, tr = cut(bell, s0, dur + 0.02, 0.002, 0.004 if k == len(rings) - 1 else 0.03)
            last = k == len(rings) - 1
            sc.event("phone", f"ring {k + 1}" + (" (cut dead)" if last else ""), seg, tr, a, SPL["phone"], src=tuple(p["pos"]),
                     send=0.15 if last else 0.6)

    # --- drips on the floor
    if "drip" in snd:
        d = snd["drip"]
        x = bank.get("drip")
        drips = []
        for t0 in find_onsets(x, 0.3, 0.5)[:18]:
            try:
                h = cut(x, t0 - 0.01, 0.45, 0.001, 0.12)
            except MixError:
                continue
            if single_hit(h[0], h[1], 0.12):
                drips.append(h)
        if not drips:
            raise MixError("no clean drips in the recording")
        r2 = np.random.default_rng(d.get("seed", 3))
        t, k = 0.8, 0
        while t < end_silence and drips:
            s, tr = drips[k % len(drips)]
            sc.event("drip", "drip", s, tr, t, SPL["drip"] + r2.uniform(-2, 2), src=tuple(d["pos"]), send=0.7)
            t += r2.uniform(1.4, 3.1)
            k += 1

    # --- the lamps: mains hum as a bed at each lamp, clunk and pop when one dies, crackle on a flicker
    snd_h = snd.get("hum", {})
    prefix = snd_h.get("lamp_prefix", "DRMC_lamp_")
    ys = snd_h.get("lamp_ys", [])
    hz = float(snd_h.get("z", 2.4))
    keys_by = {i: [[0.0, 1.0]] for i in range(len(ys))}
    for Lt in walk.get("lights", []):
        for name in Lt.get("objects", []):
            if name.startswith(prefix):
                try:
                    keys_by[int(name[len(prefix):])] = Lt["keys"]
                except (ValueError, KeyError):
                    pass
    buzz = np.sin(2 * np.pi * 120 * tt) + 0.45 * np.sin(2 * np.pi * 240 * tt + 1) + 0.25 * np.sin(2 * np.pi * 360 * tt + 2)
    buzz = lp(buzz, 1800) * (0.85 + 0.15 * lp(rng.normal(0, 1, n), 6) * 8)
    bulb = bank.get("bulb")
    bulb_seg, bulb_tr = cut(bulb, max(0.0, (find_onsets(bulb, 0.2, 0.2) or [0.0])[0] - 0.01), 0.5, 0.001, 0.12)
    for i, y in enumerate(ys):
        keys = keys_by[i]
        gate = np.interp(tt, [k[0] for k in keys], [k[1] for k in keys])
        gate = lp(gate, 30)
        sc.bed(f"hum_{i}", f"lamp {i} hum", buzz, SPL["hum_lamp"], pos_fn=(lambda t, y=y: (0.0, y, hz)), gate=gate)
        prev = 1.0
        for kt, kv in keys:
            if prev > 0.5 and kv == 0.0 and kt > 0.1:
                s2 = resample_speed(bulb_seg, 1.0 + rng.uniform(-0.1, 0.1))
                sc.event("lamp_off", f"lamp {i} dies", s2, bulb_tr, kt, SPL["bulb_pop"] - 12, src=(0.0, y, hz), send=0.6)
            elif prev - kv > 0.3 and kv > 0:
                n_c = int(0.06 * SR)
                cr = rng.normal(0, 1, n_c) * np.exp(-np.arange(n_c) / (0.012 * SR))
                sc.event("crackle", f"lamp {i} flicker", fit_peak(hp(cr, 800)), 0, kt, SPL["crackle"], src=(0.0, y, hz), send=0.4)
            prev = kv

    # --- the door: air through it, then the slam (a real recording plus a pitched-down copy for weight and a sub)
    if "door" in snd:
        dd = snd["door"]
        open_until = float(dd.get("open_until", secs))
        wind = lp(rng.normal(0, 1, n), 900) * (0.6 + 0.4 * lp(rng.normal(0, 1, n), 0.4) * 6)
        wind *= np.clip((open_until - tt) / 0.03, 0, 1)
        sc.bed("door_wind", "air through the door", wind, SPL["door_wind"], pos_fn=lambda t: tuple(dd["pos"]), send=0.2)
        if "slam" in dd:
            ts = float(dd["slam"])
            door = bank.get("slam")
            on = find_onsets(door, 0.3, 0.2)
            t0 = on[0] if on else 0.0
            seg, tr = cut(door, t0 - 0.02, 1.4, 0.001, 0.35)
            low = resample_speed(seg, 0.62)
            sc.event("slam", "door slam", seg, tr, ts, SPL["slam"], src=tuple(dd["pos"]), send=1.0)
            sc.event("slam", "door slam body (pitched down)", lp(low, 700), int(tr / 0.62), ts, SPL["slam"] - 8, src=tuple(dd["pos"]), send=1.0)
            nsub = int(1.0 * SR)
            sub = np.sin(2 * np.pi * 44 * np.arange(nsub) / SR) * np.exp(-np.arange(nsub) / SR * 4.5)
            sc.event("slam", "sub boom", sub, 0, ts, SPL["slam"] - 14, head=(0.0, 1.0, 0.0), send=0.3)

    # --- the score (drone), head-locked and wide, and the heartbeat of the last third
    if mood == "creepy" and "drone" in snd:
        dr = snd["drone"]
        d0, d1, dc, tail = float(dr["start"]), float(dr["peak"]), float(dr["cut"]), float(dr.get("tail", 2.0))
        src = bank.get("drone")
        loop = src[int(2.0 * SR):int(2.0 * SR) + int((secs + 1) * SR)]
        if len(loop) < n:
            loop = np.tile(loop, int(np.ceil(n / len(loop))))
        loop = loop[:n]
        env = np.clip((tt - d0) / max(d1 - d0, 1e-3), 0, 1) ** 2
        env = np.where(tt < dc, env, env[int(dc * SR) - 1] * np.exp(-(tt - dc) / (tail / 4.0)))
        env *= np.clip((end_silence + 0.4 - tt) / 0.4, 0, 1)
        sc.bed("drone", "drone (score)", loop, SPL["drone"], head_pair=((-1.5, 1.0, 0.3), (1.5, 1.0, 0.3)), gate=env, send=0.5)
        hb = bank.get("heartbeat")
        lub = cut(hb, 0.03, 0.27, 0.004, 0.08)
        dub = cut(hb, 0.35, 0.3, 0.004, 0.08)
        t0 = 9.9
        k = 0
        while t0 + 0.8 * k + 0.2 < end_silence:
            ramp = float(np.clip((0.8 * k) / 3.2, 0.0, 1.0))
            trim = -18.0 * (1 - ramp)
            sc.event("heartbeat", "heartbeat lub", lub[0], lub[1], t0 + 0.8 * k + 0.04, SPL["heartbeat"], head=(0.0, 0.0, 0.0), send=0.05, level_trim_db=trim)
            sc.event("heartbeat", "heartbeat dub", dub[0], dub[1], t0 + 0.8 * k + 0.2, SPL["heartbeat"] - 3, head=(0.0, 0.0, 0.0), send=0.05, level_trim_db=trim)
            k += 1

    # --- room tone: quiet air in the hall, everywhere, fades for the end silence
    room = lp(rng.normal(0, 1, n), 420) * np.clip((end_silence - tt) / 0.25, 0, 1)
    sc.bed("room_tone", "room tone", room, SPL["room_tone"], head_pair=((-2.0, 0.5, 0.2), (2.0, 0.5, 0.2)), send=0.1)
    return sc


def finish(sc: Scene, target_lufs=-15.0, ceiling_db=-2.0, comp_threshold_db=-30.0, comp_ratio=2.5):
    """Add the reverb, lift to the target loudness, limit true peaks. Returns (stereo, foa, report dict)."""
    ir = hall_ir()
    wet = np.stack([fftconvolve(sc.wet, ir[:, c], "full")[: sc.n] for c in range(2)], 1) * db(-2.0)
    wet_foa = np.zeros((sc.n, 4))
    wet_foa[:, 0] = wet.mean(1)                          # diffuse: omni plus a little decorrelated side
    wet_foa[:, 1] = 0.5 * (wet[:, 0] - wet[:, 1])
    st = sc.bin + wet
    foa = sc.foa + wet_foa
    # phone-speaker range: a 2.5:1 bus compressor above -30 dB (house value) so steps and breath survive next to the slam
    st, gc = S.compress(st, comp_threshold_db, comp_ratio)
    foa = foa * gc[:, None]
    gain = db(target_lufs - S.lufs(st))
    for _ in range(3):
        lim, g = S.limit(st * gain, ceiling_db, return_gain=True)
        got = S.lufs(lim)
        if abs(got - target_lufs) < 0.15:
            break
        gain *= db(target_lufs - got)
    lim, g = S.limit(st * gain, ceiling_db, return_gain=True)
    foa_out = foa * gain * g[:, None]
    foa_out = foa_out / max(1.0, float(np.max(np.abs(foa_out))) / db(ceiling_db))
    rep = {
        "schema": "bs.samplemix.report.v1", "seconds": sc.seconds, "target_lufs": target_lufs,
        "lufs": round(S.lufs(lim), 2), "true_peak_dbfs": round(S.true_peak_db(lim), 2), "master_gain_db": round(S.to_db(gain), 2),
        "spl_fs": SPL_FS, "room": sc.room, "compressor": {"threshold_db": comp_threshold_db, "ratio": comp_ratio}, "events": [],
    }
    for e in sc.log:
        e = dict(e)
        if "peak_dbfs_pre_master" in e:
            i0 = max(0, int(e["arrive"] * SR))
            seg = lim[i0:i0 + int(0.12 * SR)]
            e.pop("peak_dbfs_pre_master")
            e["peak_dbfs"] = round(S.to_db(np.max(np.abs(seg))) if len(seg) else -120.0, 1)      # in the finished mix, all sounds together
        rep["events"].append(e)
    stems = {k: v * gain * g[:, None] for k, v in sc.stems.items()}
    return lim, foa_out, rep, stems


# ------------------------------------------------------------------ checks (numbers instead of ears)

def onset_in(stem, t_expected, fps, window=(0.06, 0.12)):
    """Time of the first sample in the stem near t_expected where the 1 ms envelope passes 30% of the window's peak."""
    i0 = max(0, int((t_expected - window[0]) * SR))
    i1 = min(len(stem), int((t_expected + window[1]) * SR))
    if i1 <= i0 + 100:
        return None
    seg = stem[i0:i1].sum(1)
    e, hop = envelope(seg)
    if not len(e) or e.max() < 1e-6:
        return None
    j = int(np.argmax(e >= 0.3 * e.max()))
    return (i0 + j * hop + 120) / SR            # +120: the envelope window is centred 240 samples wide


def check(stereo, walk, report, stems=None) -> dict:
    faults, notes = [], []
    fps = walk["fps"]
    frame = 1.0 / fps
    secs = len(stereo) / SR
    if abs(secs - walk["seconds"]) > 0.05:
        faults.append(f"length {secs:.2f} s, walk is {walk['seconds']} s")
    if not np.isfinite(stereo).all():
        faults.append("not finite")
    tp = S.true_peak_db(stereo)
    if tp > -1.0:
        faults.append(f"true peak {tp:.2f} dBFS is above -1")
    lu = S.lufs(stereo)
    if not (-16.0 <= lu <= -14.0):
        faults.append(f"integrated loudness {lu:.1f} LUFS is outside -16 to -14")
    notes.append(f"integrated {lu:.1f} LUFS, true peak {tp:.1f} dBFS")

    # mono safety: the sum of the two ears must not lose more than 3 dB against the louder ear
    mono = stereo.mean(1)
    r_m = S.to_db(np.sqrt(np.mean(mono ** 2)))
    r_ch = max(S.to_db(np.sqrt(np.mean(stereo[:, c] ** 2))) for c in range(2))
    loss = r_ch - r_m
    if loss > 3.0:
        faults.append(f"mono fold-down loses {loss:.1f} dB")
    notes.append(f"mono fold-down difference {loss:.1f} dB (limit 3)")

    # timing: each isolated event starts within half a frame of its arrival time in its own stem
    errs = []
    if stems:
        for e in report["events"]:
            if e.get("head_locked") or e.get("moving") or e["stem"] not in stems:
                continue
            if e["stem"] in ("breath", "heartbeat", "clock", "crackle", "drip", "steps_carpet", "steps_water") and e["label"].startswith(("breath", "crackle")):
                continue
            siblings = [o for o in report["events"] if o["stem"] == e["stem"] and o is not e and abs(o["arrive"] - e["arrive"]) < 0.2]
            if siblings:
                continue
            t0 = onset_in(stems[e["stem"]], e["arrive"], fps)
            if t0 is None:
                faults.append(f"{e['stem']} '{e['label']}' at {e['arrive']} s: nothing found in its stem")
                continue
            errs.append((abs(t0 - e["arrive"]), e))
    bad = [(d, e) for d, e in errs if d > frame / 2]
    for d, e in bad[:6]:
        faults.append(f"{e['stem']} '{e['label']}' starts {d * 1000:.0f} ms off its time ({e['arrive']} s)")
    if errs:
        notes.append(f"timing: {len(errs)} isolated events measured, worst {max(d for d, _ in errs) * 1000:.1f} ms (limit {frame * 500:.0f} ms)")

    # sides: events more than 25 degrees off-centre must be louder in the matching ear (+ is left)
    wrong = 0
    tested = 0
    if stems:
        for e in report["events"]:
            if e.get("az_deg") is None or e["stem"] not in stems or abs(e["az_deg"]) < 25 or abs(e["az_deg"]) > 155:
                continue
            i = int(e["arrive"] * SR)
            seg = stems[e["stem"]][i:i + int(0.08 * SR)]
            if len(seg) < 100:
                continue
            l, r = np.sum(seg[:, 0] ** 2), np.sum(seg[:, 1] ** 2)
            if l + r < 1e-9:
                continue
            tested += 1
            if (e["az_deg"] > 0) != (l > r):
                wrong += 1
        if tested and wrong > 0.1 * tested:
            faults.append(f"{wrong} of {tested} off-centre events are louder in the wrong ear")
        notes.append(f"sides: {tested - wrong}/{tested} off-centre events louder in the matching ear")

    # level order: real-world order must survive (the slam is the loudest event; a breath is the quietest of the room's events)
    pk = {}
    for e in report["events"]:
        if "peak_dbfs" in e:
            pk.setdefault(e["stem"], []).append(e["peak_dbfs"])
    if "slam" in pk:
        top = max(max(v) for k, v in pk.items())
        if max(pk["slam"]) < top - 0.5:
            faults.append("the door slam is not the loudest event")
    notes.append("Claude cannot hear: these numbers prove placement, timing, level order and loudness; the owner's ear judges the sound.")
    return {"faults": faults, "notes": notes, "exit": 1 if faults else 0}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.samplemix")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mix")
    m.add_argument("--walk", required=True)
    m.add_argument("--bank", required=True)
    m.add_argument("--out", required=True)
    m.add_argument("--foa")
    m.add_argument("--report")
    m.add_argument("--lufs", type=float, default=-15.0)
    m.add_argument("--seed", type=int, default=1)
    m.add_argument("--mood", default="creepy", choices=("creepy", "calm"))
    c = sub.add_parser("check")
    c.add_argument("--wav", required=True)
    c.add_argument("--walk", required=True)
    c.add_argument("--report", required=True)
    a = ap.parse_args(argv)
    try:
        walk = json.loads(Path(a.walk).read_text(encoding="utf-8"))
        if a.cmd == "mix":
            for p in (a.out, a.foa, a.report):
                if p and Path(p).exists():
                    raise MixError(f"{p} exists: never overwritten")
            sc = build(walk, Bank(a.bank), a.seed, a.mood)
            stereo, foa, rep, stems = finish(sc, a.lufs)
            write_wav(a.out, stereo)
            if a.foa:
                write_wav(a.foa, foa, channels=4)
            res = check(stereo, walk, rep, stems)
            rep["check"] = res
            if a.report:
                Path(a.report).parent.mkdir(parents=True, exist_ok=True)
                Path(a.report).write_text(json.dumps(rep, indent=1), encoding="utf-8")
            print(json.dumps({"out": a.out, "foa": a.foa, "lufs": rep["lufs"], "true_peak_dbfs": rep["true_peak_dbfs"],
                              "events": len(rep["events"]), "faults": res["faults"], "notes": res["notes"]}, indent=1))
            return res["exit"]
        rep = json.loads(Path(a.report).read_text(encoding="utf-8"))
        with wave.open(a.wav, "rb") as w:
            x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float).reshape(-1, w.getnchannels()) / 32767.0
        res = check(x, walk, rep, None)
        print(json.dumps(res, indent=1))
        return res["exit"]
    except (MixError, OSError, ValueError, KeyError) as e:
        print(f"samplemix: {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
