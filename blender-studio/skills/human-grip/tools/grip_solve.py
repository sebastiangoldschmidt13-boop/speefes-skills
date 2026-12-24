"""Step 2 (plain Python, numpy + scipy): finds a human grip.
  python grip_solve.py <hand.npz> <item.npz> <grip.json> <out.json> [tries, or from:to]
Every hand part has a hitbox: skin points against the distance field of the item, capsules against each other. Joints stay inside rom.json. The whole hand (place, turn, 4 fingers, thumb) is searched at once, so the fingers go round the item instead of through it.
grip.json: {"start": 4x4 hand in item space, "type": "power|gun|hook|tool", "move": mm the hand may shift, "turn": deg it may turn, "fingers": ["middle",...] that must touch, "allow": [axis, min, max] mm region for finger contact,
            "web": [x,y,z] mm where the skin between thumb and index belongs, "index_tip"/"thumb_tip": [x,y,z] mm, "tip_side": [axis, sign] side of the item the fingertips must reach, "elbow": [x,y,z] mm elbow in item space, "wrist_w": weight of a comfortable wrist (1), "wrist_w": weight of a comfortable wrist (1), "palm_w": how much the palm must touch, "thumb_place_w": weight of thumb_tip, "x0": bends to start from (a former result), "palm_at": [x,y,z] mm middle of the palm, "trigger": [x,y,z] mm the index must be able to reach, "with": [hand.npz, grip.json] the other hand, already solved, "keep": ["thumb"] parts that keep the start pose}"""
import os, sys, json, time
import numpy as np
from scipy.ndimage import distance_transform_edt, map_coordinates, gaussian_filter
HERE = os.path.dirname(os.path.abspath(__file__)); ROM = json.load(open(HERE + "/rom.json")); inv = np.linalg.inv; unit = lambda v: v / np.linalg.norm(v, axis=-1, keepdims=True); F = ("index", "middle", "ring", "pinky")
# natural bend of root, middle joint, tip for each kind of grip, measured hands in cylindrical, gun and hook grips lie round these
TYPE = {"power": dict(b=(52, 68, 38), s=(22, 22, 16), palm=1.), "gun": dict(b=(50, 72, 40), s=(22, 22, 16), palm=1.), "hook": dict(b=(38, 86, 46), s=(22, 20, 16), palm=.12), "tool": dict(b=(40, 52, 30), s=(24, 26, 18), palm=.5), "flat": dict(b=(28, 34, 20), s=(22, 24, 16), palm=.7)}


def load_item(p):
    q = np.load(p); s = q["inside"]; st = float(q["step"]); d = (distance_transform_edt(~s) - distance_transform_edt(s)) * st; d -= np.sign(d) * st / 2
    return gaussian_filter(d, .6).astype(np.float32), q["lo"], st


def add_hand(item, hand_npz, grip_json, step=2):
    """The other hand becomes part of the thing to hold (two-handed grips): its posed skin is added to the distance field."""
    from scipy.spatial import cKDTree; from scipy.ndimage import zoom
    D, lo, st = item; q = np.load(hand_npz); g = json.load(open(grip_json)); names = [str(b) for b in q["bones"]]; M = np.array([np.eye(4)] + [g["rel"][b] for b in names[1:]]); S = M @ np.array([inv(m) for m in q["REL"]]); A = np.einsum("pb,bij->pij", q["W"], S); G = np.array(g["hand"]); P = np.einsum("pij,pj->pi", A[:, :3], np.c_[q["P"], np.ones(len(q["P"]))]) @ G[:3, :3].T + G[:3, 3]; N = np.einsum("pij,pj->pi", A[:, :3, :3], q["N"]) @ G[:3, :3].T
    pad = int(.03 / st); D = np.pad(D, pad, mode="edge"); lo = lo - pad * st; idx = np.stack(np.meshgrid(*[np.arange(0, n, step) for n in D.shape], indexing="ij"), -1); V = lo + idx * st; sh = V.shape[:3]; V = V.reshape(-1, 3); d, i = cKDTree(P).query(V, k=4, distance_upper_bound=.05); ok = np.isfinite(d[:, 0]); v = np.full(len(V), .05); j = np.where(np.isfinite(d[ok]), i[ok], i[ok][:, :1]); dn = np.einsum("nkj,nkj->nk", V[ok][:, None] - P[j], N[j]); v[ok] = np.where(np.median(dn, 1) < 0, -d[ok][:, 0], d[ok][:, 0]); v = v.reshape(sh)
    ax = [np.clip(np.arange(n) / step, 0, m - 1) for n, m in zip(D.shape, sh)]; g_ = np.stack(np.meshgrid(*ax, indexing="ij"), 0); return np.minimum(D, map_coordinates(v, g_, order=1).astype(np.float32)), lo, st


