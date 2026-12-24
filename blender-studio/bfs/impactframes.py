"""Impact frames: the 1-4 frame jolts anime puts on a hit, found and classified, then checked between reference and remake.

The clip is cut into drawings (a new drawing starts where the grey picture changes; held frames stay in one drawing), so
an anime on 3s and a render on 1s are treated the same. An impact is a short run of drawings (at most MAXRUN_S) that
breaks from the drawing BEFORE it and from the drawing AFTER it. Break on one side only is a cut, not an impact, and a
run that is longer than MAXRUN_S is a new shot that happens to be white or black.

Types:
  flash_white   near-white frame(s), brighter than both neighbours
  flash_bright  a bright pulse (+40 luma over both neighbours) that is not white: strobe / glow / swipe hits
  flash_dark    a dark dip (-45 luma and under 60 % of both neighbours) or near-black frame(s)
  invert        the frame is the negative of both neighbours (grey thumbnails anti-correlate)
  mono          colour drains to black and white while the contrast stays high (both neighbours are coloured)
  tint          the whole frame takes one strong hue that neither neighbour has

  python -m bfs.impactframes find <video or frames dir> [--out j]
  python -m bfs.impactframes eval <video> --labels impact_labels.json
  python -m bfs.impactframes compare <reference> <remake or frames dir> [--tol 2] [--out j]
  python -m bfs.impactframes bake <reference> <bake dir> [--tol 3] [--out j]
      the remake's screen-flash tracks (bake.json "screen" + scr<i>__alpha) against the reference impact frames
"""
import argparse
import json
from pathlib import Path

import numpy as np

from bfs.vidframes import Track

PARAMS = {"held": 0.35, "maxrun_s": 0.17, "white": 200.0, "dark": 30.0, "lumajump": 35.0, "pulse_up": 45.0, "pulse_down": 45.0, "flat_contrast": 20.0, "inv_corr": -0.30, "mono_sat": 28.0,
          "mono_nb_sat": 55.0, "mono_contrast": 40.0, "tint_hue": 0.45, "tint_jump": 0.22}


def segments(T, held):
    """Drawings as (first, last) native frame numbers."""
    starts = [0] + [i for i in range(1, T.n) if T.d[i] > held]
    return [(s, (starts[k + 1] - 1) if k + 1 < len(starts) else T.n - 1) for k, s in enumerate(starts)]


def seg_stats(T, segs):
    out = []
    for a, b in segs:
        m = (a + b) // 2
        t = T.g[m].astype(np.float32).ravel()
        out.append({"luma": float(T.luma[m]), "contrast": float(T.contrast[m]), "sat": float(T.sat[m]),
                    "hue": float(np.linalg.norm(T.hue[m])), "t": (t - t.mean()) / (t.std() + 1e-6)})
    return out


def corr(a, b):
    return float((a["t"] * b["t"]).mean())


def is_type(kind, cur, ref, p):
    """Does `cur` look like a `kind` impact frame against the neighbour `ref`?"""
    if kind == "flash_white":
        return cur["luma"] > p["white"] and cur["luma"] - ref["luma"] > p["lumajump"]
    if kind == "flash_bright":
        return cur["luma"] > 90 and cur["luma"] - ref["luma"] > 15
    if kind == "flash_dark":
        return ref["luma"] - cur["luma"] > 25 and (cur["luma"] < p["dark"] or cur["luma"] < 0.7 * ref["luma"])
    if kind == "flat":
        return cur["contrast"] < p["flat_contrast"] and cur["contrast"] < 0.55 * ref["contrast"] and ref["contrast"] > 25
    if kind == "invert":
        return corr(cur, ref) < p["inv_corr"] and cur["contrast"] > 25 and ref["contrast"] > 15
    if kind == "mono":
        return cur["sat"] < p["mono_sat"] and ref["sat"] > p["mono_nb_sat"] and cur["contrast"] > p["mono_contrast"]
    if kind == "tint":
        return cur["hue"] > p["tint_hue"] and cur["hue"] - ref["hue"] > p["tint_jump"]
    return False


