"""Movement identifier: label what a body does over time, from a fight bake or from motion capture.

    python -m bfs.moveid bake --bake projects/WVM/bake/v031 --actor M --out moves.json [--spec perf.json]
    python -m bfs.moveid pose pose.json|clip.json [--track 0] --out moves.json
    python -m bfs.moveid compare ref_moves.json remake_moves.json [--max-offset 12] [--out cmp.json]
    python -m bfs.moveid eval --bake DIR --spec perf.json [--actors W,M,O] [--tune M]

Input is always an R15 skeleton over time: a bake actor (bfs.fightperf), a clip from bfs.mocap retarget, or a pose json
from bfs.mocap capture (retargeted on the way in). Features per frame (studs, seconds, degrees): root speed (horizontal,
along the facing, vertical), pelvis height, how upright the spine is and its forward lean, how high each foot is off the
floor, each hand's reach / direction / speed relative to the shoulder and the pelvis, each foot's reach / height / speed,
facing change. A fixed rule list (thresholds in PARAMS, tuned on the WVM bake) turns them into one label per frame, a
clean-up pass removes flicker, and runs become moves.

Labels: guard (idle, guard, block), walk, run (run, dash), jump (airborne without a hit), punch_r, punch_l, kick_r,
kick_l, slash (a swung arm), hit_react (hit, knockback, tumble), fall (lying or going down), get_up.

Ground truth for the WVM bake comes from the spec that drove it (`ground_truth`): every actor key names a pose, the pose
name maps to a label (POSE_CLASS), and the key's frame is where that pose is reached. Poses that no label stands for
(casting, reaching, throwing ...) are left out of the scores.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))
from bfs import fightrig as FR  # noqa: E402
from bfs import mocap  # noqa: E402

SCHEMA = "bs.moveid.v1"
LABELS = ["guard", "walk", "run", "jump", "punch_r", "punch_l", "kick_r", "kick_l", "slash", "hit_react", "fall", "get_up"]
LI = {k: i for i, k in enumerate(LABELS)}

# ------------------------------------------------------------------------------------------------ ground truth
BASE_CLASS = {
    "stand": "guard", "relaxed": "guard", "guard": "guard", "guard_low": "guard", "block_cross": "guard", "taunt_open": "guard",
    "run": "run", "run_b": "run", "dash": "run",
    "jump_tuck": "jump", "backflip": "jump",
    "punch_r": "punch_r", "palm_strike_r": "punch_r", "uppercut_r": "punch_r", "punch_l": "punch_l",
    "kick_high_r": "kick_r", "front_kick_r": "kick_r", "flying_kick": "kick_r", "kick_side_l": "kick_l",
    "slash_r": "slash",
    "hit_react": "hit_react", "hit_gut": "hit_react", "brace_impact": "hit_react", "knockback_air": "hit_react", "tumble": "hit_react",
    "lying_back": "fall", "lying_side": "fall", "dead": "fall", "hands_knees": "fall", "fall_forward": "fall",
    "get_up": "get_up",
}
MIRROR = {"punch_r": "punch_l", "punch_l": "punch_r", "kick_r": "kick_l", "kick_l": "kick_r"}


def pose_class(pose):
    """Label of a spec pose value (name, 'name~' mirrored, [name, overrides], dict) or None when no label stands for it."""
    if isinstance(pose, (list, tuple)):
        pose = pose[0] if pose else None
    if not isinstance(pose, str):
        return None
    mir = pose.endswith("~")
    c = BASE_CLASS.get(pose.rstrip("~"))
    return MIRROR.get(c, c) if (mir and c) else c


def ground_truth(perf, actor, fps=24):
    """[(frame, label or None, pose name)] one per actor key of the spec (a dict or the json path)."""
    if not isinstance(perf, dict):
        perf = json.loads(Path(perf).read_text(encoding="utf-8"))
    fps = perf.get("fps", fps)
    from bfs.fightperf import _carry, ACTOR_FIELDS
    out = []
    for s in sorted(perf["shots"], key=lambda s: s["t0"]):
        keys = s.get("actors", {}).get(actor)
        if not keys:
            continue
        for k in _carry(keys, ACTOR_FIELDS):
            if k.get("hide"):
                continue
            # the first baked frame at or after the key's time (a frame belongs to the shot whose t0 <= f/fps < t1)
            f = int(math.ceil((s["t0"] + k["u"] * (s["t1"] - s["t0"])) * fps - 1e-6))
            first = int(math.ceil(s["t0"] * fps - 1e-6))
            last = int(math.ceil(s["t1"] * fps - 1e-6)) - 1
            f = min(max(f, first), last)
            name = k["pose"] if isinstance(k["pose"], str) else (k["pose"][0] if isinstance(k["pose"], (list, tuple)) else "<dict>")
            out.append((f, pose_class(k["pose"]), name))
    return out


# ------------------------------------------------------------------------------------------------ skeleton + features
L_ARM = sum(ln for part, a, b, ln in mocap.LIMB_SEGMENTS if part in ("LeftUpperArm", "LeftLowerArm"))
L_LEG = sum(ln for part, a, b, ln in mocap.LIMB_SEGMENTS if part in ("LeftUpperLeg", "LeftLowerLeg"))
SOLE = np.array([[sx, sy, sz] for sx in (-.5, .5) for sy in (-.5, .5) for sz in (-.5, .5)]) * np.array(FR.R15["LeftFoot"][4])


def load_skeleton(src, actor=None, track=0, fps=None):
    """src: a bake dir (+actor), a clip json/dict, or a pose json/dict. -> dict(fps, valid, breaks, world, jp)."""
    clip = None
    exact = False
    if isinstance(src, (str, Path)) and Path(src).is_dir():
        clip = mocap.clip_from_bake(src, actor)
        exact = True
    elif isinstance(src, dict) and src.get("schema") == mocap.CLIP_SCHEMA and "root_pos" in src:
        clip = src
    else:
        d = src if isinstance(src, dict) else json.loads(Path(src).read_text(encoding="utf-8"))
        if d.get("schema") == mocap.CLIP_SCHEMA:
            clip = mocap.load_clip(d)
        else:
            pose = mocap.load_pose(d)
            clip = mocap.quality(pose, track)[0]
    if clip["rig"] != "r15":
        raise ValueError("moveid reads r15 clips (retarget with --rig r15)")
    sk = skeleton_from_clip(clip)
    sk["exact"] = exact          # a bake is exact; a mocap clip is noisy, its root height and speed worst of all
    return sk


def skeleton_from_clip(clip):
    world = mocap.fk_batch("r15", clip["parts"], clip["root_pos"], clip["root_quat"])
    jp = mocap.joint_positions(world)
    valid = np.asarray(clip["valid"], bool)
    n = clip["frames"]
    breaks = np.zeros(n, bool)                     # True where a new run starts (a cut, or visibility changes)
    for c in clip.get("cuts", []):
        if 0 < c < n:
            breaks[c] = True
    breaks[1:] |= valid[1:] != valid[:-1]
    foot_low = {}
    for s in ("Left", "Right"):
        R, c = world[s + "Foot"][0], world[s + "Foot"][2]
        foot_low[s] = c[:, 2] - 0.5 * (np.abs(R[:, 2, 0]) * 1.0 + np.abs(R[:, 2, 1]) * 1.0 + np.abs(R[:, 2, 2]) * 0.3)
    return {"fps": float(clip["fps"]), "n": n, "valid": valid, "breaks": breaks, "world": world, "jp": jp,
            "pelvis": world["LowerTorso"][1], "neck": world["Head"][1], "root_R": world["HumanoidRootPart"][0],
            "chest_R": world["UpperTorso"][0], "pelvis_R": world["LowerTorso"][0], "foot_low": foot_low, "source": clip.get("source")}


def _grad(x, fps, breaks, valid):
    """d/dt of x (N, ...) in units/second, central differences inside runs (a cut or a visibility change ends a run)."""
    n = len(x)
    out = np.zeros_like(x, dtype=float)
    idx = np.flatnonzero(breaks | (np.arange(n) == 0))
    edges = list(idx) + [n]
    for a, b in zip(edges[:-1], edges[1:]):
        if b - a >= 2 and valid[a]:
            out[a:b] = np.gradient(x[a:b], axis=0) * fps
    return out


def _smooth(x, k):
    """Moving average with half window k over axis 0 (edges shrink)."""
    if k <= 0:
        return x
    c = np.cumsum(np.concatenate([np.zeros((1,) + x.shape[1:]), x], axis=0), axis=0)
    n = len(x)
    lo, hi = np.maximum(np.arange(n) - k, 0), np.minimum(np.arange(n) + k + 1, n)
    return (c[hi] - c[lo]) / (hi - lo).reshape((-1,) + (1,) * (x.ndim - 1))


def features(sk):
    """Per-frame features of a skeleton (see the module doc). Everything is a numpy array of length N."""
    fps, n, valid, brk = sk["fps"], sk["n"], sk["valid"], sk["breaks"]
    jp, P = sk["jp"], sk["pelvis"]
    F = {}
    # facing = the pelvis's heading (a bake's root yaw leaves the hips' own turn out; mocap folds it into the root)
    rt = sk["pelvis_R"][:, :, 0].copy()
    rt[:, 2] = 0
    rt /= np.maximum(np.linalg.norm(rt, axis=1, keepdims=True), 1e-9)
    fwd = np.stack([-rt[:, 1], rt[:, 0], np.zeros(n)], axis=1)
    right = rt
    F["fwd"], F["right"] = fwd, right
    v = _grad(P, fps, brk, valid)
    F["v_h"] = np.linalg.norm(v[:, :2], axis=1)
    F["v_f"] = np.einsum("ni,ni->n", v, fwd)
    F["v_z"] = v[:, 2]
    F["v_r"] = np.einsum("ni,ni->n", v, right)
    F["ph"] = P[:, 2]
    spine = sk["neck"] - P
    sn = spine / np.maximum(np.linalg.norm(spine, axis=1, keepdims=True), 1e-9)
    F["up"] = sn[:, 2]                                                    # cos of the spine's angle from vertical
    F["lean"] = np.degrees(np.arctan2(np.einsum("ni,ni->n", sn, fwd), sn[:, 2]))   # forward lean (+) / back (-)
    F["spine_rate"] = np.linalg.norm(_grad(sn, fps, brk, valid), axis=1)
    F["up_rate"] = _smooth(_grad(F["up"], fps, brk, valid), 2)                            # >0: the spine is coming up
    F["foot_lo_min"] = np.minimum(sk["foot_low"]["Left"], sk["foot_low"]["Right"])
    F["foot_lo_max"] = np.maximum(sk["foot_low"]["Left"], sk["foot_low"]["Right"])
    yaw = np.unwrap(np.arctan2(fwd[:, 1], fwd[:, 0]))
    F["yaw_rate"] = np.degrees(_grad(yaw, fps, brk, valid))
    Rc = sk["chest_R"]
    for s, side in (("l", "Left"), ("r", "Right")):
        S, W_ = jp[side + "Shoulder"], jp[side + "Wrist"]
        rel = W_ - S
        L = np.linalg.norm(rel, axis=1)
        F[s + "h_ext"] = L / L_ARM
        F[s + "h_horiz"] = np.linalg.norm(rel[:, :2], axis=1) / L_ARM                      # how far out sideways/forward
        F[s + "h_up"] = rel[:, 2] / L_ARM
        F[s + "h_fwd"] = np.einsum("ni,ni->n", rel, fwd) / L_ARM
        loc = np.einsum("nji,nj->ni", Rc, rel) / L_ARM                                     # in the chest frame
        out_sign = 1.0 if s == "r" else -1.0
        F[s + "h_c_out"], F[s + "h_c_fwd"], F[s + "h_c_up"] = loc[:, 0] * out_sign, loc[:, 1], loc[:, 2]
        hv = _grad(W_ - P, fps, brk, valid)
        hv_s = _grad(W_ - S, fps, brk, valid)
        F[s + "h_speed"] = np.linalg.norm(hv, axis=1)
        F[s + "h_speed_sh"] = np.linalg.norm(hv_s, axis=1)
        dirn = rel / np.maximum(L[:, None], 1e-9)
        F[s + "h_radial"] = np.einsum("ni,ni->n", hv_s, dirn)                              # speed along the arm's reach
        F[s + "h_vfwd"] = np.einsum("ni,ni->n", hv, fwd)
    for s, side in (("l", "Left"), ("r", "Right")):
        A, H = jp[side + "Ankle"], jp[side + "Hip"]
        rel = A - P
        F[s + "f_fwd"] = np.einsum("ni,ni->n", rel, fwd)
        F[s + "f_lat"] = np.einsum("ni,ni->n", rel, right) * (1.0 if s == "r" else -1.0)
        F[s + "f_up"] = rel[:, 2]
        F[s + "f_ext"] = np.linalg.norm(A - H, axis=1) / L_LEG
        F[s + "f_reach"] = np.linalg.norm(rel[:, :2], axis=1)
        F[s + "f_speed"] = np.linalg.norm(_grad(A - P, fps, brk, valid), axis=1)
        F[s + "f_lo"] = sk["foot_low"][side]
    F["valid"] = valid
    return F


# ------------------------------------------------------------------------------------------------ rules
PARAMS = {
    "air_h": 0.7,          # both soles above this = airborne
    "lie_up": 0.35,        # spine more than ~63 deg off vertical = lying
    "run_v": 8.0, "walk_v": 1.5,
    "run_lean": 20.0, "stride_up": -0.55,          # running by posture: leaning forward with one knee up
    "punch_ext": 0.94, "punch_horiz": 0.7, "punch_fwd": 0.45, "punch_out": 0.5,
    "slash_ext": 0.9, "slash_across": -0.3,        # arm out straight and swung across the chest
    "kick_up": -0.3, "kick_ext": 0.93,             # an ankle above the pelvis (+ this) at the end of a straight leg
    "flail_ext": 0.8, "flail_out": 0.35,           # both arms thrown out wide = hit
    "hit_lean": -25.0,
    "tuck_ext": 0.5,                               # both legs bent in the air = a jump
    "jump_up": 0.75, "jump_lean": 60.0,            # a jump keeps the body upright; tumbling is a hit
    "back_v": -4.0, "lying_v": 3.0,                # lying and moving this fast = still being thrown
    "rise": 0.4, "rise_max": 0.92, "getup_s": 1.0,  # get up: the spine's cosine rising faster than this (per s)
    "air_hit": 1,                                  # 1: airborne without any other cue = hit_react, 0: keep the posture label
    "fall_h": 3.0,                                 # lying this far off the floor (soles) is being thrown, not a fall
    "air_calm_v": 3.0,                             # ... unless it hangs there (slower than this): keep the posture label
    "min_run": 2, "mode_k": 1,
}


PARAMS_MOCAP = {}       # overrides for noisy skeletons (a retargeted capture): filled by `tune --source mocap`


def params_for(sk, P=None):
    base = dict(PARAMS) if sk.get("exact") else dict(PARAMS, **PARAMS_MOCAP)
    return dict(base, **(P or {}))


def classify(F, P=None):
    """One label index per frame by the rule list below. Later rules overwrite earlier ones."""
    P = dict(PARAMS, **(P or {}))
    n = len(F["ph"])
    lab = np.full(n, LI["guard"], int)
    lying = F["up"] < P["lie_up"]
    air = F["foot_lo_min"] > P["air_h"]
    arm = {s: F[s + "h_ext"] for s in "lr"}
    kick = {s: (F[s + "f_up"] > P["kick_up"]) & (F[s + "f_ext"] > P["kick_ext"]) for s in "lr"}
    punch = {s: (arm[s] > P["punch_ext"]) & (F[s + "h_horiz"] > P["punch_horiz"]) & (F[s + "h_c_fwd"] > P["punch_fwd"])
             & (np.abs(F[s + "h_c_out"]) < P["punch_out"]) for s in "lr"}
    slash = {s: (arm[s] > P["slash_ext"]) & (F[s + "h_horiz"] > P["punch_horiz"]) & (F[s + "h_c_out"] < P["slash_across"]) for s in "lr"}
    flail = (arm["l"] > P["flail_ext"]) & (arm["r"] > P["flail_ext"]) & (F["lh_c_out"] > P["flail_out"]) & (F["rh_c_out"] > P["flail_out"])
    stride = (np.maximum(F["lf_up"], F["rf_up"]) > P["stride_up"]) & (F["lean"] > P["run_lean"])
    tuck = (F["lf_ext"] < P["tuck_ext"]) & (F["rf_ext"] < P["tuck_ext"])
    back = F["v_f"] < P["back_v"]
    speed = np.sqrt(F["v_h"] ** 2 + F["v_z"] ** 2)
    lab[F["v_h"] > P["walk_v"]] = LI["walk"]
    lab[F["v_h"] > P["run_v"]] = LI["run"]
    lab[stride & ~air] = LI["run"]
    for s in "lr":
        lab[slash[s]] = LI["slash"]
    for s in "lr":
        lab[punch[s]] = LI["punch_" + s]
    lab[flail & ~air] = LI["hit_react"]
    lab[(F["lean"] < P["hit_lean"]) & ~air & flail] = LI["hit_react"]
    for s in "lr":
        lab[kick[s]] = LI["kick_" + s]
    plain = np.isin(lab, [LI["guard"], LI["walk"], LI["run"]])
    tumbling = (F["up"] < 0.5) | (np.abs(F["lean"]) > P["jump_lean"])
    jumpy = tuck & (F["up"] > P["jump_up"]) & ~tumbling & ~back
    calm = speed < P["air_calm_v"]
    lab[air & plain & ~calm] = LI["hit_react"] if P["air_hit"] else LI["jump"]
    lab[air & flail] = LI["hit_react"]
    lab[air & tumbling & ~np.isin(lab, [LI["kick_l"], LI["kick_r"]])] = LI["hit_react"]
    lab[air & jumpy] = LI["jump"]
    lab[lying & ~air] = LI["fall"]
    thrown = air & lying & ((speed > P["lying_v"]) | (F["foot_lo_min"] > P["fall_h"]))
    lab[lying & air] = LI["fall"]
    lab[thrown] = LI["hit_react"]
    lab[~F["valid"]] = LI["guard"]
    return lab


def clean(lab, valid, min_run=2, k=1):
    """Median-style flicker removal: a run shorter than min_run takes the label of the longer neighbour."""
    lab = lab.copy()
    n = len(lab)
    for _ in range(2):
        i = 0
        runs = []
        while i < n:
            j = i
            while j < n and lab[j] == lab[i]:
                j += 1
            runs.append([i, j, lab[i]])
            i = j
        for r, (a, b, l) in enumerate(runs):
            if b - a < min_run and 0 < r < len(runs) - 1:
                left, right = runs[r - 1], runs[r + 1]
                lab[a:b] = left[2] if (left[1] - left[0]) >= (right[1] - right[0]) else right[2]
    return lab


def get_up_pass(lab, F, P=None):
    """get_up: while or just after a fall, frames in which the spine's cosine rises (the body coming up), and the frames
    right after the fall in which it is not yet upright."""
    P = dict(PARAMS, **(P or {}))
    lab = lab.copy()
    n = len(lab)
    fall = lab == LI["fall"]
    lim = int(P["getup_s"] * 24)
    rising = (F["up_rate"] > P["rise"]) & (F["up"] < P["rise_max"])
    i = 0
    while i < n:
        if fall[i]:
            j = i
            while j < n and fall[j]:
                j += 1
            seg = np.arange(i, j)
            lab[seg[rising[seg] & (F["ph"][seg] < 2.6)]] = LI["get_up"]
            k = j
            while k < n and lab[k] in (LI["guard"], LI["walk"], LI["get_up"]) and (F["up"][k] < P["rise_max"] or rising[k]) and k - j < lim:
                lab[k] = LI["get_up"]
                k += 1
            i = max(k, j)
        else:
            i += 1
    return lab


# ------------------------------------------------------------------------------------------------ moves
def segments(lab, F, fps, labels=LABELS):
    """Runs of one label -> [{label, f0, f1 (inclusive), peak, conf, ...}]."""
    n = len(lab)
    out = []
    i = 0
    while i < n:
        j = i
        while j < n and lab[j] == lab[i]:
            j += 1
        name = labels[lab[i]]
        seg = {"label": name, "f0": int(i), "f1": int(j - 1), "t0": round(i / fps, 3), "t1": round((j - 1) / fps, 3)}
        seg["peak"] = int(_peak(name, F, i, j))
        out.append(seg)
        i = j
    return out


def _plateau(score, a, tol):
    """Index (absolute) of the middle of the frames that are within tol of the best score."""
    score = np.where(np.isfinite(score), score, -np.inf)
    if not np.isfinite(score.max()):
        return a + len(score) // 2
    best = np.flatnonzero(score >= score.max() - tol)
    return a + int(best[len(best) // 2])


def _peak(name, F, a, b):
    """The frame inside [a, b) where the move is at its most (the middle of a plateau): hand/foot furthest out, speed
    highest, spine lowest, feet highest off the floor."""
    sl = slice(a, b)
    if name.startswith("punch_") or name == "slash":
        s = name[-1] if name != "slash" else ("r" if F["rh_ext"][sl].mean() >= F["lh_ext"][sl].mean() else "l")
        return _plateau(F[s + "h_ext"][sl] + 0.002 * F[s + "h_speed"][sl], a, 0.01)
    if name.startswith("kick_"):
        s = name[-1]
        return _plateau(F[s + "f_up"][sl] + 0.5 * F[s + "f_reach"][sl], a, 0.05)
    if name in ("run", "walk"):
        return _plateau(F["v_h"][sl], a, 0.05 * max(1.0, float(F["v_h"][sl].max())))
    if name == "jump":
        return _plateau(F["foot_lo_min"][sl], a, 0.05)
    if name in ("hit_react", "fall"):
        return _plateau(-F["up"][sl], a, 0.03)
    return a + (b - a) // 2


def identify(sk, P=None):
    """Skeleton -> (per-frame label indices, features, segments)."""
    F = features(sk)
    P = params_for(sk, P)
    lab = classify(F, P)
    lab = clean(lab, F["valid"], int(P["min_run"]), int(P["mode_k"]))
    lab = get_up_pass(lab, F, P)
    lab = clean(lab, F["valid"], int(P["min_run"]), int(P["mode_k"]))
    return lab, F, segments(lab, F, sk["fps"])


def moves_doc(sk, lab, F, segs, source=None):
    fps = sk["fps"]
    valid = sk["valid"]
    for s in segs:
        a, b = s["f0"], s["f1"] + 1
        s["visible"] = bool(valid[a:b].mean() > 0.5)
        s["speed"] = round(float(F["v_h"][a:b].mean()), 2)
    return {"schema": SCHEMA, "fps": fps, "frames": int(sk["n"]), "source": source or sk.get("source"), "labels": LABELS,
            "frame_labels": [int(x) for x in lab], "valid": [int(x) for x in valid], "segments": segs,
            "moves": [s for s in segs if s["label"] != "guard" and s["visible"]]}


# ------------------------------------------------------------------------------------------------ evaluation
def score(pred, gt, tol=2, valid=None):
    """pred: per-frame label indices; gt: [(frame, label|None, pose)]. Strict (label at the key frame) and tolerant
    (label anywhere within +-tol frames) per-label precision/recall/F1 and overall accuracy."""
    rows = [(f, l, nm) for f, l, nm in gt if l is not None and (valid is None or valid[f])]
    conf = np.zeros((len(LABELS), len(LABELS)), int)
    tol_hit = {l: [0, 0] for l in LABELS}
    for f, l, _ in rows:
        t = LI[l]
        p = int(pred[f])
        conf[t, p] += 1
        tol_hit[l][1] += 1
        win = pred[max(0, f - tol):f + tol + 1]
        tol_hit[l][0] += int((win == t).any())
    out = {"n": len(rows), "per_label": {}, "confusion": conf.tolist()}
    f1s = []
    for l in LABELS:
        t = LI[l]
        tp, fn, fp = int(conf[t, t]), int(conf[t].sum() - conf[t, t]), int(conf[:, t].sum() - conf[t, t])
        support = tp + fn
        if support == 0 and fp == 0:
            continue
        pr = tp / (tp + fp) if tp + fp else None
        rc = tp / support if support else None
        f1 = 2 * pr * rc / (pr + rc) if (pr and rc) else 0.0
        out["per_label"][l] = {"support": support, "precision": None if pr is None else round(pr, 3),
                               "recall": None if rc is None else round(rc, 3), "f1": round(f1, 3),
                               "recall_tol": round(tol_hit[l][0] / tol_hit[l][1], 3) if tol_hit[l][1] else None}
        if support:
            f1s.append(f1)
    out["accuracy"] = round(float(np.trace(conf) / max(1, conf.sum())), 3)
    out["macro_f1"] = round(float(np.mean(f1s)), 3) if f1s else 0.0
    return out


def format_score(sc, title=""):
    lines = [f"{title} keys scored {sc['n']}, accuracy {sc['accuracy']}, macro-F1 {sc['macro_f1']}"]
    lines.append(f"  {'label':10s} {'n':>4s} {'prec':>6s} {'recall':>7s} {'F1':>6s} {'rec+-2':>7s}")
    for l, d in sc["per_label"].items():
        f = lambda v: "  -  " if v is None else f"{v:5.2f}"
        lines.append(f"  {l:10s} {d['support']:4d} {f(d['precision']):>6s} {f(d['recall']):>7s} {d['f1']:6.2f} {f(d['recall_tol']):>7s}")
    return "\n".join(lines)


def evaluate(bake_dir, spec, actors, P=None, tol=2, source="bake"):
    """Run on each actor of a bake, score against the spec keys. Returns {actor: score} and the pooled score."""
    meta = json.loads((Path(bake_dir) / "bake.json").read_text(encoding="utf-8"))
    res, pool_conf = {}, None
    allpred, allgt = [], []
    for a in actors:
        sk = mocap_skeleton(bake_dir, a)[0] if source == "mocap" else load_skeleton(bake_dir, a)
        lab, F, segs = identify(sk, P)
        gt = ground_truth(spec, a, meta["fps"])
        res[a] = score(lab, gt, tol, sk["valid"])
        allpred.append((lab, sk["valid"]))
        allgt.append(gt)
    # pooled: concatenate by offsetting frames
    off, predc, gtc, vc = 0, [], [], []
    for (lab, v), gt in zip(allpred, allgt):
        predc.append(lab)
        vc.append(v)
        gtc += [(f + off, l, nm) for f, l, nm in gt]
        off += len(lab)
    pooled = score(np.concatenate(predc), gtc, tol, np.concatenate(vc))
    return res, pooled


# ------------------------------------------------------------------------------------------------ compare
def merge_moves(docs):
    """One moves doc out of several (tracks / actors): all their moves, the first doc's fps and source."""
    if len(docs) == 1:
        return docs[0]
    out = dict(docs[0])
    out["moves"] = sorted((m for d in docs for m in d["moves"]), key=lambda m: m["peak"])
    out["source"] = "+".join(str(d.get("source")) for d in docs)
    return out


