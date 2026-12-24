"""Car from reference: the accuracy tools for building a car (or any hard-surface machine) to match photos or video
stills. System Python (numpy; OpenCV, SciPy and Pillow for the image steps), no Blender. Skill: bfs-car-from-reference.

    python -m bfs.carref grid   --frame <still.png> --out <zoom.jpg> [--box x0 y0 x1 y1] [--step 100]
    python -m bfs.carref solve  --ref <landmarks.json> --model <lm3d.json> --out <match.json> [--frames-dir DIR]
                                [--frames t028 t048]
    python -m bfs.carref back   --match <match.json> --frame t028 --pt NAME U V AXIS VALUE [--pt ...] [--out pts.json]
    python -m bfs.carref sil    --frames-dir DIR --renders "<renders>/car_TAG_match_{frame}.png" --out-dir DIR
                                [--frames t028 t033] [--tag TAG]
    python -m bfs.carref lines  --ref <ref_lines.json> --model <lines3d.json> --match <match.json> [--frames t146]
                                [--tol 0.005] [--frames-dir DIR --out <lines.json>]
    python -m bfs.carref gates  --match <match.json> [--sil <sil.json>] [--dims <dims.json>] [--prev <gates.json>]
                                [--out <gates.json>]

The loop (what each step answers):
  grid   read landmark pixels by hand off a gridded zoom (labels are original pixels)
  solve  the reference's camera from landmarks, and how far each model landmark lands from the reference, in pixels
         and as a world-space move (`move_m`) that would put it on the reference's ray
  back   measure the reference in metres: a pixel's ray met with a plane (x, y or z = value) through the solved camera
  sil    the car cut out of the reference (GrabCut, started from the model's own outline) against the model's outline
         rendered from the solved camera with a transparent film: IoU and where the misses sit
  gates  pass/fail against the accuracy gates below, and nearer or further than the previous pass
  lines  feature-line accuracy: traced reference lines (lip, vent outlines, lamp pods...) against the model's named
         3D feature lines through the solved camera; share of reference points within a tolerance

Files. Reference landmarks `bfs.car-landmarks.v1`: {"size": [W, H], "frames": {name: {"points": {lm: [u, v]},
"anchors": [lm, ...]}}}; anchors are trusted points (wheel centres, tyre contacts, lamps) that set the camera, the
rest are measured against it. Model landmarks: {lm: [x, y, z]} in the car frame (X forward, Y left, Z up, ground
z = 0), written by the build. A reference image is <frames-dir>/<frame>.png.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

GATES = {
    "dims_mm": 10.0,             # every dimension with a target within this many millimetres
    "anchor_rms_frac": 0.004,    # camera solve: anchor reprojection rms under this share of the image width
    "landmark_frac": 0.008,      # every landmark under this share of the image width
    "silhouette_iou": 0.92,      # outline overlap per reference frame
}


class CarRefError(ValueError):
    pass


# ---------- camera ----------

def _rot(rvec):
    from scipy.spatial.transform import Rotation
    return Rotation.from_rotvec(rvec).as_matrix()


def project(X, p, W, H):
    """Pinhole projection (principal point at the centre, square pixels). p = rotvec(3), tvec(3), focal px."""
    R = _rot(p[:3])
    c = (R @ np.asarray(X, float).T).T + p[3:6]
    return np.column_stack([p[6] * c[:, 0] / c[:, 2] + W / 2, p[6] * c[:, 1] / c[:, 2] + H / 2]), c[:, 2]


def look_at(C, target):
    """OpenCV rotation vector and translation of a camera at C looking at target, image up = world +Z."""
    from scipy.spatial.transform import Rotation
    z = (np.asarray(target, float) - C)
    z /= np.linalg.norm(z)
    x = np.cross(z, [0, 0, 1.0])
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.vstack([x, y, z])
    return Rotation.from_matrix(R).as_rotvec(), -R @ C


def solve_camera(X, U, W, H, weights=None, lenses=None, min_cam_z=0.02):
    """Pose and focal length that best put model points X on pixels U, refined by weighted least squares from two kinds
    of start: OpenCV SQPnP at focal lengths from 18 to 300 mm (36 mm sensor width), and look-at cameras spread round
    the points above the ground (12 directions x 4 heights x 8 focal lengths). Cameras below `min_cam_z` (car frame,
    ground z = 0) are refused: near-flat landmark sets (a tail seen from behind) also fit a mirror camera under the
    ground, which renders the floor from below. Returns (params, cost) or raises CarRefError."""
    import cv2
    from scipy.optimize import least_squares
    X, U = np.asarray(X, float), np.asarray(U, float)
    if len(X) < 4:
        raise CarRefError("need at least 4 landmarks")
    w = np.ones(len(X)) if weights is None else np.asarray(weights, float)

    floor = -1e9 if min_cam_z is None else min_cam_z

    def res(p):
        P, _ = project(X, p, W, H)
        cz = (-_rot(p[:3]).T @ p[3:6])[2]
        below = max(0.0, floor + 0.01 - cz)              # the floor as a wall inside the fit, not only a filter after
        return np.r_[((P - U) * np.sqrt(w)[:, None]).ravel(), 2e4 * below]

    starts = []
    for lens in (lenses if lenses is not None else np.geomspace(18, 300, 40)):
        f0 = lens / 36.0 * W
        K = np.array([[f0, 0, W / 2], [0, f0, H / 2], [0, 0, 1]], float)
        try:
            ok, rv, tv = cv2.solvePnP(X, U, K, None, flags=cv2.SOLVEPNP_SQPNP)
        except cv2.error:
            ok = False
        if ok:
            starts.append(np.r_[rv.ravel(), tv.ravel(), f0])
    centre = X.mean(axis=0)
    ext_w = max(np.ptp(X, axis=0).max(), 0.1)
    ext_px = max(np.ptp(U, axis=0).max(), 10.0)
    for lens in np.geomspace(20, 250, 8):
        f0 = lens / 36.0 * W
        d = f0 * ext_w / ext_px
        for az in np.radians(np.arange(0, 360, 30)):
            for el in np.radians((1, 6, 18, 35)):
                C = centre + d * np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
                if C[2] < min_cam_z:
                    continue
                rv, tv = look_at(C, centre)
                starts.append(np.r_[rv, tv, f0])
    best = None
    for x0 in starts:
        try:
            r = least_squares(res, x0, x_scale="jac", max_nfev=400)
        except ValueError:
            continue
        _, depth = project(X, r.x, W, H)
        if (depth <= 0).any() or r.x[6] <= 0:
            continue
        if min_cam_z is not None and (-_rot(r.x[:3]).T @ r.x[3:6])[2] < min_cam_z:
            continue
        if best is None or r.cost < best.cost:
            best = r
    if best is None:
        raise CarRefError("no camera found")
    return best.x, float(best.cost)


def to_blender(p, W):
    """Blender camera (location, rotation_quaternion w x y z, lens mm on a 36 mm sensor width, sensor fit horizontal)."""
    from scipy.spatial.transform import Rotation
    R = _rot(p[:3])
    C = -R.T @ p[3:6]
    q = Rotation.from_matrix(R.T @ np.diag([1, -1, -1])).as_quat()
    return {"location": [round(float(v), 4) for v in C],
            "rotation_quaternion": [float(q[3]), float(q[0]), float(q[1]), float(q[2])],
            "lens": round(float(p[6]) * 36.0 / W, 3)}


def blender_ray(cam, u, v, W, H):
    """World ray (origin, direction) through pixel (u, v) of a Blender camera dict from to_blender."""
    from scipy.spatial.transform import Rotation
    q = cam["rotation_quaternion"]
    Rb = Rotation.from_quat([q[1], q[2], q[3], q[0]]).as_matrix()
    f = cam["lens"] / 36.0 * W
    return np.array(cam["location"], float), Rb @ np.array([(u - W / 2) / f, -(v - H / 2) / f, -1.0])


def backproject(cam, u, v, axis, value, W, H):
    """Car-frame point where pixel (u, v)'s ray meets the plane axis = value (axis in 'xyz')."""
    o, d = blender_ray(cam, u, v, W, H)
    k = "xyz".index(axis)
    if abs(d[k]) < 1e-9:
        raise CarRefError(f"the ray runs along the {axis} plane")
    return o + (value - o[k]) / d[k] * d


