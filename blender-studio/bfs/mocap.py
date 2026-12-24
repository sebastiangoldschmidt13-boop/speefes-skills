"""Motion capture from video to Roblox block rigs and Blender.

    python -m bfs.mocap capture <video> --out pose.json [--f0 0 --f1 N] [--every 1] [--fps 24] [--people 1]
    python -m bfs.mocap retarget pose.json --rig r15|r6 --out clip.json [--track 0] [--bake-npz ACTOR]
    python -m bfs.mocap blender clip.json --out clip.blend [--bvh clip.bvh]
    python -m bfs.mocap report clip.json            (the quality numbers of a retargeted clip)

capture   MediaPipe pose (the model file that sits in ../vision-models, or --model) on every sampled frame. Hard cuts
          are found from the picture and split the track (nothing is smoothed or filled across a cut). Per track: bone
          length outlier rejection, gap filling (short gaps only), temporal smoothing (One Euro or Savitzky-Golay),
          a confidence per joint (MediaPipe visibility; filled joints get 0.25). The raw detections stay in the file.
retarget  per frame, per R15 part, the local rotation from landmark directions (see solve_frame), the root yaw from the
          hip line and the root position from the image. R6 is solved from the R15 pose exactly like fightperf does.
          The clip stores the same numbers fightperf bakes (root pos/quat, one local quaternion w,x,y,z per part), so
          `clip_to_bake_arrays` gives the `pos__/quat__/loc__` arrays that a bake.npz holds.
blender   an armature of the R15 layout (bone rest frames world-aligned like the Motor6D joints), block meshes skinned
          to it, every frame keyed; and/or a BVH text file (Z up, +Y forward, studs).

Axes are Blender's: Z up, the character faces +Y, +X is the character's right (see bfs.fightrig). The capture camera is
taken to look along +Y with +X on the right of the frame, so a person facing the camera has yaw 180.
Quality numbers (retarget prints them, `report` repeats them): 2D reprojection error of the rig joints against the
landmarks (in torso lengths), the same with the capture's own bone lengths (separates rotation error from R15
proportions), bone direction error in degrees, and jitter (mean angular acceleration, deg/frame^2) before and after
smoothing.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))
from bfs import fightrig as FR  # noqa: E402

POSE_SCHEMA = "bs.mocap.pose.v1"
CLIP_SCHEMA = "bs.mocap.clip.v1"
D = math.radians

# MediaPipe pose landmark indices
NOSE, L_EAR, R_EAR = 0, 7, 8
L_SHO, R_SHO, L_ELB, R_ELB, L_WRI, R_WRI = 11, 12, 13, 14, 15, 16
L_PIN, R_PIN, L_IDX, R_IDX = 17, 18, 19, 20
L_HIP, R_HIP, L_KNE, R_KNE, L_ANK, R_ANK = 23, 24, 25, 26, 27, 28
L_HEE, R_HEE, L_TOE, R_TOE = 29, 30, 31, 32
NLM = 33
# the joints that are compared and drawn: (name, landmark)
JOINT_LM = {"LeftShoulder": L_SHO, "RightShoulder": R_SHO, "LeftElbow": L_ELB, "RightElbow": R_ELB,
            "LeftWrist": L_WRI, "RightWrist": R_WRI, "LeftHip": L_HIP, "RightHip": R_HIP, "LeftKnee": L_KNE,
            "RightKnee": R_KNE, "LeftAnkle": L_ANK, "RightAnkle": R_ANK}
# bones for the capture's own lengths: (a landmark, b landmark)
BONES = [(L_SHO, L_ELB), (L_ELB, L_WRI), (R_SHO, R_ELB), (R_ELB, R_WRI), (L_HIP, L_KNE), (L_KNE, L_ANK),
         (R_HIP, R_KNE), (R_KNE, R_ANK), (L_SHO, R_SHO), (L_HIP, R_HIP)]

R15_TORSO = 1.763            # studs from the hip centre to the shoulder centre (UpperTorso pivot z 1.413 + 0.35)
PART_ORDER = FR.R15_ORDER
PARENT = {p: FR.R15[p][0] for p in FR.R15_ORDER}

DEFAULTS = {"smooth": "oneeuro", "mincutoff": 1.5, "beta": 0.5, "dcutoff": 1.0, "savgol_window": 7, "savgol_poly": 2,
            "vis_min": 0.5, "max_gap_s": 0.5, "filled_conf": 0.25, "bone_tol": (0.55, 1.6),
            "quat_mincutoff": 3.0, "quat_beta": 8.0, "cut_thr": 50.0, "depth_fix": False}


# ----------------------------------------------------------------------------------------------- rotation helpers
def unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else None


def frame_zx(z, x):
    """Right-handed frame (columns x, y, z) with the given z axis and the x axis made perpendicular to it."""
    x = x - z * float(x @ z)
    n = np.linalg.norm(x)
    if n < 1e-6:
        return None
    x = x / n
    return np.stack([x, np.cross(z, x), z], axis=1)


def rx(a):
    return FR.rx(a)


def quats_to_mats(Q):
    """(N,4) w,x,y,z -> (N,3,3)."""
    Q = np.asarray(Q, float)
    w, x, y, z = Q[:, 0], Q[:, 1], Q[:, 2], Q[:, 3]
    M = np.empty((len(Q), 3, 3))
    M[:, 0, 0] = 1 - 2 * (y * y + z * z)
    M[:, 0, 1] = 2 * (x * y - z * w)
    M[:, 0, 2] = 2 * (x * z + y * w)
    M[:, 1, 0] = 2 * (x * y + z * w)
    M[:, 1, 1] = 1 - 2 * (x * x + z * z)
    M[:, 1, 2] = 2 * (y * z - x * w)
    M[:, 2, 0] = 2 * (x * z - y * w)
    M[:, 2, 1] = 2 * (y * z + x * w)
    M[:, 2, 2] = 1 - 2 * (x * x + y * y)
    return M


def mats_to_quats(M):
    return np.array([FR.mat_to_quat(m) for m in M]) if len(M) else np.zeros((0, 4))


def qmul(a, b):
    aw, ax, ay, az = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    bw, bx, by, bz = b[..., 0], b[..., 1], b[..., 2], b[..., 3]
    return np.stack([aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw], axis=-1)


def qinv(q):
    return q * np.array([1.0, -1, -1, -1])


def q_rotvec(q):
    """Rotation vector (radians) of unit quaternions (..., 4), shortest way round."""
    q = np.where(q[..., :1] < 0, -q, q)
    v = q[..., 1:]
    s = np.linalg.norm(v, axis=-1, keepdims=True)
    ang = 2 * np.arctan2(s, q[..., :1])
    return np.where(s > 1e-9, v / np.maximum(s, 1e-12) * ang, 2 * v)


def q_continuous(q):
    q = np.array(q, float, copy=True)
    for i in range(1, len(q)):
        if float(q[i] @ q[i - 1]) < 0:
            q[i] = -q[i]
    return q


def q_continuous_masked(q, valid):
    """Like q_continuous, but only the valid rows take part: each is flipped towards the last valid one before it."""
    q = np.array(q, float, copy=True)
    last = None
    for i in range(len(q)):
        if not valid[i]:
            continue
        if last is not None and float(q[i] @ last) < 0:
            q[i] = -q[i]
        last = q[i]
    return q


def slerp(a, b, u):
    d = float(a @ b)
    if d < 0:
        b, d = -b, -d
    if d > 0.9995:
        r = a + (b - a) * u
        return r / np.linalg.norm(r)
    th = math.acos(min(1.0, d))
    return (math.sin((1 - u) * th) * a + math.sin(u * th) * b) / math.sin(th)


def angle_between(a, b):
    """Angle (degrees) between vectors a and b, row-wise."""
    na = np.linalg.norm(a, axis=-1)
    nb = np.linalg.norm(b, axis=-1)
    c = np.einsum("...i,...i->...", a, b) / np.maximum(na * nb, 1e-12)
    return np.degrees(np.arccos(np.clip(c, -1, 1)))


# ----------------------------------------------------------------------------------------------- batch forward kinematics
def fk_batch(rig, loc, root_pos, root_quat):
    """FK for a whole clip at once. loc {part: (N,4) quats}; returns {part: (R (N,3,3), pivot (N,3), centre (N,3))} and
    'HumanoidRootPart'. Same result as bfs.fightrig.fk frame by frame."""
    parts, order, _ = FR.RIGS[rig]
    root_pos = np.asarray(root_pos, float)
    Rr = quats_to_mats(root_quat)
    out = {"HumanoidRootPart": (Rr, root_pos, root_pos)}
    for p in order:
        parent, _, pivot, centre, _ = parts[p]
        Rp, pp, _ = out[parent]
        ppiv = np.zeros(3) if parent == "HumanoidRootPart" else np.array(parts[parent][2])
        wpiv = pp + np.einsum("nij,j->ni", Rp, np.array(pivot) - ppiv)
        Rw = np.einsum("nij,njk->nik", Rp, quats_to_mats(loc[p]))
        wc = wpiv + np.einsum("nij,j->ni", Rw, np.array(centre) - np.array(pivot))
        out[p] = (Rw, wpiv, wc)
    return out


R15_JOINT_PART = {"LeftShoulder": "LeftUpperArm", "RightShoulder": "RightUpperArm", "LeftElbow": "LeftLowerArm",
                  "RightElbow": "RightLowerArm", "LeftWrist": "LeftHand", "RightWrist": "RightHand",
                  "LeftHip": "LeftUpperLeg", "RightHip": "RightUpperLeg", "LeftKnee": "LeftLowerLeg",
                  "RightKnee": "RightLowerLeg", "LeftAnkle": "LeftFoot", "RightAnkle": "RightFoot"}
# limb segments: (part whose z axis is the bone, near joint, far joint, rest length in studs along the part axis)
LIMB_SEGMENTS = [(part, a, b, abs(FR.R15[child][2][2] - FR.R15[part][2][2]))
                 for part, a, b, child in (("LeftUpperArm", "LeftShoulder", "LeftElbow", "LeftLowerArm"),
                                           ("LeftLowerArm", "LeftElbow", "LeftWrist", "LeftHand"),
                                           ("RightUpperArm", "RightShoulder", "RightElbow", "RightLowerArm"),
                                           ("RightLowerArm", "RightElbow", "RightWrist", "RightHand"),
                                           ("LeftUpperLeg", "LeftHip", "LeftKnee", "LeftLowerLeg"),
                                           ("LeftLowerLeg", "LeftKnee", "LeftAnkle", "LeftFoot"),
                                           ("RightUpperLeg", "RightHip", "RightKnee", "RightLowerLeg"),
                                           ("RightLowerLeg", "RightKnee", "RightAnkle", "RightFoot"))]


def joint_positions(world):
    """{joint name: (N,3)}: shoulders and hips are the rig's pivots; every other joint is walked down the limb along the
    block axes (R15's upper arm pivots sit 0.5 stud off the arm's axis, the visible arm hangs on the axis), so a bone's
    direction is the direction of its block, which is what the retarget matches to the landmarks."""
    jp = {"LeftShoulder": world["LeftUpperArm"][1], "RightShoulder": world["RightUpperArm"][1],
          "LeftHip": world["LeftUpperLeg"][1], "RightHip": world["RightUpperLeg"][1]}
    for part, a, b, ln in LIMB_SEGMENTS:
        jp[b] = jp[a] + world[part][0][:, :, 2] * -ln
    return jp


def bone_axis(world, part):
    """Direction (N,3) of a block's long axis (hanging down at rest)."""
    return -world[part][0][:, :, 2]


