"""Car kit: fit a downloaded car mesh (STL) to the real car's numbers, so it can be built at true size in Blender.

    python -m bfs.carkit measure --stl <body.stl> --length 4.588 [--height 1.188 --wheelbase 2.670 --front-axle 1.210
           --tyre-front 0.327 --tyre-rear 0.3485] [--out projects/<CODE>/data/<car>_fit.json]

What it finds on the mesh (pure numpy, no Blender):
- the long axis (largest extent), and which end is the nose (the lower end of the roof line);
- the two wheel arches, by fitting a circle to the lowest body points above the opening on the outer sides;
- a thin spike on the centreline above the roof (an aerial), which the build drops;
- the scale that gives the published length, the model's own wheelbase at that scale, and the height.

The fit written to --out maps model points to the car frame (X forward, nose at +X, Y left, Z up, wheels on the
ground): a piecewise-linear stretch along the car puts the arch centres on the real axles (front overhang kept, rear
overhang trimmed so the length stays), and a lift puts the arch centres on the wheel centres. Use it with
bfs/blender/carkit_build.py, or call to_car() yourself. Tests: bfs/tests/test_carkit.py.
"""

import argparse
import json
import struct
import sys
from pathlib import Path

import numpy as np


class CarKitError(ValueError):
    pass


def read_stl(path) -> np.ndarray:
    """Triangles [n, 3, 3] from a binary or ASCII STL."""
    b = Path(path).read_bytes()
    if len(b) >= 84:
        n = struct.unpack("<I", b[80:84])[0]
        if len(b) == 84 + 50 * n:
            dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
            return np.frombuffer(b[84:84 + 50 * n], dt)["v"].astype(np.float64)
    text = b.decode("ascii", errors="replace")
    if "vertex" not in text:
        raise CarKitError(f"not an STL: {path}")
    v = [list(map(float, ln.split()[1:4])) for ln in text.splitlines() if ln.strip().startswith("vertex")]
    if len(v) % 3:
        raise CarKitError("ASCII STL with a broken facet")
    return np.asarray(v, dtype=np.float64).reshape(-1, 3, 3)


def write_stl(path, tris) -> None:
    tris = np.asarray(tris, dtype=np.float32)
    with open(path, "wb") as f:
        f.write(b"carkit".ljust(80, b" "))
        f.write(struct.pack("<I", len(tris)))
        for t in tris:
            f.write(struct.pack("<3f", 0, 0, 0))
            f.write(t.astype("<f4").tobytes())
            f.write(b"\0\0")


def fit_circle(pts) -> tuple:
    """Least-squares circle through 2D points: (cx, cy, r, mean residual)."""
    P = np.asarray(pts, dtype=np.float64)
    if len(P) < 3:
        raise CarKitError("need 3 points for a circle")
    A = np.c_[2 * P[:, 0], 2 * P[:, 1], np.ones(len(P))]
    cx, cy, k = np.linalg.lstsq(A, (P ** 2).sum(1), rcond=None)[0]
    r = float(np.sqrt(k + cx * cx + cy * cy))
    res = float(np.abs(np.hypot(P[:, 0] - cx, P[:, 1] - cy) - r).mean())
    return float(cx), float(cy), r, res


def _normalise(tris, length):
    """Model points -> (along, across, up) at the published length, nose at along = 0, ground at up = 0."""
    v = tris.reshape(-1, 3)
    ext = v.max(0) - v.min(0)
    horiz = [0, 1]
    long_axis = horiz[int(np.argmax(ext[:2]))]
    side_axis = horiz[1 - horiz.index(long_axis)]
    s = length / ext[long_axis]
    along = (v[:, long_axis] - v[:, long_axis].min()) * s
    across = (v[:, side_axis] - 0.5 * (v[:, side_axis].max() + v[:, side_axis].min())) * s
    up = (v[:, 2] - v[:, 2].min()) * s
    # nose: the end whose first 15 % has the lower top
    n = along <= 0.15 * length
    t = along >= 0.85 * length
    flip = bool(up[n].max() > up[t].max())
    if flip:
        along = length - along
    return np.stack([along, across, up], 1), {"long_axis": long_axis, "side_axis": side_axis, "scale": float(s),
                                              "flip": flip}


