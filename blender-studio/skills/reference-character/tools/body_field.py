"""Muscular, lean or heavy build as a displacement of an MPFB (hm08) body, with every joint left where it is.
blender -b --factory-startup --python-exit-code 1 -P body_field.py -- --rigged rigged.blend --params build.json --out field.npz [--look sheet.png] [--human Human] [--armature Armature]
rigged.blend: the full body in the rest pose of the game rig, still in hm08 vertex order, with Unreal-style bone names (upperarm_l, thigh_r, spine_01 ...).
build.json: {"base_macro": {...}, "base_targets": {...}, "macro": {...}, "targets": {...}, "gain": 1.0}; base_* describe the body as it is, macro and targets what changes.
How: 1. two MPFB humans, before and after  2. what only moves joints is taken out  3. turned into the rig pose per vertex, faded at hands, feet and neck, made symmetric."""
import argparse
import bpy, sys, os, json, numpy as np
ap = argparse.ArgumentParser(); ap.add_argument("--rigged", required=True); ap.add_argument("--params", required=True); ap.add_argument("--out", required=True); ap.add_argument("--look"); ap.add_argument("--human", default="Human"); ap.add_argument("--armature", default="Armature")
a_ = ap.parse_args(sys.argv[sys.argv.index("--") + 1:]); RIGGED, OUT = os.path.abspath(a_.rigged), os.path.abspath(a_.out)


def co(o): X = np.zeros(len(o.data.vertices) * 3); o.data.vertices.foreach_get("co", X); return X.reshape(-1, 3)


bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.preferences.addon_enable(module="bl_ext.user_default.mpfb")
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.targetservice import TargetService
BUILD = json.load(open(a_.params, encoding="utf8"))


def human(macro, extra):
    o = HumanService.create_human(mask_helpers=False, detailed_helpers=True, extra_vertex_groups=True, feet_on_ground=False, scale=0.1, macro_detail_dict=macro)
    T = dict(BUILD.get("base_targets", {})); T.update(extra); miss = [k for k in T if TargetService.target_full_path(k) is None]; assert not miss, miss
    TargetService.bulk_load_targets(o, [dict(target=k, value=float(v)) for k, v in T.items()])
    for k, v in T.items(): TargetService.set_target_value(o, k, float(v))
    kb = o.shape_key_add(name="mix", from_mix=True); P = np.zeros(len(o.data.vertices) * 3); kb.data.foreach_get("co", P); return o, P.reshape(-1, 3)


m1 = dict(BUILD["base_macro"]); m1.update(BUILD["macro"]); o0, A = human(dict(BUILD["base_macro"]), {}); o1, B = human(m1, BUILD["targets"]); J = {}
for g in o0.vertex_groups:
    if g.name.startswith("joint-"): J[g.name[6:]] = [v.index for v in o0.data.vertices if any(q.group == g.index for q in v.groups)]
bpy.ops.wm.open_mainfile(filepath=RIGGED); h = bpy.data.objects[a_.human]; P = co(h); n = len(P); assert n == len(A) == len(B); F = [tuple(p.vertices) for p in h.data.polygons]
names = [g.name for g in h.vertex_groups]; bones = {b.name for b in bpy.data.objects[a_.armature].data.bones}; W = {}
for v in h.data.vertices:
    for q in v.groups:
        k = names[q.group]
        if k in bones: W.setdefault(k, np.zeros(n))[v.index] = q.weight
tot = sum(W.values()) + 1e-9; W = {k: w / tot for k, w in W.items()}; body = np.array([any(names[q.group] == "body" for q in v.groups) for v in h.data.vertices])
ja = {k: A[i].mean(0) for k, i in J.items()}; jd = {k: (B[i] - A[i]).mean(0) for k, i in J.items()}; print("JOINT MOVE cm", {k: (jd[k] * 100).round(1).tolist() for k in ("pelvis", "spine-1", "spine-3", "neck", "l-shoulder", "l-elbow", "l-hand", "l-upper-leg", "l-knee", "l-ankle") if k in jd})