def move_to_ray(Xi, u, cam, W, H):
    """World shift that puts model point Xi on pixel u's ray, at Xi's own depth along the camera axis."""
    o, d = blender_ray(cam, u[0], u[1], W, H)
    from scipy.spatial.transform import Rotation
    q = cam["rotation_quaternion"]
    axis = Rotation.from_quat([q[1], q[2], q[3], q[0]]).as_matrix() @ np.array([0, 0, -1.0])
    depth = (np.asarray(Xi) - o) @ axis
    return o + d * depth / (d @ axis) - np.asarray(Xi)


def solve_frames(ref, model, frames=None, anchor_weight=1.0, other_weight=0.25):
    """Solve every reference frame. Returns the match dict (per frame: camera, rms, points, missing)."""
    W, H = ref["size"]
    out = {"schema": "bfs.car-match.v1", "size": [W, H], "frames": {}}
    for fr, spec in ref["frames"].items():
        if frames and fr not in frames:
            continue
        names = [n for n in spec["points"] if n in model]
        missing = [n for n in spec["points"] if n not in model]
        anchors = set(spec.get("anchors", names))
        X = np.array([model[n] for n in names], float)
        U = np.array([spec["points"][n] for n in names], float)
        w = np.array([anchor_weight if n in anchors else other_weight for n in names])
        try:
            p, _ = solve_camera(X, U, W, H, w)
        except CarRefError as exc:
            out["frames"][fr] = {"error": str(exc), "missing": missing}
            continue
        cam = to_blender(p, W)
        P, _ = project(X, p, W, H)
        e = np.linalg.norm(P - U, axis=1)
        isa = np.array([n in anchors for n in names])
        pts = {n: {"video_px": U[i].round(1).tolist(), "model_px": P[i].round(1).tolist(), "err_px": round(float(e[i]), 1),
                   "move_m": move_to_ray(X[i], U[i], cam, W, H).round(3).tolist(), "anchor": bool(isa[i])}
               for i, n in enumerate(names)}
        out["frames"][fr] = {"camera": cam, "rms_px_anchor": round(float(np.sqrt((e[isa] ** 2).mean())), 1),
                             "rms_px_all": round(float(np.sqrt((e ** 2).mean())), 1), "points": pts, "missing": missing}
    return out


