"""Scene planning from a reference: a shot list and a storyboard skeleton made of cuts, impact frames, motion energy, audio onsets
and the dominant colour per shot.

  python -m bfs.cutscene board <video|frames dir> --out <dir> [--no-audio] [--faces] [--per-sheet 24]
      <dir>/shots.json       per shot: start/end (24 fps), duration, type guess, dominant colour, motion energy, figure size,
                             impact/flash frames and the strongest sound onsets inside it
      <dir>/board_NN.jpg     contact sheets, one thumbnail per shot with its number, frames, type and colour

Type guesses are cheap heuristics, not a classifier (see TYPES): about 42 % right against 48 hand-labelled WVM shots. The
reliable ones are impact_insert / transition / speedline_abstract (duration, impact frames, flat colour, motion); the
close-up / wide split rests on the largest dark blob (the fighters are darkest in the WVM clip; room shadows fool it) and a long
low-motion shot, optionally helped by a face cascade (--faces; Haar is poor on anime, so it only ever adds a close-up).
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from bfs import cutcheck, impactframes
from bfs.vidframes import Track, f24_of, native, read_rgb

SCHEMA = "bs.cutscene.v1"
TYPES = ("establishing_wide", "close_up", "impact_insert", "speedline_abstract", "transition", "action")
PARAMS = {"transition_s": 0.17, "insert_s": 0.45, "wide_min_s": 1.0, "wide_energy": 1.3, "close_fig": 0.55, "flat_frac": 0.50, "abstract_energy": 4.5}


def colour_name(bgr):
    b, g, r = [float(v) / 255 for v in bgr]
    mx, mn = max(r, g, b), min(r, g, b)
    if mx - mn < 0.08:
        return "white" if mx > 0.85 else ("black" if mx < 0.15 else "grey")
    if mx == r:
        h = (60 * ((g - b) / (mx - mn)) + 360) % 360
    elif mx == g:
        h = 60 * ((b - r) / (mx - mn)) + 120
    else:
        h = 60 * ((r - g) / (mx - mn)) + 240
    for lim, name in [(15, "red"), (45, "orange"), (70, "yellow"), (160, "green"), (200, "cyan"), (255, "blue"), (290, "purple"), (335, "pink"), (360, "red")]:
        if h < lim:
            return name
    return "red"


def dominant_colour(T, a, b):
    """Largest of 3 k-means clusters over the small colour frames of native range [a, b)."""
    idx = np.unique(np.linspace(a, max(a, b - 1), num=min(8, max(1, b - a))).astype(int))
    px = np.concatenate([T.col[i].reshape(-1, 3) for i in idx]).astype(np.float32)
    k = 3 if len(px) >= 3 else 1
    _, lab, cen = cv2.kmeans(px, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 12, 1.0), 2, cv2.KMEANS_PP_CENTERS)
    top = int(np.bincount(lab.ravel()).argmax())
    c = cen[top]
    return {"name": colour_name(c), "hex": "#%02x%02x%02x" % (int(c[2]), int(c[1]), int(c[0])), "share": round(float(np.mean(lab.ravel() == top)), 2)}


def motion_energy(T, a, b):
    """Mean Farneback flow magnitude between grey frames about 1/20 s apart, as a percentage of the frame diagonal."""
    step = max(1, int(round(T.fps / 20)))
    idx = list(range(a, max(a + 1, b - step), step))
    if len(idx) > 14:
        idx = [idx[int(i)] for i in np.linspace(0, len(idx) - 1, 14)]
    mags = []
    for i in idx:
        j = min(T.n - 1, i + step)
        if j == i:
            continue
        fl = cv2.calcOpticalFlowFarneback(T.g[i], T.g[j], None, 0.5, 2, 9, 2, 5, 1.1, 0)
        mags.append(float(np.hypot(fl[..., 0], fl[..., 1]).mean()))
    return round(100 * float(np.mean(mags)) / np.hypot(T.g.shape[2], T.g.shape[1]), 2) if mags else 0.0


def figure_fraction(T, a, b):
    """Area share of the largest dark blob (Otsu on the blurred middle frame) - the fighter's size on screen."""
    g = cv2.GaussianBlur(T.g[(a + b) // 2], (0, 0), 1.0)
    t, _ = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = (g < t).astype(np.uint8)
    if mask.mean() > 0.8:                    # the dark class is the whole picture: nothing stands out
        return 0.0, float(np.mean(np.abs(g.astype(np.float32) - np.median(g)) <= 12))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    big = float(stats[1:, cv2.CC_STAT_AREA].max()) / mask.size if n > 1 else 0.0
    flat = float(np.mean(np.abs(g.astype(np.float32) - np.median(g)) <= 12))
    return big, flat


def has_face(img, cascade):
    if cascade is None or img is None:
        return False
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return len(cascade.detectMultiScale(g, 1.1, 4, minSize=(max(24, g.shape[1] // 12),) * 2)) > 0


def guess_type(dur_s, fig, flat, energy, impacts, p, face=False):
    if impacts and dur_s <= p["insert_s"]:
        return "impact_insert"
    if dur_s <= p["transition_s"]:
        return "transition"
    if (flat >= p["flat_frac"] and fig < 0.05) or energy >= p["abstract_energy"]:
        return "speedline_abstract"
    if face or fig >= p["close_fig"]:
        return "close_up"
    if dur_s >= p["wide_min_s"] and energy < p["wide_energy"]:
        return "establishing_wide"
    return "action"


def plan(T, onsets=None, faces=False, **kw):
    p = {**PARAMS, **kw}
    cuts = cutcheck.detect(T)
    bounds = [0] + [c for c in cuts if 0 < c < T.n24] + [T.n24]
    imp = impactframes.find(T)
    casc = None
    if faces:
        path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml" if hasattr(cv2, "data") else None
        if path is not None and path.exists():
            casc = cv2.CascadeClassifier(str(path))
    shots = []
    for n, (f0, f1) in enumerate(zip(bounds, bounds[1:]), 1):
        a, b = T.idx(f0), (T.idx(f1) if f1 < T.n24 else T.n)
        b = max(b, a + 1)
        dur_s = (f1 - f0) / 24
        ev = [e for e in imp if f0 <= e["first"] < f1]
        fig, flat = figure_fraction(T, a, b)
        energy = motion_energy(T, a, b)
        face = False
        if casc is not None and fig < p["close_fig"]:
            mid = read_rgb(T.src, [(f0 + f1) // 2], (320, 180))[(f0 + f1) // 2]
            face = has_face(mid, casc)
        sounds = []
        if onsets:
            sounds = sorted([o for o in onsets if f0 <= o["frame24"] < f1 and not o["in_bed"]], key=lambda o: -o["strength"])[:3]
        shots.append({"n": n, "f0": f0, "f1": f1, "dur_f": f1 - f0, "dur_s": round(dur_s, 3),
                      "type": guess_type(dur_s, fig, flat, energy, ev, p, face),
                      "colour": dominant_colour(T, a, b), "luma": round(float(T.luma[a:b].mean()), 1), "energy": energy,
                      "figure": round(fig, 3), "flat": round(flat, 2), "face": face,
                      "impact_frames": [{"frame": e["first"], "kind": e["kind"]} for e in ev],
                      "sounds": [{"frame": round(o["frame24"], 1), "kind": o["kind"], "strength": o["strength"]} for o in sounds]})
    return {"schema": SCHEMA, "clip": str(T.src), "fps": 24, "frames": T.n24, "n_shots": len(shots), "shots": shots,
            "type_counts": {t: sum(1 for s in shots if s["type"] == t) for t in TYPES}}


def sheets(res, src, out, per=24, cols=6, size=(200, 112)):
    out = Path(out)
    shots = res["shots"]
    mids = {s["n"]: (s["f0"] + max(s["f0"] + 1, s["f1"])) // 2 for s in shots}
    ims = read_rgb(src, sorted(set(mids.values())), size)
    pages = []
    for pi in range(0, len(shots), per):
        tiles = []
        for s in shots[pi:pi + per]:
            im = ims.get(mids[s["n"]])
            im = np.zeros((size[1], size[0], 3), np.uint8) if im is None else im.copy()
            cv2.rectangle(im, (0, 0), (size[0] - 1, 15), (0, 0, 0), -1)
            cv2.putText(im, f"#{s['n']} f{s['f0']}-{s['f1']}", (3, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
            hexc = s["colour"]["hex"].lstrip("#")
            bgr = (int(hexc[4:6], 16), int(hexc[2:4], 16), int(hexc[0:2], 16))
            cv2.rectangle(im, (0, size[1] - 14), (size[0] - 1, size[1] - 1), (0, 0, 0), -1)
            cv2.rectangle(im, (2, size[1] - 12), (14, size[1] - 3), bgr, -1)
            cv2.putText(im, f"{s['type'][:14]} e{s['energy']:.1f}", (18, size[1] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (255, 255, 255), 1)
            if s["impact_frames"]:
                cv2.circle(im, (size[0] - 8, 24), 5, (0, 255, 255), -1)
            tiles.append(im)
        while len(tiles) % cols:
            tiles.append(np.zeros_like(tiles[0]))
        grid = np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)])
        p = out / f"board_{pi // per + 1:02d}.jpg"
        cv2.imwrite(str(p), grid, [cv2.IMWRITE_JPEG_QUALITY, 85])
        pages.append(str(p))
    return pages


def board(src, out, audio=True, faces=False, per=24):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    T = Track(src)
    onsets = None
    if audio and not Path(src).is_dir():
        try:
            from bfs import sfxsync
            onsets = sfxsync.analyse(src)["onsets"]
        except SystemExit:
            onsets = None
    res = plan(T, onsets, faces)
    res["pages"] = sheets(res, src, out, per)
    (out / "shots.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("board")
    p.add_argument("src")
    p.add_argument("--out", required=True)
    p.add_argument("--no-audio", action="store_true")
    p.add_argument("--faces", action="store_true")
    p.add_argument("--per-sheet", type=int, default=24)
    a = ap.parse_args(argv)
    r = board(a.src, a.out, not a.no_audio, a.faces, a.per_sheet)
    print(f"[cutscene] {r['n_shots']} shots in {r['frames']} frames: {r['type_counts']} -> {a.out} ({len(r['pages'])} sheets)")
    return r


if __name__ == "__main__":
    main()