def compare(a, b, max_offset=12, labels=None):
    """Two moves docs (reference, remake). Same-label moves are matched one to one by the nearest peak frame inside
    max_offset (in frames of the first doc's fps; the second is converted by time). Returns matches with the timing
    offset (second minus first, in seconds and in the first doc's frames), the unmatched moves of both, and the
    summary."""
    fa, fb = a["fps"], b["fps"]
    A = [dict(m, t=m["peak"] / fa) for m in a["moves"] if labels is None or m["label"] in labels]
    B = [dict(m, t=m["peak"] / fb) for m in b["moves"] if labels is None or m["label"] in labels]
    pairs = []
    for i, x in enumerate(A):
        for j, y in enumerate(B):
            if x["label"] == y["label"] and abs(x["t"] - y["t"]) <= max_offset / fa:
                pairs.append((abs(x["t"] - y["t"]), i, j))
    pairs.sort()
    ua, ub, matches = set(), set(), []
    for d, i, j in pairs:
        if i in ua or j in ub:
            continue
        ua.add(i)
        ub.add(j)
        matches.append({"label": A[i]["label"], "ref_peak": A[i]["peak"], "remake_peak": B[j]["peak"],
                        "offset_s": round(B[j]["t"] - A[i]["t"], 3), "offset_frames": round((B[j]["t"] - A[i]["t"]) * fa, 1)})
    matches.sort(key=lambda m: m["ref_peak"])
    offs = np.array([m["offset_s"] for m in matches]) if matches else np.zeros(0)
    per = {}
    for l in sorted({m["label"] for m in A + B}):
        la = sum(1 for m in A if m["label"] == l)
        lb = sum(1 for m in B if m["label"] == l)
        lm = [m for m in matches if m["label"] == l]
        per[l] = {"ref": la, "remake": lb, "matched": len(lm),
                  "median_offset_s": round(float(np.median([m["offset_s"] for m in lm])), 3) if lm else None}
    return {"matches": matches, "unmatched_ref": [A[i] for i in range(len(A)) if i not in ua],
            "unmatched_remake": [B[j] for j in range(len(B)) if j not in ub], "per_label": per,
            "summary": {"ref_moves": len(A), "remake_moves": len(B), "matched": len(matches),
                        "median_offset_s": round(float(np.median(offs)), 3) if len(offs) else None,
                        "mean_abs_offset_s": round(float(np.abs(offs).mean()), 3) if len(offs) else None}}


