"""Sound-effect timing: where the sound hits fall against where the picture hits fall.

  python -m bfs.sfxsync analyse <video> [--out j]
      audio onsets (spectral flux on an STFT, adaptive peak picking, refined to the waveform attack), a loose class for each
      (impact = low-band thud, crash = high-band burst, whoosh = rising broadband, hit = the rest) and the sustained
      stretches (a music bed).
  python -m bfs.sfxsync align <video> [--bake bake/vNNN] [--win 6] [--out j]
      the reference's own picture events (cuts, impact frames) against its own sound = the source's natural lag, and the
      bake's hits (shot starts, screen flashes, burst/ring/smear fx rising) against the same sound. Per event the
      nearest onset's offset in 24 fps frames (sound minus picture, + = sound late), hits with no sound, loud sounds with
      no hit, the median offset (the global lag) apart from the per-event spread, and a chance control: the same match rate
      with the events circularly shifted by whole seconds (dense music onsets match anything by luck).

The audio goes to a temp wav in the system temp folder and is deleted right after reading. Mono, 22050 Hz, STFT 1024 / hop 128
(5.8 ms), frames timed at the window centre. The container's audio and video start times are reported (they are 0 for the WVM
reference, so no priming offset is applied; if they differ the difference is added to the onsets).
"""
import argparse
import json
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from bfs.vidframes import Track, _ff, _low_priority, probe

SR = 22050
NFFT = 1024
HOP = 128
BANDS = {"low": (40, 250), "mid": (250, 2000), "high": (2000, 9000)}
PARAMS = {"delta": 2.5, "floor": 0.5, "win_s": 0.4, "min_gap_s": 0.04, "refine_frac": 0.3, "min_rise_db": 3.0, "bed_db_std": 1.5, "bed_s": 2.0}


