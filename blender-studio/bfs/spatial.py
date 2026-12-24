"""3D / 360 sound placement: a mono source in a room becomes a binaural pair (headphones, TikTok stereo) or a first-order
ambisonic frame (the true 360 master), plus loudness measurement (ITU-R BS.1770 K-weighting, no extra packages).

Coordinate rules (same as bfs.povwalk): x right, y forward, z up, metres. The listener is a head at (x, y, z) with yaw in degrees
(+ turns left), pitch in degrees (+ looks up). Azimuth is + to the LEFT of the nose, 0 straight ahead, 180 behind.

What is modelled (all are textbook values, nothing is tuned by ear):
  time difference between the ears   Woodworth: (a/c) * (theta + sin theta), head radius a = 8.75 cm, c = 343 m/s, max about 0.66 ms
  level / head-shadow difference     far ear loses up to 6 dB and its top end (one-pole low-pass 16 kHz down to 1.5 kHz at 90 degrees)
  rear cue                           behind the head: top end rolls off (9 kHz down to 4 kHz at 180 degrees) and -2 dB
  height cue                         above the head a 5.5 to 9 kHz boost, below the ears a dip
  distance                           1/d level (-6 dB per doubling) from a 1 m reference, air absorption low-pass, direct-to-reverb ratio
  early reflections                  first-order image sources in the room box (walls, floor, ceiling), each placed in 3D with its own delay
  ambisonics                         first order, ACN channel order W Y Z X, SN3D scaling, relative to the head (so it turns with the head)
Tests: bfs\\tests\\test_spatial.py. Claude cannot hear: these functions are checked with numbers (time and level differences, loudness).
"""

from __future__ import annotations

import math

import numpy as np
from scipy.signal import lfilter, sosfilt

SR = 48000
HEAD_R = 0.0875
C_AIR = 343.0
REF_DIST = 1.0


def db(x):
    return 10 ** (x / 20.0)


def to_db(x):
    return 20 * math.log10(max(float(x), 1e-12))


def _onepole_lp(x, fc):
    fc = float(min(max(fc, 200.0), SR * 0.45))
    a = math.exp(-2 * math.pi * fc / SR)
    return lfilter([1 - a], [1, -a], x)


def _bp(x, lo, hi):
    from scipy.signal import butter
    return sosfilt(butter(2, [lo, min(hi, SR * 0.45)], "band", fs=SR, output="sos"), x)


def _frac_delay(x, samples, out_len):
    """x delayed by a fractional number of samples (linear interpolation), padded to out_len."""
    n = len(x)
    idx = np.arange(out_len) - samples
    return np.interp(idx, np.arange(n), x, left=0.0, right=0.0)


# ------------------------------------------------------------------ geometry

def direction(listener, src):
    """(azimuth deg + left, elevation deg, distance m) of a world point src, as heard by listener [x,y,z,yaw,pitch,...]."""
    x, y, z, yaw, pitch = listener[:5]
    dx, dy, dz = src[0] - x, src[1] - y, src[2] - z
    d = math.sqrt(dx * dx + dy * dy + dz * dz)
    az = math.degrees(math.atan2(-dx, dy)) - yaw
    az = (az + 180.0) % 360.0 - 180.0
    el = math.degrees(math.atan2(dz, math.hypot(dx, dy))) - pitch
    return az, max(-90.0, min(90.0, el)), d


def head_to_world(listener, offset):
    """A point given in the head frame (right, forward, up) in world metres, so it turns and moves with the head."""
    x, y, z, yaw, pitch = listener[:5]
    r, f, u = offset
    th = math.radians(yaw)
    wx = x + r * math.cos(th) + f * -math.sin(th)
    wy = y + r * math.sin(th) + f * math.cos(th)
    return (wx, wy, z + u)


# ------------------------------------------------------------------ binaural

def binaural(x, az, el, dist, ref=REF_DIST, air=True):
    """Mono array -> (n + 40, 2) array heard from (az, el, dist). Level: 1/d from ref. Left is column 0."""
    x = np.asarray(x, float)
    az_r, el_r = math.radians(az), math.radians(el)
    lat = math.asin(max(-1.0, min(1.0, math.sin(az_r) * math.cos(el_r))))      # + left
    s = abs(math.sin(lat))
    itd = (HEAD_R / C_AIR) * (abs(lat) + math.sin(abs(lat))) * SR              # samples
    g = ref / max(dist, 0.05)
    xs = x * g
    if air:
        xs = _onepole_lp(xs, 20000.0 / (1.0 + dist / 4.0)) if dist > 1.5 else xs
    rear = max(0.0, (abs(az) - 90.0) / 90.0)
    if rear > 0:
        xs = _onepole_lp(xs, 9000.0 - 5000.0 * rear) * db(-2.0 * rear)
    if el > 5:
        xs = xs + 0.35 * math.sin(math.radians(min(el, 80))) * _bp(xs, 5500, 9000)
    elif el < -5:
        xs = xs - 0.25 * math.sin(math.radians(min(-el, 80))) * _bp(xs, 5500, 9000)
    near = xs * db(1.5 * s)
    far = (_onepole_lp(xs, 16000.0 * (1 - s) + 1500.0 * s) if s > 0.01 else xs) * db(-6.0 * s)
    n = len(x) + 40
    near = _frac_delay(near, 0.0, n)
    far = _frac_delay(far, itd, n)
    left, right = (near, far) if lat >= 0 else (far, near)
    return np.stack([left, right], 1)