# ------------------------------------------------------------------------------------------------ tuning
TUNE_SPACE = {
    "air_h": [0.4, 0.6, 0.8, 1.0, 1.3], "lie_up": [0.25, 0.35, 0.45, 0.55, 0.65],
    "run_v": [6, 8, 10, 12, 15], "walk_v": [1.5, 2.5, 4, 6], "run_lean": [12, 16, 20, 24, 28], "stride_up": [-0.9, -0.7, -0.55, -0.4, -0.2],
    "punch_ext": [0.8, 0.85, 0.9, 0.94, 0.97], "punch_horiz": [0.5, 0.6, 0.7, 0.8], "punch_fwd": [0.2, 0.35, 0.45, 0.6, 0.75],
    "punch_out": [0.2, 0.35, 0.5, 0.7], "slash_ext": [0.85, 0.9, 0.95], "slash_across": [-0.15, -0.3, -0.45, -0.6],
    "kick_up": [-1.0, -0.8, -0.6, -0.4, -0.2, 0.0], "kick_ext": [0.8, 0.88, 0.93, 0.97],
    "flail_ext": [0.7, 0.8, 0.88], "flail_out": [0.2, 0.35, 0.5, 0.65], "hit_lean": [-35, -25, -15, -5],
    "tuck_ext": [0.5, 0.6, 0.7, 0.8, 0.9], "back_v": [-8, -6, -4, -2, -1], "jump_up": [0.6, 0.75, 0.85], "jump_lean": [40, 60, 80],
    "lying_v": [3, 6, 10, 20], "rise": [0.2, 0.4, 0.8, 1.5], "rise_max": [0.7, 0.85, 0.92, 0.97], "getup_s": [0.5, 1.0, 1.5], "air_hit": [0, 1], "air_calm_v": [1, 3, 6, 12], "fall_h": [1.5, 3, 5, 8],
}


