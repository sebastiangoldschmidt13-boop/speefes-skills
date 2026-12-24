"""Our own music and hits for a cinematic short, synthesised from a beat plan (numpy only; nothing downloaded).

    python -m bfs.music render --plan <beat plan.json> --out <projects\\...wav> [--seed 5] [--root 55]

Before the drop: a low drone with slowly bending harmonics that fades to almost nothing. From the drop: kick on every
beat, bass on the off-beats, hats and a snare on two and four, in a minor mode from the root note. A stop slot is
silent; a hit gets a deep boom with a noise crack; the black slot lets the tail ring. Loudness is set by ffmpeg
(about -14 LUFS, true peak -1 dB).
"""

import argparse
import json
import struct
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

from . import deliver, saveguard

RATE = 48000
MINOR = (0, 2, 3, 5, 7, 8, 10)


class MusicError(ValueError):
    pass


def tone(freq, seconds, harmonics=((1, 1.0),), bend=1.0):
    t = np.arange(int(round(seconds * RATE))) / RATE
    f = freq * np.linspace(1.0, bend, len(t))
    phase = 2 * np.pi * np.cumsum(f) / RATE
    return sum(a * np.sin(n * phase) for n, a in harmonics)


def envelope(n, attack=0.005, release=0.1):
    out = np.ones(n)
    a, r = min(n, int(attack * RATE)), min(n, int(release * RATE))
    if a:
        out[:a] = np.linspace(0, 1, a)
    if r:
        out[n - r:] *= np.linspace(1, 0, r)
    return out


def kick():
    t = np.arange(int(0.32 * RATE)) / RATE
    f = 42 + 120 * np.exp(-t * 28)
    return np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 11)


def noise_hit(rng, seconds, decay, high=False):
    n = int(seconds * RATE)
    x = rng.standard_normal(n)
    if high:
        x = np.diff(x, prepend=0.0)
    return x * np.exp(-np.arange(n) / RATE * decay)


def impact(rng):
    t = np.arange(int(1.6 * RATE)) / RATE
    boom = np.sin(2 * np.pi * np.cumsum(28 + 70 * np.exp(-t * 9)) / RATE) * np.exp(-t * 3.2)
    crack = noise_hit(rng, 1.6, 14) * 0.55
    return boom + crack


def add(mix, at_s, sound, gain=1.0):
    i = int(round(at_s * RATE))
    if i >= len(mix):
        return
    end = min(len(mix), i + len(sound))
    mix[i:end] += sound[:end - i] * gain


def render(plan, seed=5, root=55.0) -> np.ndarray:
    """Mono float samples for a beat plan."""
    if plan.get("schema") != "bs.beat-plan.v1":
        raise MusicError("give a beat plan made by python -m bfs.beats plan")
    rng = np.random.default_rng(seed)
    total = plan["seconds"]
    mix = np.zeros(int(round(total * RATE)))
    drop = plan.get("drop_s") if plan.get("drop_s") is not None else total
    beat = plan["beat_s"]
    stops = [tuple(s) for s in plan.get("stop_s", [])]
    quiet = lambda t: any(a - 1e-6 <= t < b - 1e-6 for a, b in stops)
    black = next((s["start_s"] for s in plan["shots"] if s["role"] == "black"), total)
    if drop > 0.3:                                           # the held, bending drone under the setup
        length = max(0.2, drop - 0.12)
        drone = tone(root * 4, length, ((1, 0.5), (2, 0.28), (3, 0.14), (4, 0.08), (6, 0.05)), bend=0.82)
        sub = tone(root, length, ((1, 0.35),))
        swell = np.concatenate([np.linspace(0, 1, len(drone) // 3), np.linspace(1, 0.08, len(drone) - len(drone) // 3)])
        add(mix, 0.0, (drone + sub) * swell * envelope(len(drone), 0.4, 0.25), 0.55)
        riser = noise_hit(rng, min(1.2, length), 0.0, high=True)
        add(mix, drop - 0.12 - len(riser) / RATE, riser * np.linspace(0, 1, len(riser)) ** 3, 0.18)
    steps = int((black - drop) / (beat / 2) + 1e-6) if black > drop else 0
    for k in range(steps):
        t = drop + k * beat / 2
        if quiet(t):
            continue
        on_beat = k % 2 == 0
        count = k // 2
        if on_beat:
            add(mix, t, kick(), 0.95)
            if count % 2 == 1:
                add(mix, t, noise_hit(rng, 0.22, 24) + tone(190, 0.22) * np.exp(-np.arange(int(0.22 * RATE)) / RATE * 22),
                    0.28)
        else:
            degree = MINOR[(0, 0, 5, 4, 2, 0, 6, 4)[count % 8] % 7]
            note = root * 2 ** (degree / 12)
            body = tone(note, beat * 0.46, ((1, 0.7), (2, 0.35), (3, 0.2), (5, 0.08)))
            add(mix, t, body * envelope(len(body), 0.008, 0.06), 0.5)
        add(mix, t, noise_hit(rng, 0.06, 90, high=True), 0.12 if on_beat else 0.2)
        if on_beat and count % 4 == 0:
            degree = (0, 7, 3, 10)[(count // 4) % 4]
            lead = tone(root * 8 * 2 ** (degree / 12), beat * 1.7, ((1, 0.6), (2, 0.25), (3, 0.1)))
            add(mix, t, lead * envelope(len(lead), 0.02, 0.4), 0.16)
    for t in plan.get("hit_s", []):
        add(mix, t, impact(rng), 1.25)
    if black < total:
        add(mix, black, impact(rng)[: int((total - black) * RATE) + 1], 0.6)
    for a, b in stops:                                       # true silence in a stop, with a soft edge
        i, j = int(a * RATE), min(len(mix), int(b * RATE))
        fade = min(480, max(0, j - i) // 2)
        if j > i:
            mix[i:i + fade] *= np.linspace(1, 0, fade)
            mix[i + fade:j] = 0.0
    tail = min(len(mix), int(0.08 * RATE))
    mix[-tail:] *= np.linspace(1, 0, tail)
    peak = np.max(np.abs(mix)) or 1.0
    return mix / peak * 0.89


def write_wav(path, samples):
    data = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())


def master(source, target, lufs=-14.0):
    done = subprocess.run([deliver.FFMPEG, "-n", "-v", "error", "-i", str(source), "-af",
                           f"loudnorm=I={lufs}:TP=-1.0:LRA=11", "-ar", str(RATE), str(target)],
                          capture_output=True, text=True, timeout=600)
    if done.returncode:
        raise MusicError(f"ffmpeg failed: {done.stderr[-800:]}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.music")
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("render")
    r.add_argument("--plan", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--seed", type=int, default=5)
    r.add_argument("--root", type=float, default=55.0, help="root note in Hz (55 is A1)")
    r.add_argument("--lufs", type=float, default=-14.0)
    a = ap.parse_args(argv)
    try:
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        out = Path(a.out)
        if out.suffix.lower() != ".wav":
            raise MusicError("--out is a .wav")
        target = saveguard.prepare_write(out)
        raw = target.with_name(target.stem + "_raw.wav")
        if raw.exists():
            raise MusicError(f"{raw} exists")
        write_wav(raw, render(plan, a.seed, a.root))
        master(raw, target, a.lufs)
        print(json.dumps({"out": str(target), "raw": str(raw), "seconds": plan["seconds"], "bpm": plan["bpm"]}))
        return 0
    except (MusicError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
