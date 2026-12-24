"""Object tracing: screen paths of things in the remake (from the bake) and in the reference (from the video), compared and drawn.

  python -m bfs.track bake --bake bake/v031 --frames 286-305 --targets fx:bottle,M.head,W.chest --out a.json
      screen x, y (0..1 of the frame, y down) per frame, from the baked camera; an actor target is a part
      (head, chest, hip, lhand, rhand, lfoot, rfoot); fx:<name> follows the mean of that effect's lit prims.
  python -m bfs.track ref --video ref.mp4 --frames 286-305 --box 0.05,0.7,0.1,0.12 --out b.json      (CSRT tracker)
  python -m bfs.track ref --video ref.mp4 --frames 286-305 --hsv 35,85,80,60 --out b.json            (colour blob: h0,h1,s,v)
      frames are 24 fps numbers; the reference is read at its own fps. A lost tracker stops the track there.
  python -m bfs.track compare b.json:ref a.json:fx:bottle
      mean distance (frame widths), start and end error, direction agreement of the two displacements.
  python -m bfs.track draw --frames-dir renders/x --tracks a.json,b.json --frames 286-305 --out trace.jpg|.mp4
      trails over the frames (sheet, or a video when --out ends in .mp4): live tracing you can watch.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

PARTS = {"head": "Head", "chest": "UpperTorso", "hip": "LowerTorso", "lhand": "LeftHand", "rhand": "RightHand",
         "lfoot": "LeftFoot", "rfoot": "RightFoot"}
COLORS = [(0, 255, 255), (255, 0, 255), (0, 255, 0), (255, 128, 0), (0, 128, 255), (255, 255, 255)]


def frange(spec):
    a, b = map(int, spec.split("-"))
    return list(range(a, b + 1))


# ------------------------------------------------------------------------------------------------- remake side
def bake_tracks(bake, frames, targets, rig="r15"):
    from bfs.raytrace import Scene
    sc = Scene(bake, None, rig)
    out = {t: {} for t in targets}
    for f in frames:
        cam, R, lens = sc.camera(f)
        for t in targets:
            if t.startswith("fx:"):
                name = t[3:]
                pts = [x[3] for x in sc.fx_at(f) if x[1] == name]
                if not pts:
                    continue
                p = np.mean(pts, axis=0)
            else:
                actor, part = t.split(".")
                parts = sc.actor_parts(actor, f)
                if not parts:
                    continue
                p = parts[PARTS.get(part, part)][1]
            x, y, d = sc.project(p, cam, R, lens)
            if x is not None:
                out[t][f] = [round(float(x), 4), round(float(y), 4), round(float(d), 2)]
    return out


# ------------------------------------------------------------------------------------------------- reference side
def _reader(video):
    cap = cv2.VideoCapture(str(video))
    rf = cap.get(cv2.CAP_PROP_FPS) or 24.0

    def read(f):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(f / 24 * rf)))
        ok, im = cap.read()
        return im if ok else None
    return read


def ref_track_box(video, frames, box, tracker="csrt"):
    read = _reader(video)
    im = read(frames[0])
    H, W = im.shape[:2]
    bx = tuple(int(v) for v in (box[0] * W, box[1] * H, box[2] * W, box[3] * H))
    tr = {"csrt": cv2.TrackerCSRT_create, "kcf": cv2.TrackerKCF_create, "mil": cv2.TrackerMIL_create}[tracker]()
    tr.init(im, bx)
    out = {frames[0]: [round((bx[0] + bx[2] / 2) / W, 4), round((bx[1] + bx[3] / 2) / H, 4)]}
    for f in frames[1:]:
        im = read(f)
        if im is None:
            break
        ok, b = tr.update(im)
        if not ok:
            break
        out[f] = [round((b[0] + b[2] / 2) / W, 4), round((b[1] + b[3] / 2) / H, 4)]
    return out


def ref_track_hsv(video, frames, h0, h1, s, v, min_area=0.0002, max_jump=0.25):
    """Blob in a hue band (OpenCV hue 0..180): the largest one on the first frame, then the one nearest the last
    position (a jump over max_jump frame widths is a different object: the frame is skipped)."""
    read = _reader(video)
    out = {}
    last = None
    for f in frames:
        im = read(f)
        if im is None:
            continue
        hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
        m = cv2.inRange(hsv, (h0, s, v), (h1, 255, 255))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        n, lab, st, cen = cv2.connectedComponentsWithStats(m)
        if n <= 1:
            continue
        H, W = im.shape[:2]
        ok = [k for k in range(1, n) if st[k, cv2.CC_STAT_AREA] >= min_area * H * W]
        if not ok:
            continue
        pts = {k: np.array([cen[k][0] / W, cen[k][1] / H]) for k in ok}
        if last is None:
            k = max(ok, key=lambda k: st[k, cv2.CC_STAT_AREA])
        else:
            k = min(ok, key=lambda k: np.linalg.norm((pts[k] - last) * [1, 9 / 16]))
            if np.linalg.norm((pts[k] - last) * [1, 9 / 16]) > max_jump:
                continue
        last = pts[k]
        out[f] = [round(float(last[0]), 4), round(float(last[1]), 4)]
    return out


# ------------------------------------------------------------------------------------------------- compare and draw
def compare(a, b):
    """a, b: {frame: [x, y, ...]}. Distances in frame widths on the shared frames (y scaled by 9/16)."""
    fr = sorted(set(map(int, a)) & set(map(int, b)))
    if len(fr) < 2:
        return {"frames": len(fr), "note": "fewer than 2 shared frames"}
    A = np.array([a[f][:2] if f in a else a[str(f)][:2] for f in fr], float)
    B = np.array([b[f][:2] if f in b else b[str(f)][:2] for f in fr], float)
    s = np.array([1.0, 9 / 16])
    d = np.linalg.norm((A - B) * s, axis=1)
    da, db = (A[-1] - A[0]) * s, (B[-1] - B[0]) * s
    cos = float(da @ db / (np.linalg.norm(da) * np.linalg.norm(db) + 1e-9))
    return {"frames": len(fr), "mean_dist": round(float(d.mean()), 3), "start_err": round(float(d[0]), 3),
            "end_err": round(float(d[-1]), 3), "direction_cos": round(cos, 2),
            "travel_a": round(float(np.linalg.norm(da)), 3), "travel_b": round(float(np.linalg.norm(db)), 3)}


def _load(spec):
    """file.json[:key] -> {int frame: [x, y, ...]}"""
    path, _, key = spec.partition(".json")
    d = json.load(open(path + ".json", encoding="utf-8"))
    key = key.lstrip(":")
    if key:
        d = d[key]
    elif all(isinstance(v, dict) for v in d.values()):
        d = next(iter(d.values()))
    return {int(k): v for k, v in d.items()}


def draw(frames_dir, tracks, frames, out, w=480):
    imgs = []
    for f in frames:
        im = cv2.imread(str(Path(frames_dir) / f"frame_{f:05d}.jpg"))
        if im is None:
            continue
        im = cv2.resize(im, (w, w * 9 // 16))
        H, W = im.shape[:2]
        for ci, (label, tr) in enumerate(tracks):
            col = COLORS[ci % len(COLORS)]
            pts = [(int(tr[g][0] * W), int(tr[g][1] * H)) for g in frames if g <= f and g in tr]
            for p, q in zip(pts, pts[1:]):
                cv2.line(im, p, q, col, 2)
            if f in tr:
                cv2.circle(im, (int(tr[f][0] * W), int(tr[f][1] * H)), 5, col, -1)
            cv2.putText(im, label, (6, 16 + 16 * ci), 0, 0.45, col, 1)
        cv2.putText(im, str(f), (W - 50, 16), 0, 0.45, (255, 255, 255), 1)
        imgs.append(im)
    if not imgs:
        raise SystemExit("no frames found")
    if str(out).endswith(".mp4"):
        vw = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), 12, imgs[0].shape[1::-1])
        for im in imgs:
            vw.write(im)
        vw.release()
    else:
        cols = 4
        while len(imgs) % cols:
            imgs.append(np.zeros_like(imgs[0]))
        cv2.imwrite(str(out), np.vstack([np.hstack(imgs[i:i + cols]) for i in range(0, len(imgs), cols)]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("bake"); p.add_argument("--bake", required=True); p.add_argument("--frames", required=True)
    p.add_argument("--targets", required=True); p.add_argument("--rig", default="r15"); p.add_argument("--out")
    p = sub.add_parser("ref"); p.add_argument("--video", required=True); p.add_argument("--frames", required=True)
    p.add_argument("--box"); p.add_argument("--hsv"); p.add_argument("--tracker", default="csrt"); p.add_argument("--out")
    p = sub.add_parser("compare"); p.add_argument("a"); p.add_argument("b")
    p = sub.add_parser("draw"); p.add_argument("--frames-dir", required=True); p.add_argument("--tracks", required=True)
    p.add_argument("--frames", required=True); p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.mode == "bake":
        res = bake_tracks(a.bake, frange(a.frames), a.targets.split(","), a.rig)
        for t, tr in res.items():
            print(f"[track] {t}: {len(tr)} frames on screen")
    elif a.mode == "ref":
        if a.box:
            res = {"ref": ref_track_box(a.video, frange(a.frames), [float(v) for v in a.box.split(",")], a.tracker)}
        else:
            h0, h1, s, v = map(int, a.hsv.split(","))
            res = {"ref": ref_track_hsv(a.video, frange(a.frames), h0, h1, s, v)}
        print(f"[track] ref: {len(res['ref'])} frames tracked")
    elif a.mode == "compare":
        res = compare(_load(a.a), _load(a.b))
        print(f"[track] {res}")
        return res
    else:
        tracks = [(Path(s).stem + (":" + s.split(":", 1)[1] if ".json:" in s else ""), _load(s)) for s in a.tracks.split(",")]
        print(f"[track] -> {draw(a.frames_dir, tracks, frange(a.frames), a.out)}")
        return
    if a.out:
        json.dump(res, open(a.out, "w", encoding="utf-8"), indent=1)
    return res


if __name__ == "__main__":
    main()