_MOC_CACHE = {}


def mocap_skeleton(bake_dir, actor, noise=0.02, depth_noise=0.12, drop=0.15, camera="bake", seed=0, params=None):
    """The bake's actor as a mocap clip: synthetic tracker landmarks (noise, dropped frames, the bake's own camera),
    retargeted by bfs.mocap. Cached. Returns (skeleton, clip, pose)."""
    key = (str(bake_dir), actor, noise, depth_noise, drop, camera, seed, json.dumps(params or {}, sort_keys=True, default=str))
    if key not in _MOC_CACHE:
        pose, _ = mocap.synth_pose(bake_dir, actor, 0, None, noise, depth_noise, drop, seed, 1, camera=camera)
        clip = mocap.retarget_track(pose["tracks"][0], pose, params=params)
        sk = skeleton_from_clip(clip)
        sk["exact"] = False
        _MOC_CACHE[key] = (sk, clip, pose)
    return _MOC_CACHE[key]


def tune(bake_dir, spec, actors, start=None, rounds=2, space=None, source="bake", seed=0):
    """Coordinate descent on macro-F1 + accuracy/2 (pooled over `actors`). source 'bake': the exact skeletons;
    'mocap': the same actors through noisy synthetic landmarks and bfs.mocap. Returns the best params and the trace."""
    base = dict(PARAMS, **(PARAMS_MOCAP if source == "mocap" else {}))
    best = dict(base, **(start or {}))
    skel = {a: (mocap_skeleton(bake_dir, a, seed=seed)[0] if source == "mocap" else load_skeleton(bake_dir, a)) for a in actors}
    feats = {a: features(skel[a]) for a in actors}
    gts = {a: ground_truth(spec, a) for a in actors}

    def obj(P):
        pred_all, gt_all, off = [], [], 0
        for a in actors:
            lab = classify(feats[a], P)
            lab = clean(lab, feats[a]["valid"], int(P["min_run"]), int(P["mode_k"]))
            lab = get_up_pass(lab, feats[a], P)
            lab = clean(lab, feats[a]["valid"], int(P["min_run"]), int(P["mode_k"]))
            pred_all.append(lab)
            gt_all += [(f + off, l, nm) for f, l, nm in gts[a]]
            off += len(lab)
        sc = score(np.concatenate(pred_all), gt_all, 2, np.concatenate([skel[a]["valid"] for a in actors]))
        return sc["macro_f1"] + 0.5 * sc["accuracy"], sc

    cur, sc = obj(best)
    trace = [(cur, sc["macro_f1"], sc["accuracy"], "start")]
    for r in range(rounds):
        improved = False
        for k, vals in (space or TUNE_SPACE).items():
            for v in vals:
                if v == best[k]:
                    continue
                P = dict(best, **{k: v})
                val, sc2 = obj(P)
                if val > cur + 1e-9:
                    cur, best, improved = val, P, True
                    trace.append((cur, sc2["macro_f1"], sc2["accuracy"], f"{k}={v}"))
        if not improved:
            break
    return best, trace