def binaural_moving(x, az_fn, el_fn, d_fn, block=2048):
    """A long mono bed heard from a direction that changes: per-block binaural with a 50% Hann overlap-add.
    az_fn / el_fn / d_fn take the block-centre time in seconds."""
    n = len(x)
    out = np.zeros((n + 2 * block + 40, 2))
    win = np.hanning(2 * block + 1)[:-1]
    for b0 in range(-block, n, block):
        i0, i1 = max(b0, 0), min(b0 + 2 * block, n)
        if i1 <= i0:
            continue
        seg = x[i0:i1] * win[i0 - b0:i1 - b0]
        tc = (b0 + block) / SR
        y = binaural(seg, az_fn(tc), el_fn(tc), d_fn(tc))
        out[i0:i0 + len(y)] += y
    return out[:n + 40]


# ------------------------------------------------------------------ rooms

def image_sources(src, room, absorption_db=-5.0):
    """First-order image sources of a box room {x0,x1,y0,y1,z0,z1}. Returns [(position, gain)] excluding the direct source."""
    g = db(absorption_db)
    x, y, z = src
    return [
        ((2 * room["x0"] - x, y, z), g), ((2 * room["x1"] - x, y, z), g),
        ((x, 2 * room["y0"] - y, z), g), ((x, 2 * room["y1"] - y, z), g),
        ((x, y, 2 * room["z0"] - z), g * 0.8),                     # carpet absorbs more
        ((x, y, 2 * room["z1"] - z), g),
    ]


def render_event(x, listener, src, room=None, ref=REF_DIST, reflections=True):
    """One short mono event at world point src, heard by listener at that moment. Returns (n_out, 2) binaural including
    early reflections (each delayed by its extra path length)."""
    az, el, d = direction(listener, src)
    direct = binaural(x, az, el, d, ref)
    if not (reflections and room):
        return direct
    out = np.zeros((len(direct) + int(0.06 * SR), 2))
    out[:len(direct)] += direct
    for pos, gain in image_sources(src, room):
        az2, el2, d2 = direction(listener, pos)
        extra = max(0.0, (d2 - d) / C_AIR)
        y = binaural(x, az2, el2, d2, ref) * gain
        i = int(round(extra * SR))
        if i + len(y) > len(out):
            out = np.pad(out, ((0, i + len(y) - len(out)), (0, 0)))
        out[i:i + len(y)] += y
    return out


# ------------------------------------------------------------------ one event, many paths (direct + first reflections)

def event_paths(listener, src, room=None, ref=REF_DIST, propagation=True):
    """Every path a sound takes from src to the head: the direct one and (with a room) six first-order reflections.
    Each path is {delay (samples after the source moment), az, el, d, gain}. delay includes the travel time d / c when
    propagation is on, so a far door is heard a few milliseconds after it is seen."""
    az, el, d = direction(listener, src)
    base = d / C_AIR * SR if propagation else 0.0
    out = [{"delay": base, "az": az, "el": el, "d": d, "gain": 1.0, "kind": "direct"}]
    if room:
        for pos, g in image_sources(src, room):
            az2, el2, d2 = direction(listener, pos)
            extra = max(0.0, (d2 - d) / C_AIR * SR)
            out.append({"delay": base + extra, "az": az2, "el": el2, "d": d2, "gain": g, "kind": "reflection"})
    return out


def render_paths(x, paths, mode="binaural", ref=REF_DIST):
    """Sum all paths of one mono event. mode 'binaural' -> (n, 2), 'foa' -> (n, 4). Output starts at the source moment."""
    x = np.asarray(x, float)
    parts = []
    for p in paths:
        y = binaural(x, p["az"], p["el"], p["d"], ref) if mode == "binaural" else foa_encode(x, p["az"], p["el"], p["d"], ref)
        parts.append((int(round(p["delay"])), y * p["gain"]))
    n = max(i + len(y) for i, y in parts)
    ch = parts[0][1].shape[1]
    out = np.zeros((n, ch))
    for i, y in parts:
        out[i:i + len(y)] += y
    return out


def foa_moving(x, az_fn, el_fn, d_fn, block=2048):
    """Like binaural_moving, but first-order ambisonic (n + pad, 4)."""
    n = len(x)
    out = np.zeros((n + 2 * block, 4))
    win = np.hanning(2 * block + 1)[:-1]
    for b0 in range(-block, n, block):
        i0, i1 = max(b0, 0), min(b0 + 2 * block, n)
        if i1 <= i0:
            continue
        tc = (b0 + block) / SR
        out[i0:i1] += foa_encode(x[i0:i1] * win[i0 - b0:i1 - b0], az_fn(tc), el_fn(tc), d_fn(tc))
    return out[:n]


