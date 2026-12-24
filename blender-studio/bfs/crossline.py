"""The crossing line: where two meshes pass through each other, drawn as the camera sees it.

    python -m bfs.crossline scene --take <take.json> [--blend <scene.blend>] --report <clip report.json>
           --out projects\\<CODE>\\check\\cross_vNNN.json [--frames 3,7] [--min-depth 0.02]
    python -m bfs.crossline scene --take <take.json> --pair <object a>,<object b> --frames 3,7 --out <new json>
    python -m bfs.crossline draw  --result <cross json> --frame 7 --picture <rendered frame.jpg> --out renders\\_checks\\<new>.png

`bfs.clipcheck` says how deep two bodies overlap and whether the worst point is blocked. A person sees something else:
the line where one surface comes out of the other. This tool finds that line (every pair of triangles of the two
meshes that cross, as a segment), projects it into the take camera, keeps the part inside the picture, and asks the
camera of every segment whether anything else stands in front of it. The answer is the length of crossing line that
is really visible, in pixels of the render. `draw` puts the lines on a frame you already rendered (visible ones in
magenta, hidden ones in cyan) so the person can look at exactly what the tool means.

Pure numpy here (tested in bfs\\tests\\test_crossline.py); the Blender side is bfs\\blender\\crossline_scene.py.
Limits: VISIBLE_PX (12 pixels of a 1920 wide render) is our starting value, not a measured one. Coplanar triangles are not
crossings (bfs.clipcheck reports those as flicker). A mesh with thousands of crossings is sampled (STRIDE) and the
visible length is scaled up; the result says so.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from . import blender_run, paths, saveguard, take as takes

SCHEMA = "bs.crossline.v1"
SCRIPT = Path(__file__).resolve().parent / "blender" / "crossline_scene.py"
EPS = 1e-9
VISIBLE_PX = 12.0          # at least this much crossing line in view (pixels of a 1920 wide render) is a visible crossing
STRIDE_LIMIT = 2000        # segments looked at by ray per pair and frame; more are sampled and scaled
NEAR_M = 0.02              # a surface of the pair itself this near the line does not hide it


class CrossError(ValueError):
    pass


# ---------------------------------------------------------------- geometry

def tri_tri_segment(a, b, eps=EPS):
    """The segment where triangle a crosses triangle b, as a (2, 3) array, or None (apart, touching at a point, or coplanar)."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    n = np.cross(b[1] - b[0], b[2] - b[0])
    length = float(np.linalg.norm(n))
    if length < eps:
        return None
    n /= length
    dist = (a - b[0]) @ n
    if np.all(dist > eps) or np.all(dist < -eps) or np.all(np.abs(dist) <= eps):
        return None
    found = []
    for i in range(3):
        j = (i + 1) % 3
        if abs(dist[i]) <= eps:
            found.append(a[i])
        if (dist[i] > eps and dist[j] < -eps) or (dist[i] < -eps and dist[j] > eps):
            found.append(a[i] + dist[i] / (dist[i] - dist[j]) * (a[j] - a[i]))
    unique = []
    for p in found:
        if all(np.linalg.norm(p - q) > 1e-7 for q in unique):
            unique.append(p)
    if len(unique) < 2:
        return None
    if len(unique) > 2:                                          # keep the two furthest apart
        best = max(((i, j) for i in range(len(unique)) for j in range(i + 1, len(unique))),
                   key=lambda ij: np.linalg.norm(unique[ij[0]] - unique[ij[1]]))
        unique = [unique[best[0]], unique[best[1]]]
    p, q = unique
    direction = q - p
    lo, hi = 0.0, 1.0
    for i in range(3):                                           # clip to the inside of triangle b, edge by edge
        edge = b[(i + 1) % 3] - b[i]
        inward = np.cross(n, edge)
        if (b[(i + 2) % 3] - b[i]) @ inward < 0:
            inward = -inward
        sp, sq = (p - b[i]) @ inward, (q - b[i]) @ inward
        span = sq - sp
        if abs(span) < 1e-15:
            if sp < -eps:
                return None
            continue
        t = -sp / span
        if span > 0:
            lo = max(lo, t)
        else:
            hi = min(hi, t)
        if hi - lo <= 1e-9:
            return None
    return np.array([p + lo * direction, p + hi * direction])