def seg(a, b):          # how the bone between two joints moves, at the height of each point along it
    d = ja[b] - ja[a]; t = np.clip(((A - ja[a]) @ d) / (d @ d), 0, 1)[:, None]; return jd[a] * (1 - t) + jd[b] * t


sp = sorted([k for k in ("pelvis", "spine-4", "spine-3", "spine-2", "spine-1", "neck", "head") if k in ja], key=lambda k: ja[k][2]); spine = np.stack([np.interp(A[:, 2], [ja[k][2] for k in sp], [jd[k][i] for k in sp]) for i in range(3)], 1); rig = np.zeros((n, 3))
for k, w in W.items():
    s = k[-1]
    if k[:-2] in ("upperarm", "upperarm_twist_01"): m = seg(s + "-shoulder", s + "-elbow")
    elif k[:-2] in ("lowerarm", "lowerarm_twist_01"): m = seg(s + "-elbow", s + "-hand")
    elif k[:-2] in ("thigh", "thigh_twist_01"): m = seg(s + "-upper-leg", s + "-knee")
    elif k[:-2] in ("calf", "calf_twist_01"): m = seg(s + "-knee", s + "-ankle")
    elif k[:-2] == "clavicle":
        t = np.clip(np.abs(A[:, 0]) / abs(ja[s + "-shoulder"][0]), 0, 1)[:, None]; m = spine * (1 - t) + jd[s + "-shoulder"] * t
    elif k.endswith(("_l", "_r")) and k[:-2] in ("foot", "ball"): m = np.tile(jd[s + "-ankle"], (n, 1))
    elif k.endswith(("_l", "_r")): m = np.tile(jd[s + "-hand"], (n, 1))
    else: m = spine
    rig += w[:, None] * m
D = (B - A - rig) * BUILD.get("gain", 1); nb = [set() for _ in range(n)]
for f in F:
    for a in f: nb[a].update(f)
nb = [np.array(sorted(set().union(*[nb[b] for b in s]))) if s else np.array([i]) for i, s in enumerate(nb)]; Q = np.zeros((n, 3))
for i in np.where(body)[0]:                                  # local turn and size between the two poses
    a = A[nb[i]] - A[nb[i]].mean(0); b = P[nb[i]] - P[nb[i]].mean(0); u, s, vt = np.linalg.svd(a.T @ b); d = np.sign(np.linalg.det(u @ vt)); R = (u * np.array([1, 1, d])) @ vt; Q[i] = D[i] @ R * (np.linalg.norm(b) / max(np.linalg.norm(a), 1e-9))
