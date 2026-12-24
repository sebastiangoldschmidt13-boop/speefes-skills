"""Identify the style of a picture or film, and check ours against a reference or for consistency between shots.

    python -m bfs.style identify <picture|video|frames folder> [--from s --to s]
    python -m bfs.style compare --ours <...> --reference <...> [--ref-from s --ref-to s]
    python -m bfs.style shots --video <film> --cuts 1,85,155,...        each shot's style and the odd ones out

Features per picture: brightness, contrast, colour strength, warm or cool, black and white, haze (lifted, soft darks),
focus (how much of the picture is sharp: shallow or deep), grain, glow (soft light around bright spots) and the main
colours. They describe a look; they do not judge taste or whether something looks made by a person.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from . import review

PICTURE = (".png", ".jpg", ".jpeg", ".bmp")
TOLERANCE = {"brightness": 0.07, "contrast": 0.1, "colour": 0.12, "warmth": 0.07, "haze": 0.08, "focus": 0.15,
             "grain": 1.2, "glow": 0.06}
WORDS = {"brightness": ("darker", "brighter"), "contrast": ("flatter", "harder"), "colour": ("duller", "more saturated"),
         "warmth": ("cooler", "warmer"), "haze": ("clearer", "hazier"), "focus": ("softer or more blurred", "sharper all over"),
         "grain": ("cleaner", "grainier"), "glow": ("less glow", "more glow")}


class StyleError(ValueError):
    pass


def features(picture) -> dict:
    """The look of one RGB picture (uint8), each value 0..1 except grain (sigma in levels)."""
    import cv2
    small = cv2.resize(picture, (640, 360), interpolation=cv2.INTER_AREA)
    p = small.astype(np.float32) / 255.0
    luma = review.luma(small) / 255.0
    high, low = p.max(axis=2), p.min(axis=2)
    sat = np.where(high > 0.02, (high - low) / np.maximum(high, 1e-3), 0.0)
    dark = cv2.erode((low * 255).astype(np.uint8), np.ones((15, 15), np.uint8)).astype(np.float32) / 255.0
    lap = np.abs(cv2.Laplacian((luma * 255).astype(np.float32), cv2.CV_32F))
    tiles = [lap[y:y + 40, x:x + 40] for y in range(0, 360, 40) for x in range(0, 640, 40)]
    sharp = float(np.mean([np.percentile(t, 95) > 12.0 for t in tiles]))
    bright = (luma > 0.85).astype(np.float32)
    halo = cv2.GaussianBlur(bright, (0, 0), 9) * (1.0 - bright) * (luma > 0.25)
    return {"brightness": float(np.median(luma)), "contrast": float(np.percentile(luma, 97) - np.percentile(luma, 3)),
            "colour": float(np.median(sat)), "warmth": float(np.mean(p[..., 0] - p[..., 2])),
            "bw": float(np.mean(sat) < 0.06), "haze": float(np.percentile(dark, 40)), "focus": sharp,
            "grain": review.noise_sigma(small), "glow": float(np.minimum(1.0, halo.mean() * 12.0))}


def palette(picture, k=5) -> list:
    """The main colours as [r, g, b, share]."""
    import cv2
    pixels = cv2.resize(picture, (160, 90), interpolation=cv2.INTER_AREA).reshape(-1, 3).astype(np.float32)
    cv2.setRNGSeed(5)
    _, labels, centres = cv2.kmeans(pixels, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5), 3,
                                    cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.ravel(), minlength=k) / len(pixels)
    return [[int(v) for v in centres[i]] + [round(float(counts[i]), 3)] for i in np.argsort(-counts)]


def label(f) -> list:
    """Plain words for a look."""
    out = ["black and white" if f["bw"] > 0.5 else "colour"]
    out.append("night or very dim" if f["brightness"] < 0.18 else "dim" if f["brightness"] < 0.35
               else "bright" if f["brightness"] > 0.6 else "mid light")
    out.append("hard contrast" if f["contrast"] > 0.75 else "soft contrast" if f["contrast"] < 0.4 else "normal contrast")
    if f["bw"] <= 0.5:
        out.append("warm" if f["warmth"] > 0.05 else "cool" if f["warmth"] < -0.05 else "neutral")
        out.append("vivid" if f["colour"] > 0.55 else "muted" if f["colour"] < 0.25 else "normal colour")
    if f["haze"] > 0.18:
        out.append("hazy or foggy")
    out.append("shallow focus" if f["focus"] < 0.25 else "deep focus" if f["focus"] > 0.6 else "some blur")
    if f["grain"] > 2.0:
        out.append("grainy")
    if f["glow"] > 0.2:
        out.append("glowing lights")
    return out


def frames_of(path, start=0.0, end=None, samples=12):
    """Up to `samples` pictures spread over a picture, film or frames folder."""
    path = Path(path)
    if path.is_dir():
        files, _ = review.frame_files(path)
        picked = files[:: max(1, len(files) // samples)]
        return [review.read_picture(f) for f in picked]
    if path.suffix.lower() in PICTURE:
        return [review.read_picture(path)]
    from . import qa_video
    fps = qa_video.info(path)["fps"]
    first = int(round(start * fps))
    last = int(round(end * fps)) if end is not None else None
    chosen = [p.copy() for i, p in enumerate(review.decode(path, (960, 540))) if i >= first and (last is None or i < last)]
    if not chosen:
        raise StyleError(f"no frames of {path} between {start} and {end} s")
    return chosen[:: max(1, len(chosen) // samples)]


def identify(pictures) -> dict:
    rows = [features(p) for p in pictures]
    middle = {k: round(float(np.median([r[k] for r in rows])), 4) for k in rows[0]}
    return {"features": middle, "words": label(middle), "palette": palette(pictures[len(pictures) // 2])}


def differences(ours, reference) -> list:
    """Faults where our look differs from the reference's beyond the tolerance."""
    out = []
    if (ours["bw"] > 0.5) != (reference["bw"] > 0.5):
        out.append("one is black and white and the other is not")
    for key, tolerance in TOLERANCE.items():
        gap = ours[key] - reference[key]
        if abs(gap) > tolerance:
            out.append(f"{key}: ours is {WORDS[key][gap > 0]} ({ours[key]:.2f} against {reference[key]:.2f})")
    return out


