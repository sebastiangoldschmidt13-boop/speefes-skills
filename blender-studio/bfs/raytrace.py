"""Line-of-sight raytracer for a baked fight: who and what the camera can actually see, frame by frame, without Blender.

The scene is rebuilt from data: the set boxes (`<scene>.blend.set.json`, written by the final build), every effect prim at its
baked transform and alpha (unit meshes: a box/shard/cylinder/cone/bottle is an oriented box of `scale`, a sphere an
ellipsoid of radius scale/2), and every visible actor's parts from FK (`bfs.fightrig`, Roblox part sizes). Rays go from the
camera to each target point; opaque hits (set, other actors, debris, bottles) block, translucent ones (dust, glass shards,
energy glow) multiply a transmittance.  Structure the build clears per shot (pillar_, brace_, beam_y_) is skipped, as the
render hides it.

  python -m bfs.raytrace actors --bake bake/v031 --set scenes/X.blend.set.json [--frames a-b] [--every 2] [--rig r15] [--out j]
      per shot: how much of each actor is in frame and unblocked; shots where nobody reads are flagged with their occluders.
  python -m bfs.raytrace fx --bake ... --set ...
      per shot and effect name: share of its lit frames it is on screen and unblocked (finds hidden or off-screen effects).
  python -m bfs.raytrace place --bake ... --frame F --xy 0.3,0.4 --depth 6 [--toward 0.9,0.5]
      the world point at screen x, y (0..1, y down) and depth (studs along the view axis) in frame F's camera, to put an
      effect where the reference shows it; --toward gives the unit world direction from that point to a second screen
      point at the same depth (an effect's dir= or a ribbon's to=).
"""
import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from bfs import fightrig as FR

CLEARED = ("pillar_", "brace_", "beam_y_")          # hidden per shot by the build when they block an actor
SENSOR = 36.0                                         # mm, horizontal fit, 16:9
FX_OPACITY = {"dust": 1.4,   # a ray crosses two blended surfaces per puff: measured against WVM renders (5 puffs at alpha 0.3 hid an actor)
              "shards": 0.45, "debris": 1.0, "bottle": 1.0, "smear": 0.5}
FX_GLOW = 0.35                                        # energy shapes: bright, see-through
SKIP_SHAPES = ("ring",)