def overlap_pairs(tris_a, tris_b, chunk=256) -> list:
    """Index pairs of triangles whose boxes meet (brute force; Blender uses its own BVH for big meshes)."""
    a, b = np.asarray(tris_a, dtype=float), np.asarray(tris_b, dtype=float)
    if not len(a) or not len(b):
        return []
    lo_a, hi_a, lo_b, hi_b = a.min(axis=1), a.max(axis=1), b.min(axis=1), b.max(axis=1)
    out = []
    for start in range(0, len(a), chunk):
        meet = np.all(lo_a[start:start + chunk, None, :] <= hi_b[None, :, :], axis=2) & \
            np.all(lo_b[None, :, :] <= hi_a[start:start + chunk, None, :], axis=2)
        i, j = np.nonzero(meet)
        out += [(int(x) + start, int(y)) for x, y in zip(i, j)]
    return out


def crossing_segments(tris_a, tris_b, pairs, limit=50000) -> tuple:
    """((K, 2, 3) crossing segments, truncated?) for the triangle pairs given."""
    a, b = np.asarray(tris_a, dtype=float), np.asarray(tris_b, dtype=float)
    found = []
    for i, j in pairs:
        seg = tri_tri_segment(a[i], b[j])
        if seg is not None:
            found.append(seg)
            if len(found) >= limit:
                return np.array(found), True
    return (np.array(found) if found else np.zeros((0, 2, 3))), False


def clip_to_frame(uv0, uv1):
    """Liang-Barsky: the part of the 2D segment inside the unit square (0..1 both ways), or None."""
    p0, p1 = np.asarray(uv0, dtype=float), np.asarray(uv1, dtype=float)
    d = p1 - p0
    lo, hi = 0.0, 1.0
    for axis in range(2):
        for sign, edge in ((-1.0, 0.0), (1.0, 1.0)):            # sign*p <= sign*edge
            num = sign * edge - sign * p0[axis]
            den = sign * d[axis]
            if abs(den) < 1e-15:
                if num < 0:
                    return None
                continue
            t = num / den
            if den > 0:
                hi = min(hi, t)
            else:
                lo = max(lo, t)
            if lo > hi:
                return None
    return p0 + lo * d, p0 + hi * d


def screen_length_px(uv0, uv1, size) -> float:
    """Length of a clipped screen segment in pixels of a render of `size` (width, height)."""
    return float(np.hypot((uv1[0] - uv0[0]) * size[0], (uv1[1] - uv0[1]) * size[1]))


def verdict(visible_px, framed_px, truncated=False) -> str:
    if framed_px <= 0:
        return "out of frame"
    if visible_px >= VISIBLE_PX:
        return "visible"
    return "blocked" if visible_px <= 0 else "barely visible"


def judge(result) -> dict:
    """Adds, to each row of a Blender result, its verdict, and gives the lines to read: worst frames first."""
    rows = []
    for r in result.get("rows", []):
        r = dict(r)
        r["verdict"] = verdict(r.get("visible_px", 0.0), r.get("framed_px", 0.0))
        rows.append(r)
    order = {"visible": 0, "barely visible": 1, "blocked": 2, "out of frame": 3}
    rows.sort(key=lambda r: (order[r["verdict"]], -r.get("visible_px", 0.0)))
    return {**result, "rows": rows,
            "visible": sum(1 for r in rows if r["verdict"] == "visible"),
            "hidden_or_out": sum(1 for r in rows if r["verdict"] in ("blocked", "out of frame"))}


def summary(result, most=12) -> str:
    rows = result.get("rows", [])
    lines = [f"crossline: {Path(str(result.get('scene', '?'))).name}, {len(rows)} pair frames, "
             f"{result.get('visible', 0)} with a visible crossing line"]
    for r in rows[:most]:
        extra = " (sampled)" if r.get("sampled") else ""
        lines.append(f"  frame {r['frame']:>3} {r['verdict']:<14} {r['visible_px']:7.1f} px visible of {r['framed_px']:7.1f} px in "
                     f"frame, line {r['length_m'] * 100:6.1f} cm: {r['oa']} / {r['ob']}{extra}")
    if len(rows) > most:
        lines.append(f"  ... and {len(rows) - most} more in the file")
    for note in result.get("notes", []):
        lines.append(f"NOTE {note}")
    return "\n".join(lines)


# ---------------------------------------------------------------- drawing

