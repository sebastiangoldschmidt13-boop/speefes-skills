"""Step 1 (runs in Blender): writes what the grip solver needs.
  blender -b --factory-startup -P grip_export.py -- hand <rig.blend> <armature name> <l|r> <out.npz>
  blender -b --factory-startup -P grip_export.py -- item <model.fbx|.glb|.blend> <out.npz> [centre x,y,z mm] [half size x,y,z mm] [step mm]
hand: skin of hand and forearm with weights, rest bones, and a fitted capsule (hitbox) for every bone. item: distance field round the model (minus = inside).
Bone names: Unreal mannequin (hand_r, index_01_r ... thumb_03_r, lowerarm_r). Units: metres, item space as the file has it."""
import os, sys, json
import numpy as np, bpy
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
a = sys.argv[sys.argv.index("--") + 1:]; F = ("index", "middle", "ring", "pinky", "thumb"); inv = np.linalg.inv


def hand(blend, armname, s, out):
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(blend)); arm = bpy.data.objects[armname]; R = {b.name: np.array(arm.matrix_world @ b.matrix_local) for b in arm.data.bones}
    B = ["hand_" + s] + ["%s_0%d_%s" % (f, i, s) for f in F for i in (1, 2, 3)]; bi = {b: i for i, b in enumerate(B)}; H = inv(R[B[0]]); P, N, W, FO = [], [], [], []
    for o in bpy.data.objects:
        if o.type != 'MESH' or o.find_armature() != arm or o.hide_render: continue
        gn = [g.name for g in o.vertex_groups]; mw = np.array(o.matrix_world); nm = inv(mw[:3, :3]).T
        for v in o.data.vertices:
            w = {}
            for g in v.groups:
                n = gn[g.group]
                if n.endswith("_" + s) and (n in bi or n.startswith("lowerarm")): w[n if n in bi else "fore"] = w.get(n if n in bi else "fore", 0) + g.weight
            t = sum(w.values())
            if t < .5: continue
            p = (H @ np.append(mw[:3, :3] @ np.array(v.co) + mw[:3, 3], 1))[:3]
            if w.get("fore", 0) / t > .5: FO.append(p); continue
            r = np.zeros(16)
            for n, x in w.items(): r[bi.get(n, 0)] += x / t
            q = H[:3, :3] @ (nm @ np.array(v.normal)); P.append(p); N.append(q / max(1e-9, np.linalg.norm(q))); W.append(r)
    P, N, W = map(np.array, (P, N, W)); REL = np.array([H @ R[b] for b in B]); own = W.argmax(1); cap = np.zeros((16, 7))
    for i, b in enumerate(B[1:], 1):                                        # capsule: from the joint to the next joint (or the fingertip), as thick as the skin
        h = REL[i][:3, 3]; last = i % 3 == 0; ax = REL[i][:3, 1]; q = P[own == i]
        if last: e = h + ax * np.sign(((q - h) @ ax).mean()) * max(0, np.percentile(np.abs((q - h) @ ax), 97) - .007)
        else: e = REL[i + 1][:3, 3]
        d = e - h; L = np.linalg.norm(d); d = d / L; t = np.clip((q - h) @ d, 0, L); r = np.percentile(np.linalg.norm(q - h - t[:, None] * d, axis=1), 60); cap[i] = *h, *e, r
    out_ = dict(P=P, N=N, W=W, REL=REL, cap=cap, fore=np.array(FO) if FO else np.zeros((0, 3)), elbow=(H @ np.append(R["lowerarm_" + s][:3, 3], 1))[:3], bones=np.array(B), side=np.array(s)); np.savez_compressed(out, **out_)
    print("HAND", s, len(P), "skin points; capsule radius mm", {b[:-2]: round(float(c[6]) * 1000, 1) for b, c in zip(B[1:], cap[1:])})


def item(path, out, cen=None, half=None, step=1.0):
    ext = path.lower().rsplit(".", 1)[-1]; before = set(bpy.data.objects)
    if ext == "fbx": bpy.ops.import_scene.fbx(filepath=os.path.abspath(path), axis_forward="-Y", axis_up="Z", primary_bone_axis="X", secondary_bone_axis="-Y")
    elif ext in ("glb", "gltf"): bpy.ops.import_scene.gltf(filepath=os.path.abspath(path))
    else: bpy.ops.wm.open_mainfile(filepath=os.path.abspath(path)); before = set()
    for o in bpy.data.objects:
        if o.animation_data: o.animation_data_clear()
        if o.parent is None and o not in before and ext == "fbx": o.matrix_world = Matrix.Identity(4)
    bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); V, T, c = [], [], 0
    for o in bpy.data.objects:
        if o in before or o.type != 'MESH' or o.name.startswith(("UCX", "UBX", "USP", "UCP")): continue
        e = o.evaluated_get(dg); m = e.to_mesh(); m.calc_loop_triangles(); mw = np.array(e.matrix_world)
        for v in m.vertices: V.append(mw[:3, :3] @ np.array(v.co) + mw[:3, 3])
        T += [[i + c for i in t.vertices] for t in m.loop_triangles]; c += len(m.vertices); e.to_mesh_clear()
    V = np.array(V); lo, hi = V.min(0), V.max(0); pad = .035
    if cen is not None: lo, hi = np.maximum(lo, cen - half), np.minimum(hi, cen + half)
    lo, hi = lo - pad, hi + pad; st = step / 1000; n = np.ceil((hi - lo) / st).astype(int) + 1; bv = BVHTree.FromPolygons(V.tolist(), T); vote = np.zeros(n, np.int8); far = float(np.ptp(V, axis=0).max()) + 1
    for ax in range(3):                                                     # inside = crossed more fronts than backs, asked along three axes, majority wins (open straps and overlapping parts)
        u, v = [i for i in range(3) if i != ax]; d = Vector([1. if i == ax else 0. for i in range(3)])
        for i in range(n[u]):
            for j in range(n[v]):
                o = np.zeros(3); o[u], o[v] = lo[u] + i * st + 1.3e-5, lo[v] + j * st + 1.7e-5; o[ax] = V[:, ax].min() - .01; k = 0; last = None; q = Vector(o)
                for _ in range(80):
                    h, nn, _i, _t = bv.ray_cast(q, d, far)
                    if h is None: break
                    if k > 0:
                        x0, x1 = int(np.ceil((last - lo[ax]) / st)), int(np.floor((h[ax] - lo[ax]) / st)); x0, x1 = max(0, x0), min(n[ax] - 1, x1)
                        if x1 >= x0: sl = [0, 0, 0]; sl[u], sl[v], sl[ax] = i, j, slice(x0, x1 + 1); vote[tuple(sl)] += 1
                    k = max(0, k + (1 if nn[ax] < 0 else -1)); last = h[ax]; q = h + d * 2e-6
    np.savez_compressed(out, inside=vote >= 2, lo=lo, step=st, name=np.array(os.path.basename(path)), V=V.astype(np.float32), T=np.array(T, np.int32)); print("ITEM", os.path.basename(path), "grid", n.tolist(), "volume cm3 %.1f" % ((vote >= 2).sum() * st ** 3 * 1e6))


nums = lambda t: np.array([float(x) for x in t.split(",")]) / 1000
if a[0] == "hand": hand(*a[1:5])
else: item(a[1], a[2], *(nums(x) for x in a[3:5]), **({"step": float(a[5])} if len(a) > 5 else {}))
