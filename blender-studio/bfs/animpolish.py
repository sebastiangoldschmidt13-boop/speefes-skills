"""Animation polish on baked local joint rotations (quaternions w,x,y,z per frame), applied per shot segment.

The spec keys poses and eases between them, so every move stops dead on its key and every hold is frozen. This pass
adds what an animator adds on top, without moving a single contact frame:

- follow-through: where a fast move stops (speed falls under 35 % of the frame before), the joint carries on past the
  pose along its incoming direction and settles back (a damped sine that starts at 0 on the contact frame);
- drag: the head and hands trail their parent by a fraction of a frame (exponential smoothing, reset at each cut);
- breath: holds of 6+ still frames get a slow torso and head breath (about 1 degree), so a held pose is not a still.

Upper body only: the legs carry the grounding, and moving them after grounding would slide or sink the feet.
usage (library): polish_tracks(local: {part: (N,4)}, seg_id: (N,), vis: (N,) bool, rig, fps, seed) -> new dict
       (cli):     python -m bfs.animpolish stats <bake dir> [<bake dir> ...]   speed, pop and hold statistics
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

# per part: follow-through gain (fraction of the incoming per-frame speed), max overshoot (deg), drag (0..1), breath (deg)
PARTS = {
    "r15": {"UpperTorso": (0.9, 6.0, 0.0, 1.0), "Head": (1.4, 9.0, 0.35, 0.7),
            "LeftUpperArm": (1.1, 10.0, 0.0, 0.0), "RightUpperArm": (1.1, 10.0, 0.0, 0.0),
            "LeftLowerArm": (1.5, 13.0, 0.15, 0.0), "RightLowerArm": (1.5, 13.0, 0.15, 0.0),
            "LeftHand": (1.8, 15.0, 0.4, 0.0), "RightHand": (1.8, 15.0, 0.4, 0.0)},
    "r6": {"Torso": (0.7, 5.0, 0.0, 0.8), "Head": (1.4, 9.0, 0.35, 0.7),
           "Left Arm": (1.2, 11.0, 0.15, 0.0), "Right Arm": (1.2, 11.0, 0.15, 0.0)},
}
FAST = math.radians(6.0)     # rad/frame: below this a stop is not a strike landing
STILL = math.radians(0.6)


def qmul(a, b):
    w1, x1, y1, z1 = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    w2, x2, y2, z2 = b[..., 0], b[..., 1], b[..., 2], b[..., 3]
    return np.stack([w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                     w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2], -1)


def qconj(q):
    return q * np.array([1, -1, -1, -1.0])


def qlog(q):
    q = q / np.linalg.norm(q, axis=-1, keepdims=True)
    q = np.where(q[..., :1] < 0, -q, q)
    v = q[..., 1:]
    s = np.linalg.norm(v, axis=-1, keepdims=True)
    ang = 2 * np.arctan2(s, q[..., :1])
    return np.where(s > 1e-9, v / np.maximum(s, 1e-12) * ang, 2 * v)


def qexp(r):
    a = np.linalg.norm(r, axis=-1, keepdims=True)
    h = a / 2
    return np.concatenate([np.cos(h), np.where(a > 1e-9, r / np.maximum(a, 1e-12) * np.sin(h), r / 2)], -1)


def continuous(q):
    q = q.copy()
    for i in range(1, len(q)):
        if np.dot(q[i], q[i - 1]) < 0:
            q[i] = -q[i]
    return q


def segments(seg_id, vis):
    """(start, end) runs of equal shot id with the actor visible."""
    out, s = [], None
    for i in range(len(seg_id) + 1):
        ok = i < len(seg_id) and vis[i]
        if s is not None and (not ok or seg_id[i] != seg_id[s]):
            out.append((s, i)); s = None
        if ok and s is None:
            s = i
    return out


def polish_segment(q, gain, cap, drag, breath, fps, phase):
    n = len(q)
    if n < 3:
        return q
    q = continuous(q)
    w = np.zeros((n, 3))
    w[1:] = qlog(qmul(qconj(q[:-1]), q[1:]))            # per-frame rotation, in the joint's own frame
    sp = np.linalg.norm(w, axis=1)
    off = np.zeros((n, 3))
    capr = math.radians(cap)
    for f in range(2, n):
        if sp[f - 1] > FAST and sp[f] < 0.35 * sp[f - 1]:
            d = w[f - 1] / sp[f - 1]
            amp = min(capr, gain * sp[f - 1] * 0.45)
            for t in range(0, min(10, n - f)):
                off[f + t] += d * amp * math.exp(-t / 2.4) * math.sin(t * 1.15)   # 0 on the contact frame
    if breath > 0:
        still = sp < STILL
        run = 0
        for f in range(n):
            run = run + 1 if still[f] else 0
            if run >= 6:
                k = min(1.0, (run - 6) / 8.0)
                off[f, 0] += math.radians(breath) * k * math.sin(2 * math.pi * f / (2.6 * fps) + phase)
    out = qmul(q, qexp(off))
    if drag > 0:
        for f in range(1, n):
            a, b = out[f - 1], out[f]
            if np.dot(a, b) < 0:
                b = -b
            m = drag * a + (1 - drag) * b
            out[f] = m / np.linalg.norm(m)
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def polish_tracks(local, seg_id, vis, rig, fps=24, seed=0):
    spec = PARTS.get(rig, {})
    new = {p: v.copy() for p, v in local.items()}
    segs = segments(seg_id, vis)
    for k, (p, (g, cap, drag, br)) in enumerate(spec.items()):
        if p not in new:
            continue
        for a, b in segs:
            new[p][a:b] = polish_segment(new[p][a:b], g, cap, drag, br, fps, phase=(seed * 1.7 + k * 0.3 + a * 0.01))
    return new


def stats(bake_dir):
    z = np.load(Path(bake_dir) / "bake.npz")
    meta = json.loads((Path(bake_dir) / "bake.json").read_text(encoding="utf-8"))
    seg = z["shot_of"]
    out = {}
    for a in meta["actors"]:
        vis = z[f"vis__{a}"].astype(bool)
        sps, pops, holds = [], 0, 0
        for p in PARTS["r15"]:
            q = z[f"loc__{a}__r15__{p}"].astype(float)
            for s, e in segments(seg, vis):
                if e - s < 4:
                    continue
                qq = continuous(q[s:e])
                w = np.linalg.norm(qlog(qmul(qconj(qq[:-1]), qq[1:])), axis=1)
                sps += list(w)
                acc = np.abs(np.diff(w))
                pops += int((acc > math.radians(12)).sum())
                holds += int((w < math.radians(0.05)).sum())
        sps = np.degrees(np.array(sps))
        out[a] = {"mean_deg_per_frame": round(float(sps.mean()), 2), "pops_over_12deg_accel": pops,
                  "frozen_part_frames": holds, "frozen_share": round(holds / max(1, len(sps)), 3)}
    return out


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "stats":
        for d in sys.argv[2:]:
            print(d, json.dumps(stats(d)))
    else:
        print(__doc__)