def rotm(ax, deg):                                                          # batch rotation, ax (K,3) or (3,), deg (K,)
    ax = np.broadcast_to(ax, (len(deg), 3)); t = np.radians(deg); c, s = np.cos(t)[:, None, None], np.sin(t)[:, None, None]; K = np.zeros((len(deg), 3, 3)); K[:, 0, 1], K[:, 0, 2], K[:, 1, 0], K[:, 1, 2], K[:, 2, 0], K[:, 2, 1] = -ax[:, 2], ax[:, 1], ax[:, 2], -ax[:, 0], -ax[:, 1], ax[:, 0]
    return np.eye(3) * c + s * K + (1 - c) * ax[:, :, None] * ax[:, None, :]


class Hand:
    NAMES = ["rx", "ry", "rz", "tx", "ty", "tz"] + ["mcp_" + f for f in F] + ["abd_" + f for f in F] + ["pip_" + f for f in F] + ["dipk_" + f for f in F] + ["cmc_flex", "cmc_abd", "cmc_roll", "t_mcp", "t_ip"]

    def __init__(self, path, npts=1100, seed=0):
        q = np.load(path); self.REL = q["REL"]; self.cap = q["cap"]; P, N, W = q["P"], q["N"], q["W"]; self.elbow = q["elbow"]; h = self.REL[:, :3, 3]; self.allP, self.allW = P, W
        Y = unit(h[4]); X = h[10] - h[1]; X = unit(X - Y * (X @ Y)); Nn = np.cross(X, Y); tip = self.REL[6][:3, 3]; self.Y, self.X = Y, X; self.N = Nn * np.sign((tip - h[4]) @ Nn); self.side_sign = 1
        own = W.argmax(1); self.ax = unit(np.cross(Y, self.N)); self.fold = []
        for j in range(4):                                                  # bend of the rest pose, so that 0 = straight finger
            k = 1 + 3 * j; d = [unit(h[k + 1] - h[k]), unit(h[k + 2] - h[k + 1]), unit(self.cap[k + 2][3:6] - h[k + 2])]; an = [np.degrees(np.arctan2(v @ self.N, v @ self.Y)) for v in d]; side = np.degrees(np.arctan2(d[0] @ self.X, d[0] @ self.Y)); self.fold.append((an[0], an[1] - an[0], an[2] - an[1], side))
        d1, d2 = unit(h[14] - h[13]), unit(h[15] - h[14]); d3 = unit(self.cap[15][3:6] - h[15]); self.tax = unit(np.cross(d1, d2) * np.sign(1)); self.tax = self.tax if np.linalg.norm(np.cross(d1, d2)) > .08 else unit(np.cross(d2, d3)); self.td = d1; self.tab = unit(np.cross(self.tax, d1)); self.trest = (np.degrees(np.arccos(np.clip(d1 @ d2, -1, 1))), np.degrees(np.arccos(np.clip(d2 @ d3, -1, 1))))
        flex = np.zeros(len(P), bool)                                       # palm side of the skin
        for i in range(16):
            m = own == i
            if i == 0: flex[m] = (N[m] @ self.N > .25) & (P[m] @ self.Y > .015)
            elif i < 13:
                k = i; d = unit((h[k + 1] if (k - 1) % 3 < 2 else self.cap[k][3:6]) - h[k]); pd = unit(np.cross(self.ax, d)); pd = pd * np.sign(pd @ self.N + 1e-9); flex[m] = N[m] @ pd > .35
            else: pd = unit(np.cross(self.tax, self.td)); flex[m] = True
        rng = np.random.default_rng(seed); pick = []
        for i in range(16):
            for fl, share in ((True, .75), (False, .25)):
                m = np.nonzero((own == i) & (flex == fl))[0]; k = int((npts * (.28 if i == 0 else .72 / 15)) * share)
                if len(m): pick.append(m if len(m) <= k else rng.choice(m, k, replace=False))
        pick = np.concatenate(pick); self.P, self.W, self.own, self.flex = np.c_[P[pick], np.ones(len(pick))], W[pick], own[pick], flex[pick]; self.IR = np.array([inv(m) for m in self.REL])
        m = .5 * (h[14] + h[1]); self.web = np.argsort(np.linalg.norm(P - m, axis=1))[:14]

    def bones(self, u):                                                     # (K,16,4,4) in the space of the hand
        K = len(u); M = np.broadcast_to(self.REL, (K, 16, 4, 4)).copy()

        def turn(R, c, idx):
            for k in idx: M[:, k, :3, 3] = np.einsum("kij,kj->ki", R, M[:, k, :3, 3] - c) + c; M[:, k, :3, :3] = R @ M[:, k, :3, :3]
        for j in range(4):
            k = 1 + 3 * j; b = self.fold[j]; A = rotm(-self.N if np.cross(self.Y, self.X) @ self.N < 0 else self.N, u[:, 10 + j] - .75 * b[3]); turn(A, M[:, k, :3, 3].copy(), (k, k + 1, k + 2)); ax = np.einsum("kij,j->ki", A, self.ax); t = (u[:, 6 + j], u[:, 14 + j], u[:, 14 + j] * u[:, 18 + j])
            for i in range(3): turn(rotm(ax, t[i] - b[i]), M[:, k + i, :3, 3].copy(), range(k + i, k + 3))
        T = (13, 14, 15); c = M[:, 13, :3, 3].copy(); A = rotm(self.tax, u[:, 22]) @ rotm(self.tab, u[:, 23]) @ rotm(self.td, u[:, 24]); turn(A, c, T); ax = np.einsum("kij,j->ki", A, self.tax)
        turn(rotm(ax, u[:, 25] - self.trest[0]), M[:, 14, :3, 3].copy(), (14, 15)); turn(rotm(ax, u[:, 26] - self.trest[1]), M[:, 15, :3, 3].copy(), (15,)); return M

    def skin(self, M, P=None, W=None):
        P = self.P if P is None else P; W = self.W if W is None else W; S = (M @ self.IR)[:, :, :3, :]; A = np.einsum("pb,kbij->kpij", W, S, optimize=True); return np.einsum("kpij,pj->kpi", A, P)

    def caps(self, M):                                                      # joint positions and tip per bone (K,16,2,3)
        S = M @ self.IR; a = np.einsum("kbij,bj->kbi", S[..., :3, :], np.c_[self.cap[:, :3], np.ones(16)]); b = np.einsum("kbij,bj->kbi", S[..., :3, :], np.c_[self.cap[:, 3:6], np.ones(16)]); return np.stack([a, b], 2)


