"""Small per-shot camera nudges around the subject: turn round it, tilt over it, step in or out. The same maths is used
to search for a nudge (bfs/blender/cam_match.py renders the candidates) and to write it into a new bake, so both rigs
and the Roblox packs keep one camera.

    python -m bfs.camnudge apply --bake <bake dir> --nudges <nudges.json> --out <new bake dir>

nudges.json (bs.camnudge.v1): {"shots": [{"n": <bake shot n>, "yaw": deg, "pitch": deg, "scale": k, "d": studs}, ...]}
yaw turns the camera round the world-up axis through the pivot, pitch round the camera's own right axis, scale moves it
along the line to the pivot. The pivot sits `d` studs ahead of the lens (the subject's distance at the shot's middle).
Bake cameras are Blender cameras: quaternion (w, x, y, z), looking down local -Z.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np

SCHEMA = "bs.camnudge.v1"


def q2m(q):
    w, x, y, z = np.asarray(q, float) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def m2q(m):
    t = np.trace(m)
    if t > 0:
        s = 0.5 / np.sqrt(t + 1.0)
        q = [0.25 / s, (m[2, 1] - m[1, 2]) * s, (m[0, 2] - m[2, 0]) * s, (m[1, 0] - m[0, 1]) * s]
    else:
        i = int(np.argmax(np.diag(m)))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = 2.0 * np.sqrt(1.0 + m[i, i] - m[j, j] - m[k, k])
        q = [0.0] * 4
        q[0] = (m[k, j] - m[j, k]) / s
        q[1 + i] = 0.25 * s
        q[1 + j] = (m[j, i] + m[i, j]) / s
        q[1 + k] = (m[k, i] + m[i, k]) / s
    q = np.array(q)
    return q / np.linalg.norm(q)


def axis_rot(axis, deg):
    a = np.asarray(axis, float) / np.linalg.norm(axis)
    t = np.radians(deg)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + np.sin(t) * K + (1 - np.cos(t)) * K @ K


def nudge(pos, quat, d, yaw=0.0, pitch=0.0, scale=1.0):
    """New (pos, quat) for one camera pose."""
    R = q2m(quat)
    fwd, right = R @ np.array([0, 0, -1.0]), R @ np.array([1.0, 0, 0])
    piv = np.asarray(pos, float) + fwd * d
    Ry = axis_rot([0, 0, 1], yaw)
    off = Ry @ (np.asarray(pos, float) - piv)
    R1 = Ry @ R
    Rp = axis_rot(Ry @ right, pitch)
    off = Rp @ off
    R2 = Rp @ R1
    return piv + off * scale, m2q(R2)


def subject_distance(pos, quat, points, default=6.0):
    """Distance ahead of the lens to the nearest of `points` that is in front of it."""
    fwd = q2m(quat) @ np.array([0, 0, -1.0])
    ds = [float(np.dot(np.asarray(p) - pos, fwd)) for p in points]
    ds = [x for x in ds if x > 0.5]
    return min(ds) if ds else default


def in_frame(pos, quat, lens, points, aspect=16 / 9, sensor=36.0, margin=0.04):
    """Which points the camera sees inside the frame (with a margin), as booleans."""
    Rt = q2m(quat).T
    out = []
    for p in points:
        c = Rt @ (np.asarray(p, float) - pos)
        if c[2] >= -0.05:
            out.append(False)
            continue
        x = (lens / (sensor / 2)) * (c[0] / -c[2])
        y = (lens / (sensor / 2)) * (c[1] / -c[2]) * aspect
        out.append(abs(x) <= 1 - 2 * margin and abs(y) <= 1 - 2 * margin)
    return out


def apply(bake, nudges, out):
    bake, out = Path(bake), Path(out)
    meta = json.loads((bake / "bake.json").read_text(encoding="utf-8"))
    nj = json.loads(Path(nudges).read_text(encoding="utf-8"))
    if nj.get("schema") != SCHEMA:
        raise ValueError(f"nudges must be {SCHEMA}")
    with np.load(bake / "bake.npz") as z:
        Z = {k: z[k] for k in z.files}
    pos, quat = Z["cam_pos"].astype(np.float64).copy(), Z["cam_quat"].astype(np.float64).copy()
    by_n = {s["n"]: s for s in meta["shots"]}
    done = 0
    for nd in nj["shots"]:
        s = by_n[nd["n"]]
        for f in range(s["f0"], min(s["f1"], len(pos))):
            pos[f], quat[f] = nudge(pos[f], quat[f], nd["d"], nd.get("yaw", 0), nd.get("pitch", 0), nd.get("scale", 1))
        done += 1
    Z["cam_pos"], Z["cam_quat"] = pos.astype(Z["cam_pos"].dtype), quat.astype(Z["cam_quat"].dtype)
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / "bake.npz", **Z)
    meta["camnudge"] = {"from": str(bake), "nudges": str(nudges), "shots": done}
    (out / "bake.json").write_text(json.dumps(meta), encoding="utf-8")
    for extra in bake.iterdir():
        if extra.name not in ("bake.npz", "bake.json") and extra.is_file():
            shutil.copy2(extra, out / extra.name)
    print(f"[camnudge] {done} shots nudged -> {out}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bfs.camnudge")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("apply")
    a.add_argument("--bake", required=True)
    a.add_argument("--nudges", required=True)
    a.add_argument("--out", required=True)
    ns = ap.parse_args(argv)
    apply(ns.bake, ns.nudges, ns.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