# ------------------------------------------------------------------ ambisonics (first order, ACN, SN3D)

def foa_encode(x, az, el, dist, ref=REF_DIST):
    """Mono -> (n, 4) W Y Z X. Level follows 1/d like binaural()."""
    x = np.asarray(x, float) * (ref / max(dist, 0.05))
    a, e = math.radians(az), math.radians(el)
    return np.stack([x, x * math.sin(a) * math.cos(e), x * math.sin(e), x * math.cos(a) * math.cos(e)], 1)


def foa_decode_binaural_check(frame, az):
    """A coarse check decoder: cardioids at +/-90 degrees from W and Y. Returns (left, right) arrays."""
    w, y = frame[:, 0], frame[:, 1]
    return 0.5 * (w + y), 0.5 * (w - y)


# ------------------------------------------------------------------ loudness (BS.1770-4)

_K1_B = [1.53512485958697, -2.69169618940638, 1.19839281085285]
_K1_A = [1.0, -1.69065929318241, 0.73248077421585]
_K2_B = [1.0, -2.0, 1.0]
_K2_A = [1.0, -1.99004745483398, 0.99007225036621]


def lufs(x, sr=SR):
    """Integrated loudness (LUFS) of a (n, ch) array at 48 kHz, with absolute (-70) and relative (-10 LU) gates."""
    x = np.asarray(x, float)
    if x.ndim == 1:
        x = x[:, None]
    if sr != 48000:
        raise ValueError("lufs() is written for 48 kHz audio")
    k = np.stack([lfilter(_K2_B, _K2_A, lfilter(_K1_B, _K1_A, x[:, c])) for c in range(x.shape[1])], 1)
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    if len(k) < blk:
        return -70.0
    z = np.array([np.sum(np.mean(k[i:i + blk] ** 2, 0)) for i in range(0, len(k) - blk + 1, hop)])
    l = -0.691 + 10 * np.log10(z + 1e-12)
    keep = l > -70
    if not keep.any():
        return -70.0
    rel = -0.691 + 10 * np.log10(np.mean(z[keep]) + 1e-12) - 10
    keep &= l > rel
    if not keep.any():
        return -70.0
    return float(-0.691 + 10 * np.log10(np.mean(z[keep]) + 1e-12))


def true_peak_db(x, oversample=4):
    """Sample peak of a 4x oversampled signal in dBFS (the BS.1770 true-peak idea)."""
    from scipy.signal import resample_poly
    x = np.asarray(x, float)
    if x.ndim == 1:
        x = x[:, None]
    up = np.stack([resample_poly(x[:, c], oversample, 1) for c in range(x.shape[1])], 1)
    return to_db(np.max(np.abs(up)))


def limit(x, ceiling_db=-1.5, hold_s=0.004, release_s=0.09, return_gain=False):
    """Look-ahead true-peak limiter on a (n, ch) array: the ceiling is never passed, the release is smooth.
    return_gain gives (limited, gain curve) so a second signal (the ambisonic frame) can get the same gain."""
    from scipy.ndimage import minimum_filter1d
    from scipy.signal import resample_poly
    ceil = db(ceiling_db)
    up = np.stack([resample_poly(x[:, c], 4, 1) for c in range(x.shape[1])], 1)      # true peaks between samples
    peak = np.max(np.abs(up), 1)[: len(x) * 4].reshape(-1, 4).max(1) if len(up) >= len(x) * 4 else np.max(np.abs(x), 1)
    need = np.minimum(1.0, ceil / np.maximum(peak, 1e-12))
    hold = int(hold_s * SR)
    g = minimum_filter1d(need, size=2 * hold + 1)
    a = math.exp(-1.0 / (release_s * SR))
    sm = np.empty_like(g)
    cur = 1.0
    for i in range(len(g)):
        cur = g[i] if g[i] < cur else g[i] + (cur - g[i]) * a
        sm[i] = cur
    return (x * sm[:, None], sm) if return_gain else x * sm[:, None]


def compress(x, threshold_db=-30.0, ratio=2.5, attack_s=0.006, release_s=0.35):
    """Linked-stereo feed-forward compressor: level above the threshold is cut so that it rises 1 dB per `ratio` dB.
    Keeps a loud scare and a quiet footstep in one phone-speaker range. Returns (processed, gain curve)."""
    det = np.max(np.abs(x), 1)
    a_a = math.exp(-1.0 / (attack_s * SR))
    a_r = math.exp(-1.0 / (release_s * SR))
    env = np.empty_like(det)
    cur = 0.0
    for i, v in enumerate(det):
        cur = v + (cur - v) * (a_a if v > cur else a_r)
        env[i] = cur
    lvl = 20 * np.log10(np.maximum(env, 1e-9))
    over = np.maximum(lvl - threshold_db, 0.0)
    g = 10 ** (-(over * (1 - 1 / ratio)) / 20.0)
    return x * g[:, None], g