# ----------------------------------------------------------------------------------------------- filters
def one_euro(x, fps, mincutoff, beta, dcutoff=1.0):
    """One Euro filter over rows of x (N, D); the speed that raises the cutoff is the norm over D."""
    x = np.asarray(x, float)
    y = np.empty_like(x)
    if len(x) == 0:
        return y
    dt = 1.0 / fps

    def alpha(fc):
        return 1.0 / (1.0 + (1.0 / (2 * math.pi * fc)) / dt)

    y[0] = x[0]
    dxh = np.zeros(x.shape[1])
    ad = alpha(dcutoff)
    for i in range(1, len(x)):
        d = (x[i] - x[i - 1]) / dt
        dxh = ad * d + (1 - ad) * dxh
        a = alpha(mincutoff + beta * float(np.linalg.norm(dxh)))
        y[i] = a * x[i] + (1 - a) * y[i - 1]
    return y


def _runs(mask):
    """[(a, b)) of consecutive True."""
    out, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def smooth_array(x, fps, how, scale, prm):
    """x (N, D) with NaN rows allowed; filtered run by run. scale = the length that makes the speeds comparable."""
    out = np.array(x, float, copy=True)
    ok = np.isfinite(x).all(axis=1)
    for a, b in _runs(ok):
        seg = x[a:b] / scale
        if how == "oneeuro":
            out[a:b] = one_euro(seg, fps, prm["mincutoff"], prm["beta"], prm["dcutoff"]) * scale
        elif how == "savgol":
            from scipy.signal import savgol_filter
            w = int(prm["savgol_window"]) | 1
            if b - a >= w:
                out[a:b] = savgol_filter(seg, w, int(prm["savgol_poly"]), axis=0, mode="interp") * scale
    return out


def smooth_quats(q, valid, fps, mincutoff, beta, cuts=()):
    """One Euro on sign-continuous quaternions, run by run over the valid frames (a cut ends a run)."""
    out = np.array(q, float, copy=True)
    v = np.array(valid, bool, copy=True)
    runs = []
    for a, b in _runs(v):
        cs = [a] + [c for c in sorted(set(cuts)) if a < c < b] + [b]
        runs += list(zip(cs[:-1], cs[1:]))
    for a, b in runs:
        seg = q_continuous(q[a:b])
        f = one_euro(seg, fps, mincutoff, beta, 1.0)
        out[a:b] = f / np.linalg.norm(f, axis=1, keepdims=True)
    return out


# ----------------------------------------------------------------------------------------------- pose files
def _pack(a):
    """numpy -> nested lists, NaN -> None, rounded (a frame that is all NaN becomes None)."""
    a = np.asarray(a)
    if a.dtype == bool:
        return a.astype(int).tolist()
    a = np.round(a.astype(float), 4)
    out = []
    for fr in a:
        if np.isnan(fr).all():
            out.append(None)
        else:
            out.append(np.where(np.isnan(fr), None, fr).tolist())
    return out


def _unpack(rows, shape):
    a = np.full((len(rows),) + shape, np.nan, np.float32)
    for i, r in enumerate(rows):
        if r is not None:
            a[i] = np.array(r, np.float32).reshape(shape)  # None entries become NaN
    return a


def _unpack_none(rows, shape):
    a = np.full((len(rows),) + shape, np.nan, np.float32)
    for i, r in enumerate(rows):
        if r is None:
            continue
        a[i] = np.array([[np.nan if v is None else v for v in joint] for joint in r], np.float32).reshape(shape)
    return a


def load_pose(path_or_dict):
    """-> dict with numpy arrays: tracks[i] = {lm (N,33,3: x,y,vis), world (N,33,3), conf (N,33), filled (N,33),
    raw_lm, raw_world}. Also reads the old bfs refpose json {frame: [[33 x (x, y, vis)] per person]} (2D only)."""
    d = path_or_dict if isinstance(path_or_dict, dict) else json.loads(Path(path_or_dict).read_text(encoding="utf-8"))
    if d.get("schema") != POSE_SCHEMA:
        d = _from_refpose(d)
    d = dict(d)
    tracks = []
    for t in d["tracks"]:
        tr = {}
        for k in ("lm", "world", "raw_lm", "raw_world"):
            if t.get(k) is not None:
                tr[k] = _unpack_none(t[k], (NLM, 3))
        tr["conf"] = _unpack_none(t["conf"], (NLM, 1))[..., 0] if t.get("conf") is not None else None
        tr["filled"] = _unpack_none(t["filled"], (NLM, 1))[..., 0] > 0.5 if t.get("filled") is not None else None
        tracks.append(tr)
    d["tracks"] = tracks
    return d


def _from_refpose(raw, fps=24.0, size=(1920, 1080)):
    keys = sorted(int(k) for k in raw)
    step = min(np.diff(keys)) if len(keys) > 1 else 1
    frames = list(range(keys[0], keys[-1] + 1, int(step)))
    lm = []
    for f in frames:
        p = raw.get(str(f)) or raw.get(f)
        lm.append(None if not p else p[0])
    return {"schema": POSE_SCHEMA, "source": "refpose", "fps": fps / step, "src_fps": fps, "size": list(size), "step": int(step),
            "frames": frames, "cuts": [], "tracks": [{"lm": lm, "world": [None] * len(frames), "conf": None, "filled": None}],
            "params": {"2d_only": True}}


def save_pose(pose, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(pose, separators=(",", ":")), encoding="utf-8")


# ----------------------------------------------------------------------------------------------- gap fill + outliers
def _fill_gaps(x, ok, max_gap):
    """Linear fill of short gaps (and hold at the ends) in x (N, D) where ok is False. Returns (x, filled mask)."""
    x = x.copy()
    n = len(x)
    filled = np.zeros(n, bool)
    idx = np.flatnonzero(ok)
    if len(idx) == 0:
        return x, filled
    i = 0
    while i < n:
        if ok[i]:
            i += 1
            continue
        j = i
        while j < n and not ok[j]:
            j += 1
        gap = j - i
        lo, hi = (i - 1 if i > 0 else None), (j if j < n else None)
        if gap <= max_gap:
            if lo is not None and hi is not None:
                for k in range(i, j):
                    u = (k - lo) / (hi - lo)
                    x[k] = x[lo] * (1 - u) + x[hi] * u
                filled[i:j] = True
            elif lo is not None or hi is not None:
                x[i:j] = x[lo if lo is not None else hi]
                filled[i:j] = True
        i = j
    return x, filled


def _bone_outliers(world, ok, tol):
    """Mark the far joint of a bone whose length leaves [tol0, tol1] x its median as not ok (in place)."""
    for a, b in BONES:
        la = np.linalg.norm(world[:, a] - world[:, b], axis=1)
        good = ok[:, a] & ok[:, b] & np.isfinite(la)
        if good.sum() < 5:
            continue
        med = np.median(la[good])
        bad = good & ((la < med * tol[0]) | (la > med * tol[1]))
        ok[bad, b] = False


LIMB_BONES = [(L_SHO, L_ELB, 0), (L_ELB, L_WRI, 1), (R_SHO, R_ELB, 0), (R_ELB, R_WRI, 1),
              (L_HIP, L_KNE, 2), (L_KNE, L_ANK, 3), (R_HIP, R_KNE, 2), (R_KNE, R_ANK, 3)]


def fix_depth(world):
    """Bone-length constrained depth. world (N,33,3) in MediaPipe axes (x right, y down, z away). The net's depth is its
    weakest output, its x and y are good: every limb bone keeps its (x, y), gets the clip's median length (left and right
    averaged) and takes its depth difference from the length, with the sign the net gave. Returns a new array."""
    w = np.array(world, float, copy=True)
    lens = {}
    for a, b, kind in LIMB_BONES:
        d = np.linalg.norm(w[:, b] - w[:, a], axis=1)
        d = d[np.isfinite(d)]
        if len(d):
            lens.setdefault(kind, []).append(float(np.median(d)))
    if len(lens) < 4:
        return w
    lens = {k: float(np.mean(v)) for k, v in lens.items()}
    for a, b, kind in LIMB_BONES:
        L = lens[kind]
        d = w[:, b] - w[:, a]
        ok = np.isfinite(d).all(axis=1)
        dxy = np.linalg.norm(d[:, :2], axis=1)
        over = ok & (dxy > L * 0.999)
        d[over, :2] *= (L * 0.999 / dxy[over])[:, None]
        dxy = np.linalg.norm(d[:, :2], axis=1)
        sign = np.where(d[:, 2] >= 0, 1.0, -1.0)
        dz = sign * np.sqrt(np.maximum(L * L - dxy * dxy, 0.0))
        d[ok, 2] = dz[ok]
        w[ok, b] = w[ok, a] + d[ok]
    return w