g = lambda *ks: sum((W[k + s] for k in ks for s in ("_l", "_r") if k + s in W), np.zeros(n)); hand = sum((w for k, w in W.items() if k.startswith(("hand", "index", "middle", "ring", "pinky", "thumb"))), np.zeros(n)); foot = g("foot", "ball"); nk = sum((w for k, w in W.items() if k.startswith(("neck", "head", "jaw", "eye", "tongue", "FACIAL"))), np.zeros(n))
el, wr = [np.array(bpy.data.objects[a_.armature].data.bones[b].head_local) for b in ("lowerarm_l", "hand_l")]; ax = wr - el; Pm = P * np.array((1, 1, 1)); Pm[:, 0] = np.abs(Pm[:, 0]); tl = np.clip(((Pm - el) @ ax) / (ax @ ax), 0, 1.5); st = lambda x: (lambda c: c * c * (3 - 2 * c))(np.clip(x, 0, 1))
fade = st(1 - hand) * st(1 - foot * 1.3) * st((1.60 - P[:, 2]) / .10) * np.where(g("lowerarm", "lowerarm_twist_01") + hand > .5, st((1.0 - tl) / .30), 1) * st((P[:, 2] - .10) / .12); Q *= fade[:, None] * body[:, None]
from mathutils.kdtree import KDTree
bi = np.where(body)[0]; kd = KDTree(len(bi)); [kd.insert(P[i], int(i)) for i in bi]; kd.balance(); mir = np.arange(n); M = P * np.array((-1, 1, 1)); mir[bi] = [kd.find(M[i])[1] for i in bi]; Q = (Q + Q[mir] * np.array((-1, 1, 1))) / 2
N = np.array([v.normal[:] for v in h.data.vertices]); sx = np.sign(P[:, 0]); ua = g("upperarm", "upperarm_twist_01"); la = g("lowerarm", "lowerarm_twist_01")
inner = st((-N[:, 0] * sx - .15) / .5) * np.clip(ua + .5 * la, 0, 1); side = st((N[:, 0] * sx - .35) / .45) * np.clip(1 - ua - la - g("thigh", "calf", "thigh_twist_01"), 0, 1) * st((P[:, 2] - 1.12) / .06) * st((1.42 - P[:, 2]) / .05); Q *= (1 - .9 * inner)[:, None] * (1 - .75 * side)[:, None]      # room between the hanging arm and the ribs
out = (Q * N).sum(1) * 1000
for r, k in (("upper arm", g("upperarm", "upperarm_twist_01")), ("forearm", g("lowerarm", "lowerarm_twist_01")), ("shoulder", g("clavicle")), ("chest", W["spine_04"] + W["spine_05"]), ("waist", W["spine_01"] + W["spine_02"]), ("thigh", g("thigh", "thigh_twist_01")), ("calf", g("calf", "calf_twist_01")), ("hand", hand), ("neck", nk)):
    x = out[(k > (.3 if r == "shoulder" else .5)) & body]; print("REGION %-10s out mm: 5%% %6.1f  median %6.1f  95%% %6.1f" % (r, *np.percentile(x, [5, 50, 95])))
gr = np.stack([g("upperarm", "upperarm_twist_01", "lowerarm", "lowerarm_twist_01") + hand, g("thigh", "thigh_twist_01", "calf", "calf_twist_01") + foot], 1); np.savez(OUT, P=P[body], D=Q[body], G=gr[body], N=N[body])
print("FIELD saved", OUT)
if a_.look:
    for o in list(bpy.data.objects): o.hide_render = True
    mat = bpy.data.materials.new("clay"); mat.diffuse_color = (.62, .5, .43, 1); keep = set(np.where(body)[0]); ff = [f for f in F if all(v in keep for v in f)]
    for i, X in enumerate((P, P + Q)):
        for a, r in enumerate((0, 90, 180)):
            me = bpy.data.meshes.new("b"); me.from_pydata([tuple(p) for p in X], [], ff); [setattr(p, "use_smooth", True) for p in me.polygons]; o = bpy.data.objects.new("b", me); me.materials.append(mat); o.rotation_euler = (0, 0, np.radians(r)); o.location = (a * 1.05 + i * 3.4, 0, 0); bpy.context.collection.objects.link(o); s = o.modifiers.new("s", "SUBSURF"); s.render_levels = s.levels = 1
    c = bpy.data.cameras.new("c"); c.type = "ORTHO"; c.ortho_scale = 6.7; co_ = bpy.data.objects.new("c", c); co_.location = (2.75, -10, .92); co_.rotation_euler = (np.pi / 2, 0, 0); bpy.context.collection.objects.link(co_); s = bpy.context.scene; s.camera = co_; s.render.engine = "BLENDER_WORKBENCH"; s.display.shading.light = "STUDIO"; s.display.shading.show_cavity = True; s.display.shading.cavity_type = "BOTH"; s.render.resolution_x, s.render.resolution_y = 1900, 560; s.render.filepath = os.path.abspath(a_.look); bpy.ops.render.render(write_still=True)