def draw_match(frame_png, fr_result, out_jpg):
    from PIL import Image, ImageDraw
    im = Image.open(frame_png).convert("RGB")
    d = ImageDraw.Draw(im)
    for n, v in fr_result["points"].items():
        (ux, uy), (px, py) = v["video_px"], v["model_px"]
        d.line([(ux, uy), (px, py)], fill=(255, 255, 0), width=4)
        d.ellipse([ux - 12, uy - 12, ux + 12, uy + 12], outline=(0, 255, 0), width=5)
        d.ellipse([px - 9, py - 9, px + 9, py + 9], fill=(255, 40, 40))
        d.text((px + 14, py - 10), f"{n} {v['err_px']:.0f}px", fill=(255, 255, 255))
    im.resize((im.width // 2, im.height // 2)).save(out_jpg, quality=88)


# ---------- silhouette ----------

def iou_bands(model, vid, floor_cut=0.04):
    """IoU of two boolean masks with the lowest `floor_cut` of the joint box left out (tyre and shadow leaks), and the
    misses in the top/bottom/left/right quarter bands of that box."""
    ys = np.nonzero(model | vid)[0]
    if not len(ys):
        raise CarRefError("both masks are empty")
    keep = np.zeros_like(model)
    keep[:ys.max() - int((ys.max() - ys.min()) * floor_cut)] = True
    mv, vv = model & keep, vid & keep
    iou = (mv & vv).sum() / max((mv | vv).sum(), 1)
    only_v, only_m = vv & ~mv, mv & ~vv
    ys, xs = np.nonzero(mv | vv)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    bands = {}
    for nm, sl in (("top", (slice(y0, y0 + (y1 - y0) // 4), slice(None))),
                   ("bottom", (slice(y1 - (y1 - y0) // 4, y1 + 1), slice(None))),
                   ("left", (slice(None), slice(x0, x0 + (x1 - x0) // 4))),
                   ("right", (slice(None), slice(x1 - (x1 - x0) // 4, x1 + 1)))):
        bands[nm] = {"only_reference_px": int(only_v[sl].sum()), "only_model_px": int(only_m[sl].sum())}
    return float(iou), bands, mv, vv


def reference_mask(img_bgr, model):
    """Car cut out of a reference image by GrabCut: the model shrunk by 3 % of its box is sure foreground, the model
    grown a little probable foreground, the model box grown 8 % probable background, the rest background. Keeps the
    largest piece. The IoU then judges the outline band, which is what a shape fix changes."""
    import cv2
    H, W = model.shape
    ys, xs = np.nonzero(model)
    if not len(ys):
        raise CarRefError("the model outline is empty")
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    gx, gy = int((x1 - x0) * 0.08), int((y1 - y0) * 0.08)
    mask = np.full((H, W), cv2.GC_BGD, np.uint8)
    mask[max(0, y0 - gy):min(H, y1 + gy), max(0, x0 - gx):min(W, x1 + gx)] = cv2.GC_PR_BGD
    mask[cv2.dilate(model.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0] = cv2.GC_PR_FGD
    # the model's deep inside counts as sure car: a dark car on a dark ground otherwise collapses to its lit parts
    # (t028, SPRA: IoU 0.36 from the cut, not the model). Only the band near the outline is left to decide.
    k = max(5, int(0.03 * min(x1 - x0, y1 - y0)) | 1)
    mask[cv2.erode(model.astype(np.uint8), np.ones((k, k), np.uint8)) > 0] = cv2.GC_FGD
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(img_bgr, mask, None, bgd, fgd, 6, cv2.GC_INIT_WITH_MASK)
    m = np.isin(mask, (cv2.GC_FGD, cv2.GC_PR_FGD))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    if n > 1:
        m = lab == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return m


def clip_far(model, vid, band=0.04):
    """Drop reference-mask pixels further than band/2 x the model's size outside the model outline: GrabCut leaks into a
    wall, a pump or the ground shadow. Returns (clipped mask, pixels dropped). band 0 keeps everything."""
    if not band or not model.any():
        return vid, 0
    import cv2
    ys, xs = np.nonzero(model)
    k = max(3, int(band * max(xs.max() - xs.min(), ys.max() - ys.min())) | 1)
    near = cv2.dilate(model.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    return vid & near, int((vid & ~near).sum())


def silhouette(frame_png, render_rgba, out_png, size=(960, 540), band=0.04):
    import cv2
    W, H = size
    rgba = cv2.imread(str(render_rgba), cv2.IMREAD_UNCHANGED)
    if rgba is None or rgba.ndim < 3 or rgba.shape[2] < 4:
        raise CarRefError(f"not an RGBA render: {render_rgba}")
    model = cv2.resize(rgba[:, :, 3], (W, H), interpolation=cv2.INTER_AREA) > 127
    img = cv2.resize(cv2.imread(str(frame_png)), (W, H), interpolation=cv2.INTER_AREA)
    vid = reference_mask(img, model)
    vid, leak = clip_far(model, vid, band)
    iou, bands, mv, vv = iou_bands(model, vid)
    diff = np.zeros((H, W, 3), np.uint8)
    diff[mv & vv] = (110, 110, 110)
    diff[vv & ~mv] = (40, 40, 255)
    diff[mv & ~vv] = (255, 120, 40)
    over = img.copy()
    for m, col in ((vid, (40, 40, 255)), (model, (255, 160, 40))):
        cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(over, cs, -1, col, 2)
    cv2.putText(over, f"{Path(frame_png).stem} IoU {iou:.3f}", (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
    cv2.imwrite(str(out_png), np.hstack([over, diff]))
    return {"iou": round(iou, 4), "bands": bands, "clip_band": band, "leak_px_dropped": leak}


# ---------- gates ----------

def gates(match, sil=None, dims=None, prev=None, g=GATES):
    """Pass/fail per gate and per frame, the worst items first, and nearer/further per score against `prev`."""
    W = match["size"][0] if "size" in match else 3840
    rows = []
    for fr, v in match["frames"].items():
        if "camera" not in v:
            rows.append({"gate": "camera", "item": fr, "value": None, "limit": None, "pass": False})
            continue
        rows.append({"gate": "anchor_rms", "item": fr, "value": v["rms_px_anchor"] / W, "limit": g["anchor_rms_frac"],
                     "pass": v["rms_px_anchor"] / W <= g["anchor_rms_frac"]})
        for n, p in v["points"].items():
            rows.append({"gate": "landmark", "item": f"{fr}:{n}", "value": p["err_px"] / W, "limit": g["landmark_frac"],
                         "pass": p["err_px"] / W <= g["landmark_frac"], "move_m": p["move_m"]})
    for fr, v in (sil or {}).items():
        rows.append({"gate": "silhouette", "item": fr, "value": v["iou"], "limit": g["silhouette_iou"],
                     "pass": v["iou"] >= g["silhouette_iou"]})
    for k, v in (dims or {}).items():
        if v.get("target") is not None:
            rows.append({"gate": "dims", "item": k, "value": abs(v["delta_mm"]), "limit": g["dims_mm"],
                         "pass": abs(v["delta_mm"]) <= g["dims_mm"]})

    def badness(r):
        if r["value"] is None:
            return 1e9
        return (r["limit"] / max(r["value"], 1e-9)) if r["gate"] == "silhouette" else r["value"] / r["limit"]

    rows.sort(key=badness, reverse=True)
    if prev:
        old = {(r["gate"], r["item"]): r["value"] for r in prev.get("rows", [])}
        for r in rows:
            o = old.get((r["gate"], r["item"]))
            if o is None or r["value"] is None:
                continue
            better = r["value"] > o if r["gate"] == "silhouette" else r["value"] < o
            r["since_last"] = "same" if abs(r["value"] - o) < 1e-6 else ("nearer" if better else "further")
    passed = sum(r["pass"] for r in rows)
    return {"schema": "bfs.car-gates.v1", "gates": g, "passed": passed, "total": len(rows),
            "all_pass": passed == len(rows), "rows": rows}


# ---------- grid ----------

def grid(frame, out, box=None, step=100, max_w=1600, max_h=1100):
    from PIL import Image, ImageDraw
    im = Image.open(frame).convert("RGB")
    x0, y0, x1, y1 = box or (0, 0, im.width, im.height)
    c = im.crop((x0, y0, x1, y1))
    k = min(max_w / c.width, max_h / c.height)
    c = c.resize((int(c.width * k), int(c.height * k)))
    d = ImageDraw.Draw(c)
    for x in range((x0 // step + 1) * step, x1, step):
        X = (x - x0) * k
        d.line([(X, 0), (X, c.height)], fill=(0, 255, 0), width=1)
        d.text((X + 2, 2), str(x), fill=(0, 255, 0))
    for y in range((y0 // step + 1) * step, y1, step):
        Y = (y - y0) * k
        d.line([(0, Y), (c.width, Y)], fill=(0, 255, 255), width=1)
        d.text((2, Y + 2), str(y), fill=(0, 255, 255))
    c.save(out, quality=90)
    return k


# ---------- CLI ----------

def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def diagnose(ref, model, frame):
    """Why a camera solve stays loose. Fits every point with equal weight, then leaves each point out in turn: a misread
    point fits the rest well and itself badly (its rest rms drops a lot). Then adds radial lens distortion (k1, k2): if
    the rms falls only with it, the reference has a lens effect. If neither helps, the residual is systematic: a shared bias in the model along an axis
    the other stills cannot test (straight front and rear views do not test x), or the reference car is in another state
    in that shot. Leave-one-out cannot find a bias shared by several points; solve a second oblique still to tell."""
    from scipy.optimize import least_squares
    W, H = ref["size"]
    spec = ref["frames"][frame]
    names = [n for n in spec["points"] if n in model]
    X = np.array([model[n] for n in names], float)
    U = np.array([spec["points"][n] for n in names], float)

    def rms(e):
        return float(np.sqrt((e ** 2).mean()))

    def err(p, idx=None):
        return np.linalg.norm(project(X, p, W, H)[0] - U, axis=1)

    p_all, _ = solve_camera(X, U, W, H)
    e_all = err(p_all)
    out = {"frame": frame, "n": len(names), "rms_all": round(rms(e_all), 1),
           "lens_all": round(float(p_all[6]) * 36 / W, 1), "points": {}, "leave_one_out": {}}
    for n, e in zip(names, e_all):
        out["points"][n] = round(float(e), 1)
    for i, n in enumerate(names):
        idx = [j for j in range(len(names)) if j != i]
        if len(idx) < 4:
            break
        p, _ = solve_camera(X[idx], U[idx], W, H)
        e = err(p)
        out["leave_one_out"][n] = {"rest_rms": round(rms(e[idx]), 1), "own_px": round(float(e[i]), 1)}

    def dproj(q):
        uv, _ = project(X, q[:7], W, H)
        d = (uv - [W / 2, H / 2]) / (W / 2)
        r2 = (d ** 2).sum(1, keepdims=True)
        return [W / 2, H / 2] + d * (1 + q[7] * r2 + q[8] * r2 ** 2) * (W / 2)

    best = min((least_squares(lambda q: (dproj(q) - U).ravel(), np.r_[p_all, k, 0.0], x_scale="jac")
                for k in (-0.3, -0.1, 0.0, 0.1, 0.3)), key=lambda r: r.cost)
    e_d = np.linalg.norm(dproj(best.x) - U, axis=1)
    out["distortion"] = {"rms": round(rms(e_d), 1), "k1": round(float(best.x[7]), 3), "k2": round(float(best.x[8]), 3),
                         "lens": round(float(best.x[6]) * 36 / W, 1)}
    loo = out["leave_one_out"]
    worst = min(loo, key=lambda n: loo[n]["rest_rms"]) if loo else None
    if worst and loo[worst]["rest_rms"] < 0.6 * out["rms_all"]:
        out["verdict"] = f"misread point: {worst} (the rest fit at {loo[worst]['rest_rms']} px)"
    elif out["distortion"]["rms"] < 0.6 * out["rms_all"] and 10 < out["distortion"]["lens"] < 400:
        out["verdict"] = "lens distortion in the reference"
    else:
        out["verdict"] = ("systematic: no single point and no lens effect explains it; either the model is off along an axis "
                          "the other stills do not test, or the car is in another state here; solve a second oblique still")
    return out


def blender_project(cam, X, W, H):
    """Pixels (u, v) of world points X [n, 3] through a Blender camera dict; points behind the camera are NaN."""
    from scipy.spatial.transform import Rotation
    q = cam["rotation_quaternion"]
    Rb = Rotation.from_quat([q[1], q[2], q[3], q[0]]).as_matrix()
    c = (np.asarray(X, float) - np.array(cam["location"], float)) @ Rb      # camera frame: looks down -z
    f = cam["lens"] / 36.0 * W
    with np.errstate(divide="ignore", invalid="ignore"):
        u = W / 2 + f * c[:, 0] / -c[:, 2]
        v = H / 2 - f * c[:, 1] / -c[:, 2]
    bad = c[:, 2] >= 0
    u[bad] = np.nan
    v[bad] = np.nan
    return np.column_stack([u, v])


def point_polyline_distance(P, L, closed=False):
    """Distance of each 2D point in P [n, 2] to the polyline L [m, 2]."""
    P, L = np.asarray(P, float), np.asarray(L, float)
    if closed:
        L = np.vstack([L, L[:1]])
    if len(L) == 1:
        return np.linalg.norm(P - L[0], axis=1)
    a, b = L[:-1], L[1:]
    d = np.full(len(P), np.inf)
    for (ax, ay), (bx, by) in zip(a, b):
        ex, ey = bx - ax, by - ay
        t = np.clip(((P[:, 0] - ax) * ex + (P[:, 1] - ay) * ey) / (ex * ex + ey * ey + 1e-12), 0, 1)
        d = np.minimum(d, np.hypot(P[:, 0] - ax - t * ex, P[:, 1] - ay - t * ey))
    return d


def densify(L, step):
    """Resample a polyline (pixels) so consecutive points are at most `step` apart."""
    L = np.asarray(L, float)
    out = [L[0]]
    for a, b in zip(L[:-1], L[1:]):
        n = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
        out += [a + (b - a) * k / n for k in range(1, n + 1)]
    return np.array(out)


def lines_score(ref, model, match, frames=None, tol_frac=0.005):
    """Feature-line accuracy: every traced reference line (pixels) against the same named model line (3D, car frame)
    projected through the solved camera. Per line: mean and worst distance of the reference points to the projected
    model line, and the share within tol (tol_frac x image width). Overall: share of all reference points within tol.
    Lighting-independent (unlike edge maps): it judges where the forms are, not how they reflect."""
    W, H = match.get("size", ref.get("size", [3840, 2160]))
    tol = tol_frac * W
    out = {"schema": "bfs.car-lines.v1", "tol_px": round(tol, 1), "tol_frac": tol_frac, "frames": {}}
    for fr, spec in ref["frames"].items():
        if frames and fr not in frames:
            continue
        cam = match["frames"].get(fr, {}).get("camera")
        if cam is None:
            out["frames"][fr] = {"error": "no solved camera for this frame"}
            continue
        rows, hits, total = {}, 0, 0
        for name, ln in spec["lines"].items():
            if name not in model:
                rows[name] = {"missing_in_model": True}
                continue
            M = blender_project(cam, model[name]["points"], W, H)
            M = M[~np.isnan(M).any(axis=1)]
            if len(M) == 0:
                rows[name] = {"behind_camera": True}
                continue
            R = densify(ln["px"], tol / 2)
            d = point_polyline_distance(R, M, closed=model[name].get("closed", False))
            k = int((d <= tol).sum())
            hits, total = hits + k, total + len(d)
            rows[name] = {"mean_px": round(float(d.mean()), 1), "max_px": round(float(d.max()), 1),
                          "within_tol": round(k / len(d), 3), "n": len(d), "model_px": M.round(1).tolist()}
        out["frames"][fr] = {"accuracy": round(hits / max(total, 1), 3), "points": total, "lines": rows}
    tot = [(v["accuracy"], v["points"]) for v in out["frames"].values() if "accuracy" in v]
    out["accuracy"] = round(sum(a * n for a, n in tot) / max(sum(n for _, n in tot), 1), 3) if tot else None
    return out


def draw_lines(frame_png, ref_frame, fr_result, out_jpg):
    """The still with the traced reference lines (green) and the projected model lines (red), worst lines labelled."""
    from PIL import Image, ImageDraw
    im = Image.open(frame_png).convert("RGB")
    d = ImageDraw.Draw(im)
    for name, ln in ref_frame["lines"].items():
        r = fr_result["lines"].get(name, {})
        d.line([tuple(p) for p in ln["px"]], fill=(40, 255, 80), width=6)
        if "model_px" in r:
            d.line([tuple(p) for p in r["model_px"]], fill=(255, 50, 50), width=5)
            u, v = ln["px"][0]
            d.text((u + 8, v - 26), f"{name} {r['within_tol']:.0%} ({r['mean_px']:.0f}px)", fill=(255, 255, 255))
    d.text((30, 30), f"accuracy {fr_result['accuracy']:.1%} of {fr_result['points']} points", fill=(255, 255, 0))
    im.resize((im.width // 2, im.height // 2)).save(out_jpg, quality=88)


def audit(details, manifest):
    """Detail audit: every detail read off the reference (catalogue `bfs.car-details.v1`) against the objects the build
    wrote (`check/car_<tag>_parts.json`: {object name: {"part", "flat", "faces"}}). A detail is built when every object
    prefix it names is present and at least one of them is real geometry (not marked `flat`); flat when only textured
    stand-ins exist; missing otherwise; skip when the catalogue says so (third-party marks). Also coverage per still:
    built details over the details seen in that still."""
    names = list(manifest)
    rows, per_still = [], {}
    for d in details["details"]:
        if d.get("status") == "skip":
            rows.append({"id": d["id"], "name": d["name"], "status": "skip", "why": d.get("why", "")})
            continue
        hits = {p: [n for n in names if n.startswith(p)] for p in d["objects"]}
        if not d["objects"] or not all(hits.values()):
            st = "missing"
        elif all(manifest[n].get("flat") for v in hits.values() for n in v):
            st = "flat"
        else:
            st = "built"
        rows.append({"id": d["id"], "name": d["name"], "status": st,
                     "objects": sum(len(v) for v in hits.values()),
                     "missing_prefixes": [p for p, v in hits.items() if not v]})
        for fr in d.get("seen", []):
            c = per_still.setdefault(fr, [0, 0])
            c[1] += 1
            c[0] += st == "built"
    counts = {k: sum(r["status"] == k for r in rows) for k in ("built", "flat", "missing", "skip")}
    return {"schema": "bfs.car-audit.v1", "counts": counts, "rows": rows,
            "coverage": {fr: round(a / b, 3) for fr, (a, b) in sorted(per_still.items())},
            "all_built": counts["flat"] == 0 and counts["missing"] == 0}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bfs.carref")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("grid")
    s.add_argument("--frame", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--box", nargs=4, type=int)
    s.add_argument("--step", type=int, default=100)
    s = sub.add_parser("solve")
    s.add_argument("--ref", required=True)
    s.add_argument("--model", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--frames-dir")
    s.add_argument("--frames", nargs="*")
    s = sub.add_parser("back")
    s.add_argument("--match", required=True)
    s.add_argument("--frame", required=True)
    s.add_argument("--pt", nargs=5, action="append", required=True, metavar=("NAME", "U", "V", "AXIS", "VALUE"))
    s.add_argument("--out")
    s = sub.add_parser("sil")
    s.add_argument("--frames-dir", required=True)
    s.add_argument("--renders", required=True, help='pattern with {frame}, e.g. "renders/X/car_c1_match_{frame}.png"')
    s.add_argument("--out-dir", required=True)
    s.add_argument("--frames", nargs="+", required=True)
    s.add_argument("--tag", default="model")
    s = sub.add_parser("gates")
    s.add_argument("--match", required=True)
    s.add_argument("--sil")
    s.add_argument("--dims")
    s.add_argument("--prev")
    s.add_argument("--out")
    s = sub.add_parser("lines")
    s.add_argument("--ref", required=True, help="traced reference lines, bfs.car-ref-lines.v1")
    s.add_argument("--model", required=True, help="model feature lines, bfs.car-lines3d.v1")
    s.add_argument("--match", required=True)
    s.add_argument("--frames", nargs="+")
    s.add_argument("--tol", type=float, default=0.005, help="tolerance as a share of the image width")
    s.add_argument("--frames-dir", help="draw overlays <out stem>_<frame>.jpg from these stills")
    s.add_argument("--out")
    s = sub.add_parser("audit")
    s.add_argument("--details", required=True)
    s.add_argument("--parts", required=True)
    s.add_argument("--out")
    s = sub.add_parser("diag")
    s.add_argument("--ref", required=True)
    s.add_argument("--model", required=True)
    s.add_argument("--frame", required=True)
    s.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "grid":
            k = grid(a.frame, a.out, a.box, a.step)
            print(f"wrote {a.out} (scale {k:.4f}; grid labels are original pixels)")
        elif a.cmd == "solve":
            res = solve_frames(_load(a.ref), _load(a.model), a.frames)
            res.update({"ref": a.ref, "model": a.model})
            Path(a.out).write_text(json.dumps(res, indent=1))
            for fr, v in res["frames"].items():
                if "camera" not in v:
                    print(fr, v["error"])
                    continue
                print(f"{fr}: lens {v['camera']['lens']} mm, rms anchor {v['rms_px_anchor']} px, all {v['rms_px_all']} px",
                      "missing " + ", ".join(v["missing"]) if v["missing"] else "")
                for n, p in sorted(v["points"].items(), key=lambda t: -t[1]["err_px"]):
                    print(f"   {n:22s} {p['err_px']:7.1f} px  move {p['move_m']}{'  anchor' if p['anchor'] else ''}")
                if a.frames_dir and (Path(a.frames_dir) / f"{fr}.png").exists():
                    draw_match(Path(a.frames_dir) / f"{fr}.png", v, Path(a.out).with_name(Path(a.out).stem + f"_{fr}.jpg"))
        elif a.cmd == "back":
            m = _load(a.match)
            W, H = m.get("size", [3840, 2160])
            cam = m["frames"][a.frame]["camera"]
            res = {}
            for name, u, v, axis, val in a.pt:
                p = backproject(cam, float(u), float(v), axis, float(val), W, H)
                res[name] = [round(float(c), 4) for c in p]
                print(f"{name:22s} x {p[0]:+.3f}  y {p[1]:+.3f}  z {p[2]:+.3f}")
            if a.out:
                Path(a.out).write_text(json.dumps(res, indent=1))
        elif a.cmd == "sil":
            rep = {}
            for fr in a.frames:
                out = Path(a.out_dir) / f"{a.tag}_sil_{fr}.png"
                rep[fr] = silhouette(Path(a.frames_dir) / f"{fr}.png", a.renders.format(frame=fr), out)
                print(fr, "IoU", rep[fr]["iou"], rep[fr]["bands"])
            (Path(a.out_dir) / f"{a.tag}_sil.json").write_text(json.dumps(rep, indent=1))
        elif a.cmd == "lines":
            ref, model = _load(a.ref), _load(a.model)
            r = lines_score(ref, model.get("lines", model), _load(a.match), a.frames, a.tol)
            print(f"feature-line accuracy {r['accuracy']:.1%} within {r['tol_frac']:.1%} of the image width")
            for fr, v in r["frames"].items():
                if "error" in v:
                    print(f"  {fr}: {v['error']}")
                    continue
                print(f"  {fr}: {v['accuracy']:.1%} of {v['points']} points")
                for name, row in sorted(v["lines"].items(), key=lambda kv: kv[1].get("within_tol", -1)):
                    if "within_tol" in row:
                        print(f"     {name:26s} {row['within_tol']:6.1%}  mean {row['mean_px']:6.1f}px  worst {row['max_px']:6.1f}px")
                    else:
                        print(f"     {name:26s} {', '.join(k for k in row)}")
            if a.out:
                Path(a.out).write_text(json.dumps(r, indent=1))
                if a.frames_dir:
                    for fr, v in r["frames"].items():
                        if "lines" in v:
                            draw_lines(Path(a.frames_dir) / f"{fr}.png", ref["frames"][fr], v,
                                       str(Path(a.out).with_suffix("")) + f"_{fr}.jpg")
        elif a.cmd == "audit":
            r = audit(_load(a.details), _load(a.parts))
            print("details:", ", ".join(f"{k} {v}" for k, v in r["counts"].items()) + ("  ALL BUILT" if r["all_built"] else ""))
            for row in r["rows"]:
                if row["status"] != "built":
                    extra = row.get("why") or ", ".join(row.get("missing_prefixes", []))
                    print(f"  {row['status']:8s} {row['id']} {row['name']}  {extra}")
            print("coverage per still:", "  ".join(f"{k} {v:.0%}" for k, v in r["coverage"].items()))
            if a.out:
                Path(a.out).write_text(json.dumps(r, indent=1))
        elif a.cmd == "diag":
            d = diagnose(_load(a.ref), _load(a.model), a.frame)
            print(f"{d['frame']}: {d['n']} points, all-equal rms {d['rms_all']} px (lens {d['lens_all']} mm); "
                  f"with distortion {d['distortion']['rms']} px (k1 {d['distortion']['k1']})")
            for n, v in sorted(d["leave_one_out"].items(), key=lambda t: t[1]["rest_rms"]):
                print(f"   without {n:20s} rest {v['rest_rms']:6.1f} px   its own {v['own_px']:6.1f} px")
            print("verdict:", d["verdict"])
            if a.out:
                Path(a.out).write_text(json.dumps(d, indent=1))
        elif a.cmd == "gates":
            res = gates(_load(a.match), _load(a.sil) if a.sil else None, _load(a.dims) if a.dims else None,
                        _load(a.prev) if a.prev else None)
            print(f"passed {res['passed']} of {res['total']}" + ("  ALL PASS" if res["all_pass"] else ""))
            for r in res["rows"][:20]:
                if not r["pass"] or r.get("since_last"):
                    val = "none" if r["value"] is None else f"{r['value']:.4f}"
                    print(f"  {'PASS' if r['pass'] else 'FAIL'} {r['gate']:10s} {r['item']:28s} {val} (limit {r['limit']})"
                          f" {r.get('since_last', '')}")
            if a.out:
                Path(a.out).write_text(json.dumps(res, indent=1))
    except CarRefError as exc:
        print("error:", exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