def odd_shots(rows) -> list:
    """Shots whose brightness, colour or warmth is far from their neighbours on both sides, as (shot, key, text): a
    jarring change that may be a mistake (a planned flash or new place is fine: look)."""
    out = []
    for i in range(1, len(rows) - 1):
        for key in ("brightness", "warmth", "colour"):
            here, before, after = rows[i][key], rows[i - 1][key], rows[i + 1][key]
            jump = min(abs(here - before), abs(here - after))
            if jump > 3 * TOLERANCE[key] and abs(before - after) < TOLERANCE[key] * 2:
                out.append((i + 1, key, f"shot {i + 1}: {key} stands apart from the shots around it ({here:.2f} against "
                                        f"{before:.2f} and {after:.2f})"))
    return out


def unexplained(ours, reference=None):
    """Our odd shots, split into faults and those the reference does at the same shot too."""
    theirs = {(shot, key) for shot, key, _ in odd_shots(reference)} if reference else set()
    mine = odd_shots(ours)
    return ([text for shot, key, text in mine if (shot, key) not in theirs],
            [text for shot, key, text in mine if (shot, key) in theirs])


def shot_spans(starts, total) -> list:
    """(first, end) frame pairs from each shot's first frame (frames count from 1, end not included)."""
    if not starts or starts[0] < 1 or any(b <= a for a, b in zip(starts, starts[1:])) or starts[-1] > total:
        raise StyleError(f"--cuts are rising first frames inside 1-{total}")
    return list(zip(starts, list(starts[1:]) + [total + 1]))


def shot_rows(path, starts, fps=None, own_fps=None) -> list:
    """The look of every shot of a film. `starts` are frames at `fps`; a film at another rate is read at the same
    seconds. Only every third frame is kept, so a long film fits in memory."""
    import cv2
    from . import qa_video
    own_fps = own_fps or qa_video.info(path)["fps"]
    scale = own_fps / (fps or own_fps)
    kept, total = {}, 0
    wanted_starts = {int(round((a - 1) * scale)) for a in starts}
    for i, picture in enumerate(review.decode(path, (640, 360))):
        total = i + 1
        if i % 3 == 0 or i in wanted_starts:
            kept[i] = cv2.resize(picture, (640, 360))
    rows = []
    for a, b in shot_spans([int(round((s - 1) * scale)) + 1 for s in starts], total):
        inside = [kept[i] for i in sorted(kept) if a - 1 <= i < b - 1]
        if not inside:
            raise StyleError(f"{path}: no picture for the shot at frame {a}")
        rows.append(identify(inside[:: max(1, len(inside) // 5)])["features"])
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.style")
    sub = ap.add_subparsers(dest="command", required=True)
    i = sub.add_parser("identify")
    i.add_argument("path")
    i.add_argument("--from", dest="start", type=float, default=0.0)
    i.add_argument("--to", dest="end", type=float)
    c = sub.add_parser("compare")
    c.add_argument("--ours", required=True)
    c.add_argument("--reference", required=True)
    c.add_argument("--ref-from", type=float, default=0.0)
    c.add_argument("--ref-to", type=float)
    s = sub.add_parser("shots")
    s.add_argument("--video", required=True)
    s.add_argument("--cuts", required=True, help="first film frame of every shot, such as 1,85,155")
    s.add_argument("--reference", help="a shot the reference makes stand apart too is not a fault")
    args = ap.parse_args(argv)
    try:
        if args.command == "identify":
            print(json.dumps(identify(frames_of(args.path, args.start, args.end)), indent=1))
            return 0
        if args.command == "compare":
            ours = identify(frames_of(args.ours))
            ref = identify(frames_of(args.reference, args.ref_from, args.ref_to))
            faults = differences(ours["features"], ref["features"])
            print(json.dumps({"ours": ours, "reference": ref, "faults": faults}, indent=1))
            return 1 if faults else 0
        from . import qa_video
        fps = qa_video.info(args.video)["fps"]
        starts = [int(v) for v in args.cuts.split(",")]
        rows = shot_rows(args.video, starts, fps, fps)
        theirs = shot_rows(args.reference, starts, fps) if args.reference else None
        faults, shared = unexplained(rows, theirs)
        print(json.dumps({"fps": fps, "shots": [dict(first=a, words=label(r), **r) for a, r in zip(starts, rows)],
                          "faults": faults, "also_in_the_reference": shared}, indent=1))
        return 1 if faults else 0
    except (StyleError, review.ReviewError, OSError, ValueError, KeyError) as exc:
        print(f"style: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
