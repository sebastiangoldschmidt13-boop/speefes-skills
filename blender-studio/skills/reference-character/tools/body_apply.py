"""Put a build from body_field.py on a finished, dressed character: every mesh, every LOD, every shape key. Run it last, after head, clothes and gear are done.
blender -b --factory-startup --python-exit-code 1 -P body_apply.py -- in.blend out.blend field.npz [parts.json]
Cloth: each point takes the change of the body under it, looked up only on the same limb. Hard parts move as one piece and keep their distance to the cloth below. Hands and fingers: 0 mm, checked.
parts.json (all optional): {"skin": ["Body","Head"], "rigid": [...], "pieces": [...], "skip": ["Hair", ...], "under": {"Holster": "Pants"}, "still": ["Body","Gloves"], "inward": 0.55}"""
import bpy, sys, os, numpy as np
from mathutils.kdtree import KDTree
import json; src, dst, npz, *more = sys.argv[sys.argv.index("--") + 1:]; src, dst = os.path.abspath(src), os.path.abspath(dst); z = np.load(npz); CFG = json.load(open(more[0], encoding="utf8")) if more else {}; BP, BD, BG, BN = z["P"], z["D"], z["G"], z["N"]
bpy.ops.wm.open_mainfile(filepath=src); assert src != dst, "write to a new file"
LIMB = ("arm", "leg"); lab = np.where(BG[:, 0] > .5, 1, np.where(BG[:, 1] > .5, 3, 0)); lab = np.where((lab > 0) & (BP[:, 0] < 0), lab + 1, lab)      # 0 torso, 1/2 arm l/r, 3/4 leg l/r
KD = []
for c in range(5):
    i = np.where(lab == c)[0]; k = KDTree(len(i)); [k.insert(BP[j], int(j)) for j in i]; k.balance(); KD.append(k)
SKIN = tuple(CFG.get("skin", ("Body", "Head"))); STILL = tuple(CFG.get("still", ("Body", "Gloves"))); SKIP = tuple(CFG.get("skip", ("Hair", "Eyebrows", "Eyelashes", "FaceHair", "Eyes", "Teeth", "Tongue"))); RIGID = tuple(CFG.get("rigid", ("Watch", "Flashlight", "Holster", "Backpack"))); PIECES = tuple(CFG.get("pieces", ("Rig", "Straps"))); UNDER = CFG.get("under", {"Holster": "Pants", "Rig": "Pants", "Flashlight": "Jacket", "Straps": "Jacket", "Backpack": "Jacket"}); INWARD = CFG.get("inward", .55)     # cloth follows a slimmer waist only partly


def push(X):          # one move for a whole hard part: far enough out for its fullest spot
    m = X.mean(0); l = np.linalg.norm(m)
    return m if l < 1e-6 else m / l * max(l, np.percentile(X @ (m / l), 95))


def field(p, w, skin):
    out = np.zeros(3)
    for c in range(5):
        if w[c] < .02: continue
        q = KD[c].find_n(p, 4 if skin else 18); d = np.array([x[2] for x in q]); i = [x[1] for x in q]; s = max(d[0] * .5, .001 if skin else .016); a = np.exp(-((d - d[0]) / s) ** 2 / 2); a /= a.sum(); v = a @ BD[i]
        if not skin:
            nn = a @ BN[i]; nn /= np.linalg.norm(nn) + 1e-9; o = v @ nn
            if o < 0: v = v - nn * o * (1 - INWARD)
        out += w[c] * v
    return out


from mathutils.bvhtree import BVHTree
OLD, NEW = {}, {}


def gap(T, X):      # signed distance to the cloth below, and the way out
    d = np.full(len(X), .1); N = np.zeros((len(X), 3))
    for i, p in enumerate(X):
        h = T.find_nearest(p, .06)
        if h[0] is not None: N[i] = h[1]; d[i] = (p - np.array(h[0])) @ N[i]
    return d, N