def process_track(lm, world, fps, cuts, params=None, smooth=None):
    """Raw detections -> (lm, world, conf, filled). lm (N,33,3: x, y, vis) in normalised image coordinates, world
    (N,33,3) metres. Cuts (frame indices where a new shot starts) split the clip: nothing crosses one."""
    prm = dict(DEFAULTS, **(params or {}))
    how = smooth or prm["smooth"]
    n = len(lm)
    max_gap = max(1, int(round(prm["max_gap_s"] * fps)))
    vis = lm[..., 2]
    ok2 = np.isfinite(lm[..., 0]) & (np.nan_to_num(vis) >= prm["vis_min"])
    has_world = np.isfinite(world[..., 0]).any()
    okw = np.isfinite(world[..., 0]) & ok2 if has_world else np.zeros_like(ok2)
    if has_world:
        _bone_outliers(world, okw, prm["bone_tol"])
    out_lm, out_w = lm.copy(), world.copy()
    conf = np.where(ok2, np.nan_to_num(vis), 0.0).astype(np.float32)
    filled = np.zeros((n, NLM), bool)
    edges = [0] + [c for c in sorted(set(cuts)) if 0 < c < n] + [n]
    for a, b in zip(edges[:-1], edges[1:]):
        for j in range(NLM):
            for arr, okm, out, nd in ((lm[a:b, j, :2], ok2[a:b, j], out_lm, 2), (world[a:b, j], okw[a:b, j], out_w, 3)):
                if nd == 3 and not has_world:
                    continue
                arr = np.where(okm[:, None], arr, np.nan)
                x, fl = _fill_gaps(arr, okm, max_gap)
                out[a:b, j, :nd] = np.where(np.isfinite(x), x, np.nan)
                if nd == 2:
                    filled[a:b, j] = fl
        if has_world and prm["depth_fix"]:
            out_w[a:b] = fix_depth(out_w[a:b])
        # the shared length for the speed scale: torso, in the units of each signal
        for arr, nd in ((out_lm, 2), (out_w, 3)):
            if nd == 3 and not has_world:
                continue
            sc = _torso_len(arr[a:b, :, :nd])
            if how != "none":
                for j in range(NLM):
                    arr[a:b, j, :nd] = smooth_array(arr[a:b, j, :nd], fps, how, sc, prm)
    # visibility channel of the lm output: confidence, filled joints low
    conf = np.where(filled, np.minimum(conf, prm["filled_conf"]) + 0.0, conf)
    conf = np.where(filled & (conf < prm["filled_conf"]), prm["filled_conf"], conf)
    conf = np.where(np.isfinite(out_lm[..., 0]), conf, 0.0).astype(np.float32)
    out_lm[..., 2] = conf
    return out_lm, out_w, conf, filled


def _torso_len(a):
    """Median shoulder-centre to hip-centre distance of a (N,33,D) array; 1 when it cannot be measured."""
    s = (a[:, L_SHO] + a[:, R_SHO]) / 2
    h = (a[:, L_HIP] + a[:, R_HIP]) / 2
    d = np.linalg.norm(s - h, axis=1)
    d = d[np.isfinite(d) & (d > 1e-6)]
    return float(np.median(d)) if len(d) else 1.0


# ----------------------------------------------------------------------------------------------- capture
def find_model(model=None):
    cands = [model, os.environ.get("BFS_POSE_MODEL"), _REPO.parent / "vision-models" / "pose_landmarker_lite.task",
             _REPO / "data" / "models" / "pose_landmarker_lite.task"]
    for c in cands:
        if c and Path(c).is_file():
            return str(c)
    raise FileNotFoundError("pose_landmarker_lite.task not found: pass --model or set BFS_POSE_MODEL "
                            "(this tool never downloads models)")


class _Tracker:
    """Keeps detections on the same track from frame to frame (nearest hip centre, by size); a cut starts over."""

    def __init__(self, k):
        self.k = k
        self.last = [None] * k

    def reset(self):
        self.last = [None] * self.k

    def step(self, dets):
        """dets: [(centre (2,) px, size px, payload)] -> list of k payloads (None where nothing)."""
        out = [None] * self.k
        free = sorted(range(len(dets)), key=lambda i: -dets[i][1])
        used = set()
        for t in range(self.k):
            if self.last[t] is None:
                continue
            best, bd = None, 1e9
            for i in free:
                if i in used:
                    continue
                d = np.linalg.norm(dets[i][0] - self.last[t][0]) / max(self.last[t][1], 1.0)
                if d < bd:
                    best, bd = i, d
            if best is not None and bd < 1.5:
                out[t] = dets[best][2]
                used.add(best)
                self.last[t] = (dets[best][0], dets[best][1])
        for t in range(self.k):
            if out[t] is not None:
                continue
            for i in free:
                if i not in used:
                    out[t] = dets[i][2]
                    used.add(i)
                    self.last[t] = (dets[i][0], dets[i][1])
                    break
            else:
                self.last[t] = None
        return out