def closed_loop(bake_dir, spec, actor, noise=0.02, depth_noise=0.12, drop=0.15, camera="bake", seed=0, params=None):
    """The bake's actor seen through its own camera as a tracker would give it (noise, dropped frames), retargeted by
    bfs.mocap, labelled. Scores both the labels from the bake's exact skeleton and the labels from the mocap clip against
    the spec keys, and how well the two label tracks agree frame by frame."""
    sk_m, clip, pose = mocap_skeleton(bake_dir, actor, noise, depth_noise, drop, camera, seed, params)
    sk_b = load_skeleton(bake_dir, actor)
    lab_b, F_b, seg_b = identify(sk_b)
    lab_m, F_m, seg_m = identify(sk_m)
    gt = ground_truth(spec, actor)
    both = sk_b["valid"] & sk_m["valid"]
    doc_b = moves_doc(sk_b, lab_b, F_b, seg_b)
    doc_m = moves_doc(sk_m, lab_m, F_m, seg_m)
    return {"score_bake": score(lab_b, gt, 2, sk_b["valid"]), "score_mocap": score(lab_m, gt, 2, sk_m["valid"]),
            "agreement": float((lab_b[both] == lab_m[both]).mean()), "frames": int(both.sum()),
            "compare": compare(doc_b, doc_m)["summary"]}