def seg_dist(a0, a1, b0, b1):
    d1, d2, r = a1 - a0, b1 - b0, a0 - b0; a, e, f = (d1 * d1).sum(-1), (d2 * d2).sum(-1), (d2 * r).sum(-1); c, b = (d1 * r).sum(-1), (d1 * d2).sum(-1); den = np.maximum(a * e - b * b, 1e-12); s = np.clip((b * f - c * e) / den, 0, 1); t = np.clip((b * s + f) / np.maximum(e, 1e-12), 0, 1); s = np.clip((b * t - c) / np.maximum(a, 1e-12), 0, 1)
    return np.linalg.norm(a0 + s[..., None] * d1 - b0 - t[..., None] * d2, axis=-1)


PAIR = [(1 + 3 * j + a, 1 + 3 * (j + 1) + b) for j in range(3) for a in range(3) for b in range(3) if abs(a - b) < 2] + [(13 + a, 1 + 3 * j + b) for a in (1, 2) for j in range(4) for b in range(3) if not (a == 1 and j == 0 and b == 0)]


class Grip:
    def __init__(self, hand, item, cfg):
        self.h, self.c = hand, cfg; self.D, self.lo, self.st = item; self.S0 = np.array(cfg["start"], float); t = self.t = TYPE[cfg.get("type", "power")]; mv, tr = cfg.get("move", 14) / 1000, cfg.get("turn", 25); r = ROM["finger"]; th = ROM["thumb"]
        lo, hi = [-tr] * 3 + [-mv] * 3, [tr] * 3 + [mv] * 3; lo += [r["mcp"][0]] * 4 + [r["abd"][f][0] for f in F] + [r["pip"][0]] * 4 + [r["dip_from_pip"][0]] * 4; hi += [r["mcp"][1]] * 4 + [r["abd"][f][1] for f in F] + [r["pip"][1]] * 4 + [r["dip_from_pip"][1]] * 4
        for k in ("cmc_flex", "cmc_abd", "cmc_roll", "mcp", "ip"): lo.append(th[k][0]); hi.append(th[k][1])
        self.lb, self.ub = np.array(lo, float), np.array(hi, float); self.x0 = np.array([0] * 6 + [t["b"][0] * .7] * 4 + [0] * 4 + [t["b"][1] * .7] * 4 + [.55] * 4 + [0, 0, 0, hand.trest[0], hand.trest[1]], float); self.sg = np.array([tr / 3] * 3 + [mv / 3] * 3 + [14] * 4 + [3] * 4 + [16] * 4 + [.06] * 4 + [9, 9, 9, 10, 12], float)
        if "x0" in cfg: self.x0[6:] = np.array(cfg["x0"])[6:]
        self.want = [f in cfg.get("fingers", F) for f in F]; self.mid = self.S0[:3, :3] @ (hand.Y * .055) + self.S0[:3, 3]; own, fl = hand.own, hand.flex; self.grp = [np.nonzero((own == i) & fl)[0] for i in range(16)]; self.pairr = np.array([hand.cap[a][6] + hand.cap[b][6] for a, b in PAIR]); m = hand.caps(hand.REL[None])[0]; self.rest = np.array([seg_dist(m[a, 0], m[a, 1], m[b, 0], m[b, 1]) for a, b in PAIR])

    def world(self, u):
        R = rotm(np.array((0, 0, 1.)), u[:, 2]) @ rotm(np.array((0, 1., 0)), u[:, 1]) @ rotm(np.array((1., 0, 0)), u[:, 0]); G = np.broadcast_to(np.eye(4), (len(u), 4, 4)).copy(); G[:, :3, :3] = R @ self.S0[:3, :3]; G[:, :3, 3] = np.einsum("kij,j->ki", R, self.S0[:3, 3] - self.mid) + self.mid + u[:, 3:6]; return G

    def dist(self, p):
        q = (p - self.lo) / self.st; s = np.array(self.D.shape) - 1; qc = np.clip(q, 0, s); d = map_coordinates(self.D, qc.reshape(-1, 3).T, order=1, mode="nearest").reshape(p.shape[:-1]); return d + np.linalg.norm(q - qc, axis=-1) * self.st

    def cost(self, u, full=False):
        h, c, t = self.h, self.c, self.t; M = h.bones(u); G = self.world(u); pl = h.skin(M); p = np.einsum("kij,kpj->kpi", G[:, :3, :3], pl) + G[:, None, :3, 3]; d = self.dist(p); low = lambda x, q: np.sort(x, 1)[:, :max(2, int(q * x.shape[1]))].mean(1); K = len(u)
        soft = np.where(h.own == 0, .0025, np.where(h.own >= 13, .0018, .0014)); C = {"through": (np.clip(-d - soft, 0, .03) ** 2).sum(1) * 9e5}; gap = np.stack([np.clip(low(d[:, g], .18), 0, None) for g in self.grp], 1)
        x = 0
        for j in range(4):
            if self.want[j]: k = 1 + 3 * j; x = x + (gap[:, k + 2] ** 2 * 9e4 + gap[:, k + 1] ** 2 * 5e4 + gap[:, k] ** 2 * 1.6e4) * (.7 if j == 3 else 1)
        C["fingers touch"] = x; pd = np.clip(d[:, self.grp[0]], 0, .03); C["palm touches"] = t["palm"] * c.get("palm_w", 1) * (np.sort(pd, 1)[:, :int(.55 * pd.shape[1])] ** 2).mean(1) * 1.1e5
        if "thumb" not in c.get("keep", ()): C["thumb touches"] = gap[:, 15] ** 2 * c.get("thumb_w", 7e4)
        cp = h.caps(M); a = np.array(PAIR); sd_ = seg_dist(cp[:, a[:, 0], 0], cp[:, a[:, 0], 1], cp[:, a[:, 1], 0], cp[:, a[:, 1], 1]); C["finger in finger"] = (np.clip(np.minimum(self.pairr * .86, self.rest + .001) - sd_, 0, None) ** 2).sum(1) * 1.2e5
        tipz = np.einsum("kfi,i->kf", cp[:, (3, 6, 9, 12), 1] - 0, h.N); inpalm = np.einsum("kfi,i->kf", cp[:, (3, 6, 9, 12), 1], h.Y); C["finger in palm"] = (np.clip(.030 - tipz, 0, None) ** 2 * (inpalm < .085)).sum(1) * 8e4
        b, s = t["b"], t["s"]; n = 0
        for j in range(4):
            if self.want[j]: n = n + ((u[:, 6 + j] - b[0]) / s[0]) ** 2 + ((u[:, 14 + j] - b[1]) / s[1]) ** 2
            elif "x0" in c: n = n + ((u[:, 6 + j] - self.x0[6 + j]) / 9) ** 2 + ((u[:, 14 + j] - self.x0[14 + j]) / 9) ** 2
            n = n + (u[:, 10 + j] / 7) ** 2 + ((u[:, 18 + j] - .6) / .12) ** 2 * .4
        for j in range(3):
            if self.want[j] and self.want[j + 1]: n = n + ((u[:, 6 + j] - u[:, 7 + j]) / 13) ** 2 + ((u[:, 14 + j] - u[:, 15 + j]) / 13) ** 2
        n = n + (u[:, 22] / 16) ** 2 + (u[:, 23] / 20) ** 2 + (u[:, 24] / 16) ** 2 + ((u[:, 25] - 18) / 24) ** 2 + ((u[:, 26] - 18) / 26) ** 2; C["natural"] = n * .55; C["near the start"] = ((u[:, :3] / (c.get("turn", 25) * .8)) ** 2).sum(1) * .6 + ((u[:, 3:6] * 1000 / (c.get("move", 14) * .8)) ** 2).sum(1) * .6
        wp = lambda q: np.einsum("kij,kj->ki", G[:, :3, :3], q) + G[:, :3, 3]; far = lambda q, k, tol: np.clip(np.linalg.norm(q - np.array(c[k]) / 1000, axis=1) - tol, 0, None) ** 2; web = None
        if "web" in c: web = wp(h.skin(M, np.c_[h.allP[h.web], np.ones(len(h.web))], h.allW[h.web]).mean(1)); C["web behind the grip"] = far(web, "web", .003) * 1.3e5
        if "index_tip" in c: C["index place"] = far(wp(cp[:, 3, 1]), "index_tip", .003) * 9e4
        if "palm_at" in c: C["palm place"] = far(p[:, self.grp[0]].mean(1), "palm_at", .006) * 6e4
        if "trigger" in c: C["trigger reach"] = np.clip(np.linalg.norm(wp(cp[:, 1, 0]) - np.array(c["trigger"]) / 1000, axis=1) - .068, 0, None) ** 2 * 2.5e5
        if "thumb_tip" in c: C["thumb place"] = far(wp(cp[:, 15, 1]), "thumb_tip", .008) * 5e4 * c.get("thumb_place_w", 1)
        if "tip_side" in c: ax, sg = c["tip_side"]; C["fingertips round"] = sum(np.clip(.004 - sg * wp(cp[:, 3 + 3 * j, 1])[:, ax], 0, None) * 600 for j in range(4) if self.want[j])
        if "allow" in c:
            ax, mn, mx = c["allow"]; v = p[:, :, ax] * 1000; m = (h.own > 0) & (h.own < 13); C["wrong place"] = (np.clip(np.maximum(mn - v[:, m], v[:, m] - mx), 0, 30) * (d[:, m] < .03)).sum(1) * .02
        if "elbow" in c:                                                    # wrist: bend and side bend between hand and forearm; the elbow can swing a little, so only the part beyond comfort costs
            fa = unit(G[:, :3, 3] - np.array(c["elbow"]) / 1000); l = np.einsum("kji,kj->ki", G[:, :3, :3], fa); fx = np.degrees(np.arctan2(-(l @ h.N), l @ h.Y)); dv = np.degrees(np.arcsin(np.clip(l @ h.X, -1, 1))); C["wrist"] = c.get("wrist_w", 1) * (c.get("wrist_w", 1) * ((np.clip(np.abs(fx) - ROM["comfort"]["wrist_flex"], 0, None) / 10) ** 2 + (np.clip(np.abs(dv) - ROM["comfort"]["wrist_side"], 0, None) / 8) ** 2))
        tot = sum(C.values())
        if full: return dict(total=float(tot[0]), parts={k: round(float(v[0]), 2) for k, v in C.items()}, deepest_mm=round(float(-d[0].min() * 1000), 1), gap_mm={**{f: (gap[0, 1 + 3 * j:4 + 3 * j] * 1000).round(1).tolist() for j, f in enumerate(F)}, "thumb": round(float(gap[0, 15] * 1000), 1)}, palm_touch=round(float((pd[0] < .003).mean()), 2), wrist=[round(float(fx[0])), round(float(dv[0]))] if "elbow" in c else None, web=(web[0] * 1000).round().tolist() if web is not None else None), M[0], G[0]
        return tot

    def solve(self, seed=0, pop=48, gens=260):                              # CMA-ES in the scaled box
        rng = np.random.default_rng(seed); n = len(self.x0); mu = pop // 2; w = np.log(mu + .5) - np.log(np.arange(1, mu + 1)); w /= w.sum(); me = 1 / (w ** 2).sum(); cc, cs = (4 + me / n) / (n + 4 + 2 * me / n), (me + 2) / (n + me + 5); c1 = 2 / ((n + 1.3) ** 2 + me); cm = min(1 - c1, 2 * (me - 2 + 1 / me) / ((n + 2) ** 2 + me)); ds = 1 + cs + 2 * max(0, np.sqrt((me - 1) / (n + 1)) - 1); en = np.sqrt(n) * (1 - 1 / (4 * n) + 1 / (21 * n * n))
        m = np.clip(self.x0 + rng.normal(size=n) * self.sg * (.8 if seed else 0), self.lb, self.ub) / self.sg; sig = .8; C = np.eye(n); pc = ps = np.zeros(n); B, D = np.eye(n), np.ones(n); best = (1e18, None)
        for g in range(gens):
            z = rng.normal(size=(pop, n)); y = z * D @ B.T; x = m + sig * y; xr = np.clip(x * self.sg, self.lb, self.ub); pen = (((x * self.sg - xr) / self.sg) ** 2).sum(1); f = self.cost(xr) + pen * 4; o = np.argsort(f)
            if f[o[0]] < best[0]: best = (f[o[0]], xr[o[0]].copy())
            ys = y[o[:mu]]; yw = w @ ys; m = m + sig * yw; ps = (1 - cs) * ps + np.sqrt(cs * (2 - cs) * me) * (B @ ((B.T @ yw) / D)); hs = np.linalg.norm(ps) / np.sqrt(1 - (1 - cs) ** (2 * g + 2)) < (1.4 + 2 / (n + 1)) * en; pc = (1 - cc) * pc + hs * np.sqrt(cc * (2 - cc) * me) * yw; C = (1 - c1 - cm) * C + c1 * np.outer(pc, pc) + cm * (ys.T * w) @ ys; sig *= np.exp((cs / ds) * (np.linalg.norm(ps) / en - 1))
            if g % 4 == 0: e, B = np.linalg.eigh((C + C.T) / 2); D = np.sqrt(np.maximum(e, 1e-12))
            if sig * D.max() < 4e-3: break
        return best