def qmat(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def ray_boxes(o, d, c, R, half):
    """Slab test of one ray o + t d (t in 0..1) against n oriented boxes. Returns (hit mask, entry t)."""
    if len(c) == 0:
        return np.zeros(0, bool), np.zeros(0)
    Rt = np.transpose(R, (0, 2, 1))
    lo = np.einsum("nij,nj->ni", Rt, o[None, :] - c)
    ld = np.einsum("nij,j->ni", Rt, d)
    ld = np.where(np.abs(ld) < 1e-12, 1e-12, ld)
    t1, t2 = (-half - lo) / ld, (half - lo) / ld
    tmin = np.minimum(t1, t2).max(1)
    tmax = np.maximum(t1, t2).min(1)
    hit = (tmax >= np.maximum(tmin, 0.0)) & (tmin <= 1.0)
    return hit, tmin


def ray_ellipsoids(o, d, c, R, rad):
    """Ray against n ellipsoids (radii rad, orientation R). Returns (hit mask, entry t)."""
    if len(c) == 0:
        return np.zeros(0, bool), np.zeros(0)
    Rt = np.transpose(R, (0, 2, 1))
    rad = np.maximum(rad, 1e-6)
    lo = np.einsum("nij,nj->ni", Rt, o[None, :] - c) / rad
    ld = np.einsum("nij,j->ni", Rt, d) / rad
    a = (ld * ld).sum(1); b = 2 * (lo * ld).sum(1); cc = (lo * lo).sum(1) - 1
    disc = b * b - 4 * a * cc
    ok = disc >= 0
    sq = np.sqrt(np.where(ok, disc, 0))
    t0 = (-b - sq) / (2 * a); t1 = (-b + sq) / (2 * a)
    hit = ok & (t1 >= 0) & (t0 <= 1)
    return hit, np.maximum(t0, 0)


class Scene:
    def __init__(self, bake, set_json=None, rig="r15"):
        bake = Path(bake)
        with np.load(bake / "bake.npz") as z:      # read once: NpzFile decompresses the whole array on every lookup
            self.z = {k: z[k] for k in z.files}
        self.meta = json.load(open(bake / "bake.json", encoding="utf-8"))
        self.N, self.rig = self.meta["frames"], rig
        self.actors = list(self.meta["actors"])
        boxes = json.load(open(set_json, encoding="utf-8")) if set_json else []
        boxes = [b for b in boxes if not b["name"].startswith(CLEARED) and b.get("shape", "box") == "box"]
        self.set_names = [b["name"] for b in boxes]
        self.set_c = np.array([b["centre"] for b in boxes], float).reshape(-1, 3)
        self.set_R = np.array([b["rot"] for b in boxes], float).reshape(-1, 3, 3)
        self.set_h = np.array([b["size"] for b in boxes], float).reshape(-1, 3) / 2
        self.fx = self.meta["fx"]
        self.parts, self.order, _ = FR.RIGS[rig]
        self.shot_of = self.z["shot_of"] if "shot_of" in self.z else None

    # ---- per-frame geometry
    def camera(self, f):
        return self.z["cam_pos"][f].astype(float), qmat(self.z["cam_quat"][f]), float(self.z["cam_lens"][f])

    def actor_parts(self, a, f):
        """{part: (R, centre, half)} for actor a at frame f, or {} when hidden."""
        if not self.z[f"vis__{a}"][f]:
            return {}
        r = self.rig
        local = {p: FR.quat_to_mat(self.z[f"loc__{a}__{r}__{p}"][f]) for p in self.order}
        w = FR.fk(r, local, self.z[f"pos__{a}__{r}"][f], FR.quat_to_mat(self.z[f"quat__{a}__{r}"][f]))
        return {p: (w[p][0], np.asarray(w[p][2], float), np.array(self.parts[p][4]) / 2) for p in self.order}

    def fx_at(self, f):
        """Active effect prims: list of (index, name, shape, centre, R, half/radius, opacity weight)."""
        out = []
        for i, m in enumerate(self.fx):
            al = float(self.z[f"fx{i}__alpha"][f])
            if al <= 0.01 or m["shape"] in SKIP_SHAPES:
                continue
            sc = self.z[f"fx{i}__scale"][f].astype(float)
            if sc.max() <= 1e-4:
                continue
            w = FX_OPACITY.get(m["name"], FX_GLOW if float(m.get("emit", 0)) > 0.3 else 0.6)
            out.append((i, m["name"], m["shape"], self.z[f"fx{i}__pos"][f].astype(float), qmat(self.z[f"fx{i}__quat"][f]),
                        sc / 2, min(1.0, al * w)))
        return out

    # ---- projection and tracing
    @staticmethod
    def project(p, cam, R, lens):
        loc = R.T @ (p - cam)
        dpt = -loc[2]
        if dpt <= 1e-6:
            return None, None, dpt
        hw = SENSOR / 2 / lens; hh = hw * 9 / 16
        return 0.5 + loc[0] / dpt / hw / 2, 0.5 - loc[1] / dpt / hh / 2, dpt

    @staticmethod
    def unproject(x, y, dpt, cam, R, lens):
        """Inverse of project: world point at screen x, y (0..1, y down) and view depth dpt."""
        hw = SENSOR / 2 / lens; hh = hw * 9 / 16
        loc = np.array([(x - 0.5) * 2 * hw * dpt, (0.5 - y) * 2 * hh * dpt, -dpt])
        return cam + R @ loc

    def trace(self, cam, target, opaque_extra, fxs, exclude_fx=()):
        """Transmittance from cam to target and the names that cut it. opaque_extra: list of (name, c, R, half)."""
        d = target - cam
        names = []
        hit, t = ray_boxes(cam, d, self.set_c, self.set_R, self.set_h)
        for k in np.nonzero(hit & (t < 0.995))[0]:
            names.append(self.set_names[k])
        if opaque_extra:
            c = np.array([x[1] for x in opaque_extra]); R = np.array([x[2] for x in opaque_extra]); h = np.array([x[3] for x in opaque_extra])
            hit, t = ray_boxes(cam, d, c, R, h)
            for k in np.nonzero(hit & (t < 0.995))[0]:
                names.append(opaque_extra[k][0])
        T = 0.0 if names else 1.0
        fx_names = []
        if fxs:
            boxes = [x for x in fxs if x[2] != "sphere" and x[0] not in exclude_fx]
            sph = [x for x in fxs if x[2] == "sphere" and x[0] not in exclude_fx]
            for group, fn in ((boxes, ray_boxes), (sph, ray_ellipsoids)):
                if not group:
                    continue
                c = np.array([x[3] for x in group]); R = np.array([x[4] for x in group]); h = np.array([x[5] for x in group])
                hit, t = fn(cam, d, c, R, h)
                for k in np.nonzero(hit & (t < 0.995))[0]:
                    T *= 1 - group[k][6]
                    fx_names.append(f"fx:{group[k][1]}")
        return T, names, fx_names


def _frames(spec, N, every):
    if spec:
        a, b = map(int, spec.split("-"))
    else:
        a, b = 0, N - 1
    return list(range(a, min(b, N - 1) + 1, every))


def shots_table(sc):
    return [(s["n"], s["f0"], s["f1"]) for s in sc.meta["shots"]]


def part_visibility(sc, cam, parts, p, others, fxs):
    """Share of part p the camera sees: rays to its centre and near its six faces, through the set, other fighters, effects
    and the fighter's own body. An own part counts only when the ray enters it well before the target (parts overlap at
    joints). Returns (mean transmittance, blocker names, effect names)."""
    Rp, c, h = parts[p]
    oq = [q for q in parts if q != p]
    oc = np.array([parts[q][1] for q in oq]); oR = np.array([parts[q][0] for q in oq]); oh = np.array([parts[q][2] for q in oq])
    Ts, names, fxn = [], [], []
    for pt in c + (OFFS * h) @ Rp.T:
        T, nm, fn = sc.trace(cam, pt, others, fxs)
        if T > 0 and oq:
            d = pt - cam; dist = float(np.linalg.norm(d))
            hit, t = ray_boxes(cam, d, oc, oR, oh)
            front = hit & (t * dist < dist - 0.3)
            if front.any():
                T = 0.0; nm = nm + [f"self:{oq[k]}" for k in np.nonzero(front)[0]]
        Ts.append(T); names += nm; fxn += fn
    return float(np.mean(Ts)), names, fxn


def actor_report(sc, frames):
    per = defaultdict(lambda: defaultdict(list))        # shot -> actor -> [(in_frame, readable)]
    occ = defaultdict(Counter)
    per_frame = defaultdict(dict)                      # frame -> actor -> readable
    shots = shots_table(sc)
    shot_at = {f: n for n, f0, f1 in shots for f in range(f0, f1)}
    for f in frames:
        cam, R, lens = sc.camera(f)
        fxs = sc.fx_at(f)
        bodies = {a: sc.actor_parts(a, f) for a in sc.actors}
        for a, parts in bodies.items():
            if not parts:
                continue
            others = [(f"actor:{b}", c, Rb, h) for b, pb in bodies.items() if b != a for (Rb, c, h) in pb.values()]
            inf = 0
            vis = head = 0.0
            for p, (Rp, c, h) in parts.items():
                x, y, dpt = sc.project(c, cam, R, lens)
                if x is None or not (0 <= x <= 1 and 0 <= y <= 1):
                    continue
                inf += 1
                T, names, fxn = part_visibility(sc, cam, parts, p, others, fxs)
                vis += T                                   # soft: dust at 0.4 counts 0.4 of a part
                if p == "Head":
                    head = T
                if T < 0.5:
                    occ[shot_at.get(f)].update(names or fxn)
            n = len(parts)
            # half the score is the face, half the body: a clear close-up of the face reads even with the body out of frame
            read = 0.5 * head + 0.5 * vis / n
            per[shot_at.get(f)][a].append((inf / n, read))
            per_frame[f][a] = read
    rows = []
    for n, f0, f1 in shots:
        if n not in per:
            continue
        act = {a: (float(np.mean([v[0] for v in L])), float(np.mean([v[1] for v in L]))) for a, L in per[n].items()}
        best = max((v[1] for v in act.values()), default=0.0)
        rows.append({"shot": n, "f0": f0, "f1": f1, "actors": {a: {"in_frame": round(v[0], 2), "readable": round(v[1], 2)} for a, v in act.items()},
                     "best_readable": round(best, 2), "occluders": occ[n].most_common(4)})
    return rows, per_frame


def hidden_runs(per_frame, frames, worst, min_len=3):
    """Runs of sampled frames where no actor reads (best readable < worst), at least min_len samples long."""
    runs, cur = [], []
    for f in frames:
        best = max(per_frame.get(f, {}).values(), default=None)
        if best is not None and best < worst:
            cur.append((f, best))
        else:
            if len(cur) >= min_len:
                runs.append(cur)
            cur = []
    if len(cur) >= min_len:
        runs.append(cur)
    return [{"f0": r[0][0], "f1": r[-1][0], "mean_best": round(float(np.mean([b for _, b in r])), 2)} for r in runs]


ATTACHED = ("aura", "burst", "smear")    # drawn on a body: the fighter they wrap does not hide them
OFFS = np.array([[0, 0, 0], [1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float) * 0.85


def fx_report(sc, frames, max_prims=8):
    """Per (shot, effect): share of lit frames with any of it on screen, and the mean share of its sample points the camera
    sees. Points sit at the centre and near the six faces of up to max_prims prims spread through the group, so an aura or
    a hit burst wrapped round a fighter counts the part in front of them, not only its centre inside the body."""
    stat = defaultdict(lambda: [0, 0, 0.0, Counter()])    # (shot, name) -> lit frames, frames on screen, sum seen share, blockers
    shots = shots_table(sc)
    shot_at = {f: n for n, f0, f1 in shots for f in range(f0, f1)}
    for f in frames:
        cam, R, lens = sc.camera(f)
        fxs = sc.fx_at(f)
        if not fxs:
            continue
        parts = {a: sc.actor_parts(a, f) for a in sc.actors}
        bodies = [(f"actor:{a}", c, Rb, h) for a in sc.actors for (Rb, c, h) in parts[a].values()]
        groups = defaultdict(list)
        for x in fxs:
            groups[(shot_at.get(f), x[1])].append(x)
        for key, prims in groups.items():
            s = stat[key]
            s[0] += 1
            blockers = bodies
            if key[1].startswith(ATTACHED):
                cen = np.mean([x[3] for x in prims], axis=0)
                near = {a: min(np.linalg.norm(c - cen) for (_, c, _) in pp.values()) for a, pp in parts.items() if pp}
                if near:
                    host = min(near, key=near.get)
                    blockers = [b for b in bodies if b[0] != f"actor:{host}"]
            pick = [prims[k] for k in sorted(set(np.linspace(0, len(prims) - 1, min(max_prims, len(prims))).astype(int)))]
            on_pts = seen = 0
            for (i, name, shape, c, Rf, h, w) in pick:
                for p in c + (OFFS * h) @ Rf.T:
                    x, y, dpt = sc.project(p, cam, R, lens)
                    if x is None or not (0 <= x <= 1 and 0 <= y <= 1):
                        continue
                    on_pts += 1
                    T, names, _ = sc.trace(cam, p, blockers, [], exclude_fx=(i,))
                    if T >= 0.5:
                        seen += 1
                    else:
                        s[3].update(names)
            if on_pts:
                s[1] += 1
                s[2] += seen / on_pts
    rows = []
    for (n, name), (lit, on, seen, bl) in sorted(stat.items(), key=lambda kv: (kv[0][0] or 0, kv[0][1])):
        rows.append({"shot": n, "fx": name, "frames": lit, "on_screen": round(on / lit, 2), "unblocked": round(seen / max(on, 1), 2),
                     "blockers": bl.most_common(3)})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=["actors", "fx", "place"])
    ap.add_argument("--frame", type=int); ap.add_argument("--xy"); ap.add_argument("--depth", type=float, default=6.0)
    ap.add_argument("--toward")
    ap.add_argument("--bake", required=True); ap.add_argument("--set")
    ap.add_argument("--frames"); ap.add_argument("--every", type=int, default=2)
    ap.add_argument("--rig", default="r15"); ap.add_argument("--out")
    ap.add_argument("--worst", type=float, default=0.35, help="flag shots/effects below this share")
    a = ap.parse_args(argv)
    sc = Scene(a.bake, a.set, a.rig)
    if a.mode == "place":
        cam, R, lens = sc.camera(a.frame)
        x, y = map(float, a.xy.split(","))
        p = sc.unproject(x, y, a.depth, cam, R, lens)
        res = {"frame": a.frame, "point": [round(float(v), 2) for v in p]}
        if a.toward:
            q = sc.unproject(*map(float, a.toward.split(",")), a.depth, cam, R, lens)
            d = (q - p) / (np.linalg.norm(q - p) + 1e-9)
            res["dir"] = [round(float(v), 2) for v in d]
            res["to"] = [round(float(v), 2) for v in q - p]
        print(f"[raytrace] {res}")
        return res
    frames = _frames(a.frames, sc.N, a.every)
    if a.mode == "actors":
        rows, per_frame = actor_report(sc, frames)
        bad = [r for r in rows if r["best_readable"] < a.worst]
        runs = hidden_runs(per_frame, frames, a.worst)
        print(f"[raytrace] {len(frames)} frames, {len(rows)} shots; {len(bad)} where no actor reads (best readable < {a.worst}):")
        for r in bad:
            print(f"  shot {r['shot']} f{r['f0']}-{r['f1'] - 1}: {r['actors']}  occluders {r['occluders']}")
        by_shot = {r["shot"]: r for r in rows}
        print(f"[raytrace] {len(runs)} stretches of 3+ sampled frames where no actor reads:")
        for run in runs:
            n = next((x["shot"] for x in rows if x["f0"] <= run["f0"] < x["f1"]), None)
            print(f"  f{run['f0']}-{run['f1']} (shot {n}): best readable {run['mean_best']}, occluders {by_shot.get(n, {}).get('occluders')}")
        rows = {"shots": rows, "hidden_runs": runs}
    else:
        rows = fx_report(sc, frames)
        bad = [r for r in rows if r["on_screen"] < a.worst or r["unblocked"] < a.worst]
        print(f"[raytrace] {len(frames)} frames, {len(rows)} shot effects; {len(bad)} off screen or blocked (< {a.worst}):")
        for r in bad:
            print(f"  shot {r['shot']} {r['fx']}: on screen {r['on_screen']}, unblocked {r['unblocked']}, {r['frames']} frames, blockers {r['blockers']}")
    if a.out:
        json.dump(rows, open(a.out, "w", encoding="utf-8"), indent=1)
    return rows


if __name__ == "__main__":
    main()