def capture(video, out=None, f0=0, f1=None, every=1, fps=None, model=None, people=1, max_width=960, cuts="auto",
            mode="image", min_conf=0.35, params=None, progress=True, keep_raw=True, smooth=None):
    """Run MediaPipe pose over a video and write the pose json. f0/f1 count frames of the sampling timeline (`fps`,
    default the video's own fps); `every` takes every Nth. Returns the pose dict."""
    import cv2
    import mediapipe as mp

    prm = dict(DEFAULTS, **(params or {}))
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(f"cannot open {video}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    n_src = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    F = float(fps or src_fps)
    total = int(n_src / src_fps * F)
    f1 = total - 1 if f1 is None else min(int(f1), total - 1)
    want = list(range(int(f0), f1 + 1, int(every)))
    src_idx = [min(n_src - 1, int(round(f / F * src_fps))) for f in want]
    eff_fps = F / every
    opts = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=find_model(model)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO if mode == "video" else mp.tasks.vision.RunningMode.IMAGE,
        num_poses=max(2, people), min_pose_detection_confidence=min_conf, min_pose_presence_confidence=min_conf)
    det = mp.tasks.vision.PoseLandmarker.create_from_options(opts)
    tracker = _Tracker(people)
    k = people
    rows = [[] for _ in range(k)]          # per track per sampled frame: (lm (33,3), world (33,3)) or None
    cut_at, prev_small, prev_idx, last_ts = [], None, -1, -1
    cut_score = np.zeros(len(want))
    if src_idx and src_idx[0] > 0:
        cap.set(cv2.CAP_PROP_POS_FRAMES, src_idx[0])
        cur = src_idx[0]
    else:
        cur = 0
    cached = None
    for n, (f, si) in enumerate(zip(want, src_idx)):
        if si != prev_idx:
            while cur < si:
                cap.grab()
                cur += 1
            ok, im = cap.read()
            cur += 1
            if not ok:
                cached = None
                for t in range(k):
                    rows[t].append(None)
                prev_idx = si
                continue
            small = cv2.cvtColor(cv2.resize(im, (32, 18), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
            cut_score[n] = float(np.abs(small - prev_small).mean()) if prev_small is not None else 0.0
            is_cut = cuts == "auto" and prev_small is not None and cut_score[n] > prm["cut_thr"]
            prev_small = small
            if is_cut:
                cut_at.append(n)
                tracker.reset()
            if max_width and im.shape[1] > max_width:
                im = cv2.resize(im, (max_width, int(im.shape[0] * max_width / im.shape[1])), interpolation=cv2.INTER_AREA)
            mpim = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(im, cv2.COLOR_BGR2RGB))
            if mode == "video":
                ts = max(int(f / F * 1000), last_ts + 1)
                last_ts = ts
                r = det.detect_for_video(mpim, ts)
            else:
                r = det.detect(mpim)
            dets = []
            for pi, pl in enumerate(r.pose_landmarks or []):
                lm = np.array([[l.x, l.y, l.visibility] for l in pl], np.float32)
                wd = (np.array([[l.x, l.y, l.z] for l in r.pose_world_landmarks[pi]], np.float32)
                      if r.pose_world_landmarks else np.full((NLM, 3), np.nan, np.float32))
                px = lm[:, :2] * np.array([W, H])
                hip = px[[L_HIP, R_HIP]].mean(0)
                size = float(np.linalg.norm(px[[L_SHO, R_SHO]].mean(0) - hip))
                dets.append((hip, size, (lm, wd)))
            cached = tracker.step(dets)
            prev_idx = si
        for t in range(k):
            rows[t].append(cached[t] if cached else None)
        if progress and n % 100 == 0:
            print(f"[mocap] {n}/{len(want)} frames", file=sys.stderr, flush=True)
    cap.release()
    if cuts not in ("auto", None, "none"):
        cut_at = [int(c) for c in (cuts if isinstance(cuts, (list, tuple)) else str(cuts).split(",")) if str(c).strip()]
    pose = build_pose(rows, eff_fps, cut_at, params=prm, smooth=smooth, keep_raw=keep_raw)
    pose.update({"source": str(video), "src_fps": src_fps, "size": [W, H], "step": int(every), "frames": want,
                 "cuts": cut_at, "mode": mode, "cut_score": [round(float(x), 2) for x in cut_score]})
    if out:
        save_pose(pose, out)
        hit = [sum(1 for r in rows[t] if r is not None) for t in range(k)]
        print(f"[mocap] {len(want)} frames, detections per track {hit}, {len(cut_at)} cuts -> {out}")
    return pose


def build_pose(rows, fps, cuts, params=None, smooth=None, keep_raw=True):
    """rows[track][frame] = (lm, world) or None -> pose dict (processed + raw arrays, packed for json)."""
    tracks = []
    for tr in rows:
        n = len(tr)
        lm = np.full((n, NLM, 3), np.nan, np.float32)
        wd = np.full((n, NLM, 3), np.nan, np.float32)
        for i, r in enumerate(tr):
            if r is not None:
                lm[i], wd[i] = r
        plm, pwd, conf, filled = process_track(lm.copy(), wd.copy(), fps, cuts, params, smooth)
        t = {"lm": _pack(plm), "world": _pack(pwd), "conf": _pack(conf[..., None]), "filled": _pack(filled[..., None])}
        if keep_raw:
            t["raw_lm"], t["raw_world"] = _pack(lm), _pack(wd)
        tracks.append(t)
    return {"schema": POSE_SCHEMA, "fps": fps, "tracks": tracks, "params": {k: v for k, v in (params or {}).items()
                                                                               if k in DEFAULTS}}


def reprocess(pose_in, out=None, cuts=None, cut_thr=None, params=None, smooth=None, bake=None):
    """Run the gap filling / smoothing again over the raw detections of a pose file with other cuts or settings, without
    the video. cuts: a list of sampled-frame indices; bake: a bake dir whose shot starts are the cuts (only right when
    the pose file is sampled at the bake's fps from frame 0); cut_thr: re-threshold the stored cut scores."""
    d = pose_in if isinstance(pose_in, dict) and "tracks" in pose_in and isinstance(pose_in["tracks"][0].get("lm"), np.ndarray)         else load_pose(pose_in)
    prm = dict(DEFAULTS, **(params or {}))
    n = len(d["frames"])
    if bake is not None:
        meta = json.loads((Path(bake) / "bake.json").read_text(encoding="utf-8"))
        starts = {s["f0"] for s in meta["shots"] if s["f0"] > 0}
        cuts = [i for i, f in enumerate(d["frames"]) if i > 0 and f in starts]
    elif cuts is None:
        sc = d.get("cut_score")
        thr = cut_thr if cut_thr is not None else prm["cut_thr"]
        cuts = [i for i in range(1, n) if sc and sc[i] > thr] if sc else list(d.get("cuts", []))
    rows = []
    for tr in d["tracks"]:
        if "raw_lm" not in tr:
            raise ValueError("this pose file has no raw detections (captured with --no-raw)")
        rows.append([(tr["raw_lm"][i], tr["raw_world"][i]) if np.isfinite(tr["raw_lm"][i, :, 0]).any() else None for i in range(n)])
    pose = build_pose(rows, d["fps"], cuts, params=prm, smooth=smooth)
    for k in ("source", "src_fps", "size", "step", "frames", "mode", "cut_score"):
        if k in d:
            pose[k] = d[k]
    pose["cuts"] = [int(c) for c in cuts]
    if out:
        save_pose(pose, out)
        print(f"[mocap] reprocessed {n} frames, {len(cuts)} cuts -> {out}")
    return load_pose(pose)


# ----------------------------------------------------------------------------------------------- retarget
def mp_to_blender(w):
    """MediaPipe world (x right, y down, z away from the camera) -> capture axes (x right, y away, z up)."""
    return np.stack([w[..., 0], w[..., 2], -w[..., 1]], axis=-1)


def _smoothstep(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


S_LO, S_HI = math.sin(D(5)), math.sin(D(20))


def _limb(R_par, d_u, d_l, bend_sign):
    """Upper segment frame and bend angle. The lower segment is a hinge about the upper one's x axis (bend_sign +1: the
    forearm swings to +y like an elbow; -1: to -y like a knee). The upper segment's twist is chosen so that the hinge
    reproduces the lower segment's direction; for a nearly straight limb it falls back to the twist that the parent
    frame gives the shortest swing, so the twist does not spin on noise."""
    du_loc = R_par.T @ d_u
    y0 = R_par @ (FR.align(np.array([0, 0, -1.0]), du_loc) @ np.array([0, 1.0, 0]))
    c = float(d_l @ d_u)
    perp = d_l - c * d_u
    s = float(np.linalg.norm(perp))
    w = _smoothstep((s - S_LO) / (S_HI - S_LO))
    yb = bend_sign * perp / s if s > 1e-6 else y0
    y = (1 - w) * y0 + w * yb
    z = -d_u
    y = y - z * float(y @ z)
    n = np.linalg.norm(y)
    y = y / n if n > 1e-6 else (y0 - z * float(y0 @ z))
    y = y / np.linalg.norm(y)
    x = np.cross(y, z)
    return np.stack([x, y, z], axis=1), math.atan2(s, c)


def _clamp_rot(m, max_deg):
    """Limit the angle of a rotation matrix."""
    q = FR.mat_to_quat(m)
    ang = 2 * math.acos(min(1.0, abs(q[0])))
    if ang <= D(max_deg) or ang < 1e-9:
        return m
    ax = q[1:] / (np.linalg.norm(q[1:]) + 1e-12)
    a = D(max_deg)
    k = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * (k @ k)


def solve_frame(P):
    """P: (33,3) landmarks in capture axes (NaN where unknown) -> (root yaw, {part: world rotation} or None, {part: ok}).
    World rotations are for the rest frame convention of fightrig (identity = limbs hang down, facing +Y)."""
    g = lambda i: P[i]
    need = lambda *ids: all(np.isfinite(P[i]).all() for i in ids)
    ok = {p: False for p in PART_ORDER}
    if not need(L_HIP, R_HIP, L_SHO, R_SHO):
        return None, None, ok
    LH, RH, LS, RS = g(L_HIP), g(R_HIP), g(L_SHO), g(R_SHO)
    pelvis, neck = (LH + RH) / 2, (LS + RS) / 2
    xh = unit(RH - LH)
    spine = unit(neck - pelvis)
    if xh is None or spine is None:
        return None, None, ok
    yaw = math.atan2(xh[1], xh[0])
    Rroot = FR.rz(yaw)
    z_p = unit(0.5 * np.array([0, 0, 1.0]) + 0.5 * spine)
    Rp = frame_zx(z_p if z_p is not None else spine, xh)
    xs = unit(RS - LS)
    Rc = frame_zx(spine, xs) if xs is not None else None
    if Rp is None or Rc is None:
        return None, None, ok
    W = {"LowerTorso": Rp, "UpperTorso": Rc}
    ok["LowerTorso"] = ok["UpperTorso"] = True
    # head: x from the ears, y from the nose
    if need(L_EAR, R_EAR, NOSE):
        ec = (g(L_EAR) + g(R_EAR)) / 2
        xe = unit(g(R_EAR) - g(L_EAR))
        f = g(NOSE) - ec
        if xe is not None:
            f = f - xe * float(f @ xe)
            fu = unit(f)
            if fu is not None:
                z = np.cross(xe, fu)
                Rh = np.stack([xe, fu, z], axis=1)
                if Rh[2, 2] > 0.2:   # head upright-ish; otherwise the nose cue flipped: use the shoulder frame
                    W["Head"] = Rh
                    ok["Head"] = True
    if "Head" not in W:
        W["Head"] = Rc
    for pre, sh, el, wr, hi, kn, an, pin, idx, hee, toe in (
            ("Left", L_SHO, L_ELB, L_WRI, L_HIP, L_KNE, L_ANK, L_PIN, L_IDX, L_HEE, L_TOE),
            ("Right", R_SHO, R_ELB, R_WRI, R_HIP, R_KNE, R_ANK, R_PIN, R_IDX, R_HEE, R_TOE)):
        if need(sh, el, wr):
            du, dl = unit(g(el) - g(sh)), unit(g(wr) - g(el))
            if du is not None and dl is not None:
                Ru, el_ang = _limb(Rc, du, dl, +1)
                Rl = Ru @ rx(el_ang)
                W[pre + "UpperArm"], W[pre + "LowerArm"] = Ru, Rl
                ok[pre + "UpperArm"] = ok[pre + "LowerArm"] = True
                if need(pin, idx):
                    dh = unit((g(pin) + g(idx)) / 2 - g(wr))
                    if dh is not None:
                        local = Rl.T @ dh
                        Rs = _clamp_rot(FR.align(np.array([0, 0, -1.0]), local), 50)
                        W[pre + "Hand"] = Rl @ Rs
                        ok[pre + "Hand"] = True
        if need(hi, kn, an):
            du, dl = unit(g(kn) - g(hi)), unit(g(an) - g(kn))
            if du is not None and dl is not None:
                Ru, kn_ang = _limb(Rp, du, dl, -1)
                Rl = Ru @ rx(-kn_ang)
                W[pre + "UpperLeg"], W[pre + "LowerLeg"] = Ru, Rl
                ok[pre + "UpperLeg"] = ok[pre + "LowerLeg"] = True
                if need(hee, toe):
                    v = Rl.T @ (g(toe) - g(hee))
                    a = max(-D(60), min(D(60), math.atan2(v[2], v[1])))
                    W[pre + "Foot"] = Rl @ rx(a)
                    ok[pre + "Foot"] = True
    return yaw, W, ok


PART_LM = {"LowerTorso": (L_HIP, R_HIP), "UpperTorso": (L_SHO, R_SHO, L_HIP, R_HIP), "Head": (NOSE, L_EAR, R_EAR),
           "LeftUpperArm": (L_SHO, L_ELB), "LeftLowerArm": (L_ELB, L_WRI), "LeftHand": (L_WRI, L_PIN, L_IDX),
           "RightUpperArm": (R_SHO, R_ELB), "RightLowerArm": (R_ELB, R_WRI), "RightHand": (R_WRI, R_PIN, R_IDX),
           "LeftUpperLeg": (L_HIP, L_KNE), "LeftLowerLeg": (L_KNE, L_ANK), "LeftFoot": (L_ANK, L_HEE, L_TOE),
           "RightUpperLeg": (R_HIP, R_KNE), "RightLowerLeg": (R_KNE, R_ANK), "RightFoot": (R_ANK, R_HEE, R_TOE)}


def _root_track(lm, size, cuts, fps):
    """Root position (N,3) in studs from the 2D hip centre, per shot: scale from the torso's pixel length, the floor
    from the lowest foot landmark. Depth (Y) stays 0. Returns (pos, scale per frame)."""
    n = len(lm)
    W, H = size
    px = lm[..., :2] * np.array([W, H], np.float32)
    hip = (px[:, L_HIP] + px[:, R_HIP]) / 2
    sho = (px[:, L_SHO] + px[:, R_SHO]) / 2
    torso = np.linalg.norm(sho - hip, axis=1)
    foot = np.nanmax(np.where(np.isfinite(px[:, [L_ANK, R_ANK, L_HEE, R_HEE, L_TOE, R_TOE], 1]),
                              px[:, [L_ANK, R_ANK, L_HEE, R_HEE, L_TOE, R_TOE], 1], np.nan), axis=1) \
        if n else np.zeros(0)
    pos = np.full((n, 3), np.nan)
    scale = np.full(n, np.nan)
    edges = [0] + [c for c in sorted(set(cuts)) if 0 < c < n] + [n]
    for a, b in zip(edges[:-1], edges[1:]):
        t = torso[a:b]
        t = t[np.isfinite(t) & (t > 1)]
        if len(t) == 0:
            continue
        s = float(np.percentile(t, 75)) / R15_TORSO          # px per stud
        fl = foot[a:b]
        fl = fl[np.isfinite(fl)]
        floor = float(np.percentile(fl, 90)) if len(fl) else float(np.nanmax(hip[a:b, 1]))
        scale[a:b] = s
        pos[a:b, 0] = (hip[a:b, 0] - W / 2) / s
        pos[a:b, 2] = (floor - hip[a:b, 1]) / s + 0.35
    return pos, scale


def fill_rows(arr, valid, max_gap, cuts=()):
    """Hold/interpolate rows of arr (N, D) where valid is False (short gaps), shot by shot (cuts are the frame indices
    that start a shot); returns (arr, still-invalid mask)."""
    n = len(arr)
    edges = [0] + [c for c in sorted(set(cuts)) if 0 < c < n] + [n]
    out = np.where(valid[:, None], arr, np.nan)
    fl = np.zeros(n, bool)
    for a, b in zip(edges[:-1], edges[1:]):
        out[a:b], fl[a:b] = _fill_gaps(out[a:b], valid[a:b], max_gap)
    return out, ~(valid | fl)


def retarget_track(track, pose, rig="r15", params=None, use="smoothed", smooth_quat=True):
    """One track of a pose file -> clip dict. use 'smoothed' (processed arrays) or 'raw' (raw, gaps filled only)."""
    prm = dict(DEFAULTS, **(params or {}))
    fps = pose["fps"]
    key_lm, key_w = ("lm", "world") if use == "smoothed" or "raw_lm" not in track else ("raw_lm", "raw_world")
    lm, wd = track[key_lm], track[key_w]
    n = len(lm)
    if use != "smoothed" and "raw_lm" in track:   # raw: only fill the gaps
        lm, wd, _, _ = process_track(lm.copy(), wd.copy(), fps, pose.get("cuts", []), params, "none")
    cuts = pose.get("cuts", [])
    has_world = np.isfinite(wd[..., 0]).any()
    if has_world:
        P = mp_to_blender(wd)
    else:   # 2D only (refpose files): image plane as the world, no depth
        P = np.stack([lm[..., 0] * pose["size"][0], np.zeros_like(lm[..., 0]), -lm[..., 1] * pose["size"][1]], axis=-1)
        P = P / max(_torso_len(P), 1e-6) * 0.5
    yaw = np.full(n, np.nan)
    Wf = [None] * n
    okp = {p: np.zeros(n, bool) for p in PART_ORDER}
    for i in range(n):
        y, Wi, oki = solve_frame(P[i])
        if Wi is None:
            continue
        yaw[i], Wf[i] = y, Wi
        for p in PART_ORDER:
            okp[p][i] = oki[p] and p in Wi
    max_gap = max(1, int(round(prm["max_gap_s"] * fps)))
    valid = np.isfinite(yaw)
    # yaw: unwrap, fill
    yu = np.unwrap(np.where(valid, yaw, 0.0))
    yu_f, _ = fill_rows(np.where(valid, yu, np.nan)[:, None], valid, max_gap, cuts)
    yaw_f = yu_f[:, 0]
    root_pos, scale = _root_track(lm, pose["size"], cuts, fps)
    root_pos[:, 1] = 0.0
    rvalid = np.isfinite(root_pos).all(axis=1) & np.isfinite(yaw_f)
    rp_f, _ = fill_rows(root_pos, np.isfinite(root_pos).all(axis=1), max_gap, cuts)
    # root rotation and locals
    root_q = np.tile([1.0, 0, 0, 0], (n, 1))
    for i in range(n):
        if np.isfinite(yaw_f[i]):
            root_q[i] = FR.mat_to_quat(FR.rz(yaw_f[i]))
    root_q = q_continuous(root_q)
    loc = {p: np.tile([1.0, 0, 0, 0], (n, 1)) for p in PART_ORDER}
    conf = {p: np.zeros(n, np.float32) for p in PART_ORDER}
    cf = track["conf"] if track.get("conf") is not None else np.where(np.isfinite(lm[..., 0]), 1.0, 0.0)
    for i in range(n):
        Wi = Wf[i]
        if Wi is None or not np.isfinite(yaw_f[i]):
            continue
        Rroot = FR.rz(yaw_f[i])
        for p in PART_ORDER:
            if not okp[p][i]:
                continue
            Rpar = Rroot if PARENT[p] == "HumanoidRootPart" else Wi.get(PARENT[p])
            if Rpar is None:
                continue
            loc[p][i] = FR.mat_to_quat(Rpar.T @ Wi[p])
            ids = PART_LM[p]
            conf[p][i] = float(np.min(cf[i, list(ids)]))
    out_loc, out_conf = {}, {}
    for p in PART_ORDER:
        v = okp[p] & np.isfinite(yaw_f)
        q, still_bad = fill_rows(q_continuous_masked(loc[p], v), v, max_gap, cuts)
        q = q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-9)
        q = np.where(np.isfinite(q).all(axis=1, keepdims=True), q, np.array([1.0, 0, 0, 0]))
        good = ~still_bad
        if smooth_quat and use == "smoothed":
            q = smooth_quats(q, good, fps, prm["quat_mincutoff"], prm["quat_beta"], cuts)
        out_loc[p] = q_continuous(q)
        out_conf[p] = np.where(v, conf[p], 0.0).astype(np.float32)
    clip = {"schema": CLIP_SCHEMA, "rig": "r15", "fps": fps, "frames": n, "axes": "blender: Z up, character faces +Y, +X right; studs",
            "source": pose.get("source"), "frame_index": pose.get("frames"), "cuts": list(cuts),
            "root_pos": rp_f, "root_quat": root_q, "parts": out_loc, "conf": out_conf, "valid": None,
            "scale_px_per_stud": scale}
    clip["valid"] = rvalid & okp["UpperTorso"]
    if rig == "r6":
        clip = clip_to_r6(clip)
    return clip


def clip_to_r6(clip):
    """R15 clip -> R6 clip, the same way fightperf solves R6 from the R15 pose."""
    n = clip["frames"]
    parts = {p: np.tile([1.0, 0, 0, 0], (n, 1)) for p in FR.R6_ORDER}
    for i in range(n):
        local15 = {p: FR.quat_to_mat(clip["parts"][p][i]) for p in PART_ORDER}
        Rr = FR.quat_to_mat(clip["root_quat"][i])
        l6 = FR.solve_r6(local15, Rr)
        for p in FR.R6_ORDER:
            parts[p][i] = FR.mat_to_quat(l6[p])
    for p in parts:
        parts[p] = q_continuous(parts[p])
    out = dict(clip)
    out["rig"] = "r6"
    out["parts"] = parts
    out["parts15"] = clip["parts"]
    out["conf"] = {p: clip["conf"].get("UpperTorso" if p == "Torso" else {"Left Arm": "LeftUpperArm", "Right Arm": "RightUpperArm",
                                                                         "Left Leg": "LeftUpperLeg", "Right Leg": "RightUpperLeg",
                                                                         "Head": "Head"}[p]) for p in FR.R6_ORDER}
    # the R6 root sits at the R6 hip height: shift the root by the difference of the rigs' root heights
    rp = np.array(clip["root_pos"], float)
    rp[:, 2] += FR.R6_HRP_Z - FR.R15_HRP_Z
    out["root_pos"] = rp
    return out


# ----------------------------------------------------------------------------------------------- clip io
def clip_to_json(clip):
    d = {k: v for k, v in clip.items() if k not in ("root_pos", "root_quat", "parts", "parts15", "conf", "valid", "scale_px_per_stud")}
    d["root"] = {"pos": np.round(clip["root_pos"], 4).tolist(), "quat": np.round(clip["root_quat"], 5).tolist()}
    d["parts"] = {p: np.round(q, 5).tolist() for p, q in clip["parts"].items()}
    d["conf"] = {p: np.round(c, 2).tolist() for p, c in clip["conf"].items()}
    d["valid"] = [int(v) for v in clip["valid"]]
    if clip.get("metrics") is not None:
        d["metrics"] = clip["metrics"]
    return d


def save_clip(clip, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(clip_to_json(clip), separators=(",", ":")), encoding="utf-8")


def load_clip(path_or_dict):
    d = path_or_dict if isinstance(path_or_dict, dict) else json.loads(Path(path_or_dict).read_text(encoding="utf-8"))
    if d.get("schema") != CLIP_SCHEMA:
        raise ValueError(f"not a {CLIP_SCHEMA} file")
    c = dict(d)
    c["root_pos"] = np.array(d["root"]["pos"], float)
    c["root_quat"] = np.array(d["root"]["quat"], float)
    c["parts"] = {p: np.array(q, float) for p, q in d["parts"].items()}
    c["conf"] = {p: np.array(q, np.float32) for p, q in d.get("conf", {}).items()}
    c["valid"] = np.array(d.get("valid", [1] * d["frames"]), bool)
    return c


def clip_to_bake_arrays(clip, actor="M"):
    """The arrays a bake.npz holds for one actor of this clip (same names and layout as bfs.fightperf.bake)."""
    r = clip["rig"]
    a = {f"vis__{actor}": np.asarray(clip["valid"], bool),
         f"pos__{actor}__{r}": np.asarray(clip["root_pos"], np.float32),
         f"quat__{actor}__{r}": np.asarray(clip["root_quat"], np.float32)}
    for p, q in clip["parts"].items():
        a[f"loc__{actor}__{r}__{p}"] = np.asarray(q, np.float32)
    return a


def clip_from_bake(bake_dir, actor, rig="r15"):
    """The inverse: a clip out of a bake directory (used for tests, and so moveid reads both the same way)."""
    z = np.load(Path(bake_dir) / "bake.npz")
    meta = json.loads((Path(bake_dir) / "bake.json").read_text(encoding="utf-8"))
    n = meta["frames"]
    clip = {"schema": CLIP_SCHEMA, "rig": rig, "fps": meta["fps"], "frames": n, "axes": "blender", "source": str(bake_dir),
            "cuts": [s["f0"] for s in meta["shots"] if s["f0"] > 0], "root_pos": z[f"pos__{actor}__{rig}"].astype(float),
            "root_quat": z[f"quat__{actor}__{rig}"].astype(float),
            "parts": {p: z[f"loc__{actor}__{rig}__{p}"].astype(float) for p in FR.RIGS[rig][1]},
            "conf": {p: np.ones(n, np.float32) for p in FR.RIGS[rig][1]}, "valid": z[f"vis__{actor}"].astype(bool)}
    return clip


# ----------------------------------------------------------------------------------------------- quality numbers
def jitter(q, fps=None, valid=None, cuts=()):
    """Mean angular acceleration of one rotation track in deg/frame^2: |rv(t+1) - rv(t)| with rv(t) the rotation
    vector from q(t) to q(t+1) in the parent frame."""
    q = q_continuous(np.asarray(q, float))
    if len(q) < 3:
        return 0.0
    dq = qmul(q[1:], qinv(q[:-1]))
    rv = np.degrees(q_rotvec(dq))
    acc = np.linalg.norm(rv[1:] - rv[:-1], axis=1)
    keep = np.ones(len(acc), bool)
    if valid is not None:
        v = np.asarray(valid, bool)
        keep &= v[:-2] & v[1:-1] & v[2:]
    for c in cuts:               # an acceleration window of frames t, t+1, t+2 may not straddle a cut
        lo, hi = max(0, c - 2), min(len(acc), c)
        keep[lo:hi] = False
    acc = acc[keep]
    return float(acc.mean()) if len(acc) else 0.0


def clip_jitter(clip, parts=None):
    names = parts or [p for p in clip["parts"]]
    vals = [jitter(clip["parts"][p], valid=clip["valid"], cuts=clip.get("cuts", ())) for p in names]
    return float(np.mean(vals))


def reproject_errors(clip, track, pose, conf_min=0.5, use_world=True):
    """Compare the clip's rig against the landmarks it came from.
    err2d     mean 2D distance (torso lengths) of the rig joints, projected along the camera axis (+Y), the hip centre as anchor,
              one scale per frame fitted to the torso's pixel length, to the 2D landmark joints.
    err2d_lm  the same with the capture's own bone lengths (the chain's world rotations walk the landmark bones), which
              leaves only the rotation error.
    dir_deg   mean angle between each limb bone of the rig and of the landmarks (3D, capture axes)."""
    n = clip["frames"]
    lm, wd = track["lm"], track["world"]
    if not np.isfinite(wd[..., 0]).any():
        return {"err2d": None, "err2d_lm": None, "dir_deg": None, "frames": 0}
    P = mp_to_blender(wd)
    world = fk_batch("r15", clip["parts"], clip["root_pos"], clip["root_quat"])
    jp = joint_positions(world)
    conf = track["conf"] if track.get("conf") is not None else np.ones(lm.shape[:2])
    scale = np.asarray(clip.get("scale_px_per_stud", np.full(n, np.nan)), float)
    W, H = pose["size"]
    e2, e2lm, de = [], [], []
    hip_px = ((lm[:, L_HIP, :2] + lm[:, R_HIP, :2]) / 2) * np.array([W, H])
    rig_hip = (jp["LeftHip"] + jp["RightHip"]) / 2
    # limb bones, rig vs landmark
    for part, ja, jb, _ in LIMB_SEGMENTS:
        la, lb = JOINT_LM[ja], JOINT_LM[jb]
        db = bone_axis(world, part)
        dl = P[:, lb] - P[:, la]
        good = clip["valid"] & np.isfinite(dl).all(axis=1) & (conf[:, la] >= conf_min) & (conf[:, lb] >= conf_min)
        if good.any():
            de.append(angle_between(db[good], dl[good]))
    sho_px = ((lm[:, L_SHO, :2] + lm[:, R_SHO, :2]) / 2) * np.array([W, H])
    lm_tor = np.linalg.norm(sho_px - hip_px, axis=1)
    rig_sho = (jp["LeftShoulder"] + jp["RightShoulder"]) / 2
    rig_tor = np.linalg.norm(np.stack([(rig_sho - rig_hip)[:, 0], (rig_sho - rig_hip)[:, 2]], axis=1), axis=1)
    frames_ok = clip["valid"] & np.isfinite(lm_tor) & (lm_tor > 1) & (rig_tor > 0.4)
    s_fit = np.where(frames_ok, lm_tor / np.maximum(rig_tor, 1e-6), np.nan)    # px per stud, per frame, torso fitted
    # length-matched joints: walk the landmark's own bone lengths along the rig's block axes
    k_all = R15_TORSO / np.maximum(np.linalg.norm((P[:, L_SHO] + P[:, R_SHO]) / 2 - (P[:, L_HIP] + P[:, R_HIP]) / 2, axis=1), 1e-9)
    pos_lm = {j: jp[j] for j in ("LeftShoulder", "RightShoulder", "LeftHip", "RightHip")}
    for part, ja, jb, _ in LIMB_SEGMENTS:
        la, lb = JOINT_LM[ja], JOINT_LM[jb]
        blen = np.linalg.norm(P[:, lb] - P[:, la], axis=1) * k_all
        pos_lm[jb] = pos_lm[ja] + bone_axis(world, part) * blen[:, None]
    for i in np.flatnonzero(frames_ok):
        for jn, li in JOINT_LM.items():
            if conf[i, li] < conf_min or not np.isfinite(lm[i, li, :2]).all():
                continue
            target = lm[i, li, :2] * np.array([W, H])
            for store, pos in ((e2, jp), (e2lm, pos_lm)):
                p = pos[jn][i] - rig_hip[i]
                if not np.isfinite(p).all():
                    continue
                proj = np.array([p[0], -p[2]]) * s_fit[i] + hip_px[i]
                store.append(np.linalg.norm(proj - target) / lm_tor[i])
    return {"err2d": float(np.mean(e2)) if e2 else None, "err2d_lm": float(np.mean(e2lm)) if e2lm else None,
            "dir_deg": float(np.mean(np.concatenate(de))) if de else None, "frames": int(frames_ok.sum())}


def quality(pose, track_i=0, rig="r15", params=None):
    """Retarget twice (landmarks raw with gaps filled, and processed) and report the numbers side by side. Each is
    measured against the processed landmarks and against the raw detections (`*_raw`: what the tracker saw, the
    honest fidelity of the final clip). Returns (clip of the processed track with its metrics, metrics dict)."""
    track = pose["tracks"][track_i]
    clip = retarget_track(track, pose, rig="r15", params=params, use="smoothed")
    m = {"frames": clip["frames"], "valid_frames": int(clip["valid"].sum()), "fps": clip["fps"]}
    raw_track = None
    if "raw_lm" in track:
        rl = track["raw_lm"]
        raw_track = dict(track, lm=rl, world=track["raw_world"], conf=np.nan_to_num(rl[..., 2]))
    after = reproject_errors(clip, track, pose)
    m["after"] = {**after, "jitter_deg_per_frame2": clip_jitter(clip)}
    if raw_track is not None:
        r = reproject_errors(clip, raw_track, pose)
        m["after"].update({"err2d_raw": r["err2d"], "dir_raw_deg": r["dir_deg"]})
        raw = retarget_track(track, pose, rig="r15", params=params, use="raw", smooth_quat=False)
        before = reproject_errors(raw, track, pose)
        m["before"] = {**before, "jitter_deg_per_frame2": clip_jitter(raw)}
        r = reproject_errors(raw, raw_track, pose)
        m["before"].update({"err2d_raw": r["err2d"], "dir_raw_deg": r["dir_deg"]})
    clip["metrics"] = m
    return clip, m


# ----------------------------------------------------------------------------------------------- synthetic landmarks
def landmarks_from_clip(clip, actor_cam=None):
    """33 landmarks per frame for an R15 clip, in world axes (N,33,3), studs. The nose, ears, hand and foot points are
    placed on the blocks (the face is on +Y)."""
    n = clip["frames"]
    w = fk_batch("r15", clip["parts"], clip["root_pos"], clip["root_quat"])
    L = np.full((n, NLM, 3), np.nan)
    hc, Rh = w["Head"][2], w["Head"][0]
    L[:, NOSE] = hc + np.einsum("nij,j->ni", Rh, [0, 0.6, -0.05])
    L[:, L_EAR] = hc + np.einsum("nij,j->ni", Rh, [-0.6, 0, 0.05])
    L[:, R_EAR] = hc + np.einsum("nij,j->ni", Rh, [0.6, 0, 0.05])
    jp = joint_positions(w)
    for pre, sx, ids in (("Left", -1, (L_SHO, L_ELB, L_WRI, L_PIN, L_IDX, L_HIP, L_KNE, L_ANK, L_HEE, L_TOE)),
                         ("Right", 1, (R_SHO, R_ELB, R_WRI, R_PIN, R_IDX, R_HIP, R_KNE, R_ANK, R_HEE, R_TOE))):
        sh, el, wr, pin, idx, hi, kn, an, hee, toe = ids
        L[:, sh], L[:, el], L[:, wr] = jp[pre + "Shoulder"], jp[pre + "Elbow"], jp[pre + "Wrist"]
        L[:, hi], L[:, kn], L[:, an] = jp[pre + "Hip"], jp[pre + "Knee"], jp[pre + "Ankle"]
        Rhd = w[pre + "Hand"][0]
        hcn = jp[pre + "Wrist"] + np.einsum("nij,j->ni", Rhd, [0, 0, -0.25])
        L[:, pin] = hcn + np.einsum("nij,j->ni", Rhd, [0.2 * sx, 0, 0])
        L[:, idx] = hcn - np.einsum("nij,j->ni", Rhd, [0.2 * sx, 0, 0])
        Rf = w[pre + "Foot"][0]
        fc = jp[pre + "Ankle"] + np.einsum("nij,j->ni", Rf, [0, 0, -0.1])
        L[:, hee] = fc + np.einsum("nij,j->ni", Rf, [0, -0.45, -0.1])
        L[:, toe] = fc + np.einsum("nij,j->ni", Rf, [0, 0.5, -0.1])
    return L


def synth_pose(bake_dir, actor, f0=0, f1=None, noise=0.01, depth_noise=0.08, drop=0.0, seed=0, every=1,
               size=(1920, 1080), params=None, smooth=None, camera="bake"):
    """Landmarks as a tracker would give them for an actor of a bake, seen through the bake's own camera (so the cuts
    are the bake's shots): 2D landmarks in normalised image coordinates, world landmarks in MediaPipe axes (metres,
    hip centred, x right, y down, z away), Gaussian noise (in torso lengths), random dropped frames/joints.
    Returns (pose dict as `load_pose` gives it, truth) with truth['P'] the noise-free landmarks in capture axes
    (x right, y away, z up, metres) and truth['yaw']."""
    from bfs import fightperf
    rng = np.random.default_rng(seed)
    z = np.load(Path(bake_dir) / "bake.npz")
    meta = json.loads((Path(bake_dir) / "bake.json").read_text(encoding="utf-8"))
    clip = clip_from_bake(bake_dir, actor)
    n_all = clip["frames"]
    f1 = n_all - 1 if f1 is None else min(f1, n_all - 1)
    sel = np.arange(f0, f1 + 1, every)
    Lw = landmarks_from_clip(clip)[sel]
    cp, cq, lens = z["cam_pos"][sel].astype(float), z["cam_quat"][sel].astype(float), z["cam_lens"][sel].astype(float)
    Rc = quats_to_mats(cq)
    k = 0.5 / R15_TORSO                           # metres per stud: a 0.5 m torso
    rows, truthP, yaw = [], np.full((len(sel), NLM, 3), np.nan), np.full(len(sel), np.nan)
    visible = clip["valid"][sel]
    for i, f in enumerate(sel):
        if not visible[i]:
            rows.append(None)
            continue
        pc = np.einsum("ji,nj->ni", Rc[i], Lw[i] - cp[i])     # camera axes: right, up, back
        depth = -pc[:, 2]
        hipc0 = (pc[L_HIP] + pc[R_HIP]) / 2
        ortho_w = 16.0
        hf = fightperf.hfov(lens[i])
        th = math.tan(hf / 2)
        tv = th * size[1] / size[0]
        if camera == "ortho":     # parallel projection: the frame is `ortho_w` studs wide at every depth
            xn = 0.5 + (pc[:, 0] - hipc0[0]) / ortho_w
            yn = 0.5 - (pc[:, 1] - hipc0[1]) / ortho_w * size[0] / size[1]
        else:
            xn = 0.5 + pc[:, 0] / depth / (2 * th)
            yn = 0.5 - pc[:, 1] / depth / (2 * tv)
        hipc = (pc[L_HIP] + pc[R_HIP]) / 2
        rel = (pc - hipc) * k
        wmp = np.stack([rel[:, 0], -rel[:, 1], -rel[:, 2]], axis=1)          # right, down, away
        P = mp_to_blender(wmp)
        truthP[i] = P
        tl2 = float(np.linalg.norm(np.array([xn[L_SHO] + xn[R_SHO] - xn[L_HIP] - xn[R_HIP],
                                             (yn[L_SHO] + yn[R_SHO] - yn[L_HIP] - yn[R_HIP]) * size[1] / size[0]])) / 2)
        lm = np.stack([xn, yn, np.ones(NLM)], axis=1).astype(np.float32)
        wd = wmp.copy()
        lm[:, :2] += rng.normal(0, noise * tl2, (NLM, 2))
        wd += rng.normal(0, noise * 0.5, (NLM, 3)) * np.array([1.0, 1.0, depth_noise / noise if noise else 0.0])
        lm[:, 2] = np.clip(1.0 - np.abs(rng.normal(0, 0.1, NLM)), 0.5, 1.0)
        if rng.random() < drop:
            rows.append(None)
            continue
        lost = rng.random(NLM) < drop * 0.3
        lm[lost] = np.nan
        wd[lost] = np.nan
        rows.append((lm, wd.astype(np.float32)))
    cuts = [int(j) for j in range(1, len(sel)) if int(z["shot_of"][sel[j]]) != int(z["shot_of"][sel[j - 1]])]
    pose = build_pose([rows], 24.0 / every, cuts, params=params, smooth=smooth)
    pose.update({"source": f"synth:{bake_dir}:{actor}", "src_fps": 24.0, "size": list(size), "step": every,
                 "frames": [int(x) for x in sel], "cuts": cuts})
    pose = load_pose(pose)
    for i in range(len(sel)):
        if np.isfinite(truthP[i, L_HIP, 0]):
            xh = truthP[i, R_HIP] - truthP[i, L_HIP]
            yaw[i] = math.atan2(xh[1], xh[0])
    return pose, {"P": truthP, "yaw": yaw, "sel": sel, "clip": clip}


def truth_errors(clip, truth, conf_only_valid=True):
    """Compare a retargeted clip with the noise-free landmarks it should have come from: mean bone direction error in
    degrees (limbs), root yaw error (degrees), and each part's world-rotation error against the noise-free retarget."""
    P = truth["P"]
    world = fk_batch("r15", clip["parts"], clip["root_pos"], clip["root_quat"])
    errs = []
    for part, ja, jb, _ in LIMB_SEGMENTS:
        la, lb = JOINT_LM[ja], JOINT_LM[jb]
        db, dl = bone_axis(world, part), P[:, lb] - P[:, la]
        good = clip["valid"] & np.isfinite(dl).all(axis=1)
        if good.any():
            errs.append(angle_between(db[good], dl[good]))
    yaw_c = np.arctan2(*(_yaw_vec(clip["root_quat"]).T[::-1]))
    dyaw = np.degrees(np.abs(np.angle(np.exp(1j * (yaw_c - truth["yaw"])))))
    good = clip["valid"] & np.isfinite(dyaw)
    return {"dir_deg_mean": float(np.mean(np.concatenate(errs))), "dir_deg_p90": float(np.percentile(np.concatenate(errs), 90)),
            "yaw_deg_mean": float(dyaw[good].mean()), "frames": int(good.sum())}


def _yaw_vec(root_quat):
    R = quats_to_mats(root_quat)
    return R[:, :2, 0]     # the character's right vector (x, y): yaw = atan2(y, x)


# ----------------------------------------------------------------------------------------------- BVH
BVH_CHILDREN = {}
for _p in FR.R15_ORDER:
    BVH_CHILDREN.setdefault(PARENT[_p], []).append(_p)
BVH_END = {"Head": (0.0, 0.0, 1.0), "LeftHand": (0.0, 0.0, -0.3), "RightHand": (0.0, 0.0, -0.3),
           "LeftFoot": (0.0, 0.6, -0.1), "RightFoot": (0.0, 0.6, -0.1)}


def euler_zyx(R):
    """Angles (a, b, c) with R = Rz(a) Ry(b) Rx(c), the order of a BVH 'Zrotation Yrotation Xrotation' joint."""
    b = math.asin(max(-1.0, min(1.0, -R[2, 0])))
    if abs(R[2, 0]) < 0.999999:
        c = math.atan2(R[2, 1], R[2, 2])
        a = math.atan2(R[1, 0], R[0, 0])
    else:
        c = 0.0
        a = math.atan2(-R[0, 1], R[1, 1])
    return a, b, c


def write_bvh(clip, path):
    """BVH of an R15 clip: root HumanoidRootPart (position + rotation), one joint per part, offsets from the rig's
    pivots, Z up and +Y forward, studs. Rotation channels 'Zrotation Yrotation Xrotation' (R = Rz Ry Rx)."""
    if clip["rig"] != "r15":
        raise ValueError("BVH export needs an r15 clip")
    parts = FR.R15
    lines = ["HIERARCHY", "ROOT HumanoidRootPart", "{", "\tOFFSET 0 0 0",
             "\tCHANNELS 6 Xposition Yposition Zposition Zrotation Yrotation Xrotation"]
    order = ["HumanoidRootPart"]

    def emit(name, depth):
        for ch in BVH_CHILDREN.get(name, []):
            pivot = np.array(parts[ch][2])
            ppiv = np.zeros(3) if name == "HumanoidRootPart" else np.array(parts[name][2])
            off = pivot - ppiv
            ind = "\t" * depth
            lines.append(f"{ind}JOINT {ch}")
            lines.append(f"{ind}{{")
            lines.append(f"{ind}\tOFFSET {off[0]:.5f} {off[1]:.5f} {off[2]:.5f}")
            lines.append(f"{ind}\tCHANNELS 3 Zrotation Yrotation Xrotation")
            order.append(ch)
            emit(ch, depth + 1)
            if ch in BVH_END and ch not in BVH_CHILDREN:
                e = BVH_END[ch]
                lines.append(f"{ind}\tEnd Site")
                lines.append(f"{ind}\t{{")
                lines.append(f"{ind}\t\tOFFSET {e[0]:.5f} {e[1]:.5f} {e[2]:.5f}")
                lines.append(f"{ind}\t}}")
            lines.append(f"{ind}}}")

    emit("HumanoidRootPart", 1)
    lines.append("}")
    n = clip["frames"]
    lines += ["MOTION", f"Frames: {n}", f"Frame Time: {1.0 / clip['fps']:.6f}"]
    Rr = quats_to_mats(clip["root_quat"])
    mats = {p: quats_to_mats(clip["parts"][p]) for p in FR.R15_ORDER}
    for i in range(n):
        row = list(clip["root_pos"][i])
        for name in order:
            R = Rr[i] if name == "HumanoidRootPart" else mats[name][i]
            a, b, c = euler_zyx(R)
            row += [math.degrees(a), math.degrees(b), math.degrees(c)]
        lines.append(" ".join(f"{v:.4f}" for v in row))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return order


def read_bvh_rotations(path):
    """Minimal reader for what write_bvh writes: (joint order, root pos (N,3), {joint: (N,3,3) matrices}). For tests."""
    text = Path(path).read_text(encoding="utf-8").splitlines()
    names = [l.split()[1] for l in text if l.strip().startswith(("ROOT", "JOINT"))]
    i = text.index("MOTION")
    n = int(text[i + 1].split()[1])
    rows = np.array([[float(v) for v in l.split()] for l in text[i + 3:i + 3 + n]])
    pos = rows[:, :3]
    mats = {}
    for k, name in enumerate(names):
        a, b, c = (np.radians(rows[:, 3 + 3 * k + j]) for j in range(3))
        mats[name] = np.stack([FR.rz(x) @ FR.ry(y) @ FR.rx(z) for x, y, z in zip(a, b, c)])
    return names, pos, mats


# ----------------------------------------------------------------------------------------------- Blender
def export_blend(clip_path, out_blend, bvh=None, timeout=600):
    """Run Blender headless on this file to build the armature scene. Returns the bfs.blender_run RunResult."""
    from bfs import blender_run
    out_blend = Path(out_blend).resolve()
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    cmd = blender_run.build_command(Path(__file__).resolve(), ["blender-build", str(Path(clip_path).resolve()), str(out_blend)])
    log = out_blend.with_suffix(".blender.log")
    res = blender_run.run_process(cmd, timeout=timeout, log_path=log, env=blender_run.child_env())
    res.script_error = blender_run.log_has_traceback(res.log_path)
    return res


def _blender_main(argv):
    """Runs inside Blender: build the R15 armature, skin block meshes to it, key the clip."""
    import bpy
    from mathutils import Matrix, Quaternion, Vector

    clip = load_clip(argv[0])
    out = argv[1]
    if clip["rig"] != "r15":
        raise SystemExit("the Blender build takes an r15 clip")
    n, fps = clip["frames"], float(clip["fps"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scn = bpy.context.scene
    scn.render.fps = max(1, int(round(fps)))
    scn.frame_start, scn.frame_end = 1, n
    arm_data = bpy.data.armatures.new("R15_rig")
    arm = bpy.data.objects.new("R15_mocap", arm_data)
    scn.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    parts = FR.R15
    eb = {}
    for p in FR.R15_ORDER:
        _, _, pivot, centre, size = parts[p]
        kids = BVH_CHILDREN.get(p, [])
        head = Vector(pivot)
        if kids:
            tail = Vector(np.mean([parts[k][2] for k in kids], axis=0))
        else:   # leaf: out to the far end of the part
            tail = Vector(centre) + (Vector(centre) - head)
        if (tail - head).length < 0.05:
            tail = head + Vector((0, 0, -0.3))
        b = arm_data.edit_bones.new(p)
        b.head, b.tail = head, tail
        b.roll = 0.0
        eb[p] = b
    for p in FR.R15_ORDER:
        par = PARENT[p]
        if par != "HumanoidRootPart":
            eb[p].parent = eb[par]
    bpy.ops.object.mode_set(mode="OBJECT")
    # rest orientation of every bone (armature space), to turn the world-aligned local rotation into the bone's own
    B = {p: np.array(arm_data.bones[p].matrix_local.to_3x3()) for p in FR.R15_ORDER}
    # block meshes, one per part, skinned with a single weight
    for p in FR.R15_ORDER:
        _, _, pivot, centre, size = parts[p]
        me = bpy.data.meshes.new(p)
        verts = [(centre[0] + dx * size[0] / 2, centre[1] + dy * size[1] / 2, centre[2] + dz * size[2] / 2)
                 for dx in (-1, 1) for dy in (-1, 1) for dz in (-1, 1)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        me.from_pydata(verts, [], faces)
        me.update()
        ob = bpy.data.objects.new(p + "_block", me)
        scn.collection.objects.link(ob)
        vg = ob.vertex_groups.new(name=p)
        vg.add(list(range(8)), 1.0, "REPLACE")
        mod = ob.modifiers.new("Armature", "ARMATURE")
        mod.object = arm
        ob.parent = arm
    # animation: bone rotations, armature object location and rotation
    arm.rotation_mode = "QUATERNION"
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    act = bpy.data.actions.new("mocap")
    arm.animation_data_create()
    arm.animation_data.action = act
    fcs = _blender_fcurves(arm, act)
    frames = np.arange(1, n + 1, dtype=np.float32)

    def key(path, arr, group):
        arr = np.asarray(arr, np.float32)
        for i in range(arr.shape[1]):
            try:
                fc = fcs.new(path, index=i, group_name=group)
            except TypeError:
                fc = fcs.new(path, index=i)
            fc.keyframe_points.add(n)
            co = np.empty(2 * n, np.float32)
            co[0::2], co[1::2] = frames, arr[:, i]
            fc.keyframe_points.foreach_set("co", co)
            fc.keyframe_points.foreach_set("interpolation", np.ones(n, np.int32))
            fc.update()

    key("location", clip["root_pos"], "Object Transforms")
    key("rotation_quaternion", q_continuous(clip["root_quat"]), "Object Transforms")
    for p in FR.R15_ORDER:
        Lm = quats_to_mats(clip["parts"][p])
        Q = np.empty((n, 4))
        for i in range(n):
            Q[i] = FR.mat_to_quat(B[p].T @ Lm[i] @ B[p])
        key(f'pose.bones["{p}"].rotation_quaternion', q_continuous(Q), p)
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print(f"[mocap] blend written: {out} ({n} frames, {len(FR.R15_ORDER)} bones)")


def _blender_fcurves(idb, act):
    """fcurve collection of a new action for an object, Blender 4 and 5 (layered actions)."""
    if hasattr(act, "fcurves") and not hasattr(act, "layers"):
        return act.fcurves
    ad = idb.animation_data
    slot = act.slots.new(idb.id_type, idb.name)
    ad.action_slot = slot
    layer = act.layers.new("Layer")
    strip = layer.strips.new(type="KEYFRAME")
    return strip.channelbag(slot, ensure=True).fcurves


# ----------------------------------------------------------------------------------------------- CLI
def _parse_sets(items):
    """['key=value', ...] -> {key: float | bool | str} for the DEFAULTS keys."""
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        if k not in DEFAULTS:
            raise SystemExit(f"unknown setting {k}; known: {', '.join(sorted(DEFAULTS))}")
        if v.lower() in ("true", "false"):
            out[k] = v.lower() == "true"
        else:
            try:
                out[k] = float(v)
            except ValueError:
                out[k] = v
    return out


def _fmt(m):
    def f(v, p=3):
        return "n/a" if v is None else f"{v:.{p}f}"
    lines = [f"frames {m['frames']} (valid {m['valid_frames']}) at {m['fps']:.2f} fps"]
    for k in ("before", "after"):
        if k in m:
            a = m[k]
            lines.append(f"  {k:6s} 2D err {f(a['err2d'])} torso, length-matched {f(a['err2d_lm'])} torso, "
                         f"bone dir {f(a['dir_deg'], 1)} deg, jitter {f(a['jitter_deg_per_frame2'], 2)} deg/frame^2")
            if a.get("err2d_raw") is not None:
                lines.append(f"         against the raw detections: 2D err {f(a['err2d_raw'])} torso, bone dir {f(a['dir_raw_deg'], 1)} deg")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bfs.mocap", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture")
    c.add_argument("video")
    c.add_argument("--out", required=True)
    c.add_argument("--f0", type=int, default=0)
    c.add_argument("--f1", type=int)
    c.add_argument("--every", type=int, default=1)
    c.add_argument("--fps", type=float, help="sampling timeline fps (default: the video's)")
    c.add_argument("--model")
    c.add_argument("--people", type=int, default=1)
    c.add_argument("--max-width", type=int, default=960)
    c.add_argument("--mode", choices=("image", "video"), default="image")
    c.add_argument("--cuts", default="auto", help="auto, none, or a comma list of sampled-frame indices")
    c.add_argument("--smooth", choices=("oneeuro", "savgol", "none"))
    c.add_argument("--no-raw", action="store_true")
    r = sub.add_parser("retarget")
    r.add_argument("pose")
    r.add_argument("--rig", choices=("r15", "r6"), default="r15")
    r.add_argument("--out", required=True)
    r.add_argument("--track", type=int, default=0)
    r.add_argument("--fps", type=float, help="resample the clip to this fps")
    r.add_argument("--set", action="append", metavar="KEY=VALUE", help="override a retarget setting (quat_mincutoff, quat_beta ...)")
    r.add_argument("--bake-npz", metavar="ACTOR", help="also write <out>.bake.npz with the arrays for this actor name")
    rp = sub.add_parser("reprocess", help="gap fill / smooth the raw detections again (other cuts or settings), no video needed")
    rp.add_argument("pose")
    rp.add_argument("--out", required=True)
    rp.add_argument("--cut-thr", type=float)
    rp.add_argument("--cuts", help="comma list of sampled-frame indices")
    rp.add_argument("--cuts-bake", help="bake dir: its shot starts are the cuts")
    rp.add_argument("--smooth", choices=("oneeuro", "savgol", "none"))
    rp.add_argument("--set", action="append", metavar="KEY=VALUE", help="override a processing setting (see DEFAULTS)")
    se = sub.add_parser("synth-eval", help="closed loop on a bake: landmarks from an actor, noise, retarget, error against the truth")
    se.add_argument("--bake", required=True)
    se.add_argument("--actor", required=True)
    se.add_argument("--f0", type=int, default=0)
    se.add_argument("--f1", type=int)
    se.add_argument("--noise", type=float, default=0.02, help="2D / lateral noise in torso lengths")
    se.add_argument("--depth-noise", type=float, default=0.12)
    se.add_argument("--drop", type=float, default=0.15, help="chance a frame is lost; joints are lost at 0.3 x this")
    se.add_argument("--camera", choices=("bake", "ortho"), default="bake")
    se.add_argument("--seed", type=int, default=0)
    se.add_argument("--set", action="append", metavar="KEY=VALUE")
    se.add_argument("--out", help="write the pose json and the clip json (prefix)")
    b = sub.add_parser("blender")
    b.add_argument("clip")
    b.add_argument("--out", help="the .blend to write (needs Blender)")
    b.add_argument("--bvh", help="a BVH file to write")
    q = sub.add_parser("report")
    q.add_argument("clip")
    a = ap.parse_args(argv)
    if a.cmd == "capture":
        cuts = a.cuts if a.cuts not in ("auto",) else "auto"
        capture(a.video, a.out, a.f0, a.f1, a.every, a.fps, a.model, a.people, a.max_width, cuts, a.mode,
                keep_raw=not a.no_raw, smooth=a.smooth)
    elif a.cmd == "synth-eval":
        prm = _parse_sets(a.set)
        pose, truth = synth_pose(a.bake, a.actor, a.f0, a.f1, a.noise, a.depth_noise, a.drop, a.seed, 1, params=prm, camera=a.camera)
        clip, m = quality(pose, 0, params=prm)
        te = truth_errors(clip, truth)
        print(_fmt(m))
        print(f"  truth  bone dir {te['dir_deg_mean']:.2f} deg mean, {te['dir_deg_p90']:.2f} p90; root yaw {te['yaw_deg_mean']:.2f} deg; "
              f"{te['frames']} frames")
        if a.out:
            clip["metrics"] = dict(m, truth=te)
            save_clip(clip, a.out + ".clip.json")
    elif a.cmd == "reprocess":
        cl = [int(x) for x in a.cuts.split(",")] if a.cuts else None
        reprocess(a.pose, a.out, cuts=cl, cut_thr=a.cut_thr, params=_parse_sets(a.set), smooth=a.smooth, bake=a.cuts_bake)
    elif a.cmd == "retarget":
        pose = load_pose(a.pose)
        clip, m = quality(pose, a.track, a.rig, params=_parse_sets(a.set))
        if a.rig == "r6":
            clip = clip_to_r6(clip)
            clip["metrics"] = m
        if a.fps and abs(a.fps - clip["fps"]) > 1e-6:
            clip = resample_clip(clip, a.fps)
            clip["metrics"] = m
        save_clip(clip, a.out)
        if a.bake_npz:
            np.savez_compressed(str(Path(a.out).with_suffix("")) + ".bake.npz", **clip_to_bake_arrays(clip, a.bake_npz))
        print(f"[mocap] retarget {a.rig}: " + _fmt(m) + f"\n -> {a.out}")
    elif a.cmd == "blender":
        clip = load_clip(a.clip)
        if a.bvh:
            write_bvh(clip, a.bvh)
            print(f"[mocap] bvh -> {a.bvh}")
        if a.out:
            res = export_blend(a.clip, a.out)
            print(f"[mocap] blender {'ok' if res.ok else 'FAILED'} in {res.seconds}s, log {res.log_path}")
            return 0 if res.ok else 1
        if not a.bvh:
            sys.exit("give --out (blend) and/or --bvh")
    elif a.cmd == "report":
        c = json.loads(Path(a.clip).read_text(encoding="utf-8"))
        print(_fmt(c["metrics"]) if c.get("metrics") else "no metrics in this clip")
    return 0


def resample_clip(clip, fps):
    """Clip at a new fps: linear on positions, slerp on rotations."""
    n0, f0 = clip["frames"], clip["fps"]
    n1 = max(1, int(round((n0 - 1) / f0 * fps)) + 1)
    t = np.arange(n1) / fps * f0
    i0 = np.clip(np.floor(t).astype(int), 0, n0 - 1)
    i1 = np.clip(i0 + 1, 0, n0 - 1)
    u = t - i0

    def sq(q):
        return np.array([slerp(q[a], q[b], x) for a, b, x in zip(i0, i1, u)])

    out = dict(clip)
    out["fps"], out["frames"] = fps, n1
    out["root_pos"] = clip["root_pos"][i0] * (1 - u[:, None]) + clip["root_pos"][i1] * u[:, None]
    out["root_quat"] = sq(clip["root_quat"])
    out["parts"] = {p: sq(q) for p, q in clip["parts"].items()}
    out["conf"] = {p: np.minimum(c[i0], c[i1]) for p, c in clip["conf"].items()}
    out["valid"] = clip["valid"][i0] & clip["valid"][i1]
    out["cuts"] = sorted({int(round(c / f0 * fps)) for c in clip.get("cuts", [])})
    return out


def _in_blender():
    try:
        import bpy  # noqa: F401
        return True
    except ImportError:
        return False


if __name__ == "__main__":
    if _in_blender() and "--" in sys.argv and sys.argv[sys.argv.index("--") + 1:][:1] == ["blender-build"]:
        _blender_main(sys.argv[sys.argv.index("--") + 2:])
    else:
        sys.exit(main())
