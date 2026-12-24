"""Cut rhythm of a finished film: where it cuts, how long shots last, black or white flashes, and jump cuts.

    python -m bfs.rhythm check --video renders\\<film>.mp4 [--cuts 1,85,...] [--out projects\\<...>.json]

Frames are read small and grey with ffmpeg. Cuts are the first frames you give (a reel knows them), else found where
the picture changes a lot at once. Faults: a shot under 0.35 s, a shot over 12 s whose picture barely moves, a black or
white stretch over 0.5 s inside the film (not at its very end), and a jump cut: two shots in a row that frame almost the
same picture. Numbers: average shot length, shortest, longest, per 48 s. Thresholds are house targets from studying a
long animated film; the eye decides.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from . import saveguard

SIZE = (96, 54)
SHORT, LONG, FLASH, SAME = 0.35, 12.0, 0.5, 0.93
STILL_MOTION = 1.2


class RhythmError(ValueError):
    pass


def frames_of(video) -> tuple:
    """(frames as uint8 [n, h, w], fps)."""
    from .deliver import FFMPEG as ffmpeg
    probe = subprocess.run([str(ffmpeg), "-i", str(video)], capture_output=True, text=True, errors="replace")
    fps = 30.0
    for word in probe.stderr.split(","):
        if word.strip().endswith(" fps"):
            fps = float(word.strip().split()[0])
    done = subprocess.run([str(ffmpeg), "-v", "error", "-i", str(video), "-vf", f"scale={SIZE[0]}:{SIZE[1]},format=gray",
                           "-f", "rawvideo", "-"], capture_output=True, timeout=1800)
    if done.returncode or not done.stdout:
        raise RhythmError(f"ffmpeg could not read the video: {done.stderr.decode(errors='replace')[-300:]}")
    data = np.frombuffer(done.stdout, np.uint8)
    n = data.size // (SIZE[0] * SIZE[1])
    return data[: n * SIZE[0] * SIZE[1]].reshape(n, SIZE[1], SIZE[0]), fps


def find_cuts(frames) -> list:
    """First frames (from 1) of shots: where the change from the last frame is large and far above its neighbours."""
    change = np.array([0.0] + [float(np.abs(frames[i].astype(int) - frames[i - 1]).mean()) for i in range(1, len(frames))])
    cuts = [1]
    for i in range(1, len(frames)):
        lo, hi = max(1, i - 5), min(len(frames), i + 6)
        around = np.delete(change[lo:hi], i - lo)
        if change[i] > 18 and change[i] > 3.0 * (np.median(around) if around.size else 0) + 4:
            cuts.append(i + 1)
    return cuts


def likeness(a, b) -> float:
    a, b = a.astype(float).ravel(), b.astype(float).ravel()
    a, b = a - a.mean(), b - b.mean()
    d = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / d) if d > 1e-6 else 0.0


def judge(frames, fps, cuts=None) -> dict:
    n = len(frames)
    cuts = sorted(set(cuts or find_cuts(frames)))
    if not cuts or cuts[0] != 1 or cuts[-1] > n:
        raise RhythmError("cuts are first frames from 1 inside the film")
    spans = [(a, b - 1) for a, b in zip(cuts, cuts[1:] + [n + 1])]
    mean = frames.reshape(n, -1).mean(axis=1)
    faults = []
    plain = [(mean[i] < 4 or mean[i] > 245) for i in range(n)]
    run = 0
    for i, flat in enumerate(plain + [False]):
        if flat:
            run += 1
            continue
        if run / fps > FLASH and i < n - 1:
            faults.append(f"black or white for {run / fps:.1f} s at frame {i - run + 1}")
        run = 0
    lengths = []
    for index, (first, last) in enumerate(spans):
        seconds = (last - first + 1) / fps
        if all(plain[first - 1:last]):
            continue                                       # a held black end card is not a shot
        lengths.append(seconds)
        if seconds < SHORT:
            faults.append(f"shot at frame {first}: only {seconds:.2f} s")
        if seconds > LONG:
            moved = float(np.abs(np.diff(frames[first - 1:last].astype(int), axis=0)).mean())
            if moved < STILL_MOTION:
                faults.append(f"shot at frame {first}: {seconds:.1f} s with a nearly still picture")
        if index:
            before_first, before_last = spans[index - 1]
            a, b = frames[before_last - 1], frames[first - 1]
            if not plain[before_last - 1] and not plain[first - 1] and likeness(a, b) > SAME:
                faults.append(f"jump cut at frame {first}: the new shot frames nearly the same picture")
    if not lengths:
        raise RhythmError("the film has no picture")
    return {"shots": len(lengths), "average_s": round(sum(lengths) / len(lengths), 2), "shortest_s": round(min(lengths), 2),
            "longest_s": round(max(lengths), 2), "per_48s": round(len(lengths) / (n / fps) * 48, 1), "cuts": cuts,
            "faults": faults}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.rhythm")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--video", required=True)
    c.add_argument("--cuts")
    c.add_argument("--out")
    args = ap.parse_args(argv)
    try:
        frames, fps = frames_of(args.video)
        report = judge(frames, fps, [int(v) for v in args.cuts.split(",")] if args.cuts else None)
        if args.out:
            saveguard.prepare_write(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(json.dumps(report, indent=1))
        return 1 if report["faults"] else 0
    except (RhythmError, saveguard.SaveGuardError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"rhythm: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
