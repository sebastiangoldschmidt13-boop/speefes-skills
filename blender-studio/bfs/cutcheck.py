"""Cut timing: where the reference cuts against where the remake cuts, frame by frame.

Cuts are found on the NATIVE frames of the clip (60 fps for the WVM reference): a cut is a change of drawing whose grey
difference is far above the local level of the OTHER drawing changes (held frames, exact repeats, are left out of that
level, so an anime on 3s does not collapse the threshold to a fixed floor) and whose colour histogram also jumps. A flash
or strobe, a pair of jumps after which the picture is back to what it was, is not a cut. The cut frame is then mapped to the
24 fps timeline with the shared rule (vidframes.f24_of: nearest 24 fps frame, half up, the one the bake used).

  (thr defaults to 0.6 for a clip over 30 fps, 0.4 for a smooth 24 fps render; --thr overrides)
  python -m bfs.cutcheck <reference> (--bake bake/vNNN | --remake <video or frames dir>) [--tol 2] [--out j]
      matched cuts with their offset (remake minus reference), reference cuts the remake misses, remake cuts the
      reference does not have, and the global offset (median) apart from the per-cut residuals.
  python -m bfs.cutcheck list <video>            the cuts as native + 24 fps frame numbers
  python -m bfs.cutcheck eval <video> --labels cut_labels.json [--k 4 ...]   precision/recall on the hand labels
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from bfs.vidframes import Track

PARAMS = {"thr": None, "held": 0.35, "flash_back": 0.50, "flash_gap_s": 0.30, "min_gap_s": 0.12}


def cut_scores(T, held=0.35):
    """0..1 cut score per native frame: how much of the picture is a different picture than the previous frame.
    The mean of three structure measures that a fast pose change inside one shot does not push high together:
    the MEDIAN pixel change (the unchanged background keeps it low), the share of pixels that changed by more than
    40 grey levels, and one minus the correlation of the edge maps (a new shot has other edges). Held frames score 0."""
    g = T.g.astype(np.float32)
    s = np.zeros(T.n, np.float32)
    idx = [i for i in range(1, T.n) if T.d[i] > held]
    for i in idx:
        a, b = g[i - 1], g[i]
        df = np.abs(b - a)
        ba, bb = cv2.GaussianBlur(a, (0, 0), 3), cv2.GaussianBlur(b, (0, 0), 3)
        ea = np.hypot(cv2.Sobel(ba, cv2.CV_32F, 1, 0), cv2.Sobel(ba, cv2.CV_32F, 0, 1))
        eb = np.hypot(cv2.Sobel(bb, cv2.CV_32F, 1, 0), cv2.Sobel(bb, cv2.CV_32F, 0, 1))
        if ea.std() < 1e-3 or eb.std() < 1e-3:
            e = 1.0 if (ea.std() < 1e-3) != (eb.std() < 1e-3) else 0.0      # one side flat (white/black frame): a change
        else:
            e = float(np.clip(1 - np.corrcoef(ea.ravel(), eb.ravel())[0, 1], 0, 1))
        s[i] = (min(1.0, float(np.median(df)) / 60) + float((df > 40).mean()) + e) / 3
    return s


def detect_native(T, **kw):
    """Cuts as native frame numbers (the first frame of the new shot)."""
    p = {**PARAMS, **kw}
    if p["thr"] is None:                 # 0.6 on a 60 fps anime on 3s; 0.4 on a smooth 24 fps render (both tuned on hand/bake truth)
        p["thr"] = 0.60 if T.fps > 30 else 0.40
    sc = cut_scores(T, p["held"])
    cand = [(int(i), float(sc[i])) for i in np.nonzero(sc >= p["thr"])[0]]
    gap = max(2, int(round(p["flash_gap_s"] * T.fps)))
    gf = T.g.astype(np.float32)
    keep = []
    returned = set()                    # frames where a transient handed the picture back: that jump is not a cut either
    for c, s in cand:
        if c in returned:
            continue
        # a flash / strobe / insert: within gap frames the picture comes back to what it was before this jump
        jump = float(np.abs(gf[c] - gf[c - 1]).mean())
        back_at = None
        for j in range(c + 1, min(T.n, c + gap + 1)):
            bk = float(np.abs(gf[j] - gf[c - 1]).mean())
            if bk < p["flash_back"] * jump or bk < 4.0:
                back_at = j
                break
        if back_at is not None:
            returned.update(range(back_at - 1, back_at + 2))
            continue
        if keep and c - keep[-1][0] < int(p["min_gap_s"] * T.fps):
            if s > keep[-1][1]:
                keep[-1] = (c, s)
        else:
            keep.append((c, s))
    return [c for c, _ in keep]


def detect(T, **kw):
    """Cuts as 24 fps frame numbers."""
    return sorted({T.f24(c) for c in detect_native(T, **kw)})


def match(ref, rem, tol=2):
    used, out = set(), []
    for c in ref:
        cand = [(abs(r - c), r) for r in rem if abs(r - c) <= tol and r not in used]
        if cand:
            r = min(cand)[1]
            used.add(r)
            out.append({"ref": c, "remake": r, "offset": r - c})
        else:
            out.append({"ref": c, "remake": None})
    return out, [r for r in rem if r not in used]


def bake_cuts(bake, f1=None):
    meta = json.loads(Path(Path(bake) / "bake.json").read_text(encoding="utf-8"))
    return [s["f0"] for s in meta["shots"] if s["f0"] > 0 and (f1 is None or s["f0"] < f1)]


def score(pred, truth, tol=1):
    """Precision/recall of cut frames against a hand-checked truth list."""
    tp = 0
    used = set()
    for t in truth:
        c = [p for p in pred if abs(p - t) <= tol and p not in used]
        if c:
            used.add(min(c, key=lambda p: abs(p - t)))
            tp += 1
    fp = len(pred) - len(used)
    return {"tp": tp, "fp": fp, "fn": len(truth) - tp, "precision": tp / max(1, tp + fp), "recall": tp / max(1, len(truth))}


def evaluate(pred_native, labels, tol=3):
    """Score native-frame cut predictions on the hand labels (cut_labels.json): Y found / missed, N hit (false cut),
    ? ignored. precision is over labelled spots only, so it is optimistic for cuts nobody labelled."""
    items = labels["items"] if isinstance(labels, dict) else labels
    P = np.array(sorted(pred_native))

    def near(x):
        return len(P) > 0 and bool(np.min(np.abs(P - x)) <= tol)
    y = [it for it in items if it["label"] == "Y"]
    n = [it for it in items if it["label"] == "N"]
    tp = sum(1 for it in y if near(it["truth_native"]))
    fp = sum(1 for it in n if near(it["native"]))
    return {"tp": tp, "fn": len(y) - tp, "fp": fp, "tn": len(n) - fp, "precision": tp / max(1, tp + fp), "recall": tp / max(1, len(y)),
            "f1": 2 * tp / max(1, 2 * tp + fp + len(y) - tp), "n_pred": int(len(P))}


def main(argv=None):
    argv = list(argv if argv is not None else __import__("sys").argv[1:])
    if argv and argv[0] == "list":
        T = Track(argv[1])
        for c in detect_native(T):
            print(f"native {c} -> f24 {T.f24(c)}  ({T.sec(c):.3f}s)")
        return None
    if argv and argv[0] == "eval":
        ep = argparse.ArgumentParser()
        ep.add_argument("cmd")
        ep.add_argument("ref")
        ep.add_argument("--labels", required=True)
        for k, v in PARAMS.items():
            ep.add_argument("--" + k, type=float, default=v)
        e = ep.parse_args(argv)
        T = Track(e.ref)
        labels = json.loads(Path(e.labels).read_text(encoding="utf-8"))
        r = evaluate(detect_native(T, **{k: getattr(e, k) for k in PARAMS}), labels)
        print("[cutcheck eval]", json.dumps(r))
        return r
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("ref")
    ap.add_argument("--bake")
    ap.add_argument("--remake")
    ap.add_argument("--tol", type=int, default=2)
    ap.add_argument("--thr", type=float, default=None)
    ap.add_argument("--f1", type=int, help="only cuts before this 24 fps frame")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    T = Track(a.ref)
    rc = [c for c in detect(T, thr=a.thr) if a.f1 is None or c < a.f1]
    if a.bake:
        mc = bake_cuts(a.bake, a.f1)
    else:
        R = Track(a.remake)
        mc = [c for c in detect(R, thr=a.thr) if a.f1 is None or c < a.f1]
    res, extra = match(rc, mc, a.tol)
    hit = [x for x in res if x["remake"] is not None]
    offs = [x["offset"] for x in hit]
    med = float(np.median(offs)) if offs else 0.0
    print(f"[cutcheck] reference {len(rc)} cuts, remake {len(mc)}: matched {len(hit)} (median offset {med:+.1f}, "
          f"exact {sum(1 for o in offs if o == 0)}), missed {len(res) - len(hit)}, extra {len(extra)}")
    for x in res:
        if x["remake"] is None:
            print(f"  missed reference cut at f{x['ref']}")
        elif x["offset"]:
            print(f"  f{x['ref']}: remake cuts {x['offset']:+d}")
    for e in extra:
        print(f"  extra remake cut at f{e}")
    if a.out:
        Path(a.out).write_text(json.dumps({"matched": res, "extra": extra, "median_offset": med}, indent=1), encoding="utf-8")
    return res, extra


if __name__ == "__main__":
    main()
