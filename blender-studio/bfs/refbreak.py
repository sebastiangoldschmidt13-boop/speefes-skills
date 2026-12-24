"""Reference breakdown: turn a reference fight clip into numbers a remake can be built and scored against.

    python -m bfs.refbreak analyse <clip.mp4> --out <dir>      cuts, drawing cadence, flashes, colour, motion per shot
    python -m bfs.refbreak sheets  <clip.mp4> --break <dir>/breakdown.json --out <dir>/sheets [--per-shot 8]
    python -m bfs.refbreak compare <ref_break.json> <remake_break.json> [--out score.json]

Works on any video. Every frame of the container is read (60 fps clips included), downscaled, so the cut list is
locked to reference frame numbers. Anime is usually drawn on 2s or 3s inside a 24 fps base; `cadence` reports the
median run of identical frames so the remake can pick its frame rate.

Schema written: bs.refbreak.v1. Pure numpy + ffmpeg (C:\\ai_engine\\tools).
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

FF = os.environ.get("BFS_FFMPEG_DIR", r"C:\ai_engine\tools")
SCHEMA = "bs.refbreak.v1"
GW, GH = 192, 108          # grey analysis size
CW, CH = 48, 27            # colour analysis size


def _ff(name):
    p = Path(FF) / (name + ".exe")
    return str(p) if p.exists() else name


def probe(path):
    out = subprocess.run([_ff("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    st = d["streams"][0]
    num, den = st["r_frame_rate"].split("/")
    return {"width": st["width"], "height": st["height"], "fps": float(num) / float(den),
            "duration": float(d["format"]["duration"])}


def read_frames(path, w, h, grey=True):
    pix = "gray" if grey else "rgb24"
    ch = 1 if grey else 3
    cmd = [_ff("ffmpeg"), "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h}:flags=area", "-f", "rawvideo",
           "-pix_fmt", pix, "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    n = len(raw) // (w * h * ch)
    a = np.frombuffer(raw[: n * w * h * ch], dtype=np.uint8)
    return a.reshape(n, h, w) if grey else a.reshape(n, h, w, 3)


def hue_name(rgb):
    r, g, b = [float(x) / 255 for x in rgb]
    mx, mn = max(r, g, b), min(r, g, b)
    if mx - mn < 0.08:
        return "white" if mx > 0.85 else ("black" if mx < 0.15 else "grey")
    if mx == r:
        h = (60 * ((g - b) / (mx - mn)) + 360) % 360
    elif mx == g:
        h = 60 * ((b - r) / (mx - mn)) + 120
    else:
        h = 60 * ((r - g) / (mx - mn)) + 240
    for lim, name in [(15, "red"), (45, "orange"), (70, "yellow"), (160, "green"), (200, "cyan"), (255, "blue"),
                      (290, "purple"), (335, "pink"), (360, "red")]:
        if h < lim:
            return name
    return "red"


def detect_cuts(grey, fps, thresh=None, min_len_s=0.15):
    """Cut = a frame whose difference to the previous is far above the local level and whose histogram changes."""
    g = grey.astype(np.float32)
    d = np.abs(g[1:] - g[:-1]).mean(axis=(1, 2))           # mean abs diff, length n-1
    hist = np.stack([np.histogram(f, bins=32, range=(0, 255))[0] for f in grey]).astype(np.float32)
    hist /= hist.sum(axis=1, keepdims=True)
    hd = 0.5 * np.abs(hist[1:] - hist[:-1]).sum(axis=1)     # 0..1
    # local background of the diff: median over +-1 s ignoring zeros (held drawings give exact zeros)
    win = int(fps)
    cuts = []
    min_gap = min_len_s * fps - 1e-6   # metric v4: seconds, not truncated frames (int() made it 0.125 s at 24 fps)
    for i in range(len(d)):
        lo, hi = max(0, i - win), min(len(d), i + win)
        loc = d[lo:hi]
        loc = loc[loc > 0.5]
        base = float(np.median(loc)) if len(loc) else 1.0
        score = d[i] / max(base, 1.0)
        t = thresh if thresh is not None else 4.0
        if (score > t and d[i] > 12 and hd[i] > 0.18) or (d[i] > 45 and hd[i] > 0.3):
            f = i + 1
            if not cuts or f - cuts[-1] >= min_gap:
                cuts.append(f)
    return cuts, d, hd


def cadence(d):
    """Median length of runs of identical frames (diff < 0.6) inside moving parts."""
    runs, run = [], 1
    for v in d:
        if v < 0.6:
            run += 1
        else:
            runs.append(run)
            run = 1
    runs = [r for r in runs if r < 12]
    return float(np.median(runs)) if runs else 1.0, runs


def analyse(clip, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    info = probe(clip)
    fps = info["fps"]
    grey = read_frames(clip, GW, GH, True)
    col = read_frames(clip, CW, CH, False)
    n = min(len(grey), len(col))
    grey, col = grey[:n], col[:n]
    cuts, d, hd = detect_cuts(grey, fps)
    cad, _ = cadence(d)
    luma = grey.reshape(n, -1).mean(axis=1)
    bounds = [0] + cuts + [n]
    shots = []
    import cv2
    for k in range(len(bounds) - 1):
        a, b = bounds[k], bounds[k + 1]
        seg = col[a:b].reshape(-1, 3).astype(np.float32)
        mean = seg.mean(axis=0)
        # 3x3 tone grid of the middle frame (for framing/tone comparisons)
        mid = col[(a + b) // 2].astype(np.float32)
        grid = [[float(mid[r * CH // 3:(r + 1) * CH // 3, c * CW // 3:(c + 1) * CW // 3].mean()) for c in range(3)]
                for r in range(3)]
        # motion: mean optical flow over the shot, on every frame with held frames counted (metric v3). Sampling every
        # 3rd frame (v2) locks onto the cadence of animation drawn on threes and reads only the drawing changes, which
        # made a 60 fps reference move about 2.5x faster than it does.
        fx, fy, mag = [], [], []
        act = np.zeros((3, 3))
        for i in range(a + 1, b):
            fl = cv2.calcOpticalFlowFarneback(grey[i - 1], grey[i], None, 0.5, 3, 15, 3, 5, 1.2, 0)
            m = np.linalg.norm(fl, axis=2)
            # action placement: where the motion is once the camera move (mean flow) is taken out
            res_ = np.linalg.norm(fl - fl.reshape(-1, 2).mean(axis=0), axis=2)
            act += np.array([[res_[r * GH // 3:(r + 1) * GH // 3, c * GW // 3:(c + 1) * GW // 3].mean() for c in range(3)]
                             for r in range(3)])
            mag.append(float(m.mean()))
            if m.mean() < 0.05:
                continue
            fx.append(float(fl[..., 0].mean()))
            fy.append(float(fl[..., 1].mean()))
        flashes = [int(i) for i in range(max(a, 1), b) if luma[i] - luma[i - 1] > 40 or luma[i] > 225]
        shots.append({
            "n": k + 1, "f0": int(a), "f1": int(b), "t0": round(a / fps, 3), "t1": round(b / fps, 3),
            "len_s": round((b - a) / fps, 3), "mean_rgb": [round(float(x), 1) for x in mean],
            "colour": hue_name(mean), "luma": round(float(luma[a:b].mean()), 1),
            "tone_grid": [[round(v, 1) for v in row] for row in grid],
            "pan_px_per_frame": [round(float(np.mean(fx)) if fx else 0.0, 3), round(float(np.mean(fy)) if fy else 0.0, 3)],
            "motion": round(float(np.mean(mag)) if mag else 0.0, 3),
            "action_grid": [[round(float(v), 4) for v in row] for row in (act / act.sum() if act.sum() > 1e-6 else act)],
            "flash_frames": flashes[:50],
        })
    res = {"schema": SCHEMA, "metric": 4, "clip": str(clip), "info": info, "frames": n, "cadence_frames": cad,
           "drawn_fps_estimate": round(fps / cad, 2) if cad else fps, "cuts": cuts,
           "shots": shots, "luma": [round(float(x), 1) for x in luma]}
    (out / "breakdown.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"[refbreak] {len(shots)} shots, cadence {cad} frames (drawn ~{res['drawn_fps_estimate']} fps) -> {out/'breakdown.json'}")
    return res


def sheets(clip, brk, out, per_shot=8, cols=8):
    """One row per shot: per_shot frames evenly through the shot, labelled shot/time. Several rows per image."""
    import cv2
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    b = json.loads(Path(brk).read_text(encoding="utf-8"))
    fps = b["info"]["fps"]
    cap = cv2.VideoCapture(str(clip))
    tw, th = 240, 135
    rows, made = [], []
    for s in b["shots"]:
        idx = np.linspace(s["f0"], s["f1"] - 1, per_shot).astype(int)
        tiles = []
        for f in idx:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
            ok, img = cap.read()
            img = cv2.resize(img, (tw, th)) if ok else np.zeros((th, tw, 3), np.uint8)
            cv2.rectangle(img, (0, 0), (tw, 16), (0, 0, 0), -1)
            cv2.putText(img, f"S{s['n']} {f / fps:.2f}s f{f}", (3, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 1)
            tiles.append(img)
        rows.append(np.hstack(tiles))
        if len(rows) == 5:
            p = out / f"sheet_{len(made) + 1:02d}.jpg"
            cv2.imwrite(str(p), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 88])
            made.append(str(p))
            rows = []
    if rows:
        w = rows[0].shape[1]
        rows = [r if r.shape[1] == w else cv2.resize(r, (w, th)) for r in rows]
        p = out / f"sheet_{len(made) + 1:02d}.jpg"
        cv2.imwrite(str(p), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 88])
        made.append(str(p))
    print(f"[refbreak] {len(made)} sheets -> {out}")
    return made


def _flash_times(b):
    fps = b["info"]["fps"]
    t = []
    for s in b["shots"]:
        t += [f / fps for f in s["flash_frames"]]
    return t


def compare(ref, rem):
    """Structural similarity of a remake to its reference, each part 0..100. Not a pixel match."""
    R = json.loads(Path(ref).read_text(encoding="utf-8"))
    M = json.loads(Path(rem).read_text(encoding="utf-8"))
    rc = [s["t0"] for s in R["shots"]][1:]
    mc = [s["t0"] for s in M["shots"]][1:]
    # cuts: matched within 2 reference frames (60 fps -> 33 ms) or 1 remake frame
    tol = max(2.0 / R["info"]["fps"], 1.0 / M["info"]["fps"]) + 1e-3
    hit = sum(1 for t in rc if any(abs(t - u) <= tol for u in mc))
    extra = sum(1 for u in mc if not any(abs(t - u) <= tol for t in rc))
    cut_score = 100.0 * hit / max(1, len(rc) + extra) if rc else 100.0
    # per reference shot: compare with the remake shot covering its middle
    def at(shots, t):
        for s in shots:
            if s["t0"] <= t < s["t1"]:
                return s
        return shots[-1]
    tone, colour, pan, motion, place = [], [], [], [], []
    for s in R["shots"]:
        m = at(M["shots"], 0.5 * (s["t0"] + s["t1"]))
        ga, gb = np.array(s["tone_grid"]), np.array(m["tone_grid"])
        ga = (ga - ga.mean()) / (ga.std() + 1e-6)
        gb = (gb - gb.mean()) / (gb.std() + 1e-6)
        tone.append(max(0.0, 1 - np.abs(ga - gb).mean() / 2))
        ca, cb = np.array(s["mean_rgb"]), np.array(m["mean_rgb"])
        colour.append(max(0.0, 1 - np.linalg.norm(ca - cb) / 180))
        pa, pb = np.array(s["pan_px_per_frame"]) * R["info"]["fps"], np.array(m["pan_px_per_frame"]) * M["info"]["fps"]
        if np.linalg.norm(pa) < 3 and np.linalg.norm(pb) < 3:
            pan.append(1.0)
        else:
            cos = float(pa @ pb / (np.linalg.norm(pa) * np.linalg.norm(pb) + 1e-6))
            pan.append(max(0.0, 0.5 + 0.5 * cos))
        ma, mb = s["motion"] * R["info"]["fps"], m["motion"] * M["info"]["fps"]
        motion.append(1 - min(1.0, abs(ma - mb) / max(ma, mb, 5)))
        aa, ab = np.array(s.get("action_grid", np.zeros((3, 3)))), np.array(m.get("action_grid", np.zeros((3, 3))))
        if aa.sum() < 1e-6 and ab.sum() < 1e-6:
            place.append(1.0)
        else:
            place.append(max(0.0, 1 - 0.5 * float(np.abs(aa - ab).sum())))
    rf, mf = _flash_times(R), _flash_times(M)
    if rf:
        fh = sum(1 for t in rf if any(abs(t - u) <= 0.1 for u in mf)) / len(rf)
        fe = sum(1 for u in mf if not any(abs(t - u) <= 0.1 for t in rf)) / max(1, len(mf))
        flash = 100 * max(0.0, fh - 0.5 * fe)
    else:
        flash = 100.0 if not mf else 50.0
    parts = {"cuts": round(cut_score, 1), "tone_layout": round(100 * float(np.mean(tone)), 1),
             "colour": round(100 * float(np.mean(colour)), 1), "camera_pan_direction": round(100 * float(np.mean(pan)), 1),
             "motion_energy": round(100 * float(np.mean(motion)), 1), "flash_timing": round(flash, 1),
             "action_placement": round(100 * float(np.mean(place)), 1)}
    # weights frozen 2026-12-06 (metric v2), before the first full score
    weights = {"cuts": 0.2, "tone_layout": 0.2, "colour": 0.1, "camera_pan_direction": 0.1, "motion_energy": 0.1,
               "flash_timing": 0.1, "action_placement": 0.2}
    total = sum(parts[k] * w for k, w in weights.items())
    indep = ("tone_layout", "motion_energy", "action_placement")   # not fed into the remake from the reference breakdown
    worst = sorted(range(len(R["shots"])), key=lambda i: tone[i] + motion[i] + place[i])[:12]
    metric = min(R.get("metric", 2), M.get("metric", 2))
    return {"schema": "bs.refbreak-score.v2", "metric": metric, "parts": parts, "weights": weights, "total": round(total, 1),
            "independent_mean": round(sum(parts[k] for k in indep) / 3, 1), "independent_parts": list(indep),
            "worst_shots": [{"n": R["shots"][i]["n"], "t0": R["shots"][i]["t0"], "tone": round(tone[i], 2),
                             "motion": round(motion[i], 2), "place": round(place[i], 2)} for i in worst],
            "ref_shots": len(R["shots"]), "remake_shots": len(M["shots"]),
            "not_measured": ["pose likeness per limb", "pixel identity (a 3D block rig cannot pixel-match drawn anime)",
                             "how it feels to watch: the owner judges that"]}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bfs.refbreak")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyse")
    a.add_argument("clip")
    a.add_argument("--out", required=True)
    s = sub.add_parser("sheets")
    s.add_argument("clip")
    s.add_argument("--break", dest="brk", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--per-shot", type=int, default=8)
    c = sub.add_parser("compare")
    c.add_argument("ref")
    c.add_argument("remake")
    c.add_argument("--out")
    ns = ap.parse_args(argv)
    if ns.cmd == "analyse":
        analyse(ns.clip, ns.out)
    elif ns.cmd == "sheets":
        sheets(ns.clip, ns.brk, ns.out, ns.per_shot)
    else:
        r = compare(ns.ref, ns.remake)
        txt = json.dumps(r, indent=1)
        if ns.out:
            Path(ns.out).write_text(txt, encoding="utf-8")
        print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