KINDS = ("flash_white", "invert", "mono", "tint", "flash_bright", "flash_dark", "flat")


def pair_ok(kind, run, pre, post, p):
    """Extra test for the kinds that must stand out from the AVERAGE of both neighbours, not just from each."""
    luma = float(np.mean([r["luma"] for r in run]))
    if kind == "flash_bright":
        return luma - (pre["luma"] + post["luma"]) / 2 > p["pulse_up"]
    if kind == "flash_dark":
        return (pre["luma"] + post["luma"]) / 2 - luma > p["pulse_down"]
    return True


def find(T, **kw):
    """Impact events: {kind, first, last} in 24 fps frame numbers, plus native first/last and the segment luma."""
    p = {**PARAMS, **kw}
    segs = segments(T, p["held"])
    S = seg_stats(T, segs)
    maxrun = max(1, int(round(p["maxrun_s"] * T.fps)))
    events, taken = [], set()
    for kind in KINDS:
        k = 1
        while k < len(segs) - 1:
            if k in taken or not is_type(kind, S[k], S[k - 1], p):
                k += 1
                continue
            m = k
            while m + 1 < len(segs) - 1 and is_type(kind, S[m + 1], S[k - 1], p) and segs[m + 1][1] - segs[k][0] + 1 <= maxrun:
                m += 1
            if (all(is_type(kind, S[j], S[m + 1], p) for j in range(k, m + 1)) and segs[m][1] - segs[k][0] + 1 <= maxrun
                    and not is_type(kind, S[m + 1], S[k - 1], p) and pair_ok(kind, S[k:m + 1], S[k - 1], S[m + 1], p)):
                a, b = segs[k][0], segs[m][1]
                events.append({"kind": kind, "first": T.f24(a), "last": max(T.f24(a), T.f24(b + 1) - 1), "native": [a, b],
                               "luma": round(S[k]["luma"], 1)})
                taken.update(range(k, m + 1))
            k = m + 1
    return sorted(events, key=lambda e: e["first"])


FAMILY = {"flash_white": "bright", "flash_bright": "bright", "flash_dark": "dark", "flat": "dark"}


def same_kind(a, b):
    """White and bright pulses are one family (a render and an anime differ in how far a flash blows out); dark dips and flat fills another."""
    return a == b or FAMILY.get(a, a) == FAMILY.get(b, b)


def compare(ref, rem, tol=2):
    out, used = [], set()
    for e in ref:
        cand = [(abs(r["first"] - e["first"]), j, r) for j, r in enumerate(rem) if abs(r["first"] - e["first"]) <= tol and j not in used]
        same = [c for c in cand if same_kind(c[2]["kind"], e["kind"])]
        if same:
            _, j, r = min(same, key=lambda c: c[0])
            used.add(j)
            out.append({**e, "status": "matched", "offset": r["first"] - e["first"]})
        elif cand:
            _, j, r = min(cand, key=lambda c: c[0])
            used.add(j)
            out.append({**e, "status": "wrong_type", "remake_kind": r["kind"], "offset": r["first"] - e["first"]})
        else:
            out.append({**e, "status": "missing"})
    return out, [r for j, r in enumerate(rem) if j not in used]


def bake_events(bake_dir):
    """Screen-flash tracks of a bake as impact events: onset where alpha rises over 0.3, last where it falls back under."""
    meta = json.loads(Path(Path(bake_dir) / "bake.json").read_text(encoding="utf-8"))
    z = np.load(Path(bake_dir) / "bake.npz")
    ev = []
    for i, s in enumerate(meta["screen"]):
        key = f"scr{i}__alpha"
        if key not in z.files or s["kind"] != "flash":
            continue
        a = z[key] > 0.3
        col = s["color"]
        lum = 0.2126 * col[0] + 0.7152 * col[1] + 0.0722 * col[2]
        kind = "flash_white" if lum > 0.75 else ("flash_dark" if lum < 0.12 else "tint")
        f = 0
        while f < len(a):
            if a[f]:
                g = f
                while g + 1 < len(a) and a[g + 1]:
                    g += 1
                ev.append({"kind": kind, "first": f, "last": g, "scr": i, "color": col})
                f = g + 1
            else:
                f += 1
    return sorted(ev, key=lambda e: e["first"])