def find_arches(P, length, half_width=None):
    """Arch centres along the car and their height: circle fits to the lowest outer-side points over each opening,
    refitted twice without the points that sit far off the circle (sills, bumper corners)."""
    along, across, up = P.T
    hw = half_width or np.abs(across).max()
    side = np.abs(across) > 0.80 * hw
    out = []
    for lo, hi in ((0.14, 0.34), (0.70, 0.90)):
        ys = np.linspace(lo * length, hi * length, 60)
        pts = []
        for a, c in zip(ys[:-1], ys[1:]):
            m = side & (along >= a) & (along < c) & (up > 0.025 * length) & (up < 0.17 * length)
            if m.any():
                pts.append(((a + c) / 2, up[m].min()))
        pts = np.array(pts)
        if len(pts) < 8:
            raise CarKitError("no wheel arch found; is the mesh a car body with open arches?")
        pts = pts[pts[:, 1] > 0.033 * length]                             # drop the sill line at ground level
        for _ in range(3):
            cx, cz, r, res = fit_circle(pts)
            d = np.abs(np.hypot(pts[:, 0] - cx, pts[:, 1] - cz) - r)
            keep = d < max(2.5 * np.median(d), 0.004 * length)
            if keep.all() or keep.sum() < 8:
                break
            pts = pts[keep]
        out.append({"along": round(cx, 4), "z": round(cz, 4), "r": round(r, 4), "residual": round(res, 4)})
    return out


def find_spike(tris_n, length):
    """A thin centreline spike (an aerial): centreline triangles that stand well above the body beside them."""
    c = tris_n.mean(1)
    a, x, z = c.T
    thin = np.abs(x) < 0.002 * length
    near = (np.abs(x) > 0.008 * length) & (np.abs(x) < 0.05 * length)
    hits = []
    for i in np.nonzero(thin & (z > np.percentile(z, 90)))[0]:
        band = near & (np.abs(a - a[i]) < 0.03 * length)
        if band.any() and z[i] > z[band].max() + 0.02 * length:
            hits.append(i)
    if len(hits) < 4:
        return None
    h = np.array(hits)
    lo, hi = float(a[h].min()) - 0.01 * length, float(a[h].max()) + 0.01 * length
    beside = near & (a > lo) & (a < hi)
    del beside
    return {"along": [round(lo, 4), round(hi, 4)], "across": 0.003 * length, "above": round(float(z[h].min()) - 0.004 * length, 4)}


def measure(tris, length) -> dict:
    P, frame = _normalise(tris, length)
    arches = find_arches(P, length)
    tn = P.reshape(-1, 3, 3)
    spike = find_spike(tn, length)
    keep = np.ones(len(tn), bool)
    if spike:
        c = tn.mean(1)
        keep = ~((c[:, 0] > spike["along"][0]) & (c[:, 0] < spike["along"][1]) & (np.abs(c[:, 1]) < spike["across"])
                 & (c[:, 2] > spike["above"]))
    kept = tn[keep].reshape(-1, 3)
    return {**frame, "length": length, "arches": arches, "wheelbase_model": round(arches[1]["along"] - arches[0]["along"], 4),
            "spike": spike, "height_model": round(float(kept[np.abs(kept[:, 1]) > 0.004 * length, 2].max()), 4),
            "width": round(float(2 * np.abs(kept[:, 1]).max()), 4), "triangles": int(len(tn))}


