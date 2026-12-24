"""What a merge changed: objects, points, faces, shape keys, bone groups, unweighted points, materials. -- old.blend new.blend"""
import bpy, sys, os
R = []
for f in map(os.path.abspath, sys.argv[sys.argv.index("--") + 1:][:2]):
    bpy.ops.wm.open_mainfile(filepath=f); arm = [o for o in bpy.data.objects if o.type == "ARMATURE"][0]; bones = {b.name for b in arm.data.bones}; D = {}
    for o in bpy.data.objects:
        if o.type != "MESH": continue
        g = {x.index for x in o.vertex_groups if x.name in bones}; m = o.data
        D[o.name] = dict(points=len(m.vertices), tris=sum(len(p.vertices) - 2 for p in m.polygons), keys=len(m.shape_keys.key_blocks) if m.shape_keys else 0, no_bone=sum(1 for v in m.vertices if sum(q.weight for q in v.groups if q.group in g) < .5), over4=sum(1 for v in m.vertices if sum(1 for q in v.groups if q.group in g and q.weight > 1e-4) > 4), uv=len(m.uv_layers), mats=[s.name for s in m.materials if s])
    R.append((D, {b.name: tuple(round(x, 5) for x in b.head_local) for b in arm.data.bones}))
(a, ba), (b, bb) = R; print("CMP bones same:", ba == bb, "| gone:", sorted(set(a) - set(b)), "| new:", sorted(set(b) - set(a)))
for k in sorted(b):
    if a.get(k) != b[k]: print("CMP", k, {x: (a.get(k, {}).get(x), b[k][x]) for x in b[k] if a.get(k, {}).get(x) != b[k][x]})
for l in ("", "_LOD1", "_LOD2"): print("CMP triangles", l or "LOD0", *[sum(v["tris"] for k, v in D.items() if (k.endswith(l) if l else "_LOD" not in k)) for D in (a, b)])
bad = {k: (v["no_bone"], v["over4"]) for k, v in b.items() if v["no_bone"] or v["over4"]}; print("CMP unweighted / over 4 bones:", bad or "none")