def main():
    a = sys.argv[1:]; t0 = time.time(); cfg = json.load(open(a[2])); h = Hand(a[0]); it = load_item(a[1]); it = add_hand(it, *cfg["with"]) if "with" in cfg else it; g = Grip(h, it, cfg); R = [g.solve(s) for s in (range(*map(int, a[4].split(":"))) if len(a) > 4 and ":" in a[4] else range(int(a[4]) if len(a) > 4 else 3))]; f, u = min(R, key=lambda r: r[0]); hf = Hand(a[0], npts=6000); gf = Grip(hf, (g.D, g.lo, g.st), cfg); rep, M, G = gf.cost(u[None], True)
    names = [str(b) for b in np.load(a[0])["bones"]]; json.dump(dict(cfg=cfg, u=u.tolist(), hand=G.tolist(), bones={names[i]: (inv(M[0 if (i - 1) % 3 == 0 else i - 1]) @ M[i]).tolist() for i in range(1, 16)}, rel={names[i]: M[i].tolist() for i in range(1, 16)}, report=rep), open(a[3], "w"))
    n = Hand.NAMES; print("GRIP %-11s cost %s  %.0fs  deepest %.1f mm  palm %.0f%%  wrist %s  web %s\n   gaps mm %s\n   bends root %s middle %s side %s thumb %s move mm %s turn %s\n   %s" % (os.path.basename(a[3])[:-5], [round(r[0], 1) for r in R], time.time() - t0, rep["deepest_mm"], rep["palm_touch"] * 100, rep["wrist"], rep["web"], rep["gap_mm"], u[6:10].round().tolist(), u[14:18].round().tolist(), u[10:14].round().tolist(), u[22:27].round().tolist(), (u[3:6] * 1000).round(1).tolist(), u[:3].round().tolist(), rep["parts"]))


if __name__ == "__main__": main()