def make_fit(m, wheelbase, front_axle, tyre_front, tyre_rear, height=None) -> dict:
    """Lift from the published height when given (most reliable), else from the arch centres onto the wheel centres."""
    arch_lift = 0.5 * (tyre_front + tyre_rear) - 0.5 * (m["arches"][0]["z"] + m["arches"][1]["z"])
    lift = height - m["height_model"] if height else arch_lift
    return {"schema": "bs.carfit.v1", **m, "wheelbase": wheelbase, "front_axle": front_axle,
            "tyre_front": tyre_front, "tyre_rear": tyre_rear, "lift": round(lift, 4), "lift_from_arches": round(arch_lift, 4),
            "height": round(m["height_model"] + lift, 4)}


def to_car(points, fit) -> np.ndarray:
    """Model points [N, 3] -> car frame with the arch-to-axle stretch and the lift (see the module text)."""
    v = np.asarray(points, dtype=np.float64)
    la, sa, s = fit["long_axis"], fit["side_axis"], fit["scale"]
    L = fit["length"]
    raw = v[:, la]
    along = (raw - fit["_min_long"]) * s if "_min_long" in fit else (raw - raw.min()) * s
    if fit["flip"]:
        along = L - along
    mid = fit.get("_mid_side")
    across = (v[:, sa] - (mid if mid is not None else 0.5 * (v[:, sa].max() + v[:, sa].min()))) * s
    up = (v[:, 2] - fit.get("_min_up", v[:, 2].min())) * s
    af, ar = fit["arches"][0]["along"], fit["arches"][1]["along"]
    fa = fit["front_axle"]
    ra = fa - fit["wheelbase"]
    rear_over = (fa + af) - L - ra
    X = np.where(along <= af, fa + (af - along),
                 np.where(along <= ar, fa + (along - af) * (ra - fa) / (ar - af),
                          ra + (along - ar) * rear_over / (L - ar)))
    return np.stack([X, across, up + fit["lift"]], 1)


def fit_file(stl, length, wheelbase, front_axle, tyre_front, tyre_rear, height=None) -> dict:
    tris = read_stl(stl)
    m = measure(tris, length)
    fit = make_fit(m, wheelbase, front_axle, tyre_front, tyre_rear, height)
    v = tris.reshape(-1, 3)
    fit["_min_long"] = float(v[:, m["long_axis"]].min())
    fit["_mid_side"] = float(0.5 * (v[:, m["side_axis"]].max() + v[:, m["side_axis"]].min()))
    fit["_min_up"] = float(v[:, 2].min())
    fit["stl"] = str(stl)
    return fit


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.carkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("measure", help="measure a car mesh and write the fit")
    g.add_argument("--stl", required=True)
    g.add_argument("--length", type=float, required=True, help="published length in metres")
    g.add_argument("--wheelbase", type=float, help="published wheelbase; default: the model's own")
    g.add_argument("--front-axle", type=float, default=None, help="car X of the front axle; default: centred car")
    g.add_argument("--tyre-front", type=float, default=0.33, help="front tyre radius, m")
    g.add_argument("--tyre-rear", type=float, default=0.34, help="rear tyre radius, m")
    g.add_argument("--height", type=float, help="published height in metres: sets the lift (else from the arches)")
    g.add_argument("--out", help="new JSON file for the fit")
    a = ap.parse_args(argv)
    try:
        tris = read_stl(a.stl)
        m = measure(tris, a.length)
        wb = a.wheelbase or m["wheelbase_model"]
        fa = a.front_axle if a.front_axle is not None else (a.length / 2 - m["arches"][0]["along"])
        fit = fit_file(a.stl, a.length, wb, fa, a.tyre_front, a.tyre_rear, a.height)
    except (CarKitError, OSError) as e:
        print(f"carkit: {e}", file=sys.stderr)
        return 2
    show = {k: v for k, v in fit.items() if not k.startswith("_")}
    print(json.dumps(show, indent=1))
    if a.out:
        out = Path(a.out)
        if out.exists():
            print(f"carkit: {out} exists, pick a new name", file=sys.stderr)
            return 2
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(fit, indent=1), encoding="utf-8")
        print("BFS_CARFIT", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
