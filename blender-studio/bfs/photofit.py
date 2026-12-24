"""Read a photo accurately: the camera from objects of known size, where things stand, how big, which way they face.

    python -m bfs.photofit fit   --obs <observations.json> [--size 900,1600]            camera (field of view, pitch, height)
    python -m bfs.photofit check --obs <observations.json> --cam fov,pitch,height       how well objects fit that camera
    python -m bfs.photofit plan  --cam fov,pitch,height --features "leaf=0.06@5,twig=0.005@5,machine=2.5@15"
    python -m bfs.photofit blob  --photo <photo> --render <render> --hue 35,60 --window x0,y0,x1,y1      the same object in two pictures: offset and size

Observations (schema bs.photofit.v1), pixels with (0, 0) at the top left, x right, y down:
    {"size": [900, 1600], "objects": [{"name": "machine", "foot": [773, 953], "head": [773, 750], "height_m": 2.55}, ...],
     "horizon_y": 840 (optional), "known_distances": [{"a": [350,1330], "b": [870,1250], "metres": 1.85, "on_ground": true}]}

A single photo does not give the lens. Objects of known height standing on a flat ground, seen at different depths, do:
each one constrains (vertical field of view, pitch, camera height). With fewer than three at different depths, or
nearly the same depth, the fit leans on weak priors and says so (the "weak" flag and the spread of the solution).
World axes as in bfs.sunfit: x right, y forward, z up, camera yaw does not matter for heights. Pure numpy.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

from . import sunfit

SCHEMA = "bs.photofit.v1"
PRIOR = {"fov_v": (65.0, 15.0), "height": (1.6, 0.6)}     # weak: a phone's long side, a person's eye height


class FitError(ValueError):
    pass


# ---------------------------------------------------------------- geometry of one photo

def height_from_pixels(cam, foot_px, head_px, ground_z=0.0):
    """Height in metres of a vertical object whose foot stands on the plane z = ground_z (camera z is cam.position[2]),
    from the pixel of its foot and the pixel of its top. None when the foot looks at or above the horizon."""
    foot = sunfit.ground_point(cam, foot_px, ground_z)
    if foot is None:
        return None
    r = sunfit.camera_rays(cam, [head_px])[0]
    c = cam.position
    base = np.array([foot[0], foot[1], ground_z])
    # least squares for s, z in: c + s r = base + z e3
    a = np.stack([r, -np.array([0.0, 0.0, 1.0])], axis=1)
    sol, *_ = np.linalg.lstsq(a, base - c, rcond=None)
    return float(sol[1])


def distance_of(cam, foot_px, ground_z=0.0):
    """Ground distance from the camera to a foot pixel, metres, or None."""
    g = sunfit.ground_point(cam, foot_px, ground_z)
    return None if g is None else float(math.hypot(g[0] - cam.position[0], g[1] - cam.position[1]))


def metres_per_pixel(cam, distance_m) -> float:
    """How much of the world one pixel covers at this distance (across the picture)."""
    return float(distance_m / cam.focal_px)


def feature_pixels(cam, size_m, distance_m) -> float:
    """How many pixels wide something of size_m looks at distance_m."""
    return float(size_m * cam.focal_px / distance_m)


def detail_plan(cam, features) -> list:
    """For (name, size_m, distance_m): its size in pixels and how to build it. 3 px or more across: real geometry;
    1 to 3 px: a bump or colour texture; under 1 px: leave to the average (a texture's mean colour)."""
    out = []
    for name, size, dist in features:
        px = feature_pixels(cam, size, dist)
        how = "geometry" if px >= 3.0 else "bump or colour texture" if px >= 1.0 else "average colour only"
        out.append({"name": name, "size_m": size, "distance_m": dist, "pixels": round(px, 2), "build_as": how})
    return out


def yaw_from_faces(rear_px, side_px, width_m, depth_m):
    """For a box seen from outside, far enough that perspective is small (weak perspective): the angle between the viewing
    direction TO THE BOX (the line of sight, not the camera axis) and the box's rear normal, from the pixel widths of its rear
    face and of its side face. Returns degrees (0: the rear faces us exactly). Off the camera axis the box's turn against +y is
    this angle minus the bearing of the box (bearing_of). The approximation reads a few degrees low when the box is closer than
    about ten times its depth: use it for objects that are far. Width is the rear face's real width, depth the side face's real length."""
    if rear_px <= 0 or width_m <= 0 or depth_m <= 0:
        raise FitError("widths must be positive")
    return math.degrees(math.atan2(max(side_px, 0.0) / depth_m, rear_px / width_m))


def bearing_of(cam, foot_px) -> float:
    """Direction from the camera to a ground point, degrees to the right of straight ahead (+y)."""
    g = sunfit.ground_point(cam, foot_px)
    if g is None:
        raise FitError("that pixel does not look at the ground")
    return math.degrees(math.atan2(g[0] - cam.position[0], g[1] - cam.position[1]))


def facing_yaw_to_blender(bearing_deg, away=True):
    """The Blender z rotation (degrees; positive turns LEFT) of an object that must face away from the camera along its line
    of sight (away=True) or toward it. The object's local +y is its front."""
    return -bearing_deg if away else 180.0 - bearing_deg


def distance_between(cam, px_a, px_b, ground_z=0.0):
    """Metres between two ground points seen at two pixels."""
    a, b = sunfit.ground_point(cam, px_a, ground_z), sunfit.ground_point(cam, px_b, ground_z)
    if a is None or b is None:
        raise FitError("a pixel does not look at the ground")
    return float(np.linalg.norm(a - b))


def reprojection_errors(cam, landmarks) -> dict:
    """landmarks: [{"name", "world": [x, y, z], "pixel": [x, y]}]: where the world point lands against where it should.
    Returns the error of each in pixels, their mean and worst."""
    rows = []
    for lm in landmarks:
        px = sunfit.pixel_of(cam, [lm["world"]])[0]
        err = float(np.hypot(px[0] - lm["pixel"][0], px[1] - lm["pixel"][1])) if np.all(np.isfinite(px)) else float("inf")
        rows.append({"name": lm["name"], "projected": [round(float(px[0]), 1), round(float(px[1]), 1)], "wanted": list(lm["pixel"]), "error_px": round(err, 1)})
    finite = [r["error_px"] for r in rows if math.isfinite(r["error_px"])]
    return {"rows": rows, "mean_px": round(float(np.mean(finite)), 1) if finite else None, "worst_px": max(finite) if finite else None}


# ---------------------------------------------------------------- measuring an object in a picture, to compare two pictures

def color_blob(img8, hue_range, min_sat=0.45, min_val=0.35, window=None) -> dict:
    """Bounding box, centroid and pixel count of the pixels whose hue lies in hue_range (degrees, 0 to 360) and that are
    saturated and bright enough: a way to find a yellow machine or a hi-vis jacket in a picture. window = (x0, y0, x1, y1)
    limits the search. Returns {"found": False} when nothing matches."""
    from PIL import Image
    arr = np.asarray(img8)
    hsv = np.asarray(Image.fromarray(arr.astype(np.uint8)).convert("HSV"), dtype=np.float32) / 255.0
    hue = hsv[..., 0] * 360.0
    mask = (hue >= hue_range[0]) & (hue <= hue_range[1]) & (hsv[..., 1] >= min_sat) & (hsv[..., 2] >= min_val)
    if window:
        x0, y0, x1, y1 = window
        keep = np.zeros_like(mask)
        keep[y0:y1, x0:x1] = True
        mask &= keep
    ys, xs = np.nonzero(mask)
    if len(xs) < 20:
        return {"found": False}
    return {"found": True, "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())], "centroid": [float(xs.mean()), float(ys.mean())],
            "pixels": int(len(xs)), "width": int(xs.max() - xs.min() + 1), "height": int(ys.max() - ys.min() + 1)}


def compare_blobs(photo, render) -> dict:
    """Where and how big the same object is in two pictures: centre offset, size ratio, in pixels and percent."""
    if not (photo.get("found") and render.get("found")):
        return {"comparable": False, "photo": photo, "render": render}
    dx = render["centroid"][0] - photo["centroid"][0]
    dy = render["centroid"][1] - photo["centroid"][1]
    return {"comparable": True, "offset_px": [round(dx, 1), round(dy, 1)], "offset_distance_px": round(math.hypot(dx, dy), 1),
            "width_ratio": round(render["width"] / photo["width"], 3), "height_ratio": round(render["height"] / photo["height"], 3),
            "area_ratio": round(render["pixels"] / photo["pixels"], 3), "photo": photo, "render": render}


# ---------------------------------------------------------------- fitting the camera

def _residuals(theta, objects, size, horizon_y, distances, prior_weight):
    fov, pitch, height = theta
    cam = sunfit.CameraModel(position=(0.0, 0.0, height), yaw=0.0, pitch=pitch, fov_v=fov, size=size)
    res = []
    for o in objects:
        h = height_from_pixels(cam, o["foot"], o["head"])
        res.append(10.0 if h is None else (h - o["height_m"]) / o["height_m"])
    if horizon_y is not None:
        est = size[1] / 2.0 + cam.focal_px * math.tan(math.radians(pitch))
        res.append((est - horizon_y) / (size[1] * 0.05))
    for d in distances:
        a, b = sunfit.ground_point(cam, d["a"]), sunfit.ground_point(cam, d["b"])
        res.append(10.0 if a is None or b is None else (float(np.linalg.norm(a - b)) - d["metres"]) / d["metres"])
    res.append(prior_weight * (fov - PRIOR["fov_v"][0]) / PRIOR["fov_v"][1])
    res.append(prior_weight * (height - PRIOR["height"][0]) / PRIOR["height"][1])
    return np.array(res)


def fit_camera(observations, size=None, start=(65.0, 0.0, 1.6), prior_weight=0.05, iterations=60) -> dict:
    """Levenberg-Marquardt over (vertical fov, pitch, camera height). Returns the solution, the residual of every object
    (relative height error) and flags: "weak" when there are fewer than three objects at clearly different depths."""
    size = tuple(observations.get("size", size or (900, 1600)))
    objects = observations.get("objects", [])
    distances = observations.get("known_distances", [])
    horizon = observations.get("horizon_y")
    if len(objects) + len(distances) + (horizon is not None) < 2:
        raise FitError("give at least two measurements (objects, known distances or a horizon)")
    theta = np.array(start, dtype=float)
    lam = 1e-2
    cost = lambda t: float(np.sum(_residuals(t, objects, size, horizon, distances, prior_weight) ** 2))
    best = cost(theta)
    for _ in range(iterations):
        r0 = _residuals(theta, objects, size, horizon, distances, prior_weight)
        jac = np.zeros((len(r0), 3))
        for k in range(3):
            step = np.zeros(3)
            step[k] = (0.05, 0.02, 0.005)[k]
            jac[:, k] = (_residuals(theta + step, objects, size, horizon, distances, prior_weight) - r0) / step[k]
        a = jac.T @ jac + lam * np.eye(3)
        delta = np.linalg.solve(a, -jac.T @ r0)
        trial = theta + delta
        trial[0] = float(np.clip(trial[0], 20.0, 120.0))
        trial[2] = float(np.clip(trial[2], 0.3, 6.0))
        c = cost(trial)
        if c < best:
            theta, best, lam = trial, c, max(lam / 3.0, 1e-6)
            if np.linalg.norm(delta) < 1e-7:
                break
        else:
            lam *= 4.0
            if lam > 1e8:
                break
    cam = sunfit.CameraModel(position=(0.0, 0.0, theta[2]), yaw=0.0, pitch=theta[1], fov_v=theta[0], size=size)
    rows = []
    for o in objects:
        h = height_from_pixels(cam, o["foot"], o["head"])
        rows.append({"name": o.get("name", "?"), "height_m": o["height_m"], "fitted_m": None if h is None else round(h, 3),
                     "error_pct": None if h is None else round(100 * (h - o["height_m"]) / o["height_m"], 1),
                     "distance_m": None if distance_of(cam, o["foot"]) is None else round(distance_of(cam, o["foot"]), 1)})
    depths = [r["distance_m"] for r in rows if r["distance_m"]]
    spread = (max(depths) / min(depths)) if len(depths) >= 2 and min(depths) > 0 else 1.0
    weak = len(objects) < 3 or spread < 1.8
    return {"schema": SCHEMA, "fov_v": round(float(theta[0]), 2), "fov_h": round(cam.fov_h, 2), "pitch": round(float(theta[1]), 2),
            "height": round(float(theta[2]), 3), "cost": round(best, 6), "objects": rows, "depth_spread": round(float(spread), 2),
            "weak": bool(weak), "note": ("few objects or all at about the same depth: the lens is mostly the prior" if weak else "constrained")}


def summary(result) -> str:
    lines = [f"camera: vertical fov {result['fov_v']} deg (horizontal {result['fov_h']}), pitch {result['pitch']} deg, height {result['height']} m"
             f"{'  [WEAK: ' + result['note'] + ']' if result['weak'] else ''}"]
    for r in result["objects"]:
        lines.append(f"  {r['name']:<14} real {r['height_m']} m, fitted {r['fitted_m']} m ({r['error_pct']} %), {r['distance_m']} m away")
    return "\n".join(lines)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m bfs.photofit")
    sub = ap.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fit")
    f.add_argument("--obs", required=True)
    f.add_argument("--size")
    c = sub.add_parser("check")
    c.add_argument("--obs", required=True)
    c.add_argument("--cam", required=True)
    b = sub.add_parser("blob")
    b.add_argument("--photo", required=True)
    b.add_argument("--render", required=True)
    b.add_argument("--hue", default="35,60", help="hue range in degrees, e.g. 35,60 for yellow")
    b.add_argument("--window", help="x0,y0,x1,y1 search box (pixels of the photo; the render is scaled to the photo's size)")
    b.add_argument("--min-sat", type=float, default=0.45)
    b.add_argument("--min-val", type=float, default=0.35)
    p = sub.add_parser("plan")
    p.add_argument("--cam", required=True)
    p.add_argument("--features", required=True)
    p.add_argument("--size", default="900,1600")
    args = ap.parse_args(argv)
    try:
        if args.command == "fit":
            obs = json.loads(Path(args.obs).read_text(encoding="utf-8"))
            size = tuple(int(v) for v in args.size.split(",")) if args.size else None
            result = fit_camera(obs, size)
            print(summary(result))
            return 1 if result["weak"] else 0
        if args.command == "blob":
            from PIL import Image
            photo = Image.open(args.photo).convert("RGB")
            render = Image.open(args.render).convert("RGB").resize(photo.size)
            window = tuple(int(v) for v in args.window.split(",")) if args.window else None
            hue = tuple(float(v) for v in args.hue.split(","))
            r = compare_blobs(color_blob(np.asarray(photo), hue, args.min_sat, args.min_val, window), color_blob(np.asarray(render), hue, args.min_sat, args.min_val, window))
            if not r["comparable"]:
                print("not found in both pictures:", {k: r[k] for k in ("photo", "render")})
                return 1
            print(f"photo  bbox {r['photo']['bbox']}  {r['photo']['width']}x{r['photo']['height']} px")
            print(f"render bbox {r['render']['bbox']}  {r['render']['width']}x{r['render']['height']} px")
            print(f"centre offset {r['offset_px']} px ({r['offset_distance_px']} px), width x{r['width_ratio']}, height x{r['height_ratio']}, area x{r['area_ratio']}")
            return 0
        fov, pitch, height = (float(v) for v in args.cam.split(","))
        if args.command == "check":
            obs = json.loads(Path(args.obs).read_text(encoding="utf-8"))
            size = tuple(obs.get("size", (900, 1600)))
            cam = sunfit.CameraModel(position=(0.0, 0.0, height), pitch=pitch, fov_v=fov, size=size)
            for o in obs.get("objects", []):
                h = height_from_pixels(cam, o["foot"], o["head"])
                print(f"{o.get('name', '?'):<14} real {o['height_m']} m, this camera says {None if h is None else round(h, 3)} m")
            return 0
        size = tuple(int(v) for v in args.size.split(","))
        cam = sunfit.CameraModel(position=(0.0, 0.0, height), pitch=pitch, fov_v=fov, size=size)
        feats = []
        for item in args.features.split(","):
            name, rest = item.split("=")
            s, d = rest.split("@")
            feats.append((name, float(s), float(d)))
        for row in detail_plan(cam, feats):
            print(f"{row['name']:<10} {row['size_m']} m at {row['distance_m']} m: {row['pixels']} px -> {row['build_as']}")
        return 0
    except (FitError, OSError, ValueError, KeyError) as error:
        print(f"photofit: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