# ------------------------------------------------------------------------------------------------ CLI
def _write(doc, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bfs.moveid", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bake")
    b.add_argument("--bake", required=True)
    b.add_argument("--actor", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--spec", help="the performance spec: also score against its keys")
    p = sub.add_parser("pose")
    p.add_argument("pose")
    p.add_argument("--track", type=int, default=0)
    p.add_argument("--out", required=True)
    c = sub.add_parser("compare")
    c.add_argument("ref", help="a moves json, or several joined with commas (their moves are pooled)")
    c.add_argument("remake")
    c.add_argument("--max-offset", type=int, default=12)
    c.add_argument("--out")
    cl = sub.add_parser("closedloop", help="bake -> synthetic landmarks (noise, dropouts) -> mocap retarget -> labels, scored")
    cl.add_argument("--bake", required=True)
    cl.add_argument("--spec", required=True)
    cl.add_argument("--actors", default="W,M")
    cl.add_argument("--noise", type=float, default=0.02)
    cl.add_argument("--depth-noise", type=float, default=0.12)
    cl.add_argument("--drop", type=float, default=0.15)
    cl.add_argument("--camera", choices=("bake", "ortho"), default="bake")
    cl.add_argument("--seed", type=int, default=0)
    e = sub.add_parser("eval")
    e.add_argument("--bake", required=True)
    e.add_argument("--spec", required=True)
    e.add_argument("--actors", default="W,M,O")
    e.add_argument("--tune", help="actors (comma list) to tune the thresholds on first")
    e.add_argument("--source", choices=("bake", "mocap"), default="bake", help="mocap: through noisy synthetic landmarks")
    a = ap.parse_args(argv)
    if a.cmd == "bake":
        sk = load_skeleton(a.bake, a.actor)
        lab, F, segs = identify(sk)
        doc = moves_doc(sk, lab, F, segs, source=f"{a.bake}:{a.actor}")
        if a.spec:
            gt = ground_truth(a.spec, a.actor)
            doc["score"] = score(lab, gt, 2, sk["valid"])
            print(format_score(doc["score"], f"actor {a.actor}"))
        _write(doc, a.out)
        print(f"[moveid] {len(doc['moves'])} moves in {sk['n']} frames -> {a.out}")
    elif a.cmd == "pose":
        sk = load_skeleton(a.pose, track=a.track)
        lab, F, segs = identify(sk)
        doc = moves_doc(sk, lab, F, segs, source=str(a.pose))
        _write(doc, a.out)
        print(f"[moveid] {len(doc['moves'])} moves in {sk['n']} frames -> {a.out}")
    elif a.cmd == "compare":
        load = lambda arg: merge_moves([json.loads(Path(x).read_text(encoding="utf-8")) for x in arg.split(",")])
        A, B = load(a.ref), load(a.remake)
        r = compare(A, B, a.max_offset)
        print(json.dumps(r["summary"]))
        for l, d in r["per_label"].items():
            print(f"  {l:10s} ref {d['ref']:3d} remake {d['remake']:3d} matched {d['matched']:3d} median offset {d['median_offset_s']}")
        if a.out:
            _write(r, a.out)
    elif a.cmd == "closedloop":
        for act in a.actors.split(","):
            r = closed_loop(a.bake, a.spec, act, a.noise, a.depth_noise, a.drop, a.camera, a.seed)
            print(format_score(r["score_bake"], f"actor {act} from the bake:"))
            print(format_score(r["score_mocap"], f"actor {act} through noisy landmarks + mocap:"))
            print(f"  per-frame agreement with the bake's own labels {r['agreement']:.3f} on {r['frames']} frames; moves matched "
                  f"{r['compare']['matched']}/{r['compare']['ref_moves']} (median offset {r['compare']['median_offset_s']} s)")
    elif a.cmd == "eval":
        actors = a.actors.split(",")
        P = None
        if a.tune:
            P, trace = tune(a.bake, a.spec, a.tune.split(","), source=a.source)
            base = dict(PARAMS, **(PARAMS_MOCAP if a.source == "mocap" else {}))
            print("tuned on", a.tune, a.source, "->", {k: P[k] for k in TUNE_SPACE if P[k] != base[k]})
        res, pooled = evaluate(a.bake, a.spec, actors, P, source=a.source)
        for k, v in res.items():
            print(format_score(v, f"actor {k}:"))
        print(format_score(pooled, "pooled:"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