def draw(picture, rows, out, frame, size=None) -> dict:
    """The crossing lines of one frame on a picture already rendered: visible in magenta, hidden in cyan."""
    from PIL import Image, ImageDraw
    img = Image.open(picture).convert("RGB")
    w, h = img.size
    pen = ImageDraw.Draw(img)
    count = 0
    for r in rows:
        if r["frame"] != frame:
            continue
        for (u0, v0), (u1, v1), seen in r.get("lines", []):
            colour = (255, 0, 255) if seen else (0, 220, 255)
            pen.line([(u0 * w, (1 - v0) * h), (u1 * w, (1 - v1) * h)], fill=colour, width=max(2, w // 640))
            count += 1
    pen.rectangle([0, 0, 360, 22], fill="black")
    pen.text((6, 6), f"frame {frame}: magenta = crossing line in view, cyan = hidden ({count} lines)", fill="yellow")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return {"out": str(out), "lines": count}


def fresh(out) -> Path:
    out = Path(out).resolve()
    if (paths.repo_root() / "renders").resolve() not in out.parents or out.exists():
        raise CrossError(f"--out is a new file under the renders folder: {out}")
    return out


# ---------------------------------------------------------------- running

def wanted_pairs(report, frames=None, min_depth=0.02) -> list:
    """[{"frame", "oa", "ob"}] from a clip report: each object pair that overlaps deeper than min_depth in a frame."""
    seen, out = set(), []
    for r in report.get("pairs", []):
        if r["depth_m"] < min_depth or (frames and r["frame"] not in frames):
            continue
        key = (r["frame"], r["oa"], r["ob"])
        if key not in seen:
            seen.add(key)
            out.append({"frame": key[0], "oa": key[1], "ob": key[2]})
    return sorted(out, key=lambda p: (p["frame"], p["oa"], p["ob"]))


def run(take=None, blend=None, report=None, pair=None, frames=None, out=None, min_depth=0.02) -> dict:
    if not out:
        raise CrossError("give --out, a new file under projects\\")
    if not take and not blend:
        raise CrossError("give --take or --blend")
    spec = takes.load(take) if take else None
    scene = Path(blend).resolve() if blend else takes.names(spec)["scene"]
    if not scene.is_file():
        raise CrossError(f"no scene {scene}: build the take first")
    if bool(report) == bool(pair):
        raise CrossError("give --report (a clip report) or --pair a,b with --frames")
    if report:
        wanted = wanted_pairs(json.loads(Path(report).read_text(encoding="utf-8")), set(frames or ()), min_depth)
    else:
        a, b = pair.split(",")
        if not frames:
            raise CrossError("--pair needs --frames")
        wanted = [{"frame": f, "oa": a, "ob": b} for f in frames]
    if not wanted:
        raise CrossError("no overlapping pair to look at (nothing deeper than --min-depth in those frames)")
    out = Path(out)
    out = (out if out.is_absolute() else paths.repo_root() / out).resolve()
    saveguard.check_write_path(out)
    ask = out.with_suffix(".ask.json")
    saveguard.prepare_write(ask).write_text(json.dumps(wanted), encoding="utf-8")
    result = blender_run.run(SCRIPT, ["--blend", scene, "--pairs", ask, "--out", out], timeout=3600)
    if not result.ok or not out.is_file():
        raise CrossError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    judged = judge(json.loads(out.read_text(encoding="utf-8")))
    judged["scene"] = str(scene)
    saveguard.prepare_write(out, allow_overwrite=True).write_text(json.dumps(judged), encoding="utf-8")
    return judged


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m bfs.crossline")
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scene")
    s.add_argument("--take")
    s.add_argument("--blend")
    s.add_argument("--report", help="a bfs.clipcheck report: its overlapping pairs are examined")
    s.add_argument("--pair", help="object a,object b (with --frames)")
    s.add_argument("--frames")
    s.add_argument("--min-depth", type=float, default=0.02)
    s.add_argument("--out", required=True)
    d = sub.add_parser("draw")
    d.add_argument("--result", required=True)
    d.add_argument("--frame", type=int, required=True)
    d.add_argument("--picture", required=True)
    d.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "draw":
            result = json.loads(Path(args.result).read_text(encoding="utf-8"))
            print(json.dumps(draw(args.picture, result["rows"], fresh(args.out), args.frame)))
            return 0
        frames = [int(v) for v in args.frames.split(",")] if args.frames else None
        result = run(args.take, args.blend, args.report, args.pair, frames, args.out, args.min_depth)
        print(summary(result))
        return 0
    except (CrossError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, KeyError,
            blender_run.BlenderNotFound) as exc:
        print(f"crossline: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
