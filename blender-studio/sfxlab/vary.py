"""Make N small variations of one sound so repeats do not sound identical.

Each variant gets a seeded random pitch offset (up to +-pitch semitones), a time change
(duration scaled by 1 +- time), an EQ tilt (+-tilt dB, positive is brighter), an optional very quiet
noise bed and an optional reverse. The first 30 ms are never time-stretched, so the attack
stays crisp. Every parameter is written to variants.json.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

import numpy as np

from . import common, repitch

HEAD_MS = 30
XFADE_MS = 5


def _tilt_filters(tilt_db: float) -> list[str]:
    if abs(tilt_db) < 0.01:
        return []
    return [f"lowshelf=f=250:g={-tilt_db / 2:.3f}", f"highshelf=f=2500:g={tilt_db / 2:.3f}"]


def build_graph(semitones: float, time_ratio: float, tilt_db: float, duration_s: float) -> tuple[str, str]:
    """Return (filter_complex, summary). time_ratio is the tail's duration multiplier."""
    pre, _ = repitch.pitch_tempo_filters(semitones, 1.0)
    # atempo drops the last stretch of a stream, so pad before it and cut to the intended length after it
    pad = f"apad=pad_dur={repitch.PAD_S}"
    pre = [f"aresample={common.OUT_RATE}", pad] + pre + [f"atrim=end={duration_s:.6f}", "asetpts=PTS-STARTPTS"] + _tilt_filters(tilt_db)
    head = HEAD_MS / 1000.0
    if abs(time_ratio - 1.0) < 1e-4 or duration_s <= head + 0.02:
        graph = "[0:a]" + ",".join(pre) + ",aresample=%d[o]" % common.OUT_RATE
        return graph, ",".join(pre)
    tail_filters = ",".join(repitch.atempo_chain(1.0 / time_ratio))
    tail_len = (duration_s - head) * time_ratio
    graph = (
        "[0:a]" + ",".join(pre) + ",asplit=2[a][b];"
        f"[a]atrim=end={head},asetpts=PTS-STARTPTS[h];"
        f"[b]atrim=start={head},asetpts=PTS-STARTPTS,{pad},{tail_filters},atrim=end={tail_len:.6f},asetpts=PTS-STARTPTS[t];"
        f"[h][t]acrossfade=d={XFADE_MS / 1000.0}:c1=tri:c2=tri[o]"
    )
    return graph, ",".join(pre) + f" | head {HEAD_MS} ms kept, tail {tail_filters}"


def make_variants(src, out_dir, count: int, seed: int = 1, pitch: float = 1.0, time: float = 0.03,
                  tilt: float = 1.5, noise_db: float | None = None, reverse: bool = False) -> dict:
    src = Path(src)
    out_dir = Path(out_dir)
    if not src.exists():
        raise common.SfxError(f"{src} not found")
    if count < 1:
        raise common.SfxError("--count must be 1 or more")
    slug = common.slugify(src.stem)
    names = [out_dir / f"{slug}_var{i + 1:02d}.wav" for i in range(count)]
    manifest_path = out_dir / "variants.json"
    for p in names + [manifest_path]:
        common.ensure_new(p)
    out_dir.mkdir(parents=True, exist_ok=True)

    duration = common.media_duration(src)
    records = []
    for i, dest in enumerate(names):
        rng = np.random.default_rng([int(seed), i])
        semis = float(rng.uniform(-pitch, pitch)) if pitch > 0 else 0.0
        ratio = 1.0 + (float(rng.uniform(-time, time)) if time > 0 else 0.0)
        tilt_db = float(rng.uniform(-tilt, tilt)) if tilt > 0 else 0.0
        graph, summary = build_graph(semis, ratio, tilt_db, duration)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "v.wav"
            r = common.run_ffmpeg(["-i", str(src), "-filter_complex", graph, "-map", "[o]", "-ar", str(common.OUT_RATE),
                                   "-c:a", "pcm_s16le", str(tmp)])
            if r.returncode != 0 or not tmp.exists():
                raise common.SfxError("ffmpeg failed: " + r.stderr.decode("utf-8", "replace")[-400:])
            audio, _ = common.read_wav(tmp)
        if noise_db is not None:
            nrng = np.random.default_rng([int(seed), i, 99])
            n = nrng.standard_normal(audio.shape)
            rms = np.sqrt(np.mean(n ** 2))
            audio = audio + n / rms * (10 ** (noise_db / 20.0))
        if reverse:
            audio = audio[::-1].copy()
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        trim_db = 0.0
        if peak > 0.98:
            trim_db = 20 * np.log10(0.98 / peak)
            audio = audio * (0.98 / peak)
        common.write_wav(dest, audio, common.OUT_RATE)
        records.append({
            "file": dest.name, "pitch_semitones": round(semis, 4), "time_ratio": round(ratio, 5),
            "tilt_db": round(tilt_db, 4), "noise_db": noise_db, "reverse": bool(reverse),
            "head_protected_ms": HEAD_MS, "gain_trim_db": round(float(trim_db), 3),
            "duration_s": round(len(audio) / common.OUT_RATE, 4), "graph": summary,
            "sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
        })
    manifest = {
        "schema": "sfxlab.variants.v1", "source": str(src), "seed": seed, "count": count,
        "settings": {"pitch_max_semitones": pitch, "time_max": time, "tilt_max_db": tilt, "noise_db": noise_db,
                     "reverse": reverse, "head_ms": HEAD_MS},
        "variants": records,
        "note": "Metrics and parameters only. The owner's ear decides which variants stay.",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
