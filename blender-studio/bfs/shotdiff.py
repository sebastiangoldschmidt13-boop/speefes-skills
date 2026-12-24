"""Which shots differ most from the reference: every segment of the film ranked, with the reason in plain words.

    python -m bfs.shotdiff --reference <video> --segments <segments.json> [--film <our film.mp4>] [--step 2] [--shots 14,15] [--top 12]

For each segment of the film the reference frames and our rendered frames (the same film frame numbers) are read small
and compared on six things: where the light and dark masses sit (layout), how bright it is, how coloured it is, whether
the motion follows the same rise and fall (motion curve), whether there is about as much motion (motion amount) and
whether the motion happens in the same place (subject). A frame that is not rendered is counted, never filled in.

Without --film our frames are the rendered take frames: BEFORE the grade and the edit effects (scanlines, flashes,
fades). That is the view of the takes. With --film they come from the finished film file, which is what the owner watches.

The score runs from 0 (alike) to 1 (far apart): half the weighted average of the gaps, half the single worst gap.
Read the reasons and look at the sheet (`bfs.sidebyside`, the command is printed); do not trust the number alone.
The result is also written to projects\\_logs\\shotdiff\\.

Calibration (2026-12-01, the reference itself shifted in time, 33 segments, step 2): one frame off scores a median of
about 0.35, three frames off about 0.66, six frames off about 0.78. So "close" is below 0.40 (within about a frame) and
"far" from 0.70 (three frames or more, or a different picture). Not measured on our own renders yet.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

from . import paths, sidebyside, take as takes

SCHEMA = "bs.shotdiff.v1"
SIZE = (96, 54)
STEP = 2
BLOCKS = (16, 9)
MOVE_FLOOR = 0.004          # mean change between two frames below this counts as standing still
CLOSE, FAR = 0.40, 0.70     # score bands: close, differs, far (see the calibration in the doc string)

# metric: (tolerance where the gap counts fully, weight, what it means when large)
METRICS = {
    "layout": (0.12, 0.30, "the light and dark areas sit in other places"),
    "brightness": (0.08, 0.15, "the shot is brighter or darker than the reference"),
    "colour": (0.06, 0.10, "the colours are tinted differently"),
    "motion_curve": (0.60, 0.15, "the movement does not rise and fall at the same moments"),
    "motion_amount": (1.00, 0.10, "there is a lot more or less movement than in the reference"),
    "subject": (0.25, 0.10, "the movement happens in another part of the picture"),
    "missing": (0.20, 0.10, "frames of this part are not rendered"),
}


class DiffError(ValueError):
    pass


def luma(frames) -> np.ndarray:
    """(N, H, W) brightness from 0 to 1 for a stack of rgb pictures (N, H, W, 3)."""
    f = np.asarray(frames, dtype=np.float32) / 255.0
    return f[..., 0] * 0.2126 + f[..., 1] * 0.7152 + f[..., 2] * 0.0722


def blocks(grey, grid=BLOCKS) -> np.ndarray:
    """(N, rows, cols): mean brightness of each block, the coarse layout of a picture."""
    n, h, w = grey.shape
    cols, rows = grid
    ys = np.linspace(0, h, rows + 1).astype(int)
    xs = np.linspace(0, w, cols + 1).astype(int)
    out = np.zeros((n, rows, cols), dtype=np.float32)
    for r in range(rows):
        for c in range(cols):
            cell = grey[:, ys[r]:max(ys[r + 1], ys[r] + 1), xs[c]:max(xs[c + 1], xs[c] + 1)]
            out[:, r, c] = cell.mean(axis=(1, 2))
    return out


def layout_gap(ref, ours) -> float:
    return float(np.abs(blocks(luma(ref)) - blocks(luma(ours))).mean())


def brightness_gap(ref, ours) -> float:
    return float(np.abs(luma(ref).mean(axis=(1, 2)) - luma(ours).mean(axis=(1, 2))).mean())


def colour_gap(ref, ours) -> float:
    """How different the tint is, with the brightness taken out."""
    def tint(frames):
        f = np.asarray(frames, dtype=np.float32) / 255.0
        mean = f.mean(axis=(1, 2))                       # (N, 3)
        return mean - mean.mean(axis=1, keepdims=True)
    return float(np.abs(tint(ref) - tint(ours)).mean())


def change_between(grey) -> np.ndarray:
    """(N-1, H, W) absolute change from each frame to the next."""
    return np.abs(np.diff(grey, axis=0))


def motion_curve(grey) -> np.ndarray:
    return change_between(grey).mean(axis=(1, 2)) if len(grey) > 1 else np.zeros(0, dtype=np.float32)


def smooth(curve, window=3) -> np.ndarray:
    """Moving average, so a pose held for two frames does not make the curve flicker."""
    curve = np.asarray(curve, dtype=np.float32)
    if len(curve) < window:
        return curve
    return np.convolve(curve, np.ones(window, dtype=np.float32) / window, mode="valid")


def motion_curve_gap(ref_curve, our_curve, lag=1, least=6):
    """1 - correlation of the two smoothed motion curves, the best of a shift of up to `lag` samples either way
    (timing within a couple of frames is a match); between 0 (same rhythm) and 2; None when too short or neither moves."""
    if min(len(ref_curve), len(our_curve)) < least:
        return None
    a, b = smooth(ref_curve), smooth(our_curve)
    ref_flat, our_flat = float(np.std(a)) < 1e-5, float(np.std(b)) < 1e-5
    if ref_flat and our_flat:
        return None
    if ref_flat or our_flat:
        return 1.0
    best = -1.0
    for k in range(-lag, lag + 1):
        x = a[max(0, k):len(a) + min(0, k)]
        y = b[max(0, -k):len(b) + min(0, -k)]
        n = min(len(x), len(y))
        if n < 4 or float(np.std(x[:n])) < 1e-5 or float(np.std(y[:n])) < 1e-5:
            continue
        best = max(best, float(np.corrcoef(x[:n], y[:n])[0, 1]))
    return float(1.0 - best)


def calm_mean(curve) -> float:
    """Mean movement with single spikes (a cut, a flash) held at four times the usual, so one cut does not decide it."""
    curve = np.asarray(curve, dtype=np.float32)
    return float(np.mean(np.minimum(curve, 4 * float(np.median(curve)) + MOVE_FLOOR)))


def motion_amount_gap(ref_curve, our_curve):
    """|log2| of how much more (or less) we move than the reference; None when nothing moves in either."""
    if len(ref_curve) == 0:
        return None
    a, b = calm_mean(ref_curve), calm_mean(our_curve)
    if a < MOVE_FLOOR / 4 and b < MOVE_FLOOR / 4:
        return None
    return float(min(4.0, abs(np.log2((b + MOVE_FLOOR / 4) / (a + MOVE_FLOOR / 4)))))


def centroids(grey) -> list:
    """For each step between frames: where the change is (x, y from 0 to 1), or None when it stands still."""
    out = []
    change = change_between(grey)
    h, w = grey.shape[1:]
    xs, ys = (np.arange(w) + 0.5) / w, (np.arange(h) + 0.5) / h
    for c in change:
        total = float(c.sum())
        if c.mean() < MOVE_FLOOR or total <= 0:
            out.append(None)
        else:
            out.append((float((c.sum(axis=0) * xs).sum() / total), float((c.sum(axis=1) * ys).sum() / total)))
    return out


def subject_gap(ref_grey, our_grey):
    """Mean distance (in picture widths) between where the reference changes and where we change."""
    pairs = [(a, b) for a, b in zip(centroids(ref_grey), centroids(our_grey)) if a is not None and b is not None]
    if not pairs:
        return None
    return float(np.mean([np.hypot(a[0] - b[0], a[1] - b[1]) for a, b in pairs]))


def measure(ref, ours) -> dict:
    """The gaps between two aligned stacks of rgb pictures (N, H, W, 3); a metric that cannot be told is None."""
    ref, ours = np.asarray(ref), np.asarray(ours)
    if ref.shape != ours.shape or ref.ndim != 4:
        raise DiffError(f"the stacks must be aligned (N,H,W,3): {ref.shape} vs {ours.shape}")
    if len(ref) == 0:
        return {name: None for name in METRICS if name != "missing"}
    rg, og = luma(ref), luma(ours)
    return {"layout": layout_gap(ref, ours), "brightness": brightness_gap(ref, ours), "colour": colour_gap(ref, ours),
            "motion_curve": motion_curve_gap(motion_curve(rg), motion_curve(og)),
            "motion_amount": motion_amount_gap(motion_curve(rg), motion_curve(og)),
            "subject": subject_gap(rg, og)}


def worst_frame(ref, ours, frames) -> int:
    """The film frame whose picture differs most from the reference (the first one to look at)."""
    gap = np.abs(luma(ref) - luma(ours)).mean(axis=(1, 2))
    return int(frames[int(np.argmax(gap))])


def score(gaps) -> tuple:
    """(0..1 score, [reasons worst first]) from {metric: gap or None, "missing": share}."""
    total = weight = worst = 0.0
    reasons = []
    for name, (tol, w, meaning) in METRICS.items():
        gap = gaps.get(name)
        if gap is None:
            continue
        share = min(1.0, gap / tol)
        total += w * share
        weight += w
        worst = max(worst, share)
        if share >= 0.75:
            reasons.append((share, name, meaning))
    reasons.sort(reverse=True)
    # half the weighted average, half the worst single gap: one clear difference must not be diluted by five that match
    return ((0.5 * total / weight + 0.5 * worst) if weight else 0.0), [{"metric": n, "text": m, "share": round(s, 2)} for s, n, m in reasons]


def verdict(value) -> str:
    return "close" if value < CLOSE else "differs" if value < FAR else "far"


def film_frames(segment, step) -> list:
    return list(range(segment["film_first"], segment["film_last"] + 1, step))


def cached_resolve():
    cache = {}

    def resolve(segment):
        key = segment["take"]
        if key not in cache:
            cache[key] = takes.names(takes.load(key))["frames"]
        return cache[key]
    return resolve


def load_ours(path, size):
    from PIL import Image
    with Image.open(path) as picture:
        return np.asarray(picture.convert("RGB").resize(size), dtype=np.uint8)


def rank_segment(index, segment, ref_by_frame, step, size, resolve, film_by_frame=None) -> dict:
    """film_by_frame: our pictures read from the finished film (grade and edit effects included) instead of the
    rendered take frames (which are before both)."""
    wanted = film_frames(segment, step)
    row = {"segment": index, "shots": segment.get("shots", []), "film_first": segment["film_first"],
           "film_last": segment["film_last"], "take": segment.get("take"), "frames": len(wanted)}
    if not segment.get("take") and film_by_frame is None:
        return {**row, "status": "no take", "score": None, "verdict": "not compared", "gaps": {}, "reasons": []}
    ref, ours, kept, missing = [], [], [], []
    for f in wanted:
        if f not in ref_by_frame:
            continue
        if film_by_frame is not None:
            picture = film_by_frame.get(f)
            if picture is None:
                missing.append(f)
                continue
            ours.append(np.frombuffer(picture, dtype=np.uint8).reshape(size[1], size[0], 3))
        else:
            _, own = sidebyside.place([segment], f)
            path = sidebyside.picture(segment, own, resolve)
            if path is None:
                missing.append(f)
                continue
            ours.append(load_ours(path, size))
        ref.append(np.frombuffer(ref_by_frame[f], dtype=np.uint8).reshape(size[1], size[0], 3))
        kept.append(f)
    share = len(missing) / max(1, len(missing) + len(kept))
    if not kept:
        return {**row, "status": "not rendered", "score": None, "verdict": "not rendered",
                "gaps": {"missing": share}, "missing": missing[:12], "reasons": [
                    {"metric": "missing", "text": METRICS["missing"][2], "share": 1.0}]}
    ref_stack, our_stack = np.stack(ref), np.stack(ours)
    gaps = measure(ref_stack, our_stack)
    gaps["missing"] = share
    value, reasons = score(gaps)
    return {**row, "status": "compared", "score": round(value, 3), "verdict": verdict(value), "compared": len(kept),
            "missing": missing[:12], "worst_frame": worst_frame(ref_stack, our_stack, kept),
            "gaps": {k: (None if v is None else round(v, 4)) for k, v in gaps.items()}, "reasons": reasons}


def ranked(rows) -> list:
    """Worst first: far apart, then not rendered, then the rest by score; shots with no take last."""
    def key(row):
        if row["score"] is None:
            return (1 if row["status"] == "not rendered" else 3, 0.0)
        return (0 if row["score"] >= FAR else 2, -row["score"])
    return sorted(rows, key=key)


def run(reference, segments, step=STEP, size=SIZE, shots=None, resolve=None, read_reference=None, film=None,
        read_film=None) -> dict:
    """film: a finished film file to compare instead of the rendered take frames (film frame N is video frame N)."""
    if step < 1:
        raise DiffError("step is 1 or more")
    chosen = [(i, s) for i, s in enumerate(segments) if not shots or set(shots) & set(s.get("shots", []))]
    if not chosen:
        raise DiffError("no segment holds those shots")
    frames = sorted({f for _, s in chosen for f in film_frames(s, step)})
    read = read_reference or sidebyside.reference_frames
    ref_by_frame = read(reference, frames, size)
    resolve = resolve or cached_resolve()
    film_by_frame = (read_film or sidebyside.reference_frames)(film, frames, size) if film else None
    rows = [rank_segment(i, s, ref_by_frame, step, size, resolve, film_by_frame) for i, s in chosen]
    return {"schema": SCHEMA, "reference": str(reference), "ours": str(film) if film else "rendered take frames (before grade and edit effects)",
            "step": step, "size": list(size), "rows": ranked(rows),
            "limits": {"tolerances": {k: v[0] for k, v in METRICS.items()}, "weights": {k: v[1] for k, v in METRICS.items()},
                       "bands": {"close_below": CLOSE, "far_from": FAR},
                       "note": "starting values, not tuned on the owner's film; look at the sheet before judging"}}


def sheet_command(row, segments_path) -> str:
    return (f"python -m bfs.sidebyside --reference <video> --segments {segments_path} --first {row['film_first']} "
            f"--last {row['film_last']} --out renders\\_checks\\<new>.jpg")


def table(result, top=12, segments_path="<segments.json>") -> str:
    lines = [f"{'#':>2} {'shots':<10} {'film frames':<12} {'score':>5}  {'verdict':<12} reasons"]
    for n, row in enumerate(result["rows"][:top], 1):
        shots = ",".join(str(s) for s in row["shots"])[:10]
        value = "  -  " if row["score"] is None else f"{row['score']:.2f}"
        why = "; ".join(r["text"] for r in row["reasons"][:2]) or ("no take" if row["status"] == "no take" else "")
        lines.append(f"{n:>2} {shots:<10} {row['film_first']}-{row['film_last']:<8} {value:>5}  {row['verdict']:<12} {why}")
    if result["rows"]:
        lines.append("")
        lines.append("look first: " + sheet_command(result["rows"][0], segments_path))
    return "\n".join(lines)


def save(result, stem) -> Path:
    folder = paths.repo_root() / "projects" / "_logs" / "shotdiff"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{stem}_{time.strftime('%H%M%S')}.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return out


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="python -m bfs.shotdiff")
    parser.add_argument("--reference", required=True)
    parser.add_argument("--segments", required=True)
    parser.add_argument("--film", default="", help="compare this finished film instead of the rendered take frames")
    parser.add_argument("--step", type=int, default=STEP)
    parser.add_argument("--width", type=int, default=SIZE[0])
    parser.add_argument("--shots", default="")
    parser.add_argument("--top", type=int, default=12)
    args = parser.parse_args(argv)
    try:
        data = json.loads(Path(args.segments).read_text(encoding="utf-8"))
        if data.get("schema") != sidebyside.SCHEMA:
            raise DiffError(f"{args.segments}: schema must be {sidebyside.SCHEMA}")
        shots = {int(x) for x in args.shots.split(",") if x.strip()}
        result = run(Path(args.reference), data["segments"], args.step, (args.width, args.width * 9 // 16), shots,
                     film=Path(args.film) if args.film else None)
        out = save(result, Path(args.segments).stem)
    except (DiffError, sidebyside.SideError, takes.TakeError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"ours: {result['ours']}")
    print(table(result, args.top, args.segments))
    print(f"\nwritten: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
