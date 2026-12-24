"""Read a reference fight for its finishing moves: impact frames (hard ink, inverted or white frames on a hit) and
camera-shake bursts, and write them as a bs.edit.v1 list timed for the remake's frame rate, so bfs.editfx lays them
on the remake exactly where the reference has them.

    python -m bfs.hitmap find --ref <reference.mp4> [--to 99.0] --fps 24 [--width 1920] --out <edit.json>

How each is found (every frame of the reference, read at 320x180):
    impact   a frame that breaks from both neighbours and looks like an impact frame: almost no colour with hard
             contrast (ink), its picture turned negative against the frame before (invert), or near white (white).
    shake    the picture's whole-frame shift, frame to frame (phase correlation); shake is the jitter left after
             taking out the smooth pan, and a burst is where that jitter stays high for a few frames, away from cuts.
The candidates are a reading, not proof: look at them on a sheet (projects/WVM/tools/ref_sheet.py) before using them.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from .refbreak import _ff

W, H = 320, 180


def frames(clip, to=None):
    """Yield (index, rgb uint8 HxWx3) for every frame, read once through ffmpeg."""
    cmd = [_ff("ffmpeg"), "-v", "error", "-i", str(clip)]
    if to:
        cmd += ["-t", str(to)]
    cmd += ["-vf", f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    n, size = 0, W * H * 3
    while True:
        b = p.stdout.read(size)
        if len(b) < size:
            break
        yield n, np.frombuffer(b, np.uint8).reshape(H, W, 3)
        n += 1
    p.wait()


def fps_of(clip) -> float:
    out = subprocess.run([_ff("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=r_frame_rate", "-of", "csv=p=0", str(clip)], capture_output=True, text=True).stdout
    a, b = out.strip().split("/")
    return float(a) / float(b)


def measure(clip, to=None) -> dict:
    """Per-frame numbers: saturation, luma mean and spread, change to the frame before, negative match, shift."""
    import cv2
    sat, mean, std, diff, neg, shift, thumb = [], [], [], [], [], [], []
    prev = prevg = None
    win = cv2.createHanningWindow((W, H), cv2.CV_32F)
    for _, im in frames(clip, to):
        f = im.astype(np.float32) / 255.0
        mx, mn = f.max(2), f.min(2)
        sat.append(float(((mx - mn) / (mx + 1e-4)).mean()))
        g = f @ np.array([0.299, 0.587, 0.114], np.float32)
        mean.append(float(g.mean()))
        std.append(float(g.std()))
        thumb.append(cv2.resize(g, (80, 45), interpolation=cv2.INTER_AREA))
        if prevg is None:
            diff.append(0.0); neg.append(0.0); shift.append((0.0, 0.0))
        else:
            diff.append(float(np.abs(g - prevg).mean()))
            # how much more this frame looks like the negative of the last one than like the last one
            neg.append(float(np.abs(g - prevg).mean() - np.abs(g - (1.0 - prevg)).mean()))
            (dx, dy), _ = cv2.phaseCorrelate(prevg, g, win)
            shift.append((float(dx), float(dy)))
        prevg = g
    return {k: np.asarray(v, np.float32) for k, v in
            (("sat", sat), ("mean", mean), ("std", std), ("diff", diff), ("neg", neg), ("shift", shift), ("thumb", thumb))}


def impacts(m, ref_fps=60.0, max_s=0.2) -> list:
    """[first frame, style, length] for impact frames. An impact frame is an insert: the picture jumps away, stays
    away for at most `max_s` seconds, and comes back to what it was (A-B-A). A cut never comes back, and a flash
    fades instead of snapping back. Style: ink (almost no colour, hard contrast), invert (the negative of the
    picture before), white (near white)."""
    d, th = m["diff"], m["thumb"]
    n = len(d)
    maxlen = max(1, int(round(max_s * ref_fps)))
    hits, f = [], 1
    while f < n - 1:
        if d[f] < 0.10:
            f += 1
            continue
        before = th[f - 1]
        back = None
        for g in range(f + 1, min(n, f + maxlen + 1)):
            if d[g] >= 0.10 and float(np.abs(th[g] - before).mean()) < 0.06:
                back = g
                break
        if back is None:
            f += 1
            continue
        seg = range(f, back)
        sat = float(np.mean([m["sat"][i] for i in seg]))
        mean = float(np.mean([m["mean"][i] for i in seg]))
        std = float(np.mean([m["std"][i] for i in seg]))
        negm = float(np.mean([np.abs(th[i] - (1.0 - before)).mean() - np.abs(th[i] - before).mean() for i in seg]))
        if negm < -0.05:
            style = "invert"
        elif mean > 0.82 and std < 0.15:
            style = "white"
        elif sat < 0.12 and std > 0.22:
            style = "ink"
        else:
            style = None
        if style:
            hits.append([f, style, back - f])
        f = back
    return hits


def shakes(m, ref_fps, cuts=(), min_frames=None, px_thresh=None) -> list:
    """(first, last, peak jitter px at 320 wide) for bursts of camera shake."""
    s = m["shift"]
    n = len(s)
    k = max(3, int(round(ref_fps * 0.15)) | 1)       # ~0.15 s smoothing window, odd
    pad = np.pad(s, ((k // 2, k // 2), (0, 0)), mode="edge")
    smooth = np.stack([np.convolve(pad[:, i], np.ones(k) / k, "valid") for i in range(2)], 1)
    jit = np.linalg.norm(s - smooth, axis=1)
    bad = np.zeros(n, bool)
    for c in cuts:
        bad[max(0, c - 2):c + 3] = True
    big = m["diff"] > 0.10                            # flashes and impact frames are not shake
    jit[bad | big] = 0
    thr = px_thresh or max(1.2, float(np.percentile(jit, 95)))
    hot = jit > thr
    min_frames = min_frames or max(2, int(round(ref_fps * 0.08)))
    out, f = [], 0
    while f < n:
        if hot[f]:
            g = f
            while g + 1 < n and (hot[g + 1] or (g + 2 < n and hot[g + 2])):
                g += 1
            if g - f + 1 >= min_frames:
                out.append((f, g, float(jit[f:g + 1].max())))
            f = g + 1
        else:
            f += 1
    return out


def to_edit(hits, bursts, ref_fps, fps, width, total) -> dict:
    t2f = lambda fr: min(total, max(1, int(round(fr / ref_fps * fps)) + 1))   # reference frame -> film frame (from 1)
    eff = []
    for f, st, ln in hits:
        a = t2f(f)
        n = int(min(3, max(1, round(ln / ref_fps * fps))))
        last = next((e for e in reversed(eff) if e["kind"] == "impact"), None)
        if last and a <= last["at"] + last["frames"]:     # several reference frames inside one film frame: one hit
            last["frames"] = int(min(3, max(last["frames"], a + n - last["at"])))
            continue
        eff.append({"kind": "impact", "at": a, "frames": n, "style": st, "ref_s": round(f / ref_fps, 3)})
    for a, b, peak in bursts:
        fa, fb = t2f(a), t2f(b)
        px = int(round(min(40, max(4, peak * width / W))))
        eff.append({"kind": "shake", "at": fa, "frames": max(2, fb - fa + 1), "px": px, "ref_s": round(a / ref_fps, 3)})
    eff.sort(key=lambda e: e["at"])
    return {"schema": "bs.edit.v1", "fps": fps, "title": "finishing moves read from the reference (bfs.hitmap)",
            "effects": eff}


def find(ref, fps, out, to=None, width=1920, breakdown=None) -> dict:
    ref_fps = fps_of(ref)
    m = measure(ref, to)
    cuts = []
    if breakdown:
        b = json.loads(Path(breakdown).read_text(encoding="utf-8"))
        cuts = [int(round(s["t0"] * ref_fps)) for s in b["shots"]]
    total = int(round(len(m["mean"]) / ref_fps * fps))
    edit = to_edit(impacts(m, ref_fps), shakes(m, ref_fps, cuts), ref_fps, fps, width, total)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(edit, indent=1), encoding="utf-8")
    kinds = {}
    for e in edit["effects"]:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    print(f"[hitmap] {len(m['mean'])} reference frames at {ref_fps:g} fps: {kinds} -> {out}")
    return edit


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bfs.hitmap")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find")
    f.add_argument("--ref", required=True)
    f.add_argument("--fps", type=int, required=True)
    f.add_argument("--to", type=float)
    f.add_argument("--width", type=int, default=1920)
    f.add_argument("--breakdown", help="refbreak breakdown.json, so shake is not read across cuts")
    f.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    find(a.ref, a.fps, a.out, a.to, a.width, a.breakdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
