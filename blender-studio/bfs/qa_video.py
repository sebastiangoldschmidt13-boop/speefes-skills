"""Check a finished video against the complaints that matter: soft picture, hidden cuts, wrong size, weak or mono sound.

    python -m bfs.qa_video check <video> [--one-take] [--json <renders\\...json>]
    python -m bfs.qa_video sharpness <video or picture> [...]

Sharpness is the variance of the Laplacian of the grey picture (higher is crisper; compare like with like, such as two
cuts of the same scene). A cut is a frame that differs from the one before far more than its neighbours do; flashes
that come back are not counted. Loudness and true peak come from ffmpeg. Needs ffmpeg; only reads the video.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

from . import deliver, saveguard

MIN_WIDTH, MIN_HEIGHT = 1920, 1080


class QaError(ValueError):
    pass


def info(path) -> dict:
    text = subprocess.run([deliver.FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                          timeout=120).stderr
    video = re.search(r"Video: .*?, (\d{2,5})x(\d{2,5}).*?, ([\d.]+) fps", text, re.S)
    if not video:
        raise QaError(f"no picture in {path}")
    audio = re.search(r"Audio: [^\n]*?(\d+) Hz, ([^,\n]+)", text)
    return {"width": int(video.group(1)), "height": int(video.group(2)), "fps": float(video.group(3)),
            "audio_hz": int(audio.group(1)) if audio else None, "layout": audio.group(2).strip() if audio else None}


def grey_frames(path, width, height, every=1) -> np.ndarray:
    """Grey frames (n, height, width), scaled to the given size."""
    pick = f"select=not(mod(n\\,{every}))," if every > 1 else ""
    done = subprocess.run([deliver.FFMPEG, "-v", "error", "-i", str(path), "-vf",
                           f"{pick}scale={width}:{height},format=gray", "-fps_mode", "passthrough", "-f", "rawvideo",
                           "-"], capture_output=True, timeout=900)
    if done.returncode or not done.stdout:
        raise QaError(f"ffmpeg could not read {path}: {done.stderr[-300:]!r}")
    data = np.frombuffer(done.stdout, np.uint8)
    return data[: len(data) // (width * height) * (width * height)].reshape(-1, height, width)


def laplacian_variance(grey) -> float:
    g = grey.astype(np.float32)
    lap = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(lap.var())


def sharpness(path, samples=24) -> float:
    """The median sharpness of frames spread over the video, measured at 1280x720 so sizes compare."""
    frames = grey_frames(path, 1280, 720, every=1)
    picked = frames[:: max(1, len(frames) // samples)]
    return round(float(np.median([laplacian_variance(f) for f in picked])), 2)


def find_cuts(frames, floor=14.0, ratio=3.5) -> list:
    """Frame numbers (from 1) where the picture jumps. A flash that returns within a few frames is not a cut."""
    small = frames.astype(np.float32)
    change = np.abs(np.diff(small, axis=0)).mean(axis=(1, 2))
    cuts = []
    for i, value in enumerate(change):
        around = np.concatenate([change[max(0, i - 4): i], change[i + 1: i + 5]])
        if value < floor or not len(around) or value < ratio * (np.median(around) + 0.5):
            continue
        earlier, later = small[max(0, i - 5): i + 1], small[i + 1: i + 10]
        if len(later) > 1 and min(float(np.abs(a - b).mean()) for a in earlier for b in later) < value * 0.45:
            continue                                          # the picture from before comes back: a flash
        cuts.append(i + 2)
    return cuts


def picture_motion(first, second):
    """How the second picture is the first one moved: {"scale", "shift": (x, y) as shares of the width, "inliers"}, from
    matched corners. None when the corners do not agree: another view, or nothing to hold on to. Pictures of one size,
    grey or colour."""
    import cv2
    def corners(picture):
        grey = picture if picture.ndim == 2 else cv2.cvtColor(np.ascontiguousarray(picture), cv2.COLOR_RGB2GRAY)
        even = cv2.createCLAHE(2.0, (8, 8)).apply(np.ascontiguousarray(grey).astype(np.uint8))   # a flash is not a move
        return cv2.ORB_create(1500, fastThreshold=7).detectAndCompute(even, None)
    (ka, da), (kb, db) = corners(first), corners(second)
    if da is None or db is None or len(ka) < 20 or len(kb) < 20:
        return None
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(da, db)
    if len(pairs) < 20:
        return None
    start = np.float32([ka[p.queryIdx].pt for p in pairs])
    end = np.float32([kb[p.trainIdx].pt for p in pairs])
    matrix, kept = cv2.estimateAffinePartial2D(start, end, ransacReprojThreshold=2.0)
    if matrix is None or int(kept.sum()) < max(20, 0.12 * len(pairs)):
        return None
    height, width = first.shape[:2]
    centre = np.array([width / 2, height / 2, 1.0])
    shift = matrix @ centre - centre[:2]
    return {"scale": float(np.hypot(matrix[0, 0], matrix[0, 1])), "shift": (float(shift[0] / width), float(shift[1] / width)),
            "inliers": int(kept.sum())}


def same_view(first, second, scale=0.012, shift=0.01) -> bool:
    """True when the camera did not jump between two frames (a flash of light keeps the view)."""
    moved = picture_motion(first, second)
    return bool(moved) and abs(moved["scale"] - 1) < scale and float(np.hypot(*moved["shift"])) < shift


def loudness(path) -> dict:
    text = subprocess.run([deliver.FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                           "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True, timeout=600).stderr
    tail = text[text.rfind("Summary:"):]
    level = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
    peak = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", tail)
    return {"lufs": float(level.group(1)) if level else None,
            "true_peak_db": float(peak.group(1)) if peak and peak.group(1) != "-inf" else None}


def check(path, one_take=False, planned=None) -> dict:
    """`planned`: frame numbers where a cut is meant (from the take); any other jump is then a fault."""
    facts = info(path)
    tiny = grey_frames(path, 192, 108)
    cuts = find_cuts(tiny)
    sound = loudness(path) if facts["audio_hz"] else {"lufs": None, "true_peak_db": None}
    faults = []
    if facts["width"] < MIN_WIDTH or facts["height"] < MIN_HEIGHT:
        faults.append(f"{facts['width']}x{facts['height']} is below {MIN_WIDTH}x{MIN_HEIGHT}")
    if one_take and cuts:
        faults.append(f"a one-take video has jumps at frames {', '.join(str(c) for c in cuts[:12])}")
    if planned is not None:
        stray = [c for c in cuts if all(abs(c - p) > 2 for p in planned)]
        if stray:
            faults.append(f"jumps where no cut is planned: frames {', '.join(str(c) for c in stray[:12])}")
    if not facts["audio_hz"]:
        faults.append("no sound")
    else:
        if facts["layout"] == "mono":
            faults.append("the sound is mono")
        if sound["lufs"] is not None and not -19.0 <= sound["lufs"] <= -10.0:
            faults.append(f"loudness {sound['lufs']} LUFS is outside -19 to -10")
        if sound["true_peak_db"] is not None and sound["true_peak_db"] > -0.5:
            faults.append(f"true peak {sound['true_peak_db']} dB is above -0.5 (clipping risk)")
    return {"video": str(path), **facts, **sound, "frames": len(tiny), "cuts": cuts, "sharpness": sharpness(path),
            "faults": faults, "ok": not faults}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.qa_video")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("video")
    c.add_argument("--one-take", action="store_true", help="any cut is a fault")
    c.add_argument("--take", help="a take file: only its camera cuts may show as jumps")
    c.add_argument("--json", help="also write the report here")
    s = sub.add_parser("sharpness")
    s.add_argument("files", nargs="+")
    args = ap.parse_args(argv)
    try:
        if args.command == "sharpness":
            for name in args.files:
                print(f"{sharpness(name):10.2f}  {Path(name).name}")
            return 0
        planned = None
        if args.take:
            from . import take
            planned = take.cuts(take.load(args.take))
        report = check(args.video, args.one_take, planned)
        if args.json:
            saveguard.prepare_write(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0 if report["ok"] else 1
    except (QaError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
