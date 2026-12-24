"""Arms against torso and layer against layer in posed clips. blender -b --factory-startup -P pose_clip.py -- clips.blend shape.blend out.json action:frame ...   (shape.blend gives the mesh, clips.blend the motion)"""
import bpy, sys, json, numpy as np
from mathutils.bvhtree import BVHTree
clips, shape, out, *specs = sys.argv[sys.argv.index("--") + 1:]; import os; clips, shape = map(os.path.abspath, (clips, shape)); bpy.ops.wm.open_mainfile(filepath=clips); A = bpy.data.objects["Armature"]; KEEP = ("Jacket", "Shirt", "Pants", "Straps", "Rig", "Backpack", "Body", "Gloves", "Holster", "Flashlight", "Head")
if shape != clips:
    with bpy.data.libraries.load(shape) as (f, t): t.objects = [n for n in f.objects if n in KEEP]
    for o in t.objects:                                                           # take over the whole part, so another outfit works too
        k = o.name.split(".")[0]; bpy.data.objects.remove(bpy.data.objects[k]); bpy.context.collection.objects.link(o); o.name = k; o.parent = A; o.hide_viewport = False
        for m in o.modifiers:
            if m.type == "ARMATURE": m.object = A
O = {k: bpy.data.objects[k] for k in KEEP if k in bpy.data.objects}
for o in bpy.data.objects:
    if o.type == "MESH" and o.name not in KEEP: o.hide_viewport = True
J = O["Jacket"]; nm = [g.name for g in J.vertex_groups]; arm = np.zeros(len(J.data.vertices)); tor = arm.copy()
for v in J.data.vertices:
    for g in v.groups:
        k = nm[g.group]
        if k.startswith(("upperarm", "lowerarm")): arm[v.index] += g.weight
        if k.startswith(("spine", "pelvis")): tor[v.index] += g.weight
TF = [tuple(p.vertices) for p in J.data.polygons if all(tor[i] > .9 for i in p.vertices)]; AI = np.where(arm > .9)[0][::3]; R = {}
PAIR = [("Shirt", "Jacket"), ("Pants", "Jacket"), ("Straps", "Jacket"), ("Backpack", "Jacket"), ("Body", "Jacket"), ("Gloves", "Jacket"), ("Rig", "Pants"), ("Holster", "Pants"), ("Flashlight", "Jacket"), ("Head", "Jacket"), ("Head", "Shirt")]
for sp in specs:
    c, f = sp.split(":"); a = bpy.data.actions[c]; A.animation_data_create(); A.animation_data.action = a; A.animation_data.action_slot = a.slots[0]; bpy.context.scene.frame_set(int(f)); dg = bpy.context.evaluated_depsgraph_get(); M = {}
    for k, o in O.items(): e = o.evaluated_get(dg); m = e.to_mesh(); X = np.zeros(len(m.vertices) * 3); m.vertices.foreach_get("co", X); M[k] = (X.reshape(-1, 3), [tuple(p.vertices) for p in m.polygons]); e.to_mesh_clear()
    V = M["Jacket"][0]; T = BVHTree.FromPolygons(V.tolist(), TF); dep = 0; cnt = 0
    for i in AI:
        h = T.find_nearest(V[i], .05)
        if h[0] is None: continue
        s = (V[i] - np.array(h[0])) @ np.array(h[1])
        if s < -.004 and abs(s) > h[3] * .8: dep = max(dep, -s); cnt += 1
    B = {k: BVHTree.FromPolygons(X.tolist(), F) for k, (X, F) in M.items()}; R[sp] = dict(arm_mm=round(dep * 1000, 1), arm_pts=cnt, **{a_ + "/" + b_: len(B[a_].overlap(B[b_])) for a_, b_ in PAIR if a_ in B and b_ in B})
json.dump(R, open(out, "w"))
