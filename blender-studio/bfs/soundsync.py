"""Does our sound hit when the reference's hits, and does it sound as full? Measured on the audio of two files.

    python -m bfs.soundsync --reference <video|wav> --ours <film.mp4|wav> [--impacts 509,609,709] [--fps 30]
           [--tolerance 0.1] [--out projects\\_logs\\soundsync\\<name>.json]

Hits: both soundtracks are read mono at 22.05 kHz; a spectral-flux onset curve (how fast the sound gets louder, band
by band) is peak-picked into hit times. Each strong reference hit is matched to the nearest hit of ours within
--tolerance seconds (one to one): matched with its offset in frames (negative = ours is early), or missing. Hits of ours
that match nothing are listed as extra. --impacts: picture frames where something hits (film frame N is the same frame
in the reference); for each, how far the nearest hit is in each soundtrack.
Balance: the long-term average spectrum in octave bands, ours minus reference, in dB. A band 6 dB or more off is named.

This measures timing and spectral shape. It does not hear: a matching hit can still sound wrong, and the loudness
curve is bfs.match's job. The reference audio is only measured; nothing of it is copied. Thresholds are our starting
values: the person's ear decides. Pure numpy here, tested in bfs\\tests\\test_soundsync.py.
"""

import argparse
import json
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np

from . import deliver, paths

SCHEMA = "bs.soundsync.v1"
SR = 22050
WIN, HOP = 1024, 256
MIN_GAP_S = 0.08            # two hits closer than this are one
EDGE_S = 0.05               # hits in the first 50 ms are the start of the file, not a hit
STRONG = 0.25               # a hit counts when its strength is at least this share of the strongest (strength is a rise
                            # in log level, like dB, so a quiet hit out of silence can still be strong)
TOLERANCE_S = 0.10
ON_FRAME = 1.0              # within this many frames is "on the frame"
BAND_LIMIT_DB = 6.0
BANDS = (62.5, 125, 250, 500, 1000, 2000, 4000, 8000)


class SyncError(ValueError):
    pass