rep = {}
for o in sorted([o for o in bpy.data.objects if o.type == "MESH"], key=lambda o: (o.name.split("_LOD")[0] not in UNDER.values(), o.name)):
    base = o.name.split("_LOD")[0]; me = o.data; n = len(me.vertices); P = np.zeros(n * 3); me.vertices.foreach_get("co", P); P = P.reshape(-1, 3); assert np.allclose(np.array(o.matrix_world), np.eye(4), atol=1e-5), o.name
    if base in SKIP or P[:, 2].min() > 1.56: continue
    names = [g.name for g in o.vertex_groups]; W = np.zeros((n, 5)); fix = np.zeros(n)
    for v in me.vertices:
        for g in v.groups:
            k = names[g.group]; r = k.endswith("_r")
            if k.startswith(("hand", "index", "middle", "ring", "pinky", "thumb", "foot", "ball")): fix[v.index] += g.weight
            W[v.index, (1 + r) if k.startswith(("upperarm", "lowerarm", "hand", "index", "middle", "ring", "pinky", "thumb")) else (3 + r) if k.startswith(("thigh", "calf", "foot", "ball")) else 0] += g.weight
    W /= W.sum(1, keepdims=True) + 1e-9; D = np.array([field(P[i], W[i], base in SKIN) for i in range(n)])
    if base in RIGID: D[:] = push(D) if base != "Backpack" else D[P[:, 1] < P[:, 1].min() + .05].mean(0)
    elif base in PIECES:                                                          # small hard pieces keep their shape
        par = np.arange(n)
        def root(a):
            while par[a] != a: par[a] = par[par[a]]; a = par[a]
            return a
        for e in me.edges: a, b = root(e.vertices[0]), root(e.vertices[1]); par[a] = b
        rt = np.array([root(i) for i in range(n)])
        for r in np.unique(rt):
            m = rt == r
            if np.ptp(P[m], axis=0).max() < .13: D[m] = push(D[m])
    if o.name in UNDER.values(): F_ = [tuple(p.vertices) for p in me.polygons]; OLD[base] = BVHTree.FromPolygons(P.tolist(), F_); NEW[base] = BVHTree.FromPolygons((P + D).tolist(), F_)
    under = UNDER.get(base)
    if under:                                                                     # gear keeps its distance to the cloth below it
        D0 = D.copy()
        for _ in range(3):
            d0, _n = gap(OLD[under], P); d1, N1 = gap(NEW[under], P + D); lack = np.where((d0 < .03) & (d0 > -.012), np.clip(d0 - d1, 0, .012), 0)
            if base in RIGID:
                k = lack > .0003
                if k.any(): m = (N1[k] * lack[k, None]).mean(0); D += m / (np.linalg.norm(m) + 1e-9) * np.percentile(lack[k], 90)
            else:
                add = N1 * lack[:, None]
                if base in PIECES:
                    for r in np.unique(rt):
                        m = rt == r
                        if np.ptp(P[m], axis=0).max() < .13: add[m] = push(add[m])
                D += add
        ex = D - D0; l = np.linalg.norm(ex, axis=1); D = D0 + ex * np.minimum(1, .010 / np.maximum(l, 1e-9))[:, None]      # at most 1 cm extra
    if base in STILL: D *= (1 - np.clip(fix, 0, 1))[:, None]
    if me.shape_keys:
        for kb in me.shape_keys.key_blocks: X = np.zeros(n * 3); kb.data.foreach_get("co", X); kb.data.foreach_set("co", X + D.ravel())
    me.vertices.foreach_set("co", (P + D).ravel()); me.update(); L = np.linalg.norm(D, axis=1) * 1000; full = fix > .98; rep[o.name] = float(L[full].max()) if full.any() and base in STILL else 0
    if "_LOD" not in o.name: print("BUILD %-11s moved mm: median %5.1f  max %5.1f   hands/feet max %.4f" % (o.name, np.median(L), L.max(), rep[o.name]))
assert max(rep.values()) < 1e-4, rep
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(dst), copy=True, compress=True); print("BUILD saved", dst)