def evaluate(events, labels, tol=4):
    """Score events (native first frames) on the hand labels (impact_labels.json): Y found / missed, N hit, kind ignored.
    precision counts every event; labelled-spot stats are exact, the sample is described in the file."""
    items = labels["items"] if isinstance(labels, dict) else labels
    firsts = [e["native"][0] for e in events]
    near = lambda x: any(abs(f - x) <= tol for f in firsts)
    y = [it for it in items if it["label"] == "Y"]
    n = [it for it in items if it["label"] == "N"]
    tp = sum(1 for it in y if near(it["a"]))
    fp = sum(1 for it in n if near(it["a"]))
    return {"tp": tp, "fn": len(y) - tp, "fp": fp, "tn": len(n) - fp, "precision": tp / max(1, tp + fp), "recall": tp / max(1, len(y)),
            "n_events": len(events)}


def score(pred, truth, tol=1):
    """Precision/recall of impact event frames (kind ignored) against a hand-checked truth list of frames."""
    used, tp = set(), 0
    for t in truth:
        c = [j for j, e in enumerate(pred) if abs(e["first"] - t) <= tol and j not in used]
        if c:
            used.add(min(c, key=lambda j: abs(pred[j]["first"] - t)))
            tp += 1
    fp = len(pred) - len(used)
    return {"tp": tp, "fp": fp, "fn": len(truth) - tp, "precision": tp / max(1, tp + fp), "recall": tp / max(1, len(truth))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("find")
    p.add_argument("src")
    p.add_argument("--out")
    p = sub.add_parser("eval")
    p.add_argument("src")
    p.add_argument("--labels", required=True)
    p = sub.add_parser("compare")
    p.add_argument("ref")
    p.add_argument("rem")
    p.add_argument("--tol", type=int, default=2)
    p.add_argument("--out")
    p = sub.add_parser("bake")
    p.add_argument("ref")
    p.add_argument("bake")
    p.add_argument("--tol", type=int, default=3)
    p.add_argument("--out")
    a = ap.parse_args(argv)
    if a.mode == "eval":
        r = evaluate(find(Track(a.src)), json.loads(Path(a.labels).read_text(encoding="utf-8")))
        print("[impact eval]", json.dumps(r))
        return r
    if a.mode == "find":
        ev = find(Track(a.src))
        for e in ev:
            print(f"[impact] f{e['first']}-{e['last']} {e['kind']} (luma {e['luma']})")
        print(f"[impact] {len(ev)} impact frames")
        res = ev
    else:
        R = find(Track(a.ref))
        M = find(Track(a.rem)) if a.mode == "compare" else bake_events(a.bake)
        res, extras = compare(R, M, a.tol)
        n = {k: sum(1 for x in res if x["status"] == k) for k in ("matched", "wrong_type", "missing")}
        print(f"[impact] reference {len(R)}, remake {len(M)}: matched {n['matched']}, wrong type {n['wrong_type']}, "
              f"missing {n['missing']}, extra {len(extras)}")
        for x in res:
            if x["status"] != "matched":
                print(f"  f{x['first']} {x['kind']}: {x['status']}" + (f" (remake {x.get('remake_kind')} at {x['offset']:+d})" if x["status"] == "wrong_type" else ""))
        for x in extras:
            print(f"  extra in remake: f{x['first']} {x['kind']}")
        res = {"reference": res, "extras": extras}
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1, default=float), encoding="utf-8")
    return res


if __name__ == "__main__":
    main()