def read_audio(path, sr=SR):
    """Mono float32 samples at sr, or None when the file has no audio. Uses a private temp wav that is removed at once."""
    tmp = Path(tempfile.mkdtemp(prefix="bfs_sfx_"))
    try:
        wav = tmp / "a.wav"
        r = subprocess.run([_ff("ffmpeg"), "-v", "error", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-c:a", "pcm_s16le", str(wav)],
                           capture_output=True, **_low_priority())
        if r.returncode != 0 or not wav.exists():
            return None
        with wave.open(str(wav), "rb") as w:
            raw = w.readframes(w.getnframes())
        if not raw:
            return None
        return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def stft_mag(x, nfft=NFFT, hop=HOP):
    """Magnitude STFT, frame i centred on sample i*hop (reflect padded)."""
    pad = nfft // 2
    xp = np.pad(x, (pad, pad), mode="reflect")
    n = 1 + (len(xp) - nfft) // hop
    win = np.hanning(nfft).astype(np.float32)
    view = np.lib.stride_tricks.sliding_window_view(xp, nfft)
    out = np.empty((n, nfft // 2 + 1), np.float32)
    for a in range(0, n, 2048):
        b = min(n, a + 2048)
        out[a:b] = np.abs(np.fft.rfft(view[a * hop:b * hop:hop][: b - a] * win, axis=1))
    return out


def band_slices(sr=SR, nfft=NFFT):
    f = np.fft.rfftfreq(nfft, 1 / sr)
    return {k: (int(np.searchsorted(f, lo)), int(np.searchsorted(f, hi))) for k, (lo, hi) in BANDS.items()}


def flux(mag, bands):
    L = np.log1p(100.0 * mag / (NFFT / 4))
    d = np.maximum(0.0, np.diff(L, axis=0, prepend=L[:1]))
    out = {k: d[:, a:b].sum(axis=1) for k, (a, b) in bands.items()}
    out["total"] = sum(out.values())
    return out


def pick_peaks(f, p, hop_s):
    win = max(5, int(p["win_s"] / hop_s))
    pad = np.pad(f, (win, win), mode="edge")
    view = np.lib.stride_tricks.sliding_window_view(pad, 2 * win + 1)[::1][: len(f)]
    med = np.median(view[:, ::3], axis=1)
    mad = np.median(np.abs(view[:, ::3] - med[:, None]), axis=1) * 1.4826 + 1e-3
    z = (f - med) / mad
    r = max(2, int(0.017 / hop_s))
    cand = [i for i in range(r, len(f) - r) if z[i] > p["delta"] and f[i] > p["floor"] and f[i] == f[i - r:i + r + 1].max()]
    keep = []
    gap = max(1, int(p["min_gap_s"] / hop_s))
    for i in cand:
        if keep and i - keep[-1] < gap:
            if z[i] > z[keep[-1]]:
                keep[-1] = i
        else:
            keep.append(i)
    return keep, z


def refine(env, t, sr, frac):
    """Waveform attack time: the first moment in [t-70 ms, t+30 ms] where the envelope reaches base + frac * (max - base)."""
    a, b = max(0, int((t - 0.07) * sr)), min(len(env), int((t + 0.03) * sr))
    seg = env[a:b]
    if len(seg) < 4:
        return t
    base = float(np.percentile(seg, 10))
    top = float(seg.max())
    if top - base < 1e-6:
        return t
    k = int(np.argmax(seg >= base + frac * (top - base)))
    return (a + k) / sr


def classify(E, i, hop_s):
    """Loose class from band energies in the 80 ms after the onset frame and the rise before it."""
    n = len(E["total"])
    j = min(n, i + int(0.08 / hop_s))
    el, em, eh = (float(E[k][i:j].mean()) for k in ("low", "mid", "high"))
    tot = el + em + eh + 1e-12
    low_r, high_r = el / tot, eh / tot
    mh = E["mid"] + E["high"]
    pre = float(mh[max(0, i - int(0.15 / hop_s)):i].mean()) if i > 0 else 0.0
    early = float(mh[max(0, i - int(0.35 / hop_s)):max(1, i - int(0.15 / hop_s))].mean()) if i > 1 else 0.0
    rise_db = 10 * np.log10((pre + 1e-12) / (early + 1e-12))
    tot_env = E["total"]
    seg = tot_env[max(0, i - int(0.2 / hop_s)):min(n, i + int(0.3 / hop_s))]
    pk = float(seg.max()) + 1e-12
    k0 = int(np.argmax(seg >= 0.1 * pk))
    k1 = int(np.argmax(seg >= 0.9 * pk))
    attack_ms = max(0, k1 - k0) * hop_s * 1000
    if rise_db >= 6 and attack_ms >= 50 and low_r < 0.4:
        kind = "whoosh"
    elif low_r >= 0.45:
        kind = "impact"
    elif high_r >= 0.5:
        kind = "crash"
    else:
        kind = "hit"
    return kind, {"low": round(low_r, 2), "high": round(high_r, 2), "rise_db": round(float(rise_db), 1), "attack_ms": round(attack_ms, 0)}


def beds(x, sr, p):
    """Sustained stretches: 100 ms RMS in dB steady within +-bed_db_std over bed_s seconds (a music bed or ambience)."""
    step = int(0.1 * sr)
    n = len(x) // step
    rms = np.sqrt((x[: n * step].reshape(n, step) ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    w = int(p["bed_s"] / 0.1)
    ok = np.zeros(n, bool)
    for i in range(0, max(0, n - w)):
        seg = db[i:i + w]
        if seg.std() < p["bed_db_std"] and seg.mean() > -50:
            ok[i:i + w] = True
    out, i = [], 0
    while i < n:
        if ok[i]:
            j = i
            while j + 1 < n and ok[j + 1]:
                j += 1
            out.append([i * 0.1, (j + 1) * 0.1])
            i = j + 1
        else:
            i += 1
    return [[round(a, 2), round(b, 2)] for a, b in out]


def analyse_audio(x, sr=SR, start=0.0, **kw):
    p = {**PARAMS, **kw}
    hop_s = HOP / sr
    mag = stft_mag(x)
    E = flux(mag, band_slices(sr))
    energy = {k: ((mag[:, a:b] / (NFFT / 4)) ** 2).sum(axis=1) for k, (a, b) in band_slices(sr).items()}
    energy["total"] = energy["low"] + energy["mid"] + energy["high"]
    peaks, z = pick_peaks(E["total"], p, hop_s)
    et = energy["total"]

    def rise(i):
        post = float(et[i:i + 8].mean())
        pre = float(et[max(0, i - 12):max(1, i - 2)].mean())
        return 10 * np.log10((post + 1e-12) / (pre + 1e-12))
    peaks = [i for i in peaks if rise(i) >= p["min_rise_db"]]
    env = np.convolve(np.abs(x), np.ones(33, np.float32) / 33, mode="same")
    bed = beds(x, sr, p)
    onsets = []
    for i in peaks:
        t = refine(env, i * hop_s, sr, p["refine_frac"]) + start
        kind, feat = classify(energy, i, hop_s)
        onsets.append({"t": round(float(t), 4), "frame24": round(float(t) * 24, 2), "strength": round(float(z[i]), 1), "kind": kind,
                       "in_bed": any(a <= t <= b for a, b in bed), **feat})
    merged = []
    for o in onsets:                       # two flux peaks can refine to the same attack
        if merged and o["t"] - merged[-1]["t"] < 0.03:
            if o["strength"] > merged[-1]["strength"]:
                merged[-1] = o
        else:
            merged.append(o)
    onsets = merged
    hz = hop_s
    nfr = int(np.ceil(len(x) / sr * 24)) + 1
    f24 = np.zeros(nfr, np.float32)
    for i in np.nonzero(z > 0)[0]:
        k = int(round((i * hz + start) * 24))
        if 0 <= k < nfr and z[i] > f24[k]:
            f24[k] = z[i]
    return {"onsets": onsets, "flux24": f24, "beds": bed, "duration": round(len(x) / sr, 2), "sr": sr, "hop_ms": round(hop_s * 1000, 2), "params": p}


def analyse(video, **kw):
    info = probe(video)
    if not info["audio"]:
        raise SystemExit(f"{video} has no audio stream")
    x = read_audio(video)
    if x is None:
        raise SystemExit(f"could not read audio of {video}")
    start = (info["a_start"] or 0.0) - (info["v_start"] or 0.0)
    res = analyse_audio(x, start=start, **kw)
    res["a_start"], res["v_start"] = info["a_start"], info["v_start"]
    return res


# ------------------------------------------------------------------ picture events

BURST_NAMES = ("burst_core", "burst_spike", "ring", "smear")


def bake_events(bake_dir):
    """The bake's hit moments in 24 fps frames: shot starts, screen flashes, and fx bursts/rings/smears rising (alpha over 0.3,
    onsets within 2 frames merged into one hit)."""
    d = Path(bake_dir)
    meta = json.loads(Path(d / "bake.json").read_text(encoding="utf-8"))
    z = np.load(d / "bake.npz")
    ev = {"shot_start": [s["f0"] for s in meta["shots"] if s["f0"] > 0], "flash": [], "burst": []}
    for i, s in enumerate(meta.get("screen", [])):
        key = f"scr{i}__alpha"
        if key in z.files and s["kind"] == "flash":
            a = z[key] > 0.3
            ev["flash"] += [int(f) for f in np.nonzero(a & ~np.concatenate([[False], a[:-1]]))[0]]
    on = set()
    for i, x in enumerate(meta["fx"]):
        if x["name"] in BURST_NAMES and f"fx{i}__alpha" in z.files:
            a = z[f"fx{i}__alpha"] > 0.3
            on.update(int(f) for f in np.nonzero(a & ~np.concatenate([[False], a[:-1]]))[0])
    cl = []
    for f in sorted(on):
        if cl and f - cl[-1][-1] <= 2:
            cl[-1].append(f)
        else:
            cl.append([f])
    ev["burst"] = [c[0] for c in cl]
    ev["flash"] = sorted(set(ev["flash"]))
    return ev


def video_events(video):
    """Cuts and impact frames of a video in 24 fps frames."""
    from bfs import cutcheck, impactframes
    T = Track(video)
    imp = impactframes.find(T)
    return {"cut": cutcheck.detect(T), "impact": [e["first"] for e in imp], "flash": [e["first"] for e in imp if e["kind"].startswith("flash")]}


# ------------------------------------------------------------------ alignment

def nearest(onsets_t, f24, win):
    """Offset in frames (sound minus picture) of the nearest onset within +-win frames, else None."""
    t0 = f24 / 24.0
    best = None
    for t in onsets_t:
        d = (t - t0) * 24
        if abs(d) <= win and (best is None or abs(d) < abs(best)):
            best = d
    return best


def align_events(onsets, events, win=6, strong_only=False, flux24=None):
    """Per-event nearest-onset offsets plus summary numbers and a circular-shift chance control."""
    ts = np.array([o["t"] for o in onsets if not (strong_only and o["strength"] < 8)])
    rows, offs = [], []
    for f in events:
        d = nearest(ts, f, win)
        rows.append({"frame": int(f), "offset": None if d is None else round(float(d), 2)})
        if d is not None:
            offs.append(d)
    n = len(events)
    dur = float(ts.max()) if len(ts) else 0.0

    def rate(evs, w):
        return float(np.mean([nearest(ts, f, w) is not None for f in evs])) if len(evs) else 0.0
    rng = np.random.default_rng(1)
    null = {}
    for w in (2, win):
        r = []
        for _ in range(40):
            shift = rng.uniform(2.0, 8.0) * 24
            tot = max(dur, max(events, default=0) / 24 + 1) * 24
            r.append(rate([int((f + shift) % tot) for f in events], w))
        null[w] = float(np.mean(r))
    summary = {"events": n, "matched": len(offs), "no_sound": n - len(offs),
               "median_offset": round(float(np.median(offs)), 2) if offs else None,
               "spread_mad": round(float(np.median(np.abs(np.array(offs) - np.median(offs)))), 2) if offs else None,
               "within2": rate(events, 2), "within_win": rate(events, win), "chance_within2": round(null[2], 3), f"chance_within{win}": round(null[win], 3)}
    if flux24 is not None:
        summary["eta"] = eta(flux24, events)
    return rows, summary


def eta(flux24, events, lags=range(-12, 13), nnull=300, seed=3):
    """Event-triggered average of the onset strength (z of the spectral flux, per 24 fps frame) at each lag, with a circular-shift
    null: the lag of the highest z-score, that z, and the whole curve. A real sound-to-picture coupling is a peak at one lag
    (the global lag); chance is flat. Unlike a nearest-onset match this does not saturate when onsets are dense."""
    f = np.asarray(flux24, np.float32)
    n = len(f)
    ev = np.array([e for e in events if 12 <= e < n - 12], int)
    lags = list(lags)
    if len(ev) < 3 or n < 100:
        return None
    curve = np.array([f[ev + d].mean() for d in lags])
    rng = np.random.default_rng(seed)
    nulls = np.empty((nnull, len(lags)), np.float32)
    for j in range(nnull):
        sh = ev + int(rng.integers(48, n - 48))
        sh = (sh % (n - 24)) + 12
        nulls[j] = [f[sh + d].mean() for d in lags]
    mu, sd = nulls.mean(0), nulls.std(0) + 1e-6
    zc = (curve - mu) / sd
    k = int(np.argmax(zc))
    return {"best_lag": lags[k], "best_z": round(float(zc[k]), 2), "significant": bool(zc[k] >= 3.0 and abs(lags[k]) < max(lags)), "z_at_0": round(float(zc[lags.index(0)]), 2),
            "curve_z": {str(d): round(float(v), 2) for d, v in zip(lags, zc)}}


def sounds_without_hit(onsets, events, win=6, min_strength=None):
    """Strong onsets (default: the loudest quarter, not inside a sustained bed) that have no picture event within win frames."""
    if min_strength is None:
        st = [o["strength"] for o in onsets if not o["in_bed"]]
        min_strength = float(np.percentile(st, 75)) if st else 0.0
    ev = np.array(sorted(events)) / 24.0 if len(events) else np.array([])
    out = []
    for o in onsets:
        if o["strength"] < min_strength or o["in_bed"]:
            continue
        if len(ev) == 0 or np.min(np.abs(ev - o["t"])) * 24 > win:
            out.append({"t": o["t"], "frame24": o["frame24"], "kind": o["kind"], "strength": o["strength"]})
    return out


def align(video, bake=None, win=6, **kw):
    an = analyse(video, **kw)
    res = {"video": str(video), "win": win, "audio": {k: an[k] for k in ("duration", "sr", "hop_ms", "a_start", "v_start")},
           "n_onsets": len(an["onsets"]), "beds": an["beds"], "classes": {k: sum(1 for o in an["onsets"] if o["kind"] == k) for k in ("impact", "crash", "whoosh", "hit")}}
    ref = video_events(video)
    sets = {f"ref_{k}": v for k, v in ref.items()}
    if bake:
        sets.update({f"bake_{k}": v for k, v in bake_events(bake).items()})
    res["sets"] = {}
    for name, ev in sets.items():
        rows, summ = align_events(an["onsets"], ev, win, flux24=an["flux24"])
        res["sets"][name] = {"summary": summ, "events": rows}
    allv = sorted(set(sum(([*v] for k, v in sets.items() if k.startswith("ref_")), [])))
    res["ref_sounds_without_picture_event"] = sounds_without_hit(an["onsets"], allv, win)
    if bake:
        bk = sorted(set(sum(([*v] for k, v in sets.items() if k.startswith("bake_") and k != "bake_shot_start"), [])))
        res["bake_hit_vs_ref_sound"] = {"hits_without_sound": [r["frame"] for r in res["sets"].get("bake_burst", {"events": []})["events"] if r["offset"] is None],
                                        "sounds_without_bake_hit": sounds_without_hit(an["onsets"], bk, win)}
    res["onsets"] = an["onsets"]
    res["flux24"] = [round(float(v), 1) for v in an["flux24"]]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("analyse")
    p.add_argument("video")
    p.add_argument("--out")
    p.add_argument("--delta", type=float, default=PARAMS["delta"])
    p = sub.add_parser("align")
    p.add_argument("video")
    p.add_argument("--bake")
    p.add_argument("--win", type=int, default=6)
    p.add_argument("--out")
    p.add_argument("--delta", type=float, default=PARAMS["delta"])
    a = ap.parse_args(argv)
    if a.mode == "analyse":
        r = analyse(a.video, delta=a.delta)
        cls = {k: sum(1 for o in r["onsets"] if o["kind"] == k) for k in ("impact", "crash", "whoosh", "hit")}
        print(f"[sfxsync] {len(r['onsets'])} onsets in {r['duration']}s {cls}; {len(r['beds'])} sustained stretches {sum(b - a_ for a_, b in r['beds']):.0f}s")
    else:
        r = align(a.video, a.bake, a.win, delta=a.delta)
        print(f"[sfxsync] {r['n_onsets']} onsets {r['classes']}")
        for name, v in r["sets"].items():
            s = v["summary"]
            e = s.get("eta") or {}
            print(f"  {name:16s} {s['events']:3d} events: ETA lag {e.get('best_lag')} f (z {e.get('best_z')}, {'significant' if e.get('significant') else 'not significant'}, z@0 {e.get('z_at_0')}); sound within 2f {s['within2']:.0%} (chance {s['chance_within2']:.0%}), within {a.win}f {s['within_win']:.0%} "
                  f"(chance {s[f'chance_within{a.win}']:.0%}); median offset {s['median_offset']} f, spread {s['spread_mad']} f; no sound {s['no_sound']}")
        print(f"  loud sounds with no reference picture event: {len(r['ref_sounds_without_picture_event'])}")
        if "bake_hit_vs_ref_sound" in r:
            b = r["bake_hit_vs_ref_sound"]
            print(f"  bake burst hits without a reference sound within {a.win}f: {b['hits_without_sound']}")
            print(f"  loud reference sounds without a bake hit: {len(b['sounds_without_bake_hit'])}")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o))
    return r


if __name__ == "__main__":
    main()