def load_audio(path, sr=SR) -> np.ndarray:
    """Mono float32 samples of any audio or video file, through ffmpeg (decoding only)."""
    path = Path(path)
    if not path.is_file():
        raise SyncError(f"no file {path}")
    done = subprocess.run([str(deliver.FFMPEG), "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                          capture_output=True, timeout=600, stdin=subprocess.DEVNULL)
    if done.returncode or not len(done.stdout):
        raise SyncError(f"no audio in {path}: {done.stderr.decode('utf-8', 'replace')[-200:]}")
    return np.frombuffer(done.stdout, dtype=np.float32).copy()


def stft_mag(x, win=WIN, hop=HOP) -> np.ndarray:
    """(frames, bins) magnitudes; the signal is padded so the first and last samples have a frame."""
    x = np.asarray(x, dtype=np.float32)
    x = np.concatenate([np.zeros(win // 2, dtype=np.float32), x, np.zeros(win, dtype=np.float32)])
    count = 1 + (len(x) - win) // hop
    index = np.arange(win)[None, :] + hop * np.arange(count)[:, None]
    return np.abs(np.fft.rfft(x[index] * np.hanning(win).astype(np.float32), axis=1))


def onset_curve(x, sr=SR, win=WIN, hop=HOP) -> np.ndarray:
    """Positive spectral flux of the log magnitude: large where the sound suddenly gets louder in some band."""
    mag = np.log1p(10.0 * stft_mag(x, win, hop))
    flux = np.maximum(mag[1:] - mag[:-1], 0.0).sum(axis=1)
    return np.concatenate([[0.0], flux])


def pick_hits(curve, sr=SR, hop=HOP, min_gap=MIN_GAP_S, floor=0.1) -> list:
    """[(time s, strength)] local maxima above a noise floor (median + 3 MAD, and `floor` of the maximum)."""
    curve = np.asarray(curve, dtype=float)
    if not len(curve) or curve.max() <= 0:
        return []
    med = float(np.median(curve))
    mad = float(np.median(np.abs(curve - med))) * 1.4826
    level = max(med + 3 * mad, floor * float(curve.max()))
    gap = max(1, int(round(min_gap * sr / hop)))
    edge = int(round(EDGE_S * sr / hop))                 # a sound that starts at once is not a hit: skip the very start
    found = []
    for i in range(max(1, edge), len(curve) - 1):
        if curve[i] >= level and curve[i] >= curve[i - 1] and curve[i] > curve[i + 1]:
            if found and i - found[-1][0] < gap:
                if curve[i] > found[-1][1]:
                    found[-1] = (i, float(curve[i]))
                continue
            found.append((i, float(curve[i])))
    return [(i * hop / sr, s) for i, s in found]


def hits_of(x, sr=SR) -> list:
    return pick_hits(onset_curve(x, sr), sr)


def strong(hits, share=STRONG) -> list:
    if not hits:
        return []
    top = max(s for _, s in hits)
    return [(t, s) for t, s in hits if s >= share * top]


def match(ref_hits, our_hits, tolerance=TOLERANCE_S) -> dict:
    """One to one nearest matching. Returns matched [(ref t, our t, ref strength)], missing [(t, strength)], extra [(t, strength)]."""
    pairs = sorted(((abs(rt - ot), ri, oi) for ri, (rt, _) in enumerate(ref_hits) for oi, (ot, _) in enumerate(our_hits)
                    if abs(rt - ot) <= tolerance))
    used_r, used_o, matched = set(), set(), []
    for _, ri, oi in pairs:
        if ri in used_r or oi in used_o:
            continue
        used_r.add(ri)
        used_o.add(oi)
        matched.append((ref_hits[ri][0], our_hits[oi][0], ref_hits[ri][1]))
    matched.sort()
    return {"matched": matched,
            "missing": [h for i, h in enumerate(ref_hits) if i not in used_r],
            "extra": [h for i, h in enumerate(our_hits) if i not in used_o]}


def offset_frames(matched, fps) -> dict:
    """Our hit time minus the reference's, in frames (negative: ours is early)."""
    if not matched:
        return {"count": 0}
    d = np.array([(o - r) * fps for r, o, _ in matched])
    return {"count": len(d), "median": round(float(np.median(d)), 2), "mean": round(float(d.mean()), 2),
            "p90_abs": round(float(np.percentile(np.abs(d), 90)), 2),
            "on_frame": int(np.sum(np.abs(d) <= ON_FRAME))}


def impact_offsets(hits, frames, fps, first_frame=1) -> list:
    """For each picture frame: the nearest hit in these hits, in frames (positive: the sound is late), or None."""
    out = []
    for f in frames:
        t = (f - first_frame) / fps
        if not hits:
            out.append(None)
            continue
        near = min(hits, key=lambda h: abs(h[0] - t))
        out.append(round((near[0] - t) * fps, 2))
    return out


def band_levels(x, sr=SR, win=WIN) -> list:
    """Average level in dB of each octave band (centre frequencies BANDS), over the whole sound."""
    power = (stft_mag(x, win) ** 2).mean(axis=0)
    freqs = np.fft.rfftfreq(win, 1 / sr)
    out = []
    for c in BANDS:
        sel = (freqs >= c / np.sqrt(2)) & (freqs < c * np.sqrt(2))
        out.append(float(10 * np.log10(power[sel].sum() + 1e-12)))
    return out


def compare_bands(ref_levels, our_levels, limit=BAND_LIMIT_DB) -> list:
    """Rows (centre Hz, ours minus reference in dB, flagged). The overall level is taken out first: loudness is not balance."""
    r, o = np.array(ref_levels), np.array(our_levels)
    shift = float(np.median(o - r))
    return [{"hz": c, "diff_db": round(float(d - shift), 1), "flag": bool(abs(d - shift) >= limit)} for c, d in zip(BANDS, o - r)]


def analyse(ref, ours, fps=30.0, tolerance=TOLERANCE_S, impacts=(), sr=SR) -> dict:
    """The whole comparison from two sample arrays."""
    ref_hits, our_hits = hits_of(ref, sr), hits_of(ours, sr)
    strong_ref = strong(ref_hits)
    m = match(strong_ref, our_hits, tolerance)
    result = {"schema": SCHEMA, "fps": fps, "tolerance_s": tolerance, "reference_hits": len(ref_hits), "reference_strong": len(strong_ref),
              "our_hits": len(our_hits), "matched": len(m["matched"]), "offset_frames": offset_frames(m["matched"], fps),
              "missing": [{"time_s": round(t, 3), "frame": int(round(t * fps)) + 1, "strength": round(s, 2)}
                          for t, s in sorted(m["missing"], key=lambda h: -h[1])[:20]],
              "missing_count": len(m["missing"]),
              "extra_count": len(m["extra"]),
              "extra": [{"time_s": round(t, 3), "frame": int(round(t * fps)) + 1, "strength": round(s, 2)}
                        for t, s in sorted(m["extra"], key=lambda h: -h[1])[:20]],
              "bands": compare_bands(band_levels(ref, sr), band_levels(ours, sr))}
    if impacts:
        result["impacts"] = [{"frame": f, "reference_offset_frames": a, "our_offset_frames": b}
                             for f, a, b in zip(impacts, impact_offsets(ref_hits, impacts, fps), impact_offsets(our_hits, impacts, fps))]
    return result


def lines(result) -> list:
    off = result["offset_frames"]
    out = [f"hits: reference {result['reference_hits']} ({result['reference_strong']} strong), ours {result['our_hits']}; "
           f"{result['matched']} of the strong reference hits matched within {result['tolerance_s'] * 1000:.0f} ms"]
    if off.get("count"):
        out.append(f"timing of the matched hits, frames (negative = ours early): median {off['median']}, mean {off['mean']}, "
                   f"90% within {off['p90_abs']}; on the frame (within 1): {off['on_frame']} of {off['count']}")
    if result["missing_count"]:
        out.append(f"missing in ours ({result['missing_count']}), strongest first: " +
                   ", ".join(f"frame {m['frame']} ({m['time_s']} s)" for m in result["missing"][:8]))
    if result["extra_count"]:
        out.append(f"extra in ours with no reference hit ({result['extra_count']}): " +
                   ", ".join(f"frame {m['frame']}" for m in result["extra"][:8]))
    for i in result.get("impacts", []):
        out.append(f"impact frame {i['frame']}: reference hit {fmt(i['reference_offset_frames'])} frames away, ours {fmt(i['our_offset_frames'])}")
    flagged = [b for b in result["bands"] if b["flag"]]
    out.append("balance (ours minus reference, overall level removed): " +
               ", ".join(f"{b['hz']:g} Hz {b['diff_db']:+.1f} dB" for b in result["bands"]))
    if flagged:
        out.append("bands 6 dB or more off: " + ", ".join(f"{b['hz']:g} Hz ({b['diff_db']:+.1f})" for b in flagged))
    return out


def fmt(v):
    return "none" if v is None else f"{v:+.1f}"


def exit_code(result) -> int:
    """1 when a strong reference hit is missing, or the median timing is more than a frame off; else 0."""
    off = result["offset_frames"]
    if result["missing_count"] or (off.get("count") and abs(off["median"]) > ON_FRAME):
        return 1
    return 0


def save(result, stem) -> Path:
    folder = paths.repo_root() / "projects" / "_logs" / "soundsync"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{stem}_{time.strftime('%H%M%S')}.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return out


def write_wav(path, x, sr=SR):
    """Small helper for tests and proofs: mono 16-bit wav."""
    data = (np.clip(np.asarray(x), -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(data.tobytes())


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m bfs.soundsync")
    ap.add_argument("--reference", required=True)
    ap.add_argument("--ours", required=True)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--tolerance", type=float, default=TOLERANCE_S)
    ap.add_argument("--impacts", default="")
    args = ap.parse_args(argv)
    try:
        impacts = [int(v) for v in args.impacts.split(",") if v.strip()]
        result = analyse(load_audio(args.reference), load_audio(args.ours), args.fps, args.tolerance, impacts)
        result.update({"reference": str(args.reference), "ours": str(args.ours)})
        out = save(result, Path(args.ours).stem)
    except (SyncError, OSError, ValueError) as error:
        print(f"soundsync: {error}", file=sys.stderr)
        return 2
    print("\n".join(lines(result)) + f"\nwritten: {out}")
    return exit_code(result)


if __name__ == "__main__":
    sys.exit(main())
